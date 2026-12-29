/* 闲鱼行情雷达 Cookie 导入助手 · 弹窗 */
'use strict';

const portInput = document.getElementById('port');
const goButton = document.getElementById('go');
const statusBox = document.getElementById('status');

function setStatus(kind, text) {
  statusBox.className = 'status ' + kind;
  statusBox.textContent = text;
}

chrome.storage.local.get({ port: 8000 }).then((saved) => {
  portInput.value = String(saved.port || 8000);
});

portInput.addEventListener('change', () => {
  const port = Number(portInput.value);
  if (Number.isInteger(port) && port > 0 && port < 65536) chrome.storage.local.set({ port });
});

goButton.addEventListener('click', async () => {
  const port = Number(portInput.value) || 8000;
  goButton.disabled = true;
  setStatus('info', '正在读取当前浏览器的闲鱼 Cookie…');
  try {
    const collected = await chrome.runtime.sendMessage({ type: 'collect-goofish-cookies' });
    if (!collected || collected.ok === false) throw new Error((collected && collected.error) || '读取 Cookie 失败');
    if (!collected.cookie || !collected.count) {
      throw new Error('当前浏览器里没有找到闲鱼（goofish.com）Cookie：请先在当前浏览器登录 www.goofish.com，再点击重试。');
    }
    const endpoints = ['http://127.0.0.1:' + port, 'http://localhost:' + port];
    let response = null, lastError = null;
    for (const base of endpoints) {
      try {
        response = await fetch(base + '/api/settings/import-cookie', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: collected.cookie, source: 'extension-popup', user_agent: navigator.userAgent })
        });
        break;
      } catch (err) {
        lastError = err;
      }
    }
    if (!response) {
      throw new Error('无法连接本机行情雷达（端口 ' + port + '）：请确认程序已启动，且端口填写正确。' + (lastError ? ' ' + lastError.message : ''));
    }
    const body = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = body && body.detail;
      throw new Error((detail && detail.message) || ('导入失败（HTTP ' + response.status + '）'));
    }
    setStatus('ok', '导入成功：共 ' + body.count + ' 项闲鱼 Cookie（' + body.length + ' 字符）。\n回到行情雷达「设置」页刷新即可看到「已配置 Cookie」，之后对闲鱼数据源的监控项点击「立即巡检」。');
  } catch (err) {
    setStatus('err', String((err && err.message) || err));
  } finally {
    goButton.disabled = false;
  }
});
