/* ===== PulsarPrime — campaign store (backend-backed) =====
   Single source of truth = the PulsarPrime backend (folder-per-campaign) reached
   over the SAME origin (PulsarPrime is served from Flask under /pp/). No more
   localStorage for campaigns — the engine's folders ARE the campaigns, so the
   two never diverge.

   A campaign folder maps to the UI shape used by the pages:
     backend {name, turns, size_mb, active}  →  {id, name, turns, sizeMB, active}
   The folder NAME is the identity (id) — it is what ?id= carries and what
   /api/campaigns/select expects. All methods are async (they hit the network). */
window.Store = (function () {
  'use strict';

  async function _json(url, opts) {
    const r = await fetch(url, opts);
    let d = {};
    try { d = await r.json(); } catch (_e) { /* non-JSON / empty */ }
    if (!r.ok) {
      const err = new Error(d.error || ('HTTP ' + r.status));
      err.code = d.code || '';          // short machine code (import errors) the caller can translate
      throw err;
    }
    return d;
  }
  function _post(url, body) {
    return _json(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
  }
  function _map(c) {
    return { id: c.name, name: c.name, turns: c.turns || 0, sizeMB: c.size_mb || 0,
             active: !!c.active, hasCover: !!c.has_cover, coverVer: c.cover_ver || 0,
             campaignType: c.campaign_type || 'oc', engine: c.engine || 'v1', worldLock: !!c.world_lock };
  }

  // List all campaigns (folders). Returns UI-shaped objects.
  async function list() {
    const d = await _json('/api/campaigns');
    return (d.campaigns || []).map(_map);
  }
  // One campaign by id (= folder name), or null.
  async function get(id) {
    const all = await list();
    return all.find(c => String(c.id) === String(id)) || null;
  }
  // Create a campaign. opts (optional): { campaign_type:'oc'|'fanfic', source } — a fanfic
  // campaign is stamped so it gets the Codex spine + (later) Showrunner fan-canon.
  function create(name, opts) { return _post('/api/campaigns/create', Object.assign({ name }, opts || {})); }

  // Run the Fanfic Codex research loop on the ACTIVE campaign, streaming progress. `onEvent` is
  // called with each SSE event ({type,phase,...}); resolves when the stream ends. The caller
  // should select() the target campaign first (the loop writes to the active one).
  // Stream an SSE POST endpoint, dispatching each `data:` frame to onEvent.
  async function _sse(url, body, onEvent) {
    const r = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    if (!r.ok || !r.body) throw new Error('HTTP ' + r.status);
    const reader = r.body.getReader(), dec = new TextDecoder();
    let buf = '';
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const line = buf.slice(0, i).split('\n').find(l => l.startsWith('data:'));
        buf = buf.slice(i + 2);
        if (line) { try { onEvent(JSON.parse(line.slice(5).trim())); } catch (_e) { /* skip */ } }
      }
    }
  }
  function codexBuild(source, opts, onEvent) {
    return _sse('/api/codex/build', Object.assign({ source }, opts || {}), onEvent);
  }
  // Deepen an existing campaign's cast in place (reuses stored raw; skips already-deep characters).
  function codexDeepen(name, opts, onEvent) {
    return _sse('/api/codex/deepen', Object.assign({ name }, opts || {}), onEvent);
  }
  function rename(oldName, newName) { return _post('/api/campaigns/rename', { old: oldName, new: newName }); }
  function remove(name) { return _post('/api/campaigns/delete', { name }); }
  // Clone the WHOLE campaign (world, cast, play state, snapshots, cover — everything) into a new
  // '<name> (copy)' campaign. The copy is inert (not made active). Resolves to { ok, name }.
  function duplicate(name) { return _post('/api/campaigns/duplicate', { name }); }
  // Wipe the PLAYTHROUGH (story/session) while keeping the world & characters the author
  // built — canon rolls back to the pre-game baseline. Resolves to { ok, baseline } where
  // baseline=false means a legacy campaign with no backup got a best-effort reset.
  function resetPlay(name) { return _post('/api/campaigns/reset-play', { name }); }
  // Empty ONE character category to a blank slate (scope 'pc' = Main Character, 'npc' = the cast),
  // keeping the rest of the world. The playthrough is wiped too (a blank character can't back an
  // ongoing story). Resolves to { ok, scope }.
  function resetCharacter(name, scope) { return _post('/api/campaigns/reset-character', { name, scope }); }
  // RSET 10-13 · clear the plot the author built (premise · arcs · beats · their schedule cards · the plot room);
  // world, characters and cover kept. v2 saves only. Resolves to { ok, beats, cards, … }.
  function resetPlot(name) { return _post('/api/campaigns/reset-plot', { name }); }
  // SHAREKIT ① · freeze the world now / read the lock / everything but the locked world goes
  function worldLock(name) { return _post('/api/campaigns/world-lock', { name }); }
  function worldLockInfo(name) { return _json('/api/campaigns/world-lock?name=' + encodeURIComponent(name)); }
  function resetWorld(name) { return _post('/api/campaigns/reset-world', { name }); }
  // Make `name` the active campaign the engine reads/writes (the engine has ONE
  // active db at a time). Call this before entering play / build for a campaign.
  function select(name) { return _post('/api/campaigns/select', { name }); }

  // Preflight: how many characters the source's Fandom wiki documents (shown before choosing how many)
  async function codexProbe(source) {
    const r = await fetch('/api/codex/probe', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source }),
    });
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return r.json();
  }
  // Ask a running build/deepen (identified by the token from its first SSE event) to stop. Cooperative:
  // the loop halts at the next character and keeps what it has. Best-effort — never throws.
  function codexStop(token) {
    if (!token) return Promise.resolve();
    return _post('/api/codex/stop', { token }).catch(() => {});
  }

  // ── share bundles (.ppcamp): give a campaign to a friend / take one in ──
  // What each part would cost, before anything is packed — drives the Share page's checkboxes.
  // Resolves to { parts:{world:{files,bytes},…}, counts:{npcs,worldbook,timeline,turns}, … }.
  function sharePreview(name) {
    return _json('/api/campaigns/share/preview?name=' + encodeURIComponent(name));
  }
  // Pack the ticked parts into one .ppcamp file. Resolves to { blob, filename, size } — the caller
  // saves it (the bundle can be tens of MB, so it is streamed to a blob, never held as a string).
  async function shareExport(name, parts, note) {
    const r = await fetch('/api/campaigns/share/export', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, parts, note: note || '' }),
    });
    if (!r.ok) {
      let d = {}; try { d = await r.json(); } catch (_e) { /* non-JSON */ }
      throw new Error(d.error || ('HTTP ' + r.status));
    }
    const blob = await r.blob();
    return { blob, filename: _dlName(r, name + '.ppcamp'), size: blob.size };
  }
  // the server's own file name (RFC 5987 filename*), so "<name> (โลก).ppcamp" reaches the download
  function _dlName(r, fallback) {
    const cd = r.headers.get('Content-Disposition') || '';
    const m = cd.match(/filename\*=UTF-8''([^;]+)/i);
    try { return m ? decodeURIComponent(m[1]) : fallback; } catch (_e) { return fallback; }
  }
  // SHAREKIT ② · the v2 share: kind 'world' | 'campaign' · from 'lock' | 'now' (world) · wing = the Wingman chat rides
  async function shareExportV2(name, opts) {
    const r = await fetch('/api/campaigns/share/export', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.assign({ name }, opts || {})),
    });
    if (!r.ok) {
      let d = {}; try { d = await r.json(); } catch (_e) { /* non-JSON */ }
      throw Object.assign(new Error(d.error || ('HTTP ' + r.status)), { code: d.code || '' });
    }
    const blob = await r.blob();
    return { blob, filename: _dlName(r, name + '.ppcamp'), size: blob.size };
  }
  // Install a friend's .ppcamp as a NEW campaign (never overwrites; the name gets ' (2)' if taken).
  // Resolves to { name, parts, counts }. On failure the Error carries .code for a translated message.
  function importBundle(file, name, chat) {
    const fd = new FormData();
    fd.append('file', file);
    if (name) fd.append('name', name);
    if (chat != null) fd.append('chat', String(chat));   // SHAREKIT ② · '0' = leave the Wingman chat behind
    return _json('/api/campaigns/import', { method: 'POST', body: fd });
  }

  // ── in-play model switching (Primary / Narrator) ──
  // Saved keys for the primary slot (each = endpoint + api_key + model); source for the
  // in-chat model switcher on the Play screen. Same vault the Settings page manages.
  function modelKeys() { return _json('/api/keys?slot=primary').then(d => d.keys || []); }
  // The Narrator model currently in force (from Settings.json) — used to mark the chip.
  function modelCurrent() { return _json('/api/settings').then(d => d.primary || {}); }
  // Switch the Narrator model to a saved key by name; the next turn uses it. Primary only.
  function switchModel(name) { return _post('/api/switch-model', { name }); }

  // The mature layer's per-campaign switch + its force rung. Read/written from the play screen,
  // where the setting is actually reached for; the campaign page no longer carries it.
  function mature() { return _json('/api/campaigns/mature'); }
  function setMature(patch) { return _post('/api/campaigns/mature', patch || {}); }
  // W12 · v2 inner voice (Meta.inner_voice) — the per-story box in the play screen's story settings
  function innerVoice() { return _json('/api/v2/inner_voice'); }
  function setInnerVoice(on) { return _post('/api/v2/inner_voice', { inner_voice: !!on }); }

  // The web-lookup ("search mode") switch for this campaign, off by default. The setter sends a
  // real boolean on purpose — the endpoint rejects null rather than reading it as "off".
  function refLookup() { return _json('/api/campaigns/reference'); }
  function setRefLookup(on) { return _post('/api/campaigns/reference', { reference_lookup: !!on }); }
  function calendar() { return _json('/api/campaigns/calendar'); }
  // Whether this story SPEAKS its dates — no longer where its first day is set. The origin moved
  // to the world-build tab on 2026-08-23 so that one value has one door; the endpoint stopped
  // reading `start_date` in the same change, so passing one here would be silently ignored.
  function setCalendar(on) { return _post('/api/campaigns/calendar', { ingame_date: !!on }); }

  // How this world divides its year. "" means unset — the story then reports no season at all,
  // which is what every campaign built before the field existed says until someone answers.
  function setClimate(preset) { return _post('/api/campaigns/climate', { preset: preset || '' }); }

  // The Showrunner (the hidden third core) and the premise it lays out when the story begins. Same
  // per-campaign shape as the switches above; the setter sends a real boolean because the endpoint
  // rejects null rather than reading it as "off".
  function showrunner() { return _json('/api/campaigns/showrunner'); }
  function setShowrunner(on) { return _post('/api/campaigns/showrunner', { showrunner: !!on }); }
  function narratorAudit() { return _json('/api/campaigns/narrator-audit'); }
  function setNarratorAudit(on) { return _post('/api/campaigns/narrator-audit', { narrator_audit: !!on }); }
  function premiseScan() { return _post('/api/premise/scan', {}); }
  function premiseSave(events, tempo) { return _post('/api/premise/save', { events, tempo }); }

  return { list, get, create, rename, remove, duplicate, resetPlay, resetCharacter, resetPlot, worldLock, worldLockInfo, resetWorld, select, codexBuild, codexDeepen, codexProbe, codexStop, sharePreview, shareExport, shareExportV2, importBundle, modelKeys, modelCurrent, switchModel, mature, setMature, innerVoice, setInnerVoice, refLookup, setRefLookup, calendar, setCalendar, setClimate, showrunner, setShowrunner, narratorAudit, setNarratorAudit, premiseScan, premiseSave };
})();
