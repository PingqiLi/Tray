#!/usr/bin/env python3
"""Tray personal access adapter. Standard library only; no public publishing.

Copy into each project's scripts/. Runtime config is private and separate from
tray-deployment.json. Only reads explicitly configured files/services.
"""
import argparse
import email.header
from functools import lru_cache
import gzip
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import json
import math
import mimetypes
from pathlib import Path
import re
import shutil
import signal
import subprocess
import threading
from urllib.parse import unquote, urlsplit

HOP = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
       'te', 'trailer', 'transfer-encoding', 'upgrade'}

# BEGIN PERSONAL STATIC PERFORMANCE
# Each app carries its own copy. No mutable shared runtime is used at deployment.
MAX_STATIC_OPTIMIZE = 2 * 1024 * 1024
STATIC_SUFFIXES = {'.js', '.mjs', '.css', '.svg', '.png', '.jpg', '.jpeg',
                   '.webp', '.avif', '.ico', '.woff', '.woff2', '.ttf'}
FINGERPRINTED_ASSET = re.compile(r'^/assets/[^/]+-[A-Za-z0-9_-]{8,}\.[a-z0-9]+$')
COMPRESSIBLE = {'text/html', 'text/css', 'text/javascript', 'application/javascript',
                'application/x-javascript', 'image/svg+xml'}


def accepts_gzip(value):
    qualities = {}
    for entry in value.lower().split(','):
        token, *options = entry.strip().split(';')
        quality = 1.0
        for option in options:
            key, _, val = option.strip().partition('=')
            if key == 'q':
                try:
                    quality = float(val)
                except ValueError:
                    quality = 0.0
        qualities[token] = quality if 0 <= quality <= 1 else 0.0
    return qualities.get('gzip', qualities.get('*', 0.0)) > 0


@lru_cache(maxsize=4)
def gzip_asset(body):
    # At most four 2 MiB inputs/results, well within each gateway's memory limit.
    return gzip.compress(body, compresslevel=5, mtime=0)


def proxy_asset(path, method, headers):
    return (method in {'GET', 'HEAD'} and path.startswith('/assets/')
            and Path(path).suffix.lower() in STATIC_SUFFIXES
            and not any(headers.get(name) is not None for name in
                        ('Range', 'If-Range', 'Authorization')))


def optimizable_response(response):
    try:
        length = int(response.getheader('Content-Length', '-1'))
    except ValueError:
        return False
    cache = response.getheader('Cache-Control', '').lower()
    content = response.getheader('Content-Type', '').split(';', 1)[0].lower()
    vary = {v.strip().lower() for v in response.getheader('Vary', '').split(',')}
    return (response.status == 200 and 0 <= length <= MAX_STATIC_OPTIMIZE
            and (content in COMPRESSIBLE - {'text/html'} or content.startswith(('image/', 'font/'))
                 or content in {'application/octet-stream', 'application/font-woff'})
            and not vary.intersection({'*', 'cookie', 'authorization'})
            and not any(response.getheader(name) is not None for name in
                        ('Content-Encoding', 'Content-Range', 'Set-Cookie', 'Content-Disposition'))
            and not any(d.strip() in {'no-store', 'no-transform'} for d in cache.split(',')))
# END PERSONAL STATIC PERFORMANCE


def origin(value):
    u = urlsplit(value)
    if (u.scheme != 'https' or not u.hostname or not re.fullmatch(r'[a-z0-9-]+\.[a-z0-9-]+\.ts\.net', u.hostname)
            or u.username or u.password or u.path or u.query or u.fragment
            or value != f'https://{u.netloc}' or not 0 < (u.port or 443) < 65536):
        raise ValueError('个人入口必须是精确的 Tailscale HTTPS origin（无路径或凭据）')
    return u


