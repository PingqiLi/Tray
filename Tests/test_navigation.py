"""Offline protocol and HTTP boundary tests; no real account or reset calls."""
import gzip
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


nav = module('navigation', ROOT / 'tools/tray_navigation.py')
access = module('navigation_access', Path(os.environ.get('TEST_PERSONAL_ACCESS_MODULE', ROOT / 'tools/personal-access.py')))
DECLARATION = {'schemaVersion': 1, 'appId': 'local.fixture', 'homeURL': 'https://portal.tail.ts.net/', 'viewportSelectors': ['.workspace']}
PAGE = b'<!doctype html><html><head><title>Fixture</title></head><body><main>fixture</main></body></html>'


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.nav = nav.Navigation(dict(DECLARATION), b'/* fixture navigation */')

    def test_only_fixed_safe_destinations_and_selectors(self):
        for url in ['javascript:alert(1)', '//evil.test/', 'http://public.test/', 'https://user:pass@portal.test/', 'https://portal.test/?return=https://evil.test', 'https://portal.test/#fragment', 'https://portal.test/\\evil', 'https://portal.test/\n']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                nav.validate({**DECLARATION, 'homeURL': url})
        for url in ['http://127.0.0.1:18762/', 'http://localhost:18762/', 'https://portal.example/apps/']:
            nav.validate({**DECLARATION, 'homeURL': url})
        with self.assertRaises(ValueError):
            nav.validate({**DECLARATION, 'viewportSelectors': ['body{display:none}']})

    def test_html_injection_is_idempotent_and_keeps_app_content(self):
        body = self.nav.inject(PAGE)
        self.assertEqual(body.count(nav.MARKER), 1)
        self.assertIn(b'<main>fixture</main>', body)
        self.assertEqual(self.nav.inject(body), body)
        self.assertIn(b'data-tray-home="https://portal.tail.ts.net/"', body)
        self.assertIn(b'href="https://portal.tail.ts.net/"', body)  # works before JS loads
        no_head = b'<html><body class="test">fixture</body></html>'
        self.assertIn(nav.MARKER, self.nav.inject(no_head))
        large = PAGE + b' ' * nav.MAX_HTML
        self.assertEqual(self.nav.inject(large), large)

    def server(self, kind='static'):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        (root / 'index.html').write_bytes(PAGE)
        received = []

        class Upstream(BaseHTTPRequestHandler):
            def do_GET(self):
                received.append(dict(self.headers))
                body = b'{"ok":true}' if self.path.startswith('/api/') else PAGE
                if self.path == '/large': body += b'x' * nav.MAX_HTML
                self.send_response(200)
                self.send_header('Content-Type', 'application/json' if self.path.startswith('/api/') else 'text/html; charset=utf-8')
                self.send_header('Content-Length', str(len(body)))
                self.send_header('Set-Cookie', 'session=fixture; HttpOnly')
                self.send_header('Cache-Control', 'no-store')
                self.send_header('ETag', '"original"')
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *_): pass

        upstream = ThreadingHTTPServer(('127.0.0.1', 0), Upstream)
        cfg = {'kind': kind, 'port': 18765, 'root': str(root), 'origin': 'https://app.tail.ts.net:8443', 'allowedUsers': ['fixture@invalid'], 'upstream': f'http://127.0.0.1:{upstream.server_port}'}
        server = ThreadingHTTPServer(('127.0.0.1', 0), access.handler(cfg, navigation=self.nav))
        for value in [upstream, server]:
            value.daemon_threads = True
            threading.Thread(target=value.serve_forever, daemon=True).start()
            self.addCleanup(value.server_close)
            self.addCleanup(value.shutdown)
        self.addCleanup(temporary.cleanup)

        def request(path='/', method='GET', headers=None):
            conn = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=4)
            conn.request(method, path, headers={'Host': 'app.tail.ts.net:8443', 'Tailscale-User-Login': 'fixture@invalid', **(headers or {})})
            response = conn.getresponse()
            result = response.status, response.read(), {k.lower(): v for k, v in response.getheaders()}
            conn.close()
            return result
        return request, received

    def test_static_deep_links_and_head_get_have_same_representation(self):
        request, _ = self.server()
        status, body, headers = request('/nested/page?returnTo=https://evil.test')
        self.assertEqual(status, 200)
        self.assertIn(nav.MARKER, body)
        self.assertNotIn(b'evil.test', body)
        code, head, metadata = request('/nested/page', method='HEAD')
        self.assertEqual((code, head), (200, b''))
        self.assertEqual(metadata['etag'], headers['etag'])
        self.assertEqual(metadata['content-length'], str(len(body)))
        self.assertEqual(request('/nested/page', headers={'If-None-Match': headers['etag']})[0], 304)

    def test_navigation_asset_has_the_same_authentication_boundary(self):
        request, _ = self.server()
        path = '/__tray/navigation.js'
        code, body, headers = request(path)
        self.assertEqual((code, body), (200, self.nav.javascript))
        for bad in [{'Tailscale-User-Login': ''}, {'Host': 'evil.test'}, {'Origin': 'https://evil.test'}]:
            self.assertEqual(request(path, headers={**bad, 'If-None-Match': headers['etag']})[0], 403)
        self.assertEqual(request(path + '?home=https://evil.test')[0], 400)

    def test_proxy_document_keeps_cookie_and_security_and_ignores_old_validator(self):
        request, received = self.server('proxy')
        code, body, headers = request('/?returnTo=https://evil.test', headers={'If-None-Match': '"original"', 'Accept-Encoding': 'gzip'})
        if headers.get('content-encoding') == 'gzip': body = gzip.decompress(body)
        self.assertEqual(code, 200)
        self.assertIn(nav.MARKER, body)
        self.assertNotIn(b'evil.test', body)
        self.assertEqual(headers['cache-control'], 'no-store')
        self.assertIn('; Secure', headers['set-cookie'])
        self.assertEqual(headers['x-frame-options'], 'DENY')
        self.assertNotIn('If-None-Match', received[0])
        self.assertEqual(received[0]['Accept-Encoding'], 'identity')
        code, body, head = request('/', method='HEAD')
        self.assertEqual((code, body), (200, b''))
        self.assertNotEqual(head['etag'], '"original"')

    def test_proxy_api_and_large_response_remain_unmodified(self):
        request, _ = self.server('proxy')
        self.assertEqual(request('/api/status')[1], b'{"ok":true}')
        code, body, headers = request('/large')
        self.assertEqual(code, 200)
        self.assertEqual(len(body), len(PAGE) + nav.MAX_HTML)
        self.assertNotIn(nav.MARKER, body)
        self.assertEqual(headers['etag'], '"original"')


if __name__ == '__main__': unittest.main()
