import unittest
from nodes import NodeRegistry

class RadarCommandRetryTests(unittest.TestCase):
 def setUp(self):
  self.node=NodeRegistry().get('fixture');self.reader=self.node.EspReader('wifi:test',transport=object());self.reader.receive=lambda seconds:''
 def simulate(self,replies):
  self.calls=[];answers=iter(replies)
  def once(command,expected=None,seconds=1.1):
   self.calls.append(command);answer=next(answers)
   if isinstance(answer,Exception):raise answer
   return answer
  self.reader.command_once=once
 def test_rejects_success_after_malformed_echo_and_retries_query(self):
  self.simulate(['[RADAR] mmwc vrsion\n[RADAR] <Success 0>', '[RADAR] \x1b[1;32muart:~$ \x1b[mmmwc version\n[RADAR] MMW version:V4.130.4.2\n[RADAR] <Success 0>'])
  self.assertEqual(self.reader.verify(),'V4.130.4.2');self.assertEqual(len(self.calls),2)
 def test_host_tx_line_is_not_a_radar_acknowledgement(self):
  self.simulate(['[TX] mmwc range 10000 40\n[RADAR] <Success 0>']*3)
  with self.assertRaisesRegex(RuntimeError,'echo mismatch'):self.reader.command('mmwc range 10000 40','<Success 0>')
  self.assertEqual(len(self.calls),3)
 def test_start_is_never_replayed_after_missing_or_corrupted_reply(self):
  self.simulate([RuntimeError('lost reply')])
  with self.assertRaises(RuntimeError):self.reader.command('mmwc start','<Success 0>')
  self.assertEqual(self.calls,['mmwc start'])
  self.simulate(['[RADAR] mmwc stat\n[RADAR] <Success 0>'])
  with self.assertRaisesRegex(RuntimeError,'echo mismatch'):self.reader.command('mmwc start','<Success 0>')
  self.assertEqual(len(self.calls),1)
 def test_stop_retry_is_bounded_and_transport_errors_are_not_retried(self):
  self.simulate([RuntimeError('no ack')]*3)
  with self.assertRaises(RuntimeError):self.reader.command('mmwc stop','<Success 0>')
  self.assertEqual(len(self.calls),3)
  self.simulate([OSError('transport closed')])
  with self.assertRaises(OSError):self.reader.command('mmwc stop','<Success 0>')
  self.assertEqual(len(self.calls),1)

 def test_disconnect_cancels_further_retries(self):
  self.reader.close_requested.set();self.simulate([RuntimeError('cancelled')])
  with self.assertRaises(RuntimeError):self.reader.command('mmwc stop','<Success 0>')
  self.assertEqual(len(self.calls),1)