def validate(config):
    u = origin(config['origin'])
    if config.get('kind') not in {'proxy', 'static', 'pool'}:
        raise ValueError('不支持的个人入口类型')
    if type(config.get('port')) is not int or not 1024 <= config['port'] <= 65535:
        raise ValueError('回环服务端口无效')
    if not config.get('allowedUsers') or not all(isinstance(v, str) and v.strip() for v in config['allowedUsers']):
        raise ValueError('必须明确授权的 Tailscale 用户')
    if config['kind'] == 'proxy':
        target = urlsplit(config['upstream'])
        if (target.scheme != 'http' or not target.hostname or target.username or target.password
                or target.path or target.query or target.fragment):
            raise ValueError('上游必须是固定的 HTTP origin')
        address = ipaddress.ip_address(target.hostname)
        if not (address.is_loopback or address in ipaddress.ip_network('100.64.0.0/10')):
            raise ValueError('上游只能是回环或明确的 Tailscale IPv4 地址')
        # Legacy servers retain their own Host/Origin checks after this boundary.
        legacy = urlsplit(config.get('upstreamOrigin', config['upstream']))
        if (legacy.scheme != 'http' or legacy.username or legacy.password or legacy.path
                or legacy.query or legacy.fragment or not legacy.hostname):
            raise ValueError('兼容来源必须是固定 HTTP origin')
    else:
        root = Path(config['root'])
        if not root.is_absolute() or root.is_symlink() or not root.is_dir():
            raise ValueError('静态资源/状态目录必须是存在的绝对目录')
        if config['kind'] == 'pool':
            assets = Path(config.get('assets', ''))
            if not assets.is_absolute() or not assets.is_dir() or assets.resolve() == root.resolve():
                raise ValueError('Pool 网页资源必须与私有状态目录分离')
    return u


