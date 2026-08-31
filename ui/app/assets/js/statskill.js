/* ===== PulsarPrime — Wingman ▸ Character ▸ skill drawer (PPStatSkill) =====
   เจ้านายสั่ง 2026-08-24: *"โหมดวิงแมน โหมดย่อยตัวละคร ให้เพิ่มแท็บลักษณะคล้ายแท็บของสเตตัส
   ตัวละครในโหมดเล่น… เป็นช่องที่เขียนชื่อสกิลและรายละเอียดการทำงาน เมื่อกดเข้าไปจะแสดงการ์ด
   ตัวละครขึ้นมาเป็นรายชื่อ เราเลือกรายชื่อตัวละครที่เราต้องการแก้ไข…"*

   🚧 รอบแรก (08-24) เป็น **ภาพร่างที่กดได้จริง** เท่านั้นตามที่สั่ง — ปุ่มส่งไม่เขียนอะไรลงดิสก์เลย
   ✅ **เฟส A · 2026-08-30: ส่งจริงแล้ว** (เจ้านาย: *"ตัวละครที่ฉันสร้างให้มีสถานะตาย ในระบบยัง
      ถือว่ามีชีวิตอยู่ เพราะวิงแมนกำหนดสถานะไม่ได้ รวมไปถึงเวลาสร้างก็ยังกำหนดสเตตัสตามข้อมูล
      ตัวละครไม่ได้เลย"*) ⇒ `doSend()` ยิง `POST /api/npcs/<id>/stats` และ `…/sex` ของจริง
      · เพิ่มหมวด **สภาพภายใน** (desire/fear) + **ค่าเชิงลึก** (submission/shame/corruption)
      · เพิ่ม **เพศ** และ **วันเกิด** ที่หัวใบ
      🔴 **เงื่อนไข +/- ยังเป็นของเฟส B** — แผงเก็บให้แล้ว เครื่องรับแล้ว แต่ยังไม่มีตัวตีความ
         ⇒ กดส่งแล้วต้องรายงานตรง ๆ ว่า "ยังไม่ได้ลง n ข้อ" ห้ามกลืนเงียบ

   ทำไมสามชั้นไม่ใช่สองชั้น: ลิ้นชักในหน้าเล่นมี ลิสต์ → ใบตัวละคร. อันนี้มี **สกิล → ลิสต์ →
   ใบตัวละคร** เพราะเจ้านายอธิบายชั้นบนสุดไว้ชัดว่าเป็น "ช่องที่เขียนชื่อสกิลและรายละเอียดการ
   ทำงาน" — มันคือที่ที่จะมีสกิลตัวที่สองมายืนวันหลัง ถ้าตัดทิ้งตอนนี้ก็ต้องรื้อเพิ่มทีหลัง.

   ดีไซน์ยืมของลิ้นชักหน้าเล่นมาตรง ๆ (.npc-drawer / .nd-*) ตามที่สั่งว่า *"แค่นำมาใช้ดีไซน์
   คล้ายกันเฉยๆ"* — ใช้คลาสเดิมซ้ำ ไม่ก็อปปี้ CSS มาอีกชุด. ของใหม่จริง ๆ อยู่ในตระกูล .sk-* */
