/* 闲鱼行情雷达 · 页面：收藏夹 / 买卖动态 / 设置 */
(function () {
  'use strict';

  var Radar = window.Radar;
  var esc = Radar.esc, icon = Radar.icon, fmtMoney = Radar.fmtMoney, fmtNum = Radar.fmtNum,
      fmtInt = Radar.fmtInt, fmtPct = Radar.fmtPct, fmtTime = Radar.fmtTime, fmtFull = Radar.fmtFull,
      timeAgo = Radar.timeAgo, deltaChip = Radar.deltaChip, sourceBadge = Radar.sourceBadge,
      runStatusHtml = Radar.runStatusHtml, components = Radar.components;

  // ======================================================================
  // 收藏夹
  // ======================================================================
  function favoriteCard(item) {
    var isActive = item.status === 'active';
    var isDemo = item.monitor_source === 'demo';
    var price = isActive ? item.price : (item.ended_price !== null && item.ended_price !== undefined ? item.ended_price : item.price);
    var staleLink = Radar.isStaleItemLink(item.last_seen_at) || (!isActive && Radar.isStaleItemLink(item.ended_at));
    var canLink = !isDemo && !!item.item_url && !staleLink;
    var titleHtml = canLink
      ? '<a href="' + esc(item.item_url) + '" target="_blank" rel="noopener noreferrer" style="color:inherit">' + esc(item.title) + '</a>'
      : '<span' + (staleLink ? ' title="该链接已超过 1 天，打开闲鱼旧商品页容易触发风控，已隐藏链接"' : '') + '>' + esc(item.title) + '</span>';
    var statusBadge = isActive
      ? (isDemo ? '<span class="badge demo">' + icon('database', 'xs') + '模拟挂牌</span>' : '<span class="badge good">' + icon('tag', 'xs') + '在售中</span>')
      : (isDemo
        ? '<span class="badge purple">模拟成交</span>'
        : (item.status === 'delisted'
          ? '<span class="badge warn" title="闲鱼商品详情确认已下架">已下架</span>'
          : (item.status === 'unverified'
            ? '<span class="badge warn" title="尚未核实成交或下架">待核实</span>'
            : '<span class="badge muted">' + (item.estimated ? '已成交（估算）' : '已成交') + '</span>')));
    var spark = item.history && item.history.length > 1
      ? '<div class="mc-spark">' + RadarCharts.sparklineSvg(item.history.map(function (h) { return h.price; }), '#8b5cf6') + '</div>'
      : '';
    var txLine = item.transaction
      ? '<span>' + (item.transaction.kind === 'delisted' ? '下架前价格 ' : (item.transaction.kind === 'unverified' ? '待核实价格 ' : '成交价 ')) + fmtMoney(item.transaction.price) + (item.transaction.estimated ? '（估算）' : '') + '</span>'
      : '';
    return '' +
      '<article class="fav-card" data-listing-id="' + item.id + '">' +
        '<div class="top">' +
          '<div class="title">' + titleHtml + '</div>' +
          (isActive
            ? '<button type="button" class="icon-btn" data-action="exclude-listing" data-id="' + item.id + '" title="手动排除：从在售中移除并取消收藏，后续巡检不再加回" aria-label="排除该挂牌">' + icon('ban') + '</button>'
            : '') +
          (isActive && !isDemo && item.seller_name
            ? '<button type="button" class="icon-btn" data-action="block-seller" data-id="' + item.id + '" title="屏蔽卖家「' + esc(item.seller_name) + '」：加入本监控项的屏蔽名单，并清理该卖家的在售挂牌" aria-label="屏蔽卖家">' + icon('user-x') + '</button>'
            : '') +
          '<button type="button" class="icon-btn star active" data-action="fav-listing" data-id="' + item.id + '" title="取消收藏商品" aria-label="取消收藏">' + icon('star') + '</button>' +
        '</div>' +
        '<div class="fav-prices">' +
          '<div>' +
            '<div class="fav-main-price' + (isActive ? '' : ' ended') + '">' + fmtMoney(price) + '</div>' +
            '<div class="fav-meta" style="margin-top:4px">' + statusBadge + (item.below_target ? '<span class="badge warn">≤ 目标价</span>' : '') + '</div>' +
          '</div>' +
          '<div class="fav-compare">' +
            '<span>收藏价 <b>' + fmtMoney(item.favorite_price) + '</b></span>' +
            '<span>' + deltaChip(item.delta_since_favorite, item.delta_since_favorite_pct) + ' 较收藏时</span>' +
          '</div>' +
        '</div>' +
        spark +
        '<div class="fav-meta">' +
          '<a href="#/monitors/' + item.monitor_id + '" style="color:var(--accent);font-weight:600">' + esc(item.monitor_name) + '</a>' +
          (item.seller_name ? '<span>·</span><span>' + esc(item.seller_name) + '</span>' : '') +
          (item.location ? '<span>·</span><span>' + esc(item.location) + '</span>' : '') +
          '<span>·</span><span title="' + fmtFull(item.favorite_at) + '">收藏于 ' + fmtTime(item.favorite_at) + '（' + timeAgo(item.favorite_at) + '）</span>' +
        '</div>' +
        '<div class="fav-foot">' +
          '<span class="muted" style="font-size:12px">上架 ' + timeAgo(item.first_seen_at) + ' ' + txLine + '</span>' +
          '<span class="spacer"></span>' +
          '<a class="btn ghost sm" href="#/monitors/' + item.monitor_id + '?tab=listings">查看品类</a>' +
          (canLink ? '<a class="btn ghost sm" href="' + esc(item.item_url) + '" target="_blank" rel="noopener noreferrer">' + icon('external', 'xs') + '<span>闲鱼</span></a>' : '') +
        '</div>' +
      '</article>';
  }

  Radar.pages.favorites = async function (ctx) {
    var data = await Radar.api.favorites();
    if (!ctx.alive()) return;
    var monitors = data.monitors || [];
    var listings = data.listings || [];

    var favMonitorsHtml = monitors.length
      ? '<div class="monitor-grid">' + monitors.map(components.monitorCard).join('') + '</div>'
      : '<div class="card"><div class="empty"><div class="empty-icon">' + icon('radar') + '</div><strong>还没有收藏的品类</strong><span>在监控卡片或详情页点击星标，即可把品类固定到这里，随时查看最低价与成交价。</span><a class="btn ghost" href="#/monitors">' + icon('radar', 'xs') + '<span>去监控列表</span></a></div></div>';

    var favListingsHtml = listings.length
      ? '<div class="monitor-grid">' + listings.map(favoriteCard).join('') + '</div>'
      : '<div class="card"><div class="empty"><div class="empty-icon">' + icon('star') + '</div><strong>还没有收藏的商品</strong><span>在监控详情的「挂牌商品」里点击星标收藏单品；系统会记录收藏时的价格，并持续对比当前价或成交价。</span><a class="btn ghost" href="#/monitors">' + icon('tag', 'xs') + '<span>去挑选商品</span></a></div></div>';

    ctx.root.innerHTML =
      '<div class="stack">' +
        '<div class="page-head">' +
          '<div class="page-head-info">已收藏 <b>' + monitors.length + '</b> 个品类 · <b>' + listings.length + '</b> 个商品 · 收藏时自动记录价格，便于对比最低价与买卖价格</div>' +
          '<a class="btn ghost sm" href="#/monitors">' + icon('radar', 'xs') + '<span>全部监控</span></a>' +
        '</div>' +
        '<section class="stack">' +
          '<div class="card-title" style="font-size:16px">' + icon('star') + '收藏的品类 <span class="badge warn">' + monitors.length + '</span></div>' +
          favMonitorsHtml +
        '</section>' +
        '<section class="stack">' +
          '<div class="card-title" style="font-size:16px">' + icon('tag') + '收藏的商品 <span class="badge purple">' + listings.length + '</span></div>' +
          favListingsHtml +
        '</section>' +
      '</div>';

    ctx.setHeader('收藏夹', '收藏的品类与商品，对比收藏价与当前价格');

    Radar.currentActions = Object.assign(
      Radar.monitorActions(ctx, { favoriteRefresh: true }),
      {
        'fav-listing': Radar.listingFavoriteAction({
          onChange: function (res) {
            if (!res.is_favorite && ctx.alive()) Radar.refreshRoute({ scroll: false });
          }
        }),
        'exclude-listing': Radar.listingExcludeAction({
          onChange: function () {
            if (ctx.alive()) Radar.refreshRoute({ scroll: false });
          }
        }),
        'block-seller': Radar.listingBlockSellerAction({
          onChange: function () {
            if (ctx.alive()) Radar.refreshRoute({ scroll: false });
          }
        })
      }
    );
  };

  // ======================================================================
  // 买卖动态（成交记录）
  // ======================================================================
  function bindActivityBanner(ctx, bannerEl) {
    ctx.onStatus(function (status) {
      if (!bannerEl) return;
      if (status.cooldown_until) {
        bannerEl.innerHTML = '<div class="info-banner bad">' + icon('alert') +
          '<div><strong>平台风控冷却中：</strong>还剩 ' + Radar.fmtDurationSec(status.cooldown_remaining_seconds) + '（至 ' + fmtTime(status.cooldown_until) + '）。冷却期间不会访问闲鱼，也不会重试或绕过验证。</div></div>';
      } else if (status.paused) {
        bannerEl.innerHTML = '<div class="info-banner warn">' + icon('pause') + '<div><strong>自动巡检已暂停：</strong>手动巡检仍可使用。</div></div>';
      } else {
        bannerEl.innerHTML = '';
      }
    });
  }

  function activityMonitorSelectHtml(monitors, monitorId) {
    return '<select class="select sm" id="activity-monitor" style="width:auto;max-width:220px" aria-label="按监控项筛选">' +
      '<option value="">全部监控项</option>' +
      monitors.map(function (m) { return '<option value="' + m.id + '"' + (monitorId === Number(m.id) ? ' selected' : '') + '>' + esc(m.name) + '</option>'; }).join('') +
    '</select>';
  }

  Radar.pages.activity = async function (ctx) {
    var monitorsRes = await Radar.api.monitors();
    if (!ctx.alive()) return;
    var monitors = monitorsRes.items || [];
    var monitorId = ctx.query.monitor ? Number(ctx.query.monitor) : null;
    if (monitorId && !monitors.some(function (m) { return Number(m.id) === monitorId; })) monitorId = null;

    var unverifiedTotal = monitors.reduce(function (sum, m) { return sum + Number(m.unverified_count || 0); }, 0);
    var recheckBtnHtml = unverifiedTotal > 0
      ? '<button type="button" class="btn sm ghost" id="activity-recheck-btn" title="每批最多核实 20 条，完成后可再次点击继续（拟人节奏）">' + icon('shield', 'xs') + '<span>核实下一批（剩余 ' + fmtInt(unverifiedTotal) + '）</span></button>'
      : '';
    ctx.root.innerHTML =
      '<div class="stack">' +
        '<div id="activity-banner"></div>' +
        '<div class="card">' +
          '<div class="toolbar mb-12">' +
            '<div class="card-sub hide-xs" style="flex:1">巡检发现真实成交或下架后，会在这里记录；两者用不同标签区分</div>' +
            recheckBtnHtml +
            activityMonitorSelectHtml(monitors, monitorId) +
          '</div>' +
          '<div id="activity-panel"><div class="page-loading"><span class="spinner"></span>加载中…</div></div>' +
        '</div>' +
      '</div>';

    bindActivityBanner(ctx, ctx.root.querySelector('#activity-banner'));

    var recheckBtn = ctx.root.querySelector('#activity-recheck-btn');
    if (recheckBtn) {
      recheckBtn.addEventListener('click', async function () {
        if (recheckBtn.disabled) return;
        var targets = monitorId
          ? monitors.filter(function (m) { return Number(m.id) === monitorId && Number(m.unverified_count || 0) > 0; })
          : monitors.filter(function (m) { return Number(m.unverified_count || 0) > 0; });
        if (!targets.length) {
          Radar.toast('当前筛选的监控项没有待核实记录', 'info', 2600);
          return;
        }
        recheckBtn.disabled = true;
        var original = recheckBtn.innerHTML;
        recheckBtn.innerHTML = '<span class="spinner"></span><span>正在核实…</span>';
        try {
          var summary = { checked: 0, sold: 0, delisted: 0, online: 0, failed: 0 };
          var blockedMessage = '';
          var lastMessage = '';
          for (var i = 0; i < targets.length; i++) {
            var res = await Radar.api.recheckEnded(targets[i].id, { limit: 20 });
            var r = res.result || {};
            summary.checked += Number(r.checked || 0);
            summary.sold += Number(r.sold || 0);
            summary.delisted += Number(r.delisted || 0);
            summary.online += Number(r.online || 0);
            summary.failed += Number(r.failed || 0);
            lastMessage = r.message || '';
            if (res.crawler) { Radar.state.status = res.crawler; Radar.updateChrome(res.crawler); }
            if (r.status === 'blocked') { blockedMessage = r.message || '核实触发平台安全校验'; break; }
          }
          var summaryMessage = '本次核实 ' + summary.checked + ' 条：成交 ' + summary.sold + '，下架 ' + summary.delisted + '，恢复在售 ' + summary.online + (summary.failed ? '，失败 ' + summary.failed : '');
          Radar.toast(blockedMessage || ((targets.length === 1 && lastMessage) ? lastMessage : summaryMessage), blockedMessage ? 'warn' : 'success', 6500);
          if (ctx.alive()) Radar.refreshRoute({ scroll: false });
        } catch (err) {
          recheckBtn.disabled = false;
          recheckBtn.innerHTML = original;
          Radar.toast(err.message || '核实待定记录失败', 'error', 6000);
        }
      });
    }

    var panel = ctx.root.querySelector('#activity-panel');
    var monSelect = ctx.root.querySelector('#activity-monitor');
    monSelect.addEventListener('change', function () {
      Radar.setQuery({ monitor: monSelect.value || null });
      ctx.reload();
    });

    var res = await Radar.api.activity({ limit: 100, monitor_id: monitorId || undefined });
    if (!ctx.alive()) return;
    var txs = res.items || [];
    panel.innerHTML =
      '<div class="page-head-info mb-12">最近 ' + txs.length + ' 笔成交 / 下架记录' + (monitorId ? '（已按监控项筛选）' : '') + ' · 闲鱼数据源通过商品详情区分「卖掉了」与「已下架」，不再把下架计入成交</div>' +
      (txs.length
        ? '<div>' + txs.map(function (tx) { return components.txRow(tx, { hideMonitor: !!monitorId }); }).join('') + '</div>'
        : '<div class="empty"><div class="empty-icon">' + icon('swap') + '</div><strong>暂无成交记录</strong><span>巡检确认商品真实成交或下架后，会在这里记录。</span></div>');
  };

  // ======================================================================
  // 巡检与日志（巡检记录 / 运行日志）
  // ======================================================================
  function logRowsHtml(items) {
    if (!items.length) {
      return '<div class="empty" style="padding:26px 14px"><div class="empty-icon">' + icon('activity') + '</div><strong>暂无日志</strong><span>巡检开始后，这里会显示拟人化节奏、请求次数、解析结果与风控提示。</span></div>';
    }
    return items.map(function (l) {
      return '<div class="log-row lvl-' + esc(l.level) + '">' +
        '<span class="log-time">' + fmtTime(l.created_at, true) + '</span>' +
        Radar.levelBadge(l.level) +
        '<span class="log-msg">' + esc(l.message) + '</span>' +
      '</div>';
    }).join('');
  }

  Radar.pages.runs = async function (ctx) {
    var tab = ['runs', 'verify', 'logs'].indexOf(ctx.query.tab) >= 0 ? ctx.query.tab : 'runs';
    var monitorsRes = await Radar.api.monitors();
    if (!ctx.alive()) return;
    var monitors = monitorsRes.items || [];
    var monitorId = ctx.query.monitor ? Number(ctx.query.monitor) : null;
    if (monitorId && !monitors.some(function (m) { return Number(m.id) === monitorId; })) monitorId = null;
    var runFilter = ctx.query.run ? Number(ctx.query.run) : null;
    var verifyRunFilter = ctx.query.vrun ? Number(ctx.query.vrun) : null;

    var tabsBar = [
      { key: 'runs', label: '巡检记录', icon: 'database' },
      { key: 'verify', label: '详情核实', icon: 'shield' },
      { key: 'logs', label: '运行日志', icon: 'activity' }
    ].map(function (t) {
      return '<button type="button" class="tab' + (tab === t.key ? ' active' : '') + '" data-act-tab="' + t.key + '">' + icon(t.icon, 'xs') + t.label + '</button>';
    }).join('');

    ctx.root.innerHTML =
      '<div class="stack">' +
        '<div id="activity-banner"></div>' +
        '<div class="card">' +
          '<div class="toolbar mb-12">' +
            '<div class="tabs" style="border-bottom:none;margin-bottom:-10px;flex:1">' + tabsBar + '</div>' +
            activityMonitorSelectHtml(monitors, monitorId) +
          '</div>' +
          '<div id="activity-panel"><div class="page-loading"><span class="spinner"></span>加载中…</div></div>' +
        '</div>' +
      '</div>';

    bindActivityBanner(ctx, ctx.root.querySelector('#activity-banner'));

    var panel = ctx.root.querySelector('#activity-panel');
    var tabTimer = null;

    ctx.root.querySelectorAll('[data-act-tab]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var next = btn.getAttribute('data-act-tab');
        Radar.setQuery({ tab: next === 'runs' ? null : next, run: null, vrun: null });
        ctx.reload();
      });
    });
    var monSelect = ctx.root.querySelector('#activity-monitor');
    monSelect.addEventListener('change', function () {
      Radar.setQuery({ monitor: monSelect.value || null, run: null, vrun: null });
      ctx.reload();
    });

    // -------------------------------------------------------------- runs
    if (tab === 'runs') {
      var runsRes = await Radar.api.runs({ limit: 40, monitor_id: monitorId || undefined });
      if (!ctx.alive()) return;
      var runs = runsRes.items || [];
      panel.innerHTML = runs.length
        ? '<div class="page-head-info mb-12">最近 ' + runs.length + ' 次巡检 · 点击某一行查看该次运行日志</div>' +
          '<div class="table-wrap"><table class="data-table"><thead><tr>' +
            '<th>开始时间</th><th>监控项</th><th>状态</th><th class="num">耗时</th><th class="num">商品</th><th class="num">新增</th><th class="num">调价</th><th class="num">结束挂牌</th><th>触发</th><th>说明</th>' +
          '</tr></thead><tbody>' +
          runs.map(function (r) {
            return '<tr class="clickable" data-run-open="' + r.id + '">' +
              '<td class="nowrap" title="' + fmtFull(r.started_at) + '">' + fmtTime(r.started_at) + '</td>' +
              '<td class="nowrap"><a href="#/monitors/' + (r.monitor_id || '') + '" style="color:var(--accent);font-weight:600">' + esc(r.monitor_name || ('#' + r.monitor_id)) + '</a></td>' +
              '<td>' + runStatusHtml(r.status) + '</td>' +
              '<td class="num">' + (r.duration_ms !== null && r.duration_ms !== undefined ? Radar.fmtDurationMs(r.duration_ms) : '—') + '</td>' +
              '<td class="num">' + fmtInt(r.items_found) + '</td>' +
              '<td class="num">' + fmtInt(r.new_items) + '</td>' +
              '<td class="num">' + fmtInt(r.price_changes) + '</td>' +
              '<td class="num">' + fmtInt(r.ended_items) + '</td>' +
              '<td class="nowrap">' + ({ manual: '手动', scheduler: '定时' }[r.trigger] || esc(r.trigger)) + '</td>' +
              '<td class="msg">' + esc(r.message || '') + '</td>' +
            '</tr>';
          }).join('') +
          '</tbody></table></div>'
        : '<div class="empty"><div class="empty-icon">' + icon('database') + '</div><strong>暂无巡检记录</strong><span>在监控项点击「立即巡检」或等待定时调度后，这里会出现每次巡检的明细。</span></div>';

      panel.querySelectorAll('tr[data-run-open]').forEach(function (tr) {
        tr.addEventListener('click', function (e) {
          if (e.target.closest && e.target.closest('a')) return;
          Radar.setQuery({ tab: 'logs', run: tr.getAttribute('data-run-open'), vrun: null });
          ctx.reload();
        });
      });
    }

    // ------------------------------------------------------------ verify
    if (tab === 'verify') {
      var vrRes = await Radar.api.verifyRuns({ limit: 40, monitor_id: monitorId || undefined });
      if (!ctx.alive()) return;
      var vruns = vrRes.items || [];
      var selectedVerifyId = verifyRunFilter || (vruns[0] ? vruns[0].id : null);
      var vlogs = [];
      if (selectedVerifyId) {
        var vlogRes = await Radar.api.verifyLogs({ run_id: selectedVerifyId, limit: 300 }).catch(function () { return { items: [] }; });
        if (!ctx.alive()) return;
        vlogs = vlogRes.items || [];
      }
      var vTable = vruns.length
        ? '<div class="page-head-info mb-12">最近 ' + vruns.length + ' 次详情核实 · 点击某一行查看该次核实日志（仅由核实队列发起，与巡检分开）</div>' +
          '<div class="table-wrap"><table class="data-table"><thead><tr>' +
            '<th>开始时间</th><th>监控项</th><th>状态</th><th class="num">耗时</th><th class="num">核实</th><th class="num">成交</th><th class="num">已下架</th><th class="num">仍在线</th><th>说明</th>' +
          '</tr></thead><tbody>' +
          vruns.map(function (r) {
            return '<tr class="clickable' + (r.id === selectedVerifyId ? ' selected-run' : '') + '" data-vrun-open="' + r.id + '">' +
              '<td class="nowrap" title="' + fmtFull(r.started_at) + '">' + fmtTime(r.started_at) + '</td>' +
              '<td class="nowrap">' + (r.monitor_id ? '<a href="#/monitors/' + r.monitor_id + '" style="color:var(--accent);font-weight:600">' + esc(r.monitor_name || ('#' + r.monitor_id)) + '</a>' : esc(r.monitor_name || '—')) + '</td>' +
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
        : '<div class="empty"><div class="empty-icon">' + icon('shield') + '</div><strong>暂无详情核实记录</strong><span>巡检发现消失的挂牌并进入核实队列后，这里会出现每次核实（确认成交 / 已下架）的明细。</span></div>';

      var vlogsHtml = vlogs.length
        ? vlogs.map(function (l) {
            return '<div class="log-row lvl-' + esc(l.level) + '"><span class="log-time">' + fmtTime(l.created_at, true) + '</span>' + Radar.levelBadge(l.level) + '<span class="log-msg">' + esc(l.message) + '</span></div>';
          }).join('')
        : '<div class="text-muted" style="padding:14px;color:var(--muted);font-size:13px">该次核实没有日志记录。</div>';

      panel.innerHTML = vTable +
        (selectedVerifyId ? '<div class="card" style="margin-top:14px"><div class="card-head"><div><div class="card-title">' + icon('shield') + '核实日志 <span class="badge muted">详情核实 #' + selectedVerifyId + '</span></div><div class="card-sub">共 ' + vlogs.length + ' 条</div></div></div><div class="log-view" style="margin:0 14px 14px">' + vlogsHtml + '</div></div>' : '');

      panel.querySelectorAll('tr[data-vrun-open]').forEach(function (tr) {
        tr.addEventListener('click', function (e) {
          if (e.target.closest && e.target.closest('a')) return;
          Radar.setQuery({ vrun: tr.getAttribute('data-vrun-open') });
          ctx.reload();
        });
      });
    }

    // -------------------------------------------------------------- logs
    if (tab === 'logs') {
      panel.innerHTML =
        '<div class="page-head-info mb-12" id="logs-info">加载日志…</div>' +
        '<div class="log-view" id="log-view"><div class="page-loading"><span class="spinner"></span>加载日志…</div></div>';

      var logView = panel.querySelector('#log-view');
      var logsInfo = panel.querySelector('#logs-info');
      var lastId = 0;
      var allLogs = [];

      function drawLogs(scrollBottom) {
        logView.innerHTML = logRowsHtml(allLogs);
        if (scrollBottom) logView.scrollTop = logView.scrollHeight;
      }
      function updateInfo(extra) {
        logsInfo.innerHTML = (runFilter ? '正在查看记录 <b>#' + runFilter + '</b> 的日志' : '最近运行日志 · 每 4 秒自动追加新日志' + (extra ? ' · ' + extra : '')) +
          (runFilter ? ' · <a href="#/runs?tab=logs" style="color:var(--accent);font-weight:600">查看全部实时日志</a>' : '');
      }

      try {
        var logsRes = await Radar.api.logs({ run_id: runFilter || undefined, limit: 200 });
        if (!ctx.alive()) return;
        allLogs = logsRes.items || [];
        lastId = allLogs.length ? allLogs[allLogs.length - 1].id : 0;
      } catch (err) {
        if (!ctx.alive()) return;
        logView.innerHTML = Radar.errorBoxHTML(err, '重试加载日志');
        var retry = logView.querySelector('[data-retry]');
        if (retry) retry.addEventListener('click', function () { ctx.reload(); });
        return;
      }
      updateInfo('共 ' + allLogs.length + ' 条');
      drawLogs(!runFilter);

      if (!runFilter) {
        var polling = false;
        tabTimer = setInterval(async function () {
          if (polling || !ctx.alive() || document.hidden) return;
          polling = true;
          try {
            var more = await Radar.api.logs({ after_id: lastId, limit: 200 });
            if (!ctx.alive()) return;
            var items = more.items || [];
            if (items.length) {
              var nearBottom = logView.scrollHeight - logView.scrollTop - logView.clientHeight < 80;
              allLogs = allLogs.concat(items).slice(-300);
              lastId = items[items.length - 1].id;
              logView.innerHTML = logRowsHtml(allLogs);
              if (nearBottom) logView.scrollTop = logView.scrollHeight;
              updateInfo('共 ' + allLogs.length + ' 条');
            }
          } catch (_) { /* 下一轮重试 */ }
          polling = false;
        }, 4000);
        ctx.onCleanup(function () { clearInterval(tabTimer); });
      }
    }
  };

  // ======================================================================
  // 设置
  // ======================================================================
  var COOKIE_HOWTO =
    '推荐用上面的「从当前浏览器一键导入」：安装一次随程序附带的浏览器扩展即可自动读取当前 Edge / Chrome 里已登录的闲鱼 Cookie。' +
    '也可以手动粘贴：在已登录闲鱼的浏览器里按 F12 → Network（网络）→ 点开任意一个 h5api.m.goofish.com 请求 → 在「标头 / Cookie」中复制整行 Cookie；' +
    '或右键该请求「复制 → 以 cURL 格式复制」后整段粘贴到这里，保存时会自动提取 Cookie。Cookie 只保存在本机 SQLite 数据库中，不会上传到任何第三方。';

  // ---------------------------------------------- 浏览器扩展通信（一键导入）
  var extPongWaiter = null;
  var extImportWaiters = {};

  window.addEventListener('message', function (event) {
    if (event.source !== window) return;
    var data = event.data;
    if (!data || data.source !== 'xyr-extension') return;
    if (data.type === 'pong' && extPongWaiter) {
      var waiter = extPongWaiter;
      extPongWaiter = null;
      waiter(data);
    }
    if (data.type === 'import-result' && data.requestId && extImportWaiters[data.requestId]) {
      var resolve = extImportWaiters[data.requestId];
      delete extImportWaiters[data.requestId];
      resolve(data);
    }
  });

  function pingExtension(timeoutMs) {
    return new Promise(function (resolve) {
      var done = false;
      var timer = setTimeout(function () {
        if (done) return;
        done = true;
        extPongWaiter = null;
        resolve(null);
      }, timeoutMs || 500);
      extPongWaiter = function (data) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        resolve(data);
      };
      window.postMessage({ source: 'xyr-page', type: 'ping' }, window.location.origin);
    });
  }

  function askExtensionImport(timeoutMs) {
    return new Promise(function (resolve) {
      var requestId = 'req-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8);
      var done = false;
      var timer = setTimeout(function () {
        if (done) return;
        done = true;
        delete extImportWaiters[requestId];
        resolve({ ok: false, timeout: true, message: '扩展响应超时，请刷新页面后再试' });
      }, timeoutMs || 20000);
      extImportWaiters[requestId] = function (data) {
        if (done) return;
        done = true;
        clearTimeout(timer);
        resolve(data);
      };
      window.postMessage({ source: 'xyr-page', type: 'import-cookie', requestId: requestId }, window.location.origin);
    });
  }

  function openExtensionInstallModal() {
    var body =
      '<div class="stack" style="gap:12px">' +
        '<div class="notice orange">' + icon('shield') + '<div>扩展只读取 <code>*.goofish.com</code> 的 Cookie（包括 HttpOnly 登录 Cookie），并且只发送到本机 <code>127.0.0.1 / localhost</code> 上的行情雷达，不经过任何外部服务器，也不需要关闭当前浏览器。</div></div>' +
        '<div>' +
          '<div class="card-title" style="font-size:14px;margin-bottom:6px">' + icon('bolt') + '安装步骤（只需一次，约 30 秒）</div>' +
          '<ol class="ext-steps">' +
            '<li>点击 <a class="btn primary sm" href="/api/browser-extension.zip" download style="vertical-align:middle">' + icon('database', 'xs') + '<span>下载扩展包 zip</span></a>，解压到任意文件夹（得到 <code>xianyu-radar-cookie-helper</code> 文件夹）。</li>' +
            '<li>在 Edge 地址栏打开 <code>edge://extensions</code>（Chrome 则打开 <code>chrome://extensions</code>）。</li>' +
            '<li>打开页面上的「开发人员模式 / 开发者模式」开关。</li>' +
            '<li>点击「加载解压缩的扩展」，选择解压出的 <code>xianyu-radar-cookie-helper</code> 文件夹（里面应有 <code>manifest.json</code>）。</li>' +
            '<li>回到本页<strong>刷新一下（F5）</strong>，再点击「从当前浏览器一键导入」。</li>' +
          '</ol>' +
        '</div>' +
        '<div class="notice">' + icon('info') + '<div>请确认当前浏览器已经登录 <a href="https://www.goofish.com/" target="_blank" rel="noopener noreferrer" style="text-decoration:underline">www.goofish.com</a>；扩展装好后也可以直接点击浏览器工具栏里的扩展图标导入。若不想安装扩展，可以关闭本窗口，用下方手动粘贴（支持整段 cURL）方式。</div></div>' +
      '</div>';
    Radar.openModal({
      title: '从当前浏览器一键导入 Cookie',
      size: 'wide',
      body: body,
      footer: '<button type="button" class="btn ghost" data-modal-close>稍后手动粘贴</button>' +
        '<button type="button" class="btn primary" id="ext-reload">' + icon('refresh') + '<span>我已安装，刷新页面</span></button>',
      onMount: function (dialog) {
        var btn = dialog.querySelector('#ext-reload');
        btn.addEventListener('click', function () {
          Radar.closeModal();
          location.reload();
        });
      }
    });
  }

  function cookieStatusText(c) {
    if (!c.cookie_set) return '<span class="badge warn">未配置 Cookie</span> <span class="card-sub">闲鱼数据源的巡检会被跳过；演示数据源不受影响。</span>';
    var src = c.cookie_source === 'settings' ? '设置页保存' : '环境变量 XY_XIANYU_COOKIE';
    return '<span class="badge good">已配置 Cookie</span> <span class="card-sub">来源：' + esc(src) + ' · 长度 ' + fmtInt(c.cookie_length) + ' 字符</span>';
  }

  function statusCardHtml(status) {
    if (!status) return '<div class="page-loading"><span class="spinner"></span>加载状态…</div>';
    var b = status.daily_budget || {};
    var sess = status.source_session;
    var last = status.last_run;
    var cooldownText = status.cooldown_until
      ? '<span style="color:var(--bad);font-weight:650">冷却中 · 剩余 ' + Radar.fmtDurationSec(status.cooldown_remaining_seconds) + '（至 ' + fmtTime(status.cooldown_until) + '）</span> ' +
        '<button type="button" class="btn ghost sm" data-action="clear-cooldown" title="清除本地冷却计时并关闭会话；平台侧风控仍可能再次返回校验">解除冷却</button>'
      : '无';
    var schedText = !status.scheduler_running ? '未运行' : (status.paused ? '运行中 · 已暂停' : (status.scheduler_enabled ? '运行中' : '已关闭'));
    var kv = [
      ['调度循环', schedText + '（每 ' + status.tick_seconds + ' 秒检查到期任务）'],
      ['活跃时段', status.in_active_hours ? '当前在活跃时段内' : '当前为夜间休眠，到点自动恢复'],
      ['当前任务', status.running && status.current
        ? (status.current.task === 'recheck'
          ? '正在核实待定记录「' + esc(status.current.monitor_name) + '」（' + fmtInt(status.current.checked || 0) + '/' + fmtInt(status.current.total || 0) + '）'
          : (status.current.task === 'verify'
            ? '正在低频核实商品详情状态（' + fmtInt(status.current.checked || 0) + '/' + fmtInt(status.current.total || 0) + '）'
            : '正在巡检「' + esc(status.current.monitor_name) + '」（#' + esc(status.current.run_id) + '）'))
        : '空闲'],
      ['风控冷却', cooldownText],
      ['详情核实', (function () {
        var dv = status.detail_verify || {};
        return '队列 ' + fmtInt(dv.queue || 0) + ' 条'
          + (dv.paused_until ? ' · 暂停至 ' + fmtTime(dv.paused_until) : '')
          + ' · 每 ' + fmtInt(dv.interval_minutes || 10) + ' 分钟一批'
          + (dv.batch_size ? '（最多 ' + fmtInt(dv.batch_size) + ' 条）' : '（不限条数）')
          + ' · ' + (dv.max_age_hours ? '超过 ' + fmtInt(dv.max_age_hours) + ' 小时未再出现的挂牌直接标下架' : '不限制挂牌间隔');
      })()],
      ['今日请求预算', fmtInt(b.used) + ' / ' + (b.limit ? fmtInt(b.limit) : '不限') + (b.limit ? '（剩余 ' + fmtInt(b.remaining) + ' 次，仅统计闲鱼请求）' : '')],
      ['下次计划巡检', status.next_crawl_at ? fmtTime(status.next_crawl_at) + '（' + timeAgo(status.next_crawl_at) + '）' : '暂无（没有启用的监控项）'],
      ['服务器时间', fmtTime(status.server_time) + ' · 每 6 秒自动刷新'],
      ['最近一次巡检', last ? runStatusHtml(last.status) + ' · ' + esc(last.monitor_name || '') + ' · ' + fmtTime(last.started_at) + '<br><span style="font-weight:500;color:var(--muted);font-size:12px">' + esc(last.message || '') + '</span>' : '暂无']
    ];
    if (sess) {
      var cookieState = sess.cookie_configured ? (sess.has_cookie ? '已加载到会话' : '已配置，待新会话加载') : '未配置';
      kv.splice(7, 0, ['闲鱼会话', '会话 #' + (sess.session_seq || 0) + ' · 本次已请求 ' + (sess.requests_in_session || 0) + ' 次 · Cookie ' + cookieState + ' · ' + (sess.warmed ? '已预热' : '未预热')]);
    }
    return '<div class="kv-list">' + kv.map(function (row) {
      return '<div class="kv"><span class="k">' + esc(row[0]) + '</span><span class="v">' + row[1] + '</span></div>';
    }).join('') + '</div>';
  }

  function crawlerFormHtml(c, defaults, uaPresets) {
    c = c || {};
    uaPresets = uaPresets || [];
    function num(idLabel, key, suffix, step, min, max, hint) {
      var val = c[key] !== undefined && c[key] !== null ? c[key] : (defaults ? defaults[key] : '');
      return '<div class="field"><label for="' + idLabel + '">' + esc(keyLabel(key)) + '</label>' +
        '<div class="input-suffix"><input class="input" id="' + idLabel + '" data-cs-field="' + key + '" type="number" step="' + step + '" min="' + min + '" max="' + max + '" value="' + esc(val) + '"><span>' + suffix + '</span></div>' +
        (hint ? '<span class="hint">' + hint + '</span>' : '') + '</div>';
    }
    function keyLabel(key) {
      return {
        min_delay_seconds: '最小请求间隔', max_delay_seconds: '最大请求间隔',
        page_delay_min_seconds: '最小翻页间隔', page_delay_max_seconds: '最大翻页间隔',
        long_break_every: '长休息触发次数', long_break_minutes: '长休息时长',
        session_rotate_after: '会话轮换阈值', block_cooldown_minutes: '触发风控后冷却',
        jitter_pct: '间隔抖动比例', daily_request_limit: '每日请求预算',
        max_pages_cap: '最多翻页上限', detail_verify_max_age_hours: '详情核实最大间隔'
      }[key] || key;
    }
    var uaValue = String(c.user_agent || '').trim();
    var uaMatched = uaPresets.some(function (preset) { return preset.value === uaValue; });
    var uaSelectValue = !uaValue ? '' : (uaMatched ? uaValue : '__custom');
    var uaPresetOptions = uaPresets.map(function (preset) {
      return '<option value="' + esc(preset.value) + '"' + (uaSelectValue === preset.value ? ' selected' : '') + '>' + esc(preset.label) + '</option>';
    }).join('');
    return '' +
      '<div class="form-grid">' +
        '<div class="field"><label for="set-default-source">新监控项默认数据源</label>' +
          '<select class="select" id="set-default-source">' +
            '<option value="demo"' + (c.default_source !== 'xianyu' ? ' selected' : '') + '>演示数据（离线模拟）</option>' +
            '<option value="xianyu"' + (c.default_source === 'xianyu' ? ' selected' : '') + '>闲鱼公开页（需 Cookie）</option>' +
          '</select><span class="hint">新增监控项时表单默认选中的数据源。</span></div>' +
        '<div class="field"><span class="field-label">调度开关</span>' +
          '<div style="display:flex;flex-direction:column;gap:2px">' +
            '<label class="switch" style="padding:5px 0"><input type="checkbox" id="set-scheduler"' + (c.scheduler_enabled ? ' checked' : '') + '><span class="switch-track"></span><span>启用自动定时巡检</span></label>' +
            '<label class="switch" style="padding:5px 0"><input type="checkbox" id="set-paused"' + (c.paused ? ' checked' : '') + '><span class="switch-track"></span><span>暂停自动巡检（手动巡检仍可执行）</span></label>' +
          '</div></div>' +
        num('set-min-delay', 'min_delay_seconds', '秒', '0.5', 0.5, 120, '每次会话开始、会话间隔的基础等待，实际会叠加随机抖动。') +
        num('set-max-delay', 'max_delay_seconds', '秒', '0.5', 0.5, 300, '单个监控巡检完成后的最短休息区间上限。') +
        num('set-page-min', 'page_delay_min_seconds', '秒', '0.5', 0.5, 300, '翻页之间随机停顿的下限，模拟浏览阅读。') +
        num('set-page-max', 'page_delay_max_seconds', '秒', '0.5', 0.5, 600, '翻页之间随机停顿的上限。') +
        num('set-jitter-pct', 'jitter_pct', '%', '1', 0, 50, '计算下次巡检时间时叠加 ±随机百分比，避免固定整点请求。') +
        num('set-break-every', 'long_break_every', '次', '1', 0, 200, '连续请求达到此次数后进入长休息；0 表示关闭。') +
        num('set-break-minutes', 'long_break_minutes', '分钟', '1', 0, 240, '长休息的基准时长，实际 ±15% 随机。') +
        num('set-rotate-after', 'session_rotate_after', '次', '1', 0, 1000, '同一会话请求达到此次数后关闭连接、重新预热并轮换浏览器标识。') +
        num('set-cooldown', 'block_cooldown_minutes', '分钟', '1', 5, 1440, '遇到登录/滑块/RGV587 等校验后停止访问闲鱼的冷却时长，期间不会重试。') +
        num('set-budget', 'daily_request_limit', '次/日', '1', 0, 5000, '每日闲鱼请求总预算（含首页预热与搜索请求）；0 表示不限。建议 50~300。') +
        num('set-pages-cap', 'max_pages_cap', '页', '1', 1, 5, '单个监控项最多抓取页数的硬上限，每个监控项自身也可单独设置（1~3 页）。') +
        num('set-detail-max-age', 'detail_verify_max_age_hours', '小时', '1', 0, 720, '最后一次出现在搜索结果中超过该小时数的消失挂牌不再查商品详情，直接标记为已下架（0 表示不限制，即所有消失挂牌都去核实详情，建议 24）。') +
        '<div class="field"><label for="set-start">活跃时段开始</label><input class="input" id="set-start" type="time" value="' + esc(c.active_start || '07:30') + '"><span class="hint">夜间休眠期间调度器不会发起巡检。</span></div>' +
        '<div class="field"><label for="set-end">活跃时段结束</label><input class="input" id="set-end" type="time" value="' + esc(c.active_end || '23:30') + '"><span class="hint">支持跨午夜时段，例如 22:00 ~ 06:00。</span></div>' +
        '<div class="field full"><label for="set-user-agent-preset">User-Agent（浏览器标识）</label>' +
          '<div class="row wrap" style="align-items:stretch">' +
            '<select class="select" id="set-user-agent-preset" style="flex:0 1 260px">' +
              '<option value=""' + (uaSelectValue === '' ? ' selected' : '') + '>自动（按 Cookie 固定一个桌面浏览器）</option>' +
              uaPresetOptions +
              '<option value="__custom"' + (uaSelectValue === '__custom' ? ' selected' : '') + '>自定义 User-Agent</option>' +
            '</select>' +
            '<input class="input" id="set-user-agent" maxlength="500" spellcheck="false" autocomplete="off" placeholder="留空自动；或粘贴完整 User-Agent" value="' + esc(uaValue) + '" style="flex:1 1 320px;min-width:220px">' +
          '</div>' +
          '<span class="hint">留空时同一 Cookie 固定使用同一个桌面浏览器 UA，不随会话轮换、退避重试或服务重启而跳变；选择预设或填写自定义 UA 后固定使用该值。保存后立即重置闲鱼会话。</span>' +
          '<div id="set-user-agent-preview" class="card-sub" style="margin-top:6px;line-height:1.7"></div></div>' +
        '<div class="field full"><label class="switch"><input type="checkbox" id="set-warmup"' + (c.warmup_enabled ? ' checked' : '') + '><span class="switch-track"></span><span>请求搜索接口前先浏览闲鱼首页（会话预热）</span></label>' +
          '<span class="hint">直接调用搜索接口更容易被判定为机器行为；开启后新会话会先访问首页并短暂停顿，再发起搜索请求。</span></div>' +
        '<div class="field full"><div class="notice bad" id="crawler-form-error" style="display:none"></div></div>' +
      '</div>';
  }

  Radar.pages.settings = async function (ctx) {
    var results = await Promise.all([
      Radar.api.settings(),
      Radar.api.crawlerStatus(),
      Radar.api.systemInfo()
    ]);
    if (!ctx.alive()) return;
    var settings = results[0], status = results[1], sys = results[2];
    Radar.state.settings = settings;
    Radar.state.status = status;
    Radar.state.system = sys;
    var c = settings.crawler || {};
    var defaults = settings.defaults || {};
    var uaPresets = settings.user_agent_presets || [];
    var autoUa = settings.auto_user_agent || {};
    var appInfo = settings.app || {};
    var ai = settings.ai || {};
    var AI_PROVIDER_PRESETS = {
      openai: { label: 'OpenAI', base_url: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
      deepseek: { label: 'DeepSeek', base_url: 'https://api.deepseek.com/v1', model: 'deepseek-chat' },
      qwen: { label: '通义千问（DashScope 兼容模式）', base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', model: 'qwen-plus' },
      kimi: { label: 'Kimi（月之暗面）', base_url: 'https://api.moonshot.cn/v1', model: 'moonshot-v1-8k' },
      zhipu: { label: '智谱 GLM', base_url: 'https://open.bigmodel.cn/api/paas/v4', model: 'glm-4-flash' },
      ollama: { label: 'Ollama（本地模型）', base_url: 'http://127.0.0.1:11434/v1', model: 'qwen2.5:7b' },
      custom: { label: '自定义 OpenAI 兼容接口', base_url: '', model: '' }
    };
    var aiProviderId = ai.provider && AI_PROVIDER_PRESETS[ai.provider] ? ai.provider : 'custom';
    var aiProviderOptions = Object.keys(AI_PROVIDER_PRESETS).map(function (id) {
      return '<option value="' + id + '"' + (aiProviderId === id ? ' selected' : '') + '>' + esc(AI_PROVIDER_PRESETS[id].label) + '</option>';
    }).join('');
    function aiKeyHint(info) {
      if (info.api_key_source === 'settings') return 'API Key 来源：设置页保存（长度 ' + fmtInt(info.api_key_length || 0) + ' 字符）。留空保存表示保持不变。';
      if (info.api_key_source === 'env') return 'API Key 来源：环境变量 XY_AI_API_KEY；在此填写后会优先使用设置页保存的值。';
      return '尚未配置 API Key；使用云端服务时通常必须填写，本地 Ollama 可留空。';
    }

    var urlsHtml = (sys.urls || []).map(function (u) {
      var tag = '局域网';
      if (u.indexOf('127.0.0.1') >= 0 || u.indexOf('localhost') >= 0) tag = '本机';
      else if (sys_port_public(u, sys)) tag = '公网';
      return '<div class="url-item"><span class="url-tag">' + tag + '</span><code>' + esc(u) + '</code>' +
        '<button type="button" class="icon-btn" data-action="copy-text" data-text="' + esc(u) + '" title="复制地址" aria-label="复制地址">' + icon('copy') + '</button></div>';
    }).join('');

    function sys_port_public(u, info) {
      return !!(info.public_url && u === info.public_url);
    }

    var sourceOptions = (settings.sources || []).map(function (s) {
      return '<div class="kv"><span class="k">' + esc(s.label) + '</span><span class="v" style="font-weight:500;font-size:12px;color:var(--muted)">' + (s.requires_network ? '需要网络与 Cookie' : '离线生成') + '</span></div>';
    }).join('');

    ctx.root.innerHTML =
      '<div class="settings-grid">' +

        // ---------------------------------------------------- access card
        '<section class="card">' +
          '<div class="card-head"><div><div class="card-title">' + icon('wifi') + '多端访问地址</div><div class="card-sub">电脑、平板、手机浏览器访问同一个服务，界面自动适配</div></div><span class="badge good">运行中</span></div>' +
          '<div class="url-list">' + urlsHtml + '</div>' +
          '<div class="notice mt-12">' + icon('phone') + '<div>手机、平板连接同一 Wi-Fi 后，用浏览器打开上面的「局域网」地址即可查看和控制；在手机浏览器菜单选择「添加到主屏幕」，可获得接近 App 的全屏体验。</div></div>' +
          '<div class="notice orange mt-8">' + icon('shield') + '<div><strong>公网访问提示：</strong>本服务不内置登录鉴权，请只在可信的家庭/内网环境开放。如需外网访问，请自行通过反向代理（Caddy / Nginx）加 HTTPS 与访问控制。</div></div>' +
        '</section>' +

        // ---------------------------------------------------- status card
        '<section class="card">' +
          '<div class="card-head"><div><div class="card-title">' + icon('shield') + '巡检调度状态</div><div class="card-sub">实时状态，用于控制和排查后台巡检</div></div>' +
            '<button type="button" class="btn ghost sm" data-action="tick" title="立即执行一次调度检查">' + icon('bolt', 'xs') + '<span>触发调度检查</span></button></div>' +
          '<div id="status-card-body">' + statusCardHtml(status) + '</div>' +
          '<div class="notice mt-12">' + icon('info') + '<div>「触发调度检查」只会在有到期监控项、且不处于暂停 / 冷却 / 夜间休眠时真正执行巡检；它是手动调试调度的入口，不会绕过冷却与预算。冷却期间可点「解除冷却」清除本地冷却计时并关闭旧会话，但不会绕过平台校验，平台侧风控仍生效时会再次触发校验并重新冷却。</div></div>' +
        '</section>' +

        // ------------------------------------------------ xianyu cookie card
        '<section class="card">' +
          '<div class="card-head"><div><div class="card-title">' + icon('wifi') + '闲鱼数据源与 Cookie</div><div class="card-sub">真实巡检需要你自己的闲鱼登录 Cookie</div></div>' +
            '<button type="button" class="btn ghost sm" data-action="test-source">' + icon('activity', 'xs') + '<span>探测首页连通性</span></button></div>' +
          '<div class="notice orange mb-12">' + icon('shield') + '<div><strong>合规边界：</strong>只访问闲鱼公开搜索页与公开接口，使用你在浏览器登录后持有的 Cookie。遇到登录跳转、滑块/验证码、RGV587 等任何风控校验时立即停止本次巡检、进入冷却并关闭会话——<strong>不会尝试破解、绕过或重放验证</strong>。请保持低频巡检（建议 30 分钟以上），禁止用于批量抓取或商业转售。</div></div>' +
          '<div class="mb-12" id="cookie-status">' + cookieStatusText(c) + '</div>' +
          '<div class="field mb-12"><label for="cookie-input">粘贴闲鱼 Cookie（整行）或 DevTools 复制的 cURL 命令</label>' +
            '<textarea class="textarea" id="cookie-input" spellcheck="false" autocomplete="off" placeholder="推荐直接点下方「从当前浏览器一键导入」；也可以粘贴 Cookie 整行（t=xxxxx; _m_h5_tk=xxxxx_xxxxx; ...）或右键 mtop 搜索请求「复制 → 以 cURL 格式复制」的整段命令"></textarea>' +
            '<span class="hint">' + COOKIE_HOWTO + '</span></div>' +
          '<div class="row wrap mb-12">' +
            '<button type="button" class="btn primary sm" id="import-cookie-btn" data-action="import-browser-cookie">' + icon('bolt', 'xs') + '<span>从当前浏览器一键导入</span></button>' +
            '<button type="button" class="btn ghost sm" data-action="save-cookie">' + icon('check', 'xs') + '<span>保存 Cookie</span></button>' +
            '<button type="button" class="btn ghost sm" data-action="test-source-cookie">' + icon('wifi', 'xs') + '<span>用上面粘贴的 Cookie 探测</span></button>' +
            '<button type="button" class="btn danger sm" data-action="clear-cookie">' + icon('trash', 'xs') + '<span>清除已保存 Cookie</span></button>' +
          '</div>' +
          '<div id="ext-hint" class="card-sub"></div>' +
          '<div id="probe-result" class="mt-12"></div>' +
        '</section>' +

        // --------------------------------------------------- AI model settings
        '<section class="card span-2">' +
          '<div class="card-head"><div><div class="card-title">' + icon('ai') + 'AI 模型（规则助手）</div>' +
            '<div class="card-sub">在闲鱼监控详情页点击「AI 规则助手」，让模型审查在售挂牌并建议追加排除关键词、必含关键词或价格规则</div></div>' +
            '<span class="badge ' + (ai.ready ? 'good' : (ai.enabled ? 'warn' : 'muted')) + '">' + (ai.ready ? '已启用' : (ai.enabled ? '配置待完善' : '未启用')) + '</span></div>' +
          '<div class="notice orange mb-12">' + icon('shield') + '<div><strong>隐私与调用说明：</strong>只有在你手动点击「AI 规则助手 / AI 审查」时才会调用下方配置的接口，并发送当前监控项名称、关键词、现有筛选规则及在售挂牌标题与价格；巡检过程不会自动调用 AI。使用第三方模型即表示相关文本会发送到该服务，请确认其隐私政策并妥善保管 API Key。API Key 仅保存在本机 SQLite，不会回显。</div></div>' +
          '<div class="form-grid">' +
            '<div class="field full"><label class="switch"><input type="checkbox" id="set-ai-enabled"' + (ai.enabled ? ' checked' : '') + '><span class="switch-track"></span><span>启用 AI 规则助手</span></label>' +
              '<span class="hint">启用并配置模型后，闲鱼数据源的监控详情页会显示「AI 规则助手 / AI 审查」按钮；可随时关闭。</span></div>' +
            '<div class="field"><label for="set-ai-provider">服务商预设</label><select class="select" id="set-ai-provider">' + aiProviderOptions + '</select>' +
              '<span class="hint">选择预设会自动填入兼容接口地址与推荐模型，仍可手动修改。</span></div>' +
            '<div class="field"><label for="set-ai-model">模型名称</label><input class="input" id="set-ai-model" maxlength="120" placeholder="例如：gpt-4o-mini / deepseek-chat / qwen-plus" value="' + esc(ai.model || '') + '"></div>' +
            '<div class="field full"><label for="set-ai-base">OpenAI 兼容接口 Base URL</label><input class="input" id="set-ai-base" maxlength="500" placeholder="例如：https://api.openai.com/v1" value="' + esc(ai.base_url || '') + '">' +
              '<span class="hint">支持 OpenAI、DeepSeek、通义千问兼容模式、Kimi、智谱 GLM、Ollama 等提供 /chat/completions 的服务；系统会自动拼接 /chat/completions。</span></div>' +
            '<div class="field full"><label for="set-ai-key">API Key</label><input class="input sm" id="set-ai-key" type="password" autocomplete="new-password" placeholder="' + (ai.api_key_set ? '已配置，留空表示保持不变' : '例如 sk-...（本地 Ollama 可留空）') + '">' +
              '<span class="hint">' + aiKeyHint(ai) + '</span></div>' +
            '<div class="field"><label for="set-ai-timeout">请求超时</label><div class="input-suffix"><input class="input" id="set-ai-timeout" type="number" min="5" max="180" step="1" value="' + esc(ai.timeout_seconds || 60) + '"><span>秒</span></div><span class="hint">5 ~ 180 秒。</span></div>' +
            '<div class="field"><label for="set-ai-max">每次审查最多发送</label><div class="input-suffix"><input class="input" id="set-ai-max" type="number" min="10" max="200" step="10" value="' + esc(ai.max_listings || 80) + '"><span>条</span></div><span class="hint">10 ~ 200 条；超出时取最近新增的在售挂牌。</span></div>' +
            '<div class="field full"><div class="notice bad" id="ai-settings-error" style="display:none"></div><div id="ai-test-result"></div></div>' +
          '</div>' +
          '<div class="form-actions">' +
            '<button type="button" class="btn primary" id="save-ai-btn">' + icon('check') + '<span>保存 AI 设置</span></button>' +
            '<button type="button" class="btn ghost" id="test-ai-btn">' + icon('bolt') + '<span>测试连接</span></button>' +
            (ai.api_key_set ? '<button type="button" class="btn danger" id="clear-ai-key-btn">' + icon('trash') + '<span>清除 API Key</span></button>' : '') +
            '<span class="card-sub">' + (ai.api_key_source === 'env' ? '当前 API Key 来自环境变量 XY_AI_API_KEY。' : '可先点「测试连接」验证接口与模型，再保存。') + '</span>' +
          '</div>' +
        '</section>' +

        // --------------------------------------------------- crawler params
        '<section class="card span-2">' +
          '<div class="card-head"><div><div class="card-title">' + icon('clock') + '拟人化巡检参数</div><div class="card-sub">通过随机间隔、翻页停顿、长休息、会话轮换与每日预算降低被平台识别为机器的概率</div></div></div>' +
          '<div id="crawler-form">' + crawlerFormHtml(c, defaults, uaPresets) + '</div>' +
          '<div class="form-actions">' +
            '<button type="button" class="btn primary" id="save-crawler-btn">' + icon('check') + '<span>保存巡检参数</span></button>' +
            '<button type="button" class="btn ghost" id="restore-crawler-btn">' + icon('refresh') + '<span>恢复为推荐值</span></button>' +
            '<span class="card-sub">修改后立即生效；正在运行的任务会继续使用开始时读取的参数。</span>' +
          '</div>' +
        '</section>' +

        // --------------------------------------------------- system & data
        '<section class="card">' +
          '<div class="card-head"><div><div class="card-title">' + icon('database') + '系统与数据</div><div class="card-sub">当前运行环境与数据位置</div></div></div>' +
          '<div class="kv-list">' +
            '<div class="kv"><span class="k">应用版本</span><span class="v">' + esc(appInfo.name || '闲鱼行情雷达') + ' v' + esc(appInfo.version || sys.version) + '</span></div>' +
            '<div class="kv"><span class="k">运行方式</span><span class="v">' + (sys.frozen ? 'Windows 分发版（PyInstaller 打包）' : '源码 / Docker 运行') + '</span></div>' +
            '<div class="kv"><span class="k">监听地址</span><span class="v"><code>' + esc(sys.host) + ':' + esc(sys.port) + '</code></span></div>' +
            '<div class="kv"><span class="k">操作系统</span><span class="v">' + esc(sys.platform) + '</span></div>' +
            '<div class="kv"><span class="k">Python</span><span class="v">' + esc(sys.python) + '</span></div>' +
            '<div class="kv"><span class="k">时区</span><span class="v">' + esc(sys.timezone || '—') + '</span></div>' +
            '<div class="kv"><span class="k">数据目录</span><span class="v"><code>' + esc(sys.data_dir) + '</code></span></div>' +
            '<div class="kv"><span class="k">数据文件</span><span class="v"><code>SQLite · xianyu_radar.db</code></span></div>' +
            '<div class="kv"><span class="k">前端资源</span><span class="v">' + (sys.static_ready ? '已加载（离线可用，无外部 CDN）' : '缺失') + '</span></div>' +
          '</div>' +
          '<div class="kv-list mt-16" style="padding-top:12px;border-top:1px dashed var(--border)">' + sourceOptions + '</div>' +
          '<div class="form-actions">' +
            '<button type="button" class="btn danger" data-action="reset-demo">' + icon('refresh') + '<span>重置为演示数据</span></button>' +
            '<span class="card-sub">清空全部监控项、行情、成交与日志，并重新生成默认演示数据（不可恢复）。</span>' +
          '</div>' +
        '</section>' +

      '</div>';

    ctx.setHeader('设置', '多端访问、拟人化节奏、闲鱼数据源与系统信息');

    var statusBody = ctx.root.querySelector('#status-card-body');
    ctx.onStatus(function (st) {
      Radar.state.status = st;
      if (statusBody) statusBody.innerHTML = statusCardHtml(st);
    });

    function bindUserAgentPicker(root) {
      var select = root.querySelector('#set-user-agent-preset');
      var input = root.querySelector('#set-user-agent');
      var preview = root.querySelector('#set-user-agent-preview');
      if (!select || !input) return;
      function renderPreview() {
        if (!preview) return;
        var val = input.value.trim();
        var label = '自定义 UA';
        var source = '自定义';
        if (!val) {
          val = autoUa.value || '';
          label = autoUa.label || '自动';
          source = '自动 · 按 Cookie 固定';
        } else {
          uaPresets.some(function (preset) {
            if (preset.value === val) { label = preset.label; return true; }
            return false;
          });
        }
        preview.innerHTML = '当前将使用：<strong>' + esc(label) + '</strong>（' + source + '）' +
          '<div style="word-break:break-all;font-size:12px"><code>' + esc(val || '—') + '</code></div>';
      }
      select.addEventListener('change', function () {
        if (select.value === '__custom') {
          input.focus();
          renderPreview();
          return;
        }
        input.value = select.value;
        renderPreview();
      });
      input.addEventListener('input', function () {
        var val = input.value.trim();
        if (!val) {
          select.value = '';
        } else {
          var matched = uaPresets.some(function (preset) { return preset.value === val; });
          select.value = matched ? val : '__custom';
        }
        renderPreview();
      });
      renderPreview();
    }

    bindUserAgentPicker(ctx.root);

    function showProbeResult(res) {
      var box = ctx.root.querySelector('#probe-result');
      if (!box) return;
      var cls = res.ok ? 'good' : (res.stage === 'cooldown' ? 'warn' : 'warn');
      box.innerHTML = '<div class="notice ' + cls + '">' + icon(res.ok ? 'check' : 'alert') +
        '<div><strong>' + (res.ok ? '探测成功' : '探测未通过') + '</strong>' + (res.elapsed_ms ? '（' + res.elapsed_ms + ' ms）' : '') + '：' + esc(res.message || '') + '</div></div>';
    }

    var actions = {
      'clear-cooldown': async function (el) {
        if (el.disabled) return;
        el.disabled = true;
        try {
          var st = await Radar.api.clearCooldown();
          Radar.state.status = st;
          Radar.updateChrome(st);
          if (statusBody) statusBody.innerHTML = statusCardHtml(st);
          Radar.toast('已解除风控冷却，可立即重新巡检；若平台风控仍生效会再次触发校验并重新进入冷却', 'success', 5000);
        } catch (err) {
          Radar.toast(err.message || '解除冷却失败', 'error', 5000);
        } finally {
          el.disabled = false;
        }
      },
      'tick': async function (el) {
        if (el.disabled) return;
        var orig = el.innerHTML;
        el.disabled = true;
        el.innerHTML = '<span class="spinner"></span><span>检查中…</span>';
        try {
          var res = await Radar.api.tick();
          if (res.crawler) { Radar.state.status = res.crawler; Radar.updateChrome(res.crawler); statusBody.innerHTML = statusCardHtml(res.crawler); }
          if (res.run) {
            var r = res.run;
            if (r.status === 'success') Radar.toast('调度巡检完成：「' + r.monitor_name + '」在售 ' + r.items_found + ' 条，调价 ' + r.price_changes + ' 条', 'success', 4200);
            else Radar.toast('调度巡检：' + r.message, r.status === 'blocked' || r.status === 'failed' ? 'error' : 'warn', 6000);
          } else {
            Radar.toast('当前没有可执行的到期任务（可能未到期、已暂停、夜间休眠或冷却中）', 'info', 4200);
          }
        } catch (err) {
          Radar.toast(err.message || '触发调度失败', 'error', 5000);
        } finally {
          el.disabled = false;
          el.innerHTML = orig;
        }
      },
      'test-source': async function (el) {
        if (el.disabled) return;
        var orig = el.innerHTML;
        el.disabled = true;
        el.innerHTML = '<span class="spinner"></span><span>探测中…</span>';
        try {
          var body = { source: 'xianyu' };
          var uaEl = ctx.root.querySelector('#set-user-agent');
          if (uaEl) body.user_agent = uaEl.value.trim();
          var res = await Radar.api.testSource(body);
          showProbeResult(res);
        } catch (err) {
          showProbeResult({ ok: false, stage: 'error', message: err.message || '探测失败' });
        } finally {
          el.disabled = false;
          el.innerHTML = orig;
        }
      },
      'test-source-cookie': async function (el) {
        if (el.disabled) return;
        var ta = ctx.root.querySelector('#cookie-input');
        var val = ta ? ta.value.trim() : '';
        var orig = el.innerHTML;
        el.disabled = true;
        el.innerHTML = '<span class="spinner"></span><span>探测中…</span>';
        try {
          var body = { source: 'xianyu' };
          if (val) body.cookie = val;
          var uaEl = ctx.root.querySelector('#set-user-agent');
          if (uaEl) body.user_agent = uaEl.value.trim();
          var res = await Radar.api.testSource(body);
          showProbeResult(res);
        } catch (err) {
          showProbeResult({ ok: false, stage: 'error', message: err.message || '探测失败' });
        } finally {
          el.disabled = false;
          el.innerHTML = orig;
        }
      },
      'import-browser-cookie': async function (el) {
        if (el.disabled) return;
        var isLocal = /^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/i.test(location.origin);
        if (!isLocal) {
          Radar.toast('一键导入需要在运行本服务的电脑上，用 http://127.0.0.1:端口 打开本页后操作', 'warn', 5200);
          return;
        }
        var pong = await pingExtension(500);
        if (!pong) { openExtensionInstallModal(); return; }
        var orig = el.innerHTML;
        el.disabled = true;
        el.innerHTML = '<span class="spinner"></span><span>正在读取浏览器 Cookie…</span>';
        try {
          var res = await askExtensionImport(20000);
          if (res && res.ok) {
            Radar.toast('已从当前浏览器导入 ' + res.count + ' 项闲鱼 Cookie（' + res.length + ' 字符），闲鱼会话已重置', 'success', 4600);
            await Radar.refreshRoute({ scroll: false });
            return;
          }
          Radar.toast((res && res.message) || '导入失败', (res && res.timeout) ? 'warn' : 'error', 6200);
        } catch (err) {
          Radar.toast(err.message || '导入失败', 'error', 5000);
        }
        el.disabled = false;
        el.innerHTML = orig;
      },
      'save-cookie': async function (el) {
        var ta = ctx.root.querySelector('#cookie-input');
        var val = ta ? ta.value.trim() : '';
        if (!val) { Radar.toast('请先粘贴闲鱼 Cookie 或 cURL 命令', 'warn'); if (ta) ta.focus(); return; }
        var orig = el.innerHTML;
        el.disabled = true;
        el.innerHTML = '<span class="spinner"></span><span>保存中…</span>';
        try {
          var res = await Radar.api.saveCrawlerSettings({ xianyu_cookie: val });
          var len = (res && res.crawler && res.crawler.cookie_length) || 0;
          Radar.toast('Cookie 已保存（' + fmtInt(len) + ' 字符，已自动规范化），闲鱼会话已重置（冷却状态保持不变）', 'success', 3600);
          await Radar.refreshRoute({ scroll: false });
        } catch (err) {
          Radar.toast(err.message || '保存 Cookie 失败', 'error', 5500);
          el.disabled = false;
          el.innerHTML = orig;
        }
      },
      'clear-cookie': async function () {
        var ok = await Radar.confirm({
          title: '清除已保存的 Cookie',
          message: '清除后，闲鱼数据源的监控项在下一次巡检时会因缺少 Cookie 而被跳过（演示数据源不受影响）。确定清除吗？',
          confirmText: '清除 Cookie',
          danger: true
        });
        if (!ok) return;
        try {
          await Radar.api.saveCrawlerSettings({ clear_cookie: true });
          Radar.toast('已清除闲鱼 Cookie 并重置会话', 'success', 2600);
          await Radar.refreshRoute({ scroll: false });
        } catch (err) {
          Radar.toast(err.message || '清除失败', 'error');
        }
      },
      'reset-demo': async function () {
        var ok = await Radar.confirm({
          title: '重置为演示数据',
          html: '此操作会<strong>清空全部监控项、挂牌、价格历史、成交记录、巡检记录与日志</strong>，并重新生成 4 个默认演示监控项和 30 天模拟行情。<br><br>该操作无法撤销，确定继续吗？',
          confirmText: '清空并重置',
          danger: true
        });
        if (!ok) return;
        try {
          await Radar.api.resetDemo();
          Radar.toast('已重置为演示数据', 'success', 2800);
          if (location.hash === '#/dashboard' || location.hash === '' || location.hash === '#/') {
            await Radar.refreshRoute({ scroll: false });
          } else {
            location.hash = '#/dashboard';
          }
        } catch (err) {
          Radar.toast(err.message || '重置失败', 'error', 5000);
        }
      }
    };

    Radar.currentActions = actions;

    var extHint = ctx.root.querySelector('#ext-hint');
    if (extHint) {
      if (/^https?:\/\/(127\.0\.0\.1|localhost)(:\d+)?$/i.test(location.origin)) {
        pingExtension(400).then(function (pong) {
          if (!ctx.alive() || !extHint) return;
          if (pong) {
            extHint.innerHTML = '<span class="badge good">' + icon('check', 'xs') + '已检测到导入扩展 v' + esc(pong.version || '1.0') + '</span> 点击「从当前浏览器一键导入」即可自动读取当前 Edge / Chrome 中已登录的闲鱼 Cookie。';
          } else {
            extHint.innerHTML = '尚未检测到浏览器导入扩展：点击「从当前浏览器一键导入」会显示一次性安装步骤（随程序附带，只读 goofish.com Cookie 并只发送到本机）；也可以直接手动粘贴 Cookie 或 cURL 命令。';
          }
        });
      } else {
        extHint.innerHTML = '当前不是通过本机地址访问：浏览器一键导入请在运行本服务的电脑上打开 <code>http://127.0.0.1:' + esc(location.port || '8000') + '</code> 操作；当前页面仍可手动粘贴 Cookie / cURL。';
      }
    }

    // ---------------------------------------------------- AI form ops
    var aiProviderEl = ctx.root.querySelector('#set-ai-provider');
    if (aiProviderEl) {
      aiProviderEl.addEventListener('change', function () {
        var preset = AI_PROVIDER_PRESETS[aiProviderEl.value];
        if (preset && preset.base_url) {
          ctx.root.querySelector('#set-ai-base').value = preset.base_url;
          ctx.root.querySelector('#set-ai-model').value = preset.model;
          showAiFormError('');
        }
      });
    }
    function showAiFormError(msg) {
      var box = ctx.root.querySelector('#ai-settings-error');
      if (!box) return;
      if (!msg) { box.style.display = 'none'; box.innerHTML = ''; return; }
      box.style.display = '';
      box.innerHTML = icon('alert') + '<div>' + esc(msg) + '</div>';
    }
    function showAiTestResult(html) {
      var box = ctx.root.querySelector('#ai-test-result');
      if (box) box.innerHTML = html || '';
    }
    function readAiForm() {
      var root = ctx.root;
      function val(id) { var el = root.querySelector('#' + id); return el ? String(el.value || '').trim() : ''; }
      var timeout = Number(val('set-ai-timeout'));
      var maxListings = Number(val('set-ai-max'));
      var baseUrl = val('set-ai-base').replace(/\/+$/, '');
      if (!isFinite(timeout) || timeout < 5 || timeout > 180) throw new Error('AI 请求超时需在 5 ~ 180 秒之间');
      if (!isFinite(maxListings) || maxListings < 10 || maxListings > 200) throw new Error('每次审查最多发送挂牌数需在 10 ~ 200 条之间');
      if (baseUrl && !/^https?:\/\//i.test(baseUrl)) throw new Error('AI 接口地址需以 http:// 或 https:// 开头');
      var payload = {
        enabled: !!(root.querySelector('#set-ai-enabled') && root.querySelector('#set-ai-enabled').checked),
        provider: val('set-ai-provider') || 'custom',
        base_url: baseUrl,
        model: val('set-ai-model'),
        timeout_seconds: Math.round(timeout),
        max_listings: Math.round(maxListings)
      };
      var keyInput = root.querySelector('#set-ai-key');
      var apiKey = keyInput ? String(keyInput.value || '').trim() : '';
      return { payload: payload, apiKey: apiKey };
    }

    var saveAiBtn = ctx.root.querySelector('#save-ai-btn');
    if (saveAiBtn) saveAiBtn.addEventListener('click', async function () {
      if (saveAiBtn.disabled) return;
      showAiFormError('');
      showAiTestResult('');
      var form;
      try {
        form = readAiForm();
      } catch (err) {
        showAiFormError(err.message || String(err));
        return;
      }
      if (form.payload.enabled && (!form.payload.base_url || !form.payload.model)) {
        showAiFormError('启用 AI 规则助手前请填写接口地址与模型名称');
        return;
      }
      var payload = Object.assign({}, form.payload);
      if (form.apiKey) payload.api_key = form.apiKey;
      var orig = saveAiBtn.innerHTML;
      saveAiBtn.disabled = true;
      saveAiBtn.innerHTML = '<span class="spinner"></span><span>保存中…</span>';
      try {
        await Radar.api.saveAISettings(payload);
        Radar.toast('AI 模型设置已保存', 'success', 2400);
        await Radar.refreshRoute({ scroll: false });
      } catch (err) {
        showAiFormError(err.message || '保存失败');
        saveAiBtn.disabled = false;
        saveAiBtn.innerHTML = orig;
      }
    });

    var testAiBtn = ctx.root.querySelector('#test-ai-btn');
    if (testAiBtn) testAiBtn.addEventListener('click', async function () {
      if (testAiBtn.disabled) return;
      showAiFormError('');
      showAiTestResult('');
      var form;
      try {
        form = readAiForm();
      } catch (err) {
        showAiFormError(err.message || String(err));
        return;
      }
      if (!form.payload.base_url || !form.payload.model) {
        showAiFormError('请先填写 AI 接口地址与模型名称再测试连接');
        return;
      }
      var body = { provider: form.payload.provider, base_url: form.payload.base_url, model: form.payload.model };
      if (form.apiKey) body.api_key = form.apiKey;
      var orig = testAiBtn.innerHTML;
      testAiBtn.disabled = true;
      testAiBtn.innerHTML = '<span class="spinner"></span><span>测试中…</span>';
      try {
        var res = await Radar.api.testAISettings(body);
        if (!ctx.alive()) return;
        showAiTestResult('<div class="notice good">' + icon('check') + '<div><strong>' + esc(res.message || '连接成功') +
          '</strong>（' + fmtInt(res.elapsed_ms || 0) + ' ms）· 模型 <code>' + esc(res.model || '') + '</code>' +
          (res.reply ? ' · 响应：<code>' + esc(res.reply) + '</code>' : '') + '</div></div>');
      } catch (err) {
        if (!ctx.alive()) return;
        showAiTestResult('<div class="notice bad">' + icon('alert') + '<div><strong>连接失败：</strong>' + esc(err.message || '请检查接口地址、模型与 API Key') + '</div></div>');
      } finally {
        testAiBtn.disabled = false;
        testAiBtn.innerHTML = orig;
      }
    });

    var clearAiKeyBtn = ctx.root.querySelector('#clear-ai-key-btn');
    if (clearAiKeyBtn) clearAiKeyBtn.addEventListener('click', async function () {
      var ok = await Radar.confirm({
        title: '清除 AI API Key',
        message: '确定清除已保存的 AI API Key 吗？清除后需要重新填写才能调用云端模型。',
        confirmText: '清除',
        danger: true
      });
      if (!ok) return;
      try {
        await Radar.api.saveAISettings({ clear_api_key: true });
        Radar.toast('已清除 AI API Key', 'success', 2200);
        await Radar.refreshRoute({ scroll: false });
      } catch (err) {
        showAiFormError(err.message || '清除失败');
      }
    });

    // ---------------------------------------------------- crawler form ops
    function readCrawlerForm() {
      var root = ctx.root;
      function num(field) {
        var el = root.querySelector('[data-cs-field="' + field + '"]');
        return el ? Number(el.value) : NaN;
      }
      function chk(id) { var el = root.querySelector('#' + id); return !!(el && el.checked); }
      var payload = {
        default_source: root.querySelector('#set-default-source').value,
        scheduler_enabled: chk('set-scheduler'),
        paused: chk('set-paused'),
        warmup_enabled: chk('set-warmup'),
        min_delay_seconds: num('min_delay_seconds'),
        max_delay_seconds: num('max_delay_seconds'),
        page_delay_min_seconds: num('page_delay_min_seconds'),
        page_delay_max_seconds: num('page_delay_max_seconds'),
        long_break_every: num('long_break_every'),
        long_break_minutes: num('long_break_minutes'),
        session_rotate_after: num('session_rotate_after'),
        block_cooldown_minutes: num('block_cooldown_minutes'),
        jitter_pct: num('jitter_pct'),
        daily_request_limit: num('daily_request_limit'),
        max_pages_cap: num('max_pages_cap'),
        detail_verify_max_age_hours: num('detail_verify_max_age_hours'),
        active_start: root.querySelector('#set-start').value,
        active_end: root.querySelector('#set-end').value,
        user_agent: (root.querySelector('#set-user-agent') && root.querySelector('#set-user-agent').value || '').trim()
      };
      var errors = [];
      if (payload.user_agent.length > 500) errors.push('User-Agent 不能超过 500 个字符');
      if (/[\r\n]/.test(payload.user_agent)) errors.push('User-Agent 不能包含换行');
      var ranges = {
        min_delay_seconds: [0.5, 120], max_delay_seconds: [0.5, 300],
        page_delay_min_seconds: [0.5, 300], page_delay_max_seconds: [0.5, 600],
        long_break_every: [0, 200], long_break_minutes: [0, 240],
        session_rotate_after: [0, 1000], block_cooldown_minutes: [5, 1440],
        jitter_pct: [0, 50], daily_request_limit: [0, 5000], max_pages_cap: [1, 5],
        detail_verify_max_age_hours: [0, 720]
      };
      Object.keys(ranges).forEach(function (key) {
        var v = payload[key];
        if (!isFinite(v) || v < ranges[key][0] || v > ranges[key][1]) {
          errors.push(key + ' 需在 ' + ranges[key][0] + ' ~ ' + ranges[key][1] + ' 之间');
        }
      });
      if (isFinite(payload.min_delay_seconds) && isFinite(payload.max_delay_seconds) && payload.min_delay_seconds > payload.max_delay_seconds) {
        errors.push('最小请求间隔不能大于最大请求间隔');
      }
      if (isFinite(payload.page_delay_min_seconds) && isFinite(payload.page_delay_max_seconds) && payload.page_delay_min_seconds > payload.page_delay_max_seconds) {
        errors.push('最小翻页间隔不能大于最大翻页间隔');
      }
      if (!/^\d{2}:\d{2}$/.test(payload.active_start || '')) errors.push('活跃时段开始时间格式不正确');
      if (!/^\d{2}:\d{2}$/.test(payload.active_end || '')) errors.push('活跃时段结束时间格式不正确');
      return { payload: payload, errors: errors };
    }

    function showFormError(msg) {
      var box = ctx.root.querySelector('#crawler-form-error');
      if (!box) return;
      if (!msg) { box.style.display = 'none'; box.innerHTML = ''; return; }
      box.style.display = '';
      box.innerHTML = icon('alert') + '<div>' + esc(msg) + '</div>';
    }

    var saveBtn = ctx.root.querySelector('#save-crawler-btn');
    saveBtn.addEventListener('click', async function () {
      if (saveBtn.disabled) return;
      var result = readCrawlerForm();
      if (result.errors.length) { showFormError(result.errors.join('；')); return; }
      showFormError('');
      var orig = saveBtn.innerHTML;
      saveBtn.disabled = true;
      saveBtn.innerHTML = '<span class="spinner"></span><span>保存中…</span>';
      try {
        var res = await Radar.api.saveCrawlerSettings(result.payload);
        if (res.status) { Radar.state.status = res.status; Radar.updateChrome(res.status); statusBody.innerHTML = statusCardHtml(res.status); }
        Radar.toast('拟人化巡检参数已保存并立即生效', 'success', 2800);
        await Radar.refreshRoute({ scroll: false });
      } catch (err) {
        showFormError(err.message || '保存失败');
        Radar.toast(err.message || '保存失败', 'error', 5000);
        saveBtn.disabled = false;
        saveBtn.innerHTML = orig;
      }
    });

    var restoreBtn = ctx.root.querySelector('#restore-crawler-btn');
    restoreBtn.addEventListener('click', function () {
      var form = ctx.root.querySelector('#crawler-form');
      if (!form) return;
      form.innerHTML = crawlerFormHtml(Object.assign({}, defaults, { default_source: c.default_source }), defaults, uaPresets);
      bindUserAgentPicker(form);
      showFormError('');
      Radar.toast('已恢复为推荐值，点击「保存巡检参数」后生效', 'info', 3000);
    });
  };
})();
