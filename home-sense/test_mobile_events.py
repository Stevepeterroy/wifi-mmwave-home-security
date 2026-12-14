import unittest
from mobile_events import alert_feed

class MobileEventTests(unittest.TestCase):
    def test_feed_excludes_replay_reviewed_and_raw_sensor_data(self):
        home={'events':[
            {'id':'care','source':'live','category':'care','room':'Hall','at':'now','samples':[{'secret':'raw'}],'careEvidence':{'private':True}},
            {'id':'away','source':'live','room':'Entry'},
            {'id':'replay','source':'recorded'},
            {'id':'reviewed','source':'live','acknowledged':True},
        ]}
        value=alert_feed(home)
        self.assertEqual(value['schema'],'haven-mobile-alerts-v1')
        self.assertEqual([e['id'] for e in value['events']],['care','away'])
        self.assertEqual(set(value['events'][0]),{'id','category','room','at'})
        self.assertEqual(value['events'][0]['category'],'care')
        self.assertEqual(value['events'][1]['category'],'away')
    def test_bounded_feed(self):
        value=alert_feed({'events':[{'id':str(n),'source':'live','room':'x'*1000} for n in range(500)]})
        self.assertEqual(len(value['events']),200)
        self.assertEqual(len(value['events'][0]['room']),100)

    def test_unicode_room_names_remain_within_native_response_budget(self):
        import json
        value=alert_feed({'events':[{'id':str(n)+'അ'*90,'source':'live','room':'അ'*100,'at':'അ'*100} for n in range(200)]})
        self.assertLess(len(json.dumps(value).encode('utf-8')),65536)
        self.assertGreater(len(value['events']),0)
