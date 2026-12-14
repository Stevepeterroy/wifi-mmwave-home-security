import tempfile,unittest,base64
from pathlib import Path
from cryptography.hazmat.primitives.serialization import load_pem_private_key,Encoding,PublicFormat
from configure_push import generate,load_environment
class KeyTests(unittest.TestCase):
 def test_saved_keys_restore_without_rotation_or_overriding_deployment(self):
  with tempfile.TemporaryDirectory() as folder:
   files=generate(folder,'mailto:fixture@example.test');before=files[0].read_bytes();env={}
   self.assertTrue(load_environment(folder,env))
   self.assertEqual(env['HAVEN_VAPID_PRIVATE_KEY'],str(files[0].resolve()))
   self.assertEqual(env['HAVEN_VAPID_PUBLIC_KEY'],files[1].read_text())
   self.assertTrue(load_environment(folder,env));self.assertEqual(before,files[0].read_bytes())
   explicit={'HAVEN_VAPID_PRIVATE_KEY':'deployment-key'}
   self.assertFalse(load_environment(folder,explicit));self.assertEqual(explicit,{'HAVEN_VAPID_PRIVATE_KEY':'deployment-key'})
 def test_missing_or_mismatched_saved_keys_are_not_loaded(self):
  with tempfile.TemporaryDirectory() as folder:
   env={};self.assertFalse(load_environment(folder,env));self.assertEqual(env,{})
   files=generate(folder,'mailto:fixture@example.test');files[1].write_text('mismatch')
   with self.assertRaises(ValueError):load_environment(folder,env)
   self.assertEqual(env,{})
 def test_matching_public_key_and_no_overwrite(self):
  with tempfile.TemporaryDirectory() as folder:
   files=generate(folder,'mailto:fixture@example.test');key=load_pem_private_key(files[0].read_bytes(),password=None);public=files[1].read_bytes()
   self.assertEqual(base64.urlsafe_b64decode(public+b'='*(-len(public)%4)),key.public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint));self.assertEqual(files[0].stat().st_mode&0o777,0o600)
   before=files[0].read_bytes()
   with self.assertRaises(ValueError):generate(folder,'mailto:other@example.test')
   self.assertEqual(files[0].read_bytes(),before)
 def test_requires_contact_uri(self):
  with tempfile.TemporaryDirectory() as folder:
   with self.assertRaises(ValueError):generate(folder,'not-a-contact')
   self.assertEqual(list(Path(folder).iterdir()),[])
if __name__=='__main__':unittest.main()
