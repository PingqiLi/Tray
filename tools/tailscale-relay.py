#!/usr/bin/env python3
"""Personal DERP relay helper. Never changes an existing proxy or app service."""
import argparse
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import socket
import ssl
import subprocess
import time

APP = 'local.tray-network-relay'
ROOT = Path('/opt/tray-network-relay')
STATE = Path('/var/lib/tray-network-relay')
RUNTIME = Path('/run/tray-network-relay')
USER = 'tray-relay'
DAEMON = 'tray-network-tailscaled.service'
RELAY = 'tray-network-derp.service'
UNITS = {DAEMON, RELAY}
VERSION = '1.104.1'
EXPECTED_TAILNET = os.environ.get('TRAY_EXPECTED_TAILNET', 'example.tail.ts.net')


def run(args, **kwargs):
    return subprocess.run(args, check=True, capture_output=True, text=True, **kwargs).stdout


def atomic(path, value, mode=0o600):
    path = Path(path)
    temp = path.with_name(path.name + '.new')
    if temp.exists():
        raise ValueError('发现遗留临时文件，拒绝覆盖')
    with temp.open('x') as f:
        os.chmod(temp, mode)
        json.dump(value, f, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def public_ip(value):
    address = ipaddress.ip_address(value)
    if address.version != 4 or not address.is_global:
        raise ValueError('中继必须使用明确的公网IPv4地址')
    return str(address)


def systemctl(action, unit):
    if action not in {'enable', 'start', 'stop', 'disable'} or unit not in UNITS:
        raise ValueError('只能操作本中继的两个独立服务')
    return run(['systemctl', action, unit])


def port_free(port, udp=False):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM if udp else socket.SOCK_STREAM) as s:
        s.bind(('0.0.0.0', port))


def proxy_fingerprint():
    lines = run(['ss', '-H', '-ltnp', 'sport', '=', ':443'])
    pids = sorted(set(re.findall(r'pid=(\d+)', lines)))
    if not pids:
        raise ValueError('没有找到原443监听进程，拒绝在未知主机准备中继')
    result = {}
    for pid in pids:
        p = Path('/proc') / pid
        # Only process identity; never read command arguments, env or credentials.
        fields = (p/'stat').read_text().rpartition(') ')[2].split()
        result[pid] = {'startTicks': fields[19], 'executable': os.readlink(p/'exe')}
    return result


def units(ip):
    ip = public_ip(ip)
    binary = ROOT/'releases'/VERSION
    common = f'''User={USER}
Group={USER}
UMask=0077
Restart=on-failure
RestartSec=5
Nice=10
CPUQuota=25%
MemoryMax=192M
TasksMax=64
LimitNOFILE=4096
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
PrivateTmp=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK
CapabilityBoundingSet=
ReadWritePaths={STATE}
'''
    daemon = f'''[Unit]
Description=Tray relay identity (userspace, no host routes or DNS)
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
{common}RuntimeDirectory=tray-network-relay
RuntimeDirectoryMode=0700
ExecStart={binary}/tailscaled --tun=userspace-networking --state={STATE}/tailscaled.state --socket={RUNTIME}/tailscaled.sock --port=0
[Install]
WantedBy=multi-user.target
'''
    relay = f'''[Unit]
Description=Tray personal authenticated DERP relay
After=network-online.target {DAEMON}
Requires={DAEMON}
[Service]
Type=simple
{common}ExecStart={binary}/derper -a :8443 -hostname {ip} -certmode manual -certdir {STATE}/certs -http-port -1 -stun-port 3478 -verify-clients -socket {RUNTIME}/tailscaled.sock -c {STATE}/derper.json -home blank -accept-connection-limit 5 -accept-connection-burst 10 -mesh-psk-file=
[Install]
WantedBy=multi-user.target
'''
    return {DAEMON: daemon, RELAY: relay}


def verified_artifacts(source):
    source = Path(source)
    manifest = json.loads((source/'manifest.json').read_text())
    if manifest.get('appId') != APP or manifest.get('version') != VERSION:
        raise ValueError('中继发布身份/版本不符')
    if set(manifest.get('files', {})) != {'tailscale', 'tailscaled', 'derper'}:
        raise ValueError('发布包必须只有三个指定的官方程序')
    for name, sha in manifest['files'].items():
        p = source/name
        if p.is_symlink() or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != sha:
            raise ValueError('中继程序校验失败')
    return manifest


