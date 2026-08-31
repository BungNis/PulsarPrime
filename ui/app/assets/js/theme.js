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
  function apply(t) { document.documentElement.setAttribute('data-theme', t); }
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
