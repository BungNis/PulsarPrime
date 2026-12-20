/* ===== PulsarPrime — v2 clock on the top edge + the 🌍 pane's clock/plot tabs (PPV2Clock) · v2 phase 6 · 6B.6 =====
   One fetch of /api/v2/clock per turn feeds three places: the pill on the top bar (time · weekday · date), the month
   that pops up from it (days with something the PC knows of are marked), and the world pane's clock and plot tabs.
   They all read the SAME answer — the whenbar lesson: two places that fetch on their own tell two numbers. The server
   builds it from the same functions the prompts read (schedule.upcoming · worldcal), so the screen never counts. */
window.PPV2Clock = (function () {
  'use strict';
  const $ = s => document.querySelector(s);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const T = k => I18N.t(k);
  let on = false, data = null, pill, pop, pillView = 'player', onPill = null;   // UNLK2 U6 · the Wingman's pill is the author's
  const listeners = [];

  async function fetchView(view) {
    try {
      const r = await fetch('/api/v2/clock?view=' + (view === 'author' ? 'author' : 'player'), { cache: 'no-store' });
      const d = await r.json();
      if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
      return d;
    } catch (e) { console.warn('[v2clock] load failed', e); return { ok: false }; }
  }

  // the pill and its month are the PLAYER's on the play page — the author's eye in the 🌍 pane fetches its own answer
  // (sharing one view would put a beat the PC has not heard of on the player's top bar) · the Wingman page is the
  // author's own: its pill reads the author view (every beat and appointment, the ones the PC has not heard of marked)
  async function refresh() {
    if (!on) return;
    data = await fetchView(pillView);
    paintPill();
    if (pop && !pop.hidden) paintPop();
    listeners.forEach(f => { try { f(data); } catch (e) { /* a listener's own trouble */ } });
  }

  function dateWords(d, dateFirst) {
    if (!d) return '';
    const bits = [];
    if (d.dow_name) bits.push(d.dow_name);
    bits.push(d.month_name ? d.dom + ' ' + d.month_name : d.story);
    if (dateFirst) bits.reverse();
    return bits.join(' ');
  }

  function paintPill() {
    if (!pill) return;
    pill.hidden = !on || !data || !data.ok;
    if (pill.hidden) return;
    pill.querySelector('.vc-time').textContent = data.time;
    pill.querySelector('.vc-date').textContent = dateWords(data.date, pill.hasAttribute('data-date-first'));
    pill.setAttribute('title', data.date.text + ' · ' + data.daypart);
    const soon = data.rows.some(r => r.kind !== 'process' && r.status === 'near');
    pill.classList.toggle('soon', soon);
  }

  function paintPop() {
    if (!data || !data.ok) { pop.innerHTML = '<div class="nd-empty">' + esc(T('play.pc_failed')) + '</div>'; return; }
    const h = [monthHtml(data)];
    const rows = data.rows.filter(r => r.kind !== 'process').slice(0, 6);
    h.push(rows.length ? '<ul class="vc-rows">' + rows.map(r => '<li><b>' + esc(r.what) +
      (pillView === 'author' && r.knows && !r.knows.pc ? ' <span class="npg-tag">' + esc(T('play.vc_pc_unknown')) + '</span>' : '') +
      '</b><small>' + esc(r.words) + '</small></li>').join('') + '</ul>'
      : '<div class="vc-none">' + esc(T('play.vc_none')) + '</div>');
    pop.innerHTML = h.join('');
  }

  // the month (head + day grid) — the pop's top half, and the clock page of the play window (10-23 PWIN)
  function monthHtml(data) {
    if (!data || !data.ok) return '';
    const d = data.date, h = [];
    h.push('<div class="vc-head"><b>' + esc(d.month_name ? d.month_name + ' ' + T('play.vc_year') + ' ' + d.year + (d.era ? ' ' + d.era : '') : d.story) +
      '</b><small>' + esc(data.time + ' · ' + data.daypart) + '</small></div>');
    // the grid starts on the weekday of its first day, so a column is always the same weekday
    const first = data.month[0];
    const lead = d.dow != null ? ((d.dow - (d.dom != null ? (d.dom - 1) : (data.month.findIndex(x => x.today))) % 7) + 7) % 7 : 0;
    h.push('<div class="vc-grid" role="grid">');
    (data.week || []).forEach(w => h.push('<span class="vc-wd">' + esc(w) + '</span>'));
    for (let i = 0; i < lead; i++) h.push('<span class="vc-day blank"></span>');
    data.month.forEach(x => {
      const cls = ['vc-day', x.today ? 'today' : '', x.past ? 'past' : '', x.marks.length ? 'mark' : ''].filter(Boolean).join(' ');
      h.push('<span class="' + cls + '"' + (x.marks.length ? ' title="' + esc(x.marks.join(' · ')) + '"' : '') + '>' + x.dom + '</span>');
    });
    h.push('</div>');
    const html = '<div class="vc-month">' + h.join('') + '</div>';
    return first == null ? html.replace('<div class="vc-grid" role="grid">', '<div class="vc-grid" role="grid" hidden>') : html;
  }

  // the 🌍 pane: clock = what is on the way (promises · deadlines · the market · the body healing) · plot = story beats
  function paneHtml(tab, d, view) {
    const data = d;
    if (!data) return '<div class="nd-empty">…</div>';
    if (!data.ok) return '<div class="nd-empty">' + esc(T('play.pc_failed')) + '</div>';
    const rows = data.rows.filter(r => tab === 'plot' ? r.kind === 'beat' : r.kind !== 'beat');
    if (!rows.length) return '<div class="nd-empty">' + esc(T(tab === 'plot' ? 'play.vc_plot_none' : 'play.vc_none')) + '</div>';
    const h = ['<div class="vc-now"><b>' + esc(data.time) + '</b> ' + esc(data.date.text) + (data.date.dow_name ? ' · ' + esc(data.date.dow_name) : '') + '</div>'];
    h.push('<ul class="vc-list">' + rows.map(r => {
      const bar = r.kind === 'process' && r.progress != null
        ? '<span class="vc-bar"><span style="width:' + Math.round(Math.max(0, Math.min(1, r.progress)) * 100) + '%"></span></span>' : '';
      const tag = T('play.vc_kind_' + r.kind);
      return '<li class="vc-row ' + esc(r.kind) + ' ' + esc(r.status || '') + '"><div><b>' + esc(r.what) + '</b>' +
        (tag && tag !== 'play.vc_kind_' + r.kind ? '<span class="npg-tag">' + esc(tag) + '</span>' : '') +
        (view === 'author' && r.knows && !r.knows.pc ? '<span class="npg-tag">' + esc(T('play.vc_pc_unknown')) + '</span>' : '') +
        '</div><small>' + esc(r.words) + '</small>' + bar + '</li>';
    }).join('') + '</ul>');
    return h.join('');
  }

  // PCARD (10-23) · the play window's clock page as a card, the author's whole answer: the head (the time large · the day ·
  // the part of the day) → the month full width → everything on the way, each one saying whether the PC knows of it
  function cardHtml(d) {
    if (!d) return '<div class="nd-empty">…</div>';
    if (!d.ok) return '<div class="nd-empty">' + esc(T('play.pc_failed')) + '</div>';
    const dt = d.date || {};
    const chips = [d.daypart, dt.story].filter(Boolean).map(x => '<span class="sb-chip">' + esc(x) + '</span>').join('');
    const rows = d.rows;                           // Q13 · everything on the way — the story's beats too
    const h = ['<div class="pcard pcd-clock"><div class="sb-hero"><div class="sb-av pcd-clockav" aria-hidden="true">🕐</div><div>' +
      '<p class="sb-name vc-bigtime">' + esc(d.time) + '</p><p class="sb-role">' + esc([dt.dow_name, dt.text].filter(Boolean).join(' · ')) + '</p>' +
      '<div class="sb-meta">' + chips + '</div></div></div>'];
    h.push('<section class="sb-chsec" id="sb-cs-calendar"><h2>' + esc(T('sb.calendar')) + '</h2>' + monthHtml(d) + '</section>');
    h.push('<section class="sb-chsec" id="sb-cs-upcoming"><h2>' + esc(T('pcard.upcoming')) + '<span class="n">' + rows.length + '</span></h2>' + (rows.length
      ? '<div class="sb-grid">' + rows.map(r => {
        const tag = T('play.vc_kind_' + r.kind);
        const knows = r.knows ? '<span class="sb-chip ' + (r.knows.pc ? 'on' : 'warn') + '">' + esc(T(r.knows.pc ? 'play.vc_pc_known' : 'play.vc_pc_unknown')) + '</span>' : '';
        const bar = r.kind === 'process' && r.progress != null
          ? '<div class="sb-bar"><i style="width:' + Math.round(Math.max(0, Math.min(1, r.progress)) * 100) + '%"></i></div>' : '';
        return '<div class="sb-kv vc-row ' + esc(r.kind) + ' ' + esc(r.status || '') + '"><div class="k">' +
          esc(tag && tag !== 'play.vc_kind_' + r.kind ? tag : r.kind) + '</div><div class="v">' + esc(r.what) + '</div>' +
          '<div class="w">' + esc(r.words) + '</div><div class="sb-meta">' + knows + '</div>' + bar + '</div>';
      }).join('') + '</div>'
      : '<div class="sb-empty">' + esc(T('play.vc_none')) + '</div>') + '</section></div>');
    return h.join('');
  }

  function start(isV2, opts) {
    on = !!isV2;
    pillView = (opts && opts.view === 'author') ? 'author' : 'player';
    onPill = (opts && opts.onPill) || null;
    pill = $('#v2-clock'); pop = $('#v2-clock-pop');
    if (!pill) return;
    pill.hidden = !on;
    if (!on) { if (pop) pop.hidden = true; return; }
    if (!pill.dataset.bound) {
      pill.dataset.bound = '1';
      pill.addEventListener('click', (e) => {
        e.stopPropagation();
        if (onPill && onPill()) return;            // 10-23 PWIN · the play page opens its window at the clock instead
        pop.hidden = !pop.hidden;
        pill.setAttribute('aria-expanded', String(!pop.hidden));
        if (!pop.hidden) paintPop();
      });
      document.addEventListener('click', (e) => {
        if (!pop.hidden && !e.target.closest('#v2-clock-pop') && !e.target.closest('#v2-clock')) {
          pop.hidden = true; pill.setAttribute('aria-expanded', 'false');
        }
      });
    }
    refresh();
  }

  return { start, refresh, fetchView, paneHtml, monthHtml, cardHtml, onData: f => listeners.push(f), data: () => data };
})();
