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
  function render() {
    log.textContent = '';
    const arr = thread || [];
    const regenIdx = K.lastRegenAiIndex(arr);
    arr.forEach((m, i) => log.appendChild(
      K.bubbleRow(m, i, regenIdx, { copy: copyMsg, edit: startEditMsg, regen: regenerate })));
  }

  // ---- message actions: copy / edit (text-only, persisted) / regenerate (last AI) ----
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
    try {
      const d = await (await fetch('/api/history')).json();
      (d.turns || []).forEach(t => {
        if (t.player)   msgs.push({ role: 'user', text: t.player,   tid: t.turn, field: 'player' });
        if (t.narrator) msgs.push({ role: 'ai',   text: t.narrator, tid: t.turn, field: 'narrator' });
      });
    } catch (e) { console.warn('[play] history load failed', e); }
    if (msgs.length === 0) msgs = [{ role: 'ai', text: INTRO }];   // client-only greeting
    thread = msgs;
  }

  // ---- sending ----
  async function send(overrideText) {
    if (busy) return;
    const field = $('#pi-field');
    const text = (overrideText != null ? overrideText : field.value).trim();
    if (!text) return;

    busy = true; setBusy(true);
    if (overrideText == null) { field.value = ''; K.autosize(field); }
    (thread = thread || []).push({ role: 'user', text });
    render(); scrollToEnd();

    const live = K.liveBubble(log, $('#scroll'));
    let full = '';
    let narrStarted = false, audiChanges = null, audiSummary = null;   // Auditor runs (+applies state) BEFORE
    let restarted = false;                         // the anti-repeat guard rejected an attempt (noted once)
    let calDeclared = null;                                 // set when THIS turn gave the world its calendar
    let langPinned  = '';                                   // set when THIS turn settled its narration language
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
          if (!narrStarted) { narrStarted = true; stopTicker(); full = d.text; live.set(d.text); }   // first chunk replaces the phase label
          else { full += d.text; live.append(d.text); }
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
      if (!live.started()) live.set('⚠️ ' + (e.message || I18N.t('play.request_failed')));
      else live.append('\n\n⚠️ ' + (e.message || I18N.t('play.stream_interrupted')));
      PPUI.aiTrouble();                                     // failed AI turn → re-verify connection
      busy = false; setBusy(false);
      if (full) thread.push({ role: 'ai', text: full });   // record what we got so a reload matches
      return;
    } finally { stopTicker(); }
    PPUI.aiOnline();                                        // a turn streamed back → AI is reachable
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
    if (audiChanges || audiSummary) notes.push(fmtSummary(audiSummary, audiChanges));   // recap + change chip

    // finalize: reload from backend so settled messages carry their turn refs (edit/regenerate
    // target the real transcript), then re-append any ephemeral notes.
    const scrollEl = $('#scroll');
    const wasFollowing = K.nearBottom(scrollEl);   // was the reader riding the bottom of the stream?
    if (!full.trim()) { live.set('…'); full = '…'; }
    live.remove();
    await ensureLoaded(true);
    notes.forEach(n => thread.push({ role: 'note', text: n }));
    const keepTop = scrollEl ? scrollEl.scrollTop : 0;
    render();
    if (scrollEl) scrollEl.scrollTop = wasFollowing ? scrollEl.scrollHeight : keepTop;  // don't yank a reader who scrolled up
    busy = false; setBusy(false);
    PPNpcPanel.refresh(true);       // the Auditor moved the cast this turn — repaint if it's open
    loadCal();                      // …and the clock moved, so every countdown just got nearer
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
  }

  // ---- undo ----
  async function undo() {
    if (busy) return;
    busy = true;
    const ub = $('#pi-undo'); PPUI.btnBusy(ub, true);   // spinner on the undo button itself
    $('#pi-send').disabled = true; $('#pi-field').disabled = true;
    try {
      const r = await fetch('/api/undo', { method: 'POST' });
      const d = await r.json();
      if (!d.ok) { toast(d.error || I18N.t('play.nothing_to_undo')); }
      else {
        const msgs = [];
        (d.turns || []).forEach(t => {
          if (t.player)   msgs.push({ role: 'user', text: t.player });
          if (t.narrator) msgs.push({ role: 'ai',   text: t.narrator });
        });
        thread = msgs.length ? msgs : [{ role: 'ai', text: INTRO }];
        render(); scrollToEnd();
        PPNpcPanel.refresh(true);   // undo rolled the cast back with the turn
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
      toast(I18N.t('play.not_ready_edit', { missing: st.missing.map(x => label[x] || x).join(', ') }));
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
  ['mature', 'ref', 'cal', 'sr', 'audit'].forEach((key) => {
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
    matRow.hidden = !matNow;                     // the rung only means anything while the layer is on
    matBtn.classList.toggle('on', matNow);       // the glow IS the switch position
    matBtn.setAttribute('aria-pressed', String(matNow));
    matState.classList.toggle('on', matNow);
    matState.textContent = I18N.t(matNow ? 'play.state_on' : 'play.state_off');
    if (d.force_level && d.force_level !== 'off') matLv.value = d.force_level;
  }
  async function loadMature() {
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
  field.addEventListener('input', () => K.autosize(field));
  field.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
  });
  $('#pi-send').addEventListener('click', () => send());
  $('#pi-undo').addEventListener('click', undo);

  // ---- boot ----
  (async function boot() {
    try { await Store.select(id); }           // make this campaign the engine's active db
    catch (e) { toast(I18N.t('play.open_failed')); console.warn(e); }
    $('#mode-play').hidden = false;
    await ensureLoaded();
    render(); scrollToEnd();
    const st = await checkPlayStatus();
    if (!st.started) showGateStart(); else hideGate();
    PPNpcPanel.start(!!st.started);            // restore the drawer only once there IS a story
    loadModelSwitcher();                       // populate the in-chat model chip (non-blocking)
    loadMature();                              // and the mature switch's current state (likewise)
    loadRef();                                 // …and the web-lookup switch's (likewise)
    loadCal();                                 // …and the story calendar's (likewise)
    loadSr();                                  // …and the Showrunner's (likewise)
    loadAudit();                               // …and the consistency check's
    PPUI.hideBoot();
  })();
})();
