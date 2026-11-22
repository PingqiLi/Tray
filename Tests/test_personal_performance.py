"""Offline HTTP tests for every app's private static-resource optimization."""
import gzip
import http.client
import importlib.util
import os
from pathlib import Path
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODULE = Path(os.environ.get('TEST_PERSONAL_ACCESS_MODULE',
                            Path(__file__).resolve().parents[1] / 'tools/personal-access.py'))
spec = importlib.util.spec_from_file_location('performance_access', MODULE)
access = importlib.util.module_from_spec(spec)
spec.loader.exec_module(access)
BODY = b'const example = "static fixture";\n' * 200


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'assets').mkdir()
        (self.root / 'api').mkdir()
        (self.root / 'index.html').write_bytes(b'<html>static page</html>' * 100)
        (self.root / 'app.js').write_bytes(BODY)
        (self.root / 'assets/main-abcdefgh.js').write_bytes(BODY)
        (self.root / 'api/fixture.json').write_text('{"private":true}')
        self.cfg = {'kind': 'static', 'root': str(self.root), 'port': 18765,
                    'origin': 'https://node.tail.ts.net:8443', 'allowedUsers': ['fixture@invalid']}
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), access.handler(self.cfg))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.upstream_requests = []

    def request(self, path='/app.js', method='GET', headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        h = {'Host': 'node.tail.ts.net:8443', 'Tailscale-User-Login': 'fixture@invalid',
             **(headers or {})}
        c.request(method, path, headers=h)
        response = c.getresponse()
        result = response.status, response.read(), {k.lower(): v for k, v in response.getheaders()}
        c.close()
        return result

    def proxy(self):
        received = self.upstream_requests

        class Upstream(BaseHTTPRequestHandler):
            def do_GET(self):
                received.append((self.path, dict(self.headers)))
                status, body = 200, BODY
                if 'missing' in self.path:
                    status, body = 404, b'not found'
                elif 'large' in self.path:
                    body = b'x' * (access.MAX_STATIC_OPTIMIZE + 1)
                elif 'encoded' in self.path:
                    body = gzip.compress(BODY)
                elif 'range' in self.path:
                    status, body = 206, BODY[:10]
                self.send_response(status)
                self.send_header('Content-Type', 'text/html' if 'html' in self.path else 'application/javascript')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('ETag', '"upstream"')
                self.send_header('Cache-Control', 'no-store' if 'private' in self.path
                                 or self.path.startswith('/api/') else 'public, max-age=0')
                self.send_header('Vary', 'Cookie' if 'varycookie' in self.path else 'Origin')
                if 'cookie' in self.path:
                    self.send_header('Set-Cookie', 'fixture=1; HttpOnly')
                if 'encoded' in self.path:
                    self.send_header('Content-Encoding', 'gzip')
                if 'range' in self.path:
                    self.send_header('Content-Range', f'bytes 0-9/{len(BODY)}')
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        upstream = ThreadingHTTPServer(('127.0.0.1', 0), Upstream)
        upstream.daemon_threads = True
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        self.addCleanup(upstream.server_close)
        self.addCleanup(upstream.shutdown)
        self.server.RequestHandlerClass = access.handler({**self.cfg, 'kind': 'proxy',
            'upstream': f'http://127.0.0.1:{upstream.server_port}'})

    def test_static_compression_and_head_metadata(self):
        status, body, headers = self.request(headers={'Accept-Encoding': 'br, gzip'})
        self.assertEqual(status, 200)
        self.assertEqual(gzip.decompress(body), BODY)
        self.assertEqual(int(headers['content-length']), len(body))
        self.assertEqual(headers['cache-control'], 'private, no-cache')
        self.assertIn('Accept-Encoding', headers['vary'])
        code, head_body, head = self.request(method='HEAD', headers={'Accept-Encoding': 'gzip'})
        self.assertEqual((code, head_body), (200, b''))
        self.assertEqual(head['etag'], headers['etag'])
        self.assertEqual(head['content-length'], headers['content-length'])

    def test_negotiation_and_representation_specific_conditional_request(self):
        _, raw, identity = self.request(headers={'Accept-Encoding': 'gzip;q=0, *;q=1'})
        self.assertEqual(raw, BODY)
        self.assertNotIn('content-encoding', identity)
        _, _, zipped = self.request(headers={'Accept-Encoding': 'gzip'})
        self.assertNotEqual(identity['etag'], zipped['etag'])
        code, body, headers = self.request(headers={'Accept-Encoding': 'gzip',
            'If-None-Match': 'W/' + zipped['etag']})
        self.assertEqual((code, body), (304, b''))
        self.assertEqual(headers['etag'], zipped['etag'])
        self.assertEqual(self.request(headers={'If-None-Match': zipped['etag']})[0], 200)
        for value in ['gzip;q=invalid', 'gzip;q=2', 'gzip;q=0']:
            self.assertNotIn('content-encoding', self.request(headers={'Accept-Encoding': value})[2])

    def test_cache_and_authorization_boundaries(self):
        code, _, headers = self.request('/assets/main-abcdefgh.js')
        self.assertEqual(code, 200)
        self.assertEqual(headers['cache-control'], 'private, max-age=31536000, immutable')
        for extra in [{'Tailscale-User-Login': ''}, {'Origin': 'https://evil.invalid'}]:
            code, _, denied = self.request('/assets/main-abcdefgh.js', headers={
                **extra, 'If-None-Match': headers['etag'], 'Accept-Encoding': 'gzip'})
            self.assertEqual(code, 403)
            self.assertEqual(denied['cache-control'], 'no-store')
            self.assertNotIn('content-encoding', denied)
        for path in ['/api/fixture.json', '/missing.js']:
            _, _, dynamic = self.request(path, headers={'Accept-Encoding': 'gzip'})
            self.assertEqual(dynamic['cache-control'], 'no-store')
            self.assertNotIn('etag', dynamic)

    def test_html_revalidates_after_an_update(self):
        _, _, before = self.request('/')
        self.assertEqual(before['cache-control'], 'private, no-cache')
        (self.root / 'index.html').write_bytes(b'updated page')
        code, body, after = self.request('/', headers={'If-None-Match': before['etag']})
        self.assertEqual((code, body), (200, b'updated page'))
        self.assertNotEqual(before['etag'], after['etag'])

    def test_proxy_compression_conditional_and_head(self):
        self.proxy()
        path = '/assets/main-abcdefgh.js'
        code, body, headers = self.request(path, headers={'Accept-Encoding': 'gzip'})
        self.assertEqual(code, 200)
        self.assertEqual(gzip.decompress(body), BODY)
        self.assertEqual(headers['cache-control'], 'private, max-age=31536000, immutable')
        self.assertEqual(set(headers['vary'].split(', ')), {'Origin', 'Accept-Encoding'})
        self.assertEqual(self.upstream_requests[-1][1]['Accept-Encoding'], 'identity')
        code, body, repeated = self.request(path, headers={'Accept-Encoding': 'gzip',
            'If-None-Match': headers['etag'], 'If-Modified-Since': 'yesterday'})
        self.assertEqual((code, body), (304, b''))
        self.assertNotIn('If-None-Match', self.upstream_requests[-1][1])
        self.assertNotIn('If-Modified-Since', self.upstream_requests[-1][1])
        code, body, head = self.request(path, method='HEAD', headers={'Accept-Encoding': 'gzip'})
        self.assertEqual((code, body), (200, b''))
        self.assertEqual(head['content-length'], headers['content-length'])

    def test_proxy_keeps_streams_sensitive_and_encoded_responses_unchanged(self):
        self.proxy()
        for path in ['/api/fixture.js', '/assets/private-abcdefgh.js',
                     '/assets/cookie-abcdefgh.js', '/assets/missing-abcdefgh.js',
                     '/assets/large-abcdefgh.js', '/assets/range-abcdefgh.js',
                     '/assets/html-abcdefgh.js', '/assets/varycookie-abcdefgh.js',
                     '/assets/main-abcdefgh.js?dynamic=1']:
            _, _, headers = self.request(path, headers={'Accept-Encoding': 'gzip'})
            self.assertNotIn('content-encoding', headers, path)
            self.assertEqual(headers['etag'], '"upstream"', path)
        _, body, headers = self.request('/assets/encoded-abcdefgh.js', headers={'Accept-Encoding': 'gzip'})
        self.assertEqual(gzip.decompress(body), BODY)
        self.assertEqual(headers['etag'], '"upstream"')
        for extra in [{'Range': 'bytes=0-9'}, {'Authorization': 'Bearer fixture'}]:
            _, _, headers = self.request('/assets/main-abcdefgh.js', headers=extra)
            self.assertEqual(headers['etag'], '"upstream"')


if __name__ == '__main__':
    unittest.main()