def load_release_navigation(declaration=None):
    import importlib.util
    here = Path(__file__).resolve().parent
    path = Path(declaration) if declaration else here / 'tray-navigation.json'
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location('tray_navigation', here / 'tray_navigation.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load(here, path)


def deployment_check(path):
    spec = json.loads(Path(path).read_text())
    if type(spec.get('schemaVersion')) is not int or spec['schemaVersion'] != 1 or spec.get('defaultMode') not in {'local', 'personal', 'public'}:
        raise ValueError('部署声明版本或默认模式无效')
    if not isinstance(spec.get('appId'), str) or not re.fullmatch(r'[a-z0-9]+([.-][a-z0-9]+)*',spec['appId']):
        raise ValueError('部署声明缺少稳定的 appId')
    modes = spec['modes']
    if set(modes) != {'local', 'personal', 'public'} or not modes[spec['defaultMode']]['supported']:
        raise ValueError('必须声明三种模式，并支持默认模式')
    for name, mode in modes.items():
        if type(mode.get('supported')) is not bool:
            raise ValueError('supported 必须是布尔值')
        if not mode.get('dataScope') or not mode.get('authentication'):
            raise ValueError('各模式必须声明数据范围和认证方式')
        if not mode['supported'] and not mode.get('reason'):
            raise ValueError('不支持的模式必须说明原因')
        if name == 'personal' and mode['supported']:
            u = origin(mode['origin'])
            if mode.get('transport') != 'tailscale-serve' or mode.get('funnel') is not False:
                raise ValueError('当前个人适配要求 Tailscale Serve 且关闭 Funnel')
            if mode.get('host') != u.hostname or mode.get('authorization') != 'owner-login':
                raise ValueError('个人主机与身份授权声明不一致')
            if not mode.get('operationsDocument') or not mode.get('runtimeKind') in {'proxy', 'static', 'pool'}:
                raise ValueError('个人模式缺运行方式或运维资料')
    navigation = modes.get('personal', {}).get('navigation')
    if navigation:
        if navigation != {'protocolVersion': '1', 'manifest': 'tray-navigation.json'}:
            raise ValueError('导航协议声明无效')
        nav = load_release_navigation(Path(path).resolve().parent / navigation['manifest'])
        if nav is None or nav.declaration['appId'] != spec['appId']:
            raise ValueError('导航声明与应用身份不一致')
    return spec


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def pool_snapshot(root, state=None):
    if state is None:
        path = Path(root) / 'status.json'
        if path.is_symlink() or path.stat().st_size > 4 * 1024 * 1024:
            raise ValueError('状态文件无效')
        state = json.loads(path.read_text())
    # Explicit whitelist: never return labels, emails, identities, paths, errors,
    # routing/configuration payloads or raw controller status.
    accounts = []
    for group in ['accounts', 'monitored_accounts']:
        values = state.get(group, {})
        if not isinstance(values, dict):
            continue
        for key in sorted(values):
            account = values[key]
            if not isinstance(account, dict):
                continue
            windows = []
            for window in account.get('windows', []):
                if not isinstance(window, dict):
                    continue
                used = number(window.get('used_percent'))
                windows.append({'remaining': 100-used if used is not None and 0 <= used <= 100 else None,
                                'seconds': number(window.get('limit_window_seconds')),
                                'resetAt': number(window.get('reset_at')),
                                'monthly': window.get('quota_kind') == 'monthly'})
            status = account.get('decision', {}).get('status')
            accounts.append({'name': f'账号 {len(accounts)+1}', 'monitored': group == 'monitored_accounts',
                             'status': status if status in {'active','degraded','reserve','exhausted','unavailable','blocked'} else 'unknown',
                             'updatedAt': number(account.get('updated_at')), 'windows': windows})
    return {'paused': state.get('paused') is True, 'heartbeatAt': number(state.get('heartbeat_at')),
            'checkedAt': number(state.get('quota_checked_at')), 'accounts': accounts}


def safe_path(raw):
    parsed = urlsplit(raw)
    if parsed.scheme or parsed.netloc or parsed.fragment or not parsed.path.startswith('/'):
        raise ValueError('请求地址无效')
    value = parsed.path
    for _ in range(6):
        if '\\' in value or any(ord(c) < 32 or ord(c) == 127 for c in value) or any(p in {'.','..'} for p in value.split('/')):
            raise ValueError('请求路径无效')
        decoded = unquote(value)
        if decoded == value:
            return parsed, value
        value = decoded
    raise ValueError('路径编码层数过多')


def handler(config, pool_api=None, portal_status=None, navigation=None):
    public = validate(config)
    navigation = navigation or config.get('_trayNavigation')

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *_):
            pass  # Request paths, cookies and user identities never enter logs.

        def reply(self, status, body, content='application/json; charset=utf-8'):
            if isinstance(body, dict):
                body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', content)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'same-origin')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.close_connection = True
            if self.command != 'HEAD':
                self.wfile.write(body)

        # BEGIN PERSONAL ASSET RESPONSE
        def reply_asset(self, body, content, path, extra_headers=(), cache_control=None, conditional=True):
            if navigation and content.split(';', 1)[0].lower() == 'text/html':
                body = navigation.inject(body)
            compressible = (content.split(';', 1)[0].lower() in COMPRESSIBLE
                            and 1024 <= len(body) <= MAX_STATIC_OPTIMIZE)
            encoding = None
            if compressible and accepts_gzip(self.headers.get('Accept-Encoding', '')):
                candidate = gzip_asset(body)
                if len(candidate) < len(body):
                    body, encoding = candidate, 'gzip'
            etag = '"' + hashlib.sha256(body).hexdigest() + '"'
            # All cache entries remain private to this browser. Identity and
            # origin checks have already run, including for conditional requests.
            immutable = bool(FINGERPRINTED_ASSET.fullmatch(path))
            cache = 'private, max-age=31536000, immutable' if immutable else 'private, no-cache'
            matches = self.headers.get('If-None-Match', '').split(',')
            unchanged = conditional and any(value.strip().removeprefix('W/') in {etag, '*'} for value in matches)
            self.send_response(304 if unchanged else 200)
            self.send_header('Content-Type', content)
            self.send_header('Cache-Control', cache_control or cache)
            self.send_header('ETag', etag)
            if not unchanged:
                self.send_header('Content-Length', str(len(body)))
            if encoding:
                self.send_header('Content-Encoding', encoding)
            vary = {'Accept-Encoding'} if compressible else set()
            replaced = HOP | {'content-type', 'content-length', 'content-encoding',
                              'cache-control', 'etag', 'vary', 'x-frame-options',
                              'x-content-type-options', 'referrer-policy'}
            for key, value in extra_headers:
                if key.lower() == 'vary':
                    vary.update(v.strip() for v in value.split(',') if v.strip())
                elif key.lower() not in replaced:
                    self.send_header(key, value)
            if vary:
                self.send_header('Vary', ', '.join(sorted(vary)))
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'same-origin')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.close_connection = True
            if not unchanged and self.command != 'HEAD':
                self.wfile.write(body)
        # END PERSONAL ASSET RESPONSE

        def handle_request(self):
            try:
                parsed, decoded = safe_path(self.path)
                self.connection.settimeout(300)
                if self.headers.get('Host') == f'127.0.0.1:{config["port"]}' and parsed.path == '/__tray/health' and self.command in {'GET','HEAD'}:
                    return self.reply(200, {'ok': True})
                hosts = self.headers.get_all('Host', [])
                login = str(email.header.make_header(email.header.decode_header(self.headers.get('Tailscale-User-Login', ''))))
                if len(hosts) != 1 or hosts[0] != public.netloc or login not in config['allowedUsers']:
                    return self.reply(403, {'error': '请使用已授权的 Tailscale 账号访问'})
                supplied = self.headers.get_all('Origin', [])
                document_navigation = (self.command in {'GET','HEAD'} and not supplied
                              and not parsed.path.startswith('/api/')
                              and self.headers.get('Sec-Fetch-Mode') == 'navigate'
                              and self.headers.get('Sec-Fetch-Dest') == 'document')
                if (len(supplied) > 1 or (supplied and supplied[0] != config['origin'])
                        or (self.headers.get('Sec-Fetch-Site', '') in {'cross-site','same-site'} and not document_navigation)
                        or (self.command not in {'GET','HEAD','OPTIONS'} and not supplied)):
                    return self.reply(403, {'error': '请从应用页面操作'})
                if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length', [])) > 1:
                    return self.reply(400, {'error': '请求格式无效'})
                if navigation and parsed.path == '/__tray/navigation.js':
                    if self.command not in {'GET', 'HEAD'} or parsed.query:
                        return self.reply(400, {'error': '导航资源仅接受固定 GET/HEAD 路径'})
                    return self.reply_asset(navigation.javascript, 'text/javascript; charset=utf-8', parsed.path)
                if config['kind'] == 'pool' and pool_api is not None and (parsed.path == '/api/status' or parsed.path.startswith('/api/reset/')):
                    return pool_api.handle(self, parsed, login)
                if config['kind'] == 'proxy':
                    return self.proxy(parsed)
                if self.command not in {'GET','HEAD'}:
                    return self.reply(405, {'error': '此入口仅支持查看'})
                if config['kind'] == 'static' and portal_status is not None and parsed.path == '/api/apps/status':
                    if parsed.query:
                        return self.reply(400, {'error': '状态检测不接受自定义目标'})
                    return self.reply(200, portal_status())
                if config['kind'] == 'pool' and parsed.path == '/api/status':
                    return self.reply(200, pool_snapshot(config['root']))
                if any(part.startswith('.') for part in decoded.split('/') if part):
                    return self.reply(404, {'error': '文件不存在'})
                root = Path(config.get('assets', config['root'])).resolve()
                target = root / decoded.lstrip('/')
                if any(p.is_symlink() for p in [target, *target.parents]) or not target.resolve().is_relative_to(root):
                    return self.reply(404, {'error': '页面不存在'})
                if not target.is_file():
                    if decoded.startswith('/api/') or Path(decoded).suffix:
                        return self.reply(404, {'error': '文件不存在'})
                    target = root / 'index.html'
                if target.is_symlink() or not target.is_file():
                    return self.reply(404, {'error': '页面不存在'})
                if target.stat().st_size > 64*1024*1024:
                    return self.reply(413, {'error': '文件过大'})
                content = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
                if decoded.startswith('/api/'):
                    return self.reply(200, target.read_bytes(), content)
                return self.reply_asset(target.read_bytes(), content, decoded)
            except (ValueError, KeyError, TypeError):
                return self.reply(400, {'error': '配置或请求格式无效'})
            except (OSError, http.client.HTTPException):
                return self.reply(503, {'error': '服务暂不可用，请检查主机是否在线后重试'})

        def proxy(self, parsed):
            target = urlsplit(config['upstream'])
            connection = http.client.HTTPConnection(target.hostname, target.port or 80, timeout=300)
            length = int(self.headers.get('Content-Length', '0'))
            if length < 0 or length > config.get('maxUploadBytes', 1024*1024*1024):
                return self.reply(413, {'error': '上传内容超过限制'})
            hop = HOP | {v.strip().lower() for v in self.headers.get('Connection','').split(',')}
            legacy = config.get('upstreamOrigin', config['upstream'])
            headers = {k:v for k,v in self.headers.items() if k.lower() not in hop | {'host','origin','expect'}
                       and not k.lower().startswith(('x-forwarded-', 'tailscale-'))}
            headers['Host'] = urlsplit(legacy).netloc
            headers['Sec-Fetch-Site'] = 'same-origin'
            if self.headers.get('Origin') is not None:
                headers['Origin'] = legacy
            headers['Connection'] = 'close'
            optimize = not parsed.query and proxy_asset(parsed.path, self.command, self.headers)
            document = (navigation is not None and self.command in {'GET', 'HEAD'}
                        and not parsed.path.startswith('/api/')
                        and Path(parsed.path).suffix.lower() in {'', '.html'}
                        and not self.headers.get('Range') and not self.headers.get('If-Range'))
            if optimize or document:
                # Our representation-specific ETag is different from the origin's.
                headers = {k: v for k, v in headers.items()
                           if k.lower() not in {'if-none-match', 'if-modified-since', 'accept-encoding'}}
                headers['Accept-Encoding'] = 'identity'
            # Streaming request/response; no whole photo upload in memory.
            response_started = False
            try:
                upstream_method = 'GET' if (optimize or document) and self.command == 'HEAD' else self.command
                connection.putrequest(upstream_method, self.path, skip_host=True, skip_accept_encoding=True)
                for key, value in headers.items():
                    connection.putheader(key, value)
                connection.endheaders()
                remaining = length
                while remaining:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        raise OSError('incomplete upload')
                    connection.send(chunk); remaining -= len(chunk)
                response = connection.getresponse()
                if optimize and optimizable_response(response):
                    size = int(response.getheader('Content-Length'))
                    body = response.read(size)
                    if len(body) != size:
                        raise OSError('incomplete static response')
                    response_started = True
                    return self.reply_asset(body, response.getheader('Content-Type', 'application/octet-stream'),
                                            parsed.path, response.getheaders())
                prefix = b''
                content = response.getheader('Content-Type', '')
                html_document = (document and response.status == 200
                    and content.split(';', 1)[0].lower() == 'text/html'
                    and not any(response.getheader(k) for k in ('Content-Encoding', 'Content-Range', 'Content-Disposition'))
                    and 'no-transform' not in response.getheader('Cache-Control', '').lower())
                if html_document:
                    # Read at most 512 KiB + 1; large/streamed documents pass through.
                    prefix = response.read(512 * 1024 + 1)
                    if len(prefix) <= 512 * 1024:
                        extra = []
                        for key, value in response.getheaders():
                            if key.lower() in {'content-md5', 'digest', 'last-modified', 'accept-ranges'}:
                                continue
                            if key.lower() == 'set-cookie' and '; secure' not in value.lower():
                                value += '; Secure'
                            extra.append((key, value))
                        response_started = True
                        return self.reply_asset(prefix, content, parsed.path, extra,
                                                cache_control='no-store', conditional=False)
                self.send_response(response.status)
                response_started = True
                response_hop = HOP | {v.strip().lower() for v in response.getheader('Connection','').split(',')}
                for key, value in response.getheaders():
                    if key.lower() in response_hop:
                        continue
                    if key.lower() == 'location' and value.startswith(legacy + '/'):
                        value = config['origin'] + value[len(legacy):]
                    if key.lower() == 'set-cookie' and '; secure' not in value.lower():
                        value += '; Secure'
                    self.send_header(key, value)
                self.send_header('Connection','close')
                self.send_header('X-Frame-Options','DENY')
                self.end_headers(); self.close_connection = True
                if self.command != 'HEAD':
                    if prefix:
                        self.wfile.write(prefix)
                    while True:
                        chunk = response.read(65536)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            except (OSError, http.client.HTTPException):
                if not response_started:
                    self.reply(502, {'error': '后台暂不可用，请检查运行主机'})
                self.close_connection = True
            finally:
                connection.close()

        do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = handle_request

    return Handler


