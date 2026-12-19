/* 闲鱼行情雷达 · 轻量 SVG 图表引擎（无外部依赖，离线可用） */
(function () {
  'use strict';

  var registry = new Map();
  var resizeBound = false;

  function esc(value) {
    if (value === null || value === undefined) return '';
    return String(value)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function clamp(v, lo, hi) {
    return Math.min(hi, Math.max(lo, v));
  }

  function defaultTick(v) {
    var abs = Math.abs(v);
    if (abs >= 100000) return (v / 10000).toFixed(abs % 10000 === 0 ? 0 : 1) + '万';
    if (abs >= 1000) return Math.round(v).toLocaleString('zh-CN');
    if (abs >= 10) return String(Math.round(v));
    if (abs >= 1) return String(Math.round(v * 10) / 10);
    return String(Math.round(v * 100) / 100);
  }

  function niceScale(minV, maxV, tickCount) {
    if (!isFinite(minV) || !isFinite(maxV)) return { min: 0, max: 10, step: 2 };
    if (minV === maxV) {
      var pad0 = Math.abs(minV) * 0.08 || 1;
      minV -= pad0;
      maxV += pad0;
    }
    var span = maxV - minV;
    var lo0 = minV - span * 0.06;
    var hi0 = maxV + span * 0.06;
    var rawStep = (hi0 - lo0) / Math.max(1, tickCount - 1);
    var mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
    var norm = rawStep / mag;
    var mult = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10;
    var step = mult * mag;
    return {
      min: Math.floor(lo0 / step) * step,
      max: Math.ceil(hi0 / step) * step,
      step: step
    };
  }

  function ticksFor(scale) {
    var ticks = [];
    var count = Math.round((scale.max - scale.min) / scale.step);
    for (var i = 0; i <= count && i < 14; i++) {
      ticks.push(Number((scale.min + i * scale.step).toPrecision(12)));
    }
    return ticks;
  }

  function labelIndices(count, plotWidth, minGap) {
    if (!count) return [];
    var maxLabels = Math.max(2, Math.floor(plotWidth / (minGap || 58)));
    if (count <= maxLabels) {
      var all = [];
      for (var i = 0; i < count; i++) all.push(i);
      return all;
    }
    var set = new Set();
    for (var k = 0; k < maxLabels; k++) set.add(Math.round(k * (count - 1) / (maxLabels - 1)));
    return Array.from(set).sort(function (a, b) { return a - b; });
  }

  function ensureTooltip(wrap) {
    var tip = wrap.querySelector('.chart-tooltip');
    if (!tip) {
      tip = document.createElement('div');
      tip.className = 'chart-tooltip';
      wrap.appendChild(tip);
    }
    return tip;
  }

  function showEmpty(wrap, tip, html) {
    wrap.querySelectorAll('svg').forEach(function (n) { n.remove(); });
    var empty = wrap.querySelector('.chart-empty');
    if (!empty) {
      empty = document.createElement('div');
      empty.className = 'chart-empty';
      wrap.appendChild(empty);
    }
    empty.innerHTML = html;
    tip.classList.remove('show');
  }

  function clearEmpty(wrap) {
    var empty = wrap.querySelector('.chart-empty');
    if (empty) empty.remove();
  }

  function placeTooltip(tip, wrap, anchorX, anchorY) {
    var tipW = tip.offsetWidth, tipH = tip.offsetHeight;
    var wrapW = wrap.clientWidth, wrapH = wrap.clientHeight;
    var left = clamp(anchorX - tipW / 2, 4, Math.max(4, wrapW - tipW - 4));
    var top = anchorY - tipH - 14;
    if (top < 2) top = anchorY + 16;
    top = clamp(top, 2, Math.max(2, wrapH - tipH - 2));
    tip.style.left = Math.round(left) + 'px';
    tip.style.top = Math.round(top) + 'px';
  }

  // ------------------------------------------------------------- line chart
  function renderLine(wrap, spec) {
    var W = Math.max(280, Math.floor(wrap.clientWidth || 600));
    var H = spec.height || 280;
    var compact = W < 480;
    var pad = { l: compact ? 44 : 54, r: compact ? 10 : 16, t: 16, b: 26 };
    var plotW = W - pad.l - pad.r;
    var plotH = H - pad.t - pad.b;
    var points = spec.points || [];
    var series = (spec.series || []).filter(function (s) { return s && s.key; });
    var tip = ensureTooltip(wrap);
    var fmtValue = spec.formatValue || function (v) { return String(v); };
    var fmtTick = spec.formatTick || defaultTick;

    var minV = Infinity, maxV = -Infinity, hasData = false;
    series.forEach(function (s) {
      points.forEach(function (p) {
        var v = p[s.key];
        if (v === null || v === undefined || !isFinite(v)) return;
        var n = Number(v);
        hasData = true;
        if (n < minV) minV = n;
        if (n > maxV) maxV = n;
      });
    });
    if (!hasData) {
      showEmpty(wrap, tip, spec.emptyHtml || '暂无行情数据');
      return;
    }
    clearEmpty(wrap);

    var targetVal = null;
    if (spec.target && spec.target.value !== null && spec.target.value !== undefined && isFinite(spec.target.value)) {
      var tv = Number(spec.target.value);
      var span0 = maxV - minV || Math.max(Math.abs(maxV), 1) * 0.1;
      if (tv >= minV - span0 * 0.4 && tv <= maxV + span0 * 0.4) {
        targetVal = tv;
        minV = Math.min(minV, tv);
        maxV = Math.max(maxV, tv);
      }
    }
    var scale = niceScale(minV, maxV, compact ? 4 : 5);
    var ticks = ticksFor(scale);
    var y = function (v) { return pad.t + (1 - (v - scale.min) / ((scale.max - scale.min) || 1)) * plotH; };
    var x = function (i) { return points.length <= 1 ? pad.l + plotW / 2 : pad.l + (i / (points.length - 1)) * plotW; };

    var defs = '';
    series.forEach(function (s, si) {
      if (s.area) {
        defs += '<linearGradient id="cg-' + spec.uid + '-' + si + '" x1="0" y1="0" x2="0" y2="1">' +
          '<stop offset="0%" stop-color="' + s.color + '" stop-opacity="0.22"/>' +
          '<stop offset="100%" stop-color="' + s.color + '" stop-opacity="0"/></linearGradient>';
      }
    });

    var svg = '<svg class="chart-svg" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(spec.ariaLabel || '趋势图') + '">';
    svg += '<defs>' + defs + '</defs>';

    ticks.forEach(function (t) {
      var yy = y(t);
      svg += '<line x1="' + pad.l + '" x2="' + (W - pad.r) + '" y1="' + yy.toFixed(1) + '" y2="' + yy.toFixed(1) + '" stroke="#eceef4" stroke-width="1"/>';
      svg += '<text x="' + (pad.l - 7) + '" y="' + (yy + 4).toFixed(1) + '" text-anchor="end" font-size="11" fill="#98a0ae">' + esc(fmtTick(t, scale.step)) + '</text>';
    });

    if (targetVal !== null) {
      var ty = y(targetVal);
      var tcolor = (spec.target && spec.target.color) || '#10b981';
      svg += '<line x1="' + pad.l + '" x2="' + (W - pad.r) + '" y1="' + ty.toFixed(1) + '" y2="' + ty.toFixed(1) + '" stroke="' + tcolor + '" stroke-width="1.5" stroke-dasharray="6 5" opacity="0.95"/>';
      svg += '<text x="' + (W - pad.r) + '" y="' + (ty - 5).toFixed(1) + '" text-anchor="end" font-size="11" font-weight="600" fill="' + tcolor + '">' + esc((spec.target && spec.target.label) || '目标价') + ' ' + esc(fmtValue(targetVal)) + '</text>';
    }

    var ordered = series.map(function (s, i) { return { s: s, sig: i }; }).sort(function (a, b) { return (b.s.area ? 1 : 0) - (a.s.area ? 1 : 0); });
    ordered.forEach(function (entry) {
      var s = entry.s, si = entry.sig;
      var segs = [], cur = [];
      points.forEach(function (p, i) {
        var v = p[s.key];
        if (v === null || v === undefined || !isFinite(v)) {
          if (cur.length) { segs.push(cur); cur = []; }
        } else {
          cur.push({ i: i, v: Number(v) });
        }
      });
      if (cur.length) segs.push(cur);
      var dash = s.dash ? ' stroke-dasharray="' + s.dash + '"' : '';
      segs.forEach(function (seg) {
        if (seg.length === 1) {
          svg += '<circle cx="' + x(seg[0].i).toFixed(1) + '" cy="' + y(seg[0].v).toFixed(1) + '" r="' + ((s.width || 2.2) + 1).toFixed(1) + '" fill="' + s.color + '"/>';
          return;
        }
        var d = seg.map(function (pt, k) { return (k ? 'L' : 'M') + x(pt.i).toFixed(1) + ' ' + y(pt.v).toFixed(1); }).join(' ');
        if (s.area && !s.dash) {
          var baseY = (pad.t + plotH).toFixed(1);
          svg += '<path d="' + d + ' L' + x(seg[seg.length - 1].i).toFixed(1) + ' ' + baseY + ' L' + x(seg[0].i).toFixed(1) + ' ' + baseY + ' Z" fill="url(#cg-' + spec.uid + '-' + si + ')"/>';
        }
        svg += '<path d="' + d + '" fill="none" stroke="' + s.color + '" stroke-width="' + (s.width || 2.2) + '" stroke-linecap="round" stroke-linejoin="round"' + dash + '/>';
      });
      for (var i = points.length - 1; i >= 0; i--) {
        var lv = points[i][s.key];
        if (lv !== null && lv !== undefined && isFinite(lv)) {
          svg += '<circle cx="' + x(i).toFixed(1) + '" cy="' + y(Number(lv)).toFixed(1) + '" r="3.2" fill="' + s.color + '" stroke="#fff" stroke-width="1.6"/>';
          break;
        }
      }
    });

    var sampleLabel = spec.xLabel && points.length ? String(spec.xLabel(points[0], 0) || '') : '';
    var labelWidth = 0;
    for (var ci = 0; ci < sampleLabel.length; ci++) labelWidth += sampleLabel.charCodeAt(ci) > 255 ? 11.5 : 6.8;
    var idxs = labelIndices(points.length, plotW, Math.max(compact ? 52 : 66, Math.ceil(labelWidth + 24)));
    idxs.forEach(function (idx, k) {
      var anchor = idxs.length === 1 ? 'middle' : k === 0 ? 'start' : k === idxs.length - 1 ? 'end' : 'middle';
      if (idxs.length === 1) anchor = 'middle';
      var label = spec.xLabel ? spec.xLabel(points[idx], idx) : '';
      svg += '<text x="' + x(idx).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="' + anchor + '" font-size="11" fill="#98a0ae">' + esc(label) + '</text>';
    });

    svg += '<g class="hover-layer" style="display:none"><line class="hover-line" x1="0" x2="0" y1="' + pad.t + '" y2="' + (pad.t + plotH) + '" stroke="#b9c0cf" stroke-width="1" stroke-dasharray="3 3"/>';
    series.forEach(function (s, si) {
      svg += '<circle class="hover-dot" data-si="' + si + '" r="4.4" fill="' + s.color + '" stroke="#fff" stroke-width="2" style="display:none"/>';
    });
    svg += '</g>';
    svg += '<rect class="chart-overlay" x="' + pad.l + '" y="' + pad.t + '" width="' + plotW + '" height="' + plotH + '" fill="transparent" style="cursor:crosshair"/>';
    svg += '</svg>';

    wrap.querySelectorAll('svg').forEach(function (n) { n.remove(); });
    wrap.insertAdjacentHTML('afterbegin', svg);
    var svgEl = wrap.querySelector('svg.chart-svg');
    var overlay = svgEl.querySelector('.chart-overlay');
    var layer = svgEl.querySelector('.hover-layer');
    var guide = layer.querySelector('.hover-line');
    var dots = Array.prototype.slice.call(layer.querySelectorAll('.hover-dot'));

    function showAt(evt) {
      var rect = svgEl.getBoundingClientRect();
      if (!rect.width) return;
      var px = clamp((evt.clientX - rect.left) * (W / rect.width), pad.l, W - pad.r);
      var idx = points.length <= 1 ? 0 : Math.round((px - pad.l) / (plotW || 1) * (points.length - 1));
      idx = clamp(idx, 0, points.length - 1);
      var cx = x(idx);
      layer.style.display = '';
      guide.setAttribute('x1', cx.toFixed(1));
      guide.setAttribute('x2', cx.toFixed(1));
      var minY = pad.t + plotH;
      var rows = '';
      series.forEach(function (s, si) {
        var v = points[idx][s.key];
        var dot = dots[si];
        if (v === null || v === undefined || !isFinite(v)) {
          if (dot) dot.style.display = 'none';
          return;
        }
        var cy = y(Number(v));
        if (dot) {
          dot.style.display = '';
          dot.setAttribute('cx', cx.toFixed(1));
          dot.setAttribute('cy', cy.toFixed(1));
        }
        minY = Math.min(minY, cy);
        rows += '<div class="tt-row"><span><i class="tt-dot" style="background:' + s.color + '"></i>' + esc(s.label) + '</span><b>' + esc(fmtValue(Number(v))) + '</b></div>';
      });
      if (targetVal !== null) {
        var tc = (spec.target && spec.target.color) || '#10b981';
        rows += '<div class="tt-row"><span><i class="tt-dot" style="background:' + tc + '"></i>' + esc((spec.target && spec.target.label) || '目标价') + '</span><b>' + esc(fmtValue(targetVal)) + '</b></div>';
      }
      var title = spec.xTooltip ? spec.xTooltip(points[idx], idx) : (spec.xLabel ? spec.xLabel(points[idx], idx) : '');
      tip.innerHTML = '<div class="tt-title">' + esc(title) + '</div>' + rows;
      tip.classList.add('show');
      var wrapRect = wrap.getBoundingClientRect();
      var cursorX = evt.clientX - wrapRect.left;
      var anchorY = (minY / H) * rect.height;
      placeTooltip(tip, wrap, cursorX, anchorY);
    }
    function hide() {
      layer.style.display = 'none';
      tip.classList.remove('show');
    }
    overlay.addEventListener('pointermove', showAt);
    overlay.addEventListener('pointerdown', showAt);
    overlay.addEventListener('pointerleave', hide);
    overlay.addEventListener('pointercancel', hide);
  }

  // -------------------------------------------------------------- bar chart
  function renderBar(wrap, spec) {
    var W = Math.max(280, Math.floor(wrap.clientWidth || 600));
    var H = spec.height || 230;
    var compact = W < 480;
    var pad = { l: compact ? 32 : 38, r: compact ? 8 : 12, t: 14, b: 26 };
    var plotW = W - pad.l - pad.r;
    var plotH = H - pad.t - pad.b;
    var points = spec.points || [];
    var bars = (spec.bars || []).filter(function (b) { return b && b.key; });
    var tip = ensureTooltip(wrap);
    var fmtValue = spec.formatValue || function (v) { return String(v); };
    var fmtTick = spec.formatTick || defaultTick;

    var maxV = 0, hasData = false;
    bars.forEach(function (b) {
      points.forEach(function (p) {
        var v = Number(p[b.key] || 0);
        if (v > 0) hasData = true;
        if (v > maxV) maxV = v;
      });
    });
    if (!hasData) {
      showEmpty(wrap, tip, spec.emptyHtml || '该时间段暂无记录');
      return;
    }
    clearEmpty(wrap);

    var tickCount = compact ? 3 : 4;
    var mag = Math.pow(10, Math.floor(Math.log10(Math.max(1, maxV))));
    var candidates = [1, 2, 2.5, 5, 10].map(function (m) { return m * mag; }).filter(function (s) { return s >= 1 && Math.abs(s - Math.round(s)) < 1e-9; });
    var step = 1;
    for (var ci = 0; ci < candidates.length; ci++) {
      if (candidates[ci] * tickCount >= maxV) { step = candidates[ci]; break; }
    }
    if (step * tickCount < maxV) step = Math.ceil(maxV / tickCount);
    step = Math.max(1, Math.round(step));
    var top = Math.max(step, Math.ceil(maxV / step) * step);
    var ticks = [];
    for (var tv = 0; tv <= top + 1e-9; tv += step) ticks.push(tv);

    var n = points.length || 1;
    var slotW = plotW / n;
    var gap = Math.min(3, Math.max(1, slotW * 0.06));
    var barW = Math.max(2.5, Math.min(15, (slotW * 0.62 - gap * (bars.length - 1)) / bars.length));
    var groupW = bars.length * barW + (bars.length - 1) * gap;
    var y = function (v) { return pad.t + (1 - v / top) * plotH; };

    var svg = '<svg class="chart-svg" width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(spec.ariaLabel || '柱状图') + '">';
    ticks.forEach(function (t) {
      var yy = y(t);
      svg += '<line x1="' + pad.l + '" x2="' + (W - pad.r) + '" y1="' + yy.toFixed(1) + '" y2="' + yy.toFixed(1) + '" stroke="#eceef4" stroke-width="1"/>';
      svg += '<text x="' + (pad.l - 7) + '" y="' + (yy + 4).toFixed(1) + '" text-anchor="end" font-size="11" fill="#98a0ae">' + esc(fmtTick(t)) + '</text>';
    });
    svg += '<rect class="hover-col" x="0" y="' + pad.t + '" width="' + slotW.toFixed(1) + '" height="' + plotH + '" fill="#f1f3f7" style="display:none"/>';

    points.forEach(function (p, i) {
      var slotX = pad.l + i * slotW;
      var startX = slotX + (slotW - groupW) / 2;
      bars.forEach(function (b, bi) {
        var v = Number(p[b.key] || 0);
        if (!(v > 0)) return;
        var h = Math.max(1.5, (v / top) * plotH);
        var bx = startX + bi * (barW + gap);
        var by = pad.t + plotH - h;
        svg += '<rect x="' + bx.toFixed(1) + '" y="' + by.toFixed(1) + '" width="' + barW.toFixed(1) + '" height="' + h.toFixed(1) + '" rx="' + Math.min(3, barW / 2).toFixed(1) + '" fill="' + b.color + '"/>';
      });
    });

    var idxs = labelIndices(points.length, plotW, compact ? 50 : 64);
    idxs.forEach(function (idx, k) {
      var anchor = idxs.length === 1 ? 'middle' : k === 0 ? 'start' : k === idxs.length - 1 ? 'end' : 'middle';
      var xx = k === 0 ? pad.l : k === idxs.length - 1 ? W - pad.r : pad.l + idx * slotW + slotW / 2;
      var label = spec.xLabel ? spec.xLabel(points[idx], idx) : '';
      svg += '<text x="' + xx.toFixed(1) + '" y="' + (H - 8) + '" text-anchor="' + anchor + '" font-size="11" fill="#98a0ae">' + esc(label) + '</text>';
    });
    svg += '<rect class="chart-overlay" x="' + pad.l + '" y="' + pad.t + '" width="' + plotW + '" height="' + plotH + '" fill="transparent"/>';
    svg += '</svg>';

    wrap.querySelectorAll('svg').forEach(function (nn) { nn.remove(); });
    wrap.insertAdjacentHTML('afterbegin', svg);
    var svgEl = wrap.querySelector('svg.chart-svg');
    var overlay = svgEl.querySelector('.chart-overlay');
    var hoverCol = svgEl.querySelector('.hover-col');

    function showAt(evt) {
      var rect = svgEl.getBoundingClientRect();
      if (!rect.width) return;
      var px = clamp((evt.clientX - rect.left) * (W / rect.width), pad.l, W - pad.r - 0.01);
      var idx = clamp(Math.floor((px - pad.l) / (slotW || 1)), 0, points.length - 1);
      hoverCol.style.display = '';
      hoverCol.setAttribute('x', (pad.l + idx * slotW).toFixed(1));
      hoverCol.setAttribute('width', Math.max(1, slotW - 1).toFixed(1));
      var p = points[idx];
      var rows = '';
      bars.forEach(function (b) {
        rows += '<div class="tt-row"><span><i class="tt-dot" style="background:' + b.color + '"></i>' + esc(b.label) + '</span><b>' + esc(fmtValue(Number(p[b.key] || 0))) + '</b></div>';
      });
      if (typeof spec.tooltipExtra === 'function') {
        var extra = spec.tooltipExtra(p) || [];
        extra.forEach(function (row) {
          rows += '<div class="tt-row"><span>' + esc(row.label) + '</span><b>' + esc(row.value) + '</b></div>';
        });
      }
      var title = spec.xTooltip ? spec.xTooltip(p, idx) : (spec.xLabel ? spec.xLabel(p, idx) : '');
      tip.innerHTML = '<div class="tt-title">' + esc(title) + '</div>' + rows;
      tip.classList.add('show');
      var wrapRect = wrap.getBoundingClientRect();
      var centerX = (pad.l + idx * slotW + slotW / 2) * (rect.width / W);
      var left = clamp(centerX - tip.offsetWidth / 2, 4, Math.max(4, wrapRect.width - tip.offsetWidth - 4));
      tip.style.left = Math.round(left) + 'px';
      tip.style.top = '6px';
    }
    function hide() {
      hoverCol.style.display = 'none';
      tip.classList.remove('show');
    }
    overlay.addEventListener('pointermove', showAt);
    overlay.addEventListener('pointerdown', showAt);
    overlay.addEventListener('pointerleave', hide);
    overlay.addEventListener('pointercancel', hide);
  }

  // ------------------------------------------------------------- public API
  var uidSeq = 0;

  function render(id) {
    var spec = registry.get(id);
    if (!spec) return;
    var wrap = document.getElementById(id);
    if (!wrap) { registry.delete(id); return; }
    if (!wrap.clientWidth) return;
    if (spec.type === 'bar') renderBar(wrap, spec);
    else renderLine(wrap, spec);
  }

  function mount(id, spec) {
    spec.uid = 'c' + (++uidSeq);
    registry.set(id, spec);
    render(id);
  }

  function bindResize() {
    if (resizeBound) return;
    resizeBound = true;
    var raf = null;
    window.addEventListener('resize', function () {
      if (raf) cancelAnimationFrame(raf);
      raf = requestAnimationFrame(function () {
        raf = null;
        registry.forEach(function (_spec, id) {
          var wrap = document.getElementById(id);
          if (!wrap) { registry.delete(id); return; }
          render(id);
        });
      });
    });
  }

  function sparklineSvg(values, color) {
    color = color || '#ff6a00';
    if (!values || values.length < 2) {
      return '<svg viewBox="0 0 240 44" preserveAspectRatio="none" aria-hidden="true"><line x1="4" y1="34" x2="236" y2="34" stroke="#e6e8f0" stroke-width="1.5" stroke-dasharray="4 4"/></svg>';
    }
    var w = 240, h = 44, padX = 5, padY = 7;
    var min = Math.min.apply(null, values), max = Math.max.apply(null, values);
    var span = max - min || 1;
    var pts = values.map(function (v, i) {
      return [padX + i * (w - padX * 2) / (values.length - 1), padY + (1 - (v - min) / span) * (h - padY * 2)];
    });
    var line = pts.map(function (p, i) { return (i ? 'L' : 'M') + p[0].toFixed(1) + ' ' + p[1].toFixed(1); }).join(' ');
    var area = line + ' L' + pts[pts.length - 1][0].toFixed(1) + ' ' + h + ' L' + pts[0][0].toFixed(1) + ' ' + h + ' Z';
    var gid = 'sg' + (++uidSeq);
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" preserveAspectRatio="none" aria-hidden="true">' +
      '<defs><linearGradient id="' + gid + '" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0" stop-color="' + color + '" stop-opacity="0.24"/>' +
      '<stop offset="1" stop-color="' + color + '" stop-opacity="0"/></linearGradient></defs>' +
      '<path d="' + area + '" fill="url(#' + gid + ')"/>' +
      '<path d="' + line + '" fill="none" stroke="' + color + '" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>' +
      '</svg>';
  }

  window.RadarCharts = {
    mountLine: function (id, spec) {
      bindResize();
      mount(id, Object.assign({}, spec, { type: 'line' }));
    },
    mountBar: function (id, spec) {
      bindResize();
      mount(id, Object.assign({}, spec, { type: 'bar' }));
    },
    remove: function (id) { registry.delete(id); },
    disposeAll: function () { registry.clear(); },
    renderAll: function () { registry.forEach(function (_s, id) { render(id); }); },
    sparklineSvg: sparklineSvg
  };
})();
