/* questpanel.js — QUEST Q2 (12-28) · the left edge of Play on a v2 save: job offers waiting for an answer and jobs taken.
   A card appears only after the story really had somebody offer the job (web/v2/quest.py). Answer in the story, or press here.
   The panel folds; whether it is open is remembered on this device. The dot = offers not looked at yet (kept by the server).
   Refreshed with the other panels at the end of every turn (pcpanel.refresh → PPQuest.refresh). */
window.PPQuest = (() => {
  'use strict';
  const $ = s => document.querySelector(s);
  const KEY = 'pp-quest-open';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const t = (k, p) => I18N.t('quest.' + k, p);
  const read = () => { try { return localStorage.getItem(KEY) === '1'; } catch (e) { return false; } };
  const keep = v => { try { localStorage.setItem(KEY, v ? '1' : '0'); } catch (e) { /* private window */ } };
  let on = false, open = false, data = null, chron = null, seq = 0, busy = false;

  function span(min) {
    if (min >= 2880) return t('d', { n: Math.floor(min / 1440) });
    if (min >= 60) return t('h', { n: Math.floor(min / 60) });
    return t('m', { n: Math.max(1, min) });
  }
  function row(label, value, cls) {
    return '<div class="quest-row' + (cls ? ' ' + cls : '') + '"><dt>' + esc(label) + '</dt><dd>' + value + '</dd></div>';
  }
  function cardHtml(q) {
    const offer = q.state === 'offer';
    const when = offer ? (q.deadline_hours ? t('limit', { time: span(q.deadline_hours * 60) }) : t('no_limit'))
      : q.late ? t('late') : q.left_min != null ? t('left', { time: span(q.left_min) }) : t('no_limit');
    return '<article class="quest-card' + (offer ? ' offer' : '') + (q.late ? ' late' : '') + '" data-id="' + esc(q.id) + '">' +
      '<h4>' + esc(q.name) + (offer && !q.seen ? ' <span class="quest-new">' + esc(t('new')) + '</span>' : '') + '</h4>' +
      '<p class="quest-from">' + esc(t('from', { name: q.giver })) + '</p>' +
      '<p class="quest-goal">' + esc(q.goal) + '</p><dl>' +
      (q.step ? row(t(offer ? 'step' : 'step_now'), esc(q.step)) : '') +
      row(t(offer ? 'reward' : 'reward_deal'), q.reward.length ? q.reward.map(esc).join('<br>') : esc(t('no_reward'))) + '</dl>' +
      '<p class="quest-when">' + esc(when) + '</p>' +
      (offer ? '<p class="quest-when">' + esc(t('expires', { time: span(q.left_min || 0) })) + '</p>' +
        '<div class="quest-acts"><button class="quest-yes" data-act="accept">' + esc(t('accept')) + '</button>' +
        '<button class="quest-no" data-act="decline">' + esc(t('decline')) + '</button></div>' : '') + '</article>';
  }
  // CHRONICLE 12-29 · the PC's undertakings and what is awaited (web/v2/chronicle.py) — read-only, under the jobs
  function projHtml(p) {
    const shut = p.state === 'done' || p.state === 'failed';
    const word = p.state === 'active' ? p.pct + '%' : t('st_' + p.state) + (shut ? '' : ' · ' + p.pct + '%');
    return '<article class="quest-card proj ' + esc(p.state) + '"><h4>' + esc(p.name) + '</h4>' +
      '<div class="proj-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + p.pct + '" aria-label="' + esc(p.name) + '"><i style="width:' + p.pct + '%"></i></div>' +
      '<p class="quest-when">' + esc(word) + (p.left_min ? ' · ' + esc(t('about', { time: span(p.left_min) })) : '') + '</p>' +
      (p.now ? '<p class="quest-goal">' + esc(p.now) + '</p>' : '') +
      (p.next ? '<dl>' + row(t('next'), esc(p.next)) + '</dl>' : '') + '</article>';
  }
  function chronHtml(c) {
    if (!c) return '';
    return (c.projects.length ? '<h3>' + esc(t('projects')) + '</h3>' + c.projects.map(projHtml).join('') : '') +
      (c.waiting.length ? '<h3>' + esc(t('waiting')) + '</h3><ul class="proj-wait">' + c.waiting.map(w => '<li>' + esc(w.what) +
        (w.left_min ? ' <span>' + esc(t('about', { time: span(w.left_min) })) + '</span>' : '') + '</li>').join('') + '</ul>' : '') +
      ((c.results || []).length ? '<h3>' + esc(t('results')) + '</h3><ul class="proj-wait">' + c.results.map(r => '<li>' + esc(r) + '</li>').join('') + '</ul>' : '');
  }
  function paint() {
    const tab = $('#quest-tab'), panel = $('#quest-panel'), dot = $('#quest-dot');
    if (!tab) return;
    tab.hidden = !on || open; panel.hidden = !on || !open;
    tab.setAttribute('aria-expanded', String(open));
    $('.play-app').classList.toggle('quest-open', on && open);
    const n = data ? data.unseen : 0;
    dot.hidden = !n; dot.textContent = n ? String(n) : '';
    const name = n ? t('dot', { n }) : t('tab');
    tab.setAttribute('aria-label', name); tab.setAttribute('title', name);
    if (!open || !on) return;
    const o = data ? data.offers : [], a = data ? data.active : [];
    $('#quest-list').innerHTML = !data ? '<p class="quest-none">…</p>' : (!o.length && !a.length && !chronHtml(chron)) ? '<p class="quest-none">' + esc(t('none')) + '</p>'
      : (o.length ? '<h3>' + esc(t('offers')) + '</h3>' + o.map(cardHtml).join('') : '') +
        (a.length ? '<h3>' + esc(t('active')) + '</h3>' + a.map(cardHtml).join('') : '') + chronHtml(chron);
    $('#quest-list').querySelectorAll('button').forEach(b => { b.disabled = busy; });
  }
  function say(key) {
    const m = $('#quest-msg');
    m.hidden = !key; m.textContent = key ? t(key) : '';
  }
  async function refresh() {
    if (!on) return;
    const mine = ++seq;
    try {
      const d = await fetch('/api/v2/quests', { cache: 'no-store' }).then(r => r.json());
      if (mine !== seq || !d || !d.ok) return;
      data = d; chron = d.chronicle || null; paint();
      if (open) markSeen();
    } catch (e) { /* the last answer stays on screen; the next turn asks again */ }
  }
  async function post(id, act) {
    const r = await fetch('/api/v2/quests/act', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ campaign: data.campaign, id, act }) });
    const d = await r.json().catch(() => null);
    if (d && d.offers) { seq++; data = d; }
    return d || { ok: false };
  }
  // The offers now on screen have been seen: the dot goes, the "new" words stay until the next refresh.
  async function markSeen() {
    if (busy) return;
    const ids = (data ? data.offers : []).filter(q => !q.seen).map(q => q.id);
    if (!ids.length) return;
    const shown = data;
    for (const id of ids) { try { const d = await post(id, 'seen'); if (!d.ok) return; } catch (e) { return; } }
    if (data && shown) data.offers.forEach(q => { if (ids.includes(q.id)) q.seen = false; });
    paint();
  }
  async function answer(id, act) {
    if (busy || !data) return;
    busy = true; say(null); paint();
    let err = null;
    try {
      const d = await post(id, act);
      if (!d.ok) err = d.error_code === 'turn_in_flight' ? 'busy' : (d.error_code === 'gone' || d.error_code === 'expired') ? 'gone' : 'failed';
    } catch (e) { err = 'failed'; }
    busy = false; say(err); paint();
    $('#quest-panel').focus({ preventScroll: true });
  }
  function set(v) {
    open = v; keep(v); say(null); paint();
    if (v) { $('#quest-panel').focus({ preventScroll: true }); refresh(); } else $('#quest-tab').focus({ preventScroll: true });
  }
  function setEnabled(v) {
    on = !!v; open = on && read() && window.innerWidth > 1180;   // on a small screen the panel would cover the story: it starts folded
    paint();
    if (on) refresh();
  }
  $('#quest-tab').addEventListener('click', () => set(true));
  $('#quest-fold').addEventListener('click', () => set(false));
  $('#quest-panel').addEventListener('keydown', e => { if (e.key === 'Escape') { e.stopPropagation(); set(false); } });
  $('#quest-list').addEventListener('click', e => {
    const b = e.target.closest('[data-act]');
    if (b) answer(b.closest('[data-id]').dataset.id, b.dataset.act);
  });
  return { setEnabled, refresh };
})();
