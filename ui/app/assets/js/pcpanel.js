/* ===== PulsarPrime — v2 right-edge drawer: 👤 PC · 👥 NPC · 🌍 world (PPPcPanel) · v2 phase 3 · 3-g =====
   Plan UI โหมดเล่น 3 / 3.1 / 9: on a v2 save the single cast handle becomes three buttons on the same
   edge; pressing one opens its pane, pressing it again closes, pressing another switches. The PC pane is
   the body: the X-ray figure (xray.js), the numbered wound list under it, the blood · strength · mind
   bars and the need chips — all from /api/v2/pc_body, which already did every calculation (the screen
   never keeps a second set of numbers).

   Phase 4 (4.11) adds, under the wound list: worn (outlined on the figure) · in hand · the bag with its load ·
   money in the world's units · skills as words with the way to the next word — `gear` in the same payload.

   Phase 6 fills the world pane: the map tab (6A · worldmap.js) · the clock and plot tabs (6B · v2clock.js).
   Phase 5 (5.9) fills the NPC pane: people by presence, and a file per person in the same two views. The world pane
   is a placeholder that says which phase fills it (6). They are NOT hidden:
   /api/npcs returns an empty cast for a v2 save today, so the old cast drawer shows nothing there — a
   pane that says why is strictly more than what a v2 player has now.

   A v1 save never reaches any of this: start() is only called with v2 = true by play.js when
   /api/play/status says engine "v2", and until then both new buttons stay [hidden].

   Phase 7 (7-a · 7.1): the marks on the buttons come from ONE answer, /api/v2/rail (web/v2/rail.py) — the people
   count on 👥 and the orange "!" on 👤 / 🌍, with the reasons as the button's tooltip. No pane decides its own "!".
   The last pane opened (or closed) is remembered per viewer and comes back on the next visit.

   10-23 PWIN (เจ้านาย: "ปรับ UI ที่แสดงการ์ดตัวละคร PC NPC และ นาฬิกา เปิดในรูปแบบเดียวกับวิงแมน" → the story book's shape):
   the drawer is now ONE window over the story — a list on the left (👤 the PC · 👥 everyone, then each person by
   presence · 🌍 map / clock / plot), the page on the right; a click outside, Esc or ✕ closes it. The edge buttons and
   the clock pill on the top bar open it at their page. Being a window over the story, it no longer comes back by
   itself on a reload (a drawer beside the story could; a window that covers it would greet the player with a wall).

   10-23 PCARD (เจ้านาย: "ขอแบบเดียวกับหน้าที่แสดงในวิงแมนเลย" · "ใส่ข้อมูลแบบเต็มที่ได้เลยไม่ต้องห่วงสปอยแล้ว"): the PC's and each
   person's page IS the 📖 story book's card (personcard.js, the author's whole sheet, the X-ray in its wounds section) ·
   the cards and the clock are the author's view (the 👁 switch and the 📊 / player card are gone) · the map and plot
   pages stay the player's, as they were (Q16). */