def tailscale():
    binary = shutil.which('tailscale')
    mac = '/Applications/Tailscale.app/Contents/MacOS/Tailscale'
    if not binary and Path(mac).is_file():
        binary = mac
    if not binary:
        raise ValueError('未找到 Tailscale CLI')
    return binary


def configure(config, disable=False):
    u = validate(config); binary = tailscale(); port = str(u.port or 443)
    def get(*args):
        return json.loads(subprocess.check_output([binary,*args], timeout=15))
    status = get('status','--json')
    if status.get('BackendState') != 'Running' or status['Self']['DNSName'].rstrip('.') != u.hostname:
        raise ValueError('Tailscale 未连接，或当前主机与声明不符')
    current = get('serve','status','--json')
    proxy = f'http://127.0.0.1:{config["port"]}'
    configured = current.get('Web',{}).get(f'{u.hostname}:{port}',{}).get('Handlers',{})
    tcp = current.get('TCP',{}).get(port)
    if tcp and (tcp != {'HTTPS':True} or configured != {'/':{'Proxy':proxy}}):
        raise ValueError('该端口已有其他服务，拒绝覆盖')
    if current.get('AllowFunnel',{}).get(f'{u.hostname}:{port}'):
        raise ValueError('该端口已开启 Funnel，拒绝作为个人入口')
    if disable and not tcp:
        print('个人入口已停用'); return
    command = [binary,'serve','--bg',f'--https={port}',proxy]
    if disable:
        command.append('off')
    subprocess.run(command, check=True, timeout=30)
    print('个人入口：' + config['origin'] + '/')


