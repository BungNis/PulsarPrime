/* WORLDLINE 12-29 — the real events of the story's years on the author's page (docs/plans/แผนเส้นเวลาโลก).
   The card over the composer: the Wingman's offer → searching → what was found (use · look at each · no).
   The side tab: every event of the world with its state. Spoilers live here only; the play page never loads this. */
(function () {
  'use strict';
  const T = (k, v) => I18N.t('wl.' + k, v);
  const $ = (s) => document.querySelector(s);
  const API = '/api/v2/worldline';
  let opt = { toast() {}, onChanged() {} }, timer = 0, seq = 0, open = false, off = new Set(), of = '', drawn = '', running = false, dating = false;

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function btn(cls, text, fn) {
    const b = el('button', 'wm2-btn ' + cls, text); b.type = 'button';
    b.addEventListener('click', () => fn(b));
    return b;
  }
  function link(url) {
    if (!/^https:\/\//.test(url || '')) return null;
    const a = el('a', 'wl-src', T('src')); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer';
    return a;
  }
  async function ask(path, body) {
    try {
      const r = await fetch(API + path, body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {});
      const d = await r.json().catch(() => ({}));
      return { ok: r.ok && d.ok !== false, data: d, why: d.error || d.error_code || ('HTTP ' + r.status) };
    } catch (e) { return { ok: false, data: {}, why: String((e && e.message) || e) }; }
  }
  async function act(b, path, body, done) {
    b.disabled = true;
    const r = await ask(path, body);
    if (!r.ok) { opt.toast(T('err', { why: r.why }), 5000); b.disabled = false; }
    else if (done) done();
    refresh();
  }

  function rowOf(e, tick) {
    const d = el('div', 'wl-row');
    if (tick) {
      const c = el('input'); c.type = 'checkbox'; c.checked = !off.has(e.id); c.setAttribute('aria-label', e.what);
      c.addEventListener('change', () => { if (c.checked) off.delete(e.id); else off.add(e.id); });
      d.appendChild(c);
    }
    d.appendChild(el('span', 'wl-when', e.when));
    const m = el('div', 'wl-what'); m.appendChild(el('div', '', e.what));
    d.appendChild(m);
    return { d, m };
  }

  /* the first day the game set by itself, and the way to say another */
  function dayRow(s, dr) {
    const p = el('div', 'wl-date');
    if (!dating) {
      p.appendChild(el('span', '', T('day1', { date: s.day1.text })));
      if (!s.day1.fixed) p.appendChild(btn('ghost', T('day1_edit'), () => { dating = true; paintCard(s); }));
      return p;
    }
    const i = el('input'); i.type = 'date'; i.value = s.day1.iso; i.setAttribute('aria-label', T('day1_label'));
    p.append(i, btn('primary', T('day1_save'), async (b) => {
      if (!i.value) { i.focus(); return; }
      b.disabled = true;
      const r = await ask('/act', { act: 'date', key: dr.key, date: i.value });
      if (!r.ok) { opt.toast(T('err', { why: r.why }), 5000); b.disabled = false; return; }
      dating = false; opt.onChanged();
      if (r.data.again) { const g = await ask('/build', {}); if (!g.ok) opt.toast(T('err', { why: g.why }), 5000); }
      refresh();
    }), btn('ghost', T('day1_back'), () => { dating = false; paintCard(s); }));
    return p;
  }

  function paintCard(s) {
    const host = $('#wl-card'); if (!host) return;
    const st = s.job && s.job.state, dr = s.draft;
    running = st === 'running';
    if (dr && dr.key !== of) { of = dr.key; off = new Set(); open = false; dating = false; }      // the ticks belong to one draft
    const now = JSON.stringify([st, s.job && s.job.why, dr && dr.key, !!s.offer, open, dating, s.day1]);
    if (now === drawn) return;                   // a poll must not rebuild what the author is ticking
    drawn = now; host.textContent = '';
    const show = st === 'running' || st === 'failed' || st === 'need_year' || dr || s.offer;
    host.hidden = !show; if (!show) return;
    host.appendChild(el('b', 'wl-title', T('title')));
    const acts = el('div', 'wl-acts');
    if (st === 'running') { host.append(el('p', 'wl-dim', T('running')), el('div', 'wl-bar')); return; }
    if (st === 'need_year') {                      // the one thing the game may ask: nobody ever said when the story is
      const f = el('label', 'wl-date', T('year_ask')), i = el('input'); i.type = 'number'; i.inputMode = 'numeric'; i.placeholder = '1900';
      const go = btn('primary', T('go'), (b) => { if (i.value) act(b, '/build', { year: Number(i.value) }); else i.focus(); });
      i.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) go.click(); });
      f.appendChild(i); host.append(f, el('p', 'wl-dim', T('year_note')));
      acts.append(go, btn('ghost', T('no'), (b) => act(b, '/act', { act: 'no' })));
    } else if (st === 'failed') {
      host.appendChild(el('p', '', T('failed', { why: s.job.why || '' })));
      acts.append(btn('primary', T('retry'), (b) => act(b, '/build', {})), btn('ghost', T('no'), (b) => act(b, '/act', { act: 'no' })));
    } else if (dr) {
      if (s.day1 && s.day1.text) host.appendChild(dayRow(s, dr));
      host.appendChild(el('p', 'wl-dim', T('found', { from: dr.rows.length ? dr.rows[0].when : '', to: dr.rows.length ? dr.rows[dr.rows.length - 1].when : '' })));
      host.appendChild(el('p', '', T('count', { n: dr.events, near: dr.near })));
      if (open) {
        host.appendChild(el('p', 'wl-dim', T('each_note')));
        const list = el('div', 'wl-list');
        dr.rows.forEach((e) => { const r = rowOf(e, true), a = link(e.link); if (a) r.m.appendChild(a); list.appendChild(r.d); });
        if (dr.period.length) { list.appendChild(el('b', 'wl-h', T('period'))); dr.period.forEach((x) => list.appendChild(el('p', 'wl-dim', x))); }
        host.appendChild(list);
      } else {
        const ul = el('ul', 'wl-top');
        const near = dr.rows.filter((e) => e.near), top = (near.length ? near : dr.rows).slice(0, 4);
        top.forEach((e) => ul.appendChild(el('li', '', e.when + ' · ' + e.what)));
        host.appendChild(ul);
      }
      if (dr.gaps.length) { const g = el('div', 'wl-gaps'); g.append(el('div', '', T('gaps', { what: dr.gaps.join(' · ') })), el('div', 'wl-dim', T('gaps_note'))); host.appendChild(g); }
      acts.append(btn('primary', T('use'), (b) => act(b, '/act', { act: 'lay', key: dr.key, skip: [...off] }, () => { opt.toast(T('laid')); opt.onChanged(); })),
        btn('', T(open ? 'fold' : 'each'), () => { open = !open; paintCard(s); }),
        btn('ghost', T('no'), (b) => act(b, '/act', { act: 'drop', key: dr.key })));
    } else {
      host.append(el('p', '', T('offer')), el('p', 'wl-dim', T('offer_note')));
      acts.append(btn('primary', T('go'), (b) => act(b, '/build', {})), btn('ghost', T('no'), (b) => act(b, '/act', { act: 'no' })));
    }
    host.appendChild(acts);
  }

  function paintTab(s) {
    const tab = $('#wm2-tab-world'), host = $('#wm2-pane-world'); if (!tab || !host) return;
    tab.hidden = !s.has;
    if (!s.has) { if (tab.classList.contains('active')) $('#wm2-tab-done').click(); return; }
    if (host.hidden) return;
    host.textContent = '';
    host.appendChild(el('p', 'wl-dim', T('about')));
    if (s.asleep) host.appendChild(el('p', 'wl-gaps', T('asleep')));
    s.rows.forEach((e) => {
      const st = e.status || 'plan', r = rowOf(e);
      if (st === 'altered' && e.result) r.m.appendChild(el('div', 'wl-new', e.result));
      if (e.why && st !== 'happened') r.m.appendChild(el('div', 'wl-dim', e.why));
      const foot = el('div', 'wl-foot'), a = link(e.src && e.src.link);
      foot.appendChild(el('span', 'wl-st ' + st, T('st_' + st)));
      if (e.unread) foot.appendChild(el('span', 'wl-st unread', T('unread')));
      if (a) foot.appendChild(a);
      if (st === 'plan' || st === 'undecided') foot.appendChild(btn('ghost wl-rm', T('remove'), () => {
        foot.textContent = '';
        foot.append(el('span', '', T('remove_ask')), btn('danger', T('yes'), (b) => act(b, '/act', { act: 'remove', id: e.id })), btn('ghost', T('keep'), refresh));
      }));
      r.m.appendChild(foot);
      host.appendChild(r.d);
    });
    host.appendChild(el('p', 'wl-gaps', T('more')));
  }

  async function refresh() {
    clearTimeout(timer);
    const n = ++seq, r = await ask('');
    if (n !== seq) return;                       // a later call is on its way
    if (r.ok) {
      const ran = running;
      paintCard(r.data); paintTab(r.data);
      if (ran && !running) opt.onChanged();      // found or not, the search may have set the calendar the side panel shows
    }
    if (running) timer = setTimeout(refresh, 4000);
  }

  window.PPWorldline = { mount(o) { opt = Object.assign(opt, o || {}); refresh(); }, refresh };
})();
