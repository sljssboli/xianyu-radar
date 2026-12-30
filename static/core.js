/* 闲鱼行情雷达 · 前端核心：API、格式化、弹窗、路由、全局状态 */
(function () {
  'use strict';

  var Radar = {};
  window.Radar = Radar;

  // ------------------------------------------------------------- state & ctx
  Radar.pages = {};
  Radar.currentActions = {};
  Radar.state = { status: null, system: null, monitors: null, route: null };
  Radar.routeToken = 0;
  Radar._cleanupFns = [];
  Radar._statusListeners = [];
  Radar.uiState = {};

  // ----------------------------------------------------------------- helpers
  function esc(value) {
    if (value === null || value === undefined) return '';
    return String(value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function icon(name, cls) {
    return '<svg class="icon' + (cls ? ' ' + cls : '') + '"><use href="#i-' + name + '"/></svg>';
  }
  function isNum(v) {
    return v !== null && v !== undefined && v !== '' && isFinite(Number(v));
  }
  function fmtMoney(v) {
    if (!isNum(v)) return '—';
    var n = Number(v);
    var hasDecimals = Math.abs(n - Math.round(n)) > 0.004;
    return '¥' + n.toLocaleString('zh-CN', { minimumFractionDigits: hasDecimals ? 2 : 0, maximumFractionDigits: 2 });
  }
  function fmtNum(v, digits) {
    if (!isNum(v)) return '—';
    var d = digits === undefined ? 1 : digits;
    return Number(v).toLocaleString('zh-CN', { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function fmtInt(v) {
    if (!isNum(v)) return '—';
    return Math.round(Number(v)).toLocaleString('zh-CN');
  }
  function fmtPct(v, digits) {
    if (!isNum(v)) return '—';
    return Number(v).toFixed(digits === undefined ? 1 : digits) + '%';
  }
  function pad2(n) { return n < 10 ? '0' + n : '' + n; }
  function toDate(iso) {
    if (!iso) return null;
    var d = new Date(iso);
    return isNaN(d.getTime()) ? null : d;
  }
  function fmtTime(iso, withSeconds) {
    var d = toDate(iso);
    if (!d) return '—';
    var now = new Date();
    var base = pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + ':' + pad2(d.getMinutes());
    if (withSeconds) base += ':' + pad2(d.getSeconds());
    if (d.getFullYear() !== now.getFullYear()) base = d.getFullYear() + '-' + base;
    return base;
  }
  function fmtFull(iso) {
    var d = toDate(iso);
    if (!d) return '—';
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' +
      pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds());
  }
  function fmtClock(iso) {
    var d = toDate(iso);
    if (!d) return '—';
    return pad2(d.getHours()) + ':' + pad2(d.getMinutes()) + ':' + pad2(d.getSeconds());
  }
  function timeAgo(iso) {
    var d = toDate(iso);
    if (!d) return '—';
    var diff = (Date.now() - d.getTime()) / 1000;
    var future = diff < 0;
    diff = Math.abs(diff);
    var text;
    if (diff < 45) text = future ? '即将' : '刚刚';
    else if (diff < 3600) text = Math.round(diff / 60) + ' 分钟';
    else if (diff < 86400) text = Math.round(diff / 3600) + ' 小时';
    else text = Math.round(diff / 86400) + ' 天';
    if (text === '刚刚' || text === '即将') return text;
    return future ? text + '后' : text + '前';
  }
  function fmtDurationSec(sec) {
    if (!isNum(sec)) return '—';
    sec = Math.max(0, Math.round(Number(sec)));
    if (sec < 60) return sec + ' 秒';
    if (sec < 3600) return Math.floor(sec / 60) + ' 分 ' + (sec % 60) + ' 秒';
    var h = Math.floor(sec / 3600);
    var m = Math.floor((sec % 3600) / 60);
    return h + ' 小时' + (m ? ' ' + m + ' 分' : '');
  }
  function fmtDurationMs(ms) {
    if (!isNum(ms)) return '—';
    ms = Number(ms);
    if (ms < 1000) return Math.round(ms) + ' ms';
    if (ms < 60000) return (ms / 1000).toFixed(1) + ' 秒';
    return fmtDurationSec(ms / 1000);
  }
  function deltaChip(delta, pct) {
    if (!isNum(delta)) return '<span class="delta flat">—</span>';
    var n = Number(delta);
    if (Math.abs(n) < 0.005) return '<span class="delta flat">持平</span>';
    var cls = n > 0 ? 'up' : 'down';
    var arrow = n > 0 ? '▲' : '▼';
    var sign = n > 0 ? '+' : '';
    var pctText = isNum(pct) ? ' ' + sign + Number(pct).toFixed(2) + '%' : '';
    return '<span class="delta ' + cls + '" title="较上一次行情采样">' + arrow + ' ' + sign + Math.abs(n).toFixed(1) + pctText + '</span>';
  }
  function truncate(text, max) {
    text = String(text || '');
    return text.length > max ? text.slice(0, max - 1) + '…' : text;
  }
  function sourceBadge(source) {
    return source === 'xianyu'
      ? '<span class="badge xianyu" title="来自闲鱼公开页的真实搜索结果（使用本机自备的登录 Cookie）">' + icon('wifi', 'xs') + '闲鱼公开页</span>'
      : '<span class="badge demo" title="内置模拟数据：不访问闲鱼，不是真实挂牌与价格，在闲鱼上找不到对应商品">' + icon('database', 'xs') + '演示数据 · 非真实行情</span>';
  }
  var RUN_STATUS_TEXT = {
    success: '成功', partial: '部分成功', blocked: '触发风控', failed: '失败', skipped: '已跳过', running: '运行中'
  };
  function runStatusHtml(status) {
    var label = RUN_STATUS_TEXT[status] || status || '未知';
    return '<span class="run-status"><span class="run-dot ' + esc(status) + '"></span>' + esc(label) + '</span>';
  }
  function levelBadge(level) {
    var map = { info: 'muted', debug: 'outline', warn: 'warn', warning: 'warn', error: 'bad' };
    var text = { info: '信息', debug: '调试', warn: '警告', warning: '警告', error: '错误' };
    return '<span class="badge ' + (map[level] || 'muted') + '">' + (text[level] || esc(level)) + '</span>';
  }
  function bucketLabel(bucket, date) {
    var d = toDate(date);
    if (!d) return '';
    if (bucket === 'hour') return pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + ':00';
    if (bucket === '6h') return pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + '时';
    return pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }
  function bucketAxisLabel(bucket, date) {
    var d = toDate(date);
    if (!d) return '';
    if (bucket === 'hour') return pad2(d.getHours()) + ':00';
    if (bucket === '6h') return pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + 'h';
    return pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }
  function bucketTooltip(bucket, point) {
    var d = toDate(point.t);
    if (!d) return '';
    if (bucket === 'hour') return pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + ':00–' + pad2(d.getHours()) + ':59';
    if (bucket === '6h') {
      var end = toDate(point.t_end);
      return pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' ' + pad2(d.getHours()) + '时 – ' + (end ? pad2(end.getHours()) + '时' : '');
    }
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate()) + ' 全天';
  }

  // 闲鱼旧商品链接（超过 1 天）更容易触发平台风控，界面不再提供可点击入口
  Radar.isStaleItemLink = function (ts) {
    if (!ts) return false;
    var t = new Date(ts).getTime();
    return !isNaN(t) && (Date.now() - t) > 24 * 3600 * 1000;
  };

  Radar.esc = esc;
  Radar.icon = icon;
  Radar.isNum = isNum;
  Radar.fmtMoney = fmtMoney;
  Radar.fmtNum = fmtNum;
  Radar.fmtInt = fmtInt;
  Radar.fmtPct = fmtPct;
  Radar.fmtTime = fmtTime;
  Radar.fmtFull = fmtFull;
  Radar.fmtClock = fmtClock;
  Radar.timeAgo = timeAgo;
  Radar.fmtDurationSec = fmtDurationSec;
  Radar.fmtDurationMs = fmtDurationMs;
  Radar.deltaChip = deltaChip;
  Radar.truncate = truncate;
  Radar.sourceBadge = sourceBadge;
  Radar.runStatusHtml = runStatusHtml;
  Radar.levelBadge = levelBadge;
  Radar.bucketLabel = bucketLabel;
  Radar.bucketAxisLabel = bucketAxisLabel;
  Radar.bucketTooltip = bucketTooltip;

  // --------------------------------------------------------------------- API
  function ApiError(message, status, code, detail) {
    this.name = 'ApiError';
    this.message = message;
    this.status = status;
    this.code = code || 'error';
    this.detail = detail || null;
  }
  ApiError.prototype = Object.create(Error.prototype);

  function buildQuery(params) {
    if (!params) return '';
    var parts = [];
    Object.keys(params).forEach(function (k) {
      var v = params[k];
      if (v === undefined || v === null || v === '') return;
      parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(v));
    });
    return parts.length ? '?' + parts.join('&') : '';
  }

  async function request(method, path, body) {
    var opts = { method: method, headers: { 'Accept': 'application/json' } };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    var res;
    try {
      res = await fetch(path, opts);
    } catch (err) {
      throw new ApiError('无法连接后端服务，请确认「闲鱼行情雷达」仍在运行', 0, 'network');
    }
    var text = await res.text();
    var data = null;
    if (text) {
      try { data = JSON.parse(text); } catch (_) { data = null; }
    }
    if (!res.ok) {
      var d = data && data.detail;
      var message = '请求失败（HTTP ' + res.status + '）';
      var code = 'http_' + res.status;
      if (d && typeof d === 'object') {
        if (d.message) message = d.message;
        if (d.code) code = d.code;
      } else if (typeof d === 'string' && d) {
        message = d;
      }
      throw new ApiError(message, res.status, code, d);
    }
    return data;
  }

  Radar.ApiError = ApiError;
  Radar.api = {
    request: request,
    health: function () { return request('GET', '/api/health'); },
    systemInfo: function () { return request('GET', '/api/system/info'); },
    overview: function () { return request('GET', '/api/overview'); },
    monitors: function () { return request('GET', '/api/monitors'); },
    monitor: function (id) { return request('GET', '/api/monitors/' + encodeURIComponent(id)); },
    createMonitor: function (body) { return request('POST', '/api/monitors', body); },
    updateMonitor: function (id, body) { return request('PATCH', '/api/monitors/' + encodeURIComponent(id), body); },
    deleteMonitor: function (id) { return request('DELETE', '/api/monitors/' + encodeURIComponent(id)); },
    runMonitor: function (id) { return request('POST', '/api/monitors/' + encodeURIComponent(id) + '/run'); },
    recheckEnded: function (id, body) { return request('POST', '/api/monitors/' + encodeURIComponent(id) + '/recheck-ended', body || {}); },
    favoriteMonitor: function (id, favorite) {
      var body = {};
      if (favorite !== undefined && favorite !== null) body.favorite = favorite;
      return request('POST', '/api/monitors/' + encodeURIComponent(id) + '/favorite', body);
    },
    series: function (id, range) { return request('GET', '/api/monitors/' + encodeURIComponent(id) + '/series' + buildQuery({ range: range })); },
    listings: function (id, params) { return request('GET', '/api/monitors/' + encodeURIComponent(id) + '/listings' + buildQuery(params)); },
    transactions: function (id, limit) { return request('GET', '/api/monitors/' + encodeURIComponent(id) + '/transactions' + buildQuery({ limit: limit })); },
    frequency: function (id) { return request('GET', '/api/monitors/' + encodeURIComponent(id) + '/frequency'); },
    listing: function (id) { return request('GET', '/api/listings/' + encodeURIComponent(id)); },
    favoriteListing: function (id, favorite) {
      var body = {};
      if (favorite !== undefined && favorite !== null) body.favorite = favorite;
      return request('POST', '/api/listings/' + encodeURIComponent(id) + '/favorite', body);
    },
    excludeListing: function (id, excluded) {
      return request('POST', '/api/listings/' + encodeURIComponent(id) + '/exclude', { excluded: excluded !== false });
    },
    blockSeller: function (id) {
      return request('POST', '/api/listings/' + encodeURIComponent(id) + '/block-seller');
    },
    favorites: function () { return request('GET', '/api/favorites'); },
    activity: function (params) { return request('GET', '/api/activity' + buildQuery(params)); },
    crawlerStatus: function () { return request('GET', '/api/crawler/status'); },
    pause: function (paused) { return request('POST', '/api/crawler/pause', { paused: !!paused }); },
    tick: function () { return request('POST', '/api/crawler/tick'); },
    clearCooldown: function () { return request('POST', '/api/crawler/clear-cooldown'); },
    runs: function (params) { return request('GET', '/api/runs' + buildQuery(params)); },
    logs: function (params) { return request('GET', '/api/logs' + buildQuery(params)); },
    verifyRuns: function (params) { return request('GET', '/api/verify-runs' + buildQuery(params)); },
    verifyLogs: function (params) { return request('GET', '/api/verify-logs' + buildQuery(params)); },
    settings: function () { return request('GET', '/api/settings'); },
    saveCrawlerSettings: function (body) { return request('PUT', '/api/settings/crawler', body); },
    saveAISettings: function (body) { return request('PUT', '/api/settings/ai', body); },
    testAISettings: function (body) { return request('POST', '/api/settings/ai/test', body || {}); },
    aiSuggest: function (id, listingIds) { return request('POST', '/api/monitors/' + encodeURIComponent(id) + '/ai-suggest', { listing_ids: listingIds || [] }); },
    importCookie: function (text, source) { return request('POST', '/api/settings/import-cookie', { text: text, source: source || 'manual' }); },
    testSource: function (body) { return request('POST', '/api/settings/test-source', body); },
    resetDemo: function () { return request('POST', '/api/demo/reset'); }
  };

  // ------------------------------------------------------------------- toast
  var TOAST_ICON = { success: 'check', error: 'alert', warn: 'alert', info: 'info' };
  Radar.toast = function (message, type, ms) {
    type = type || 'info';
    var root = document.getElementById('toast-root');
    if (!root) return;
    var el = document.createElement('div');
    el.className = 'toast ' + type;
    el.innerHTML = icon(TOAST_ICON[type] || 'info') + '<div>' + esc(message) + '</div>';
    root.appendChild(el);
    while (root.children.length > 4) root.removeChild(root.firstChild);
    setTimeout(function () {
      el.classList.add('out');
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 220);
    }, ms || (type === 'error' ? 4500 : 3200));
  };

  // ------------------------------------------------------------------- modal
  var activeModal = null;
  var modalKeyHandler = null;

  function closeModal(result) {
    if (!activeModal) return;
    var m = activeModal;
    activeModal = null;
    if (modalKeyHandler) { document.removeEventListener('keydown', modalKeyHandler); modalKeyHandler = null; }
    document.body.style.overflow = '';
    if (m.root) m.root.innerHTML = '';
    if (m.resolve && !m.resolved) { m.resolved = true; m.resolve(result); }
  }
  Radar.closeModal = function () { closeModal(undefined); };

  Radar.openModal = function (opts) {
    closeModal(undefined);
    var root = document.getElementById('modal-root');
    var sizeCls = opts.size === 'wide' ? ' wide' : opts.size === 'narrow' ? ' narrow' : '';
    root.innerHTML =
      '<div class="modal-backdrop" data-modal-backdrop>' +
        '<div class="modal' + sizeCls + '" role="dialog" aria-modal="true" aria-label="' + esc(opts.title) + '">' +
          '<div class="modal-head">' +
            '<div class="modal-title">' + esc(opts.title) + '</div>' +
            '<button type="button" class="icon-btn" data-modal-close aria-label="关闭">' + icon('x') + '</button>' +
          '</div>' +
          '<div class="modal-body">' + (opts.body || '') + '</div>' +
          (opts.footer ? '<div class="modal-foot">' + opts.footer + '</div>' : '') +
        '</div>' +
      '</div>';
    var backdrop = root.querySelector('[data-modal-backdrop]');
    var dialog = root.querySelector('.modal');
    activeModal = { root: root, dialog: dialog, resolve: opts.resolve || null, resolved: false };
    dialog.addEventListener('click', function (e) {
      if (e.target.closest('[data-modal-close]')) closeModal(undefined);
    });
    if (opts.dismissable !== false) {
      backdrop.addEventListener('mousedown', function (e) {
        if (e.target === e.currentTarget) closeModal(undefined);
      });
    }
    modalKeyHandler = function (e) {
      if (e.key === 'Escape' && opts.dismissable !== false) { e.preventDefault(); closeModal(undefined); }
    };
    document.addEventListener('keydown', modalKeyHandler);
    document.body.style.overflow = 'hidden';
    if (opts.onMount) opts.onMount(dialog);
    return dialog;
  };

  Radar.confirm = function (opts) {
    return new Promise(function (resolve) {
      Radar.openModal({
        title: opts.title || '请确认',
        size: 'narrow',
        body: '<div style="font-size:13.5px;line-height:1.7;color:var(--text-2)">' + (opts.html || esc(opts.message || '')) + '</div>',
        footer: '<button type="button" class="btn ghost" data-modal-close>' + esc(opts.cancelText || '取消') + '</button>' +
          '<button type="button" class="btn ' + (opts.danger ? 'danger-solid' : 'primary') + '" data-confirm>' + esc(opts.confirmText || '确定') + '</button>',
        resolve: function (v) { resolve(v === true); },
        onMount: function (dialog) {
          dialog.querySelector('[data-confirm]').addEventListener('click', function () { closeModal(true); });
        }
      });
    });
  };

  // ------------------------------------------------------------- chrome (nav)
  var PAGE_META = {
    dashboard: { title: '总览', subtitle: '品类均价、最低价、买卖频率与成交动态' },
    monitors: { title: '监控项', subtitle: '管理监控品类、最低价与目标价提醒' },
    detail: { title: '监控详情', subtitle: '价格曲线、挂牌商品、成交与频率分析' },
    favorites: { title: '收藏夹', subtitle: '收藏的品类与商品，对比收藏价与当前价格' },
    activity: { title: '买卖动态', subtitle: '成交与下架记录' },
    runs: { title: '巡检与日志', subtitle: '巡检记录、详情核实与运行日志' },
    settings: { title: '设置', subtitle: '多端访问、拟人化节奏、闲鱼数据源与系统信息' }
  };
  Radar.PAGE_META = PAGE_META;

  Radar.setHeader = function (title, subtitle) {
    var h = document.getElementById('page-title');
    var p = document.getElementById('page-subtitle');
    if (h) h.textContent = title || '';
    if (p) p.textContent = subtitle || '';
    document.title = (title ? title + ' · ' : '') + '闲鱼行情雷达';
  };

  Radar.setActiveNav = function (key) {
    document.querySelectorAll('[data-nav]').forEach(function (el) {
      el.classList.toggle('active', el.getAttribute('data-nav') === key);
    });
  };

  Radar.updateChrome = function (status) {
    if (!status) return;
    var pill = document.getElementById('crawler-pill');
    var btn = document.getElementById('pause-btn');
    var side = document.getElementById('sidebar-status-text');
    var cls = '', text = '', sideText = '';
    if (status.running) {
      cls = 'running';
      var cur = status.current || {};
      if (cur.task === 'recheck') {
        var progress = cur.total ? '（' + (cur.checked || 0) + '/' + cur.total + '）' : '';
        text = '核实中：' + (cur.monitor_name || '…') + progress;
        sideText = '正在核实「' + (cur.monitor_name || '…') + '」的待定记录' + progress + '，核实结束前巡检会等待。';
      } else if (cur.task === 'verify') {
        var verifyProgress = cur.total ? '（' + (cur.checked || 0) + '/' + cur.total + '）' : '';
        text = '低频核实中' + verifyProgress;
        sideText = '正在后台低频核实搜索中消失的挂牌详情状态' + verifyProgress + '，核实结束前巡检会等待。';
      } else {
        text = '巡检中：' + (cur.monitor_name || '…');
        sideText = '正在巡检「' + (cur.monitor_name || '…') + '」，其他任务会等待本次结束。';
      }
    } else if (status.cooldown_until) {
      cls = 'cooldown';
      text = '风控冷却 ' + fmtDurationSec(status.cooldown_remaining_seconds);
      sideText = '平台要求安全校验，已停止访问并冷却至 ' + fmtTime(status.cooldown_until) + '。不会尝试绕过验证。';
    } else if (status.paused) {
      cls = 'paused';
      text = '调度已暂停';
      sideText = '自动调度已暂停，手动巡检仍可执行。';
    } else if (!status.scheduler_enabled) {
      cls = 'paused';
      text = '调度未启用';
      sideText = '自动调度未启用，可在设置中开启。';
    } else if (!status.in_active_hours) {
      cls = 'paused';
      text = '夜间休眠';
      sideText = '当前不在活跃时段，到点后自动恢复巡检。下次计划：' + (status.next_crawl_at ? fmtTime(status.next_crawl_at) : '—');
    } else if (status.last_run && status.last_run.status === 'failed') {
      cls = 'failed';
      text = '上次巡检失败';
      sideText = '最近一次巡检失败：' + (status.last_run.message || '未知原因') + '。打开监控详情 →「巡检记录」可查看完整日志与失败原因。';
    } else {
      text = status.next_crawl_at ? '下次 ' + timeAgo(status.next_crawl_at) : '调度运行中';
      sideText = '每 ' + status.tick_seconds + ' 秒检查到期任务 · 今日请求 ' + status.daily_budget.used + '/' + (status.daily_budget.limit || '∞') + ' · 下次计划 ' + (status.next_crawl_at ? fmtTime(status.next_crawl_at) : '—');
    }
    if (pill) {
      pill.className = 'status-pill ' + cls;
      pill.innerHTML = '<span class="dot"></span><span>' + esc(text) + '</span>';
      pill.title = text;
    }
    if (side) side.textContent = sideText;
    if (btn) {
      btn.innerHTML = status.paused
        ? icon('play') + '<span>恢复调度</span>'
        : icon('pause') + '<span>暂停调度</span>';
      btn.setAttribute('data-paused', status.paused ? '1' : '0');
      btn.title = status.paused ? '恢复自动巡检调度' : '暂停自动巡检调度';
    }
  };

  Radar.togglePause = async function () {
    try {
      var status = Radar.state.status || await Radar.api.crawlerStatus();
      var next = await Radar.api.pause(!status.paused);
      Radar.state.status = next;
      Radar.updateChrome(next);
      Radar.toast(next.paused ? '已暂停自动巡检调度（手动巡检仍可执行）' : '已恢复自动巡检调度', 'success');
      await Radar.refreshRoute({ scroll: false });
    } catch (err) {
      Radar.toast(err.message || '操作失败', 'error');
    }
  };

  // ------------------------------------------------------------------ router
  Radar.parseHash = function () {
    var raw = location.hash.replace(/^#\/?/, '');
    if (!raw) raw = 'dashboard';
    var idx = raw.indexOf('?');
    var pathPart = idx >= 0 ? raw.slice(0, idx) : raw;
    var queryPart = idx >= 0 ? raw.slice(idx + 1) : '';
    var segments = [];
    pathPart.split('/').forEach(function (seg) {
      if (seg) {
        try { segments.push(decodeURIComponent(seg)); } catch (_) { segments.push(seg); }
      }
    });
    var query = {};
    new URLSearchParams(queryPart).forEach(function (v, k) { query[k] = v; });
    return { segments: segments, query: query };
  };

  Radar.resolveRoute = function () {
    var parsed = Radar.parseHash();
    var seg = parsed.segments;
    var head = seg[0] || 'dashboard';
    if (head === 'monitors' && seg.length >= 2) {
      return { page: 'detail', params: { id: seg[1] }, query: parsed.query };
    }
    // 旧链接兼容：#/activity?tab=runs|logs 曾把巡检记录与运行日志放在买卖动态里
    if (head === 'activity' && (parsed.query.tab === 'runs' || parsed.query.tab === 'logs')) {
      return { page: 'runs', params: {}, query: parsed.query };
    }
    if (['dashboard', 'monitors', 'favorites', 'activity', 'runs', 'settings'].indexOf(head) >= 0) {
      return { page: head, params: {}, query: parsed.query };
    }
    return { page: 'dashboard', params: {}, query: {} };
  };

  Radar.setQuery = function (patch) {
    var parsed = Radar.parseHash();
    var merged = Object.assign({}, parsed.query, patch);
    var qs = new URLSearchParams();
    Object.keys(merged).forEach(function (k) {
      var v = merged[k];
      if (v === undefined || v === null || v === '') return;
      qs.set(k, String(v));
    });
    var qsText = qs.toString();
    var path = parsed.segments.join('/') || 'dashboard';
    var newHash = '#/' + path + (qsText ? '?' + qsText : '');
    history.replaceState(null, '', newHash);
  };

  Radar.cleanupPage = function () {
    while (Radar._cleanupFns.length) {
      var fn = Radar._cleanupFns.pop();
      try { fn(); } catch (_) { /* ignore */ }
    }
    if (window.RadarCharts && RadarCharts.disposeAll) RadarCharts.disposeAll();
    Radar.currentActions = {};
    Radar._statusListeners = [];
  };

  Radar.errorBoxHTML = function (err, retryLabel) {
    var notFound = err && err.status === 404;
    return '<div class="error-box">' +
      '<div class="empty-icon">' + icon(notFound ? 'search' : 'alert') + '</div>' +
      '<strong style="font-size:16px">' + (notFound ? '没有找到这个内容' : '加载失败') + '</strong>' +
      '<p>' + esc((err && err.message) || '发生未知错误，请稍后重试') + '</p>' +
      '<button type="button" class="btn primary" data-retry>' + icon('refresh') + '<span>' + esc(retryLabel || '重新加载') + '</span></button>' +
      '</div>';
  };

  Radar.renderRoute = async function (opts) {
    opts = opts || {};
    var token = ++Radar.routeToken;
    Radar.cleanupPage();
    var route = Radar.resolveRoute();
    Radar.state.route = route;
    var meta = PAGE_META[route.page] || PAGE_META.dashboard;
    Radar.setActiveNav(route.page === 'detail' ? 'monitors' : route.page);
    Radar.setHeader(meta.title, meta.subtitle);
    var view = document.getElementById('view');
    if (!view) return;
    if (!opts.silent) {
      view.innerHTML = '<div class="page-loading"><span class="spinner"></span>正在加载行情数据…</div>';
    }
    var ctx = {
      page: route.page,
      params: route.params,
      query: route.query,
      root: view,
      alive: function () { return token === Radar.routeToken; },
      reload: function () { if (token === Radar.routeToken) return Radar.renderRoute({ scroll: false, silent: true }); },
      setHeader: function (t, s) { if (token === Radar.routeToken) Radar.setHeader(t, s); },
      onStatus: function (fn) {
        Radar._statusListeners.push({ token: token, fn: fn });
        if (Radar.state.status) { try { fn(Radar.state.status); } catch (_) { /* ignore */ } }
      },
      onCleanup: function (fn) { Radar._cleanupFns.push(fn); }
    };
    try {
      var render = Radar.pages[route.page];
      if (!render) throw new Radar.ApiError('页面不存在', 404, 'not_found');
      await render(ctx);
    } catch (err) {
      if (ctx.alive()) {
        view.innerHTML = Radar.errorBoxHTML(err);
        var retry = view.querySelector('[data-retry]');
        if (retry) retry.addEventListener('click', function () { Radar.renderRoute({ scroll: true }); });
        if (!err || (err.status !== 404 && err.status !== 0)) {
          if (!err || !err.silent) console.error(err);
        }
      }
    }
    if (ctx.alive() && opts.scroll) {
      try { window.scrollTo(0, 0); } catch (_) { /* ignore */ }
    }
  };

  Radar.refreshRoute = function (opts) {
    return Radar.renderRoute({ scroll: !!(opts && opts.scroll), silent: true });
  };

  // --------------------------------------------------------- status polling
  async function pollStatus() {
    if (document.hidden) return;
    try {
      var status = await Radar.api.crawlerStatus();
      Radar.state.status = status;
      Radar.updateChrome(status);
      var listeners = Radar._statusListeners.filter(function (l) { return l.token === Radar.routeToken; });
      Radar._statusListeners = listeners;
      listeners.forEach(function (l) {
        try { l.fn(status); } catch (err) { console.error(err); }
      });
    } catch (_) { /* 后端离线时保持上次状态 */ }
  }
  Radar.pollStatus = pollStatus;

  Radar.startChrome = function () {
    pollStatus();
    setInterval(pollStatus, 6000);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) pollStatus(); });
  };

  // ------------------------------------------------------------ global click
  async function copyText(text) {
    text = String(text || '');
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (_) { /* fallthrough */ }
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      var ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return ok;
    } catch (_) {
      return false;
    }
  }
  Radar.copyText = copyText;

  document.addEventListener('click', function (e) {
    var t = e.target.closest ? e.target.closest('[data-action]') : null;
    if (!t) return;
    var action = t.getAttribute('data-action');
    if (action === 'refresh') {
      e.preventDefault();
      var p = Radar.refreshRoute({ scroll: false });
      if (p && p.then) p.then(function () { Radar.toast('已刷新当前页面', 'info', 1400); });
      return;
    }
    if (action === 'toggle-pause') {
      e.preventDefault();
      Radar.togglePause();
      return;
    }
    if (action === 'monitor-new') {
      e.preventDefault();
      Radar.openMonitorEditor(null);
      return;
    }
    if (action === 'monitor-edit') {
      e.preventDefault();
      Radar.openMonitorEditor(Number(t.getAttribute('data-id')));
      return;
    }
    if (action === 'copy-text') {
      e.preventDefault();
      copyText(t.getAttribute('data-text') || '').then(function (ok) {
        Radar.toast(ok ? '已复制到剪贴板' : '复制失败，请长按手动复制', ok ? 'success' : 'warn', 1800);
      });
      return;
    }
    var fn = Radar.currentActions[action];
    if (fn) {
      e.preventDefault();
      fn(t, e);
    }
  });

  document.addEventListener('input', function (e) {
    var t = e.target.closest ? e.target.closest('[data-live-action]') : null;
    if (!t) return;
    var fn = Radar.currentActions[t.getAttribute('data-live-action')];
    if (fn) fn(t, e);
  });

  document.addEventListener('change', function (e) {
    var t = e.target.closest ? e.target.closest('[data-change-action]') : null;
    if (!t) return;
    var fn = Radar.currentActions[t.getAttribute('data-change-action')];
    if (fn) fn(t, e);
  });

  // ------------------------------------------------------------------ glance
  Radar.findMonitor = function (id) {
    var list = Radar.state.monitors || [];
    for (var i = 0; i < list.length; i++) if (Number(list[i].id) === Number(id)) return list[i];
    return null;
  };
})();
