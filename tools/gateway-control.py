#!/usr/bin/env python3
"""Host-owned recovery for one registered gateway worker, no fleet restart."""
import argparse
import importlib.util
import json
import os
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument('command', choices=['ensure', 'status'])
parser.add_argument('--app', required=True)
parser.add_argument('--registry', default=os.environ.get('TRAY_ISOLATION_REGISTRY', '/var/lib/tray/isolation/registry.json'))
args = parser.parse_args()
spec = importlib.util.spec_from_file_location('isolation', Path(__file__).with_name('isolated-deploy.py'))
isolation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(isolation)
registry = isolation.registry_check(json.loads(Path(args.registry).read_text()))
app = registry['apps'][args.app]
if app['driver'] != 'gateway': raise SystemExit('This entrance has not been migrated')
host = isolation.Host(registry)
if args.command == 'ensure' and not host.active(app):
    control, _ = host.gateway_paths(app)
    desired = json.loads(control.read_text())
    # The supervisor automatically recovers a crashed worker using this same
    # deployment generation. Recovery must not invalidate release rollback IDs.
    host.gateway_replace(app, desired)
    if not host.ready(app['port']): raise SystemExit('This app worker is not ready')
print(json.dumps({'appId': args.app, 'active': host.active(app)}))
