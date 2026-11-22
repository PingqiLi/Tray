#!/usr/bin/env python3
"""Run status probes against a local fixture; never contact registered apps."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
import plistlib
import shutil
import tempfile
import threading
import time
from urllib.parse import urlsplit

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.respond()

    def do_GET(self):
        self.respond()

    def respond(self):
        route = urlsplit(self.path).path.strip('/')
        if route == 'disconnect':
            self.connection.close()
            self.close_connection = True
            return
        if route == 'slow':
            time.sleep(2)
        if route == 'redirect':
            self.send_response(302)
            self.send_header('Location', '/ok')
            self.end_headers()
            return
        if self.command == 'HEAD' and route in ('head-not-allowed', 'fallback-missing', 'large'):
            code = 405
        elif self.command == 'HEAD' and route == 'head-not-implemented':
            code = 501
        else:
            code = {'auth': 401, 'forbidden': 403, 'missing': 404,
                    'fallback-missing': 404, 'server-error': 503}.get(route, 200)
        self.send_response(code)
        self.send_header('Content-Length', '100000000' if route == 'large' else '0')
        self.end_headers()
        # No large body is sent: the probe must finish after reading headers.
        if route == 'large' and self.command == 'GET':
            self.wfile.write(b'x' * 1024)
            self.wfile.flush()
            time.sleep(1)

root = Path(__file__).resolve().parents[1]
server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    subprocess.run([str(root / 'build/check/TrayStatusChecks'),
                    f'http://127.0.0.1:{server.server_port}/'], check=True, timeout=20)
    # A command-line Swift binary does not enforce the app bundle's ATS policy.
    # Exercise the actual plist too, using a local HTTP proxy fixture so this
    # regression test never depends on (or connects to) a production service.
    with tempfile.TemporaryDirectory(prefix='tray-status-') as folder:
        bundle = Path(folder) / 'TrayStatusChecks.app' / 'Contents'
        (bundle / 'MacOS').mkdir(parents=True)
        executable = bundle / 'MacOS' / 'TrayStatusChecks'
        shutil.copy2(root / 'build/check/TrayStatusChecks', executable)
        with (root / 'Config/Tray-Info.plist').open('rb') as stream:
            info = plistlib.load(stream)
        info.update(CFBundleExecutable='TrayStatusChecks', CFBundleIdentifier='local.tray.status-checks')
        info.setdefault('NSAppTransportSecurity', {})['NSExceptionDomains'] = {
            '100.64.0.77': {'NSExceptionAllowsInsecureHTTPLoads': True}
        }
        with (bundle / 'Info.plist').open('wb') as stream:
            plistlib.dump(info, stream)
        subprocess.run([str(executable), f'http://100.64.0.77:{server.server_port}/',
                        str(server.server_port)], check=True, timeout=20)
        # Prove that the same fixture cannot hide the original packaging bug.
        info['NSAppTransportSecurity'].pop('NSExceptionDomains')
        info['NSAppTransportSecurity']['NSAllowsArbitraryLoads'] = True
        with (bundle / 'Info.plist').open('wb') as stream:
            plistlib.dump(info, stream)
        subprocess.run([str(executable), f'http://100.64.0.77:{server.server_port}/',
                        str(server.server_port), '--expect-ats-blocked'], check=True, timeout=20)
finally:
    server.shutdown()
    server.server_close()
