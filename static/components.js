/* 闲鱼行情雷达 · 通用组件与监控项编辑 */
(function () {
  'use strict';

  var Radar = window.Radar;
  var esc = Radar.esc, icon = Radar.icon, fmtMoney = Radar.fmtMoney, fmtInt = Radar.fmtInt,
      fmtTime = Radar.fmtTime, fmtFull = Radar.fmtFull, timeAgo = Radar.timeAgo,
      deltaChip = Radar.deltaChip, sourceBadge = Radar.sourceBadge, runStatusHtml = Radar.runStatusHtml;
  var components = {};
  Radar.components = components;

  // ----------------------------------------------------------- monitor card
  components.monitorCard = function (m) {
    var s = m.stats || {};
    var lowest = m.lowest_listing;
    var lastRun = m.last_run || null;
    var spark = m.sparkline && m.sparkline.length ? RadarCharts.sparklineSvg(m.sparkline, '#ff6a00') : '';
    var badges = sourceBadge(m.source);
    if (!m.enabled) badges += ' <span class="badge muted">已停用</span>';
    if (lastRun && lastRun.status === 'failed') {
      badges += ' <span class="badge bad" title="' + esc(lastRun.message || '') + '">' + icon('alert', 'xs') + '上次巡检失败</span>';
    } else if (lastRun && lastRun.status === 'blocked') {
      badges += ' <span class="badge bad" title="' + esc(lastRun.message || '') + '">' + icon('shield', 'xs') + '触发风控</span>';
    } else if (lastRun && lastRun.status === 'skipped') {
      badges += ' <span class="badge warn" title="' + esc(lastRun.message || '') + '">上次巡检已跳过</span>';
    }
    if (m.target_price !== null && m.target_price !== undefined && m.below_target > 0) {
      badges += ' <span class="badge good">' + icon('bolt', 'xs') + m.below_target + ' 条达目标价</span>';
    }
    var failNotice = '';
    if (lastRun && lastRun.status === 'failed') failNotice = '上次巡检失败：' + (lastRun.message || '未知原因');
    else if (lastRun && lastRun.status === 'blocked') failNotice = '上次巡检触发风控：' + (lastRun.message || '');
    else if (lastRun && lastRun.status === 'skipped') failNotice = '上次巡检已跳过：' + (lastRun.message || '');
    var lowestHtml = lowest
      ? '<div class="mc-lowest">' + icon('bolt') +
          '<span class="mc-lowest-text" title="' + esc(lowest.title) + '">最低：' + esc(lowest.title) + '</span>' +
          '<span class="mc-lowest-price">' + fmtMoney(lowest.price) + '</span></div>'
      : (failNotice
          ? '<div class="mc-lowest" style="background:var(--bad-soft);color:#991b1b" title="' + esc(failNotice) + '">' + icon('alert') +
              '<span class="mc-lowest-text">' + esc(failNotice) + '</span></div>'
          : '<div class="mc-lowest" style="background:var(--surface-3);color:var(--muted)">' + icon('info') +
              '<span class="mc-lowest-text">暂无在售数据，点击「立即巡检」开始采集</span></div>');
    return '' +
      '<article class="monitor-card' + (m.enabled ? '' : ' disabled') + '" data-monitor-id="' + m.id + '">' +
        '<div class="mc-head">' +
          '<div class="mc-head-main">' +
            '<div class="mc-title"><a href="#/monitors/' + m.id + '">' + esc(m.name) + '</a>' + badges + '</div>' +
            '<div class="mc-keyword" title="' + esc(m.keyword) + '">' + icon('search', 'xs') + ' ' + esc(m.keyword) + '</div>' +
          '</div>' +
          '<button type="button" class="icon-btn star' + (m.is_favorite ? ' active' : '') + '" data-action="fav-monitor" data-id="' + m.id + '" title="' + (m.is_favorite ? '取消收藏品类' : '收藏品类') + '" aria-label="收藏品类">' + icon('star') + '</button>' +
        '</div>' +
        '<div class="mc-body">' +
          '<div class="mc-metrics">' +
            '<div class="mc-metric"><div class="mc-metric-label">在售均价</div><div class="mc-metric-value">' + fmtMoney(s.avg_price) + '</div><div class="mc-metric-sub">' + deltaChip(s.delta_amount, s.delta_pct) + '</div></div>' +
            '<div class="mc-metric"><div class="mc-metric-label">最低价</div><div class="mc-metric-value accent">' + fmtMoney(s.min_price) + '</div><div class="mc-metric-sub">' + (lowest ? '在售最低' : '—') + '</div></div>' +
            '<div class="mc-metric"><div class="mc-metric-label">成交均价</div><div class="mc-metric-value">' + fmtMoney(s.sold_avg_price) + '</div><div class="mc-metric-sub">' + (m.sold_24h ? m.sold_24h + ' 笔 / 24h' : '近 24h 无成交') + '</div></div>' +
          '</div>' +
          (spark ? '<div class="mc-spark">' + spark + '</div>' : '') +
          lowestHtml +
          '<div class="mc-meta">' +
            '<span>' + icon('clock', 'xs') + ' ' + (m.last_crawled_at ? '上次 ' + timeAgo(m.last_crawled_at) : '尚未巡检') + '</span>' +
            '<span>在售 ' + fmtInt(s.active_count || 0) + '</span>' +
            '<span>24h 新增 ' + fmtInt(m.new_24h || 0) + '</span>' +
            '<span>间隔 ' + m.interval_minutes + ' 分钟</span>' +
          '</div>' +
        '</div>' +
        '<div class="mc-foot">' +
          '<button type="button" class="btn primary sm" data-action="run-monitor" data-id="' + m.id + '">' + icon('play', 'xs') + '<span>立即巡检</span></button>' +
          '<a class="btn ghost sm" href="#/monitors/' + m.id + '">' + icon('trend-up', 'xs') + '<span>详情</span></a>' +
          '<span class="spacer"></span>' +
          '<button type="button" class="icon-btn" data-action="monitor-edit" data-id="' + m.id + '" title="编辑监控项" aria-label="编辑">' + icon('edit') + '</button>' +
          '<button type="button" class="icon-btn" data-action="delete-monitor" data-id="' + m.id + '" title="删除监控项" aria-label="删除">' + icon('trash') + '</button>' +
        '</div>' +
      '</article>';
  };

  // ----------------------------------------------------------- listing row
  components.listingRow = function (item, opts) {
    opts = opts || {};
    var isActive = item.status === 'active';
    var isExcluded = item.status === 'excluded';
    var isDelisted = item.status === 'delisted';
    var isUnverified = item.status === 'unverified';
    var isDemo = item.monitor_source === 'demo';
    var price = isActive ? item.price : (item.ended_price !== null && item.ended_price !== undefined ? item.ended_price : item.price);
    var hitTarget = isActive && item.monitor_target_price !== null && item.monitor_target_price !== undefined && price <= Number(item.monitor_target_price);
    var meta = [];
    if (isActive) {
      if (isDemo) meta.push('<span class="badge demo" title="内置模拟数据，不是闲鱼真实挂牌">模拟挂牌</span>');
      meta.push(item.condition ? '<span>' + esc(item.condition) + '</span>' : '');
      meta.push(item.location ? '<span>' + esc(item.location) + '</span>' : '');
      meta.push('<span>' + (item.seller_name ? esc(item.seller_name) : '卖家未知') + '</span>');
      if (item.want_count) meta.push('<span>' + fmtInt(item.want_count) + ' 人想要</span>');
      if (item.published_at) meta.push('<span title="闲鱼发布时间 ' + fmtFull(item.published_at) + '">发布于 ' + timeAgo(item.published_at) + '</span>');
      meta.push('<span title="首次发现 ' + fmtFull(item.first_seen_at) + '">上架 ' + timeAgo(item.first_seen_at) + '</span>');
    } else if (isExcluded) {
      meta.push('<span class="badge muted" title="已手动排除，不计入在售，后续巡检也不会加回">已手动排除</span>');
      meta.push('<span>' + (item.seller_name ? esc(item.seller_name) : '卖家未知') + '</span>');
      if (item.location) meta.push('<span>' + esc(item.location) + '</span>');
      meta.push('<span title="首次发现 ' + fmtFull(item.first_seen_at) + '">上架 ' + timeAgo(item.first_seen_at) + '</span>');
    } else {
      var endBadge;
      if (isDemo) endBadge = '<span class="badge purple">模拟成交</span>';
      else if (isDelisted) endBadge = '<span class="badge warn" title="闲鱼商品详情确认已下架，不计入成交">已下架</span>';
      else if (isUnverified) endBadge = '<span class="badge warn" title="旧版仅凭搜索消失记录，尚未核实成交或下架">待核实</span>';
      else endBadge = '<span class="badge good" title="闲鱼商品详情确认已卖掉">已成交</span>';
      meta.push(endBadge);
      meta.push('<span>' + (item.seller_name ? esc(item.seller_name) : '卖家未知') + '</span>');
      if (item.location) meta.push('<span>' + esc(item.location) + '</span>');
      meta.push('<span title="' + fmtFull(item.ended_at) + '">' + timeAgo(item.ended_at) + '结束</span>');
    }
    var metaHtml = meta.filter(Boolean).join('<span class="sep">·</span>');
    var sub = '';
    if (isActive) {
      if (item.price_changed_at) sub = '<div class="lr-sub">调价于 ' + timeAgo(item.price_changed_at) + '</div>';
    } else if (!isExcluded) {
      if (isDemo) sub = '<div class="lr-sub">成交价（模拟）</div>';
      else if (isDelisted) sub = '<div class="lr-sub">下架前挂牌价</div>';
      else if (isUnverified) sub = '<div class="lr-sub">原挂牌价（待核实）</div>';
      else sub = '<div class="lr-sub">成交价' + (item.estimated ? '（估算）' : '') + '</div>';
    }
    var staleLink = Radar.isStaleItemLink(item.last_seen_at) || (!isActive && Radar.isStaleItemLink(item.ended_at));
    var canLink = !isDemo && !!item.item_url && !staleLink;
    var titleHtml = canLink
      ? '<a class="lr-title" href="' + esc(item.item_url) + '" target="_blank" rel="noopener noreferrer">' + esc(item.title) + '</a>'
      : '<div class="lr-title"' + (staleLink ? ' title="该链接已超过 1 天，打开闲鱼旧商品页容易触发风控，已隐藏链接"' : '') + '>' + esc(item.title) + '</div>';
    return '' +
      '<div class="listing-row' + (opts.selected ? ' selected' : '') + '" data-listing-id="' + item.id + '">' +
        (opts.selectable
          ? '<label class="lr-select-wrap" title="勾选后参与 AI 规则审查"><input type="checkbox" class="lr-select" data-id="' + item.id + '"' + (opts.selected ? ' checked' : '') + ' aria-label="参与 AI 规则审查"></label>'
          : '') +
        '<div class="lr-main">' +
          titleHtml +
          '<div class="lr-meta">' + metaHtml + '</div>' +
        '</div>' +
        '<div class="lr-side">' +
          '<div class="lr-price' + (hitTarget ? ' accent' : '') + '" title="' + (hitTarget ? '已达到目标价' : '') + '">' + fmtMoney(price) + '</div>' +
          sub +
          '<div class="lr-actions">' +
            (isExcluded
              ? '<button type="button" class="icon-btn" data-action="restore-listing" data-id="' + item.id + '" title="恢复到在售" aria-label="恢复到在售">' + icon('undo') + '</button>'
              : (isActive
                ? '<button type="button" class="icon-btn" data-action="exclude-listing" data-id="' + item.id + '" title="手动排除：从在售中移除，后续巡检不再加回" aria-label="排除该挂牌">' + icon('ban') + '</button>'
                : '')) +
            (isActive && !isDemo && item.seller_name
              ? '<button type="button" class="icon-btn" data-action="block-seller" data-id="' + item.id + '" title="屏蔽卖家「' + esc(item.seller_name) + '」：加入本监控项的屏蔽名单，并清理该卖家的在售挂牌" aria-label="屏蔽卖家">' + icon('user-x') + '</button>'
              : '') +
            (isExcluded
              ? ''
              : '<button type="button" class="icon-btn star' + (item.is_favorite ? ' active' : '') + '" data-action="fav-listing" data-id="' + item.id + '" title="' + (item.is_favorite ? '取消收藏商品' : '收藏商品') + '" aria-label="收藏商品">' + icon('star') + '</button>') +
            (canLink ? '<a class="icon-btn" href="' + esc(item.item_url) + '" target="_blank" rel="noopener noreferrer" title="在闲鱼打开真实商品" aria-label="在闲鱼打开">' + icon('external') + '</a>' : '') +
          '</div>' +
        '</div>' +
      '</div>';
  };

  // -------------------------------------------------------------- tx row
  components.txRow = function (tx, opts) {
    opts = opts || {};
    var isDemo = tx.monitor_source === 'demo';
    var kind = tx.kind || 'sold';
    var estimated = isDemo || tx.estimated;
    var staleLink = Radar.isStaleItemLink(tx.occurred_at);
    var canLink = !isDemo && !!tx.item_url && !staleLink;
    var titleHtml = canLink
      ? '<a class="tx-title" href="' + esc(tx.item_url) + '" target="_blank" rel="noopener noreferrer" style="color:inherit">' + esc(tx.title) + '</a>'
      : '<div class="tx-title"' + (staleLink ? ' title="该链接已超过 1 天，打开闲鱼旧商品页容易触发风控，已隐藏链接"' : '') + '>' + esc(tx.title) + '</div>';
    var badgeCls = 'good', badgeText = '成交', rowIcon = 'check';
    if (isDemo) {
      badgeCls = 'purple'; badgeText = '模拟成交'; rowIcon = 'box';
    } else if (kind === 'delisted') {
      badgeCls = 'warn'; badgeText = '已下架'; rowIcon = 'ban';
    } else if (kind === 'unverified') {
      badgeCls = 'warn'; badgeText = '待核实'; rowIcon = 'alert';
    } else if (estimated) {
      badgeCls = 'purple'; badgeText = '估算成交'; rowIcon = 'box';
    }
    var meta = [];
    meta.push('<span class="badge ' + badgeCls + '">' + badgeText + '</span>');
    if (!opts.hideMonitor && tx.monitor_id) {
      meta.push('<a href="#/monitors/' + tx.monitor_id + '" style="color:var(--muted)">' + esc(tx.monitor_name || ('监控 #' + tx.monitor_id)) + '</a>');
    }
    if (tx.location) meta.push('<span>' + esc(tx.location) + '</span>');
    if (tx.seller_name) meta.push('<span>' + esc(tx.seller_name) + '</span>');
    meta.push('<span title="' + fmtFull(tx.occurred_at) + '">' + fmtTime(tx.occurred_at) + '</span>');
    return '' +
      '<div class="tx-row">' +
        '<div class="tx-icon' + (estimated ? ' estimated' : '') + '">' + icon(rowIcon) + '</div>' +
        '<div class="tx-main">' +
          titleHtml +
          '<div class="tx-meta">' + meta.filter(Boolean).join('<span class="sep">·</span>') + '</div>' +
        '</div>' +
        '<div class="tx-price">' + fmtMoney(tx.price) + '</div>' +
      '</div>';
  };

  // -------------------------------------------------------- shared actions
  Radar.runMonitorInBackground = function (id, opts) {
    opts = opts || {};
    Radar.toast(opts.firstRun ? '正在后台执行首次巡检…' : '正在后台巡检…', 'info', 2600);
    Radar.api.runMonitor(id).then(function (res) {
      var run = res.run || {};
      if (res.crawler) {
        Radar.state.status = res.crawler;
        Radar.updateChrome(res.crawler);
      }
      if (run.status === 'success') {
        var parts = ['「' + (run.monitor_name || '监控项') + '」' + (opts.firstRun ? '首次巡检完成' : '巡检完成'), '在售 ' + run.items_found + ' 条'];
        if (run.price_changes) parts.push('调价 ' + run.price_changes + ' 条');
        var applied = run.details && run.details.applied;
        if (applied) {
          if (applied.sold_items) parts.push('成交 ' + applied.sold_items + ' 条');
          if (applied.delisted_items) parts.push('下架 ' + applied.delisted_items + ' 条');
        } else if (run.ended_items) {
          parts.push('结束 ' + run.ended_items + ' 条');
        }
        Radar.toast(parts.join('，'), 'success', 3600);
      } else if (run.status === 'blocked') {
        Radar.toast((run.message || '巡检触发风控') + '（已进入冷却，不会重试或绕过验证）', 'warn', 7000);
      } else if (run.status === 'skipped' || run.status === 'partial') {
        Radar.toast(run.message || '巡检未完成', 'warn', 5500);
      } else {
        Radar.toast(run.message || '巡检失败', 'error', 6000);
      }
      if (location.hash === '#/monitors/' + id) Radar.refreshRoute({ scroll: false });
    }).catch(function (err) {
      Radar.toast(err.message || '巡检失败', 'error', 6000);
    });
  };

  Radar.monitorActions = function (ctx, opts) {
    opts = opts || {};
    function refresh() {
      if (opts.onMutate) return opts.onMutate();
      if (ctx.alive()) return Radar.refreshRoute({ scroll: false });
      return null;
    }
    return {
      'run-monitor': async function (el) {
        var id = Number(el.getAttribute('data-id'));
        if (el.disabled) return;
        var original = el.innerHTML;
        el.disabled = true;
        el.innerHTML = '<span class="spinner"></span><span>巡检中…</span>';
        var refreshAfter = true;
        try {
          var res = await Radar.api.runMonitor(id);
          var run = res.run;
          if (res.crawler) {
            Radar.state.status = res.crawler;
            Radar.updateChrome(res.crawler);
          }
          if (run.status === 'success') {
            var parts = ['「' + run.monitor_name + '」巡检完成', '在售 ' + run.items_found + ' 条'];
            if (run.price_changes) parts.push('调价 ' + run.price_changes + ' 条');
            var applied = run.details && run.details.applied;
            if (applied) {
              if (applied.sold_items) parts.push('成交 ' + applied.sold_items + ' 条');
              if (applied.delisted_items) parts.push('下架 ' + applied.delisted_items + ' 条');
            } else if (run.ended_items) {
              parts.push('结束 ' + run.ended_items + ' 条');
            }
            Radar.toast(parts.join('，'), 'success', 3600);
          } else if (run.status === 'blocked') {
            Radar.toast(run.message + '（已进入冷却，不会重试或绕过验证）', 'warn', 7000);
          } else if (run.status === 'skipped') {
            Radar.toast(run.message, 'warn', 5500);
          } else if (run.status === 'partial') {
            Radar.toast(run.message, 'warn', 5500);
          } else {
            Radar.toast(run.message || '巡检失败', 'error', 6000);
          }
        } catch (err) {
          Radar.toast(err.message || '巡检失败', 'error', 6000);
          refreshAfter = err.status !== 0;
        }
        if (refreshAfter && ctx.alive()) await refresh();
        else { el.disabled = false; el.innerHTML = original; }
      },
      'fav-monitor': async function (el) {
        var id = Number(el.getAttribute('data-id'));
        try {
          var res = await Radar.api.favoriteMonitor(id);
          var fav = !!res.is_favorite;
          Radar.toast(fav ? '已收藏该品类' : '已取消收藏该品类', 'success', 1800);
          if (opts.favoriteRefresh) {
            if (ctx.alive()) await refresh();
          } else {
            el.classList.toggle('active', fav);
            el.title = fav ? '取消收藏品类' : '收藏品类';
          }
        } catch (err) {
          Radar.toast(err.message || '收藏操作失败', 'error');
        }
      },
      'delete-monitor': async function (el) {
        var id = Number(el.getAttribute('data-id'));
        var name = el.getAttribute('data-name') || '';
        var ok = await Radar.confirm({
          title: '删除监控项',
          message: '确定删除监控项' + (name ? '「' + name + '」' : ' #' + id) + '吗？其名下的挂牌、价格历史、成交记录与行情曲线都会一并删除，且无法恢复。',
          confirmText: '删除',
          danger: true
        });
        if (!ok) return;
        try {
          await Radar.api.deleteMonitor(id);
          Radar.toast('已删除监控项', 'success', 2000);
          if (opts.onDeleted) opts.onDeleted();
          else if (ctx.alive()) await refresh();
        } catch (err) {
          Radar.toast(err.message || '删除失败', 'error');
        }
      }
    };
  };

  Radar.listingFavoriteAction = function (opts) {
    opts = opts || {};
    return async function (el) {
      var id = Number(el.getAttribute('data-id'));
      if (el.disabled) return;
      el.disabled = true;
      try {
        var res = await Radar.api.favoriteListing(id);
        var fav = !!res.is_favorite;
        el.classList.toggle('active', fav);
        el.title = fav ? '取消收藏商品' : '收藏商品';
        Radar.toast(fav ? '已收藏该商品，收藏价 ' + fmtMoney(res.favorite_price) : '已取消收藏该商品', 'success', 1900);
        if (opts.onChange) await opts.onChange(res, el);
      } catch (err) {
        Radar.toast(err.message || '收藏操作失败', 'error');
      } finally {
        el.disabled = false;
      }
    };
  };

  Radar.listingExcludeAction = function (opts) {
    opts = opts || {};
    return async function (el) {
      var id = Number(el.getAttribute('data-id'));
      var excluded = el.getAttribute('data-action') === 'exclude-listing';
      if (el.disabled) return;
      el.disabled = true;
      try {
        var res = await Radar.api.excludeListing(id, excluded);
        Radar.toast(
          excluded ? '已手动排除，不再计入在售（可在「已排除」中找到并恢复）' : '已恢复到在售',
          'success',
          excluded ? 2600 : 1800
        );
        if (opts.onChange) await opts.onChange(res, el);
      } catch (err) {
        Radar.toast(err.message || (excluded ? '排除失败' : '恢复失败'), 'error');
      } finally {
        el.disabled = false;
      }
    };
  };

  Radar.listingBlockSellerAction = function (opts) {
    opts = opts || {};
    return async function (el) {
      var id = Number(el.getAttribute('data-id'));
      if (el.disabled) return;
      el.disabled = true;
      try {
        var res = await Radar.api.blockSeller(id);
        var seller = (res && res.blocked_seller) || '';
        var pruned = res && res.filtered_pruned ? Number(res.filtered_pruned) : 0;
        Radar.toast(
          '已屏蔽卖家「' + seller + '」' + (pruned ? '，清理了 ' + pruned + ' 条在售挂牌' : ''),
          'success',
          3200
        );
        if (opts.onChange) await opts.onChange(res, el);
      } catch (err) {
        Radar.toast(err.message || '屏蔽卖家失败', 'error', 4200);
      } finally {
        el.disabled = false;
      }
    };
  };

  // ----------------------------------------------------------- split helper
  function splitKeywords(text) {
    var out = [];
    String(text || '').replace(/，/g, ',').replace(/、/g, ',').split(/[,\n]/).forEach(function (part) {
      var item = part.trim();
      if (item && out.indexOf(item) < 0) out.push(item);
    });
    return out;
  }

  // ------------------------------------------------------- keyword chip input
  var KEYWORD_SEP = /[,，、;；\n]+/;

  function cleanKeyword(text) {
    return String(text || '').replace(/[\r\n\t]+/g, ' ').trim().slice(0, 60);
  }

  function parseKeywords(text) {
    var out = [];
    String(text || '').split(KEYWORD_SEP).forEach(function (part) {
      var item = cleanKeyword(part);
      if (item && out.indexOf(item) < 0) out.push(item);
    });
    return out;
  }

  function chipListHtml(items) {
    return items.map(function (item) {
      return '<span class="chip" data-value="' + esc(item) + '">' + esc(item) +
        '<button type="button" class="chip-x" title="移除" aria-label="移除 ' + esc(item) + '">×</button></span>';
    }).join('');
  }

  function chipInputHtml(id, items, placeholder) {
    return '<div class="chip-input" id="' + esc(id) + '">' +
      chipListHtml(items || []) +
      '<input class="chip-entry" type="text" autocomplete="off" placeholder="' + esc(placeholder || '输入关键词后按回车或逗号添加') + '" aria-label="添加关键词">' +
    '</div>';
  }

  function bindChipInput(el) {
    if (!el || el._chipBound) return el;
    el._chipBound = true;
    var entry = el.querySelector('.chip-entry');
    el._chipValues = Array.prototype.slice.call(el.querySelectorAll('.chip')).map(function (chip) {
      return chip.getAttribute('data-value') || '';
    }).filter(Boolean);
    if (!entry) return el;

    function sync() {
      Array.prototype.slice.call(el.querySelectorAll('.chip')).forEach(function (chip) {
        chip.parentNode.removeChild(chip);
      });
      entry.value = '';
      entry.insertAdjacentHTML('beforebegin', chipListHtml(el._chipValues));
    }
    function add(text) {
      var added = false;
      parseKeywords(text).forEach(function (item) {
        if (el._chipValues.indexOf(item) < 0) {
          el._chipValues.push(item);
          added = true;
        }
      });
      if (added) sync();
      return added;
    }
    el._chipSync = sync;

    entry.addEventListener('keydown', function (event) {
      if (event.isComposing || event.keyCode === 229) return;
      if (event.key === 'Enter' || event.keyCode === 13) {
        event.preventDefault();
        if (!add(entry.value)) entry.value = '';
      } else if ((event.key === 'Backspace' || event.keyCode === 8) && !entry.value && el._chipValues.length) {
        el._chipValues.pop();
        sync();
        event.preventDefault();
      }
    });
    entry.addEventListener('input', function () {
      var raw = entry.value;
      if (!KEYWORD_SEP.test(raw)) return;
      var parts = raw.split(KEYWORD_SEP);
      var tail = parts.pop();
      add(parts.join(','));
      entry.value = tail;
    });
    entry.addEventListener('blur', function () {
      if (entry.value.trim()) add(entry.value);
    });
    el.addEventListener('click', function (event) {
      var target = event.target;
      var removeBtn = target && target.closest ? target.closest('.chip-x') : null;
      if (removeBtn) {
        var value = removeBtn.parentNode.getAttribute('data-value');
        var index = el._chipValues.indexOf(value);
        if (index >= 0) el._chipValues.splice(index, 1);
        sync();
        entry.focus();
        return;
      }
      if (target !== entry) entry.focus();
    });
    return el;
  }

  Radar.bindChipInputs = function (root) {
    if (!root) return;
    Array.prototype.slice.call(root.querySelectorAll('.chip-input')).forEach(bindChipInput);
  };
  Radar.chipValues = function (el) {
    if (!el) return [];
    bindChipInput(el);
    var out = el._chipValues.slice();
    var entry = el.querySelector('.chip-entry');
    if (entry && entry.value.trim()) {
      parseKeywords(entry.value).forEach(function (item) {
        if (out.indexOf(item) < 0) out.push(item);
      });
    }
    return out;
  };
  Radar.setChipValues = function (el, items) {
    if (!el) return;
    bindChipInput(el);
    var next = [];
    (items || []).forEach(function (raw) {
      parseKeywords(raw).forEach(function (item) {
        if (next.indexOf(item) < 0) next.push(item);
      });
    });
    el._chipValues = next;
    if (el._chipSync) el._chipSync();
  };

  // ----------------------------------------------------------- monitor form
  var MONITOR_TEMPLATES = [
    {
      label: 'DDR5 SO 5600 16G',
      data: {
        name: 'DDR5 SO 5600 16G', keyword: 'DDR5 5600 16G 笔记本内存', category: '笔记本内存', target_price: 349,
        interval_minutes: 30, max_pages: 2,
        exclude_keywords: '求购, 坏, 尸体, 散热, 马甲, 8G, 32G, DDR4, 台式', min_price: '', max_price: '',
        notes: '主力监控：DDR5 5600 16G 笔记本内存（SO-DIMM 单条），跟踪均价、最低价、买卖频率与成交价格。'
      }
    },
    {
      label: 'DDR5 台式机 16G',
      data: {
        name: 'DDR5 5600 16G 台式机', keyword: 'DDR5 5600 16G 台式机内存', category: '台式机内存', target_price: 369,
        interval_minutes: 45, max_pages: 2,
        exclude_keywords: '求购, 坏, 笔记本, SO, 8G, 32G, DDR4', min_price: '', max_price: '',
        notes: '台式机 DDR5 16G 单条行情对照。'
      }
    },
    {
      label: '致态 TiPlus7100 1TB',
      data: {
        name: '致态 TiPlus7100 1TB', keyword: '致态 TiPlus7100 1TB 固态硬盘', category: '固态硬盘', target_price: 429,
        interval_minutes: 60, max_pages: 2,
        exclude_keywords: '求购, 坏, 2TB, 500G, 512G', min_price: '', max_price: '',
        notes: 'PCIe 4.0 1TB 固态硬盘行情参考。'
      }
    },
    {
      label: '罗技 MX Master 3S',
      data: {
        name: '罗技 MX Master 3S', keyword: '罗技 MX Master 3S 鼠标', category: '外设', target_price: 349,
        interval_minutes: 60, max_pages: 2,
        exclude_keywords: '求购, 坏, 维修, 配件, 2S, Anywhere', min_price: '', max_price: '',
        notes: '办公旗舰鼠标二手行情。'
      }
    }
  ];

  // 闲鱼网页版搜索页原生排序 / 快捷筛选（与 app/sources/xianyu.py 保持一致）
  var XIANYU_SORT_OPTIONS = [
    ['', '综合（默认）'],
    ['modify', '最近活跃'],
    ['credit', '信用排序'],
    ['reduce', '新降价'],
    ['publish_3', '新发布 · 3天内'],
    ['publish_7', '新发布 · 7天内'],
    ['publish_14', '新发布 · 14天内'],
    ['price_asc', '价格从低到高'],
    ['price_desc', '价格从高到低']
  ];

  var XIANYU_QUICK_FILTERS = [
    ['filterPersonal', '个人闲置'],
    ['filterAppraise', '验货宝'],
    ['gameAccountInsurance', '验号担保'],
    ['filterFreePostage', '包邮'],
    ['filterHighLevelYxpSeller', '超赞鱼小铺'],
    ['filterNew', '全新'],
    ['inspectedPhone', '严选'],
    ['filterOneKeyResell', '转卖']
  ];

  function monitorFormHtml(monitor, defaults) {
    var m = monitor || {};
    var filters = m.filters || {};
    var source = m.source || (defaults && defaults.source) || 'demo';
    var xianyuSort = filters.xianyu_sort || '';
    var quickSelected = Array.isArray(filters.xianyu_quick_filters) ? filters.xianyu_quick_filters : [];
    var hasPriceFilter = (filters.min_price !== null && filters.min_price !== undefined && filters.min_price !== '') ||
      (filters.max_price !== null && filters.max_price !== undefined && filters.max_price !== '');
    var publishAgeVal = filters.max_publish_age_days !== null && filters.max_publish_age_days !== undefined && Number(filters.max_publish_age_days) > 0 ? filters.max_publish_age_days : '';
    var advancedActive = !!((filters.exclude_keywords && filters.exclude_keywords.length) || (filters.exclude_sellers && filters.exclude_sellers.length) || hasPriceFilter || publishAgeVal !== '' || xianyuSort || quickSelected.length);
    var targetVal = m.target_price !== null && m.target_price !== undefined ? m.target_price : '';
    var interp = m.interval_minutes || (defaults && defaults.interval_minutes) || 30;
    var pages = m.max_pages || (defaults && defaults.max_pages) || 2;
    var enabled = monitor ? !!m.enabled : true;
    var fav = monitor ? !!m.is_favorite : true;
    var templates = monitor ? '' :
      '<div class="template-chips" id="mf-templates"><span class="muted" style="font-size:12px;align-self:center;margin-right:2px">快速填充：</span>' +
      MONITOR_TEMPLATES.map(function (t, i) { return '<button type="button" data-tpl="' + i + '">' + esc(t.label) + '</button>'; }).join('') +
      '</div>';
    return templates +
      '<div class="form-grid">' +
        '<div class="field"><label for="mf-name">监控名称</label><input class="input" id="mf-name" maxlength="80" placeholder="例如：DDR5 SO 5600 16G" value="' + esc(m.name || '') + '"></div>' +
        '<div class="field"><label for="mf-category">分类（可选）</label><input class="input" id="mf-category" maxlength="40" placeholder="例如：笔记本内存" value="' + esc(m.category || '') + '"></div>' +
        '<div class="field full"><label for="mf-keyword">监控关键词</label><input class="input" id="mf-keyword" maxlength="120" placeholder="与闲鱼搜索框输入一致，例如：DDR5 5600 16G 笔记本内存" value="' + esc(m.keyword || '') + '"><span class="hint">系统用这个关键词搜索在售商品，并据此计算品类均价、最低价、成交频率与价格曲线。</span></div>' +
        '<div class="field"><label for="mf-target">目标价（可选）</label><div class="input-suffix"><input class="input" id="mf-target" type="number" min="0" step="0.01" placeholder="好价提醒阈值" value="' + esc(targetVal) + '"><span>元</span></div><span class="hint">在售价格 ≤ 目标价时，会出现在总览的「目标价提醒」里。</span></div>' +
        '<div class="field"><label for="mf-source">数据源</label><select class="select" id="mf-source">' +
          '<option value="demo"' + (source === 'demo' ? ' selected' : '') + '>演示数据（离线模拟，不访问闲鱼）</option>' +
          '<option value="xianyu"' + (source === 'xianyu' ? ' selected' : '') + '>闲鱼公开页（需登录 Cookie，遇校验即停）</option>' +
        '</select><span class="hint" id="mf-source-hint"></span></div>' +
        '<div class="field"><label for="mf-interval">巡检间隔</label><div class="input-suffix"><input class="input" id="mf-interval" type="number" min="5" max="1440" step="1" value="' + esc(interp) + '"><span>分钟</span></div><span class="hint">每次巡检实际间隔会叠加 ±抖动，并避开夜间休眠时段。</span></div>' +
        '<div class="field"><label for="mf-pages">最多翻页</label><div class="input-suffix"><input class="input" id="mf-pages" type="number" min="1" max="3" step="1" value="' + esc(pages) + '"><span>页</span></div><span class="hint">仅闲鱼数据源生效；每页 30 条，翻页之间会随机停顿。</span></div>' +
        '<div class="field full" style="flex-direction:row;gap:22px;flex-wrap:wrap;margin-top:2px">' +
          '<label class="switch"><input type="checkbox" id="mf-enabled"' + (enabled ? ' checked' : '') + '><span class="switch-track"></span><span>启用该监控（参与自动调度）</span></label>' +
          '<label class="switch"><input type="checkbox" id="mf-fav"' + (fav ? ' checked' : '') + '><span class="switch-track"></span><span>收藏该品类（固定显示在收藏夹首页）</span></label>' +
        '</div>' +
        '<details class="details"' + (advancedActive ? ' open' : '') + '>' +
          '<summary>高级筛选规则（闲鱼网页版原生筛选 + 本地关键词 / 价格过滤）</summary>' +
          '<div class="form-grid">' +
            '<div class="field"><label for="mf-min">最低价</label><input class="input sm" id="mf-min" type="number" min="0" step="0.01" placeholder="不限" value="' + esc(filters.min_price !== null && filters.min_price !== undefined ? filters.min_price : '') + '"></div>' +
            '<div class="field"><label for="mf-max">最高价</label><input class="input sm" id="mf-max" type="number" min="0" step="0.01" placeholder="不限" value="' + esc(filters.max_price !== null && filters.max_price !== undefined ? filters.max_price : '') + '"></div>' +
            '<div class="field full"><span class="hint">价格区间会同时作为闲鱼网页版原生的「价格」筛选（priceRange）发送给搜索接口，并在本地再做一次严格校验；如果筛选后没有任何结果，巡检会失败并提示原因。不确定真实行情时请留空。</span></div>' +
            '<div class="field full"><label for="mf-publish-age">最大发布天数</label><div class="input-suffix" style="max-width:220px"><input class="input" id="mf-publish-age" type="number" min="0" max="3650" step="1" placeholder="不限" value="' + esc(publishAgeVal) + '"><span>天</span></div><span class="hint">只保留近 N 天内发布的挂牌（按闲鱼搜索结果返回的发布时间判断），发布更早的旧链接在巡检写入前直接丢弃；留空或 0 表示不限制。</span></div>' +
            '<div class="field full"><label for="mf-sort">闲鱼原生排序</label><select class="select" id="mf-sort">' +
              XIANYU_SORT_OPTIONS.map(function (o) {
                return '<option value="' + o[0] + '"' + (xianyuSort === o[0] ? ' selected' : '') + '>' + esc(o[1]) + '</option>';
              }).join('') +
            '</select><span class="hint">对应闲鱼网页版搜索页顶部排序菜单（综合 / 最近活跃 / 信用排序 / 新降价 / 新发布 3·7·14 天内 / 价格升序降序）。注意：排序会改变取样范围，例如「价格从低到高」只看得到最便宜的若干页，均价会偏低；做均价曲线建议保持「综合」。</span></div>' +
            '<div class="field full"><label>闲鱼原生筛选（网页版复选框）</label><div class="check-chips" id="mf-quick">' +
              XIANYU_QUICK_FILTERS.map(function (f) {
                return '<label class="check-chip"><input type="checkbox" name="mf-quick" value="' + f[0] + '"' + (quickSelected.indexOf(f[0]) >= 0 ? ' checked' : '') + '><span>' + esc(f[1]) + '</span></label>';
              }).join('') +
            '</div><span class="hint">直接随搜索请求发给闲鱼（quickFilter），对应网页版的 个人闲置 / 验货宝 / 验号担保 / 包邮 / 超赞鱼小铺 / 全新 / 严选 / 转卖；可多选，条件过严可能搜不到商品。</span></div>' +
            '<div class="field full"><label>排除关键词（本地过滤）</label>' +
              chipInputHtml('mf-exclude', filters.exclude_keywords || [], '输入关键词后按回车或逗号添加，如：求购') +
              '<span class="hint">标题包含任意一个词就丢弃，例如排除「求购」「坏」「8G」。回车或逗号即生成胶囊，点 × 可移除。' + (source === 'xianyu' ? ' 保存后可在监控详情页用「AI 规则助手」审查挂牌并追加规则。' : '') + '</span></div>' +
            '<div class="field full"><label>屏蔽卖家（本地过滤）</label>' +
              chipInputHtml('mf-sellers', filters.exclude_sellers || [], '输入卖家昵称后按回车或逗号添加') +
              '<span class="hint">卖家昵称命中名单就丢弃；在挂牌列表点「屏蔽卖家」按钮也会自动加到这里，并立即清理该卖家的在售挂牌。</span></div>' +
            '<div class="field full"><label>必须包含的关键词（可选，本地过滤）</label>' +
              chipInputHtml('mf-require', filters.required_keywords || [], '输入关键词后按回车或逗号添加，如：DDR5') +
              '<span class="hint">标题必须包含其中至少一个词，留空表示不限制。</span></div>' +
          '</div>' +
        '</details>' +
        '<div class="field full"><label for="mf-notes">备注（可选）</label><textarea class="textarea" id="mf-notes" maxlength="500" placeholder="记录监控目的、参考来源等">' + esc(m.notes || '') + '</textarea></div>' +
        (monitor ? '' : '<div class="field full"><label class="switch"><input type="checkbox" id="mf-run" checked><span class="switch-track"></span><span>保存后立即巡检一次</span></label><span class="hint">保存后立即在后台开始首次巡检，不阻塞保存弹窗；闲鱼数据源若未配置 Cookie，会生成一条「已跳过」记录而不访问平台。</span></div>') +
        '<div class="field full"><div class="notice bad" id="mf-error" style="display:none"></div></div>' +
      '</div>';
  }

  function collectMonitorForm(dialog) {
    function val(id) { var el = dialog.querySelector('#' + id); return el ? String(el.value || '').trim() : ''; }
    function numOrNull(id) { var v = val(id); return v === '' ? null : Number(v); }
    var name = val('mf-name');
    var keyword = val('mf-keyword');
    if (!name) throw new Error('请填写监控名称');
    if (!keyword) throw new Error('请填写监控关键词');
    var targetRaw = val('mf-target');
    if (targetRaw !== '' && (!isFinite(Number(targetRaw)) || Number(targetRaw) < 0)) throw new Error('目标价必须是不小于 0 的数字');
    var interval = Number(val('mf-interval'));
    if (!isFinite(interval) || interval < 5 || interval > 1440) throw new Error('巡检间隔需在 5 ~ 1440 分钟之间');
    var pages = Number(val('mf-pages'));
    if (!isFinite(pages) || pages < 1 || pages > 3) throw new Error('最多翻页需在 1 ~ 3 页之间');
    var minPrice = numOrNull('mf-min');
    var maxPrice = numOrNull('mf-max');
    if (minPrice !== null && minPrice < 0) throw new Error('筛选最低价不能为负数');
    if (maxPrice !== null && maxPrice < 0) throw new Error('筛选最高价不能为负数');
    if (minPrice !== null && maxPrice !== null && minPrice > maxPrice) throw new Error('筛选最低价不能高于最高价');
    var publishAge = numOrNull('mf-publish-age');
    if (publishAge !== null && (publishAge < 0 || publishAge > 3650)) throw new Error('最大发布天数需在 0 ~ 3650 天之间');
    return {
      name: name,
      keyword: keyword,
      category: val('mf-category'),
      target_price: targetRaw === '' ? null : Math.round(Number(targetRaw) * 100) / 100,
      source: val('mf-source') === 'xianyu' ? 'xianyu' : 'demo',
      interval_minutes: Math.round(interval),
      max_pages: Math.round(pages),
      enabled: dialog.querySelector('#mf-enabled').checked,
      is_favorite: dialog.querySelector('#mf-fav').checked,
      filters: {
        required_keywords: Radar.chipValues(dialog.querySelector('#mf-require')),
        exclude_keywords: Radar.chipValues(dialog.querySelector('#mf-exclude')),
        exclude_sellers: Radar.chipValues(dialog.querySelector('#mf-sellers')),
        min_price: minPrice,
        max_price: maxPrice,
        max_publish_age_days: publishAge !== null && publishAge > 0 ? publishAge : null,
        xianyu_sort: val('mf-sort'),
        xianyu_quick_filters: Array.prototype.slice.call(dialog.querySelectorAll('input[name="mf-quick"]:checked')).map(function (el) { return el.value; })
      },
      notes: val('mf-notes')
    };
  }

  // ----------------------------------------------------------- AI rule helper
  function mergeKeywords(existing, additions) {
    var out = Array.isArray(existing) ? existing.slice() : [];
    var seen = {};
    out.forEach(function (item) {
      var text = String(item || '').trim();
      if (text) seen[text.toLowerCase()] = true;
    });
    (additions || []).forEach(function (item) {
      var text = String(item || '').trim();
      if (!text) return;
      var key = text.toLowerCase();
      if (seen[key]) return;
      seen[key] = true;
      out.push(text);
    });
    return out;
  }

  function sameKeywordList(a, b) {
    var left = (a || []).map(function (x) { return String(x || '').trim().toLowerCase(); }).filter(Boolean);
    var right = (b || []).map(function (x) { return String(x || '').trim().toLowerCase(); }).filter(Boolean);
    if (left.length !== right.length) return false;
    for (var i = 0; i < left.length; i++) if (left[i] !== right[i]) return false;
    return true;
  }

  Radar.openAiRuleAssistant = async function (monitorId, opts) {
    opts = opts || {};
    var selectedIds = Array.isArray(opts.listingIds) ? opts.listingIds.slice() : [];
    var loadingText = selectedIds.length
      ? '正在调用 AI 模型审查已勾选的 ' + selectedIds.length + ' 条挂牌…'
      : '正在调用 AI 模型审查在售挂牌标题…';
    var dialog = Radar.openModal({
      title: 'AI 规则助手 · 审查挂牌并建议筛选规则',
      size: 'wide',
      body: '<div class="page-loading"><span class="spinner"></span><div>' + esc(loadingText) + '<br><span class="card-sub">通常需要 10~60 秒，请稍候</span></div></div>',
      footer: '<button type="button" class="btn ghost" data-modal-close>取消</button>'
    });
    function bodyEl() { return dialog.querySelector('.modal-body'); }
    function footEl() { return dialog.querySelector('.modal-foot'); }
    function showError(title, message, actionId, actionLabel, actionHandler) {
      var box = bodyEl();
      box.innerHTML = '<div class="notice bad">' + icon('alert') +
        '<div><strong>' + esc(title) + '</strong><div style="margin-top:4px">' + esc(message) + '</div></div></div>' +
        (actionId ? '<div class="form-actions"><button type="button" class="btn primary" id="' + actionId + '">' + icon('refresh') + '<span>' + esc(actionLabel) + '</span></button></div>' : '');
      if (actionId) {
        var btn = box.querySelector('#' + actionId);
        if (btn) btn.addEventListener('click', actionHandler);
      }
    }
    var res;
    try {
      res = await Radar.api.aiSuggest(monitorId, selectedIds);
    } catch (err) {
      if (!dialog.isConnected) return;
      if (err.code === 'ai_not_configured') {
        showError('尚未启用 AI 模型', err.message || '请先到「设置 → AI 模型」填写接口地址、模型并启用。', 'ai-go-settings', '前往设置 AI 模型', function () {
          Radar.closeModal();
          location.hash = '#/settings';
        });
      } else {
        showError('AI 审查失败', err.message || '请稍后重试', 'ai-retry', '重试', function () {
          Radar.openAiRuleAssistant(monitorId, opts);
        });
      }
      return;
    }
    if (!dialog.isConnected) return;

    var current = res.current_filters || {};
    var suggested = res.suggested_filters || {};
    var merged = res.merged_filters || {};
    var preview = res.preview || {};
    var flagged = res.flagged_listings || [];
    var notes = res.notes || [];
    var excludeText = suggested.exclude_keywords || [];
    var requireText = suggested.required_keywords || [];
    var minVal = merged.min_price !== null && merged.min_price !== undefined ? merged.min_price : '';
    var maxVal = merged.max_price !== null && merged.max_price !== undefined ? merged.max_price : '';

    function flaggedHtml() {
      if (!flagged.length) return '';
      return '<div class="card-sub" style="margin:14px 0 6px;font-weight:650;color:var(--text)">AI 标记的疑似无关挂牌（' + flagged.length + '）</div>' +
        '<div style="display:flex;flex-direction:column;gap:6px">' + flagged.slice(0, 8).map(function (item) {
          return '<div class="notice" style="padding:8px 10px;background:var(--surface-3);color:var(--text-2)">' + icon('tag', 'xs') +
            '<div><div style="font-weight:600;color:var(--text)">' + esc(item.title) + ' <span style="color:var(--accent)">' + fmtMoney(item.price) + '</span></div>' +
            '<div class="card-sub">' + esc(item.reason || '') + '</div></div></div>';
        }).join('') + '</div>';
    }

    function previewHtml() {
      var examples = preview.removed_examples || [];
      var count = Number(preview.would_remove || 0);
      if (!count && !examples.length) {
        return '<div class="notice mt-12">' + icon('info') + '<div>按 AI 建议的规则，当前在售挂牌中暂时没有会被移除的商品。</div></div>';
      }
      return '<div class="notice orange mt-12">' + icon('filter') + '<div><strong>按 AI 建议的规则，当前在售 ' + fmtInt(res.active_total || 0) + ' 条中将移除 ' + fmtInt(count) + ' 条：</strong>' +
        (examples.length ? '<div style="margin-top:6px;display:flex;flex-direction:column;gap:4px">' + examples.map(function (item) {
          return '<div>' + esc(item.title) + ' <span style="font-weight:650">' + fmtMoney(item.price) + '</span> <span class="card-sub">（' + esc(item.reason) + '）</span></div>';
        }).join('') + '</div>' : '') +
        '<div class="card-sub" style="margin-top:6px">预览基于 AI 的原始建议；手动修改下方输入框后，实际移除数量以应用结果为准。</div></div></div>';
    }

    bodyEl().innerHTML =
      '<div class="notice good">' + icon('ai') + '<div><strong>AI 审查完成</strong> · 模型 <code>' + esc(res.model || '—') + '</code> · 已审查 ' +
        fmtInt(res.analyzed_count || 0) + ' 条' + (res.selection_mode ? '所选' : '在售') + '挂牌' +
        (res.active_total ? '（当前在售共 ' + fmtInt(res.active_total) + ' 条）' : '') +
        (res.summary ? '<div style="margin-top:4px">' + esc(res.summary) + '</div>' : '') + '</div></div>' +
      '<div class="form-grid" style="margin-top:12px">' +
        '<div class="field full"><label>追加排除关键词</label>' +
          chipInputHtml('ai-exclude', excludeText, '输入关键词后按回车或逗号添加，如：求购') +
          '<span class="hint">在现有排除词后追加；标题包含任意一个词就丢弃。点 × 可移除不需要的建议。</span></div>' +
        '<div class="field full"><label>追加必含关键词（可选）</label>' +
          chipInputHtml('ai-require', requireText, '留空表示不限制') +
          '<span class="hint">标题必须包含其中至少一个词，否则丢弃；仅在需要收紧品类时使用。</span></div>' +
        '<div class="field"><label for="ai-min">最低价（元）</label><input class="input sm" id="ai-min" type="number" min="0" step="0.01" placeholder="不限" value="' + esc(minVal) + '"><span class="hint">留空或与当前一致表示不改动。</span></div>' +
        '<div class="field"><label for="ai-max">最高价（元）</label><input class="input sm" id="ai-max" type="number" min="0" step="0.01" placeholder="不限" value="' + esc(maxVal) + '"><span class="hint">留空或与当前一致表示不改动。</span></div>' +
        (notes.length ? '<div class="field full"><div class="notice">' + icon('info') + '<div>' + notes.map(function (n) { return '<div>· ' + esc(n) + '</div>'; }).join('') + '</div></div></div>' : '') +
        '<div class="field full"><div class="notice bad" id="ai-apply-error" style="display:none"></div></div>' +
      '</div>' +
      flaggedHtml() +
      previewHtml() +
      '<div class="card-sub" style="margin-top:12px">应用后会把上述规则追加到监控项并立即清理不符合新规则的在售挂牌；AI 仅在点击按钮时调用，不会在巡检时自动请求。</div>';

    footEl().innerHTML =
      '<button type="button" class="btn ghost" data-modal-close>取消</button>' +
      '<button type="button" class="btn primary" id="ai-apply-btn">' + icon('check') + '<span>追加规则并应用</span></button>';
    Radar.bindChipInputs(dialog);

    var applyBtn = dialog.querySelector('#ai-apply-btn');
    applyBtn.addEventListener('click', async function () {
      if (applyBtn.disabled) return;
      var errorBox = dialog.querySelector('#ai-apply-error');
      errorBox.style.display = 'none';
      function val(id) { var el = dialog.querySelector('#' + id); return el ? String(el.value || '').trim() : ''; }
      function priceOrNull(id) {
        var text = val(id);
        if (text === '') return null;
        var number = Number(text);
        if (!isFinite(number) || number < 0) throw new Error('价格需为不小于 0 的数字');
        return Math.round(number * 100) / 100;
      }
      var minPrice, maxPrice;
      try {
        minPrice = priceOrNull('ai-min');
        maxPrice = priceOrNull('ai-max');
      } catch (err) {
        errorBox.style.display = '';
        errorBox.innerHTML = icon('alert') + '<div>' + esc(err.message || String(err)) + '</div>';
        return;
      }
      var currentMin = current.min_price !== null && current.min_price !== undefined ? Number(current.min_price) : null;
      var currentMax = current.max_price !== null && current.max_price !== undefined ? Number(current.max_price) : null;
      var nextMin = minPrice === null ? currentMin : minPrice;
      var nextMax = maxPrice === null ? currentMax : maxPrice;
      if (nextMin !== null && nextMax !== null && nextMin > nextMax) {
        errorBox.style.display = '';
        errorBox.innerHTML = icon('alert') + '<div>最低价不能高于最高价</div>';
        return;
      }
      var filters = {
        required_keywords: mergeKeywords(current.required_keywords, Radar.chipValues(dialog.querySelector('#ai-require'))),
        exclude_keywords: mergeKeywords(current.exclude_keywords, Radar.chipValues(dialog.querySelector('#ai-exclude'))),
        exclude_sellers: Array.isArray(current.exclude_sellers) ? current.exclude_sellers : [],
        min_price: nextMin,
        max_price: nextMax,
        max_publish_age_days: current.max_publish_age_days !== null && current.max_publish_age_days !== undefined ? current.max_publish_age_days : null,
        xianyu_sort: current.xianyu_sort || '',
        xianyu_quick_filters: Array.isArray(current.xianyu_quick_filters) ? current.xianyu_quick_filters : []
      };
      var changed = !sameKeywordList(filters.required_keywords, current.required_keywords) ||
        !sameKeywordList(filters.exclude_keywords, current.exclude_keywords) ||
        nextMin !== currentMin || nextMax !== currentMax;
      if (!changed) {
        Radar.toast('没有新增或修改任何筛选规则', 'info', 2600);
        return;
      }
      var original = applyBtn.innerHTML;
      applyBtn.disabled = true;
      applyBtn.innerHTML = '<span class="spinner"></span><span>应用中…</span>';
      try {
        var result = await Radar.api.updateMonitor(monitorId, { filters: filters });
        Radar.closeModal();
        var pruned = result && result.filtered_pruned ? Number(result.filtered_pruned) : 0;
        Radar.toast('已追加筛选规则并保存' + (pruned ? '，清理了 ' + pruned + ' 条不符合新规则的挂牌' : ''), 'success', 3800);
        if (result && result.reset_listings_pending) {
          Radar.toast('规则已更新：下次巡检会清空原有挂牌（收藏与已排除的除外）', 'info', 4200);
        }
        if (opts.onApplied) await opts.onApplied(result);
        else await Radar.refreshRoute({ scroll: false });
      } catch (err) {
        applyBtn.disabled = false;
        applyBtn.innerHTML = original;
        errorBox.style.display = '';
        errorBox.innerHTML = icon('alert') + '<div>' + esc(err.message || '应用失败') + '</div>';
      }
    });
  };

  Radar.openMonitorEditor = async function (monitorId) {
    var monitor = null;
    var defaults = { source: 'demo', interval_minutes: 30, max_pages: 2 };
    try {
      var settings = await Radar.api.settings();
      if (settings && settings.crawler) {
        defaults.source = settings.crawler.default_source || 'demo';
        Radar.uiState.settings = settings;
      }
    } catch (_) { /* ignore */ }
    if (monitorId) {
      try {
        monitor = await Radar.api.monitor(monitorId);
      } catch (err) {
        Radar.toast(err.message || '加载监控项失败', 'error');
        return;
      }
    }
    var dialog = Radar.openModal({
      title: monitor ? '编辑监控项' : '新增监控项',
      size: 'wide',
      body: monitorFormHtml(monitor, defaults),
      footer: '<button type="button" class="btn ghost" data-modal-close>取消</button>' +
        '<button type="button" class="btn primary" id="mf-save">' + icon('check') + '<span>' + (monitor ? '保存修改' : '保存并开始监控') + '</span></button>',
      onMount: function (dlg) {
        Radar.bindChipInputs(dlg);
        var sourceEl = dlg.querySelector('#mf-source');
        var hintEl = dlg.querySelector('#mf-source-hint');
        function updateHint() {
          if (sourceEl.value === 'xianyu') {
            hintEl.textContent = '真实访问闲鱼公开搜索：需要先在「设置」配置登录 Cookie；系统按拟人节奏访问，遇登录/滑块/风控立即停止并冷却。';
          } else {
            hintEl.textContent = '离线模拟：基于内置行情模型生成挂牌、成交与 30 天历史曲线，不访问闲鱼。';
          }
        }
        sourceEl.addEventListener('change', updateHint);
        updateHint();
        dlg.querySelectorAll('[data-tpl]').forEach(function (btn) {
          btn.addEventListener('click', function () {
            var tpl = MONITOR_TEMPLATES[Number(btn.getAttribute('data-tpl'))].data;
            dlg.querySelector('#mf-name').value = tpl.name;
            dlg.querySelector('#mf-keyword').value = tpl.keyword;
            dlg.querySelector('#mf-category').value = tpl.category;
            dlg.querySelector('#mf-target').value = tpl.target_price;
            dlg.querySelector('#mf-interval').value = tpl.interval_minutes;
            dlg.querySelector('#mf-pages').value = tpl.max_pages;
            Radar.setChipValues(dlg.querySelector('#mf-exclude'), splitKeywords(tpl.exclude_keywords));
            dlg.querySelector('#mf-min').value = tpl.min_price;
            dlg.querySelector('#mf-max').value = tpl.max_price;
            var sortEl = dlg.querySelector('#mf-sort');
            if (sortEl) sortEl.value = '';
            dlg.querySelectorAll('input[name="mf-quick"]').forEach(function (el) { el.checked = false; });
            dlg.querySelector('#mf-notes').value = tpl.notes;
            var det = dlg.querySelector('details.details');
            if (det) det.open = true;
            Radar.toast('已填入示例配置，可按需修改', 'info', 1600);
          });
        });
        var errorBox = dlg.querySelector('#mf-error');
        function showError(msg) {
          errorBox.style.display = '';
          errorBox.innerHTML = icon('alert') + '<div>' + esc(msg) + '</div>';
          errorBox.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        }
        var saveBtn = dlg.querySelector('#mf-save');
        saveBtn.addEventListener('click', async function () {
          if (saveBtn.disabled) return;
          errorBox.style.display = 'none';
          var payload;
          try {
            payload = collectMonitorForm(dlg);
          } catch (err) {
            showError(err.message || String(err));
            return;
          }
          var original = saveBtn.innerHTML;
          saveBtn.disabled = true;
          saveBtn.innerHTML = '<span class="spinner"></span><span>保存中…</span>';
          try {
            var result;
            if (monitor) {
              result = await Radar.api.updateMonitor(monitor.id, payload);
            } else {
              var runWanted = dlg.querySelector('#mf-run') ? dlg.querySelector('#mf-run').checked : true;
              payload.run_now = false;  // 巡检放到后台执行，避免保存请求被长巡检阻塞
              result = await Radar.api.createMonitor(payload);
            }
            Radar.closeModal();
            if (monitor) {
              Radar.toast('已保存监控项修改', 'success', 2000);
              if (result && result.reset_listings_pending) {
                Radar.toast('筛选规则已更新：下次巡检会清空原有挂牌（收藏与已排除的除外）', 'info', 4200);
              }
              await Radar.refreshRoute({ scroll: false });
            } else {
              Radar.toast('已新增监控项', 'success', 2000);
              if (result.data_reset) Radar.toast('数据源已变更，旧行情数据已清空', 'info', 3000);
              var targetHash = '#/monitors/' + result.id;
              if (location.hash !== targetHash) location.hash = targetHash;
              else await Radar.refreshRoute({ scroll: false });
              if (runWanted) Radar.runMonitorInBackground(result.id, { firstRun: true });
            }
          } catch (err) {
            saveBtn.disabled = false;
            saveBtn.innerHTML = original;
            showError(err.message || '保存失败');
          }
        });
        var first = dlg.querySelector('#mf-name');
        if (first && !monitor) first.focus();
      }
    });
    return dialog;
  };
})();
