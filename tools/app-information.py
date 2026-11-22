#!/usr/bin/env python3
"""Explicit read-only catalog collection; builds and page visits never run SSH/Git."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def load_portal_config(config_path=None):
    override = config_path or os.environ.get('TRAY_PORTAL_CONFIG')
    if override:
        path = Path(override).expanduser()
    elif (ROOT / 'local/portal.json').is_file():
        path = ROOT / 'local/portal.json'
    else:
        path = ROOT / 'Config/portal.example.json'
    return json.loads(path.read_text()) if path.is_file() else {'apps': []}


def personal_entrances(portal_config=None):
    config = portal_config if portal_config is not None else load_portal_config()
    return {
        app['id']: app['url']
        for app in config.get('apps', [])
        if app.get('collectInformation', True) and app.get('id') and app.get('url')
    }


def _app_metadata(portal_config=None):
    config = portal_config if portal_config is not None else load_portal_config()
    return {app['id']: app for app in config.get('apps', []) if app.get('id')}


PERSONAL = personal_entrances()


def public_catalog(catalog):
    value = json.loads(json.dumps(catalog))
    for info in value['apps'].values():
        repo = info['project'].get('repository')
        if repo:
            linked = bool(repo.pop('localPath', None))
            if linked:
                repo['linkedLocally'] = True
            # Remote-only association may be absent; never publish a workstation path as fallback.
            if not repo.get('webURL'):
                info['project']['repository'] = {
                    k: v for k, v in repo.items()
                    if k in {'branch', 'revision', 'workingTree', 'checkedAt', 'problem', 'linkedLocally'}
                }
    return value


def remote_records(remote_host=None):
    host_cfg = remote_host if remote_host is not None else load_portal_config().get('remoteHost', {})
    ssh_host = host_cfg.get('sshHost')
    registry_path = host_cfg.get('isolationRegistry')
    deploy_tool = host_cfg.get('isolatedDeploy')
    if not (ssh_host and registry_path and deploy_tool):
        return {}
    script = f'''import json,subprocess,datetime,importlib.util
from pathlib import Path
r=json.loads(Path({registry_path!r}).read_text())
spec=importlib.util.spec_from_file_location('isolation',{deploy_tool!r})
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
host=module.Host(r)
result={{}}
for app_id,app in r['apps'].items():
 if app_id=='local.tray':continue
 path=Path(app['root'])/'current.json'
 v=json.loads(path.read_text()) if path.exists() else {{}}
 active=host.active(app)
 result[app_id]={{'version':v.get('version'),'runtime':'独立入口进程（共用访问容器）' if app['driver']=='gateway' else '独立访问网关','recordState':'running' if active else 'unknown','observedAt':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}}
print(json.dumps(result))
'''
    p = subprocess.run(
        ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5', ssh_host, 'python3 -'],
        input=script, capture_output=True, text=True, timeout=25, check=True,
    )
    return json.loads(p.stdout)


def collect(projects, native_registry, cli, remote=True, portal_config=None):
    portal = portal_config if portal_config is not None else load_portal_config()
    entrances = personal_entrances(portal)
    metadata = _app_metadata(portal)
    now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    records = {}
    if remote:
        try:
            records = remote_records(portal.get('remoteHost'))
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    registry = json.loads(native_registry.read_text()) if native_registry.is_file() else {'apps': []}
    registered = {a['manifest']['id']: a['manifest'] for a in registry['apps']}
    apps = {}
    for app_id, config in projects['apps'].items():
        if app_id not in entrances:
            raise ValueError('Only explicitly registered app identities may be collected')
        meta = metadata.get(app_id, {})
        directory = Path(config['directory']).expanduser()
        previous = registered.get(app_id, {}).get('information', {})
        # Git files/branch changes never infer the lifecycle flag.
        state = previous.get('project', {}).get('state', 'unknown')
        association = previous.get('project', {}).get('repository')
        if previous and not association:
            repository = None  # Respect an owner-cleared association.
        elif association and not association.get('localPath'):
            repository = association
        else:
            chosen = Path(association['localPath']).expanduser() if association else directory
            p = subprocess.run([str(cli), 'inspect-repository', str(chosen)], capture_output=True, text=True, timeout=15, check=True)
            repository = json.loads(p.stdout)
            if association and association.get('webURL'):
                repository['webURL'] = association['webURL']
        info = {'schemaVersion': 1, 'project': {'state': state, 'repository': repository}, 'deployments': [], 'collectedAt': now}
        record = records.get(app_id, {})
        if meta.get('macReceiptPath'):
            path = Path(meta['macReceiptPath']).expanduser()
            receipt = json.loads(path.read_text()) if path.exists() else {}
            record = {'version': receipt.get('version'), 'recordState': 'deployed' if receipt.get('status') == 'deployed' else 'unknown', 'observedAt': now}
        if meta.get('launchctlLabel'):
            result = subprocess.run(['launchctl', 'list'], capture_output=True, text=True, check=True)
            label = meta['launchctlLabel']
            running = any(row.split()[-1:] == [label] and row.split()[0] != '-' for row in result.stdout.splitlines())
            record = {'recordState': 'running' if running else 'unknown', 'observedAt': now}
        deployment = {
            'id': 'personal',
            'name': '个人网页',
            'mode': 'personal',
            'environment': 'production',
            'host': config['host'],
            'runtime': meta.get('runtime') or record.get('runtime', '独立访问网关'),
            'launch': {'kind': 'url', 'value': entrances[app_id]},
            'component': meta.get('component', '入口版本'),
            'recordState': record.get('recordState', 'unknown'),
            'dependencies': [config['host'] + ' 在线', 'Tailscale 私网连接'],
        }
        for key in ['version', 'observedAt']:
            if record.get(key) is not None:
                deployment[key] = record[key]
        info['deployments'].append(deployment)
        launch = registered.get(app_id, {}).get('launch')
        if launch and launch != deployment['launch']:
            local = launch['kind'] == 'bundleID' or launch['value'].startswith(('http://127.0.0.1:', 'http://localhost:'))
            info['deployments'].append({
                'id': 'registered', 'name': 'Mac 登记入口', 'mode': 'local' if local else 'personal',
                'environment': 'unknown', 'host': 'Mac' if launch['kind'] == 'bundleID' else config['host'],
                'runtime': '原生应用' if launch['kind'] == 'bundleID' else '已登记访问入口',
                'launch': launch, 'recordState': 'unknown',
            })
        known = {item['id'] for item in info['deployments']}
        for item in previous.get('deployments', []):
            if item.get('id') not in known:
                info['deployments'].append(item)
        apps[app_id] = info
    return {'schemaVersion': 1, 'apps': apps}


def _default_projects_path():
    for candidate in (ROOT / 'Config/app-projects.json', ROOT / 'local/app-projects.json', ROOT / 'Config/app-projects.example.json'):
        if candidate.is_file():
            return str(candidate)
    return str(ROOT / 'Config/app-projects.example.json')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--projects', default=_default_projects_path())
    parser.add_argument('--portal-config', default=None)
    parser.add_argument('--registry', default='~/Library/Application Support/Tray/registry.json')
    parser.add_argument('--output', default=str(ROOT / 'build/app-information'))
    parser.add_argument('--offline', action='store_true')
    args = parser.parse_args()
    cli = ROOT / '.build/debug/trayctl'
    if not cli.is_file():
        raise ValueError('Run swift build --product trayctl first')
    portal = load_portal_config(args.portal_config)
    value = collect(json.loads(Path(args.projects).read_text()), Path(args.registry).expanduser(), cli, not args.offline, portal_config=portal)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    native = json.dumps(value, ensure_ascii=False, indent=2) + '\n'
    public = json.dumps(public_catalog(value), ensure_ascii=False, indent=2) + '\n'
    if 'localPath' in public or '/Users/' in public:
        raise ValueError('Workstation path must not enter the web catalog')
    temporary = output / 'native.tmp'
    temporary.write_text(native)
    try:
        subprocess.run([str(cli), 'validate-information', str(temporary)], capture_output=True, text=True, timeout=10, check=True)
        temporary.replace(output / 'native.json')
    finally:
        temporary.unlink(missing_ok=True)
    temporary = output / 'web.tmp'
    temporary.write_text(public)
    temporary.replace(output / 'web.json')
    print('应用资料已采集；Git仅本地读取，部署仅核对元数据。未部署、重启或触发 reset。')


if __name__ == '__main__':
    main()
