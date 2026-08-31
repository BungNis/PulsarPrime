/* campaignctx.js — address every API call on a single-campaign page to THAT campaign.

   The engine used to know only one campaign at a time (cfg.db_path), moved by
   /api/campaigns/select. So two tabs open on two campaigns — or a tab and a test script —
   silently redirected each other: whoever selected last owned every request that followed.
   The server now resolves a per-request `campaign` (see get_db), so a page that knows which
   campaign it is showing should say so on every call rather than trusting the shared pointer.

   Wrapping fetch once beats threading the id through ~19 call sites, and it covers the
   awkward ones for free: SSE streams, multipart cover uploads, plain GETs. The name rides in
   the query string for exactly that reason — no request body is read or rewritten.

   Pages call PPCampaign.bind(id) BEFORE their first request (play / edit / campaign — the
   three pages that have a ?id=). Cross-campaign endpoints are left alone: they either take a
   `name` of their own (create/rename/delete/duplicate/select/import) or belong to the server
   rather than to any campaign (settings, keys, model, health). */
window.PPCampaign = (function () {
  'use strict';

  // Endpoints that must NOT be addressed: they act on the campaign list itself, on a campaign
  // named in their own body, or on server-wide config. Matched as path prefixes.
  const GLOBAL = [
    '/api/campaigns/create', '/api/campaigns/delete', '/api/campaigns/rename',
    '/api/campaigns/duplicate', '/api/campaigns/select', '/api/campaigns/import',
    '/api/settings', '/api/save-settings', '/api/keys', '/api/switch-model',
    '/api/detect', '/api/browse', '/api/ai/health', '/api/ui-theme', '/api/narration-mode',
  ];

  let bound = null;
  let wrapped = false;

  function isGlobal(path) {
    if (path === '/api/campaigns') return true;          // the list — "active" is the server's, not ours
    return GLOBAL.some((p) => path === p || path.startsWith(p + '?'));
  }

  function aim(input) {
    // Only same-origin /api/* URLs, and never one that already names a campaign.
    let url;
    try { url = new URL(typeof input === 'string' ? input : input.url, location.href); }
    catch (_e) { return input; }
    if (url.origin !== location.origin) return input;
    if (!url.pathname.startsWith('/api/')) return input;
    if (isGlobal(url.pathname)) return input;
    if (url.searchParams.has('campaign')) return input;
    url.searchParams.set('campaign', bound);
    // A Request object carries method/body/headers — rebuild it around the new URL rather
    // than dropping back to a bare string, which would silently turn a POST into a GET.
    return (typeof input === 'string') ? url.pathname + url.search + url.hash
                                       : new Request(url.toString(), input);
  }

  /* Bind this page to one campaign. Safe to call more than once (the last id wins); fetch is
     only wrapped once so repeated calls can't stack wrappers. */
  function bind(id) {
    bound = (id || '').trim() || null;
    if (!bound || wrapped) return;
    const orig = window.fetch.bind(window);
    window.fetch = function (input, init) {
      return orig(bound ? aim(input) : input, init);
    };
    wrapped = true;
  }

  function current() { return bound; }

  return { bind, current };
})();
