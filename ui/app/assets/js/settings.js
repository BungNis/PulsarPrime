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
  const slots = Object.keys(slotName);
  const modeFor = (slot) => document.querySelector(`[name=${slot}-mode]:checked`).value;

  function detectFromKey(key) {
    if (key.startsWith('gsk_'))   return 'groq';
    if (key.startsWith('sk-or-')) return 'openrouter';
    return null;  // sk- prefixes (deepseek/openai/mistral) are ambiguous — leave to dropdown
  }

  // ── mode card switch ──
  window.setMode = function (slot, mode) {
    document.querySelector(`[name=${slot}-mode][value=${mode}]`).checked = true;
    $(`${slot}-fields-key`).classList.toggle('show', mode === 'key');
    $(`${slot}-fields-url`).classList.toggle('show', mode === 'url');
    $(`${slot}-prov`).removeAttribute('aria-invalid');
    $(`${slot}-url-c`).removeAttribute('aria-invalid');
    updateDraft();
  };
  window.onKey = function (slot) {
    const prov = detectFromKey($(`${slot}-key`).value.trim());
    if (prov) { $(`${slot}-prov`).value = prov; onProv(slot); }
  };
  window.onProv = function (slot) {
    const p = PROVIDERS[$(`${slot}-prov`).value];
    const urlEl = $(`${slot}-url-auto`);
    urlEl.value = p ? p.url : '';
    $(`${slot}-model-k`).placeholder = p
      ? I18N.t('settings.default_model_ph', { model: p.model })
      : slot === 'pri' ? I18N.t('settings.ph_blank_default') : 'e.g. llama3:8b';
  };

  // ── prompt modal (Promise) ──
  let promptResolve = null;
  let promptTrigger = null;
  function showPrompt(title, value = '') {
    return new Promise((resolve) => {
      promptResolve = resolve;
      promptTrigger = document.activeElement;
      document.querySelector('.settings-page .app').inert = true;
      $('prompt-title').textContent = title;
      const inp = $('prompt-input');
      inp.value = value;
      $('prompt-overlay').inert = false;
      $('prompt-overlay').classList.add('open');
      inp.focus();
      inp.select();
    });
  }
  function closePrompt(val) {
    $('prompt-overlay').classList.remove('open');
    $('prompt-overlay').inert = true;
    document.querySelector('.settings-page .app').inert = false;
    promptTrigger?.focus();
    promptTrigger = null;
    if (promptResolve) { promptResolve(val); promptResolve = null; }
  }
  $('prompt-ok').addEventListener('click', () => closePrompt($('prompt-input').value.trim() || null));
  $('prompt-cancel').addEventListener('click', () => closePrompt(null));
  $('prompt-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') closePrompt($('prompt-input').value.trim() || null);
  });
  $('prompt-overlay').addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closePrompt(null);
    if (e.key !== 'Tab') return;
    const first = $('prompt-input'), last = $('prompt-ok');
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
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
    renderKeys(slot);
  }

  function renderKeys(slot) {
    const sel = $(`${slot}-vault`);
    const cur = sel.value;
    sel.innerHTML = `<option value="">${I18N.t('settings.load_saved_key')}</option>`;
    slotKeys[slot].forEach(k => {
      const opt = document.createElement('option');
      opt.value = k.name;
      opt.textContent = `${k.name}  (${k.provider || I18N.t('settings.provider_custom')})`;
      sel.appendChild(opt);
    });
    if ([...sel.options].some(option => option.value === cur)) sel.value = cur;
  }

  window.onVaultSelect = function (slot, name) {
    const k = slotKeys[slot].find(x => x.name === name);
    $(`${slot}-vault-ren`).disabled = !name;
    $(`${slot}-vault-del`).disabled = !name;
    if (!k) return;
    const isKey = modeFor(slot) === 'key';
    if (isKey) {
      $(`${slot}-key`).value = k.api_key || '';
      if (k.provider && PROVIDERS[k.provider]) { $(`${slot}-prov`).value = k.provider; onProv(slot); }
      if (k.model) $(`${slot}-model-k`).value = k.model;
    } else {
      $(`${slot}-url-c`).value = k.url || '';
      $(`${slot}-key-c`).value = k.api_key || '';
      if (k.model) $(`${slot}-model-u`).value = k.model;
    }
    syncInvalidFields();
    updateDraft();
  };

  window.saveKey = async function (slot) {
    const isKey = modeFor(slot) === 'key';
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
    const isKey = modeFor(slot) === 'key';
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

  let baseline = null;
  let busy = false;
  let message = '';

  function snapshot() {
    return slots.map(slot => {
      const mode = modeFor(slot);
      return {
        ...collect(slot),
        mode,
        override: $(`${slot}-model-${mode === 'key' ? 'k' : 'u'}`).value.trim(),
      };
    });
  }

  function renderStatus() {
    const stat = $('status');
    stat.textContent = message ? I18N.t(message) : '';
    stat.className = 'status';
    if (message === 'settings.status_saved') stat.classList.add('ok');
    if (['settings.url_missing', 'settings.load_error', 'settings.save_error'].includes(message)) stat.classList.add('err');
    const btn = $('btn-save');
    btn.disabled = busy || baseline === null;
    btn.classList.toggle('loading', busy);
    btn.textContent = I18N.t(busy ? 'common.saving' : 'settings.save_changes');
  }

  function setMessage(key) {
    message = key;
    renderStatus();
  }

  function updateDraft() {
    if (!baseline || busy) return;
    const dirty = JSON.stringify(snapshot()) !== JSON.stringify(baseline);
    setMessage(dirty ? 'settings.status_pending' : '');
  }

  function syncInvalidFields() {
    for (const slot of slots) {
      if (collect(slot).url) {
        $(`${slot}-prov`).removeAttribute('aria-invalid');
        $(`${slot}-url-c`).removeAttribute('aria-invalid');
      }
    }
  }

  $('settings-models').addEventListener('input', event => {
    if (event.target.type === 'radio' || event.target.tagName === 'SELECT') return;
    syncInvalidFields();
    updateDraft();
  });
  $('settings-models').addEventListener('change', event => {
    if (!event.target.id.endsWith('-prov')) return;
    syncInvalidFields();
    updateDraft();
  });

  window.save = async function () {
    if (busy || !baseline) return;
    const submitted = snapshot();
    const [pri, sec] = submitted;
    const invalid = slots.filter((slot, i) => !submitted[i].url).map(slot =>
      $(`${slot}-${modeFor(slot) === 'key' ? 'prov' : 'url-c'}`));
    if (invalid.length) {
      invalid.forEach(field => field.setAttribute('aria-invalid', 'true'));
      setMessage('settings.url_missing');
      invalid[0].focus();
      return;
    }
    busy = true;
    setMessage('settings.status_saving');
    try {
      const result = await post('/api/save-settings', {
        pri_url: pri.url, pri_key: pri.api_key, pri_model: pri.model,
        sec_url: sec.url, sec_key: sec.api_key, sec_model: sec.model,
      });
      if (!result.ok) throw new Error('Save failed');
      baseline = submitted;
      const dirty = JSON.stringify(snapshot()) !== JSON.stringify(baseline);
      message = dirty ? 'settings.status_pending' : 'settings.status_saved';
      if (dirty) toast(I18N.t('settings.saved_toast'));
      PPUI.checkAiHealth(false);
    } catch (e) {
      message = 'settings.save_error';
    } finally {
      busy = false;
      renderStatus();
    }
  };

  // ── prefill last-used config ──
  async function loadSettings() {
    let d;
    d = await api('/api/settings');
    slots.forEach(slot => {
      const s = d[slotName[slot]];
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

  function checkChoice(name, value) {
    document.querySelector(`[name=${name}][value=${value}]`).checked = true;
  }

  window.pickTheme = function (theme) {
    PPTheme.set(theme);
    checkChoice('theme', theme);
  };

  window.pickLang = function (lang) {
    if (I18N.lang === lang) return;
    I18N.setLang(lang, false);
    checkChoice('language', lang);
    for (const slot of slots) {
      renderKeys(slot);
      onProv(slot);
    }
    renderStatus();

    const pill = $('ai-status');
    if (pill) pill.title = I18N.t('ai.pill_title');
    const alert = $('ai-offline-bar');
    if (alert) {
      const link = alert.querySelector('a');
      const close = alert.querySelector('.x');
      link.textContent = I18N.t('ai.settings');
      close.title = I18N.t('common.close');
      close.setAttribute('aria-label', close.title);
    }
    PPUI.checkAiHealth(false);
  };

  checkChoice('theme', PPTheme.get());
  checkChoice('language', I18N.lang);
  (async function initSettings() {
    try {
      await loadSettings();
      baseline = snapshot();
      renderStatus();
    } catch (e) {
      setMessage('settings.load_error');
    }
    await Promise.all(slots.map(loadKeys));
    // WINGAGENT §16 — which app version is running (text only; a failed fetch just leaves it blank)
    try { const v = (await api('/api/version')).version; if (v) $('app-version').textContent = 'PulsarPrime ' + v; } catch (_e) { /* old server */ }
    PPUI.hideBoot();
  })();
})();
