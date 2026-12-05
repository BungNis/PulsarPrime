/* ===== PulsarPrime — Campaign detail =====
   Loads one campaign by ?id= (= folder name) from the backend and acts as a
   launcher: rename + Play, plus a per-campaign LAUNCHER CARD you can edit here.

   World & Main Character on this page are a *card blurb* (PP_Page/{world,character}.txt),
   kept separate from the engine's structured canon — editing them never rewrites the
   world/cast the game plays. Two ways to fill each box:
     · ✨ Summarize with AI → the backend distills the REAL canon (worldbook / cast)
       into a readable blurb (POST /api/campaigns/summarize) and saves it.
     · pencil → edit the text yourself (POST /api/campaigns/meta on save).
   The cover image is likewise stored per-campaign (POST /api/campaigns/cover). */
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);

  let id = new URLSearchParams(location.search).get('id');
  // Address every /api/* call on this page to THIS campaign, so a second tab (or a test
  // script) working on another one can no longer redirect our requests. See campaignctx.js.
  PPCampaign.bind(id);
  let camp = null;
  let meta = { world: '', character: '', has_cover: false };

  const HINT = {
    world:     I18N.t('campaign.world_empty'),
    character: I18N.t('campaign.character_empty')
  };

  // ---- toast ----
  let toastTimer;
  function toast(msg) {
    const t = $('#toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2400);
  }

  // ---- small fetch helpers ----
  async function getJSON(url) {
    const r = await fetch(url); let d = {};
    try { d = await r.json(); } catch (_e) { /* non-JSON */ }
    if (!r.ok) throw new Error(d.error || ('HTTP ' + r.status));
    return d;
  }
  async function postJSON(url, body) {
    const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                 body: JSON.stringify(body || {}) });
    let d = {}; try { d = await r.json(); } catch (_e) { /* non-JSON */ }
    if (!r.ok && !d.error) throw new Error('HTTP ' + r.status);
    return d;
  }

  // ---- cover (real per-campaign image, stored in the campaign folder) ----
  // 🩸 ต้องส่งชื่อแคมเปญเอง: นี่ไม่ใช่ fetch() แต่เป็น <img src> ⇒ **ตัวห่อของ campaignctx.js
  //    มองไม่เห็น** (มันแพตช์ window.fetch เท่านั้น) ⇒ ไม่มี ?campaign= ติดไป แล้วตกไปที่แคมเปญที่
  //    เปิดใช้อยู่. วัดในเบราว์เซอร์จริง 2026-08-29: หน้าแคมเปญ A ได้ปกของ B เมื่อ active ถูกย้าย
  //    ระหว่างที่ยังเปิดหน้า A ค้างอยู่ — จังหวะที่เกิดจริงคือ *โหลดปกซ้ำหลังอัปโหลด* ข้างล่าง
  //    ซึ่ง Store.select ตอนบูตไม่ได้กลบไว้ให้. `menu.js` ส่ง ?name= อยู่แล้ว — ทำให้เหมือนกัน
  function coverUrl() { return '/api/campaigns/cover?name=' + encodeURIComponent(id) + '&ts=' + Date.now(); }
  function renderCover() {
    const img = $('#cover-img'), edit = $('#edit-image'), input = $('#image-input');
    edit.hidden = false;
    if (meta.has_cover) { img.src = coverUrl(); img.hidden = false; }
    else { img.hidden = true; img.removeAttribute('src'); }

    edit.addEventListener('click', () => input.click());
    input.addEventListener('change', async () => {
      const f = input.files && input.files[0]; input.value = '';
      if (!f) return;
      if (!/^image\//.test(f.type)) { toast(I18N.t('campaign.pick_image')); return; }
      if (f.size > 5 * 1024 * 1024) { toast(I18N.t('campaign.image_too_big')); return; }
      const fd = new FormData(); fd.append('file', f);
      PPUI.btnBusy(edit, true); toast(I18N.t('campaign.uploading'));
      try {
        const r = await fetch('/api/campaigns/cover', { method: 'POST', body: fd });
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.ok) { toast(d.error || I18N.t('campaign.upload_failed')); return; }
        meta.has_cover = true; img.src = coverUrl(); img.hidden = false; toast(I18N.t('campaign.cover_changed'));
      } catch (e) { toast(I18N.t('campaign.upload_failed')); console.warn(e); }
      finally { PPUI.btnBusy(edit, false); }
    });
  }

  $('#play').addEventListener('click', () => {
    toast(I18N.t('campaign.starting', { name: camp.name }));
    setTimeout(() => { location.href = `play.html?id=${encodeURIComponent(camp.id)}`; }, 300);
  });

  // ---- name (rename = rename the campaign folder) ----
  const nameValue = $('#name-value'), nameInput = $('#name-input');
  function renderName() { nameValue.textContent = (camp && camp.name) || I18N.t('common.untitled'); }
  function startName() {
    nameInput.value = camp.name || '';
    nameValue.hidden = true; nameInput.hidden = false; nameInput.focus(); nameInput.select();
  }
  async function commitName(keep) {
    if (keep) {
      const v = nameInput.value.trim();
      // the name IS the folder — reject one Windows can't hold before touching the server, and
      // keep the field open so the player can fix it instead of losing what they typed
      // (no refocus — this runs from blur, and stealing focus back would fight the next blur)
      const bad = v ? PPUI.nameReason(v) : '';
      if (bad) { toast(PPUI.nameReasonText(bad)); return; }
      if (v && v !== camp.name) {
        try {
          await Store.rename(camp.id, v);
          camp.id = v; camp.name = v; id = v;
          PPCampaign.bind(v);      // the folder name IS the id — re-aim at it
          history.replaceState(null, '', `campaign.html?id=${encodeURIComponent(v)}`);
          renderName(); toast(I18N.t('campaign.renamed'));
        } catch (e) { toast(PPUI.nameReasonText(e.code) || e.message || I18N.t('common.rename_failed')); }
      }
    }
    nameInput.hidden = true; nameValue.hidden = false;
  }
  $('#edit-name').addEventListener('click', startName);
  nameInput.addEventListener('blur', () => commitName(true));
  nameInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); nameInput.blur(); }
    if (e.key === 'Escape') { commitName(false); }
  });

  // Markdown → HTML for the World / Main Character blurbs (shared renderer, md.js).
  const renderMd = (t) => window.PPMarkdown.render(t);

  // ---- world / character: editable launcher-card blurb + AI summary ----
  async function saveMeta(field, text) {
    await postJSON('/api/campaigns/meta', { field, text });
    meta[field] = text;
  }
  function setupBox(box) {
    const field  = box.dataset.field;
    const view   = box.querySelector('.box-view');
    const input  = box.querySelector('.box-input');
    const pencil = box.querySelector('.box-edit');
    const aiBtn  = box.querySelector('.box-ai');

    function paint(text) {
      if (text && text.trim()) { view.innerHTML = renderMd(text); view.classList.remove('hint'); view.classList.add('md'); }
      else { view.textContent = HINT[field] || ''; view.classList.remove('md'); view.classList.add('hint'); }
      input.value = text || '';
    }
    function grow() { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; }
    function startEdit() { box.classList.add('editing'); grow(); input.focus(); }
    async function commit() {
      if (!box.classList.contains('editing')) return;
      box.classList.remove('editing');
      const t = input.value.trim();
      paint(t);
      if (t === (meta[field] || '')) return;      // nothing changed
      try { await saveMeta(field, t); toast(I18N.t('common.saved')); }
      catch (e) { toast(I18N.t('common.save_failed')); console.warn(e); }
    }
    function cancel() { box.classList.remove('editing'); paint(meta[field] || ''); }

    paint(meta[field] || '');
    pencil.hidden = false;
    pencil.addEventListener('click', (e) => {
      e.stopPropagation();
      box.classList.contains('editing') ? commit() : startEdit();
    });
    input.addEventListener('input', grow);
    input.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); cancel(); } });
    document.addEventListener('click', (e) => {
      if (box.classList.contains('editing') && !box.contains(e.target)) commit();
    });

    aiBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      if (aiBtn.disabled) return;
      const span = aiBtn.querySelector('span'); const label = span ? span.textContent : '';
      aiBtn.disabled = true; aiBtn.classList.add('loading'); if (span) span.textContent = I18N.t('campaign.summarizing');
      try {
        const d = await postJSON('/api/campaigns/summarize', { field });
        if (!d.ok) { toast(d.error || I18N.t('campaign.summary_failed')); }
        else { meta[field] = d.text; if (!box.classList.contains('editing')) paint(d.text); else { input.value = d.text; grow(); } toast(I18N.t('campaign.summary_done')); }
      } catch (err) { toast(err.message || I18N.t('campaign.summary_failed')); console.warn(err); }
      aiBtn.disabled = false; aiBtn.classList.remove('loading'); if (span) span.textContent = label;
    });
  }

  // The mature layer's switch used to be set up here. It lives in the play screen's input bar now
  // (เจ้านายเคาะ 2026-07-31) — see play.js, and Store.mature / Store.setMature for the calls.

  // ---- language: the narration directive + the one-shot canon translation ----
  // These are two different things wearing one label, and keeping them visibly apart is the point.
  // The directive tells the narrator which language to WRITE in. The translation changes which
  // language the world IS IN. Setting only the first is what produced the "English campaign that
  // answers in Thai" report: the model was reading ~52k characters of Thai canon every turn and
  // one line of instruction, and it believed the evidence.
  let lang = { lang: '', canon_lang: '', turns: 0, job: {} };
  let pollTimer = null;

  function langName(code) { return code ? I18N.t('campaign.lang_' + code) : ''; }

  function renderLang() {
    const sec = $('#lang-sec'), sel = $('#lang-select'), warn = $('#lang-warn'), btn = $('#translate-btn');
    sec.hidden = false;
    sel.value = lang.lang || '';

    // the campaign is "wrong" when the narrator has been told one language and the world is in
    // another — including the common case of no directive at all, where the world simply wins
    const effective = lang.lang || lang.canon_lang;
    const mismatch  = lang.canon_lang && effective && lang.canon_lang !== effective;
    warn.hidden = !mismatch;
    if (mismatch) warn.textContent = I18N.t('campaign.lang_mismatch',
      { canon: langName(lang.canon_lang), lang: langName(effective) });

    // offer the language the campaign is NOT already in; with nothing to go on, offer the opposite
    // of what is displayed so the button is never a no-op
    const target = translateTarget();
    btn.textContent = I18N.t('campaign.translate_btn', { lang: langName(target) });
    btn.dataset.target = target;

    const job = lang.job || {};
    const running = job.state === 'running';
    btn.disabled = running;
    const prog = $('#lang-prog');
    prog.hidden = !running;
    if (running) {
      const pct = Math.round(100 * (job.done || 0) / Math.max(1, job.total || 1));
      prog.firstElementChild.style.width = pct + '%';
      btn.textContent = I18N.t('campaign.translating', { done: job.done || 0, total: job.total || 1 });
    }
  }

  function translateTarget() {
    const cur = lang.canon_lang || lang.lang;
    return cur === 'English' ? 'Thai' : 'English';
  }

  async function loadLang() {
    try { lang = Object.assign(lang, await getJSON('/api/campaigns/language')); }
    catch (e) { console.warn('[campaign] language load failed', e); return; }
    renderLang();
    // a job survives a page reload (it runs in a server thread), so pick one back up on boot
    if ((lang.job || {}).state === 'running' && !pollTimer) startPolling();
  }

  function startPolling() {
    clearInterval(pollTimer);
    pollTimer = setInterval(async () => {
      let d; try { d = await getJSON('/api/campaigns/language'); } catch (_e) { return; }
      lang = Object.assign(lang, d);
      renderLang();
      const st = (lang.job || {}).state;
      if (st === 'running') return;
      clearInterval(pollTimer); pollTimer = null;
      if (st === 'error') toast((lang.job.error) || I18N.t('campaign.translate_failed'));
      else if (st === 'done') {
        toast(lang.job.note === 'nothing to translate'
          ? I18N.t('campaign.translate_nothing', { lang: langName(lang.job.lang) })
          : I18N.t('campaign.translate_done',    { lang: langName(lang.job.lang) }));
      }
    }, 1200);
  }

  function setupLang() {
    $('#lang-select').addEventListener('change', async (e) => {
      const v = e.target.value;
      try { await postJSON('/api/campaigns/language', { lang: v }); lang.lang = v; renderLang(); toast(I18N.t('campaign.lang_saved')); }
      catch (err) { toast(err.message || I18N.t('common.save_failed')); console.warn(err); }
    });

    $('#translate-btn').addEventListener('click', async (e) => {
      const btn = e.currentTarget;
      if (btn.disabled) return;
      const target = btn.dataset.target;
      if (!confirm(I18N.t('campaign.translate_confirm', { name: camp.name, lang: langName(target) }))) return;
      // a campaign mid-story keeps its already-played scenes in the old language: canon is translated,
      // transcripts are not. Say so plainly rather than let it be discovered on the next turn.
      if (lang.turns > 0 && !confirm(I18N.t('campaign.translate_played', { turns: lang.turns }))) return;
      try {
        const d = await postJSON('/api/campaigns/translate', { lang: target });
        if (!d.ok) { toast(d.error || I18N.t('campaign.translate_failed')); return; }
        lang.job = { state: 'running', lang: target, done: 0, total: 1 };
        renderLang(); startPolling();
      } catch (err) { toast(err.message || I18N.t('campaign.translate_failed')); console.warn(err); }
    });
  }

  // v2 phase 8A: a v2 save is built on wingman.html — give it a door in the top bar. v1 saves get nothing
  // new. `engine` comes only from v2_status (the same /api/play/status play.js reads); no answer → no door.
  async function wingmanLink() {
    let st; try { st = await getJSON('/api/play/status'); } catch (_e) { return; }
    if (!st || st.engine !== 'v2') return;
    const bar = document.querySelector('.topbar .actions');
    if (!bar || document.getElementById('wm2-open')) return;
    const b = document.createElement('button');
    b.className = 'act'; b.id = 'wm2-open'; b.type = 'button'; b.title = I18N.t('wm2.open_btn');
    b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
      + '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg><span></span>';
    b.querySelector('span').textContent = I18N.t('wm2.open_btn');
    b.addEventListener('click', () => { location.href = 'wingman.html?id=' + encodeURIComponent(id); });
    bar.insertBefore(b, bar.firstChild);
  }

  // ---- boot ----
  (async function boot() {
    if (!id) { location.replace('menu.html'); return; }
    try {
      await Store.select(id);          // make this the engine's active campaign
      camp = await Store.get(id);
    } catch (e) { console.warn('[campaign] load failed', e); }
    if (!camp) { location.replace('menu.html'); return; }
    try { meta = Object.assign(meta, await getJSON('/api/campaigns/meta')); }
    catch (e) { console.warn('[campaign] meta load failed', e); }
    renderName();
    renderCover();
    document.querySelectorAll('.box').forEach(setupBox);
    setupLang();
    await loadLang();
    wingmanLink();
    PPUI.hideBoot();
  })();
})();
