import unittest
from nodes import NodeRegistry

class ScanLifecycleTests(unittest.TestCase):
 def setUp(self):
  self.node=NodeRegistry().get('fixture')
  self.reader=self.node.EspReader('wifi:fixture',transport=object())
  self.reader.verify=lambda:'V4.130.4.2'
  self.sent=[]
  def command(value,expected=None,seconds=1.1):
   self.sent.append(value);return expected or ''
  self.reader.command=command
 def test_repeated_finite_scans_reuse_configuration_but_keep_safety_commands(self):
  self.reader.scan()
  self.assertIn('mmwc data 3dpoints',self.sent)
  self.reader.stop_scan();self.sent.clear()
  self.reader.scan()
  self.assertEqual(self.sent,['CONFIRM_VERSION','mmwc stop','mmwc report points 100','CAPTURE_RESET','mmwc start'])
  self.assertTrue(self.node.STATE['scan_running'])
  self.assertIsNotNone(self.reader.deadline)
 def test_failed_configuration_requires_full_setup_again(self):
  original=self.reader.command
  def fail(value,*args,**kwargs):
   if value=='mmwc data 3dpoints':raise RuntimeError('missing acknowledgement')
   return original(value,*args,**kwargs)
  self.reader.command=fail
  with self.assertRaises(RuntimeError):self.reader.scan()
  self.assertFalse(self.reader.scan_configured)
  self.reader.command=original;self.sent.clear();self.reader.scan()
  self.assertIn('mmwc mode 1 2',self.sent)
 def test_missing_stop_acknowledgement_blocks_new_scan_and_invalidates_cache(self):
  self.reader.scan()
  self.reader.command=lambda *args,**kwargs:(_ for _ in ()).throw(RuntimeError('stop timeout'))
  self.reader.stop_scan()
  self.assertFalse(self.reader.scan_configured)
  self.assertFalse(self.node.STATE['stop_acknowledged'])
  self.reader.command=lambda *args,**kwargs:''
  with self.assertRaisesRegex(RuntimeError,'unacknowledged stop'):self.reader.scan()
 def test_new_connection_never_inherits_configuration(self):
  self.reader.scan()
  self.assertFalse(self.node.EspReader('wifi:new',transport=object()).scan_configured)

 def test_failure_evidence_survives_later_status_updates(self):
  self.node.set_state(logs=['[TX] mmwc range 10000 40','[RADAR] malformed command'])
  self.reader.command=lambda *args,**kwargs:(_ for _ in ()).throw(RuntimeError('missing acknowledgement'))
  with self.assertRaises(RuntimeError):self.reader.scan()
  evidence=self.node.STATE['scan_error_logs']
  for i in range(100):self.reader.handle('[STATUS ms=%d] control_bytes=3' % i)
  self.assertEqual(self.node.STATE['scan_error_logs'],evidence)
  self.assertIn('[RADAR] malformed command',evidence)