def main(handler_factory=handler):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['check','run','enable','disable'])
    parser.add_argument('--config', default='storage/production/personal/gateway.json')
    parser.add_argument('--manifest', default='tray-deployment.json')
    args = parser.parse_args()
    if args.command == 'check':
        deployment_check(args.manifest); print('部署模式静态检查通过（不代表部署或 iPhone 验收）'); return
    config = json.loads(Path(args.config).read_text()); validate(config)
    if args.command == 'run':
        config['_trayNavigation'] = load_release_navigation()
        server = PersonalServer(('127.0.0.1',config['port']),handler_factory(config))
        server.daemon_threads = True
        signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown,daemon=True).start())
        try:server.serve_forever()
        finally:server.server_close()
    else:
        configure(config,args.command == 'disable')


class PersonalServer(ThreadingHTTPServer):
    """Bound idle sockets and concurrent streaming work even inside a tailnet."""
    daemon_threads = True
    def __init__(self,*args,**kwargs):
        self.slots=threading.BoundedSemaphore(32)
        super().__init__(*args,**kwargs)
    def get_request(self):
        socket,address=super().get_request();socket.settimeout(15);return socket,address
    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request);return
        try:super().process_request(request,address)
        except BaseException:
            self.slots.release();raise
    def process_request_thread(self,request,address):
        try:super().process_request_thread(request,address)
        finally:self.slots.release()


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit('个人访问失败：' + str(error))
