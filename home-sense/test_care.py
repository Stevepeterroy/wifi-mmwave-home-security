import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

from care import CareMonitor
from test_csi_room import HOME


def home():
    value=copy.deepcopy(HOME);value.update(houseCare=True,careAxisConfirmed=True,dataSource='live',away=False,events=[])
    value['rooms'][0].update(care=True,name='Bedroom')
    return value


def frame(sequence,at,z=110,velocity=0):
    return {'sequence':sequence,'received_at':at,'reported_points':1,'preview_incomplete':False,
        'points':[{'x_cm':10,'y_cm':20,'z_cm':z,'velocity_cm_s':velocity}]}


class CareTests(unittest.TestCase):
    def setUp(self):self.monitor=CareMonitor();self.home=home();self.frames=[]
    def feed(self,z=110,velocity=0,motion='quiet',change=None,prediction=None):
        i=len(self.frames);t=100+i*.2;self.frames.append(frame(i+1,t,z,velocity))
        node={'connected':True,'radar_verified':True,'transport':'wifi','frames':self.frames}
        csi={'connected':True,'motion':{'enabled':True,'status':motion,'score':.12}}
        if change:change(node,csi)
        return self.monitor.evaluate(self.home,{'sensor':node},{'sensor':csi},t+.01,estimates={'sensor':prediction} if prediction else None)
    def drop(self,motion='motion'):
        for _ in range(5):self.feed()
        self.feed(20,80,motion)
        events=[]
        for _ in range(17):events+=self.feed(20,0,'quiet')
        return events

    def test_height_drop_csi_and_persistence_create_one_care_event_with_away_off(self):
        events=self.drop();self.assertEqual(len(events),1)
        event=events[0];self.assertEqual(event['category'],'care');self.assertEqual(event['room'],'Bedroom')
        self.assertFalse(event['careEvidence']['fallConfirmed']);self.assertFalse(event['careEvidence']['personTrackingVerified'])
        self.assertGreaterEqual(event['careEvidence']['lowerReflectionSeconds'],3)
        self.assertEqual(event['status'],'closed');self.assertTrue(event['newEpisode'])
        self.home['events']=events
        self.assertEqual(self.feed(20),[])

    def test_quiet_csi_lying_alone_gradual_motion_and_disabled_modes_do_not_alert(self):
        self.assertEqual(self.drop(motion='quiet'),[])
        for flag in ('houseCare','careAxisConfirmed'):
            self.monitor=CareMonitor();self.frames=[];self.home=home();self.home[flag]=False
            self.assertEqual(self.drop(),[])
        self.monitor=CareMonitor();self.frames=[];self.home=home()
        for _ in range(30):self.assertEqual(self.feed(20,0,'motion'),[])
        self.monitor=CareMonitor();self.frames=[]
        for z in range(110,19,-2):self.assertEqual(self.feed(z,0,'motion'),[])

    def test_recovery_or_ambiguous_points_cancel_candidate(self):
        for _ in range(5):self.feed()
        self.feed(20,80,'motion')
        self.feed(110)
        for _ in range(20):self.assertEqual(self.feed(110),[])
        self.monitor=CareMonitor();self.frames=[]
        for _ in range(5):self.feed()
        self.feed(20,80,'motion')
        def ambiguous(node,csi):node['frames'][-1]['points'].append(copy.deepcopy(node['frames'][-1]['points'][0]));node['frames'][-1]['reported_points']=2
        self.feed(20,change=ambiguous)
        for _ in range(20):self.assertEqual(self.feed(20),[])

    def test_stale_replay_and_uncalibrated_signals_do_not_alert(self):
        for _ in range(5):self.feed()
        self.feed(20,80,'motion')
        self.feed(20,change=lambda node,csi:csi['motion'].update(enabled=False))
        for _ in range(20):self.assertEqual(self.feed(20),[])
        node={'connected':True,'radar_verified':True,'transport':'wifi','frames':self.frames}
        signals={'sensor':{'connected':True,'motion':{'enabled':True,'status':'motion'}}}
        self.assertEqual(self.monitor.evaluate(home(),{'sensor':node},signals,200),[])
        replay=home();replay['dataSource']='recorded'
        self.assertEqual(self.monitor.evaluate(replay,{'sensor':node},signals,104),[])

    def test_scope_and_scan_sequence_resets_break_continuity(self):
        for _ in range(5):self.feed()
        self.feed(20,80,'motion')
        self.home['modules'][0]['yaw']=90
        for _ in range(20):self.assertEqual(self.feed(20),[])
        self.monitor=CareMonitor();self.frames=[]
        for _ in range(5):self.feed()
        self.feed(20,80,'motion')
        self.feed(20,change=lambda node,csi:node['frames'][-1].update(sequence=1))
        for _ in range(20):self.assertEqual(self.feed(20),[])

    def test_saved_cooldown_prevents_duplicate_after_service_restart(self):
        event=self.drop()[0];self.home['events']=[event]
        self.monitor=CareMonitor()
        self.assertEqual(self.drop(),[])

    def test_care_push_is_not_gated_by_away_and_has_distinct_wording(self):
        import server
        event=self.drop()[0]
        with patch.multiple(server,EMAIL=Mock(),PUSH=Mock()):
            server.queue_review_alerts(self.home,[event])
            server.EMAIL.enqueue.assert_called_once_with(event)
            args=server.PUSH.queue.call_args.args
            self.assertTrue(args[0].startswith('care:'));self.assertIn('check required',args[1]['title'])
            server.PUSH.queue.reset_mock();self.home['houseCare']=False
            server.queue_review_alerts(self.home,[event]);server.PUSH.queue.assert_not_called()

    def prediction(self,end,**changes):
        from csi_room import scope
        value={'enabled':True,'branch':'room-fusion','status':'experimental_estimate','label':'custom:fall',
            'scope_id':scope(self.home,'sensor')['id'],'model_id':'model-A','window_start':end-2,'window_end':end,
            'model_vote':.9,'votes':{'custom:fall':.9,'empty-room':.1}}
        return {**value,**changes}

    def test_two_nonoverlapping_learned_fall_windows_trigger_without_height_drop(self):
        for _ in range(10):self.feed()
        self.feed(motion='motion',prediction=self.prediction(102))
        for i in range(1,10):self.assertEqual(self.feed(prediction=self.prediction(102+i*.2)),[])
        events=self.feed(prediction=self.prediction(104))
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]['careEvidence']['sources'],['learned_fall'])
        self.assertFalse(events[0]['careEvidence']['fallConfirmed'])
        self.assertEqual(len(events[0]['careEvidence']['model_windows']),2)

    def test_duplicate_stale_low_vote_other_labels_and_model_changes_do_not_trigger(self):
        for _ in range(10):self.feed()
        repeated=self.prediction(102)
        self.feed(motion='motion',prediction=repeated)
        for _ in range(15):self.assertEqual(self.feed(prediction=repeated),[])
        for changes in ({'label':'lying-down'},{'status':'uncertain'},{'branch':'room-csi'},
                        {'scope_id':'different'},{'model_vote':.7,'votes':{'custom:fall':.7,'empty-room':.3}}):
            self.monitor=CareMonitor();self.frames=[]
            for i in range(25):self.assertEqual(self.feed(motion='motion',prediction=self.prediction(100+i*.2,**changes)),[])
        self.monitor=CareMonitor();self.frames=[]
        self.feed(motion='motion',prediction=self.prediction(100))
        for _ in range(9):self.feed(prediction=self.prediction(100))
        self.assertEqual(self.feed(prediction=self.prediction(102,model_id='model-B')),[])

    def test_sources_merge_without_duplicate_notification(self):
        import server
        event=self.drop()[0];self.home['events']=[event]
        end=100+len(self.frames)*.2
        self.feed(motion='motion',prediction=self.prediction(end))
        for i in range(1,10):self.feed(prediction=self.prediction(end+i*.2))
        update=self.feed(prediction=self.prediction(end+2))[0]
        self.assertEqual(update['id'],event['id']);self.assertFalse(update['newEpisode'])
        self.assertEqual(set(update['careEvidence']['sources']),{'motion_rule','learned_fall'})
        with patch.multiple(server,EMAIL=Mock(),PUSH=Mock()):
            server.queue_review_alerts(self.home,[update]);server.PUSH.queue.assert_not_called()
        batch=[];module=self.home['modules'][0]
        self.monitor._emit({**self.home,'events':[]},batch,module,200,{'sources':['motion_rule']},[])
        self.monitor._emit({**self.home,'events':[]},batch,module,200.1,{'sources':['learned_fall']},[])
        self.assertEqual(len(batch),1);self.assertTrue(batch[0]['newEpisode'])

    def test_server_only_uses_enabled_fall_models_and_invalidates_cache_on_model_change(self):
        import server
        from csi_room import scope
        identity=scope(self.home,'sensor')['id'];model=Mock();model.classes=['empty-room','custom:fall']
        rooms=Mock();rooms.models={identity:model};rooms.model_ids={identity:'revision-A'};rooms.estimate.return_value=self.prediction(100)
        with patch.multiple(server,CSI_ROOMS=rooms,CSI=Mock(),CARE_PREDICTIONS={}):
            self.assertIn('sensor',server.care_predictions(self.home,{},100))
            server.care_predictions(self.home,{},100.1);self.assertEqual(rooms.estimate.call_count,1)
            rooms.model_ids[identity]='revision-B'
            server.care_predictions(self.home,{},100.2);self.assertEqual(rooms.estimate.call_count,2)
            model.classes=['empty-room','walking']
            self.assertEqual(server.care_predictions(self.home,{},100.3),{})


