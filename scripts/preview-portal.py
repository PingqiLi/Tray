#!/usr/bin/env python3
"""Local visual preview only. Production always uses the authenticated adapter."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
PORT=int(os.environ.get('TRAY_PREVIEW_PORT','28880'))
spec=importlib.util.spec_from_file_location('portal_status', ROOT/'tools/portal_status.py')
portal=importlib.util.module_from_spec(spec);spec.loader.exec_module(portal)
monitor=portal.PortalStatus()

class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/api/apps/status':
            body=json.dumps(monitor.snapshot()).encode()
            self.send_response(200)
            self.send_header('Content-Type','application/json')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Length',str(len(body)))
            self.end_headers();self.wfile.write(body)
        else:
            super().do_GET()
    def log_message(self,*args):pass

server=ThreadingHTTPServer(('127.0.0.1',PORT),partial(Handler,directory=str(ROOT/'build/personal-portal/web')))
print(f'本机预览 http://127.0.0.1:{PORT}（使用实际只读入口状态）',flush=True)
try:server.serve_forever()
finally:server.server_close()
