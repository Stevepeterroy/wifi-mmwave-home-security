import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest

from csi_room import scope
from fusion_room import FusionRoomSetup
from fusion_features import paired_features, digest, extract_windows
from test_csi_room import HOME, samples
from train_fusion_room import promotion_gate


def data(start,duration=30,moving=False):
    csi=samples(start=41,count=int(duration*20),motion=moving)
    for i,s in enumerate(csi):s['received_at']=start+i*.05
    frames=[]
    for i in range(int(duration*5)):
        points=[{'x_cm':100+i%10,'y_cm':100,'z_cm':90,'velocity_cm_s':80 if moving else 0}] if moving else []
        frames.append({'received_at':start+.05+i*.2,'sequence':i+1,'reported_points':len(points),'points':points,'preview_incomplete':False})
    node={'connected':True,'radar_verified':True,'transport':'wifi','version':'V4.130.4.2','frames':frames}
    return node,csi


class FusionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'fusion.sqlite3';self.now=1000
        self.service=FusionRoomSetup(self.path,lambda:self.now)
    def tearDown(self):self.temp.cleanup()
    def demo(self,label='empty-room',participant='p1'):
        node,csi=data(self.now-2,2,label!='empty-room')
        self.service.start(HOME,'sensor',csi,{'label':label,'participantId':participant,'confirmedObserved':True},node)
        node,csi=data(self.now,30,label!='empty-room');self.now+=31
        return self.service.finish(HOME,'sensor',csi,node)

    def test_single_point_and_zero_point_reports_are_valid_paired_evidence(self):
        for moving in (False,True):
            node,csi=data(1000,2,moving)
            vector=paired_features(node['frames'],csi,1000,1002)
            self.assertEqual(len(vector['fusion']),312)
            self.assertEqual(len(vector['radar']),50);self.assertEqual(len(vector['csi']),262)
        node,csi=data(1000,2,True)
        with self.assertRaises(ValueError):paired_features(node['frames'][:3],csi,1000,1002)
        with self.assertRaises(ValueError):paired_features(node['frames'],csi[:20],1000,1002)
        node['frames'][4]['points'][0]['z_cm']=float('nan')
        with self.assertRaises(ValueError):paired_features(node['frames'],csi,1000,1002)

    def test_guided_demonstration_requires_both_wifi_streams_and_persists(self):
        node,csi=data(998,2)
        with self.assertRaises(ValueError):self.service.start(HOME,'sensor',csi,{}, {})
        result=self.demo('custom:stretching')
        self.assertEqual(result['windows'],15)
        restarted=FusionRoomSetup(self.path,lambda:self.now)
        exported=restarted.export(HOME,'sensor');record=exported['recordings'][0]
        self.assertEqual(record['source'],'guided');self.assertEqual(len(record['frames']),150)
        self.assertEqual(record['label'],'custom:stretching');self.assertEqual(len(record['samples']),600)
        self.assertIn('Not acquisition-synchronized',record['timing'])
        self.assertEqual(extract_windows(record)[0],record['windows'])

    def test_observer_retains_earlier_radar_frames_across_scan_resets(self):
        node,csi=data(998,2)
        self.service.start(HOME,'sensor',csi,{'label':'walking','participantId':'p1','confirmedObserved':True},node)
        start=self.now
        first,first_csi=data(start,16,True);self.now=start+16
        self.service.observe(HOME,'sensor',first,first_csi)
        second,second_csi=data(start+16,14,True);self.now=start+31
        # Reader frames and sequence reset for the next finite scan.
        result=self.service.finish(HOME,'sensor',second_csi,second)
        self.assertGreaterEqual(result['windows'],8)
        saved=self.service.export(HOME,'sensor')['recordings'][0]
        self.assertEqual(len(saved['frames']),150)

    def test_reboot_channel_and_scope_change_invalidate_pending_demo(self):
        node,csi=data(998,2)
        self.service.start(HOME,'sensor',csi,{'label':'walking','participantId':'p1','confirmedObserved':True},node)
        node,csi=data(1000,30,True);self.now=1031
        for s in csi:s['channel']=11
        with self.assertRaisesRegex(ValueError,'channel changed'):self.service.finish(HOME,'sensor',csi,node)
        self.assertEqual(self.service.export(HOME,'sensor')['recordings'],[])

    def test_validation_promotion_gate_checks_each_class_and_requires_improvement(self):
        def metric(score,a,b):return {'balanced_accuracy':score,'labels':['a','b'],'classification_report':{'a':{'recall':a},'b':{'recall':b}}}
        baseline=metric(.6,.6,.6)
        self.assertTrue(promotion_gate(metric(.7,.8,.6),baseline)['allowed'])
        self.assertFalse(promotion_gate(metric(.6,.6,.6),baseline)['allowed'])
        self.assertFalse(promotion_gate(metric(.7,.9,.5),baseline)['allowed'])

    def test_normal_collection_is_bounded_unlabelled_and_throttled(self):
        from unittest.mock import Mock
        from database import connection
        identity=scope(HOME,'sensor');model=Mock()
        model.predict.return_value={'label':'walking','model_vote':.9,'votes':{'walking':.9,'empty-room':.1}}
        self.service.models[identity['id']]=model
        self.service.collect(HOME,'sensor',{'enabled':True})
        node,csi=data(self.now-12,12,True);self.service.observe(HOME,'sensor',node,csi)
        self.now+=11;node,csi=data(self.now-12,12,True);self.service.observe(HOME,'sensor',node,csi)
        with connection(self.path) as db:
            record_id,value=db.execute('SELECT id,value FROM review_queue').fetchone()
            value=json.loads(value);self.assertNotIn('label',value)
        self.assertEqual(self.service.export(HOME,'sensor')['recordings'],[])
        for _ in range(3):self.service.observe(HOME,'sensor',node,csi)
        with connection(self.path) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM review_queue').fetchone()[0],1)
            for i in range(99):db.execute('INSERT INTO review_queue VALUES (?,?,?,?)',(f'pending-{i}',identity['id'],'pending',json.dumps(value)))
        self.now+=61;node,csi=data(self.now-12,12,True);self.service.observe(HOME,'sensor',node,csi)
        with connection(self.path) as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM review_queue').fetchone()[0],100)
        self.service.review(HOME,'sensor',{'id':record_id,'action':'discard'})
        self.assertEqual(self.service.export(HOME,'sensor')['recordings'],[])
        restarted=FusionRoomSetup(self.path,lambda:self.now)
        self.assertTrue(restarted.learning[identity['id']]['enabled'])

    @unittest.skipUnless(importlib.util.find_spec('sklearn'),'Install requirements-ml.txt')
    def test_train_compare_review_retrain_gate_and_rollback(self):
        from train_fusion_room import run
        for person in ('p1','p2','p3'):
            self.demo('empty-room',person);self.demo('custom:stretching',person)
        path=Path(self.temp.name)/'bundle.json';output=Path(self.temp.name)/'model.json'
        path.write_text(json.dumps(self.service.export(HOME,'sensor')))
        result=run(path,output,['p1'],['p2'],['p3'])
        self.assertEqual(set(result['comparisons']),{'radar','csi','fusion'})
        for branch in result['comparisons']:self.assertEqual(result['comparisons'][branch]['test']['windows'],30)
        baseline=json.loads(output.read_text());self.service.install(HOME,'sensor',baseline)
        node,csi=data(self.now-2,2,True)
        self.assertTrue(self.service.estimate(scope(HOME,'sensor'),csi,node)['enabled'])
        self.assertFalse(self.service.estimate(scope(HOME,'sensor'),csi,{})['enabled'])
        self.service.collect(HOME,'sensor',{'enabled':True})
        node,csi=data(self.now-12,12,True);self.service.observe(HOME,'sensor',node,csi)
        self.now+=11;node,csi=data(self.now-12,12,True);self.service.observe(HOME,'sensor',node,csi)
        status=self.service.status(HOME,'sensor',csi,node)
        self.assertEqual(len(status['review_queue']),1)
        self.assertEqual(len(self.service.export(HOME,'sensor')['recordings']),6)
        review_id=status['review_queue'][0]['id']
        review={'id':review_id,'action':'confirm','label':'custom:stretching','participantId':'p2','notes':'I observed stretching','confirmedObserved':True}
        with self.assertRaisesRegex(ValueError,'held-out'):self.service.review(HOME,'sensor',review)
        with self.assertRaises(ValueError):self.service.review(HOME,'sensor',{**review,'participantId':'p1','confirmedObserved':False})
        self.service.review(HOME,'sensor',{**review,'participantId':'p1'})
        bundle=self.service.export(HOME,'sensor');self.assertEqual(len(bundle['recordings']),7)
        self.assertTrue(bundle['recordings'][-1]['training_only'])
        forbidden=copy.deepcopy(bundle);forbidden['recordings'][-1]['participant_id']='p2'
        forbidden['recordings'][-1]['sha256']=digest({k:v for k,v in forbidden['recordings'][-1].items() if k!='sha256'})
        path.write_text(json.dumps(forbidden))
        with self.assertRaisesRegex(ValueError,'training-only'):run(path,Path(self.temp.name)/'leaked.json',['p1'],['p2'],['p3'],baseline)
        path.write_text(json.dumps(bundle));candidate_path=Path(self.temp.name)/'candidate.json'
        retrained=run(path,candidate_path,['p1'],['p2'],['p3'],baseline)
        self.assertFalse(retrained['promotion']['allowed']) # Perfect synthetic baseline cannot improve.
        with self.assertRaisesRegex(ValueError,'improve'):self.service.install(HOME,'sensor',json.loads(candidate_path.read_text()))
        # Tampering with the frozen evaluation set is rejected before fitting.
        modified=copy.deepcopy(bundle);modified['recordings'][2]['review_notes']='changed'
        modified['recordings'][2]['sha256']=digest({k:v for k,v in modified['recordings'][2].items() if k!='sha256'})
        path.write_text(json.dumps(modified))
        with self.assertRaisesRegex(ValueError,'frozen'):run(path,Path(self.temp.name)/'bad.json',['p1'],['p2'],['p3'],baseline)
        modified=copy.deepcopy(bundle);modified['recordings'][0]['review_notes']='changed original training recording'
        modified['recordings'][0]['sha256']=digest({k:v for k,v in modified['recordings'][0].items() if k!='sha256'})
        path.write_text(json.dumps(modified))
        with self.assertRaisesRegex(ValueError,'Retain the original'):run(path,Path(self.temp.name)/'forgotten.json',['p1'],['p2'],['p3'],baseline)
        # Exercise version storage/rollback using a fixture carrying an allowed promotion.
        fixture=copy.deepcopy(baseline);fixture['evaluation']['promotion']={'allowed':True,'baseline_sha256':digest(baseline),'reason':'fixture'}
        self.service.install(HOME,'sensor',fixture)
        with self.assertRaisesRegex(ValueError,'currently active'):self.service.install(HOME,'sensor',fixture)
        versions=self.service.status(HOME,'sensor',csi,node)['history'];self.assertEqual(len(versions),1)
        self.service.rollback(HOME,'sensor',{'id':versions[0]['id']})
        self.assertEqual(self.service._package(scope(HOME,'sensor')['id']),baseline)
        self.service.train(HOME,'sensor',{'train':['p1'],'validation':['p2'],'test':['p3']})
        deadline=time.monotonic()+30
        while self.service.training[scope(HOME,'sensor')['id']]['status']=='running' and time.monotonic()<deadline:
            time.sleep(.05)
        job=self.service.training[scope(HOME,'sensor')['id']]
        self.assertEqual(job['status'],'ready',job.get('error'))
        self.assertEqual(set(job['comparisons']),{'radar','csi','fusion'})
        self.assertFalse(job['promotion']['allowed'])
        with self.assertRaises(ValueError):self.service.enable_trained(HOME,'sensor')
        self.assertEqual(self.service._package(scope(HOME,'sensor')['id']),baseline)
        restarted=FusionRoomSetup(self.path,lambda:self.now)
        self.assertTrue(restarted.status(HOME,'sensor',csi,node)['activity_classifier_enabled'])
        self.assertEqual(restarted.status(HOME,'sensor',csi,node)['review_queue'],[])