window.PPPcPanel = (function () {
  'use strict';
  const $ = s => document.querySelector(s);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const K_PANE = 'pp.v2pane';                     // 7.1 · the last pane (or none) — per viewer, survives a reload
  const view = 'author';                          // PCARD Q2/Q7 · the cards and the clock show everything (no player's view)
  const PLAYER = 'player';                        // Q16 · the map and the plot pages stay as they were (the PC's fog)
  let v2 = false, enabled = false, pane = null;
  let data = null, loading = false;
  let card = null, cardSeq = 0;                   // PCARD · the card on screen: {who, sh, book}
  let drawer, body, titleEl, turnEl, nav, lastFocus = null;
  const TABS = { pc: '#pc-tab', npc: '#npc-tab', world: '#world-tab' };

  function read(k, d) { try { const v = localStorage.getItem(k); return v == null ? d : v; } catch (e) { return d; } }
  function write(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } }

  /* ---- open / close / switch ---- */
  function setPane(p, remember) {
    const opening = p && drawer.hidden;
    if (opening) lastFocus = document.activeElement;
    pane = p;
    if (remember !== false) write(K_PANE, p || '');
    drawer.hidden = !p;
    document.body.classList.toggle('sb-open', !!p);   // a window over the story: the page behind does not scroll
    if (!p && lastFocus && lastFocus.focus) { lastFocus.focus(); lastFocus = null; }
    for (const k in TABS) {
      const b = $(TABS[k]);
      if (!b) continue;
      b.classList.toggle('on', k === p);
      b.setAttribute('aria-expanded', String(k === p));
    }
    if (p !== 'npc') npcPick = null;
    $('#v2d-reload').hidden = !p;
    if (opening) nav.replaceChildren();
    paint();
    if (opening) $('#v2d-close').focus();
    if (p === 'pc') refresh();
    if (p) refreshNpc();                           // the list on the left names every person, whatever page is open
    if (p === 'world') refreshWorld();
  }
  function toggle(p) { setPane(pane === p ? null : p); }
  // open at one page: the PC · everyone · one person · a world tab (map / clock / plot)
  function openAt(p, sub) {
    if (p === 'world' && sub) { wtab = sub; write(K_WTAB, wtab); }
    if (p === 'npc') npcPick = sub || null;
    if (pane === p && p === 'world') { paintWorld(); body.scrollTop = 0; return; }
    if (pane === p && p === 'pc') { body.scrollTop = 0; return; }
    if (pane === 'npc' && p === 'npc') { refreshNpc(); body.scrollTop = 0; return; }
    setPane(p);                                    // setPane keeps the pick for 'npc' and fetches that person's file
    body.scrollTop = 0;
  }

  /* ---- PWIN · the list on the left (the story book's .sb-nav) ---- */
  function navItem(v, text, on, extra) {
    return '<button type="button" class="sb-nitem' + (extra && extra.sub ? ' sub' : '') + (on ? ' on' : '') + '" data-pw="' + esc(v) + '"' +
      (extra && extra.wtab ? ' data-wtab="' + esc(extra.wtab) + '"' : '') + (on ? ' aria-current="true"' : '') + '>' + esc(text) +
      (extra && extra.n != null ? '<span class="n">' + esc(extra.n) + '</span>' : '') + (extra && extra.warn ? '<span class="warn">!</span>' : '') + '</button>';
  }
  function paintNav() {
    if (!nav || !pane) return;
    const a = (rail && rail.alerts) || {};
    const h = ['<div class="sb-ngroup">' + esc(I18N.t('play.pc_tab')) + '</div>',
      navItem('pc', (data && data.name) || I18N.t('play.pc_tab'), pane === 'pc', { warn: (a.pc || []).length })];
    h.push('<div class="sb-ngroup">' + esc(I18N.t('play.v2_npc_title')) + '</div>');
    const ok = npcs && npcs.ok;
    const n = ok ? npcs.groups.reduce((t, g) => t + g.ids.length, 0) : null;
    h.push(navItem('npc', I18N.t('play.pw_everyone'), pane === 'npc' && !npcPick, { n }));
    if (ok) for (const g of npcs.groups) {
      if (!g.ids.length) continue;
      h.push('<div class="pw-nsub">' + esc(I18N.t('play.npc_g_' + g.key)) + '</div>');
      g.ids.forEach(id => h.push(navItem('npc:' + id, npcs.people[id].name, pane === 'npc' && npcPick === id, { sub: true })));
    }
    h.push('<div class="sb-ngroup">' + esc(I18N.t('play.v2_world_title')) + '</div>');
    // LIVINGWORLD W3b · the "!" of an unread headline sits on the news tab; the rest (appt · news card) stay on the map
    const wmap = (a.world || []).filter(w => w.k !== 'headline').length, wnews = (a.world || []).filter(w => w.k === 'headline').length;
    ['map', 'clock', 'plot', 'news'].forEach(t => h.push(navItem('world:' + t, I18N.t('play.wtab_' + t), pane === 'world' && wtab === t,
      { wtab: t, warn: t === 'map' ? wmap : t === 'news' ? wnews : 0 })));
    const focused = nav.contains(document.activeElement) ? document.activeElement.dataset.pw : null;
    const previous = nav.querySelector('[aria-current]')?.dataset.pw;
    const top = nav.scrollTop, left = nav.scrollLeft;
    nav.innerHTML = h.join('');
    nav.scrollTop = top;
    nav.scrollLeft = left;
    const item = focused && nav.querySelector(`[data-pw="${CSS.escape(focused)}"]`);
    if (item) item.focus({ preventScroll: true });
    const current = nav.querySelector('[aria-current]');
    if (current?.dataset.pw !== previous) current?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }

  /* ---- data ---- */
  async function refresh(force) {
    if (window.PPQuest) PPQuest.refresh();             // QUEST Q2 · every place that re-reads the body re-reads the jobs too
    if (!v2 || !enabled) return;
    refreshRail();                                 // the marks on the buttons: every turn, whatever is open
    if (loading) return;
    if (pane === 'world') refreshWorld();          // a turn ends: the PC may stand somewhere else now
    if (pane === 'npc') refreshNpc();              // …and who is with them
    try { PPV2Clock.refresh(); } catch (e) { /* no clock on this page */ }   // …and the clock has moved
    if (pane !== 'pc' && data && !force) return;   // the body is fetched for the pane (and once for the name) — the "!" is the rail's
    loading = true;
    if (turnEl) turnEl.classList.add('busy');
    try {
      const r = await fetch('/api/v2/pc_body?view=' + view, { cache: 'no-store' });
      const d = await r.json();
      if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
      data = d;
      if (pane === 'pc') { paintNav(); await loadCard('pc'); }
    } catch (e) {
      console.warn('[pcpanel] load failed', e);
      if (pane === 'pc' && !card) body.innerHTML = '<div class="nd-empty">' + esc(I18N.t('play.pc_failed')) + '</div>';
    } finally {
      loading = false;
      if (turnEl) turnEl.classList.remove('busy');
    }
  }

  /* ---- 7-a · the marks on the buttons: one answer, one rule (web/v2/rail.py) ----
     "!" on 👤 / 🌍 — the buttons are on screen all the time, so they are the one place that can say "look" without
     anything being opened first (plan 3.13 "ติดเชื้อลามจนตายโดยผู้เล่นไม่รู้ตัว") · the number on 👥 = people in the
     scene. The reasons ride on the tooltip and the aria-label: a "!" that cannot say why is a riddle. */
  const K_NEWS = 'pp.newsSeen.';
  let rail = null, railSeq = 0, newestSeen = false;
  const camp = () => { try { return new URLSearchParams(location.search).get('id') || ''; } catch (e) { return ''; } };
  function newsSeen() { const v = parseInt(read(K_NEWS + camp(), ''), 10); return isNaN(v) ? null : v; }
  // play.js calls this when a news card has been looked at (turn = that card's turn, or the newest the rail knows)
  function sawNews(turn) {
    if (turn == null) newestSeen = true;           // a card of THIS turn: its number comes with the next rail answer
    const t = turn == null ? (rail && rail.news_turn) : turn;
    if (t == null) return;
    const had = newsSeen();
    if (had != null && had >= t) return;
    write(K_NEWS + camp(), String(t));
    if (rail && rail.news_turn != null && t >= rail.news_turn) {
      rail.alerts.world = rail.alerts.world.filter(w => w.k !== 'news');
      paintRail();
    }
  }
  async function refreshRail() {
    if (!v2 || !enabled) return;
    const seq = ++railSeq;                         // two turns in a row: only the newest answer paints
    try {
      const ns = newsSeen();
      const r = await fetch('/api/v2/rail' + (ns == null ? '' : '?news_seen=' + ns), { cache: 'no-store' });
      const d = await r.json();
      if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
      if (seq !== railSeq) return;
      rail = d;
      if (newestSeen && d.news_turn != null) { newestSeen = false; sawNews(d.news_turn); }
      paintRail();
      paintNav();
    } catch (e) { console.warn('[pcpanel] rail load failed', e); }
  }
  function whyWords(list) {
    return (list || []).map(w => {
      if (w.k === 'headline') return I18N.t('play.rail_headline', { w: w.w });   // LIVINGWORLD W3b · the number rides inside the words
      const k = I18N.t('play.rail_' + w.k); return w.w ? k + ': ' + w.w : k;
    }).join(' · ');
  }
  function mark(b, cls, text, label) {
    let m = b.querySelector('.' + cls);
    if (text && !m) { m = document.createElement('span'); m.className = cls; b.appendChild(m); }
    if (!text) { if (m) m.remove(); return; }
    m.textContent = text;
    m.setAttribute('aria-hidden', 'true');        // the button's own label carries the words
  }
  function paintRail() {
    const a = (rail && rail.alerts) || {};
    const say = (sel, nameKey, extra) => {
      const b = $(sel);
      if (!b) return;
      const t = I18N.t(nameKey) + (extra ? ' — ' + extra : '');
      b.setAttribute('title', t); b.setAttribute('aria-label', t);
      b.dataset.tip = t;                          // UIPASS A8 · the name shows at once on hover (the native title waits ~1 s)
    };
    const pc = $('#pc-tab'), world = $('#world-tab'), npc = $('#npc-tab');
    if (pc) mark(pc, 'v2-alert', (a.pc || []).length ? '!' : '');
    if (world) mark(world, 'v2-alert', (a.world || []).length ? '!' : '');
    const n = rail ? rail.npc_n : 0;
    if (npc) mark(npc, 'v2-count', n ? (n > 9 ? '9+' : String(n)) : '');
    say('#pc-tab', 'play.pc_tab', whyWords(a.pc));
    say('#world-tab', 'play.world_tab', whyWords(a.world));
    say('#npc-tab', 'play.v2_npc_title', n ? I18N.t('play.rail_npc_n', { n }) : '');
    paintHere();
  }
  // STABLE 1c (10-24) · 📍 where the GAME has the PC — the place drifted from the story silently for 16 turns (ชนบท)
  function paintHere() {
    const el = $('#v2-here'), w = rail && rail.where;
    if (!el) return;
    if (!w || !w.id) { el.hidden = true; return; }
    el.hidden = false;
    el.classList.toggle('warn', !!w.warn);
    el.querySelector('.vh-pin').textContent = w.warn ? '⚠️' : '📍';
    el.querySelector('.vh-name').textContent = w.name;
    const t = w.warn ? I18N.t('play.here_warn', { place: w.name, who: w.cut.join(', ') }) : I18N.t('play.here_title', { place: w.name });
    el.setAttribute('title', t); el.setAttribute('aria-label', t);
  }

  /* ---- paint ---- */
  function paint() {
    if (!pane) return;
    paintNav();
    if (pane === 'npc') { paintNpc(); return; }
    if (pane === 'world') { paintWorld(); return; }
    titleEl.textContent = (data && data.name) || (card && card.who === 'pc' && card.sh.name) || I18N.t('play.pc_tab');
    turnEl.textContent = data && data.turn != null ? 'T' + data.turn : '';
    if (card && card.who === 'pc') paintCard(); else body.innerHTML = '<div class="nd-empty">…</div>';
  }

  /* ---- PCARD · one person's page = the story book's card (the sheet + the book's gaps and roster) ---- */
  async function loadCard(who) {
    const seq = ++cardSeq;
    let book = null;
    const [sh, b] = await Promise.all([PPCard.fetchSheet(who), fetch('/api/v2/wingman/book', { cache: 'no-store' })
      .then(r => r.json()).catch(() => null)]);
    if (seq !== cardSeq) return;                   // a newer page was asked for while this one loaded
    book = b && b.ok ? b : null;
    if (!sh || !sh.ok) { card = null; body.innerHTML = '<div class="nd-empty">' + esc(I18N.t('sb.sheet_failed')) + '</div>'; return; }
    card = { who, sh, book };
    if ((pane === 'pc' && who === 'pc') || (pane === 'npc' && npcPick === who)) paint();
  }
  // Q9 · a gap's button opens the Wingman in a new tab, at the room (and the person) that fills it
  function openWingman(m) {
    const q = 'wingman.html?id=' + encodeURIComponent(camp()) + '&room=' + encodeURIComponent(m.room || 'npc') +
      (m.who ? '&who=' + encodeURIComponent(m.who) : '');
    window.open(q, '_blank', 'noopener');
  }
  function paintCard() {
    const who = card.who, bk = card.book || {};
    const gaps = (bk.missing || []).filter(m => (who === 'pc' ? m.room === 'pc' && m.level !== 'gray' : m.who === who));
    const ros = (bk.roster || []).find(p => p.id === who) || null;
    const same = body.dataset.cardWho === who, top = body.scrollTop;   // Q14 · a turn's redraw keeps the reader's place
    body.innerHTML = (who === 'pc' ? '' : '<button type="button" class="npf-back" id="npf-back">‹ ' + esc(I18N.t('play.npc_back')) + '</button>') +
      PPCard.html(card.sh, { gaps, roster: ros, fill: 'tab' }) +
      (window.PPSheet ? '<button type="button" class="npf-deep" data-sheet="' + esc(who) + '">🔬 ' + esc(I18N.t('play.npc_deep')) + '</button>' : '');
    body.dataset.cardWho = who;
    PPCard.mount(body, card.sh, { onFill: openWingman });
    if (same) body.scrollTop = top;
  }

  /* ---- phase 6 · the world pane: map (6A) · clock and plot (6B) — one strip of tabs, the map first ---- */
  const K_WTAB = 'pp.worldtab';
  let wtab = 'map', world = null;
  let clockAuthor = null;
  async function refreshWorld() {
    clockAuthor = await PPV2Clock.fetchView('author');
    try {
      // MAPGEN G6 · the place tree comes in branch mode now (no full=1): a small world still answers whole, a big one answers the branch the PC stands on
      // and worldmap.js fetches deeper branches when a place is stepped into. ?layer=here says whether the cosmos is on and which layer 📍 opens.
      const [r, rc] = await Promise.all([fetch('/api/v2/map?view=' + PLAYER, { cache: 'no-store' }),
        fetch('/api/v2/cosmos/screen?layer=here&view=' + PLAYER, { cache: 'no-store' }).catch(() => null)]);
      world = await r.json();
      try { world.cosmos = rc && rc.ok ? await rc.json() : null; } catch (e2) { world.cosmos = null; }
    } catch (e) { console.warn('[pcpanel] map load failed', e); world = { ok: false }; }
    if (pane === 'world') paintWorld();
  }
  // LIVINGWORLD W3b · the news tab: headlines that reached the PC, newest first. Fetched fresh at every paint. The ones unseen
  // when it opened keep a "new" badge; they count as read once the tab has stayed open 1.2 s (same idea as play.js READ_MS).
  let newsTimer = 0;
  async function paintNews(el) {
    el.innerHTML = '<div class="nd-empty">…</div>';
    let d = null;
    try {
      const r = await fetch('/api/v2/news', { cache: 'no-store' });
      d = await r.json();
      if (!r.ok || !d.items) throw new Error(d.error || ('HTTP ' + r.status));
    } catch (e) { console.warn('[pcpanel] news load failed', e); d = { items: [] }; }
    if (!el.isConnected || pane !== 'world' || wtab !== 'news') return;   // the pane moved on while the answer was out
    const its = d.items || [];
    if (!its.length) { el.innerHTML = '<div class="nd-empty">' + esc(I18N.t('play.news_none')) + '</div>'; return; }
    el.innerHTML = '<ul class="wn-list">' + its.map(i => '<li class="wn-row' + (i.seen ? '' : ' new') + '"><div class="wn-h">' + esc(i.headline) +
      (i.seen ? '' : ' <span class="wn-badge">' + esc(I18N.t('play.news_new')) + '</span>') + '</div><div class="wn-d">' + esc(i.words || '') + '</div></li>').join('') + '</ul>';
    const ids = its.filter(i => !i.seen).map(i => i.id);
    if (!ids.length) return;
    clearTimeout(newsTimer);
    newsTimer = setTimeout(async () => {
      if (!el.isConnected || pane !== 'world' || wtab !== 'news') return;
      try {
        await fetch('/api/v2/news/seen', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids }) });
        refreshRail();                             // the "!" drops
      } catch (e) { console.warn('[pcpanel] news seen failed', e); }
    }, 1200);
  }
  function paintWorld() {
    paintNav();
    titleEl.textContent = I18N.t('play.v2_world_title') + ' · ' + I18N.t('play.wtab_' + wtab);
    turnEl.textContent = '';
    body.dataset.cardWho = '';
    body.innerHTML = (wtab !== 'map' ? '<div class="play-world-actions"><button type="button" class="play-open-map" data-wtab="map">' +
      esc(I18N.t('play.wtab_map')) + ' <span aria-hidden="true">›</span></button></div>' : '') +
      '<div id="wm-pane" data-wtab-on="' + esc(wtab) + '"></div>';
    const el = $('#wm-pane');
    clearTimeout(newsTimer);                       // W3b · leaving the news tab (or repainting) cancels its read-timer
    if (wtab === 'news') { paintNews(el); return; }
    if (wtab !== 'map') {                          // 6B · the clock and plot tabs read the top bar's answer (player) or the author's
      el.innerHTML = wtab === 'clock' ? PPV2Clock.cardHtml(clockAuthor)   // PCARD Q13 · the clock is a card, the author's (… until it comes)
        : PPV2Clock.paneHtml(wtab, PPV2Clock.data(), PLAYER);
      return;
    }
    if (!world) { el.innerHTML = '<div class="nd-empty">…</div>'; return; }
    PPWorldMap.render(el, world);
  }

  /* ---- phase 5 · 5.9: the people pane — by presence (/api/v2/npcs), then one person's card (PCARD) ---- */
  let npcs = null, npcPick = null;
  async function refreshNpc() {
    try {
      const r = await fetch('/api/v2/npcs?view=' + view, { cache: 'no-store' });
      npcs = await r.json();
    } catch (e) { console.warn('[pcpanel] people load failed', e); npcs = { ok: false }; }
    if (npcPick && npcs.ok && !npcs.people[npcPick]) npcPick = null;
    if (pane === 'npc' && npcPick) { paintNav(); await loadCard(npcPick); return; }
    if (pane === 'npc') paintNpc(); else paintNav();
  }
  // AFFAIR 12-30 · the heart: this person begins something with someone else while the PC is away → the player is told
  function heart(id, p) {
    if (typeof p.mark !== 'boolean') return '';
    const say = I18N.t(p.mark ? 'play.affair_on' : 'play.affair_off', { name: p.name });
    return '<button type="button" class="npg-heart" data-heart="' + esc(id) + '" aria-pressed="' + p.mark + '" title="' + esc(say) + '" aria-label="' + esc(say) + '">' +
      (p.mark ? '💗' : '♡') + '</button>';
  }
  async function toggleHeart(b) {
    const id = b.dataset.heart, p = npcs && npcs.people && npcs.people[id];
    if (!p || b.disabled) return;
    b.disabled = true;
    try {
      const r = await (await fetch('/api/v2/npc_mark', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id, on: !p.mark }) })).json();
      if (typeof r.on === 'boolean') p.mark = r.on;
    } catch (e) { console.warn('[pcpanel] mark failed', e); }
    if (pane === 'npc' && !npcPick) { paintNpc(); body.querySelector('[data-heart="' + CSS.escape(id) + '"]')?.focus({ preventScroll: true }); }
  }
  function paintNpc() {
    paintNav();
    turnEl.textContent = '';
    if (npcPick) {
      if (card && card.who === npcPick) { titleEl.textContent = card.sh.name; paintCard(); }
      else { titleEl.textContent = ((npcs && npcs.people && npcs.people[npcPick]) || {}).name || ''; body.innerHTML = '<div class="nd-empty">…</div>'; }
      return;
    }
    titleEl.textContent = I18N.t('play.v2_npc_title');
    body.dataset.cardWho = '';
    if (!npcs) { body.innerHTML = '<div class="nd-empty">…</div>'; return; }
    if (!npcs.ok) { body.innerHTML = '<div class="nd-empty">' + esc(I18N.t('play.pc_failed')) + '</div>'; return; }
    // Q6 · everyone as small cards (the card's circle · name · tags · role), in the groups by presence
    const h = [];
    for (const g of npcs.groups) {
      if (!g.ids.length) continue;
      h.push('<section class="npg sb-chsec" data-g="' + esc(g.key) + '"><h2>' + esc(I18N.t('play.npc_g_' + g.key)) + '<span class="n">' + g.ids.length + '</span></h2><ul class="pcd-people">' + g.ids.map(id => {
        const p = npcs.people[id];
        return '<li><button type="button" class="npg-row pcd-mini" data-npc="' + esc(id) + '"><span class="sb-av" aria-hidden="true">' +
          esc(PPCard.initial({ name: p.name, head: { alias: p.alias || '' } })) + '</span><span class="pcd-mt"><b>' + esc(p.name) + '</b>' +
          '<span class="sb-meta">' + (p.stranger ? '<span class="sb-chip warn">' + esc(I18N.t('pcard.stranger')) + '</span>' : '') +
          (p.tier ? '<span class="sb-chip">' + esc(I18N.t('wm2.npc_g_' + p.tier) !== 'wm2.npc_g_' + p.tier ? I18N.t('wm2.npc_g_' + p.tier) : p.tier) + '</span>' : '') + '</span>' +
          '<small>' + esc([p.role, (p.look || []).join(' · ')].filter(Boolean).join(' · ')) + '</small></span></button>' + heart(id, p) + '</li>';
      }).join('') + '</ul></section>');
    }
    body.innerHTML = h.length ? h.join('') : '<div class="nd-empty">' + esc(I18N.t('play.npc_none')) + '</div>';
  }

  function init() {
    drawer = $('#v2-drawer'); body = $('#v2d-body'); titleEl = $('#v2d-title'); turnEl = $('#v2d-turn');
    nav = $('#v2d-nav');
    if (!drawer) return;
    // PWIN · as the story book: a click outside the window or Esc closes it (not while the 🔬 sheet dialog is up —
    // that one is the top layer and closes first)
    drawer.addEventListener('mousedown', (e) => { if (e.target === drawer) setPane(null); });
    document.addEventListener('keydown', (e) => {
      if (!pane || document.querySelector('dialog[open]')) return;
      if (e.key === 'Escape') { e.preventDefault(); setPane(null); return; }
      if (e.key !== 'Tab') return;
      const controls = [...drawer.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), a[href], summary, [tabindex="0"]')]
        .filter((el) => el.tabIndex >= 0 && el.getClientRects().length);
      const first = controls[0], last = controls[controls.length - 1];
      const active = document.activeElement;
      if (!drawer.contains(active) || (e.shiftKey ? active === first : active === last)) {
        e.preventDefault();
        (e.shiftKey ? last : first).focus();
      }
    });
    nav.addEventListener('click', (e) => {
      const b = e.target.closest('[data-pw]');
      if (!b) return;
      const i = b.dataset.pw.indexOf(':');
      openAt(i < 0 ? b.dataset.pw : b.dataset.pw.slice(0, i), i < 0 ? null : b.dataset.pw.slice(i + 1));
    });
    $('#pc-tab').addEventListener('click', () => toggle('pc'));
    $('#world-tab').addEventListener('click', () => toggle('world'));
    // FB9-6 (12-10) · the 📍 pill opens the map, re-centred on where the PC stands (the player could not find the map)
    const here = $('#v2-here');
    if (here) here.addEventListener('click', () => { if (!enabled) return; PPWorldMap.reset(); openAt('world', 'map'); });
    // #npc-tab belongs to npcpanel.js; on a v2 save it is ours. Caught on the way DOWN (capture) so the
    // cast drawer's own listener on the button never runs — otherwise it would open an empty cast beside us.
    document.addEventListener('click', (e) => {
      if (!v2 || !e.target.closest('#npc-tab')) return;
      e.stopImmediatePropagation(); e.stopPropagation(); e.preventDefault();
      toggle('npc');
    }, true);
    $('#v2d-close').addEventListener('click', () => setPane(null));
    $('#v2d-reload').addEventListener('click', () => (pane === 'npc' ? refreshNpc() : pane === 'world' ? refreshWorld() : refresh(true)));
    wtab = ['map', 'clock', 'plot', 'news'].includes(read(K_WTAB, 'map')) ? read(K_WTAB, 'map') : 'map';
    body.addEventListener('click', (e) => {
      const wt = e.target.closest('[data-wtab]');
      if (wt) {
        wtab = wt.dataset.wtab; write(K_WTAB, wtab); paintWorld();
        nav.querySelector('[aria-current]')?.focus();
        return;
      }
      if (pane === 'world' && world && PPWorldMap.onClick(e, $('#wm-pane'), world)) return;
      const hb = e.target.closest('[data-heart]');
      if (hb) { toggleHeart(hb); return; }
      const row = e.target.closest('.npg-row[data-npc]');
      if (row) {
        npcPick = row.dataset.npc; card = null;
        paintNpc(); refreshNpc(); body.scrollTop = 0;
        body.focus({ preventScroll: true });
        return;
      }
      if (e.target.closest('#npf-back')) {
        npcPick = null; paintNpc(); body.scrollTop = 0;
        body.focus({ preventScroll: true });
        return;
      }
      const deep = e.target.closest('[data-sheet]');
      if (deep) PPSheet.open(deep.dataset.sheet, { raw: true });
      // the card's own clicks (the figure · the wound list · the jumps · a gap's button) are personcard.js's
    });
  }

  // Called by play.js once it knows the engine: v2 shows the three buttons; the story must have begun
  // for there to be a body worth showing (the ▶ gate hides every handle, same as the cast drawer's).
  function start(isV2, storyStarted) {
    v2 = !!isV2;
    if (v2) paintRail();                           // the 👥 button's name is ours on a v2 save, before any answer
    try { PPV2Clock.start(v2, { onPill: () => { if (!enabled) return false; openAt('world', 'clock'); return true; } }); PPV2Clock.onData(() => { if (pane === 'world' && wtab !== 'map') paintWorld(); }); } catch (e) { /* no clock on this page */ }
    document.body.classList.toggle('v2-play', v2);
    $('#npc-tab').setAttribute('aria-controls', v2 ? 'v2-drawer' : 'npc-drawer');
    $('#pc-tab').hidden = !v2;
    $('#world-tab').hidden = !v2;
    setEnabled(storyStarted);
  }
  function setEnabled(on) {
    enabled = !!on && v2;
    if (window.PPQuest) PPQuest.setEnabled(enabled);   // QUEST Q2 · the left jobs panel lives by the same gate
    if (!enabled && pane) setPane(null, false);   // a gate closing is not the viewer's choice — keep what they had
    // 7.1 brought the last pane back on a reload — PWIN: a window over the story does not open by itself (see the top)
    if (enabled) refresh();
    if (enabled && pane === 'world') refreshWorld();
  }

  init();
  return { start, setEnabled, refresh, sawNews, openAt, isV2: () => v2, isOpen: () => !!pane, pane: () => pane, name: () => (data && data.name) || '' };
})();
