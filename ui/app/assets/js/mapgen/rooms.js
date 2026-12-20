/* MAPGEN G6 · layer 5 · a building or a ship drawn as ROOM FRAMES plus the faint shadow the rooms themselves make (the hull is never drawn).
   Several floors: a side stack, tap a floor for its top view · one floor: the top view · a spinning ring: the ring seen from the front + a cut that
   shows gravity falling toward the axis · zero-g: modules joined · furniture shadows in the rooms · dots only for people the PC can see (the room
   the PC is in) · a dashed yellow frame = a room the story made up during play. */
(function () {
  'use strict';
  const G = window.PPMapGen, esc = G.esc, t = G.t;
  const DOORS = { door: 1, archway: 1, hatch: 1, gangway: 1, airlock: 1 };
  const PPL_COL = '#ff8fc0';

  function wallOf(a, b) {                                  // the wall two rooms share: [length, x, y, vertical?]
    const e = 0.03;
    if (Math.abs(a.x + a.w - b.x) < e || Math.abs(b.x + b.w - a.x) < e) {
      const lo = Math.max(a.y, b.y), hi = Math.min(a.y + a.h, b.y + b.h), x = Math.abs(a.x + a.w - b.x) < e ? b.x : a.x;
      return hi - lo > 0 ? [hi - lo, x, (lo + hi) / 2, true] : null;
    }
    if (Math.abs(a.y + a.h - b.y) < e || Math.abs(b.y + b.h - a.y) < e) {
      const lo = Math.max(a.x, b.x), hi = Math.min(a.x + a.w, b.x + b.w), y = Math.abs(a.y + a.h - b.y) < e ? b.y : a.y;
      return hi - lo > 0 ? [hi - lo, (lo + hi) / 2, y, false] : null;
    }
    return null;
  }
  function fitText(g, s, maxW, size, bold) {
    let sz = size;
    for (; sz > 8; sz -= 0.5) { g.font = (bold ? '700 ' : '500 ') + sz + 'px ' + G.fontFamily(); if (g.measureText(s).width <= maxW) return sz; }
    return 0;
  }
  const COMB = /[\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]/, LEAD = /[เแโใไ]/, fnt = (sz, bold) => (bold ? '700 ' : '500 ') + sz + 'px ' + G.fontFamily();
  function trunc(g, s, maxW) {                             // longest prefix + "…" that fits (>= 3 base letters), else null
    const a = Array.from(s);
    for (let n = a.length - 1; n >= 3; n--) {
      const p = a.slice(0, n); while (p.length && LEAD.test(p[p.length - 1])) p.pop();
      if (p.filter(c => !COMB.test(c)).length < 3) return null;
      const u = p.join('').replace(/\s+$/, '') + '…'; if (g.measureText(u).width <= maxW) return u;
    }
    return null;
  }
  function fitLabel(g, s, maxW, size, bold) {            // normal size -> 9px -> truncated at 9px -> null (caller draws it outside)
    for (let sz = size; sz >= 9; sz -= 0.5) { g.font = fnt(sz, bold); if (g.measureText(s).width <= maxW) return { s, sz, cut: false }; }
    g.font = fnt(9, bold); const u = trunc(g, s, maxW); return u ? { s: u, sz: 9, cut: true } : null;
  }
  const hit1 = (b, o) => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1];
  const FURN_FILL = { bed: 1, sofa: 1, table: 1, counter: 1, tub: 1, basin: 1, bench: 1, desk: 1, shelf: 1, console: 1, seat: 1, crate: 1, chest: 1, altar: 1 };

  G.register('dwelling', {
    async load(id) { return G.fetchJson(G.api({ layer: 'dwelling', id, view: G.state.view === 'author' ? 'author' : '' }), 20000); },
    make(stage, d, X) {
      const floors = d.floors.slice().sort((a, b) => b.level - a.level);
      const rooms = {};                                       // id -> room (with its floor)
      floors.forEach(f => f.rooms.forEach(r => { r._f = f; rooms[r.id] = r; }));
      let mode = d.view === 'ring' ? 'ring' : (d.view === 'side' && floors.length > 1) ? 'stack' : 'top';
      let fid = d.pc_floor || floors[0].id, pick = null, boxes = [], occ = [], pend = [];
      const accessIds = {}; (d.links || []).forEach(l => { if (l.cross && ['stairs', 'lift', 'ladder'].includes(l.k)) { accessIds[l.a] = 1; accessIds[l.b] = 1; } });
      const lvlOn = !(floors.length > 1 && floors.every(f => !f.level));
      const realRooms = f => f.rooms.filter(r => !r.st && !r.shaft), shaftsOf = f => f.rooms.filter(r => r.shaft);
      const extent = fl => {
        const rs = realRooms(fl); const xs0 = Math.min(...rs.map(r => r.x)), xs1 = Math.max(...rs.map(r => r.x + r.w)), ys0 = Math.min(...rs.map(r => r.y)), ys1 = Math.max(...rs.map(r => r.y + r.h));
        return [xs0, ys0, xs1, ys1];
      };
      const all = floors.flatMap(realRooms);
      const GX0 = Math.min(...all.map(r => r.x)), GX1 = Math.max(...all.map(r => r.x + r.w));
      const BAND = Math.max(6, (GX1 - GX0) * 0.17), GAP = BAND * 0.3;
      const bandY = i => i * (BAND + GAP);
      function stackBox(i, fl, r) { const e = extent(fl); const hs = BAND / Math.max(0.1, e[3] - e[1]); return [r.x, bandY(i) + (r.y - e[1]) * hs, r.w, r.h * hs]; }

      function shadow(g, rects, P, grow, blur) {
        if (!rects.length) return;
        g.save(); try { g.filter = 'blur(' + blur + 'px)'; } catch (e) { /* no filter: a hard edge */ }
        g.fillStyle = P.shadow; g.globalAlpha = 1;
        for (const r of rects) { g.beginPath(); g.roundRect ? g.roundRect(r[0] - grow, r[1] - grow, r[2] + 2 * grow, r[3] + 2 * grow, 10) : g.rect(r[0] - grow, r[1] - grow, r[2] + 2 * grow, r[3] + 2 * grow); g.fill(); }
        g.restore();
      }
      function furn(g, r, x, y, w, h, P) {
        if (!r.furn || !r.furn.length || w < 46 || h < 30) return;
        g.fillStyle = P.shadow; g.strokeStyle = P.dim; g.lineWidth = 1; g.globalAlpha = 0.9;
        for (const f of r.furn) { const fx = x + f[0] * w, fy = y + f[1] * h, fw = f[2] * w, fh = f[3] * h; g.beginPath(); g.roundRect ? g.roundRect(fx, fy, fw, fh, 4) : g.rect(fx, fy, fw, fh); g.fill(); g.stroke(); }
        g.globalAlpha = 1;
      }
      // the room's name inside a furniture-free strip (top, bottom, centre, then any row): normal size -> 9px -> truncated; false = does not fit
      function roomLabel(g, P, r, x, y, w, h, o) {
        const bold = !!r.pc, size = o.size || 12.5, dF = r.furn && r.furn.length && w >= 46 && h >= 30, obs = [];
        if (dF) for (const f of r.furn) obs.push([x + f[0] * w, y + f[1] * h, x + (f[0] + f[2]) * w, y + (f[1] + f[3]) * h]);
        if (r.pc) obs.push([x + 4, y + h - 22, x + 60, y + h - 2]);
        if (r.ppl && r.ppl.length) obs.push([x + w - 20 - (r.ppl.length - 1) * 12, y + h - 20, x + w - 4, y + h - 2]);
        if (o.tick && accessIds[r.id]) { const tx = x + w * (w > 60 ? 0.88 : 0.5); obs.push([tx - 9, y + h / 2 - 9, tx + 9, y + h / 2 + 9]); }
        const seg = (ty, rh) => {
          let runs = [[x + 3, x + w - 3]];
          for (const b of obs) if (b[1] < ty + rh && b[3] > ty) { const nr = []; for (const q of runs) { if (b[2] <= q[0] || b[0] >= q[1]) nr.push(q); else { if (b[0] > q[0]) nr.push([q[0], b[0]]); if (b[2] < q[1]) nr.push([b[2], q[1]]); } } runs = nr; }
          let best = null; for (const q of runs) if (!best || q[1] - q[0] > best[1] - best[0]) best = q; return best;
        };
        const rows = rh => { const lo = y + 2, hi = y + h - rh - 2; if (hi < lo) return []; const c = dF ? [lo, hi, (lo + hi) / 2] : [(lo + hi) / 2, lo, hi]; for (let ty = lo; ty <= hi; ty += 3) c.push(ty); return c; };
        const put = (txt, sz, s0, s1, ty, rh) => { g.font = fnt(sz, bold); g.textAlign = 'center'; g.fillStyle = bold ? P.accent : P.text; g.fillText(txt, (s0 + s1) / 2, ty + rh - sz * 0.28); g.textAlign = 'left'; return true; };
        for (let sz = size; sz >= 9; sz -= 0.5) {
          g.font = fnt(sz, bold); const tw = g.measureText(r.n).width, rh = sz * 1.3 + 1;
          for (const ty of rows(rh)) { const q = seg(ty, rh); if (q && q[1] - q[0] >= tw) return put(r.n, sz, q[0], q[1], ty, rh); }
        }
        const rh = 9 * 1.3 + 1; let bt = null, bq = null;
        for (const ty of rows(rh)) { const q = seg(ty, rh); if (q && (!bq || q[1] - q[0] > bq[1] - bq[0])) { bq = q; bt = ty; } }
        if (!bq) return false; g.font = fnt(9, bold); const u = trunc(g, r.n, bq[1] - bq[0]);
        return u ? put(u, 9, bq[0], bq[1], bt, rh) : false;
      }
      // names that fit nowhere inside go in free space beside the room, joined to its centre by a thin line (corridors stay unlabeled)
      function outsideLabels(g, st, P, lab, list) {
        for (const q of list.sort((a, b) => b.w * b.h - a.w * a.h)) {
          const bold = !!q.r.pc; g.font = fnt(10.5, bold); const tw = g.measureText(q.r.n).width + 2, th = 14, cx = q.x + q.w / 2, cy = q.y + q.h / 2; let done = false;
          for (const dd of [5, 14, 26, 42, 64, 90, 120]) {
            for (const [ax, ay] of [[0, -1], [0, 1], [1, 0], [-1, 0], [-0.35, -1], [0.35, 1], [0.35, -1], [-0.35, 1], [1, 0.5], [-1, -0.5]]) {
              const bx = ax === 0 || Math.abs(ax) < 1 ? cx - tw / 2 + ax * tw : (ax > 0 ? q.x + q.w + dd : q.x - dd - tw), by = Math.abs(ax) < 1 ? (ay < 0 ? q.y - dd - th : q.y + q.h + dd) : cy - th / 2 + ay * th;
              const b = [bx, by, bx + tw, by + th]; if (!lab.free(b) || occ.some(o => hit1(b, o))) continue;
              lab.boxes.push(b); occ.push(b);
              const px = Math.min(Math.max(cx, b[0]), b[2]), py = Math.min(Math.max(cy, b[1]), b[3]);
              g.strokeStyle = P.dim; g.lineWidth = 1; g.beginPath(); g.moveTo(px, py); g.lineTo(cx, cy); g.stroke(); g.fillStyle = P.dim; g.beginPath(); g.arc(cx, cy, 2, 0, 7); g.fill();
              g.textAlign = 'left'; g.lineJoin = 'round'; g.lineWidth = 3.2; g.strokeStyle = P.halo; g.strokeText(q.r.n, bx + 1, by + 11); g.fillStyle = bold ? P.accent : P.text; g.fillText(q.r.n, bx + 1, by + 11);
              done = true; break;
            }
            if (done) break;
          }
        }
      }
      // a lift / stair shaft: a muted band with ladder rungs (never named, never clickable)
      function shaftBox(g, P, x, y, w, h) {
        if (w < 1 || h < 1) return;
        g.save(); g.fillStyle = P.room; g.globalAlpha = 0.5; g.fillRect(x, y, w, h); g.fillStyle = P.shadow; g.globalAlpha = 1; g.fillRect(x, y, w, h);
        g.strokeStyle = P.dim; g.lineWidth = 1; g.strokeRect(x, y, w, h); g.beginPath(); g.rect(x, y, w, h); g.clip();
        g.globalAlpha = 0.7; g.beginPath(); for (let yy = y + 4; yy < y + h; yy += 5) { g.moveTo(x, yy); g.lineTo(x + w, yy); } g.stroke(); g.restore();
      }
      function roomBox(g, st, P, r, x, y, w, h, o) {
        o = o || {};
        const pc = r.pc;
        g.fillStyle = pc ? P.accentSoft : P.room; g.fillRect(x, y, w, h);
        furn(g, r, x, y, w, h, P);
        g.strokeStyle = pc ? P.accent : P.wall; g.lineWidth = pc ? 2.6 : 1.5; if (r.cell && !pc) g.globalAlpha = 0.7;
        g.strokeRect(x, y, w, h); g.globalAlpha = 1;
        if (r.born) { g.strokeStyle = P.born; g.lineWidth = 2; g.setLineDash([6, 4]); g.strokeRect(x + 3, y + 3, w - 6, h - 6); g.setLineDash([]); }
        if (pick && pick.id === r.id) { g.strokeStyle = P.strong; g.lineWidth = 2; g.strokeRect(x - 2, y - 2, w + 4, h + 4); }
        occ.push([x, y, x + w, y + h]);
        if (!o.nolabel && r.n) {
          if (!roomLabel(g, P, r, x, y, w, h, o)) { if (r.k !== 'corridor') pend.push({ r, x, y, w, h }); }
        }
        if (r.known === false) { g.fillStyle = P.bg; g.globalAlpha = 0.55; g.fillRect(x, y, w, h); g.globalAlpha = 1; }
        // people the PC can see: the "you" dot, the others
        if (pc && w > 20) { const px = x + 13, py = y + h - 13; g.fillStyle = P.you; g.beginPath(); g.arc(px, py, 4.5, 0, 7); g.fill(); g.font = '700 10.5px ' + G.fontFamily(); g.fillText(t('you'), px + 8, py + 4); }
        (r.ppl || []).forEach((p, i) => { const px = x + w - 14 - i * 12, py = y + h - 13; g.fillStyle = PPL_COL; g.beginPath(); g.arc(px, py, 4, 0, 7); g.fill(); });
      }
      function doors(g, st, P, fl, toS) {
        const byId = {}; realRooms(fl).concat(fl.rooms.filter(r => r.st)).forEach(r => { byId[r.id] = r; });
        for (const l of d.links) {
          if (l.cross || l.out || l.f !== fl.id || !DOORS[l.k]) continue;
          const a = byId[l.a], b = byId[l.b]; if (!a || !b) continue;
          const w = wallOf(a, b); if (!w) continue;
          const dl = Math.min(1.0, w[0] * 0.6) * st.k; const [px, py] = toS(w[1], w[2]);
          g.fillStyle = P.room;
          if (w[3]) g.fillRect(px - 2, py - dl / 2, 4, dl); else g.fillRect(px - dl / 2, py - 2, dl, 4);
          if (l.k === 'hatch' || l.k === 'airlock') { g.strokeStyle = P.accent; g.lineWidth = 1.4; g.strokeRect(px - 3, py - 3, 6, 6); }
        }
        for (const l of d.links) {                                    // stairs / lifts / ladders: ticks in the room that holds the access cell
          if (!l.cross || !['stairs', 'lift', 'ladder'].includes(l.k)) continue;
          for (const id of [l.a, l.b]) {
            const r = byId[id]; if (!r) continue;
            const [x, y] = toS(r.x + r.w * (r.w * st.k > 60 ? 0.88 : 0.5), r.y + r.h / 2);
            g.strokeStyle = P.accent; g.lineWidth = 1.1;
            if (l.k === 'stairs') for (let i = -2; i <= 2; i++) { g.beginPath(); g.moveTo(x - 6, y + i * 2.6); g.lineTo(x + 6, y + i * 2.6); g.stroke(); }
            else { g.setLineDash([3, 2]); g.strokeRect(x - 5, y - 5, 10, 10); g.setLineDash([]); }
          }
        }
      }

      function drawTop(g, st, P, lab, fl) {
        boxes = []; occ = []; pend = [];
        const rs = realRooms(fl), S = (x, y) => st.toScreen(x, y);
        shadow(g, rs.map(r => { const [x, y] = S(r.x, r.y); return [x, y, r.w * st.k, r.h * st.k]; }), P, 16, 9);
        if (d.view === 'modules') {                                    // zero-g: separate modules, a short collar between two that are joined (no floor, no up or down)
          g.lineCap = 'round';
          for (const l of d.links) {
            if (l.cross || l.out || l.f !== fl.id || !DOORS[l.k]) continue;
            const a = rooms[l.a], b = rooms[l.b]; if (!a || !b || a.st || b.st) continue;
            const wl = wallOf(a, b); if (!wl) continue; const [px, py] = S(wl[1], wl[2]);
            g.strokeStyle = P.road; g.lineWidth = Math.max(5, 1.6 * st.k); g.beginPath(); if (wl[3]) { g.moveTo(px - 0.8 * st.k, py); g.lineTo(px + 0.8 * st.k, py); } else { g.moveTo(px, py - 0.8 * st.k); g.lineTo(px, py + 0.8 * st.k); } g.stroke();
          }
          for (const r of shaftsOf(fl)) { const [x, y] = S(r.x, r.y); shaftBox(g, P, x, y, r.w * st.k, r.h * st.k); }
          for (const r of rs) { const [x, y] = S(r.x, r.y), w = r.w * st.k, h = r.h * st.k, m = Math.min(5, Math.min(w, h) * 0.09); g.save(); roomBox(g, st, P, r, x + m, y + m, w - 2 * m, h - 2 * m); g.restore(); boxes.push({ r, x, y, w, h }); }
        } else {
          for (const r of shaftsOf(fl)) { const [x, y] = S(r.x, r.y); shaftBox(g, P, x, y, r.w * st.k, r.h * st.k); }
          for (const r of rs) { const [x, y] = S(r.x, r.y), w = r.w * st.k, h = r.h * st.k; roomBox(g, st, P, r, x, y, w, h, { tick: true }); boxes.push({ r, x, y, w, h }); }
          doors(g, st, P, fl, S);
        }
        outsideLabels(g, st, P, lab, pend);
        g.fillStyle = P.muted; g.font = '600 11px ' + G.fontFamily();
        g.fillText(fl.n + (fl.g != null ? ' · ' + fl.g + ' g' : ''), 14, 20);
      }

      function drawStack(g, st, P, lab) {
        boxes = []; occ = []; pend = [];
        const S = (x, y) => st.toScreen(x, y), rects = [];
        floors.forEach((fl, i) => realRooms(fl).forEach(r => { const b = stackBox(i, fl, r); const [x, y] = S(b[0], b[1]); rects.push([x, y, b[2] * st.k, b[3] * st.k]); }));
        shadow(g, rects, P, 12, 8);
        floors.forEach((fl, i) => shaftsOf(fl).forEach(r => {      // the shaft: its band on this floor + a connector over the gap to the floors above and below
          const b = stackBox(i, fl, r), up = i > 0 && !shaftsOf(floors[i - 1]).length, dn = i < floors.length - 1;
          const [x, y] = S(b[0], up ? bandY(i) - GAP : b[1]), [, ye] = S(0, dn ? bandY(i) + BAND + GAP : b[1] + b[3]); shaftBox(g, P, x, y, b[2] * st.k, ye - y);
        }));
        floors.forEach((fl, i) => {
          const e = extent(fl), [bx, by] = S(GX0, bandY(i)); const bw = (GX1 - GX0) * st.k, bh = BAND * st.k;
          g.fillStyle = P.dim; g.font = '700 11.5px ' + G.fontFamily(); g.textAlign = 'right'; g.fillText(fl.n, bx - 10, by + bh / 2 - 2);
          g.fillStyle = P.muted; g.font = '500 10.5px ' + G.fontFamily(); const sub = [lvlOn ? t('level') + ' ' + fl.level : '', fl.g != null ? fl.g + ' g' : ''].filter(Boolean).join(' · '); g.fillText(sub, bx - 10, by + bh / 2 + 13);
          const cw = Math.max(g.measureText(sub).width, (g.font = '700 11.5px ' + G.fontFamily(), g.measureText(fl.n).width)); occ.push([bx - 14 - cw, by + bh / 2 - 16, bx - 6, by + bh / 2 + 20]); g.textAlign = 'left';
          const toS = (x, y) => { const hs = BAND / Math.max(0.1, e[3] - e[1]); return S(x, bandY(i) + (y - e[1]) * hs); };
          const rs = realRooms(fl);
          for (const r of rs) { const b = stackBox(i, fl, r); const [x, y] = S(b[0], b[1]), w = b[2] * st.k, h = b[3] * st.k; roomBox(g, st, P, r, x, y, w, h, { size: 11 }); }
          boxes.push({ floor: fl, x: bx, y: by, w: bw, h: bh });
          if (fl.id === fid && floors.length > 1) { g.strokeStyle = P.accent; g.globalAlpha = 0.55; g.lineWidth = 1; g.setLineDash([2, 4]); g.strokeRect(bx - 6, by - 6, bw + 12, bh + 12); g.setLineDash([]); g.globalAlpha = 1; }
        });
        outsideLabels(g, st, P, lab, pend);
        lab.put(t('open_floor'), 14, st.h - 14, { at: 'c', color: P.muted, size: 11, gap: 0 });
      }

      // ---- ring: the ring seen from the front + the cut that shows gravity toward the axis ----
      const RING = { hub: 72, in0: 118, in1: 178, out0: 190, out1: 296 };
      function sectors(fl, r0, r1) {
        const rs = realRooms(fl).filter(r => !(r.cell && r.k === 'corridor')).sort((a, b) => a.x - b.x);
        const tot = rs.reduce((s, r) => s + r.w, 0) || 1; let a = -Math.PI / 2 + 0.05; const out = [];
        for (const r of rs) { const span = (Math.PI * 2 - 0.1) * r.w / tot; out.push({ r, a0: a, a1: a + span, r0, r1 }); a += span; }
        return out;
      }
      let ringSecs = [];
      function drawRing(g, st, P, lab) {
        boxes = []; ringSecs = []; const ringOut = [];
        const [ox, oy] = st.toScreen(0, 0), k = st.k;
        const fOut = floors.find(f => /out/.test(f.id)) || floors[floors.length - 1], fIn = floors.find(f => /_in|inner/.test(f.id)), fHub = floors.find(f => /hub/.test(f.id)) || floors[0];
        const sec = [];
        if (fOut) sec.push(...sectors(fOut, RING.out0, RING.out1));
        if (fIn && fIn !== fOut) sec.push(...sectors(fIn, RING.in0, RING.in1));
        // halo
        const gr = g.createRadialGradient(ox, oy, RING.hub * k, ox, oy, (RING.out1 + 34) * k); gr.addColorStop(0, 'rgba(0,0,0,0)'); gr.addColorStop(0.2, P.shadow); gr.addColorStop(1, 'rgba(0,0,0,0)');
        g.fillStyle = gr; g.beginPath(); g.arc(ox, oy, (RING.out1 + 34) * k, 0, 7); g.fill();
        for (const s of sec) {
          const pc = s.r.pc;
          g.beginPath(); g.arc(ox, oy, s.r1 * k, s.a0, s.a1); g.arc(ox, oy, s.r0 * k, s.a1, s.a0, true); g.closePath();
          g.fillStyle = pc ? P.accentSoft : P.room; g.fill(); g.strokeStyle = pc ? P.accent : P.wall; g.lineWidth = pc ? 2.6 : 1.4; g.stroke();
          if (s.r.born) { g.strokeStyle = P.born; g.setLineDash([6, 4]); g.lineWidth = 2; g.stroke(); g.setLineDash([]); }
          if (pick && pick.id === s.r.id) { g.strokeStyle = P.strong; g.lineWidth = 2.4; g.stroke(); }
          const am = (s.a0 + s.a1) / 2, rm = (s.r0 + s.r1) / 2 * k, lx = ox + Math.cos(am) * rm, ly = oy + Math.sin(am) * rm;
          const bold = !!pc, thick = (s.r1 - s.r0) * k, arc = (s.a1 - s.a0) * rm; let best = null;       // name inside the sector: along the arc, or along the radius; else outside
          for (const c of [{ L: arc * 0.9, H: thick, rot: am + Math.PI / 2 }, { L: thick * 0.86, H: arc, rot: am }]) {
            if (pc && c.rot === am) continue; const mx = Math.min(12, (c.H - 3) / 1.3); if (mx < 9) continue;
            g.font = fnt(mx, bold); const f = fitLabel(g, s.r.n, c.L, mx, bold); if (f && (!best || (best.f.cut && !f.cut) || (best.f.cut === f.cut && f.sz > best.f.sz + 0.1))) best = { f, rot: c.rot };
          }
          if (best) {
            let a = ((best.rot % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2); if (a > Math.PI / 2 && a < Math.PI * 1.5) a += Math.PI;
            g.save(); g.translate(lx, ly); g.rotate(a); g.font = fnt(best.f.sz, bold); g.fillStyle = pc ? P.accent : P.text; g.textAlign = 'center'; g.fillText(best.f.s, 0, best.f.sz * 0.35); g.restore(); g.textAlign = 'left';
          } else ringOut.push({ s, am, lx, ly });
          if (pc) { const px = ox + Math.cos(am) * s.r1 * k * 0.9, py = oy + Math.sin(am) * s.r1 * k * 0.9; g.fillStyle = P.you; g.beginPath(); g.arc(px, py, 4.5, 0, 7); g.fill(); g.font = '700 10.5px ' + G.fontFamily(); g.fillText(t('you'), px + 8, py + 4); }
          ringSecs.push(s);
        }
        // the hub
        g.beginPath(); g.arc(ox, oy, RING.hub * k, 0, 7); g.fillStyle = P.room; g.fill(); g.strokeStyle = P.wall; g.lineWidth = 1.6; g.stroke();
        g.fillStyle = P.text; g.textAlign = 'center'; g.font = '600 12px ' + G.fontFamily();
        const hubName = fHub ? fHub.n.replace(/\s*\(.*\)/, '') : ''; g.fillText(hubName, ox, oy - 2); g.fillStyle = P.muted; g.font = '500 10.5px ' + G.fontFamily(); g.fillText((fHub && fHub.g != null ? fHub.g : 0) + ' g', ox, oy + 13); g.textAlign = 'left';
        if (fHub) { const hr = realRooms(fHub).find(r => r.pc); if (hr) { g.strokeStyle = P.accent; g.lineWidth = 2.4; g.beginPath(); g.arc(ox, oy, RING.hub * k, 0, 7); g.stroke(); } }
        // lift spokes
        g.strokeStyle = P.road; g.lineWidth = 4; g.setLineDash([3, 3]);
        for (let i = 0; i < 4; i++) { const a = i * Math.PI / 2; g.beginPath(); g.moveTo(ox + Math.cos(a) * RING.hub * k, oy + Math.sin(a) * RING.hub * k); g.lineTo(ox + Math.cos(a) * RING.in0 * k, oy + Math.sin(a) * RING.in0 * k); g.stroke(); }
        g.setLineDash([]);
        // spin arrows
        g.fillStyle = P.accent;
        for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4 + 0.39, rr = (RING.out1 + 22) * k, x = ox + Math.cos(a) * rr, y = oy + Math.sin(a) * rr; g.save(); g.translate(x, y); g.rotate(a + Math.PI / 2); g.beginPath(); g.moveTo(0, -6); g.lineTo(4, 3); g.lineTo(-4, 3); g.closePath(); g.globalAlpha = 0.7; g.fill(); g.restore(); }
        g.globalAlpha = 1;
        // the cut: floors from the axis outward, gravity at each
        const cx0 = (RING.out1 + 86) * k + ox, cy0 = oy - 150 * k;
        g.fillStyle = P.accent; g.font = '700 12px ' + G.fontFamily(); g.fillText(t('ring') + ' · ' + t('gravity'), cx0, cy0 - 14);
        const cut = [fHub, fIn, fOut].filter((f, i, a) => f && a.indexOf(f) === i);
        cut.forEach((fl, i) => {
          const x = cx0 + 20 * k, y = cy0 + i * 86 * k, w = 220 * k, h = 66 * k;
          g.fillStyle = P.room; g.strokeStyle = P.wall; g.lineWidth = 1.4; g.beginPath(); g.roundRect ? g.roundRect(x, y, w, h, 8) : g.rect(x, y, w, h); g.fill(); g.stroke();
          const m = /^(.*?)\s*\((.*)\)\s*$/.exec(fl.n), main = m ? m[1] : fl.n, sub = m ? m[2] : '';
          g.fillStyle = P.text; g.font = '600 12px ' + G.fontFamily(); fitText(g, main, w - 76 * k, 12, true); g.fillText(main, x + 10, y + h / 2 - (sub ? 4 : -4));
          if (sub) { g.fillStyle = P.muted; fitText(g, sub, w - 76 * k, 10.5); g.fillText(sub, x + 10, y + h / 2 + 12); }
          g.font = '700 17px ' + G.fontFamily(); g.textAlign = 'right'; g.fillStyle = P.strong; g.fillText((fl.g != null ? fl.g : 0) + ' g', x + w - 10, y + h / 2 + 6); g.textAlign = 'left';
          boxes.push({ floor: fl, x, y, w, h, cut: true });
        });
        g.strokeStyle = P.accent; g.fillStyle = P.accent; g.lineWidth = 1.6; const ax = cx0 + 4 * k;
        g.beginPath(); g.moveTo(ax, cy0 + 4); g.lineTo(ax, cy0 + (cut.length * 86 - 20) * k); g.stroke(); g.beginPath(); const ay = cy0 + (cut.length * 86 - 20) * k; g.moveTo(ax - 5, ay - 8); g.lineTo(ax + 5, ay - 8); g.lineTo(ax, ay + 2); g.fill();
        // names that fit no sector: just outside the outer ring, joined by a thin line (collision-checked against the cut and each other)
        for (const q of ringOut) {
          g.font = fnt(10.5, false); const tw = g.measureText(q.s.r.n).width + 2; let done = false;
          for (const dr of [40, 56, 74]) for (const da of [0, 0.1, -0.1, 0.2, -0.2, 0.32, -0.32]) {
            const a = q.am + da, rr = (RING.out1 + dr) * k, ex = ox + Math.cos(a) * rr, ey = oy + Math.sin(a) * rr, right = Math.cos(a) >= 0;
            const b = [right ? ex : ex - tw, ey - 9, right ? ex + tw : ex, ey + 5];
            if (!lab.free(b) || boxes.some(c => c.cut && hit1(b, [c.x, c.y, c.x + c.w, c.y + c.h]))) continue;
            lab.boxes.push(b); g.strokeStyle = P.dim; g.lineWidth = 1; g.beginPath(); g.moveTo(q.lx, q.ly); g.lineTo(ex, ey); g.stroke(); g.fillStyle = P.dim; g.beginPath(); g.arc(q.lx, q.ly, 2, 0, 7); g.fill();
            g.textAlign = 'left'; g.lineJoin = 'round'; g.lineWidth = 3.2; g.strokeStyle = P.halo; g.strokeText(q.s.r.n, b[0] + 1, ey + 2); g.fillStyle = P.text; g.fillText(q.s.r.n, b[0] + 1, ey + 2); done = true; break;
          }
          if (done) continue;
        }
        lab.block(ox, oy, 4);
      }

      const obj = {
        bounds() {
          if (mode === 'ring') return [-RING.out1 - 50, -RING.out1 - 50, RING.out1 + 340, RING.out1 + 50];
          if (mode === 'stack') return [GX0 - (GX1 - GX0) * 0.3, -BAND * 0.25, GX1 + (GX1 - GX0) * 0.04, bandY(floors.length - 1) + BAND * 1.25];
          const fl = floors.find(f => f.id === fid) || floors[0]; const e = extent(fl), m = Math.max(2, (e[2] - e[0]) * 0.07);
          return [e[0] - m, e[1] - m, e[2] + m, e[3] + m];
        },
        minZoom: 0.7, maxZoom: 14,
        legend() {
          const bits = ['<span class="mg-key"><i class="mg-dot mg-you"></i>' + esc(t('you')) + '</span>'];
          if (d.recipe) bits.push('<span class="mg-key mg-fine">' + esc(t('hex_note')) + '</span>');
          if (d.gravity && d.gravity.mode === 'zero_g') bits.push('<span class="mg-key">' + esc(t('zero_g')) + '</span>');
          bits.push('<span class="mg-key"><i class="mg-dot mg-born"></i>' + esc(t('born')) + '</span>');
          return bits.join('');
        },
        intro() {
          const gv = d.gravity && d.gravity.g != null ? ' · ' + t('gravity') + ' ' + d.gravity.g + ' g' : '';
          let back = '';
          if (mode === 'top' && floors.length > 1 && d.view === 'side') back = ' <button type="button" class="mg-go mg-inline" data-act="stack">‹ ' + esc(t('side')) + '</button>';
          return '<div class="mg-note">' + esc(d.name) + (d.born ? ' · ' + esc(t('born')) : '') + gv + back + '</div>';
        },
        draw(g, st, P, lab) {
          if (mode === 'ring') drawRing(g, st, P, lab);
          else if (mode === 'stack') drawStack(g, st, P, lab);
          else drawTop(g, st, P, lab, floors.find(f => f.id === fid) || floors[0]);
        },
        hit(st, sx, sy) {
          if (mode === 'ring') {
            const [wx, wy] = st.toWorld(sx, sy), rad = Math.hypot(wx, wy); let ang = Math.atan2(wy, wx); if (ang < -Math.PI / 2 + 0.05) ang += Math.PI * 2;
            for (const s of ringSecs) if (rad >= s.r0 && rad <= s.r1 && ang >= s.a0 && ang <= s.a1) return { r: s.r };
            if (rad <= RING.hub) return { floor: floors.find(f => /hub/.test(f.id)) || floors[0], hubf: true };
            for (const b of boxes) if (b.cut && sx >= b.x && sx <= b.x + b.w && sy >= b.y && sy <= b.y + b.h) return { cutFloor: b.floor };
            return null;
          }
          for (const b of boxes) {
            if (sx < b.x || sx > b.x + b.w || sy < b.y || sy > b.y + b.h) continue;
            if (b.r) return { r: b.r };
          }
          if (mode === 'stack') for (const b of boxes) if (b.floor && sx >= b.x && sx <= b.x + b.w && sy >= b.y && sy <= b.y + b.h) return { floor: b.floor };
          return null;
        },
        tap(st, sx, sy, h) {
          if (!h) { pick = null; X.setInfo(obj.intro()); st.redraw(); return; }
          if (h.r) {
            const r = h.r; h.again = pick && pick.id === r.id; pick = r;
            const bits = [r.kt || r.k, Math.round(r.w * r.h) + ' m²']; if (r._f && r._f.g != null && d.gravity && d.gravity.mode !== 'planet_surface') bits.push(r._f.g + ' g');
            X.setInfo('<div class="mg-card"><b>' + esc(r.n) + (r.pc ? ' · ' + esc(t('here')) : '') + (r.born ? ' · ' + esc(t('born')) : '') + '</b><small>' + esc(bits.join(' · ')) + (r.ppl && r.ppl.length ? ' · ' + esc(r.ppl.map(p => p.n).join(', ')) : '') + '</small></div>');
            if (mode === 'stack') { if (fid === r._f.id && h.again) { mode = 'top'; st.fit(); X.setInfo(obj.intro()); return; } fid = r._f.id; }
            st.redraw(); return;
          }
          if (h.floor && mode === 'stack') { fid = h.floor.id; mode = 'top'; st.fit(); X.setInfo(obj.intro()); return; }
          st.redraw();
        },
        act(a) { if (a === 'stack') { mode = 'stack'; pick = null; stage.fit(); X.setInfo(obj.intro()); } }
      };
      return obj;
    }
  });
})();
