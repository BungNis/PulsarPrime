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

  let drawer, tab, list, eye, turnEl, whenEl;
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

  /* ---- rendering ---- */

  // A 0-100 value as a bar. The number rides along only in author view: a reader is entitled to see
  // that trust is high, not to read the integer the engine is keeping.
  function bar(labelKey, val, cls, pct) {
    const n = Math.max(0, Math.min(100, Number(val) || 0));
    /* `pct` is how much of the NEXT whole point this axis has already banked (v6 XP pools). Drawn
       as a sliver riding on top of the filled bar, author view only, and only when there is
       something banked — it is the one thing the old brake could never say. At 88 the honest
       reading used to be "nothing is happening and nothing will"; now it is "two thirds of the
       way to 89", and a reader can tell those apart at a glance. */
    const p = (view === 'author' && pct > 0) ? Math.max(0, Math.min(100, Number(pct))) : 0;
    return '<div class="nd-meter">' +
      '<span class="nd-mlabel">' + esc(I18N.t(labelKey)) + '</span>' +
      '<span class="nd-bar' + (cls ? ' ' + cls : '') + '"><i style="width:' + n + '%"></i>' +
      (p ? '<u class="nd-pool" style="left:' + n + '%;width:' + ((100 - n) * p / 100) +
           '%" title="' + esc(I18N.t('play.pool_next', { n: p })) + '"></u>' : '') +
      '</span>' +
      (view === 'author' ? '<span class="nd-mnum">' + n + '</span>' : '') +
      '</div>';
  }

  function row(labelKey, valueHtml) {
    return '<div class="nd-row"><span class="nd-rlabel">' + esc(I18N.t(labelKey)) + '</span>' +
           '<span class="nd-rval">' + valueHtml + '</span></div>';
  }

  // A tracked count that only MEANS something once it leaves zero (mindbreak, resentment). The hot
  // colour is the whole signal, so spending it on a zero would flatten the one distinction the row
  // exists to make — the value is shown either way, dimmed until there is something to say.
  function warnNum(v) {
    const n = Number(v) || 0;
    return n ? '<b class="nd-warn">' + n + '</b>' : '<span class="ns-zero">0</span>';
  }

  // The private arc, author view only — same shape as the Edit roster so the two read alike.
  function steps(n) {
    return '<div class="nd-steps">' + n.plan.map((s, i) => {
      const meta = (n.plan_meta || [])[i] || {};
      const cls  = i === n.plan_step ? 'now' : (i < n.plan_step ? 'done' : '');
      const gate = (i === n.plan_step && meta.waits_for)
        ? '<span class="nd-gate">⏳ ' + esc(meta.waits_for) + '</span>' : '';
      return '<div class="nd-step ' + cls + '">' + esc(s) + gate + '</div>';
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
    const shown = n.name || n.descriptor || n.npc_id;
    const chips = [];
    // 🆕 การ์ดที่เรื่องเพิ่งพาเข้ามา — มาก่อน "ในฉาก" เพราะเป็นข่าวที่ผู้อ่านยังไม่รู้ ส่วน "ในฉาก"
    // เขาเห็นจากบทอยู่แล้ว. เซิร์ฟเวอร์เป็นคนตัดสินว่ายัง fresh ไหม (อนุมานจาก born_turn) และป้าย
    // หมดอายุเองใน CAST_FRESH_TURNS เทิร์น ⇒ ฝั่งจอไม่ต้องจำว่าเคยอ่านแล้วหรือยัง
    if (n.fresh) chips.push('<span class="nd-chip fresh">' + esc(I18N.t('play.cast_fresh')) + '</span>');
    if (n.in_scene) chips.push('<span class="nd-chip live">' + esc(I18N.t('play.cast_here')) + '</span>');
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
    if (n.relation) h += '<div class="nd-rel">' + esc(n.relation) + '</div>';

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
      if (n.todo_now) h += row('play.cast_doing', esc(n.todo_now));
      if (n.away_minutes != null) h += row('play.cast_away', esc(awayText(n.away_minutes)));
      if (n.todo_done && n.todo_done.length)
        h += row('play.cast_did', '<span class="nd-sub">' + esc(n.todo_done.join(' · ')) + '</span>');
      if (view === 'author') {
        if (n.goal) h += row('edit.roster_goal', esc(n.goal));
        if (n.plan && n.plan.length) h += row('edit.roster_plan', steps(n));
      }
      // A card for someone the story has never had in a room has no place, no clock and no errand
      // to show — and rendered as a bare name it reads as a panel that failed rather than as an
      // honest "nothing has happened to them yet" (22 of the 32 offscreen cast on disk, measured
      // 2026-08-30). It also must not claim their state is FROZEN: nothing was ever running.
      h += '<div class="nd-sub nd-frozen">' +
           esc(I18N.t(n.unmet ? 'play.cast_unmet' : 'play.cast_frozen')) + '</div>';
      return h + '</article>';
    }

    if (n.mood) h += '<div class="nd-mood">' + esc(n.mood) + '</div>';

    h += bar('play.cast_trust', n.trust) + bar('play.cast_affection', n.affection, 'warm');
    const hid = n.hidden;
    if (hid) {                                   // author view + the mature layer is on
      // The composite state, one line, and only when the engine found one. The full band list is
      // on the sheet: this card is repainted for the whole cast on every settled turn, and a list
      // of people should say what KIND of thing each bond is, not read out its instruments.
      if (hid.combo) h += '<div class="nd-combo">' + esc(hid.combo) + '</div>';
      h += bar('play.cast_desire', hid.desire, 'warm') + bar('play.cast_fear', hid.fear, 'cold');
      if (hid.resentment) h += row('play.cast_resentment', '<b class="nd-warn">' + hid.resentment + '</b>');
      if (hid.compliance) h += row('play.cast_compliance', esc(hid.compliance));
    }
    // The body, same rows the PC card uses — a character's clothing and posture are things the
    // reader watched happen, so they are not gated behind the author view.
    const b = n.body;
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

    if (view === 'author') {
      if (n.goal) h += row('edit.roster_goal', esc(n.goal));
      if (n.plan && n.plan.length) h += row('edit.roster_plan', steps(n));
      if (n.todo && n.todo.length) h += row('edit.roster_todo', esc(n.todo.join(' · ')));
    }
    if (n.threads && n.threads.length)
      h += row('play.cast_threads', '<span class="nd-sub">' + esc(n.threads.join(' · ')) + '</span>');
    if (n.encounters) h += row('play.cast_encounters', String(n.encounters));
    return h + '</article>';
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
  function needChips(pc) {
    const out = Object.entries(pc.needs || {});
    if (pc.pain) out.push(['pain', pc.pain]);       // ความเจ็บมาแยกคีย์ เพราะคำนวณสด ไม่ใช่มิเตอร์
    if (!out.length) return '';
    return '<div class="nd-needs">' + out.map(([axis, code]) =>
      '<span class="nd-need" title="' + esc(I18N.t('play.need_' + axis)) + '">' +
      '<i>' + (NEED_ICON[axis] || '') + '</i>' + esc(I18N.t('play.need_' + code)) +
      '</span>').join('') + '</div>';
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
    h += needChips(pc);                        // silent on an ordinary turn — see needChips
    if (pc.mood)   h += row('play.cast_mood', esc(pc.mood));
    if (pc.dress)  h += row('play.cast_dress', esc(pc.dress));
    if (pc.outfit) h += outfitChips(pc.outfit);
    if (pc.removed_at)    h += row('play.cast_removed', esc(pc.removed_at));
    if (pc.position_with && pc.position_with.length)
      h += row('play.cast_position', esc(pc.position_with.join(' · ')));
    if (pc.grooming) h += row('play.cast_grooming', esc(pc.grooming));
    // The permanent, rise-only tracks are an engine readout rather than something the body is
    // doing right now — they belong with the rest of the author's instruments. (`deviancy` and
    // the trauma row were removed 2026-08-08 with the engine values behind them.)
    if (pc.mature && view === 'author' && pc.exp)
      h += bar('play.cast_exp_intimacy', pc.exp.intimacy, 'warm') +
           bar('play.cast_exp_exposure', pc.exp.exposure, 'warm');
    return h + '</article>';
  }

  // Which half of the cast the drawer is showing — เจ้านายเคาะ 2026-08-09: two panes the reader
  // switches between, not two headings stacked in one scroll. The distinction earns the control
  // because the two lists answer different questions and are read at different times: who is in
  // this scene is glanced at constantly mid-turn, while who is out there and what they are doing is
  // looked UP. Stacked, the second list pushes the first off screen the moment a cast grows.
  // Module-level so a repaint (every settled turn) does not throw the reader back to the first pane.
  let castTab = 'here';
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

  function paint(d) {
    lastData = d;
    paintWhen(d.when);              // หัวลิ้นชักก่อน — มันอธิบายเทิร์นเดียวกับทุกอย่างใต้มัน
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

  function sheetTimbre(n) {
    const vo  = n.voice || {};
    const cur = String(vo.timbre || '').trim().toLowerCase();
    const on  = TIMBRES.indexOf(cur) >= 0 ? cur : '';
    const opt = (v) =>
      '<button type="button" class="nt-opt' + (on === v ? ' on' : '') + '" data-tb="' + esc(v) +
      '" aria-pressed="' + (on === v ? 'true' : 'false') + '">' +
      esc(I18N.t(v ? 'play.timbre_' + v : 'play.timbre_none')) + '</button>';
    return '<div class="ns-field nt-wrap" data-npc="' + esc(n.npc_id) + '" data-cur="' + esc(on) + '">' +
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

  async function postTimbre(nid, body) {
    // No `campaign` here on purpose — campaignctx.js wraps fetch and addresses every /api/* call to
    // the campaign this page is bound to, rebuilding the Request so a POST stays a POST.
    const r = await fetch('/api/npcs/' + encodeURIComponent(nid) + '/timbre',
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
      await postTimbre(wrap.dataset.npc, { timbre: val, melodic: val ? !!melodic : false });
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
     Words are printed as the engine spells them. They are English by เจ้านาย's own call ("ใช้อังกฤษ
     ล้วนเลยจะได้เสถียร") and translating them here would invent a second set of names for the same
     state — the exact split this section was added to close. */
  function sheetSpecial(n) {
    const hid = n.hidden || {};
    const words = hid.status || [];
    if (!words.length && !hid.skill_top) return '';
    let inner = '';
    if (words.length) {
      inner += '<div class="nsx-wrap">' + words.map((w) => {
        const isCombo = hid.combo && (w === hid.combo);
        return '<span class="nsx ' + (isCombo ? 'nsx-combo' : 'nsx-mid') + '">' + esc(w) + '</span>';
      }).join('') + '</div>';
      if (hid.combo && hid.combo_covers && hid.combo_covers.length) {
        inner += '<div class="ns-meta">' + esc(I18N.t('play.combo_covers', {
          name: hid.combo,
          list: hid.combo_covers.map((k) => I18N.t('play.cast_' + k)).join(' · ')
        })) + '</div>';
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
    let inner = bar('play.cast_trust', n.trust, '', pp.trust) +
                bar('play.cast_affection', n.affection, 'warm', pp.affection);
    if (hid) {
      // v5 · ความชอบ sits with trust/affection because it is the third axis of the same question
      // (do they rely on you · are they attached to you · do they enjoy you), and reading it away
      // from the other two is what would make it look like a duplicate of affection.
      // `liking` ย้ายจาก hidden ขึ้นชั้นบนของใบ (2026-08-24) — ประตูเท่าเดิม (author เท่านั้น)
      // จึงยังเช็ค != null แบบเดิมได้: มุมผู้เล่นไม่ได้คีย์นี้มาตั้งแต่ต้นทาง
      if (n.liking != null) inner += bar('play.cast_liking', n.liking, 'warm', pp.liking);
      inner += bar('play.cast_desire', hid.desire, 'warm', pp.desire) +
               bar('play.cast_fear', hid.fear, 'cold');
      /* The costly ones. These used to be drawn only when off zero, and for this screen the
         reasoning ("a column of zeroes is noise") had it exactly backwards: every one of them IS
         zero in every real save, so the whole v5 layer เจ้านาย designed drew nothing at all and
         read as never shipped. เจ้านายเคาะ 2026-08-09 — show them whenever the layer is on.
         A zero is drawn plainly: no warn colour, and `bar` already omits the pool sliver at 0. So
         "the engine is tracking this and it has not moved" and "this is happening now" still look
         nothing alike, which is the only thing hiding them was buying. */
      if (hid.submission != null) inner += bar('play.cast_submission', hid.submission, 'cold', pp.submission);
      if (hid.shame      != null) inner += bar('play.cast_shame', hid.shame, 'cold');
      if (hid.corruption != null) inner += bar('play.cast_corruption', hid.corruption, 'cold', pp.corruption);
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
    const shown = n.name || n.descriptor || n.npc_id;
    sheetName.textContent = shown;
    const chips = [];
    if (n.descriptor && n.name) chips.push('<div class="nd-desc">' + esc(n.descriptor) + '</div>');
    if (n.mood) chips.push('<div class="nd-mood">' + esc(n.mood) + '</div>');
    sheetBody.innerHTML = (chips.length ? '<div class="ns-block">' + chips.join('') + '</div>' : '') +
      sheetSpecial(n) + sheetState(n) + sheetSens(n) + sheetSkill(n) + sheetFinish(n) +
      sheetIdentity(n) + sheetPsyche(n) + sheetAgenda(n) + sheetBond(n);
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
    sheet = $('#nd-sheet'); sheetName = $('#nd-sheet-name'); sheetBody = $('#nd-sheet-body');
    sheetBack = $('#nd-sheet-back');
    if (!drawer || !tab) return;
    tab.addEventListener('click', () => setOpen(!open));
    $('#nd-close').addEventListener('click', () => setOpen(false));
    $('#nd-reload').addEventListener('click', () => refresh(true));   // always a way out by hand
    eye.addEventListener('click', () => setView(view === 'author' ? 'player' : 'author'));
    // Delegated, because the list is rebuilt wholesale on every repaint and per-card listeners
    // would have to be rebound with it (and leaked if one repaint were ever missed).
    list.addEventListener('click', (e) => {
      // Tabs first: they live inside the same rebuilt subtree, and a tab is not a card.
      const t = e.target.closest('.nd-tab');
      if (t) {
        if (t.dataset.tab !== castTab) { castTab = t.dataset.tab; if (lastData) paint(lastData); }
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
    sheetBack.addEventListener('click', closeSheet);
    // Delegated for the same reason the list is: the sheet body is rebuilt wholesale by paintSheet
    // on every open AND on every settled turn, so anything bound to its children would be rebound
    // each time (and would go quietly dead the first time a repaint was missed).
    sheetBody.addEventListener('click', (e) => {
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

  return { refresh, setEnabled, start, isOpen: () => open };
})();
