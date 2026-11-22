#!/usr/bin/env python3
"""Build the Tray portal only. No dependent app artifacts or service actions."""
import argparse
import html
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def load_portal_config(config_path=None):
    if config_path:
        path = Path(config_path)
    elif (ROOT / 'local/portal.json').is_file():
        path = ROOT / 'local/portal.json'
    else:
        path = ROOT / 'Config/portal.example.json'
    return json.loads(path.read_text()), path


def render_app_card(app):
    app_id = html.escape(app['id'], quote=True)
    name = html.escape(app['name'])
    description = html.escape(app['description'])
    url = html.escape(app['url'], quote=True)
    icon = html.escape(app['icon'], quote=True)
    return (
        f'        <article class="app-record"><a class="app" data-app="{app_id}" href="{url}">\n'
        f'          <div class="app-main"><img src="{icon}" width="52" height="52" alt=""><div class="app-copy"><h2>{name}</h2><p>{description}</p></div></div>\n'
        f'          <div class="app-bottom"><span class="status" data-state="checking"><span class="dot" aria-hidden="true"></span><span class="status-text">检测中</span></span><span class="open-hint" aria-hidden="true">打开应用 <svg viewBox="0 0 24 24"><path d="m9 5 7 7-7 7"/></svg></span></div>\n'
        f'        </a><details class="app-details"><summary aria-label="{name} 的部署与开发资料"><span>部署与开发资料</span><span class="project-state" data-project-status="{app_id}" data-project-state="unknown">项目未标记</span><svg aria-hidden="true" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg></summary><div class="app-information" data-app-information="{app_id}"><p class="information-note">正在读取资料…</p></div></details></article>'
    )


def render_index(config):
    cards = '\n'.join(render_app_card(app) for app in config.get('apps', []))
    return (
        '<!doctype html>\n'
        '<html lang="zh-CN">\n'
        '<head>\n'
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        '  <meta name="color-scheme" content="light dark">\n'
        '  <meta name="theme-color" content="#f2f5f5" media="(prefers-color-scheme: light)">\n'
        '  <meta name="theme-color" content="#111d22" media="(prefers-color-scheme: dark)">\n'
        '  <meta name="apple-mobile-web-app-title" content="Tray">\n'
        '  <title>我的应用 · Tray</title>\n'
        '  <link rel="icon" href="/icons/tray.png" type="image/png">\n'
        '  <link rel="apple-touch-icon" href="/icons/tray.png">\n'
        '  <link rel="stylesheet" href="/style.css">\n'
        '  <script src="/app.js" defer></script>\n'
        '  <script type="module" src="/details.js"></script>\n'
        '</head>\n'
        '<body>\n'
        '  <main>\n'
        '    <header class="masthead">\n'
        '      <a class="brand" href="/" aria-label="Tray 首页"><img src="/icons/tray.png" width="36" height="36" alt=""><span>Tray</span></a>\n'
        '      <a class="services-link" href="/services.html">设置与公共服务</a><span class="private-label"><svg aria-hidden="true" viewBox="0 0 24 24"><rect x="5" y="10" width="14" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>私人入口</span>\n'
        '    </header>\n'
        '    <section aria-labelledby="page-title">\n'
        '      <div class="section-heading">\n'
        '        <div><h1 id="page-title">我的应用</h1><p class="intro">日常工具，都在这里。</p></div>\n'
        '        <button id="refresh" type="button"><svg aria-hidden="true" viewBox="0 0 24 24"><path d="M20 7v5h-5M4 17v-5h5"/><path d="M6.1 7a7 7 0 0 1 11.6-1L20 9M4 15l2.3 3A7 7 0 0 0 18 17"/></svg><span>刷新状态</span></button>\n'
        '      </div>\n'
        '      <nav id="view-switch" class="view-switch" aria-label="资料视图" hidden><button type="button" data-view="apps" aria-pressed="true">应用</button><button type="button" data-view="deployments" aria-pressed="false">部署视图</button></nav>\n'
        '      <nav id="apps-view" class="apps" aria-label="个人应用">\n'
        f'{cards}\n'
        '      </nav>\n'
        '      <section id="deployments-view" hidden aria-labelledby="deployment-title"><h2 id="deployment-title">按主机查看部署</h2><div id="deployment-groups" class="deployment-groups"></div></section>\n'
        '      <p id="information-message" class="information-note">部署与开发资料加载中…</p>\n'
        '      <noscript><p class="notice">启用 JavaScript 后可查看连接状态；应用入口仍可直接打开。</p></noscript>\n'
        '      <div class="status-summary"><p id="status-message">正在检测应用入口…</p><time id="checked-at"></time></div>\n'
        '      <p id="announcement" class="sr-only" role="status" aria-live="polite"></p>\n'
        '    </section>\n'
        '    <footer>\n'
        '      <p>连接 Tailscale，即可从自己的设备访问。<br>状态灯表示入口连通性，登录后功能以各应用为准。</p>\n'
        '      <details><summary>添加到 iPhone 主屏幕</summary><p>在 Safari 中打开此页，点击分享按钮，再选择「添加到主屏幕」。</p></details>\n'
        '    </footer>\n'
        '  </main>\n'
        '</body>\n'
        '</html>\n'
    )


