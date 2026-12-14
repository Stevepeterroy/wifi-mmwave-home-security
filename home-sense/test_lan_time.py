import hashlib,hmac,tempfile,unittest
from pathlib import Path
from lan_time import reply,load_key

class LanTimeTests(unittest.TestCase):
 def test_rotated_key_is_used_by_existing_callable_without_restarting_listener(self):
  state={'key':'11'*32};packet=b'HT1'+b'12345678'
  first=reply(packet,lambda:state['key'],1700000000)
  state['key']='22'*32
  second=reply(packet,lambda:state['key'],1700000000)
  self.assertNotEqual(first,second)
  self.assertEqual(first[:19],second[:19])
  self.assertTrue(hmac.compare_digest(second[19:],hmac.new(bytes.fromhex(state['key']),second[:19],hashlib.sha256).digest()))
 def test_invalid_packets_and_keys_cannot_produce_signed_time(self):
  self.assertIsNone(reply(b'bad','11'*32))
  with self.assertRaises(ValueError):reply(b'HT1'+bytes(8),'11')
 def test_saved_key_loading_ignores_other_environment_fields(self):
  with tempfile.TemporaryDirectory() as folder:
   p=Path(folder)/'host.env';p.write_text('HAVEN_ALLOWED_HOSTS=192.168.1.1:8769\nHAVEN_LOCAL_TIME_KEY='+'ab'*32+'\n')
   self.assertEqual(load_key(p),'ab'*32)
   p.write_text('HAVEN_LOCAL_TIME_KEY=invalid\n')
   with self.assertRaises(ValueError):load_key(p)

if __name__=='__main__':unittest.main()