class FusionHttpTests(unittest.TestCase):
    def test_auth_scope_and_both_sensor_requirement(self):
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        import threading
        from unittest.mock import patch,Mock
        import server
        from csi_stream import CsiStreams
        with tempfile.TemporaryDirectory() as folder:
            service=FusionRoomSetup(Path(folder)/'fusion.sqlite3');stream=CsiStreams()
            node,csi=data(time.time()-2,2)
            for i in range(0,len(csi),16):stream.ingest('sensor','boot',csi[i:i+16])
            auth=Mock();auth.enrolled=True;auth.authenticated.side_effect=lambda cookie:cookie=='allowed'
            nodes=Mock();nodes.snapshot.return_value={}
            class Handler(server.Handler):
                def log_message(self,*args):pass
            with patch.multiple(server,CSI_ROOMS=service,CSI=stream,AUTH=auth,NODES=nodes),patch.object(server,'get_config',return_value=HOME):
                http=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=http.serve_forever,daemon=True).start()
                def request(path,body=None,cookie='allowed',origin=None):
                    client=HTTPConnection('127.0.0.1',http.server_port,timeout=3)
                    headers={'Host':'127.0.0.1:8768','Cookie':cookie,'Content-Type':'application/json'}
                    if origin:headers['Origin']=origin
                    client.request('GET' if body is None else 'POST',path,None if body is None else json.dumps(body),headers)
                    response=client.getresponse();value=(response.status,json.loads(response.read()));client.close();return value
                try:
                    self.assertEqual(request('/api/csi/room',cookie='')[0],401)
                    self.assertEqual(request('/api/csi/room')[1]['feature_count'],312)
                    body={'moduleId':'sensor','label':'walking','participantId':'p1','confirmedObserved':True}
                    self.assertEqual(request('/api/csi/room/start',body)[0],400)
                    self.assertEqual(request('/api/csi/room/collect',{**body,'enabled':True},origin='https://other.test')[0],403)
                    self.assertEqual(request('/api/csi/room/sensing',body)[0],200);nodes.set_monitoring.assert_called_once_with('sensor',True)
                    self.assertEqual(request('/api/csi/room/review/not-here')[0],400)
                    self.assertEqual(request('/api/csi/room/collect',{**body,'moduleId':'other','enabled':False})[0],400)
                finally:http.shutdown();http.server_close()


if __name__=='__main__':unittest.main()
