/* ===== PulsarPrime — Edit screen =====
   Two top-level modes swapped by the centered segmented control:
     · Manual  — hand-edit the campaign's canon directly (World / Character setting boxes)
     · Wingman — the AI co-builder chat (moved here from Play): chat with the model to
                 build the world / cast (POST /api/build/send {mode}); it distills and
                 updates the structured canon.
   Each top mode has its own World / Character sub-mode, chosen from the hover-reveal dock.
   Switching Manual <-> Wingman resets the sub-mode to World.
   Fresh entry starts on Manual → World. */
(function () {
  'use strict';
  const $ = (s, r = document) => r.querySelector(s);
  const K = window.PPChatKit;

  const id = new URLSearchParams(location.search).get('id');
  if (!id) { location.replace('menu.html'); return; }
  // Address every /api/* call on this page to THIS campaign, so a second tab (or a test
  // script) working on another one can no longer redirect our requests. See campaignctx.js.
  PPCampaign.bind(id);

  const MODES = ['manual', 'wingman'];
  // 'maincharacter' = the player-character only · 'character' = the NPC cast · 'opening' is Manual-only.
  // 'plot' is the mirror case — Wingman-only: the story spine is co-built in conversation, and the
  // hand-edit path for it is the pre-start schedule panel in Play, not a setting box here.
  const SUBS  = ['world', 'maincharacter', 'character', 'opening', 'plot'];
  const WINGMAN_SUBS = ['world', 'maincharacter', 'character', 'plot'];
  let current = null;
  let sub = 'world';

  // Cross-tab redirect note when the Auditor rules an exchange out of the active tab's scope.
  function redirectNote(oos) {
    const k = { pc: 'edit.redirect_pc', npc: 'edit.redirect_npc', world: 'edit.redirect_world' }[oos];
    return k ? I18N.t(k) : '';
  }

  // ---- toast ----
  let toastTimer;
  function toast(msg) {
    const t = $('#toast'); if (!t) return;
    t.textContent = msg; t.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
  }

  // ---- fetch helpers (same-origin PulsarPrime API) ----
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

  // ---- top-level mode (Manual / Wingman) ----
  const tabs = Array.from(document.querySelectorAll('.seg-tab'));
  const subDock = $('#sub-dock');
  const wingmanInput = $('#wingman-input');
  const openingTab = subDock.querySelector('[data-sub="opening"]');
  const plotTab    = subDock.querySelector('[data-sub="plot"]');
  function setMode(m) {
    if (MODES.indexOf(m) < 0) m = 'manual';
    current = m;
    MODES.forEach(x => { $('#pane-' + x).hidden = (x !== m); });
    tabs.forEach(t => t.classList.toggle('active', t.dataset.mode === m));
    subDock.hidden = false;                     // both modes have World / Character sub-modes
    openingTab.hidden = (m !== 'manual');       // Opening is a Manual-only sub-mode
    plotTab.hidden    = (m !== 'wingman');      // …and Plot is the Wingman-only one
    wingmanInput.hidden = (m !== 'wingman');    // the co-builder input bar belongs to Wingman only
    closeMenu();
    sub = 'world';                              // switching top mode resets the sub-mode to World
    setSub(sub);
  }
  tabs.forEach(t => t.addEventListener('click', () => setMode(t.dataset.mode)));

  // ---- sub-mode (World / Character) — toggles panes within the active top mode ----
  const subTabs = Array.from(subDock.querySelectorAll('.mode-tab'));
  function setSub(s) {
    if (SUBS.indexOf(s) < 0) s = 'world';
    if (current === 'wingman' && WINGMAN_SUBS.indexOf(s) < 0) s = 'world';   // no Opening thread in Wingman
    if (current === 'manual'  && s === 'plot')                s = 'world';   // …and no Plot pane in Manual
    sub = s;
    subTabs.forEach(t => t.classList.toggle('active', t.dataset.sub === s));
    if (current === 'manual') {
      // Not every sub-mode has a Manual pane (Plot is Wingman-only), so this must not assume one exists.
      SUBS.forEach(x => { const p = $('#sub-' + x); if (p) p.hidden = (x !== s); });
      // The cast changes as the story runs, so re-read it each time the tab is opened rather
      // than trusting whatever was fetched at boot.
      if (s === 'character') roster.load();
      if (s === 'world')     secrets.load();
    } else {
      WINGMAN_SUBS.forEach(x => { $('#wmode-' + x).hidden = (x !== s); });
      wingman.show(s);                          // load + render this Wingman thread, aim the input at it
      if (s === 'world') calNote.refresh();     // re-read each time: a play turn may have dated it since
    }
    // สกิลปรับค่าสถานะเป็นของ Wingman ▸ ตัวละคร ที่เดียว (เจ้านายสั่ง 2026-08-24). บอกมันทุกครั้ง
    // ที่โหมดเปลี่ยน ไม่ใช่แค่ตอนเข้า — ไม่งั้นแท็บจะค้างอยู่บนหน้าที่ไม่ใช่ของมัน ซึ่งเป็นรูปเดียว
    // กับปุ่มที่ setEnabled ของลิ้นชักหน้าเล่นเคยทิ้งไว้เปิดคาหลังถูกเกต
    if (window.PPStatSkill) PPStatSkill.setEnabled(current === 'wingman' && s === 'character');
  }

  // ---- hover-reveal dock: open on hover, stays open until pick / click-away ----
  function closeMenu() { subDock.classList.remove('open'); }
  subDock.addEventListener('mouseenter', () => { if (!subDock.hidden) subDock.classList.add('open'); });
  $('#sub-handle').addEventListener('click', (e) => { e.stopPropagation(); subDock.classList.toggle('open'); });
  subTabs.forEach(t => t.addEventListener('click', () => { setSub(t.dataset.sub); closeMenu(); }));
  document.addEventListener('click', (e) => { if (!subDock.contains(e.target)) closeMenu(); });

  // ============================================================================
  //  MANUAL — hand-authored setting boxes (World / Character), server-persisted.
  // ============================================================================
  // The World and Character sub-modes are the same machine with different wiring. The setting box
  // renders Markdown when viewing and swaps to a raw textarea on click (one single frame, no pencil).
  // The text is saved IN the campaign (PP_Page/<mode>_setting.md via /api/campaigns/<mode>-setting) so
  // it is remembered per-campaign and shows up anywhere the same campaign is opened. "Send to Auditor"
  // feeds the text through that mode's build pipeline (/api/build/send {mode}) — the Auditor distills
  // it and updates the structured canon (Worldbook for world · PC/cast for character).
  //   o = { prefix, settingUrl, mode, appliedLabel, scopeLabel }
  function wireSetting(o) {
    const box   = $('#' + o.prefix + '-box');
    const view  = $('#' + o.prefix + '-view');
    const input = $('#' + o.prefix + '-input');
    const attach = $('#' + o.prefix + '-attach-btn');
    const file   = $('#' + o.prefix + '-file');
    const send   = $('#' + o.prefix + '-send');
    const savehint = $('#' + o.prefix + '-savehint');
    if (!box) return { load: async () => {} };

    let saved = '';
    let sending = false;

    function paint() { view.innerHTML = window.PPMarkdown.render(input.value); }
    function grow() { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; }

    let saveTimer;
    async function saveNow() {
      if (input.value === saved) return;
      const pending = input.value;
      try {
        await postJSON(o.settingUrl, { text: pending });
        saved = pending; savehint.textContent = I18N.t('edit.saved_in_campaign');
      } catch (e) { savehint.textContent = I18N.t('common.save_failed'); console.warn('[edit] save failed', e); }
    }
    function scheduleSave() {
      savehint.textContent = I18N.t('edit.saving');
      clearTimeout(saveTimer);
      saveTimer = setTimeout(saveNow, 600);
    }
    function flushSave() { clearTimeout(saveTimer); return saveNow(); }

    async function load() {
      try {
        const d = await getJSON(o.settingUrl);
        input.value = d.text || ''; saved = input.value;
      } catch (e) { console.warn('[edit] load ' + o.mode + '-setting failed', e); }
      paint(); savehint.textContent = I18N.t('edit.autosave');
    }

    function startEdit() { box.classList.add('editing'); grow(); input.focus(); }
    function commit() {
      if (!box.classList.contains('editing')) return;
      box.classList.remove('editing');
      paint(); flushSave();
    }
    function cancel() { box.classList.remove('editing'); input.value = saved; paint(); }

    box.addEventListener('click', (e) => {
      if (box.classList.contains('editing')) return;
      if (e.target.closest('.ws-box-foot')) return;
      startEdit();
    });
    input.addEventListener('input', () => { grow(); scheduleSave(); });   // autosave to the campaign
    input.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); cancel(); } });
    document.addEventListener('click', (e) => {
      if (box.classList.contains('editing') && !box.contains(e.target)) commit();
    });

    // ----- attach a card: load its text into the box automatically -----
    function titleize(k) {
      return String(k).replace(/[_\-]+/g, ' ').replace(/([a-z0-9])([A-Z])/g, '$1 $2')
        .replace(/\s+/g, ' ').trim().replace(/\b\w/g, (c) => c.toUpperCase());
    }
    function jsonToMd(v, depth) {
      depth = depth || 0;
      if (v == null) return '';
      if (Array.isArray(v)) {
        return v.map((item) => (item && typeof item === 'object')
          ? jsonToMd(item, depth) : '- ' + String(item)).filter(Boolean).join('\n');
      }
      if (typeof v === 'object') {
        const out = [];
        for (const [k, val] of Object.entries(v)) {
          const label = titleize(k);
          if (val && typeof val === 'object') {
            out.push('#'.repeat(Math.min(depth + 2, 4)) + ' ' + label);
            const nested = jsonToMd(val, depth + 1).trim();
            if (nested) out.push(nested);
          } else {
            const s = String(val == null ? '' : val).trim();
            if (s) out.push('**' + label + ':** ' + s);
          }
        }
        return out.join('\n\n');
      }
      return String(v);
    }
    // Classify an attached card: prose (human language) vs non-prose (JSON / YAML / code / non-human).
    // Prose → its raw text IS a readable Setting, so keep it in the box verbatim. Non-prose → the box
    // can't show machine text as a Setting, so after the Auditor commits we replace it with the
    // committed canon rendered to Markdown (`canon_md`). previewText is what we show/send meanwhile.
    function classifyCard(raw, name) {
      const t = raw.trim();
      if (t[0] === '{' || t[0] === '[') {
        try {
          const md = jsonToMd(JSON.parse(t), 0).trim();          // structured JSON card → readable md to send
          return { isProse: false, previewText: md || t };
        } catch (_e) { /* not valid JSON → keep sniffing */ }
      }
      const ext = (String(name).split('.').pop() || '').toLowerCase();
      if (ext === 'yaml' || ext === 'yml') return { isProse: false, previewText: t };
      const lines = t.split('\n').map((s) => s.trim()).filter(Boolean);
      if (lines.length) {
        let structural = 0;
        for (const ln of lines) {
          if (/^[-*#>]/.test(ln)) continue;                       // markdown markers = prose, neutral
          if (/^[\w .()\-]{1,40}:\s*\S/.test(ln)) { structural++; continue; }   // key: value
          if (/[{}\[\];]|=>|::|=\s*["'[{]/.test(ln)) { structural++; }          // code-ish
        }
        if (structural / lines.length >= 0.5) return { isProse: false, previewText: t };
      }
      return { isProse: true, previewText: raw };
    }
    function loadCardText(raw, name) {
      const { isProse, previewText } = classifyCard(raw, name || '');
      if (!previewText.trim()) { toast(I18N.t('edit.file_empty')); return; }
      box.classList.remove('editing');
      input.value = previewText; paint();
      flushSave();                       // draft the attachment into the campaign before handing it off
      if (isProse) {
        toast(I18N.t('edit.attached_send'));
        doSend({ silent: true });                          // human-readable: the prose stays in the box
      } else {
        toast(I18N.t('edit.attached_summarize'));
        doSend({ silent: true, replaceWithCanon: true });  // non-human: swap in the committed canon after
      }
    }

    attach.addEventListener('click', () => file.click());
    file.addEventListener('click', (e) => e.stopPropagation());
    file.addEventListener('change', () => {
      const f = file.files && file.files[0]; file.value = '';
      if (!f) return;
      if (/^image\//.test(f.type) || /\.(png|webp|jpe?g|gif)$/i.test(f.name)) {
        toast(I18N.t('edit.card_image_unsupported')); return;
      }
      if (f.size > 2 * 1024 * 1024) { toast(I18N.t('edit.file_too_big')); return; }
      const reader = new FileReader();
      reader.onload  = () => loadCardText(String(reader.result || ''), f.name);
      reader.onerror = () => toast(I18N.t('edit.file_read_failed'));
      reader.readAsText(f);
    });

    // ----- send → this mode's Auditor → structured canon -----
    //   opts.silent          — suppress the "nothing to send" toast (auto-send from an attach)
    //   opts.replaceWithCanon— after commit, swap the box to the committed canon md (non-prose attach, gap B)
    async function doSend(opts) {
      opts = opts || {};
      const text = input.value.trim();
      if (!text) { if (!opts.silent) toast(I18N.t('edit.nothing_to_send')); return; }
      if (sending) return;
      sending = true; PPUI.btnBusy(send, true, I18N.t('edit.sending'));   // ring + label while the Auditor works
      await flushSave();                 // persist the draft before handing it to the Auditor
      let harvest = null, errored = false;
      try {
        await K.streamPost('/api/build/send', { mode: o.mode, message: text }, (d) => {
          if (d.type === 'harvest') harvest = d;
          else if (d.type === 'error') { errored = true; toast(I18N.t('edit.error_prefix', { msg: d.text || '' })); }
          else if (d.type === 'warn') console.warn('[edit] build warn', d.text);
        });
      } catch (e) { errored = true; toast(e.message || I18N.t('edit.send_failed')); console.warn(e); PPUI.aiTrouble(); }
      if (!errored) PPUI.aiOnline();
      PPUI.btnBusy(send, false); sending = false;
      if (errored) return;
      // gap B: a non-prose attachment can't stay in the box as-is → show the readable canon it became
      if (opts.replaceWithCanon && harvest && (harvest.canon_md || '').trim()) {
        box.classList.remove('editing');
        input.value = harvest.canon_md; paint(); flushSave();
      }
      if (harvest && harvest.out_of_scope) {
        toast(redirectNote(harvest.out_of_scope)
          || I18N.t('edit.out_of_scope', { scope: I18N.t(o.scopeKey), n: harvest.out_of_scope }));
      } else if (harvest && harvest.applied) {
        toast(I18N.t('edit.applied', { label: I18N.t(o.appliedKey), n: harvest.applied, summary: harvest.summary ? ' · ' + harvest.summary : '' }));
      } else {
        toast(I18N.t('edit.no_new'));
      }
      // The engine just picked this campaign's narration language out of the last three things the
      // author typed here, because they never opened the setting. Said out loud for the same reason
      // the Play tab says it: it changes every later turn, and "if you don't like it, go set it
      // yourself" only works on someone who was told. Queued behind whichever toast fired above —
      // #toast is a single element, so a second call inside its life replaces the first silently
      // instead of following it.
      if (harvest && harvest.lang_pinned) {
        setTimeout(() => toast(I18N.t('edit.lang_pinned',
          { lang: I18N.t('campaign.lang_' + harvest.lang_pinned) })), 2400);
      }
    }
    send.addEventListener('click', (e) => { e.stopPropagation(); doSend(); });

    return { load };
  }

  const worldApi = wireSetting({
    prefix: 'ws', mode: 'world', settingUrl: '/api/campaigns/world-setting',
    appliedKey: 'edit.applied_world', scopeKey: 'edit.scope_world',
  });
  const charApi = wireSetting({
    prefix: 'cs', mode: 'character', settingUrl: '/api/campaigns/character-setting',
    appliedKey: 'edit.applied_character', scopeKey: 'edit.scope_character',
  });
  const mainCharApi = wireSetting({
    prefix: 'ms', mode: 'maincharacter', settingUrl: '/api/campaigns/maincharacter-setting',
    appliedKey: 'edit.applied_maincharacter', scopeKey: 'edit.scope_maincharacter',
  });

  // ============================================================================
  //  OPENING — the story's starting scene/premise (Manual-only). Autosaved to the campaign
  //  (PP_Page/opening_setting.md); the Play tab reads it to begin the story. Unlike World/Character
  //  there is no Auditor/canon step: "Send" just commits the draft, and "AI-assisted create" drafts an
  //  opening from the world + main-character canon (POST /api/campaigns/opening-generate).
  // ============================================================================
  const openApi = (function () {
    const URL = '/api/campaigns/opening-setting';
    const box = $('#op-box'), view = $('#op-view'), input = $('#op-input');
    const send = $('#op-send'), savehint = $('#op-savehint');
    let saved = '';

    function paint() { view.innerHTML = window.PPMarkdown.render(input.value); }
    function grow() { input.style.height = 'auto'; input.style.height = input.scrollHeight + 'px'; }

    let saveTimer;
    async function saveNow() {
      if (input.value === saved) return;
      const pending = input.value;
      try { await postJSON(URL, { text: pending }); saved = pending; savehint.textContent = I18N.t('edit.saved_in_campaign'); }
      catch (e) { savehint.textContent = I18N.t('common.save_failed'); console.warn('[edit] opening save failed', e); }
    }
    function scheduleSave() { savehint.textContent = I18N.t('edit.saving'); clearTimeout(saveTimer); saveTimer = setTimeout(saveNow, 600); }
    function flushSave() { clearTimeout(saveTimer); return saveNow(); }

    async function load() {
      try { const d = await getJSON(URL); input.value = d.text || ''; saved = input.value; }
      catch (e) { console.warn('[edit] opening load failed', e); }
      paint(); savehint.textContent = I18N.t('edit.autosave');
    }

    function startEdit() { box.classList.add('editing'); grow(); input.focus(); }
    function commit() { if (!box.classList.contains('editing')) return; box.classList.remove('editing'); paint(); flushSave(); }
    function cancel() { box.classList.remove('editing'); input.value = saved; paint(); }

    box.addEventListener('click', (e) => {
      if (box.classList.contains('editing')) return;
      if (e.target.closest('.ws-box-foot')) return;
      startEdit();
    });
    input.addEventListener('input', () => { grow(); scheduleSave(); });
    input.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); cancel(); } });
    document.addEventListener('click', (e) => { if (box.classList.contains('editing') && !box.contains(e.target)) commit(); });

    // "Send" — commit this opening. It already autosaves, so this flushes the draft and confirms it's set.
    send.addEventListener('click', async (e) => {
      e.stopPropagation();
      if (!input.value.trim()) { toast(I18N.t('edit.opening_nothing')); return; }
      box.classList.remove('editing'); paint();
      PPUI.btnBusy(send, true, I18N.t('edit.saving'));
      await flushSave();
      PPUI.btnBusy(send, false);
      toast(I18N.t('edit.opening_saved'));
    });

    // ----- AI-assisted create: modal → generate an opening from the world + main-character canon -----
    const aiBtn = $('#op-ai');
    const modal = $('#op-modal'), hintEl = $('#op-hint'), autoEl = $('#op-auto');
    const genBtn = $('#op-modal-gen'), cancelBtn = $('#op-modal-cancel');
    let generating = false;

    function openModal() { modal.classList.add('open'); syncAuto(); setTimeout(() => hintEl.focus(), 30); }
    function closeModal() { if (!generating) modal.classList.remove('open'); }
    function syncAuto() { hintEl.disabled = autoEl.checked; }   // auto = ignore the hint field

    aiBtn.addEventListener('click', (e) => { e.stopPropagation(); openModal(); });
    autoEl.addEventListener('change', syncAuto);
    cancelBtn.addEventListener('click', closeModal);
    modal.addEventListener('click', (e) => { if (e.target === modal) closeModal(); });

    genBtn.addEventListener('click', async () => {
      if (generating) return;
      const hint = hintEl.value.trim();
      const auto = autoEl.checked;
      if (!hint && !auto) { toast(I18N.t('edit.opening_need_hint')); hintEl.focus(); return; }
      generating = true; genBtn.disabled = true; cancelBtn.disabled = true;
      genBtn.classList.add('loading');   // ring spinner (genBtn has no icon/span → text stays alongside)
      const orig = genBtn.textContent; genBtn.textContent = I18N.t('edit.generating');
      try {
        const d = await postJSON('/api/campaigns/opening-generate', { hint, auto });
        if (!d.ok || !(d.text || '').trim()) throw new Error(d.error || I18N.t('edit.generate_failed'));
        box.classList.remove('editing');
        input.value = d.text.trim(); paint(); await flushSave();
        modal.classList.remove('open');
        toast(I18N.t('edit.opening_generated'));
      } catch (e) { toast(e.message || I18N.t('edit.generate_failed')); console.warn('[edit] opening generate failed', e); }
      generating = false; genBtn.disabled = false; cancelBtn.disabled = false;
      genBtn.classList.remove('loading'); genBtn.textContent = orig;
    });

    return { load };
  })();

  // ============================================================================
  //  WINGMAN — the AI co-builder chat (one thread per sub-mode), moved from Play.
  // ============================================================================
  // Chats with the model to build the world / cast via /api/build/send {mode}; the backend owns
  // the transcript (/api/build/history), so we load it on first view and stream replies live. The
  // shared bottom input bar drives whichever sub-mode is active. Bubble rendering / streaming come
  // from ChatKit so this is not a second copy of the Play engine.
  // ============================================================================
  //  CALENDAR NOTICE — the World tab says whether this story has a date yet.
  // ============================================================================
  // เจ้านายเคาะ 2026-08-22: a calendar is set while BUILDING a world, not on the play screen. The
  // engine can now adopt a date the fiction states, but a world the author has an opinion about
  // should not have to wait to be guessed at — so the tab that owns world-building says plainly
  // whether a date exists, and what typing one looks like. Read-only: the author sets it by
  // TALKING to the Wingman ("เริ่มเรื่องปี 1888 เดือนกันยา"), which is the same door everything
  // else in this tab uses. A control here would be a second way to do it, and two doors onto one
  // fact is how the two halves of the mature switch drifted apart.
  const calNote = (function () {
    const box  = $('#wcal-note');
    const head = $('#wcal-head');
    const body = $('#wcal-body');
    if (!box) return { refresh: async () => {} };
    async function refresh() {
      let d = null;
      // A bare path is correct here: PPCampaign.bind() wraps fetch and aims every /api/* call at
      // this page's campaign, so spelling the target out again would be a second answer to the
      // same question — and `campaign` already present is exactly what aim() refuses to touch.
      try { d = await (await fetch('/api/campaigns/calendar')).json(); }
      catch (e) { console.warn('[edit] calendar read failed', e); }
      if (!d || d.error) { box.hidden = true; return; }     // a campaign mid-creation has no answer yet
      const src = d.date_source || '';
      box.hidden = false;
      box.classList.toggle('warn', !src);
      head.textContent = I18N.t(src ? 'edit.cal_set_head' : 'edit.cal_none_head');
      body.textContent = src
        ? I18N.t('edit.cal_set_body', { date: d.start_date || '', who: I18N.t('edit.cal_by_' + src) })
        : I18N.t('edit.cal_none_body');
    }
    return { refresh };
  })();

  const wingman = (function () {
    const INTRO = {
      world:         I18N.t('edit.wingman_intro_world'),
      maincharacter: I18N.t('edit.wingman_intro_maincharacter'),
      character:     I18N.t('edit.wingman_intro_character'),
      plot:          I18N.t('edit.wingman_intro_plot'),
    };
    const PROMPT = {
      world:         I18N.t('edit.wingman_ph_world'),
      maincharacter: I18N.t('edit.wingman_ph_maincharacter'),
      character:     I18N.t('edit.wingman_ph_character'),
      plot:          I18N.t('edit.wingman_ph_plot'),
    };
    const threads = { world: null, maincharacter: null, character: null, plot: null };
    // 10-18 older · each sub-mode opens on its newest 100 turns; "load the 100 before" at the top of its log shows
    // 100 more (the server hands every turn — the page just stops drawing all of them). A page reload starts over.
    const PAGE = 100;
    const shown = { world: PAGE, maincharacter: PAGE, character: PAGE, plot: PAGE };
    const olderBtns = {};
    function olderBtn(m) {
      if (olderBtns[m]) return olderBtns[m];
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'btn load-older'; b.hidden = true;
      b.textContent = I18N.t('common.load_older', { n: PAGE });
      b.addEventListener('click', () => loadOlder(m));
      logEl(m).before(b);                 // outside the log, so log rows ↔ thread stay 1:1
      return (olderBtns[m] = b);
    }
    let mode = 'world';                 // the sub-mode the input bar currently drives
    let busy = false;

    const field = $('#w-field');
    function logEl(m) { return $('#wlog-' + m); }
    function scrollToEnd() { const el = $('.edit-scroll'); if (el) el.scrollTop = el.scrollHeight; }

    function render(m) {
      const log = logEl(m); log.textContent = '';
      olderBtn(m).hidden = !threads[m] || !threads[m].more;
      const arr = threads[m] || [];
      const regenIdx = K.lastRegenAiIndex(arr);
      arr.forEach((msg, i) => log.appendChild(
        K.bubbleRow(msg, i, regenIdx, { copy: copyMsg, edit: startEditMsg, regen: regenerate })));
    }

    async function copyMsg(msg) {
      try { await K.copyText(msg.text); toast(I18N.t('common.copied')); }
      catch (e) { toast(I18N.t('common.copy_failed')); console.warn(e); }
    }

    function startEditMsg(msg, b) {
      if (busy) return;
      K.startEditMsg(msg, b, async (txt) => {
        const r = await fetch('/api/build/edit', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ mode, build_turn: msg.bt, field: msg.field, text: txt }) });
        const d = await r.json().catch(() => ({}));
        if (!r.ok || !d.ok) { toast(I18N.t('common.save_failed')); throw new Error(d.error || ('HTTP ' + r.status)); }
        msg.text = txt; render(mode); toast(I18N.t('common.saved'));
      });
    }

    async function regenerate() {
      if (busy) return;
      const t = threads[mode] || [];
      const ja = K.lastRegenAiIndex(t);
      if (ja < 0) { toast(I18N.t('play.regen_last_only')); return; }
      let ju = -1;
      for (let i = ja - 1; i >= 0; i--) { if (t[i].role === 'user') { ju = i; break; } }
      if (ju < 0) { toast(I18N.t('play.regen_cant')); return; }
      const userText = t[ju].text;
      busy = true; setBusy(true);
      try {
        const d = await (await fetch('/api/build/undo', { method: 'POST',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode }) })).json();
        if (!d.ok) throw new Error('undo failed');
      } catch (e) { toast(I18N.t('play.regen_failed')); console.warn(e); busy = false; setBusy(false); return; }
      t.splice(ju);
      render(mode);
      busy = false; setBusy(false);
      await doSend(userText);
    }

    async function ensureLoaded(m, force) {
      if (threads[m] && !force) return;
      let msgs = [], more = false;
      try {
        const d = await (await fetch('/api/build/history?mode=' + m)).json();
        const all = d.turns || [];
        more = all.length > shown[m];
        all.slice(-shown[m]).forEach(t => {
          if (t.author)   msgs.push({ role: 'user', text: t.author,   bt: t.build_turn, field: 'author' });
          if (t.narrator) msgs.push({ role: 'ai',   text: t.narrator, bt: t.build_turn, field: 'narrator' });
        });
      } catch (e) { console.warn('[edit] wingman history load failed', m, e); }
      if (msgs.length === 0) msgs = [{ role: 'ai', text: INTRO[m] }];
      threads[m] = msgs;
      msgs.more = more;                   // rides on the array: push/splice by send/undo keep it
    }
    async function loadOlder(m) {
      if (busy) return;
      const sc = $('.edit-scroll'), h0 = sc.scrollHeight, top0 = sc.scrollTop;
      shown[m] += PAGE;
      await ensureLoaded(m, true);
      render(m);
      sc.scrollTop = top0 + (sc.scrollHeight - h0);    // stay on the turn the author was reading
    }

    async function doSend(overrideText) {
      if (busy) return;
      const text = (overrideText != null ? overrideText : field.value).trim();
      if (!text) return;
      const m = mode;

      busy = true; setBusy(true);
      if (overrideText == null) { field.value = ''; K.autosize(field); }
      (threads[m] = threads[m] || []).push({ role: 'user', text });
      render(m); scrollToEnd();

      const live = K.liveBubble(logEl(m), $('.edit-scroll'));
      let full = '';
      const notes = [];
      try {
        let harvest = null;
        await K.streamPost('/api/build/send', { mode: m, message: text }, (d) => {
          if (d.type === 'chat_chunk') { full += d.text; live.append(d.text); }
          else if (d.type === 'harvest') { harvest = d; }
          else if (d.type === 'warn') { notes.push(d.text || 'warning'); }
          else if (d.type === 'error') { notes.push(d.text || 'error'); }
        });
        if (harvest) {
          if (harvest.out_of_scope) {
            notes.push(redirectNote(harvest.out_of_scope)
              || I18N.t('edit.wingman_out_of_scope', { scope: harvest.out_of_scope }));
          } else if (harvest.applied) {
            notes.push(I18N.t(harvest.applied === 1 ? 'edit.wingman_saved_one' : 'edit.wingman_saved_many',
              { n: harvest.applied, summary: harvest.summary ? ' · ' + harvest.summary : '' }));
          }
          // Settling the narration language is not a fact about this exchange, it is a setting that
          // now governs every later turn — so it rides in the thread as its own note rather than
          // being folded into the "saved N entries" line. A warning at the tail of a longer sentence
          // is a warning nobody reads; `Spider Man But-` proved that five turns running.
          if (harvest.lang_pinned) {
            notes.push(I18N.t('edit.lang_pinned',
              { lang: I18N.t('campaign.lang_' + harvest.lang_pinned) }));
          }
        }
      } catch (e) {
        if (!live.started()) live.set('⚠️ ' + (e.message || I18N.t('play.request_failed')));
        else live.append('\n\n⚠️ ' + (e.message || I18N.t('play.stream_interrupted')));
        PPUI.aiTrouble();                                  // failed AI turn → re-verify connection
        busy = false; setBusy(false);
        if (full) threads[m].push({ role: 'ai', text: full });
        return;
      }
      PPUI.aiOnline();                                      // a reply streamed back → AI is reachable
      if (m === 'world') calNote.refresh();                 // that exchange may have just dated the story

      const scrollEl = $('.edit-scroll');
      const wasFollowing = K.nearBottom(scrollEl);   // was the reader riding the bottom of the stream?
      if (!full.trim()) { live.set('…'); full = '…'; }
      live.remove();
      await ensureLoaded(m, true);
      notes.forEach(n => threads[m].push({ role: 'note', text: n }));
      const keepTop = scrollEl ? scrollEl.scrollTop : 0;
      render(m);
      if (scrollEl) scrollEl.scrollTop = wasFollowing ? scrollEl.scrollHeight : keepTop;  // don't yank a reader who scrolled up
      busy = false; setBusy(false);
      field.focus();
    }

    async function undo() {
      if (busy) return;
      const m = mode;
      busy = true;
      const ub = $('#w-undo'); PPUI.btnBusy(ub, true);   // spinner on the undo button itself
      $('#w-send').disabled = true; field.disabled = true;
      try {
        const r = await fetch('/api/build/undo', { method: 'POST',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mode: m }) });
        const d = await r.json();
        if (!d.ok) toast(I18N.t('play.nothing_to_undo'));
        await ensureLoaded(m, true);
        render(m); scrollToEnd();
      } catch (e) { toast(I18N.t('play.undo_failed')); console.warn(e); }
      PPUI.btnBusy(ub, false);
      $('#w-send').disabled = false; field.disabled = false;
      busy = false;
    }

    function setBusy(on) {
      PPUI.btnBusy($('#w-send'), on); $('#w-undo').disabled = on; field.disabled = on;
    }

    // show(sub): make this sub-mode the active thread, load + render it, aim the input at it
    async function show(s) {
      mode = s;
      field.placeholder = PROMPT[s];
      await ensureLoaded(s);
      render(s); scrollToEnd();
    }

    field.addEventListener('input', () => K.autosize(field));
    field.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); doSend(); }
    });
    $('#w-send').addEventListener('click', () => doSend());
    $('#w-undo').addEventListener('click', undo);

    return { show };
  })();

  // ============================================================================
  //  ROSTER — read-only view of the cast's engine state (Manual → Character).
  // ============================================================================
  // Each NPC carries a three-tier agenda the engine drives them by: goal (why they are here,
  // stable) → plan (their private arc, one step enacted at a time) → todo (what their hands are
  // busy with, rewritten freely). Until this view those lived only inside prompts, so a character
  // drifting off in a wrong direction was invisible. Strictly a window: nothing here writes.
  const roster = (function () {
    const list = $('#roster-list');
    const btn  = $('#roster-reload');
    if (!list) return { load: async () => {} };
    let loading = false;

    const esc = (s) => String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    function row(labelKey, html, empty) {
      return '<div class="npc-row"><div class="npc-label">' + esc(I18N.t(labelKey)) + '</div>' +
             '<div class="npc-val' + (empty ? ' none' : '') + '">' + html + '</div></div>';
    }

    // P2 · the step's own countdown. `min` is what the plan's author sized this step at; `spent`
    // is how much in-game time has actually gone into it. Only the step being WORKED shows the
    // running pair — a step not started yet has spent nothing, and one already done has nothing
    // left to count. A step with no `min` shows no clock at all rather than a zero: no budget
    // means the model was never asked, which is not the same as "takes no time".
    function stepClock(meta, isNow) {
      const total = Number(meta.min) || 0;
      if (!total) return '';
      return ' <span class="npc-chip dim">' + esc(isNow
        ? I18N.t('edit.step_clock', { spent: Math.max(0, Number(planSpent) || 0), total: total })
        : I18N.t('edit.step_clock_only', { total: total })) + '</span>';
    }

    let planSpent = 0;      // set per card, read by stepClock for the current step only

    function steps(n) {
      // The current step is lit, earlier ones struck through, later ones dimmed — the arc's
      // position is the whole point of showing it. A step's gate (waits_for) hangs under it.
      planSpent = Number(n.plan_spent) || 0;
      return '<div class="npc-steps">' + n.plan.map((s, i) => {
        const meta = (n.plan_meta || [])[i] || {};
        const isNow = i === n.plan_step;
        const cls  = isNow ? 'now' : (i < n.plan_step ? 'done' : '');
        const gate = (isNow && meta.waits_for)
          ? '<span class="npc-gate">⏳ ' + esc(meta.waits_for) + '</span>' : '';
        const size = (meta.scale && meta.scale !== 'beat')
          ? ' <span class="npc-chip dim">' + esc(meta.scale) + '</span>' : '';
        return '<div class="npc-step ' + cls + '"><span class="n">' + (i + 1) + '.</span>' +
               '<span>' + esc(s) + size + stepClock(meta, isNow) + gate + '</span></div>';
      }).join('') + '</div>';
    }

    // R1 · an arc that ran to its end used to vanish without a trace, which reads on screen as a
    // reset or a stall. The engine now keeps the last few (plan_done) and this is where they land.
    function planDone(n) {
      const rows = (n.plan_done || []).slice().reverse();
      if (!rows.length) return '';
      return '<div class="npc-plandone"><span class="npc-pdhead">' +
        esc(I18N.t('edit.plan_done_head')) + '</span>' + rows.map(d => {
          const day  = Math.floor((Number(d.clock) || 0) / 1440) + 1;
          const mins = (Number(d.clock) || 0) % 1440;
          const when = I18N.t('edit.plan_done_when', {
            d: day,
            t: String(Math.floor(mins / 60)).padStart(2, '0') + ':' + String(mins % 60).padStart(2, '0') });
          const mark = d.why === 'finished' ? '✔' : '✖';
          const word = I18N.t(d.why === 'finished' ? 'edit.plan_done_finished' : 'edit.plan_done_gave_up');
          return '<div class="npc-pdrow"><span class="npc-pdmark">' + mark + '</span>' +
                 '<span>' + esc((d.steps || []).join(' › ')) + '</span>' +
                 '<span class="npc-pdwhen">' + esc(word) + ' · ' + esc(when) + '</span></div>';
        }).join('') + '</div>';
    }

    function card(n) {
      const shown = n.name || n.descriptor || n.npc_id;
      const chips = [];
      if (n.name && !n.name_known) chips.push('<span class="npc-chip dim">' + esc(I18N.t('edit.roster_unmet')) + '</span>');
      if (n.mood)     chips.push('<span class="npc-chip dim">' + esc(n.mood) + '</span>');
      if (n.blocked)  chips.push('<span class="npc-chip">' + esc(I18N.t('edit.roster_blocked', { n: n.blocked })) + '</span>');
      return '<article class="npc-card">' +
        '<div class="npc-top"><span class="npc-name">' + esc(shown) + '</span>' +
        (n.name && n.descriptor ? '<span class="npc-desc">' + esc(n.descriptor) + '</span>' : '<span class="npc-desc"></span>') +
        chips.join('') + '</div>' +
        row('edit.roster_goal', esc(n.goal) || esc(I18N.t('edit.roster_none')), !n.goal) +
        row('edit.roster_plan',
            (n.plan.length ? steps(n) : esc(I18N.t('edit.roster_no_plan'))) + planDone(n),
            !n.plan.length && !(n.plan_done || []).length) +
        row('edit.roster_todo',
            n.todo.length ? esc(n.todo.join(' · ')) : esc(I18N.t('edit.roster_none')), !n.todo.length) +
        '</article>';
    }

    async function load() {
      if (loading) return;
      loading = true;
      try {
        const d = await getJSON('/api/npcs');
        const npcs = d.npcs || [];
        list.innerHTML = npcs.length
          ? npcs.map(card).join('')
          : '<div class="roster-empty">' + esc(I18N.t('edit.roster_empty')) + '</div>';
      } catch (e) {
        list.innerHTML = '<div class="roster-empty">' + esc(I18N.t('edit.roster_failed')) + '</div>';
        console.warn('[edit] roster load failed', e);
      } finally { loading = false; }
    }

    if (btn) btn.addEventListener('click', load);
    return { load };
  })();


  // ============================================================================
  //  🔐 SECRETS — the registry (Manual → World).  2026-09-05
  // ============================================================================
  // The wall this feeds: a character may act on a classified fact ONLY when its code stands on
  // their own sheet. So the registry answers "what facts exist"; the Play drawer's sheet answers
  // "who holds which" — two questions, two places, on purpose.
  //
  // ⚠️ Deliberately NO "who knows this" editor here. Handing out a code needs the cast list, the
  // sheet and the view gate, all of which already exist in the drawer; a second editor would be a
  // second way to be wrong about the same field. What this panel shows instead is the READ-ONLY
  // holder list the server already computes (`known_by`), so the author can see the spread without
  // opening every card.
  const secrets = (function () {
    const list = $('#secrets-list');
    const btn  = $('#secrets-reload');
    const inp  = $('#secret-input');
    const add  = $('#secret-add');
    if (!list) return { load: async () => {} };
    let loading = false;

    const esc = (s) => String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    function card(e) {
      const who = Array.isArray(e.known_by) ? e.known_by : [];
      // 🔑 PC ก่อนเสมอ แล้วค่อยคนอื่น — ผู้เขียนถามว่า "รั่วไปถึงใครแล้ว" ซึ่งวัดจากผู้เล่นออกไป
      const names = (e.pc_knows ? [esc(I18N.t('edit.secret_pc'))] : [])
        .concat(who.map((h) => esc(h.name || h.npc_id) + (h.dead ? ' †' : '')));
      const known = names.length
        ? names.join(' · ')
        : '<span class="sk-nobody">' + esc(I18N.t('edit.secret_nobody')) + '</span>';
      return '<article class="npc-card sk-card" data-secret="' + esc(e.id) + '">' +
        '<div class="npc-top"><span class="npc-name">' + esc(e.text) + '</span>' +
        (e.born_turn != null ? '<span class="npc-chip dim">T' + esc(String(e.born_turn)) + '</span>' : '') +
        '<button type="button" class="sk-del" data-secret-del="' + esc(e.id) + '" ' +
          'title="' + esc(I18N.t('edit.secret_del')) + '">×</button></div>' +
        '<div class="npc-row"><div class="npc-label">' + esc(I18N.t('edit.secret_known_by')) + '</div>' +
        '<div class="npc-val' + (names.length ? '' : ' none') + '">' + known + '</div></div>' +
        '</article>';
    }

    async function load() {
      if (loading) return;
      loading = true;
      try {
        const d = await getJSON('/api/secrets');
        const ents = d.entries || [];
        list.innerHTML = ents.length
          ? ents.map(card).join('')
          : '<div class="roster-empty">' + esc(I18N.t('edit.secret_empty')) + '</div>';
      } catch (e) {
        list.innerHTML = '<div class="roster-empty">' + esc(I18N.t('edit.secret_failed')) + '</div>';
        console.warn('[edit] secrets load failed', e);
      } finally { loading = false; }
    }

    async function post(body) {
      const r = await fetch('/api/secrets', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body), cache: 'no-store' });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.ok) throw new Error(d.error || ('HTTP ' + r.status));
      return d;
    }

    async function doAdd() {
      const text = (inp.value || '').trim();
      if (!text) return;
      PPUI.btnBusy(add, true); inp.disabled = true;
      try {
        const d = await post({ op: 'add', text: text });
        inp.value = '';
        // บอกให้เห็นว่าเครื่องแจกให้ใครไปแล้วบ้าง — ไม่งั้นการแจกอัตโนมัติเป็นของที่มองไม่เห็น
        const n = (d.seeded || []).length;
        toast(n ? I18N.t('edit.secret_seeded', { n: n }) : I18N.t('edit.secret_added'));
        await load();
      } catch (e) { toast(String(e && e.message || e)); console.warn(e); }
      PPUI.btnBusy(add, false); inp.disabled = false; inp.focus();
    }

    if (btn) btn.addEventListener('click', load);
    if (add) add.addEventListener('click', doAdd);
    if (inp) inp.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); doAdd(); }
    });
    // ลบ: ยืนยันด้วยมือ เพราะมันถอนรหัสออกจากการ์ดทุกใบพร้อมกัน — กู้คืนไม่ได้ด้วยการกดปุ่มเดียว
    list.addEventListener('click', async (e) => {
      const b = e.target.closest('.sk-del');
      if (!b || b.disabled) return;
      const sid = b.dataset.secretDel || '';
      if (!sid || !window.confirm(I18N.t('edit.secret_del_ask'))) return;
      b.disabled = true;
      try { await post({ op: 'del', id: sid }); await load(); }
      catch (err) { b.disabled = false; toast(String(err && err.message || err)); }
    });
    return { load };
  })();

  // ---- boot: make this campaign the engine's active db, load its saved settings ----
  (async function boot() {
    // v2 phase 8A: a v2 save is built on its own Wingman page (wingman.html), not here. Asked BEFORE the
    // select below so a v2 save never moves the shared pointer on its way past. /api/play/status is the same
    // question play.js asks (`engine` is only sent by v2_status); if it cannot answer, stay on the v1 page.
    try {
      const st = await getJSON('/api/play/status');
      if (st && st.engine === 'v2') { location.replace('wingman.html?id=' + encodeURIComponent(id)); return; }
    } catch (_e) { /* unknown → the classic page, as before */ }
    try { await Store.select(id); }
    catch (e) { toast(I18N.t('edit.open_campaign_failed')); console.warn('[edit] select failed', e); }
    await Promise.all([worldApi.load(), mainCharApi.load(), charApi.load(), openApi.load()]);
    setMode('manual');
    PPUI.hideBoot();
  })();
})();