def render_service_card(service):
    app_id = html.escape(service['id'], quote=True)
    name = html.escape(service['name'])
    description = html.escape(service['description'])
    detail = html.escape(service.get('detail', ''))
    url = html.escape(service['url'], quote=True)
    icon = html.escape(service['icon'], quote=True)
    extra = f'<div class="service-description"><p>{detail}</p></div>' if detail else ''
    return (
        f'<article class="app-record"><a class="app" data-app="{app_id}" href="{url}">'
        f'<div class="app-main"><img src="{icon}" width="52" height="52" alt=""><div class="app-copy"><h2>{name}</h2><p>{description}</p></div></div>'
        f'<div class="app-bottom"><span class="status" data-state="checking"><span class="dot" aria-hidden="true"></span><span class="status-text">检测中</span></span><span class="open-hint">管理服务 →</span></div>'
        f'</a>{extra}</article>'
    )


def render_services(config):
    cards = ''.join(render_service_card(s) for s in config.get('services', []))
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        '<meta name="color-scheme" content="light dark"><title>公共服务 · Tray</title>'
        '<link rel="icon" href="/icons/tray.png"><link rel="stylesheet" href="/style.css">'
        '<script src="/app.js" defer></script></head><body><main>'
        '<header class="masthead"><a class="brand" href="/" aria-label="返回 Tray">'
        '<img src="/icons/tray.png" width="36" height="36" alt=""><span>返回 Tray</span></a>'
        '<span class="private-label">设置</span></header>'
        '<section aria-labelledby="page-title"><div class="section-heading"><div>'
        '<h1 id="page-title">公共服务</h1><p class="intro">应用共用的后台能力，在这里管理。</p></div>'
        '<button id="refresh" type="button">刷新状态</button></div>'
        f'<nav class="apps" aria-label="公共服务">{cards}</nav>'
        '<div class="status-summary"><p id="status-message">正在检测服务…</p><time id="checked-at"></time></div>'
        '<p id="announcement" class="sr-only" role="status" aria-live="polite"></p></section>'
        '<footer><p>公共服务不占用日常应用首页。仅限已授权的 Tailscale 账号。</p></footer></main></body></html>\n'
    )


def build(config_path=None, output_dir=None):
    config, source = load_portal_config(config_path)
    output = Path(output_dir) if output_dir else ROOT / 'build/personal-portal'
    output.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / 'tools/portal-entry.py', output / 'personal-access.py')
    shutil.copy2(ROOT / 'tools/personal-access.py', output / 'access-runtime.py')
    shutil.copy2(ROOT / 'tools/portal_status.py', output / 'portal_status.py')
    shutil.copytree(ROOT / 'assets/personal/portal', output / 'web', dirs_exist_ok=True)
    (output / 'web/index.html').write_text(render_index(config))
    (output / 'web/services.html').write_text(render_services(config))

    targets = [
        {'id': item['id'], 'url': item['url'], 'probeIP': item['probeIP']}
        for item in list(config.get('apps', [])) + list(config.get('services', []))
        if item.get('id') and item.get('url') and item.get('probeIP')
    ]
    (output / 'portal-targets.json').write_text(
        json.dumps({'schemaVersion': 1, 'targets': targets}, ensure_ascii=False, indent=2) + '\n'
    )

    catalog = ROOT / 'build/app-information/web.json'
    if catalog.is_file():
        shutil.copy2(catalog, output / 'web/app-information.json')
    else:
        (output / 'web/app-information.json').write_text(json.dumps({'schemaVersion': 1, 'apps': {}}) + '\n')

    icons = output / 'web/icons'
    icons.mkdir(exist_ok=True)
    shutil.copy2(ROOT / 'assets/brand/Tray.iconset/icon_128x128.png', icons / 'tray.png')
    for item in list(config.get('apps', [])) + list(config.get('services', [])):
        icon_source = item.get('iconSource')
        icon_url = item.get('icon', '')
        if icon_source and icon_url.startswith('/icons/'):
            src = ROOT / icon_source
            if src.is_file():
                shutil.copy2(src, icons / Path(icon_url).name)
    print(f'仅Tray入口页产物已准备（配置：{source.relative_to(ROOT) if source.is_relative_to(ROOT) else source}），未部署：{output}')
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=None)
    parser.add_argument('--output', default=None)
    args = parser.parse_args()
    build(args.config, args.output)


if __name__ == '__main__':
    main()
