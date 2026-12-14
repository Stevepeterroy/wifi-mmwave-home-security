import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from server import DeviceHandler

class DeviceKeepAliveTests(unittest.TestCase):
 def test_success_reuses_connection_and_error_closes_it(self):
  class Echo(DeviceHandler):
   def do_POST(self):
    data=self.rfile.read(int(self.headers['Content-Length']))
    return self.reply({'received':json.loads(data)},400 if self.path=='/reject' else 200)
  service=ThreadingHTTPServer(('127.0.0.1',0),Echo)
  thread=threading.Thread(target=service.serve_forever,daemon=True);thread.start()
  client=http.client.HTTPConnection('127.0.0.1',service.server_port,timeout=2)
  try:
   client.request('POST','/echo',json.dumps({'n':1}));response=client.getresponse()
   self.assertEqual(response.version,11);self.assertEqual(json.loads(response.read())['received'],{'n':1})
   socket=client.sock
   client.request('POST','/echo',json.dumps({'n':2}));response=client.getresponse()
   self.assertEqual(json.loads(response.read())['received'],{'n':2});self.assertIs(client.sock,socket)
   client.request('POST','/reject','{}');response=client.getresponse()
   self.assertEqual(response.getheader('Connection'),'close');response.read();self.assertIsNone(client.sock)
  finally:client.close();service.shutdown();service.server_close();thread.join()
