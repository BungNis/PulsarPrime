/* ===== PulsarPrime — theme (dark / light / cream) =====
   Include this in <head> (before first paint) so the saved theme applies with no
   flash. Sets data-theme on <html>; app.css has a variable block per theme.
   Default: dark. */
(function () {
  'use strict';
  var KEY = 'pp.theme';
  var VALID = ['dark', 'light', 'cream'];
  function get() {
    try { var t = localStorage.getItem(KEY); return VALID.indexOf(t) >= 0 ? t : 'dark'; }
    catch (e) { return 'dark'; }
  }
  // UIPASS B2 · the browser's own bar/chrome colour follows the theme (one <meta name="theme-color">, made here once)
  var BG = { dark: '#0a0d14', light: '#eef1f7', cream: '#f4ecd8' };
  function apply(t) {
    document.documentElement.setAttribute('data-theme', t);
    var m = document.querySelector('meta[name="theme-color"]');
    if (!m) { m = document.createElement('meta'); m.name = 'theme-color'; (document.head || document.documentElement).appendChild(m); }
    m.content = BG[t] || BG.dark;
  }
  apply(get());
  window.PPTheme = {
    get: get,
    set: function (t) {
      if (VALID.indexOf(t) < 0) t = 'dark';
      try { localStorage.setItem(KEY, t); } catch (e) {}
      apply(t);
    }
  };
})();
