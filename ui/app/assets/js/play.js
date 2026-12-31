/* ===== PulsarPrime — Play screen (dual-core backend) =====
   The in-campaign play screen: a single chat window for the main story turn
   (POST /api/send {input}), streamed as Server-Sent Events over fetch.

   Building the world & cast now lives in the Edit → Wingman screen; this page is
   play only. The backend owns the transcript (folder-per-campaign), so on entry
   we select this campaign as the engine's active db, load its history, then send
   turns — appending optimistically and streaming the reply live. A one-time
   opening gate covers the log until the story has begun. */
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const K = window.PPChatKit;

  const id = new URLSearchParams(location.search).get('id');
  if (!id) { location.replace('menu.html'); return; }
  // Address every /api/* call on this page to THIS campaign, so a second tab (or a test
  // script) working on another one can no longer redirect our requests. See campaignctx.js.
  PPCampaign.bind(id);

  const INTRO = I18N.t('play.intro');

  let thread = null;        // [{role:'ai'|'user'|'note', text, tid, field}]; null = not loaded yet
  let keepable = new Set(); // 10-16 rewindto: turn ids "ย้อนกลับมาเทิร์นนี้" can keep (server's `rewind` list)
  let lastTid = null;       // BRANCH · the newest turn on screen — forkable even with no checkpoint after it
  let more = false;         // 10-18 older: turns older than the first one on screen exist (server's `more`)
  let fromTid = null;       // …the oldest turn the player paged back to; null = the default newest window
  let busy = false;
  let playStarted = null;   // null = unknown; set from /api/play/status (opening gate)

  // ---- toast ----
  let toastTimer;
  function toast(msg) {
    const t = $('#toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
  }

  // ---- rendering ----
  const log = $('#log-play');
  function scrollToEnd() { const el = $('#scroll'); if (el) el.scrollTop = el.scrollHeight; }
  // 10-18 older · the screen opens on the newest 100 turns; this button at the top of the log pages back
  // 100 at a time to turn 1. It sits OUTSIDE #log-play so log rows ↔ thread stay 1:1. A reload starts over.
  const PAGE = 100;
  const olderBtn = document.createElement('button');
  olderBtn.type = 'button'; olderBtn.className = 'btn load-older'; olderBtn.hidden = true;
  olderBtn.textContent = I18N.t('common.load_older', { n: PAGE });
  olderBtn.addEventListener('click', loadOlder);
  log.before(olderBtn);
  function render() {
    olderBtn.hidden = !more;
    log.textContent = '';
    const arr = thread || [];
    const regenIdx = K.lastRegenAiIndex(arr);
    arr.forEach((m, i) => log.appendChild(m.role === 'skip' ? skipCard(m.card, false, m.tid)
      : K.bubbleRow(m, i, regenIdx, ACTS)));
  }
  // v2 6C.4 · the news card of a time skip: three headings, built by the machine from what the PC knows. It sits folded
  // under the turn's bubble and opens by hand. Not a message — no copy/edit/regenerate (log rows ↔ thread stay 1:1).
  // 7-e · a span of game time in the reader's language. The server's words are Thai (they are the prompt's words too); on a
  // Thai screen they are kept as they are, on any other the minutes are worded here — same steps as skipper.span_words
  function spanWords(min, thai) {
    if (I18N.lang === 'th' || min == null) return thai || '';
    const m = Math.max(1, Math.round(min)), u = (n, k) => n + ' ' + I18N.t('play.unit_' + k + (n === 1 ? '' : 's'));
    if (m < 90) return u(m, 'minute');
    if (Math.round(m / 60) < 24) return u(Math.round(m / 60), 'hour');
    const d = Math.round(m / 1440);
    if (d < 7) return u(d, 'day');
    if (d < 28) { const w = Math.floor(d / 7), r = d % 7; return u(w, 'week') + (r && w < 2 ? ' ' + u(r, 'day') : ''); }
    if (d < 365) return u(Math.round(d / 30), 'month');
    const y = Math.floor(d / 365), mo = Math.round((d % 365) / 30);
    return mo >= 12 ? u(y + 1, 'year') : u(y, 'year') + (mo > 0 ? ' ' + u(mo, 'month') : '');
  }
  function skipCard(card, open, tid) {
    const d = document.createElement('details');
    d.className = 'skip-card';
    d.open = !!open;
    seenWhenRead(d, tid);
    const sm = document.createElement('summary');
    const sw = spanWords(card.to != null && card.from != null ? card.to - card.from : null, card.words);
    // LIVINGWORLD W3b · the "while you were away" card is this same card; only its first line differs
    sm.textContent = card.size === 'away' ? I18N.t(card.kind === 'travel' ? 'play.away_news_travel' : 'play.away_news_return', { words: sw })
      : I18N.t('play.skip_news', { words: sw });
    d.appendChild(sm);
    const n = card.news || {};
    let any = false;
    // 12-29 the owner: a list in the middle of a novel breaks the mood — the card is a passage; the lists live in the jobs and world panels.
    // No passage (an older card · the call failed) = the same news as running text, never bullets.
    if (card.recap) {
      any = true;
      card.recap.split(/\n+/).filter(Boolean).forEach(x => { const p = document.createElement('p'); p.className = 'sk-tale'; p.textContent = x; d.appendChild(p); });
      const own = [...(n.pc || []), ...(n.close || [])];      // what the machine alone counted (pay, skills, people): the passage may leave it out
      if (own.length) { const p = document.createElement('p'); p.className = 'sk-none'; p.textContent = own.join(' · '); d.appendChild(p); }
    } else
    [['pc', 'play.skip_h_pc'], ['projects', 'play.skip_h_projects'], ['waiting', 'play.skip_h_waiting'], ['close', 'play.skip_h_close'], ['world', 'play.skip_h_world']].forEach(([k, key]) => {
      if (!(n[k] || []).length) return;
      any = true;
      const p = document.createElement('p'); p.className = 'sk-tale';
      const b = document.createElement('b'); b.textContent = I18N.t(key) + ' ';
      p.append(b, n[k].join(' · ')); d.appendChild(p);
    });
    if (card.stopped_th) {
      const p = document.createElement('div'); p.className = 'sk-stop';
      p.textContent = I18N.t('play.skip_stopped', { why: card.stopped_th });
      d.appendChild(p);
    } else if (!any) {
      const p = document.createElement('div'); p.className = 'sk-none'; p.textContent = I18N.t('play.skip_none');
      d.appendChild(p);
    }
    return d;
  }
  // 7-a · the "!" on 🌍 for news nobody has read: a card counts as read once it has stayed OPEN on screen for a
  // moment (a quarter of it in view for 1.2 s — the page passes over it while it boots and scrolls to the end,
  // which is not reading) or was opened by hand. A card that came in this turn has no turn number yet (tid
  // undefined) — the rail fills in the newest one it knows after the turn is logged.
  let newsObs = null;
  const READ_MS = 1200;
  function seenWhenRead(el, tid) {
    const mark = () => { try { PPPcPanel.sawNews(tid == null ? null : tid); } catch (e) { /* no rail on this page */ } };
    // opened by hand → read. A card created open fires one 'toggle' of its own (queued by setting .open) — not a hand
    let own = el.open;
    el.addEventListener('toggle', () => { if (own) { own = false; return; } if (el.open) mark(); });
    if (!('IntersectionObserver' in window)) return;
    if (!newsObs) newsObs = new IntersectionObserver((es) => es.forEach(e => {
      const t = e.target;
      if (e.isIntersecting && t.open && (e.intersectionRatio >= 0.25 || e.intersectionRect.height >= 120)) {
        if (!t._dwell) t._dwell = setTimeout(() => { if (t.isConnected) { newsObs.unobserve(t); t._seen && t._seen(); } }, READ_MS);
      } else if (t._dwell) { clearTimeout(t._dwell); t._dwell = null; }
    }), { threshold: [0, 0.25, 0.5] });
    el._seen = mark;
    newsObs.observe(el);
  }
  // Add ONE row for the message just pushed onto `thread`, instead of render(). send() used to
  // rebuild the whole log here (516 bubbles on a long campaign) and scrollToEnd() then forced a
  // layout of all of it — ~1s of frozen screen before /api/send was even fetched, growing with
  // the story. A new message changes only one thing on the rows already drawn: the previous
  // last AI reply stops being regenerable, so its button is dropped. (log rows ↔ thread 1:1.)
  function appendLast() {
    const i = thread.length - 1;
    const was = K.lastRegenAiIndex(thread.slice(0, i));
    const old = was >= 0 && log.children[was];
    if (old) old.querySelectorAll('.act-btn').forEach(b => {
      if (b.title === I18N.t('common.regenerate')) b.remove();
    });
    log.appendChild(K.bubbleRow(thread[i], i, K.lastRegenAiIndex(thread),
      ACTS));
  }

  // ---- message actions: copy / edit (text-only, persisted) / regenerate (last AI) / rewind-to (player line)
  //      / BRANCH 11-13: fork the story at this player line into its own campaign ----
  const ACTS = { copy: copyMsg, edit: startEditMsg, regen: regenerate, rewind: rewindTo,
                 canRewind: (m) => keepable.has(m.tid),
                 branch: branchHere,
                 // a turn is forkable when its successor still has a checkpoint (same list the server
                 // uses for rewind-to) OR when it is the newest turn — the live state IS "after it".
                 canBranch: (m) => keepable.has(m.tid) || m.tid === lastTid };
  async function copyMsg(m) {
    try { await K.copyText(m.text); toast(I18N.t('common.copied')); }
    catch (e) { toast(I18N.t('common.copy_failed')); console.warn(e); }
  }

  function startEditMsg(m, b) {
    if (busy) return;
    K.startEditMsg(m, b, async (txt) => {
      const r = await fetch('/api/edit', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ turn: m.tid, field: m.field, text: txt }) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) { toast(I18N.t('common.save_failed')); throw new Error(d.error || ('HTTP ' + r.status)); }
      m.text = txt; render();
      // Edit fixes the TEXT everywhere (transcript + recall), but never re-derives world state.
      // If the reader meant to change what actually happened, point them at Regenerate (safe at the tip).
      toast(d.is_latest && m.field === 'narrator'
        ? I18N.t('play.edit_saved_hint')
        : I18N.t('common.saved'));
    });
  }

  async function regenerate() {
    if (busy) return;
    const t = thread || [];
    const ja = K.lastRegenAiIndex(t);
    if (ja < 0) { toast(I18N.t('play.regen_last_only')); return; }
    let ju = -1;                                     // the user input that produced this AI reply
    for (let i = ja - 1; i >= 0; i--) { if (t[i].role === 'user') { ju = i; break; } }
    if (ju < 0) { toast(I18N.t('play.regen_cant')); return; }
    const userText = t[ju].text;
    busy = true; setBusy(true);
    try {
      const d = await (await fetch('/api/undo', { method: 'POST' })).json();
      if (!d.ok) throw new Error(d.error || 'undo failed');
    } catch (e) { toast(I18N.t('play.regen_failed')); console.warn(e); busy = false; setBusy(false); return; }
    t.splice(ju);                   // drop the last exchange; send() re-adds it
    render();
    busy = false; setBusy(false);   // hand busy management back to send()
    await send(userText);
  }

  // ---- history loading (backend owns the transcript) ----
  async function ensureLoaded(force) {
    if (thread && !force) return;
    let msgs = [];
    try {   // pages the player opened stay open across a send/undo/edit — only a reload goes back to 100
      msgs = threadFrom(await (await fetch('/api/history' + (fromTid != null ? '?since=' + fromTid : ''))).json());
    } catch (e) { console.warn('[play] history load failed', e); }
    if (msgs.length === 0) msgs = [{ role: 'ai', text: INTRO }];   // client-only greeting
    thread = msgs;
  }
  // The server's turn list → thread rows. ONE builder for history and undo: undo used to rebuild its own
  // rows without tid/field, so after a rewind the bubbles lost edit (and would lose rewind-to) until reload.
  function threadFrom(d) {
    const msgs = [];
    keepable = new Set(d.rewind || []);
    more = !!d.more;
    lastTid = 0;              // rebuilt from this slice; loadOlder() preserves the newer value
    (d.turns || []).forEach(t => {
      // BRANCH · the newest turn has no successor checkpoint but is still a legal fork point
      // (the server forks from live state) — remember it as the list is built.
      if (t.turn != null) lastTid = Math.max(lastTid || 0, Number(t.turn) || 0);
      // v2 3.7.2: the automatic turn after the death question — its player line was written by the
      // machine ("(ฟื้นขึ้นมา)"), so it is not shown as something the player said.
      if (t.player && !t.auto) msgs.push({ role: 'user', text: t.player, tid: t.turn, field: 'player', cmd: cmdShow(t.player) });
      if (t.narrator) msgs.push({ role: 'ai',   text: t.narrator, tid: t.turn, field: 'narrator' });
      // 12-29 the owner: the story comes first; what the time brought is a folded summary UNDER that turn's bubble
      if (t.skip) msgs.push({ role: 'skip', card: t.skip, tid: t.turn });
      if (t.away) msgs.push({ role: 'skip', card: t.away, tid: t.turn });   // LIVINGWORLD W3b · "while you were away", same card
    });
    return msgs;
  }

  async function loadOlder() {
    const first = (thread || []).find(m => m.tid != null);
    if (busy || !first) return;
    PPUI.btnBusy(olderBtn, true);
    try {
      const d = await (await fetch('/api/history?before=' + first.tid)).json();
      const keep = keepable;
      const keepLast = lastTid;                          // an older page must not move the fork point
      const older = threadFrom(d);                       // sets `more` for the new top; keepable is merged below
      lastTid = keepLast;
      keepable = new Set([...keep, ...keepable]);
      if (older.length) {
        const sc = $('#scroll'), h0 = sc.scrollHeight, top0 = sc.scrollTop;
        thread = older.concat(thread);
        fromTid = older.find(m => m.tid != null).tid;
        render();
        sc.scrollTop = top0 + (sc.scrollHeight - h0);    // stay on the turn the player was reading
      } else { more = false; olderBtn.hidden = true; }
    } catch (e) { toast(I18N.t('common.load_older_failed')); console.warn('[play] older load failed', e); }
    PPUI.btnBusy(olderBtn, false);
  }

  /* ---- floating lines (plan UI 7 · v2 เฟส 7 7.2): one queue for every kind — a roll · a skill's new word · money in/out ·
     a thing into the bag · a mark/unlock · a time jump · the camera. 2026-11-09 BADGES (เจ้านาย: 'ขึ้นเรียงมา ป้ายบนสุดจะ
     ค้าง 10 วินาทีแล้วจาง จากนั้นป้ายต่อไปตามลำดับ ผู้ใช้คลิกปิดก่อนเวลาได้'): ONE line at a time, stacked down from the
     chat area's top corner; each slides in, HOLDS a full 10 s, then fades slowly and the next one follows. Clicking the
     line dismisses it early. A hidden tab does not use up the hold. The server sends a roll/money/item after the prose's
     first words and a mark/unlock/time-jump after the prose ends. The lane lives inside .app, so an open drawer pushes
     it along with the story. ---- */
  const FLOAT_MAX = 1, FLOAT_IN_MS = 250, FLOAT_MS = 10000, FLOAT_OUT_MS = 800;
  const floatQ = [];
  const calm = () => { try { return matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { return false; } };
  function floatLine(text, kind) {
    if (!text) return;
    floatQ.push({ text, kind });
    pumpFloats();
  }
  // BADGES · a new turn starts: the lines of the turn just read are not news any more — drop the queue and any line still on
  // screen. The same information stays in the turn's recap and on the cards, so nothing is lost by not showing it late.
  function clearFloats() {
    floatQ.length = 0;
    const lane = document.getElementById('pp-floats');
    if (lane) [...lane.children].forEach(el => { el._cancel && el._cancel(); el.remove(); });
  }
  function pumpFloats() {
    let lane = document.getElementById('pp-floats');
    if (!lane) {
      lane = document.createElement('div'); lane.id = 'pp-floats';
      lane.setAttribute('aria-live', 'polite'); lane.setAttribute('role', 'status');
      (document.querySelector('.play-app') || document.body).appendChild(lane);
    }
    while (floatQ.length && lane.querySelectorAll('.pp-float:not(.out)').length < FLOAT_MAX) {
      const f = floatQ.shift();
      const el = document.createElement('div');
      el.className = 'pp-float' + (f.kind ? ' g-' + f.kind : '');
      el.textContent = f.text;
      el.title = f.text;                                   // a long one is cut with … — the whole line on hover
      el.setAttribute('role', 'button');                   // click = dismiss early and let the next line in
      el.tabIndex = 0;
      lane.appendChild(el);
      let out = false;
      const dismiss = () => {                              // one path for the 10 s hold, a click, or a keypress
        if (out) return;
        out = true;
        el.classList.add('out');
        setTimeout(() => { el.remove(); pumpFloats(); }, calm() ? 0 : FLOAT_OUT_MS);
      };
      el.addEventListener('click', dismiss);
      el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); dismiss(); } });
      el._cancel = holdFloat(el, (calm() ? 0 : FLOAT_IN_MS) + FLOAT_MS, dismiss);
    }
  }
  // the hold counts only while the page is on screen: a tab in the background keeps the line for when the player is back
  function holdFloat(el, ms, done) {
    let left = ms, t0 = 0, timer = 0;
    const run = () => { t0 = Date.now(); timer = setTimeout(() => { document.removeEventListener('visibilitychange', vis); done(); }, left); };
    const vis = () => {
      if (document.hidden) { if (timer) { clearTimeout(timer); timer = 0; left = Math.max(0, left - (Date.now() - t0)); } }
      else if (!timer) run();
    };
    const cancel = () => { if (timer) { clearTimeout(timer); timer = 0; } document.removeEventListener('visibilitychange', vis); };
    document.addEventListener('visibilitychange', vis);
    if (document.hidden) return cancel;
    run();
    return cancel;                                       // BADGES · a click / a new turn stops the 10 s hold
  }
  // 7-e · the input bar's height, for a drawer that floats over the story on a narrow screen to stop above it (app.css)
  (function () {
    const pin = document.querySelector('.play-input');
    if (!pin || !('ResizeObserver' in window)) return;
    new ResizeObserver(() => document.documentElement.style.setProperty('--pi-h', (pin.hidden ? 0 : pin.offsetHeight) + 'px')).observe(pin);
  })();
  window.PPFloats = { push: floatLine, sneakChip: (d) => sneakChip(d), saveBar: (d) => saveBar(d) };   // the page tests drive both (floats_ui_live · want_ui_live)
  /* WANT W5 (10-25 · เจ้านาย 'PC ไม่อยู่ในฉากให้ขึ้นป้ายเตือน กรณีผู้เล่นอยากสลับมุมมองไปดู') · a sneak on an NPC away from
     the PC: the float says it, and a chip stays on the chat's top corner until tapped (→ the cutaway command) or closed.
     It goes stale on its own: the server lets it happen off the page when its time is up. */
  const chipsUnder = [];                               // AFFAIR 12-30 · one chip at a time: a newer one stands on top, the one under comes back
  function nextChip() { const d = chipsUnder.pop(); if (d) sneakChip(d); }
  function sneakChip(d) {
    const old = document.getElementById('pp-sneak-chip');
    if (old) { if (old._chip && old._chip.id && old._chip.id !== d.id) chipsUnder.push(old._chip); old.remove(); }
    const el = document.createElement('div'); el.id = 'pp-sneak-chip'; el.setAttribute('role', 'status');
    el._chip = d;
    el.dataset.sneakId = d.id || '';                   // BADGES · the server closes it when the sneak is over
    const go = document.createElement('button'); go.type = 'button'; go.className = 'btn primary'; go.textContent = d.icon ? I18N.t('play.affair_go') : '🌙 ' + I18N.t('play.sneak_npc_go');
    const txt = document.createElement('span'); txt.textContent = d.text;
    const x = document.createElement('button'); x.type = 'button'; x.className = 'btn'; x.textContent = d.icon ? I18N.t('play.affair_let') : '✕'; if (!d.icon) x.setAttribute('aria-label', 'close');
    go.addEventListener('click', () => { if (busy) return; el.remove(); nextChip(); send(d.cmd, true); });
    x.addEventListener('click', () => {
      el.remove(); nextChip();
      if (d.icon && d.id && !busy) fetch('/api/v2/affair_let', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: d.id }) }).catch(() => {});
    });
    el.append(txt, go, x);
    (document.querySelector('.play-app') || document.body).appendChild(el);
  }
  function closeSneakChip(id) {                         // the sneak is done (written or off-page): its chip goes
    const el = document.getElementById('pp-sneak-chip');
    const i = chipsUnder.findIndex(d => d.id === id); if (i >= 0) chipsUnder.splice(i, 1);
    if (el && (!id || el.dataset.sneakId === id)) { el.remove(); nextChip(); }
  }
  // SAVEGUARD S5 · a field the game cannot read was set aside (or, where that would not be safe, the turn did not run): one small
  // bar that stays until it is closed, with the door to the Wingman — its box is filled in, the author presses send.
  function saveBar(d) {
    const old = document.getElementById('pp-save-bar'); if (old) old.remove();
    const rows = d.rows || [], r0 = rows[0] || null;
    const name = r => (r.name || r.file) + ' › ' + r.key;
    const list = rows.slice(0, 2).map(name).join(', ') + (rows.length > 2 ? I18N.t('play.save_more', { n: rows.length - 2 }) : '');
    const el = document.createElement('div'); el.id = 'pp-save-bar'; el.setAttribute('role', 'status');
    const txt = document.createElement('span');
    txt.textContent = !d.stop ? I18N.t('play.save_skipped', { list }) : r0 ? I18N.t('play.save_stop', { list }) : I18N.t('play.save_broken');
    const go = document.createElement('button'); go.type = 'button'; go.className = 'btn primary'; go.textContent = '🛠 ' + I18N.t('play.save_mend');
    const x = document.createElement('button'); x.type = 'button'; x.className = 'btn'; x.textContent = '✕'; x.setAttribute('aria-label', I18N.t('play.save_close'));
    go.addEventListener('click', () => {
      const say = r0 ? I18N.t('play.save_say', { rows: rows.slice(0, 6).map(r => r.file + ' › ' + r.key + ' = ' + r.was).join('\n') })
                     : I18N.t('play.save_say_at', { at: (d.error || '') + ' · ' + (d.at || '') });
      window.open('wingman.html?id=' + encodeURIComponent(id) + '&room=npc' + (r0 && r0.who ? '&who=' + encodeURIComponent(r0.who) : '') +
        '&say=' + encodeURIComponent(say.slice(0, 1500)), '_blank', 'noopener');
      el.remove();
    });
    x.addEventListener('click', () => el.remove());
    el.append(txt, go, x);
    (document.querySelector('.play-app') || document.body).appendChild(el);
  }
  const FLOAT_KIND = { roll: d => d.grade || '', skill_up: () => 'up', money: d => 'm-' + (d.grade || 'in'), item: () => 'item', unlock: () => 'unlock', clock: () => 'clock', cut: () => 'clock', peak: () => 'peak' };   // CUTAWAY 🎬 where the camera went   // UNLK · 🔓 an unlock set to show (toast) · TSKIP ⏩ where a jump landed · PCPEAK2 ⚠️ the PC's near-finish warning

  // ---- sending ----
  async function send(overrideText, trusted) {
    if (busy) return;
    const field = $('#pi-field');
    const text = (overrideText != null ? overrideText : field.value).trim();
    if (!text) return;
    if (!trusted && cmdBlocked(text)) return;      // CUTAWAY · "/มุมมอง <nobody>" stays in the box (a machine's chip is trusted)
    if (!trusted) {                                 // FB9 F4 · "/สไตล์เสียง [ชื่อ] <แกน>" sets the moan style; it is not a turn
      const vs = vstyleArgs(text);
      if (vs !== null) { field.value = ''; K.autosize(field); closeCmd(); voiceStyleCommand(vs); return; }
    }

    busy = true; setBusy(true);
    clearFloats();                                  // BADGES · a new turn supersedes the last one's lines
    if (overrideText == null) { field.value = ''; K.autosize(field); }
    closeCmd();
    (thread = thread || []).push({ role: 'user', text, cmd: cmdShow(text) });
    appendLast(); scrollToEnd();

    let live = K.liveBubble(log, $('#scroll'));      // W3b · `let`: an away card rebuilds the log, so the bubble is made again
    let full = '';
    let narrStarted = false, audiChanges = null, audiSummary = null;   // Auditor runs (+applies state) BEFORE
    let restarted = false;                         // the anti-repeat guard rejected an attempt (noted once)
    let calDeclared = null;                                 // set when THIS turn gave the world its calendar
    let langPinned  = '';                                   // set when THIS turn settled its narration language
    let deathAsk    = null;                                 // v2 3.7: the turn stopped before ⑤ to ask
    let skipAsk     = null;                                 // v2 6C.3: the turn stopped before ① to ask how the time is spent
    let sneakAsk    = null;                                 // 10-18 SNEAK: the PC fell asleep — watch / skip, after the prose
    let saveStop    = null;                                 // SAVEGUARD S5: a damaged save stopped the turn
    const notes = [];                              // the Narrator streams; surface both its passes so it isn't invisible

    // Until the first narrator chunk lands there is nothing on screen but a spinner — and a stalled
    // provider looks exactly like a crashed app from there (2026-08-07: an 8-minute Auditor call read
    // as "the app is hung"). So name the leg that is running and count the seconds next to it, then
    // say plainly when the wait has passed what a normal turn takes.
    const SLOW_AT = 30;                            // p95 of a real turn is 21s — past 30 something is wrong
    const t0 = Date.now();
    let phase = '', ticker = 0;
    function paintPhase() {
      if (!phase || narrStarted) return;
      const s = Math.round((Date.now() - t0) / 1000);
      live.set(phase + (s >= 3 ? '  ' + s + I18N.t('play.secs_short') : '')
                     + (s >= SLOW_AT ? '\n\n' + I18N.t('play.still_waiting') : ''));
    }
    function setPhase(p) {
      phase = p; paintPhase();
      if (!ticker) ticker = setInterval(paintPhase, 1000);
    }
    function stopTicker() { if (ticker) { clearInterval(ticker); ticker = 0; } phase = ''; }

    try {
      await K.streamPost('/api/send', { input: text }, (d) => {
        if (d.type === 'auditor_start') { if (!narrStarted) setPhase('🧠 ' + I18N.t('play.audi_working')); }
        else if (d.type === 'auditor_ok') { audiChanges = d.changes || {}; audiSummary = d.summary || null; if (!narrStarted) setPhase('✍️ ' + I18N.t('play.narr_working')); }
        else if (d.type === 'auditor_fail') { notes.push(I18N.t('play.auditor_fallback')); if (!narrStarted) setPhase('✍️ ' + I18N.t('play.narr_working')); }
        else if (d.type === 'narrator_chunk') {
          if (!narrStarted) { narrStarted = true; stopTicker(); full = d.text; live.set(''); live.flow(d.text); }   // first chunk replaces the phase label
          else { full += d.text; live.flow(d.text); }       // flow = let out at a reading pace (chatkit · 50-100 words/s)
        }
        // The anti-repeat guard can only judge a FINISHED attempt, so when it rejects one the text is
        // already on screen. Clearing it here — before the retry's first delta — is what lets the
        // stream stay live: the alternative the server used to take was withholding every turn's
        // prose from every player to keep this rare case invisible.
        else if (d.type === 'narrator_restart') {
          full = ''; live.set('');
          if (!restarted) { restarted = true; notes.push(I18N.t('play.narr_restarted')); }
        }
        // The engine dated this world from what the story itself said. It changes how every later
        // turn reads the clock, so it is said out loud rather than left to be discovered — and the
        // date is named, because a wrong one is the author's to correct in the World tab.
        // …and the same turn can also be the one that settled the narration language, so this is a
        // block and not a second `&&` branch: an else-if chain would drop whichever field lost.
        // v2 3.7 · near death: the server held this turn before the Narrator and wants an answer.
        else if (d.type === 'death_prompt') { deathAsk = d; }
        else if (d.type === 'skip_prompt') { skipAsk = d; }
        else if (d.type === 'sneak_prompt') { sneakAsk = d; }
        else if (d.type === 'turn_recovered') floatLine(I18N.t('play.turn_recovered_send'), 'clock');
        else if (d.type === 'canon_news') {                                               // FANFIC2 H5 · counts only, no names
          const n = (d.people || 0) + (d.places || 0);
          floatLine(d.real ? I18N.t('play.real_news', { n }) : n ? I18N.t('play.canon_news', { n }) : I18N.t('play.canon_news_line'), 'clock');
        }
        else if (d.type === 'save_trouble') { saveBar(d); if (d.stop) saveStop = d; }     // SAVEGUARD S5
        // v2 phase 4 · 13.3 / 13.4: a roll's result and a skill's new word float up and fade — the server sends
        // them after the first words of prose, so the outcome is never on screen before the story tells it.
        else if (d.type === 'sneak_npc') { floatLine(d.text, 'clock'); sneakChip(d); }     // WANT W5
        else if (d.type === 'sneak_npc_close') { closeSneakChip(d.id); }                  // BADGES · it is over
        else if (d.type === 'affair') { floatLine(d.text, 'clock'); if (!d.past) sneakChip(d); }   // AFFAIR 12-30 · one the player marked
        else if (d.type === 'affair_close') { closeSneakChip(d.id); }
        else if (FLOAT_KIND[d.type]) { floatLine(d.text, FLOAT_KIND[d.type](d)); }
        else if (d.type === 'done') {
          if (d.calendar) calDeclared = d.calendar;
          if (d.lang_pinned) langPinned = d.lang_pinned;
        }
      });
    } catch (e) {
      stopTicker();
      // 409 = the server refused because this campaign's previous turn is still running. That is a
      // correct answer, not a failure: nothing was sent, nothing was billed, and the AI is fine — so
      // hand the player their text back instead of burying it under an error bubble.
      if (e && e.code === 'turn_in_flight') {
        live.remove();
        thread.pop();                                       // un-post the message that was never sent
        if (overrideText == null) { field.value = text; K.autosize(field); }
        toast(I18N.t('play.turn_in_flight'));
        render();
        busy = false; setBusy(false);
        return;
      }
      // v2 3.7: the same kind of refusal — nothing was sent — so the text goes back to the field and the
      // thing that is blocking (the question, or the end) is put in front of the player instead.
      if (e && (e.code === 'death_pending' || e.code === 'ended' || e.code === 'skip_pending' || e.code === 'sneak_pending')) {
        live.remove();
        thread.pop();
        if (overrideText == null) { field.value = text; K.autosize(field); }
        render();
        busy = false; setBusy(false);
        if (e.code === 'ended') showEnded();
        else if (e.code === 'skip_pending') showSkip(e.detail || {});
        else if (e.code === 'sneak_pending') showSneak(e.detail || {});
        else if ((e.detail || {}).stage === 'auto') runContinue();
        else showDeath(e.detail || {});
        return;
      }
      if (!live.started()) live.set('⚠️ ' + (e.message || I18N.t('play.request_failed')));
      else live.append('\n\n⚠️ ' + (e.message || I18N.t('play.stream_interrupted')));
      PPUI.aiTrouble();                                     // failed AI turn → re-verify connection
      busy = false; setBusy(false);
      if (full) thread.push({ role: 'ai', text: full });   // record what we got so a reload matches
      return;
    } finally { stopTicker(); }
    PPUI.aiOnline();                                        // a turn streamed back → AI is reachable
    await live.drain();                                     // the paced prose finishes on screen before the turn settles
    if (saveStop && !full) {                                // nothing was told: the player's line goes back to the box
      live.remove();
      thread.pop();
      if (overrideText == null) { field.value = text; K.autosize(field); }
      render();
      busy = false; setBusy(false);
      return;
    }
    if (deathAsk) {                                         // nothing was narrated: the turn waits on the server
      live.remove();
      busy = false; setBusy(false);
      showDeath(deathAsk);
      return;
    }
    if (skipAsk) {                                          // the same: the player's line stays up while the window asks
      live.remove();
      busy = false; setBusy(false);
      showSkip(skipAsk);
      return;
    }
    // Said after the prose lands, not during it: the turn the calendar arrives is also a turn the
    // player is reading, and a toast over the first paragraph is noise. paintCal() refreshes the
    // date row from the server, so the panel and the toast can never disagree.
    // 🩸 This called paintCal(), which takes the server's ANSWER — with no argument it throws on
    // `d.ingame_date` and takes the rest of the turn's finalize block down with it (the recap chip,
    // the reload that gives settled messages their turn refs). Never seen because the path needs a
    // story to date itself mid-turn, which no test and no session had reached: STATUS_2 carried it
    // as "toast ตอนตั้งเองยังไม่ได้เห็นของจริง". loadCal() is the one that fetches, then paints.
    if (calDeclared) {
      toast(I18N.t('play.cal_declared', { date: calDeclared.shown || calDeclared.start_date || '' }));
      loadCal();
    }
    // The engine picked this campaign's narration language from the player's own first turns, because
    // its author never opened the setting. Said out loud for the same reason the calendar is: it
    // changes every later turn, and "if you don't like it, go set it yourself" only works if you were
    // told. Queued behind the calendar toast when both land on one turn — #toast is a single element,
    // so a second call inside its 2200ms life silently replaces the first instead of following it.
    if (langPinned) {
      const say = () => toast(I18N.t('play.lang_pinned', { lang: I18N.t('campaign.lang_' + langPinned) }));
      if (calDeclared) setTimeout(say, 2400); else say();
    }

    // post-Nara summary phase: the Auditor already produced turn_summary in its pre-Nara pass — surface it
    // now with a brief "summarizing" status, then reveal the recap + change chip (no extra model call).
    if (narrStarted && (audiChanges || audiSummary)) {
      const ph = document.createElement('div');
      ph.className = 'msg note ai';
      ph.innerHTML = '<div class="msg-col"><div class="bubble">🧠 ' + I18N.t('play.audi_summarizing') + '</div></div>';
      log.appendChild(ph);
      const sc = $('#scroll'); if (sc && K.nearBottom(sc)) sc.scrollTop = sc.scrollHeight;
      await new Promise(r => setTimeout(r, 550));
      ph.remove();
    }
    if (audiChanges || audiSummary) {                                                     // recap + change chip
      // UIPASS A9 · a turn that changed nothing folds its recap into a small ✓ (one press opens it)
      const t = fmtSummary(audiSummary, audiChanges);
      notes.push(fmtAudi(audiChanges || {}).indexOf(I18N.t('play.audi_nochange')) >= 0 ? { text: t, quiet: true } : t);
    }

    // finalize: reload from backend so settled messages carry their turn refs (edit/regenerate
    // target the real transcript), then re-append any ephemeral notes.
    const scrollEl = $('#scroll');
    const wasFollowing = K.nearBottom(scrollEl);   // was the reader riding the bottom of the stream?
    if (!full.trim()) { live.set('…'); full = '…'; }
    live.remove();
    await ensureLoaded(true);
    notes.forEach(n => thread.push(typeof n === 'string' ? { role: 'note', text: n } : Object.assign({ role: 'note' }, n)));
    const keepTop = scrollEl ? scrollEl.scrollTop : 0;
    render();
    if (scrollEl) scrollEl.scrollTop = wasFollowing ? scrollEl.scrollHeight : keepTop;  // don't yank a reader who scrolled up
    busy = false; setBusy(false);
    PPNpcPanel.refresh(true);       // the Auditor moved the cast this turn — repaint if it's open
    PPPcPanel.refresh();            // v2: the body moved too (wounds · bars · the "!" on the button)
    loadCal();                      // …and the clock moved, so every countdown just got nearer
    if (sneakAsk) { showSneak(sneakAsk); return; }   // 10-18 SNEAK · the prose of falling asleep is read first
    field.focus();
  }

  // Post-turn readout: the Auditor's recap (turn_summary.action) headline + the change chip below it.
  function fmtSummary(s, ch) {
    const lines = [];
    if (s && s.action) lines.push('📋 ' + s.action);
    lines.push(fmtAudi(ch || {}));
    return lines.join('\n');
  }

  // Compact one-line summary of what the Auditor changed this turn (from the auditor_ok digest).
  function fmtAudi(ch) {
    const p = [], SL = { hp: 'HP', st: 'ST', mn: 'MN' };
    Object.entries(ch.stat || {}).forEach(([k, v]) => p.push((SL[k] || k.toUpperCase()) + ' ' + (v > 0 ? '+' : '−') + Math.abs(v)));
    (ch.inv_add || []).forEach(n => p.push('+' + n));
    (ch.inv_remove || []).forEach(n => p.push('−' + n));
    if (ch.currency) p.push(I18N.t('play.audi_currency') + ' ' + (ch.currency > 0 ? '+' : '−') + Math.abs(ch.currency));
    if (ch.loc) p.push('→ ' + ch.loc);
    if (ch.law) p.push(I18N.t('play.audi_law'));
    if (ch.lore) p.push('+' + ch.lore + ' ' + I18N.t('play.audi_lore'));
    return '✓ ' + (p.length ? I18N.t('play.audi_done') + ' · ' + p.join(' · ') : I18N.t('play.audi_nochange'));
  }

  function setBusy(on) {
    PPUI.btnBusy($('#pi-send'), on);   // spinner on the primary send button while a turn is in flight
    $('#pi-undo').disabled = on;
    $('#pi-field').disabled = on;
    if (!on) loadHeld();               // 10-19 SNEAKOUT · a turn ended: is the PC still in the held sleep?
  }

  // ---- v2 3.7 · the death question (แผน UI โหมดเล่น 8) ----
  // The server holds the turn in _Durable/pending_turn.json; this window only carries the answer. After it
  // the server writes the collapse as THIS turn and asks for the automatic next one (auto_next) — waking up,
  // or the death — which runs straight away through /api/v2/continue. A stale/double click is a 409 there
  // (death_turn_mismatch), answered by asking the server what is really waiting.
  const deathOv = $('#death-overlay');
  let deathTurn = null;
  function showDeath(ask) {
    deathTurn = ask.turn;
    $('#death-why').textContent = ask.reason_th ? I18N.t('play.death_why', { why: ask.reason_th }) : '';
    deathBusy(false);
    deathOv.classList.add('open'); deathOv.setAttribute('aria-hidden', 'false');
    setBusy(true);                                          // nothing else may be sent while it waits
    setTimeout(() => $('#death-yes').focus(), 50);
  }
  function hideDeath() { deathOv.classList.remove('open'); deathOv.setAttribute('aria-hidden', 'true'); }
  function deathBusy(on) {
    $('#death-busy').hidden = !on;
    $('#death-actions').hidden = on;
  }
  async function streamTurn(url, payload) {                 // one server-written turn into a live bubble
    const live = K.liveBubble(log, $('#scroll'));
    let full = '', last = null;
    try {
      let sneak = null;
      await K.streamPost(url, payload, (d) => {
        if (d.type === 'narrator_chunk') { live.flow(d.text); full += d.text; }
        else if (d.type === 'sneak_prompt') sneak = d;      // 10-18 SNEAK · a faint, or the watch turn's own sleep
        else if (d.type === 'done') last = d;
      });
      if (sneak) last = Object.assign({}, last || {}, { sneak });
      await live.drain();
    } finally { live.remove(); }
    return last || {};
  }
  async function answerDeath(choice) {
    deathBusy(true);
    busy = true; setBusy(true);
    try {
      const d = await streamTurn('/api/v2/death_choice', { turn: deathTurn, choice });
      hideDeath();
      await ensureLoaded(true); render(); scrollToEnd();
      if (d.retry) { busy = false; showDeath({ turn: deathTurn, reason_th: '' }); return; }
      if (d.sneak) { busy = false; showSneak(d.sneak); return; }   // 10-18 SNEAK · a faint asks first, then the wake turn
      if (d.auto_next) { busy = false; await runContinue(); return; }
    } catch (e) {
      if (e && e.code === 'death_turn_mismatch') {          // answered elsewhere, or not this turn — ask the server
        hideDeath();
        const st = await checkPlayStatus();
        busy = false;
        if (st.pending_death && st.pending_death.stage === 'ask') showDeath(st.pending_death);
        else if (st.pending_death) await runContinue();
        else { setBusy(false); await ensureLoaded(true); render(); }
        return;
      }
      toast(I18N.t('play.death_failed')); console.warn('[play] death answer failed', e);
      deathBusy(false);
    }
    busy = false;
  }
  // ---- 10-18 SNEAK · "⚠️ ฉากลักหลับ" — watch / skip (แผนลักหลับ SN4) ----
  // The server waits in Turn/sneak.json; skip = nothing happened (a plain JSON answer) · watch = the machine's turn,
  // streamed like the death's (its player line is hidden). After a faint, the wake turn follows either answer.
  const sneakOv = $('#sneak-overlay');
  let sneakTurn = null, sneakKind = 'sleep', sneakNpc = false;
  function showSneak(ask) {
    sneakTurn = ask.turn; sneakKind = ask.kind || 'sleep';
    sneakNpc = !!ask.tname;                             // WANT W5 · the one they come for sleeps beside the PC
    $('#sneak-why').textContent = sneakNpc ? I18N.t('play.sneak_why_npc', { name: ask.name || '', target: ask.tname })
      : I18N.t(sneakKind === 'faint' ? 'play.sneak_why_faint' : 'play.sneak_why', { name: ask.name || '' });
    sneakBusy(false);
    sneakOv.classList.add('open'); sneakOv.setAttribute('aria-hidden', 'false');
    setBusy(true);
    setTimeout(() => $('#sneak-watch').focus(), 50);
  }
  function hideSneak() { sneakOv.classList.remove('open'); sneakOv.setAttribute('aria-hidden', 'true'); }
  function sneakBusy(on) { $('#sneak-busy').hidden = !on; $('#sneak-actions').hidden = on; }
  async function answerSneak(choice) {
    sneakBusy(true);
    busy = true; setBusy(true);
    const faint = sneakKind === 'faint';
    try {
      if (choice === 'skip') {
        const r = await fetch('/api/v2/sneak_choice', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                        body: JSON.stringify({ turn: sneakTurn, choice }) });
        const d = await r.json();
        if (!r.ok && d.error_code !== 'sneak_turn_mismatch') throw new Error(d.error || 'sneak');
        hideSneak();
        if (!faint) toast(I18N.t(sneakNpc ? 'play.sneak_skipped_npc' : 'play.sneak_skipped'));
      } else {
        hideSneak();
        await streamTurn('/api/v2/sneak_choice', { turn: sneakTurn, choice });
      }
      await ensureLoaded(true); render(); scrollToEnd();
      PPPcPanel.refresh();
    } catch (e) {
      if (!(e && e.code === 'sneak_turn_mismatch')) {
        toast(I18N.t('play.sneak_failed')); console.warn('[play] sneak answer failed', e);
        busy = false; showSneak({ turn: sneakTurn, kind: sneakKind, name: '' }); return;
      }
      hideSneak();
    }
    busy = false; setBusy(false);
    if (faint) await runContinue();                     // the faint's own wake turn
    else field.focus();
  }
  $('#sneak-watch').addEventListener('click', () => answerSneak('watch'));
  $('#sneak-skip').addEventListener('click', () => answerSneak('skip'));

  async function runContinue() {                           // the automatic turn: waking up, or the death
    if (busy) return;
    busy = true; setBusy(true);
    try {
      await streamTurn('/api/v2/continue', {});
    } catch (e) { if (!(e && e.code === 'nothing_to_continue')) { toast(I18N.t('play.request_failed')); console.warn(e); } }
    await ensureLoaded(true); render(); scrollToEnd();
    busy = false; setBusy(false);
    PPPcPanel.refresh();
    const st = await checkPlayStatus();
    if (st.ended) showEnded();
  }
  // The story ended with the PC's death: the end card in the story, with the two ways on (plan 3.7.2).
  // "A new character" needs the character builder (phase 8): the button stays and says so when pressed —
  // not hidden, not a click that does nothing.
  async function showEnded() {
    await PPPcPanel.refresh(true);                          // the name comes with the body data
    hideEnded();
    const box = document.createElement('div');
    box.className = 'death-end'; box.id = 'death-end';
    const name = PPPcPanel.name() || '';
    box.innerHTML = '<h3></h3><p></p><div class="row"><button class="btn primary" id="de-undo"></button>' +
                    '<button class="btn" id="de-new"></button></div>';
    box.querySelector('h3').textContent = I18N.t('play.death_ended_title');
    box.querySelector('p').textContent = I18N.t('play.death_ended_body', { name: name || '' }).trim();
    box.querySelector('#de-undo').textContent = I18N.t('play.death_undo');
    box.querySelector('#de-new').textContent = I18N.t('play.death_newpc');
    box.querySelector('#de-undo').addEventListener('click', () => undo());
    box.querySelector('#de-new').addEventListener('click', () => toast(I18N.t('play.death_newpc_wait')));
    log.after(box);
    $('#pi-field').disabled = true; $('#pi-send').disabled = true;
    scrollToEnd();
  }
  function hideEnded() { const b = $('#death-end'); if (b) b.remove(); }
  $('#death-yes').addEventListener('click', () => answerDeath('live'));
  $('#death-no').addEventListener('click', () => answerDeath('die'));

  // ---- undo ----
  // ---- v2 6C.3 · the pre-skip window (แผน 6C.3) ----
  // The server holds the turn in _Durable/pending_turn.json (kind "skip"); this window carries the answer to
  // /api/v2/skip_choice, which runs the skip and then the turn — progress, the news card, the prose. Cancel hands the
  // player's line back to the field (nothing was written). A stale/double click is a 409: ask the server what waits.
  const skipOv = $('#skip-overlay');
  let skipTurn = null, skipWin = null;
  const skipSel = new Map();                                // act id → {share, pick}
  function showSkip(ask) {
    skipTurn = ask.turn; skipWin = ask.window || {};
    skipSel.clear();
    $('#skip-q').textContent = I18N.t('play.skip_q', { words: spanWords(skipWin.minutes, skipWin.words) });
    $('#skip-sub').textContent = I18N.t('play.skip_sub', { n: skipWin.max_acts || 3 });
    paintSkip();
    const stops = skipWin.stops || [];
    $('#skip-stops').hidden = !stops.length;
    const sl = $('#skip-stop-list'); sl.textContent = '';
    [{ id: '', what: I18N.t('play.skip_stop_none'), words: '' }].concat(stops).forEach((c, i) => {
      const lab = document.createElement('label');
      const r = document.createElement('input'); r.type = 'radio'; r.name = 'skip-stop'; r.value = c.id; r.checked = i === 0;
      const t = document.createElement('span'); t.textContent = c.what;
      lab.append(r, t);
      if (c.words) { const w = document.createElement('small'); w.textContent = '· ' + c.words; lab.appendChild(w); }
      sl.appendChild(lab);
    });
    skipBusy(false);
    skipOv.classList.add('open'); skipOv.setAttribute('aria-hidden', 'false');
    setBusy(true);
    setTimeout(() => $('#skip-go').focus(), 50);
  }
  function hideSkip() { skipOv.classList.remove('open'); skipOv.setAttribute('aria-hidden', 'true'); }
  function skipBusy(on, text) {
    $('#skip-busy').hidden = !on;
    $('#skip-form').hidden = on; $('#skip-actions').hidden = on; $('#skip-sub').hidden = on;
    if (on) $('#skip-busy-t').textContent = text || I18N.t('play.skip_starting');
  }
  function paintSkip() {
    const w = skipWin, max = w.max_acts || 3;
    const acts = $('#skip-acts'); acts.textContent = '';
    (w.acts || []).filter(a => a.id !== 'normal').forEach(a => {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'skip-act'; b.textContent = a.th;
      const on = skipSel.has(a.id);
      const opts = a.needs === 'skill' ? w.skills : a.needs === 'place' ? w.places : a.needs === 'who' ? w.people : null;
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      b.disabled = (!on && skipSel.size >= max) || (opts && !opts.length);   // nothing to pick from = not offered
      b.addEventListener('click', () => {
        if (skipSel.has(a.id)) skipSel.delete(a.id);
        else skipSel.set(a.id, { share: 2, pick: opts && opts.length ? opts[0].id : null });
        paintSkip();
      });
      acts.appendChild(b);
    });
    const rows = $('#skip-rows'); rows.textContent = '';
    skipSel.forEach((v, id) => {
      const a = (w.acts || []).find(x => x.id === id) || {};
      const row = document.createElement('div'); row.className = 'skip-row';
      const nm = document.createElement('b'); nm.textContent = a.th || id; row.appendChild(nm);
      const opts = a.needs === 'skill' ? w.skills : a.needs === 'place' ? w.places : a.needs === 'who' ? w.people : null;
      if (opts) {
        const s = document.createElement('select');
        opts.forEach(o => { const op = document.createElement('option'); op.value = o.id;
          op.textContent = o.name + (o.band ? ' · ' + o.band : o.words ? ' · ' + o.words : ''); s.appendChild(op); });
        s.value = v.pick || ''; s.addEventListener('change', () => { v.pick = s.value; });
        row.appendChild(s);
      }
      if (skipSel.size > 1) {
        const sh = document.createElement('select'); sh.setAttribute('aria-label', I18N.t('play.skip_share'));
        [1, 2, 3].forEach(n => { const op = document.createElement('option'); op.value = n; op.textContent = I18N.t('play.skip_share_' + n); sh.appendChild(op); });
        sh.value = v.share; sh.addEventListener('change', () => { v.share = +sh.value; });
        row.appendChild(sh);
      }
      rows.appendChild(row);
    });
  }
  function skipChoice() {
    const acts = [];
    skipSel.forEach((v, id) => {
      const a = (skipWin.acts || []).find(x => x.id === id) || {};
      acts.push(Object.assign({ id, share: v.share }, a.needs ? { [a.needs]: v.pick } : {}));
    });
    const st = document.querySelector('input[name="skip-stop"]:checked');
    return { acts, stop: st && st.value ? st.value : null };
  }
  async function cancelSkip() {
    try {
      const r = await fetch('/api/v2/skip_choice', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ turn: skipTurn, cancel: true }) });
      const d = await r.json().catch(() => ({}));
      hideSkip();
      await ensureLoaded(true); render();
      const field = $('#pi-field');
      if (d.text) { field.value = d.text; K.autosize(field); }
    } catch (e) { toast(I18N.t('play.request_failed')); console.warn(e); return; }
    busy = false; setBusy(false);
    $('#pi-field').focus();
  }
  async function answerSkip() {
    skipBusy(true);
    busy = true; setBusy(true);
    clearFloats();                                     // BADGES · the answered skip is a new turn
    let live = K.liveBubble(log, $('#scroll'));
    let full = '', deathAsk = null, gotNews = false;
    try {
      await K.streamPost('/api/v2/skip_choice', { turn: skipTurn, choice: skipChoice() }, (d) => {
        if (d.type === 'skip_progress') {
          $('#skip-bar-fill').style.width = Math.round(100 * d.done / Math.max(1, d.of)) + '%';
          $('#skip-busy-t').textContent = I18N.t('play.skip_running', { done: d.done, of: d.of });
        } else if (d.type === 'skip_news') {                 // the window goes; the summary joins under the bubble when the turn is reloaded below
          gotNews = true; hideSkip(); scrollToEnd();
        } else if (d.type === 'narrator_chunk') {
          live.flow(d.text);
          full += d.text;
        } else if (d.type === 'death_prompt') deathAsk = d;
        else if (d.type === 'sneak_npc_close') closeSneakChip(d.id);   // BADGES · the chip takes itself down
        else if (FLOAT_KIND[d.type]) floatLine(d.text, FLOAT_KIND[d.type](d));
      });
    } catch (e) {
      live.remove();
      if (e && e.code === 'skip_turn_mismatch') {           // answered elsewhere, or not this turn — ask the server
        hideSkip();
        const st = await checkPlayStatus();
        busy = false;
        if (st.pending_skip) showSkip(st.pending_skip);
        else { setBusy(false); await ensureLoaded(true); render(); }
        return;
      }
      toast(I18N.t('play.skip_failed')); console.warn('[play] skip answer failed', e);
      skipBusy(false);
      busy = false;
      return;
    }
    await live.drain();
    live.remove(); hideSkip();
    await ensureLoaded(true); render(); scrollToEnd();
    busy = false; setBusy(false);
    PPNpcPanel.refresh(true); PPPcPanel.refresh(); loadCal();
    if (deathAsk) { showDeath(deathAsk); return; }
    if (!gotNews && !full) toast(I18N.t('play.skip_failed'));
    $('#pi-field').focus();
  }
  $('#skip-go').addEventListener('click', () => answerSkip());
  $('#skip-cancel').addEventListener('click', () => cancelSkip());

  // 10-16 rewindto · "ย้อนกลับมาเทิร์นนี้" on a player line: keep that turn as the newest, drop every turn after it
  // in one restore (เจ้านาย: ย้อนหลายเทิร์นต่อครั้ง ไม่ต้องกดทีละอัน). Same path as undo, aimed further back.
  function rewindTo(m) {
    if (busy || m.tid == null) return;
    const later = new Set(thread.filter(x => x.tid != null && x.tid > m.tid).map(x => x.tid)).size;
    if (!confirm(I18N.t('play.rewind_confirm', { n: later }))) return;
    undo(m.tid);
  }

  // ─── BRANCH 11-13 · แตกกิ่งเส้นเรื่อง ────────────────────────────────────────────────────────────
  // The button under a player line forks the story there into a REAL new campaign (its own folder,
  // seeded from that turn's checkpoint) and leaves this one untouched. The one dialog here only
  // collects the branch's name; the server does the copying without a model call.
  function branchHere(m) {
    if (busy || m.tid == null) return;
    const ov = $('#branch-overlay');
    if (!ov) return;
    $('#branch-err').textContent = '';
    $('#branch-name').value = '';
    $('#branch-name').dataset.turn = String(m.tid);
    ov.classList.add('open');
    ov.setAttribute('aria-hidden', 'false');
    setTimeout(() => $('#branch-name').focus(), 30);
  }

  function branchClose() {
    const ov = $('#branch-overlay');
    if (!ov) return;
    ov.classList.remove('open');
    ov.setAttribute('aria-hidden', 'true');
  }

  async function branchCreate() {
    const nameEl = $('#branch-name'), err = $('#branch-err'), btn = $('#branch-create');
    const name = nameEl.value.trim();
    if (!name) { err.textContent = I18N.t('play.branch_name_required'); nameEl.focus(); return; }
    PPUI.btnBusy(btn, true);
    try {
      const r = await fetch('/api/branch/create', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, keep_turn: Number(nameEl.dataset.turn) }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) {
        err.textContent = d.error || I18N.t('play.branch_failed');
        PPUI.btnBusy(btn, false);
        return;
      }
      // Land in the new timeline; its tab is already active in the bar that appears there.
      location.href = 'play.html?id=' + encodeURIComponent(d.name);
    } catch (e) {
      err.textContent = I18N.t('play.branch_failed');
      PPUI.btnBusy(btn, false);
      console.warn('[branch] create failed', e);
    }
  }

  async function deleteBranch(name, active) {
    if (busy) return;
    if (!confirm(I18N.t('play.branch_delete_confirm', { name }))) return;
    try {
      const r = await fetch('/api/branch/delete', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) { toast(d.error || I18N.t('play.branch_delete_failed')); return; }
      if (active) {                          // the deleted timeline was the one on screen
        location.href = 'play.html?id=' + encodeURIComponent(d.root);
        return;
      }
      toast(I18N.t('play.branch_deleted', { name }));
      loadBranches();
    } catch (e) {
      toast(I18N.t('play.branch_delete_failed'));
      console.warn('[branch] delete failed', e);
    }
  }

  // The tab bar: trunk on the left, branches in the order they were made. It only appears once a
  // branch exists — a campaign with one timeline looks exactly as it did before this feature.
  async function loadBranches() {
    const bar = $('#branch-tabs');
    if (!bar) return;
    try {
      const d = await (await fetch('/api/branches')).json();
      const tabs = Array.isArray(d.tabs) ? d.tabs : [];
      if (tabs.length < 2) {
        bar.hidden = true; bar.textContent = '';
        $('.play-app').classList.remove('has-branch-tabs');
        return;
      }
      bar.textContent = '';
      tabs.forEach((t) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'branch-tab' + (t.active ? ' active' : '');
        b.setAttribute('role', 'tab');
        b.setAttribute('aria-selected', t.active ? 'true' : 'false');
        b.title = t.name;
        const label = document.createElement('span');
        label.textContent = t.root ? I18N.t('play.branch_main') : t.name;
        b.appendChild(label);
        if (!t.root) {
          // BRANCH · delete a fork from its own tab (the trunk is deleted from the main menu;
          // branches never appear there). stopPropagation so the × is not also a tab switch.
          const x = document.createElement('button');
          x.type = 'button';
          x.className = 'branch-x';
          x.title = I18N.t('play.branch_delete');
          x.setAttribute('aria-label', I18N.t('play.branch_delete_named', { name: t.name }));
          x.textContent = '×';
          x.addEventListener('click', (e) => { e.stopPropagation(); deleteBranch(t.name, t.active); });
          b.appendChild(x);
        }
        if (t.active) {
          b.setAttribute('aria-current', 'page');
        } else {
          b.addEventListener('click', () => {
            location.href = 'play.html?id=' + encodeURIComponent(t.name);
          });
        }
        bar.appendChild(b);
      });
      bar.hidden = false;
      $('.play-app').classList.add('has-branch-tabs');
    } catch (e) { console.warn('[branch] tabs failed', e); }
  }

  async function undo(keepTurn) {
    if (busy) return;
    busy = true;
    const ub = $('#pi-undo'); PPUI.btnBusy(ub, true);   // spinner on the undo button itself
    $('#pi-send').disabled = true; $('#pi-field').disabled = true;
    try {
      const jump = typeof keepTurn === 'number';        // the click handler passes an Event — that is a plain undo
      const r = await fetch('/api/undo', jump
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ keep_turn: keepTurn }) }
        : { method: 'POST' });
      const d = await r.json();
      if (!d.ok) { toast(d.error || I18N.t('play.nothing_to_undo')); }
      else if (fromTid != null) {
        await ensureLoaded(true);                    // keep the pages the player opened (the reply only carries the newest 100)
        if (!thread.length) thread = [{ role: 'ai', text: INTRO }];
        render(); scrollToEnd();
        if (jump) toast(I18N.t('play.rewind_done', { n: keepTurn }));
        PPNpcPanel.refresh(true); PPPcPanel.refresh(); hideEnded();
      }
      else {
        const msgs = threadFrom(d);
        thread = msgs.length ? msgs : [{ role: 'ai', text: INTRO }];
        render(); scrollToEnd();
        if (jump) toast(I18N.t('play.rewind_done', { n: keepTurn }));
        PPNpcPanel.refresh(true);   // undo rolled the cast back with the turn
        PPPcPanel.refresh();
        hideEnded();                // undo past the death = "ย้อนก่อนตาย" (v2 3.7.2): the story is open again
      }
    } catch (e) { toast(I18N.t('play.undo_failed')); console.warn(e); }
    PPUI.btnBusy(ub, false);
    $('#pi-send').disabled = false; $('#pi-field').disabled = false;
    busy = false;
  }

  // ---- Play opening gate: just the ▶ button now. The opening premise is authored in Edit → Opening,
  //      so pressing ▶ starts the story straight from the saved opening (no "type your opening" step).
  //      Blocked until world + character + opening all exist (backend /api/play/status reports which). ----
  const gate = $('#play-gate');
  function setGated(on) {
    $('.play-app').classList.toggle('gated', on);
    gate.hidden = !on;
    PPNpcPanel.setEnabled(!on);   // no cast handle while the story has not begun
    PPPcPanel.setEnabled(!on);    // …nor the v2 body handles
  }
  function gateView(id) {         // the gate holds several .pg-view panels; exactly one is shown
    gate.querySelectorAll('.pg-view').forEach(v => { v.hidden = (v.id !== id); });
  }
  function showGateStart() { gateView('pg-start'); setGated(true); }
  function hideGate()      { setGated(false); }

  async function checkPlayStatus() {
    try { const d = await (await fetch('/api/play/status')).json(); playStarted = !!d.started; return d; }
    catch (e) { playStarted = true; console.warn('[play] status check failed', e); return { started: true, ready: true, missing: [] }; }
  }

  async function beginStory() {
    // Begin WITHOUT calling the model: the backend commits the authored opening as the first turn's
    // narration and marks the story started. The opening then shows as a pinned AI bubble (no reply,
    // no user bubble), and the model reads it back as context on the first real turn. ▶ does not call the AI.
    let d;
    try {
      const btn = $('#pg-play-btn'); PPUI.btnBusy(btn, true);
      d = await (await fetch('/api/play/begin', { method: 'POST' })).json();
      PPUI.btnBusy(btn, false);
    } catch (e) { toast(I18N.t('play.begin_failed')); console.warn('[play] begin failed', e); return; }
    if (!d.ok) {
      const label = { world: I18N.t('play.label_world'), character: I18N.t('play.label_character'), opening: I18N.t('play.label_opening') };
      toast(I18N.t('play.not_ready', { missing: (d.missing || []).map(x => label[x] || x).join(', ') }));
      return;
    }
    hideGate();
    playStarted = true;
    await ensureLoaded(true);   // reload → the committed opening is turn-0 narration (AI bubble only)
    render(); scrollToEnd();
  }

  // ---- Schedule confirm step (runs between ▶ and the story starting) ----
  // The author's setup notes often place things in time ("the power fails in the third week"). The
  // backend reads those out and PROPOSES them; the author fixes the days and drops the misreads here,
  // and only then do they go on the in-game clock. Nothing has been written when this panel appears.
  // It is a step, never a wall: any failure (no API key, scan error, nothing found) falls through to
  // starting the story, because a schedule is an extra, not a prerequisite for playing.
  let schedRows = [];

  function schedRender(rows) {
    const list = $('#sched-list'); list.textContent = '';
    $('#sched-empty').hidden = rows.length > 0;
    rows.forEach((r, i) => {
      const row = document.createElement('div'); row.className = 'sched-row';

      const keep = document.createElement('input');
      keep.type = 'checkbox'; keep.className = 'keep'; keep.checked = true;
      keep.setAttribute('aria-label', I18N.t('sched.keep_aria'));
      keep.addEventListener('change', () => {
        r.keep = keep.checked;
        row.classList.toggle('off', !keep.checked);
      });

      const main = document.createElement('div'); main.className = 'sched-main';
      const t = document.createElement('b'); t.textContent = r.title;
      main.appendChild(t);
      // The author's own words that set the timing — the evidence for the day beside it. Without this
      // the day is just a number the model asserted, and there is nothing to check it against.
      if (r.when_text) {
        const w = document.createElement('small');
        w.textContent = I18N.t('sched.from_note', { text: r.when_text });
        main.appendChild(w);
      }

      const when = document.createElement('div'); when.className = 'sched-when';
      const day = document.createElement('input');
      day.type = 'number'; day.min = '1'; day.step = '1'; day.value = String(r.day);
      day.setAttribute('aria-label', I18N.t('sched.day_aria'));
      day.addEventListener('input', () => {
        const n = parseInt(day.value, 10);
        r.day = (Number.isFinite(n) && n >= 1) ? n : r.day;
      });
      const lbl = document.createElement('span'); lbl.textContent = I18N.t('sched.day_unit');
      when.appendChild(lbl); when.appendChild(day);

      row.appendChild(keep); row.appendChild(main); row.appendChild(when);
      list.appendChild(row);
      r.keep = true; r._i = i;
    });
  }

  async function schedScanAndShow() {
    let d;
    try {
      d = await (await fetch('/api/schedule')).json();
    } catch (e) { console.warn('[sched] state failed', e); return false; }
    if (!d.ok || d.fanfic) return false;      // a researched fanfic spine is not ours to edit
    try {
      const r = await fetch('/api/schedule/scan', { method: 'POST' });
      const s = await r.json();
      if (!s.ok) return false;                // no key / no notes → just start
      schedRows = (s.events || []).map(e => ({ ...e, keep: true }));
    } catch (e) { console.warn('[sched] scan failed', e); return false; }
    if (!schedRows.length) return false;      // nothing scheduled → don't show an empty panel
    schedRender(schedRows);
    gateView('pg-sched');
    return true;
  }

  async function schedSaveThenBegin() {
    const btn = $('#sched-go'); PPUI.btnBusy(btn, true);
    const keep = schedRows.filter(r => r.keep);
    try {
      const r = await fetch('/api/schedule/save', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ events: keep }),
      });
      const d = await r.json();
      if (!d.ok) toast(I18N.t('sched.save_failed'));
      else if (d.count) toast(I18N.t('sched.saved', { n: d.count }));
    } catch (e) { toast(I18N.t('sched.save_failed')); console.warn('[sched] save failed', e); }
    PPUI.btnBusy(btn, false);
    schedGoNext();
  }

  // ---- Premise confirm step (runs after the schedule step, before the story starts) ----
  // Same contract as the schedule step above: propose, let the author drop what does not belong,
  // and fall through to starting the story on any failure. Only reached when the Showrunner is on —
  // a campaign not running the long-game planner has nothing to do with a long game.
  //
  // ⚠️ ORDER MATTERS and is not cosmetic: /api/schedule/save REPLACES the whole event list, while
  // /api/premise/save upserts. Running the premise first would have the schedule save wipe it a
  // second later in this same ▶ press.
  let premiseRows = [], premiseTempo = '';

  function premiseRender(rows) {
    const list = $('#premise-list'); list.textContent = '';
    rows.forEach((r) => {
      const row = document.createElement('div'); row.className = 'sched-row';
      const keep = document.createElement('input');
      keep.type = 'checkbox'; keep.className = 'keep'; keep.checked = true;
      keep.setAttribute('aria-label', I18N.t('sched.keep_aria'));
      keep.addEventListener('change', () => {
        r.keep = keep.checked;
        row.classList.toggle('off', !keep.checked);
      });
      const main = document.createElement('div'); main.className = 'sched-main';
      const t = document.createElement('b');
      t.textContent = (r.tier === 'major' ? I18N.t('premise.major') + ' ' : '') + r.title;
      main.appendChild(t);
      if (r.summary) {
        const s = document.createElement('small'); s.textContent = r.summary;
        main.appendChild(s);
      }
      // The phase word, not the computed day: the day is the engine's arithmetic and showing it
      // invites an edit that the whole "the model never picks a number" rule exists to prevent.
      const when = document.createElement('div'); when.className = 'sched-when';
      const lbl = document.createElement('span');
      lbl.textContent = I18N.t(r.tier === 'major' ? 'premise.phase_major' : 'premise.phase_' + (r.phase || 'early'));
      when.appendChild(lbl);
      row.appendChild(keep); row.appendChild(main); row.appendChild(when);
      list.appendChild(row);
      r.keep = true;
    });
  }

  async function premiseScanAndShow() {
    try {
      const d = await Store.premiseScan();
      if (!d.ok || !(d.events || []).length) return false;   // off, already has one, no key → just start
      premiseRows = d.events.map(e => ({ ...e, keep: true }));
      premiseTempo = d.tempo || '';
    } catch (e) { console.warn('[premise] scan failed', e); return false; }
    premiseRender(premiseRows);
    gateView('pg-premise');
    return true;
  }

  async function premiseSaveThenBegin() {
    const btn = $('#premise-go'); PPUI.btnBusy(btn, true);
    // Dropping the major drops the road to it: every midpoint `feeds` it, and a spine of steps
    // toward nothing is exactly the flat list the graph work removed.
    const keptMajor = premiseRows.some(r => r.tier === 'major' && r.keep);
    const keep = keptMajor ? premiseRows.filter(r => r.keep) : [];
    try {
      if (keep.length) {
        const d = await Store.premiseSave(keep, premiseTempo);
        if (!d.ok) toast(I18N.t('premise.save_failed'));
        else toast(I18N.t('premise.saved', { n: (d.created || []).length }));
      }
    } catch (e) { toast(I18N.t('premise.save_failed')); console.warn('[premise] save failed', e); }
    PPUI.btnBusy(btn, false);
    beginStory();
  }

  $('#premise-go').addEventListener('click', premiseSaveThenBegin);
  $('#premise-skip').addEventListener('click', () => beginStory());

  async function schedGoNext() {
    // The schedule step is done; offer the premise before handing over to the story.
    if (!(await premiseScanAndShow())) beginStory();
  }

  $('#sched-go').addEventListener('click', schedSaveThenBegin);
  $('#sched-skip').addEventListener('click', () => schedGoNext());   // skip = save nothing, empty clock

  $('#pg-play-btn').addEventListener('click', async (e) => {
    const btn = e.currentTarget; PPUI.btnBusy(btn, true);
    const st = await checkPlayStatus();
    if (st.started) { PPUI.btnBusy(btn, false); hideGate(); return; }
    if (!st.ready) {
      PPUI.btnBusy(btn, false);
      const label = { world: I18N.t('play.label_world'), character: I18N.t('play.label_character'), opening: I18N.t('play.label_opening') };
      // UIPASS · a v2 save names its gaps by the gate's own words (it sent ids like lang/pc/start) and points to Wingman
      const word = (v) => (v && typeof v === 'object') ? (v[I18N.lang] || v.th || v.en || '') : String(v || '');
      ((st.gate && st.gate.items) || []).forEach((i) => { if (i && i.id && i.label) label[i.id] = word(i.label); });
      toast(I18N.t(st.engine === 'v2' ? 'play.not_ready_wm' : 'play.not_ready_edit', { missing: st.missing.map(x => label[x] || x).join(' · ') }));
      return;
    }
    // Both scans are model calls — keep ▶ busy across them. The schedule step chains into the
    // premise step itself; only when neither has anything to show do we start straight away.
    let shown = await schedScanAndShow();
    if (!shown) shown = await premiseScanAndShow();
    PPUI.btnBusy(btn, false);
    if (!shown) beginStory();
  });

  // ---- in-play model switcher (Primary / Narrator) ----
  // A small chip in the input bar shows the current storyteller model; clicking it opens a
  // popup of saved models (the same vault the Settings page manages). Picking one swaps the
  // Narrator model server-side — the next turn uses it. Auditor is left untouched.
  const modelBtn  = $('#pi-model');
  const modelName = $('#pi-model-name');
  const modelPop  = $('#pi-model-pop');
  const modelList = $('#pmp-list');
  let savedModels = [];
  let curModel    = '';

  function shortModel(m) {
    if (!m) return I18N.t('play.model_default');
    return m.includes('/') ? m.slice(m.lastIndexOf('/') + 1) : m;   // drop the vendor/ prefix for the chip
  }
  function paintModelChip() {
    modelName.textContent = shortModel(curModel);
    modelBtn.title = curModel || I18N.t('play.model_default');
  }
  function buildModelList() {
    modelList.textContent = '';
    if (!savedModels.length) {
      const empty = document.createElement('div');
      empty.className = 'pmp-empty';
      empty.textContent = I18N.t('play.model_none');
      modelList.appendChild(empty);
      return;
    }
    savedModels.forEach((k) => {
      const item = document.createElement('button');
      item.className = 'pmp-item';
      if (k.model && k.model === curModel) item.classList.add('on');
      const nm = document.createElement('span'); nm.className = 'pmp-name';  nm.textContent = k.name;
      const md = document.createElement('span'); md.className = 'pmp-model'; md.textContent = k.model || I18N.t('play.model_default');
      item.appendChild(nm); item.appendChild(md);
      item.addEventListener('click', () => pickModel(k));
      modelList.appendChild(item);
    });
  }
  function openModelPop(on) {
    const show = (on == null) ? modelPop.hasAttribute('hidden') : on;
    modelPop.toggleAttribute('hidden', !show);
    modelBtn.setAttribute('aria-expanded', String(show));
  }
  async function pickModel(k) {
    openModelPop(false);
    if (k.model && k.model === curModel) return;            // already the active model — no-op
    try {
      const d = await Store.switchModel(k.name);
      if (!d.ok) throw new Error(d.error || 'switch failed');
      curModel = d.model || '';
      paintModelChip(); buildModelList();
      toast(I18N.t('play.model_switched', { name: k.name }));
      if (PPUI.checkAiHealth) PPUI.checkAiHealth(false);    // endpoint/model changed → re-verify the AI pill
    } catch (e) { toast(e.message || I18N.t('play.model_switch_failed')); console.warn('[play] switch model failed', e); }
  }
  async function loadModelSwitcher() {
    try {
      const [cur, keys] = await Promise.all([Store.modelCurrent(), Store.modelKeys()]);
      curModel    = (cur && cur.model) || '';
      savedModels = keys || [];
    } catch (e) { console.warn('[play] model switcher load failed', e); savedModels = []; }
    paintModelChip(); buildModelList();
  }
  modelBtn.addEventListener('click', (e) => { e.stopPropagation(); openModelPop(); });
  document.addEventListener('click', (e) => {              // click-away closes the popup
    if (!modelPop.hasAttribute('hidden') && !modelBtn.contains(e.target) && !modelPop.contains(e.target))
      openModelPop(false);
  });

  // ---- top-bar switches: hover reveals the panel, clicking the button IS the switch ----
  // เจ้านายเคาะ 2026-08-04: the glow alone says on/off, so the checkbox that used to repeat it is
  // gone and the panel keeps only what has to be CHOSEN. Two behaviours share one button, which is
  // fine because they never compete — a click never opens or closes anything, and hovering never
  // changes a setting.
  //
  // The thing that actually needed care is the one เจ้านาย called out: the panel used to vanish
  // before the pointer could reach it. THREE separate causes, all of which had to be closed:
  //   1. the 10px gap under the button belonged to nobody → .pi-mature-pop::before bridges it (CSS)
  //   2. enter/leave were bound to the BUTTON, so entering the panel counted as leaving → they are
  //      bound to the WRAPPER, which contains both, so moving between them is not a leave at all
  //   3. a diagonal flick can still clip a corner for one frame → CLOSE_MS grace, cancelled on
  //      re-entry, so a brief exit does not close anything
  // Opening is immediate (a delay there would feel broken); only closing waits.
  const CLOSE_MS = 340;

  function hoverPanel(wrap, btn, pop) {
    let t = null;
    const isOpen = () => !pop.hasAttribute('hidden');
    function show(on) {
      pop.toggleAttribute('hidden', !on);
      btn.setAttribute('aria-expanded', String(on));
    }
    const open  = () => { clearTimeout(t); t = null; if (!isOpen()) show(true); };
    const close = () => { clearTimeout(t); t = null; if (isOpen()) show(false); };
    const closeSoon = () => { clearTimeout(t); t = setTimeout(close, CLOSE_MS); };

    wrap.addEventListener('mouseenter', open);
    wrap.addEventListener('mouseleave', closeSoon);
    // Touch/pen: there is no hover, but a tap focuses the button — so the same tap that flips the
    // switch also brings the panel up, and no second gesture has to be invented for it.
    wrap.addEventListener('focusin', open);
    wrap.addEventListener('focusout', (e) => {
      if (!wrap.contains(e.relatedTarget)) closeSoon();
    });
    // A <select> inside the panel takes focus away on some platforms while its list is open; keep
    // the panel up whenever the pointer is still inside it regardless of what has focus.
    pop.addEventListener('mouseenter', open);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });
    return { open, close, isOpen };
  }

  // One-shot guard so a double click cannot race two POSTs for the same switch.
  async function switchBusy(btn, fn) {
    if (btn.getAttribute('aria-busy') === 'true') return;
    btn.setAttribute('aria-busy', 'true');
    try { await fn(); }
    finally { btn.removeAttribute('aria-busy'); }
  }

  // ---- story settings: one panel, five lanes, one open at a time ----
  // These five used to be five top-bar buttons with five hover panels (เจ้านายเคาะ 2026-08-22 —
  // the comment over #story-wrap in play.html says why they were collapsed). What moved is only
  // WHERE the controls sit: every painter below still writes into the ids it always did, and every
  // switch still binds the id its handler always bound. Genuinely new here are just these two —
  // one hover panel instead of five, and an accordion, so that opening the panel does not hand the
  // reader five paragraphs at once. That would have moved the clutter rather than removed it.
  const storyWrap  = $('#story-wrap');
  const storyBtn   = $('#pi-story');
  const storyPop   = $('#pi-story-pop');
  const storyHover = hoverPanel(storyWrap, storyBtn, storyPop);
  // Opens; never toggles. On touch the tap fires focusin (which opens) and THEN click, so a toggle
  // here would shut the panel again on the same tap — the very trap hoverPanel's focusin path
  // exists to avoid. Closing is the pointer leaving, or Escape.
  storyBtn.addEventListener('click', () => storyHover.open());

  // v2 save: the reference · calendar · climate · force-rung · audit controls have no effect there
  // (docs/plans/v2 เฟส 7d). Set once at boot from /api/play-status; CSS hides every [data-v1-only]
  // under .is-v2, and the v1-only loaders below return early so a v2 save never calls their routes.
  let isV2 = false;
  const sLanes = {};
  // Called with one argument to open a lane. A lane's own header passes the negation of its current
  // state instead, so clicking the lane that is already open closes it rather than reopening it.
  function storyOpen(key, on = true) {
    Object.keys(sLanes).forEach((k) => {
      const lane = sLanes[k], want = (k === key) && on;
      lane.body.toggleAttribute('hidden', !want);
      lane.name.setAttribute('aria-expanded', String(want));
      lane.name.classList.toggle('open', want);
    });
  }
  ['iv', 'mature', 'ref', 'cal', 'sr', 'audit'].forEach((key) => {
    const name = $('#sset-' + key + '-name'), body = $('#sset-' + key + '-body');
    if (!name || !body) return;
    sLanes[key] = { name, body };
    name.addEventListener('click', () => storyOpen(key, body.hasAttribute('hidden')));
  });

  // ---- mature layer (per-campaign switch + force rung) ----
  // Moved here from the campaign page (เจ้านายเคาะ 2026-07-31). It is a per-CAMPAIGN flag either
  // way, but what it changes is how the next turn gets written, so the player reaches for it mid-
  // story rather than by backing out to a settings screen. The rung under it is read live by the
  // engine every turn, so changing either takes effect on the next message with no restart.
  const matBtn   = $('#pi-mature');
  const matState = $('#mature-state');
  const matRow   = $('#mature-level-row');
  const matLv    = $('#mature-level');
  let   matNow   = false;                        // last state the server confirmed

  function paintMature(d) {
    matNow = !!d.mature;
    matRow.hidden = !matNow || isV2;             // the rung only means anything while the layer is on (and v2 has none)
    matBtn.classList.toggle('on', matNow);       // the glow IS the switch position
    matBtn.setAttribute('aria-pressed', String(matNow));
    matState.classList.toggle('on', matNow);
    matState.textContent = I18N.t(matNow ? 'play.state_on' : 'play.state_off');
    if (d.force_level && d.force_level !== 'off') matLv.value = d.force_level;
  }
  async function loadMature() {
    if (isV2) return;                            // 8G · v2 save: set in the Wingman's world room
    try { paintMature(await Store.mature()); }
    catch (e) { console.warn('[play] mature load failed', e); }
  }
  matBtn.addEventListener('click', () => switchBusy(matBtn, async () => {
    const want = !matNow;
    try {
      const d = await Store.setMature({ mature: want });
      if (!d.ok) throw new Error(d.error || '');
      paintMature(d);                            // repaint from the SERVER's answer, never from `want`
      storyOpen('mature');                       // show the result of the click straight away
      toast(I18N.t(want ? 'play.mature_on' : 'play.mature_off'));
    } catch (err) {
      toast(err.message || I18N.t('play.mature_failed'));
    }
  }));
  matLv.addEventListener('change', async () => {
    try {
      const d = await Store.setMature({ force_level: matLv.value });
      if (!d.ok) throw new Error(d.error || '');
      paintMature(d);
      toast(I18N.t('play.mature_saved'));
    } catch (err) { toast(err.message || I18N.t('play.mature_failed')); }
  });

  // ---- W12 (10-10) · v2 inner voice — the other characters' unspoken thoughts, per story, default OFF ----
  // The same shape as the mature switch: one flag in the story's Meta, read live every turn by the v2 Narrator
  // (prompt/build.narrator_core), repainted from the SERVER's answer. v2 only — v1 ties its inner voice to mature.
  const ivSec   = $('#sset-iv');
  const ivBtn   = $('#pi-iv');
  const ivState = $('#iv-state');
  let   ivNow   = false;
  function paintIv(d) {
    ivNow = !!d.inner_voice;
    ivBtn.classList.toggle('on', ivNow);
    ivBtn.setAttribute('aria-pressed', String(ivNow));
    ivState.classList.toggle('on', ivNow);
    ivState.textContent = I18N.t(ivNow ? 'play.state_on' : 'play.state_off');
  }
  async function loadIv() {
    ivSec.hidden = !isV2;
    if (!isV2) return;
    try { paintIv(await Store.innerVoice()); }
    catch (e) { console.warn('[play] inner voice load failed', e); }
  }
  ivBtn.addEventListener('click', () => switchBusy(ivBtn, async () => {
    const want = !ivNow;
    try {
      const d = await Store.setInnerVoice(want);
      if (!d.ok) throw new Error(d.error || '');
      paintIv(d);
      storyOpen('iv');
      toast(I18N.t(want ? 'play.iv_on' : 'play.iv_off'));
    } catch (err) { toast(err.message || I18N.t('play.iv_failed')); }
  }));

  // ---- web lookup ("search mode") — per-campaign, default OFF ----
  // Same shape as the mature switch above it deliberately: one flag in the campaign's meta, read
  // live by the engine, so flipping it changes the very next turn with no restart. It is here rather
  // than in Settings because it is a property of the STORY — a fanfic wants its entities grounded,
  // a story of original characters must never be, since the search can then only return something
  // unrelated and the engine files it under "honour this, do not contradict".
  const refBtn   = $('#pi-ref');
  const refState = $('#ref-state');
  const refRow   = $('#ref-cached-row');
  const refCache = $('#ref-cached');
  let   refNow   = false;                        // last state the server confirmed

  function paintRef(d) {
    refNow = !!d.reference_lookup;
    refBtn.classList.toggle('on', refNow);       // the glow IS the switch position
    refBtn.setAttribute('aria-pressed', String(refNow));
    refState.classList.toggle('on', refNow);
    refState.textContent = I18N.t(refNow ? 'play.state_on' : 'play.state_off');
    // Show what the file already holds — a campaign played before this switch existed is carrying
    // entries it never asked for, and the count is the only honest way to say so.
    const n = Number(d.entries || 0);
    refRow.hidden = !n;
    if (n) refCache.textContent = I18N.t(refNow ? 'play.ref_cached_on' : 'play.ref_cached_n')
      .replace('{n}', String(n)).replace('{ch}', Number(d.chars || 0).toLocaleString());
  }
  async function loadRef() {
    if (isV2) return;                            // v2 save: no such control on screen, nothing to fetch
    try { paintRef(await Store.refLookup()); }
    catch (e) { console.warn('[play] reference load failed', e); }
  }
  refBtn.addEventListener('click', () => switchBusy(refBtn, async () => {
    const want = !refNow;
    try {
      const d = await Store.setRefLookup(want);
      if (!d.ok) throw new Error(d.error || '');
      paintRef(d);                               // repaint from the SERVER's answer, never from `want`
      storyOpen('ref');
      toast(I18N.t(want ? 'play.ref_on' : 'play.ref_off'));
    } catch (err) {
      toast(err.message || I18N.t('play.ref_failed'));
    }
  }));

  // Story calendar — the same one-flag-in-meta shape as the two switches above, and here for the
  // same reason: whether the story runs on real dates is a property of the STORY, not the install.
  const calBtn   = $('#pi-cal');
  const calState = $('#cal-state');
  const calNow   = $('#cal-now');
  const calSrcRow = $('#cal-src-row');
  const calSrc    = $('#cal-src');
  const calClim    = $('#cal-clim');
  const calClimNow = $('#cal-clim-now');
  const calUpRow   = $('#cal-up-row');
  const calUp      = $('#cal-up');
  let   calOn    = false;                        // last state the server confirmed

  // One pending beat → "in 30 days" / "in 4 hours". เดิมกฎอยู่ตรงนี้ทั้งก้อนและถูกก๊อปไปไว้ที่
  // `npcpanel.js` อีกใบ ⇒ ย้ายไป `PPUI.dueText` ใบเดียว 2026-09-05-deadline. หน่วยไม่ใช่ "วัน"
  // อย่างเดียวอีกแล้ว (เคาน์ดาวน์ 4 ชั่วโมงเคยอ่านออกมาเป็น "ถึงกำหนดแล้ว" เพราะปัดเป็น 0 วัน).
  // "0" ยังเป็นคำของตัวเอง: บีตที่ถึงกำหนดแล้วไม่ใช่ "อีก 0 วัน".
  const upWhen = (e) => PPUI.dueText(e);

  // ⚠️ `undefined` is NOT "nothing pending". paintCal is repainted from THREE shapes: the GET
  // (which carries `upcoming`) and the two POST answers — the switch and the seed — which do not.
  // Treating a missing field as an empty list blanked the row the moment the player touched the
  // calendar switch, which is exactly when they are most likely to be looking at it. Caught on the
  // real render, not in the unit tests: they only ever fed the GET shape.
  function paintUpcoming(list) {
    if (!Array.isArray(list)) return;            // no data in this answer → leave the row as it was
    calUpRow.hidden = !list.length;              // nothing pending → no empty row to read past
    calUp.textContent = list.length
      ? list.map(e => `${e.text || e.id} — ${upWhen(e)}`).join(' · ')
      : '';
  }

  let lastCal = null;
  function paintCal(d) {
    lastCal = { ...(lastCal || {}), ...d };      // answers arrive in three shapes; keep the union
    d = lastCal;
    // ⏱️ แท็บนาฬิกาในลิ้นชักขวาอ่าน **คำตอบใบเดียวกันนี้** ไม่ยิงเอง (2026-09-04-drawer).
    // ส่งต่อที่นี่ ไม่ใช่ให้ npcpanel ยิง `/api/campaigns/calendar` เอง — ถ้าต่างคนต่างยิง จะมี
    // จังหวะที่แผงเรื่องราวรีเฟรชแล้วแต่แทบขวายังไม่ ⇒ สองที่บอกคนละเลขโดยไม่มีใครเขียนผิดสักบรรทัด
    try { PPNpcPanel.feedCal(lastCal); } catch (e) {}
    calOn = !!d.ingame_date;
    calBtn.classList.toggle('on', calOn);        // the glow IS the switch position
    calBtn.setAttribute('aria-pressed', String(calOn));
    calState.classList.toggle('on', calOn);
    calState.textContent = I18N.t(calOn ? 'play.state_on' : 'play.state_off');
    // Where the story actually stands. Shown whichever way the switch is set, because that is the
    // one thing that makes "turning it off does not erase the date" visible rather than promised.
    calNow.textContent = d.shown || '';
    // Climate rides every calendar answer (the server builds that half in one place, so the GET and
    // both POST replies carry it — the field that goes missing from one shape is the row that
    // vanishes mid-click, which is how the upcoming panel broke).
    if (calClim && d.climate !== undefined) {
      const known = ['', 'none', 'temperate4', 'tropical3', 'dry2'];
      calClim.value = known.includes(d.climate) ? d.climate : '';
    }
    if (calClimNow) {
      // Codes are the engine's own words; the reader gets theirs. A world that named its seasons
      // itself has no translation and keeps the name it was given — falling back to the raw value
      // is correct there, not a gap.
      const say = (ns, code) => { const k = ns + '.' + code, t = I18N.t(k); return (t && t !== k) ? t : code; };
      const bits = [];
      if (d.season)  bits.push(I18N.t('play.clim_season') + ' ' + say('season', d.season));
      if (d.weather) bits.push(I18N.t('play.clim_weather') + ' ' + say('weather', d.weather));
      calClimNow.textContent = bits.join(' · ');
      calClimNow.hidden = !bits.length;
    }
    // Where the date came from — "" (nobody yet), "author", or "story". The last one is the case
    // worth naming: the engine adopted a date the fiction stated, and the author never touched a
    // control. Hidden while nothing has claimed it, because "no one has dated this" is what the
    // Day counter already says.
    if (calSrcRow && calSrc) {
      const src = d.date_source || '';
      calSrcRow.hidden = !src;
      if (src) calSrc.textContent = I18N.t('play.cal_src_' + src, { date: d.start_date || '' });
    }
    // Shown whether the calendar is on or off: a beat on the turn clock counts down in a world
    // that never took a date, and that is exactly the campaign this was most invisible in.
    paintUpcoming(d.upcoming);
  }

  // Switching the calendar on now back-fills a story day onto every spine beat that named a date
  // before there was a calendar to measure it against. Announced rather than done quietly: the beats
  // were sitting in the file looking scheduled, and "your dates work now" is exactly the kind of
  // thing the author has no other way to notice.
  function calBackfillToast(d) {
    if (d.dated) {
      toast(I18N.t('play.cal_dated').replace('{n}', String(d.dated))
        + (d.stale ? ' ' + I18N.t('play.cal_dated_stale').replace('{n}', String(d.stale)) : ''));
    }
    // A date earlier than the story's own first day cannot be scheduled — say so, because the fix
    // is to pick an earlier start date and nothing else will hint at that.
    if (d.date_in_past) {
      toast(I18N.t('play.cal_dated_past').replace('{n}', String(d.date_in_past)));
    }
  }

  // Changing the climate repaints from the SERVER's answer, never from the option that was picked:
  // the value that matters is what the world now holds, and the reply carries today's season and
  // weather recomputed from it.
  if (calClim) {
    calClim.addEventListener('change', () => switchBusy(calClim, async () => {
      try {
        const d = await Store.setClimate(calClim.value);
        if (!d.ok) throw new Error(d.error || '');
        paintCal({ ...(lastCal || {}), ...d });
        toast(I18N.t('play.clim_saved'));
      } catch (err) {
        toast(err.message || I18N.t('play.cal_failed'));
        loadCal();                                // put the picker back to what the world says
      }
    }));
  }
  async function loadCal() {
    if (isV2) return;                            // v2 save: no such control on screen, nothing to fetch
    try { paintCal(await Store.calendar()); }
    catch (e) { console.warn('[play] calendar load failed', e); }
  }
  calBtn.addEventListener('click', () => switchBusy(calBtn, async () => {
    const want = !calOn;
    try {
      const d = await Store.setCalendar(want);
      if (!d.ok) throw new Error(d.error || '');
      paintCal(d);                               // repaint from the SERVER's answer, never from `want`
      storyOpen('cal');
      toast(I18N.t(want ? 'play.cal_on' : 'play.cal_off'));
      calBackfillToast(d);
      loadCal();     // the switch's answer carries no countdowns — and switching ON back-fills days
                     // onto the spine, so the distances the player sees genuinely just changed
    } catch (err) {
      toast(err.message || I18N.t('play.cal_failed'));
    }
  }));

  // Showrunner — the hidden third core's switch, and a window onto what it has actually done.
  // Same one-flag-in-meta shape as the three switches above.
  const srBtn   = $('#pi-sr');
  const srState = $('#sr-state');
  const srMajorsRow = $('#sr-majors-row');
  const srMajors    = $('#sr-majors');
  const srLedgerRow = $('#sr-ledger-row');
  const srLedger    = $('#sr-ledger');
  let   srOn    = false;                         // last state the server confirmed

  function paintSr(d) {
    try { PPNpcPanel.feedSr(d); } catch (e) {}   // ดูเหตุผลที่ paintCal — คำตอบใบเดียว สองผู้อ่าน
    srOn = !!d.showrunner;
    srBtn.classList.toggle('on', srOn);          // the glow IS the switch position
    srBtn.setAttribute('aria-pressed', String(srOn));
    srState.classList.toggle('on', srOn);
    srState.textContent = I18N.t(srOn ? 'play.state_on' : 'play.state_off');
    // A fanfic campaign runs it regardless, and says so rather than pretending the switch decides.
    if (d.forced) srState.textContent = I18N.t('play.sr_forced');
    // The majors and their pressure: the one honest answer to "is this thing doing anything".
    const majors = Array.isArray(d.majors) ? d.majors : [];
    srMajorsRow.hidden = !majors.length;
    if (majors.length) {
      srMajors.textContent = majors.map(m => {
        const name = m.title || m.id;
        return m.asleep ? I18N.t('play.sr_asleep').replace('{t}', name)
                        : `${name} — ${I18N.t('play.sr_pressure')} ${m.pressure}`;
      }).join(' · ');
    }
    const led = Array.isArray(d.ledger) ? d.ledger.slice(-4).reverse() : [];
    srLedgerRow.hidden = !led.length;
    if (led.length) {
      srLedger.textContent = led.map(e =>
        `${I18N.t('play.sr_turn')} ${e.turn}: ${e.cause || e.verdict} (${e.pressure})`).join(' · ');
    }
  }
  async function loadSr() {
    if (isV2) return;                            // 8G · v2 save: no Showrunner (the plot room directs the story)
    try { paintSr(await Store.showrunner()); }
    catch (e) { console.warn('[play] showrunner load failed', e); }
  }
  srBtn.addEventListener('click', () => switchBusy(srBtn, async () => {
    const want = !srOn;
    try {
      const d = await Store.setShowrunner(want);
      if (!d.ok) throw new Error(d.error || '');
      paintSr(d);                                // repaint from the SERVER's answer, never from `want`
      // The switch answers only with the flag; re-read so the majors/ledger rows are not left
      // showing the previous state's numbers next to the new position.
      loadSr();
      storyOpen('sr');
      toast(I18N.t(want ? 'play.sr_on' : 'play.sr_off'));
    } catch (err) {
      toast(err.message || I18N.t('play.sr_failed'));
    }
  }));

  // Consistency check — the switch verify_narration never had. Same one-flag-in-meta shape as the
  // four above. It also reports what this campaign gives the check to work against, because a check
  // with an empty canon costs a model call per turn and finds nothing: measured on Spider Man,
  // laws 0 / inventory 0, so the only live check there is what an NPC is allowed to know.
  const auBtn   = $('#pi-audit');
  const auState = $('#audit-state');
  const auWhatRow = $('#audit-what-row');
  const auWhat    = $('#audit-what');
  let   auOn    = false;

  function paintAudit(d) {
    auOn = !!d.narrator_audit;
    auBtn.classList.toggle('on', auOn);
    auBtn.setAttribute('aria-pressed', String(auOn));
    auState.classList.toggle('on', auOn);
    auState.textContent = I18N.t(auOn ? 'play.state_on' : 'play.state_off');
    const c = d.checkable || {};
    const bits = [];
    if (c.laws)          bits.push(`${I18N.t('play.audit_laws')} ${c.laws}`);
    if (c.inventory)     bits.push(`${I18N.t('play.audit_items')} ${c.inventory}`);
    if (c.npc_knowledge) bits.push(`${I18N.t('play.audit_know')} ${c.npc_knowledge}`);
    auWhatRow.hidden = false;
    auWhat.textContent = bits.length ? bits.join(' · ') : I18N.t('play.audit_nothing');
  }
  async function loadAudit() {
    if (isV2) return;                            // v2 save: no such control on screen, nothing to fetch
    try { paintAudit(await Store.narratorAudit()); }
    catch (e) { console.warn('[play] narrator-audit load failed', e); }
  }
  auBtn.addEventListener('click', () => switchBusy(auBtn, async () => {
    const want = !auOn;
    try {
      const d = await Store.setNarratorAudit(want);
      if (!d.ok) throw new Error(d.error || '');
      paintAudit(d);
      loadAudit();                               // re-read so the "what it can check" row is current
      storyOpen('audit');
      toast(I18N.t(want ? 'play.audit_on' : 'play.audit_off'));
    } catch (err) {
      toast(err.message || I18N.t('play.audit_failed'));
    }
  }));

  // ---- bottom input bar ----
  const field = $('#pi-field');
  field.addEventListener('input', () => { K.autosize(field); openCmd(); });
  field.addEventListener('keydown', (e) => {
    if (!cmdMenu.hidden && cmdItems.length) {
      if (e.key === 'ArrowDown') { e.preventDefault(); cmdIdx = (cmdIdx + 1) % cmdItems.length; markCmd(); return; }
      if (e.key === 'ArrowUp') { e.preventDefault(); cmdIdx = (cmdIdx - 1 + cmdItems.length) % cmdItems.length; markCmd(); return; }
      if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); cmdItems[cmdIdx]._pick(); return; }
    }
    if (!cmdMenu.hidden && e.key === 'Escape') { e.preventDefault(); closeCmd(); return; }
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
  });
  field.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== field) closeCmd(); }, 120));   // focus back in time = keep it
  $('#pi-send').addEventListener('click', () => send());
  $('#pi-undo').addEventListener('click', undo);

  // BRANCH · the fork dialog (markup in play.html)
  $('#branch-create').addEventListener('click', branchCreate);
  $('#branch-cancel').addEventListener('click', branchClose);
  $('#branch-overlay').addEventListener('click', (e) => { if (e.target === $('#branch-overlay')) branchClose(); });
  $('#branch-name').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); branchCreate(); }
    if (e.key === 'Escape') { e.preventDefault(); branchClose(); }
  });

  // ---- 10-19 SNEAKOUT · / commands (the Wingman's skill menu, for play) ----
  // A command is a whole line the engine reads: picking one sends it — /เล่นต่อ has nothing to fill in. The bubble shows
  // the command's label, not the raw words. 10-19 CUTAWAY CV10 · the list and its words come from the engine
  // (web/v2/data/world/cutaway.json `commands` → /api/v2/modes), filtered by the mode on now; /มุมมอง asks whom first.
  const CMDS_ALL = [{ id: 'carry', icon: '▶', pick: 'send', words: ['เล่นต่อ', 'ต่อ', 'ต่อไป', 'ดำเนินการต่อ', 'ดำเนินต่อ', 'continue', 'next'] },
              { id: 'cut', icon: '🎬', pick: 'npc', words: ['มุมมอง', 'สลับมุมมอง', 'ตัดไป', 'pov', 'cut'] },
              { id: 'back', icon: '↩', pick: 'send', words: ['กลับ', 'กลับมา', 'มุมผู้เล่น', 'back'] },
              { id: 'voice_style', icon: '🎚', pick: 'style', words: ['สไตล์เสียง', 'สไตล์คำบรรยายเสียง', 'voice style'] }];   // FB9 F4 · typed: /สไตล์เสียง [ชื่อ] <แกน> (no picker)
  let CMDS = CMDS_ALL.filter((c) => c.id !== 'back');   // the menu: what this mode offers (/api/v2/modes replaces it)
  let PEOPLE = [];                                       // /มุมมอง's list: [{id, name, place}]
  let PEOPLE_WHY = '';                                   // CUTPEND · why it is empty: nobody · with_you · not_ready
  const cmdMenu = $('#pi-cmdmenu');
  let cmdItems = [], cmdIdx = 0;
  const cmdNorm = (text) => String(text || '').trim().toLowerCase().replace(/^\//, '').trim().replace(/[.!…]+$/, '').trim();
  const cmdLabel = (c) => I18N.t('play.cmd_' + c.id);
  function cmdOf(text) {
    const t = cmdNorm(text);
    return CMDS_ALL.find((c) => c.pick !== 'npc' && c.words.includes(t)) || null;
  }
  // "/มุมมอง คุโรเอะ …" → {c, rest}: a command that takes a person, then whatever follows it
  function cmdWho(text) {
    const raw = String(text || '').trim();
    if (!raw.startsWith('/')) return null;
    const t = raw.slice(1).trim();
    for (const c of CMDS_ALL.filter((x) => x.pick === 'npc')) {
      const w = [...c.words].sort((x, y) => y.length - x.length).find((x) => t.toLowerCase().startsWith(x.toLowerCase()));
      if (w) return { c, rest: t.slice(w.length).trim() };
    }
    return null;
  }
  function cmdShow(text) {
    const who = cmdWho(text);
    if (who) return who.c.icon + ' ' + cmdLabel(who.c) + (who.rest ? ': ' + who.rest : '');
    const c = cmdOf(text);
    return c ? (c.icon || '▶') + ' ' + cmdLabel(c) : '';
  }
  function cmdRow(name, desc, onPick) {
    const it = document.createElement('div'); it.className = 'wm2-mitem'; it.setAttribute('role', 'option');
    const n = document.createElement('span'); n.className = 'wm2-mono wm2-mname'; n.textContent = name;
    const d = document.createElement('span'); d.className = 'wm2-mdesc'; d.textContent = desc;
    it.append(n, d);
    it.addEventListener('mousedown', (e) => { e.preventDefault(); onPick(); });
    it._pick = onPick; cmdItems.push(it); cmdMenu.appendChild(it);
  }
  function cmdGroup(text) {
    const g = document.createElement('div'); g.className = 'wm2-mgroup'; g.textContent = text; cmdMenu.appendChild(g);
  }
  function openCmd() {
    if (!isV2) { closeCmd(); return; }
    const v = field.value;
    const who = cmdWho(v);
    cmdMenu.textContent = ''; cmdItems = [];
    if (who && /\s/.test(v.trim().slice(1)) || (who && v.endsWith(' '))) {   // "/มุมมอง ค…" → whom
      const want = who.rest.toLowerCase();
      const hits = PEOPLE.filter((p) => !want || p.name.toLowerCase().includes(want));
      if (!hits.length) { closeCmd(); return; }
      cmdGroup(I18N.t('play.cmd_pick_who'));
      hits.forEach((p) => cmdRow(p.name, p.place, () => pickWho(who.c, p)));
    } else {
      const m = /^\/(\S*)$/.exec(v);
      if (!m) { closeCmd(); return; }
      const want = m[1].toLowerCase();
      const hits = CMDS.filter((c) => !want || cmdLabel(c).toLowerCase().includes(want) || c.words.some((w) => w.includes(want)));
      if (!hits.length) { closeCmd(); return; }
      cmdGroup(I18N.t('play.cmd_group'));
      hits.forEach((c) => cmdRow((c.icon ? c.icon + ' ' : '') + '/' + cmdLabel(c), I18N.t('play.cmd_' + c.id + '_desc'), () => pickCmd(c)));
    }
    cmdIdx = 0; markCmd(); cmdMenu.hidden = false;
  }
  function markCmd() { cmdItems.forEach((x, i) => { x.classList.toggle('on', i === cmdIdx); x.setAttribute('aria-selected', i === cmdIdx ? 'true' : 'false'); }); }
  function closeCmd() { cmdMenu.hidden = true; cmdItems = []; }
  function pickCmd(c) {
    if (c.pick === 'style') {                            // FB9 F4 · the command takes its axis (and a name) typed after it — no turn is played
      closeCmd();
      if (!VSTYLE) { toast(I18N.t('play.voice_style_unavailable')); return; }
      field.value = '/' + cmdLabel(c) + ' '; K.autosize(field); field.focus();
      toast(I18N.t('play.voice_style_help', { options: vstyleOptions() })); return;
    }
    if (c.pick === 'npc') {                              // whom first: the menu turns into the people list
      field.value = '/' + cmdLabel(c) + ' '; K.autosize(field); field.focus();
      if (!PEOPLE.length) { closeCmd(); toast(noOne()); return; }
      openCmd(); return;
    }
    closeCmd();
    field.value = '/' + cmdLabel(c); K.autosize(field);
    send();
  }
  function pickWho(c, p) {
    closeCmd();
    field.value = '/' + cmdLabel(c) + ' ' + p.name; K.autosize(field);
    send();
  }
  // the empty list says which (CUTPEND) — an older server sends no reason → the joint note
  function noOne() { return I18N.t(PEOPLE_WHY ? 'play.cmd_no_one_' + PEOPLE_WHY : 'play.cmd_no_one'); }
  // a typed "/มุมมอง <name>" whose name is nobody → say so here, the turn is not sent
  function cmdBlocked(text) {
    const who = cmdWho(text);
    if (!who || !isV2) return false;
    const r = who.rest.toLowerCase();
    if (r && PEOPLE.some((p) => r.startsWith(p.name.toLowerCase()) || p.name.toLowerCase().startsWith(r.split(/\s+/)[0]))) return false;
    toast(!PEOPLE.length ? noOne() : I18N.t(r ? 'play.cmd_no_such' : 'play.cmd_pick_who'));
    return true;
  }

  // ---- FB9 F4 · the moan style is a typed command, no picker: "/สไตล์เสียง <แกน>" = the whole story · "/สไตล์เสียง <ชื่อ> <แกน>" =
  // one person (their card's moan_style, which overrides). Axes: ปกติ · เกินจริง · โดจิน. It posts to /api/v2/voice_style and never plays a turn.
  let VSTYLE = null;                                   // {id, options: [{id, th, en, desc, density}]} · Thai + mature only; null = the command is off
  const vstyleName = (o) => (I18N.lang === 'en' ? (o.en || o.id) : (o.th || o.id));
  const vstyleOptions = () => ((VSTYLE && VSTYLE.options) || []).map(vstyleName).join(' · ');
  // the text after the command word, or null when `text` is not this command ("/สไตล์เสียง เกินจริง" → "เกินจริง")
  function vstyleArgs(text) {
    const raw = String(text || '').trim();
    if (!raw.startsWith('/')) return null;
    const t = raw.slice(1).trim();
    const c = CMDS_ALL.find((x) => x.pick === 'style');
    const w = c && [...c.words].sort((x, y) => y.length - x.length).find((x) => t.toLowerCase() === x.toLowerCase() || t.toLowerCase().startsWith(x.toLowerCase() + ' '));
    return w ? t.slice(w.length).trim() : null;
  }
  async function voiceStyleCommand(args) {
    if (!VSTYLE) { toast(I18N.t('play.voice_style_unavailable')); return; }
    if (!args) { toast(I18N.t('play.voice_style_help', { options: vstyleOptions() })); return; }
    try {
      const r = await fetch('/api/v2/voice_style', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                    body: JSON.stringify({ text: args }) });
      const d = await r.json();
      if (!r.ok || !d.ok) {
        toast(I18N.t(d.error === 'no_such_person' ? 'play.voice_style_no_person' : 'play.voice_style_bad', { options: vstyleOptions() }));
        return;
      }
      const cur = (d.options || []).find((o) => o.id === d.style);
      const name = cur ? vstyleName(cur) : d.style;
      if (d.scope === 'story') VSTYLE.id = d.style;
      toast(d.scope === 'person' ? I18N.t('play.voice_style_saved_person', { name: d.name || '', style: name })
                                 : I18N.t('play.voice_style_saved', { style: name }));
    } catch (e) { toast('voice_style'); }
  }

  // ---- 10-19 CUTAWAY CV8 · the modes on now, over the input (was SNEAKOUT's one held-sleep note) ----
  const MODE_TEXT = {
    cutaway: (m) => I18N.t('play.mode_cutaway', { npc: m.npc || '', place: m.place || '', pc: m.pc || '' }),
    held: (m) => I18N.t('play.held_note', { pc: m.pc || '' }),
    asleep: (m) => I18N.t('play.mode_asleep', { pc: m.pc || '' }),
    intimate: (m) => I18N.t(m.with ? 'play.mode_intimate_with' : 'play.mode_intimate', { with: m.with || '' }),
    dying: () => I18N.t('play.mode_dying'),
  };
  async function loadHeld() {
    const el = $('#pi-held');
    if (!isV2) { el.hidden = true; return; }
    let d;
    try { d = await (await fetch('/api/v2/modes', { cache: 'no-store' })).json(); }
    catch (e) { el.hidden = true; return; }
    if (Array.isArray(d.commands) && d.commands.length) CMDS = d.commands;
    VSTYLE = d.voice_style || null;                     // Thai + mature only; absent = the command is hidden
    PEOPLE = Array.isArray(d.people) ? d.people : [];
    PEOPLE_WHY = d.people_why || '';
    const modes = (d.modes || []).filter((m) => MODE_TEXT[m.id]);
    el.textContent = '';
    modes.forEach((m) => {
      const row = document.createElement('div'); row.className = 'pi-mode pi-mode-' + m.id;
      const t = document.createElement('span'); t.className = 'pi-mode-text'; t.textContent = MODE_TEXT[m.id](m);
      row.appendChild(t);
      if (m.id === 'cutaway') {                          // the way back, one click
        const b = document.createElement('button'); b.type = 'button'; b.className = 'pi-mode-back';
        b.textContent = '↩ ' + I18N.t('play.cmd_back');
        b.addEventListener('click', () => { if (!busy) { field.value = '/' + I18N.t('play.cmd_back'); send(); } });
        row.appendChild(b);
      }
      el.appendChild(row);
    });
    el.hidden = !modes.length;
  }

  // ---- 10-19 CV10 · type anywhere on the play screen: the keys land in the input (no click first) ----
  // Not when another field / a dialog / a drawer has the keys, never a shortcut (Ctrl/Alt/Meta), never the keys that move
  // the story (arrows · Page · Home/End · space on the page) or Tab/Esc. "/" opens the command menu.
  document.addEventListener('keydown', (e) => {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
    if (e.key.length !== 1 || e.key === ' ') return;     // a printable character only
    const f = $('#pi-field');
    if (!f || f.disabled || busy || $('#mode-play').hidden) return;
    const a = document.activeElement;
    if (a && a !== document.body && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))) return;
    // a dialog on screen has the keys — the play page keeps its overlays in the DOM and shows them by class, so only a
    // visible one counts (the cutaway_ui_live T1 finding: three hidden overlays blocked every key)
    if ([...document.querySelectorAll('dialog[open], .overlay, [role="dialog"]')].some((x) => x.offsetParent !== null)) return;
    const pin = document.querySelector('.play-input');
    if (pin && pin.hidden) return;
    f.focus();                                           // the key's own character follows into the focused field
  }, true);

  // ---- boot ----
  (async function boot() {
    try { await Store.select(id); }           // make this campaign the engine's active db
    catch (e) { toast(I18N.t('play.open_failed')); console.warn(e); }
    $('#mode-play').hidden = false;
    loadBranches();                           // BRANCH · tab bar appears only when branches exist
    await ensureLoaded();
    render(); scrollToEnd();
    const st = await checkPlayStatus();
    if (st.recovered) {                          // CRASH 12-29 · the last turn was cut off by the machine: it was put back, the line is in the box
      await ensureLoaded(true); render(); scrollToEnd();
      const f = $('#pi-field');
      if (st.recovered.line && !f.value) { f.value = st.recovered.line; K.autosize(f); }
      floatLine(I18N.t('play.turn_recovered'), 'clock');
    }
    isV2 = st.engine === 'v2';
    storyPop.classList.toggle('is-v2', isV2);  // hide the v1-only story controls (CSS) before the loaders below run
    const wmBtn = $('#pi-wingman');               // 10-17 · straight to this story's Wingman (the same door campaign.js gives)
    wmBtn.hidden = !isV2;
    wmBtn.onclick = () => { location.href = 'wingman.html?id=' + encodeURIComponent(id); };
    storyBtn.style.display = '';                 // W12 · a v2 save has one lane here again (inner voice) — 8G had hidden the button
    PPPcPanel.start(st.engine === 'v2', !!st.started);   // v2: 👤 · 👥 · 🌍 on the edge (v1 keeps the one handle)
    if (!st.started) showGateStart(); else hideGate();
    // UIPASS A1 (12-05 · เจ้านาย) · ▶ in Wingman already said "start" — arriving with ?go=1 presses the gate's ▶
    // once for the author (the same path: schedule/premise steps still show). The flag is dropped from the URL first,
    // so a reload or a Back lands on the plain gate and never starts a story by itself.
    if (new URLSearchParams(location.search).get('go') === '1') {
      const u = new URL(location.href); u.searchParams.delete('go'); history.replaceState(null, '', u);
      if (!st.started) $('#pg-play-btn').click();
    }
    // restore the drawer only once there IS a story — and never on a v2 save, where #npc-tab is pcpanel's
    PPNpcPanel.start(!!st.started && st.engine !== 'v2');
    if (st.pending_sneak) showSneak(st.pending_sneak);        // 10-18 SNEAK: first — a faint's warning comes before its wake turn
    else if (st.pending_death) {               // v2 3.7: a question left waiting (reload · closed tab)
      if (st.pending_death.stage === 'auto') runContinue(); else showDeath(st.pending_death);
    } else if (st.pending_skip) showSkip(st.pending_skip);    // v2 6C.3: the window, likewise
    else if (st.ended) showEnded();
    loadModelSwitcher();                       // populate the in-chat model chip (non-blocking)
    loadMature();                              // and the mature switch's current state (likewise)
    loadIv();                                  // W12 · and the v2 inner-voice box's
    loadRef();                                 // …and the web-lookup switch's (likewise)
    loadCal();                                 // …and the story calendar's (likewise)
    loadHeld();                                // 10-19 SNEAKOUT · the held-sleep note

    loadSr();                                  // …and the Showrunner's (likewise)
    loadAudit();                               // …and the consistency check's
    PPUI.hideBoot();
    try { performance.mark('pp-ready'); } catch (e) { /* old browser */ }   // 7-f · the story is on screen and usable
  })();
})();
