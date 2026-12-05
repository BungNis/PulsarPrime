/* ===== PulsarPrime — i18n (internationalization) =====
   Tiny, framework-free translation layer shared by every app page. Include this in
   <head> (after theme.js, before the page scripts) together with the per-language
   dictionaries (i18n/en.js, i18n/th.js), so t() is ready synchronously everywhere —
   including topbar/pill code that builds text before the page's own <script> runs.

   Base language is English (the dictionaries' source of truth is en.js). The saved
   choice lives in localStorage 'pp.lang' next to 'pp.theme'; unknown/absent → the browser's language (th or en).

   Two ways strings reach the DOM:
     · Static markup — tag the element and applyDOM() fills it on load:
         data-i18n         → textContent
         data-i18n-html    → innerHTML (only where the value intentionally has markup)
         data-i18n-ph      → placeholder
         data-i18n-title   → title
         data-i18n-aria    → aria-label
     · Dynamic strings — call I18N.t('key', {vars}) from JS. Supports {name}/{n}
         interpolation so word order stays a property of each language, not the code. */
(function () {
  'use strict';
  var KEY = 'pp.lang';
  var DEFAULT = 'en';
  // Dictionaries are plain globals set by i18n/<lang>.js (loaded just before this file).
  var DICTS = { en: window.__I18N_EN || {}, th: window.__I18N_TH || {} };
  var LANGS = ['en', 'th'];

  function supported(l) { return LANGS.indexOf(l) >= 0; }

  // UIPASS A12 · nothing chosen yet → the browser's own language (Thai → th, anything else → en); a choice made stays
  function browserLang() {
    var ls = (navigator.languages && navigator.languages.length) ? navigator.languages : [navigator.language || ''];
    for (var i = 0; i < ls.length; i++) { var b = String(ls[i] || '').toLowerCase().split('-')[0]; if (supported(b)) return b; }
    return DEFAULT;
  }
  function saved() {
    try { var l = localStorage.getItem(KEY); return supported(l) ? l : browserLang(); }
    catch (e) { return browserLang(); }
  }

  var lang = saved();
  document.documentElement.setAttribute('lang', lang);

  function lookup(key, l) {
    var d = DICTS[l] || {};
    return Object.prototype.hasOwnProperty.call(d, key) ? d[key] : null;
  }

  // Resolve a key in the active language, falling back to English, then to the key
  // itself (so a missing string is visible, not blank). vars fill {placeholders}.
  function t(key, vars) {
    var s = lookup(key, lang);
    if (s == null) s = lookup(key, DEFAULT);
    if (s == null) return key;
    if (vars) s = s.replace(/\{(\w+)\}/g, function (m, k) { return vars[k] != null ? vars[k] : m; });
    return s;
  }

  // Fill every tagged element under root (default: whole document).
  function applyDOM(root) {
    root = root || document;
    root.querySelectorAll('[data-i18n]').forEach(function (el) { el.textContent = t(el.getAttribute('data-i18n')); });
    root.querySelectorAll('[data-i18n-html]').forEach(function (el) { el.innerHTML = t(el.getAttribute('data-i18n-html')); });
    root.querySelectorAll('[data-i18n-ph]').forEach(function (el) { el.setAttribute('placeholder', t(el.getAttribute('data-i18n-ph'))); });
    root.querySelectorAll('[data-i18n-title]').forEach(function (el) { el.setAttribute('title', t(el.getAttribute('data-i18n-title'))); });
    root.querySelectorAll('[data-i18n-aria]').forEach(function (el) { el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria'))); });
    // data-empty feeds a CSS `content: attr(data-empty)` empty-state placeholder (CSS can't translate itself).
    root.querySelectorAll('[data-i18n-empty]').forEach(function (el) { el.setAttribute('data-empty', t(el.getAttribute('data-i18n-empty'))); });
  }

  // Persist a new language. reload=true does a full reload so dynamic (JS-built) text
  // re-renders too; otherwise just re-fills the static DOM.
  function setLang(l, reload) {
    if (!supported(l)) l = DEFAULT;
    try { localStorage.setItem(KEY, l); } catch (e) {}
    lang = l;
    document.documentElement.setAttribute('lang', l);
    if (reload) location.reload();
    else applyDOM();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', function () { applyDOM(); });
  else applyDOM();

  window.I18N = {
    t: t,
    applyDOM: applyDOM,
    setLang: setLang,
    supported: supported,
    LANGS: LANGS,
    get lang() { return lang; }
  };
})();
