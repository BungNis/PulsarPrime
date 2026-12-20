/* storybook.js — BOOK BK1 (10-22) · the Wingman's 📖 story book: one window over the whole save
   (docs/plans/แผนสมุดเรื่อง + ห้องส่งงานข้ามกัน (BOOK).md). เจ้านาย: "ผู้ใช้งานไม่รู้ว่าขาดอะไรบ้างในระหว่างสร้าง …
   สร้างหน้าต่างซ้อนขึ้นมาในวิงแมน … เมื่อคลิกนอกหน้าต่างจะทำให้หน้าต่างซ้อนปิดลง".
   Read-only except the world book (edit · remove through POST /lore, as the side panel did). Every gap carries a
   "let Wingman fill it" button that the page (wingman.js) turns into a send in the right room.
   Data: GET /book (book.py) + /lore · a person's card = GET /sheet (the same reader as the Stats tab).
   PPStoryBook.mount({call, onFill, onChanged}) once · open(view) · refresh() · isOpen(). */
(function () {
  'use strict';
  const T = (k, v) => I18N.t(k, v);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[m]));
  const loc = (v) => v == null ? '' : (typeof v === 'object' && !Array.isArray(v) ? (v[I18N.lang] || v.th || v.en || '') : String(v));
  const ROOMS = ['world', 'pc', 'npc', 'plot'];
  let O = null, back = null, nav = null, doc = null, qIn = null, announcer = null, searchTimer;
  let D = null, LORE = null, cur = 'missing', lastFocus = null, fills = [], loading = null, seq = 0;

  // ---------- frame ----------
  function build() {
    back = document.createElement('div');
    back.className = 'sb-back'; back.hidden = true; back.id = 'sb-back';
    back.innerHTML = `<div class="sb-win" role="dialog" aria-modal="true" aria-labelledby="sb-title">
      <div class="sb-head"><div class="sb-title" id="sb-title"></div>
        <div class="sb-searchbox">
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/></svg>
          <input class="sb-search" id="sb-q" type="search" autocomplete="off" aria-controls="sb-doc">
        </div>
        <button class="sb-x" id="sb-x" type="button">✕</button></div>
      <div class="sb-body">
        <div class="sb-contents"><div class="sb-contents-title" id="sb-contents-title"></div><nav class="sb-nav" id="sb-nav" aria-labelledby="sb-contents-title"></nav></div>
        <article class="sb-doc" id="sb-doc" tabindex="-1"></article>
      </div><span class="sb-announcer" role="status" aria-live="polite"></span></div>`;
    document.body.appendChild(back);
    nav = back.querySelector('#sb-nav'); doc = back.querySelector('#sb-doc'); qIn = back.querySelector('#sb-q');
    announcer = back.querySelector('.sb-announcer');
    back.querySelector('#sb-contents-title').textContent = T('sb.contents');
    qIn.placeholder = T('sb.search_ph');
    qIn.setAttribute('aria-label', T('sb.search_label'));
    const x = back.querySelector('#sb-x'); x.title = T('common.close'); x.setAttribute('aria-label', T('common.close'));
    x.addEventListener('click', close);
    back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });       // คลิกนอกหน้าต่าง = ปิด
    document.addEventListener('keydown', dialogKeys);
    document.addEventListener('focusin', (e) => {
      if (isOpen() && !back.contains(e.target)) qIn.focus();
    });
    nav.addEventListener('click', (e) => {
      const b = e.target.closest('[data-v]');
      if (b) { clearSearch(); go(b.dataset.v, null, false, true); }
    });
    doc.addEventListener('click', onDocClick);
    const queueSearch = () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => search(qIn.value), 150);
    };
    qIn.addEventListener('input', (e) => { if (!e.isComposing) queueSearch(); });
    qIn.addEventListener('compositionend', queueSearch);
  }

  function dialogKeys(event) {
    if (!isOpen()) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
      return;
    }
    if (event.key !== 'Tab') return;
    const tabs = [...back.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], summary, [tabindex="0"]')]
      .filter((el) => el.tabIndex >= 0 && el.getClientRects().length);
    const first = tabs[0], last = tabs[tabs.length - 1];
    if (!back.contains(document.activeElement) ||
        (!event.shiftKey && document.activeElement === last) ||
        (event.shiftKey && document.activeElement === first)) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    }
  }

  function clearSearch() {
    clearTimeout(searchTimer);
    qIn.value = '';
    announcer.textContent = '';
  }

  function mount(opts) { O = opts; if (!back) build(); }
  function isOpen() { return !!back && !back.hidden; }

  async function open(view) {
    if (!back) return;
    if (!isOpen()) lastFocus = document.activeElement;
    clearSearch();
    if (view) cur = view;
    back.hidden = false;
    document.body.classList.add('sb-open');
    doc.innerHTML = '<div class="sb-empty"><span class="ldr"></span></div>';
    const mine = seq;
    qIn.focus();
    await load();
    if (seq === mine) go(cur);                  // the author already clicked somewhere while it loaded → leave that view
  }
  function close() {
    if (!back || back.hidden) return;
    clearSearch();
    seq++;
    back.hidden = true;
    document.body.classList.remove('sb-open');
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }
  async function refresh() {
    if (!isOpen()) return;
    const top = doc.scrollTop;
    await load();
    if (doc.querySelector('.sb-form')) { paintNav(cur); return; }   // never redraw over an edit the author is typing
    if (qIn.value.trim()) search(qIn.value); else go(cur, null, true);
    doc.scrollTop = top;
  }

  async function load() {
    if (loading) return loading;
    loading = (async () => {
      const [b, l] = await Promise.all([O.call('/book'), O.call('/lore')]);
      D = b.ok ? b.data : null;
      LORE = l.ok ? l.data : { entries: {}, topics: [] };
      back.querySelector('#sb-title').innerHTML = `<span>${esc(T('sb.title'))}</span>` + (D ? `<small>${esc(D.title)}</small>` : '');
    })();
    try { await loading; } finally { loading = null; }
  }

  // ---------- helpers ----------
  const roomName = (r) => T('sb.room_' + r);
  function reading(text) {
    return `<div class="sb-reading">${String(text || '').split(/\r?\n[ \t]*\r?\n/).filter((p) => p.trim())
      .map((p) => `<p>${esc(p)}</p>`).join('')}</div>`;
  }
  function fillBtn(m) {
    fills.push(m);
    return `<button class="sb-fill" type="button" data-fill="${fills.length - 1}">${esc(T('sb.fill', { room: roomName(m.room) }))}</button>`;
  }
  const placeOf = () => { const o = {}; ((D && D.places) || []).forEach((p) => { o[p.id] = p; }); return o; };
  const pname = (id) => { const p = placeOf()[id]; return (p && p.name) || id || ''; };
  const personName = (id) => { const p = ((D && D.people) || []).find((x) => x.id === id); return p ? p.name : id; };
  const catalogIds = () => { const s = new Set(); Object.values((D && D.catalog) || {}).forEach((rows) => rows.forEach((i) => s.add(i.id))); return s; };
  const topicName = (t) => { const x = (LORE.topics || []).find((y) => y.id === t); return x ? (I18N.lang === 'en' ? x.en : x.th) : t; };
  function byTopic() {
    const o = {};
    const known = new Set((LORE.topics || []).map((t) => t.id));    // an unknown topic is filed under "other" (lore.counts)
    Object.entries(LORE.entries || {}).forEach(([id, e]) => { const t = known.has(e.topic) ? e.topic : 'other'; (o[t] = o[t] || []).push([id, e]); });
    return o;
  }
  const loreOrder = () => (LORE.topics || []).map((t) => t.id);
  const chip = (t, cls) => `<span class="sb-chip${cls ? ' ' + cls : ''}">${esc(t)}</span>`;
  const urgent = () => ((D && D.missing) || []).filter((m) => m.level !== 'gray').length;

  // ---------- nav ----------
  function paintNav(v) {
    if (!D) { nav.innerHTML = ''; return; }
    const bt = byTopic();
    const need = {};
    (D.missing || []).forEach((m) => { if (m.who) need[m.who] = (m.rows || []).length; });
    const pcGaps = (D.missing || []).filter((m) => m.room === 'pc' && m.level !== 'gray').length;
    const items = [
      [null, [{ v: 'missing', t: T('sb.nav_missing'), n: urgent(), miss: true },
        { v: 'mk', t: T('sb.nav_marks') }]],                // MKUL MK4b · every mark + unlock, played
      [T('sb.g_world'), [{ v: 'overview', t: T('sb.nav_overview') },
        { v: 'lore', t: T('sb.nav_lore'), n: Object.keys(LORE.entries || {}).length },
        ...loreOrder().filter((t) => bt[t]).map((t) => ({ v: 'lore:' + t, t: topicName(t), n: bt[t].length, sub: true })),
        { v: 'map', t: T('sb.nav_map'), n: D.places.length },
        { v: 'factions', t: T('sb.nav_factions'), n: D.factions.length },
        { v: 'items', t: T('sb.nav_items') },
        { v: 'races', t: T('sb.nav_races') }]],
      [T('sb.g_people'), (D.people || []).map((p) => ({ v: 'ch:' + p.id, t: p.name + (p.dead ? ' †' : ''),
        warn: p.kind === 'pc' ? pcGaps : (need[p.id] || 0) }))],
      [T('sb.g_plot'), [{ v: 'plot', t: T('sb.nav_plot') }]],
    ];
    const top = nav.scrollTop, left = nav.scrollLeft;
    const focusedView = nav.contains(document.activeElement) ? document.activeElement.dataset.v : null;
    nav.innerHTML = items.map(([g, list]) => (g ? `<div class="sb-ngroup">${esc(g)}</div>` : '') + list.map((i) =>
      `<button type="button" class="sb-nitem${i.sub ? ' sub' : ''}${i.miss ? ' miss' : ''}${v === i.v ? ' on' : ''}" data-v="${esc(i.v)}"${v === i.v ? ' aria-current="true"' : ''}>${esc(i.t)}` +
      (i.warn ? `<span class="warn">⚠ ${i.warn}</span>` : (i.n != null ? `<span class="n">${i.n}</span>` : '')) + '</button>').join('')).join('');
    nav.scrollTop = top;
    nav.scrollLeft = left;
    if (focusedView) nav.querySelector(`[data-v="${CSS.escape(focusedView)}"]`)?.focus({ preventScroll: true });
    nav.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  // ---------- views ----------
  const V = {};
  V.missing = () => {
    const rows = D.missing || [];
    if (!rows.length) return `<h1>${esc(T('sb.nav_missing'))}</h1><div class="sb-empty">${esc(T('sb.missing_none'))}</div>`;
    return `<h1>${esc(T('sb.nav_missing'))}</h1><p class="sb-lead">${esc(T('sb.missing_lead'))}</p>` + rows.map((m) =>
      `<div class="sb-mrow"><span class="sb-lv ${m.level}"></span><span class="sb-mlabel">${m.who ? `<a href="#" data-v="ch:${esc(m.who)}">${esc(loc(m.label))}</a>` : esc(loc(m.label))}</span>` +
      `<span class="sb-room">${esc(roomName(m.room))}</span>${fillBtn(m)}</div>`).join('');
  };

  V.overview = () => {
    const ov = ((D.gate.completeness || []).find((g) => g.id === 'overview') || { items: [] }).items;
    const op = D.opening || {}, cal = D.calendar || {};
    const when = op.when ? Object.entries(op.when).map(([k, v]) => k + ' ' + v).join(' · ') : '';
    const counts = [[T('sb.nav_lore'), Object.keys(LORE.entries || {}).length], [T('sb.nav_map'), D.places.length],
      [T('sb.routes'), D.routes.length], [T('sb.nav_factions'), D.factions.length],
      [T('sb.items_n'), Object.values(D.catalog).reduce((n, r) => n + r.length, 0)], [T('sb.g_people'), D.people.length],
      [T('sb.jobs'), D.jobs.length]];
    return `<h1>${esc((D.meta && D.meta.title) || D.title)}</h1><p class="sb-lead">${esc(T('sb.overview_lead'))}</p>
      <table class="sb-tbl"><tbody>${ov.map((i) => `<tr><th>${esc(loc(i.label))}</th><td>${esc(i.summary || '—')}</td></tr>`).join('')}</tbody></table>
      <h2>${esc(T('sb.start'))}</h2>` + (op.place || op.text
        ? `<table class="sb-tbl"><tbody><tr><th>${esc(T('sb.start_place'))}</th><td>${esc(pname(op.place))}</td></tr>` +
          (when ? `<tr><th>${esc(T('sb.start_when'))}</th><td>${esc(when)}</td></tr>` : '') + `</tbody></table>` +
          (op.text ? `<div class="sb-art">${reading(op.text)}</div>` : '')
        : `<div class="sb-note warn">${esc(T('sb.start_none'))} ${fillBtn({ room: 'world', skill: 'opening', label: { th: 'จุดเริ่มเรื่อง', en: 'the opening' } })}</div>`) +
      (cal.months ? `<h2>${esc(T('sb.calendar'))}</h2><p>${esc((cal.months || []).map((m) => m.name || m).join(' · '))}</p>` +
        ((cal.week || []).length ? `<p class="sb-muted">${esc((cal.week || []).map((w) => w.name || w).join(' · '))}</p>` : '') : '') +
      `<h2>${esc(T('sb.has_now'))}</h2><div class="sb-grid">` +
      counts.map(([k, v]) => `<div class="sb-kv"><div class="k">${esc(k)}</div><div class="v">${v}</div></div>`).join('') + '</div>';
  };

  function loreSection(t, rows, cat) {
    return `<h2 id="sb-lt-${esc(t)}">${esc(topicName(t))}<span class="n">${esc(T('sb.n_entries', { n: rows.length }))}</span></h2>` +
      rows.map(([id, e]) => `<div class="sb-art" id="sb-le-${esc(id)}" data-eid="${esc(id)}"><h3>${esc(e.title || id)}</h3><div class="sb-meta">` +
        (e.core ? chip(T('wm2.book_core'), 'core') : '') + (cat.has(id) ? chip('🎒 ' + T('sb.in_catalog'), 'link') : '') +
        chip(T(e.by === 'author' ? 'wm2.book_by_author' : 'wm2.book_by_wingman')) +
        `<span class="sb-acts"><button type="button" class="sb-mini" data-edit="${esc(id)}">${esc(T('wm2.book_edit'))}</button>` +
        `<button type="button" class="sb-mini danger" data-remove="${esc(id)}">${esc(T('wm2.book_remove'))}</button></span>` +
        `</div>${reading(e.text)}</div>`).join('');
  }
  V.lore = (t) => {
    const bt = byTopic(), tops = loreOrder().filter((x) => bt[x]), n = Object.keys(LORE.entries || {}).length;
    if (!n) return `<h1>${esc(T('sb.nav_lore'))}</h1><div class="sb-empty">${esc(T('wm2.book_empty'))}</div>`;
    const cat = catalogIds();
    const other = (bt.other || []).length;
    return `<h1>${esc(T('sb.nav_lore'))}</h1><p class="sb-lead">${esc(T('sb.lore_lead', { n, k: tops.length }))}</p>` +
      (other >= 10 ? `<div class="sb-note">${esc(T('sb.lore_sort_note', { n: other }))} ${fillBtn({ room: 'world', skill: 'lore_sort', label: { th: 'หมวดสมุดโลก', en: 'the world-book topics' } })}</div>` : '') +
      `<div class="sb-toc">${tops.map((x) => `<a href="#" data-v="lore:${esc(x)}">${esc(topicName(x))} · ${bt[x].length}</a>`).join('')}</div>` +
      (t && bt[t] ? loreSection(t, bt[t], cat) : tops.map((x) => loreSection(x, bt[x], cat)).join(''));
  };

  V.map = () => {
    if (!D.places.length) return `<h1>${esc(T('sb.nav_map'))}</h1><div class="sb-note warn">${esc(T('sb.map_none'))} ${fillBtn({ room: 'world', skill: 'map', label: { th: 'แผนที่', en: 'the map' } })}</div>`;
    const P = placeOf(), kids = {};
    D.places.forEach((p) => { const k = p.parent && P[p.parent] ? p.parent : ''; (kids[k] = kids[k] || []).push(p); });
    const node = (p, open) => {
      const k = kids[p.id] || [];
      return `<details class="${k.length ? '' : 'leaf'}"${open ? ' open' : ''} id="sb-pl-${esc(p.id)}"><summary><span class="pl">${esc(p.name || p.id)}</span>` +
        (p.layer_name ? chip(p.layer_name) : '') + (k.length ? chip(T('sb.inside', { n: k.length })) : '') +
        (p.owner ? chip(T('sb.owner', { who: personName(p.owner) }), 'link') : '') + (p.id === D.pc_home ? chip('★ ' + T('sb.pc_home'), 'link') : '') + '</summary>' +
        (p.about || (p.can || []).length ? `<div class="ab">${p.about ? reading(p.about) : ''}${(p.can || []).length ? `<div class="sb-meta">${p.can.map((c) => chip(c)).join('')}</div>` : ''}</div>` : '') +
        k.map((c) => node(c, false)).join('') + '</details>';
    };
    return `<h1>${esc(T('sb.nav_map'))}</h1><p class="sb-lead">${esc(T('sb.map_lead', { n: D.places.length }))}</p><div class="sb-tree">${(kids[''] || []).map((r) => node(r, true)).join('')}</div>` +
      (D.routes.length ? `<h2>${esc(T('sb.routes'))}<span class="n">${D.routes.length}</span></h2><div class="sb-scrollx"><table class="sb-tbl"><thead><tr><th>${esc(T('sb.r_from'))}</th><th>${esc(T('sb.r_to'))}</th><th>${esc(T('sb.r_dist'))}</th><th>${esc(T('sb.r_way'))}</th></tr></thead><tbody>` +
        D.routes.map((r) => `<tr><td>${esc(pname(r.a))}</td><td>${esc(pname(r.b))}</td><td>${esc(r.dist || '')}</td><td>${esc(r.way || '')}${r.hidden ? ' · ' + esc(T('sb.hidden')) : ''}</td></tr>`).join('') + '</tbody></table></div>' : '');
  };

  V.factions = () => {
    const fname = (id) => (D.factions.find((x) => x.id === id) || {}).name || id;
    return `<h1>${esc(T('sb.nav_factions'))}</h1>` + (D.factions.length ? D.factions.map((f) =>
      `<div class="sb-card" id="sb-fa-${esc(f.id)}"><h3>${esc(f.name || f.id)}</h3>${f.kind ? `<div class="sb-meta">${chip(f.kind)}</div>` : ''}${f.about ? reading(f.about) : ''}` +
      ((f.ranks || []).length ? `<div class="sb-ranks"><b>${esc(T('sb.ranks'))}</b>${f.ranks.map((r) => `<span>${esc(r)}</span>`).join('<i>›</i>')}</div>` : '') +
      (Object.keys(f.relations || {}).length ? `<div class="sb-meta">${Object.entries(f.relations).map(([k, v]) => chip(T('sb.rel_with', { who: fname(k) }) + ' ' + (v > 0 ? '+' : '') + v)).join('')}</div>` : '') + '</div>').join('')
      : `<div class="sb-empty">${esc(T('sb.factions_none'))}</div>`) +
      (D.jobs.length ? `<h2>${esc(T('sb.jobs'))}<span class="n">${D.jobs.length}</span></h2>` + D.jobs.map((j) =>
        `<div class="sb-kvline"><b>${esc(j.name || j.id)}</b>${((j.parts || {}).workplace) ? ' · ' + esc(pname(j.parts.workplace)) : ''}${((j.parts || {}).pattern) ? ' · ' + esc(j.parts.pattern) : ''}</div>`).join('') : '');
  };

  V.items = () => {
    const units = D.currency || [];
    const lore = LORE.entries || {};
    const cats = Object.entries(D.catalog || {});
    return `<h1>${esc(T('sb.nav_items'))}</h1><p class="sb-lead">${esc(T('sb.items_lead'))}</p><h2>${esc(T('sb.money'))}</h2>` +
      (units.length ? `<table class="sb-tbl"><thead><tr><th>${esc(T('sb.unit'))}</th><th>${esc(T('sb.worth'))}</th></tr></thead><tbody>` +
        units.map((u) => `<tr><td>${esc(u.th || u.id)}</td><td>${esc(u.v)} ${esc((units.find((x) => +x.v === 1) || {}).th || '')}</td></tr>`).join('') + '</tbody></table>'
        : `<div class="sb-note warn">${esc(T('sb.money_none'))} ${fillBtn({ room: 'world', skill: 'economy', label: { th: 'เงินของโลก', en: 'the money' } })}</div>`) +
      (cats.length ? cats.map(([cat, rows]) => `<h2>${esc(T('sb.cat_' + cat) === 'sb.cat_' + cat ? cat : T('sb.cat_' + cat))}<span class="n">${rows.length}</span></h2>` +
        `<div class="sb-scrollx"><table class="sb-tbl"><thead><tr><th>${esc(T('sb.i_name'))}</th><th>${esc(T('sb.i_price'))}</th><th>${esc(T('sb.i_kg'))}</th><th>${esc(T('sb.i_tags'))}</th></tr></thead><tbody>` +
        rows.map((i) => `<tr><td><b>${esc(i.name || i.id)}</b>${lore[i.id] ? ' ' + chip(T('sb.in_lore'), 'link') : ''}</td><td>${esc(i.price_tier || i.price || '')}</td>` +
          `<td>${i.kg != null ? esc(i.kg) : ''}</td><td>${(i.tags || []).concat((i.slots || []).length ? [T('sb.wear_at', { at: i.slots.join('/') })] : []).map(esc).join(' · ')}</td></tr>`).join('') + '</tbody></table></div>').join('')
        : `<div class="sb-note">${esc(T('sb.items_none'))} ${fillBtn({ room: 'world', skill: 'items', label: { th: 'ของในโลก', en: 'the items' } })}</div>`);
  };

  V.races = () => {
    const r = Object.entries(D.races || {});
    return `<h1>${esc(T('sb.nav_races'))}</h1><p class="sb-lead">${esc(T('sb.races_lead'))}</p>` + (r.length ? r.map(([id, x]) =>
      `<div class="sb-card"><h3>${esc(x.name || id)}</h3><div class="sb-meta">${chip(T('sb.body_as', { b: x.body_as || '—' }))}</div>${x.about ? reading(x.about) : ''}${x.why ? `<p class="sb-muted">${esc(x.why)}</p>` : ''}</div>`).join('')
      : `<div class="sb-empty">${esc(T('sb.races_none'))}</div>`);
  };

  // a person: GET /sheet (the Stats tab's data) laid out as a card
  // MKUL MK4b · ป้าย + ปลดล็อก: each one in plain words — when it really comes on (the machine played it), what it does, what
  // is wrong with it — and a press that sends the fix to the Wingman room that owns it
  async function marksPane() {
    const res = await O.call('/book/marks');
    if (window.PPRepair) await PPRepair.load();                 // FB9 F2 · which marks the machine cannot read
    if (cur !== 'mk') return null;
    if (!res.ok) return `<div class="sb-empty">${esc(T('sb.load_failed'))}</div>`;
    const ppl = res.data.people || [];
    const np = res.data.now_possible || [];
    let h = `<h1>${esc(T('sb.nav_marks'))}</h1><p class="sb-lead">${esc(T('sb.marks_lead'))}</p>`;
    if (np.length) h += `<div class="sb-mknote">✨ ${esc(T('sb.marks_now_ok'))}<ul>` + np.map((r) => `<li>${esc(r.want)} <span class="sb-muted">(${esc(r.path)}${r.kind ? ' ' + esc(r.kind) : ''})</span></li>`).join('') + '</ul></div>';
    if (!ppl.length) return h + `<div class="sb-empty">${esc(T('sb.marks_none'))}</div>`;
    const row = (p, r, kind) => {
      const fix = JSON.stringify({ room: p.room, who: p.who, skill: kind === 'mark' ? 'mark' : 'unlock',
        label: T(kind === 'mark' ? 'sb.marks_fix_mark' : 'sb.marks_fix_unlock', { name: r.name, why: (r.warn || []).join(' · ') }) });
      return `<div class="sb-mk${(r.warn || []).length ? ' warn' : ''}"><div class="sb-mkh"><b>${esc(r.name)}</b><span class="sb-muted">[${esc(r.id)}]</span>` +
        (r.on ? chip(T('sb.marks_on'), 'on') : '') + (r.group ? chip(T('sb.marks_group', { g: r.group })) : '') + '</div>' +
        `<div class="sb-mkline"><span class="sb-k">${esc(T('sb.marks_when'))}</span>${esc(r.when_short || r.when)}` +
          (r.progress ? ` <span class="sb-muted">— ${esc(r.progress)}</span>` : '') + `</div>` +
        (r.sim ? `<div class="sb-mkline"><span class="sb-k">🧪</span>${esc(r.sim)}</div>` : '') +
        (((r.then_short || r.then) || []).length ? `<div class="sb-mkline"><span class="sb-k">${esc(T('sb.marks_then'))}</span>${esc(((r.then_short || r.then) || []).join(' · '))}</div>` : '') +
        (r.frame ? `<div class="sb-mkline"><span class="sb-k">frame</span>${esc(r.frame)}</div>` : '') +
        (r.text ? `<div class="sb-mkline"><span class="sb-k">${esc(T('sb.marks_text'))}</span>${esc(r.text)}</div>` : '') +
        (r.undo ? `<div class="sb-mkline"><span class="sb-k">${esc(T('sb.marks_undo'))}</span>${esc(r.undo)}</div>` : '') +
        (r.warn || []).map((w) => `<div class="sb-mkwarn">⚠️ ${esc(w)}</div>`).join('') +
        (window.PPRepair ? PPRepair.ofMark(p.who, kind === 'mark' ? 'marks' : 'unlocks', r.id).map(PPRepair.html).join('') : '') +
        `<div class="sb-mkf"><button type="button" class="sb-fill" data-fillmk="${esc(fix)}">${esc(T('sb.marks_fix_btn'))}</button></div></div>`;
    };
    return h + ppl.map((p) => `<section class="sb-chsec"><h2>${esc(p.name)}<span class="n">${p.marks.length + p.unlocks.length}</span></h2>` +
      (p.plan ? `<div class="sb-mk"><div class="sb-mkh"><b>🎯 ${esc(T('sb.marks_plan'))}: ${esc(p.plan.title)}</b>` +
        `<span class="sb-muted">${esc((p.plan.step || 0) + 1)}/${esc(p.plan.n)}</span></div>` +
        `<div class="sb-mkline"><span class="sb-k">${esc(T('sb.marks_plan_now'))}</span>${esc(p.plan.now || '')}</div>` +
        (p.plan.steps || []).map((s, i) => `<div class="sb-mkline"><span class="sb-k">${i + 1}</span>${esc(s)}${i === p.plan.step ? ' ✓' : ''}</div>`).join('') + '</div>' : '') +
      (p.marks.length ? `<h3>${esc(T('sb.marks_marks'))}</h3>` + p.marks.map((r) => row(p, r, 'mark')).join('') : '') +
      (p.unlocks.length ? `<h3>${esc(T('sb.marks_unlocks'))}</h3>` + p.unlocks.map((r) => row(p, r, 'unlock')).join('') : '') + '</section>').join('');
  }

  // PCARD (10-23) · the card itself is personcard.js — the play window draws the same one
  let card = null;
  async function person(who) {
    const res = await O.call('/sheet?who=' + encodeURIComponent(who));
    if (cur !== 'ch:' + who) return null;
    if (!res.ok || !res.data.sections) { card = null; return `<div class="sb-empty">${esc(T('sb.sheet_failed'))}</div>`; }
    card = res.data;
    const gap = (D.missing || []).filter((m) => (who === 'pc' ? m.room === 'pc' && m.level !== 'gray' : m.who === who));
    const ros = ((D.roster || []).find((p) => p.id === who)) || null;
    return PPCard.html(card, { gaps: gap, roster: ros, fill: 'room' });
  }

  V.plot = () => {
    const p = D.plot || {}, arcs = Object.entries(p.arcs || {}).sort((a, b) => (a[1].order || 0) - (b[1].order || 0));
    if (!p.premise && !arcs.length) return `<h1>${esc(T('sb.nav_plot'))}</h1><div class="sb-note warn">${esc(T('sb.plot_none'))} ${fillBtn({ room: 'plot', label: { th: 'พรีมิสและภาคแรก', en: 'a premise and a first arc' } })}</div>`;
    const beats = Object.values(p.beats || {});
    return `<h1>${esc(T('sb.nav_plot'))}</h1>` + (p.premise ? `<h2>${esc(T('sb.premise'))}</h2>${reading(p.premise)}` : '') +
      arcs.map(([aid, a]) => {
        const bs = beats.filter((b) => b.arc === aid).sort((x, y) => ((x.when || {}).day || 0) - ((y.when || {}).day || 0));
        const rg = a.range || {};
        return `<div class="sb-arc"><h2>${esc(T('sb.arc_n', { n: a.order || '' }))}: ${esc(a.title || aid)}${rg.from_day ? `<span class="n">${esc(T('sb.days', { a: rg.from_day, b: rg.to_day }))}</span>` : ''}</h2>` +
          (a.fn ? `<p class="sb-muted">${esc(a.fn)}</p>` : '') + bs.map((b) => `<div class="sb-beat"><div class="sb-day">${esc(T('sb.day'))}<b>${(b.when || {}).day != null ? b.when.day : '—'}</b>${(b.when || {}).tol ? '±' + b.when.tol : ''}</div>` +
            `<div><div class="sb-meta">${chip(b.fn || '')}${chip(T(b.hard === 'lock' ? 'sb.must' : 'sb.flex'))}${chip(p.state[b.id] || T('sb.not_yet'))}</div>${b.what ? reading(b.what) : ''}${b.effect ? `<div class="sb-muted">→ ${esc(b.effect)}</div>` : ''}</div></div>`).join('') + '</div>';
      }).join('');
  };

  // ---------- routing + search ----------
  async function go(v, anchor, keep, focus) {
    cur = v || 'missing'; fills = [];
    const revision = ++seq;
    paintNav(cur);
    if (!D) {
      doc.innerHTML = `<div class="sb-empty">${esc(T('sb.load_failed'))}</div>`;
      if (focus) doc.focus();
      return;
    }
    const [k, arg] = cur.split(/:(.*)/s);
    if (k === 'ch') {
      if (!keep) doc.innerHTML = '<div class="sb-empty"><span class="ldr"></span></div>';
      const html = await person(arg);
      if (html == null || revision !== seq) return;
      doc.innerHTML = html;
      if (card) PPCard.mount(doc, card, { onFill: (m) => { close(); O.onFill(m); } });
    } else if (k === 'mk') {
      if (!keep) doc.innerHTML = '<div class="sb-empty"><span class="ldr"></span></div>';
      const html = await marksPane();
      if (html == null || revision !== seq) return;
      doc.innerHTML = html;
      if (window.PPRepair) PPRepair.bind(doc, () => go(cur, null, true));
    } else doc.innerHTML = (V[k] || V.missing)(arg);
    doc.querySelectorAll('table.sb-tbl').forEach((table) => {
      let region = table.parentElement;
      if (!region.classList.contains('sb-scrollx')) {
        region = document.createElement('div');
        region.className = 'sb-scrollx';
        table.before(region);
        region.appendChild(table);
      }
      region.tabIndex = 0;
      region.setAttribute('role', 'region');
      const heading = region.previousElementSibling;
      const label = heading?.matches('h1, h2, h3') ? heading.textContent : '';
      region.setAttribute('aria-label', label || T('sb.table_label'));
    });
    if (!keep) doc.scrollTop = 0;
    const target = anchor ? doc.querySelector('#' + CSS.escape(anchor)) : null;
    if (target) {
      let parent = target;
      while (parent && parent !== doc) {
        if (parent.tagName === 'DETAILS') parent.open = true;
        parent = parent.parentElement;
      }
      target.scrollIntoView({ block: 'start' });
    }
    if (focus) {
      const destination = target?.querySelector('summary, h3') || target || doc.querySelector('h1, .sb-name') || doc;
      if (!destination.hasAttribute('tabindex') && destination.tagName !== 'SUMMARY') destination.tabIndex = -1;
      destination.focus({ preventScroll: true });
    }
  }

  function search(q) {
    seq++;
    q = q.trim().toLowerCase();
    if (!q) { announcer.textContent = ''; go(cur); return; }
    if (!D) return;
    fills = [];
    const hit = (s) => String(s || '').toLowerCase().indexOf(q) >= 0;
    const res = [];
    Object.entries(LORE.entries || {}).forEach(([id, e]) => { if (hit(e.title) || hit(e.text)) res.push([T('sb.nav_lore') + ' › ' + topicName(e.topic || 'other'), e.title || id, 'lore:' + (e.topic || 'other'), 'sb-le-' + id]); });
    D.places.forEach((p) => { if (hit(p.name) || hit(p.about)) res.push([T('sb.nav_map'), p.name || p.id, 'map', 'sb-pl-' + p.id]); });
    D.factions.forEach((f) => { if (hit(f.name) || hit(f.about)) res.push([T('sb.nav_factions'), f.name || f.id, 'factions', 'sb-fa-' + f.id]); });
    Object.values(D.catalog || {}).forEach((rows) => rows.forEach((i) => { if (hit(i.name) || hit(i.id)) res.push([T('sb.nav_items'), i.name || i.id, 'items']); }));
    (D.people || []).forEach((p) => { if (hit(p.name)) res.push([T('sb.g_people'), p.name, 'ch:' + p.id]); });
    (D.jobs || []).forEach((j) => { if (hit(j.name)) res.push([T('sb.jobs'), j.name, 'factions']); });
    paintNav('');
    announcer.textContent = T('sb.search_n', { n: res.length });
    const mark = (s) => { const t = String(s); const i = t.toLowerCase().indexOf(q); return i < 0 ? esc(t) : esc(t.slice(0, i)) + '<mark>' + esc(t.slice(i, i + q.length)) + '</mark>' + esc(t.slice(i + q.length)); };
    doc.innerHTML = `<h1>${esc(T('sb.search_title', { q }))}</h1><p class="sb-lead">${esc(T('sb.search_n', { n: res.length }))}</p>` + (res.length
      ? res.slice(0, 100).map((r) => `<button type="button" class="sb-mrow sb-hitrow" data-go="${esc(r[2])}" data-anchor="${esc(r[3] || '')}"><span class="sb-room">${esc(r[0])}</span><span class="sb-mlabel">${mark(r[1])}</span></button>`).join('')
      : `<div class="sb-empty">${esc(T('sb.search_none'))}</div>`);
    doc.scrollTop = 0;
  }

  // ---------- clicks inside the page ----------
  async function onDocClick(e) {
    const v = e.target.closest('[data-v]');
    if (v) { e.preventDefault(); clearSearch(); go(v.dataset.v, null, false, true); return; }
    const g = e.target.closest('[data-go]');
    if (g) { clearSearch(); go(g.dataset.go, g.dataset.anchor || null, false, true); return; }
    const f = e.target.closest('[data-fill]');
    if (f) { const m = fills[+f.dataset.fill]; if (m) { close(); O.onFill(m); } return; }
    const fm = e.target.closest('[data-fillmk]');
    if (fm) { let m = null; try { m = JSON.parse(fm.dataset.fillmk); } catch (_e) { /* bad json */ }
      if (m) { close(); O.onFill({ room: m.room, who: m.room === 'npc' ? m.who : null, skill: m.skill, label: { th: m.label, en: m.label } }); } return; }
    const fr = e.target.closest('[data-fillrow]');
    if (fr) { let m = null; try { m = JSON.parse(fr.dataset.fillrow); } catch (_e) { /* bad json */ }
      if (m) { close(); O.onFill({ room: 'npc', who: m.who, skill: m.skill, label: { th: m.label, en: m.label } }); } return; }
    const ed = e.target.closest('[data-edit]');
    if (ed) { editEntry(ed.dataset.edit, ed); return; }
    const rm = e.target.closest('[data-remove]');
    if (rm) removeEntry(rm.dataset.remove, rm);
  }

  // the world book's own edit / remove (POST /lore → a card confirmed as the author's: log + undo hold it)
  function editEntry(eid, trigger) {
    const box = doc.querySelector(`[data-eid="${CSS.escape(eid)}"]`);
    const e = (LORE.entries || {})[eid];
    if (!box || !e || box.querySelector('.sb-form')) return;
    const f = document.createElement('div'); f.className = 'sb-form';
    f.innerHTML = `<input class="sb-in" maxlength="120"><select class="sb-in"></select><textarea class="sb-in" rows="6" maxlength="2400"></textarea>` +
      `<label class="sb-check"><input type="checkbox"> <span></span></label><div class="sb-formbar"><button type="button" class="sb-fill sb-save"></button><button type="button" class="sb-mini sb-cancel"></button></div>`;
    const [ti, sel, tx] = f.querySelectorAll('.sb-in'), cb = f.querySelector('input[type=checkbox]');
    ti.value = e.title || ''; tx.value = e.text || ''; cb.checked = !!e.core;
    f.querySelector('.sb-check span').textContent = T('wm2.book_core_ask');
    (LORE.topics || []).forEach((t) => { const o = document.createElement('option'); o.value = t.id; o.textContent = topicName(t.id); o.selected = t.id === (e.topic || 'other'); sel.appendChild(o); });
    const sv = f.querySelector('.sb-save'), cc = f.querySelector('.sb-cancel');
    sv.textContent = T('common.save'); cc.textContent = T('common.cancel');
    cc.addEventListener('click', () => {
      f.remove();
      trigger.focus();
    });
    sv.addEventListener('click', async () => {
      if (!ti.value.trim() || !tx.value.trim()) { O.toast(T('wm2.book_need')); return; }
      sv.disabled = true;
      const res = await O.call('/lore', { id: eid, entry: { title: ti.value, text: tx.value, topic: sel.value, core: cb.checked } });
      sv.disabled = false;
      if (!res.ok) { O.toast(res.status === 409 ? T('wm2.err_turn') : T('wm2.book_failed', { error: res.error })); return; }
      O.toast(T('wm2.book_saved'));
      if (res.data.entries) LORE.entries = res.data.entries;
      O.onChanged();
      go(cur, 'sb-le-' + eid, true, true);
    });
    box.appendChild(f);
    ti.focus();
  }
  async function removeEntry(eid, btn) {
    const e = (LORE.entries || {})[eid];
    if (!e || !confirm(T('wm2.book_remove_ask', { title: e.title || eid }))) return;
    btn.disabled = true;
    const res = await O.call('/lore', { id: eid, entry: null });
    btn.disabled = false;
    if (!res.ok) { O.toast(res.status === 409 ? T('wm2.err_turn') : T('wm2.book_failed', { error: res.error })); return; }
    O.toast(T('wm2.book_removed'));
    if (res.data.entries) LORE.entries = res.data.entries;
    O.onChanged();
    go(cur, null, true);
  }

  // the side button's "ยังขาด n" — the same list the window opens on (one /book read, shared with an open window)
  async function peek() {
    if (!back) return 0;
    if (isOpen()) { await refresh(); return urgent(); }
    await load();
    return urgent();
  }

  window.PPStoryBook = { mount, open, close, refresh, isOpen, peek };
})();