window.PPStatSkill = (function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const T = (k, v) => (window.I18N ? I18N.t(k, v) : k);

  /* ── หมวด ────────────────────────────────────────────────────────────────────────────────
     เจ้านายสั่ง 2026-08-24: *"เพิ่ม ความไว และความชำนาญ โดยแบ่งเป็นหมวดให้หาง่าย"*.
     23 แถบเลื่อนในลิ้นชักกว้าง 268px คือลิสต์ที่หาอะไรไม่เจอ ⇒ ยุบเป็นหมวดพับได้ กางทีละหมวด —
     ท่าเดียวกับที่แถบเรื่องในหน้าเล่นใช้ตอนยุบ 7 ปุ่มเหลือ 3 (story_panel).

     🔑 สามหมวดนี้ *ไม่ใช่ของชนิดเดียวกัน* และนั่นคือเหตุผลที่ต้องแยก ไม่ใช่แค่เรื่องพื้นที่:
       · ความสัมพันธ์ = มิเตอร์ที่ขยับเองทุกเทิร์นระหว่างเล่น  → ตั้งค่า = ตั้ง "ตอนนี้อยู่ตรงไหน"
       · ความไว/ความชำนาญ = **เมล็ด** ที่ตั้งครั้งเดียวแล้วเครื่องไม่แตะอีก (`body_sens_src` /
         `skill_src` เป็นตราที่บอกว่าใครตั้ง — ตั้งแล้วห้ามเขียนทับ) → ตั้งค่า = ตั้ง "เขาเกิดมาแบบไหน"
     ⇒ เงื่อนไข +/- จึงมีเฉพาะหมวดแรก: เงื่อนไขคือกฎที่เดินทุกเทิร์น และเมล็ดไม่มีเทิร์นให้เดิน. */
  const SENS_SEXED = { gen_core: 1, gen_tip: 1 };

  const GROUPS = [
    { id: 'rel', title: 'edit.sk_g_rel', note: 'edit.sk_g_rel_note', cond: true, src: null,
      axes: [
        { key: 'trust',     label: 'play.cast_trust',     from: 'sheet'  },
        { key: 'affection', label: 'play.cast_affection', from: 'sheet'  },
        // ทั้งสามอยู่ชั้นบนของ *ใบเดี่ยว* — ลิสต์มีแค่ trust/affection (ตั้งใจ: ลิสต์ถูกจ่ายทุกเทิร์น
        // ต่อทุกตัวละคร) ⇒ ใบเดี่ยวคือแหล่งเดียวที่ครบทั้งสาม
        { key: 'liking',    label: 'play.cast_liking',    from: 'sheet' },
      ] },
    /* สภาพภายใน (เฟส A · 2026-08-30) — เจ้านาย: *"เวลาสร้างก็ยังกำหนดสเตตัสตามข้อมูลตัวละคร
       ไม่ได้เลย"*. ห้าแกนนี้มีที่เก็บ มีตัวเดิน มีตัวอ่านครบมานานแล้ว ขาดแค่ประตูให้คนเขียน.

       🔑 ทำไมแยกเป็น *สอง* หมวดทั้งที่ปลายทางเดียวกัน: `submission`/`shame`/`corruption` เป็น
       แกนของโหมดผู้ใหญ่ (MATURE_ONLY_AXES ฝั่งเครื่อง) และเจ้านายสั่งไว้ 08-24 ว่าของพวกนี้ต้อง
       อยู่ใต้ปุ่มปลดล็อกเดียวกับความไว/ความชำนาญ · ส่วน `desire`/`fear` เดินในทุกแคมเปญ จะเอาไป
       ซ่อนด้วยก็ผิด. ธง `lock` เป็นของ *หมวด* ไม่ใช่ของแถว ⇒ สองหมวดคือรูปที่ถูก
       และ `post` คือสิ่งที่บอกว่าทั้งคู่ไปลงกล่องเดียวกันตอนส่ง */
    { id: 'state', title: 'edit.sk_g_state', note: 'edit.sk_g_state_note', cond: true,
      post: 'state', from: 'state', src: null,
      axes: [
        { key: 'desire', label: 'play.cast_desire' },
        { key: 'fear',   label: 'play.cast_fear' },
      ] },
    { id: 'deep', title: 'edit.sk_g_deep', note: 'edit.sk_g_deep_note', cond: true, lock: true,
      post: 'state', from: 'state', src: null,
      axes: [
        { key: 'submission', label: 'play.cast_submission' },
        { key: 'shame',      label: 'play.cast_shame' },
        { key: 'corruption', label: 'play.cast_corruption' },
      ] },
    // 13 จุด แบ่งย่อยอีกชั้นตามตำแหน่งบนตัว — เรียงแบบนี้เพราะคนหา "หัวนม" ด้วยการนึกว่ามันอยู่ตรงไหน
    // ไม่ใช่ด้วยการไล่ตัวอักษร
    { id: 'sens', title: 'edit.sk_g_sens', note: 'edit.sk_g_sens_note', cond: false, lock: true,
      from: 'body_sens', src: 'body_sens_src',
      bands: [
        { label: 'edit.sk_b_upper', keys: ['ear', 'mouth', 'tongue', 'chest', 'nipple'] },
        { label: 'edit.sk_b_torso', keys: ['skin', 'belly', 'hip', 'thigh', 'butt'] },
        { label: 'edit.sk_b_intim', keys: ['gen_core', 'gen_tip', 'anus'] },
      ] },
    { id: 'skill', title: 'edit.sk_g_skill', note: 'edit.sk_g_skill_note', cond: false, lock: true,
      from: 'skill_seed', src: 'skill_src',
      bands: [
        { label: '', keys: ['touch', 'kiss', 'hand', 'mouth', 'chest', 'body', 'sex'] },
      ] },
  ];

  // ป้ายของแต่ละแถบ. สองจุดกลางเปลี่ยนคำตามเพศ ตัวเลขไม่เปลี่ยน (ดู BODY_SENS_POINTS ฝั่งเครื่อง)
  function axisLabel(g, key, sex) {
    if (g.id === 'sens') {
      return 'play.sens_' + key +
             (SENS_SEXED[key] && (sex === 'f' || sex === 'm') ? '_' + sex : '');
    }
    if (g.id === 'skill') return 'play.act_' + key;
    return key;
  }
  // ชื่อ *เต็ม* ของหนึ่งแถบ ใช้เป็นคีย์ในฉบับร่างและในคำขอ — `mouth` โผล่ทั้งในความไวและความชำนาญ
  // จึงห้ามใช้คีย์เปล่า ๆ ไม่งั้นสองหมวดจะเขียนทับกันเงียบ ๆ
  const slot = (gid, key) => (gid === 'rel' ? key : gid + '.' + key);

  // ทุกแถบที่หมวดนี้ *นิยามไว้* — ใช้ตอนอ่านค่าจากเครื่อง (ตอนนั้นยังไม่มี cur)
  function allAxes(g) {
    return g.axes ? g.axes.map((a) => Object.assign({ gid: g.id }, a))
                  : g.bands.reduce((acc, b) => acc.concat(
                      b.keys.map((k) => ({ gid: g.id, key: k, band: b.label }))), []);
  }
  // เฉพาะแถบที่ *มีค่าจริงมาจากเครื่อง* — ใช้ตอนวาดและตอนประกอบคำขอ.
  // แถบเลื่อนที่ชี้ไปที่ความว่างเปล่าคือคำโกหกที่ลากได้ จึงไม่วาดมันเลย
  function groupAxes(g) {
    return allAxes(g).filter((a) => cur && cur.base[slot(g.id, a.key)] != null);
  }
  const has = (g, k) => !!(cur && cur.base[slot(g.id, k)] != null);

  let drawer, tab, listEl, sheetEl, sheetName, sheetBody;
  let open = false, enabled = false, loading = false, sending = false;
  let level = 'skills';        // skills | cast | sheet
  let cast = null;             // ผลลัพธ์ /api/npcs ที่โหลดล่าสุด
  let cur = null;              // { id, name, base:{axis:number}, val:{axis:number}, cond:{axis:[str]} }
  const drafts = {};           // ค่าที่ยังไม่ส่ง เก็บต่อ npc_id — สลับตัวละครแล้วกลับมาต้องยังอยู่

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) =>
      ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function toast(msg) {
    const t = $('#toast'); if (!t) return;
    t.textContent = msg; t.classList.add('show');
    clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('show'), 2600);
  }

  /* ---------- ชั้น 1 · รายการสกิล ---------- */
  // ตอนนี้มีใบเดียว. เขียนเป็น "ข้อมูล" ไม่ใช่ HTML ตายตัว เพราะใบที่สองจะมาแน่ และตอนนั้น
  // ต้องเป็นการเติมสมาชิกในลิสต์ ไม่ใช่การไปแก้ตัวเรนเดอร์.
  const SKILLS = [
    { id: 'relstats', name: 'edit.sk_relstats_name', desc: 'edit.sk_relstats_desc', ready: true },
  ];

  function paintSkills() {
    listEl.innerHTML =
      '<div class="nd-sect">' + esc(T('edit.sk_sect_skills')) + '</div>' +
      SKILLS.map((s) =>
        '<div class="nd-card sk-card' + (s.ready ? ' open' : ' sk-soon') + '"' +
        (s.ready ? ' tabindex="0" role="button"' : '') + ' data-skill="' + esc(s.id) + '">' +
          '<div class="nd-top"><span class="nd-name">' + esc(T(s.name)) + '</span>' +
            '<span class="nd-chip' + (s.ready ? ' live' : ' dim') + '">' +
              esc(T(s.ready ? 'edit.sk_draft' : 'edit.sk_soon')) + '</span></div>' +
          '<div class="nd-desc">' + esc(T(s.desc)) + '</div>' +
        '</div>').join('');
  }

  /* ---------- ชั้น 2 · รายชื่อตัวละคร ---------- */
  function paintCast() {
    const npcs = (cast && cast.npcs) || [];
    if (!npcs.length) {
      listEl.innerHTML = backBar('skills') +
        '<div class="nd-empty">' + esc(T('edit.sk_no_cast')) + '</div>';
      return;
    }
    listEl.innerHTML = backBar('skills') +
      '<div class="nd-sect">' + esc(T('edit.sk_sect_cast', { n: npcs.length })) + '</div>' +
      npcs.map((n) => {
        const id = n.npc_id || '';
        const dirty = drafts[id] && isDirty(drafts[id]);
        return '<div class="nd-card open" tabindex="0" role="button" data-npc="' + esc(id) + '">' +
          '<div class="nd-top"><span class="nd-name">' + esc(n.name || id) + '</span>' +
            (dirty ? '<span class="nd-chip live">' + esc(T('edit.sk_unsent')) + '</span>' : '') +
          '</div>' +
          (n.descriptor ? '<div class="nd-desc">' + esc(n.descriptor) + '</div>' : '') +
          miniBar('play.cast_trust', n.trust) + miniBar('play.cast_affection', n.affection) +
        '</div>';
      }).join('');
  }
  function miniBar(labelKey, v) {
    if (v == null) return '';
    const n = Math.max(0, Math.min(100, Number(v) || 0));
    return '<div class="nd-meter"><span class="nd-mlabel">' + esc(T(labelKey)) + '</span>' +
      '<span class="nd-bar"><i style="width:' + n + '%"></i></span>' +
      '<span class="nd-mnum">' + n + '</span></div>';
  }
  function backBar(to) {
    return '<div class="sk-back"><button type="button" class="sk-backbtn" data-back="' + to + '">' +
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
      'stroke-linecap="round" stroke-linejoin="round"><path d="M15 18l-6-6 6-6"/></svg>' +
      '<span>' + esc(T('edit.sk_back')) + '</span></button></div>';
  }

  /* ---------- ชั้น 3 · ใบตัวละคร ---------- */
  function isDirty(d) {
    return Object.keys(d.base).some((k) => d.val[k] !== d.base[k]) ||
           JSON.stringify(d.cond || {}) !== JSON.stringify(d.cond0 || {}) ||
           JSON.stringify(d.lock || {}) !== JSON.stringify(d.lock0 || {}) ||
           String(d.sex || '') !== String(d.sex0 || '') ||
           ['year', 'month', 'day'].some((k) =>
             String((d.birth || {})[k] || '') !== String((d.birth0 || {})[k] || ''));
  }

  function paintSheet() {
    if (!cur) return;
    sheetName.textContent = cur.name;
    /* ── ช่องล็อก (เจ้านายสั่ง 2026-08-24): *"ช่วยทำช่องให้กดก่อนเพื่อเปิดมันขึ้นมา จะได้ไม่โจ่งแจ้ง
       เกินไป"* ⇒ หมวดที่ติดธง `lock` **ไม่ถูกวาดลง DOM เลย** จนกว่าจะกด — ไม่ใช่แค่พับไว้.
       เหตุผล: สิ่งที่ต้องไม่โจ่งแจ้งคือ *คำ* ("ความไวของร่างกาย", "หัวนม", "ร่วมเพศ") ไม่ใช่ตัวเลข
       และคำที่พับอยู่ก็ยังอยู่บนจอสำหรับคนที่เหลือบมาเห็น. เทส H2 วัดข้อนี้ตรง ๆ.
       ⚠️ ไม่ใช่สวิตช์ในตั้งค่า — ไม่จำข้ามการโหลดหน้า และไม่มีที่เก็บ. อายุของมันเท่ากับฉบับร่าง
       ของตัวละครใบนั้น: เปิดใบใหม่ = ล็อกใหม่ · ตัวละครอีกคน = ล็อกของตัวเอง.
       🔑 ยกเว้นข้อเดียว: ถ้าฉบับร่างมีของค้างอยู่ในหมวดที่ถูกล็อก ต้องกางเอง — ไม่งั้นป้าย
       "ยังไม่ส่ง" จะชี้ไปที่สิ่งที่มองไม่เห็น ซึ่งแย่กว่าการโจ่งแจ้ง */
    const locked = GROUPS.filter((g) => g.lock && !cur.off[g.id]);
    if (!cur.reveal && locked.some((g) => groupAxes(g).some((a) => {
          const k = slot(g.id, a.key);
          return cur.val[k] !== cur.base[k] || (cur.cond[k] || []).length;
        }))) cur.reveal = true;
    const shown = GROUPS.filter((g) => !g.lock || cur.reveal);
    sheetBody.innerHTML =
      '<div class="sk-note">' + esc(T('edit.sk_sheet_note')) + '</div>' +
      identBlock() +
      shown.map(groupBlock).join('') +
      ((!cur.reveal && locked.length)
        ? '<button type="button" class="sk-lock" id="sk-reveal">' +
            '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" ' +
            'stroke-linecap="round" stroke-linejoin="round">' +
            '<rect x="4" y="10.5" width="16" height="10" rx="2.2"/>' +
            '<path d="M8 10.5V7a4 4 0 0 1 8 0v3.5"/></svg>' +
            '<span class="sk-lname">' + esc(T('edit.sk_locked')) + '</span>' +
            '<span class="sk-gn">' +
              locked.reduce((n, g) => n + groupAxes(g).length, 0) + '</span>' +
          '</button>' +
          '<div class="sk-lhint">' + esc(T('edit.sk_locked_hint')) + '</div>'
        : '') +
      '<div class="sk-actions">' +
        '<button type="button" class="pg-btn ghost" id="sk-reset">' + esc(T('edit.sk_reset')) + '</button>' +
        '<button type="button" class="pg-btn primary" id="sk-send">' + esc(T('edit.sk_send')) + '</button>' +
      '</div>' +
      '<div class="sk-out" id="sk-out" hidden></div>';
  }

  /* เพศ + วันเกิด — สองอย่างที่ *ไม่ใช่* มิเตอร์ จึงไม่เข้าหมวดไหนเลย และอยู่บนสุดเพราะมันเป็น
     ข้อเท็จจริงที่ค่าข้างล่างอ่านต่อ (ป้ายของจุดสงวนเปลี่ยนตามเพศ · อายุคำนวณจากวันเกิด).

     🔑 เพศเปลี่ยนแค่ **คำ** ไม่ใช่ตัวเลข — `BODY_SENS_POINTS` ฝั่งเครื่องไม่แยกเพศเลยสักจุด และ
     งานวิจัยที่ตารางนั้นอ้างบอกว่าไม่ควรแยก. กดแล้วป้ายของ `gen_core`/`gen_tip` เปลี่ยนทันที
     ⇒ ต้องวาดใบใหม่ ไม่ใช่แค่ทาสีปุ่ม */
  const SEXES = [['f', 'edit.sk_sex_f'], ['m', 'edit.sk_sex_m'], ['', 'edit.sk_sex_x']];
  function identBlock() {
    const b = cur.birth || {};
    const moved = String(cur.sex || '') !== String(cur.sex0 || '');
    // 🔑 จงใจ **ไม่ใช้คลาส `.sk-group`** ทั้งที่หน้าตาเหมือนกัน: ไม้บรรทัด UI ที่มีอยู่นับ
    // `.sk-group` เพื่อถามว่า "หมวดค่าสถานะกางอยู่กี่หมวด" (H1/H4/H5/H6/F1) — ก้อนนี้ไม่ใช่หมวด
    // ค่าสถานะ ไม่พับ และไม่มีแถบเลื่อนสักอัน ⇒ ให้มันเข้าไปนับด้วยคือทำให้คำถามนั้นเปลี่ยนความหมาย
    // เงียบ ๆ ทั้งที่ไม่มีอะไรเกี่ยวข้องกัน
    return '<div class="sk-idbox"><div class="sk-idhead">' +
        '<span class="sk-gname">' + esc(T('edit.sk_g_ident')) + '</span></div>' +
      '<div class="sk-gbody">' +
        '<div class="sk-gnote">' + esc(T('edit.sk_g_ident_note')) + '</div>' +
        '<div class="sk-idrow"><span class="sk-rname">' + esc(T('edit.sk_sex')) + '</span>' +
          '<span class="sk-sexes' + (moved ? ' moved' : '') + '">' +
            SEXES.map((sx) =>
              '<button type="button" class="sk-sexb' +
                (String(cur.sex || '') === sx[0] ? ' on' : '') + '" data-sex="' + esc(sx[0]) +
                '">' + esc(T(sx[1])) + '</button>').join('') +
          '</span></div>' +
        '<div class="sk-idrow"><span class="sk-rname">' + esc(T('edit.sk_birth')) + '</span>' +
          '<span class="sk-birth">' +
            ['day', 'month', 'year'].map((k) =>
              '<input type="text" inputmode="numeric" class="sk-bin" data-b="' + k + '" ' +
              'value="' + esc(b[k] == null ? '' : b[k]) + '" ' +
              'placeholder="' + esc(T('edit.sk_b_' + k)) + '" ' +
              'aria-label="' + esc(T('edit.sk_b_' + k)) + '">').join('') +
          '</span></div>' +
        '<div class="sk-gnote">' + esc(T('edit.sk_birth_note')) + '</div>' +
      '</div></div>';
  }

  /* หนึ่งหมวด: หัวพับได้ + จำนวนแถบ + จำนวนที่ขยับแล้ว.
     กางทีละหมวด — 23 แถบกางพร้อมกันในลิ้นชัก 268px คือการเลื่อนหาอย่างเดียว. ตัวเลข "ขยับแล้ว n"
     บนหัวมีไว้เพื่อให้หมวดที่พับอยู่ยัง *พูดได้* ว่ามีของค้างข้างใน ไม่งั้นพับแล้วของหาย. */
  function groupBlock(g) {
    const axes = groupAxes(g);
    if (!cur.off[g.id] && !axes.length) cur.off[g.id] = true;   // อ่านไม่ได้สักแถบ = พูดว่าไม่มี
    const openG = (cur.openG === g.id);
    const moved = axes.filter((a) => cur.val[slot(g.id, a.key)] !== cur.base[slot(g.id, a.key)]).length +
                  axes.filter((a) => (cur.cond[slot(g.id, a.key)] || []).length).length;
    if (cur.off[g.id]) {
      return '<div class="sk-group off"><div class="sk-ghead"><span class="sk-gname">' +
        esc(T(g.title)) + '</span><span class="sk-goff">' + esc(T('edit.sk_g_off')) +
        '</span></div><div class="sk-gnote">' + esc(T('edit.sk_g_off_why')) + '</div></div>';
    }
    // เครื่องคืนได้แค่ bio/roll/none — ที่มาที่ไม่รู้จักต้องเงียบ ไม่ใช่พ่นคีย์ดิบขึ้นจอ
    const SRC_OK = { roll: 1, bio: 1, none: 1 };
    const srcKey = (g.src && SRC_OK[cur.srcs[g.src]]) ? cur.srcs[g.src] : '';
    return '<div class="sk-group' + (openG ? ' on' : '') + '" data-group="' + g.id + '">' +
      '<button type="button" class="sk-ghead" data-g="' + g.id + '" aria-expanded="' + openG + '">' +
        '<svg class="sk-gcar" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
        'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>' +
        '<span class="sk-gname">' + esc(T(g.title)) + '</span>' +
        (moved ? '<span class="sk-gmoved">' + moved + '</span>' : '') +
        '<span class="sk-gn">' + axes.length + '</span>' +
      '</button>' +
      (openG
        ? '<div class="sk-gbody">' +
            '<div class="sk-gnote">' + esc(T(g.note)) +
              (srcKey ? ' · ' + esc(T('edit.sk_src_' + srcKey)) : '') + '</div>' +
            (g.axes ? g.axes.map((a) => axisBlock(g, a)).join('')
                    : g.bands.map((b) => {
                        const ks = b.keys.filter((k) => has(g, k));
                        if (!ks.length) return '';
                        return (b.label ? '<div class="sk-band">' + esc(T(b.label)) + '</div>' : '') +
                          '<div class="ns-block sk-rows">' +
                          ks.map((k) => axisRow(g, k)).join('') + '</div>';
                      }).join('')) +
          '</div>'
        : '') +
    '</div>';
  }

  // แถวเต็ม (ความสัมพันธ์): แถบเลื่อน + ช่องเงื่อนไข
  function axisBlock(g, a) {
    const k = slot(g.id, a.key), now = cur.val[k], was = cur.base[k];
    const cond = cur.cond[k] || [];
    // เลขเดิมโชว์ไว้เสมอเมื่อมันต่างจากที่ลากอยู่ — ไม่งั้นลากไปแล้วไม่มีทางรู้ว่าเดิมเท่าไร
    // และ "ปรับค่า" ที่มองไม่เห็นจุดตั้งต้นคือการปรับแบบตาบอด
    return '<div class="ns-block sk-axis" data-axis="' + esc(k) + '">' +
      '<div class="sk-axhead"><span class="sk-axname">' + esc(T(a.label)) + '</span>' +
        '<span class="sk-axnum' + (now !== was ? ' moved' : '') + '">' + now +
          (now !== was ? '<em>' + esc(T('edit.sk_was', { n: was })) + '</em>' : '') + '</span></div>' +
      '<input type="range" class="sk-range" min="0" max="100" step="1" value="' + now +
        '" data-axis="' + esc(k) + '" aria-label="' + esc(T(a.label)) + '">' +
      '<div class="sk-condhead">' + esc(T('edit.sk_cond_head')) + '</div>' +
      '<div class="sk-chips">' + (cond.length
        ? cond.map((c, i) =>
            '<span class="sk-chip ' + (c.charAt(0) === '-' ? 'down' : 'up') + '">' +
              '<b>' + esc(c.charAt(0)) + '</b>' + esc(c.slice(1)) +
              '<button type="button" class="sk-chipx" data-axis="' + esc(k) + '" data-i="' + i +
              '" aria-label="' + esc(T('edit.sk_cond_remove')) + '">×</button></span>').join('')
        : '<span class="sk-chip-none">' + esc(T('edit.sk_cond_none')) + '</span>') + '</div>' +
      '<input type="text" class="sk-condin" data-axis="' + esc(k) + '" ' +
        'placeholder="' + esc(T('edit.sk_cond_ph')) + '">' +
      /* ── ช่องปลดล็อก (เฟส B) ────────────────────────────────────────────────────────────
         🔑🔑 **ไม่มีสวิตช์ล็อกแยก และนั่นคือดีไซน์** — เขียนบรรทัดนี้ = ล็อกแกนนี้ไว้จนกว่า
         เรื่องจะทำให้มันเกิด · ลบบรรทัดนี้ = ปลด. สวิตช์ที่แยกจากเงื่อนไขจะสร้างสถานะที่ขัดกันเอง
         ได้ทันที ("ล็อกอยู่ แต่ไม่มีอะไรปลดมันได้") = แกนที่ตายถาวรโดยไม่มีใครตั้งใจ
         และกฎประจำบ้านก็ห้ามแถมสวิตช์กับของใหม่อยู่แล้ว (มี 33 ตัว) */
      '<div class="sk-condhead">' + esc(T('edit.sk_lock_head')) +
        (cur.gates && cur.gates[a.key] && cur.gates[a.key].locked
          ? '<b class="sk-lockon">' + esc(T('edit.sk_lock_on')) + '</b>'
          : (String((cur.lock || {})[k] || '').trim()
              ? '<b class="sk-lockoff">' + esc(T('edit.sk_lock_open')) + '</b>' : '')) +
      '</div>' +
      '<input type="text" class="sk-lockin" data-axis="' + esc(k) + '" ' +
        'value="' + esc((cur.lock || {})[k] || '') + '" ' +
        'placeholder="' + esc(T('edit.sk_lock_ph')) + '">' +
    '</div>';
  }

  // แถวกระชับ (ความไว/ความชำนาญ): ชื่อ + แถบ + เลข บรรทัดเดียว — 13 แถวต้องอ่านรวดเดียวได้
  function axisRow(g, key) {
    const k = slot(g.id, key), now = cur.val[k], was = cur.base[k];
    const lbl = T(axisLabel(g, key, cur.sex));
    return '<div class="sk-row' + (now !== was ? ' moved' : '') + '" data-axis="' + esc(k) + '">' +
      '<span class="sk-rname">' + esc(lbl) + '</span>' +
      '<input type="range" class="sk-range slim" min="0" max="100" step="1" value="' + now +
        '" data-axis="' + esc(k) + '" aria-label="' + esc(lbl) + '">' +
      '<span class="sk-rnum">' + now + '</span>' +
    '</div>';
  }

  /* เงื่อนไขหนึ่งบรรทัด → เก็บเป็นสตริงที่ *ขึ้นต้นด้วย + หรือ - เสมอ*.
     เจ้านายเขียนตัวอย่างมาเป็น `+ชอบคนที่ปกป้องผู้อื่น` ⇒ เครื่องหมายคือส่วนหนึ่งของข้อความ ไม่ใช่
     ฟิลด์แยก. ทำให้มันเป็นฟิลด์แยกจะแปลว่าต้องมีสวิตช์ +/- อีกตัวบนจอ ซึ่งผิดจากที่สั่งมา.
     ไม่ใส่เครื่องหมาย = ตีความเป็น + เพราะนั่นคือสิ่งที่คนพิมพ์คำว่า "ชอบ…" ตั้งใจจะสื่อ. */
  function addCond(axis, raw) {
    const s = String(raw || '').trim();
    if (!s) return false;
    const sign = (s.charAt(0) === '-' || s.charAt(0) === '+') ? s.charAt(0) : '+';
    const body = (s.charAt(0) === '-' || s.charAt(0) === '+') ? s.slice(1).trim() : s;
    if (!body) return false;
    const list = cur.cond[axis] || (cur.cond[axis] = []);
    const line = sign + body;
    if (list.indexOf(line) >= 0) return false;      // ซ้ำคำเดิม = ไม่ได้เพิ่มอะไร
    list.push(line);
    return true;
  }

  /* ---------- ประกอบคำขอ ---------- */
  function draftPayload() {
    // แยกก้อนตามหมวด เพราะปลายทางคนละที่: ความสัมพันธ์+สภาพภายในลง Relationships.json ·
    // ความไวลง Profile.json · ความชำนาญลง Relationships.json แต่คนละคีย์
    // 🔑 คีย์ที่ส่งคือ `g.post || g.id` — สองหมวดบนจอ (`state`/`deep`) ลงกล่องเดียวกันฝั่งเครื่อง
    // เพราะการแบ่งนั้นเป็นเรื่องของ *ปุ่มปลดล็อก* ไม่ใช่ของที่เก็บ ⇒ ต้องรวมกัน ไม่ใช่ทับกัน
    const out = { skill: 'relstats', npc_id: cur.id, name: cur.name };
    GROUPS.forEach((g) => {
      if (cur.off[g.id]) return;
      const box = g.post || g.id;
      const stats = {}, cond = {};
      groupAxes(g).forEach((a) => {
        const k = slot(g.id, a.key);
        if (cur.val[k] !== cur.base[k]) stats[a.key] = cur.val[k];
        if (JSON.stringify(cur.cond[k] || []) !== JSON.stringify((cur.cond0 || {})[k] || []))
          cond[a.key] = (cur.cond[k] || []).slice();   // [] = "ลบทิ้งหมด" ซึ่งต้องส่งไปด้วย
      });
      if (Object.keys(stats).length) {
        const dst = (out.stats || (out.stats = {}));
        dst[box] = Object.assign(dst[box] || {}, stats);
      }
      // ส่งเฉพาะแกนที่ *เปลี่ยนจากที่เก็บไว้* — ส่งของเดิมกลับไปทุกครั้งคือเขียนทับด้วยตัวเอง
      // และ (สำหรับบรรทัดปลดล็อก) จะรีเซ็ต `opened` ทุกครั้งที่กดส่ง
      if (Object.keys(cond).length) {
        const dst = (out.conditions || (out.conditions = {}));
        dst[box] = Object.assign(dst[box] || {}, cond);
      }
      const lk = {};
      groupAxes(g).forEach((a) => {
        const k = slot(g.id, a.key);
        const now = String((cur.lock || {})[k] || '').trim();
        if (now !== String((cur.lock0 || {})[k] || '').trim()) lk[a.key] = now;
      });
      if (Object.keys(lk).length) {
        const dst = (out.unlock || (out.unlock = {}));
        dst[box] = Object.assign(dst[box] || {}, lk);
      }
    });
    const bd = birthPayload();
    if (bd) out.birth = bd;
    return out;
  }
  // วันเกิดส่งก็ต่อเมื่อ *เปลี่ยนจากของเดิม* — ส่งของเดิมกลับไปทุกครั้งจะประทับ `age_day` ใหม่
  // ทุกครั้งที่กดส่ง ซึ่งเลื่อน "วันที่เล่าถึงอายุนี้" ไปเรื่อย ๆ โดยไม่มีใครสั่ง
  function birthPayload() {
    if (!cur || !cur.birth) return null;
    const same = ['year', 'month', 'day'].every((k) =>
      String(cur.birth[k] || '') === String((cur.birth0 || {})[k] || ''));
    if (same) return null;
    const out = {};
    ['year', 'month', 'day'].forEach((k) => {
      const v = String(cur.birth[k] || '').trim();
      if (v !== '') out[k] = parseInt(v, 10);
    });
    return out;                       // {} = "ลบวันเกิดที่เคยตั้งไว้" ซึ่งเครื่องรับรู้
  }

  /* ส่งจริง (เฟส A · 2026-08-30). สองปลายทาง เพราะเพศมีประตูของตัวเองอยู่แล้วที่เขียน
     `sex_src:"manual"` ถูก — เปิดประตูที่สองให้ฟิลด์เดียวกันคือสองนิยามที่รอวันเถียงกัน.
     🔑 ยิงเพศ *ก่อน* แล้วค่อยยิงค่าสถานะ: ถ้าลำดับกลับกันแล้วเพศพัง เราจะเพิ่งเขียนค่าความไวด้วย
     ป้ายเพศเก่าไปแล้ว · และรายงานผลต้องแยกเป็นรายการ ไม่ใช่ "สำเร็จ/ล้มเหลว" ก้อนเดียว —
     คำขอสองใบที่สำเร็จคนละครึ่งเป็นสถานะที่เกิดได้จริง และคนต้องอ่านออกว่าครึ่งไหน */
  async function doSend() {
    if (!cur || sending) return;
    const p = draftPayload();
    const cnt = (o, f) => Object.keys(o || {}).reduce((n, g) => n + f(o[g]), 0);
    const nStats = cnt(p.stats, (x) => Object.keys(x).length);
    const nCond  = cnt(p.conditions, (x) => Object.keys(x).reduce((n, k) => n + x[k].length, 0));
    const nLock = cnt(p.unlock, (x) => Object.keys(x).length);
    const sexChanged = String(cur.sex || '') !== String(cur.sex0 || '');
    const nBirth = p.birth ? 1 : 0;
    if (!nStats && !nCond && !nLock && !sexChanged && !nBirth) {
      toast(T('edit.sk_nothing')); return;
    }
    sending = true;
    const btn = $('#sk-send');
    if (btn) { btn.disabled = true; btn.textContent = T('edit.sk_sending'); }
    const done = [], failed = [];
    const post = async (url, body) => {
      const r = await fetch(url, { method: 'POST', cache: 'no-store',
                                   headers: { 'Content-Type': 'application/json' },
                                   body: JSON.stringify(body) });
      let d = null;
      try { d = await r.json(); } catch (e) { d = null; }
      if (!r.ok || !d || d.ok !== true) throw new Error((d && d.error) || ('HTTP ' + r.status));
      return d;
    };
    const id = encodeURIComponent(cur.id);
    try {
      if (sexChanged) {
        await post('/api/npcs/' + id + '/sex', { sex: cur.sex || '' });
        done.push(T('edit.sk_done_sex'));
      }
    } catch (e) { failed.push(T('edit.sk_done_sex') + ': ' + e.message); }
    if (nStats || nBirth || nCond || nLock) {
      try {
        const d = await post('/api/npcs/' + id + '/stats',
                             { stats: p.stats, birth: p.birth,
                               conditions: p.conditions, unlock: p.unlock });
        const w = d.wrote || {};
        const nw = ['rel', 'state', 'sens', 'skill'].reduce((n, k) => n + (w[k] || 0), 0);
        if (nw)              done.push(T('edit.sk_done_stats', { n: nw }));
        if (w.birth != null) done.push(T('edit.sk_done_birth'));
        if (w.gates != null) done.push(T('edit.sk_done_gates', { n: w.gates }));
      } catch (e) { failed.push(T('edit.sk_done_stats', { n: nStats }) + ': ' + e.message); }
    }
    sending = false;
    if (!failed.length) {
      // ✅ ค่าที่ส่งสำเร็จกลายเป็น *ฐานใหม่* — ไม่งั้นแถบยังขึ้น "เดิม N" ค้างอยู่ทั้งที่ดิสก์
      // เปลี่ยนไปแล้ว และป้าย "ยังไม่ส่ง" ในลิสต์จะไม่มีวันดับ
      Object.keys(cur.val).forEach((k) => { cur.base[k] = cur.val[k]; });
      cur.cond0 = JSON.parse(JSON.stringify(cur.cond || {}));
      cur.lock0 = Object.assign({}, cur.lock || {});
      cur.sex0 = cur.sex;
      if (p.birth) cur.birth0 = Object.assign({}, cur.birth);
      cast = null;                    // ลิสต์ถือ trust/affection เก่าอยู่ ⇒ อ่านใหม่ตอนถอยกลับ
    }
    paintSheet();
    const out = $('#sk-out');
    out.hidden = false;
    out.innerHTML =
      '<div class="sk-outhead' + (failed.length ? ' bad' : '') + '">' +
        esc(T(failed.length ? 'edit.sk_out_partial' : 'edit.sk_out_ok')) + '</div>' +
      '<ul class="sk-outlist">' +
        done.map((s) => '<li class="ok">' + esc(s) + '</li>').join('') +
        failed.map((s) => '<li class="bad">' + esc(s) + '</li>').join('') +

      '</ul>';
    out.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    toast(failed.length ? T('edit.sk_out_partial')
                        : T('edit.sk_out_ok_toast', { n: done.length }));
  }

  /* ---------- โหลด / เปลี่ยนชั้น ---------- */
  async function loadCast(force) {
    if (loading) return;
    if (cast && !force) { paintCast(); return; }
    loading = true;
    listEl.innerHTML = '<div class="nd-empty"><span class="ldr"></span></div>';
    try {
      // view=author เพราะแผงนี้เป็นเครื่องมือของ *ผู้เขียน* — มุมผู้เล่นจะไม่มีค่าภายในให้ปรับเลย
      const r = await fetch('/api/npcs?view=author', { cache: 'no-store' });
      cast = r.ok ? await r.json() : { npcs: [] };
    } catch (e) { cast = { npcs: [] }; }
    loading = false;
    if (level === 'cast') paintCast();
  }

  async function openSheet(nid) {
    const row = ((cast && cast.npcs) || []).find((n) => n.npc_id === nid);
    if (!row) return;
    if (drafts[nid]) { cur = drafts[nid]; }
    else {
      // ค่าเริ่มต้นต้องมาจาก *ใบเดี่ยว* ไม่ใช่จากลิสต์ — liking อยู่ใน hidden ของใบเดี่ยวเท่านั้น
      // 🩸 ใบเดี่ยวห่อไว้อีกชั้น: {ok, npc:{…, hidden:{…}}}. ผมอ่าน d.hidden ตรง ๆ รอบแรกแล้วได้
      // undefined ⇒ ตกไปใช้ค่าสำรอง 50 ทั้งที่เซฟจริงมี 96 — และ *ดูเหมือนทำงานได้* ทุกประการ
      // เพราะ 50 เป็นเลขที่สมเหตุสมผล. screenshot จับได้ ไม่ใช่เทส DOM (รอยเดิมของ story_panel).
      let sheetD = {}, hid = {}, missing = false;
      try {
        const r = await fetch('/api/npcs/' + encodeURIComponent(nid) + '?view=author', { cache: 'no-store' });
        const d = r.ok ? await r.json() : null;
        if (!d || !d.npc) throw new Error('no sheet');
        sheetD = d.npc; hid = sheetD.hidden || {};
      } catch (e) { missing = true; console.warn('[statskill] sheet load failed', e); }
      // หมวดจะปิดก็ต่อเมื่อ *เครื่องไม่ส่งก้อนนั้นมาเลย* เท่านั้น — ซึ่งตอนนี้เหลือกรณีเดียวคือ
      // มุมผู้เล่น. แคมเปญใหม่เอี่ยมที่ยังไม่ได้เล่นสักเทิร์นจะได้ค่ากลางของเครื่องมาครบ พร้อม
      // `*_src` ว่าง ที่แปลว่า "ยังไม่มีใครตัดสิน" ⇒ ตั้งได้ทันที ซึ่งคือสิ่งที่เจ้านายสั่งมา
      const off = {};
      const base = {};
      GROUPS.forEach((g) => {
        // ย้ายมาอ่านชั้นบนของใบ (2026-08-24): เดิมอยู่ใน `hidden` ซึ่งเซิร์ฟเวอร์ปิดจนกว่าแคมเปญจะ
        // เปิดชั้นผู้ใหญ่ *และ* สองคนนี้เคยเจอกันแล้ว ⇒ แผงตอนสร้างตั้งค่าไม่ได้เลยจนกว่าจะเล่นไปแล้ว
        const pack = g.from ? sheetD[g.from] : null;
        if (g.from && (!pack || typeof pack !== 'object')) { off[g.id] = true; return; }
        // (ถ้าอ่านได้ไม่ครบสักแถบ groupBlock จะปิดหมวดนั้นเอง — ดู moved/axes ข้างล่าง)
        allAxes(g).forEach((a) => {
          const v = g.from ? pack[a.key]
                           : (a.from === 'sheet' ? sheetD[a.key] : row[a.key]);
          // 🩸 ค่าที่อ่านไม่ได้ต้อง *บอก* ไม่ใช่แอบเป็น 50. และห้ามใช้ 50 เป็นค่าสำรองด้วย —
          // มันบังเอิญเท่ากับ REL_NEUTRAL ของเครื่องพอดี ⇒ จะ "ถูกด้วยเหตุผลที่ผิด" แล้ววันที่
          // เครื่องขยับค่ากลาง ไม่มีใครรู้ว่ามีสำเนาที่สองซ่อนอยู่ตรงนี้ (รอยเดียวกับ due_day)
          if (v == null) { missing = true; return; }
          base[slot(g.id, a.key)] = Math.max(0, Math.min(100, Number(v) || 0));
        });
      });
      if (missing) toast(T('edit.sk_read_partial'));
      // วันเกิดมาในใบเป็น `identity.birth` ({year,month,day}) — ช่องที่ไม่มีต้องว่าง ไม่ใช่ 0.
      // 🩸 ศูนย์ในช่องปีคือคำตอบ ("เกิดปีศูนย์") ส่วนช่องว่างคือ "ยังไม่เคยถูกถาม" — คนละเรื่อง
      const _bth = ((sheetD.identity || {}).birth) || {};
      const birth = {};
      ['year', 'month', 'day'].forEach((k) => {
        birth[k] = (_bth[k] == null || _bth[k] === '') ? '' : String(_bth[k]);
      });
      // ประตูที่เคยตั้งไว้ — ต้องอ่านกลับ ไม่งั้นเปิดใบใหม่แล้วของที่ตั้งไว้หายต่อหน้า
      const gates = (sheetD.gates && typeof sheetD.gates === 'object') ? sheetD.gates : {};
      const cond0 = {}, lock0 = {};
      Object.keys(gates).forEach((ax) => {
        const g = gates[ax] || {};
        const list = (g.plus || []).concat(g.minus || []);
        GROUPS.forEach((gr) => {
          if (!gr.cond) return;
          if (!(gr.axes || []).some((a) => a.key === ax)) return;
          if (list.length) cond0[slot(gr.id, ax)] = list.slice();
          if (g.unlock)    lock0[slot(gr.id, ax)] = g.unlock;
        });
      });
      cur = { id: nid, name: row.name || nid, base: base, off: off, gates: gates,
              lock: lock0, lock0: Object.assign({}, lock0),
              cond0: JSON.parse(JSON.stringify(cond0)),
              sex: String(sheetD.sex || ''), sex0: String(sheetD.sex || ''),
              birth: birth, birth0: Object.assign({}, birth),
              srcs: { body_sens_src: sheetD.body_sens_src || '', skill_src: sheetD.skill_src || '' },
              val: Object.assign({}, base), cond: JSON.parse(JSON.stringify(cond0)),
              openG: 'rel', reveal: false };
      drafts[nid] = cur;
    }
    level = 'sheet';
    paintSheet();
    sheetEl.hidden = false;
  }

  function goto(lv) {
    level = lv;
    sheetEl.hidden = (lv !== 'sheet');
    if (lv === 'skills') { cur = null; paintSkills(); }
    else if (lv === 'cast') { cur = null; loadCast(false); paintCast(); }
  }

  /* ---------- เปิด / ปิด ---------- */
  function setOpen(on) {
    open = !!on && enabled;
    document.body.classList.toggle('npc-open', open);
    drawer.hidden = !open;
    tab.setAttribute('aria-expanded', String(open));
    const k = open ? 'edit.sk_close' : 'edit.sk_open';
    tab.setAttribute('title', T(k)); tab.setAttribute('aria-label', T(k));
    if (open && level === 'cast') loadCast(true);   // เปิดทีไรต้องเห็นของปัจจุบัน ไม่ใช่ภาพค้าง
  }

  // edit.js เรียกตัวนี้: แท็บมีชีวิตเฉพาะใน Wingman ▸ ตัวละคร เท่านั้น
  function setEnabled(on) {
    enabled = !!on;
    tab.hidden = !enabled;
    if (!enabled && open) setOpen(false);
    if (enabled) cast = null;                       // เข้าแท็บใหม่ = อ่านวงตัวละครใหม่
  }

  function init() {
    drawer = $('#sk-drawer'); tab = $('#sk-tab');
    listEl = $('#sk-list'); sheetEl = $('#sk-sheet');
    sheetName = $('#sk-sheet-name'); sheetBody = $('#sk-sheet-body');
    if (!drawer || !tab) return;
    tab.hidden = true;
    paintSkills();

    tab.addEventListener('click', () => setOpen(!open));
    $('#sk-close').addEventListener('click', () => setOpen(false));
    $('#sk-sheet-back').addEventListener('click', () => goto('cast'));

    // มอบหมายจากตัวลิสต์ เพราะเนื้อในถูกสร้างใหม่ทั้งก้อนทุกครั้งที่วาด
    listEl.addEventListener('click', (e) => {
      const b = e.target.closest('[data-back]');   if (b) { goto(b.dataset.back); return; }
      const s = e.target.closest('.sk-card.open'); if (s) { goto('cast'); return; }
      const c = e.target.closest('.nd-card.open[data-npc]'); if (c) openSheet(c.dataset.npc);
    });
    listEl.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const t = e.target.closest('.nd-card.open, .sk-card.open');
      if (!t) return;
      e.preventDefault();                          // Space จะเลื่อนลิสต์หนีมือ
      t.click();
    });

    // ใบตัวละคร — แถบเลื่อนอัปเดตสด, เงื่อนไขเพิ่มด้วย Enter
    sheetBody.addEventListener('input', (e) => {
      const r = e.target.closest('.sk-range'); if (!r || !cur) return;
      const ax = r.dataset.axis;
      cur.val[ax] = Math.max(0, Math.min(100, parseInt(r.value, 10) || 0));
      const moved = cur.val[ax] !== cur.base[ax];
      // วาดเฉพาะตัวเลขของแถวนั้น ไม่วาดทั้งใบ — วาดใหม่ทั้งใบระหว่างลาก = มือหลุดจากแถบทันที
      const blk = r.closest('.sk-axis'), num = blk && blk.querySelector('.sk-axnum');
      if (num) {
        num.classList.toggle('moved', moved);
        num.innerHTML = cur.val[ax] +
          (moved ? '<em>' + esc(T('edit.sk_was', { n: cur.base[ax] })) + '</em>' : '');
      }
      const row = r.closest('.sk-row');
      if (row) {
        row.classList.toggle('moved', moved);
        const rn = row.querySelector('.sk-rnum');
        if (rn) rn.textContent = cur.val[ax];
      }
    });
    sheetBody.addEventListener('input', (e) => {
      const lk = e.target.closest('.sk-lockin');
      if (lk && cur) { (cur.lock || (cur.lock = {}))[lk.dataset.axis] = lk.value; return; }
      const b = e.target.closest('.sk-bin'); if (!b || !cur) return;
      const clean = String(b.value || '').replace(/[^0-9]/g, '').slice(0, 6);
      if (clean !== b.value) b.value = clean;      // เงียบ ๆ ไม่วาดใหม่ — เคอร์เซอร์ต้องอยู่ที่เดิม
      (cur.birth || (cur.birth = {}))[b.dataset.b] = clean;
    });
    sheetBody.addEventListener('keydown', (e) => {
      const i = e.target.closest('.sk-condin');
      if (!i || e.key !== 'Enter' || !cur) return;
      e.preventDefault();
      if (addCond(i.dataset.axis, i.value)) { i.value = ''; paintSheet(); focusCond(i.dataset.axis); }
    });
    sheetBody.addEventListener('click', (e) => {
      // หัวหมวด: กางอันที่กด ปิดอันอื่น. กดหัวที่กางอยู่ = พับมันลง
      if (e.target.closest('#sk-reveal') && cur) { cur.reveal = true; paintSheet(); return; }
      const gh = e.target.closest('.sk-ghead');
      if (gh && cur) { cur.openG = (cur.openG === gh.dataset.g) ? '' : gh.dataset.g; paintSheet(); return; }
      const x = e.target.closest('.sk-chipx');
      if (x && cur) {
        (cur.cond[x.dataset.axis] || []).splice(parseInt(x.dataset.i, 10), 1);
        paintSheet(); return;
      }
      // เพศ: วาดใบใหม่ทั้งใบโดยตั้งใจ — ป้ายของสองจุดล่างเปลี่ยนตามเพศ ทาสีปุ่มอย่างเดียวไม่พอ
      const sx = e.target.closest('.sk-sexb');
      if (sx && cur) { cur.sex = sx.dataset.sex || ''; paintSheet(); return; }
      if (e.target.closest('#sk-send')) { doSend(); return; }
      if (e.target.closest('#sk-reset') && cur) {
        // openG คงไว้ — คืนค่าไม่ใช่การย้ายที่
        cur.val  = Object.assign({}, cur.base);
        cur.cond = JSON.parse(JSON.stringify(cur.cond0 || {}));   // กลับไปที่ *ของที่เก็บไว้*
        cur.lock = Object.assign({}, cur.lock0 || {});            // ไม่ใช่ล้างเป็นว่าง
        cur.sex = cur.sex0; cur.birth = Object.assign({}, cur.birth0);
        paintSheet(); toast(T('edit.sk_reset_done'));
      }
    });
  }
  function focusCond(axis) {
    const el = sheetBody.querySelector('.sk-condin[data-axis="' + axis + '"]');
    if (el) el.focus();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();

  return { setEnabled: setEnabled, isOpen: () => open };
})();
