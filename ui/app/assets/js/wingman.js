/* ===== PulsarPrime — Wingman v2 (phase 8A) =====
   The co-builder page of a v2 save: wingman.html?id=<campaign>.
   Contract: docs/plans/v2 เฟส 8A · สัญญากลาง §10 (routes §7 · SSE §7.1 · card §3 · result §4 · gate §8 · job §9).
   Design the author approved: แผนปรับวิงแมน ข้อ 9 + 16.

   Layout: four rooms (world · pc · npc · plot) on one page. Left = the chat of the active room; right = the
   start gate, the completeness list and the change log. Every message runs one round of POST /send and the
   reply is an SSE stream: a work trail (think → skills → change cards) that folds itself away on `done`,
   leaving a one-line summary + the answer + the proposal bar.

   Rules this page keeps:
     · it never calls /api/campaigns/select — PPCampaign.bind(id) puts ?campaign= on every request
       (memory ui_test_hazard: a page that selects moves every other tab's campaign with it)
     · "written" is never taken on the Wingman's word: a confirmed card shows the read-back the SERVER made
       from the real file (read_back_ok), and "open the real thing" reads the file again (/readback)
     · a route that is not there yet (404 · 501) hides its part of the page; it never blanks the page */
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const T = (k, v) => I18N.t(k, v);
  const K = window.PPChatKit;
  const API = '/api/v2/wingman';
  const ROOMS = ['world', 'pc', 'npc', 'plot'];
  // WINGAGENT W4 (12-03 · G6) · a save flagged `wingagent` gets ONE room ('agent') with filter chips instead of the four
  const ALLR = ROOMS.concat(['agent']);

  const id = new URLSearchParams(location.search).get('id');
  if (!id) { location.replace('menu.html'); return; }
  PPCampaign.bind(id);   // ⚠️ the only way this page names its campaign — no select, ever

  const reduced = () => !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);

  // ---- tiny utils ----
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[m]));
  // Server text arrives either as a plain string or as {th, en}; the reader gets their own language.
  function loc(v) {
    if (v == null) return '';
    if (typeof v === 'object' && !Array.isArray(v)) return v[I18N.lang] || v.th || v.en || '';
    return String(v);
  }
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function lsGet(k) { try { return localStorage.getItem(k); } catch (_e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (_e) { /* private mode */ } }
  function lsDel(k) { try { localStorage.removeItem(k); } catch (_e) { /* private mode */ } }
  function hms(v) {
    if (!v) return '';
    if (/^\d\d:\d\d(:\d\d)?$/.test(String(v))) return String(v);
    const d = new Date(v);
    return isNaN(d) ? String(v) : d.toTimeString().slice(0, 8);
  }
  // A value for the diff: strings as they are, everything else as compact JSON.
  function show(v) {
    if (v === undefined || v === null) return '—';
    if (typeof v === 'string') return v === '' ? '""' : v;
    try { return JSON.stringify(v, null, 1).replace(/\n\s*/g, ' '); } catch (_e) { return String(v); }
  }

  let toastTimer;
  function toast(msg, ms) {
    const t = $('#toast'); if (!t) return;
    t.textContent = msg; t.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), ms || 2600);
  }

  // One fetch shape for every JSON route: never throws, says what happened. `status 0` = no answer at all.
  async function call(path, body) {
    const opts = body === undefined ? {} : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}),
    };
    try {
      const r = await fetch(API + path, opts);
      let d = null; try { d = await r.json(); } catch (_e) { /* non-JSON */ }
      const code = (d && (d.error_code || d.code)) || '';
      if (code === 'not_v2') notV2();
      return { ok: r.ok, status: r.status, data: d || {}, code, error: (d && d.error) || ('HTTP ' + r.status) };
    } catch (e) {
      return { ok: false, status: 0, data: {}, code: 'network', error: String(e && e.message || e) };
    }
  }
  const missing = (res) => res.status === 404 || res.status === 501 || res.status === 405;
  const q = (o) => '?' + Object.keys(o).map((k) => encodeURIComponent(k) + '=' + encodeURIComponent(o[k])).join('&');

  function notV2() {
    const n = $('#wm2-notice');
    if (!n || !n.hidden) return;
    n.innerHTML = esc(T('wm2.not_v2')) + ' <a href="edit.html?id=' + encodeURIComponent(id) + '">' + esc(T('wm2.not_v2_link')) + '</a>';
    n.hidden = false;
  }

  // ============================================================================
  //  STATE
  // ============================================================================
  const S = {
    room: 'world',
    cardOpen: {},                 // R2 · cards the author opened (the rest show one line)
    busy: false,
    gate: null,
    cards: {},                 // id → Card (latest known state)
    cardEls: {},               // id → [card elements] (a card can show in a replayed run and the pending block)
    skills: {},                // room → [skill] | null (route missing) — the / menu
    rooms: {},                 // room → { log: el, loaded: bool, runs: [run] }
    job: null,
    offers: {},                // id → offer (the latest status the page knows) — แผนวิงแมนคุยได้ K2
    offerRuns: {},             // id → the round that shows its save bar
    who: null,                 // 8D · the NPC room's selected person (sent as `who`) — null = someone new / the cast
    people: [],                // 8D · the NPC roster as /npcs last gave it
    agent: false,              // W4 · this save runs the tool agent (GET /thread said so)
    chip: 'all',               // W4 · the filter: all · world · pc · plot · npc:<id>
    chipTags: [],              // W4 · every tag a thread row carries (the person chips)
    legacy: {},                // W4 · room → the old room's rounds (read-only) once loaded
  };
  ALLR.forEach((r) => { S.rooms[r] = { log: null, loaded: false, runs: [], more: false, fromRun: null, older: null }; });

  // ============================================================================
  //  ROOMS
  // ============================================================================
  const logs = $('#wm2-logs');
  const scrollEl = $('#wm2-scroll');
  ALLR.forEach((r) => {
    const d = el('div', 'wm2-log chat-log'); d.dataset.room = r; d.hidden = true;
    logs.appendChild(d); S.rooms[r].log = d;
    // 10-18 older · "load the 100 rounds before" at the top of the room (the room opens on its newest 100 rounds)
    const b = el('button', 'btn load-older', T('common.load_older_rounds', { n: 100 }));
    b.type = 'button'; b.hidden = true;
    b.addEventListener('click', () => loadOlder(r));
    S.rooms[r].older = b;
  });

  // ---- SHAREKIT ① world lock (the world room · the agent's one room) ----
  const lockBox = $('#wm2-lock'), lockBtn = $('#wm2-lock-btn'), lockState = $('#wm2-lock-state');
  let lockInfo = null;
  function lockWhen(at) {
    const d = new Date(at || '');
    return isNaN(d) ? '' : d.toLocaleString(I18N.lang === 'th' ? 'th-TH' : 'en-GB', { dateStyle: 'short', timeStyle: 'short' });
  }
  function paintLock() {
    if (!lockBox) return;
    lockBox.hidden = !(S.agent || S.room === 'world');
    lockState.classList.toggle('on', !!lockInfo);
    lockState.textContent = lockInfo ? T('wm2.lock_on', { n: lockInfo.rounds || 0, when: lockWhen(lockInfo.at) }) : T('wm2.lock_off');
    $('#wm2-lock-label').textContent = T(lockInfo ? 'wm2.lock_again' : 'wm2.lock');
  }
  async function loadLock() {
    try {
      const r = await fetch('/api/campaigns/world-lock?name=' + encodeURIComponent(id));
      const d = await r.json();
      lockInfo = (r.ok && d && d.lock) || null;
    } catch (_e) { lockInfo = null; }
    paintLock();
  }
  if (lockBtn) lockBtn.addEventListener('click', async () => {
    if (lockInfo && !confirm(T('wm2.lock_replace_ask', { n: lockInfo.rounds || 0 }))) return;
    lockBtn.disabled = true;
    try {
      const r = await fetch('/api/campaigns/world-lock', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                          body: JSON.stringify({ name: id }) });
      const d = await r.json().catch(() => ({}));
      if (r.ok && d.lock) { lockInfo = d.lock; toast(T('wm2.lock_done')); }
      else toast(T(d.error === 'turn_in_flight' ? 'wm2.lock_busy' : 'wm2.lock_failed'));
    } catch (_e) { toast(T('wm2.lock_failed')); }
    lockBtn.disabled = false;
    paintLock();
  });

  function setRoom(r) {
    if (S.agent) r = 'agent';                    // W4 · one room — the chips filter it
    else if (ROOMS.indexOf(r) < 0) r = 'world';
    S.room = r;
    document.querySelectorAll('.wm2-room').forEach((b) => {
      const on = b.dataset.room === r;
      b.classList.toggle('active', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    ALLR.forEach((x) => { S.rooms[x].log.hidden = (x !== r); });
    deepBox.checked = deepPref;                  // WINGCLAUDE W2 · per-save pref (default OFF 12-31)
    deepWarn.hidden = !deepBox.checked;
    closeMenu();
    lsSet('pp.wm2.room.' + id, r);
    paintWhoChip();
    paintLock();
    loadNpcs();
    return loadRoom(r).then(() => loadLog());   // the log settles the cards the history just drew
  }
  document.querySelectorAll('.wm2-room').forEach((b) => b.addEventListener('click', () => setRoom(b.dataset.room)));

  // A room's chat: its finished rounds (/history, folded) and whatever cards still wait (/pending).
  async function loadRoom(r) {
    if (r === 'agent') return loadAgent();
    const R = S.rooms[r];
    if (R.loaded) return;
    R.loaded = true;
    R.log.appendChild(R.older);                 // first child of the log, whatever the rounds below do
    // pages the author already opened stay open across a rewind's reload — only a page reload goes back to 100
    const [hist, pend, offs] = await Promise.all([call('/history' + q(R.fromRun ? { room: r, since: R.fromRun } : { room: r })),
                                                  call('/pending' + q({ room: r })),
                                                  call('/offers' + q({ room: r }))]);
    if (offs.ok && offs.data.offers) Object.keys(offs.data.offers).forEach((k) => { S.offers[k] = offs.data.offers[k]; });
    const pendList = pend.ok ? (Array.isArray(pend.data) ? pend.data : (pend.data.cards || [])) : [];
    pendList.forEach((c) => { if (c && c.id) S.cards[c.id] = c; });
    const rows = hist.ok ? (Array.isArray(hist.data) ? hist.data : (hist.data.history || hist.data.rows || [])) : [];
    R.more = !!(hist.ok && hist.data && hist.data.more); R.older.hidden = !R.more;
    const seen = new Set();
    if (!rows.length && !pendList.length) R.log.appendChild(intro(r));
    rows.forEach((row) => {
      const run = replayRow(r, row);
      run.cardIds.forEach((x) => seen.add(x));
    });
    // Cards no round on screen owns (a long job's, a round whose history line is gone) still need a door.
    const orphans = pendList.filter((c) => c && c.id && !seen.has(c.id));
    if (orphans.length) orphanBlock(r, orphans);
    if (!hist.ok && !missing(hist) && hist.status) R.log.appendChild(el('div', 'wm2-err', T('wm2.history_failed')));
    pendList.forEach((c) => { if (c.job) watchJob(c.job); });
    paintAllBar(r);
    scrollEnd();
  }

  // 10-18 older · draw the 100 rounds before the first one on screen ABOVE it, and keep the reader where they were
  async function loadOlder(r) {
    const R = S.rooms[r];
    const first = R.runs.find((x) => x.id);
    if (S.busy || !first) return;
    PPUI.btnBusy(R.older, true);
    try {
      // 12-12 · the agent room pages its one thread (/thread?before=) — it had no door at all past its newest 100
      const hist = await call((r === 'agent' ? '/thread' : '/history') + q(r === 'agent' ? { before: first.id } : { room: r, before: first.id }));
      if (!hist.ok) { toast(T('common.load_older_failed')); return; }
      const rows = hist.data.rows || [];
      const h0 = scrollEl.scrollHeight, top0 = scrollEl.scrollTop;
      const n0 = R.runs.length;
      const seq = [];
      rows.forEach((row) => {                      // drawn at the bottom first, then moved up above the old first round
        if (r === 'agent' && row && row.kind === 'session') {
          const d = sessionDivider(row); R.log.appendChild(d); seq.push(d); return;
        }
        const run = replayRow(r, row);
        if (r === 'agent') { run.agent = true; run.tags = row.tags || []; run.root.dataset.tags = run.tags.join(' '); }
        seq.push(run.root);
      });
      const older = R.runs.splice(n0);
      const anchor = R.older.nextSibling;
      seq.forEach((node) => R.log.insertBefore(node, anchor));
      R.runs = older.concat(R.runs);
      if (older.length && older[0].id) R.fromRun = older[0].id;
      R.more = !!hist.data.more; R.older.hidden = !R.more;
      if (r === 'agent') applyChip();
      paintActs(r);
      scrollEl.scrollTop = top0 + (scrollEl.scrollHeight - h0);
    } finally { PPUI.btnBusy(R.older, false); }
  }

  // Cards that reached /pending behind this page's back (a long job's rounds) get the orphan block.
  async function pickUpPending(r, drawIn) {      // drawIn · SHAREKIT ④: the agent room draws another room's cards in its own log
    const res = await call('/pending' + q({ room: r }));
    if (!res.ok) return;
    const list = (Array.isArray(res.data) ? res.data : (res.data.cards || [])).filter((c) => c && c.id && !S.cards[c.id]);
    if (list.length) { orphanBlock(drawIn || r, list); scrollFollow(); }
  }

  function intro(r) {
    const d = el('div', 'msg note ai');
    const col = el('div', 'msg-col'); const b = el('div', 'bubble', T('wm2.intro_' + r));
    col.appendChild(b); d.appendChild(col);
    d.classList.add('wm2-intro');
    return d;
  }

  function scrollEnd() { scrollEl.scrollTop = scrollEl.scrollHeight; }

  // ============================================================================
  //  A ROUND (one /send): user line · work trail · answer · conflicts · proposal bar
  // ============================================================================
  function newRun(room, message, opts) {
    if (!(opts && opts.replay)) closeAsk();       // WINGTALK T2 · a new message closes any open Ask popup
    opts = opts || {};
    const R = S.rooms[room];
    const intr = R.log.querySelector('.wm2-intro'); if (intr) intr.remove();
    const root = el('div', 'wm2-run');
    if (message) {
      const u = el('div', 'msg user'); const col = el('div', 'msg-col');
      const b = el('div', 'bubble'); b.textContent = message;
      if (opts.skill) { const t = el('span', 'wm2-mono wm2-skilltag', '/' + (opts.skillName || opts.skill)); b.prepend(t, document.createTextNode(' ')); }
      const ua = el('div', 'msg-actions');
      ua.appendChild(K.actBtn(T('common.copy'), K.ICON.copy, () => copyText(message)));
      col.append(b, ua); u.appendChild(col); root.appendChild(u);
      opts.ua = ua;                              // paintActs adds "ย้อนกลับมารอบนี้" beside copy (10-16 rewindto)
    }
    const turn = el('div', 'wm2-turn');
    const sum = el('button', 'wm2-sum'); sum.type = 'button'; sum.setAttribute('aria-expanded', 'true');
    const trailWrap = el('div', 'wm2-trailwrap'); const trail = el('div', 'wm2-trail'); trailWrap.appendChild(trail);
    const answer = el('div', 'wm2-answer'); answer.hidden = true;
    const receipt = el('div', 'wm2-receipt'); receipt.hidden = true;
    const built = el('div', 'wm2-built'); built.hidden = true;        // FB6 · what the turn made: buttons → a window
    const offerBar = el('div', 'wm2-offer'); offerBar.hidden = true;
    const conflicts = el('div', 'wm2-conflicts');
    const bar = el('div', 'wm2-propose'); bar.hidden = true;
    const acts = el('div', 'msg-actions wm2-acts'); acts.hidden = true;     // copy · regenerate — under the reply
    turn.append(sum, trailWrap, answer, built, acts, receipt, offerBar, conflicts, bar);
    root.appendChild(turn);
    R.log.appendChild(root);
    const run = {
      room, root, ua: opts.ua || null, sum, trailWrap, trail, answer, built, acts, receipt, offerBar, conflicts, bar, cardIds: [], skill: opts.skill || null,
      message: message || '', answerText: '', deep: !!opts.deep,
      chat: false, sayText: '', sayPaint: 0, offerId: null,
      lastSkill: opts.skill || null, nSkills: 0, nConflicts: 0, ms: null, done: false, think: null,
      rows: {}, summary: null, error: null, replay: !!opts.replay,
    };
    sum.addEventListener('click', () => setOpen(run, run.root.classList.contains('folded')));
    R.runs.push(run);
    paintSum(run);
    return run;
  }

  function setOpen(run, open, instant) {
    run.root.classList.toggle('folded', !open);
    const fb = run.bar && run.bar.querySelector('.wm2-foldbtn');
    if (fb) fb.textContent = T(open ? 'wm2.cards_hide' : 'wm2.cards_show', { n: fb.dataset.n || '' });
    run.sum.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (instant || reduced()) run.root.classList.add('wm2-instant');
    else run.root.classList.remove('wm2-instant');
  }

  // One trail row: dot (think grey · done green · run blinking · warn orange · fail red) + text.
  function row(run, key, state, text, opts) {
    opts = opts || {};
    let r = key ? run.rows[key] : null;
    if (!r) {
      r = el('div', 'wm2-row');
      r.append(el('span', 'wm2-dot'), el('div', 'wm2-rbody'));
      run.trail.appendChild(r);
      if (key) run.rows[key] = r;
    }
    r.querySelector('.wm2-dot').className = 'wm2-dot ' + state;
    const body = r.querySelector('.wm2-rbody');
    body.textContent = '';
    if (opts.tag) body.appendChild(el('span', 'wm2-mono wm2-skilltag', opts.tag));
    body.appendChild(el('span', 'wm2-rtext', text || ''));
    if (opts.meta) body.appendChild(el('small', 'wm2-rmeta', opts.meta));
    return r;
  }

  function paintSum(run) {
    const s = run.sum;
    s.textContent = '';
    // A talk round where no skill ran has nothing to fold: the reply IS the round (no "0 skills" line — 10-09)
    s.hidden = !!(run.done && (run.chat || run.agent) && !run.nSkills && !run.error);
    if (s.hidden) { paintBar(run); return; }
    if (!run.done) {
      s.appendChild(el('span', 'wm2-dot run'));
      s.appendChild(el('span', '', run.lastSkill ? T('wm2.working_skill', { skill: '/' + (skillName(run.room, run.lastSkill) || run.lastSkill) }) : T('wm2.working')));
      return;
    }
    const cards = run.cardIds.map((x) => S.cards[x]).filter((c) => c && c.status !== 'noop');
    const pending = cards.filter((c) => c.status === 'pending').length;
    const sm = run.summary || {};
    const nCards = cards.length || sm.cards || 0;
    const nPend = run.cardIds.length ? pending : (sm.pending || 0);
    const nConf = run.nConflicts || sm.conflicts || 0;
    const parts = [];
    s.appendChild(el('span', 'wm2-caret', '▸'));
    if (run.ms != null) parts.push(T('wm2.sum_time', { s: (run.ms / 1000).toFixed(1) }));
    parts.push(T(run.agent ? 'wm2.sum_tools' : 'wm2.sum_skills', { n: run.nSkills || sm.skills || 0 }));
    const txt = el('span', 'wm2-sumtxt', parts.join(' · '));
    s.appendChild(txt);
    if (nCards) {
      s.appendChild(el('span', 'wm2-sep', '·'));
      s.appendChild(el('span', '', T('wm2.sum_cards', { n: nCards })));
      if (nPend) s.appendChild(el('b', 'wm2-sum-pend', T('wm2.sum_pending', { n: nPend })));
    }
    if (nConf) { s.appendChild(el('span', 'wm2-sep', '·')); s.appendChild(el('b', 'wm2-sum-conf', T('wm2.sum_conflicts', { n: nConf }))); }
    if (run.error) { s.appendChild(el('span', 'wm2-sep', '·')); s.appendChild(el('b', 'wm2-sum-err', T('wm2.sum_error'))); }
    paintBar(run);
  }

  // The proposal bar: how many wait · what they touch · confirm all (a `big` one of a single key asks once) · review one by one.
  function paintBar(run) {
    const bar = run.bar;
    // RSET · a /ลบ bundle counts once — its head card stands for every removal in it
    const pend = run.cardIds.map((x) => S.cards[x]).filter((c) => c && c.status === 'pending' && !(c.bundle && !c.bundle.head));
    bar.textContent = '';
    if (run.done && !pend.length && run.agent) { paintTaskUndo(run); return; }
    if (!run.done || !pend.length) { bar.hidden = true; return; }
    if (pend.some((c) => c.pcswap)) {            // PCSWAP 12-24 · the card itself stands there with its one button: no bar over it
      bar.hidden = true;
      if (run.root.classList.contains('folded')) setOpen(run, true);
      return;
    }
    bar.hidden = false;
    if (pend.some((c) => c.import)) {              // STCARD 12-31 · an attached card's draft is confirmed on its own page
      const info = el('div', 'wm2-pinfo'); info.appendChild(el('b', '', T('wm2.st_waits', { n: pend.length })));
      const b = el('button', 'wm2-btn primary wm2-st-open', T('wm2.pack_open')); b.type = 'button'; b.addEventListener('click', askImport);
      const acts = el('div', 'wm2-pacts'); acts.append(b, foldBtn(run, pend.length)); bar.append(info, acts);
      return;
    }
    const small = pend.filter(pressAll);         // LOOPWING · a removal of one entry the author asked for goes with the rest
    const info = el('div', 'wm2-pinfo');
    info.appendChild(el('b', '', T('wm2.bar_pending', { n: pend.length })));
    const what = pend.slice(0, 3).map((c) => (c.bundle && loc(c.bundle.title)) || (c.view && c.view.title) || loc(c.address)
                                        || (c.file + ' › ' + c.key)).join(' · ') + (pend.length > 3 ? ' …' : '');
    info.appendChild(el('span', 'wm2-pwhat', what));
    const mism = pend.filter((c) => c.mismatch).length;        // MKUL MK2b · its own reason, not "a whole file"
    if (mism) info.appendChild(el('small', 'wm2-pbig', T('wm2.bar_mismatch', { n: mism })));
    if (pend.length - mism > small.length) info.appendChild(el('small', 'wm2-pbig', T('wm2.bar_big', { n: pend.length - mism - small.length })));
    const tree = mapTree(pend);                  // MAPFIX B · a round of places reads as the tree it makes
    if (tree) info.appendChild(tree);
    const acts = el('div', 'wm2-pacts');
    const all = el('button', 'wm2-btn primary', T('wm2.confirm_all')); all.type = 'button';
    all.disabled = !small.length;
    all.addEventListener('click', () => confirmAll(small, all));
    const one = el('button', 'wm2-btn', T('wm2.review')); one.type = 'button';
    one.addEventListener('click', () => {
      setOpen(run, true);
      const first = run.trail.querySelector('.wm2-card[data-status="pending"]');
      if (first) {
        first.scrollIntoView({ behavior: reduced() ? 'auto' : 'smooth', block: 'center' });
        first.classList.add('wm2-flash'); setTimeout(() => first.classList.remove('wm2-flash'), 1200);
      }
    });
    acts.append(all, one, foldBtn(run, pend.length));
    bar.append(info, acts);
  }

  // R2 · a round that made cards shows the cards, not the tool steps above them (12 steps = 12 lines before the first card)
  // — one small line at the top opens the steps
  function stepsToggle(run) {
    if (!run.cardIds.length || run.stepsBtn) return;
    const n = () => run.trail.querySelectorAll(':scope > .wm2-row').length;
    run.trail.classList.add('wm2-cardsonly');
    const b = el('button', 'wm2-stepsbtn', ''); b.type = 'button';
    const paint = () => { b.textContent = T(run.trail.classList.contains('wm2-cardsonly') ? 'wm2.steps_show' : 'wm2.steps_hide', { n: n() }); };
    b.addEventListener('click', () => { run.trail.classList.toggle('wm2-cardsonly'); paint(); });
    run.trail.insertBefore(b, run.trail.firstChild);
    run.stepsBtn = b; run.paintSteps = paint;
    paint();
  }

  // R2 12-04 · the cards fold from the BOTTOM bar (เจ้านาย: "ป้ายยืนยันมันยืดยาวไปจนรก … ปุ่มเปิดปิดป้ายยืนยันให้เอาไว้
  // ล่างสุด") — the header toggle at the top stays, this one sits beside the save buttons; closing keeps the bar in view
  function foldBtn(run, n) {
    if (run.paintSteps) run.paintSteps();
    const open = !run.root.classList.contains('folded');
    const b = el('button', 'wm2-btn ghost wm2-foldbtn', T(open ? 'wm2.cards_hide' : 'wm2.cards_show', { n })); b.type = 'button';
    b.dataset.n = n;
    b.addEventListener('click', () => {
      const opening = run.root.classList.contains('folded');
      setOpen(run, opening, true);
      run.bar.scrollIntoView({ block: 'end', behavior: 'auto' });
    });
    return b;
  }

  // MAPFIX B 12-04 · the places a round proposes, as a tree: what sits inside what (a place already on the map heads its
  // new children: "ใน ระบบคาลิสต์"). Three places or more — fewer read fine as cards.
  function mapTree(cards) {
    const ps = cards.map((c) => c.view && c.view.place).filter(Boolean);
    if (ps.length < 3) return null;
    const by = {}; ps.forEach((p) => { by[p.id] = Object.assign({ kids: [] }, p); });
    const tops = {};
    ps.forEach((p) => {
      if (p.parent && by[p.parent]) by[p.parent].kids.push(by[p.id]);
      else { const k = p.parent || ''; (tops[k] = tops[k] || { name: p.parent_name || '', kids: [] }).kids.push(by[p.id]); }
    });
    const det = el('details', 'wm2-tree');
    det.appendChild(el('summary', '', T('wm2.tree', { n: ps.length })));
    const ul0 = el('ul', 'wm2-tul');
    const draw = (n, ul) => {
      const li = el('li');
      li.appendChild(el('span', 'wm2-tname', n.name));
      if (n.layer) li.appendChild(el('span', 'wm2-tlayer', n.layer));
      if (n.kids.length) { const u = el('ul', 'wm2-tul'); n.kids.forEach((k) => draw(k, u)); li.appendChild(u); }
      ul.appendChild(li);
    };
    Object.keys(tops).forEach((k) => {
      const t = tops[k];
      if (t.name) {
        const li = el('li', 'wm2-tin'); li.appendChild(el('span', 'wm2-tlayer', T('wm2.tree_in', { name: t.name })));
        const u = el('ul', 'wm2-tul'); t.kids.forEach((x) => draw(x, u)); li.appendChild(u); ul0.appendChild(li);
      } else t.kids.forEach((x) => draw(x, ul0));
    });
    det.appendChild(ul0);
    return det;
  }

  // Feed one SSE event into a round. Used live, by history replay, and by tests (PPWingman.replay).
  function onEvent(run, ev) {
    if (!ev || !ev.type) return;
    switch (ev.type) {
      case 'start':
        run.id = ev.run;
        if (ev.kind === 'agent') run.agent = true;
        if (ev.kind === 'chat') {      // a talk round reads reply first, then any work it did, then what it saved
          run.chat = true;
          run.answer.parentNode.prepend(run.answer);
          run.answer.after(run.acts);
        }
        break;
      case 'think': {
        if (!run.think) {
          const r = row(run, 'think', 'think', T('wm2.thinking'));
          const det = el('details', 'wm2-think'); const sm = el('summary', '', T('wm2.think_open'));
          const pre = el('div', 'wm2-thinktext'); det.append(sm, pre);
          r.querySelector('.wm2-rbody').appendChild(det);
          run.think = { row: r, pre, text: '' };
        }
        run.think.text += ev.text || '';
        run.think.pre.textContent = run.think.text;
        break;
      }
      case 'skill_start':
        run.lastSkill = ev.skill || run.lastSkill;
        run.nSkills += 1;
        row(run, 'sk:' + ev.skill, 'run', ev.what || '', { tag: '/' + (ev.name || ev.skill) });
        if (!run.done) paintSum(run);
        break;
      case 'skill_end': {
        const ok = ev.ok !== false;
        const meta = [ev.ms != null ? (ev.ms / 1000).toFixed(1) + T('wm2.sec') : '',
                      ok ? T('wm2.n_cards', { n: ev.n_cards || 0 }) : (ev.error || T('wm2.skill_failed'))].filter(Boolean).join(' · ');
        const r = run.rows['sk:' + ev.skill];
        const keep = r ? r.querySelector('.wm2-rtext').textContent : '';
        const tag = r && r.querySelector('.wm2-skilltag') ? r.querySelector('.wm2-skilltag').textContent : '/' + ev.skill;
        row(run, 'sk:' + ev.skill, ok ? 'done' : 'fail', keep, { tag, meta });
        break;
      }
      case 'cards':
        (ev.cards || []).forEach((c) => {
          if (!c || !c.id || c.status === 'noop') return;
          // Live: the stream's card is the truth. Replay: what /pending (or replayRow) already said wins.
          if (!run.replay || !S.cards[c.id]) S.cards[c.id] = Object.assign({}, c);
          run.cardIds.push(c.id);
          const ce = cardEl(c.id, run);
          if (c.tag) ce.dataset.tag = c.tag;          // W4 · the chip this card belongs to
          run.trail.appendChild(ce);
          if (c.job) watchJob(c.job);
        });
        repaintBundles((ev.cards || []).map((c) => c && c.id).filter(Boolean));   // RSET · the head counts its whole bundle
        stepsToggle(run);
        paintAllBar(run.room);
        break;
      case 'tool': {                 // W4 · one tool step of the agent (folds away with the trail when the round ends)
        run.agent = true;
        run.nSkills += 1;
        const res = String(ev.result || '');
        const bad = /^(error|refused)/.test(res);
        const a = ev.args || {};
        const what = [a.file || a.pattern || a.thing || a.q || '', a.key ? '› ' + a.key : ''].filter(Boolean).join(' ');
        row(run, null, bad ? 'warn' : 'done', what, { tag: ev.name, meta: res.split('\n')[0].slice(0, 140) });
        if (!run.done) paintSum(run);
        break;
      }
      case 'ask':                    // WINGTALK T2 · one question popup (replay: a read-only note, no modal)
        run.offerBar.hidden = true;
        if (run.replay) askLog(run, ev);
        else openAsk(run, ev);
        break;
      case 'refs':                   // WINGSEARCH S3 · real fetched web sources → short links under the reply
        paintRefs(run, ev.sources || []);
        break;
      case 'check':                  // LOOPWING · the machine tried the skill's answer (condsim · the author's words)
        row(run, 'ck:' + ev.skill + ':' + (ev.tries || 0), ev.ok ? 'done' : 'fail', ev.text || '', { tag: T('wm2.check_tag') });
        break;
      case 'conflict':
        run.nConflicts += 1;
        run.conflicts.appendChild(conflictEl(run, ev.conflict || {}));
        break;
      case 'say':                    // the talker's words as they come (K1)
        run.chat = true;
        run.sayText += ev.text || '';
        run.answer.hidden = false;
        run.answer.className = 'wm2-answer bubble md';
        if (!run.sayPaint) {
          run.sayPaint = requestAnimationFrame(() => { run.sayPaint = 0; run.answer.innerHTML = K.renderMd(run.sayText); scrollFollow(); });
        }
        break;
      case 'draft':                  // WINGLIVE 12-26 · the answer while it is written; the checked one takes its place
        if (ev.new) run.sayText = '';
        run.sayText += ev.text || '';
        run.answer.hidden = false;
        run.answer.className = 'wm2-answer bubble md draft';
        if (!run.sayPaint) {
          run.sayPaint = requestAnimationFrame(() => { run.sayPaint = 0; run.answer.innerHTML = K.renderMd(run.sayText); scrollFollow(); });
        }
        break;
      case 'said': {                 // WINGLIVE · typed while it worked, and now read
        const u = el('div', 'msg user'); const col = el('div', 'msg-col');
        col.appendChild(el('div', 'bubble', ev.text || '')); u.appendChild(col);
        run.root.insertBefore(u, run.root.querySelector('.wm2-turn'));
        S.said = (S.said || []).filter((x) => x.id !== ev.id);
        (S.saidRead = S.saidRead || new Set()).add(ev.id);   // it may be read before /say has answered the page
        paintRuns();
        break;
      }
      case 'offer':                  // the one-press save under the reply (K2)
        if (ev.offer && ev.offer.id) {
          const o = ev.offer;
          // a replayed round shows the offer as it stands NOW (/offers), not as it was when the round ran
          if (!run.replay || !S.offers[o.id]) S.offers[o.id] = Object.assign({}, o);
          if (!run.replay) Object.keys(S.offerRuns).forEach((k) => {
            const x = S.offers[k];
            if (k !== o.id && x && x.room === o.room && x.status === 'open') { x.status = 'superseded'; paintOffer(S.offerRuns[k]); }
          });
          run.offerId = o.id; S.offerRuns[o.id] = run;
          paintOffer(run);
        }
        break;
      case 'offer_failed':           // K6 · the offerer gave nothing usable — say so, never a silent missing bar
        run.offerBar.hidden = false; run.offerBar.textContent = '';
        run.offerBar.dataset.status = 'failed';
        run.offerBar.appendChild(el('span', 'wm2-cnote', T('wm2.offer_failed')));
        break;
      case 'accepting':              // the author typed an agreement: this round saves the open offer
        if (S.offers[ev.offer]) { S.offers[ev.offer].status = 'running'; paintOffer(S.offerRuns[ev.offer]); }
        run.saving = ev.offer;
        break;
      case 'receipt': {
        const parts = [T('wm2.rc_saved', { n: ev.saved || 0 })];
        if (ev.waiting) parts.push(T('wm2.rc_waiting', { n: ev.waiting }));
        if (ev.conflicts) parts.push(T('wm2.rc_conflicts', { n: ev.conflicts }));
        if (ev.failed) parts.push(T('wm2.rc_failed', { n: ev.failed }) + ((ev.failed_skills || []).length
          ? ' (' + ev.failed_skills.map((x) => '/' + (x.name || x.id)).join(' ') + ')' : ''));
        run.receipt.hidden = false;
        run.receipt.textContent = '';
        run.receipt.appendChild(el('span', 'wm2-rc-mark', ev.saved ? '✓' : '·'));
        run.receipt.appendChild(el('span', '', parts.join(' · ')));
        run.receipt.appendChild(el('small', 'wm2-cnote', T('wm2.rc_note')));
        (ev.empty || []).forEach((x) => run.receipt.appendChild(el('div', 'wm2-rc-cut wm2-rc-empty', T('wm2.rc_empty', { what: x }))));
        (ev.unresolved || []).forEach((x) => run.receipt.appendChild(el('div', 'wm2-rc-cut', T('wm2.rc_unresolved', { what: x }))));
        (ev.cut || []).forEach((x) => run.receipt.appendChild(el('div', 'wm2-rc-cut',
          T('wm2.rc_cut', { skill: '/' + (x.name || x.skill), had: x.had, kept: x.kept }))));
        const o = S.offers[ev.offer];
        if (o) { o.status = ev.status || 'accepted'; o.saved = ev.saved; paintOffer(S.offerRuns[ev.offer]); }
        if (!ev.saved && (ev.failed || (ev.empty || []).length || !ev.waiting)) run.receipt.classList.add('bad');
        else run.receipt.classList.remove('bad');
        break;
      }
      case 'answer':
        if (run.sayPaint) { cancelAnimationFrame(run.sayPaint); run.sayPaint = 0; }
        run.answer.hidden = false;
        run.answer.className = 'wm2-answer bubble md';
        run.answer.innerHTML = K.renderMd(ev.text || '');
        run.answerText = ev.text || '';
        break;
      case 'built':                  // FB6 12-04 · the code's list of the turn — a button, the list in a window
        paintBuilt(run, ev);
        break;
      case 'keep':                   // WINGPICK ข้อ 13 (12-26) · "remember this?" under the answer; nothing is kept until pressed
        paintKeep(run, ev.text || '');
        break;
      case 'wizard':                 // WIZARD · the model asked for the questionnaire — open it on the author's screen
        row(run, 'wizard', 'done', T('wz.agent_open'));
        if (window.PPWizard) PPWizard.open({ who: ev.who || S.who || null, cat: ev.cat || '' });
        break;
      case 'job':
        if (ev.job && (ev.job.id || typeof ev.job === 'string')) watchJob(ev.job.id || ev.job);
        break;
      case 'import': {                 // 8F · what came in: the source, its size, what the pipe skipped
        const s_ = ev.source || {};
        const r = row(run, 'import', 'ok', T('wm2.import_row', { label: s_.label || '', n: (s_.chars || 0).toLocaleString() }));
        (s_.skipped || []).forEach((x) => r.querySelector('.wm2-rbody').appendChild(el('div', 'wm2-cnote', x)));
        break;
      }
      case 'error':
        run.error = ev.error || ev.code || 'error';
        row(run, null, 'fail', T('wm2.err_round', { error: errText(ev.code, ev.error) }));
        break;
      case 'done':
        finish(run, ev);
        break;
      default: break;
    }
    if (!run.replay) scrollFollow();
  }

  function finish(run, ev) {
    if (run.done) return;
    run.done = true;
    if (ev) { run.ms = ev.ms != null ? ev.ms : run.ms; run.summary = ev.summary || run.summary; }
    if (ev && Array.isArray(ev.tags)) { run.tags = ev.tags; run.root.dataset.tags = ev.tags.join(' '); }
    // Anything still blinking when the stream ended did not finish — say so instead of blinking forever.
    run.trail.querySelectorAll('.wm2-dot.run').forEach((d) => { d.className = 'wm2-dot warn'; });
    // W1 ⑤ (10-10) · a talk round that ended with no bar, no save and no failure note said nothing at all — the author
    // waited for a bar the Wingman had promised. Say plainly that this round has nothing to save, and how to ask.
    // LOOPWING · a round that ran the loop has its cards waiting under the reply — that IS the save, not "nothing to save"
    if (!run.agent && !run.replay && run.answerText && !run.offerId && !run.saving && !run.error && run.offerBar && !run.cardIds.length
        && run.offerBar.dataset.status !== 'failed') {
      run.offerBar.hidden = false; run.offerBar.textContent = '';
      run.offerBar.dataset.status = 'none';
      run.offerBar.appendChild(el('span', 'wm2-cnote', T('wm2.no_offer')));
    }
    paintSum(run);
    // §9.3: fold away once finished; reduced motion (or a replayed round) folds at once. Conflicts and the
    // proposal bar sit OUTSIDE the fold, so folding never hides a question that waits for the author.
    if (run.replay || reduced()) setOpen(run, false, true);
    else setTimeout(() => setOpen(run, false), 500);
    paintActs(run.room);
    if (run.agent) applyChip();
    if (window.PPWorldline && !run.replay) PPWorldline.refresh();      // the round may have put the offer on the screen
  }

  // ============================================================================
  //  COPY · REGENERATE · UNDO (เจ้านาย 10-09 — v1's buttons, back). The unit is the room's last round the AUTHOR
  //  started; a [save] round after it goes with it. Saves it made are taken back too (asked first) — /rewind.
  // ============================================================================
  async function copyText(text) {
    try { await K.copyText(String(text || '')); toast(T('common.copied')); }
    catch (e) { toast(T('common.copy_failed')); console.warn(e); }
  }

  const isAuthorRun = (r) => !!r.message && !r.root.classList.contains('wm2-saverun') && !r.root.classList.contains('wm2-orphan');
  function lastAuthorRun(room) {
    const runs = S.rooms[room].runs.filter((r) => r.root.isConnected && isAuthorRun(r));
    return runs.length ? runs[runs.length - 1] : null;
  }

  function paintActs(room) {
    const last = lastAuthorRun(room);
    S.rooms[room].runs.forEach((run) => {
      const a = run.acts; a.textContent = '';
      const txt = run.answerText || run.sayText;
      if (txt) a.appendChild(K.actBtn(T('common.copy'), K.ICON.copy, () => copyText(txt)));
      if (run === last && run.done && !S.agent) a.appendChild(K.actBtn(T('common.regenerate'), K.ICON.regen, () => rewindLast({ regen: true })));
      // R4 12-04 · the agent thread rewinds too (เจ้านาย: "อยากย้อนไปคุยใหม่เพื่อปรับ")
      if (S.agent && run === last && run.done && run.id && String(run.id).indexOf('reset_') !== 0) a.appendChild(K.actBtn(T('common.regenerate'), K.ICON.regen, () => agentRewind(run, 'regen')));
      a.hidden = !a.childNodes.length;
      // 10-16 rewindto · on the author's line of every logged round but the last: go back to here in one press
      if (run.ua) {
        run.ua.querySelectorAll('.wm2-rewindto').forEach((x) => x.remove());
        if (!S.agent && last && run !== last && run.id && run.done && isAuthorRun(run)) {
          const rb = K.actBtn(T('play.rewind_here'), K.ICON.rewind, () => rewindTo(run));
          rb.classList.add('wm2-rewindto'); run.ua.appendChild(rb);
        }
        if (S.agent && run.id && run.done && isAuthorRun(run) && String(run.id).indexOf('reset_') !== 0) {   // R1 · a reset row is not a round to take back
          const eb = K.actBtn(T('wm2.edit_resend'), K.ICON.edit, () => agentRewind(run, 'edit'));
          eb.classList.add('wm2-rewindto'); run.ua.appendChild(eb);
          const next = nextAgentRun(run);
          if (next) {
            const rb = K.actBtn(T('play.rewind_here'), K.ICON.rewind, () => agentRewind(next, 'keep'));
            rb.classList.add('wm2-rewindto'); run.ua.appendChild(rb);
          }
        }
      }
    });
  }

  // R4 · the round logged right after this one (the first a "back to here" takes away)
  function nextAgentRun(run) {
    const rs = S.rooms.agent.runs.filter((r) => r.root.isConnected && isAuthorRun(r) && r.id);
    const i = rs.indexOf(run);
    const n = i >= 0 && i < rs.length - 1 ? rs[i + 1] : null;
    return n && String(n.id).indexOf('reset_') === 0 ? null : n;     // R1 · never back across a menu reset
  }

  // R4 12-04 · take back `run` and every round after it on the server (/thread/rewind), then:
  //   regen → the same message again · edit → the message back in the box to change · keep → nothing more
  async function agentRewind(run, mode) {
    if (S.busy || !run || !run.id) return;
    setBusy(true);
    let again = null;
    try {
      const p = await call('/thread/rewind' + q({ from: run.id }));
      if (!p.ok) { if (p.data && p.data.error === 'reset_between') { toast(T('wm2.rewind_reset')); return; } toast(T('wm2.rewind_stale')); await reloadAgent(); return; }
      const P = p.data;
      const key = mode === 'keep' ? 'wm2.rewind_to_ask' : mode === 'edit' ? 'wm2.edit_ask' : 'wm2.regen_ask';
      if ((mode === 'keep' || P.writes || P.pending || P.rounds > 1)
          && !confirm(T(key, { n: mode === 'keep' ? P.rounds : P.rounds - 1, writes: P.writes || 0, pending: P.pending || 0 }))) return;
      const res = await call('/thread/rewind', { from: run.id });
      const gone = S.rooms.agent.runs.slice(S.rooms.agent.runs.indexOf(run));
      gone.forEach((r) => r.cardIds.forEach((x) => { delete S.cards[x]; }));
      await reloadAgent();
      if (!res.ok) {
        toast(res.status === 409 ? T('wm2.err_turn') : T('wm2.rewind_failed', { error: errText(res.code, res.data && res.data.error || res.error) }));
        return;
      }
      if (mode === 'regen') again = res.data.message || run.message;
      else if (mode === 'edit') { field.value = res.data.message || run.message; field.dispatchEvent(new Event('input')); field.focus(); }
      else toast(res.data.undone ? T('wm2.rewind_done_writes', { n: res.data.undone }) : T('wm2.rewind_done'));
    } finally {
      setBusy(false);
      refreshSide();
    }
    if (again) send(again);
  }

  async function reloadAgent() {
    const R = S.rooms.agent;
    R.log.textContent = ''; R.runs = []; R.loaded = false; R.legacy = null;
    Object.keys(S.cardEls).forEach((k) => { S.cardEls[k] = S.cardEls[k].filter((e) => e.isConnected); });
    await loadAgent();
  }

  // 10-16 rewindto · keep this round, take back every round after it (their saves too) — rewind.rewind_to on the server
  async function rewindTo(run) {
    if (S.busy || !run.id) return;
    const room = run.room;
    setBusy(true);
    try {
      const p = await call('/rewind' + q({ room, keep: run.id }));
      if (!p.ok) { toast(p.status === 404 ? T('wm2.rewind_stale') : T('wm2.rewind_failed', { error: errText(p.code, p.data && p.data.error || p.error) })); if (p.status === 404) await reloadRoom(room); return; }
      const P = p.data;
      if (!confirm(T('wm2.rewind_to_ask', { n: P.rounds || 0, writes: P.writes || 0, pending: P.pending || 0 }))) return;
      const res = await call('/rewind', { room, keep: run.id });
      await reloadRoom(room);                    // partial or whole, the server is the truth about what remains
      if (!res.ok) {
        toast(res.status === 409 && res.code === 'turn_in_flight' ? T('wm2.err_turn')
          : T('wm2.rewind_failed', { error: errText(res.code, res.data && res.data.error || res.error) }));
        return;
      }
      toast(T('wm2.rewind_to_done', { n: res.data.steps || 0, writes: res.data.undone || 0 }));
    } finally {
      setBusy(false);
      refreshSide();
    }
  }

  // Drop a room's drawn rounds and draw them again from the server (after a rewind the server is the truth: which
  // rounds remain, which offers opened again, which cards are gone).
  async function reloadRoom(room) {
    const R = S.rooms[room];
    R.log.textContent = ''; R.runs = []; R.loaded = false;
    Object.keys(S.offerRuns).forEach((k) => { if (!S.offerRuns[k].root.isConnected) delete S.offerRuns[k]; });
    Object.keys(S.cardEls).forEach((k) => { S.cardEls[k] = S.cardEls[k].filter((e) => e.isConnected); });
    await loadRoom(room);
    if (room === S.room) await loadLog();
  }

  async function rewindLast(opts) {
    opts = opts || {};
    if (S.busy) return;
    const room = S.room;
    const last = lastAuthorRun(room);
    // a round the server never logged (refused before it ran) has nothing to take back there — it just goes
    if (last && !last.id) {
      last.root.remove();
      paintActs(room);
      if (opts.regen) send(last.message, { room, skill: last.skill, deep: last.deep });
      return;
    }
    setBusy(true); PPUI.btnBusy(undoBtn, true);
    let regenWith = null;
    try {
      const p = await call('/rewind' + q({ room }));
      if (!p.ok) { toast(p.status === 404 ? T('wm2.rewind_none') : T('wm2.rewind_failed', { error: errText(p.code, p.error) })); return; }
      const P = p.data;
      if (last && P.run !== last.id) { await reloadRoom(room); toast(T('wm2.rewind_stale')); return; }
      if ((P.writes || P.pending) && !confirm(T(opts.regen ? 'wm2.regen_ask' : 'wm2.rewind_ask', { writes: P.writes || 0, pending: P.pending || 0 }))) return;
      const res = await call('/rewind', { room, run: P.run });
      if (!res.ok) {
        if (res.status === 409 && res.code === 'turn_in_flight') { toast(T('wm2.err_turn')); return; }
        if (res.status === 409) { await reloadRoom(room); toast(T('wm2.rewind_stale')); return; }
        // a partial undo (500) still changed things — draw what the server has now, then say it failed
        toast(T('wm2.rewind_failed', { error: errText(res.code, res.data.error || res.error) }));
        if (res.status === 500) await reloadRoom(room);
        return;
      }
      await reloadRoom(room);
      if (opts.regen) regenWith = P;
      else toast(res.data.undone ? T('wm2.rewind_done_writes', { n: res.data.undone }) : T('wm2.rewind_done'));
    } finally {
      PPUI.btnBusy(undoBtn, false); setBusy(false);
      refreshSide();
    }
    if (regenWith) send(regenWith.message, { room, skill: regenWith.skill, deep: regenWith.deep });
  }

  // ============================================================================
  //  OFFER (K2) — what the reply could save · [save] [pick myself] [not now]
  //  Nothing is saved until the author presses (decision §6.2); one press writes (§6.1).
  // ============================================================================
  // BOOK BK3 · a row of another room's skill says where it runs ("/ของ → ห้องโลก")
  const roomTag = (x) => (x.room ? ' → ' + T('sb.room_' + x.room) : '');
  function offerNames(o) { return (o.skills || []).map((x) => '/' + (loc(x.name) || x.id) + (x.who ? ' · ' + personName(x.who) : '') + roomTag(x)); }
  // 8D · an offer row's key (chat.pick_key): the skill, plus "@who" in the NPC room — the same skill for two people
  function pickKey(x) { return x.id + (x.who ? '@' + x.who : ''); }
  function personName(pid) { const p = S.people.find((x) => x.id === pid); return p ? p.name : pid; }

  function paintOffer(run) {
    if (!run || !run.offerId) return;
    const o = S.offers[run.offerId]; const b = run.offerBar;
    b.textContent = ''; b.hidden = !o;
    if (!o) return;
    b.dataset.status = o.status || 'open';
    const info = el('div', 'wm2-pinfo');
    const head = el('b', '', o.status === 'open' ? T('wm2.offer_q') : T('wm2.offer_st_' + (o.status || 'open')));
    info.appendChild(head);
    info.appendChild(el('span', 'wm2-pwhat wm2-owhat', o.label || offerNames(o).join(' · ')));
    b.appendChild(info);
    if (o.status !== 'open') return;
    const picks = el('div', 'wm2-opicks'); picks.hidden = true;
    (o.skills || []).forEach((x) => {
      const lab = el('label', 'wm2-opick');
      const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = true; cb.value = pickKey(x);
      lab.append(cb, el('span', 'wm2-mono', '/' + (loc(x.name) || x.id) + (x.who ? ' · ' + personName(x.who) : '') + roomTag(x)));
      lab.title = x.brief || '';
      picks.appendChild(lab);
    });
    const acts = el('div', 'wm2-pacts');
    const save = el('button', 'wm2-btn primary', T('wm2.offer_save')); save.type = 'button';
    const pick = el('button', 'wm2-btn', T('wm2.offer_pick')); pick.type = 'button';
    const no = el('button', 'wm2-btn ghost', T('wm2.offer_no')); no.type = 'button';
    save.addEventListener('click', () => {
      const ids = picks.hidden ? null : Array.from(picks.querySelectorAll('input:checked')).map((c) => c.value);
      if (ids && !ids.length) { toast(T('wm2.offer_none')); return; }
      acceptOffer(run, ids, save);
    });
    pick.addEventListener('click', () => { picks.hidden = !picks.hidden; pick.classList.toggle('on', !picks.hidden); });
    no.addEventListener('click', () => dismissOffer(run, no));
    acts.append(save, pick, no);
    b.append(picks, acts);
  }

  async function acceptOffer(run, picks, btn) {
    const o = S.offers[run.offerId];
    if (!o || o.status !== 'open' || S.busy) return;
    setBusy(true);
    if (btn) PPUI.btnBusy(btn, true);
    o.status = 'running'; paintOffer(run);
    const sr = newRun(run.room, '', {});
    sr.root.classList.add('wm2-saverun');
    sr.saving = o.id;
    scrollFollow();
    const body = { offer: o.id, lang: I18N.lang }; if (picks) body.skills = picks;
    try {
      await K.streamPost(API + '/offer/accept', body, (ev) => onEvent(sr, ev));
      if (!sr.done) finish(sr, { type: 'done' });
    } catch (e) {
      const code = e.code || (e.detail && e.detail.code) || '';
      onEvent(sr, { type: 'error', code: e.status === 409 && code !== 'offer_closed' ? (code || 'turn_in_flight') : code, error: e.message });
      finish(sr, { type: 'done' }); setOpen(sr, true, true);
      o.status = code === 'offer_closed' ? 'accepted' : 'open';
    } finally {
      if (o.status === 'running') o.status = sr.error ? 'open' : 'accepted';   // the receipt already set it otherwise
      paintOffer(run);
      setBusy(false);
      refreshSide();
    }
  }

  async function dismissOffer(run, btn) {
    const o = S.offers[run.offerId]; if (!o) return;
    if (btn) PPUI.btnBusy(btn, true);
    const res = await call('/offer/dismiss', { offer: o.id });
    if (btn) PPUI.btnBusy(btn, false);
    if (res.ok) { o.status = 'dismissed'; paintOffer(run); }
    else toast(res.error);
  }

  function scrollFollow() { if (K.nearBottom(scrollEl)) scrollEnd(); }

  function errText(code, error) {
    const k = { turn_in_flight: 'wm2.err_turn', not_v2: 'wm2.not_v2', network: 'wm2.err_network', wingman_job: 'wm2.err_job', wingman_running: 'wm2.err_running', no_draft: 'wm2.err_no_draft' }[code];
    return k ? T(k) : (error || code || '');
  }

  // ============================================================================
  //  CHANGE CARD (§3) — badge · address · before→after · confirm/edit/reject · read-back
  // ============================================================================
  function cardEl(cid, run) {
    const c = S.cards[cid];
    const box = el('div', 'wm2-card');
    box.dataset.id = cid;
    (S.cardEls[cid] = S.cardEls[cid] || []).push(box);
    box._run = run;
    paintCard(box);
    return box;
  }

  function paintAll(cid) { (S.cardEls[cid] || []).forEach(paintCard); }

  function paintCard(box) {
    const c = S.cards[box.dataset.id];
    if (!c) return;
    const st = c.status || 'pending';
    box.dataset.status = st;
    box.dataset.op = c.op || 'edit';
    box.classList.toggle('big', !!c.big);
    box.textContent = '';
    if (c.bundle) {                        // RSET · /ลบ: one head card for the whole removal; the rest ride on it
      box.hidden = !c.bundle.head;
      if (c.bundle.head) paintBundle(box, c, st);
      return;
    }

    const head = el('div', 'wm2-card-h');
    // R2 · one line each until clicked (a round of 300 cards was a wall to scroll) — the buttons stay on the line
    box.classList.toggle('compact', !S.cardOpen[c.id]);
    head.title = T('wm2.card_toggle');
    head.addEventListener('click', (ev) => {
      if (ev.target.closest('button,a,input,textarea')) return;
      S.cardOpen[c.id] = !S.cardOpen[c.id];
      box.classList.toggle('compact', !S.cardOpen[c.id]);
    });
    head.appendChild(el('span', 'wm2-badge ' + (c.op || 'edit'), T('wm2.op_' + (c.op || 'edit'))));
    const vw = c.view && c.op !== 'remove' ? c.view : null;     // MAPFIX B 12-04 · the card in words (server readable.py)
    if (vw) {
      head.appendChild(el('b', 'wm2-vtitle', vw.title || ''));
      if (vw.kind) head.appendChild(el('span', 'wm2-vkind', vw.kind));
    } else head.appendChild(el('span', 'wm2-mono wm2-addr', loc(c.address) || (c.file + (c.key ? ' › ' + c.key : ''))));
    if (c.big && !newFile(c)) head.appendChild(el('span', 'wm2-bigtag', T('wm2.big')));   // MAPFIX A · something new is not "big"
    head.appendChild(el('span', 'wm2-cstate', stateText(c)));
    box.appendChild(head);
    // MKUL MK2b · the machine played it and it is still not what the author asked — red, the reason, never in "save all"
    box.classList.toggle('mismatch', !!c.mismatch && st === 'pending');
    if (c.mismatch && st === 'pending') box.appendChild(el('div', 'wm2-cnote wm2-mismatch', T('wm2.mismatch', { why: c.mismatch })));

    const diff = el('div', 'wm2-diff');
    if (c.op !== 'add') diff.appendChild(el('span', 'wm2-before', show(c.before)));
    if (c.op !== 'add' && c.op !== 'remove') diff.appendChild(el('span', 'wm2-arrow', '→'));
    if (c.op !== 'remove') diff.appendChild(el('span', 'wm2-after', show(c.after)));
    if (vw) {
      const dl = el('div', 'wm2-view');
      (vw.lines || []).forEach((ln) => {
        const r = el('div', 'wm2-vrow');
        if (ln[0]) r.appendChild(el('span', 'wm2-vlab', ln[0]));
        r.appendChild(el('span', 'wm2-vval', ln[1]));
        dl.appendChild(r);
      });
      const was = c.before;                       // an edit of one plain value: what it was, in words
      if (c.op === 'edit' && was != null && typeof was !== 'object') {
        const r = el('div', 'wm2-vrow wm2-vwas');
        r.appendChild(el('span', 'wm2-vlab', T('wm2.was')));
        r.appendChild(el('span', 'wm2-vval', typeof was === 'boolean' ? (was ? T('wm2.yes') : T('wm2.no')) : String(was)));
        dl.appendChild(r);
      }
      box.appendChild(dl);
      const raw = el('details', 'wm2-raw');
      raw.appendChild(el('summary', '', T('wm2.raw')));
      raw.appendChild(el('div', 'wm2-mono wm2-addr wm2-rawaddr', loc(c.address) || (c.file + (c.key ? ' › ' + c.key : ''))));
      raw.appendChild(diff);
      box.appendChild(raw);
    } else box.appendChild(diff);

    if (st === 'blocked_author') {
      box.appendChild(el('div', 'wm2-cnote', T('wm2.blocked_author')));
      return;
    }
    const foot = el('div', 'wm2-card-f');
    if (st === 'pending') {
      const ok = el('button', 'wm2-btn primary', T(c.mismatch ? 'wm2.confirm_anyway' : 'wm2.confirm')); ok.type = 'button';
      ok.addEventListener('click', () => confirmCards([c.id], null, ok));
      const ed = el('button', 'wm2-btn', T('common.edit')); ed.type = 'button';
      ed.addEventListener('click', () => editCard(box, c));
      const no = el('button', 'wm2-btn', T('wm2.reject')); no.type = 'button';
      no.addEventListener('click', () => rejectCards([c.id], no));
      foot.append(ok, ed, no);
    } else if (st === 'applied') {
      foot.appendChild(el('span', 'wm2-verified', T('wm2.written', { at: c._at || '' })));
      foot.appendChild(readbackBtn(box, c));
    } else if (st === 'failed') {
      foot.appendChild(el('span', 'wm2-failed', T('wm2.write_failed') + (c._error ? ' · ' + (/^stale/.test(c._error) ? T('wm2.err_stale') : c._error) : '')));
      if (c._actual !== undefined) foot.appendChild(el('span', 'wm2-mono wm2-actual', T('wm2.actual', { v: show(c._actual) })));
      foot.appendChild(readbackBtn(box, c));
    } else if (st === 'undone') {
      foot.appendChild(el('span', 'wm2-cnote', T('wm2.undone_note')));
      foot.appendChild(readbackBtn(box, c));
    } else if (st === 'closed') {
      foot.appendChild(el('span', 'wm2-cnote', T('wm2.closed')));
      foot.appendChild(readbackBtn(box, c));
    }
    if (foot.childNodes.length) box.appendChild(foot);
  }

  function bundleIds(c) {
    return Object.keys(S.cards).filter((k) => S.cards[k].bundle && S.cards[k].bundle.id === c.bundle.id);
  }

  // RSET 10-13 · the /ลบ card: what goes (by name) · every file it touches (folded) · confirm/reject the bundle as one
  function paintBundle(box, c, st) {
    const ids = bundleIds(c);
    const head = el('div', 'wm2-card-h');
    const edit = c.bundle.kind === 'edit';          // BOOK BK2 · a /จัดหมวด bundle moves entries, it removes nothing
    head.appendChild(el('span', 'wm2-badge ' + (edit ? 'edit' : 'remove'), T(edit ? 'wm2.op_edit' : 'wm2.op_remove')));
    head.appendChild(el('span', 'wm2-addr', loc(c.bundle.title) || T('wm2.bundle_title')));
    head.appendChild(el('span', 'wm2-cstate', stateText(c)));
    box.appendChild(head);
    const items = c.bundle.items || [];
    if (items.length) {
      const ul = el('ul', 'wm2-bundle-items');
      items.forEach((it) => ul.appendChild(el('li', '', (loc(it.label) || it.kind) + ' · ' + (it.name || it.id))));
      box.appendChild(ul);
    }
    const det = el('details', 'wm2-bundle-files');
    det.appendChild(el('summary', '', T('wm2.bundle_files', { n: ids.length })));
    ids.forEach((k) => {
      const x = S.cards[k];
      det.appendChild(el('div', 'wm2-mono wm2-bundle-row', (x.op === 'remove' ? '− ' : '~ ') + (loc(x.address) || (x.file + (x.key ? ' › ' + x.key : '')))));
    });
    if (!c.pcswap) box.appendChild(det);            // PCSWAP 12-24 · one card, no list of files
    const foot = el('div', 'wm2-card-f');
    if (st === 'pending') {
      const ok = el('button', 'wm2-btn primary' + (edit ? '' : ' danger'), T(c.pcswap ? 'wm2.pcswap_confirm' : edit ? 'wm2.bundle_confirm_edit' : 'wm2.bundle_confirm', { n: ids.length })); ok.type = 'button';
      // the ids are read at the press — the head is painted before the rest of its bundle has arrived
      ok.addEventListener('click', () => confirmCards(bundleIds(c), null, ok));
      const no = el('button', 'wm2-btn', T('wm2.reject')); no.type = 'button';
      no.addEventListener('click', () => rejectCards(bundleIds(c).filter((k) => S.cards[k].status === 'pending'), no));
      foot.append(ok, no);
    } else if (st === 'applied') {
      const bad = ids.filter((k) => S.cards[k].status === 'failed').length;
      foot.appendChild(el('span', bad ? 'wm2-failed' : 'wm2-verified',
        bad ? T('wm2.bundle_failed', { n: bad }) : T('wm2.written', { at: c._at || '' })));
    } else if (st === 'failed') {
      foot.appendChild(el('span', 'wm2-failed', T('wm2.write_failed') + (c._error ? ' · ' + (/^stale/.test(c._error) ? T('wm2.err_stale') : c._error) : '')));
    } else if (st === 'undone') {
      foot.appendChild(el('span', 'wm2-cnote', T('wm2.undone_note')));
    } else if (st === 'closed') {
      foot.appendChild(el('span', 'wm2-cnote', T('wm2.closed')));
    }
    if (foot.childNodes.length) box.appendChild(foot);
  }

  function stateText(c) {
    return T({ pending: 'wm2.st_pending', applied: 'wm2.st_applied', rejected: 'wm2.st_rejected', failed: 'wm2.st_failed',
               blocked_author: 'wm2.st_blocked', closed: 'wm2.st_closed', undone: 'wm2.st_undone' }[c.status] || 'wm2.st_pending');
  }

  // "Open the real thing" — ask the server to read the file NOW, not what the card says was written.
  function readbackBtn(box, c) {
    const b = el('button', 'wm2-btn ghost', T('wm2.readback')); b.type = 'button';
    b.addEventListener('click', async () => {
      const old = box.querySelector('.wm2-rb');
      if (old) { old.remove(); return; }
      PPUI.btnBusy(b, true);
      const res = await call('/readback' + q({ file: c.file, key: c.key || '' }));
      PPUI.btnBusy(b, false);
      const panel = el('div', 'wm2-rb');
      if (!res.ok) panel.appendChild(el('div', 'wm2-err', missing(res) ? T('wm2.readback_missing') : res.error));
      else {
        const d = res.data;
        panel.appendChild(el('div', 'wm2-mono wm2-rbfile', (d.file || c.file) + (d.key || c.key ? ' › ' + (d.key || c.key) : '')));
        if (d.exists === false) panel.appendChild(el('div', 'wm2-cnote', T('wm2.readback_absent')));
        let txt; try { txt = JSON.stringify(d.value, null, 2); } catch (_e) { txt = String(d.value); }
        panel.appendChild(el('pre', 'wm2-mono wm2-rbval', txt === undefined ? 'undefined' : txt));
      }
      box.appendChild(panel);
    });
    return b;
  }

  // Edit before confirming: the author's own value (stamped `author` and locked by the server).
  function editCard(box, c) {
    if (box.querySelector('.wm2-edit')) return;
    const asText = typeof c.after === 'string';
    const wrap = el('div', 'wm2-edit');
    const ta = el('textarea', 'wm2-editta');
    ta.value = asText ? c.after : JSON.stringify(c.after, null, 2);
    const hint = el('small', 'wm2-cnote', asText ? '' : T('wm2.edit_json'));
    const err = el('div', 'wm2-err'); err.hidden = true;
    const bar = el('div', 'wm2-card-f');
    const cancel = el('button', 'wm2-btn', T('common.cancel')); cancel.type = 'button';
    const save = el('button', 'wm2-btn primary', T('wm2.edit_confirm')); save.type = 'button';
    bar.append(save, cancel);
    wrap.append(ta, hint, err, bar);
    box.appendChild(wrap);
    ta.focus();
    cancel.addEventListener('click', () => wrap.remove());
    save.addEventListener('click', () => {
      let v = ta.value;
      if (!asText) {
        try { v = JSON.parse(ta.value); }
        catch (_e) { err.textContent = T('wm2.edit_bad_json'); err.hidden = false; return; }
      }
      const edits = {}; edits[c.id] = v;
      confirmCards([c.id], edits, save);
    });
  }

  async function confirmCards(ids, edits, btn) {
    ids = ids.filter((x) => S.cards[x] && S.cards[x].status === 'pending');
    if (!ids.length) return;
    if (btn) PPUI.btnBusy(btn, true);
    const body = { ids }; if (edits) body.edits = edits;
    const res = await call('/confirm', body);
    if (btn) PPUI.btnBusy(btn, false);
    if (!res.ok) {
      toast(res.status === 409 ? T('wm2.err_turn') : T('wm2.confirm_failed', { error: errText(res.code, res.error) }));
      return;
    }
    (res.data.results || []).forEach((r) => {
      const c = S.cards[r.id]; if (!c) return;
      if (edits && Object.prototype.hasOwnProperty.call(edits, r.id)) { c.after = edits[r.id]; delete c.view; }  // words were of the old value
      c._at = hms(r.at);
      if (r.seq != null) c._seq = r.seq;          // W4 · the author-log row — "undo the whole task"
      c._actual = r.actual;
      c._error = r.error || '';
      if (r.ok && r.read_back_ok) c.status = 'applied';
      else if (r.error === 'blocked_author') c.status = 'blocked_author';
      else c.status = 'failed';     // written but the file says otherwise, or not written at all → red
      paintAll(r.id);
    });
    // PLOTFIX 12-26 · a card that did not land is named, never hidden behind the ones that did
    const lost = (res.data.results || []).filter((r) => !(r.ok && r.read_back_ok));
    if (lost.length) {
      const nameOf = (r) => { const c = S.cards[r.id] || {}; return (c.address && (c.address[I18N.lang] || c.address.th)) || (c.view && c.view.title) || c.file || r.id; };
      toast(T('wm2.not_landed', { n: lost.length, list: lost.slice(0, 3).map(nameOf).join(' · ') + (lost.length > 3 ? ' …' : ''),
        why: /^stale/.test(lost[0].error || '') ? T('wm2.err_stale') : (lost[0].error || T('wm2.write_failed')) }), 9000);
    }
    repaintBundles(ids);
    repaintRuns();
    refreshSide();
    if (res.data.history) askSource();      // REALFOLK 12-30 · somebody new in a story of real history: the records are being read
  }

  async function rejectCards(ids, btn) {
    if (btn) PPUI.btnBusy(btn, true);
    const res = await call('/reject', { ids });
    if (btn) PPUI.btnBusy(btn, false);
    if (!res.ok) { toast(T('wm2.reject_failed', { error: errText(res.code, res.error) })); return; }
    ids.forEach((x) => { if (S.cards[x]) { S.cards[x].status = 'rejected'; paintAll(x); } });
    repaintBundles(ids);
    repaintRuns();
  }

  function repaintBundles(ids) {        // a bundle's head shows the state of all of it
    const seen = new Set();
    ids.forEach((x) => {
      const b = S.cards[x] && S.cards[x].bundle;
      if (!b || seen.has(b.id)) return;
      seen.add(b.id);
      Object.keys(S.cards).forEach((k) => { const y = S.cards[k]; if (y.bundle && y.bundle.id === b.id && y.bundle.head) paintAll(k); });
    });
  }

  function repaintRuns() { ALLR.forEach((r) => { S.rooms[r].runs.forEach((run) => { if (run.done) paintSum(run); }); paintAllBar(r); }); }

  // LOOPWING 10-18 (เจ้านาย: "การยืนยันก็ต้องทำทีละอัน … สร้างเป็นปุ่มยืนยันรวมขึ้นมาก็ได้ไม่ต้องตัดการยืนยันทีละอัน") · a
  // removal of ONE entry (a mark · an unlock · an outfit) the author asked for is confirmed with the rest — only a whole
  // file or a /ลบ bundle still waits for its own press (chat.plain_card on the server says the same)
  function plainCard(c) {
    if (c.mismatch) return false;                // MKUL MK2b · chat.plain_card says the same
    if (!c.big) return true;
    return c.op === 'remove' && !!c.key && !c.bundle && /(special_marks|unlocks|wardrobe)\.json$/.test(c.file || '');
  }
  async function confirmAll(cards, btn) {
    const gone = cards.filter((c) => c.op === 'remove');
    if (gone.length && !window.confirm(T('wm2.all_remove_ask', { n: gone.length,
      what: gone.slice(0, 6).map((c) => loc(c.address) || c.key).join('\n') }))) return;
    // UNLK2 U5 10-20 · a `big` card of ONE key (the adult layer · a mature switch) goes with the rest after one ask —
    // every adult card was `big`, so a round of them left the button grey and the author pressed 16 cards one by one
    // MAPFIX A 12-04 (เจ้านาย "ต้องกดไป 41 ป้ายจะบ้า") · a NEW file (the agent's one card per new place/person) is just
    // new — no ask; only a whole file written OVER what is there asks, once, with the rest
    const big = cards.filter((c) => c.big && c.op !== 'remove' && !newFile(c));
    if (big.length && !window.confirm(T('wm2.all_big_ask', { n: big.length,
      what: big.slice(0, 8).map((c) => loc(c.address) || (c.file + ' › ' + c.key)).join('\n') + (big.length > 8 ? '\n…' : '') }))) return;
    await confirmCards(cards.map((c) => c.id), null, btn);
  }
  // what one press of "confirm all" may carry: everything but a removal, a /ลบ bundle and a card still not what was asked
  function pressAll(c) {
    if (c.mismatch) return false;
    return plainCard(c) || (!!c.big && !c.bundle && c.op !== 'remove');   // MAPFIX A · a whole file too (was: one key only)
  }
  function newFile(c) { return !c.key && c.op === 'add'; }
  // one bar for the whole room: every card still waiting, whichever round made it — one press saves them all
  function paintAllBar(r) {
    const R = S.rooms[r];
    if (!R || !R.log) return;
    if (!R.allBar) { R.allBar = el('div', 'wm2-propose wm2-allbar'); R.allBar.hidden = true; }
    const b = R.allBar; b.textContent = '';
    const pend = Object.values(S.cards).filter((c) => c && (c.room === r || c.via === r) && c.status === 'pending' && pressAll(c)
                                                && !(c.bundle && !c.bundle.head));
    const runsWith = new Set(R.runs.filter((run) => run.cardIds.some((x) => S.cards[x] && S.cards[x].status === 'pending')));
    if (pend.length < 2 || runsWith.size < 2) { b.hidden = true; return; }
    b.hidden = false;
    const info = el('div', 'wm2-pinfo');
    info.appendChild(el('b', '', T('wm2.all_pending', { n: pend.length })));
    info.appendChild(el('span', 'wm2-pwhat', T('wm2.all_from', { n: runsWith.size })));
    const btn = el('button', 'wm2-btn primary', T('wm2.all_save', { n: pend.length })); btn.type = 'button';
    btn.addEventListener('click', () => confirmAll(pend, btn));
    const acts = el('div', 'wm2-pacts'); acts.appendChild(btn);
    b.append(info, acts);
    R.log.appendChild(b);                         // always last in the log (sticky at the bottom of the chat)
  }

  // ============================================================================
  //  CONFLICT (orange box) — the problem · where · 2-3 options, first = recommended
  // ============================================================================
  function conflictEl(run, k) {
    const box = el('div', 'wm2-conflict');
    box.appendChild(el('div', 'wm2-ctitle', T('wm2.conflict')));
    box.appendChild(el('div', 'wm2-cproblem', loc(k.problem)));
    if (k.address) box.appendChild(el('div', 'wm2-mono wm2-addr', loc(k.address)));
    const opts = el('div', 'wm2-copts');
    const skill = run.lastSkill;
    (k.options || []).forEach((o, i) => {
      const b = el('button', 'wm2-btn' + (i === 0 ? ' primary' : ''), loc(o.label) || show(o.value)); b.type = 'button';
      if (i === 0) b.appendChild(el('small', 'wm2-rec', T('wm2.recommended')));
      b.addEventListener('click', () => {
        if (S.busy) { toast(T('wm2.busy')); return; }
        opts.querySelectorAll('button').forEach((x) => { x.disabled = true; });
        b.classList.add('chosen');
        send(loc(o.label) || show(o.value), { skill, room: run.room });
      });
      opts.appendChild(b);
    });
    box.appendChild(opts);
    return box;
  }

  // ============================================================================
  //  HISTORY replay (§7 /history) and the orphan-pending block
  // ============================================================================
  function replayRow(room, h) {
    const run = newRun(room, h.message || '', { skill: h.skill, replay: true, deep: h.deep });
    if (h.kind === 'accept') run.root.classList.add('wm2-saverun');
    run.id = h.run || null;
    const trace = Array.isArray(h.trace) ? h.trace : [];
    // A card from an old round is live only while /pending still lists it; otherwise it was settled
    // somewhere (confirmed · rejected · undone) and this page cannot know which — it says "closed".
    trace.forEach((ev) => {
      if (ev && ev.type === 'cards') {
        (ev.cards || []).forEach((c) => {
          if (!c || !c.id || S.cards[c.id]) return;
          S.cards[c.id] = Object.assign({}, c, { status: c.status === 'pending' ? 'closed' : c.status });
        });
      }
      if (ev && ev.type !== 'done') onEvent(run, ev);
    });
    if (!trace.some((e) => e && e.type === 'answer') && h.answer) onEvent(run, { type: 'answer', text: h.answer });
    const done = trace.find((e) => e && e.type === 'done') || { type: 'done', summary: h.summary || null };
    finish(run, done);
    return run;
  }

  function orphanBlock(room, cards) {
    const run = newRun(room, '', { replay: true });
    run.root.classList.add('wm2-orphan');
    row(run, null, 'warn', T('wm2.orphan', { n: cards.length }));
    onEvent(run, { type: 'cards', cards });
    finish(run, { type: 'done', summary: { skills: 0, cards: cards.length, pending: cards.length, conflicts: 0 } });
    setOpen(run, true, true);   // nothing to read but the cards themselves
  }

  // ============================================================================
  //  SEND — POST /send, read the SSE stream
  // ============================================================================
  const field = $('#wm2-field');
  const sendBtn = $('#wm2-send');
  const undoBtn = $('#wm2-undo');
  const deepBox = $('#wm2-deep');
  const deepWarn = $('#wm2-deepwarn');
  let deepPref = false;                          // WINGCLAUDE W2 · saved per campaign in _Durable/wingman/prefs.json

  async function loadPrefs() {
    const r = await call('/prefs');
    if (r.ok && typeof r.data.deep === 'boolean') deepPref = r.data.deep;
    deepBox.checked = deepPref;
    deepWarn.hidden = !deepBox.checked;
  }

  deepBox.addEventListener('change', () => {
    deepPref = deepBox.checked;
    deepWarn.hidden = !deepBox.checked;
    call('/prefs', { deep: deepPref });
  });

  // WINGRULES 12-25 · the author's standing orders for this campaign: the count under the composer, a window to write them
  const ordBtn = $('#wm2-orders');
  function paintKeep(run, text) {
    const ans = (S.kept || {})[text];
    if (ans === false || !text) return;
    const box = run.keep || (run.keep = el('div', 'wm2-keep')); box.textContent = '';
    if (!box.isConnected) run.built.after(box);
    if (ans) { box.classList.add('ok'); box.appendChild(el('span', 'wm2-keep-t', '✓ ' + T('wm2.keep_done', { what: text }))); return; }
    box.appendChild(el('span', 'wm2-keep-t', T('wm2.keep_ask', { what: text })));
    const acts = el('span', 'wm2-brief-acts');
    const press = (yes) => async () => {
      acts.querySelectorAll('button').forEach((b) => { b.disabled = true; });
      const r = await call('/orders/keep', { text, yes });
      if (!r.ok) {
        acts.querySelectorAll('button').forEach((b) => { b.disabled = false; });
        toast(r.code === 'too_long' ? T('wm2.keep_full') : T('wm2.orders_failed')); return;
      }
      S.kept = Object.assign({}, S.kept, { [text]: yes });
      if (yes) { paintKeep(run, text); loadOrders(); } else { box.remove(); run.keep = null; }
    };
    const no = el('button', 'wm2-btn ghost', T('wm2.keep_no')); no.type = 'button'; no.addEventListener('click', press(false));
    const yes = el('button', 'wm2-btn primary', T('wm2.keep_yes')); yes.type = 'button'; yes.addEventListener('click', press(true));
    acts.append(no, yes); box.appendChild(acts);
  }
  async function loadOrders() {
    const r = await call('/orders');
    ordBtn.hidden = !(r.ok && S.agent);
    if (r.ok) S.kept = r.data.answered || {};
    if (r.ok) ordBtn.textContent = r.data.n ? T('wm2.orders_n', { n: r.data.n }) : T('wm2.orders');
    return r;
  }
  ordBtn.addEventListener('click', async () => {
    const r = await loadOrders();
    if (!r.ok) { toast(T('wm2.orders_failed')); return; }
    let base = r.data.text;
    const b = el('div');
    const ta = el('textarea', 'wm2-editta wm2-orders-ta'); ta.maxLength = r.data.max; ta.value = base;
    ta.placeholder = T('wm2.orders_ph'); ta.setAttribute('aria-label', T('wm2.orders_title'));
    const err = el('p', 'wm2-orders-err'); err.setAttribute('role', 'alert'); err.hidden = true;
    const acts = el('div', 'wm2-orders-acts');
    const no = el('button', 'wm2-btn ghost', T('common.cancel')); no.type = 'button';
    const yes = el('button', 'wm2-btn primary', T('common.save')); yes.type = 'button';
    no.addEventListener('click', closeSheet);
    yes.addEventListener('click', async () => {
      yes.disabled = true;
      const w = await call('/orders', { text: ta.value, base });
      yes.disabled = false;
      if (w.ok) { closeSheet(); loadOrders(); toast(T('wm2.orders_saved')); return; }
      if (w.code === 'changed') {                 // a card was confirmed meanwhile: show its lines, keep what is typed
        const now = await call('/orders');
        if (now.ok) {
          const mine = ta.value.split('\n').map((x) => x.trim()), was = base.split('\n').map((x) => x.trim());
          const add = now.data.text.split('\n').filter((x) => x.trim() && !mine.includes(x.trim()) && !was.includes(x.trim()));
          ta.value = [ta.value.trimEnd(), ...add].filter(Boolean).join('\n'); base = now.data.text;
        }
      }
      err.textContent = T(w.code === 'changed' ? 'wm2.orders_changed' : 'wm2.orders_failed'); err.hidden = false;
    });
    acts.append(no, yes);
    b.append(el('p', 'wm2-orders-p', T('wm2.orders_hint')), ta, err, acts);
    openSheet(T('wm2.orders_title'), b); ta.focus();
  });

  // WINGCLAUDE W3 · context meter + session divider (GET /context · POST /session/new)
  let ctxInfo = null;
  function romanNum(n) {
    const map = [[10, 'X'], [9, 'IX'], [5, 'V'], [4, 'IV'], [1, 'I']];
    let x = Math.max(1, n | 0), out = '';
    for (const [v, sym] of map) { while (x >= v) { out += sym; x -= v; } }
    return out;
  }
  function fmtTok(n) {
    n = Number(n) || 0;
    return n >= 1e6 ? (n / 1e6).toFixed(2) + 'M' : n >= 1000 ? Math.round(n / 1000) + 'k' : String(n);
  }
  function paintContext() {
    const box = $('#wm2-ctx'); if (!box) return;
    if (!ctxInfo) { box.hidden = true; return; }
    box.hidden = false;
    const pct = Number(ctxInfo.pct || 0);
    const lab = $('#wm2-ctx-label');
    if (lab) lab.textContent = T('wm2.ctx_used', { used: fmtTok(ctxInfo.used), win: fmtTok(ctxInfo.window),
                                                      pct: pct, cost: Number(ctxInfo.cost_usd || 0).toFixed(4) });
    const fill = $('#wm2-ctx-fill');
    if (fill) fill.style.width = Math.max(0, Math.min(100, pct)) + '%';
    const warnAt = Number(ctxInfo.warn_at || 0.60) * 100, sugAt = Number(ctxInfo.suggest_at || 0.75) * 100;
    box.classList.toggle('warn', pct >= warnAt && pct < sugAt);
    box.classList.toggle('suggest', pct >= sugAt);
    const ban = $('#wm2-ctx-banner');
    if (ban) {
      if (pct >= sugAt) { ban.hidden = false; ban.className = 'wm2-ctx-banner suggest'; ban.textContent = T('wm2.ctx_warn75', { pct: pct }); }
      else if (pct >= warnAt) { ban.hidden = false; ban.className = 'wm2-ctx-banner warn'; ban.textContent = T('wm2.ctx_warn60', { pct: pct }); }
      else { ban.hidden = true; ban.textContent = ''; ban.className = 'wm2-ctx-banner'; }
    }
  }
  async function loadContext() {
    const r = await call('/context');
    if (r.ok && r.data && r.data.ok) { ctxInfo = r.data; paintContext(); }
  }
  function sessionDivider(h) {
    const d = el('div', 'wm2-sessdiv');
    d.dataset.sess = h.id || '';
    d.appendChild(el('span', '', T('wm2.sess_divider', { no: romanNum(h.no || 1) })));
    return d;
  }
  const sessBtn = $('#wm2-sess-new');
  if (sessBtn) sessBtn.addEventListener('click', async () => {
    if (S.busy) return;
    if (!window.confirm(T('wm2.sess_confirm'))) return;
    sessBtn.disabled = true;
    try {
      const r = await call('/session/new', {});
      if (!r.ok) { toast(r.error || 'error'); sessBtn.disabled = false; return; }
      setTimeout(() => location.reload(), 50);
      return;
    } catch (e) { toast(String(e && e.message || e)); sessBtn.disabled = false; }
  });

  // "/name rest" → { skill, message }. Matched against this room's skill list by Thai/English name or id.
  function parseSlash(text, room) {
    const m = /^\/(\S+)\s*([\s\S]*)$/.exec(text);
    if (!m) return { skill: null, message: text };
    const list = S.skills[room] || [];
    const want = m[1].toLowerCase();
    const s = list.find((x) => String(x.id).toLowerCase() === want || loc(x.name).toLowerCase() === want);
    return s ? { skill: s.id, skillName: loc(s.name), message: m[2].trim() || loc(s.name) } : { skill: null, message: text };
  }
  function skillName(room, sid) {
    const s = (S.skills[room] || []).find((x) => x.id === sid);
    return s ? loc(s.name) : '';
  }

  async function send(text, opts) {
    if (S.agent) return sendAgent(text, opts);
    opts = opts || {};
    const room = opts.room || S.room;
    text = String(text || '').trim();
    if (!text || S.busy) return false;
    // 8C: a room's skill list loads lazily — a command sent before it arrived (the gate's fix button into another
    // room, a "/name" typed faster than the menu) was read as plain talk and named by its bare id
    await skillsFor(room);
    let skill = opts.skill || null, skillNm = skill ? skillName(room, skill) : '', message = text;
    if (!skill) { const p = parseSlash(text, room); skill = p.skill; skillNm = p.skillName || ''; message = p.message; }
    const deep = opts.deep != null ? !!opts.deep : deepBox.checked;
    if (room !== S.room) await setRoom(room);
    else await loadRoom(room);
    setBusy(true);
    const run = newRun(room, message, { skill, skillName: skillNm, deep });
    paintActs(room);            // the round before loses its regenerate while this one runs
    scrollEnd();
    const body = { room, message, deep, lang: I18N.lang };
    if (skill) body.skill = skill;
    const who = opts.who !== undefined ? opts.who : (room === 'npc' ? S.who : null);
    if (who) body.who = who;
    try {
      await K.streamPost(API + '/send', body, (ev) => onEvent(run, ev));
      if (!run.done) finish(run, { type: 'done' });   // the stream closed without its last word
      PPUI.aiOnline();
    } catch (e) {
      const code = e.code || (e.detail && e.detail.code) || '';
      if (code === 'not_v2') notV2();
      onEvent(run, { type: 'error', code: e.status === 409 ? (code || 'turn_in_flight') : code, error: e.status === 404 ? T('wm2.err_noroute') : e.message });
      finish(run, { type: 'done' });
      setOpen(run, true, true);   // a failed round stays open — the reason is the only thing to read
    } finally {
      setBusy(false);
      refreshSide();
      if (!run.replay) loadContext();
    }
    return true;
  }

  function setBusy(on) {
    S.busy = on;
    sendBtn.disabled = on;
    undoBtn.disabled = on;
    PPUI.btnBusy(sendBtn, on);
  }

  undoBtn.addEventListener('click', () => rewindLast());

  // 8F · IMPORT A FILE — a .txt/.md/.docx/.pdf, a SillyTavern card (.json/.png) or a lorebook into the room on screen; what
  // is typed in the field goes along as "where the story starts" (the cut). One round like /send (the room reads it back).
  const fileIn = $('#wm2-file');
  $('#wm2-attach').addEventListener('click', () => { if (!S.busy) fileIn.click(); });
  fileIn.addEventListener('change', async () => {
    const f = fileIn.files && fileIn.files[0];
    fileIn.value = '';
    if (!f || S.busy) return;
    const room = S.room;
    const iroom = S.agent ? (S.chip === 'all' ? 'world' : CHIP_ROOM(S.chip)) : room;   // W6 · the agent room imports into the chip's room
    const low = String(f.name || '').toLowerCase();
    if (/\.ppcard$/.test(low)) { await importCard(f, iroom); return; }                 // SHAREKIT ④ · a card from another world
    if (/\.(png|jpe?g|webp)$/.test(low)) { await importImage(f, room, iroom); return; } // ④ · a picture (a Tavern PNG card too)
    await loadRoom(room);
    setBusy(true);
    const run = newRun(room, T('wm2.import_msg', { name: f.name }), { skill: 'import_src', skillName: T('wm2.import_name') });
    const cut = field.value.trim(); field.value = ''; K.autosize(field);
    const fd = new FormData();
    fd.append('file', f); fd.append('room', iroom); fd.append('lang', I18N.lang);
    if (cut) fd.append('cut', cut);
    try {
      await K.streamPost(API + '/import/upload', fd, (ev) => onCardEvent(run, ev));
      if (!run.done) finish(run, { type: 'done' });
    } catch (e) {
      onEvent(run, { type: 'error', code: e.code || '', error: e.message });
      finish(run, { type: 'done' }); setOpen(run, true, true);
    } finally {
      endImport(run);
    }
  });

  // STCARD 12-31 · a SillyTavern card runs as an agent job (steps, stop, pause as usual); its draft opens on one page by itself
  function onCardEvent(run, ev) {
    if (ev.type === 'start' && ev.kind === 'agent') { run.agent = true; agentBusy(run); }
    const a = S.agentRun;
    if (a && a.run === run) {
      a.retry = ev.type === 'retry' ? ev : null;
      if (ev.type === 'tool' && ev.name !== 'check') { a.n += 1; const m = /^proposed (\d+) card/.exec(String(ev.result || '')); if (m) a.cards += +m[1]; }
      paintRuns();
    }
    onEvent(run, ev);
  }
  function endImport(run) {
    if (S.agentRun && S.agentRun.run === run) { agentBusy(null); paintBrief(); loadContext(); loadRuns(); } else setBusy(false);
    refreshSide();
    if (run.agent || run.error) askImport();
  }
  let impOpening = false;
  async function askImport() {                      // the page opens by itself once the draft is done, and again on the next visit
    if (!S.agent || S.busy || impOpening || document.getElementById('wm2-pack')) return;
    impOpening = true;
    try {
      const st = await call('/import/review');
      if (!st.ok || st.data.step !== 'review') return;
      toast(T('wm2.st_reading', { name: st.data.name }));
      const r = await call('/import/review' + q({ page: 1 }));
      if (r.ok && r.data.step === 'review' && !S.busy && !askOpen) openImport(r.data.page);
      else if (!r.ok) toast(errText(r.code, r.error));
    } finally { impOpening = false; }
  }
  function openImport(pg) {
    const old = document.getElementById('wm2-pack'); if (old) old.remove();
    const drop = new Set(), edit = {};               // edit: card → path → value
    const back = el('div', 'wm2-ask-back'); back.id = 'wm2-pack';
    const box = el('div', 'wm2-ask wm2-pack wm2-st'); box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-labelledby', 'wm2-st-title');
    const from = document.activeElement;
    const close = () => { back.remove(); document.removeEventListener('keydown', key); if (from && from.focus) from.focus(); };
    const key = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); close(); return; }
      if (e.key !== 'Tab') return;
      const f = Array.from(box.querySelectorAll('button, input, select, textarea')).filter((x) => !x.disabled && x.offsetParent);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    };
    const head = el('div', 'wm2-ask-h');
    const h = el('b', 'wm2-ask-title', T('wm2.st_title', { name: pg.name })); h.id = 'wm2-st-title';
    const x = el('button', 'wm2-btn ghost wm2-ask-x', '✕'); x.type = 'button'; x.setAttribute('aria-label', T('wm2.ask_close')); x.addEventListener('click', close);
    head.append(h, x);
    const top = el('div', 'wm2-pack-top');
    let pc = null;
    if (pg.ask_pc) {
      const lab = el('label', 'wm2-pack-f wm2-st-pc'); lab.appendChild(el('span', '', T('wm2.st_pc')));
      pc = el('input', ''); pc.type = 'text'; pc.maxLength = 80; pc.placeholder = T('wm2.st_pc_ph'); pc.value = S.stPc && S.stPc.id === pg.id ? S.stPc.name : '';      // typed before another opening was asked for
      pc.addEventListener('input', () => { S.stPc = { id: pg.id, name: pc.value }; }); lab.appendChild(pc); top.appendChild(lab);
    }
    if (pg.greetings.length) {
      const lab = el('label', 'wm2-pack-f wm2-st-greet'); lab.appendChild(el('span', '', T('wm2.st_greet')));
      const sel = el('select', '');
      pg.greetings.forEach((g, i) => { const o = el('option', '', i ? T('wm2.st_greet_n', { n: i + 1 }) + ' · ' + g.replace(/\s+/g, ' ').slice(0, 70) : T('wm2.st_greet_1')); o.value = String(i); sel.appendChild(o); });
      sel.value = String(pg.greet);
      const go = el('button', 'wm2-btn', T('wm2.st_greet_go')); go.type = 'button'; go.hidden = true;
      sel.addEventListener('change', () => { go.hidden = sel.value === String(pg.greet); });
      go.addEventListener('click', () => {
        if ((Object.keys(edit).length || drop.size) && !confirm(T('wm2.st_greet_ask'))) return;
        close(); regreet(pg, +sel.value);
      });
      lab.appendChild(sel); top.append(lab, go);
    }
    if (!pg.checked) top.appendChild(el('p', 'wm2-dim', T('wm2.st_unchecked')));
    if (pg.missing.length) top.appendChild(el('p', 'wm2-pack-bad', T('wm2.st_missing', { list: pg.missing.join(' · ') })));
    const body = el('div', 'wm2-st-body');
    pg.groups.forEach((g) => {
      const sec = el('section', 'wm2-st-g'); sec.dataset.kind = g.kind; sec.dataset.id = g.id;
      const hd = el('div', 'wm2-st-gh');
      hd.appendChild(el('b', '', T('wm2.st_' + g.kind) + (g.kind === 'opening' ? '' : ' · ' + (/\.json$/.test(g.title) ? stPart(g.title.split('/').pop().replace('.json', '')) : g.title))));
      if (g.noage) hd.appendChild(el('span', 'wm2-dim', T('wm2.st_noage')));
      if (g.new) {
        const out = el('button', 'wm2-btn ghost', T('wm2.pack_out')); out.type = 'button';
        out.addEventListener('click', () => {
          if (drop.has(g.id)) drop.delete(g.id); else drop.add(g.id);
          const gone = drop.has(g.id); sec.classList.toggle('out', gone); out.textContent = T(gone ? 'wm2.pack_in' : 'wm2.pack_out');
          sec.querySelectorAll('input, textarea, select').forEach((i) => { i.disabled = gone; });
        });
        hd.appendChild(out);
      }
      sec.appendChild(hd);
      const rest = el('details', 'wm2-pack-fold wm2-st-rest'); rest.appendChild(el('summary', '', T('wm2.st_rest', { n: g.rows.filter((r) => r.tech && !r.wrong).length })));
      let part = '';
      g.rows.forEach((r) => {
        const own = r.tech && !r.wrong, f = r.file.split('/').pop().replace('.json', '');
        if (!own && g.rows.some((x) => x.file !== r.file) && f !== part) { part = f; sec.appendChild(el('b', 'wm2-st-part', stPart(f))); }
        const lab = el('label', 'wm2-st-row' + (r.wrong ? ' bad' : ''));
        const name = el('span', 'wm2-st-k', stField(r)); 
        if (r.from) name.appendChild(el('small', 'wm2-st-tag by-' + r.from, T('wm2.st_from_' + r.from)));
        const cell = el('span', 'wm2-st-v');
        const was = String(r.value);
        const opts = r.ref ? pg.refs[r.ref] : typeof r.value === 'boolean' ? [['true', T('wm2.st_yes')], ['false', T('wm2.st_no')]] : null;
        const put = (v, same) => {
          const e = edit[r.card] = edit[r.card] || {}, p = JSON.stringify(r.path);
          if (same) delete e[p]; else e[p] = v;
          if (!Object.keys(e).length) delete edit[r.card];
        };
        if (opts) {
          const i = el('select', ''), now = r.ref ? r.id : was;
          opts.forEach((x) => { const o = el('option', '', x[1]); o.value = x[0]; i.appendChild(o); });
          i.value = now; i.addEventListener('change', () => put(i.value, i.value === now));
          cell.appendChild(i);
        } else {
          const num = typeof r.value === 'number', long = !num && (was.length > 60 || was.indexOf('\n') >= 0);
          const i = el(long ? 'textarea' : 'input', ''); if (long) i.rows = Math.min(9, Math.ceil(was.length / 80) + 1);
          if (num) { i.type = 'number'; i.step = 'any'; }
          i.value = was;
          i.addEventListener('input', () => put(i.value, i.value === was || (num && !i.value)));
          cell.appendChild(i);
        }
        if (r.wrong) cell.appendChild(el('small', 'wm2-pack-bad', T('wm2.st_wrong', { v: r.wrong })));
        lab.append(name, cell); (own ? rest : sec).appendChild(lab);
      });
      if (rest.children.length > 1) sec.appendChild(rest);
      body.appendChild(sec);
    });
    const foot = el('div', 'wm2-ask-foot');
    foot.appendChild(el('span', 'wm2-ask-hint', T('wm2.st_note')));
    const later = el('button', 'wm2-btn ghost', T('wm2.st_later')); later.type = 'button'; later.addEventListener('click', close);
    const bin = el('button', 'wm2-btn ghost', T('wm2.st_drop')); bin.type = 'button';
    bin.addEventListener('click', async () => {
      if (!confirm(T('wm2.st_drop_ask'))) return;
      const r = await call('/import/review', { drop: pg.id });
      if (!r.ok) { toast(errText(r.code, r.error)); return; }
      close(); reloadAgent();
    });
    const go = el('button', 'wm2-btn primary wm2-pack-save', T('wm2.pack_save')); go.type = 'button';
    go.addEventListener('click', async () => {
      if (pc && !pc.value.trim()) { toast(T('wm2.st_pc_need')); pc.focus(); return; }
      const ed = {}; Object.keys(edit).forEach((c) => { ed[c] = Object.keys(edit[c]).map((p) => [JSON.parse(p), edit[c][p]]); });
      PPUI.btnBusy(go, true);
      const r = await call('/import/review', { accept: { id: pg.id, pc: pc ? pc.value.trim() : '', drop: Array.from(drop), edit: ed } });
      PPUI.btnBusy(go, false);
      if (!r.ok) { toast(r.status === 409 ? T('wm2.err_turn') : (r.error || T('wm2.source_failed'))); return; }
      close();
      const d = r.data;
      await reloadAgent();
      importSaved(d);
    });
    foot.append(bin, later, go);
    box.append(head, top, body, foot); back.appendChild(box); document.body.appendChild(back);
    document.addEventListener('keydown', key);
    (pc || go).focus();
  }
  function stPart(f) { const t = T('wm2.st_p_' + f); return t === 'wm2.st_p_' + f ? f.replace(/_/g, ' ') : t; }
  function stField(r) {                              // the last named part of the field, in the author's language where the app has one
    const parts = r.field.split('.').filter((x) => x && !/^\d+$/.test(x));
    const k = parts[parts.length - 1] || r.file.split('/').pop().replace('.json', '');
    const t = T('wm2.st_f_' + k);
    return t === 'wm2.st_f_' + k ? k.replace(/_/g, ' ') : t;
  }
  async function reloadAgent() {
    const R = S.rooms.agent;
    R.log.textContent = ''; R.runs = []; R.loaded = false; S.cards = {};
    await loadAgent(); refreshSide();
  }
  function importSaved(d) {
    const run = newRun('agent', '', { replay: true }); run.agent = true; run.tags = ['npc', 'world']; run.root.dataset.tags = 'npc world';
    const bad = d.failed || [];
    const line = row(run, null, bad.length ? 'warn' : 'ok', bad.length ? T('wm2.pack_partial', { n: d.applied, m: bad.length, list: bad.slice(0, 4).map((x) => x.file).join(', ') })
      : T(d.ready ? 'wm2.st_ready' : 'wm2.st_saved', { n: d.applied, list: (d.needs || []).join(' · ') }));
    finish(run, { type: 'done', summary: { skills: 0, cards: 0, pending: 0, conflicts: 0 } }); setOpen(run, true, true);
    if (d.seq == null) return;
    const b = el('button', 'wm2-btn ghost', T('wm2.undo_task')); b.type = 'button';
    b.addEventListener('click', async () => {
      if (!confirm(T('wm2.undo_task_ask'))) return;
      PPUI.btnBusy(b, true);
      const r = await call('/undo', { seq: d.seq });
      PPUI.btnBusy(b, false);
      if (!r.ok || r.data.ok === false) { toast(r.status === 409 ? T('wm2.err_turn') : T('wm2.undo_failed', { error: errText(r.code, (r.data && r.data.error) || r.error) })); return; }
      b.remove(); toast(T('wm2.undone')); refreshSide();
    });
    line.after(b); scrollEnd();
  }
  async function regreet(pg, n) {
    const run = newRun('agent', T('wm2.st_greet_msg', { n: n + 1, name: pg.name }), {}); run.agent = true;
    try {
      await K.streamPost(API + '/import/review', { greet: { id: pg.id, n }, lang: I18N.lang }, (ev) => onCardEvent(run, ev));
      if (!run.done) finish(run, { type: 'done' });
    } catch (e) {
      onEvent(run, { type: 'error', code: e.code || '', error: e.message }); finish(run, { type: 'done' }); setOpen(run, true, true);
    } finally { endImport(run); }
  }
  window.PPImport = { open: openImport, ask: askImport };      // UI live tests

  // SHAREKIT ④ · who a picture belongs to: the PC room → the PC · a person's chip / the NPC room's chosen person → them
  function picWho(iroom) {
    if (iroom === 'pc') return 'pc';
    if (S.agent) { const c = String(S.chip || ''); return c.indexOf('npc:') === 0 ? c.slice(4) : ''; }
    return iroom === 'npc' ? (S.who || '') : '';
  }
  // a .ppcard → waiting cards (no model) · then a question for the Wingman waits in the field: a home, a job and a
  // routine that fit THIS world — the author reads it and sends it (talk first, Q8)
  async function importCard(f, iroom) {
    const fd = new FormData();
    fd.append('file', f); fd.append('as', iroom === 'pc' ? 'pc' : 'npc');
    setBusy(true);
    let res = null;
    try {
      const r = await fetch(API + '/import/card', { method: 'POST', body: fd });
      res = await r.json().catch(() => ({}));
      if (!r.ok || !res.ok) throw new Error(res.error || T('wm2.card_failed'));
    } catch (e) { setBusy(false); toast(e.message || T('wm2.card_failed')); return; }
    setBusy(false);
    toast(T('wm2.card_in', { name: res.name, n: (res.cards || []).length }));
    await pickUpPending(res.room, S.agent ? S.room : null);
    refreshSide();
    field.value = T(res.room === 'pc' ? 'wm2.card_ask_pc' : 'wm2.card_ask', { name: res.name });
    K.autosize(field); field.focus();
  }
  // a picture → the person's card picture (when one is chosen) · the Wingman's model reads the looks when it can see;
  // when it cannot, it says so and the field asks the author to describe them (Q10)
  async function importImage(f, room, iroom) {
    const who = picWho(iroom);
    await loadRoom(room);
    setBusy(true);
    const run = newRun(room, T('wm2.image_msg', { name: f.name }), { skill: 'import_src', skillName: T('wm2.import_name') });
    const cut = field.value.trim(); field.value = ''; K.autosize(field);
    const fd = new FormData();
    fd.append('file', f); fd.append('room', iroom); fd.append('lang', I18N.lang);
    if (who) fd.append('who', who);
    if (cut) fd.append('cut', cut);
    const pic = await PPUI.shrinkPic(f);
    if (pic) fd.append('pic', pic);
    let blind = null;
    try {
      await K.streamPost(API + '/import/image', fd, (ev) => { if (ev && ev.type === 'no_vision') blind = ev; else onCardEvent(run, ev); });
      if (!run.done) finish(run, { type: 'done' });
    } catch (e) {
      onEvent(run, { type: 'error', code: e.code || '', error: e.message });
      finish(run, { type: 'done' }); setOpen(run, true, true);
    } finally {
      endImport(run);
    }
    if (blind) {
      const name = blind.who ? personName(blind.who) : '';
      onEvent(run, { type: 'error', code: 'no_vision', error: T(blind.saved ? 'wm2.no_vision_saved' : 'wm2.no_vision', { model: blind.model || '?', name }) });
      setOpen(run, true, true);
      field.value = name ? T('wm2.describe_who', { name }) : T('wm2.describe');
      K.autosize(field); field.focus();
    }
  }

  sendBtn.addEventListener('click', () => {
    if (S.agentRun) { if (field.value.trim()) sayAgent(); else stopAgent(); return; }   // while a job runs: send into it, or stop it
    const v = field.value; if (!v.trim() || S.busy) return;
    field.value = ''; K.autosize(field);
    send(v);
  });

  // ============================================================================
  //  "/" SKILL MENU — grouped, arrows / Enter / Esc, pops above the composer
  // ============================================================================
  const menu = $('#wm2-skillmenu');
  let menuItems = [], menuIdx = 0;

  async function skillsFor(room) {
    if (S.skills[room] !== undefined) return S.skills[room];
    const res = await call('/skills' + q({ room, lang: I18N.lang }));
    const list = res.ok ? (Array.isArray(res.data) ? res.data : (res.data.skills || [])) : null;
    S.skills[room] = list;
    return list;
  }

  async function openMenu() {
    const m = /^\/(\S*)$/.exec(field.value);
    if (!m || S.agent) { closeMenu(); return; }   // W4 · the agent has no skill menu
    const room = S.room;
    const list = await skillsFor(room);
    if (room !== S.room || !/^\/(\S*)$/.test(field.value)) return;   // the reader moved on while it loaded
    const want = m[1].toLowerCase();
    menu.textContent = '';
    if (!list) { menu.appendChild(el('div', 'wm2-menunone', T('wm2.skills_missing'))); menuItems = []; menu.hidden = false; return; }
    const hits = list.filter((s) => !want || String(s.id).toLowerCase().includes(want) || loc(s.name).toLowerCase().includes(want));
    menuItems = [];
    if (!hits.length) { menu.appendChild(el('div', 'wm2-menunone', T('wm2.skills_none'))); menu.hidden = false; return; }
    const groups = [];
    hits.forEach((s) => {
      const g = loc(s.group) || T('wm2.group_other');
      let G = groups.find((x) => x.name === g);
      if (!G) { G = { name: g, items: [] }; groups.push(G); }
      G.items.push(s);
    });
    groups.forEach((G) => {
      menu.appendChild(el('div', 'wm2-mgroup', G.name));
      G.items.forEach((s) => {
        const it = el('div', 'wm2-mitem'); it.setAttribute('role', 'option');
        it.appendChild(el('span', 'wm2-mono wm2-mname', '/' + loc(s.name)));
        it.appendChild(el('span', 'wm2-mdesc', loc(s.desc)));
        if (s.gate === 'red') it.appendChild(el('span', 'wm2-mgate', T('wm2.must')));
        it.addEventListener('mousedown', (e) => { e.preventDefault(); pickSkill(s); });
        it._skill = s;
        menuItems.push(it);
        menu.appendChild(it);
      });
    });
    menuIdx = 0; markMenu();
    menu.hidden = false;
  }
  function markMenu() {
    menuItems.forEach((x, i) => { x.classList.toggle('on', i === menuIdx); x.setAttribute('aria-selected', i === menuIdx ? 'true' : 'false'); });
    const cur = menuItems[menuIdx]; if (cur && cur.scrollIntoView) cur.scrollIntoView({ block: 'nearest' });
  }
  function closeMenu() { menu.hidden = true; menuItems = []; }
  function pickSkill(s) {
    field.value = '/' + loc(s.name) + ' ';
    closeMenu(); field.focus();
    K.autosize(field);
  }

  field.addEventListener('input', () => { K.autosize(field); openMenu(); });
  field.addEventListener('keydown', (e) => {
    if (!menu.hidden && menuItems.length) {
      if (e.key === 'ArrowDown') { e.preventDefault(); menuIdx = (menuIdx + 1) % menuItems.length; markMenu(); return; }
      if (e.key === 'ArrowUp') { e.preventDefault(); menuIdx = (menuIdx - 1 + menuItems.length) % menuItems.length; markMenu(); return; }
      if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); pickSkill(menuItems[menuIdx]._skill); return; }
    }
    if (!menu.hidden && e.key === 'Escape') { e.preventDefault(); closeMenu(); return; }
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!S.agentRun || field.value.trim()) sendBtn.click(); }   // Enter never stops a job
  });
  field.addEventListener('blur', () => setTimeout(closeMenu, 120));

  // ============================================================================
  //  RIGHT PANEL — gate · completeness · change log · ▶
  // ============================================================================
  const startBtn = $('#wm2-start');
  startBtn.addEventListener('click', () => {
    if (startBtn.disabled) return;
    location.href = 'play.html?id=' + encodeURIComponent(id) + '&go=1';   // UIPASS A1 · the play page starts at once
  });

  // ---- the side panel folds to a rail (เจ้านาย 10-09): the gate light + ▶ stay; remembered across pages ----
  const grid = $('.wm2-grid'), side = $('#wm2-side'), railStart = $('#wm2-rail-start');
  const sideFoldBtn = $('#wm2-side-fold'), sideOpenBtn = $('#wm2-side-open');
  function setFold(on, save) {
    grid.classList.toggle('side-folded', on);
    side.classList.toggle('folded', on);
    sideFoldBtn.setAttribute('aria-expanded', String(!on));
    sideOpenBtn.setAttribute('aria-expanded', String(!on));
    if (save) {
      lsSet('pp.wm2.sidefold', on ? '1' : '0');
      (on ? sideOpenBtn : sideFoldBtn).focus();
    }
  }
  sideFoldBtn.addEventListener('click', () => setFold(true, true));
  sideOpenBtn.addEventListener('click', () => { setFold(false, true); loadLog(); });
  railStart.addEventListener('click', () => startBtn.click());
  setFold(lsGet('pp.wm2.sidefold') === '1', false);
  const GATE_SYMBOL = { ok: '✓', yellow: '!', red: '×', unknown: '?' };
  function paintReadiness(level, heading, shortLevel = level) {
    const symbol = GATE_SYMBOL[level];
    const railLight = $('#wm2-rail-light'), railLabel = $('#wm2-rail-label');
    $('#wm2-gate').className = 'wm2-gate ' + level;
    $('#wm2-gate-head').textContent = heading;
    $('#wm2-gate-symbol').textContent = symbol;
    railLight.className = 'wm2-rail-light ' + level;
    railLight.textContent = symbol;
    railLabel.textContent = T('wm2.rail_' + shortLevel);
    sideOpenBtn.setAttribute('aria-label', T('wm2.side_open') + ' · ' + railLabel.textContent);
    sideOpenBtn.title = T('wm2.side_open') + ' · ' + heading;
    railStart.disabled = startBtn.disabled;
    railStart.title = startBtn.title || T('wm2.start');
  }

  const panelTabs = [...side.querySelectorAll('.wm2-ptab')];
  panelTabs.forEach((b) => b.addEventListener('click', () => {
    panelTabs.forEach((tab) => {
      tab.classList.toggle('active', tab === b);
      tab.setAttribute('aria-selected', String(tab === b));
      tab.tabIndex = tab === b ? 0 : -1;
    });
    $('#wm2-pane-done').hidden = b.dataset.ptab !== 'done';
    $('#wm2-pane-log').hidden = b.dataset.ptab !== 'log';
    $('#wm2-pane-sheet').hidden = b.dataset.ptab !== 'sheet';
    $('#wm2-pane-canon').hidden = b.dataset.ptab !== 'canon';
    $('#wm2-pane-world').hidden = b.dataset.ptab !== 'world';
    if (b.dataset.ptab === 'world' && window.PPWorldline) PPWorldline.refresh();
    if (b.dataset.ptab === 'canon') loadCanonTab();
    if (b.dataset.ptab === 'log') loadLog();
    if (b.dataset.ptab === 'sheet') loadSheetTab();
  }));

  side.querySelector('.wm2-ptabs').addEventListener('keydown', (event) => {
    const index = panelTabs.indexOf(event.target);
    if (index < 0) return;
    const last = panelTabs.length - 1;
    const target = { ArrowLeft: (index + last) % panelTabs.length,
                     ArrowRight: (index + 1) % panelTabs.length, Home: 0, End: last }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    panelTabs[target].focus();
    panelTabs[target].click();
  });

  // 10-10 (เจ้านาย: "ฉันต้องการเห็นค่าสถานะโดยละเอียด … ค่าความสัมพันธ์ … ร่างกาย … บุคลิกนิสัย") · the panel's third tab:
  // pick a person (the PC first, then the cast), their whole sheet right here — numbers, bars and words (sheetview.js
  // mount, the same reader the play screen's author view uses). Redrawn after every save while the tab is open.
  // FANFIC2 FF4 · the original's timeline: opened by hand, a fanfic save only; what lies ahead stays folded (G6)
  async function loadCanonTab() {
    const host = $('#wm2-pane-canon');
    const r = await call('/timeline' + q({ lang: I18N.lang }));
    const t = (r.ok && r.data.timeline) || {};
    host.textContent = '';
    if (!t.arc && !t.so_far) { host.appendChild(el('p', 'wm2-dim', T('wm2.canon_none'))); return; }
    const sec = (key, rows, note) => {
      host.appendChild(el('b', 'wm2-canon-h', T(key)));
      if (!rows.length) host.appendChild(el('p', 'wm2-dim', T('wm2.canon_empty')));
      rows.forEach((x) => {
        const d = el('div', 'wm2-canon-row');
        d.append(el('small', 'wm2-dim', T('wm2.canon_day', { n: x.day })), el('span', '', x.what));
        if (note && x.how) d.appendChild(el('small', 'wm2-dim', x.how));
        host.appendChild(d);
      });
    };
    host.appendChild(el('b', 'wm2-canon-h', T('wm2.canon_now', { arc: t.arc })));
    if (t.so_far) host.appendChild(el('p', '', t.so_far));
    sec('wm2.canon_done', t.done || []);
    sec('wm2.canon_changed', t.changed || [], true);
    const n = (t.ahead || []).length;
    if (n) {
      const b = el('button', 'wm2-btn ghost', T('wm2.canon_ahead', { n })); b.type = 'button';
      b.addEventListener('click', () => { b.remove(); sec('wm2.canon_ahead_h', t.ahead);
        if ((t.outline || []).length) { host.appendChild(el('b', 'wm2-canon-h', T('wm2.canon_outline'))); host.appendChild(el('p', 'wm2-dim', t.outline.join(' · '))); } });
      host.appendChild(b);
    }
  }

  function showSheetTab(who) {
    if (who) S.sheetWho = who;
    const b = document.querySelector('.wm2-ptab[data-ptab="sheet"]');
    if (b) b.click();
  }

  async function loadSheetTab() {
    const pick = $('#wm2-sheetpick'), host = $('#wm2-sheethost');
    const list = await PPSheet.people();
    pick.textContent = '';
    if (!list.length) { host.textContent = ''; host.appendChild(el('div', 'wm2-cnote', T('wm2.sheet_nobody'))); return; }
    if (!list.some((p) => p.id === S.sheetWho)) S.sheetWho = list[0].id;
    list.forEach((p) => {
      const b = el('button', 'wm2-sheetwho' + (p.id === S.sheetWho ? ' on' : '') + (p.dead ? ' dead' : ''),
                   (p.kind === 'pc' ? '★ ' : '') + p.name + (p.dead ? ' †' : '')); b.type = 'button';
      b.dataset.who = p.id;
      b.addEventListener('click', () => { S.sheetWho = p.id; loadSheetTab(); });
      pick.appendChild(b);
    });
    await PPSheet.mount(host, S.sheetWho);
  }

  const GLYPH = { set: '✓', default: '○', unset: '', check: '!', missing: '×' };

  // WINGCLAUDE W4 · save health: GET /health → red banner with errors + "ย้อนกลับ" / "ซ่อมให้"; ▶ blocked while broken
  async function loadHealth() {
    const r = await call('/health');
    const h = r.ok && r.data ? r.data : null;
    S.health = h;
    const ban = $('#wm2-health-banner');
    if (!ban) return h;
    if (h && h.ok === false) {
      const errs = (h.errors && h.errors.length ? h.errors : ((h.broken && h.broken.errors) || []));
      $('#wm2-health-text').textContent = T('wm2.health_broken', { what: errs.slice(0, 3).join(' · ') });
      ban.hidden = false;
    } else {
      ban.hidden = true;
    }
    return h;
  }
  (function wireHealth() {
    const rest = $('#wm2-health-restore'), fixb = $('#wm2-health-fix');
    if (rest) rest.addEventListener('click', async () => {
      if (!window.confirm(T('wm2.health_restore_confirm'))) return;
      rest.disabled = true;
      const r = await call('/restore', {});
      if (r.ok) { toast(T('wm2.health_restored')); setTimeout(() => location.reload(), 50); }
      else { toast(r.error || T('wm2.health_failed')); rest.disabled = false; }
    });
    if (fixb) fixb.addEventListener('click', () => {
      const h = S.health || {};
      const errs = ((h.errors && h.errors.length ? h.errors : ((h.broken && h.broken.errors) || [])) || []).slice(0, 4).join(' · ');
      send(T('wm2.fix_broken_msg', { what: errs || 'save broken' }));
    });
  })();

  async function loadGate() {
    const body = $('#wm2-gate-body'), fix = $('#wm2-gate-fix');
    const res = await call('/gate');
    body.textContent = ''; fix.hidden = true;
    if (!res.ok) {
      S.gate = null;
      startBtn.disabled = false;     // the server's own ▶ check (v2_begin) still stands behind the button
      startBtn.title = '';
      renderDone(null);
      paintReadiness('unknown', T('wm2.gate_unknown'));
      return;
    }
    const g = res.data.gate || res.data;
    S.gate = g;
    const items = Array.isArray(g.items) ? g.items : [];
    const red = items.filter((i) => i.level === 'red' && i.missing !== false);
    const yellow = items.filter((i) => i.level === 'yellow' && i.missing !== false);
    const level = g.level === 'red' || g.level === 'yellow' ? g.level : 'ok';
    const missing = level === 'red' ? red : level === 'yellow' ? yellow : [];
    if (missing.length) {
      const list = el('ul', 'wm2-gate-list');
      missing.forEach((item) => list.appendChild(el('li', '', loc(item.label))));
      body.appendChild(list);
    }
    if (level === 'red') {
      const fixable = red.find((i) => i.fix_skill);
      if (fixable) {
        fix.hidden = false;
        // UIPASS A3 · still one item per press (Wingman does one thing at a time) — the button now names it and
        // how many are left; the gate reloads after each confirm, so it moves on to the next item by itself
        fix.textContent = T('wm2.gate_fix_item', { what: loc(fixable.label), n: red.length });
        fix.onclick = () => fixWith(fixable);
      }
    }
    startBtn.disabled = g.level === 'red';
    startBtn.title = g.level === 'red' ? T('wm2.start_blocked') : '';
    renderDone(g.completeness);
    const hc = await loadHealth();
    if (hc && hc.ok === false) {
      startBtn.disabled = true;
      startBtn.title = T('wm2.start_blocked_health');
      paintReadiness('red', T('wm2.health_broken_short'), 'broken');
    } else {
      paintReadiness(level, T(level === 'red' ? 'wm2.gate_blocked' : 'wm2.gate_' + level));
    }
    if (!$('#wm2-pane-sheet').hidden) loadSheetTab();   // 10-10 · a save changed the numbers — the open sheet follows
  }

  // "Let Wingman set it" — the gate item's own skill, in its own room.
  function fixWith(item) {
    const parts = String(item.fix_skill).split('/');
    const room = parts.length > 1 && ROOMS.indexOf(parts[0]) >= 0 ? parts[0] : S.room;
    send(T('wm2.fix_msg', { what: loc(item.label) }), { room, skill: parts[parts.length - 1] });
  }

  // W11 (10-10 · เจ้านาย "ตอนนี้ตาบอดเพราะไม่เห็นว่าค่าสถานะคืออะไร") · one character's whole sheet, the author's
  // view: every value the engine holds, as the number AND the word the game shows (GET /sheet — read-only).
  function sheetBtn(who) {
    const b = el('button', 'wm2-btn ghost wm2-sheetopen', T('wm2.sheet_open')); b.type = 'button';
    b.addEventListener('click', () => openSheet(who));
    return b;
  }

  function openSheet(who) { showSheetTab(who); }   // 10-10 · the button now opens the panel's ค่าสถานะ tab at that person

  // W5 (10-10 · เจ้านาย "คนใช้ครั้งแรกเจอแบบนี้จะไม่รอ ควรเห็นใน UI") · the mature row flips Meta.mature in one press — the
  // same field /ภาพรวม writes; the age wall still guards every scene. The mature-only skills appear on the next redraw.
  function matureToggle(r, on) {
    const b = el('button', 'wm2-btn ghost wm2-mtoggle', T(on ? 'wm2.mature_off' : 'wm2.mature_on')); b.type = 'button';
    b.addEventListener('click', async () => {
      b.disabled = true;
      let ok = false;
      try {
        const res = await fetch('/api/v2/mature', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                    body: JSON.stringify({ mature: !on }) });
        ok = res.ok;
      } catch (_e) { ok = false; }
      toast(T(ok ? (on ? 'wm2.mature_now_off' : 'wm2.mature_now_on') : 'wm2.mature_fail'));
      S.skills = {};                                 // the / menus re-read lazily: the mature-only skills show or hide
      await loadGate();
      b.disabled = false;
    });
    r.appendChild(b);
  }

  function renderDone(groups) {
    const host = $('#wm2-done');
    host.textContent = '';
    if (!Array.isArray(groups)) { host.appendChild(el('div', 'wm2-cnote', T('wm2.done_missing'))); $('#wm2-legend').hidden = true; return; }
    groups.forEach((G) => {
      // UIPASS A2 · a group whose every row is filled folds to one line (✓ name · n/n); a group with a gap stays open.
      // <details> keeps it one click to look inside — the author's sheet is never hidden, only folded.
      const its = G.items || [];
      const full = its.length > 0 && its.every((it) => it.status === 'set' || it.status === 'default');
      // …and so does one whose gaps are all optional (nothing ✕ required, nothing ! to check) — it shows "n/m" instead
      const need = its.some((it) => it.status === 'missing' || it.status === 'check');
      const filled = its.filter((it) => it.status === 'set' || it.status === 'default').length;
      const sec = el('details', 'wm2-dgroup' + (full ? ' full' : ''));
      sec.open = need;
      const head = el('summary', 'wm2-dghead', loc(G.label));
      if (!need && its.length) head.appendChild(el('span', 'wm2-dgfull' + (full ? '' : ' part'), (full ? '✓ ' : '') + filled + '/' + its.length));
      sec.appendChild(head);
      its.forEach((it) => {
        const r = el('div', 'wm2-ditem');
        r.dataset.status = it.status || 'unset';
        r.appendChild(el('span', 'wm2-glyph ' + (it.status || 'unset'), GLYPH[it.status] != null ? GLYPH[it.status] : ''));
        const lb = el('span', 'wm2-dlabel', loc(it.label));
        r.appendChild(lb);
        const sm = el('span', 'wm2-dsum', it.summary || '');
        if (it.by) sm.title = T('wm2.by_' + it.by);
        r.appendChild(sm);
        if (it.id === 'mature') matureToggle(r, it.summary === 'on');   // W5 · one press, no confirm
        sec.appendChild(r);
      });
      if (G.id === 'pc') sec.appendChild(sheetBtn('pc'));   // W11 · the PC's whole sheet
      if (G.id === 'start') {                         // W8 · v1 had a "let the AI draft the opening" button; v2 needed a typed /command
        const b = el('button', 'wm2-btn ghost wm2-opendraft', T('wm2.opening_draft')); b.type = 'button';
        b.title = T('wm2.opening_draft_tip');
        b.addEventListener('click', () => send(T('wm2.opening_draft_msg'), { room: 'world', skill: 'opening' }));
        sec.appendChild(b);
      }
      if (G.id === 'lore') {                          // K5 · the world book itself — BOOK 10-22: read · edit · remove in the 📖 window
        const b = el('button', 'wm2-btn ghost wm2-bookopen', T('wm2.book_open')); b.type = 'button';
        b.addEventListener('click', () => PPStoryBook.open('lore'));
        sec.appendChild(b);
      }
      host.appendChild(sec);
    });
    const lg = $('#wm2-legend');
    lg.hidden = false; lg.textContent = '';
    ['set', 'default', 'unset', 'check', 'missing'].forEach((s) => {
      const x = el('span', 'wm2-lg');
      x.append(el('span', 'wm2-glyph ' + s, GLYPH[s]), document.createTextNode(T('wm2.status_' + s)));
      lg.appendChild(x);
    });
  }

  async function loadLog() {
    const host = $('#wm2-log');
    const room = S.room;
    const res = await call('/log' + q({ room: room === 'agent' ? '' : room }));
    if (room !== S.room) return;
    if (res.ok) syncFromLog(Array.isArray(res.data) ? res.data : (res.data.log || res.data.rows || []));
    if ($('#wm2-pane-log').hidden) return;
    host.textContent = '';
    if (!res.ok) { host.appendChild(el('div', 'wm2-cnote', missing(res) ? T('wm2.log_missing') : T('wm2.log_failed'))); return; }
    const rows = Array.isArray(res.data) ? res.data : (res.data.log || res.data.rows || []);
    if (!rows.length) { host.appendChild(el('div', 'wm2-cnote', T('wm2.log_empty'))); return; }
    rows.forEach((r) => host.appendChild(logRow(r)));
  }

  // The log is the truth about a card after its round: a row that was undone turns its cards "undone"; a row
  // still standing turns a replayed card ("closed" — the page could not tell) into "applied".
  function syncFromLog(rows) {
    rows.forEach((r) => {
      if (String(r.op || '') === 'wingman.undo') return;
      (r.cards || []).forEach((cid) => {
        const c = S.cards[cid];
        if (!c) return;
        if (r.seq != null && r.undone_by == null) c._seq = r.seq;   // W4 · undo the whole task
        const want = r.undone_by != null ? 'undone' : (c.status === 'closed' && r.read_back_ok ? 'applied' : c.status);
        if (want === c.status || !(c.status === 'applied' || c.status === 'closed')) return;
        c.status = want;
        if (want === 'applied' && !c._at) c._at = hms(r.at);
        paintAll(cid);
      });
    });
    if (S.agent) repaintRuns();                 // W4 · a replayed run's "undo the whole task" needs the seq the log gave
  }

  function logRow(r) {
    const d = el('div', 'wm2-lrow');
    const undo = String(r.op || '') === 'wingman.undo';
    const head = el('div', 'wm2-lhead');
    head.appendChild(el('span', 'wm2-badge ' + (undo ? 'remove' : 'edit'), undo ? T('wm2.log_undo') : T('wm2.log_write')));
    if (r.skill) head.appendChild(el('span', 'wm2-mono wm2-skilltag', '/' + (skillName(r.room || S.room, r.skill) || r.skill)));
    head.appendChild(el('small', 'wm2-lat', hms(r.at)));
    d.appendChild(head);
    const where = (Array.isArray(r.before) ? r.before : []).map((b) => b.file + (b.key ? ' › ' + b.key : ''));
    if (where.length) d.appendChild(el('div', 'wm2-mono wm2-addr', where.join(' · ')));
    const meta = el('div', 'wm2-lmeta');
    // the one who pressed confirm (always the author today) — not the "who set it" stamp words
    if (r.confirmed_by) meta.appendChild(el('span', '', r.confirmed_by === 'author' ? T('wm2.log_by_author') : T('wm2.log_by', { who: r.confirmed_by })));
    if (r.read_back_ok === true) meta.appendChild(el('span', 'wm2-verified', T('wm2.log_verified')));
    if (r.read_back_ok === false) meta.appendChild(el('span', 'wm2-failed', T('wm2.write_failed')));
    if (undo && r.undo_of != null) meta.appendChild(el('span', '', T('wm2.log_undo_of', { seq: r.undo_of })));
    d.appendChild(meta);
    if (r.undone_by != null) meta.appendChild(el('span', '', T('wm2.log_undone')));
    if (Array.isArray(r.before) && r.before.length && !undo && r.seq != null && r.undone_by == null) {
      const b = el('button', 'wm2-btn ghost', T('wm2.undo')); b.type = 'button';
      b.addEventListener('click', async () => {
        if (!confirm(T('wm2.undo_ask'))) return;
        PPUI.btnBusy(b, true);
        const res = await call('/undo', { seq: r.seq });
        PPUI.btnBusy(b, false);
        if (!res.ok || res.data.ok === false) { toast(res.status === 409 ? T('wm2.err_turn') : T('wm2.undo_failed', { error: errText(res.code, res.data.error || res.error) })); return; }
        toast(T('wm2.undone'));
        refreshSide();
      });
      d.appendChild(b);
    }
    return d;
  }

  let sideTimer = 0;
  function refreshSide() {
    loadOrders();                                // a card, an undo or a rewind may have changed them
    clearTimeout(sideTimer);
    sideTimer = setTimeout(() => {
      loadGate(); loadLog(); loadNpcs(); paintBookBtn();
      try { PPV2Clock.refresh(); } catch (_e) { /* no clock */ }    // UNLK2 U6 · a saved appointment shows at once
    }, 150);
  }

  // ============================================================================
  //  STORY BOOK (BOOK BK1 10-22) — the 📖 window over the whole save (storybook.js). เจ้านาย: "ผู้ใช้งานไม่รู้ว่าขาด
  //  อะไรบ้าง" · a gap's button closes the window and sends the fix in the room that owns it (the NPC room: that person)
  // ============================================================================
  PPStoryBook.mount({
    call, toast,
    onChanged: refreshSide,
    onFill(m) {
      const room = ROOMS.indexOf(m.room) >= 0 ? m.room : S.room;
      if (room === 'npc' && m.who) setWho(m.who, true);
      send(T('wm2.fix_msg', { what: loc(m.label) }), { room, skill: m.skill || null, who: room === 'npc' ? (m.who || null) : undefined });
    },
  });
  document.querySelectorAll('[data-open-book]').forEach((b) => b.addEventListener('click', () => PPStoryBook.open()));
  // WIZARD (12-14) · the questionnaire mode: 12 categories asked as a set, the answers written as the author's facts
  if (window.PPWorldline) PPWorldline.mount({ toast, onChanged: () => refreshSide() });
  if (window.PPWizard) PPWizard.mount({ call, toast, onChanged: () => refreshSide() });
  async function paintBookBtn() {
    const n = await PPStoryBook.peek();
    const description = T(n ? 'wm2.book_missing_count' : 'wm2.book_complete', { n });
    side.querySelectorAll('[data-open-book]').forEach((button) => {
      const count = button.querySelector('.wm2-bookcnt');
      count.textContent = n ? (button.matches('.wm2-rail-book') ? String(n) : T('sb.missing_n', { n })) : '✓';
      count.classList.toggle('ok', !n);
      const label = T('sb.open') + ' · ' + description;
      button.title = label;
      button.setAttribute('aria-label', label);
    });
  }

  // ============================================================================
  //  NPC ROOM PANEL (8D) — the roster grouped รอเติม · หลัก · รอง · ประกอบ (click = the person every message and
  //  /skill works on; click again = nobody → "someone new") + the selected person's 12 rows with a fix per gap
  // ============================================================================
  async function loadNpcs() {
    const host = $('#wm2-npcs');
    if (S.room !== 'npc') { host.hidden = true; return; }
    host.hidden = false;
    const res = await call('/npcs' + q({ who: S.who || '', lang: I18N.lang }));
    if (S.room !== 'npc') return;
    host.textContent = '';
    if (!res.ok) { host.appendChild(el('div', 'wm2-cnote', T('wm2.npc_failed'))); return; }
    S.people = res.data.people || [];
    if (S.who && !S.people.some((p) => p.id === S.who)) setWho(null, true);
    paintWhoChip();             // the chip was drawn before the names arrived (a reload showed the bare id)
    const head = el('div', 'wm2-npchead');
    head.appendChild(el('span', 'wm2-dghead', T('wm2.npc_cast', { n: S.people.length })));
    const imp = el('button', 'wm2-btn ghost wm2-npcimp', T('wm2.npc_import')); imp.type = 'button';
    imp.title = T('wm2.npc_import_tip');
    imp.addEventListener('click', () => importPerson(host, imp));
    head.appendChild(imp);
    const add = el('button', 'wm2-btn ghost wm2-npcnew' + (S.who ? '' : ' on'), T('wm2.npc_new')); add.type = 'button';
    add.title = T('wm2.npc_new_tip');
    add.addEventListener('click', () => setWho(null));
    head.appendChild(add);
    host.appendChild(head);
    if (!S.people.length) host.appendChild(el('div', 'wm2-cnote', T('wm2.npc_empty')));
    const groups = [['pending', S.people.filter((p) => p.pending)]].concat(
      ['main', 'support', 'extra'].map((t) => [t, S.people.filter((p) => !p.pending && p.tier === t)]));
    groups.forEach(([g, list]) => {
      if (!list.length) return;
      const sec = el('div', 'wm2-dgroup wm2-npcgroup');
      sec.appendChild(el('div', 'wm2-dghead', T('wm2.npc_g_' + g)));
      list.forEach((p) => {
        const b = el('button', 'wm2-npc' + (p.id === S.who ? ' on' : '') + (p.dead ? ' dead' : '')); b.type = 'button';
        b.dataset.who = p.id;
        b.appendChild(el('span', 'wm2-npcname', p.name + (p.dead ? ' †' : '')));
        if (p.lock) b.appendChild(el('span', 'wm2-npclock', '🔒'));
        b.appendChild(el('span', 'wm2-npcrole', p.role || ''));
        b.appendChild(el('span', 'wm2-npcn' + (p.done >= p.total ? ' full' : ''), p.done + '/' + p.total));
        b.addEventListener('click', () => setWho(p.id === S.who ? null : p.id));
        sec.appendChild(b);
      });
      host.appendChild(sec);
    });
    if (S.who && Array.isArray(res.data.rows)) {
      const sec = el('div', 'wm2-dgroup wm2-npcrows');
      sec.appendChild(el('div', 'wm2-dghead', T('wm2.npc_rows', { name: personName(S.who) })));
      sec.appendChild(sheetBtn(S.who));               // W11 · this person's whole sheet
      res.data.rows.forEach((r) => {
        const row = el('div', 'wm2-ditem');
        row.appendChild(el('span', 'wm2-glyph ' + (r.ok ? 'set' : 'unset'), r.ok ? GLYPH.set : ''));
        row.appendChild(el('span', 'wm2-dlabel', r.label));
        if (!r.ok && r.fix) {
          const fx = el('button', 'wm2-btn ghost wm2-npcfix', T('wm2.npc_fix')); fx.type = 'button';
          fx.addEventListener('click', () => send(T('wm2.fix_msg', { what: r.label + ' · ' + personName(S.who) }),
                                                  { room: 'npc', skill: r.fix, who: S.who }));
          row.appendChild(fx);
        } else row.appendChild(el('span', 'wm2-dsum', ''));
        sec.appendChild(row);
      });
      host.appendChild(sec);
    }
  }

  // 8F · copy a person from another v2 campaign (no model): pick → their files become waiting cards here
  async function importPerson(host, btn) {
    const old = host.querySelector('.wm2-impbox');
    if (old) { old.remove(); return; }
    const box = el('div', 'wm2-impbox');
    (host.querySelector('.wm2-npchead') || btn).after(box);
    const res = await call('/import/campaigns');
    const rows = res.ok ? (res.data.campaigns || []).filter((c) => (c.people || []).length) : [];
    if (!rows.length) { box.appendChild(el('div', 'wm2-cnote', T('wm2.npc_import_none'))); return; }
    const sel = document.createElement('select'); sel.className = 'wm2-impsel';
    rows.forEach((c) => {
      const g = document.createElement('optgroup'); g.label = c.name;
      c.people.forEach((p) => { const o = document.createElement('option'); o.value = c.name + '\u0000' + p.id; o.textContent = p.name; g.appendChild(o); });
      sel.appendChild(g);
    });
    const go = el('button', 'wm2-btn primary', T('wm2.npc_import_go')); go.type = 'button';
    go.addEventListener('click', async () => {
      const [from, pid] = sel.value.split('\u0000');
      PPUI.btnBusy(go, true);
      const r = await call('/import/person', { from, id: pid });
      PPUI.btnBusy(go, false);
      if (!r.ok) { toast(r.error); return; }
      box.remove();
      toast(T('wm2.npc_import_done', { n: (r.data.cards || []).length }) + ((r.data.notes || []).length ? ' · ' + r.data.notes.join(' · ') : ''));
      await pickUpPending('npc', S.agent ? S.room : null);
      refreshSide();
    });
    box.append(sel, go);
  }

  function setWho(pid, quiet) {
    S.who = pid || null;
    if (S.who) lsSet('pp.wm2.who.' + id, S.who); else lsDel('pp.wm2.who.' + id);
    paintWhoChip();
    if (!quiet) loadNpcs();
  }

  // the composer says who the next message is about (NPC room only)
  function paintWhoChip() {
    const chip = $('#wm2-whochip');
    if (!chip) return;
    chip.hidden = S.room !== 'npc';            // W4 · the agent room says who through its chips
    chip.textContent = S.who ? T('wm2.npc_about', { name: personName(S.who) }) : T('wm2.npc_about_new');
  }

  // ============================================================================
  //  LONG JOB (§9) — progress · pause / resume / cancel. Route missing → stays hidden.
  // ============================================================================
  const jobBox = $('#wm2-job');
  let jobTimer = 0;
  function watchJob(jid) {
    if (!jid || (S.job && S.job.id === jid)) return;
    S.job = { id: jid };
    lsSet('pp.wm2.job.' + id, jid);
    pollJob();
  }
  async function pollJob() {
    clearTimeout(jobTimer);
    if (!S.job) return;
    const res = await call('/job/' + encodeURIComponent(S.job.id));
    if (!res.ok) {
      jobBox.hidden = true;
      if (missing(res)) { lsDel('pp.wm2.job.' + id); S.job = null; }   // no such route / job → quietly gone
      return;
    }
    const j = res.data.job || res.data;
    S.job = j;
    const rounds = (j.plan && j.plan.rounds) || 0;
    const pct = rounds ? Math.min(100, Math.round(100 * (j.round || 0) / rounds)) : 0;
    $('#wm2-job-title').textContent = T('wm2.job_title', { state: T('wm2.job_' + (j.state || 'running')) });
    $('#wm2-job-meta').textContent = T('wm2.job_meta', { r: j.round || 0, n: rounds, thb: (+j.cost_thb || 0).toFixed(2) })
      + ((j.issues || []).length ? ' · ' + T('wm2.job_issues', { n: j.issues.length }) : '');
    $('#wm2-job-fill').style.width = pct + '%';
    const live = j.state === 'running' || j.state === 'paused' || j.state === 'planned';
    jobBox.hidden = !live && j.state !== 'failed';
    $('#wm2-job-pause').hidden = j.state !== 'running';
    $('#wm2-job-resume').hidden = j.state !== 'paused';
    $('#wm2-job-cancel').hidden = !live;
    if (j.state === 'running') { jobTimer = setTimeout(pollJob, 2000); pickUpPending(S.room); }
    else if (!live) { lsDel('pp.wm2.job.' + id); pickUpPending(S.room); }
  }
  function jobAct(act) {
    return async (e) => {
      if (!S.job) return;
      const btn = e.currentTarget;
      PPUI.btnBusy(btn, true);
      const res = await call('/job/' + encodeURIComponent(S.job.id) + '/' + act, {});
      PPUI.btnBusy(btn, false);
      if (!res.ok) { toast(T('wm2.job_act_failed', { error: errText(res.code, res.error) })); return; }
      pollJob();
    };
  }
  $('#wm2-job-pause').addEventListener('click', jobAct('pause'));
  $('#wm2-job-resume').addEventListener('click', jobAct('resume'));
  $('#wm2-job-cancel').addEventListener('click', (e) => { if (confirm(T('wm2.job_cancel_ask'))) jobAct('cancel')(e); });

  // ============================================================================
  //  WINGAGENT W4 (12-03 · grill G6–G9) — ONE room for a save flagged `wingagent`: the thread (GET /thread) replayed
  //  with the code above, filter chips (all · world · pc · npc:<person> · plot) over runs and cards, the old four
  //  rooms' chat read-only under the chip of their room, POST /agent for every message, "undo the whole task".
  // ============================================================================
  // FIX5 12-04 (เจ้านาย: "ให้มี ทั้งหมด โลก ตัวละคร PC พล็อต ตันแค่นี้ห้ามเพิ่มห้ามลด") — five chips, no per-person chip;
  // every npc:<id> tag counts under ตัวละคร
  const CHIPS = ['all', 'world', 'npc', 'pc', 'plot'];
  const CHIP_ROOM = (c) => (String(c || '').indexOf('npc') === 0 ? 'npc' : c);
  const chipOf = (c) => (CHIPS.indexOf(CHIP_ROOM(c)) >= 0 ? CHIP_ROOM(c) : 'all');
  function chipLabel(c) {
    if (c === 'all') return T('wm2.chip_all');
    if (c === 'npc') return T('wm2.chip_npc');
    return T('wm2.room_' + c);
  }
  function tagOf(file) {                      // = agent.tag_of on the server
    const p = String(file || '').split('/');
    if (p[0] === 'World' && p[1] === 'plot') return 'plot';
    if (p[0] === 'Actors') return p[1] === 'pc' ? 'pc' : (p.length > 2 ? 'npc:' + p[1] : 'npc');
    return 'world';
  }
  function chipMatch(tags, chip) {
    if (chip === 'all') return true;
    return (tags || []).some((t) => CHIP_ROOM(t) === chip);
  }

  async function initAgent() {
    const res = await call('/thread');
    if (!res.ok || !res.data.agent) return false;
    S.agent = true;
    S.chipTags = res.data.tags || [];
    S.threadFirst = res.data;
    document.body.classList.add('wm2-agentmode');
    // the agent has no room rewind — style, not [hidden] · W6: file import stays (it lands in the chip's room, or the
    // world room under "all") · WINGCLAUDE W2: the deep-think toggle is shown again (per-save pref, default OFF)
    ['#wm2-undo'].forEach((x) => { const e = $(x); if (e) e.style.display = 'none'; });
    const hint = $('.wm2-hint'); if (hint) hint.textContent = T('wm2.agent_hint');
    field.placeholder = T('wm2.agent_ph');
    return true;
  }

  function paintChips() {
    const nav = $('.wm2-rooms');
    if (!nav || !S.agent) return;
    nav.textContent = '';
    nav.classList.add('wm2-chips');
    CHIPS.forEach((c) => {
      const b = el('button', 'wm2-room wm2-chip' + (c === S.chip ? ' active' : ''), chipLabel(c));
      b.type = 'button'; b.dataset.chip = c;
      b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', c === S.chip ? 'true' : 'false');
      b.addEventListener('click', () => setChip(c));
      nav.appendChild(b);
    });
  }

  function setChip(c) {
    S.chip = chipOf(c || 'all');
    lsSet('pp.wm2.chip.' + id, S.chip);
    paintChips();
    applyChip();
    paintLegacy();
  }

  // hide what the chip does not cover: whole runs by their tags, cards by their own tag (a run that touched three
  // chips shows under each, with only that chip's cards)
  function applyChip() {
    if (!S.agent) return;
    const R = S.rooms.agent;
    R.runs.forEach((run) => {
      const tags = run.tags || (run.root.dataset.tags ? run.root.dataset.tags.split(' ') : []);
      run.root.hidden = !chipMatch(tags, S.chip);
      run.trail.querySelectorAll('.wm2-card[data-tag]').forEach((cd) => { cd.hidden = S.chip !== 'all' && CHIP_ROOM(cd.dataset.tag) !== S.chip; });
    });
  }

  // G8 · the old room's chat is not moved — it shows, read-only and folded, at the top of its chip
  async function paintLegacy() {
    const R = S.rooms.agent;
    if (!R.legacy) { R.legacy = el('details', 'wm2-legacy'); R.log.prepend(R.legacy); }
    const box = R.legacy;
    const room = S.chip === 'all' ? null : CHIP_ROOM(S.chip);
    box.hidden = true; box.textContent = '';
    if (!room) return;
    if (S.legacy[room] === undefined) {
      const res = await call('/history' + q({ room }));
      S.legacy[room] = res.ok ? (res.data.rows || []) : [];
    }
    if (CHIP_ROOM(S.chip) !== room) return;          // the reader moved on while it loaded
    const rows = S.legacy[room].filter((r) => r && r.message && r.kind !== 'accept');
    if (!rows.length) return;
    box.appendChild(el('summary', '', T('wm2.legacy', { room: T('wm2.room_' + room), n: rows.length })));
    rows.forEach((r) => {
      const u = el('div', 'msg user'); const uc = el('div', 'msg-col'); uc.appendChild(el('div', 'bubble', r.message)); u.appendChild(uc);
      box.appendChild(u);
      if (r.answer) {
        const a = el('div', 'msg ai'); const ac = el('div', 'msg-col'); const b = el('div', 'bubble md');
        b.innerHTML = K.renderMd(String(r.answer)); ac.appendChild(b); a.appendChild(ac); box.appendChild(a);
      }
    });
    box.hidden = false;
  }

  async function loadAgent() {
    const R = S.rooms.agent;
    if (R.loaded) return;
    R.loaded = true;
    const [thr, pend, runs] = await Promise.all([S.threadFirst ? Promise.resolve({ ok: true, data: S.threadFirst }) : call('/thread'),
                                           call('/pending'), call('/agent/run'), S.kept ? null : loadOrders()]);
    const liveId = runs.ok && runs.data.live ? runs.data.live.run : null;   // WINGKEEP · its cards come with its own stream
    S.threadFirst = null;
    R.log.appendChild(R.older);                       // 12-12 · "load the 100 rounds before" (the legacy box prepends above it)
    R.more = !!(thr.ok && thr.data && thr.data.more); R.older.hidden = !R.more;
    const pendList = pend.ok ? (pend.data.cards || []) : [];
    pendList.forEach((c) => { if (c && c.id) { if (!c.tag && c.file) c.tag = tagOf(c.file); S.cards[c.id] = c; } });
    const rows = thr.ok ? (thr.data.rows || []) : [];
    if (!rows.length) R.log.appendChild(intro('agent'));
    const seen = new Set();
    rows.forEach((h) => {
      if (h && h.kind === 'session') { R.log.appendChild(sessionDivider(h)); return; }
      const run = replayRow('agent', h);
      run.agent = true;
      run.tags = h.tags || [];
      run.root.dataset.tags = run.tags.join(' ');
      run.cardIds.forEach((x) => seen.add(x));
    });
    const lastRun = R.runs[R.runs.length - 1];        // the newest round's question is still open — its choices work
    if (lastRun) lastRun.offerBar.querySelectorAll('.wm2-copts button').forEach((b) => { b.disabled = false; });
    // W6 · every card still waiting shows — the old rooms' skill cards too (a save opened in agent mode mid-work)
    const orphans = pendList.filter((c) => c && c.id && !seen.has(c.id) && !(liveId && c.run === liveId));
    if (orphans.length) {
      orphanBlock('agent', orphans);
      const ob = R.runs[R.runs.length - 1];
      ob.agent = true; ob.tags = Array.from(new Set(orphans.map((c) => c.tag))); ob.root.dataset.tags = ob.tags.join(' ');
    }
    paintChips();
    applyChip();
    paintLegacy();
    paintAllBar('agent');
    paintBrief();
    scrollEnd();
    loadRuns();
  }

  async function sendAgent(text, opts) {
    opts = opts || {};
    text = String(text || '').trim();
    if (!text || S.busy) return false;
    if (opts.room && ROOMS.indexOf(opts.room) >= 0 && S.chip !== 'all' && CHIP_ROOM(S.chip) !== opts.room) setChip(opts.room);
    await loadAgent();
    if (S.busy) { toast(T('wm2.err_running')); return false; }   // a job found running while the thread loaded
    const deep = opts.deep != null ? !!opts.deep : deepBox.checked;   // WINGCLAUDE W2 · think (default OFF 12-31)
    const run = newRun('agent', text, { deep });
    run.agent = true;
    run.tags = S.chip === 'all' ? [] : [S.chip];
    run.root.dataset.tags = run.tags.join(' ');
    scrollEnd();
    const room = S.chip === 'all' ? 'all' : CHIP_ROOM(S.chip);
    const body = { room, message: text, lang: I18N.lang, deep };
    if (opts.who) body.who = opts.who;
    await watchAgent(run, '/agent', body);
    return true;
  }

  // WINGKEEP W4 (12-25 · เจ้านายเคาะแบบ ก) · the server runs the job, this page watches it: a new message, a job going on, or
  // one found running when the page opens all come through here. One line over the composer says where it is; the send
  // button is "stop" meanwhile. A job that waits half done keeps its line with [ทำต่อ] [ทิ้งงาน].
  const SEND_ICON = sendBtn.innerHTML;
  const STOP_ICON = '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>';

  function agentBusy(run) {
    S.agentRun = run ? { run, n: 0, cards: 0, retry: null, stopping: false } : null;
    S.busy = !!run;
    undoBtn.disabled = !!run;
    sendBtn.disabled = false;
    paintSend();
    if (!run && (S.said || []).length) { const left = S.said.map((x) => x.text).join('\n'); S.said = []; backToField(left); }
    paintRuns();
  }

  function paintSend() {                            // a running job: the button is "stop", or "send" once something is typed
    const stop = S.agentRun && !field.value.trim();
    const add = !!S.agentRun && !stop;              // WINGPICK ข้อ 25 · two ways to say it: ask beside the job, or put it in the job
    sendBtn.innerHTML = stop ? STOP_ICON : SEND_ICON;
    if (add) sendBtn.textContent = T('wm2.add_btn');
    sendBtn.classList.toggle('wm2-addbtn', add);
    sendBtn.title = T(stop ? 'wm2.run_stop' : add ? 'wm2.add_title' : 'common.send');
    askBtn.textContent = T('wm2.aside_btn'); askBtn.title = T('wm2.aside_title');
    askBtn.hidden = !add; askBtn.disabled = !!S.asideBusy;
    sendBtn.setAttribute('aria-label', sendBtn.title);
  }
  field.addEventListener('input', () => { if (S.agentRun) paintSend(); });

  const askBtn = el('button', 'wm2-btn ghost wm2-asidebtn', T('wm2.aside_btn')); askBtn.type = 'button'; askBtn.hidden = true;
  askBtn.title = T('wm2.aside_title');
  sendBtn.before(askBtn);
  askBtn.addEventListener('click', askAside);

  async function askAside() {                       // the job does not see it; the answer stands over the composer until closed
    const v = field.value.trim();
    if (!v || S.asideBusy || !S.agentRun) return;
    S.asideBusy = true; field.value = ''; K.autosize(field); paintSend(); field.focus();
    paintAside(v, null);
    const r = await call('/agent/run/ask', { text: v, lang: I18N.lang });
    S.asideBusy = false;
    if (r.ok) paintAside(v, r.data.answer);
    else { paintAside(null); toast(r.code === 'not_running' ? T('wm2.aside_over') : T('wm2.aside_failed')); backToField(v); }
    paintSend();
  }

  function paintAside(q, a) {
    let box = $('#wm2-aside');
    if (box) box.remove();
    if (!q) return;
    box = el('div', 'wm2-brief wm2-aside'); box.id = 'wm2-aside'; box.setAttribute('aria-live', 'polite');
    const l = el('div', 'wm2-brief-line'); l.appendChild(el('b', 'wm2-run-what', T('wm2.aside_q', { q })));
    if (a != null) {
      const x = el('button', 'wm2-btn ghost', T('common.close')); x.type = 'button';
      x.addEventListener('click', () => paintAside(null));
      const acts = el('span', 'wm2-brief-acts'); acts.appendChild(x); l.appendChild(acts);
    }
    box.appendChild(l);
    const t = el('div', a == null ? 'wm2-brief-n' : 'wm2-aside-a md');
    if (a == null) t.textContent = T('wm2.aside_wait'); else t.innerHTML = K.renderMd(a);
    box.appendChild(t);
    $('.wm2-inrow').before(box);
  }

  async function sayAgent() {                       // WINGLIVE ข้อ 24 · it reads this after the step it is on
    const v = field.value.trim();
    field.value = ''; K.autosize(field); paintSend();
    const r = await call('/agent/run/say', { text: v });
    if (!r.ok) { backToField(v); toast(errText(r.code, r.error)); return; }
    if (S.saidRead && S.saidRead.has(r.data.id)) return;
    if (!S.agentRun) { backToField(v); return; }
    S.said = (S.said || []).concat([{ id: r.data.id, text: v }]);
    paintRuns();
  }

  function backToField(text) {                      // nothing typed is lost: what the job did not read waits in the box
    field.value = [text, field.value].filter((x) => x.trim()).join('\n'); K.autosize(field); paintSend();
  }

  async function stopAgent() {
    const a = S.agentRun;
    if (!a || a.stopping) return;
    a.stopping = true; sendBtn.disabled = true; paintRuns();
    const r = await call('/agent/run/stop', {});
    if (!r.ok && r.code !== 'not_running' && S.agentRun === a) {
      a.stopping = false; sendBtn.disabled = false; paintRuns();
      toast(errText(r.code, r.error));
    }
  }

  async function watchAgent(run, path, body) {
    agentBusy(run);
    try {
      await K.streamPost(API + path, body, (ev) => {
        const a = S.agentRun;
        if (a) {
          a.retry = ev.type === 'retry' ? ev : null;
          if (ev.type === 'tool' && ev.name !== 'check') {
            a.n += 1;
            const m = /^proposed (\d+) card/.exec(String(ev.result || '')); if (m) a.cards += +m[1];
          }
          paintRuns();
        }
        onEvent(run, ev);
      });
      if (!run.done) finish(run, { type: 'done' });
      PPUI.aiOnline();
    } catch (e) {
      onEvent(run, { type: 'error', code: e.code || '', error: e.status === 404 ? T('wm2.err_noroute') : e.message });
      finish(run, { type: 'done' });
      setOpen(run, true, true);
    } finally {
      agentBusy(null);
      (run.tags || []).forEach((t) => { if (S.chipTags.indexOf(t) < 0) S.chipTags.push(t); });
      paintChips();
      refreshSide();
      paintBrief();
      loadContext();                               // W3 · the meter follows the newest prompt tokens/cost
      loadRuns();
      askImport();                                 // STCARD · a card's draft that ended while watched from here (menu, reload, resume)
    }
  }

  // What runs and what waits, from the server · a job found running is watched from its first step
  async function loadRuns() {
    if (!S.agent) return;
    const r = await call('/agent/run');
    if (!r.ok) return;
    S.pausedRuns = r.data.paused || [];
    if (r.data.live && !S.busy) { S.said = r.data.live.said || []; redraw(r.data.live, '/agent/run/watch', { since: 0 }); return; }
    paintRuns();
  }

  function redraw(job, path, body) {                 // its earlier steps come again in the stream: the old drawing goes
    const R = S.rooms.agent;
    R.runs = R.runs.filter((x) => { if (!job.run || x.id !== job.run) return true; x.root.remove(); return false; });
    const run = newRun('agent', job.message || '', {});
    run.agent = true; run.tags = []; run.root.dataset.tags = '';
    scrollEnd();
    return watchAgent(run, path, body);
  }

  const RUN_WHY = ['net', 'server', 'busy', 'timeout', 'key', 'money', 'bad', 'long', 'user', 'cap', 'closed'];
  const runWhy = (w) => T('wm2.run_why_' + (RUN_WHY.indexOf(w) >= 0 ? w : 'other'));

  function paintRuns() {
    let box = $('#wm2-runs');
    if (!box) {
      box = el('div', 'wm2-runs'); box.id = 'wm2-runs'; box.setAttribute('aria-live', 'polite');
      const comp = $('.wm2-composer'); comp.insertBefore(box, comp.firstChild);
    }
    box.textContent = '';
    const line = (what, note) => {
      const b = el('div', 'wm2-brief'); const l = el('div', 'wm2-brief-line');
      l.append(el('b', 'wm2-run-what', what), el('span', 'wm2-brief-n', note));
      b.appendChild(l); box.appendChild(b);
      return l;
    };
    const steps = (n, c) => T('wm2.run_step', { n }) + (c ? ' · ' + T('wm2.run_cards', { n: c }) : '');
    const a = S.agentRun;
    if (a) {
      if (a.stopping) line(T('wm2.run_stopping'), T('wm2.run_stopping_note'));
      else if (a.retry) line(T('wm2.run_retry', { why: runWhy(a.retry.why) }), T('wm2.run_retry_n', { n: a.retry.n, of: a.retry.of }));
      else line(T('wm2.run_doing', { what: a.run.message }), a.n ? steps(a.n, a.cards) : T('wm2.run_thinking'));
      (S.said || []).forEach((x) => {
        const l = line(T('wm2.said_wait', { what: x.text }), '');
        const no = el('button', 'wm2-btn ghost', T('wm2.said_undo')); no.type = 'button';
        no.addEventListener('click', async () => {
          const r = await call('/agent/run/unsay', { id: x.id });
          if (!r.ok) { toast(T('wm2.said_read')); return; }
          S.said = S.said.filter((y) => y.id !== x.id); backToField(x.text); paintRuns();
        });
        const acts = el('span', 'wm2-brief-acts'); acts.appendChild(no); l.appendChild(acts);
      });
      return;
    }
    (S.pausedRuns || []).forEach((p) => {
      const l = line(T('wm2.run_paused', { what: p.message }), steps(p.calls, p.cards) + ' · ' + runWhy(p.why));
      const todo = p.todo || [], next = todo.find((x) => !x.done);     // WINGLIVE ข้อ 30 · where it got to, from its own list
      if (next) l.parentNode.appendChild(el('div', 'wm2-brief-n wm2-run-next',
        T('wm2.run_next', { n: todo.filter((x) => x.done).length, of: todo.length, what: next.text })));
      const acts = el('span', 'wm2-brief-acts');
      const no = el('button', 'wm2-btn ghost', T('wm2.run_drop')); no.type = 'button';
      no.addEventListener('click', async () => {
        if (S.busy || !confirm(T('wm2.run_drop_ask'))) return;
        const r = await call('/agent/run/drop', { run: p.run });
        if (!r.ok) toast(errText(r.code, r.error));
        loadRuns(); paintBrief();
      });
      const go = el('button', 'wm2-btn primary', T('wm2.run_go')); go.type = 'button';
      go.addEventListener('click', () => { if (!S.busy) redraw(p, '/agent/run/resume', { run: p.run }); });
      acts.append(no, go); l.appendChild(acts);
    });
  }

  // FB6 12-04 · a window over the page (เจ้านาย: "เป็นปุ่มใต้ข้อความเพื่อเปิดปิดหน้าต่างซ้อน") — ✕ · Esc · a click outside
  function openSheet(title, body) {
    closeSheet();
    const back = el('div', 'wm2-sheet-back'); back.id = 'wm2-sheet';
    const box = el('div', 'wm2-sheet'); box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true');
    const head = el('div', 'wm2-sheet-h');
    head.appendChild(el('b', '', title));
    const x = el('button', 'wm2-btn ghost wm2-sheet-x', '✕'); x.type = 'button';
    x.setAttribute('aria-label', T('common.close'));
    x.addEventListener('click', closeSheet);
    head.appendChild(x);
    const main = el('div', 'wm2-sheet-b'); main.appendChild(body);
    box.append(head, main);
    back.appendChild(box);
    back.addEventListener('mousedown', (e) => { if (e.target === back) closeSheet(); });
    document.body.appendChild(back);
    document.addEventListener('keydown', sheetKey);
    x.focus();
    return box;
  }
  function closeSheet() {
    const b = $('#wm2-sheet');
    if (b) b.remove();
    document.removeEventListener('keydown', sheetKey);
  }
  function sheetKey(e) { if (e.key === 'Escape') { e.preventDefault(); closeSheet(); } }

  function paintBuilt(run, ev) {
    const box = run.built;
    box.textContent = '';
    const groups = ev.groups || [];
    const n = groups.reduce((a, g) => a + (g.rows || []).length, 0);
    if (n) {
      const b = el('button', 'wm2-btn wm2-built-btn', T('wm2.built_btn', { n, w: ev.waiting || 0 })); b.type = 'button';
      b.addEventListener('click', () => {
        const body = el('div', 'wm2-built-list');
        if (ev.waiting) body.appendChild(el('p', 'wm2-cnote', T('wm2.built_note', { w: ev.waiting })));
        groups.forEach((g) => {
          const d = el('details', 'wm2-built-g'); d.open = groups.length <= 12;
          const sm = el('summary', '');
          sm.appendChild(el('b', '', g.head));
          sm.appendChild(el('span', 'wm2-built-n', String((g.rows || []).length)));
          d.appendChild(sm);
          const ul = el('ul', '');
          (g.rows || []).forEach((r) => ul.appendChild(el('li', '', r)));
          d.appendChild(ul);
          body.appendChild(d);
        });
        openSheet(T('wm2.built_title', { n }), body);
      });
      box.appendChild(b);
    }
    (ev.parts || []).forEach((txt) => {
      const who = (String(txt).split('\n')[0] || '').replace(/[#*]/g, '').split(' — ')[0].trim();   // "**ชื่อ — มีอะไรแล้ว …**"
      const b = el('button', 'wm2-btn wm2-built-btn', T('wm2.parts_btn', { who })); b.type = 'button';
      b.addEventListener('click', () => {
        const body = el('div', 'wm2-built-list md'); body.innerHTML = K.renderMd(String(txt));
        openSheet(who || T('wm2.parts_title'), body);
      });
      box.appendChild(b);
    });
    box.hidden = !box.childNodes.length;
  }

  // R3 12-04 · the work order · FB7 12-05 (เจ้านาย: "ให้ขึ้นใบสั่งงานค้างไว้ พับเปิดปิดได้ขณะที่ยังคุยอยู่ กรณีเปลี่ยนงานก็
  // เปลี่ยนตาม") — from the moment an order opens ONE folded line sits on the composer: what · how much was said ·
  // [▾] opens the items inline · [สร้าง]. Typing "สร้าง" in the chat builds in that turn too (no second press). Orders
  // put aside when the talk turned to another thing sit on a shelf under the open list — one press switches back.
  async function paintBrief() {
    if (!S.agent) return;
    let box = $('#wm2-brief');
    if (!box) {
      box = el('div', 'wm2-brief'); box.id = 'wm2-brief';
      const comp = $('.wm2-composer'); comp.insertBefore(box, comp.firstChild);
    }
    const res = await call('/brief');
    const b = res.ok ? res.data.brief : null;
    const shelf = (res.ok && res.data.shelf) || [];
    box.textContent = '';
    box.hidden = !b || (b.status !== 'talk' && b.status !== 'confirm');
    if (box.hidden) return;
    if (S.briefId !== b.id) { S.briefId = b.id; S.briefOpen = false; }   // a new order starts folded
    const items = b.items || [];
    const done = items.filter((it) => String(it.a || '').trim()).length;
    const line = el('div', 'wm2-brief-line');
    const fold = el('button', 'wm2-brief-fold', S.briefOpen ? '▴' : '▾'); fold.type = 'button';
    fold.setAttribute('aria-expanded', S.briefOpen ? 'true' : 'false');
    fold.title = T(S.briefOpen ? 'wm2.brief_fold' : 'wm2.brief_unfold');
    fold.addEventListener('click', () => { S.briefOpen = !S.briefOpen; paintBrief(); });
    line.appendChild(fold);
    const what = el('b', 'wm2-brief-what', T('wm2.brief_title', { what: b.what || '' }));
    what.addEventListener('click', () => { S.briefOpen = !S.briefOpen; paintBrief(); });
    line.appendChild(what);
    line.appendChild(el('span', 'wm2-brief-n', T('wm2.brief_meta2', { n: done, m: items.length })));
    const acts = el('span', 'wm2-brief-acts');
    const go = el('button', 'wm2-btn primary', T('wm2.brief_go')); go.type = 'button';
    go.addEventListener('click', () => briefGo());
    const edit = el('button', 'wm2-btn ghost', T('wm2.plan_open')); edit.type = 'button';
    edit.addEventListener('click', () => briefSheet(b));
    acts.append(edit, go);
    line.appendChild(acts);
    box.appendChild(line);
    if (!S.briefOpen) return;
    const body = el('div', 'wm2-brief-body');
    if (b.summary) body.appendChild(el('p', 'wm2-brief-sum', b.summary));
    const ul = el('ol', 'wm2-brief-list');
    items.forEach((it) => {
      const a = String(it.a || '').trim();
      const li = el('li', a ? 'ok' : 'open');
      li.appendChild(el('span', 'wm2-brief-q', it.q));
      li.appendChild(el('span', 'wm2-brief-a', a || T('wm2.brief_auto')));
      ul.appendChild(li);
    });
    if (items.length) body.appendChild(ul);
    else body.appendChild(el('p', 'wm2-brief-empty', T('wm2.brief_empty')));
    const foot = el('div', 'wm2-brief-foot');
    {
      const all = el('button', 'wm2-btn ghost', T('wm2.brief_all')); all.type = 'button';
      all.addEventListener('click', () => briefSheet(b));
      foot.appendChild(all);
    }
    const no = el('button', 'wm2-btn ghost', T('wm2.brief_cancel')); no.type = 'button';
    no.addEventListener('click', async () => {
      if (!confirm(T('wm2.brief_cancel_ask'))) return;
      await call('/brief/cancel', {}); paintBrief();
    });
    foot.appendChild(no);
    body.appendChild(foot);
    if (shelf.length) {                            // FB7 · orders put aside — one press brings one back
      const sh = el('div', 'wm2-brief-shelf');
      sh.appendChild(el('span', 'wm2-brief-n', T('wm2.brief_shelf')));
      shelf.forEach((x) => {
        const bt = el('button', 'wm2-btn ghost', x.what || x.id); bt.type = 'button';
        bt.addEventListener('click', async () => {
          if (S.busy) { toast(T('wm2.busy')); return; }
          const r = await call('/brief/switch', { id: x.id });
          if (!r.ok) toast(T('wm2.rewind_failed', { error: errText(r.code, r.error) }));
          S.briefOpen = true; paintBrief();
        });
        sh.appendChild(bt);
      });
      body.appendChild(sh);
    }
    box.appendChild(body);
  }

  // the whole order in a window: summary · the plan point by point · the author's words
  // WINGPICK ข้อ 15 (12-26 · เจ้านายเคาะแบบ ก) · change, take out or add a point here before building; each press is saved, no model
  function briefSheet(b) {
    const body = el('div', 'wm2-built-list');
    if (b.summary) body.appendChild(el('p', 'wm2-brief-sum', b.summary));
    if (b.summary && b.summary_old) body.appendChild(el('p', 'wm2-cnote', T('wm2.plan_old')));
    const items = b.items || [];
    const was = items.map((it) => [it.q, String(it.a || '')]);
    const same = () => items.map((it, i) => ({ i, a: String(it.a || '') }));
    const save = async (list) => {
      const r = await call('/brief/edit', { id: b.id, was, items: list });
      if (r.ok) { paintBrief(); briefSheet(r.data.brief); return true; }
      if (r.code === 'changed') {
        const now = await call('/brief');
        toast(T('wm2.plan_changed')); paintBrief();
        if (now.ok && now.data.brief) briefSheet(now.data.brief); else closeSheet();
      } else toast(errText(r.code, r.error));
      return false;
    };
    const editor = (host, value, done) => {        // one box at a time: what is typed elsewhere is not thrown away
      const open = body.querySelector('.wm2-plan-ed textarea');
      if (open) { open.focus(); toast(T('wm2.plan_one')); return; }
      const ed = el('div', 'wm2-plan-ed');
      const ta = el('textarea', 'wm2-editta'); ta.rows = 2; ta.maxLength = 300; ta.value = value; ta.setAttribute('aria-label', T('wm2.plan_edit'));
      const no = el('button', 'wm2-btn ghost', T('common.cancel')); no.type = 'button';
      const ok = el('button', 'wm2-btn primary', T('common.save')); ok.type = 'button';
      no.addEventListener('click', () => ed.remove());
      ok.addEventListener('click', async () => { ok.disabled = true; if (!await done(ta.value.trim())) ok.disabled = false; });
      const acts = el('span', 'wm2-brief-acts'); acts.append(no, ok);
      ed.append(ta, acts); host.appendChild(ed); ta.focus();
    };
    const ul = el('ol', 'wm2-brief-list wm2-plan');
    items.forEach((it, i) => {
      const a = String(it.a || '').trim();
      const li = el('li', a ? 'ok' : 'open');
      const row = el('div', 'wm2-plan-row'); const txt = el('div', 'wm2-plan-t');
      txt.append(el('span', 'wm2-brief-q', it.q), el('span', 'wm2-brief-a', a || T('wm2.brief_auto')));
      const ch = el('button', 'wm2-btn ghost', T('wm2.plan_edit')); ch.type = 'button';
      ch.addEventListener('click', () => editor(li, a, (v) => save(same().map((x) => (x.i === i ? { i, a: v } : x)))));
      const rm = el('button', 'wm2-btn ghost', T('wm2.plan_del')); rm.type = 'button';
      rm.addEventListener('click', () => {
        if (body.querySelector('.wm2-plan-ed')) { toast(T('wm2.plan_one')); return; }
        save(same().filter((x) => x.i !== i));
      });
      row.append(txt, ch, rm); li.appendChild(row); ul.appendChild(li);
    });
    if (items.length) body.appendChild(ul);
    const addBox = el('div', 'wm2-plan-add');
    const add = el('button', 'wm2-btn ghost', '+ ' + T('wm2.plan_add')); add.type = 'button';
    add.addEventListener('click', () => editor(addBox, '', async (v) => (v ? save(same().concat([{ q: T('wm2.plan_own'), a: v }])) : false)));
    addBox.appendChild(add); body.appendChild(addBox);
    if ((b.said || []).length) {                  // FIX5 · what the author told, word for word — nothing gets lost
      const sd = el('div', 'wm2-brief-said');
      sd.appendChild(el('b', '', T('wm2.brief_said')));
      const sl = el('ul', '');
      b.said.forEach((x) => sl.appendChild(el('li', '', x)));
      sd.appendChild(sl);
      body.appendChild(sd);
    }
    const foot = el('div', 'wm2-pacts');
    const no = el('button', 'wm2-btn ghost', T('wm2.brief_cancel')); no.type = 'button';
    no.addEventListener('click', async () => {
      if (!confirm(T('wm2.brief_cancel_ask'))) return;
      await call('/brief/cancel', {}); closeSheet(); paintBrief();
    });
    const go = el('button', 'wm2-btn primary', T('wm2.plan_go')); go.type = 'button';
    go.addEventListener('click', () => {
      if (body.querySelector('.wm2-plan-ed')) { toast(T('wm2.plan_one')); return; }
      if (S.busy) { toast(T('wm2.busy')); return; }
      closeSheet(); briefGo();
    });
    foot.append(no, go);
    body.appendChild(foot);
    openSheet(T('wm2.brief_title', { what: b.what || '' }), body);
  }

  async function briefGo() {
    if (S.busy) { toast(T('wm2.busy')); return; }
    const res = await call('/brief/go', {});
    if (!res.ok) { toast(T('wm2.rewind_failed', { error: errText(res.code, res.error) })); paintBrief(); return; }
    $('#wm2-brief').hidden = true;
    sendAgent(T('wm2.brief_go_msg'));
  }

  // WINGTALK T2 (12-16) · Ask popup — Claude-Code style: a modal dialog with the question, option cards (label +
  // one-line desc), an "Other" free-text choice, one submit. Esc / ✕ / click outside sends nothing (the author can
  // type in chat instead). 1–4 questions per popup; the answer message is the choice, or "question: answer" lines.
  let askOpen = null;
  function closeAsk() {
    if (!askOpen) return;
    const cur = askOpen; askOpen = null;
    document.removeEventListener('keydown', cur.key);
    cur.back.remove();
    if (cur.logEl) cur.logEl.hidden = false;        // the question stays readable under the reply afterwards
  }
  function askLog(run, ev) {
    const box = el('div', 'wm2-asklog');
    ((ev && ev.questions) || []).forEach((q) => {
      const ln = el('div', 'wm2-asklog-row');
      ln.appendChild(el('span', 'wm2-asklog-q', (q && q.q) || ''));
      ((q && q.options) || []).forEach((o) => ln.appendChild(el('span', 'wm2-asklog-o', typeof o === 'string' ? o : (o.label || ''))));
      box.appendChild(ln);
    });
    run.built.after(box);
    return box;
  }
  // WINGSEARCH S3 (12-16) · source links under the reply bubble: short links opening in a new tab, at most 4,
  // only URLs the backend really fetched (refs event) — shown live and on history replay.
  function paintRefs(run, sources) {
    const srcs = (sources || []).filter((x) => x && x.url).slice(0, 4);
    if (!srcs.length) return;
    let box = run.refsBox;
    if (!box) {
      box = el('div', 'wm2-refs');
      run.refsBox = box;
      if (run.answer && run.answer.parentNode) run.answer.after(box);
      else run.built.after(box);
    }
    box.textContent = '';
    box.appendChild(el('span', 'wm2-refs-label', T('wm2.refs_label')));
    srcs.forEach((s) => {
      const u = String(s.url || '');
      let host = '';
      try { host = new URL(u).hostname.replace(/^www\./, ''); } catch (_e) { host = ''; }
      const txt = String(s.title || host || u).trim();
      const a = el('a', 'wm2-ref', txt.length > 42 ? txt.slice(0, 41) + '…' : txt);
      a.href = u; a.target = '_blank'; a.rel = 'noopener noreferrer';
      a.title = (s.title ? s.title + ' — ' : '') + u;
      if (s.tier) a.dataset.tier = String(s.tier);
      box.appendChild(a);
    });
  }
  function openAsk(run, ev) {
    const qs = ((ev && ev.questions) || []).filter((q) => q && (q.q || (q.options || []).length));
    if (!qs.length) return;
    closeAsk();
    const logEl = askLog(run, ev);
    const back = el('div', 'wm2-ask-back'); back.id = 'wm2-ask';
    const box = el('div', 'wm2-ask');
    box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-labelledby', 'wm2-ask-title');
    const head = el('div', 'wm2-ask-h');
    const title = el('b', 'wm2-ask-title', T('wm2.ask_title')); title.id = 'wm2-ask-title';
    head.appendChild(title);
    const x = el('button', 'wm2-btn ghost wm2-ask-x', '✕'); x.type = 'button';
    x.setAttribute('aria-label', T('wm2.ask_close')); x.title = T('wm2.ask_close');
    x.addEventListener('click', closeAsk);
    head.appendChild(x);
    const body = el('div', 'wm2-ask-body');
    const state = qs.map(() => ({ picked: new Set(), other: '' }));
    let sendBtn = null;
    const valueOf = (i) => {
      const st = state[i]; const out = [];
      st.picked.forEach((v) => {
        if (v === '__other__') { const t = st.other.trim(); if (t) out.push(t); }
        else out.push(v);
      });
      return out.join(', ');
    };
    const sync = () => { if (sendBtn) sendBtn.disabled = !qs.every((_, i) => !!valueOf(i)); };
    qs.forEach((q, qi) => {
      const qb = el('div', 'wm2-ask-qblock');
      qb.appendChild(el('div', 'wm2-ask-q', q.q || ''));
      const list = el('div', 'wm2-ask-opts');
      list.setAttribute('role', q.multi ? 'group' : 'radiogroup');
      let inp = null;
      const refresh = () => {
        const st = state[qi];
        list.querySelectorAll('.wm2-ask-opt').forEach((b) => {
          const on = st.picked.has(b.dataset.label);
          b.classList.toggle('chosen', on);
          b.setAttribute('aria-checked', on ? 'true' : 'false');
        });
        if (inp) { inp.hidden = !st.picked.has('__other__'); if (!inp.hidden) inp.focus(); }
        sync();
      };
      const addCard = (label, desc, val) => {
        const b = el('button', 'wm2-ask-opt' + (val === '__other__' ? ' wm2-ask-otheropt' : '')); b.type = 'button';
        b.setAttribute('role', q.multi ? 'checkbox' : 'radio');
        b.setAttribute('aria-checked', 'false');
        b.dataset.label = val;
        b.appendChild(el('span', 'wm2-ask-opt-l', label));
        b.appendChild(el('span', 'wm2-ask-opt-d', desc || ''));
        b.addEventListener('click', () => {
          const st = state[qi];
          if (q.multi) { if (st.picked.has(val)) st.picked.delete(val); else st.picked.add(val); }
          else { st.picked.clear(); st.picked.add(val); }
          refresh();
        });
        list.appendChild(b);
        return b;
      };
      (q.options || []).forEach((o) => {
        const lab = typeof o === 'string' ? o : (o.label || '');
        const dsc = typeof o === 'string' ? '' : (o.desc || '');
        addCard(lab, dsc, lab);
      });
      addCard(T('wm2.ask_other'), T('wm2.ask_other_d'), '__other__');
      inp = el('input', 'wm2-ask-other'); inp.type = 'text'; inp.hidden = true;
      inp.placeholder = T('wm2.ask_other_ph'); inp.setAttribute('aria-label', T('wm2.ask_other'));
      inp.addEventListener('input', () => {
        state[qi].other = inp.value;
        if (inp.value.trim() && !state[qi].picked.has('__other__')) state[qi].picked.add('__other__');
        else if (!inp.value.trim()) state[qi].picked.delete('__other__');
        list.querySelectorAll('.wm2-ask-opt').forEach((b) => {
          const on = state[qi].picked.has(b.dataset.label);
          b.classList.toggle('chosen', on);
          b.setAttribute('aria-checked', on ? 'true' : 'false');
        });
        sync();
      });
      inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); if (sendBtn && !sendBtn.disabled) sendBtn.click(); } });
      qb.append(list, inp);
      body.appendChild(qb);
    });
    const foot = el('div', 'wm2-ask-foot');
    foot.appendChild(el('span', 'wm2-ask-hint', T('wm2.ask_hint')));
    const cancel = el('button', 'wm2-btn ghost wm2-ask-cancel', T('wm2.ask_close')); cancel.type = 'button';
    cancel.addEventListener('click', closeAsk);
    sendBtn = el('button', 'wm2-btn primary wm2-ask-send', T('wm2.ask_send'));
    sendBtn.type = 'button'; sendBtn.disabled = true;
    sendBtn.addEventListener('click', () => {
      if (S.busy) { toast(T('wm2.busy')); return; }
      if (!qs.every((_, i) => !!valueOf(i))) return;
      if (ev.submit) { const vals = qs.map((_, i) => valueOf(i)); closeAsk(); ev.submit(vals); return; }   // FF1 · asked by the page, no model
      const msg = qs.length === 1
        ? valueOf(0)
        : qs.map((q, i) => (q.q || T('wm2.form_q', { n: i + 1 })) + ': ' + valueOf(i)).join('\n');
      closeAsk();
      send(msg);
    });
    foot.append(cancel, sendBtn);
    box.append(head, body, foot);
    back.appendChild(box);
    back.addEventListener('mousedown', (e) => { if (e.target === back) closeAsk(); });
    document.body.appendChild(back);
    const key = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); closeAsk(); return; }
      if (e.key !== 'Tab') return;
      const f = Array.from(box.querySelectorAll('.wm2-ask-opt, input:not([hidden]), button:not(.wm2-ask-opt)'));
      if (!f.length) return;
      const first = f[0], last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener('keydown', key);
    askOpen = { back, run, ev, key, logEl };
    logEl.hidden = true;
    const firstOpt = box.querySelector('.wm2-ask-opt');
    if (firstOpt) firstOpt.focus();
  }
  // FANFIC2 · a fanfic save sets itself up, step by step: the wiki → (its arcs arrive) → where it starts and what the PC
  // knows → one card. Closing a question stops here; the next visit goes on from the same step.
  let srcRun = null;
  async function askSource() {
    if (!S.agent || askOpen || S.busy) return;
    let hist = false;                              // REALFOLK 12-30 · its line belongs to the people's room too
    const line = (key, v) => {                     // one round holds the whole set-up; its line says what is going on
      if (!srcRun) {
        srcRun = newRun('agent', '', { replay: true });
        srcRun.agent = true; srcRun.tags = hist ? ['npc', 'world'] : ['world']; srcRun.root.dataset.tags = srcRun.tags.join(' ');
        srcRun.note = row(srcRun, null, 'warn', '');
        finish(srcRun, { type: 'done', summary: { skills: 0, cards: 0, pending: 0, conflicts: 0 } });
        setOpen(srcRun, true, true);
      }
      srcRun.note.querySelector('.wm2-rtext').textContent = T(key, v);
    };
    let r = await call('/source' + q({ lang: I18N.lang }));
    hist = !!(r.ok && r.data.history);
    $('#wm2-tab-canon').hidden = !(r.ok && r.data.source && r.data.source.title);
    if (r.ok && r.data.step === 'find') { line('wm2.source_find'); r = await call('/source' + q({ lang: I18N.lang, find: 1 })); }
    while (r.ok && r.data.step === 'wait') {
      const w = r.data.wiki || {};
      const key = r.data.history && w.stage === 'register' ? 'wm2.history_register' : r.data.history && w.stage === 'people' ? 'wm2.history_people' : { people: 1, world: 1, fill: 1, bonds: 1, timeline: 1 }[w.stage] ? 'wm2.source_' + w.stage : w.stage === 'arcs' ? 'wm2.source_wait' : 'wm2.source_pages';
      line(key, { n: w.done || 0, m: w.total || 0 });
      await new Promise((ok) => setTimeout(ok, 1500));
      r = await call('/source' + q({ lang: I18N.lang }));
    }
    if (r.ok && r.data.step === 'error') { line('wm2.source_error', { e: r.data.error || '' }); return; }
    if (r.ok && r.data.step === 'review') {
      line(r.data.history ? 'wm2.history_ready' : 'wm2.source_ready');
      const again = el('button', 'wm2-btn primary', T('wm2.pack_open')); again.type = 'button';
      again.addEventListener('click', () => openPack(r.data.pack));
      srcButton(again);
      if (!askOpen && !S.busy) openPack(r.data.pack);
      return;
    }
    const qs = r.ok ? (r.data.questions || []) : [];
    if (!qs.length || askOpen || S.busy) return;
    line(qs[0].id === 'mend' ? 'wm2.source_mend' : qs[0].id === 'pc' ? 'wm2.source_next' : 'wm2.source_row');
    openAsk(srcRun, { questions: qs, submit: (vals) => {
      const answers = {};
      qs.forEach((x, i) => { answers[x.id] = vals[i]; });
      return answerSource(srcRun, answers);
    } });
  }
  function srcButton(b) {                          // the set-up line's one button
    srcRun.root.querySelectorAll('.wm2-srcbtn').forEach((x) => x.remove());
    b.classList.add('wm2-srcbtn');
    srcRun.note.after(b);
  }
  async function answerSource(run, answers) {
    const p = await call('/source', { answers });
    run.root.querySelectorAll('.wm2-asklog').forEach((x) => x.remove());
    if (!p.ok) { toast((p.data && p.data.error) || T('wm2.source_failed')); return; }
    refreshSide();
    askSource();
  }
  // FANFIC2 H6 · everything the set-up made, on one page: names on one side, the person on the other, one press at the end.
  function openPack(pk) {
    const old = document.getElementById('wm2-pack'); if (old) old.remove();
    const drop = new Set(), on = {}, edit = {};
    const back = el('div', 'wm2-ask-back'); back.id = 'wm2-pack';
    const box = el('div', 'wm2-ask wm2-pack'); box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-labelledby', 'wm2-pack-title');
    const from = document.activeElement;
    const close = () => { back.remove(); document.removeEventListener('keydown', key); if (from && from.focus) from.focus(); };
    const key = (e) => {
      if (e.key === 'Escape') { e.preventDefault(); close(); return; }
      if (e.key !== 'Tab') return;
      const f = Array.from(box.querySelectorAll('button, input, textarea, summary, a[href]')).filter((x) => !x.disabled && x.offsetParent);
      if (!f.length) return;
      if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
    };
    const head = el('div', 'wm2-ask-h');
    const h = el('b', 'wm2-ask-title', T('wm2.pack_title')); h.id = 'wm2-pack-title';
    const x = el('button', 'wm2-btn ghost wm2-ask-x', '✕'); x.type = 'button'; x.setAttribute('aria-label', T('wm2.ask_close')); x.addEventListener('click', close);
    head.append(h, x);
    const top = el('div', 'wm2-pack-top');
    const fold = (label, rows) => {
      const d = el('details', 'wm2-pack-fold'); d.appendChild(el('summary', '', label));
      rows.forEach((r) => { const li = el('p', ''); li.append(el('b', '', r.name), el('span', '', r.about ? ' ' + r.about : '')); if (r.guess) li.append(el('small', 'wm2-dim', ' ' + T('wm2.pack_guess'))); d.appendChild(li); });
      return d;
    };
    if (pk.places.length) top.appendChild(fold(T('wm2.pack_places', { n: pk.places.length }), pk.places));
    if (pk.factions.length) top.appendChild(fold(T('wm2.pack_factions', { n: pk.factions.length }), pk.factions));
    if (pk.events) top.appendChild(el('p', 'wm2-dim', T('wm2.pack_line', { n: pk.events, d: pk.days })));
    if (pk.places_later) top.appendChild(el('p', 'wm2-dim', T('wm2.pack_later', { n: pk.places_later })));
    if (pk.hidden.length) top.appendChild(el('p', 'wm2-dim', T('wm2.pack_hidden', { list: pk.hidden.join(', ') })));
    if (pk.failed.length) top.appendChild(el('p', 'wm2-pack-bad', T(pk.history ? 'wm2.history_check' : 'wm2.pack_failed', { list: pk.failed.join(' · ') })));
    if (pk.history && pk.invented.length) top.appendChild(el('p', 'wm2-dim', T('wm2.history_invented', { list: pk.invented.join(', ') })));
    const main = el('div', 'wm2-pack-main');
    const side = el('div', 'wm2-pack-names'), one = el('div', 'wm2-pack-one');
    const find = el('input', 'wm2-pack-find'); find.type = 'search'; find.placeholder = T('wm2.pack_find'); find.setAttribute('aria-label', T('wm2.pack_find'));
    const list = el('div', 'wm2-pack-list');
    side.append(el('b', '', T('wm2.pack_people', { n: pk.people.length }) + (pk.unsure ? ' · ' + T('wm2.pack_unsure', { n: pk.unsure }) : '')), find, list);
    const btns = {};
    const mark = (p) => { btns[p.id].classList.toggle('out', drop.has(p.id)); };
    const show = (p) => {
      Object.values(btns).forEach((b) => b.removeAttribute('aria-current')); btns[p.id].setAttribute('aria-current', 'true');
      main.classList.add('one-open'); one.textContent = '';
      const bk = el('button', 'wm2-btn ghost wm2-pack-back', T('wm2.pack_back')); bk.type = 'button';
      bk.addEventListener('click', () => { main.classList.remove('one-open'); btns[p.id].focus(); });
      one.appendChild(bk);
      if (pk.history) {                            // REALFOLK 12-30 · where the card comes from · somebody else of that name
        const src = el('p', 'wm2-dim', T('wm2.history_from') + ' ');
        if (/^https:\/\/en\.wikipedia\.org\//.test(p.link)) { const a = el('a', '', decodeURIComponent(p.link.split('/wiki/')[1] || '').replace(/_/g, ' ')); a.href = p.link; a.target = '_blank'; a.rel = 'noopener noreferrer'; src.appendChild(a); }
        one.appendChild(src);
        const which = async (title, b) => {
          PPUI.btnBusy(b, true);
          const r = await call('/source', { which: { id: p.id, title } });
          PPUI.btnBusy(b, false);
          if (!r.ok) { toast((r.data && r.data.error) || r.error || T('wm2.source_failed')); return; }
          close(); askSource();
        };
        p.or.concat(['']).forEach((t) => { const b = el('button', 'wm2-btn ghost', t ? T('wm2.history_other', { n: t }) : T('wm2.history_none')); b.type = 'button'; b.addEventListener('click', () => which(t, b)); one.appendChild(b); });
      }
      const g = (k) => (p.guess || []).indexOf(k) >= 0;
      const inp = (k, area) => {
        const lab = el('label', 'wm2-pack-f'); lab.appendChild(el('span', '', T('wm2.pack_' + k) + (pk.history && g(k) ? ' (' + T('wm2.pack_guess') + ')' : '')));
        const i = el(area ? 'textarea' : 'input', ''); if (area) i.rows = 3;
        if (k === 'age') { i.type = 'number'; i.min = 1; }
        const was = p[k] == null ? '' : String(p[k]); i.value = edit[p.id] && edit[p.id][k] != null ? edit[p.id][k] : was;
        i.addEventListener('input', () => {
          const v = i.value.trim(); edit[p.id] = edit[p.id] || {};
          if (v === was || !v) delete edit[p.id][k]; else edit[p.id][k] = k === 'age' ? parseInt(v, 10) : v;
        });
        lab.appendChild(i); one.appendChild(lab);
        const tip = pk.history && p.hint[k];       // the author's own words run ahead of the day: offered, never changed by itself
        if (tip) {
          const w = el('p', 'wm2-pack-bad', T('wm2.history_ahead') + ' ' + tip); const b = el('button', 'wm2-btn ghost', T('wm2.history_use')); b.type = 'button';
          b.addEventListener('click', () => { i.value = tip; i.dispatchEvent(new Event('input')); b.disabled = true; });
          one.append(w, b);
        }
      };
      inp('name'); inp('role'); inp('age'); inp('about', true);
      if (!pk.history) one.appendChild(el('b', 'wm2-pack-h', T('wm2.pack_have')));
      if (!p.have.length && !pk.history) one.appendChild(el('p', 'wm2-dim', T('wm2.pack_none')));
      const ul = el('ul', 'wm2-pack-pow');
      p.have.forEach((w) => { const li = el('li', ''); li.append(el('b', '', w.name), el('span', '', w.th ? ' ' + w.th : '')); if (w.guess) li.append(el('small', 'wm2-dim', ' ' + T('wm2.pack_guess'))); ul.appendChild(li); });
      one.appendChild(ul);
      if (p.unsure.length) {
        one.appendChild(el('b', 'wm2-pack-h', T('wm2.pack_unsure_h')));
        p.unsure.forEach((w) => {
          const lab = el('label', 'wm2-pack-chk'); const c = el('input', ''); c.type = 'checkbox'; c.checked = (on[p.id] || []).indexOf(w.name) >= 0;
          c.addEventListener('change', () => { on[p.id] = (on[p.id] || []).filter((n) => n !== w.name); if (c.checked) on[p.id].push(w.name); });
          const t = el('span', ''); t.append(el('b', '', w.name), el('span', '', w.th ? ' ' + w.th : ''));
          lab.append(c, t); one.appendChild(lab);
        });
      }
      const dl = el('dl', 'wm2-pack-rows');
      p.rows.forEach((r) => { dl.appendChild(el('dt', '', T('wm2.pack_r_' + r[0]) + (g(r[0]) ? ' (' + T('wm2.pack_guess') + ')' : ''))); dl.appendChild(el('dd', '', r[1])); });
      one.appendChild(dl);
      if (p.new) {
        const out = el('button', 'wm2-btn ghost', T(drop.has(p.id) ? 'wm2.pack_in' : 'wm2.pack_out')); out.type = 'button';
        out.addEventListener('click', () => { if (drop.has(p.id)) drop.delete(p.id); else drop.add(p.id); out.textContent = T(drop.has(p.id) ? 'wm2.pack_in' : 'wm2.pack_out'); mark(p); });
        one.appendChild(out);
      }
      one.scrollTop = 0;
    };
    pk.people.forEach((p) => {
      const b = el('button', 'wm2-pack-p'); b.type = 'button'; b.dataset.id = p.id;
      const l = el('span', 'wm2-pack-pn'); l.appendChild(el('b', '', p.name));
      if (p.new) l.appendChild(el('small', 'wm2-dim', ' ' + T('wm2.pack_new')));
      if (p.unsure.length) l.appendChild(el('small', 'wm2-pack-q', ' ? ' + p.unsure.length));
      if (pk.history && Object.keys(p.hint).length) l.appendChild(el('small', 'wm2-pack-q', ' ' + T('wm2.history_look')));
      if (pk.history && p.or.length) l.appendChild(el('small', 'wm2-pack-q', ' ' + T('wm2.history_which')));
      b.append(l, el('span', 'wm2-pack-pr', p.role));
      b.addEventListener('click', () => show(p)); btns[p.id] = b; list.appendChild(b);
    });
    find.addEventListener('input', () => { const v = find.value.trim().toLowerCase(); pk.people.forEach((p) => { btns[p.id].hidden = !!v && (p.name + ' ' + p.id.replace(/_/g, ' ')).toLowerCase().indexOf(v) < 0; }); });
    one.appendChild(el('p', 'wm2-dim', T('wm2.pack_pick')));
    main.append(side, one);
    const foot = el('div', 'wm2-ask-foot');
    foot.appendChild(el('span', 'wm2-ask-hint', T('wm2.pack_note')));
    const later = el('button', 'wm2-btn ghost', T('wm2.ask_close')); later.type = 'button'; later.addEventListener('click', close);
    const save = el('button', 'wm2-btn primary wm2-pack-save', T('wm2.pack_save')); save.type = 'button';
    save.addEventListener('click', async () => {
      PPUI.btnBusy(save, true);
      const r = await call('/source', { accept: { drop: Array.from(drop), on, edit } });
      PPUI.btnBusy(save, false);
      if (!r.ok) { toast(r.status === 409 ? T('wm2.err_turn') : T('wm2.pack_badly', { e: (r.data && ((r.data.failed || [])[0] || {}).error) || r.error || '' })); return; }
      close(); packSaved(r.data); refreshSide();
      const np = await call('/npcs' + q({ who: '', lang: I18N.lang })); if (np.ok) S.people = np.data.people || [];
    });
    foot.append(later, save);
    box.append(head, top, main, foot); back.appendChild(box); document.body.appendChild(back);
    document.addEventListener('keydown', key);
    const f0 = list.querySelector('button'); if (f0) f0.focus();
  }
  function packSaved(d) {
    const bad = d.failed || [];
    const t = bad.length ? T('wm2.pack_partial', { n: d.applied, m: bad.length, list: bad.slice(0, 4).map((x) => x.file).join(', ') }) : T('wm2.source_saved', { n: d.applied });
    if (!srcRun) return;
    srcRun.note.querySelector('.wm2-rtext').textContent = t;
    srcRun.root.querySelectorAll('.wm2-srcbtn').forEach((x) => x.remove());
    if (d.seq == null) return;
    const b = el('button', 'wm2-btn ghost', T('wm2.undo_task')); b.type = 'button';
    b.addEventListener('click', async () => {
      if (!confirm(T('wm2.undo_task_ask'))) return;
      PPUI.btnBusy(b, true);
      const r = await call('/undo', { seq: d.seq });
      PPUI.btnBusy(b, false);
      if (!r.ok || r.data.ok === false) { toast(r.status === 409 ? T('wm2.err_turn') : T('wm2.undo_failed', { error: errText(r.code, r.data.error || r.error) })); return; }
      b.remove(); toast(T('wm2.undone')); refreshSide(); askSource();
    });
    srcButton(b);
  }
  window.PPPack = { open: openPack };                          // UI live tests
  window.PPWingmanAsk = { open: openAsk, close: closeAsk };   // UI live tests drive the popup without a model

  // G9 · the run's cards were confirmed in one press = ONE author-log row: one button takes the whole task back
  function paintTaskUndo(run) {
    const bar = run.bar;
    const cards = run.cardIds.map((x) => S.cards[x]).filter(Boolean);
    const seqs = Array.from(new Set(cards.filter((c) => c.status === 'applied' && c._seq != null).map((c) => c._seq)));
    if (!seqs.length) { bar.hidden = true; return; }
    bar.hidden = false;
    const info = el('div', 'wm2-pinfo');
    info.appendChild(el('span', 'wm2-pwhat', T('wm2.task_saved', { n: cards.filter((c) => c.status === 'applied').length })));
    const b = el('button', 'wm2-btn ghost', T('wm2.undo_task')); b.type = 'button';
    b.addEventListener('click', async () => {
      if (!confirm(T('wm2.undo_task_ask'))) return;
      PPUI.btnBusy(b, true);
      let bad = null;
      for (const sq of seqs) {
        const res = await call('/undo', { seq: sq });
        if (!res.ok || res.data.ok === false) { bad = res; break; }
      }
      PPUI.btnBusy(b, false);
      if (bad) { toast(bad.status === 409 ? T('wm2.err_turn') : T('wm2.undo_failed', { error: errText(bad.code, bad.data.error || bad.error) })); return; }
      cards.forEach((c) => { if (c.status === 'applied' && seqs.indexOf(c._seq) >= 0) { c.status = 'undone'; paintAll(c.id); } });
      toast(T('wm2.undone'));
      paintSum(run);
      refreshSide();
    });
    const acts = el('div', 'wm2-pacts'); acts.append(b, foldBtn(run, cards.length));
    bar.append(info, acts);
  }

  // ============================================================================
  //  BOOT
  // ============================================================================
  $('#wm2-name').textContent = id;
  document.title = 'PulsarPrime · ' + T('wm2.page_title') + ' · ' + id;

  const ready = (async function boot() {
    try {
      const saved = lsGet('pp.wm2.room.' + id);
      S.who = lsGet('pp.wm2.who.' + id) || null;      // 8D · the person last selected in this campaign's NPC room
      const askWho = new URLSearchParams(location.search).get('who');   // PCARD Q9 · the play window's "open in Wingman"
      if (askWho) { S.who = askWho; lsSet('pp.wm2.who.' + id, askWho); }
      const first = new URLSearchParams(location.search).get('room') || saved || 'world';
      if (await initAgent()) {                   // W4 · the one room — the last chip this campaign was on
        S.chip = chipOf(lsGet('pp.wm2.chip.' + id) || 'all');
        const ur = new URLSearchParams(location.search).get('room');      // W6 · the doors with ?room=&who= land on that chip
        if (ur && ROOMS.indexOf(ur) >= 0) S.chip = chipOf(ur);
        const np = await call('/npcs' + q({ who: '', lang: I18N.lang }));   // the person chips
        if (np.ok) S.people = np.data.people || [];
      }
      await loadPrefs();
      await Promise.all([loadContext(), setRoom(first), loadGate(), loadLock(), loadOrders()]);
      paintBookBtn();
      const say = new URLSearchParams(location.search).get('say');      // SAVEGUARD S5 · the play page's "mend it" — filled in, never sent
      if (say && !$('#wm2-field').value) { $('#wm2-field').value = say; $('#wm2-field').dispatchEvent(new Event('input', { bubbles: true })); $('#wm2-field').focus(); }
      if (new URLSearchParams(location.search).get('book')) PPStoryBook.open(new URLSearchParams(location.search).get('book'));
      const j = lsGet('pp.wm2.job.' + id); if (j) watchJob(j);
      if (!S.agent) skillsFor(S.room);        // warm the / menu for the room on screen
      try { PPV2Clock.start(true, { view: 'author' }); } catch (_e) { /* no clock on this page */ }   // UNLK2 U6
    } catch (e) {
      console.warn('[wingman] boot failed', e);
      const n = $('#wm2-notice'); n.textContent = T('wm2.boot_failed'); n.hidden = false;
    } finally {
      PPUI.hideBoot();
      try { performance.mark('pp-wm2-ready'); } catch (_e) { /* old browser */ }
      askSource().catch((e) => console.warn('[wingman] source question', e));
      askImport().catch((e) => console.warn('[wingman] import page', e));      // STCARD 12-31 · a draft that waits opens again
    }
  })();

  // ---- hooks for the render tests (the coordinator drives this page against a private server) ----
  window.PPWingman = {
    ready,
    state() {
      const out = { room: S.room, busy: S.busy, gate: S.gate, job: S.job, deep: deepBox.checked, rooms: {},
                    who: S.who, people: S.people.map((p) => p.id), agent: S.agent, chip: S.chip };
      ALLR.forEach((r) => {
        out.rooms[r] = { loaded: S.rooms[r].loaded, runs: S.rooms[r].runs.map((x) => ({
          id: x.id || null, done: x.done, folded: x.root.classList.contains('folded'), cards: x.cardIds.slice(),
          conflicts: x.nConflicts, error: x.error, hidden: !!x.root.hidden, tags: x.tags || null })) };
      });
      out.cards = Object.keys(S.cards).map((k) => ({ id: k, status: S.cards[k].status, op: S.cards[k].op, big: !!S.cards[k].big }));
      return out;
    },
    setRoom,
    setChip,
    setWho,
    send,
    // Render a round from a list of SSE events without any server (layout tests).
    replay(events, opts) {
      opts = opts || {};
      const run = newRun(opts.room || S.room, opts.message || '', { skill: opts.skill, replay: !!opts.replay });
      (events || []).forEach((ev) => onEvent(run, ev));
      return run.id || true;
    },
    refresh: refreshSide,
  };
})();
