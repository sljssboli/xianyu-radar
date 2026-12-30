/* 闲鱼行情雷达 · 页面：总览 / 监控项 / 监控详情 */
(function () {
  'use strict';

  var Radar = window.Radar;
  var esc = Radar.esc, icon = Radar.icon, fmtMoney = Radar.fmtMoney, fmtNum = Radar.fmtNum,
      fmtInt = Radar.fmtInt, fmtPct = Radar.fmtPct, fmtTime = Radar.fmtTime, fmtFull = Radar.fmtFull,
      timeAgo = Radar.timeAgo, deltaChip = Radar.deltaChip, sourceBadge = Radar.sourceBadge,
      runStatusHtml = Radar.runStatusHtml, truncate = Radar.truncate, components = Radar.components;

  function bannerFor(crawler) {
    var html = '';
    if (!crawler) return html;
    if (crawler.cooldown_until) {
      var cooldownLogLink = (crawler.last_run && crawler.last_run.monitor_id)
        ? ' <a href="#/monitors/' + crawler.last_run.monitor_id + '?tab=runs&run=' + crawler.last_run.id + '" style="text-decoration:underline">查看巡检记录与日志</a> ·'
        : '';
      html += '<div class="info-banner bad">' + icon('alert') +
        '<div><strong>平台风控冷却中：</strong>还剩 ' + Radar.fmtDurationSec(crawler.cooldown_remaining_seconds) + '（至 ' + fmtTime(crawler.cooldown_until) +
        '）。冷却期间不会向闲鱼发起任何请求，也不会重试或绕过验证；演示数据源仍可正常巡检。' + cooldownLogLink + ' <a href="#/settings" style="text-decoration:underline">查看设置</a> ' +
        '<button type="button" class="btn ghost sm" data-action="clear-cooldown" title="清除本地冷却计时并关闭会话；平台侧风控仍可能再次返回校验">解除冷却</button></div></div>';
    } else if (crawler.paused) {
      html += '<div class="info-banner warn">' + icon('pause') +
        '<div><strong>自动巡检已暂停：</strong>调度器不会自动执行到期任务，手动巡检仍可使用。 <a href="#/settings" style="text-decoration:underline">前往设置恢复</a></div></div>';
    } else if (crawler.last_run && crawler.last_run.status === 'blocked') {
      html += '<div class="info-banner warn">' + icon('alert') +
        '<div><strong>最近一次巡检触发了平台安全校验：</strong>' + esc(crawler.last_run.message) +
        ' <a href="#/monitors/' + (crawler.last_run.monitor_id || '') + '?tab=runs" style="text-decoration:underline">查看巡检记录与日志</a></div></div>';
    } else if (crawler.last_run && crawler.last_run.status === 'failed') {
      html += '<div class="info-banner bad">' + icon('alert') +
        '<div><strong>最近一次巡检失败（' + esc(crawler.last_run.monitor_name || ('监控 #' + (crawler.last_run.monitor_id || ''))) + '）：</strong>' + esc(crawler.last_run.message || '') +
        ' <a href="#/monitors/' + (crawler.last_run.monitor_id || '') + '?tab=runs" style="text-decoration:underline">查看巡检记录与日志</a></div></div>';
    } else if (crawler.last_run && crawler.last_run.status === 'skipped') {
      html += '<div class="info-banner warn">' + icon('alert') +
        '<div><strong>最近一次巡检已跳过（' + esc(crawler.last_run.monitor_name || ('监控 #' + (crawler.last_run.monitor_id || ''))) + '）：</strong>' + esc(crawler.last_run.message || '') +
        ' <a href="#/monitors/' + (crawler.last_run.monitor_id || '') + '?tab=runs" style="text-decoration:underline">查看巡检记录与日志</a></div></div>';
    }
    return html;
  }

  // ======================================================================
  // 总览
  // ======================================================================
  Radar.pages.dashboard = async function (ctx) {
    var results = await Promise.all([
      Radar.api.overview(),
      Radar.api.activity({ limit: 6 }).catch(function () { return { items: [] }; })
    ]);
    if (!ctx.alive()) return;
    var data = results[0], activity = results[1];
    var s = data.summary, c = data.crawler, monitors = data.monitors || [];
    Radar.state.monitors = monitors;

    function kpi(label, value, iconName, colorCls, sub) {
      return '<div class="kpi">' +
        '<div class="kpi-head"><span class="kpi-label">' + esc(label) + '</span><span class="kpi-icon ' + colorCls + '">' + icon(iconName) + '</span></div>' +
        '<div class="kpi-value">' + value + '</div>' +
        '<div class="kpi-sub">' + (sub || '') + '</div>' +
      '</div>';
    }

    var kpis =
      kpi('在售挂牌', fmtInt(s.active_listings), 'tag', 'orange', '24h 新增 <b>' + fmtInt(s.new_24h) + '</b> 条') +
      kpi('24h 成交', fmtInt(s.sold_24h), 'swap', 'blue', '下架 ' + fmtInt(s.delisted_24h || 0) + ' 条 · 成交均价 <b>' + fmtMoney(s.tx_avg_24h) + '</b>') +
      kpi('监控品类', fmtInt(s.monitors_total), 'radar', 'purple', fmtInt(s.monitors_enabled) + ' 个启用 · 收藏 ' + fmtInt(s.favorite_monitors) + ' 个') +
      kpi('收藏关注', fmtInt(s.favorites_total), 'star', 'warn', '品类 ' + fmtInt(s.favorite_monitors) + ' · 商品 ' + fmtInt(s.favorite_listings)) +
      kpi('达到目标价', fmtInt(s.target_hits), 'bolt', 'green', s.target_hits > 0 ? '价格 ≤ 目标价的在售挂牌数' : '暂无挂牌低于或等于目标价');

    var hits = data.target_hits || [];
    var hitsHtml = hits.length
      ? '<div class="hit-list">' + hits.map(function (h) {
          var hitDemo = h.monitor_source === 'demo';
          var hitLink = !hitDemo && h.item_url;
          return '<div class="hit-row">' +
            '<div class="hit-main">' +
              (hitLink
                ? '<a class="hit-title" href="' + esc(h.item_url) + '" target="_blank" rel="noopener noreferrer">' + esc(h.title) + '</a>'
                : '<div class="hit-title">' + esc(h.title) + '</div>') +
              '<div class="hit-meta"><a href="#/monitors/' + h.monitor_id + '" style="color:var(--accent);font-weight:600">' + esc(h.monitor_name) + '</a>' +
                (hitDemo ? '<span class="badge demo" title="内置模拟数据，不是闲鱼真实挂牌">模拟</span>' : '') +
                (h.seller_name ? '<span>· ' + esc(h.seller_name) + '</span>' : '') +
                (h.location ? '<span>· ' + esc(h.location) + '</span>' : '') +
              '</div>' +
            '</div>' +
            '<div class="hit-price"><div class="p">' + fmtMoney(h.price) + '</div><div class="t">目标 ' + fmtMoney(h.target_price) + ' · 低 ' + fmtMoney(h.gap) + '</div></div>' +
          '</div>';
        }).join('') + '</div>'
      : '<div class="empty"><div class="empty-icon">' + icon('bolt') + '</div><strong>暂无达标商品</strong><span>当在售价格 ≤ 监控项的目标价时，会在这里提醒你。</span></div>';

    var txs = activity.items || [];
    var txHtml = txs.length
      ? '<div>' + txs.map(function (tx) { return components.txRow(tx); }).join('') + '</div>'
      : '<div class="empty"><div class="empty-icon">' + icon('swap') + '</div><strong>暂无成交记录</strong><span>巡检确认挂牌成交或下架后，会记录在这里。</span></div>';

    var monitorSection = monitors.length
      ? '<section class="stack">' +
          '<div class="page-head" style="margin-bottom:0">' +
            '<div><div class="card-title" style="font-size:16px">' + icon('radar') + '监控品类</div><div class="card-sub">按价格区间、最低价与成交频率跟踪每个品类；点击卡片进入详情查看价格曲线</div></div>' +
            '<div class="row"><a class="btn ghost sm" href="#/monitors">' + icon('radar', 'xs') + '<span>全部监控（' + monitors.length + '）</span></a><button type="button" class="btn primary sm" data-action="monitor-new">' + icon('plus', 'xs') + '<span>新增监控</span></button></div>' +
          '</div>' +
          '<div class="monitor-grid">' + monitors.slice(0, 6).map(components.monitorCard).join('') + '</div>' +
        '</section>'
      : '<div class="card"><div class="empty"><div class="empty-icon">' + icon('radar') + '</div><strong>还没有监控项</strong><span>新增一个监控品类，开始跟踪均价、最低价、买卖频率与成交价格。</span><button type="button" class="btn primary" data-action="monitor-new">' + icon('plus') + '<span>新增监控项</span></button></div></div>';

    ctx.root.innerHTML =
      '<div class="stack">' +
        bannerFor(c) +
        '<div class="kpi-grid">' + kpis + '</div>' +
        '<div class="section-grid">' +
          '<section class="card"><div class="card-head"><div><div class="card-title">' + icon('bolt') + '目标价提醒</div><div class="card-sub">在售价格 ≤ 目标价的挂牌商品（按价差从大到小' + (s.target_hits > hits.length ? '，显示前 ' + hits.length + ' 条' : '') + '）</div></div><span class="badge good">' + fmtInt(s.target_hits) + ' 条</span></div>' + hitsHtml + '</section>' +
          '<section class="card"><div class="card-head"><div><div class="card-title">' + icon('swap') + '最近成交</div><div class="card-sub">已区分真实成交与已下架的最新动态</div></div><a class="btn ghost sm" href="#/activity">全部动态</a></div>' + txHtml + '</section>' +
        '</div>' +
        monitorSection +
      '</div>';

    ctx.setHeader('总览', '品类均价、最低价、买卖频率与成交动态');

    Radar.currentActions = Object.assign(
      Radar.monitorActions(ctx),
      {
        'fav-listing': Radar.listingFavoriteAction({ onChange: function () { if (ctx.alive()) Radar.refreshRoute({ scroll: false }); } }),
        'clear-cooldown': async function (el) {
          if (el.disabled) return;
          el.disabled = true;
          try {
            var st = await Radar.api.clearCooldown();
            Radar.updateChrome(st);
            if (ctx.alive()) Radar.refreshRoute({ scroll: false });
            Radar.toast('已解除风控冷却，可立即重新巡检；若平台风控仍生效会再次触发校验并重新进入冷却', 'success', 5000);
          } catch (err) {
            Radar.toast(err.message || '解除冷却失败', 'error', 5000);
          } finally {
            el.disabled = false;
          }
        }
      }
    );
  };

  // ======================================================================
  // 监控项列表
  // ======================================================================
  Radar.pages.monitors = async function (ctx) {
    var data = await Radar.api.monitors();
    if (!ctx.alive()) return;
    var monitors = data.items || [];
    Radar.state.monitors = monitors;
    var filterText = Radar.uiState.monitorFilter || '';
    var sourceFilter = Radar.uiState.monitorSource || 'all';

    ctx.root.innerHTML =
      '<div class="stack">' +
        '<div class="page-head">' +
          '<div class="page-head-info" id="monitors-info"></div>' +
          '<button type="button" class="btn primary" data-action="monitor-new">' + icon('plus') + '<span>新增监控项</span></button>' +
        '</div>' +
        '<div class="toolbar">' +
          '<div class="search-box grow">' + icon('search') + '<input class="input" id="monitors-search" type="search" placeholder="搜索监控名称、关键词或分类…" value="' + esc(filterText) + '" autocomplete="off"></div>' +
          '<div class="segmented" id="monitors-source">' +
            '<button type="button" data-src="all"' + (sourceFilter === 'all' ? ' class="active"' : '') + '>全部</button>' +
            '<button type="button" data-src="demo"' + (sourceFilter === 'demo' ? ' class="active"' : '') + '>演示数据</button>' +
            '<button type="button" data-src="xianyu"' + (sourceFilter === 'xianyu' ? ' class="active"' : '') + '>闲鱼</button>' +
          '</div>' +
        '</div>' +
        '<div id="monitors-box"></div>' +
      '</div>';

    var box = ctx.root.querySelector('#monitors-box');
    var info = ctx.root.querySelector('#monitors-info');

    function renderList() {
      var q = filterText.trim().toLowerCase();
      var list = monitors.filter(function (m) {
        if (sourceFilter !== 'all' && m.source !== sourceFilter) return false;
        if (!q) return true;
        return (m.name + ' ' + m.keyword + ' ' + (m.category || '')).toLowerCase().indexOf(q) >= 0;
      });
      var enabledCount = monitors.filter(function (m) { return m.enabled; }).length;
      info.textContent = '共 ' + monitors.length + ' 个监控项 · ' + enabledCount + ' 个启用 · 当前显示 ' + list.length + ' 个';
      if (!list.length) {
        box.innerHTML = monitors.length
          ? '<div class="card"><div class="empty"><div class="empty-icon">' + icon('search') + '</div><strong>没有匹配的监控项</strong><span>换个关键词或清空筛选条件试试。</span></div></div>'
          : '<div class="card"><div class="empty"><div class="empty-icon">' + icon('radar') + '</div><strong>还没有监控项</strong><span>例如监控「DDR5 SO 5600 16G」的均价、最低价与买卖频率。</span><button type="button" class="btn primary" data-action="monitor-new">' + icon('plus') + '<span>新增监控项</span></button></div></div>';
        return;
      }
      box.innerHTML = '<div class="monitor-grid">' + list.map(components.monitorCard).join('') + '</div>';
    }
    renderList();

    var searchInput = ctx.root.querySelector('#monitors-search');
    var timer = null;
    searchInput.addEventListener('input', function () {
      filterText = searchInput.value;
      Radar.uiState.monitorFilter = filterText;
      clearTimeout(timer);
      timer = setTimeout(renderList, 120);
    });
    ctx.root.querySelectorAll('#monitors-source button').forEach(function (btn) {
      btn.addEventListener('click', function () {
        sourceFilter = btn.getAttribute('data-src') || 'all';
        Radar.uiState.monitorSource = sourceFilter;
        ctx.root.querySelectorAll('#monitors-source button').forEach(function (b) {
          b.classList.toggle('active', b === btn);
        });
        renderList();
      });
    });

    Radar.currentActions = Radar.monitorActions(ctx);
  };

  // ======================================================================
  // 监控详情
  // ======================================================================
  function notFoundHtml(id) {
    return '<div class="error-box"><div class="empty-icon">' + icon('search') + '</div>' +
      '<strong style="font-size:16px">监控项 #' + esc(id) + ' 不存在</strong>' +
      '<p>它可能已被删除，或者链接不正确。</p>' +
      '<a class="btn primary" href="#/monitors">' + icon('chevron-left') + '<span>返回监控列表</span></a></div>';
  }

  Radar.pages.detail = async function (ctx) {
    var id = Number(ctx.params.id);
    if (!isFinite(id) || id <= 0 || Math.floor(id) !== id) {
      ctx.root.innerHTML = notFoundHtml(ctx.params.id);
      return;
    }
    var tab = ['chart', 'listings', 'deals', 'frequency', 'runs', 'verify'].indexOf(ctx.query.tab) >= 0 ? ctx.query.tab : 'chart';
    var range = ['24h', '7d', '30d', 'all'].indexOf(ctx.query.range) >= 0 ? ctx.query.range : '7d';
    var listStatus = ['active', 'sold', 'delisted', 'unverified', 'excluded', 'all'].indexOf(ctx.query.status) >= 0 ? ctx.query.status : 'active';
    var listSort = ['price_asc', 'price_desc', 'newest', 'want', 'first_seen'].indexOf(ctx.query.sort) >= 0 ? ctx.query.sort : 'price_asc';
    var listFav = ctx.query.fav === '1';
    var LIST_LIMIT = 30;

    var m;
    try {
      m = await Radar.api.monitor(id);
    } catch (err) {
      if (!ctx.alive()) return;
      if (err.status === 404) { ctx.root.innerHTML = notFoundHtml(id); return; }
      throw err;
    }
    if (!ctx.alive()) return;
    ctx.setHeader(m.name, (m.category ? m.category + ' · ' : '') + '均价 ' + fmtMoney(m.stats && m.stats.avg_price) + ' · 最低价 ' + fmtMoney(m.stats && m.stats.min_price));

    var series = await Radar.api.series(id, range).catch(function () { return null; });
    if (!ctx.alive()) return;
    var freq = series ? series.frequency : null;

    var tabLabels = {
      chart: '价格曲线', listings: '挂牌商品', deals: '成交记录', frequency: '频率分析', runs: '巡检记录', verify: '详情核实'
    };
    var tabsHtml = ['chart', 'listings', 'deals', 'frequency', 'runs', 'verify'].map(function (key) {
      var count = '';
      if (key === 'listings') count = '<span class="count">' + fmtInt(m.counts.active) + '</span>';
      if (key === 'runs') count = '<span class="count">' + fmtInt((m.recent_runs || []).length) + '</span>';
      return '<button type="button" class="tab' + (tab === key ? ' active' : '') + '" data-tab="' + key + '">' + esc(tabLabels[key]) + count + '</button>';
    }).join('');

    var s = m.stats || {};
    var f = freq || m.frequency || {};
    var statCards = [
      { label: '在售均价', icon: 'trend-up', value: fmtMoney(s.avg_price), sub: s.samples ? deltaChip(s.delta_amount, s.delta_pct) + ' 较上次采样' : '尚无行情采样', cls: 'orange' },
      { label: '在售最低价', icon: 'bolt', value: fmtMoney(s.min_price), sub: m.lowest_listing ? truncate(m.lowest_listing.title, 22) : '暂无在售挂牌', cls: 'purple' },
      { label: '成交均价', icon: 'swap', value: fmtMoney(s.sold_avg_price), sub: '24h 成交 ' + fmtInt(f.ended_24h || 0) + ' 笔 · 均价 ' + fmtMoney(f.tx_avg_24h), cls: 'blue' },
      { label: '在售挂牌', icon: 'tag', value: fmtInt(s.active_count || 0), sub: '24h 新增 ' + fmtInt(m.new_24h || 0) + ' · 成交 ' + fmtInt(m.sold_24h || 0) + ' · 下架 ' + fmtInt(m.delisted_24h || 0), cls: '' },
      { label: '买卖频率（条/日）', icon: 'activity', value: fmtNum(f.new_per_day_7d, 1) + ' <span class="unit">/</span> ' + fmtNum(f.ended_per_day_7d, 1), sub: '新增 / 成交（7 日均）· 下架 ' + fmtNum(f.delisted_7d || 0, 0) + ' 条 · 换手 ' + fmtPct(f.turnover_per_day_pct, 1), cls: '' },
      { label: '目标价', icon: 'check', value: m.target_price !== null && m.target_price !== undefined ? fmtMoney(m.target_price) : '未设置', sub: m.target_price !== null && m.target_price !== undefined ? (m.below_target > 0 ? '<span class="link" data-tab-jump="listings">' + m.below_target + ' 条挂牌 ≤ 目标价</span>' : '暂无挂牌 ≤ 目标价') : '在编辑监控项里设置目标价', cls: (m.target_price !== null && m.target_price !== undefined && m.below_target > 0) ? 'blue' : '' }
    ].map(function (c) {
      return '<div class="stat-card"><div class="stat-label">' + icon(c.icon) + esc(c.label) + '</div>' +
        '<div class="stat-value ' + c.cls + '">' + c.value + '</div>' +
        '<div class="stat-sub">' + (c.sub || '') + '</div></div>';
    }).join('');

    var lastRun = (m.recent_runs && m.recent_runs[0]) || null;
    var demoBanner = m.source === 'demo'
      ? '<div class="info-banner orange demo-banner">' + icon('info') +
          '<div><strong>当前是演示数据源（内置模拟）：</strong>这里的商品、价格、卖家、成交与曲线全部由内置模型生成，<strong>不是闲鱼真实行情</strong>，在闲鱼上找不到对应商品，也不提供站外链接。想抓取真实价格，请先到「设置」保存闲鱼登录 Cookie，再切换数据源。</div>' +
          '<button type="button" class="btn primary sm" data-action="monitor-edit" data-id="' + m.id + '">' + icon('swap', 'xs') + '<span>切换为闲鱼数据源</span></button>' +
        '</div>'
      : '';
    var resetBanner = m.reset_listings_pending
      ? '<div class="info-banner warn reset-banner">' + icon('alert') +
          '<div><strong>筛选规则已更新：</strong>下次巡检（定时或「立即巡检」）开始时会<b>清空此前的全部挂牌</b>，只保留收藏与已排除的记录，本次巡检结果将作为新的挂牌数据。</div></div>'
      : '';
    var lastRunBanner = '';
    if (lastRun && ['failed', 'blocked', 'partial', 'skipped'].indexOf(lastRun.status) >= 0) {
      var runBad = lastRun.status === 'failed' || lastRun.status === 'blocked';
      var runLabel = { failed: '失败', blocked: '触发风控校验', partial: '部分成功', skipped: '被跳过' }[lastRun.status] || lastRun.status;
      lastRunBanner = '<div class="info-banner ' + (runBad ? 'bad' : 'warn') + ' run-alert">' + icon('alert') +
        '<div><strong>上次巡检' + runLabel + '（' + fmtTime(lastRun.started_at) + '，' + (lastRun.trigger === 'scheduler' ? '定时' : '手动') + '）：</strong>' + esc(lastRun.message || '') +
        ' <button type="button" class="link-btn" data-tab-jump="runs" data-run-id="' + lastRun.id + '">查看巡检记录与日志</button>' +
        (lastRun.status === 'failed' ? ' · <button type="button" class="link-btn" data-action="monitor-edit" data-id="' + m.id + '">修改筛选规则 / 配置</button>' : '') +
        '</div></div>';
    }

    var hero =
      '<div class="stack">' +
        '<a class="breadcrumb" href="#/monitors">' + icon('chevron-left', 'xs') + ' 返回监控列表</a>' +
        '<div class="card detail-hero">' +
          '<div class="detail-title-row">' +
            '<div class="detail-name">' + esc(m.name) + '</div>' +
            sourceBadge(m.source) +
            (m.enabled ? '' : '<span class="badge muted">已停用</span>') +
            '<span class="badge outline">' + esc(m.category || '未分类') + '</span>' +
            (m.is_favorite ? '<span class="badge warn">' + icon('star', 'xs') + '已收藏品类</span>' : '') +
          '</div>' +
          '<div class="detail-keyword">' + icon('search', 'xs') + ' 搜索关键词：<code>' + esc(m.keyword) + '</code> · 巡检间隔 ' + m.interval_minutes + ' 分钟' +
            (m.source === 'xianyu' ? ' · 最多翻 ' + m.max_pages + ' 页' : '') + '</div>' +
          (m.notes ? '<div class="detail-notes">' + esc(m.notes) + '</div>' : '') +
          '<div class="detail-meta">' +
            '<span>' + icon('clock', 'xs') + ' 上次巡检：' + (m.last_crawled_at ? fmtTime(m.last_crawled_at) : '尚未巡检') + '</span>' +
            '<span>' + icon('clock', 'xs') + ' 下次计划：' + (m.next_crawl_at ? fmtTime(m.next_crawl_at) : '—') + '</span>' +
            '<span>' + icon('database', 'xs') + ' 区间行情采样：' + fmtInt((series && series.points ? series.points.reduce(function (a, p) { return a + (p.samples || 0); }, 0) : 0)) + ' 个</span>' +
          '</div>' +
          '<div class="detail-actions">' +
            '<button type="button" class="btn primary" data-action="run-monitor" data-id="' + m.id + '">' + icon('play') + '<span>立即巡检</span></button>' +
            '<button type="button" class="btn ghost" data-action="fav-monitor" data-id="' + m.id + '">' + icon('star') + '<span>' + (m.is_favorite ? '取消收藏' : '收藏品类') + '</span></button>' +
            '<button type="button" class="btn ghost" data-action="monitor-edit" data-id="' + m.id + '">' + icon('edit') + '<span>编辑</span></button>' +
            (m.source === 'xianyu' ? '<button type="button" class="btn ghost" data-action="ai-suggest" data-id="' + m.id + '" title="在挂牌商品中勾选要审查的挂牌后调用 AI 建议规则">' + icon('ai') + '<span>AI 规则助手</span></button>' : '') +
            '<button type="button" class="btn danger" data-action="delete-monitor" data-id="' + m.id + '" data-name="' + esc(m.name) + '">' + icon('trash') + '<span>删除</span></button>' +
          '</div>' +
        '</div>' +
        demoBanner +
        resetBanner +
        lastRunBanner +
        '<div class="stat-grid">' + statCards + '</div>' +
        '<div>' +
          '<div class="tabs">' + tabsHtml + '</div>' +
          '<div class="tab-panel" id="tab-panel"></div>' +
        '</div>' +
      '</div>';

    ctx.root.innerHTML = hero;
    var panel = ctx.root.querySelector('#tab-panel');
    var currentActions = {};
    var aiSelected = {};
    function aiSelectedIds() {
      return Object.keys(aiSelected).map(Number).filter(function (n) { return isFinite(n) && n > 0; });
    }
    function clearAiSelection() {
      Object.keys(aiSelected).forEach(function (key) { delete aiSelected[key]; });
    }

    function goTab(name, extra) {
      var patch = Object.assign({ tab: name }, extra || {});
      if (name !== 'listings') { patch.status = null; patch.sort = null; patch.fav = null; patch.q = null; }
      if (name !== 'runs') patch.run = null;
      if (name !== 'verify') patch.vrun = null;
      Radar.setQuery(patch);
      ctx.reload();
    }
    ctx.root.querySelectorAll('.tab').forEach(function (btn) {
      btn.addEventListener('click', function () { goTab(btn.getAttribute('data-tab')); });
    });
    ctx.root.querySelectorAll('[data-tab-jump]').forEach(function (el) {
      el.addEventListener('click', function (e) {
        e.preventDefault();
        var target = el.getAttribute('data-tab-jump');
        var extra = null;
        if (target === 'listings') extra = { status: 'active' };
        else if (target === 'runs' && el.getAttribute('data-run-id')) extra = { run: el.getAttribute('data-run-id') };
        goTab(target, extra);
      });
    });

    function rangeSeg(current, actionName) {
      return '<div class="segmented">' +
        ['24h', '7d', '30d', 'all'].map(function (r) {
          var label = { '24h': '24 小时', '7d': '7 天', '30d': '30 天', 'all': '全部' }[r];
          return '<button type="button" class="' + (current === r ? 'active' : '') + '" data-action="' + actionName + '" data-range="' + r + '">' + label + '</button>';
        }).join('') + '</div>';
    }

    currentActions['set-range'] = function (el) {
      Radar.setQuery({ range: el.getAttribute('data-range') });
      ctx.reload();
    };

    // ---------------------------------------------------------- chart tab
    if (tab === 'chart') {
      var points = (series && series.points) || [];
      var withAvg = points.filter(function (p) { return p.avg_price !== null && p.avg_price !== undefined; });
      var maxAvg = withAvg.length ? Math.max.apply(null, withAvg.map(function (p) { return p.avg_price; })) : null;
      var minAvg = withAvg.length ? Math.min.apply(null, withAvg.map(function (p) { return p.avg_price; })) : null;
      var withMin = points.filter(function (p) { return p.min_price !== null && p.min_price !== undefined; });
      var minMin = withMin.length ? Math.min.apply(null, withMin.map(function (p) { return p.min_price; })) : null;
      var samples = points.reduce(function (a, p) { return a + (p.samples || 0); }, 0);
      var bucketText = { hour: '每小时', '6h': '每 6 小时', day: '每天' }[(series && series.bucket) || 'day'] || '';
      var lastPoint = null;
      for (var i = points.length - 1; i >= 0; i--) {
        if (points[i].samples > 0) { lastPoint = points[i]; break; }
      }
      panel.innerHTML =
        '<div class="card">' +
          '<div class="card-head">' +
            '<div><div class="card-title">' + icon('trend-up') + '平台价格曲线</div><div class="card-sub">' + bucketText + '聚合 · 每个点取区间内采样均值（最低价取区间最低）</div></div>' +
            rangeSeg(range, 'set-range') +
          '</div>' +
          '<div class="chart-legend mb-12">' +
            '<span class="lg-item"><i class="lg-swatch" style="background:#ff6a00"></i>在售均价</span>' +
            '<span class="lg-item"><i class="lg-swatch" style="background:#8b5cf6"></i>在售最低价</span>' +
            '<span class="lg-item"><i class="lg-swatch" style="background:#2f7cf6"></i>成交均价</span>' +
            (series && series.target_price !== null && series.target_price !== undefined ? '<span class="lg-item"><i class="lg-swatch dashed" style="color:#10b981"></i>目标价 ' + fmtMoney(series.target_price) + '</span>' : '') +
          '</div>' +
          '<div class="chart-wrap" id="main-chart"></div>' +
          '<div class="chart-note">' + icon('info', 'xs') + ' 成交均价为该时间桶内真实成交记录的平均价，不含已下架挂牌' + (m.source === 'demo' ? '（演示数据源为模拟成交）' : '（闲鱼数据源通过商品详情确认「卖掉了」后计入）') + '。</div>' +
        '</div>' +
        '<div class="card mt-16">' +
          '<div class="card-head"><div><div class="card-title">' + icon('activity') + '区间概览</div><div class="card-sub">' + ({ '24h': '最近 24 小时', '7d': '最近 7 天', '30d': '最近 30 天', 'all': '全部历史' }[range]) + ' · ' + fmtInt(samples) + ' 个采样点</div></div></div>' +
          '<div class="freq-stats" style="margin-bottom:0">' +
            '<div class="freq-chip"><div class="fc-label">区间最高均价</div><div class="fc-value">' + fmtMoney(maxAvg) + '</div></div>' +
            '<div class="freq-chip"><div class="fc-label">区间最低均价</div><div class="fc-value">' + fmtMoney(minAvg) + '</div></div>' +
            '<div class="freq-chip"><div class="fc-label">区间最低挂牌价</div><div class="fc-value">' + fmtMoney(minMin) + '</div></div>' +
            '<div class="freq-chip"><div class="fc-label">最新采样在售</div><div class="fc-value">' + (lastPoint ? fmtInt(lastPoint.active_count) + '<small>条</small>' : '—') + '</div></div>' +
            '<div class="freq-chip"><div class="fc-label">最新采样均价</div><div class="fc-value">' + (lastPoint ? fmtMoney(lastPoint.avg_price) : '—') + '</div></div>' +
            '<div class="freq-chip"><div class="fc-label">最新采样时间</div><div class="fc-value" style="font-size:13.5px;padding-top:3px">' + (lastPoint ? fmtTime(lastPoint.t) : '—') + '</div></div>' +
          '</div>' +
        '</div>';

      RadarCharts.mountLine('main-chart', {
        height: 320,
        points: points,
        series: [
          { key: 'avg_price', label: '在售均价', color: '#ff6a00', area: true, width: 2.4 },
          { key: 'min_price', label: '在售最低价', color: '#8b5cf6', width: 2 },
          { key: 'sold_avg_price', label: '成交均价', color: '#2f7cf6', width: 2 }
        ],
        target: (series && series.target_price !== null && series.target_price !== undefined)
          ? { value: Number(series.target_price), label: '目标价', color: '#10b981' } : null,
        xLabel: function (p) { return Radar.bucketAxisLabel(series.bucket, p.t); },
        xTooltip: function (p) { return Radar.bucketTooltip(series.bucket, p); },
        formatValue: function (v) { return fmtMoney(v); },
        formatTick: function (v) { return '¥' + Radar.fmtInt(v); },
        ariaLabel: m.name + ' 价格曲线',
        emptyHtml: (lastRun && (lastRun.status === 'failed' || lastRun.status === 'blocked'))
          ? '<div style="color:#b91c1c;font-weight:600;max-width:560px">' + icon('alert') + ' 上次巡检' + (lastRun.status === 'blocked' ? '触发平台风控校验' : '失败') + '：' + esc(lastRun.message || '未知原因') + '</div><div style="margin-top:6px">' + (lastRun.status === 'blocked' ? '请等待冷却结束并人工确认闲鱼账号状态后再试；' : '修正配置后点击上方「立即巡检」；') + '完整过程见「巡检记录」标签。</div>'
          : '<div>' + icon('trend-up') + '该时间范围内暂无行情采样</div><div>点击「立即巡检」采集一次，或切换其他时间范围</div>'
      });
    }

    // ------------------------------------------------------- listings tab
    if (tab === 'listings') {
      panel.innerHTML =
        '<div class="card">' +
          '<div class="tab-panel-head">' +
            '<div class="segmented">' +
              '<button type="button" class="' + (listStatus === 'active' ? 'active' : '') + '" data-status="active">在售 ' + fmtInt(m.counts.active) + '</button>' +
              '<button type="button" class="' + (listStatus === 'sold' ? 'active' : '') + '" data-status="sold">已成交 ' + fmtInt(m.counts.sold) + '</button>' +
              (m.counts.delisted ? '<button type="button" class="' + (listStatus === 'delisted' ? 'active' : '') + '" data-status="delisted">已下架 ' + fmtInt(m.counts.delisted) + '</button>' : '') +
              (m.counts.unverified ? '<button type="button" class="' + (listStatus === 'unverified' ? 'active' : '') + '" data-status="unverified">待核实 ' + fmtInt(m.counts.unverified) + '</button>' : '') +
              (m.counts.excluded ? '<button type="button" class="' + (listStatus === 'excluded' ? 'active' : '') + '" data-status="excluded">已排除 ' + fmtInt(m.counts.excluded) + '</button>' : '') +
              '<button type="button" class="' + (listStatus === 'all' ? 'active' : '') + '" data-status="all">全部</button>' +
            '</div>' +
            '<div class="grow"></div>' +
            '<select class="select sm" id="listings-sort" style="width:auto" aria-label="排序方式">' +
              '<option value="price_asc"' + (listSort === 'price_asc' ? ' selected' : '') + '>价格从低到高</option>' +
              '<option value="price_desc"' + (listSort === 'price_desc' ? ' selected' : '') + '>价格从高到低</option>' +
              '<option value="newest"' + (listSort === 'newest' ? ' selected' : '') + '>最近更新</option>' +
              '<option value="want"' + (listSort === 'want' ? ' selected' : '') + '>想要人数最多</option>' +
              '<option value="first_seen"' + (listSort === 'first_seen' ? ' selected' : '') + '>最新上架</option>' +
            '</select>' +
            '<div class="search-box" style="flex:1 1 180px;min-width:150px">' + icon('search') + '<input class="input sm" id="listings-q" type="search" placeholder="搜索标题 / 卖家 / 地区" value="' + esc(ctx.query.q || '') + '" autocomplete="off"></div>' +
            '<button type="button" class="btn sm ' + (listFav ? 'primary' : 'ghost') + '" id="listings-fav-toggle" title="只看收藏的商品">' + icon('star', 'xs') + '<span>仅收藏</span></button>' +
            (m.counts.unverified
              ? '<button type="button" class="btn sm primary" data-action="recheck-ended" title="每批最多核实 20 条，完成后可再次点击继续（拟人节奏）">' + icon('shield', 'xs') + '<span>核实下一批（剩余 ' + fmtInt(m.counts.unverified) + '）</span></button>'
              : '') +
            (m.source === 'xianyu'
              ? '<label class="lr-select-all-wrap" id="listings-select-all-wrap" title="勾选/取消当前已加载的在售挂牌" style="display:none"><input type="checkbox" id="listings-select-all"><span>全选已加载</span></label>' +
                '<span class="card-sub" id="listings-selected-info" style="white-space:nowrap"></span>' +
                '<button type="button" class="btn sm ghost" id="listings-clear-selection" style="display:none">清空</button>' +
                '<button type="button" class="btn sm ghost" id="listings-ai-btn" title="仅对勾选的挂牌调用 AI 审查并建议追加筛选规则">' + icon('ai', 'xs') + '<span>AI 审查</span></button>'
              : '') +
          '</div>' +
          '<div class="page-head-info mb-12" id="listings-info"></div>' +
          '<div id="listings-box"><div class="page-loading"><span class="spinner"></span>加载挂牌商品…</div></div>' +
          '<div class="load-more" id="listings-more"></div>' +
        '</div>';

      var listBox = panel.querySelector('#listings-box');
      var listInfo = panel.querySelector('#listings-info');
      var moreWrap = panel.querySelector('#listings-more');
      var aiBtn = panel.querySelector('#listings-ai-btn');
      var listState = { items: [], total: 0, q: ctx.query.q || '', loading: false, seq: 0 };

      function updateSelectionUi() {
        var ids = aiSelectedIds();
        var infoEl = panel.querySelector('#listings-selected-info');
        if (infoEl) infoEl.textContent = ids.length ? '已选 ' + ids.length + ' 条' : '';
        var clearEl = panel.querySelector('#listings-clear-selection');
        if (clearEl) clearEl.style.display = ids.length ? '' : 'none';
        var checkboxes = Array.prototype.slice.call(listBox.querySelectorAll('.lr-select'));
        var checkedCount = checkboxes.filter(function (cb) { return cb.checked; }).length;
        var allWrap = panel.querySelector('#listings-select-all-wrap');
        if (allWrap) allWrap.style.display = checkboxes.length ? '' : 'none';
        var selectAll = panel.querySelector('#listings-select-all');
        if (selectAll) {
          selectAll.checked = checkboxes.length > 0 && checkedCount === checkboxes.length;
          selectAll.indeterminate = checkedCount > 0 && checkedCount < checkboxes.length;
        }
        if (aiBtn) aiBtn.innerHTML = icon('ai', 'xs') + '<span>AI 审查' + (ids.length ? '（' + ids.length + '）' : '') + '</span>';
      }

      function syncRowSelection(cb) {
        var listingId = Number(cb.getAttribute('data-id'));
        if (!isFinite(listingId) || listingId <= 0) return;
        if (cb.checked) aiSelected[listingId] = true;
        else delete aiSelected[listingId];
        var row = cb.closest ? cb.closest('.listing-row') : null;
        if (row) row.classList.toggle('selected', cb.checked);
      }

      async function loadListings(reset) {
        if (listState.loading && !reset) return;
        var seq = ++listState.seq;
        listState.loading = true;
        if (reset) { listState.items = []; clearAiSelection(); }
        try {
          var res = await Radar.api.listings(id, {
            status: listStatus, sort: listSort, favorite: listFav ? 1 : 0, q: listState.q,
            limit: LIST_LIMIT, offset: reset ? 0 : listState.items.length
          });
          if (!ctx.alive() || seq !== listState.seq) return;
          listState.total = res.total;
          listState.items = reset ? res.items : listState.items.concat(res.items);
          drawListings();
        } catch (err) {
          if (ctx.alive() && seq === listState.seq) {
            listBox.innerHTML = Radar.errorBoxHTML(err, '重试加载挂牌');
            var retryBtn = listBox.querySelector('[data-retry]');
            if (retryBtn) retryBtn.addEventListener('click', function () { loadListings(true); });
          }
        } finally {
          if (seq === listState.seq) listState.loading = false;
        }
      }
      function drawListings() {
        if (!listState.items.length) {
          var tipText = listStatus === 'active'
            ? (listFav ? '当前筛选为「仅收藏」，试试取消仅收藏或先收藏商品。' : '可以点击上方「立即巡检」采集一次行情，或换个状态 / 清空搜索词。')
            : '换个状态或清空搜索关键词试试。';
          listBox.innerHTML = '<div class="empty"><div class="empty-icon">' + icon('tag') + '</div><strong>没有符合条件的挂牌</strong><span>' + tipText + '</span></div>';
        } else {
          listBox.innerHTML = listState.items.map(function (it) {
            var selectable = m.source === 'xianyu' && it.status === 'active';
            return components.listingRow(it, { selectable: selectable, selected: selectable && !!aiSelected[it.id] });
          }).join('');
          listBox.querySelectorAll('.lr-select').forEach(function (cb) {
            cb.addEventListener('change', function () {
              syncRowSelection(cb);
              updateSelectionUi();
            });
          });
        }
        listInfo.textContent = '共 ' + listState.total + ' 条' + (listState.q ? '（搜索：「' + listState.q + '」）' : '') + (listFav ? ' · 仅看收藏商品' : '') + (listState.items.length ? ' · 已显示 ' + listState.items.length + ' 条' : '');
        var remain = listState.total - listState.items.length;
        moreWrap.innerHTML = remain > 0
          ? '<button type="button" class="btn ghost" id="listings-load-more">' + icon('chevron-right', 'xs') + '<span>加载更多（剩余 ' + remain + ' 条）</span></button>'
          : '';
        var moreBtn = moreWrap.querySelector('#listings-load-more');
        if (moreBtn) moreBtn.addEventListener('click', function () {
          moreBtn.disabled = true;
          moreBtn.innerHTML = '<span class="spinner"></span><span>加载中…</span>';
          loadListings(false);
        });
        updateSelectionUi();
      }
      loadListings(true);

      panel.querySelectorAll('[data-status]').forEach(function (btn) {
        btn.addEventListener('click', function () {
          Radar.setQuery({ status: btn.getAttribute('data-status') === 'active' ? null : btn.getAttribute('data-status') });
          ctx.reload();
        });
      });
      var sortEl = panel.querySelector('#listings-sort');
      sortEl.addEventListener('change', function () {
        Radar.setQuery({ sort: sortEl.value === 'price_asc' ? null : sortEl.value });
        ctx.reload();
      });
      var favToggle = panel.querySelector('#listings-fav-toggle');
      favToggle.addEventListener('click', function () {
        Radar.setQuery({ fav: listFav ? null : '1' });
        ctx.reload();
      });
      var qInput = panel.querySelector('#listings-q');
      var qTimer = null;
      qInput.addEventListener('input', function () {
        clearTimeout(qTimer);
        qTimer = setTimeout(function () {
          listState.q = qInput.value.trim();
          loadListings(true);
        }, 260);
      });
      var selectAllEl = panel.querySelector('#listings-select-all');
      if (selectAllEl) selectAllEl.addEventListener('change', function () {
        var checked = !!selectAllEl.checked;
        listBox.querySelectorAll('.lr-select').forEach(function (cb) {
          cb.checked = checked;
          syncRowSelection(cb);
        });
        updateSelectionUi();
      });
      var clearSelBtn = panel.querySelector('#listings-clear-selection');
      if (clearSelBtn) clearSelBtn.addEventListener('click', function () {
        clearAiSelection();
        listBox.querySelectorAll('.lr-select').forEach(function (cb) {
          cb.checked = false;
          syncRowSelection(cb);
        });
        updateSelectionUi();
      });
      if (aiBtn) aiBtn.addEventListener('click', function () {
        var ids = aiSelectedIds();
        if (!ids.length) {
          Radar.toast('请先勾选要参与规则审查的挂牌（可多选），再点击「AI 审查」', 'info', 3000);
          return;
        }
        Radar.openAiRuleAssistant(id, {
          listingIds: ids,
          onApplied: function () { if (ctx.alive()) ctx.reload(); }
        });
      });
      ctx.onCleanup(function () { clearTimeout(qTimer); });
    }

    // ---------------------------------------------------------- deals tab
    if (tab === 'deals') {
      var txRes = await Radar.api.transactions(id, 200);
      if (!ctx.alive()) return;
      var txs = txRes.items || [];
      var statsRow = '<div class="freq-stats">' +
        '<div class="freq-chip"><div class="fc-label">24h 成交</div><div class="fc-value">' + fmtInt(f.ended_24h || 0) + '<small>笔</small></div></div>' +
        '<div class="freq-chip"><div class="fc-label">24h 下架</div><div class="fc-value">' + fmtInt(f.delisted_24h || 0) + '<small>条</small></div></div>' +
        '<div class="freq-chip"><div class="fc-label">24h 成交均价</div><div class="fc-value">' + fmtMoney(f.tx_avg_24h) + '</div></div>' +
        '<div class="freq-chip"><div class="fc-label">7 日成交</div><div class="fc-value">' + fmtInt(f.ended_7d || 0) + '<small>笔</small></div></div>' +
        '<div class="freq-chip"><div class="fc-label">7 日下架</div><div class="fc-value">' + fmtInt(f.delisted_7d || 0) + '<small>条</small></div></div>' +
        '<div class="freq-chip"><div class="fc-label">7 日成交均价</div><div class="fc-value">' + fmtMoney(f.tx_avg_7d) + '</div></div>' +
        '<div class="freq-chip"><div class="fc-label">平均成交周期</div><div class="fc-value">' + (f.avg_days_to_sell !== null && f.avg_days_to_sell !== undefined ? fmtNum(f.avg_days_to_sell, 1) + '<small>天</small>' : '—') + '</div></div>' +
      '</div>';
      var dealsBody = txs.length
        ? '<div>' + txs.map(function (tx) { return components.txRow(tx, { hideMonitor: true }); }).join('') + '</div>'
        : '<div class="empty"><div class="empty-icon">' + icon('swap') + '</div><strong>暂无成交或下架记录</strong><span>巡检确认挂牌真实成交或下架后，会在这里按状态分别记录。</span></div>';
      var recheckBtn = m.counts.unverified
        ? '<button type="button" class="btn sm ghost" data-action="recheck-ended" title="每批最多核实 20 条，完成后可再次点击继续（拟人节奏）">' + icon('shield', 'xs') + '<span>核实下一批（剩余 ' + fmtInt(m.counts.unverified) + '）</span></button>'
        : '';
      panel.innerHTML =
        '<div class="card">' +
          '<div class="card-head"><div><div class="card-title">' + icon('swap') + '成交与下架记录</div><div class="card-sub">共 ' + fmtInt(txs.length) + ' 条' + (m.source === 'demo' ? ' · 演示数据源：成交由下架事件模拟生成' : ' · 闲鱼数据源：通过商品详情区分「卖掉了」与「已下架」；下架不计入成交') + '</div></div>' + recheckBtn + '</div>' +
          statsRow +
          dealsBody +
        '</div>';
    }

    // ------------------------------------------------------ frequency tab
    if (tab === 'frequency') {
      panel.innerHTML =
        '<div class="card">' +
          '<div class="card-head">' +
            '<div><div class="card-title">' + icon('activity') + '买卖频率分析</div><div class="card-sub">新增 = 首次发现的挂牌；成交 = 商品详情确认卖掉了；下架单独统计，不计入成交</div></div>' +
            rangeSeg(range, 'set-range') +
          '</div>' +
          '<div class="freq-stats">' +
            '<div class="freq-chip"><div class="fc-label">7 日均新增</div><div class="fc-value">' + fmtNum(f.new_per_day_7d, 1) + '<small>条/日</small></div></div>' +
            '<div class="freq-chip"><div class="fc-label">7 日均成交</div><div class="fc-value">' + fmtNum(f.ended_per_day_7d, 1) + '<small>条/日</small></div></div>' +
            '<div class="freq-chip"><div class="fc-label">7 日均下架</div><div class="fc-value">' + fmtNum(f.delisted_per_day_7d || 0, 1) + '<small>条/日</small></div></div>' +
            '<div class="freq-chip"><div class="fc-label">成交 / 新增 比</div><div class="fc-value">' + fmtNum(f.sold_to_new_ratio, 2) + '</div></div>' +
            '<div class="freq-chip"><div class="fc-label">日换手率</div><div class="fc-value">' + fmtPct(f.turnover_per_day_pct, 1) + '</div></div>' +
            '<div class="freq-chip"><div class="fc-label">平均成交周期</div><div class="fc-value">' + (f.avg_days_to_sell !== null && f.avg_days_to_sell !== undefined ? fmtNum(f.avg_days_to_sell, 1) + '<small>天</small>' : '—') + '</div></div>' +
            '<div class="freq-chip"><div class="fc-label">活跃在售</div><div class="fc-value">' + fmtInt(f.active_now || 0) + '<small>条</small></div></div>' +
            '<div class="freq-chip"><div class="fc-label">24h 成交均价</div><div class="fc-value">' + fmtMoney(f.tx_avg_24h) + '</div></div>' +
            '<div class="freq-chip"><div class="fc-label">7 日成交均价</div><div class="fc-value">' + fmtMoney(f.tx_avg_7d) + '</div></div>' +
          '</div>' +
          '<div class="freq-charts">' +
            '<div><div class="freq-chart-title">新增挂牌 vs 成交数量（' + ({ hour: '每小时', '6h': '每 6 小时', day: '每天' }[(series && series.bucket) || 'day']) + '）</div><div class="chart-wrap" id="freq-bar-new"></div></div>' +
            '<div><div class="freq-chart-title">在售挂牌数量变化</div><div class="chart-wrap" id="freq-active-bar"></div></div>' +
          '</div>' +
          '<div class="chart-note">' + icon('info', 'xs') + ' 「成交/新增 比」大于 1 表示去化快于新增（偏卖方市场），小于 1 表示供给增加（偏买方市场）；「平均成交周期」为挂牌首次发现到真实成交的平均天数，已下架不参与计算。</div>' +
        '</div>';

      var fPoints = (series && series.points) || [];
      var xAxis = function (p) { return Radar.bucketAxisLabel((series && series.bucket) || 'day', p.t); };
      var xTip = function (p) { return Radar.bucketTooltip((series && series.bucket) || 'day', p); };
      RadarCharts.mountBar('freq-bar-new', {
        height: 230, points: fPoints,
        bars: [{ key: 'new_count', label: '新增挂牌', color: '#ff8f2e' }, { key: 'sold_count', label: '成交', color: '#2f7cf6' }],
        xLabel: xAxis, xTooltip: xTip,
        tooltipExtra: function (p) { return [{ label: '区间采样点', value: p.samples + ' 个' }]; },
        formatValue: function (v) { return fmtInt(v) + ' 条'; },
        emptyHtml: '<div>' + icon('activity') + '该时间范围内暂无新增或成交记录</div>',
        ariaLabel: '新增挂牌与成交数量'
      });
      RadarCharts.mountBar('freq-active-bar', {
        height: 230, points: fPoints,
        bars: [{ key: 'active_count', label: '在售挂牌', color: '#64748b' }],
        xLabel: xAxis, xTooltip: xTip,
        formatValue: function (v) { return fmtInt(v) + ' 条'; },
        emptyHtml: '<div>' + icon('tag') + '该时间范围内暂无在售挂牌数据</div>',
        ariaLabel: '在售挂牌数量'
      });
    }

    // ----------------------------------------------------------- runs tab
    if (tab === 'runs') {
      var runsRes = await Radar.api.runs({ monitor_id: id, limit: 20 });
      if (!ctx.alive()) return;
      var runs = runsRes.items || [];
      var selectedRunId = ctx.query.run ? Number(ctx.query.run) : (runs[0] ? runs[0].id : null);
      var logsItems = [];
      if (selectedRunId) {
        var logsRes = await Radar.api.logs({ run_id: selectedRunId, limit: 300 }).catch(function () { return { items: [] }; });
        if (!ctx.alive()) return;
        logsItems = logsRes.items || [];
      }
      var runsTable = runs.length
        ? '<div class="table-wrap"><table class="data-table"><thead><tr>' +
            '<th>开始时间</th><th>状态</th><th class="num">耗时</th><th class="num">页数</th><th class="num">商品</th><th class="num">新增</th><th class="num">调价</th><th class="num">结束挂牌</th><th>触发</th><th>说明</th>' +
          '</tr></thead><tbody>' +
          runs.map(function (r) {
            return '<tr class="clickable' + (r.id === selectedRunId ? ' selected-run' : '') + '" data-action="open-run" data-run="' + r.id + '">' +
              '<td class="nowrap" title="' + fmtFull(r.started_at) + '">' + fmtTime(r.started_at) + '</td>' +
              '<td>' + runStatusHtml(r.status) + '</td>' +
              '<td class="num">' + (r.duration_ms !== null && r.duration_ms !== undefined ? Radar.fmtDurationMs(r.duration_ms) : '—') + '</td>' +
              '<td class="num">' + fmtInt(r.pages) + '</td>' +
              '<td class="num">' + fmtInt(r.items_found) + '</td>' +
              '<td class="num">' + fmtInt(r.new_items) + '</td>' +
              '<td class="num">' + fmtInt(r.price_changes) + '</td>' +
              '<td class="num">' + fmtInt(r.ended_items) + '</td>' +
              '<td class="nowrap">' + ({ manual: '手动', scheduler: '定时' }[r.trigger] || esc(r.trigger)) + '</td>' +
              '<td class="msg">' + esc(r.message || '') + '</td>' +
            '</tr>';
          }).join('') +
          '</tbody></table></div>'
        : '<div class="empty"><div class="empty-icon">' + icon('database') + '</div><strong>尚未执行巡检</strong><span>点击上方「立即巡检」开始第一次采集。</span></div>';

      var selectedRun = null;
      for (var ri = 0; ri < runs.length; ri++) {
        if (runs[ri].id === selectedRunId) { selectedRun = runs[ri]; break; }
      }
      var logsHtml = logsItems.length
        ? logsItems.map(function (l) {
            return '<div class="log-row lvl-' + esc(l.level) + '"><span class="log-time">' + fmtTime(l.created_at, true) + '</span>' + Radar.levelBadge(l.level) + '<span class="log-msg">' + esc(l.message) + '</span></div>';
          }).join('')
        : '<div class="text-muted" style="padding:14px;color:var(--muted);font-size:13px">该次巡检没有日志记录。</div>';
      var logsNotice = '';
      if (selectedRun && (selectedRun.status === 'failed' || selectedRun.status === 'blocked' || selectedRun.status === 'skipped')) {
        logsNotice = '<div class="notice ' + ((selectedRun.status === 'failed' || selectedRun.status === 'blocked') ? 'bad' : 'warn') + '" style="margin:0 14px 10px">' + icon('alert') +
          '<div><strong>巡检' + ({ failed: '失败', blocked: '触发风控', skipped: '已跳过' }[selectedRun.status] || selectedRun.status) + '：</strong>' + esc(selectedRun.message || '') + '</div></div>';
      }

      panel.innerHTML =
        '<div class="card">' +
          '<div class="card-head"><div><div class="card-title">' + icon('database') + '巡检记录</div><div class="card-sub">最近 ' + runs.length + ' 次巡检 · 点击某一行查看该次运行日志</div></div></div>' +
          runsTable +
        '</div>' +
        (selectedRunId ? '<div class="card mt-16"><div class="card-head"><div><div class="card-title">' + icon('activity') + '运行日志 <span class="badge muted">巡检 #' + selectedRunId + '</span></div><div class="card-sub">共 ' + logsItems.length + ' 条</div></div></div>' + logsNotice + '<div class="log-view" style="margin:0 14px 14px">' + logsHtml + '</div></div>' : '');

      currentActions['open-run'] = function (el) {
        Radar.setQuery({ run: el.getAttribute('data-run') });
        ctx.reload();
      };
    }

    // --------------------------------------------------------- verify tab
    if (tab === 'verify') {
      var vrRes = await Radar.api.verifyRuns({ monitor_id: id, limit: 20 });
      if (!ctx.alive()) return;
      var vruns = vrRes.items || [];
      var selectedVrunId = ctx.query.vrun ? Number(ctx.query.vrun) : (vruns[0] ? vruns[0].id : null);
      var vlogs = [];
      if (selectedVrunId) {
        var vlogRes = await Radar.api.verifyLogs({ run_id: selectedVrunId, limit: 300 }).catch(function () { return { items: [] }; });
        if (!ctx.alive()) return;
        vlogs = vlogRes.items || [];
      }
      var vrunsTable = vruns.length
        ? '<div class="table-wrap"><table class="data-table"><thead><tr>' +
            '<th>开始时间</th><th>状态</th><th class="num">耗时</th><th class="num">核实</th><th class="num">成交</th><th class="num">已下架</th><th class="num">仍在线</th><th>说明</th>' +
          '</tr></thead><tbody>' +
          vruns.map(function (r) {
            return '<tr class="clickable' + (r.id === selectedVrunId ? ' selected-run' : '') + '" data-action="open-vrun" data-vrun="' + r.id + '">' +
              '<td class="nowrap" title="' + fmtFull(r.started_at) + '">' + fmtTime(r.started_at) + '</td>' +
              '<td>' + runStatusHtml(r.status) + '</td>' +
              '<td class="num">' + (r.duration_ms !== null && r.duration_ms !== undefined ? Radar.fmtDurationMs(r.duration_ms) : '—') + '</td>' +
              '<td class="num">' + fmtInt(r.checked) + '</td>' +
              '<td class="num">' + fmtInt(r.sold) + '</td>' +
              '<td class="num">' + fmtInt(r.delisted) + '</td>' +
              '<td class="num">' + fmtInt(r.online) + '</td>' +
              '<td class="msg">' + esc(r.message || '') + '</td>' +
            '</tr>';
          }).join('') +
          '</tbody></table></div>'
        : '<div class="empty"><div class="empty-icon">' + icon('shield') + '</div><strong>暂无详情核实记录</strong><span>搜索中消失的挂牌进入核实队列后，这里会出现每次核实（确认成交 / 已下架）的明细。</span></div>';

      var selectedVrun = null;
      for (var vi = 0; vi < vruns.length; vi++) {
        if (vruns[vi].id === selectedVrunId) { selectedVrun = vruns[vi]; break; }
      }
      var vlogsHtml = vlogs.length
        ? vlogs.map(function (l) {
            return '<div class="log-row lvl-' + esc(l.level) + '"><span class="log-time">' + fmtTime(l.created_at, true) + '</span>' + Radar.levelBadge(l.level) + '<span class="log-msg">' + esc(l.message) + '</span></div>';
          }).join('')
        : '<div class="text-muted" style="padding:14px;color:var(--muted);font-size:13px">该次核实没有日志记录。</div>';
      var vNotice = '';
      if (selectedVrun && (selectedVrun.status === 'failed' || selectedVrun.status === 'blocked' || selectedVrun.status === 'skipped' || selectedVrun.status === 'partial')) {
        vNotice = '<div class="notice ' + ((selectedVrun.status === 'failed' || selectedVrun.status === 'blocked') ? 'bad' : 'warn') + '" style="margin:0 14px 10px">' + icon('alert') +
          '<div><strong>详情核实' + ({ failed: '失败', blocked: '触发风控', skipped: '已跳过', partial: '部分完成' }[selectedVrun.status] || selectedVrun.status) + '：</strong>' + esc(selectedVrun.message || '') + '</div></div>';
      }

      panel.innerHTML =
        '<div class="card">' +
          '<div class="card-head"><div><div class="card-title">' + icon('shield') + '详情核实记录</div><div class="card-sub">最近 ' + vruns.length + ' 次详情核实 · 仅统计从核实队列发起的详情查证（确认成交 / 已下架）</div></div></div>' +
          vrunsTable +
        '</div>' +
        (selectedVrunId ? '<div class="card mt-16"><div class="card-head"><div><div class="card-title">' + icon('activity') + '核实日志 <span class="badge muted">详情核实 #' + selectedVrunId + '</span></div><div class="card-sub">共 ' + vlogs.length + ' 条</div></div></div>' + vNotice + '<div class="log-view" style="margin:0 14px 14px">' + vlogsHtml + '</div></div>' : '');

      currentActions['open-vrun'] = function (el) {
        Radar.setQuery({ vrun: el.getAttribute('data-vrun') });
        ctx.reload();
      };
    }

    var baseActions = Radar.monitorActions(ctx, {
      favoriteRefresh: true,
      onDeleted: function () { location.hash = '#/monitors'; }
    });
    Radar.currentActions = Object.assign({}, currentActions, baseActions, {
      'recheck-ended': async function (el) {
        if (el.disabled) return;
        el.disabled = true;
        var original = el.innerHTML;
        el.innerHTML = '<span class="spinner"></span><span>正在核实…</span>';
        try {
          var res = await Radar.api.recheckEnded(id, { limit: 20 });
          var r = res.result || {};
          if (res.crawler) { Radar.state.status = res.crawler; Radar.updateChrome(res.crawler); }
          var msg = r.message || ('已核实 ' + (r.checked || 0) + ' 条：成交 ' + (r.sold || 0) + '，下架 ' + (r.delisted || 0));
          Radar.toast(msg, r.status === 'blocked' ? 'warn' : 'success', 6500);
          if (ctx.alive()) Radar.refreshRoute({ scroll: false });
        } catch (err) {
          el.disabled = false;
          el.innerHTML = original;
          Radar.toast(err.message || '核实待定记录失败', 'error', 6000);
        }
      },
      'ai-suggest': function () {
        var ids = aiSelectedIds();
        if (tab === 'listings' && ids.length) {
          Radar.openAiRuleAssistant(id, {
            listingIds: ids,
            onApplied: function () { if (ctx.alive()) ctx.reload(); }
          });
          return;
        }
        Radar.toast('请在「挂牌商品」中勾选要参与规则审查的挂牌（可多选），再点击「AI 审查」', 'info', 3600);
        if (tab !== 'listings') {
          Radar.setQuery({ tab: 'listings', status: 'active', sort: null, fav: null, q: null });
          ctx.reload();
        }
      },
      'fav-listing': Radar.listingFavoriteAction({
        onChange: async function () {
          if (!ctx.alive()) return;
          if (tab === 'listings' && listFav) Radar.refreshRoute({ scroll: false });
        }
      }),
      'exclude-listing': Radar.listingExcludeAction({
        onChange: async function () {
          if (ctx.alive()) await Radar.refreshRoute({ scroll: false });
        }
      }),
      'block-seller': Radar.listingBlockSellerAction({
        onChange: async function () {
          if (ctx.alive()) await Radar.refreshRoute({ scroll: false });
        }
      }),
      'restore-listing': Radar.listingExcludeAction({
        onChange: async function () {
          if (ctx.alive()) await Radar.refreshRoute({ scroll: false });
        }
      })
    });
  };
})();
