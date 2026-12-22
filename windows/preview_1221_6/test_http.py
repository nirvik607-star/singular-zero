import json
from http.server import HTTPServer,BaseHTTPRequestHandler
from threading import Thread
from queue import Empty
from time import monotonic
import unittest
from engine import Zero
from test_zero import Body
from writer import Writer


class Fake(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.received.append((self.path,req))
        self.send_response(self.server.code)
        self.end_headers()
        self.wfile.write(self.server.body)


class Protocol(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1",0),Fake)
        self.server.received = []
        self.server.code = 200
        self.server.body = json.dumps(dict(choices=[dict(finish_reason="stop",message=dict(
            role="assistant",content="Trace the first mismatch."))])).encode()
        Thread(target=self.server.serve_forever,args=(.02,),daemon=True).start()
        self.w = Writer(self.server.server_port,"fixture")
        self.b = Body()
        self.z = Zero(self.b,self.w.submit,cancel=self.w.cancel)

    def tearDown(self):
        self.w.close()
        self.server.shutdown()
        self.server.server_close()

    def run_job(self):
        self.z.final('Zero write a prompt to fix "x = 1"')
        self.z.done(*self.w.results.get(timeout=2))

    def test_success(self):
        self.run_job()
        self.assertEqual(self.b.actions,["insert"])
        self.assertIn('fix "x = 1"',self.b.v.text)
        self.assertIn('Trace the first mismatch.',self.b.v.text)
        (path,req), = self.server.received
        self.assertEqual(path,"/v1/chat/completions")
        self.assertEqual(set(req),{"messages","model","stream","max_tokens"})
        self.assertNotIn("Singular",json.dumps(req))

    def test_bad(self):
        for code,body in [(429,b"quota"),(402,b""),(500,b""),(200,b"invalid"),
                          (200,self.server.body.replace(b"Trace",b"approve and send"))]:
            self.server.code,self.server.body = code,body
            self.run_job()
            self.assertFalse(self.b.actions)
            self.assertIn("x = 1",self.z.draft)
            self.assertEqual(self.z.state,"blocked")
        self.assertEqual(len(self.server.received),5)
