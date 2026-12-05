/* PulsarPrime — one character's whole sheet in a dialog (W11 · 10-10), the AUTHOR's view, read-only.
   GET /api/v2/wingman/sheet?who=pc|<id>[&raw=1] → sections of rows {k, v, word?, bar?}. Used by the Wingman page (the
   completeness panel) and by the play screen's people tab, one press deeper than the person's card (raw=1 adds every
   file the engine keeps for them, as on disk — "ระบบภายใน"). The page's own campaign rides on fetch (PPCampaign.bind on
   the Wingman page; the active campaign on the play screen). Styles: app.css `.wm2-sheet*`.
   10-10 (เจ้านาย: "ฉันต้องการเห็นค่าสถานะโดยละเอียด") · mount(host, who) draws the same sheet INSIDE a panel — the
   Wingman's ค่าสถานะ tab and the play screen's author view; open() is the dialog around the same render(). */
(function () {
  const T = (k, v) => I18N.t(k, v);
  const loc = (v) => (v && typeof v === 'object') ? (v[I18N.lang] || v.th || v.en || '') : String(v == null ? '' : v);
  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function row(r) {
    const line = el('div', 'wm2-sheetrow');
    line.appendChild(el('span', 'wm2-sheetk', loc(r.k)));
    const v = el('span', 'wm2-sheetv', r.v == null ? '?' : String(r.v));   // PCARD Q11 · a field not written yet
    if (r.bar) {
      const pct = Math.max(0, Math.min(100, (r.bar.v / (r.bar.max || 100)) * 100));
      const w = r.bar.worse;                         // 'none' = a scale, not a meter (personality): never red
      const bad = w === 'none' ? false : (w === 'high' ? pct >= 60 : pct <= 35);
      const bar = el('span', 'wm2-sheetbar' + (bad ? ' bad' : '') + (w === 'none' ? ' scale' : ''));
      const fill = el('span', 'wm2-sheetfill'); fill.style.width = pct + '%';
      bar.appendChild(fill); v.prepend(bar);
    }
    line.appendChild(v);
    if (r.word) line.appendChild(el('span', 'wm2-sheetw', r.word));
    return line;
  }

  function section(sec, opts) {
    // long or per-person sections fold (relations · adult · files) · W19: flat = everything open (v1's one sheet), files still fold
    const fold = sec.raw || (sec.fold && !(opts && opts.flat));
    const box = el(fold ? 'details' : 'section', 'wm2-sheetsec' + (sec.raw ? ' raw' : '') + (sec.fold ? ' fold' : ''));
    box.dataset.sid = sec.id || '';                  // the section's id (body · persona · rel:<id> · intim …) — tests read it
    box.appendChild(el(fold ? 'summary' : 'h3', 'wm2-dghead', loc(sec.title)));
    (sec.rows || []).forEach((r) => box.appendChild(row(r)));
    return box;
  }

  async function fetchSheet(who, opts) {
    try {
      const r = await fetch('/api/v2/wingman/sheet?who=' + encodeURIComponent(who) + (opts && opts.raw ? '&raw=1' : '') +
        (opts && opts.layout ? '&layout=' + encodeURIComponent(opts.layout) : ''), { cache: 'no-store' });
      return await r.json();
    } catch (_e) { return null; }
  }

  // the sheet's body: a note, the readable sections, then (raw) every file
  function render(bodyEl, d, opts) {
    bodyEl.appendChild(el('div', 'wm2-cnote', T(opts && opts.raw ? 'wm2.sheet_note_raw' : 'wm2.sheet_note')));
    const secs = d.sections || [];
    secs.filter((s) => !s.raw).forEach((s) => bodyEl.appendChild(section(s, opts)));
    const raw = secs.filter((s) => s.raw);
    if (raw.length) {
      bodyEl.appendChild(el('h3', 'wm2-sheetrawhead', T('wm2.sheet_raw_head', { n: raw.length })));
      raw.forEach((s) => bodyEl.appendChild(section(s, opts)));
    }
  }

  // 10-10 · the sheet inside a panel. Folded sections the reader opened stay open on a redraw of the same person.
  async function mount(host, who, opts) {
    const open = new Set(Array.from(host.querySelectorAll('details.wm2-sheetsec[open] > summary')).map((x) => x.textContent));
    const same = host.dataset.who === who;
    const box = el('div', 'wm2-sheetinline');
    if (!same) { host.textContent = ''; host.appendChild(el('div', 'wm2-cnote', T('wm2.sheet_loading'))); }
    const d = await fetchSheet(who, opts);
    host.textContent = '';
    host.dataset.who = who;
    if (!d || !d.ok) { host.appendChild(el('div', 'wm2-cnote', T('wm2.sheet_failed'))); return; }
    render(box, d, opts);
    if (same) box.querySelectorAll('details.wm2-sheetsec > summary').forEach((x) => { if (open.has(x.textContent)) x.parentNode.open = true; });
    host.appendChild(box);
  }

  async function open(who, opts) {
    opts = opts || {};
    let dlg = document.getElementById('wm2-sheet');
    if (!dlg) {
      dlg = el('dialog', 'wm2-sheet'); dlg.id = 'wm2-sheet';
      dlg.addEventListener('click', (e) => { if (e.target === dlg) dlg.close(); });   // a click on the backdrop closes
      document.body.appendChild(dlg);
    }
    dlg.textContent = '';
    const head = el('div', 'wm2-sheethead');
    const ttl = el('h2', 'wm2-sheettitle', T('wm2.sheet_loading'));
    const x = el('button', 'wm2-btn ghost wm2-sheetx', '✕'); x.type = 'button'; x.title = T('wm2.sheet_close');
    x.addEventListener('click', () => dlg.close());
    head.append(ttl, x);
    const bodyEl = el('div', 'wm2-sheetbody');
    dlg.append(head, bodyEl);
    if (!dlg.open) dlg.showModal();
    const d = await fetchSheet(who, opts);
    if (!d || !d.ok) { ttl.textContent = T('wm2.sheet_failed'); return; }
    ttl.textContent = T('wm2.sheet_title', { name: d.name });
    render(bodyEl, d, opts);
  }

  // the picker list for a sheet tab: [{id, name, kind, tier, dead}], the PC first
  async function people() {
    try {
      const r = await fetch('/api/v2/wingman/sheet?list=1', { cache: 'no-store' });
      const d = await r.json();
      return (d && d.ok && d.people) || [];
    } catch (_e) { return []; }
  }

  window.PPSheet = { open, mount, people };
})();
