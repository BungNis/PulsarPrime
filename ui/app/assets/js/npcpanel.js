/* ===== PulsarPrime — Play cast drawer (PPNpcPanel) =====
   The story's characters, beside the story. Until now the cast's engine state was visible only in
   Edit → Character, which means leaving the scene to ask "does she still trust me?" — so the drawer
   lives in Play, opens from a tab on the right edge, and narrows the chat rather than covering it.

   Two views, and the difference is a SERVER one, not a CSS one (see /api/npcs `view`):
     player (default) — what the reader has actually met. Interior values never reach this page.
     author           — the whole engine state: private goal/plan/todo and desire/fear/resentment.
   The eye button flips between them, which is why flipping refetches instead of re-rendering: the
   player payload does not contain the spoilers to reveal.

   Refresh is event-driven, not polled: play.js calls refresh() when a turn settles, on undo, and
   when the story begins. A drawer nobody opened never fetches at all. */
window.PPNpcPanel = (function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);

  const K_OPEN = 'pp.npcdrawer';   // remembered next to pp.theme — a reader who plays with the cast
  const K_VIEW = 'pp.npcview';     // open wants it open again tomorrow
  // Below this width the push layout would leave too little room to read, so the drawer floats over
  // the story instead (see app.css). Click-away closes ONLY in that mode: an overlay is modal, a
  // panel that pushes is furniture, and closing furniture because someone clicked the text is wrong.
  const OVERLAY = window.matchMedia('(max-width: 900px)');

  let drawer, tab, list, eye, turnEl, whenEl, clocksEl, topTabsEl;
  /* แท็บระดับลิ้นชัก: 'cast' = กองคน · 'clocks' = ทุกอย่างที่นับถอยหลัง (2026-09-04-drawer)
     ⚠️ อย่าสับสนกับ `castTab` ('here'/'away') ซึ่งเป็นตัวกรอง *ภายใน* กองคน — คนละชั้นกัน
     ไม่จำลงดิสก์ ด้วยเหตุผลเดียวกับ `castTab`: มันคือที่ที่สายตาอยู่ ไม่ใช่ค่าที่ผู้ใช้ตั้ง */
  let drawerTab = 'cast';
  let sheet, sheetName, sheetBody, sheetBack;
  let open = false, view = 'player', enabled = false, loading = false, loaded = false;
  let lastTurn = null;   // the turn the painted panel is describing — shown, so staleness is visible
  let sheetId = null;    // which character is open, or null for the list

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function read(k, d) { try { return localStorage.getItem(k) || d; } catch (e) { return d; } }
  function write(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

  /* คำสถานะของเครื่อง → คำที่คนอ่านออก, โดยไม่ทิ้งคำที่โมเดลอ่าน (2026-09-04-drawer).
     เจ้านายเห็นของจริงบนจอ — `wary` `indifferent` `amiable` `platonic` โผล่เป็นอังกฤษกลางจอไทย —
     แล้วเคาะว่า "แปลที่จอ เครื่องคงอังกฤษ" · กติกาเดิมตรงนี้คือ *ห้ามแปล* เพราะกลัวได้ชื่อชุดที่สอง
     ของสถานะเดียวกัน (คอมเมนต์เดิมยังอยู่ครบใน sheetSpecial ข้างล่าง อ่านได้)

     🔑 ความกลัวเดิมยังถูก จึงไม่ *แทนที่* คำของเครื่อง แต่ **แสดงคู่กัน**: ไทยคือคำที่อ่าน อังกฤษ
        ห้อยเป็นวงเล็บจาง ๆ ⇒ เจ้านายอ่านออก และยังชี้ได้ว่าคำไหนคือคำที่โมเดลได้รับ ตัวต่อตัว
        (ภาษาอังกฤษ: คำแปลกับคำเครื่องเป็นคำเดียวกัน ⇒ ตัดวงเล็บทิ้ง ไม่พิมพ์ซ้ำ)

     🩸 กับดักที่ต้องมีตัวห่อ ไม่ใช่เรียก I18N.t() ตรง ๆ: `t()` **คืนคีย์เปล่า ๆ กลับมาเมื่อไม่มีคำแปล**
        (i18n.js: `if (s == null) return key;`) ⇒ ลืมคำเดียวใน 66 คำ จอจะพิมพ์ `play.status_wary`
        ซึ่ง *แย่กว่าบั๊กเดิม* · ที่นี่จึงถอยไปที่คำดิบเสมอ และมีเทสห้ามพบสตริง `play.status_`
        บนจอ + สคริปต์ `tests/drawer/statuswords.py` ที่เทียบตารางของเครื่องกับคีย์ทั้งสองภาษา */
  /* ชื่อที่จะพิมพ์ให้ผู้อ่านเห็น. ในมุมมองผู้เล่น เซิร์ฟเวอร์ *ไม่ส่งชื่อ* ของคนที่เรื่องยังไม่แนะนำ
     ⇒ descriptor คือชื่อของเขาจริง ๆ ตรงนั้น ("ช่างเทคนิคเสื้อกาวน์เทา") ไม่ใช่ของสำรอง
     🩸 ที่พึ่งสุดท้ายเดิมคือ `npc_id` ซึ่งเป็น **slug ดิบ** ที่เครื่องปั้นจากชื่อ (`_safe_name`) —
        การ์ดของคนที่ยังไม่ถูกแนะนำ *และ* ไม่มี descriptor จะพิมพ์ `Chan_ExGirlfriend` ให้ผู้อ่าน
        แคบ แต่เกิดได้จริง และเป็นตัวอักษรของเครื่องที่หลุดเข้าไปในเรื่อง ⇒ ปิดด้วยคำที่อ่านออก */
  function displayName(n) {
    return n.name || n.descriptor || I18N.t('play.cast_unnamed');
  }

  /* `relation` — ความสัมพันธ์ในคำสองคำ. ⚠️ **ไม่ใช่ enum** และห้ามทำให้เป็น: มันคือข้อความอิสระที่
     โมเดลเขียนเองในภาษาของเรื่อง · วัดทั้งเครื่อง 30 แถว ได้ไทยล้วนเป็นส่วนใหญ่ (`ภรรยา`
     `เพื่อนสนิท` `คนแปลกหน้า` `ใกล้ชิดและผูกพัน`) ⇒ ของพวกนี้ต้องผ่านตรงไปเหมือน mood/descriptor
     ที่แปลได้มีแค่สองค่า คือ *ค่าตั้งต้นฝั่ง Python* ที่คืนมาตอนยังไม่มี Auditor เทิร์นไหนเขียนมันเลย
     — ซึ่งเป็นค่าที่โผล่จริงมากที่สุด (16 จาก 30 แถว) และเป็นตัวที่ทำให้จอไทยขึ้นคำว่า `neutral` */
  const REL_DEFAULTS = { neutral: 'play.rel_neutral', unknown: 'play.rel_unknown' };
  function relWord(r) {
    const raw = String(r == null ? '' : r).trim();
    const key = REL_DEFAULTS[raw.toLowerCase()];
    return esc(key ? I18N.t(key) : raw);
  }

  /* คำแปลที่ถอยไปข้อความสำรองได้ — `I18N.t()` คืน *คีย์เปล่า ๆ* เมื่อไม่มีคำแปล ⇒ ลืมเติมคำเดียว
     จอจะพิมพ์ `play.cast_dead` ให้ผู้อ่าน ซึ่งแย่กว่าไม่มีคำแปลเลย (บทเรียน 2026-09-04-drawer) */
  function tf(key, fallback) {
    const hit = I18N.t(key);
    return (hit === key || hit == null) ? fallback : hit;
  }

  function statusWord(prefix, w) {
    const raw = String(w == null ? '' : w);
    if (!raw) return '';
    const key = 'play.' + prefix + '_' + raw;
    const hit = I18N.t(key);
    if (hit === key) return esc(raw);                  // ยังไม่มีคำแปล — คำดิบ ไม่ใช่คีย์
    if (hit === raw) return esc(raw);                  // แปลแล้วได้คำเดิม (en) — ไม่ต้องมีวงเล็บ
    return esc(hit) + ' <span class="nsx-src">' + esc(raw) + '</span>';
  }

  /* ---- rendering ---- */

  // A 0-100 value as a bar. The number rides along only in author view: a reader is entitled to see
  // that trust is high, not to read the integer the engine is keeping.
  /* พารามิเตอร์ `authored` ต่อ **ท้ายสุด** โดยตั้งใจ — ผู้เรียกทุกรายส่งแบบ positional และ
     บทเรียน cardlane เขียนไว้ชัดว่า *เพิ่ม param กลาง signature = พังคนเรียก positional* */
  function bar(labelKey, val, cls, pct, authored) {
    const n = Math.max(0, Math.min(100, Number(val) || 0));
    /* `pct` is how much of the NEXT whole point this axis has already banked (v6 XP pools). Drawn
       as a sliver riding on top of the filled bar, author view only, and only when there is
       something banked — it is the one thing the old brake could never say. At 88 the honest
       reading used to be "nothing is happening and nothing will"; now it is "two thirds of the
       way to 89", and a reader can tell those apart at a glance. */
    const p = (view === 'author' && pct > 0) ? Math.max(0, Math.min(100, Number(pct))) : 0;
    return '<div class="nd-meter">' +
      '<span class="nd-mlabel" title="' + esc(I18N.t(labelKey)) +
        (authored ? ' · ' + esc(I18N.t('play.stat_authored_t')) : '') + '">' +
        esc(I18N.t(labelKey)) +
        (authored ? '<b class="nd-authored" aria-hidden="true">✎</b>' : '') + '</span>' +
      '<span class="nd-bar' + (cls ? ' ' + cls : '') + '"><i style="width:' + n + '%"></i>' +
      (p ? '<u class="nd-pool" style="left:' + n + '%;width:' + ((100 - n) * p / 100) +
           '%" title="' + esc(I18N.t('play.pool_next', { n: p })) + '"></u>' : '') +
      '</span>' +
      (view === 'author' ? '<span class="nd-mnum">' + n + '</span>' : '') +
      '</div>';
  }

  /* ป้ายซ้ายของแถวและของบาร์ถูกล็อกกว้าง 62px และ **ไม่มี nowrap** มาตลอด ⇒ คำที่ยาวกว่านั้น
     ตัดบรรทัดอยู่ในช่อง แล้วบาร์/ค่าของแถวนั้นเลื่อนลงไปไม่ตรงกับแถวอื่น (บั๊ก B4 · 2026-09-04)
     🧱 กำแพงอยู่ที่ CSS (`nowrap` + `ellipsis`) ตามบทเรียน storypanel — *ย่อคำแก้ได้แค่ครั้งนี้
        กำแพงแก้ครั้งหน้าด้วย* · และ `title` ตรงนี้คือคู่ของมัน: ถ้าโดนย่อ คำเต็มยังหยิบได้
        ⇒ ไม่ต้องเลือกระหว่าง "ตัดคำ" กับ "ขยายช่อง" — ไม่มีตัวอักษรไหนหายไปจากผู้อ่านทั้งสองทาง */
  function row(labelKey, valueHtml) {
    const lab = esc(I18N.t(labelKey));
    return '<div class="nd-row"><span class="nd-rlabel" title="' + lab + '">' + lab + '</span>' +
           '<span class="nd-rval">' + valueHtml + '</span></div>';
  }

  /* เส้นคั่นโซนในการ์ด — เส้นเดียว ไม่มีพื้นหลัง ไม่มีป้าย.
     หน้าแฟ้มมีระบบหัวข้ออยู่แล้ว (`sect()` + `.ns-block` กล่องมีขอบ) แต่**เอามาใช้กับการ์ดตรง ๆ
     ไม่ได้**: `.nd-card` มีขอบของตัวเองอยู่แล้ว ⇒ กล่องซ้อนกล่องบนของกว้าง 268px และป้ายตัวใหญ่
     กินความสูงมากกว่าที่มันซื้อ ในกลุ่มที่ยาวแค่ 3-4 แถว
     🧱 **เพดาน 2 เส้นต่อการ์ด** — ใส่เส้นให้ทุกกลุ่มแถว = ได้ความรกรูปใหม่ (เส้นเยอะแทนแถวเยอะ) */
  function divider() { return '<div class="nd-div"></div>'; }

  // A tracked count that only MEANS something once it leaves zero (mindbreak, resentment). The hot
  // colour is the whole signal, so spending it on a zero would flatten the one distinction the row
  // exists to make — the value is shown either way, dimmed until there is something to say.
  function warnNum(v) {
    const n = Number(v) || 0;
    return n ? '<b class="nd-warn">' + n + '</b>' : '<span class="ns-zero">0</span>';
  }

  // The private arc, author view only — same shape as the Edit roster so the two read alike.
  // P2 · the step being worked also carries its countdown (spent/total in-game minutes). A step
  // with no budget shows no clock — "never sized" is not "takes no time".
  function steps(n) {
    const spent = Math.max(0, Number(n.plan_spent) || 0);
    return '<div class="nd-steps">' + n.plan.map((s, i) => {
      const meta = (n.plan_meta || [])[i] || {};
      const isNow = i === n.plan_step;
      const cls  = isNow ? 'now' : (i < n.plan_step ? 'done' : '');
      const total = Number(meta.min) || 0;
      const clock = total
        ? '<span class="nd-stepclock">' + esc(isNow
            ? I18N.t('edit.step_clock', { spent: spent, total: total })
            : I18N.t('edit.step_clock_only', { total: total })) + '</span>'
        : '';
      const gate = (isNow && meta.waits_for)
        ? '<span class="nd-gate">⏳ ' + esc(meta.waits_for) + '</span>' : '';
      return '<div class="nd-step ' + cls + '">' + esc(s) + clock + gate + '</div>';
    }).join('') + '</div>';
  }

  // R1 · the trail a retired arc leaves, so a finished plan reads as finished instead of as a
  // panel that emptied itself.
  function planDone(n) {
    const rows = (n.plan_done || []).slice().reverse();
    if (!rows.length) return '';
    return '<div class="nd-plandone">' + rows.map(d => {
      const mark = d.why === 'finished' ? '✔' : '✖';
      const word = I18N.t(d.why === 'finished' ? 'edit.plan_done_finished' : 'edit.plan_done_gave_up');
      return '<div class="nd-pdrow"><span class="nd-pdmark">' + mark + '</span>' +
             esc((d.steps || []).join(' › ')) +
             '<span class="nd-pdwhen">' + esc(word) + '</span></div>';
    }).join('') + '</div>';
  }

  // In-game minutes → the phrase the reader sees. Rounded DOWN to match fmt_away on the server, so
  // the panel and the cue the Narrator was handed never disagree about how long someone has been out.
  function awayText(mins) {
    const m = Math.max(0, Number(mins) || 0);
    if (m < 60)   return I18N.t('play.away_m', { n: m });
    const h = Math.floor(m / 60);
    if (h < 24)   return I18N.t('play.away_h', { n: h });
    const d = Math.floor(h / 24), rh = h - d * 24;
    return rh ? I18N.t('play.away_dh', { d: d, h: rh }) : I18N.t('play.away_d', { n: d });
  }

  function card(n) {
    // Player view is handed no name for a character the story has not introduced, so the descriptor
    // IS the name here ("the technician in the grey coat") — not a fallback, the truth of the scene.
    const shown = displayName(n);
    const chips = [];
    // 🆕 การ์ดที่เรื่องเพิ่งพาเข้ามา — มาก่อน "ในฉาก" เพราะเป็นข่าวที่ผู้อ่านยังไม่รู้ ส่วน "ในฉาก"
    // เขาเห็นจากบทอยู่แล้ว. เซิร์ฟเวอร์เป็นคนตัดสินว่ายัง fresh ไหม (อนุมานจาก born_turn) และป้าย
    // หมดอายุเองใน CAST_FRESH_TURNS เทิร์น ⇒ ฝั่งจอไม่ต้องจำว่าเคยอ่านแล้วหรือยัง
    if (n.fresh) chips.push('<span class="nd-chip fresh">' + esc(I18N.t('play.cast_fresh')) + '</span>');
    // ⚰️ ตายแล้ว — ชิปนี้มาก่อนทุกอัน และเป็นอันเดียวที่ได้อยู่บนการ์ดแบบย่อข้างล่าง
    if (n.life === 'dead') chips.push('<span class="nd-chip dead">' + esc(tf('play.cast_dead', 'เสียชีวิตแล้ว')) + '</span>');
    else if (n.in_scene) chips.push('<span class="nd-chip live">' + esc(I18N.t('play.cast_here')) + '</span>');
    // The turn number stays the chip ONLY as the fallback it always was — for a save whose story
    // clock never recorded this character leaving. When the engine does know how long they have
    // been gone, that belongs to the labelled row below instead: shown in both places it is the
    // same value twice inside one small card, and a bare "6 h" chip does not say what it counts.
    else if (n.away_minutes == null && n.last_seen_turn)
      chips.push('<span class="nd-chip dim">T' + n.last_seen_turn + '</span>');
    if (view === 'author' && n.name && !n.name_known)
      chips.push('<span class="nd-chip dim">' + esc(I18N.t('edit.roster_unmet')) + '</span>');
    if (view === 'author' && n.blocked)
      chips.push('<span class="nd-chip">' + esc(I18N.t('edit.roster_blocked', { n: n.blocked })) + '</span>');

    // The card is the button (see .nd-card.open) — a separate "details" control would put a second
    // target inside something already the size of a target. role/tabindex rather than a real
    // <button> because the card carries block content that a button may not legally contain.
    let h = '<article class="nd-card open' + (n.in_scene ? ' here' : (n.recent ? '' : ' far')) +
            '" role="button" tabindex="0" data-npc="' + esc(n.npc_id) + '" title="' +
            esc(I18N.t('play.sheet_open', { name: shown })) + '">';
    h += '<div class="nd-top"><span class="nd-name">' + esc(shown) + '</span>' + chips.join('') + '</div>';
    if (n.name && n.descriptor) h += '<div class="nd-desc">' + esc(n.descriptor) + '</div>';
    if (n.relation) h += '<div class="nd-rel">' + relWord(n.relation) + '</div>';

    // ── ⚰️ ตายแล้ว = สาขาที่สาม ต้องมาก่อน "นอกฉาก" (deadstate 2026-09-05 · เจ้านายสั่ง) ─────────
    // *"ถ้าตัวละครนั้นตาย การ์ดตัวละครจะมีการแสดงแค่ข้อมูลตัวละครนั้น ไม่มีค่าสถานะอื่น"*
    // 🔑 มาก่อนสาขานอกฉากเพราะคนตาย **ไม่ใช่ทั้ง "อยู่ตรงนี้" และ "อยู่ที่อื่นกำลังทำอะไร"** — ถ้าปล่อย
    //    ให้ตกไปที่สาขานอกฉาก การ์ดจะขึ้น "อยู่ที่ …" กับ "กำลังทำ …" ของคนที่ไม่มีปัจจุบัน ซึ่งเป็น
    //    อาการเดียวกับที่เจ้านายรายงานเป๊ะ แค่ย้ายจากในบทมาอยู่บนจอ
    // ทุกแถวที่เหลือ (bar trust/affection · combo · arousal/ชุด/ท่าทาง · stage/consent · กำลังทำ)
    // ถูกข้ามพร้อมกันด้วย return เดียว — ไม่ใช่ไล่ซ่อนทีละแถว ซึ่งเป็นรูปที่ลืมได้เมื่อมีแถวใหม่
    if (n.life === 'dead') {
      if (n.life_note) h += row('play.cast_died_note', esc(n.life_note));
      else if (n.life_turn != null) h += row('play.cast_died_note', 'T' + n.life_turn);
      return h + '</article>';
    }
    // ── นอกฉาก = คนละหมวด ไม่ใช่การ์ดเดิมแบบจาง (เจ้านายเคาะ 2026-08-09) ─────────────────────────
    // Someone who is not here gets what a reader actually wants about an absent person — what they
    // are doing and how long they have been gone — and NOT the bars. The engine stops calculating
    // their state the moment they leave and settles it when they walk back in, so a trust bar drawn
    // here would be a number frozen at some earlier scene, painted with all the authority of a live
    // one. Mood is dropped for the same reason: it is the last mood anyone saw, not their mood now.
    if (!n.in_scene) {
      // WHERE first, because it is the question this pane's own name asks — "อยู่ที่อื่น" is only
      // half an answer without it. The engine has held the place since P5 and simply never sent it
      // (fixed 2026-08-30, /api/npcs): four characters in the live save were filed under Elsewhere
      // while the save knew ห้องครัว, ห้องนักบิน and ชั้นกลาง › โถงทางเดิน for them by name.
      if (n.where) h += row('play.cast_where', esc(n.where));
      // ใช้ตัววาดเดียวกับการ์ดในฉาก (2026-09-04-drawer) — เดิมสองฝั่งตอบคำถามเดียวกันคนละทาง:
      // นอกฉากอ่าน `todo_now` อย่างเดียว ในฉากกางแผน+todo ทั้งชุด ⇒ คนเดินออกจากห้อง แล้วบรรทัด
      // "กำลังทำอะไร" เปลี่ยนรูปทั้งที่เขาทำสิ่งเดิมอยู่
      const doingAway = nowDoing(n);
      if (doingAway) h += row('play.cast_doing', doingAway);
      if (n.away_minutes != null) h += row('play.cast_away', esc(awayText(n.away_minutes)));
      if (n.todo_done && n.todo_done.length)
        h += row('play.cast_did', '<span class="nd-sub">' + esc(n.todo_done.join(' · ')) + '</span>');
      // 🎛️ goal + แผนทั้งชุดย้ายไปแฟ้ม/แท็บเคาท์ดาวน์ พร้อมกับฝั่งในฉาก — การ์ดนอกฉากเคยเบากว่า
      //    การ์ดในฉากมากโดยตั้งใจ (เจ้านายเคาะ 2026-08-09) แล้วบล็อกแผนก็ค่อย ๆ ทำให้มันหนักกลับ
      // A card for someone the story has never had in a room has no place, no clock and no errand
      // to show — and rendered as a bare name it reads as a panel that failed rather than as an
      // honest "nothing has happened to them yet" (22 of the 32 offscreen cast on disk, measured
      // 2026-08-30). It also must not claim their state is FROZEN: nothing was ever running.
      h += '<div class="nd-sub nd-frozen">' +
           esc(I18N.t(n.unmet ? 'play.cast_unmet' : 'play.cast_frozen')) + '</div>';
      return h + '</article>';
    }

    if (n.mood) h += '<div class="nd-mood">' + esc(n.mood) + '</div>';

    /* ── โซนที่ 2 · สายสัมพันธ์ ────────────────────────────────────────────────────────────
       🎛️ 2026-09-04-drawer · การ์ดใบนี้เคยยาว **16-24 แถวเรียงแบน ๆ ไม่มีหัวข้อคั่นเลย** และ
          เจ้านายสั่งว่า "จัด UI ให้เป็นระเบียบ ไม่รกตาเกินไป" ⇒ เกณฑ์ตัด:
          *"รู้แล้วเปลี่ยนสิ่งที่จะพิมพ์เทิร์นหน้าไหม โดยไม่ต้องกดอะไรเลย"* — ใช่=การ์ด · ไม่=แฟ้ม
       🔑 **ไม่มีอะไรถูกลบ ทุกอย่างที่ย้ายออกมีบ้านอยู่แล้วในแฟ้ม** และผมไล่เช็คทีละตัวก่อนย้าย:
          desire/fear/resentment/compliance → `sheetState()` · goal/plan/todo → `sheetAgenda()` ·
          threads/encounters → `sheetBond()`
          🩸 ตอนไล่เช็คเจอว่า `plan_spent`/`plan_done` **ไม่เคยถูกส่งให้หน้าแฟ้มเลย** ทั้งที่
             `steps()` ตัวเดียวกันเป็นคนวาดทั้งสองที่ ⇒ ถ้าย้ายก่อนเติม เวลาที่ใช้ไปจะหายทั้งสองที่
             (เติมที่ `api_npc_sheet` แล้ว · พิสูจน์กับแผนจริงที่กำลังเดิน: spent=8 ตรงกับคำนวณมือ) */
    h += bar('play.cast_trust', n.trust) + bar('play.cast_affection', n.affection, 'warm');
    const hid = n.hidden;
    // คอมโบบรรทัดเดียว — และตอนนี้มันคือ *ทั้งหมด* ที่การ์ดพูดเรื่องชั้นใน. บาร์ desire/fear และ
    // แถว resentment/compliance ย้ายไปแฟ้มแล้ว: คอมโบถูกออกแบบมาเพื่อ "พูดแทน" ตัวพวกนั้นอยู่แล้ว
    // (STATUS_COMBOS — ค่าผสมแทนที่ชื่อรายแกน ไม่ใช่ต่อท้าย) ⇒ การ์ดบอก *ชนิด* ของสายสัมพันธ์
    // แฟ้มบอก *เครื่องมือวัด* ของมัน · ตัดไป 4 แถวจากทุกการ์ดในมุมมองผู้เขียน
    if (hid && hid.combo) h += '<div class="nd-combo">' + statusWord('combo', hid.combo) + '</div>';

    /* ── โซนที่ 3 · ร่างกาย + สิ่งที่พูดออกมาแล้ว ──────────────────────────────────────────
       เส้นคั่นใบแรกจากสองใบ. ⚠️ ใช้ `.nd-div` ไม่ใช่ `.ns-block` ของแฟ้ม — `.ns-block` เป็นกล่อง
       มีขอบ ซ้อนใน `.nd-card` ที่มีขอบอยู่แล้ว = ขอบซ้อนขอบบนของกว้าง 268px · ที่การ์ดต้องการคือ
       *การจัดกลุ่ม* ไม่ใช่ *ป้ายหัวข้อ* (ป้ายกินความสูงมากกว่าที่มันซื้อ ในของที่ยาวแค่ 3-4 แถว) */
    const b = n.body;
    const hasBody = b && (b.arousal || b.dress || b.outfit || b.removed_at || b.posture);
    const hasSaid = n.stage || n.consent || (n.boundaries && n.boundaries.length);
    if (hasBody || hasSaid) h += divider();
    if (b) {
      if (b.arousal)    h += bar('play.cast_arousal', b.arousal, 'warm');
      if (b.dress)      h += row('play.cast_dress', esc(b.dress));
      if (b.outfit)     h += outfitChips(b.outfit);
      if (b.removed_at) h += row('play.cast_removed', esc(b.removed_at));
      if (b.posture)    h += row('play.cast_posture', esc(b.posture));
    }
    // Visible in both views: what was said out loud and what has already happened between them.
    if (n.stage)   h += row('play.cast_stage', esc(n.stage));
    if (n.consent) h += row('play.cast_consent',
      '<b class="nd-warn">' + esc(n.consent) + '</b>' +
      (n.consent_note ? ' <span class="nd-sub">' + esc(n.consent_note) + '</span>' : ''));
    if (n.boundaries && n.boundaries.length)
      h += row('play.cast_boundaries', esc(n.boundaries.join(' · ')));

    /* ── โซนที่ 4 · ตอนนี้มือเขากำลังทำอะไร ─────────────────────────────────────────────
       สามบล็อก (goal + แผนทั้งชุด + todo ทั้งชุด) ยุบเหลือ **บรรทัดเดียว** — เพราะคำถามที่การ์ด
       ตอบคือ "ตอนนี้เขาทำอะไรอยู่" ไม่ใช่ "เขาวางแผนชีวิตไว้ยังไง" · ของเต็มอยู่ในแฟ้ม และตอนนี้
       ยังอยู่ในแท็บเคาท์ดาวน์ด้วย (P4) ซึ่งเป็นที่ที่ "อีกนานไหม" ควรอยู่จริง ๆ
       🔑 ใช้ `nowDoing()` ตัวเดียวกับที่การ์ด *นอกฉาก* ใช้ ⇒ คนที่อยู่ในฉากกับอยู่ห้องข้าง ๆ
          ถูกถามด้วยคำถามเดียวกันและตอบด้วยตัววาดเดียวกัน */
    const doing = nowDoing(n);
    if (doing) h += divider() + row('play.cast_doing', doing);
    return h + '</article>';
  }

  /* "ตอนนี้กำลังทำอะไร" — บรรทัดเดียว จากของที่การ์ดถืออยู่แล้ว ไม่ยิงอะไรเพิ่ม.
     ลำดับที่เชื่อ: ขั้นของแผนที่กำลังเดิน → งานใบแรกที่ยัง `doing` → `todo_now` ที่เซิร์ฟเวอร์คัดมา
     ⚠️ `todo_meta` มาเฉพาะมุมมองผู้เขียน ⇒ ผู้เล่นได้ `todo_now` ซึ่งเป็นของที่เขาควรเห็นอยู่แล้ว
     ⚠️ ห้ามเดาเอง: ถ้าไม่มีสักอย่าง คืนค่าว่าง แล้วการ์ดไม่มีแถวนี้ — ดีกว่าประโยคที่แต่งขึ้น */
  function nowDoing(n) {
    const plan = n.plan || [];
    if (plan.length) {
      const i = Math.max(0, Math.min(Number(n.plan_step) || 0, plan.length - 1));
      if (plan[i]) return esc(plan[i]);
    }
    const tm = (n.todo_meta || []).filter((t) => t && t.state === 'doing');
    if (tm.length) return esc(tm[0].text);
    if (n.todo_now) return esc(n.todo_now);
    const todo = n.todo || [];
    return todo.length ? esc(todo[0]) : '';
  }

  // Which clothing slots to draw, and in the order a person would describe them. Slots the outfit
  // does not use at all ("none") are dropped — an outfit with no hat should not advertise a hat.
  const SLOTS = ['head', 'top', 'top_under', 'bottom', 'bottom_under', 'feet'];

  function outfitChips(o) {
    const parts = SLOTS.filter((k) => o[k] && o[k] !== 'none').map((k) =>
      '<span class="nd-slot ' + esc(o[k]) + '">' + esc(I18N.t('play.slot_' + k)) +
      '<i>' + esc(I18N.t('play.dress_' + o[k])) + '</i></span>');
    return parts.length ? '<div class="nd-slots">' + parts.join('') + '</div>' : '';
  }

  // ⑨ ค่าสถานะร่างกาย (P4) ขึ้นจอเป็น "คำ" ไม่ใช่บาร์ — เจ้านายเคาะ 2026-08-23.
  //
  // 🔑 บาร์ผิดรูปกับลู่นี้สองข้อ. (๑) มิเตอร์สองกลุ่มวิ่งกลับทางกัน: satiety สูง = ดี แต่ bladder
  //     สูง = แย่ ⇒ บาร์เต็ม 96% ของ "กลั้นไม่อยู่แล้ว" จะอ่านออกมาว่าสบายมาก ซึ่งตรงข้ามความจริง.
  //     (๒) ทั้งลู่ตั้งอยู่บนกฎ "เงียบตอนปกติ" และบาร์เงียบไม่เป็น — บาร์ที่ว่างก็ยังกินที่ยืนและยัง
  //     ประกาศตัวเลขอยู่ดี ขณะที่ค่าปกติแปลว่าไม่มีอะไรจะพูด.
  //
  // เซิร์ฟเวอร์เป็นคนตัดสินว่าพูดไหม: need_label() คืน "" ทั้งแถบปกติ ⇒ _pc_card ไม่ส่งคีย์นั้นเลย.
  // ที่นี่จึงแค่วาดสิ่งที่มาถึง — ท่าเดียวกับที่การ์ดนี้ทำกับชั้น mature มาตลอด ("the server decides
  // that by sending them or not, not this file"). เทิร์นธรรมดา = ไม่มีแถวนี้บนการ์ดเลยสักบรรทัด.
  // bowel ถูกปลดระวาง 2026-08-23 (เจ้านาย: *"ทำให้การเล่นยุ่งยากไป"*) — เซิร์ฟเวอร์ไม่ส่งแกนนี้
  // มาแล้ว ไอคอนจึงเป็นของที่ไม่มีวันถูกเรียก. คงไว้โดยตั้งใจ: วันที่เปิดกลับ ฝั่งจอจะไม่ต้องแก้
  // อะไรเลยสักบรรทัด และตารางนี้ก็ยังอ่านคู่กับ NEED_TAGS_ALL ฝั่งเครื่องได้ครบทุกแกน
  const NEED_ICON = { food: '🍚', water: '💧', bladder: '🚽', bowel: '💩', pain: '🩹' };
  /* 📌 กลับคำ 2026-09-04-drawer — เจ้านาย: **"โชว์เสมอ แต่ยุบเป็นแถวเดียว"**
     ย่อหน้าข้างบนยังถูกทุกข้อเรื่อง *บาร์* (สองกลุ่มวิ่งกลับทางกัน · บาร์เงียบไม่เป็น) และเรื่อง
     *พรอมต์* (เงียบตอนปกติคือสิ่งที่ทำให้ลู่นี้จ่ายไหว) — ทั้งสองอย่างไม่ถูกแตะ
     ที่เปลี่ยนคือข้อสรุปที่ว่า "ฝั่งจอต้องเงียบตามพรอมต์" ⇒ **จอไม่ได้จ่ายค่าโทเคนกับใคร**
     ของจริงที่ทำให้กลับคำ: ตอนเจ้านายถาม PC มี อิ่ม 100 · ชุ่มคอ 97 · ปวดฉี่ 31 = เงียบทั้งแถว
     40 นาทีต่อมาเป็น อิ่ม 58 (เริ่มหิว) · ชุ่มคอ 29 (กระหาย) — **ทางลงทั้งเส้นไม่มีใครเห็น**
     🔑 เลขมาเสมอ · คำมาเมื่อออกจากแถบปกติ ⇒ ชิปที่ "มีคำ" ถูกเน้น ที่ "มีแต่เลข" จาง
        ⇒ *"จับอยู่แต่ไม่ขยับ"* กับ *"กำลังเกิด"* ยังแยกออกจากกันด้วยตา (บทเรียน statuspanel) */
  function needChips(pc) {
    const out = Object.entries(pc.needs || {});
    if (pc.pain) out.push(['pain', pc.pain]);       // ความเจ็บมาแยกคีย์ เพราะคำนวณสด ไม่ใช่มิเตอร์
    if (!out.length) return '';
    return '<div class="nd-needs">' + out.map(([axis, cell]) => {
      // เซิร์ฟเวอร์ส่ง {n, w} ตั้งแต่ 09-04 · ก่อนหน้านั้นส่ง code เปล่า ๆ เป็นสตริง
      // รับทั้งสองรูปเพราะแท็บที่ค้างเปิดไว้ข้ามการ restart จะยังถือ payload เก่าอยู่หนึ่งจังหวะ
      const w = (cell && typeof cell === 'object') ? String(cell.w || '') : String(cell || '');
      const n = (cell && typeof cell === 'object') ? cell.n : null;
      const label = esc(I18N.t('play.need_' + axis));
      const body  = w ? esc(I18N.t('play.need_' + w))
                      : (n == null ? '' : '<span class="nd-need-n">' + esc(String(n)) + '</span>');
      if (!body) return '';
      return '<span class="nd-need' + (w ? ' on' : '') + '" title="' + label +
             (n == null ? '' : ' · ' + esc(String(n))) + '">' +
             '<i>' + (NEED_ICON[axis] || '') + '</i>' + body + '</span>';
    }).join('') + '</div>';
  }

  // ⑩ เมื่อไหร่ — วันที่/เวลาของโลก ปักไว้ใต้หัวลิ้นชัก (2026-08-23-whenbar).
  //
  // เจ้านายสั่ง: *"ถ้าวันในเกมเปลี่ยน บนหน้าจอต้องเปลี่ยนไปตามเหมือนกันอย่างแม่นยำ รวมถึงเวลาด้วย
  // ต้องแม่นยำฉันจะได้จับได้"* ⇒ ทั้งแถบนี้ไม่มีการคำนวณเลยสักบรรทัด. วันที่ เวลา และเลขวัน มาถึง
  // เป็นสตริงที่เรนเดอร์เสร็จแล้วจาก world_time_parts() ตัวเดียวกับที่ประกอบแถบ [T:] ให้ผู้เล่า
  // ⇒ สิ่งที่เจ้านายอ่านบนจอ คือสตริงเดียวกับที่โมเดลอ่าน ไม่ใช่สำเนาของมัน. ห้ามใส่ Date() หรือ
  // การบวกลบเวลาใด ๆ ที่นี่ — นาทีที่ไฟล์นี้คิดเองได้ คือนาทีที่จอกับเครื่องเถียงกันได้.
  //
  // มากับ payload ก้อนเดียวกับการ์ดตัวละคร (ดู _when_card) และ `d.turn` ที่โชว์ข้าง ๆ ก็มาจาก
  // คำตอบเดียวกัน ⇒ "เวลานี้เป็นของเทิร์นไหน" ตอบได้ด้วยการมอง ไม่ใช่ด้วยการเดา.
  /* เลข "คนใหม่" บนปุ่มเปิดลิ้นชัก.
     ปุ่มนี้อยู่บนจอเล่นตลอดเวลา จึงเป็นที่เดียวที่บอกข่าวได้โดยไม่บังคับให้เปิดอะไรก่อน.
     สร้าง element ตอนต้องใช้ครั้งแรกแทนที่จะฝังไว้ใน play.html เพราะมันเป็น *สถานะ* ไม่ใช่โครง
     — และ applyDOM ของ i18n ไม่ต้องรู้จักมันเลย (ปุ่มนี้ title/aria เป็นของ npcpanel.js อยู่แล้ว). */
  function paintNewBadge(n) {
    if (!tab) return;
    let b = tab.querySelector('.npc-tab-new');
    if (!n) { if (b) b.remove(); return; }
    if (!b) {
      b = document.createElement('span');
      b.className = 'npc-tab-new';
      tab.appendChild(b);
    }
    b.textContent = n > 9 ? '9+' : String(n);
    // ผู้ใช้ที่ใช้ screen reader ต้องได้ข่าวเดียวกัน ไม่ใช่เห็นแค่ตัวเลขลอย ๆ
    b.setAttribute('aria-label', I18N.t('play.cast_fresh_n', { n: n }));
  }

  function paintWhen(w) {
    if (!whenEl) return;
    // ⚠️ `undefined` ไม่ใช่ "ไม่มีเวลา" — มันแปลว่าคำตอบนี้ไม่ได้พูดเรื่องเวลา (เช่นตอนโหลดพลาด).
    //    ทิ้งแถบเดิมไว้ดีกว่าล้างให้ว่าง — บทเรียนเดียวกับ paintUpcoming ที่แถวหายตอนคนกำลังดูอยู่.
    if (!w || typeof w !== 'object') return;
    const bits = [];
    // วันที่มาเฉพาะเมื่อฝั่งเซิร์ฟเวอร์ตัดสินว่าคนดูคนนี้เห็นได้ (author เห็นเสมอ · player เห็นเมื่อ
    // ผู้เล่าพูดได้) ⇒ ที่นี่แค่วาดสิ่งที่มาถึง ไม่ต้องรู้กติกา — ท่าเดียวกับที่การ์ดทำกับชั้น mature
    if (w.date) {
      bits.push('<span class="nd-when-i" title="' + esc(I18N.t('play.when_date')) + '">' +
                '<i>📅</i>' + esc(w.date) + '</span>');
    }
    if (w.time) {
      bits.push('<span class="nd-when-i" title="' + esc(I18N.t('play.when_time')) + '">' +
                '<i>🕐</i>' + esc(w.time) + '</span>');
    }
    // เลขวันเดินอยู่แม้โลกไม่มีปฏิทิน และเป็นหน่วยเดียวที่อีเวนต์นับ (days_only) ⇒ อยู่บนแถบเสมอ
    if (w.day != null) {
      bits.push('<span class="nd-when-i dim" title="' + esc(I18N.t('play.when_day_t')) + '">' +
                esc(I18N.t('play.when_day').replace('{n}', String(w.day))) + '</span>');
    }
    whenEl.innerHTML = bits.join('');
    whenEl.hidden = !bits.length;      // แถบเวลาที่ว่างเปล่า = แถบที่กำลังบอกเวลาผิด
  }

  // The player's own character. No player/author split — nobody hides from themselves. Clothing and
  // posture ride in every campaign (they are continuity the reader watched happen); only the meter
  // rows wait on the mature layer, and the server decides that by sending them or not, not this file.
  function pcCard(pc) {
    if (!pc || (!pc.name && pc.hp == null)) return '';
    let h = '<div class="nd-sect">' + esc(I18N.t('play.cast_you')) + '</div>';
    h += '<article class="nd-card pc">';
    h += '<div class="nd-top"><span class="nd-name">' + esc(pc.name || I18N.t('play.cast_you')) + '</span>' +
         (pc.posture ? '<span class="nd-chip dim">' + esc(pc.posture) + '</span>' : '') + '</div>';
    if (pc.fx) h += '<div class="nd-mood">' + esc(pc.fx) + '</div>';
    h += bar('play.cast_hp', pc.hp) + bar('play.cast_stamina', pc.stamina, 'warm') +
         bar('play.cast_mental', pc.mental, 'cold');
    if (pc.arousal) h += bar('play.cast_arousal', pc.arousal, 'warm');   // runs in every campaign
    h += needChips(pc);                        // โชว์เสมอตั้งแต่ 09-04 — ดู needChips
    if (pc.mood)   h += row('play.cast_mood', esc(pc.mood));
    // เส้นคั่นใบเดียวของการ์ด PC: ค่าชีวิต+ร่างกายที่กำลังเป็นอยู่ | สิ่งที่สวมและอยู่กับใคร
    const pcLook = pc.dress || pc.outfit || pc.removed_at || pc.grooming ||
                   (pc.position_with && pc.position_with.length);
    if (pcLook) h += divider();
    if (pc.dress)  h += row('play.cast_dress', esc(pc.dress));
    if (pc.outfit) h += outfitChips(pc.outfit);
    if (pc.removed_at)    h += row('play.cast_removed', esc(pc.removed_at));
    if (pc.position_with && pc.position_with.length)
      h += row('play.cast_position', esc(pc.position_with.join(' · ')));
    if (pc.grooming) h += row('play.cast_grooming', esc(pc.grooming));
    // The permanent, rise-only tracks are an engine readout rather than something the body is
    // doing right now — they belong with the rest of the author's instruments. (`deviancy` and
    // the trauma row were removed 2026-08-08 with the engine values behind them.)
    //
    // 🎛️ 2026-09-04-drawer · การ์ด PC เป็นการ์ดที่ **เห็นตลอดเวลาและกดเข้าไปไม่ได้** (PC ไม่มีแฟ้ม)
    //    ⇒ ท่า "ย้ายของลึกไปหลังคลิก" ที่ใช้กับ NPC ใช้กับใบนี้ไม่ได้เลย · สองบาร์นี้กับตัวเลือก
    //    น้ำเสียงเป็น *เครื่องมือของผู้เขียน* ไม่ใช่ของที่ร่างกายกำลังทำ จึงยุบไว้ในปุ่มกางแทน
    // ⛔ **นี่ไม่ใช่สวิตช์ฟีเจอร์** (กฎบ้าน: เลิกแถมสวิตช์เปิด/ปิดกับของใหม่) — ตัวควบคุมนี้ไม่มี
    //    ทางเลือกว่าจะมีหรือไม่มี มันมีเสมอ · สิ่งที่จำได้คือ "กางอยู่ไหม" ซึ่งเป็นสถานะของ*การมอง*
    //    และไม่ถูกเก็บลงดิสก์เลยสักไบต์ (ตัวแปรในหน่วยความจำ หายเมื่อรีเฟรช เหมือนแท็บในฉาก/นอกฉาก)
    const pcMore = pc.mature && view === 'author' && (pc.exp || pc.voice);
    if (pcMore) {
      h += divider() +
           '<button class="nd-more" id="nd-pc-more" aria-expanded="' + (pcOpen ? 'true' : 'false') +
           '" aria-controls="nd-pc-more-body">' +
           '<span>' + esc(I18N.t('play.pc_more')) + '</span>' +
           '<svg class="nd-more-chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
           'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
           '<path d="M6 9l6 6 6-6"/></svg></button>' +
           '<div class="nd-more-body" id="nd-pc-more-body"' + (pcOpen ? '' : ' hidden') + '>';
      if (pc.exp)
        h += bar('play.cast_exp_intimacy', pc.exp.intimacy, 'warm') +
             bar('play.cast_exp_exposure', pc.exp.exposure, 'warm');
    // เสียงประจำตัวของผู้เล่น (voxlane 2026-09-03) — ปุ่มชุดเดียวกับของ NPC ทุกประการ ต่างแค่
    // ปลายทางที่เขียน. อยู่บนการ์ดตรงนี้ ไม่ใช่ในแฟ้มที่กางออก เพราะ PC ไม่มีแฟ้มให้กาง.
    // 🩸 ต้องมาพร้อมกับ endpoint ในรอบเดียวกัน — บทเรียน voxtimbre: `POST .../timbre` เคยลงไป
    //    โดยไม่มีปุ่มไหนบนจอเรียกมันเลย ⇒ ฟีเจอร์ที่รายงานว่า "ลงครบ เทส 80 ข้อเขียว" ใช้ได้จริง
    //    11 จาก 46 ใบ และใบที่เจ้านายเล่นด้วยอยู่ในฝั่งที่ตกหล่นพอดี
      h += sheetTimbre({ npc_id: '', voice: pc.voice }, true);
      h += '</div>';
    }
    return h + '</article>';
  }

  // Which half of the cast the drawer is showing — เจ้านายเคาะ 2026-08-09: two panes the reader
  // switches between, not two headings stacked in one scroll. The distinction earns the control
  // because the two lists answer different questions and are read at different times: who is in
  // this scene is glanced at constantly mid-turn, while who is out there and what they are doing is
  // looked UP. Stacked, the second list pushes the first off screen the moment a cast grows.
  // Module-level so a repaint (every settled turn) does not throw the reader back to the first pane.
  let castTab = 'here';
  /* บล็อกเครื่องมือของผู้เขียนในการ์ด PC กางอยู่ไหม — **สถานะของการมอง ไม่ใช่การตั้งค่า**
     อยู่ระดับโมดูลด้วยเหตุผลเดียวกับ `castTab`: การ์ดถูกวาดใหม่ทุกเทิร์นที่จบ และการวาดใหม่
     ต้องไม่หุบสิ่งที่ผู้อ่านเพิ่งกางไว้ · ไม่ถูกเขียนลง localStorage โดยตั้งใจ (ไม่ใช่ค่าตั้งค่า) */
  let pcOpen = false;
  // The payload the drawer is currently showing, kept so switching panes repaints from what is
  // already in hand. Switching tabs is not new information and must not cost a request — the whole
  // cast is in this object either way, and a fetch would also make the panes disagree about which
  // turn they describe the moment one lands mid-switch.
  let lastData = null;

  function tabBar(nHere, nAway) {
    const btn = (id, key, n) =>
      '<button type="button" class="nd-tab' + (castTab === id ? ' on' : '') + '" data-tab="' + id +
      '" aria-selected="' + (castTab === id) + '">' + esc(I18N.t(key)) +
      '<span class="nd-tab-n">' + n + '</span></button>';
    // Counts live on the tabs on purpose: the pane you are NOT looking at still has to be able to
    // tell you it has someone in it, or an offscreen cast becomes invisible rather than tidy.
    return '<div class="nd-tabs" role="tablist">' +
           btn('here', 'play.cast_in_scene', nHere) + btn('away', 'play.cast_elsewhere', nAway) +
           '</div>';
  }

  /* แท็บบนสุดของลิ้นชัก + การสลับหน้า.
     `.nd-list` กับ `.nd-clocks` เป็น **พี่น้องที่สลับกันด้วย `hidden`** ไม่ใช่ซ้อนกัน — และ
     `.nd-sheet` (แฟ้มรายคน) ยังเลื่อนทับได้ทั้งคู่เหมือนเดิม ไม่ต้องรู้ว่าข้างล่างเป็นหน้าไหน
     ⚠️ กดเปิดแฟ้มจากแท็บนาฬิกาไม่ได้ในเฟสนี้ (แถวนาฬิกาไม่ใช่ปุ่ม) ⇒ ปุ่มย้อนกลับของแฟ้มพากลับ
        `.nd-list` เสมอตามพฤติกรรมเดิม ไม่มีทางค้างในสภาพที่ไม่มีหน้าไหนโผล่ */
  function paintTopTabs() {
    if (!topTabsEl) return;
    const mk = (id, key) =>
      '<button type="button" class="nd-toptab' + (drawerTab === id ? ' on' : '') +
      '" role="tab" data-pane="' + id + '" aria-selected="' + (drawerTab === id) + '">' +
      esc(I18N.t(key)) + '</button>';
    topTabsEl.innerHTML = mk('cast', 'play.tab_cast') + mk('clocks', 'play.tab_clocks');
  }

  function setDrawerTab(id) {
    drawerTab = id;
    paintTopTabs();
    if (list)     list.hidden     = (id !== 'cast');
    if (clocksEl) clocksEl.hidden = (id !== 'clocks');
    if (id === 'clocks') paintClocks();
  }

  function paint(d) {
    lastData = d;
    paintWhen(d.when);              // หัวลิ้นชักก่อน — มันอธิบายเทิร์นเดียวกับทุกอย่างใต้มัน
    paintTopTabs();
    // นาฬิกาอ่านจาก payload ก้อนเดียวกับกองคน ⇒ วาดใหม่พร้อมกันเสมอ ไม่มีทางที่สองหน้าจะอธิบาย
    // คนละเทิร์น (รอยเดิมของ `nd-when` ที่ตั้งใจให้มาในคำตอบใบเดียวกับการ์ดด้วยเหตุผลเดียวกัน)
    paintClocks();
    const npcs = d.npcs || [];
    // เลขบนปุ่มลิ้นชัก — ตัวเดียวในแอปที่บอก "มีของใหม่" โดย *ไม่ต้องเปิดลิ้นชักก่อน* ซึ่งคือ
    // สิ่งที่คำขอนี้ต้องการจริง ๆ. นับจากทั้งสองแท็บ เพราะคนใหม่จะอยู่ตรงนี้หรือที่อื่นก็ได้.
    paintNewBadge(npcs.filter((n) => n.fresh).length);
    const mine = pcCard(d.pc);
    if (!npcs.length) {
      list.innerHTML = mine + '<div class="nd-empty">' + esc(I18N.t('play.cast_empty')) + '</div>';
      return;
    }
    const here = npcs.filter((n) => n.in_scene);
    const away = npcs.filter((n) => !n.in_scene);
    // The PC card sits ABOVE the switcher rather than inside a pane: the player is the one person
    // who is never elsewhere, so filing them under a tab would raise a question that has no answer.
    const shown = castTab === 'away' ? away : here;
    list.innerHTML = mine + tabBar(here.length, away.length) +
      (shown.length ? shown.map((n) => card(n)).join('')
                    : '<div class="nd-empty">' +
                      esc(I18N.t(castTab === 'away' ? 'play.cast_none_away' : 'play.cast_none_here')) +
                      '</div>');
  }

  /* ---- one character, opened up ----
     Everything below renders what /api/npcs/<id> chose to send. The two gates live on the SERVER
     (the player view never receives the interior; the mature half exists only where the campaign
     turned it on), so this file has no business asking "should I show this" — a key that arrived
     is a key that may be drawn. That is the same rule the drawer already follows, and the reason
     flipping the eye refetches rather than re-renders. */

  function sect(labelKey) {
    return '<div class="ns-sect">' + esc(I18N.t(labelKey)) + '</div>';
  }
  function field(labelKey, val) {
    if (!val && val !== 0) return '';
    return '<div class="ns-field"><div class="ns-flabel">' + esc(I18N.t(labelKey)) + '</div>' +
           '<div class="ns-fval">' + esc(val) + '</div></div>';
  }
  function block(inner) {
    return inner ? '<div class="ns-block">' + inner + '</div>' : '';
  }
  function bullets(items) {
    return '<ul class="ns-list">' + items.map((x) => '<li>' + x + '</li>').join('') + '</ul>';
  }
  // A block built from {key: label} pairs, skipping whatever the server left out.
  function fields(obj, map) {
    const parts = Object.keys(map).map((k) => field(map[k], obj[k])).filter(Boolean);
    return parts.length ? block(parts.join('')) : '';
  }

  /* 🔐 ประตูที่ผู้เขียนตั้งเอง (gates) — 2026-09-04-drawer.
     `gates` ถูกส่งมากับ payload ของแฟ้ม **ทุกครั้ง** ตั้งแต่ statskill เฟส B แต่ **ไม่มีบรรทัดไหน
     ในไฟล์นี้อ่านมันเลย** ⇒ ผู้เขียนตั้งเงื่อนไขว่า "ความชอบจะขยับได้ก็ต่อเมื่อ …" แล้วไม่มีที่ไหน
     บนจอเล่นบอกได้เลยว่าประตูนั้นยังปิดอยู่ไหม — ต้องกลับไปเปิดแผงวิงแมนดูเอง
     ของจริงในเซฟวันนี้: `{"liking":{"locked":true,"unlock":"ความสัมผัสทางเพศครั้งแรกเกิดขึ้น"}}`
     🔒 **อ่านอย่างเดียว** — ลิ้นชักนี้ไม่เคยเขียนอะไรนอกจากน้ำเสียง และไม่ควรเริ่มตอนนี้:
        ที่ตั้งค่าคือแผงวิงแมน ซึ่งเป็นที่ที่ผู้เขียนตั้งใจไปตั้ง ไม่ใช่ที่ที่เขากำลังอ่านเรื่องอยู่ */
  function sheetGates(n) {
    const g = n.gates;
    if (!g || typeof g !== 'object') return '';
    const rows = Object.keys(g).map((axis) => {
      const d = g[axis] || {};
      const label = I18N.t('play.cast_' + axis);
      // ป้ายสถานะมาก่อนชื่อแกน เพราะคำถามคือ "ตัวไหนล็อกอยู่" ไม่ใช่ "แกนนี้ชื่ออะไร"
      const state = d.locked ? '<b class="nd-warn">' + esc(I18N.t('play.gate_locked')) + '</b>'
                             : '<span class="nd-sub">' + esc(I18N.t('play.gate_open')) + '</span>';
      let body = '<div class="ns-fval">' + state + ' · ' + esc(label) + '</div>';
      if (d.unlock) body += '<div class="ns-meta">' +
        esc(I18N.t('play.gate_unlock', { cond: d.unlock })) + '</div>';
      const conds = [].concat(
        (d.plus  || []).map((c) => '<span class="nd-sub">+</span> ' + esc(c)),
        (d.minus || []).map((c) => '<span class="nd-sub">−</span> ' + esc(c)));
      if (conds.length) body += bullets(conds);
      return '<div class="ns-field">' + body + '</div>';
    }).filter(Boolean);
    return rows.length ? sect('play.sheet_gates') + block(rows.join('')) : '';
  }

  /* 🗓️ ตารางกิจวัตร — 2026-09-04-drawer. เครื่องถือไว้ครบทุกใบตั้งแต่ P5 (`apply_routine`) และ
     แจกให้ผู้เล่าทุกเทิร์น แต่ **ไม่เคยถูกส่งมาที่จอเลยสักครั้ง** (เพิ่งเติมที่ `api_npc_sheet`)
     ⇒ รอย "กลไกครบ ไม่มีตัวป้อน" ในรูปที่ตรงที่สุด: ไม่มีใครส่ง จอจึงไม่มีอะไรให้วาด
     🔑 อยู่ใน *แฟ้ม* ไม่ใช่บนการ์ด — เป็นของที่เปิดดูเมื่อสงสัยว่า "ปกติเวลานี้เขาทำอะไร"
        ส่วนคำถาม "ตอนนี้เขาทำอะไร" การ์ดตอบด้วย `nowDoing()` อยู่แล้ว */
  const DAYPARTS = ['dawn', 'morning', 'noon', 'afternoon', 'evening', 'night'];
  function sheetRoutine(n) {
    const r = n.routine;
    if (!r || typeof r !== 'object') return '';
    const by = r.by_part || {};
    let inner = DAYPARTS.filter((k) => by[k])
      .map((k) => row('play.part_' + k, esc(by[k]))).join('');
    // ตื่น/นอน เป็นของคนละชนิดกับช่วงงาน — เป็นขอบของวัน ไม่ใช่ช่องในวัน จึงแยกบรรทัด
    const edge = [];
    if (r.wake)  edge.push(I18N.t('play.routine_wake',  { part: I18N.t('play.part_' + r.wake) }));
    if (r.sleep) edge.push(I18N.t('play.routine_sleep', { part: I18N.t('play.part_' + r.sleep) }));
    if (edge.length) inner += '<div class="ns-meta">' + esc(edge.join(' · ')) + '</div>';
    if (!inner) return '';
    // ผู้เขียนเขียนเอง กับ AI เดาให้ มีน้ำหนักต่างกันในสายตาคนอ่าน ⇒ บอก ไม่ใช่ให้เดา
    if (n.routine_src) inner += '<div class="ns-meta">' +
      esc(I18N.t(n.routine_src === 'author' ? 'play.routine_by_author' : 'play.routine_by_ai')) +
      '</div>';
    return sect('play.sheet_routine') + block(inner);
  }

  /* ══ ⏱️ แท็บ "นาฬิกา" — ทุกอย่างที่กำลังนับถอยหลัง แบ่งหมวด (2026-09-04-drawer) ══════════════

     🗣️ เจ้านายสั่ง: *"เอาเคาท์ดาวน์ทั้งหมดที่เรากำลังนับถอยหลังอยู่มาใส่ด้วย แล้วแบ่งหมวดให้อ่านง่าย
        เช่น เคาท์ดาวน์ปกติที่เกิดจากผู้เล่น กับเคาท์ดาวน์ MO ในโลกใหญ่ที่วางพลอตไว้"*
        (MO = Showrunner majors · เจ้านายยืนยันเอง)

     📊 ไล่ทั้งเครื่องแล้วมี **12 กลไก แต่ถึงจอแค่ 2** — และสองใบนั้นก็ไปโผล่ในแผงเรื่องราวที่ปุ่มล่าง
        ไม่ใช่ในลิ้นชักที่คนเปิดดูตอนอยากรู้ว่าใครทำอะไรอยู่

     🧭 **3 หมวด ไม่ใช่ 2** — เพราะ "แรงกดของ major" เป็นคะแนน 0-100 *ไม่ใช่หน่วยเวลา* ถ้าเอาไปกอง
        รวมกับบีตที่นับเป็นวัน มันจะถูกอ่านว่า "อีก 62 อะไรสักอย่าง" ⇒ แกนเรื่อง (วัน) กับ Showrunner
        (คะแนน) ต้องแยกหัวข้อกัน แม้เจ้านายจะพูดถึงสองกลุ่ม

     🔒 **หน่วยติดอยู่กับแถวทุกแถว ไม่ใช่หัวตาราง** — ลิ้นชักไม่มีคอลัมน์ตายตัวให้แขวนหัวตาราง และ
        ที่นี่มีสามหน่วยปนกัน: วัน · นาที · **เทิร์น** (คูลดาวน์การพบ ตัวเดียวในเครื่อง) · รอย
        `turns_left` ที่ถูกถอดจากช่องอีเวนต์ไปแล้วเมื่อ 08-23 คือรูปเดียวกับที่จะกลับมาถ้าไม่ติดหน่วย

     💰 **ไม่มี round trip ใหม่สักใบ** — ของทั้งสามหมวดถูกดึงเข้าหน้าอยู่แล้วทุกเทิร์นที่จบ:
        `/api/npcs` (ลิ้นชักดึงเอง) · `/api/campaigns/calendar` + `/api/campaigns/showrunner`
        (play.js ดึงให้แผงเรื่องราวอยู่แล้ว แล้วส่งต่อมาที่นี่) ⇒ แผงเรื่องราวกับแทบขวา
        **ไม่มีวันโชว์คนละเลข** เพราะอ่านคำตอบใบเดียวกัน ไม่ใช่ยิงคนละครั้ง */
  let calData = null, srData = null;

  function clockRow(what, when, note) {
    return '<div class="ndc-row"><span class="ndc-what">' + what + '</span>' +
           '<span class="ndc-when">' + when + '</span>' +
           (note ? '<span class="ndc-note">' + note + '</span>' : '') + '</div>';
  }
  // ประตูของขั้น/ของงาน — ไอคอนเดียวกับที่ `steps()` ใช้ เพราะเป็นแนวคิดเดียวกันเป๊ะ
  // (`waits_for` ของชั้นแผน = `blocked_by` ของชั้นงาน — เครื่องเขียนคอมเมนต์ไว้เองว่าเป็นรูปเดียวกัน)
  function gateNote(txt) {
    return txt ? '<span class="nd-gate" title="' + esc(I18N.t('play.step_waits', { c: txt })) +
                 '">⛓ ' + esc(txt) + '</span>' : '';
  }

  /* หมวด ① ของตัวละคร/ผู้เล่น — นาที (และเทิร์นหนึ่งใบ ที่ติดป้ายไว้ชัด) */
  function clocksCast(d) {
    const rows = [];
    if (d.enc_cooldown_left)                       // เทิร์น! ตัวเดียวในแท็บนี้ที่ไม่ใช่เวลาในเกม
      rows.push(clockRow(esc(I18N.t('play.clocks_enc')),
                         esc(I18N.t('play.clocks_turns', { n: d.enc_cooldown_left })), ''));
    (d.npcs || []).forEach((n) => {
      const who = esc(displayName(n));
      const plan = n.plan || [];
      if (plan.length) {
        const i = Math.max(0, Math.min(Number(n.plan_step) || 0, plan.length - 1));
        const m = (n.plan_meta || [])[i] || {};
        const total = Number(m.min) || 0;
        const spent = Number(n.plan_spent) || 0;
        rows.push(clockRow(
          who + ' <span class="ndc-sub">' + esc(plan[i]) + '</span>',
          // แผนเก่า 12 ใบไม่มีงบต่อขั้น (ตั้งใจ ไม่ใช่บั๊ก) ⇒ บอกเท่าที่รู้ ไม่เดาตัวหาร
          total ? esc(I18N.t('play.clocks_min_of', { a: spent, b: total }))
                : esc(I18N.t('play.clocks_min', { n: spent })),
          gateNote(m.waits_for) +
            '<span class="ndc-step">' + esc(I18N.t('play.clocks_step',
              { i: i + 1, n: plan.length })) + '</span>'));
      }
      (n.todo_meta || []).forEach((t) => {
        if (!t || t.state === 'drop') return;      // ใบที่ถูกทิ้งแล้วไม่ใช่เคาท์ดาวน์
        rows.push(clockRow(
          who + ' <span class="ndc-sub">' + esc(t.text) + '</span>',
          esc(I18N.t('play.clocks_min_of', { a: t.spent, b: t.total })),
          gateNote(t.blocked_by) +
            (t.state === 'hold' ? '<span class="ndc-hold">' +
              esc(I18N.t('play.clocks_hold')) + '</span>' : '')));
      });
      // นับ *ขึ้น* ไม่ใช่ลง — แต่เป็นนาฬิกาเรือนเดียวกันและเป็นคำถามที่คนเปิดแท็บนี้ถาม
      if (!n.in_scene && n.away_minutes != null)
        rows.push(clockRow(who, esc(awayText(n.away_minutes)),
                           '<span class="ndc-note-dim">' +
                           esc(I18N.t('play.clocks_away')) + '</span>'));
    });
    if (!rows.length) return sect('play.clocks_cast') + block(
      '<div class="ndc-empty">' + esc(I18N.t('play.clocks_cast_empty')) + '</div>');
    return sect('play.clocks_cast') + block(rows.join(''));
  }

  /* หมวด ② แกนเรื่อง — วัน. ยืม `days_left` ที่ `upcoming_events()` คิดมาแล้ว ไม่คิดวันเอง
     (กฎเดียวกับแถบ nd-when: เซิร์ฟเวอร์คิด จอจัดวาง) */
  function clocksWorld() {
    if (!calData) return '';                       // ยังไม่เคยได้คำตอบ ≠ ไม่มีอะไร
    const up = Array.isArray(calData.upcoming) ? calData.upcoming : [];
    if (!up.length) return sect('play.clocks_world') + block(
      '<div class="ndc-empty">' + esc(I18N.t('play.clocks_world_empty')) + '</div>');
    // ⏱️ ถ้อยคำมาจาก `PPUI.dueText` ใบเดียวกับที่แถบบนใช้ (2026-09-05-deadline) — สองแผงนี้
    //    อ่านคำตอบใบเดียวกันอยู่แล้ว (drawer 09-04) ตอนนี้ก็ *พูด* เหมือนกันด้วย
    return sect('play.clocks_world') + block(up.map((e) => clockRow(
      esc(e.text || e.id), esc(PPUI.dueText(e)), '')).join(''));
  }

  /* หมวด ③ MO — Showrunner. ⚠️ **ไม่ใช่หน่วยเวลา**: 0-100 คือแรงกด ไม่ใช่ระยะทาง
     🩸 ที่ว่างต้องอ่านว่า "ยังไม่มีอะไร" ไม่ใช่ "พัง" — และมีสองเหตุผลจริงที่ต่างกัน:
        ปิดอยู่ vs เปิดแล้วแต่ยังไม่เคยขยับ · วัดทั้งเครื่องแล้ว **ไม่มีแคมเปญไหนมี Pressure.json เลย
        สักใบ** = Showrunner ไม่เคยรันจริงบนเครื่องนี้ ⇒ ที่ว่างคือสภาพปกติ ไม่ใช่กรณีขอบ */
  function clocksSr() {
    if (!srData) return '';
    if (!srData.showrunner && !srData.forced)
      return sect('play.clocks_sr') + block(
        '<div class="ndc-empty">' + esc(I18N.t('play.clocks_sr_off')) + '</div>');
    const majors = Array.isArray(srData.majors) ? srData.majors : [];
    if (!majors.length) return sect('play.clocks_sr') + block(
      '<div class="ndc-empty">' + esc(I18N.t('play.clocks_sr_empty')) + '</div>');
    return sect('play.clocks_sr') + block(majors.map((m) => clockRow(
      esc(m.title || m.id),
      m.asleep ? '<span class="ndc-note-dim">' + esc(I18N.t('play.clocks_sr_asleep')) + '</span>'
               : esc(I18N.t('play.clocks_sr_pressure', { n: m.pressure })),
      '')).join(''));
  }

  function paintClocks() {
    if (!clocksEl) return;
    const d = lastData || {};
    clocksEl.innerHTML = clocksCast(d) + clocksWorld() + clocksSr();
  }

  function sheetIdentity(n) {
    let h = '';
    const id = n.identity || {};
    // The birthday arrives as data ({date, in_days}) rather than a sentence, so the wording lives
    // here with every other label. in_days is absent when only a birth YEAR was ever given.
    const bd = id.birthday || null;
    const bdText = !bd ? '' : (bd.in_days === undefined ? bd.date
      : bd.in_days === 0 ? bd.date + ' · ' + I18N.t('play.sheet_bday_today')
      : bd.date + ' · ' + I18N.t('play.sheet_bday_in', { days: bd.in_days }));
    const idBits = fields({
      role: id.role, age: id.age, birthday: bdText, origin: id.origin,
      aliases: (id.aliases || []).join(' · '),
    }, { role: 'play.sheet_role', age: 'play.sheet_age', birthday: 'play.sheet_bday',
         origin: 'play.sheet_origin', aliases: 'play.sheet_aliases' });
    if (idBits) h += sect('play.sheet_identity') + idBits;
    const app = fields(n.appearance || {}, { build: 'play.sheet_build',
      features: 'play.sheet_features', dress: 'play.sheet_dresscode' });
    if (app) h += sect('play.sheet_appearance') + app;
    // The voice section is the one that prints even when the sheet is silent about it, because the
    // timbre picker lives inside it and the characters that need it MOST are the ones whose sheet
    // says nothing about how they sound — gating the heading on `vox` would hide the control from
    // exactly them (11 of 46 profiles carry a timbre; the other 35 got skipped for having no
    // readable one, and a control they cannot reach is the same as no control).
    const voxRows = ['manner', 'verbal_tics', 'tone', 'register']
      .map((k) => field('play.sheet_' + k, (n.voice || {})[k])).filter(Boolean).join('');
    h += sect('play.sheet_voice') + block(voxRows + sheetTimbre(n));
    return h;
  }

  /* ---- เสียงประจำตัว — ช่องเดียวในแฟ้มนี้ที่แก้ได้จากหน้าจอ (timbreui 2026-08-15) ─────────────
     Every other row on this sheet REPORTS; this one writes. It has to exist because the two things
     that can set a timbre both miss the cast that is actually being played: the backfill script ran
     once and only fired on sheets that state a register in words, and the Auditor that can label one
     works in the character-BUILD tab, never during play. So a character created before today, or
     whose sheet describes bearing instead of sound ("เวลาโมโหเสียงเรียบ ๆ น่ากลัว"), had no path to
     a label at all — the whole voice layer stayed silent for them no matter how long the story ran.

     ⛔ Deliberately four buttons and no guesser. The engine refuses to infer a register from `tone`
     prose for a measured reason (5 of 13 filled `tone` fields actually describe sound; the rest
     describe manner), and a guesser here would launder that same invention through the UI instead.
     The person who knows is the author, so the control asks them and stores exactly what they say. */
  const TIMBRES = ['resonant', 'bright', 'reedy'];

  /* ⚰️ แถบสถานะชีวิต — ช่องที่สองในแฟ้มนี้ที่แก้ได้จากหน้าจอ (ช่องแรกคือน้ำเสียง)
     สามสภาพ ไม่ใช่สอง:
       ① ตายแล้ว        → บอกว่าตายเมื่อไหร่ + ปุ่มถอนคืน (ผู้เขียนเท่านั้น)
       ② มีข้อเสนอค้าง  → กล่อง "AI รายงานว่าตายที่เทิร์น N — ยืนยัน / ปฏิเสธ" (ผู้เขียนเท่านั้น)
       ③ ปกติ           → ปุ่มทำเครื่องหมายว่าเสียชีวิต (ผู้เขียนเท่านั้น)
     🔑 มุมมองผู้เล่นเห็นได้แค่ *ข้อเท็จจริง* ว่าเขาตาย — ไม่เห็นปุ่ม ไม่เห็นข้อเสนอที่ยังไม่ตัดสิน
        เพราะข้อเสนอเป็นกลไกหลังฉาก ไม่ใช่สิ่งที่เกิดในเรื่อง (เซิร์ฟเวอร์ก็ไม่ส่งมาให้อยู่แล้ว
        — สองชั้น เพราะชั้นเดียวคือชั้นที่ลืมได้) */
  function sheetLife(n) {
    const dead = n.life === 'dead';
    const pend = n.life_pending && typeof n.life_pending === 'object' ? n.life_pending : null;
    if (!dead && !pend && view !== 'author') return '';
    if (!dead && view !== 'author') return '';
    let inner = '';
    if (dead) {
      const when = n.life_turn != null ? ('T' + n.life_turn) : '';
      inner += '<div class="nl-state">' + esc(tf('play.life_dead', 'เสียชีวิตแล้ว')) +
               (when ? ' <span class="nsx-src">' + esc(when) + '</span>' : '') + '</div>';
      if (n.life_note) inner += '<div class="ns-note">' + esc(n.life_note) + '</div>';
      if (view === 'author')
        inner += '<div class="nl-row"><button type="button" class="nl-btn" data-life="alive">' +
                 esc(tf('play.life_undo', 'ยกเลิกสถานะเสียชีวิต')) + '</button></div>';
    } else if (pend && view === 'author') {
      inner += '<div class="nl-pend">' +
               esc(tf('play.life_pending', 'ผู้ตรวจรายงานว่าตัวละครนี้เสียชีวิต')) +
               (pend.turn != null ? ' <span class="nsx-src">T' + esc(String(pend.turn)) + '</span>' : '') +
               '</div>';
      if (pend.reason) inner += '<div class="ns-note">' + esc(pend.reason) + '</div>';
      inner += '<div class="nl-row">' +
               '<button type="button" class="nl-btn on" data-life="dead">' +
                 esc(tf('play.life_confirm', 'ยืนยัน')) + '</button>' +
               '<button type="button" class="nl-btn" data-life="alive">' +
                 esc(tf('play.life_reject', 'ปฏิเสธ')) + '</button></div>';
    } else if (view === 'author') {
      inner += '<div class="nl-row"><button type="button" class="nl-btn" data-life="dead">' +
               esc(tf('play.life_mark', 'ทำเครื่องหมายว่าเสียชีวิต')) + '</button></div>';
    }
    if (!inner) return '';
    return '<div class="ns-field nl-wrap" data-npc="' + esc(n.npc_id || '') + '">' +
           '<div class="ns-flabel">' + esc(tf('play.sheet_life', 'สถานะชีวิต')) + '</div>' +
           inner + '</div>';
  }

  async function postLife(nid, body) {
    // ไม่ส่ง `campaign` เอง — campaignctx.js ห่อ fetch และผูกทุก /api/* กับแคมเปญของหน้านี้แล้ว
    const r = await fetch('/api/npcs/' + encodeURIComponent(nid) + '/life',
      { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body), cache: 'no-store' });
    const d = await r.json().catch(() => ({}));
    if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
    return d;
  }

  /* 🔐 ความลับที่ตัวละครนี้รู้ — ผู้เขียนเท่านั้น (2026-09-05)
     ⛔ ไม่มีในมุมมองผู้เล่น และเซิร์ฟเวอร์ก็ไม่ส่งมาให้ — สองชั้น เพราะชั้นเดียวคือชั้นที่ลืมได้
        (รูปเดียวกับ `life_pending` ที่ลงเมื่อวาน)
     🔑 แสดง *ข้อความเต็ม* ไม่ใช่รหัส: รหัสดิบบนจอคือรอยเดียวกับที่ `I18N.t()` เคยพิมพ์
        `play.status_wary` ให้คนอ่าน — แย่กว่าไม่แสดงอะไรเลย
     ปุ่มถอนอยู่ที่นี่ที่เดียว เพราะการถอนเป็นสิทธิ์ของผู้เขียน (โมเดลเพิ่มได้อย่างเดียว) */
  function sheetSecrets(n) {
    if (view !== 'author') return '';
    const list = Array.isArray(n.secrets) ? n.secrets : [];
    if (!list.length) return '';
    const rows = list.map(function (s) {
      const id = String(s && s.id || '');
      const tx = String(s && s.text || '');
      return '<div class="nk-row">' +
             '<span class="nk-text">' + esc(tx || tf('play.secret_missing', '(ไม่มีข้อความในทะเบียน)')) + '</span>' +
             '<button type="button" class="nk-x" data-secret-drop="' + esc(id) + '" ' +
                'title="' + esc(tf('play.secret_drop', 'ถอนความลับนี้')) + '">×</button></div>';
    }).join('');
    return '<div class="ns-field nk-wrap" data-npc="' + esc(n.npc_id || '') + '">' +
           '<div class="ns-flabel">' + esc(tf('play.sheet_secrets', 'ความลับที่รู้')) +
           ' <span class="nsx-src">' + list.length + '</span></div>' + rows + '</div>';
  }

  async function postSecrets(nid, body) {
    const r = await fetch('/api/npcs/' + encodeURIComponent(nid) + '/secrets',
      { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body), cache: 'no-store' });
    const d = await r.json().catch(() => ({}));
    if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
    return d;
  }

  function sheetTimbre(n, isPc) {
    const vo  = n.voice || {};
    const cur = String(vo.timbre || '').trim().toLowerCase();
    const on  = TIMBRES.indexOf(cur) >= 0 ? cur : '';
    const opt = (v) =>
      '<button type="button" class="nt-opt' + (on === v ? ' on' : '') + '" data-tb="' + esc(v) +
      '" aria-pressed="' + (on === v ? 'true' : 'false') + '">' +
      esc(I18N.t(v ? 'play.timbre_' + v : 'play.timbre_none')) + '</button>';
    return '<div class="ns-field nt-wrap' + (isPc ? ' pc' : '') + '" data-npc="' + esc(n.npc_id || '') +
      '" data-pc="' + (isPc ? '1' : '') + '" data-cur="' + esc(on) + '">' +
      '<div class="ns-flabel">' + esc(I18N.t('play.sheet_timbre')) + '</div>' +
      '<div class="nt-row">' + TIMBRES.map(opt).join('') + opt('') + '</div>' +
      // `melodic` qualifies a register rather than being one ("ทุ้มก็ไพเราะได้ แหลมก็ได้"), so with
      // no register chosen there is nothing for it to qualify — it is disabled rather than hidden,
      // which keeps the row from reflowing every time the buttons change.
      '<label class="nt-mel" title="' + esc(I18N.t('play.timbre_melodic_hint')) + '">' +
        '<input type="checkbox" class="nt-melbox"' + (vo.melodic ? ' checked' : '') +
        (on ? '' : ' disabled') + '>' +
        '<span>' + esc(I18N.t('play.timbre_melodic')) + '</span></label>' +
      '<div class="ns-note nt-note">' + esc(I18N.t('play.timbre_hint')) + '</div>' +
      '</div>';
  }

  async function postTimbre(nid, body, isPc) {
    // No `campaign` here on purpose — campaignctx.js wraps fetch and addresses every /api/* call to
    // the campaign this page is bound to, rebuilding the Request so a POST stays a POST.
    const r = await fetch(isPc ? '/api/pc/timbre'
                                : '/api/npcs/' + encodeURIComponent(nid) + '/timbre',
      { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body), cache: 'no-store' });
    const d = await r.json().catch(() => ({}));
    if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
    return d;
  }

  // Paint a choice without going back to the server. Kept separate from the click handler so the
  // failure path can call it with the OLD value: a control that shows a state the disk does not
  // hold is worse than one that refuses the change, and this sheet is repainted from the server
  // often enough that a lie here would look settled.
  function paintTimbre(wrap, val) {
    wrap.dataset.cur = val;
    wrap.querySelectorAll('.nt-opt').forEach((b) => {
      const isOn = (b.dataset.tb || '') === val;
      b.classList.toggle('on', isOn);
      b.setAttribute('aria-pressed', String(isOn));
    });
    const mel = wrap.querySelector('.nt-melbox');
    if (mel) {
      mel.disabled = !val;
      if (!val) mel.checked = false;        // nothing left for it to qualify
    }
  }

  async function saveTimbre(wrap, val, melodic) {
    if (wrap.classList.contains('busy')) return;
    const prev    = wrap.dataset.cur || '';
    const prevMel = !!(wrap.querySelector('.nt-melbox') || {}).checked;
    wrap.classList.add('busy');
    paintTimbre(wrap, val);
    const mel = wrap.querySelector('.nt-melbox');
    if (mel && val) mel.checked = !!melodic;
    try {
      // `melodic` rides along on every write, including the one that clears the register, so the
      // pair can never settle as "no timbre but still melodic" — a state the prompt has no reading for.
      await postTimbre(wrap.dataset.npc, { timbre: val, melodic: val ? !!melodic : false },
                       wrap.dataset.pc === '1');
    } catch (e) {
      paintTimbre(wrap, prev);
      if (mel) { mel.disabled = !prev; mel.checked = prevMel; }
      const note = wrap.querySelector('.nt-note');
      if (note) note.textContent = I18N.t('play.timbre_failed');
      console.warn('[npcpanel] timbre save failed', e);
    } finally {
      wrap.classList.remove('busy');
    }
  }

  function sheetPsyche(n) {
    let h = '';
    if (n.behavior && n.behavior.length) {
      h += sect('play.sheet_behavior') + block(bullets(n.behavior.map((b) =>
        '<span class="ns-key">' + esc(b.context) + '</span> — ' + esc(b.behavior))));
    }
    if (n.skills && n.skills.length) {
      h += sect('play.sheet_skills') + block(bullets(n.skills.map((s) =>
        '<span class="ns-key">' + esc(s.domain) + '</span> · ' + esc(s.level) +
        (s.note ? '<span class="ns-note">' + esc(s.note) + '</span>' : ''))));
    }
    const likes = [];
    if (n.likes && n.likes.length)    likes.push(field('play.sheet_likes', n.likes.join(' · ')));
    if (n.dislikes && n.dislikes.length) likes.push(field('play.sheet_dislikes', n.dislikes.join(' · ')));
    if (likes.length) h += block(likes.join(''));

    const p = n.psyche;
    if (p) {
      let inner = '';
      if (p.moral_shading && p.moral_shading.length) {
        inner += '<div class="ns-flabel">' + esc(I18N.t('play.sheet_moral_shading')) + '</div>' +
          bullets(p.moral_shading.map((m) =>
            '<span class="ns-key">' + esc(m.facet) + '</span> — ' + esc(m.shade) +
            (m.note ? '<span class="ns-note">' + esc(m.note) + '</span>' : '')));
      }
      ['contradictions', 'motivations', 'wounds'].forEach((k) => {
        if (p[k] && p[k].length) {
          inner += (inner ? '<div style="height:9px"></div>' : '') +
            '<div class="ns-flabel">' + esc(I18N.t('play.sheet_' + k)) + '</div>' +
            bullets(p[k].map((x) => esc(x)));
        }
      });
      if (p.moral_lines && p.moral_lines.length) {
        inner += (inner ? '<div style="height:9px"></div>' : '') +
          '<div class="ns-flabel">' + esc(I18N.t('play.sheet_moral_lines')) + '</div>' +
          bullets(p.moral_lines.map((l) => esc(l.line) + '<span class="ns-note">' +
            esc(I18N.t(l.will_cross ? 'play.sheet_will_cross' : 'play.sheet_wont_cross')) +
            '</span>'));
      }
      if (inner) h += sect('play.sheet_psyche') + block(inner);
    }
    if (n.backstory) h += sect('play.sheet_backstory') + block('<div class="ns-prose">' + esc(n.backstory) + '</div>');
    if (n.notes)     h += sect('play.sheet_notes')     + block('<div class="ns-prose">' + esc(n.notes) + '</div>');
    if (n.ties && n.ties.length) {
      h += sect('play.sheet_ties') + block(bullets(n.ties.map((t) =>
        '<span class="ns-key">' + esc(t.to) + '</span>' + (t.type ? ' · ' + esc(t.type) : '') +
        (t.note ? '<span class="ns-note">' + esc(t.note) + '</span>' : ''))));
    }
    return h;
  }

  function sheetAgenda(n) {
    let inner = '';
    if (n.goal)      inner += field('edit.roster_goal', n.goal);
    if (n.intent)    inner += field('play.sheet_intent', n.intent);
    if (n.plan && n.plan.length) {
      inner += '<div class="ns-field"><div class="ns-flabel">' + esc(I18N.t('edit.roster_plan')) +
               '</div>' + steps(n) + '</div>';
    }
    if (n.todo && n.todo.length)      inner += field('edit.roster_todo', n.todo.join(' · '));
    if (n.knowledge) inner += field('play.sheet_knowledge', n.knowledge);
    if (!inner) return '';
    let h = sect('play.sheet_agenda') + block(inner);
    if (n.blocked) h += '<div class="ns-meta">' + esc(I18N.t('play.sheet_blocked', { n: n.blocked })) + '</div>';
    return h;
  }

  function sheetBond(n) {
    const b = n.bond;
    if (!b) return '';
    let inner = '';
    if (b.text) inner += '<div class="ns-prose">' + esc(b.text) + '</div>';
    if (b.threads && b.threads.length) {
      inner += (inner ? '<div style="height:10px"></div>' : '') +
        '<div class="ns-flabel">' + esc(I18N.t('play.cast_threads')) + '</div>' +
        bullets(b.threads.map((t) => esc(t)));
    }
    if (!inner) return '';
    const meta = [];
    if (b.first_met_turn != null) meta.push(I18N.t('play.sheet_first_met', { n: b.first_met_turn }));
    if (b.encounters)             meta.push(I18N.t('play.sheet_meetings',  { n: b.encounters }));
    if (b.covered_turn != null)   meta.push(I18N.t('play.sheet_covered',   { n: b.covered_turn }));
    return sect('play.sheet_bond') + block(inner) +
           (meta.length ? '<div class="ns-meta">' + esc(meta.join(' · ')) + '</div>' : '');
  }

  /* ✂️ `sheetActs()` ถูกลบทิ้งทั้งฟังก์ชัน 2026-08-14 — มันวาดตารางสัมผัส (ให้ / รับ / รวม /
     ต่อวัน) กับรายการ "ครั้งแรก" ต่อท่าทั้งแปด ซึ่งเจ้านายสั่งให้เอาออกตรง ๆ: *"เราทำให้ เขาทำให้
     รวม/วัน ออกเลย ฉันต้องการเห็นแค่จำนวนครั้งที่ทำให้อีกฝ่ายเสร็จแค่นั้น"*
     ⚠ ตัวนับเบื้องหลังไม่ได้ถูกแตะแม้แต่ช่องเดียว — `acts` ยังเดินครบทุกเทิร์นและยังถูกส่งมาใน
     payload เพราะ sheetSkill() อ่านมันเพื่อคิดความชำนาญ ที่หายไปคือ *ตาราง* ไม่ใช่ *ข้อมูล* */

  /* ความชำนาญ per channel (2026-08-09). The server has been sending `skill` / `skill_grade` /
     `seed` on every ledger row since the feature shipped and NOTHING drew them — the six bands
     เจ้านาย specified existed end to end except for the last inch.

     Chips rather than two more columns in the table above, and that is the same call its own
     comment records making once already: measured at 300px, a fifth column clipped every value in
     it. It is also the truer shape — `skill` is HER side of the ledger (the `take` column) plus
     whatever her sheet said she could already do, so putting it in the same grid would invite it to
     be read as a third party to the give/take pair rather than a reading of one of them.

     `seed` is called out separately wherever it is non-zero, because it is the one number here that
     did not happen in this story: it is her history with other people, and a screen that folded it
     into the count would be claiming this pair did things they have not done. */
  function sheetSkill(n) {
    const rows = (n.acts || []).filter((a) => a.skill_grade);
    if (!rows.length) return '';
    const top = Math.max.apply(null, rows.map((a) => a.skill || 0));
    const chips = rows.slice().sort((a, b) => (b.skill || 0) - (a.skill || 0)).map((a) => {
      const g = I18N.t('play.grade_' + a.skill_grade);
      return '<span class="nsx ' + (a.skill === top ? 'nsx-hi' : 'nsx-mid') + '">' +
             esc(I18N.t('play.act_' + a.key)) + ' ' + esc(g) + '<b>' + esc(String(a.skill)) + '</b>' +
             (a.seed ? '<i class="nsx-seed">+' + esc(String(a.seed)) + '</i>' : '') + '</span>';
    }).join('');
    let h = sect('play.sheet_skill') + block('<div class="nsx-wrap">' + chips + '</div>' +
      (rows.some((a) => a.seed)
        ? '<div class="ns-meta">' + esc(I18N.t('play.skill_seed_note')) + '</div>' : ''));
    return h;
  }

  /* v6 · the finish ledger. Its own table, deliberately NOT merged into the one above: that one
     counts what a scene touched, this one counts only what finished the PC, and a reader given
     one table would add a column of contacts to a column of climaxes without noticing.
     The engine's keys are Thai (they are the storage keys เจ้านาย specified), so the mapping to a
     translation key lives here rather than in the i18n file. */
  const FIN_KEY = { 'ผิว': 'skin', 'มือ': 'hand', 'ปาก': 'mouth',
                    'หน้าอก': 'chest', 'ช่องคลอด': 'vaginal', 'ทวาร': 'anal' };
  /* ✂️ ตารางหกช่องถูกยุบเหลือสองบรรทัด 2026-08-14 (เจ้านายเคาะ): *"จำนวนครั้งนับแค่อย่างเดียวคือ
     ครั้ง … นับแค่ว่าเธอใช้ร่างกายทำให้เขาไปกี่ครั้งเท่านั้นพอ สั้น ๆ นับง่าย … ครั้งแรกเก็บสั้น ๆ
     แค่ว่าทำกับใคร/ที่ไหน/อย่างไร"*
     ⚠ ยุบเฉพาะสิ่งที่ **วาด** — เอนจินยังนับครบทุกช่องเหมือนเดิม (`finish` ต่อช่องทางยังเป็นตัวป้อน
     ให้ตัวคูณความไวของอวัยวะที่ถูกใช้) ที่หายไปคือตารางบนจอ ไม่ใช่ตัวนับ */
  function sheetFinish(n) {
    const fs = n.finish_summary || null;
    const times = fs ? (fs.times || 0) : 0;
    if (!times && !(fs && fs.first) && !n.her_peaks) return '';
    let inner = '';
    /* หนึ่งช่องทาง = หนึ่งชิป "มือ 3" — ไม่มีคอลัมน์ทิศทาง ไม่มีอัตราต่อวัน ไม่มียอดรวมซ้ำอีกบรรทัด
       (เจ้านาย: *"เช่น เรนะ มือ 3 ครั้ง … แค่นั้นนับแค่นั้น"*) */
    const by = (fs && fs.by_channel) || [];
    if (by.length) {
      inner += '<div class="nsx-wrap">' + by.map((r) =>
        '<span class="nsx nsx-mid">' + esc(I18N.t('play.fin_' + (FIN_KEY[r.key] || r.key))) +
        '<b>' + esc(String(r.times)) + '</b></span>').join('') + '</div>';
    } else if (times) {
      inner += row('play.sheet_fin_times', String(times));
    }
    if (fs && fs.first) {
      /* ทำกับใคร / ที่ไหน / อย่างไร — ช่องที่ว่างถูกตัดทิ้ง ไม่ใช่เติมคำว่า "ไม่ทราบ" ให้ยาวขึ้น
         (เซฟก่อน 2026-08-14 ไม่มี `loc` เพราะยังไม่มีใครเก็บ — บรรทัดสั้นลงหนึ่งท่อน ไม่ใช่พัง) */
      const f = fs.first;
      const who = f['with'] === 'pc' ? I18N.t('play.fin_with_pc') : (f['with'] || '');
      const how = f.how ? I18N.t('play.fin_' + (FIN_KEY[f.how] || f.how)) : '';
      const bits = [who, f.where, how].filter((x) => x);
      if (bits.length) inner += row('play.sheet_fin_first', bits.join(' · '));
    }
    if (n.her_peaks) inner += row('play.sheet_her_peaks', String(n.her_peaks));
    return inner ? sect('play.sheet_finish') + block(inner) : '';
  }

  /* สถานะพิเศษ — the words the MODEL is actually reading (2026-08-09).
     This section exists because the panel and the Narrator were describing the same bond in two
     different vocabularies: since the status layer shipped, the engine stopped sending the model
     any of the integers below and started sending named bands plus a composite — and none of that
     had ever reached a screen. A reader tuning a bond was tuning numbers nothing downstream saw.
     The composite is drawn FIRST and marked, because it does not sit beside the bands it replaces:
     it speaks FOR them, and the ones it covers are already absent from the list the server sent.
     📌 The words USED to be printed exactly as the engine spells them — English by เจ้านาย's own
        call ("ใช้อังกฤษล้วนเลยจะได้เสถียร") — on the reasoning that translating here would invent a
        second set of names for one state. 2026-09-04: เจ้านาย read the live panel and reversed it.
        They now go through `statusWord()`, which shows the local word AND the engine's own spelling
        beside it, so the "second name" this paragraph was guarding against never exists on its own.
        The ENGINE still spells them in English — nothing about the prompt side changed. */
  function sheetSpecial(n) {
    const hid = n.hidden || {};
    const words = hid.status || [];
    if (!words.length && !hid.skill_top) return '';
    let inner = '';
    if (words.length) {
      inner += '<div class="nsx-wrap">' + words.map((w) => {
        const isCombo = hid.combo && (w === hid.combo);
        return '<span class="nsx ' + (isCombo ? 'nsx-combo' : 'nsx-mid') + '">' +
               statusWord(isCombo ? 'combo' : 'status', w) + '</span>';
      }).join('') + '</div>';
      if (hid.combo && hid.combo_covers && hid.combo_covers.length) {
        // `combo_covers` ประกอบสตริงเอง จึงต้อง esc ที่ตัวแปรก่อนเข้า t() ไม่ใช่ esc ทั้งประโยคทีหลัง
        // (ไม่งั้นวงเล็บของ statusWord จะโดน escape จนโผล่เป็น &lt;span&gt; ให้ผู้อ่าน)
        inner += '<div class="ns-meta">' + I18N.t('play.combo_covers', {
          name: statusWord('combo', hid.combo),
          list: hid.combo_covers.map((k) => esc(I18N.t('play.cast_' + k))).join(' · ')
        }) + '</div>';
      }
    }
    // ความชำนาญ as the bar states it — one channel, the strongest, silent at zero. Repeated here
    // rather than left to the ledger table below because THIS is the form the model is given, and
    // the table's per-channel counts are the evidence for it rather than the thing itself.
    if (hid.skill_top) {
      const s = hid.skill_top;
      inner += row('play.sheet_skill_top',
        '<b>' + esc(s.word) + '</b> <span class="nd-sub">' +
        esc(I18N.t('play.act_' + s.key)) + ' · ' + esc(String(s.n)) + '</span>');
    }
    return sect('play.sheet_special') + block(inner);
  }

  // The numbers, reusing the drawer's own bar/row/chip helpers so a value never looks like two
  // different things depending on which panel it is read in.
  function sheetState(n) {
    const hid = n.hidden;
    const pp = (hid && hid.pool_pct) || {};
    /* ✎ ตรา "ผู้เขียนตั้งเอง" (2026-09-04-drawer · เจ้านายเลือกเอาเข้ามา).
       `stat_src` ถูกส่งมากับ payload ของแฟ้ม **ทุกครั้งมาตั้งแต่ statskill เฟส A** แต่ไม่มีบรรทัด
       ไหนในไฟล์นี้อ่านมันเลย — มันถูกส่งมาเพื่อให้ *แผงตั้งค่าในวิงแมน* (statskill.js) อ่านกลับ
       ⇒ คนอ่านลิ้นชักไม่มีทางแยกออกเลยว่าเลขไหนคือค่าที่ตัวเองตั้งไว้ กับเลขไหนที่เครื่องเดินเอง
       🔑 ตรา **ไม่ใช่แถวใหม่** — ห้อยกับบาร์ที่มีอยู่แล้ว ⇒ ไม่ได้วาดเลขชุดที่สองของค่าเดียวกัน
          (กฎบ้าน: ค่าที่อนุมานได้/มีอยู่แล้ว ห้ามมีสำเนาคู่ขนาน) และไม่กินความสูงเพิ่มสักพิกเซล */
    const st = n.stat_src || {};
    let inner = bar('play.cast_trust', n.trust, '', pp.trust, st.trust === 'author') +
                bar('play.cast_affection', n.affection, 'warm', pp.affection,
                    st.affection === 'author');
    if (hid) {
      // v5 · ความชอบ sits with trust/affection because it is the third axis of the same question
      // (do they rely on you · are they attached to you · do they enjoy you), and reading it away
      // from the other two is what would make it look like a duplicate of affection.
      // `liking` ย้ายจาก hidden ขึ้นชั้นบนของใบ (2026-08-24) — ประตูเท่าเดิม (author เท่านั้น)
      // จึงยังเช็ค != null แบบเดิมได้: มุมผู้เล่นไม่ได้คีย์นี้มาตั้งแต่ต้นทาง
      if (n.liking != null) inner += bar('play.cast_liking', n.liking, 'warm', pp.liking, st.liking === 'author');
      inner += bar('play.cast_desire', hid.desire, 'warm', pp.desire, st.desire === 'author') +
               bar('play.cast_fear', hid.fear, 'cold');
      /* The costly ones. These used to be drawn only when off zero, and for this screen the
         reasoning ("a column of zeroes is noise") had it exactly backwards: every one of them IS
         zero in every real save, so the whole v5 layer เจ้านาย designed drew nothing at all and
         read as never shipped. เจ้านายเคาะ 2026-08-09 — show them whenever the layer is on.
         A zero is drawn plainly: no warn colour, and `bar` already omits the pool sliver at 0. So
         "the engine is tracking this and it has not moved" and "this is happening now" still look
         nothing alike, which is the only thing hiding them was buying. */
      if (hid.submission != null) inner += bar('play.cast_submission', hid.submission, 'cold', pp.submission, st.submission === 'author');
      if (hid.shame      != null) inner += bar('play.cast_shame', hid.shame, 'cold', 0, st.shame === 'author');
      if (hid.corruption != null) inner += bar('play.cast_corruption', hid.corruption, 'cold', pp.corruption, st.corruption === 'author');
      if (hid.mindbreak  != null) inner += row('play.cast_mindbreak', warnNum(hid.mindbreak));
      if (hid.resentment != null) inner += row('play.cast_resentment', warnNum(hid.resentment));
      if (hid.compliance) inner += row('play.cast_compliance', esc(hid.compliance));
    }
    if (n.stage)   inner += row('play.cast_stage', esc(n.stage));
    if (n.consent) inner += row('play.cast_consent', '<b class="nd-warn">' + esc(n.consent) + '</b>' +
      (n.consent_note ? ' <span class="nd-sub">' + esc(n.consent_note) + '</span>' : ''));
    if (n.boundaries && n.boundaries.length)
      inner += row('play.cast_boundaries', esc(n.boundaries.join(' · ')));
    if (n.encounters) inner += row('play.cast_encounters', String(n.encounters));
    // "เจอกัน … เป็นเวลาในเกม" — the count of scenes and the hours spent are two different answers
    // and the panel shows both, on the same row group, so neither can be mistaken for the other.
    if (n.met_hours)  inner += row('play.cast_met_hours', I18N.t('play.hours_n', { n: n.met_hours }));
    let h = sect('play.sheet_state') + block(inner);
    const b = n.body;
    if (b) {
      let bi = '';
      if (b.arousal)    bi += bar('play.cast_arousal', b.arousal, 'warm');
      bi += row('play.cast_dress', esc(b.dress)) + outfitChips(b.outfit);
      if (b.outfit_desc) bi += row('play.cast_dress', esc(b.outfit_desc));
      if (b.removed_at)  bi += row('play.cast_removed', esc(b.removed_at));
      if (b.posture)     bi += row('play.cast_posture', esc(b.posture));
      h += sect('play.sheet_body') + block(bi);
    }
    return h;
  }

  /* The thirteen points. Author view only — the server decides that, and this simply draws what
     arrived (see the note at the top of this section).

     Sorted by value, not by the engine's key order, and that is the whole point of the panel: what
     a reader wants from thirteen numbers is "where is this person different", and an anatomical
     ordering buries it. The neutral middle is drawn plainly so the two ends stand out on their own
     without needing a legend. */
  /* Thresholds are read against the ENGINE's neutral, which moved 50 → 20 on 2026-08-09. Left at
     35, "low" would have covered the entire ordinary band (12-28) and every unremarkable body in
     the cast would have been painted as deadened. HI stays well clear of the ordinary band's top
     so a chip only lights up for a point that is genuinely this character's. */
  const SENS_HI = 60, SENS_LO = 11;
  /* สองจุดล่างใช้คีย์กลางที่ใช้ได้ทั้งสองเพศ (gen_core/gen_tip) เพราะทางกายวิภาคมันคืออวัยวะที่เป็น
     homolog กัน — เครื่องเก็บ "ตัวเลขเดียวกัน" แล้วให้ **จอ** เป็นคนเรียกชื่อตามเพศ ตัวเลข ตัวคูณ
     และการฝึกไม่ขึ้นกับเพศเลยสักจุด (งานวิจัย 2 ฉบับบอกว่าไม่ควรขึ้น — ดู BODY_SENS_POINTS ฝั่ง
     เอนจิน) · ไม่รู้เพศ = ใช้คำกลาง ไม่ใช่เดาเอาข้างใดข้างหนึ่ง */
  const SENS_SEXED = { gen_core: 1, gen_tip: 1 };
  function sensKey(k, sex) {
    return 'play.sens_' + k + (SENS_SEXED[k] && (sex === 'f' || sex === 'm') ? '_' + sex : '');
  }
  function sheetSens(n) {
    // 🔑 ประตูย้ายมาอยู่ตรงนี้ (2026-08-24). เดิมเซิร์ฟเวอร์ส่ง body_sens เฉพาะตอน `deep` แล้วข้อนี้
    // แค่เช็คว่ามีของมาไหม — ประตูจริงอยู่คนละไฟล์กับที่ตัดสินใจ. ตอนนี้เซิร์ฟเวอร์ส่งให้ทุกมุมของ
    // *ผู้เขียน* (แผงตอนสร้างต้องตั้งค่าได้ก่อนเล่นเทิร์นแรก) ⇒ จอที่ไม่ควรโชว์ต้องเป็นคนไม่โชว์เอง
    // และเงื่อนไขนั้นคือ `mature` ซึ่งใบนี้ส่งมาให้อยู่แล้ว. พฤติกรรมของลิ้นชักตอนเล่น: เหมือนเดิมเป๊ะ
    if (!n.mature) return '';
    const s = n.body_sens;
    if (!s) return '';
    const sex = n.sex || '';
    const lbl = (k) => I18N.t(sensKey(k, sex));
    const keys = Object.keys(s).sort((a, b) => s[b] - s[a]);
    const chip = (k) => {
      const v = s[k];
      const cls = v >= SENS_HI ? 'nsx-hi' : (v <= SENS_LO ? 'nsx-lo' : 'nsx-mid');
      return '<span class="nsx ' + cls + '">' + esc(lbl(k)) +
             '<b>' + esc(String(v)) + '</b></span>';
    };
    const hi = keys.filter((k) => s[k] >= SENS_HI);
    const lo = keys.filter((k) => s[k] <= SENS_LO);
    let inner = '<div class="nsx-wrap">' + keys.map(chip).join('') + '</div>';
    // One line of plain language under the chips, because thirteen numbers do not by themselves
    // say the thing a reader actually asked ("what is this body like").
    const bits = [];
    if (hi.length) bits.push(I18N.t('play.sens_hi_are', { list: hi.map(lbl).join(' · ') }));
    if (lo.length) bits.push(I18N.t('play.sens_lo_are', { list: lo.map(lbl).join(' · ') }));
    if (!hi.length && !lo.length) bits.push(I18N.t('play.sens_flat'));
    inner += '<div class="ns-meta">' + esc(bits.join(' · ')) +
             (n.body_sens_src === 'bio'
               ? ' · ' + esc(I18N.t('play.sens_from_sheet')) : '') + '</div>';
    return sect('play.sheet_sens') + block(inner);
  }

  function paintSheet(n) {
    const shown = displayName(n);
    sheetName.textContent = shown;
    const chips = [];
    if (n.descriptor && n.name) chips.push('<div class="nd-desc">' + esc(n.descriptor) + '</div>');
    if (n.life !== 'dead' && n.mood) chips.push('<div class="nd-mood">' + esc(n.mood) + '</div>');
    // ⚰️ ตายแล้ว: **ข้อมูลตัวตนใบเดียว** ตามที่เจ้านายสั่ง — ไม่มีค่าสถานะ ไม่มีแกนความสัมพันธ์
    //    ไม่มีวาระ ไม่มีกิจวัตร ไม่มีสายสัมพันธ์ที่ยังเดินอยู่
    // 🔑 ตัดที่ *จุดต่อสตริง* จุดเดียว ไม่ใช่ไปใส่เงื่อนไขในตัววาดสิบตัว — วันที่มีตัววาดที่สิบเอ็ด
    //    มันจะถูกครอบโดยอัตโนมัติ แทนที่จะเป็นตัวที่ถูกลืม
    // `sheetIdentity` ถูกเก็บไว้เพราะมันคือคำตอบของคำถาม "เขาเป็นใคร" ล้วน ๆ (บทบาท อายุ ที่มา
    //    รูปลักษณ์ น้ำเสียง) ซึ่งความตายไม่ได้ลบทิ้ง
    if (n.life === 'dead') {
      sheetBody.innerHTML =
        (chips.length ? '<div class="ns-block">' + chips.join('') + '</div>' : '') +
        sheetLife(n) + sheetIdentity(n) + sheetSecrets(n);
      sheetBody.scrollTop = 0;
      return;
    }
    sheetBody.innerHTML = (chips.length ? '<div class="ns-block">' + chips.join('') + '</div>' : '') +
      sheetLife(n) +
      // 🔐 `sheetGates` ต่อจาก `sheetState` ทันที เพราะมันขยายความค่าที่เพิ่งอ่านไป (แกนไหนล็อกอยู่)
      // 🗓️ `sheetRoutine` อยู่กับ `sheetAgenda` เพราะทั้งคู่ตอบคำถามเดียวกันคนละหน่วยเวลา:
      //    agenda = "เขาตั้งใจจะทำอะไรต่อ" · routine = "ปกติเวลานี้เขาทำอะไร"
      sheetSpecial(n) + sheetState(n) + sheetGates(n) + sheetSens(n) + sheetSkill(n) +
      sheetFinish(n) + sheetIdentity(n) + sheetPsyche(n) + sheetAgenda(n) + sheetRoutine(n) +
      sheetBond(n) + sheetSecrets(n);
    sheetBody.scrollTop = 0;
  }

  async function openSheet(nid) {
    if (!nid) return;
    sheetId = nid;
    sheet.hidden = false;
    sheetName.textContent = '';
    sheetBody.innerHTML = '<div class="nd-empty">' + esc(I18N.t('play.sheet_loading')) + '</div>';
    sheetBack.focus();
    try {
      const r = await fetch('/api/npcs/' + encodeURIComponent(nid) + '?view=' + view,
                            { cache: 'no-store' });
      const d = await r.json();
      if (!r.ok || !d.npc) throw new Error(d.error || ('HTTP ' + r.status));
      if (sheetId !== nid) return;          // someone opened another card while this was in flight
      paintSheet(d.npc);
    } catch (e) {
      sheetBody.innerHTML = '<div class="nd-empty">' + esc(I18N.t('play.sheet_failed')) + '</div>';
      console.warn('[npcpanel] sheet load failed', e);
    }
  }

  function closeSheet() {
    if (!sheetId) return;
    sheetId = null;
    sheet.hidden = true;
    sheetBody.innerHTML = '';               // a closed sheet holds no stale character
  }

  /* ---- data ---- */
  async function refresh(force) {
    if (!enabled || !open) return;          // closed drawers cost nothing
    if (loading) return;
    if (loaded && !force) return;
    loading = true;
    if (turnEl) turnEl.classList.add('busy');
    try {
      // no-store on BOTH sides. The server sends it too (see _no_store_api); a request that a
      // browser answers from its own cache never reaches the log, which makes a caching browser
      // indistinguishable from code that never ran — belt and braces on a symptom that cannot be
      // diagnosed after the fact.
      const r = await fetch('/api/npcs?view=' + view, { cache: 'no-store' });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || ('HTTP ' + r.status));
      paint(d);
      lastTurn = (d.turn == null) ? null : d.turn;
      if (turnEl) turnEl.textContent = (lastTurn == null) ? '' : 'T' + lastTurn;
      loaded = true;
      // An open sheet is describing the same moment the list is, so it is refetched alongside it —
      // otherwise a turn settles, the list updates behind the sheet, and the two panels disagree
      // about which turn they are showing while only one of them says so.
      if (sheetId) openSheet(sheetId);
    } catch (e) {
      list.innerHTML = '<div class="nd-empty">' + esc(I18N.t('edit.roster_failed')) + '</div>';
      console.warn('[npcpanel] load failed', e);
    } finally {
      loading = false;
      if (turnEl) turnEl.classList.remove('busy');
    }
  }

  /* ---- open / close / view ---- */
  function setOpen(on, remember) {
    if (!on) closeSheet();                 // reopening the drawer lands on the cast, not on whoever
    open = !!on;                           // happened to be open when it was last shut
    document.body.classList.toggle('npc-open', open);
    drawer.hidden = !open;
    tab.setAttribute('aria-expanded', String(open));
    tab.setAttribute('title', I18N.t(open ? 'play.cast_close' : 'play.cast_open'));
    tab.setAttribute('aria-label', I18N.t(open ? 'play.cast_close' : 'play.cast_open'));
    if (remember !== false) write(K_OPEN, open ? '1' : '0');
    if (open) refresh(true);               // opening always shows current state, never a stale paint
  }

  function setView(v) {
    view = (v === 'author') ? 'author' : 'player';
    write(K_VIEW, view);
    eye.classList.toggle('on', view === 'author');
    eye.setAttribute('aria-pressed', String(view === 'author'));
    const k = view === 'author' ? 'play.cast_view_author' : 'play.cast_view_player';
    eye.setAttribute('title', I18N.t(k));
    eye.setAttribute('aria-label', I18N.t(k));
    // The two views are different payloads — refetch rather than re-render what we were not sent.
    refresh(true);
  }

  // Called by play.js: the tab only exists once there is a story to have a cast in.
  function setEnabled(on) {
    enabled = !!on;
    if (!enabled && open) setOpen(false, false);   // don't let a gate leave the drawer stranded open
  }

  function init() {
    drawer = $('#npc-drawer'); tab = $('#npc-tab'); list = $('#nd-list'); eye = $('#nd-eye');
    turnEl = $('#nd-turn'); whenEl = $('#nd-when');
    clocksEl = $('#nd-clocks'); topTabsEl = $('#nd-toptabs');
    sheet = $('#nd-sheet'); sheetName = $('#nd-sheet-name'); sheetBody = $('#nd-sheet-body');
    sheetBack = $('#nd-sheet-back');
    if (!drawer || !tab) return;
    tab.addEventListener('click', () => setOpen(!open));
    $('#nd-close').addEventListener('click', () => setOpen(false));
    $('#nd-reload').addEventListener('click', () => refresh(true));   // always a way out by hand
    eye.addEventListener('click', () => setView(view === 'author' ? 'player' : 'author'));
    if (topTabsEl) topTabsEl.addEventListener('click', (e) => {
      const b = e.target.closest('.nd-toptab');
      if (b && b.dataset.pane !== drawerTab) setDrawerTab(b.dataset.pane);
    });
    // Delegated, because the list is rebuilt wholesale on every repaint and per-card listeners
    // would have to be rebound with it (and leaked if one repaint were ever missed).
    list.addEventListener('click', (e) => {
      // Tabs first: they live inside the same rebuilt subtree, and a tab is not a card.
      const t = e.target.closest('.nd-tab');
      if (t) {
        if (t.dataset.tab !== castTab) { castTab = t.dataset.tab; if (lastData) paint(lastData); }
        return;
      }
      // ปุ่มกางของการ์ด PC ต้องมาก่อนตัวจับการ์ด — มันนั่งอยู่ *ใน* การ์ด และการ์ด PC ไม่มีแฟ้ม
      // ให้เปิดอยู่แล้ว (`.nd-card.pc` ไม่มีคลาส `.open`) แต่กันไว้ให้ชัดดีกว่าพึ่งลำดับ DOM
      const more = e.target.closest('.nd-more');
      if (more) {
        pcOpen = !pcOpen;
        const body = document.getElementById('nd-pc-more-body');
        if (body) body.hidden = !pcOpen;          // toggle ด้วย .hidden ไม่ใช่ style.display
        more.setAttribute('aria-expanded', pcOpen ? 'true' : 'false');
        return;
      }
      const card = e.target.closest('.nd-card.open');
      if (card) openSheet(card.dataset.npc);
    });
    list.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const card = e.target.closest('.nd-card.open');
      if (!card) return;
      e.preventDefault();                    // Space would scroll the list out from under them
      openSheet(card.dataset.npc);
    });
    // การ์ด PC อยู่ในลิสต์ ไม่ใช่ในแฟ้มที่กางออก (PC ไม่มีแฟ้ม) ⇒ ต้องมอบหมายตัวรับคลิกที่นี่อีกชุด
    // ด้วยเหตุผลเดียวกับที่ตัวอื่นถูกมอบหมาย: ลิสต์ถูกวาดใหม่ทั้งก้อนทุกเทิร์นที่นิ่ง
    list.addEventListener('click', (e) => {
      const b = e.target.closest('.nt-opt');
      if (!b) return;
      e.stopPropagation();            // อย่าให้ทะลุไปโดนตัวเปิดแฟ้มของการ์ดที่ครอบอยู่
      const wrap = b.closest('.nt-wrap');
      if (!wrap) return;
      const want = b.dataset.tb || '';
      if (want === (wrap.dataset.cur || '')) return;
      saveTimbre(wrap, want, !!(wrap.querySelector('.nt-melbox') || {}).checked);
    });
    list.addEventListener('change', (e) => {
      const c = e.target.closest('.nt-melbox');
      if (!c) return;
      const wrap = c.closest('.nt-wrap');
      if (wrap) saveTimbre(wrap, wrap.dataset.cur || '', c.checked);
    });
    sheetBack.addEventListener('click', closeSheet);
    // Delegated for the same reason the list is: the sheet body is rebuilt wholesale by paintSheet
    // on every open AND on every settled turn, so anything bound to its children would be rebound
    // each time (and would go quietly dead the first time a repaint was missed).
    sheetBody.addEventListener('click', (e) => {
      // 🔐 ถอนความลับ — ต้องมาก่อน .nl-btn. ปุ่มนี้เคยใช้คลาส `nl-btn` ร่วมกับสถานะชีวิต
      // แล้วตัวจัดการข้างล่างคว้าไปยิง /life แทน (จับได้ตอนไล่โค้ด ไม่ใช่ตอนเทส)
      // 🔑 ลำดับปุ่มเป็นบั๊กได้ — และวิธีที่ไม่ต้องพึ่งลำดับ คือให้แต่ละลู่มีคลาสของตัวเอง
      const kx = e.target.closest('.nk-x');
      if (kx) {
        const wrap = kx.closest('.nk-wrap');
        const nid  = wrap && wrap.dataset.npc;
        const sid  = kx.dataset.secretDrop || '';
        if (!nid || !sid || kx.disabled) return;
        kx.disabled = true;
        postSecrets(nid, { remove: [sid] })
          .then(() => openSheet(nid))                     // อ่านของจริงกลับมา ไม่วาดเดาเอง
          .catch((err) => {
            kx.disabled = false;
            const note = document.createElement('div');
            note.className = 'ns-note nl-err';
            note.textContent = String(err && err.message || err);
            wrap.appendChild(note);
          });
        return;
      }
      // ⚰️ สถานะชีวิต — ก่อนตัวจัดการน้ำเสียง เพราะ .nl-btn กับ .nt-opt เป็นคนละปุ่มกัน
      // และการเรียงลำดับตรงนี้ทำให้ไม่ต้องพึ่งว่าใครไม่ชนใคร
      const lb = e.target.closest('.nl-btn');
      if (lb) {
        const wrap = lb.closest('.nl-wrap');
        const nid  = wrap && wrap.dataset.npc;
        if (!nid || lb.disabled) return;
        const want = lb.dataset.life === 'dead' ? 'dead' : 'alive';
        // ยืนยันด้วยมืออีกชั้นเฉพาะ *ขาที่ทำให้ตาย* — มันหยุดลู่เบื้องหลังของตัวละครทั้งคน
        // ส่วนขาถอนคืนไม่ต้องถาม: การกู้จากปุ่มที่กดผิดต้องง่ายกว่าการกดผิด
        if (want === 'dead' && !window.confirm(
              tf('play.life_confirm_ask', 'ทำเครื่องหมายว่าตัวละครนี้เสียชีวิต?')))
          return;
        wrap.querySelectorAll('.nl-btn').forEach((x) => { x.disabled = true; });
        postLife(nid, { state: want })
          .then(() => openSheet(nid))                     // อ่านของจริงกลับมา ไม่วาดเดาเอง
          .catch((err) => {
            wrap.querySelectorAll('.nl-btn').forEach((x) => { x.disabled = false; });
            const note = document.createElement('div');
            note.className = 'ns-note nl-err';
            note.textContent = String(err && err.message || err);
            wrap.appendChild(note);
          });
        return;
      }
      const b = e.target.closest('.nt-opt');
      if (!b) return;
      const wrap = b.closest('.nt-wrap');
      if (!wrap) return;
      const want = b.dataset.tb || '';
      if (want === (wrap.dataset.cur || '')) return;      // pressing the current choice writes nothing
      saveTimbre(wrap, want, !!(wrap.querySelector('.nt-melbox') || {}).checked);
    });
    sheetBody.addEventListener('change', (e) => {
      const c = e.target.closest('.nt-melbox');
      if (!c) return;
      const wrap = c.closest('.nt-wrap');
      if (wrap) saveTimbre(wrap, wrap.dataset.cur || '', c.checked);
    });
    // Esc backs out one layer at a time — the sheet first, the drawer second. Closing both at once
    // on a single press throws away more than the person asked to close.
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || !open) return;
      if (sheetId) closeSheet();
      else setOpen(false);
    });
    // Coming back to the tab is the other moment a reader expects current numbers — a turn may have
    // finished, or the story may have been played in a second window entirely.
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) refresh(true);
    });
    window.addEventListener('focus', () => refresh(true));
    document.addEventListener('click', (e) => {
      if (!open || !OVERLAY.matches) return;       // furniture on wide screens — see OVERLAY
      if (!drawer.contains(e.target) && !tab.contains(e.target)) setOpen(false);
    });
    setView(read(K_VIEW, 'player'));
    open = read(K_OPEN, '0') === '1';               // restored for real once play.js enables us
    setOpen(false, false);
  }

  // play.js hands over control once it knows whether the story has begun.
  function start(storyStarted) {
    setEnabled(storyStarted);
    if (storyStarted && read(K_OPEN, '0') === '1') setOpen(true, false);
  }

  // Runs immediately, not on DOMContentLoaded: this file is loaded at the end of <body>, after the
  // drawer markup, and play.js (loaded right after it) calls start() from its own boot — which must
  // not find a half-wired panel.
  init();

  /* play.js ดึง calendar/showrunner ให้แผงเรื่องราวอยู่แล้วทุกเทิร์นที่จบ (`send`/`undo`/boot)
     ⇒ **ส่งต่อคำตอบใบเดิมมาที่นี่ ไม่ยิงซ้ำ** — รูปเดียวกับที่มันเรียก `refresh(true)` อยู่แล้ว
     🔑 ผลพลอยได้ที่สำคัญกว่าเรื่องประหยัด: สองแผงอ่าน *คำตอบใบเดียวกัน* จึงเถียงกันไม่ได้เลย
        ถ้าต่างคนต่างยิง จะมีจังหวะที่แผงหนึ่งรีเฟรชแล้วอีกแผงยังไม่ ⇒ เลขไม่ตรงกันโดยไม่มีใครผิด */
  function feedCal(d) { if (d) { calData = { ...(calData || {}), ...d }; paintClocks(); } }
  function feedSr(d)  { if (d) { srData  = d; paintClocks(); } }
  return { refresh, setEnabled, start, isOpen: () => open, feedCal, feedSr };
})();
