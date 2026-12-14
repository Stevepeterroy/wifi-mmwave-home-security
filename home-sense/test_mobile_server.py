import json
import ssl
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch
import server
from auth import Auth
from mobile_server import create_server, endpoint
from tls_server import DeviceTLSServer

class MobileServerTests(unittest.TestCase):
    def test_disabled_without_explicit_configuration(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(endpoint(folder))
            self.assertIsNone(create_server(folder, server.Handler, None))

    def test_tls_login_authentication_and_host_boundary(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'data/mobile').mkdir(parents=True)
            (root / 'data/mobile/endpoint.json').write_text(json.dumps({'host': '192.168.100.100'}))
            auth = Auth(root / 'account.sqlite3')
            with self.assertRaisesRegex(ValueError, 'password locally'):
                create_server(root, server.Handler, auth)
            auth.setup('test-mobile-password-123')
            tls = root / 'data/device-tls'
            tls.mkdir()
            subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-keyout', str(tls/'server.key'), '-out', str(tls/'server.crt'), '-days', '1', '-subj', '/CN=mobile-test', '-addext', 'subjectAltName=IP:127.0.0.1'], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            # Keep tests isolated on loopback; production binds only the configured LAN IP.
            def local_server(address, handler, context):
                return DeviceTLSServer(('127.0.0.1', 0), handler, context)
            with patch('mobile_server.DeviceTLSServer', side_effect=local_server), patch.object(server, 'AUTH', auth):
                http = create_server(root, server.Handler, auth)
                worker = threading.Thread(target=http.serve_forever, daemon=True);worker.start()
                context = ssl.create_default_context(cafile=str(tls/'server.crt'))
                url = f'https://127.0.0.1:{http.server_port}'
                def request(path, body=None, cookie=None, host='192.168.100.100:8770'):
                    headers={'Host':host}
                    if cookie:headers['Cookie']=cookie
                    if body is not None:headers['Content-Type']='application/json'
                    req=urllib.request.Request(url+path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
                    return urllib.request.urlopen(req, context=context)
                try:
                    self.assertFalse(json.load(request('/api/auth/status'))['authenticated'])
                    with self.assertRaises(urllib.error.HTTPError) as denied:request('/api/state')
                    self.assertEqual(denied.exception.code,401)
                    with self.assertRaises(urllib.error.HTTPError) as feed_denied:request('/api/mobile/events')
                    self.assertEqual(feed_denied.exception.code,401)
                    login=request('/api/auth/login',{'password':'test-mobile-password-123'})
                    cookie=login.headers['Set-Cookie'];self.assertIn('; Secure',cookie);self.assertIn('HttpOnly',cookie)
                    self.assertTrue(json.load(request('/api/auth/status',cookie=cookie))['authenticated'])
                    with patch.object(server, 'get_config', return_value={'events':[{'id':'test-care','source':'live','category':'care','room':'Test room','samples':['not for mobile feed']}] }):
                        feed=json.load(request('/api/mobile/events',cookie=cookie))
                    self.assertEqual(feed['schema'],'haven-mobile-alerts-v1')
                    self.assertEqual([event['id'] for event in feed['events']],['test-care'])
                    self.assertNotIn('samples',feed['events'][0])
                    with self.assertRaises(urllib.error.HTTPError) as bad_host:request('/api/auth/status',host='unexpected.invalid')
                    self.assertEqual(bad_host.exception.code,403)
                finally:http.shutdown();http.server_close();worker.join()
