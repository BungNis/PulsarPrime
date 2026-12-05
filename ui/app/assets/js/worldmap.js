/* ===== PulsarPrime — v2 world pane · map tab (PPWorldMap) · v2 phase 6 · 6A.6 =====
   One level of the place tree at a time, laid out by itself: the places inside the place in focus, the roads between
   them drawn behind, the PC's place marked. Tap a place that holds others to step in; the path above steps back out.
   Fog: the player view gets only what the PC has been to or heard of (dashed = heard), the author view everything
   with hidden ways in red. The picture is drawn FROM /api/v2/map and never feeds a number back (6A.6).
   Roads out of this level are listed under the picture ("ways out"), not drawn as stubs — a narrow drawer has no
   room for a line to somewhere off the page. */
window.PPWorldMap = (function () {
  'use strict';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const T = k => I18N.t(k);
  let focus = null, pick = null;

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
    const queue = start && ids.includes(start) ? [start] : [];
    const rest = ids.slice().sort();
    while (out.length < ids.length) {
      if (!queue.length) queue.push(rest.find(i => !seen.has(i)));
      const q = queue.shift();
      if (seen.has(q)) continue;
      seen.add(q); out.push(q);
      (adj[q] || []).slice().sort().forEach(x => { if (!seen.has(x)) queue.push(x); });
    }
    return out;
  }

  function render(el, d) {
    if (!d || !d.ok) { el.innerHTML = '<div class="nd-empty">' + esc(T('play.pc_failed')) + '</div>'; return; }
    if (focus === null && pick === null) focus = defaultFocus(d);
    if (focus && !d.nodes[focus]) focus = defaultFocus(d);
    const ids = kidsOf(d, focus);
    const mine = inLevel(d, d.here, focus);
    // roads within this level (both ends fold into nodes on it) · roads leaving it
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
    // one column of places on the left, each road an arc bulging to the right with its time at the arc's peak — a label
    // never sits under a box (two columns in a 300 px drawer left a 6 px gap for a label: the first screenshot hid them)
    const ROW = 84, PAD = 12, NODE_R = 61;                     // px per place · top/bottom pad · nodes span 2-61 %
    const H = Math.max(ROW, ord.length * ROW) + PAD * 2;
    const yOf = i => PAD + ROW * i + ROW / 2;
    const at = {};
    ord.forEach((id, i) => { at[id] = i; });
    const h = [];
    // the path back up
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
      h.push('<div class="wm-stage" style="height:' + H + 'px">');
      // arcs: x in % of the width (non-scaling stroke), y in px — the svg is the stage's own pixel height
      const arcs = links.map(l => {
        const i = Math.min(at[l.a], at[l.b]), j = Math.max(at[l.a], at[l.b]);
        const span = j - i;
        const bulge = Math.min(30, 6 + 6 * span) + (l.r.hidden ? 4 : 0);   // a longer road bulges further, so arcs nest ·
                                                                        // a hidden way beside a road between the same two
        return { l, y1: yOf(i), y2: yOf(j), bulge, span };
      });
      h.push('<svg class="wm-lines" viewBox="0 0 100 ' + H + '" preserveAspectRatio="none" aria-hidden="true">' + arcs.map(a => {
        const cls = 'wm-line' + (a.l.r.hidden ? ' hidden-way' : '') + (a.l.r.shut ? ' shut' : '');
        const x0 = NODE_R, xc = NODE_R + a.bulge * 4 / 3;
        return '<path class="' + cls + '" d="M ' + x0 + ' ' + a.y1 + ' C ' + xc + ' ' + a.y1 + ', ' + xc + ' ' + a.y2 + ', ' + x0 + ' ' + a.y2 +
          '" fill="none" vector-effect="non-scaling-stroke"/>';
      }).join('') + '</svg>');
      arcs.forEach(a => {
        h.push('<span class="wm-dist' + (a.l.r.shut ? ' shut' : '') + (a.l.r.hidden ? ' hidden-way' : '') + '" style="left:' + (NODE_R + a.bulge + 1) +
          '%;top:' + ((a.y1 + a.y2) / 2) + 'px">' + esc(a.l.r.words) + (a.l.r.shut ? ' · ' + esc(T('play.wm_shut_short')) : '') + '</span>');
      });
      ord.forEach((id, i) => {
        const n = d.nodes[id];
        const cls = ['wm-node', n.known === 'heard' ? 'heard' : '', !n.known ? 'unknown' : '', id === mine ? 'here' : '',
          n.state !== 'open' ? n.state : '', n.kids.length ? 'has-kids' : '', id === pick ? 'picked' : ''].filter(Boolean).join(' ');
        h.push('<button type="button" class="' + cls + '" data-node="' + esc(id) + '" style="top:' + yOf(i) + 'px"' +
          ' aria-label="' + esc(n.name + (id === mine ? ' — ' + T('play.wm_you') : '')) + '">' +
          (id === mine ? '<span class="wm-you">' + esc(T('play.wm_you')) + '</span>' : '') +
          '<b>' + esc(n.name) + '</b>' +
          (n.kids.length ? '<small>' + esc(T('play.wm_inside').replace('{n}', n.kids.length)) + '</small>' : '') + '</button>');
      });
      h.push('</div>');
      // the rule book joins the places inside one parent ("near" each other) — no line is drawn for that, so say it
      if (focus && d.nodes[focus] && d.nodes[focus].kids_near && ord.length > 1)
        h.push('<div class="wm-near-note">' + esc(T('play.wm_near_note')) + '</div>');
    }
    // the place picked (or the PC's own), in words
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
    el.innerHTML = h.join('');
    el.dataset.focus = focus || '';
  }

  function onClick(e, el, d) {
    const c = e.target.closest('.wm-crumb[data-focus]');
    if (c) { focus = c.dataset.focus || null; pick = null; render(el, d); return true; }
    const n = e.target.closest('.wm-node[data-node]');
    if (n) {
      const id = n.dataset.node;
      if (d.nodes[id] && d.nodes[id].kids.length && pick === id) { focus = id; pick = null; }   // second tap steps in
      else pick = id;
      render(el, d);
      return true;
    }
    return false;
  }
  function reset() { focus = null; pick = null; }

  return { render, onClick, reset, focus: () => focus };
})();