def cli(*args, check=True, timeout=15):
    command = [str(ROOT/'releases'/VERSION/'tailscale'), '--socket', str(RUNTIME/'tailscaled.sock'), *args]
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=check)


def status():
    p = cli('status', '--json', check=False)
    if p.returncode:
        return {'state': 'unavailable'}
    value = json.loads(p.stdout)
    return {'state': value.get('BackendState'),
            'tailnet': value.get('MagicDNSSuffix') or (value.get('CurrentTailnet') or {}).get('MagicDNSSuffix'),
            'hostname': (value.get('Self') or {}).get('HostName'),
            'authURL': value.get('AuthURL', '')}


def eligible(value, prefs):
    if value.get('state') != 'Running' or value.get('tailnet') != EXPECTED_TAILNET:
        raise ValueError('必须先用现有账号接入正确tailnet')
    if (prefs.get('CorpDNS') is not False or prefs.get('RouteAll') is not False
            or prefs.get('ShieldsUp') is not True or prefs.get('AdvertiseRoutes')):
        raise ValueError('中继身份必须关闭主机DNS/路由接管与入站应用访问')


def prepare(source, ip):
    ip = public_ip(ip)
    manifest = verified_artifacts(source)
    before = proxy_fingerprint()
    if ROOT.exists() or STATE.exists() or any((Path('/etc/systemd/system')/u).exists() for u in UNITS):
        raise ValueError('发现已有中继目录或服务；拒绝覆盖，使用status查看')
    port_free(8443)
    port_free(3478, udp=True)
    if shutil.disk_usage('/opt').free < 1024**3:
        raise ValueError('磁盘余量不足1 GiB')
    try:
        pwd.getpwnam(USER)
        raise ValueError('同名系统用户已存在，拒绝复用未知身份')
    except KeyError:
        pass
    run(['useradd', '--system', '--user-group', '--no-create-home', '--home-dir', str(STATE), '--shell', '/sbin/nologin', USER])
    account = pwd.getpwnam(USER)
    release = ROOT/'releases'/VERSION
    release.mkdir(parents=True, mode=0o755)
    STATE.mkdir(mode=0o700)
    os.chown(STATE, account.pw_uid, account.pw_gid)
    for name in manifest['files']:
        shutil.copyfile(Path(source)/name, release/name)
        os.chmod(release/name, 0o755)
    shutil.copyfile(Path(__file__), ROOT/'manage.py')
    os.chmod(ROOT/'manage.py', 0o700)
    (ROOT/'units').mkdir(mode=0o755)
    for name, text in units(ip).items():
        (ROOT/'units'/name).write_text(text)
    run(['systemd-analyze', 'verify', *[str(ROOT/'units'/u) for u in sorted(UNITS)]])
    for name in UNITS:
        shutil.copyfile(ROOT/'units'/name, Path('/etc/systemd/system')/name)
        os.chmod(Path('/etc/systemd/system')/name, 0o644)
    atomic(ROOT/'installation.json', {'appId': APP, 'version': VERSION, 'publicIp': ip,
                                      'artifacts': manifest, 'originalProxy': before, 'phase': 'prepared'})
    run(['systemctl', 'daemon-reload'])
    systemctl('enable', DAEMON)
    systemctl('start', DAEMON)
    for _ in range(30):
        if (RUNTIME/'tailscaled.sock').exists():
            break
        time.sleep(.2)
    p = cli('up', '--hostname=tray-personal-relay', '--accept-dns=false', '--accept-routes=false',
            '--shields-up', '--timeout=8s', check=False, timeout=12)
    value = status()
    if not value.get('authURL'):
        match = re.search(r'https://login\.tailscale\.com/a/[A-Za-z0-9]+', p.stdout+p.stderr)
        if match:
            value['authURL'] = match.group()
    if proxy_fingerprint() != before:
        raise RuntimeError('原代理身份变化，不能声称准备完成')
    return {'status': 'prepared', 'identity': value, 'originalProxyUnchanged': True,
            'publicRelayStarted': False}


