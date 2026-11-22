#!/usr/bin/env python3
"""App-owned Tray navigation v1. No history/referrer/query-derived destinations."""
import argparse
import hashlib
import html
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ASSET_PATH = '/__tray/navigation.js'
MAX_HTML = 512 * 1024
MARKER = b'id="tray-navigation-bootstrap"'


def validate(value):
    if type(value.get('schemaVersion')) is not int or value['schemaVersion'] != 1 or not re.fullmatch(r'[a-z0-9]+(?:[.-][a-z0-9]+)*', value.get('appId', '')):
        raise ValueError('Tray 导航声明缺少版本或应用身份')
    target = value.get('homeURL', '')
    parsed = urlsplit(target)
    if (not target or any(c.isspace() or ord(c) < 32 for c in target) or '\\' in target
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or not parsed.hostname or not 0 < (parsed.port or 443) < 65536
            or (parsed.scheme != 'https' and not (parsed.scheme == 'http' and parsed.hostname in {'localhost', '127.0.0.1', '::1'}))):
        raise ValueError('Tray 首页必须是固定 HTTPS 地址或本机 HTTP 地址，不含凭据、查询或片段')
    selectors = value.get('viewportSelectors', [])
    if (not isinstance(selectors, list) or len(selectors) > 8
            or any(not isinstance(s, str) or not re.fullmatch(r'[.#][A-Za-z][A-Za-z0-9_-]*', s) for s in selectors)):
        raise ValueError('视口适配仅接受应用声明的简单 class / id 选择器')
    return value


class Navigation:
    def __init__(self, declaration, javascript):
        self.declaration = validate(declaration)
        self.javascript = javascript

    def inject(self, body, asset_url=ASSET_PATH):
        # Only bounded HTML documents are transformed; business streams stay intact.
        if len(body) > MAX_HTML:
            return body
        attrs = {'id': 'tray-navigation-bootstrap', 'src': asset_url,
                 'data-tray-home': self.declaration['homeURL'],
                 'data-tray-viewports': json.dumps(self.declaration.get('viewportSelectors', []))}
        tag = ('<script ' + ' '.join(f'{k}="{html.escape(v, quote=True)}"' for k, v in attrs.items())
               + ' defer></script>').encode()
        fallback = ('<div id="tray-home-navigation" style="display:block;padding:4px 12px;background:#f2f5f5;color:#21343d">'
                    '<nav aria-label="Tray 导航"><a style="display:inline-flex;align-items:center;min-height:44px;color:inherit" '
                    'rel="noreferrer" href="' + html.escape(self.declaration['homeURL'], quote=True)
                    + '">返回 Tray</a></nav></div>').encode()
        if MARKER in body:
            body = re.sub(rb'<script id="tray-navigation-bootstrap"[^>]*></script>', lambda _: tag, body, count=1)
            return re.sub(rb'<div id="tray-home-navigation"[^>]*><nav\b[^>]*>.*?</nav></div>', lambda _: fallback, body, count=1, flags=re.S)
        end = re.search(rb'</head\s*>', body, re.I)
        if end:
            body = body[:end.start()] + tag + b'\n' + body[end.start():]
        start = re.search(rb'<body(?:\s[^>]*)?>', body, re.I)
        if start:
            return body[:start.end()] + (b'' if end else tag) + fallback + body[start.end():]
        return body


def load(directory, declaration=None):
    directory = Path(directory)
    path = Path(declaration) if declaration else directory / 'tray-navigation.json'
    if not path.exists():
        return None
    script = directory / 'tray-navigation.js'
    if path.is_symlink() or script.is_symlink() or path.stat().st_size > 8192 or script.stat().st_size > 32768:
        raise ValueError('导航产物大小或路径无效')
    return Navigation(json.loads(path.read_text()), script.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['check', 'inject'])
    parser.add_argument('--config', required=True)
    parser.add_argument('--html')
    parser.add_argument('--assets')
    args = parser.parse_args()
    nav = load(Path(__file__).parent, args.config)
    if nav is None:
        raise ValueError('缺少导航声明')
    if args.command == 'inject':
        page, assets = Path(args.html), Path(args.assets)
        body = page.read_bytes()
        if len(body) > MAX_HTML:
            raise ValueError('入口 HTML 超过导航适配大小上限')
        name = 'navigation-' + hashlib.sha256(nav.javascript).hexdigest()[:16] + '.js'
        assets.mkdir(parents=True, exist_ok=True)
        (assets / name).write_bytes(nav.javascript)
        transformed = nav.inject(body, '/__tray/' + name)
        if MARKER not in transformed:
            raise ValueError('入口缺少 HTML head / body')
        temporary = page.with_name(page.name + '.tray-tmp')
        temporary.write_bytes(transformed)
        temporary.replace(page)
    print('Tray 导航检查通过' if args.command == 'check' else 'Tray 返回入口已加入本应用 HTML')


if __name__ == '__main__':
    main()
