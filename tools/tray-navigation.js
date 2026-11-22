/* Tray navigation v1. Each application deploys its own immutable copy. */
(() => {
  'use strict';
  const script = document.currentScript;
  if (!script) return;
  const home = new URL(script.dataset.trayHome);
  if (home.username || home.password || home.search || home.hash ||
      !(home.protocol === 'https:' || (home.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(home.hostname)))) return;

  const host = document.getElementById('tray-home-navigation') || document.createElement('div');
  if (host.shadowRoot) return;
  host.id = 'tray-home-navigation';
  // An in-flow bar never covers app controls. Shadow styles cannot restyle an app.
  host.style.cssText = 'display:block;flex:none;position:relative;isolation:isolate;';
  const shadow = host.attachShadow({mode: 'open'});
  shadow.innerHTML = `<style>
    :host{font:14px/1.4 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;color:#21343d;color-scheme:light dark}
    nav{box-sizing:border-box;background:#f2f5f5;border-bottom:1px solid #c8d5d9;padding:calc(4px + env(safe-area-inset-top,0px)) max(12px,env(safe-area-inset-right,0px)) 4px max(12px,env(safe-area-inset-left,0px))}
    div{max-width:1560px;margin:auto}a{box-sizing:border-box;display:inline-flex;align-items:center;gap:8px;min-width:44px;min-height:44px;padding:8px 12px;border:1px solid transparent;border-radius:8px;color:inherit;text-decoration:none;font:inherit;font-weight:600;white-space:nowrap}
    a:hover{background:#e0e9ec}a:active{background:#d0e0e5}a:focus-visible{outline:3px solid #0869ba;outline-offset:-3px}svg{width:18px;height:18px;flex:none}
    @media(prefers-color-scheme:dark){:host{color:#e4ecef}nav{background:#111d22;border-color:#42545c}a:hover{background:#253b45}a:active{background:#34505c}a:focus-visible{outline-color:#7fc1ff}}
    @media print{nav{display:none}}
  </style><nav aria-label="Tray 导航"><div><a rel="noreferrer"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m10 5-7 7 7 7M3 12h18"/></svg><span>返回 Tray</span></a></div></nav>`;
  shadow.querySelector('a').href = home.href;
  if (!host.isConnected) document.body.prepend(host);
  // Full-height workspaces retain their own scrolling and bottom controls.
  const selectors = JSON.parse(script.dataset.trayViewports || '[]');
  if (selectors.length && selectors.every(s => /^[.#][A-Za-z][A-Za-z0-9_-]*$/.test(s))) {
    const style = document.createElement('style');
    style.textContent = selectors.join(',') + '{height:calc(100dvh - var(--tray-navigation-height,54px))!important}';
    document.head.append(style);
  }
  const measure = () => document.documentElement.style.setProperty('--tray-navigation-height', host.getBoundingClientRect().height + 'px');
  measure();
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(measure).observe(host);
  else window.addEventListener('resize', measure, {passive:true});
})();
