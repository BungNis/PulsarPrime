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
  let visible = [];
  let featuredId;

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

  function metaText(c) {
    // A brand-new campaign has nothing to count yet — "New" reads better than "0 turns · 0.0 MB".
    const base = !c.turns ? I18N.t('menu.stat_new')
      : I18N.t(c.turns === 1 ? 'menu.stat_turn' : 'menu.stat_turns', { n: c.turns, size: fmtSize(c.sizeMB) });
    return c.worldLock ? base + ' · ' + I18N.t('menu.stat_locked') : base;   // SHAREKIT Q14 · the world is locked
  }
  const coverOrder = [3, 1, 2, 0];
  function artwork(c) {
    let hash = 2166136261;
    for (const char of c.id) hash = Math.imul(hash ^ char.codePointAt(0), 16777619);
    const cover = c.hasCover
      ? `<img src="/api/campaigns/cover?name=${encodeURIComponent(c.id)}&v=${encodeURIComponent(c.coverVer)}" alt="">`
      : '';
    return `<span class="menu-art"><span class="menu-sprite" data-cover="${coverOrder[(hash >>> 22) % coverOrder.length]}"></span>${cover}</span>`;
  }

  function watchCover(container) {
    const img = container.querySelector('.menu-art img');
    if (!img) return;
    img.addEventListener('error', () => img.remove(), {once: true});
    if (img.complete && img.naturalWidth === 0) img.remove();
  }

  function cardHTML(c) {
    const name = escapeHTML(c.name);
    return `
      <button class="menu-pick" type="button" aria-label="${name}" aria-pressed="${c.id === featuredId}">
        ${artwork(c)}
        ${c.active ? `<span class="menu-active">${I18N.t('menu.active')}</span>` : ''}
      </button>
      <div class="menu-card-copy">
        <h3><button type="button" class="menu-open">${name}</button></h3>
        <button class="dots" type="button" aria-expanded="false" title="${I18N.t('common.more')}" aria-label="${I18N.t('common.more')} · ${name}">⋯</button>
        <div class="menu-card-foot">
          <span class="card-meta">${metaText(c)}</span>
          <button class="play" type="button" aria-label="${I18N.t('common.play')} · ${name}">
            <svg aria-hidden="true" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg><span>${I18N.t('common.play')}</span>
          </button>
        </div>
      </div>`;
  }

  function renderFeatured() {
    const hero = $('#menu-hero');
    const selected = campaigns.find(c => c.id === featuredId);
    const c = selected || campaigns.find(c => c.active) || campaigns[0];
    hero.hidden = !c;
    if (!c) {
      featuredId = undefined;
      hero.replaceChildren();
      return;
    }
    featuredId = c.id;
    hero.innerHTML = `${artwork(c)}
      <div class="menu-hero-copy">
        <div class="menu-kicker">${I18N.t(selected || c.active ? 'menu.selected' : 'menu.suggested')}</div>
        <h2>${escapeHTML(c.name)}</h2>
        <p>${metaText(c)}</p>
        <div class="menu-hero-actions">
          <button type="button" class="menu-primary"><span aria-hidden="true">▶</span> ${I18N.t(c.turns ? 'menu.resume' : 'common.play')}</button>
          ${c.engine === 'v2' ? `<a class="menu-wingman" href="wingman.html?id=${encodeURIComponent(c.id)}">${I18N.t('menu.wingman')}</a>` : ''}
          <button type="button" class="menu-details">${I18N.t('menu.details')} <span aria-hidden="true">›</span></button>
        </div>
      </div>
      ${isDemo ? '' : `<a class="menu-share" href="share.html?id=${encodeURIComponent(c.id)}">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 15V3m-4 4 4-4 4 4M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/></svg>
        <span>${I18N.t('common.share')}</span>
      </a>`}`;
    watchCover(hero);
    $('.menu-primary', hero).addEventListener('click', () => openPlay(c));
    $('.menu-details', hero).addEventListener('click', () => openCampaign(c));
  }

  function escapeHTML(s) {
    return String(s).replace(/[&<>"']/g, m => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m]));
  }

  function renderNext() {
    const old = grid.querySelector('.empty'); if (old) old.remove();
    if (visible.length === 0) {
      const e = document.createElement('div');
      e.className = 'empty';
      e.style.gridColumn = '1 / -1';
      e.textContent = I18N.t(campaigns.length ? 'menu.no_matches' : 'menu.empty');
      grid.insertBefore(e, sentinel);
      return;
    }
    const slice = visible.slice(shown, shown + PAGE);
    slice.forEach(c => {
      const el = document.createElement('div');
      el.className = 'card';
      el.dataset.id = c.id;
      el.innerHTML = cardHTML(c);
      grid.insertBefore(el, sentinel);
      watchCover(el);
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
    while (shown < visible.length && sentinelNear()) renderNext();
    filling = false;
  }
  function fill() {
    if (visible.length === 0) { renderNext(); }
    else loadMore();
  }

  const scrollObs = new IntersectionObserver((entries) => {
    if (entries[0].isIntersecting) loadMore();
  }, { root: scroller, rootMargin: '240px' });
  addEventListener('resize', loadMore);

  const search = $('#menu-search');
  function filterGrid() {
    closeCtx();
    const query = search.value.trim().toLocaleLowerCase(I18N.lang).normalize();
    visible = campaigns.filter(c => c.name.toLocaleLowerCase(I18N.lang).normalize().includes(query));

    grid.querySelectorAll('.card, .empty').forEach(n => n.remove());
    shown = 0;
    fill();
  }

  function resetGrid() {
    featuredId = undefined;
    renderFeatured();
    filterGrid();
    updateStats();
  }

  search.addEventListener('input', filterGrid);
  function setView(list) {
    closeCtx();
    grid.classList.toggle('menu-list', list);
    $('#menu-grid').setAttribute('aria-pressed', !list);
    $('#menu-list').setAttribute('aria-pressed', list);
    if (visible.length) fill();
  }
  $('#menu-grid').addEventListener('click', () => setView(false));
  $('#menu-list').addEventListener('click', () => setView(true));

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
    $('.play', el).addEventListener('click', () => openPlay(c));
    $('.menu-open', el).addEventListener('click', () => openCampaign(c));
    $('.menu-pick', el).addEventListener('click', () => {
      featuredId = c.id;
      renderFeatured();
      grid.querySelectorAll('.menu-pick').forEach(button => {
        button.setAttribute('aria-pressed', button.closest('.card').dataset.id === c.id);
      });
      if ($('#menu-hero').getBoundingClientRect().top < scroller.getBoundingClientRect().top) {
        scroller.scrollTo({top: 0});
        $('.menu-primary').focus({preventScroll: true});
      }
    });
    $('.dots', el).addEventListener('click', event => {
      event.stopPropagation();
      const anchor = event.currentTarget;
      if (ctxAnchor === anchor) closeCtx(true);
      else openCtx(anchor, c);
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
  function openEdit(c)     { enter(`${c.engine === 'v2' ? 'wingman' : 'edit'}.html?id=${encodeURIComponent(c.id)}`, c); }   // UIPASS A11
  function openShare(c)    { enter(`share.html?id=${encodeURIComponent(c.id)}`, c); }

  // ---- context menu ----
  let ctxEl = null;
  let ctxAnchor = null;
  function closeCtx(restoreFocus = false) {
    if (!ctxEl) return;
    ctxEl.remove();
    ctxAnchor.setAttribute('aria-expanded', 'false');
    if (restoreFocus) ctxAnchor.focus();
    ctxEl = ctxAnchor = null;
  }
  function openCtx(anchor, c) {
    closeCtx();
    ctxEl = document.createElement('div');
    ctxEl.className = 'ctx';
    ctxEl.innerHTML =
      `<button data-a="edit">${c.engine === 'v2' ? I18N.t('menu.wingman') : I18N.t('common.edit')}</button>
       <button data-a="share">${I18N.t('common.share')}</button>
       <button data-a="rename">${I18N.t('common.rename')}</button>
       <button data-a="duplicate">${I18N.t('menu.duplicate')}</button>
       ${c.campaignType === 'fanfic' ? `<button data-a="deepen">${I18N.t('menu.deepen')}</button>` : ''}
       <button data-a="reset">${I18N.t('menu.reset_play')}</button>
       <button data-a="reset-maincharacter">${I18N.t('menu.reset_maincharacter')}</button>
       <button data-a="reset-character">${I18N.t('menu.reset_character')}</button>
       <button data-a="reset-plot">${I18N.t('menu.reset_plot')}</button>
       ${c.engine === 'v2' ? `<button data-a="reset-world"${c.worldLock ? '' : ` aria-disabled="true" class="muted" title="${I18N.t('menu.reset_world_none')}"`}>${I18N.t('menu.reset_world')}</button>` : ''}
       <button data-a="delete" class="danger">${I18N.t('common.delete')}</button>`;
    ctxAnchor = anchor;
    anchor.setAttribute('aria-expanded', 'true');
    document.body.appendChild(ctxEl);
    const r = anchor.getBoundingClientRect();
    const w = ctxEl.offsetWidth, h = ctxEl.offsetHeight;
    ctxEl.style.left = Math.min(r.left, innerWidth - w - 10) + 'px';
    ctxEl.style.top = Math.max(10, Math.min(r.bottom + 4, innerHeight - h - 10)) + 'px';
    ctxEl.querySelector('button').focus();
    ctxEl.addEventListener('keydown', event => {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeCtx(true);
      }
    });
    ctxEl.addEventListener('click', async (ev) => {
      const a = ev.target.dataset.a; if (!a) return;
      closeCtx(true);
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
          const r = await Store.resetCharacter(c.id, scope);
          toast(I18N.t('menu.reset_' + kind + '_done'));
          namesLeft(r);
        } catch (e) { toast(I18N.t('menu.reset_failed')); console.warn('[menu] reset-character failed', e); }
        reload();
      } else if (a === 'reset-plot') {
        // RSET 10-13 · the plot the author built goes (premise too); world, characters and cover stay.
        if (!confirm(I18N.t('menu.reset_plot_confirm', { name: c.name }))) return;
        if (isDemo) { toast(I18N.t('menu.reset_plot_done')); return; }
        try {
          await Store.resetPlot(c.id);
          toast(I18N.t('menu.reset_plot_done'));
        } catch (e) { toast(I18N.t('menu.reset_failed')); console.warn('[menu] reset-plot failed', e); }
        reload();
      } else if (a === 'reset-world') {
        // SHAREKIT ① · back to the locked world: characters, plot and play go (web/v2/worldlock.py)
        if (!c.worldLock) { toast(I18N.t('menu.reset_world_none')); return; }
        let n = 0;
        try { const li = await Store.worldLockInfo(c.id); n = (li && li.lock && li.lock.rounds) || 0; } catch (_e) { /* the server says no_lock below */ }
        if (!confirm(I18N.t('menu.reset_world_confirm', { name: c.name, n }))) return;
        try {
          const r = await Store.resetWorld(c.id);
          toast(I18N.t('menu.reset_world_done'));
          namesLeft(r);
        } catch (e) {
          toast(I18N.t(e && e.message === 'no_lock' ? 'menu.reset_world_none' : 'menu.reset_failed'));
          console.warn('[menu] reset-world failed', e);
        }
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
  // 10-09 · v2 only: no v1 Codex probe on the source title (it counted v1 research results)
  let mode = 'oc';
  // 10-09 · v2 only: the fanfic box keeps just the source title (density/depth/must/entry fed v1's research loop) and
  // Import is hidden (a .ppcamp bundle is v1's shape — the server refuses it until v2 import, 8F)
  ['#fanfic-count', '#fanfic-must', '#fanfic-entry', '#fanfic-warn'].forEach(sel => { const n = $(sel); if (n) n.hidden = true; });
  { const r = document.querySelector('#fanfic-fields .ff-row'); if (r) r.style.display = 'none'; }   // .ff-row's display:flex beats [hidden]
  // SHAREKIT ② (12-05) · Import is back: a v2 bundle (format 2) — the top-bar button opens the create box on "Import"

  // v2 phase 8A: a third way in — an empty v2 save built on the Wingman page (POST /api/v2/wingman/create).
  // Added here rather than in menu.html so the v1 modal markup stays exactly as it was.
  // 10-09 · the app is v2 only: BOTH cards above now make a v2 save (confirmCreate) — this third card would only repeat them
  (function addWingmanCard() {
    return;
    if (!modePick || modePick.querySelector('[data-mode="wingman"]')) return;
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'mode-card'; b.dataset.mode = 'wingman';
    b.style.gridColumn = '1 / -1';
    const t = document.createElement('span'); t.className = 'mode-t'; t.textContent = T('wm2.mode_create');
    const d = document.createElement('span'); d.className = 'mode-d'; d.textContent = T('wm2.mode_create_desc');
    b.append(t, d);
    modePick.appendChild(b);
  })();

  // ---- SHAREKIT ② import mode: pick a .ppcamp → peek (kind · has a chat) → name optional → import ----
  const impFields = $('#import-fields'), impFileEl = $('#imp-file'), impInfo = $('#imp-info'), impErr = $('#imp-err');
  const impChat = $('#imp-chat'), impNameHint = $('#imp-name-hint');
  let impFile = null, impPeek = null;
  function impErrText(code) {
    const known = ['not-a-bundle', 'bad-format', 'old-format', 'too-big', 'too-many-files', 'empty', 'bad-entry', 'name-taken', 'no-file', 'not-a-card'];
    return known.indexOf(code) >= 0 ? T('menu.import_err_' + code.replace(/-/g, '_')) : T('menu.import_failed');
  }
  function impReset() {
    impFile = null; impPeek = null;
    impFileEl.textContent = T('menu.imp_none');
    impInfo.hidden = true; impErr.hidden = true; impChat.hidden = true;
  }
  async function impPick(file) {
    impReset();
    if (!file) { refreshCreateEnabled(); return; }
    if (/\.(png|json)$/i.test(file.name)) return impCard(file);
    impFile = file; impFileEl.textContent = file.name;
    try {
      const fd = new FormData(); fd.append('file', file);
      const r = await fetch('/api/campaigns/import/peek', { method: 'POST', body: fd });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) throw Object.assign(new Error(d.error || 'peek'), { code: d.code || '' });
      impPeek = d;
      const c = d.counts || {};
      impInfo.textContent = T(d.kind === 'world' ? 'menu.imp_info_world' : 'menu.imp_info_campaign',
                              { name: (d.campaign && d.campaign.name) || '', places: c.places || 0, people: c.people || 0 });
      impInfo.hidden = false;
      impChat.hidden = !d.wing;
      const keep = impChat.querySelector('input[value="1"]'); if (keep) keep.checked = true;
    } catch (e) {
      impFile = null; impErr.textContent = impErrText(e.code); impErr.hidden = false;
    }
    refreshCreateEnabled();
  }
  // STCARD ข้อ 24 · a SillyTavern card or lorebook: a new campaign under the card's name (or the name typed here), the Wingman starts
  // drafting on the server, and its page opens on that job
  let cardBusy = false;
  async function impCard(file) {
    if (cardBusy) return;
    impFileEl.textContent = file.name;
    const fail = (t) => { impErr.textContent = t; impErr.hidden = false; };
    if (isDemo) { fail(T('menu.import_failed')); return; }
    const W = '/api/v2/wingman', typed = input.value.trim();
    if (typed && refreshNameErr()) { refreshCreateEnabled(); return; }
    const post = async (path, body, json) => {
      const r = await fetch(W + path, json ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { method: 'POST', body });
      if (r.ok && /event-stream/.test(r.headers.get('Content-Type') || '')) return { stream: r };
      const d = await r.json().catch(() => ({}));
      if (!r.ok || d.ok === false) throw Object.assign(new Error(d.error || ''), { code: d.code || d.error_code || '' });
      return d;
    };
    cardBusy = true; PPUI.btnBusy(createBtn, true); impChoose.disabled = true;
    let made = '';
    try {
      const look = new FormData(); look.append('file', file);
      let p = await post('/import/peek', look);
      impInfo.textContent = T('menu.imp_card_go', { name: p.name }); impInfo.hidden = false;
      const png = /\.png$/i.test(file.name), fd = new FormData();
      fd.append('file', file); fd.append('room', 'world'); fd.append('lang', I18N.lang);
      const pic = png ? await PPUI.shrinkPic(file) : ''; if (pic) fd.append('pic', pic);
      try { made = (await post('/create', { name: typed || p.campaign }, true)).campaign; }
      catch (e) {                                  // another tab took the free name in between: the next one
        if (typed || e.code !== 'exists') throw e;
        p = await post('/import/peek', look); made = (await post('/create', { name: p.campaign }, true)).campaign;
      }
      await post('/import/' + (png ? 'image' : 'upload') + '?campaign=' + encodeURIComponent(made), fd);   // answers once the job runs; it goes on without this page
      location.href = 'wingman.html?id=' + encodeURIComponent(made);
    } catch (e) {
      console.warn('[menu] card import failed', e);
      impInfo.hidden = true;
      fail(made ? T('menu.imp_card_made', { name: made }) : e.code === 'not-a-card' ? impErrText(e.code) : PPUI.nameReasonText(e.code) || impErrText(e.code));
      if (made) reload();
      cardBusy = false; impChoose.disabled = false; PPUI.btnBusy(createBtn, false); refreshCreateEnabled();
    }
  }
  const impChoose = $('#imp-choose');
  impChoose.addEventListener('click', () => importInput.click());

  function setMode(m) {
    mode = (m === 'fanfic' || m === 'wingman' || m === 'import') ? m : 'oc';
    modePick.querySelectorAll('.mode-card').forEach(card => {
      const selected = card.dataset.mode === mode;
      card.classList.toggle('active', selected);
      card.setAttribute('aria-pressed', selected);
    });
    fanficFields.hidden = (mode !== 'fanfic');
    impFields.hidden = (mode !== 'import');
    impNameHint.hidden = (mode !== 'import');
    createBtn.textContent = T(mode === 'import' ? 'menu.imp_go' : 'common.create');
    refreshCreateEnabled();
  }
  function refreshCreateEnabled() {
    if (mode === 'import') {                     // the name is optional here: empty = the file's own name
      const bad = input.value.trim() ? refreshNameErr() : (refreshNameErr(), '');
      createBtn.disabled = !(impFile && impPeek) || !!bad;
      return;
    }
    const okName = !!input.value.trim() && !refreshNameErr();
    createBtn.disabled = mode === 'fanfic' ? !(okName && sourceInput.value.trim()) : !okName;
  }
  let createTrigger;
  function openCreate() {
    createTrigger = document.activeElement;
    overlay.inert = false;
    $('.app').inert = true;
    overlay.classList.add('open');
    input.value = ''; sourceInput.value = '';
    probedSource = ''; probedCount = null;
    if (countEl) countEl.hidden = true;
    if (nameErrEl) { nameErrEl.hidden = true; nameErrEl.textContent = ''; }
    impReset();
    setMode('oc'); refreshWarn();
    modePick.querySelector('.active').focus();
  }
  function closeCreate() {
    if (!overlay.classList.contains('open')) return;
    overlay.classList.remove('open');
    overlay.inert = true;
    $('.app').inert = false;
    (createTrigger === document.body ? $('#create-btn') : createTrigger).focus();
  }

  overlay.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      closeCreate();
      return;
    }
    if (event.key !== 'Tab') return;
    const controls = [...overlay.querySelectorAll('button, input, select, a[href]')]
      .filter(control => !control.disabled && control.getClientRects().length);
    const first = controls[0];
    const last = controls[controls.length - 1];
    if (event.shiftKey ? document.activeElement === first : document.activeElement === last) {
      event.preventDefault();
      (event.shiftKey ? last : first).focus();
    }
  });

  async function confirmCreate() {
    const name = input.value.trim();
    if (mode === 'import') {
      const chat = impChat.hidden ? '1' : ((impChat.querySelector('input[name="imp-chat"]:checked') || {}).value || '1');
      return doImport(impFile, name, chat);
    }
    if (!name) return;
    // 10-09 · v2 only: an original world and a fanfic world are both an empty v2 save built on the Wingman page (the v1
    // research loop of confirmFanfic made a v1 campaign — it comes back with v2 import, 8F)
    if (mode === 'fanfic') return confirmWingman(name, 'fanfic', sourceInput.value.trim());
    return confirmWingman(name, 'oc', '');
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

  // v2 Wingman: create the empty v2 save, then straight to its page. No select — wingman.html names its
  // campaign per request (campaignctx.js), so creating one must not move the shared pointer either.
  async function confirmWingman(name, ctype, source) {
    if (isDemo) { toast(T('wm2.create_failed')); return; }
    PPUI.btnBusy(createBtn, true);
    let d = {}, r = null;
    try {
      r = await fetch('/api/v2/wingman/create', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                                   body: JSON.stringify({ name, campaign_type: ctype || 'oc', source: source || '' }) });
      try { d = await r.json(); } catch (_e) { /* non-JSON */ }
    } catch (_e) { /* network — reported below */ }
    if (!r || !r.ok || d.ok === false) {
      PPUI.btnBusy(createBtn, false);
      toast(PPUI.nameReasonText(d.code || d.error_code) || d.error || T('wm2.create_failed'));
      return;
    }
    location.href = 'wingman.html?id=' + encodeURIComponent(d.name || name);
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
  });
  sourceInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !createBtn.disabled) confirmCreate();
  });
  overlay.addEventListener('click', (e) => { if (e.target === overlay) closeCreate(); });

  // ---- import a shared campaign (.ppcamp) ----
  // The receiving half of Share: a friend's bundle becomes a NEW campaign. It never overwrites
  // one you already have (a clashing name gets " (2)") and is not made active — it just appears
  // in the grid ready to open. Errors come back as short codes the dictionary translates.
  const importInput = $('#import-input');
  async function doImport(file, name, chat) {
    if (!file) return;
    if (isDemo) { toast(T('menu.import_failed')); return; }
    PPUI.btnBusy(createBtn, true);
    try {
      const r = await Store.importBundle(file, name, chat);
      closeCreate();
      toast(T(r.kind === 'world' ? 'menu.imported_world' : 'menu.imported', { name: r.name }));
      await reload();
      $('#scroll').scrollTo({ top: 0, behavior: 'smooth' });
    } catch (e) {
      impErr.textContent = impErrText(e.code); impErr.hidden = false;
      console.warn('[menu] import failed', e);
    }
    PPUI.btnBusy(createBtn, false);
  }
  // the top-bar Import = the create box opened on "Import a world", straight to the file picker
  $('#import-btn').addEventListener('click', () => { openCreate(); setMode('import'); importInput.click(); });
  importInput.addEventListener('change', () => {
    const f = importInput.files && importInput.files[0];
    importInput.value = '';                    // reset so picking the same file twice still fires
    impPick(f);
  });

  // ---- top-bar nav ----
  $('#brand').addEventListener('click', () => location.href = 'menu.html');
  $('#settings-btn').addEventListener('click', () => location.href = 'settings.html');

  // RSET 10-13 · a character reset reports the old names still sitting in free text (the author decides what to do)
  function namesLeft(r) {
    const hits = (r && r.names_left) || [];
    if (!hits.length) return;
    const list = hits.slice(0, 12).map((h) => '• ' + h.file + (h.key ? ' › ' + h.key : '') + ' — …' + h.text + '…').join('\n')
      + (hits.length > 12 ? '\n• … +' + (hits.length - 12) : '');
    alert(I18N.t('menu.reset_names_left', { n: hits.length, list }));
  }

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
