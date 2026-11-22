(() => {
  'use strict';
  const cards = [...document.querySelectorAll('[data-app]')];
  const button = document.getElementById('refresh');
  const message = document.getElementById('status-message');
  const checked = document.getElementById('checked-at');
  const announcement = document.getElementById('announcement');
  const labels = { online: '可访问', offline: '未连接', error: '服务异常', restricted: '需要授权', unknown: '未确认' };
  let timer;
  let controller;
  let lastSummary = '';

  function setState(card, state) {
    const badge = card.querySelector('.status');
    badge.dataset.state = state;
    badge.querySelector('.status-text').textContent = labels[state];
  }

  async function refresh(manual = false) {
    if (controller || document.hidden) return;
    clearTimeout(timer);
    controller = new AbortController();
    button.disabled = true;
    button.setAttribute('aria-busy', 'true');
    const timeout = setTimeout(() => controller?.abort(), 9000);
    try {
      const response = await fetch('/api/apps/status', { signal: controller.signal, cache: 'no-store', credentials: 'same-origin' });
      if (!response.ok) throw new Error('status unavailable');
      const result = await response.json();
      const date = new Date(result.checkedAt);
      if (!Array.isArray(result.apps) || !Number.isFinite(date.getTime()) || Date.now() - date.getTime() > 60000) throw new Error('invalid status');
      for (const card of cards) {
        const item = result.apps.find(app => app.id === card.dataset.app);
        setState(card, item && Object.hasOwn(labels, item.state) ? item.state : 'unknown');
      }
      const online = cards.filter(card => card.querySelector('.status').dataset.state === 'online').length;
      const summary = `${cards.length} 个入口，${online} 个可访问`;
      message.textContent = summary;
      checked.dateTime = date.toISOString();
      checked.textContent = `${date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })} 更新`;
      if (manual || (lastSummary && summary !== lastSummary)) announcement.textContent = summary;
      lastSummary = summary;
    } catch {
      cards.forEach(card => setState(card, 'unknown'));
      message.textContent = '暂时无法检测，仍可点击入口打开';
      checked.textContent = '';
      checked.removeAttribute('datetime');
      if (manual) announcement.textContent = '状态检测失败，请检查 Tailscale 连接后重试。';
    } finally {
      clearTimeout(timeout);
      controller = null;
      button.disabled = false;
      button.removeAttribute('aria-busy');
      if (!document.hidden) timer = setTimeout(refresh, 20000);
    }
  }

  button.addEventListener('click', () => refresh(true));
  document.addEventListener('visibilitychange', () => {
    clearTimeout(timer);
    if (document.hidden) controller?.abort();
    else refresh();
  });
  window.addEventListener('pagehide', () => { clearTimeout(timer); controller?.abort(); });
  window.addEventListener('pageshow', () => refresh());
  refresh();
})();
