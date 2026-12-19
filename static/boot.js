/* 闲鱼行情雷达 · 启动入口 */
(function () {
  'use strict';
  var Radar = window.Radar;

  function start() {
    Radar.startChrome();
    window.addEventListener('hashchange', function () {
      Radar.renderRoute({ scroll: true });
    });
    if (!location.hash || location.hash === '#' || location.hash === '#/') {
      history.replaceState(null, '', '#/dashboard');
    }
    Radar.renderRoute({ scroll: true });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