class CareHttpTests(unittest.TestCase):
    def test_settings_require_auth_alignment_and_registered_rooms_and_persist(self):
        from http.client import HTTPConnection
        from http.server import ThreadingHTTPServer
        import threading
        import server
        from database import connection
        with tempfile.TemporaryDirectory() as folder:
            dbpath=Path(folder)/'home.sqlite3'
            with connection(dbpath) as db:
                db.execute('CREATE TABLE config (id INTEGER PRIMARY KEY,value TEXT NOT NULL)')
                db.execute('INSERT INTO config VALUES (1,?)',(json.dumps(home()),))
            auth=Mock();auth.enrolled=True;auth.authenticated.side_effect=lambda cookie:cookie=='allowed'
            nodes=Mock();nodes.snapshot.return_value={}
            class Handler(server.Handler):
                def log_message(self,*args):pass
            with patch.multiple(server,AUTH=auth,DB=dbpath,NODES=nodes,CARE=CareMonitor()):
                http=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=http.serve_forever,daemon=True).start()
                def request(body=None,cookie='allowed',origin=None):
                    client=HTTPConnection('127.0.0.1',http.server_port,timeout=3)
                    headers={'Host':'127.0.0.1:8768','Cookie':cookie,'Content-Type':'application/json'}
                    if origin:headers['Origin']=origin
                    client.request('GET' if body is None else 'POST','/api/care/status' if body is None else '/api/care/settings',None if body is None else json.dumps(body),headers)
                    response=client.getresponse();result=(response.status,json.loads(response.read()));client.close();return result
                try:
                    body={'enabled':True,'axisConfirmed':True,'roomIds':['room']}
                    self.assertEqual(request(cookie='')[0],401)
                    self.assertEqual(request(body,origin='https://other.test')[0],403)
                    self.assertEqual(request({**body,'axisConfirmed':False})[0],400)
                    self.assertEqual(request({**body,'roomIds':['missing']})[0],400)
                    code,saved=request(body);self.assertEqual(code,200);self.assertTrue(saved['houseCare'])
                    self.assertTrue(server.get_config()['rooms'][0]['care'])
                    self.assertFalse(request()[1]['validated_fall_detection'])
                    self.assertEqual(request({**body,'enabled':False})[0],200)
                    self.assertFalse(server.get_config()['houseCare'])
                finally:http.shutdown();http.server_close()


if __name__=='__main__':unittest.main()