def relay_map(ip, cert):
    ip = public_ip(ip)
    raw = ssl.PEM_cert_to_DER_cert(Path(cert).read_text())
    return {'OmitDefaultRegions': False, 'Regions': {'901': {
        'RegionID': 901, 'RegionCode': 'tray-personal', 'RegionName': 'Personal DERP relay',
        'Nodes': [{'Name': 'tray-personal-1', 'RegionID': 901, 'HostName': ip, 'IPv4': ip,
                   'IPv6': 'none', 'DERPPort': 8443, 'STUNPort': 3478,
                   'CertName': 'sha256-raw:'+hashlib.sha256(raw).hexdigest()}]}}}


def merge_policy(policy, custom):
    value = json.loads(json.dumps(policy))
    current = value.setdefault('derpMap', {'OmitDefaultRegions': False, 'Regions': {}})
    if not isinstance(current, dict) or ('Regions' in current and 'regions' in current):
        raise ValueError('现有中继配置结构不明确，拒绝合并')
    region_key = 'regions' if 'regions' in current else 'Regions'
    regions = current.setdefault(region_key, {})
    if not isinstance(regions, dict):
        raise ValueError('现有中继区域不是映射')
    for key, region in custom['Regions'].items():
        if key in regions and regions[key] != region:
            raise ValueError('中继区域ID已被其他配置占用，拒绝覆盖')
        regions[key] = region
    return value


def activate():
    installation = json.loads((ROOT/'installation.json').read_text())
    if installation.get('appId') != APP:
        raise ValueError('不是本中继的安装')
    before = proxy_fingerprint()
    if before != installation['originalProxy']:
        raise ValueError('原代理已变化，先重新核验主机状态')
    eligible(status(), json.loads(cli('debug', 'prefs').stdout))
    port_free(8443)
    port_free(3478, udp=True)
    systemctl('start', RELAY)
    ip = installation['publicIp']
    cert = STATE/'certs'/(ip+'.crt')
    for _ in range(50):
        if cert.exists():
            try:
                context = ssl.create_default_context(cafile=str(cert))
                with socket.create_connection(('127.0.0.1', 8443), 2) as sock:
                    with context.wrap_socket(sock, server_hostname=ip) as secure:
                        secure.sendall(b'GET /derp/probe HTTP/1.1\r\nHost: relay\r\nConnection: close\r\n\r\n')
                        first = secure.recv(1024).split(b'\r\n')[0]
                        if b'200' in first:
                            break
            except (OSError, ssl.SSLError):
                pass
        time.sleep(.2)
    else:
        systemctl('stop', RELAY)
        raise RuntimeError('中继TLS/探测失败，已停止本中继')
    if proxy_fingerprint() != before:
        systemctl('stop', RELAY)
        raise RuntimeError('原代理身份变化，中继未验收')
    custom = relay_map(ip, cert)
    atomic(ROOT/'derp-map.json', custom)
    systemctl('enable', RELAY)
    installation['phase'] = 'relay-running-awaiting-tailnet-map'
    atomic(ROOT/'installation.json', installation)
    return {'status': installation['phase'], 'derpMap': custom, 'originalProxyUnchanged': True}


def rollback():
    installation = json.loads((ROOT/'installation.json').read_text())
    if installation.get('appId') != APP:
        raise ValueError('不是本中继的安装')
    before = proxy_fingerprint()
    for name in [RELAY, DAEMON]:
        systemctl('stop', name)
        systemctl('disable', name)
    if proxy_fingerprint() != before:
        raise RuntimeError('原代理身份变化，回退未验收')
    return {'status': 'stopped', 'statePreserved': True, 'originalProxyUnchanged': True,
            'tailnetMapMustBeRemovedSeparately': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['prepare', 'status', 'activate', 'rollback'])
    parser.add_argument('--source')
    parser.add_argument('--public-ip')
    args = parser.parse_args()
    if args.command == 'prepare':
        if not args.source or not args.public_ip:
            parser.error('prepare需要--source及--public-ip')
        result = prepare(args.source, args.public_ip)
    elif args.command == 'status':
        result = status()
    elif args.command == 'activate':
        result = activate()
    else:
        result = rollback()
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
