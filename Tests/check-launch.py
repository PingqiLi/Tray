#!/usr/bin/env python3
"""All launch tests use this fixture and harmless local child processes, never SSH."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import threading
import tempfile
import json
import os
import shlex


class Handler(BaseHTTPRequestHandler):
    ready = False

    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == '/activate':
            Handler.ready = True
        code = 401 if self.path == '/auth' else 503 if self.path == '/error' else 302 if self.path == '/redirect' else 200
        self.send_response(code)
        if code == 302:
            self.send_header('Location', '/ready')
        self.end_headers()
        if self.path == '/wrong-body':
            body = b'<html>another app</html>'
        elif self.path == '/wrong-type':
            body = b'{"ok":"true"}'
        elif self.path == '/ready' or self.path == '/pending' and Handler.ready:
            body = b'{"ok":true}'
        else:
            body = b'{"ok":false}'
        self.wfile.write(body)


root = Path(__file__).resolve().parents[1]
server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
try:
    with tempfile.TemporaryDirectory(prefix='tray-launch-') as directory:
        folder = Path(directory)
        adapters_file = folder / 'launch-adapters.json'
        adapters_file.write_text(json.dumps({
            'schemaVersion': 1,
            'hostName': 'FixtureHost',
            'connections': [['fixture-ssh']],
            'gatewayControlScript': '/var/lib/tray/isolation/gateway-control.py',
            'gatewayWorkers': {
                'tray-personal-guitar': 'local.guitar-daily',
                'tray-personal-photos': 'local.shiguang',
                'tray-personal-waylines': 'local.waylines',
            },
            'adapters': [
                {
                    'appId': 'local.guitar-daily',
                    'launchURL': 'http://127.0.0.1:8787/',
                    'healthURL': 'http://127.0.0.1:8787/api/health',
                    'containers': ['guitar-daily'],
                    'tunnelForward': '127.0.0.1:8787:127.0.0.1:8789',
                    'requiresJSONHealth': True,
                },
                {
                    'appId': 'local.shiguang',
                    'launchURL': 'http://127.0.0.1:7860/',
                    'healthURL': 'http://127.0.0.1:7860/',
                    'containers': ['multimedia-photo-ui'],
                    'requiresJSONHealth': False,
                },
                {
                    'appId': 'local.waylines',
                    'launchURL': 'https://server.tail.ts.net:8445/',
                    'healthURL': 'https://server.tail.ts.net:8445/',
                    'containers': ['tray-personal-waylines'],
                    'requiresJSONHealth': False,
                },
            ],
        }))
        launch_env = dict(os.environ, TRAY_LAUNCH_ADAPTERS=str(adapters_file))
        subprocess.run([str(root / 'build/check/TrayLaunchChecks'),
                        f'http://127.0.0.1:{server.server_port}/'], env=launch_env, check=True, timeout=20)
        # Exercise the actual recovery script against a fake Docker CLI: starting one
        # stopped service must never restart its peers, build, pull, or deploy anything.
        docker = folder / 'docker'
        docker.write_text('''#!/usr/bin/env python3
import json,os,sys
from pathlib import Path
args=sys.argv[1:]
with Path(os.environ['CALL_LOG']).open('a') as f:f.write(json.dumps(args)+'\\n')
if args[0]=='inspect':
    if os.environ['FIXTURE_STATE']=='missing':sys.exit(1)
    state=os.environ['FIXTURE_STATE']
    print(json.dumps({'Running':state=='running','Status':state,'Paused':state=='paused'}))
elif args[0]=='start':pass
else:sys.exit(99)
''')
        docker.chmod(0o755)
        for app_id, service in [('local.guitar-daily', 'guitar-daily'),
                                ('local.shiguang', 'multimedia-photo-ui'),
                                ('local.waylines', 'tray-personal-waylines')]:
            command = subprocess.check_output([str(root / 'build/check/TrayLaunchChecks'),
                '--recovery-command', app_id], env=launch_env, text=True).strip()
            argv = shlex.split(command)
            for state in ['running', 'exited', 'missing', 'paused']:
                log = folder / 'calls.jsonl'
                log.write_text('')
                env = dict(os.environ, PATH=str(folder)+os.pathsep+os.environ['PATH'],
                           CALL_LOG=str(log), FIXTURE_STATE=state)
                result = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=10)
                calls = [json.loads(line) for line in log.read_text().splitlines()]
                assert all(args[-1] == service for args in calls), calls
                assert [args[0] for args in calls] == (['inspect', 'start'] if state == 'exited' else ['inspect'])
                assert (result.returncode == 0) == (state in ['running', 'exited']), result.stderr
        print('单应用启动隔离通过：运行中复用、停止后启动、未部署拒绝、异常拒绝；未触碰真实服务。')
finally:
    server.shutdown()
    server.server_close()
