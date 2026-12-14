import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
import importlib.util

from csi_room import RoomCsiSetup, FEATURE_NAMES, FEATURE_VERSION, features, scope, windows


HOME = {'modules':[{'id':'sensor','roomId':'room','x':1,'z':1,'height':1,'yaw':0}],
        'rooms':[{'id':'room','x':0,'z':0,'width':4,'depth':4}], 'routers':[]}


def samples(start=1, count=40, boot='boot', channel=6, now=1000, motion=False):
    out = []
    for seq in range(start,start+count):
        iq = [0]*4
        for i in range(62):
            iq += [30+int(8*math.sin(seq*.7+i*.4)) if motion else 30+i%4, 10+i%3]
        out.append({'sequence':seq,'boot':boot,'channel':channel,'device_ms':seq*50,
                    'received_at':now,'age_ms':0,'rssi':-45,'iq':iq,'first_word_invalid':True})
    return out


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)/'rooms.sqlite3'
        self.now = 1000
        self.service = RoomCsiSetup(self.path, lambda:self.now)

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, label='empty-room', participant='p1'):
        self.service.start(HOME,'sensor',samples(now=self.now),
            {'label':label,'participantId':participant,'confirmedObserved':True})

    def finish(self, motion=False):
        self.now += 31
        return self.service.finish(HOME,'sensor',samples(start=41,count=620,now=self.now,motion=motion))

    def test_features_exclude_invalid_iq_and_detect_dynamics(self):
        quiet = samples()
        moved = samples(motion=True)
        a = features(quiet); b = features(moved)
        self.assertEqual(len(a),262)
        self.assertEqual(len(FEATURE_NAMES),262)
        for s in quiet:s['iq'][:4]=[127,-128,127,-128]
        self.assertEqual(a,features(quiet))
        self.assertAlmostEqual(a[250],0)
        self.assertGreater(b[250],a[250])
        self.assertAlmostEqual(sum(b[-5:-1]),1)
        self.assertAlmostEqual(b[-1],20)

    def test_quality_rejects_missing_packets_reboot_and_channel_change(self):
        data = samples()
        for invalid in (data[:20]+data[21:], data[:20]+samples(21,20,boot='new'), data[:20]+samples(21,20,channel=11)):
            with self.assertRaises(ValueError):features(invalid)
        for s in data:s['iq']=[0]*128
        with self.assertRaises(ValueError):features(data)

    def test_csi_only_capture_persists_raw_features_and_provenance(self):
        self.start(); result = self.finish()
        self.assertEqual(result['windows'],15)
        restarted = RoomCsiSetup(self.path,lambda:self.now)
        exported = restarted.export(HOME,'sensor')
        self.assertEqual(len(exported['recordings']),1)
        r = exported['recordings'][0]
        self.assertEqual(r['samples'][0]['sequence'],41)
        self.assertEqual(r['samples'][-1]['sequence'],640)
        self.assertEqual(r['label'],'empty-room')
        self.assertFalse(exported['activity_classifier_enabled'])
        self.assertTrue(restarted.status(HOME,'sensor',samples(now=self.now))['baseline_recorded'])

    def test_short_stale_and_overwritten_captures_cannot_save(self):
        self.start()
        with self.assertRaisesRegex(ValueError,'31 seconds'):self.service.finish(HOME,'sensor',samples())
        self.now += 31
        with self.assertRaisesRegex(ValueError,'stale'):self.service.finish(HOME,'sensor',samples())
        with self.assertRaisesRegex(ValueError,'beginning'):self.service.finish(HOME,'sensor',samples(80,600,now=self.now))
        self.assertFalse(self.service.recordings(scope(HOME,'sensor')))

    def test_placement_and_channel_changes_rejected(self):
        self.start();self.now+=31
        changed=copy.deepcopy(HOME);changed['modules'][0]['x']=2
        with self.assertRaisesRegex(ValueError,'placement changed'):
            self.service.finish(changed,'sensor',samples(41,620,now=self.now))
        with self.assertRaisesRegex(ValueError,'channel changed'):
            self.service.finish(HOME,'sensor',samples(41,620,channel=11,now=self.now))
        self.assertEqual(self.service.status(changed,'sensor',samples(now=self.now))['recordings'],[])

    def test_mostly_discontinuous_recording_rejected(self):
        self.start();self.now+=31
        data=samples(41,620,now=self.now)
        data=[s for s in data if s['sequence']%7]
        with self.assertRaisesRegex(ValueError,'continuous windows'):
            self.service.finish(HOME,'sensor',data)

    def test_operator_confirmation_and_valid_room_required(self):
        with self.assertRaisesRegex(ValueError,'Confirm'):
            self.service.start(HOME,'sensor',samples(),{'label':'walking','participantId':'p1'})
        with self.assertRaisesRegex(ValueError,'Assign'):
            self.service.start({'modules':[]},'sensor',samples(),{})

    def test_expired_capture_does_not_block_new_one(self):
        self.start();self.now+=121
        self.assertIsNone(self.service.status(HOME,'sensor',samples(now=self.now))['capture'])
        self.start()
        self.service.cancel('sensor')
        self.assertIsNone(self.service.status(HOME,'sensor',samples(now=self.now))['capture'])

    def test_custom_activity_is_saved_and_listed_for_repeat_captures(self):
        self.start('custom:opening a door');self.finish(motion=True)
        status=self.service.status(HOME,'sensor',samples(now=self.now))
        self.assertIn('custom:opening a door',status['labels'])
        self.assertEqual(status['counts']['custom:opening a door'],1)
        with self.assertRaises(ValueError):self.start('custom:')
        with self.assertRaises(ValueError):self.start('custom:invalid\nlabel')

    @unittest.skipUnless(importlib.util.find_spec('sklearn'), 'Install requirements-ml.txt for training tests')
    def test_training_and_csi_only_inference_end_to_end(self):
        from train_csi_room import run
        for participant in ('p1','p2','p3'):
            for label in ('empty-room','custom:opening a door'):
                self.start(label,participant);self.finish(motion=label!='empty-room')
        bundle = Path(self.tmp.name)/'bundle.json'
        bundle.write_text(json.dumps(self.service.export(HOME,'sensor')))
        model_path = Path(self.tmp.name)/'model.json'
        with self.assertRaisesRegex(ValueError,'disjoint'):
            run(bundle,model_path,['p1'],['p1'],['p3'])
        evaluation = run(bundle,model_path,['p1'],['p2'],['p3'])
        self.assertEqual(evaluation['test']['windows'],30)
        value=json.loads(model_path.read_text())
        self.service.install(HOME,'sensor',value)
        estimate = self.service.estimate(scope(HOME,'sensor'),samples(now=self.now,motion=True))
        self.assertTrue(estimate['enabled'])
        self.assertEqual(estimate['label'],'custom:opening a door')
        self.assertEqual(self.service.estimate(scope(HOME,'sensor'),samples(channel=11,now=self.now))['status'],'channel_changed_retrain_required')
        restarted = RoomCsiSetup(self.path,lambda:self.now)
        self.assertTrue(restarted.status(HOME,'sensor',samples(now=self.now))['activity_classifier_enabled'])
        different = copy.deepcopy(HOME);different['modules'][0]['yaw']=90
        with self.assertRaisesRegex(ValueError,'exact room'):
            self.service.install(different,'sensor',value)
        value['evaluation']['split_participants']['test']=['p1']
        with self.assertRaisesRegex(ValueError,'overlap'):
            self.service.install(HOME,'sensor',value)
        restarted.disable(HOME,'sensor')
        self.assertFalse(restarted.estimate(scope(HOME,'sensor'),samples(now=self.now))['enabled'])
        self.assertEqual(len(restarted.export(HOME,'sensor')['recordings']),6)
        # Exercise the same background training and explicit enable actions used by Setup.
        import time
        restarted.train(HOME,'sensor',{'train':['p1'],'validation':['p2'],'test':['p3']})
        deadline=time.monotonic()+30
        while restarted.training[scope(HOME,'sensor')['id']]['status']=='running' and time.monotonic()<deadline:
            time.sleep(.05)
        self.assertEqual(restarted.training[scope(HOME,'sensor')['id']]['status'],'ready')
        self.assertTrue(restarted.enable_trained(HOME,'sensor')['installed'])



if __name__=='__main__':unittest.main()
