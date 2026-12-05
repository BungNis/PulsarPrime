/* ===== PulsarPrime — Settings (dual-core model config) =====
   Ported from Echo Protocol V8's settings, keeping only the two model slots
   (Narrator + Auditor). Auto-Save & History, Game Modes, and Campaigns were cut.
   Persistence: the PulsarPrime backend (same origin) — model config via
   /api/settings + /api/save-settings, saved keys via /api/keys*. The UI theme
   stays client-side (PPTheme). */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);

  // ── backend helpers (same origin) ──
  async function api(url, opts) {
    const r = await fetch(url, opts);
    let d = {}; try { d = await r.json(); } catch (_e) { /* non-JSON */ }
    if (!r.ok) throw new Error(d.error || ('HTTP ' + r.status));
    return d;
  }
  function post(url, body) {
    return api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  }

  const PROVIDERS = {
    deepseek:   { url: 'https://api.deepseek.com/v1/chat/completions',    model: 'deepseek-v4-flash' },
    openai:     { url: 'https://api.openai.com/v1/chat/completions',      model: 'gpt-4o' },
    groq:       { url: 'https://api.groq.com/openai/v1/chat/completions', model: 'llama3-70b-8192' },
    openrouter: { url: 'https://openrouter.ai/api/v1/chat/completions',   model: 'auto' },
    mistral:    { url: 'https://api.mistral.ai/v1/chat/completions',      model: 'mistral-large-latest' },
    together:   { url: 'https://api.together.xyz/v1/chat/completions',    model: 'meta-llama/Llama-3-70b-chat-hf' },
    ollama:     { url: 'http://localhost:11434/v1/chat/completions',      model: 'llama3:8b' },
  };
  const slotName = { pri: 'primary', sec: 'secondary' };

  function detectFromKey(key) {
    if (key.startsWith('gsk_'))   return 'groq';
    if (key.startsWith('sk-or-')) return 'openrouter';
    return null;  // sk- prefixes (deepseek/openai/mistral) are ambiguous — leave to dropdown
  }

  // ── mode card switch ──
  window.setMode = function (slot, mode) {
    $(`${slot}-card-key`).classList.toggle('active', mode === 'key');
    $(`${slot}-card-url`).classList.toggle('active', mode === 'url');
    $(`${slot}-fields-key`).classList.toggle('show', mode === 'key');
    $(`${slot}-fields-url`).classList.toggle('show', mode === 'url');
  };
  window.onKey = function (slot) {
    const prov = detectFromKey($(`${slot}-key`).value.trim());
    if (prov) { $(`${slot}-prov`).value = prov; onProv(slot); }
  };
  window.onProv = function (slot) {
    const p = PROVIDERS[$(`${slot}-prov`).value];
    const urlEl = $(`${slot}-url-auto`);
    if (p) {
      urlEl.value = p.url;
      const mEl = $(`${slot}-model-k`);
      if (!mEl.value) mEl.placeholder = I18N.t('settings.default_model_ph', { model: p.model });
    } else { urlEl.value = ''; }
  };

  // ── prompt modal (Promise) ──
  let promptResolve = null;
  function showPrompt(title, value = '') {
    return new Promise((resolve) => {
      promptResolve = resolve;
      $('prompt-title').textContent = title;
      const inp = $('prompt-input');
      inp.value = value;
      $('prompt-overlay').classList.add('open');
      setTimeout(() => { inp.focus(); inp.select(); }, 50);
    });
  }
  function closePrompt(val) {
    $('prompt-overlay').classList.remove('open');
    if (promptResolve) { promptResolve(val); promptResolve = null; }
  }
  $('prompt-ok').addEventListener('click', () => closePrompt($('prompt-input').value.trim() || null));
  $('prompt-cancel').addEventListener('click', () => closePrompt(null));
  $('prompt-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') closePrompt($('prompt-input').value.trim() || null);
    if (e.key === 'Escape') closePrompt(null);
  });
  $('prompt-overlay').addEventListener('click', (e) => { if (e.target === $('prompt-overlay')) closePrompt(null); });

  // ── toast ──
  let toastTimer;
  function toast(msg) {
    const t = $('toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
  }

  // ── key vault (backend /api/keys) ──
  const slotKeys = { pri: [], sec: [] };
  async function loadKeys(slot) {
    try { const d = await api('/api/keys?slot=' + slotName[slot]); slotKeys[slot] = d.keys || []; }
    catch (e) { slotKeys[slot] = []; console.warn('[settings] vault load failed', e); }
    const sel = $(`${slot}-vault`);
    const cur = sel.value;
    sel.innerHTML = `<option value="">${I18N.t('settings.load_saved_key')}</option>`;
    slotKeys[slot].forEach(k => {
      const opt = document.createElement('option');
      opt.value = k.name;
      opt.textContent = `${k.name}  (${k.provider || I18N.t('settings.provider_custom')})`;
      sel.appendChild(opt);
    });
    if (cur) sel.value = cur;
  }

  window.onVaultSelect = function (slot, name) {
    const k = slotKeys[slot].find(x => x.name === name);
    $(`${slot}-vault-ren`).disabled = !name;
    $(`${slot}-vault-del`).disabled = !name;
    if (!k) return;
    const isKey = $(`${slot}-fields-key`).classList.contains('show');
    if (isKey) {
      $(`${slot}-key`).value = k.api_key || '';
      if (k.provider && PROVIDERS[k.provider]) { $(`${slot}-prov`).value = k.provider; onProv(slot); }
      if (k.model) $(`${slot}-model-k`).value = k.model;
    } else {
      $(`${slot}-url-c`).value = k.url || '';
      $(`${slot}-key-c`).value = k.api_key || '';
      if (k.model) $(`${slot}-model-u`).value = k.model;
    }
  };

  window.saveKey = async function (slot) {
    const isKey = $(`${slot}-fields-key`).classList.contains('show');
    let apiKey, url, prov, model;
    if (isKey) {
      prov = $(`${slot}-prov`).value;
      apiKey = $(`${slot}-key`).value.trim();
      url = $(`${slot}-url-auto`).value.trim();
      if (!url && prov && PROVIDERS[prov]) url = PROVIDERS[prov].url;
      model = $(`${slot}-model-k`).value.trim();
    } else {
      url = $(`${slot}-url-c`).value.trim();
      apiKey = $(`${slot}-key-c`).value.trim();
      prov = '';
      model = $(`${slot}-model-u`).value.trim();
    }
    if (!url && !apiKey && !prov) { toast(I18N.t('settings.fill_key_first')); return; }

    const name = await showPrompt(I18N.t('settings.save_key_as'), '');
    if (!name) return;
    try {
      await post('/api/keys/save', { name, slot: slotName[slot], provider: prov, url, api_key: apiKey, model });
    } catch (e) { toast(e.message || I18N.t('settings.save_key_failed')); return; }
    await loadKeys(slot);
    $(`${slot}-vault`).value = name;
    onVaultSelect(slot, name);
    toast(I18N.t('settings.key_saved'));
  };

  window.renameKey = async function (slot) {
    const sel = $(`${slot}-vault`);
    const oldName = sel.value;
    if (!oldName) return;
    const newName = await showPrompt(I18N.t('settings.rename_key', { name: oldName }), oldName);
    if (!newName || newName === oldName) return;
    try { await post('/api/keys/rename', { old: oldName, new: newName, slot: slotName[slot] }); }
    catch (e) { toast(e.message || I18N.t('common.rename_failed')); return; }
    await loadKeys(slot);
    sel.value = newName;
    onVaultSelect(slot, newName);
  };

  window.deleteKey = async function (slot) {
    const sel = $(`${slot}-vault`);
    const name = sel.value;
    if (!name || !confirm(I18N.t('settings.delete_key_confirm', { name }))) return;
    try { await post('/api/keys/delete', { name, slot: slotName[slot] }); }
    catch (e) { toast(e.message || I18N.t('common.delete_failed')); return; }
    await loadKeys(slot);
    $(`${slot}-vault-ren`).disabled = true;
    $(`${slot}-vault-del`).disabled = true;
  };

  // ── collect + save config ──
  function collect(slot) {
    const isKey = $(`${slot}-fields-key`).classList.contains('show');
    if (isKey) {
      const prov = $(`${slot}-prov`).value;
      return {
        url: $(`${slot}-url-auto`).value.trim(),
        api_key: $(`${slot}-key`).value.trim(),
        model: $(`${slot}-model-k`).value.trim() || (PROVIDERS[prov] ? PROVIDERS[prov].model : ''),
      };
    }
    return {
      url: $(`${slot}-url-c`).value.trim(),
      api_key: $(`${slot}-key-c`).value.trim(),
      model: $(`${slot}-model-u`).value.trim(),
    };
  }

  window.save = async function () {
    const stat = $('status');
    const pri = collect('pri'), sec = collect('sec');
    if (!pri.url || !sec.url) {
      stat.textContent = I18N.t('settings.url_missing');
      stat.className = 'status err';
      return;
    }
    const btn = $('btn-save');
    btn.disabled = true; btn.classList.add('loading'); btn.textContent = I18N.t('common.saving');
    try {
      await post('/api/save-settings', {
        pri_url: pri.url, pri_key: pri.api_key, pri_model: pri.model,
        sec_url: sec.url, sec_key: sec.api_key, sec_model: sec.model,
      });
      stat.textContent = I18N.t('settings.status_saved'); stat.className = 'status ok';
      toast(I18N.t('settings.saved_toast'));
      PPUI.checkAiHealth(false);          // config changed → refresh the AI status pill

    } catch (e) {
      stat.textContent = '✗ ' + (e.message || I18N.t('settings.save_error')); stat.className = 'status err';
    }
    btn.disabled = false; btn.classList.remove('loading'); btn.textContent = I18N.t('common.save');
  };

  // ── prefill last-used config ──
  async function loadSettings() {
    let d;
    try { d = await api('/api/settings'); } catch (e) { return; }
    if (!d) return;
    [['pri', 'primary'], ['sec', 'secondary']].forEach(([slot, key]) => {
      const s = d[key];
      if (!s || !s.url) return;
      const provSel = $(`${slot}-prov`);
      const prov = Object.keys(PROVIDERS).find(k => PROVIDERS[k].url === s.url);
      const provInDropdown = prov && [...provSel.options].some(o => o.value === prov);
      if (provInDropdown) {
        setMode(slot, 'key');
        provSel.value = prov; onProv(slot);
        if (s.api_key) $(`${slot}-key`).value = s.api_key;
        if (s.model) $(`${slot}-model-k`).value = s.model;
      } else {
        setMode(slot, 'url');
        $(`${slot}-url-c`).value = s.url;
        if (s.api_key) $(`${slot}-key-c`).value = s.api_key;
        if (s.model) $(`${slot}-model-u`).value = s.model;
      }
    });
  }

  // ── theme picker (dark / light / cream) ──
  function markTheme(t) {
    document.querySelectorAll('[data-theme-opt]').forEach(c =>
      c.classList.toggle('active', c.dataset.themeOpt === t));
  }
  window.pickTheme = function (t) {
    if (window.PPTheme) PPTheme.set(t);
    markTheme(t);
    toast(I18N.t('settings.theme_toast', { name: I18N.t('settings.theme_' + t) }));
  };

  // ── language picker (en / th) ── reloads so both static and JS-built text re-render
  function markLang(l) {
    document.querySelectorAll('[data-lang-opt]').forEach(c =>
      c.classList.toggle('active', c.dataset.langOpt === l));
  }
  window.pickLang = function (l) {
    markLang(l);
    if (window.I18N && l !== I18N.lang) I18N.setLang(l, true);
  };

  // ── init ──
  markTheme(window.PPTheme ? PPTheme.get() : 'dark');
  markLang(window.I18N ? I18N.lang : 'en');
  (async function initSettings() {
    await loadSettings();
    await loadKeys('pri');
    await loadKeys('sec');
    // WINGAGENT §16 — which app version is running (text only; a failed fetch just leaves it blank)
    try { const v = (await api('/api/version')).version; if (v) $('app-version').textContent = 'PulsarPrime ' + v; } catch (_e) { /* old server */ }
    PPUI.hideBoot();
  })();
})();
