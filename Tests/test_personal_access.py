import importlib.util
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('access',ROOT/'tools/personal-access.py')
access=importlib.util.module_from_spec(spec);spec.loader.exec_module(access)

class AccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name).resolve()
        (self.root/'index.html').write_text('personal page')
        self.config={'kind':'static','root':str(self.root),'port':18765,'origin':'https://node.tail.ts.net:8445','allowedUsers':['owner@example.invalid']}
        self.server=ThreadingHTTPServer(('127.0.0.1',0),access.handler(self.config));self.server.daemon_threads=True
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown);self.addCleanup(self.tmp.cleanup)
    def request(self,path='/',headers=None,method='GET',body=None):
        c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        h={'Host':'node.tail.ts.net:8445','Tailscale-User-Login':'owner@example.invalid',**(headers or {})}
        c.request(method,path,body,h);r=c.getresponse();value=(r.status,r.read(),dict(r.getheaders()));c.close();return value
    def test_identity_host_and_origin_are_checked_before_content(self):
        self.assertEqual(self.request()[0],200)
        for h in [{'Tailscale-User-Login':''},{'Tailscale-User-Login':'other@example.invalid'},{'Host':'node.tail.ts.net:8446'},{'Host':'evil.example','X-Forwarded-Host':'node.tail.ts.net:8445'},{'Origin':'https://evil.example'},{'Sec-Fetch-Site':'cross-site'},{'Sec-Fetch-Site':'same-site'}]:
            self.assertEqual(self.request(headers=h)[0],403,h)
        self.assertEqual(self.request(headers={'Origin':self.config['origin']})[0],200)
        nav={'Sec-Fetch-Site':'cross-site','Sec-Fetch-Mode':'navigate','Sec-Fetch-Dest':'document'}
        self.assertEqual(self.request(headers=nav)[0],200)
        self.assertEqual(self.request('/api/status',headers=nav)[0],403)
        self.assertEqual(self.request(method='POST',body='x')[0],403)
        self.assertEqual(self.request(method='POST',body='x',headers={'Origin':self.config['origin']})[0],405)
    def test_paths_links_and_missing_assets_do_not_expose_files(self):
        for path in ['/../secret','/%2e%2e/secret','/%252e%252e/secret','/a%5cb']:
            self.assertEqual(self.request(path)[0],400,path)
        # BaseHTTPRequestHandler normalizes a leading // to / before dispatch.
        # It cannot become an upstream target or external redirect.
        self.assertEqual(self.request('//evil.example/')[0],404)
        with self.assertRaises(ValueError):access.safe_path('//evil.example/')
        (self.root/'secret.txt').symlink_to('/etc/passwd')
        self.assertEqual(self.request('/secret.txt')[0],404)
        self.assertEqual(self.request('/missing.js')[0],404)
        (self.root/'.env').write_text('PRIVATE')
        self.assertEqual(self.request('/.env')[0],404)
        self.assertEqual(self.request('/trip/example')[0],200)
    def test_pool_whitelist_and_assets_are_separate(self):
        state={'accounts':{'private-email':{'label':'private email','reset_identity':'SECRET','error':'SECRET','updated_at':123,'decision':{'status':'active','reason':'SECRET'},'windows':[{'used_percent':20,'reset_at':500,'limit_window_seconds':18000,'token':'SECRET'}]}},'heartbeat_at':123,'oauth':'SECRET'}
        (self.root/'status.json').write_text(json.dumps(state))
        safe=access.pool_snapshot(self.root)
        self.assertNotIn('SECRET',json.dumps(safe));self.assertNotIn('private',json.dumps(safe));self.assertEqual(safe['accounts'][0]['windows'][0]['remaining'],80)
        with self.assertRaises(ValueError):access.validate({**self.config,'kind':'pool','assets':str(self.root)})
    def test_portal_status_requires_identity_and_same_origin_and_fixed_targets(self):
        status=Mock(return_value={'apps':[{'id':'local.fixture','state':'online'}]})
        self.assertEqual(self.request('/api/apps/status')[0],404)
        self.server.RequestHandlerClass=access.handler(self.config,portal_status=status)
        for headers in [{'Tailscale-User-Login':''},{'Origin':'https://evil.example'}, {'Sec-Fetch-Site':'same-site'}]:
            self.assertEqual(self.request('/api/apps/status',headers=headers)[0],403)
        status.assert_not_called()
        self.assertEqual(self.request('/api/apps/status?url=http://other')[0],400)
        status.assert_not_called()
        code,body,_=self.request('/api/apps/status')
        self.assertEqual(code,200);self.assertEqual(json.loads(body)['apps'][0]['state'],'online')
        self.assertEqual(self.request('/api/apps/status',method='HEAD')[1],b'')
        self.assertEqual(self.request('/api/apps/status',method='POST',headers={'Origin':self.config['origin']})[0],405)
    def test_proxy_preserves_csrf_boundary_and_streams(self):
        received={}
        class Upstream(BaseHTTPRequestHandler):
            def do_POST(s):
                received.update(host=s.headers['Host'],origin=s.headers.get('Origin'),body=s.rfile.read(int(s.headers['Content-Length'])))
                s.send_response(200);s.send_header('Content-Length','3');s.send_header('Set-Cookie','session=value; HttpOnly; SameSite=Strict');s.end_headers();s.wfile.write(b'ok!')
            def log_message(s,*_):pass
        upstream=ThreadingHTTPServer(('127.0.0.1',0),Upstream)
        self.addCleanup(upstream.server_close);self.addCleanup(upstream.shutdown)
        threading.Thread(target=upstream.serve_forever,daemon=True).start()
        cfg={**self.config,'kind':'proxy','upstream':f'http://127.0.0.1:{upstream.server_port}','upstreamOrigin':'http://127.0.0.1:8787'}
        self.server.RequestHandlerClass=access.handler(cfg)
        body=b'x'*200000
        code,data,headers=self.request('/api/write',method='POST',body=body,headers={'Origin':cfg['origin']})
        self.assertEqual((code,data),(200,b'ok!'));self.assertEqual(received,{'host':'127.0.0.1:8787','origin':'http://127.0.0.1:8787','body':body});self.assertIn('Secure',headers['Set-Cookie'])
        received.clear();self.assertEqual(self.request('/api/write',method='POST',body=b'x',headers={'Origin':'https://evil.example'})[0],403);self.assertEqual(received,{})
    def test_config_rejects_arbitrary_upstreams_and_missing_users(self):
        for u in ['https://example.com','http://example.com','http://192.168.0.2','http://127.0.0.1/path']:
            with self.assertRaises(ValueError):access.validate({**self.config,'kind':'proxy','upstream':u})
        with self.assertRaises(ValueError):access.validate({**self.config,'allowedUsers':[]})
        for u in ['http://node.tail.ts.net','https://evil.example','https://node.tail.ts.net/','https://node.tail.ts.net:99999']:
            with self.assertRaises(ValueError):access.origin(u)
    def test_deployment_modes_reject_funnel_and_unsupported_default(self):
        mode={'supported':True,'dataScope':'browser independent','authentication':'owner','origin':self.config['origin'],'host':'node.tail.ts.net','transport':'tailscale-serve','authorization':'owner-login','funnel':False,'runtimeKind':'static','operationsDocument':'docs/personal.md'}
        spec={'schemaVersion':1,'appId':'local.fixture','defaultMode':'personal','modes':{'local':{'supported':True,'dataScope':'local','authentication':'loopback'},'personal':mode,'public':{'supported':False,'dataScope':'closed','authentication':'unavailable','reason':'not implemented'}}}
        p=self.root/'tray-deployment.json'
        p.write_text(json.dumps(spec));self.assertEqual(access.deployment_check(p)['defaultMode'],'personal')
        mode['funnel']=True;p.write_text(json.dumps(spec))
        with self.assertRaises(ValueError):access.deployment_check(p)
        mode['funnel']=False;spec['defaultMode']='public';p.write_text(json.dumps(spec))
        with self.assertRaises(ValueError):access.deployment_check(p)

if __name__=='__main__':unittest.main()
