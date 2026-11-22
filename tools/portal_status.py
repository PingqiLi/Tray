"""Read-only checks of the registered entrances, with verified HTTPS.

Only fixed tailnet IPs are dialled. TLS SNI and certificate verification use
the original hostname, so this also works when MagicDNS is unavailable.
No browser credentials, user-provided URLs, or business API calls are used.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit


def _default_config_path():
    override = os.environ.get('TRAY_PORTAL_CONFIG')
    if override:
        return Path(override).expanduser()
    here = Path(__file__).resolve().parent
    # Deployed portal bundles ship their own adjacent portal-targets.json.
    for candidate in (
        here / 'portal-targets.json',
        here.parent / 'local/portal.json',
        here.parent / 'Config/portal.example.json',
    ):
        if candidate.is_file():
            return candidate
    return None


def load_targets(config_path=None):
    path = Path(config_path) if config_path else _default_config_path()
    if path is None or not path.is_file():
        return ()
    data = json.loads(path.read_text())
    entries = data.get('targets')
    if entries is None:
        entries = list(data.get('apps', [])) + list(data.get('services', []))
    result = []
    for item in entries:
        app_id = item.get('id')
        url = item.get('url')
        address = item.get('probeIP') or item.get('address')
        if app_id and url and address:
            result.append((app_id, url, address))
    return tuple(result)


TARGETS = load_targets()


class TailnetConnection(http.client.HTTPSConnection):
    def __init__(self, hostname, port, address):
        super().__init__(hostname, port, timeout=2.5)
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, self.port), timeout=self.timeout)
        try:
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


def response_code(target, method):
    _, url, address = target
    parsed = urlsplit(url)
    connection = TailnetConnection(parsed.hostname, parsed.port or 443, address)
    try:
        connection.request(method, parsed.path or '/', headers={'Connection': 'close'})
        return connection.getresponse().status
    finally:
        connection.close()


def probe(target):
    try:
        code = response_code(target, 'HEAD')
        if code in (405, 501):
            code = response_code(target, 'GET')
        state = 'online' if 200 <= code < 400 or code == 401 else 'restricted' if code == 403 else 'error'
    except (OSError, http.client.HTTPException):
        state = 'offline'
    return {'id': target[0], 'state': state}


class PortalStatus:
    def __init__(self, check=probe, clock=time.monotonic, targets=None):
        self.check = check
        self.clock = clock
        self.targets = tuple(targets) if targets is not None else TARGETS
        self.lock = threading.Lock()
        self.cached = None
        self.expires = 0

    def snapshot(self):
        # Coalesce simultaneous page refreshes; four workers at most per batch.
        with self.lock:
            if self.cached is not None and self.clock() < self.expires:
                return self.cached
            with ThreadPoolExecutor(max_workers=4) as pool:
                apps = list(pool.map(self.check, self.targets))
            self.cached = {'apps': apps, 'checkedAt': datetime.now(timezone.utc).isoformat(), 'refreshAfter': 20}
            self.expires = self.clock() + 20
            return self.cached
