/* ===== PulsarPrime — v2 world pane · map tab (PPWorldMap) · v2 phase 6 · 6A.6 · MAPGEN G6 =====
   Two pictures behind one door:
   · a save with the cosmos on (World/cosmos/rules.json) opens PPMapGen (assets/js/mapgen/*): the canvas layers space > system > surface > town >
     building, opened on the layer where the PC stands (📍). It is drawn from /api/v2/cosmos/screen and never feeds a number back.
   · every other save keeps the old picture — one level of the place tree at a time — but laid out to be READ: the places sit in a tidy grid in the order
     the roads join them (a road is a short straight line with its time in the gap between two places), not one column of boxes joined by curves.
   Fog: the player view gets only what the PC has been to or heard of (dashed = heard), the author view everything with hidden ways in red.
   Roads out of this level are listed under the picture ("ways out"), not drawn as stubs.
   A big world answers /api/v2/map in branch mode (MAPSCALE M3): stepping into a place that holds more fetches that branch. */
window.PPWorldMap = (function () {
  'use strict';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const T = k => I18N.t(k);
  let focus = null, pick = null, forceLegacy = false, lastHere = null, ro = null;

  // the level a place sits in: its ancestor that is a direct child of `f` (null = outside f)
  function inLevel(d, id, f) {
    let q = id, guard = 0;
    while (q && guard++ < 64) {
      const n = d.nodes[q];
      if (!n) return null;
      if (n.parent === f) return q;
      q = n.parent;
    }
    return null;
  }
  function roots(d) { return Object.keys(d.nodes).filter(id => !d.nodes[id].parent); }
  function kidsOf(d, f) { return f ? (d.nodes[f] ? d.nodes[f].kids.slice() : []) : roots(d); }
  function defaultFocus(d) {
    // where the PC stands, seen from the place around it — climbing while that level holds only one place (the room
    // upstairs opens on the town with the inn marked, not on an inn that holds nothing but the room)
    const h = d.nodes[d.here];
    let f = h && h.parent ? h.parent : null, g = 0;
    while (f && kidsOf(d, f).length < 2 && d.nodes[f].parent && g++ < 64) f = d.nodes[f].parent;
    return f;
  }

  // order: breadth-first along this level's roads from the PC's own node, so places joined by a road sit side by side
  function order(ids, links, start) {
    const out = [], seen = new Set();
    const adj = {};
    links.forEach(l => { (adj[l.a] = adj[l.a] || []).push(l.b); (adj[l.b] = adj[l.b] || []).push(l.a); });
    // start from the PC's place, else from the place with most roads
    const deg = id => (adj[id] || []).length;
    const first = start && ids.includes(start) ? start : ids.slice().sort((a, b) => deg(b) - deg(a) || (a < b ? -1 : 1))[0];
    const queue = first ? [first] : [];
    const rest = ids.slice().sort();
    while (out.length < ids.length) {
      if (!queue.length) queue.push(rest.find(i => !seen.has(i)));
      const q = queue.shift();
      if (seen.has(q)) continue;
      seen.add(q); out.push(q);
      (adj[q] || []).slice().sort((a, b) => deg(b) - deg(a) || (a < b ? -1 : 1)).forEach(x => { if (!seen.has(x)) queue.push(x); });
    }
    return out;
  }

  // ---- the old picture, tidy: a snake of cards (row by row, the next row runs back) + straight roads in the gaps ----
  function legacyHtml(d) {
    if (focus === null && pick === null) focus = defaultFocus(d);
    if (focus && !d.nodes[focus]) focus = defaultFocus(d);
    const ids = kidsOf(d, focus);
    const mine = inLevel(d, d.here, focus);
    const links = [], outs = [], seenPair = new Set();
    d.routes.forEach(r => {
      const a = inLevel(d, r.a, focus), b = inLevel(d, r.b, focus);
      if (a && b && a !== b) {
        const k = [a, b].sort().join('|') + '|' + (r.hidden ? 'h' : '');
        if (seenPair.has(k)) return;
        seenPair.add(k);
        links.push({ a, b, r });
      } else if ((a && !b) || (b && !a)) {
        const from = a ? r.a : r.b, to = a ? r.b : r.a;
        outs.push({ from, to, r });
      }
    });
    const ord = order(ids, links, mine);
    const h = [];
    const crumbs = [];
    let q = focus, g = 0;
    while (q && g++ < 64) { crumbs.unshift(q); q = d.nodes[q] ? d.nodes[q].parent : null; }
    h.push('<nav class="wm-crumbs" aria-label="' + esc(T('play.wm_path')) + '">' +
      '<button type="button" class="wm-crumb" data-focus=""' + (focus ? '' : ' aria-current="true"') + '>' + esc(T('play.wm_top')) + '</button>' +
      crumbs.map(c => '<span class="wm-sep">›</span><button type="button" class="wm-crumb" data-focus="' + esc(c) + '"' +
        (c === focus ? ' aria-current="true"' : '') + '>' + esc(d.nodes[c].name) + '</button>').join('') + '</nav>');
    if (!ord.length) {
      h.push('<div class="nd-empty">' + esc(T('play.wm_empty')) + '</div>');
    } else {
      h.push('<div class="wm2-stage" data-n="' + ord.length + '"><svg class="wm2-lines" aria-hidden="true"></svg><div class="wm2-grid">');
      ord.forEach((id, i) => {
        const n = d.nodes[id];
        const nk = Math.max(n.kids.length, n.kids_n || 0);
        const cls = ['wm-node', 'wm2-node', n.known === 'heard' ? 'heard' : '', !n.known ? 'unknown' : '', id === mine ? 'here' : '',
          n.state !== 'open' ? n.state : '', nk ? 'has-kids' : '', id === pick ? 'picked' : ''].filter(Boolean).join(' ');
        h.push('<button type="button" class="' + cls + '" data-node="' + esc(id) + '" data-i="' + i + '"' +
          ' aria-label="' + esc(n.name + (id === mine ? ' — ' + T('play.wm_you') : '')) + '">' +
          (id === mine ? '<span class="wm-you">' + esc(T('play.wm_you')) + '</span>' : '') +
          '<b>' + esc(n.name) + '</b>' +
          (nk ? '<small>' + esc(T('play.wm_inside').replace('{n}', nk)) + '</small>' : '') + '</button>');
      });
      h.push('</div></div>');
      if (focus && d.nodes[focus] && d.nodes[focus].kids_near && ord.length > 1)
        h.push('<div class="wm-near-note">' + esc(T('play.wm_near_note')) + '</div>');
      el_links = links.map(l => ({ a: ord.indexOf(l.a), b: ord.indexOf(l.b), words: l.r.words, hidden: l.r.hidden, shut: l.r.shut }));
    }
    const show = pick && d.nodes[pick] ? pick : null;
    if (show) {
      const n = d.nodes[show];
      const bits = [];
      if (n.layer) bits.push(n.layer);
      bits.push(n.known === 'been' ? T('play.wm_been') : n.known === 'heard' ? T('play.wm_heard') : T('play.wm_unknown'));
      if (n.state === 'closed') bits.push(T('play.wm_closed'));
      if (n.state === 'destroyed') bits.push(T('play.wm_destroyed'));
      if (n.owner) bits.push(T('play.wm_owner') + ' ' + n.owner);
      h.push('<div class="wm-info"><b>' + esc(n.name) + '</b><small>' + esc(bits.join(' · ')) + '</small>' +
        (n.about ? '<p>' + esc(n.about) + '</p>' : '') + '</div>');
    }
    if (outs.length) {
      h.push('<section class="wm-outs"><h4>' + esc(T('play.wm_ways_out')) + '</h4><ul>' + outs.map(o =>
        '<li class="' + (o.r.hidden ? 'hidden-way' : '') + (o.r.shut ? ' shut' : '') + '">' + esc(d.nodes[o.from].name) + ' → ' +
        esc(d.nodes[o.to].name) + ' <small>' + esc(o.r.words) + (o.r.shut ? ' · ' + esc(T('play.wm_shut')) : '') +
        (o.r.hidden ? ' · ' + esc(T('play.wm_hidden')) : '') + '</small></li>').join('') + '</ul></section>');
    }
    if (d.fog) h.push('<div class="wm-legend">' + esc(T('play.wm_legend')) + '</div>');
    return h.join('');
  }
  let el_links = [];

  // the roads: measured off the laid-out cards, so they follow whatever width the window has
  function drawRoads(el) {
    const stage = el.querySelector('.wm2-stage'); if (!stage) return;
    const svg = stage.querySelector('.wm2-lines'), cards = [...stage.querySelectorAll('.wm2-node')];
    if (!cards.length) return;
    const sr = stage.getBoundingClientRect();
    const box = cards.map(c => { const r = c.getBoundingClientRect(); return { x: r.left - sr.left, y: r.top - sr.top, w: r.width, h: r.height }; });
    svg.setAttribute('width', sr.width); svg.setAttribute('height', sr.height); svg.setAttribute('viewBox', '0 0 ' + sr.width + ' ' + sr.height);
    const rows = {}; box.forEach((b, i) => { const k = Math.round(b.y); (rows[k] = rows[k] || []).push(i); });
    const rowOf = i => Math.round(box[i].y), cx = b => b.x + b.w / 2, cy = b => b.y + b.h / 2;
    const lines = [], chips = [];
    for (const l of el_links) {
      if (l.a < 0 || l.b < 0) continue;
      const A = box[l.a], B = box[l.b]; let pts, mid;
      const sameRow = rowOf(l.a) === rowOf(l.b);
      if (sameRow) {
        const left = A.x < B.x ? A : B, right = A.x < B.x ? B : A;
        if (Math.abs(right.x - (left.x + left.w)) < 80) { pts = [[left.x + left.w, cy(left)], [right.x, cy(right)]]; mid = [(left.x + left.w + right.x) / 2, cy(left)]; }
        else { const yy = Math.max(A.y + A.h, B.y + B.h) + 12; pts = [[cx(A), A.y + A.h], [cx(A), yy], [cx(B), yy], [cx(B), B.y + B.h]]; mid = [(cx(A) + cx(B)) / 2, yy]; }
      } else {
        const up = A.y < B.y ? A : B, dn = A.y < B.y ? B : A;
        if (Math.abs(cx(up) - cx(dn)) < 6) { pts = [[cx(up), up.y + up.h], [cx(dn), dn.y]]; mid = [cx(up), (up.y + up.h + dn.y) / 2]; }
        else { const yy = up.y + up.h + 14; pts = [[cx(up), up.y + up.h], [cx(up), yy], [cx(dn), yy], [cx(dn), dn.y]]; mid = [(cx(up) + cx(dn)) / 2, yy]; }
      }
      lines.push('<polyline class="wm-line' + (l.hidden ? ' hidden-way' : '') + (l.shut ? ' shut' : '') + '" fill="none" points="' + pts.map(p => p.join(',')).join(' ') + '"/>');
      chips.push({ x: mid[0], y: mid[1], t: l.words, cls: (l.shut ? ' shut' : '') + (l.hidden ? ' hidden-way' : '') });
    }
    svg.innerHTML = lines.join('');
    stage.querySelectorAll('.wm2-chip').forEach(c => c.remove());
    chips.forEach(c => { const s = document.createElement('span'); s.className = 'wm-dist wm2-chip' + c.cls; s.textContent = c.t; s.style.left = c.x + 'px'; s.style.top = c.y + 'px'; stage.appendChild(s); });
  }

  function paintLegacy(el, d) {
    el.removeAttribute('data-mapgen');
    el.innerHTML = legacyHtml(d);
    el.dataset.focus = focus || '';
    requestAnimationFrame(() => drawRoads(el));
    if (ro) ro.disconnect();
    if (window.ResizeObserver) { ro = new ResizeObserver(() => drawRoads(el)); ro.observe(el); }
  }

  function render(el, d) {
    if (!d || !d.ok) { el.innerHTML = '<div class="nd-empty">' + esc(T('play.pc_failed')) + '</div>'; return; }
    const cs = d.cosmos;
    if (cs && cs.cosmos && window.PPMapGen && !forceLegacy) {
      el.dataset.mapgen = '1';
      if (ro) { ro.disconnect(); ro = null; }
      const S = PPMapGen.state;
      const resume = lastHere === cs.here && S.cur && S.host && S.host.isConnected === false && S.cur.layer;   // a turn's redraw keeps where the player looked
      lastHere = cs.here;
      PPMapGen.mount(el, cs, {
        view: d.view,
        at: resume ? { layer: S.cur.layer, id: S.cur.id, stack: S.stack } : null,
        legacy: (pid) => { forceLegacy = true; focus = null; pick = null; if (pid && d.nodes[pid]) { focus = d.nodes[pid].kids.length || d.nodes[pid].kids_n ? pid : (d.nodes[pid].parent || null); pick = pid; } paintLegacy(el, d); addBack(el, d); }
      });
      return;
    }
    paintLegacy(el, d);
    if (cs && cs.cosmos && forceLegacy) addBack(el, d);
  }
  function addBack(el, d) {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'mg-btn mg-backmap'; b.textContent = '‹ ' + (I18N.lang === 'th' ? 'แผนที่' : 'Map');
    b.onclick = () => { forceLegacy = false; render(el, d); };
    el.insertBefore(b, el.firstChild);
  }

  async function stepIn(el, d, id) {
    // a branch-mode answer carries only the places near the PC: a place that holds more is fetched when stepped into
    const n = d.nodes[id];
    if (n && !n.kids.length && (n.kids_n || 0) > 0) {
      try {
        const r = await fetch('/api/v2/map?view=' + (d.view || 'player') + '&root=' + encodeURIComponent(id) + '&depth=1', { cache: 'no-store' });
        const b = await r.json();
        if (b && b.ok) {
          Object.keys(b.nodes).forEach(k => { if (!d.nodes[k]) d.nodes[k] = b.nodes[k]; else { d.nodes[k].kids = b.nodes[k].kids.length ? b.nodes[k].kids : d.nodes[k].kids; d.nodes[k].kids_n = b.nodes[k].kids_n; } });
          b.routes.forEach(rt => { if (!d.routes.some(x => x.a === rt.a && x.b === rt.b && x.hidden === rt.hidden)) d.routes.push(rt); });
        }
      } catch (e) { console.warn('[worldmap] branch fetch failed', e); }
    }
    focus = id; pick = null; paintLegacy(el, d); if (forceLegacy) addBack(el, d);
  }

  function onClick(e, el, d) {
    if (el.dataset.mapgen === '1') return false;                   // the canvas layers handle their own taps
    const c = e.target.closest('.wm-crumb[data-focus]');
    if (c) {
      focus = c.dataset.focus || null; pick = null; paintLegacy(el, d); if (forceLegacy) addBack(el, d);
      return true;
    }
    const n = e.target.closest('.wm-node[data-node]');
    if (n) {
      const id = n.dataset.node;
      const nd = d.nodes[id];
      if (nd && (nd.kids.length || nd.kids_n) && pick === id) stepIn(el, d, id);   // second tap steps in
      else { pick = id; paintLegacy(el, d); if (forceLegacy) addBack(el, d); }
      return true;
    }
    return false;
  }
  function reset() { focus = null; pick = null; forceLegacy = false; lastHere = null; if (window.PPMapGen) PPMapGen.reset(); }

  return { render, onClick, reset, focus: () => focus };
})();
