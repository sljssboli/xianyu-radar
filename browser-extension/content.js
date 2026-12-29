/* 仅在 http://127.0.0.1 与 http://localhost 的行情雷达页面运行：
   响应页面的请求 -> 让后台读取 goofish.com Cookie -> 直接 POST 给本机后端（Cookie 值不暴露给页面脚本）。 */
(function () {
  'use strict';
  if (window.top !== window) return;

  const PAGE_SOURCE = 'xyr-page';
  const EXT_SOURCE = 'xyr-extension';
  const EXT_VERSION = (chrome.runtime.getManifest && chrome.runtime.getManifest().version) || '1.0.0';

  window.addEventListener('message', function (event) {
    if (event.source !== window) return;
    const data = event.data;
    if (!data || data.source !== PAGE_SOURCE) return;
    if (data.type === 'ping') {
      window.postMessage({ source: EXT_SOURCE, type: 'pong', version: EXT_VERSION }, window.location.origin);
      return;
    }
    if (data.type === 'import-cookie') {
      importCookie(data.requestId);
    }
  });

  async function importCookie(requestId) {
    const reply = (payload) => {
      window.postMessage({ source: EXT_SOURCE, type: 'import-result', requestId: requestId, ...payload }, window.location.origin);
    };
    try {
      const collected = await chrome.runtime.sendMessage({ type: 'collect-goofish-cookies' });
      if (!collected || collected.ok === false) {
        reply({ ok: false, message: (collected && collected.error) || '扩展读取 Cookie 失败' });
        return;
      }
      if (!collected.cookie || !collected.count) {
        reply({ ok: false, message: '当前浏览器里没有找到闲鱼（goofish.com）Cookie：请先在 Edge / Chrome 里登录 www.goofish.com，再回到本页重试' });
        return;
      }
      const response = await fetch(window.location.origin + '/api/settings/import-cookie', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: collected.cookie, source: 'extension', user_agent: navigator.userAgent })
      });
      let body = null;
      try { body = await response.json(); } catch (_) { body = null; }
      if (!response.ok) {
        const detail = body && body.detail;
        const message = (detail && detail.message) || ('导入失败（HTTP ' + response.status + '）');
        reply({ ok: false, message: message });
        return;
      }
      reply({ ok: true, count: body.count, length: body.length, changed: body.changed });
    } catch (err) {
      reply({ ok: false, message: String((err && err.message) || err) });
    }
  }
})();
