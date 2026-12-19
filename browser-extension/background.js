/* 闲鱼行情雷达 Cookie 导入助手 · 后台：只读取 *.goofish.com 的 Cookie 并拼成 Cookie 请求头 */
'use strict';

const GOOFISH_DOMAIN = 'goofish.com';

function isGoofishDomain(domain) {
  const normalized = String(domain || '').replace(/^\./, '').toLowerCase();
  return normalized === GOOFISH_DOMAIN || normalized.endsWith('.' + GOOFISH_DOMAIN);
}

async function collectGoofishCookies() {
  // 不依赖 domain 过滤器的精确匹配语义：取出后在本地只保留 goofish.com 及其子域名的 Cookie
  const allCookies = await chrome.cookies.getAll({});
  const cookies = (allCookies || []).filter((cookie) => isGoofishDomain(cookie.domain));
  const nowSeconds = Date.now() / 1000;
  // 路径更长的 Cookie 优先（与浏览器发送顺序一致），同名 Cookie 只保留一个
  cookies.sort((a, b) => (b.path || '').length - (a.path || '').length);
  const values = new Map();
  const domains = new Set();
  for (const cookie of cookies) {
    if (!cookie || !cookie.name || cookie.value === undefined || cookie.value === null) continue;
    if (typeof cookie.expirationDate === 'number' && cookie.expirationDate > 0 && cookie.expirationDate < nowSeconds) continue;
    if (values.has(cookie.name)) continue;
    values.set(cookie.name, cookie.value);
    domains.add(cookie.domain || '');
  }
  const pairs = Array.from(values.entries()).map(([name, value]) => `${name}=${value}`);
  return {
    cookie: pairs.join('; '),
    count: pairs.length,
    domains: Array.from(domains).sort(),
  };
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || message.type !== 'collect-goofish-cookies') return undefined;
  collectGoofishCookies()
    .then((result) => sendResponse({ ok: true, ...result }))
    .catch((err) => sendResponse({ ok: false, error: String((err && err.message) || err) }));
  return true;
});
