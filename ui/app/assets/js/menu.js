/* ===== PulsarPrime — Main Menu logic =====
   Campaign list comes from the PulsarPrime backend (/api/campaigns) — folder-per-
   campaign, so what you see here is exactly what the engine has. Infinite scroll
   + lazy loading stay as before; only the data source changed (async now).

   Dev-only: menu.html?demo=30 fills the grid with N synthetic cards (in-memory,
   NOT saved, NOT sent to the backend) purely to exercise scroll / lazy load. */
(function () {
  'use strict';

  const params = new URLSearchParams(location.search);
  const demoN  = +params.get('demo') || 0;
  const isDemo = demoN > 1;

  const $ = (s, r = document) => r.querySelector(s);

  let campaigns = [];

  function demoCampaigns() {
    const out = [{ id: 'Imagine', name: 'Imagine', turns: 1, sizeMB: 3, active: true }];
    for (let i = 2; i <= demoN; i++) {
      out.push({ id: 'Test ' + i, name: 'Test Campaign ' + i,
                 turns: ((i * 13) % 240) + 1, sizeMB: +(((i * 7) % 40) + 1).toFixed(1), active: false });
    }
    return out;
  }

  // ---- helpers ----
  function fmtSize(mb) {
    return mb >= 1024 ? (mb / 1024).toFixed(1) + ' GB' : mb.toFixed(1) + ' MB';
  }
  function updateStats() {
    const n = campaigns.length;
    const total = campaigns.reduce((s, c) => s + c.sizeMB, 0);
    $('#stats').innerHTML = `<b>${n}</b> ${I18N.t(n === 1 ? 'menu.stats_campaign' : 'menu.stats_campaigns')} · ${fmtSize(total)}`;
  }

  // ---- infinite scroll / lazy load ----
  const PAGE = 8;
  let shown = 0;
  const grid = $('#grid');
  const sentinel = $('#sentinel');

  const lazyObs = new IntersectionObserver((entries) => {
    entries.forEach(e => {
      if (e.isIntersecting) {
        const card = e.target;
        lazyObs.unobserve(card);
        setTimeout(() => card.classList.add('loaded'), 180 + Math.random() * 320);
      }
    });
  }, { rootMargin: '120px' });

  function metaText(c) {
    // A brand-new campaign has nothing to count yet — "New" reads better than "0 turns · 0.0 MB".
    if (!c.turns) return I18N.t('menu.stat_new');
    return I18N.t(c.turns === 1 ? 'menu.stat_turn' : 'menu.stat_turns', { n: c.turns, size: fmtSize(c.sizeMB) });
  }
  function cardHTML(c) {
    return `
      <div class="card-img">
        <div class="thumb"></div><div class="shimmer"></div>
        <div class="card-motif" aria-hidden="true">
          <svg viewBox="0 0 120 120">
            <circle class="cm-ring" cx="60" cy="60" r="46" stroke-width="1.1" stroke-dasharray="66 24 30 200"/>
            <circle class="cm-ring" cx="60" cy="60" r="31" stroke-width="0.9" stroke-dasharray="2 8"/>
            <circle class="cm-core" cx="60" cy="60" r="6"/>
          </svg>
        </div>
        ${c.hasCover ? `<img class="card-cover" src="/api/campaigns/cover?name=${encodeURIComponent(c.id)}&v=${c.coverVer || 0}" alt="" onerror="this.remove()">` : ''}
        ${c.active ? '<span class="card-date">active</span>' : ''}
        <button class="dots" title="${I18N.t('common.more')}" aria-label="${I18N.t('common.more')}">⋮</button>
      </div>
      <div class="card-body">
        <h3 class="card-title">${escapeHTML(c.name)}</h3>
        <div class="card-foot">
          <span class="card-meta">${metaText(c)}</span>
          <button class="play" title="${I18N.t('common.play')}" aria-label="${I18N.t('common.play')}">
            <svg viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg><span>${I18N.t('common.play')}</span>
          </button>
        </div>
      </div>`;
  }
  function escapeHTML(s) {
    return String(s).replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
  }

  function renderNext() {
    const old = grid.querySelector('.empty'); if (old) old.remove();
    if (campaigns.length === 0) {
      const e = document.createElement('div');
      e.className = 'empty';
      e.style.gridColumn = '1 / -1';
      e.textContent = I18N.t('menu.empty');
      grid.insertBefore(e, sentinel);
      return;
    }
    const slice = campaigns.slice(shown, shown + PAGE);
    slice.forEach(c => {
      const el = document.createElement('div');
      el.className = 'card';
      el.dataset.id = c.id;
      el.innerHTML = cardHTML(c);
      grid.insertBefore(el, sentinel);
      requestAnimationFrame(() => el.classList.add('in'));
      lazyObs.observe(el);
      wireCard(el, c);
    });
    shown += slice.length;
  }

  const scroller = $('#scroll');
  function sentinelNear() {
    const s = sentinel.getBoundingClientRect();
    const c = scroller.getBoundingClientRect();
    return s.top <= c.bottom + 240;
  }
  let filling = false;
  function loadMore() {
    if (filling) return;
    filling = true;
    while (shown < campaigns.length && sentinelNear()) renderNext();
    filling = false;
  }
  function fill() {
    if (campaigns.length === 0) { renderNext(); }
    else loadMore();
  }

  const scrollObs = new IntersectionObserver((entries) => {
    if (entries[0].isIntersecting) loadMore();
  }, { root: scroller, rootMargin: '240px' });
  addEventListener('resize', loadMore);

  function resetGrid() {
    grid.querySelectorAll('.card, .empty').forEach(n => n.remove());
    shown = 0;
    fill();
    updateStats();
  }

  // Pull the live campaign list from the backend (or synthetic list in demo).
  async function reload() {
    if (isDemo) { campaigns = demoCampaigns(); resetGrid(); PPUI.hideBoot(); return; }
    try {
      campaigns = await Store.list();
    } catch (e) {
      campaigns = [];
      toast(I18N.t('menu.engine_unreachable'));
      console.warn('[menu] load failed', e);
    }
    resetGrid();
    PPUI.hideBoot();
  }

  // ---- per-card interactions ----
  function wireCard(el, c) {
    el.querySelector('.play').addEventListener('click', (ev) => {
      ev.stopPropagation();
      openPlay(c);
    });
    el.addEventListener('click', () => openCampaign(c));
    el.querySelector('.dots').addEventListener('click', (ev) => {
      ev.stopPropagation();
      openCtx(ev.currentTarget, c);
    });
  }
  async function enter(url, c) {
    if (!isDemo) {
      try { await Store.select(c.id); }
      catch (e) { toast(I18N.t('menu.open_failed')); console.warn('[menu] select failed', e); return; }
    }
    location.href = url;
  }
  function openCampaign(c) { enter(`campaign.html?id=${encodeURIComponent(c.id)}`, c); }
  function openPlay(c)     { enter(`play.html?id=${encodeURIComponent(c.id)}`, c); }
  function openEdit(c)     { enter(`edit.html?id=${encodeURIComponent(c.id)}`, c); }
  function openShare(c)    { enter(`share.html?id=${encodeURIComponent(c.id)}`, c); }

  // ---- context menu ----
  let ctxEl = null;
  function closeCtx() { if (ctxEl) { ctxEl.remove(); ctxEl = null; } }
  function openCtx(anchor, c) {
    closeCtx();
    ctxEl = document.createElement('div');
    ctxEl.className = 'ctx';
    ctxEl.innerHTML =
      `<button data-a="edit">${I18N.t('common.edit')}</button>
       <button data-a="share">${I18N.t('common.share')}</button>
       <button data-a="rename">${I18N.t('common.rename')}</button>
       <button data-a="duplicate">${I18N.t('menu.duplicate')}</button>
       ${c.campaignType === 'fanfic' ? `<button data-a="deepen">${I18N.t('menu.deepen')}</button>` : ''}
       <button data-a="reset">${I18N.t('menu.reset_play')}</button>
       <button data-a="reset-maincharacter">${I18N.t('menu.reset_maincharacter')}</button>
       <button data-a="reset-character">${I18N.t('menu.reset_character')}</button>
       <button data-a="delete" class="danger">${I18N.t('common.delete')}</button>`;
    document.body.appendChild(ctxEl);
    const r = anchor.getBoundingClientRect();
    const w = ctxEl.offsetWidth, h = ctxEl.offsetHeight;
    ctxEl.style.left = Math.min(r.left, innerWidth - w - 10) + 'px';
    ctxEl.style.top = Math.min(r.bottom + 4, innerHeight - h - 10) + 'px';
    ctxEl.addEventListener('click', async (ev) => {
      const a = ev.target.dataset.a; if (!a) return;
      closeCtx();
      if (a === 'edit') {
        openEdit(c);
      } else if (a === 'share') {
        openShare(c);
      } else if (a === 'delete') {
        if (!confirm(I18N.t('menu.delete_confirm', { name: c.name }))) return;
        if (isDemo) { campaigns = campaigns.filter(x => x.id !== c.id); resetGrid(); toast(I18N.t('menu.deleted')); return; }
        try { await Store.remove(c.id); toast(I18N.t('menu.deleted')); }
        catch (e) { toast(I18N.t('common.delete_failed')); console.warn(e); }
        reload();
      } else if (a === 'reset') {
        // Reset only the PLAY layer — the world & characters the author built are kept.
        if (!confirm(I18N.t('menu.reset_confirm', { name: c.name }))) return;
        if (isDemo) { toast(I18N.t('menu.reset_done')); return; }
        try {
          const r = await Store.resetPlay(c.id);
          toast(r && r.baseline === false ? I18N.t('menu.reset_besteffort') : I18N.t('menu.reset_done'));
        } catch (e) { toast(I18N.t('menu.reset_failed')); console.warn('[menu] reset-play failed', e); }
        reload();
      } else if (a === 'reset-maincharacter' || a === 'reset-character') {
        // Empty ONE character category to a blank slate (pc = Main Character, npc = the cast); the rest
        // of the world is kept. The playthrough is wiped too (a blank character can't back a story).
        const scope = (a === 'reset-maincharacter') ? 'pc' : 'npc';
        const kind  = (scope === 'pc') ? 'maincharacter' : 'character';
        if (!confirm(I18N.t('menu.reset_' + kind + '_confirm', { name: c.name }))) return;
        if (isDemo) { toast(I18N.t('menu.reset_' + kind + '_done')); return; }
        try {
          await Store.resetCharacter(c.id, scope);
          toast(I18N.t('menu.reset_' + kind + '_done'));
        } catch (e) { toast(I18N.t('menu.reset_failed')); console.warn('[menu] reset-character failed', e); }
        reload();
      } else if (a === 'duplicate') {
        // Copy the WHOLE campaign to a new "<name> (copy)"; the copy is inert (not made active).
        if (isDemo) { toast(I18N.t('menu.duplicate_failed')); return; }
        try {
          const r = await Store.duplicate(c.id);
          toast(I18N.t('menu.duplicate_done', { name: (r && r.name) || c.name }));
        } catch (e) { toast(I18N.t('menu.duplicate_failed')); console.warn('[menu] duplicate failed', e); }
        reload();
      } else if (a === 'deepen') {
        // Re-research this fanfic campaign's shallowest characters in place (full-page raw + deepen),
        // reusing the raw store — upgrades a cast the old lead-only build left thin, no rebuild needed.
        if (isDemo) { toast(T('menu.fanfic_demo')); return; }
        if (!confirm(I18N.t('menu.deepen_confirm', { name: c.name }))) return;
        codexRunBegin(T('menu.deepen_starting'));
        try {
          await Store.codexDeepen(c.id, {}, onCodexEvent);
        } catch (e) {
          codexLine('⚠ ' + (e.message || 'deepen failed'));
        }
        codexRunEnd();
      } else if (a === 'rename') {
        const name = prompt(I18N.t('menu.rename_prompt'), c.name);
        if (!name || !name.trim() || name.trim() === c.name) return;
        if (isDemo) { c.name = name.trim(); resetGrid(); return; }
        try { await Store.rename(c.id, name.trim()); }
        catch (e) { toast(e.message || I18N.t('common.rename_failed')); console.warn(e); }
        reload();
      }
    });
  }
  addEventListener('click', (e) => { if (ctxEl && !ctxEl.contains(e.target)) closeCtx(); });
  addEventListener('scroll', closeCtx, true);

  // ---- create campaign modal (OC | Fanfic) ----
  const T = (k, v) => (window.I18N ? I18N.t(k, v) : k);
  const overlay = $('#overlay'), input = $('#camp-name'), createBtn = $('#create-confirm');
  const modePick = $('#mode-pick'), fanficFields = $('#fanfic-fields');
  const sourceInput = $('#fanfic-source'), densitySel = $('#fanfic-density');
  const depthSel = $('#fanfic-depth'), mustInput = $('#fanfic-must'), entryInput = $('#fanfic-entry');
  const warnEl = $('#fanfic-warn'), countEl = $('#fanfic-count'), nameErrEl = $('#camp-name-err');
  let probedSource = '', probedCount = null;

  // Show why the typed name won't work, live, and keep Create disabled while it won't. Returns the
  // reason code ('' when fine) — the campaign name becomes a real folder, so it has to be legal on
  // Windows too, not just here. The server re-checks; this is only so nobody types a whole name
  // and finds out after a round-trip.
  function refreshNameErr() {
    const code = PPUI.nameReason(input.value);
    if (nameErrEl) {
      nameErrEl.textContent = code && input.value.trim() ? PPUI.nameReasonText(code) : '';
      nameErrEl.hidden = !nameErrEl.textContent;
    }
    return code;
  }
  // "Everyone" (exhaustive) is much heavier — swap in a stronger token/time warning for it
  function refreshWarn() {
    const k = densitySel.value === 'all' ? 'menu.fanfic_token_warn_all' : 'menu.fanfic_token_warn';
    if (warnEl) { warnEl.setAttribute('data-i18n', k); warnEl.textContent = T(k); }
  }
  // Preflight (staged research): when a source is entered, show how many characters its Fandom wiki has
  async function probeSource() {
    const src = sourceInput.value.trim();
    if (!src || src === probedSource) return;
    probedSource = src; probedCount = null;
    if (!countEl) return;
    countEl.hidden = false; countEl.textContent = T('menu.codex_probing');
    try {
      const r = await Store.codexProbe(src);
      if (sourceInput.value.trim() !== src) return;          // user moved on — ignore stale result
      probedCount = (r && r.count) || 0;
      countEl.textContent = probedCount > 0
        ? T('menu.codex_probe_count', { n: probedCount, source: src })
        : T('menu.codex_probe_none');
    } catch (_e) {
      countEl.hidden = true; probedSource = '';              // best-effort — never block Create
    }
  }
  densitySel.addEventListener('change', refreshWarn);
  sourceInput.addEventListener('blur', probeSource);
  sourceInput.addEventListener('change', probeSource);
  let mode = 'oc';

  function setMode(m) {
    mode = (m === 'fanfic') ? 'fanfic' : 'oc';
    modePick.querySelectorAll('.mode-card').forEach(c =>
      c.classList.toggle('active', c.dataset.mode === mode));
    fanficFields.hidden = (mode !== 'fanfic');
    refreshCreateEnabled();
  }
  function refreshCreateEnabled() {
    const okName = !!input.value.trim() && !refreshNameErr();
    createBtn.disabled = mode === 'fanfic' ? !(okName && sourceInput.value.trim()) : !okName;
  }
  function openCreate() {
    overlay.classList.add('open');
    input.value = ''; sourceInput.value = '';
    probedSource = ''; probedCount = null;
    if (countEl) countEl.hidden = true;
    if (nameErrEl) { nameErrEl.hidden = true; nameErrEl.textContent = ''; }
    setMode('oc'); refreshWarn();
    setTimeout(() => input.focus(), 60);
  }
  function closeCreate() { overlay.classList.remove('open'); }

  async function confirmCreate() {
    const name = input.value.trim();
    if (!name) return;
    if (mode === 'fanfic') return confirmFanfic(name);
    if (isDemo) {
      campaigns.unshift({ id: name, name, turns: 0, sizeMB: 0, active: false });
      closeCreate(); resetGrid(); toast(T('menu.created', { name })); return;
    }
    PPUI.btnBusy(createBtn, true);
    try {
      await Store.create(name);
      PPUI.btnBusy(createBtn, false);
      closeCreate();
      await reload();
      $('#scroll').scrollTo({ top: 0, behavior: 'smooth' });
      toast(T('menu.created', { name }));
    } catch (e) {
      // the server re-checks the name and may reject one the client's copy of the rules missed
      toast(PPUI.nameReasonText(e.code) || e.message || I18N.t('menu.create_failed'));
      PPUI.btnBusy(createBtn, false);
    }
  }

  // ---- fanfic: create → select → stream the Codex research loop ----
  const codexOverlay = $('#codex-overlay'), codexPhase = $('#codex-phase'),
        codexLog = $('#codex-log'), codexClose = $('#codex-close'), codexStop = $('#codex-stop');
  let codexToken = null;               // stop token for the run in flight (from its first SSE event)
  function codexLine(txt) {
    const el = document.createElement('div');
    el.className = 'codex-line'; el.textContent = txt;
    codexLog.appendChild(el); codexLog.scrollTop = codexLog.scrollHeight;
  }
  // Open the overlay for a fresh run: clear log, show the Stop button, disable Done until the stream ends.
  function codexRunBegin(startText) {
    codexLog.innerHTML = ''; codexToken = null;
    codexClose.disabled = true;
    codexStop.hidden = false; codexStop.disabled = false;
    codexPhase.textContent = startText;
    codexOverlay.classList.add('open');
  }
  // Stream ended (finished OR stopped): hide Stop, let the user close.
  function codexRunEnd() { codexStop.hidden = true; codexClose.disabled = false; }
  codexStop.addEventListener('click', () => {
    codexStop.disabled = true;                        // one press; the loop halts at the next character
    codexPhase.textContent = T('menu.codex_stopping');
    Store.codexStop(codexToken);
  });
  function onCodexEvent(ev) {
    const p = ev.phase;
    if (p === 'start') { if (ev.token) codexToken = ev.token; return; }
    if (p === 'resolve')      codexPhase.textContent = T('menu.codex_resolve');
    else if (p === 'world')   codexPhase.textContent = T('menu.codex_world');
    else if (p === 'world_fact') codexLine('🌍 ' + (ev.category || '') + (ev.name ? ' — ' + ev.name : ''));
    else if (p === 'cast_start') codexPhase.textContent = T('menu.codex_cast', { n: ev.target });
    else if (p === 'cast')    codexLine('✓ ' + ev.name + (ev.tier && ev.tier !== 'main' ? ' ·' + ev.tier : '') + '  (' + ev.done + '/' + ev.target + ')');
    else if (p === 'cast_miss') codexLine('· ' + T('menu.codex_skip', { name: ev.name }));
    else if (p === 'timeline') codexPhase.textContent = T('menu.codex_timeline');
    else if (p === 'timeline_event') codexLine('📜 ' + ev.title + ' (' + ev.impact + ')');
    else if (p === 'deepen_start') codexPhase.textContent = T('menu.deepen_running', { n: ev.target, skip: ev.skipped || 0 });
    else if (p === 'deepen') codexLine('✓ ' + ev.name + '  (' + ev.done + '/' + ev.target + ')');
    else if (p === 'deepen_miss') codexLine('· ' + T('menu.codex_skip', { name: ev.name }));
    else if (p === 'deepen_done') codexPhase.textContent = T('menu.deepen_done', { n: ev.deepened, rest: ev.remaining || 0 });
    else if (p === 'report') {
      const c = (ev.report && ev.report.coverage) || {};
      codexPhase.textContent = T('menu.codex_done',
        { cast: c.cast || 0, world: c.world_facts || 0, timeline: c.timeline_events || 0 });
    } else if (ev.type === 'error') codexLine('⚠ ' + (ev.text || 'error'));
  }
  async function confirmFanfic(name) {
    const source = sourceInput.value.trim();
    const density = densitySel.value || 'main';
    const depth = depthSel.value || 'standard';
    const must_include = (mustInput.value || '').split(',').map(s => s.trim()).filter(Boolean);
    const entry_point = (entryInput.value || '').trim();
    if (!source) return;
    if (isDemo) { toast(T('menu.fanfic_demo')); return; }
    PPUI.btnBusy(createBtn, true);
    try {
      await Store.create(name, { campaign_type: 'fanfic', source });
      await Store.select(name);
    } catch (e) {
      toast(e.message || I18N.t('menu.create_failed')); PPUI.btnBusy(createBtn, false); return;
    }
    PPUI.btnBusy(createBtn, false);
    closeCreate();
    // open progress overlay
    codexRunBegin(T('menu.codex_starting'));
    try {
      await Store.codexBuild(source, { density, depth, must_include, entry_point }, onCodexEvent);
    } catch (e) {
      codexLine('⚠ ' + (e.message || 'build failed'));
    }
    codexRunEnd();
  }
  codexClose.addEventListener('click', async () => {
    codexOverlay.classList.remove('open');
    await reload();
    $('#scroll').scrollTo({ top: 0, behavior: 'smooth' });
    toast(T('menu.fanfic_ready'));
  });

  modePick.addEventListener('click', (e) => {
    const card = e.target.closest('.mode-card');
    if (card) setMode(card.dataset.mode);
  });
  $('#create-btn').addEventListener('click', openCreate);
  $('#create-cancel').addEventListener('click', closeCreate);
  createBtn.addEventListener('click', confirmCreate);
  input.addEventListener('input', refreshCreateEnabled);
  sourceInput.addEventListener('input', refreshCreateEnabled);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !createBtn.disabled) confirmCreate();
    if (e.key === 'Escape') closeCreate();
  });
  sourceInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !createBtn.disabled) confirmCreate();
    if (e.key === 'Escape') closeCreate();
  });
  overlay.addEventListener('click', (e) => { if (e.target === overlay) closeCreate(); });

  // ---- import a shared campaign (.ppcamp) ----
  // The receiving half of Share: a friend's bundle becomes a NEW campaign. It never overwrites
  // one you already have (a clashing name gets " (2)") and is not made active — it just appears
  // in the grid ready to open. Errors come back as short codes the dictionary translates.
  const importInput = $('#import-input');
  async function doImport(file) {
    if (!file) return;
    if (isDemo) { toast(T('menu.import_failed')); return; }
    const btn = $('#import-btn');
    PPUI.btnBusy(btn, true);
    try {
      const r = await Store.importBundle(file);
      const parts = (r.parts || []).map(p => T('share.part_' + p)).join(' · ');
      toast(T('menu.imported', { name: r.name }) + (parts ? ' — ' + parts : ''));
      await reload();
      $('#scroll').scrollTo({ top: 0, behavior: 'smooth' });
    } catch (e) {
      const known = ['not-a-bundle', 'bad-format', 'too-big', 'too-many-files', 'empty',
                     'bad-entry', 'name-taken', 'no-file'];
      toast(known.indexOf(e.code) >= 0 ? T('menu.import_err_' + e.code.replace(/-/g, '_'))
                                       : (e.message || T('menu.import_failed')));
      console.warn('[menu] import failed', e);
    }
    PPUI.btnBusy(btn, false);
  }
  $('#import-btn').addEventListener('click', () => importInput.click());
  importInput.addEventListener('change', () => {
    const f = importInput.files && importInput.files[0];
    importInput.value = '';                    // reset so picking the same file twice still fires
    doImport(f);
  });

  // ---- top-bar nav ----
  $('#brand').addEventListener('click', () => location.href = 'menu.html');
  $('#settings-btn').addEventListener('click', () => location.href = 'settings.html');

  // ---- toast ----
  let toastTimer;
  function toast(msg) {
    const t = $('#toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
  }

  // ---- boot ----
  scrollObs.observe(sentinel);
  reload();
  if (params.get('create') === '1') openCreate();

  // Returning here from a detail/edit page via the browser Back button (or an in-app history.back)
  // restores this page from the bfcache — a frozen snapshot with the OLD grid: stale cover images and
  // stale names after an edit/rename. Re-pull the campaigns and re-render so covers/names are current.
  addEventListener('pageshow', (e) => { if (e.persisted) reload(); });
})();
