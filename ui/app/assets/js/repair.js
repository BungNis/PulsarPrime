/* repair.js — FB9 F2 · "⚠️ the machine cannot read this" + a "ซ่อมให้" button that only saves when the owner confirms.
   GET /api/v2/unreadable (the page's campaign rides in ?campaign= — PPCampaign.bind) lists every mark / unlock / outfit
   condition and card word the machine cannot read, each with the proposed fix (or none). The button first SHOWS the proposal
   (POST /api/v2/unreadable/fix without confirm); a second press (ยืนยัน) saves it. Nothing here ever saves by itself.
   PPRepair.load() → items · PPRepair.html(item) → string · PPRepair.bind(root, onDone) → answers the buttons in root
   · PPRepair.paintCard(root, who) → puts the card-word warnings at the top of a person card. */
(function () {
  'use strict';
  const T = (k, v) => I18N.t(k, v);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[m]));
  const say = (msg) => {
    const t = document.getElementById('toast'); if (!t) return;
    t.textContent = msg; t.classList.add('show');
    clearTimeout(say._t); say._t = setTimeout(() => t.classList.remove('show'), 2600);
  };
  let items = [];
  const campaign = () => (window.PPCampaign && PPCampaign.current && PPCampaign.current()) || '';

  async function load() {
    try {
      const c = campaign();
      const r = await fetch('/api/v2/unreadable?campaign=' + encodeURIComponent(c), { cache: 'no-store' });
      const j = await r.json();
      items = j && j.ok ? (j.items || []) : [];
    } catch (_e) { items = []; }
    return items;
  }
  const ofMark = (who, kind, mid) => items.filter((x) => x.who === who && x.kind === kind && x.mid === mid);
  const ofCard = (who) => items.filter((x) => x.who === who && x.kind === 'card');

  function html(it) {
    const text = it.kind === 'card' ? T('rp.card', { name: it.name }) : T('rp.mark');
    return `<div class="rp-warn" data-rp="${esc(it.id)}"><span class="rp-t">⚠️ ${esc(text)}</span> <span class="rp-why">${esc(it.problem || '')}</span> ` +
      `<button type="button" class="btn small" data-rpfix="${esc(it.id)}">${esc(T('rp.fix'))}</button><div class="rp-prop" hidden></div></div>`;
  }

  async function post(id, confirm) {
    const r = await fetch('/api/v2/unreadable/fix', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ campaign: campaign(), id, confirm: !!confirm }) });
    return { ok: r.ok, j: await r.json().catch(() => ({})) };
  }

  function bind(root, onDone) {
    if (root.dataset.rpBound) return;
    root.dataset.rpBound = '1';
    root.addEventListener('click', async (e) => {
      const go = e.target.closest('[data-rpgo]');
      const no = e.target.closest('[data-rpno]');
      const b = e.target.closest('[data-rpfix]');
      const box = (go || no || b) && (go || no || b).closest('.rp-warn');
      if (!box) return;
      const prop = box.querySelector('.rp-prop');
      if (no) { prop.hidden = true; return; }
      if (b) {                                   // first press: only show what would be saved
        b.disabled = true;
        const { j } = await post(b.dataset.rpfix, false);
        b.disabled = false;
        if (!j.ok) { say(j.error || T('rp.failed')); return; }
        prop.hidden = false;
        prop.innerHTML = `<span>${esc(j.proposal || '')}</span>` + (j.fix == null ? '' :
          ` <button type="button" class="btn small" data-rpgo="${esc(j.id)}">${esc(T('rp.confirm'))}</button>`) +
          ` <button type="button" class="btn small ghost" data-rpno="1">${esc(T('rp.cancel'))}</button>`;
        return;
      }
      go.disabled = true;                        // second press (the owner's confirm): save
      const { ok, j } = await post(go.dataset.rpgo, true);
      if (ok && j.ok) { say(T('rp.done')); await load(); if (onDone) onDone(); }
      else { go.disabled = false; say((j && (j.error || (j.result && j.result.error))) || T('rp.failed')); }
    });
  }

  async function paintCard(root, who) {
    await load();
    const host = root.querySelector('.pcard');
    if (!host) return;
    const old = host.querySelector('.rp-card'); if (old) old.remove();
    const list = ofCard(who);
    if (!list.length) return;
    const wrap = document.createElement('div');
    wrap.className = 'rp-card';
    wrap.innerHTML = list.map(html).join('');
    const hero = host.querySelector('.sb-hero');
    host.insertBefore(wrap, hero ? hero.nextSibling : host.firstChild);
    bind(host, () => paintCard(root, who));
  }

  window.PPRepair = { load, html, bind, paintCard, ofMark, ofCard };
})();
