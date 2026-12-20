/* MAPGEN G6 · layer 4 · a town. L1: districts as faint coloured blocks, the wall, roads, river / sea, gates, the market; zoom in and a lane offers
   itself ("every house of this lane"). L3: one lane with every house and its number (odd on the north side, even on the south, back lots n/1);
   a dashed yellow frame = a place the story made up during play. A lot the PC has never entered is drawn but cannot be opened. */
(function () {
  'use strict';
  const G = window.PPMapGen, esc = G.esc, t = G.t;
  const DCOL = { market_core: '#ffd27a', noble_hill: '#c9a2ff', commoner: '#9fb6d4', slum: '#a8927e', artisan_quarter: '#f08a4b', tannery_row: '#c8642a', harbor_quarter: '#64b9ff',
    warehouse_row: '#5f8fc0', temple_precinct: '#f6e7a1', outside_wall: '#8a7c70', spaceport_quarter: '#5ee2e8', customs_zone: '#e6e08a', inns_row: '#ffb38a', docks: '#64b9ff',
    village_green: '#7fbf7f', farmstead: '#6f9f5f', cbd: '#b9a6ff', tower_stack: '#8fb6e8', residential_ring: '#9fb6d4', conservation_zone: '#7fbf7f', black_market: '#ff8f8f', warehouse: '#5f8fc0' };
  const FALL = ['#9fb6d4', '#b8a1e8', '#e8a98a', '#7fc4a8', '#d9c26f', '#8fb6e8'];
  const hex2rgb = h => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];

  G.register('town', {
    async load(id, opts) {
      opts = opts || {};
      return G.fetchJson(G.api({ layer: 'town', id, lane: opts.lane || '', view: G.state.view === 'author' ? 'author' : '' }), 60000);
    },
    make(stage, d, X) {
      const lane = d.lane || null;
      const R = d.radius;
      const dcol = {}; d.districts.forEach((q, i) => { dcol[q.k] = DCOL[q.k] || FALL[i % FALL.length]; });
      let pick = null, laneNear = null;
      // a lane opens on the whole lane (every house, small margin) - fit and the first view both use these bounds
      const bounds = lane ? (() => {
        const xs0 = Math.min(...lane.lots.map(l => l.x - l.w / 2)), xs1 = Math.max(...lane.lots.map(l => l.x + l.w / 2)), ys0 = Math.min(...lane.lots.map(l => l.y - l.d / 2)), ys1 = Math.max(...lane.lots.map(l => l.y + l.d / 2));
        const my = Math.max(4, (ys1 - ys0) * 0.14), mx = Math.max(4, (xs1 - xs0) * 0.03); return [xs0 - mx, ys0 - my, xs1 + mx, ys1 + my];
      })() : [-R * 1.18, -R * 1.18, R * 1.18, R * 1.18];

      // ---- CF5 · the cityform drawing (only when the payload carries `cf`): far = district / density colour + main roads; mid = block masses shaded by floors with an oblique
      // shadow + streets to lv2; near = every building (roof symbol, shadow by floors, slums as small mixed shacks) + all streets. The old drawing above is untouched for old towns.
      const CF = d.cf || null;
      const SH = [0.62, 0.35];                                       // shadow direction (east, south) per metre of height
      const RAMP = { dark: [[34, 48, 70], [143, 195, 255]], light: [[223, 230, 239], [77, 134, 214]], cream: [[232, 220, 192], [95, 134, 180]] };   // low floors -> many floors: ground toned -> blue
      const TINT = { dark: { slum: [118, 92, 78], warehouse: [92, 104, 120], mansion: [96, 128, 104] }, light: { slum: [176, 150, 124], warehouse: [160, 170, 184], mansion: [150, 190, 150] },
                     cream: { slum: [176, 146, 112], warehouse: [160, 160, 150], mansion: [150, 180, 134] } };
      const ROOF = {                                                 // base roof colours by type (modern / classical); several tones each, picked per building
        mod: { tower: ['#8aa6c8', '#9bb4cf', '#7f9bc0'], office: ['#a9bdd3', '#b4c2d1', '#9bb0c9'], shophouse: ['#d1ad8c', '#c99f7e', '#d8b89a'], townhouse: ['#c0735a', '#cb866a', '#b3654c'],
               detached: ['#cf8a6a', '#c27a5b', '#d79a7a', '#a39d6c'], mansion: ['#a8563f', '#b8644a', '#8e5240'], warehouse: ['#8f98a6', '#9aa3b0', '#818a98'],
               slum: ['#9c5f45', '#b07a52', '#7a8a8c', '#6f7f72', '#a49a8e', '#8a5a4a', '#b9b0a0', '#5f7a86'], landmark: ['#d6cfe4', '#cfd8e4', '#e0d8c8'] },
        cls: { tower: ['#9a958a'], office: ['#9a958a', '#8f8a80'], shophouse: ['#b86d52', '#8a929c', '#c47f5c', '#9b8e7c'], townhouse: ['#b4694c', '#8a929c', '#c0785a', '#c8b070', '#9d5a40'],
               detached: ['#c9a46a', '#b8955a', '#7f8791', '#bf8b5e', '#d4b97a'], mansion: ['#8e5a40', '#9d664a'], warehouse: ['#8d8578', '#9a9183'],
               slum: ['#8c6e50', '#7d6648', '#96795a', '#7a7468', '#8a6a52'], landmark: ['#cfc7b4', '#c3bba7'] }
      };
      const FH = { tower: 3.6, office: 3.6, shophouse: 3.2, townhouse: 3.1, detached: 3.0, mansion: 3.4, warehouse: 5.5, slum: 2.4, landmark: 4.5 };   // metres per floor
      const GROUP = { government: [0, '#4bc4ff'], religion: [1, '#9a8cff'], trade: [2, '#3fd0b0'], leisure: [3, '#ff8f9f'], industry: [4, '#7fa6d8'], military: [5, '#b6c2d4'], underground: [6, '#c26a6a'] };
      const hexRgb = h => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
      const mixRgb = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
      const rgbs = (c, a) => 'rgba(' + (c[0] | 0) + ',' + (c[1] | 0) + ',' + (c[2] | 0) + ',' + (a == null ? 1 : a) + ')';
      const shadeHex = (h, f) => { const c = hexRgb(h); return 'rgb(' + Math.min(255, c[0] * f | 0) + ',' + Math.min(255, c[1] * f | 0) + ',' + Math.min(255, c[2] * f | 0) + ')'; };
      const hash = n => { n = Math.imul(n ^ 61, 0x27d4eb2d) ^ (n >>> 15); n = Math.imul(n ^ (n >>> 13), 0x85ebca6b); return ((n ^ (n >>> 16)) >>> 0) / 4294967296; };
      const lotsBy = new Map(), lotQ = [], lotPend = new Set(); let lotBusy = false, cfStage = null, cfChips = [];
      let cfB = null, cfS = null, cfRail = null;
      if (CF) {                                                      // typed arrays + bounding boxes once
        const bbox = a => { let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9; for (let i = 0; i < a.length; i += 2) { if (a[i] < x0) x0 = a[i]; if (a[i] > x1) x1 = a[i]; if (a[i + 1] < y0) y0 = a[i + 1]; if (a[i + 1] > y1) y1 = a[i + 1]; } return [x0, y0, x1, y1]; };
        cfB = CF.bk.map((b, i) => { const p = Float32Array.from(b[3]), bb = bbox(p); let cx = 0, cy = 0; for (let j = 0; j < p.length; j += 2) { cx += p[j]; cy += p[j + 1]; } const n = p.length / 2;
          return { i, bt: CF.bt[b[0]], fl: b[1] / 10, lv: b[2] / 100, p, bb, cx: cx / n, cy: cy / n, dk: (d.blocks[i] || [])[4] }; });
        cfS = CF.st.map(s => { const p = Float32Array.from(s[2]); return { lv: s[0], k: s[1], p, bb: bbox(p) }; });
        cfRail = CF.rl.map(r => { const p = Float32Array.from(r); return { p, bb: bbox(p) }; });
      }
      const themeOf = P => P.bg.charAt(1) === '0' ? 'dark' : P.bg === '#f1e8d2' ? 'cream' : 'light';
      // block size decides too: a metropolis has blocks of hundreds of metres, a slab at mid zoom - once a block is wide on screen its buildings are drawn
      const medSide = !cfB ? 80 : (() => { const a = cfB.map(b => (b.bb[2] - b.bb[0] + b.bb[3] - b.bb[1]) / 2).sort((x, y) => x - y); return a.length ? a[a.length >> 1] : 80; })();
      const tierOf = st => { const k = st.k; return k >= 1.3 || k * medSide >= 90 ? 'near' : k >= (st.fitK || k) * 1.7 ? 'mid' : 'far'; };
      const floorRef = () => CF.era === 'classical' ? 8 : CF.era === 'industrial' ? 16 : 45;

      function polyPath(g, p, st, ox, oy) { const k = st.k, tx = st.tx + (ox || 0), ty = st.ty + (oy || 0); g.moveTo(p[0] * k + tx, p[1] * k + ty); for (let i = 2; i < p.length; i += 2) g.lineTo(p[i] * k + tx, p[i + 1] * k + ty); g.closePath(); }
      function polyIn(g, p, cx, cy, f, st, oy) { const k = st.k; g.moveTo((cx + (p[0] - cx) * f) * k + st.tx, (cy + (p[1] - cy) * f) * k + st.ty + oy); for (let i = 2; i < p.length; i += 2) g.lineTo((cx + (p[i] - cx) * f) * k + st.tx, (cy + (p[i + 1] - cy) * f) * k + st.ty + oy); g.closePath(); }
      const seen = (bb, st, m) => { const k = st.k; return !(bb[2] * k + st.tx < -m || bb[0] * k + st.tx > st.w + m || bb[3] * k + st.ty < -m || bb[1] * k + st.ty > st.h + m); };

      function cfRoads(g, st, P, tier, th) {
        const k = st.k, cas = th === 'dark' ? '#04070c' : th === 'cream' ? '#8b7d62' : '#8d9ab0';
        const fill = lv => th === 'dark' ? (tier === 'near' ? (lv <= 1 ? '#46597b' : lv === 2 ? '#3a4b69' : '#2f3f58') : (lv <= 1 ? '#7f9cc8' : lv === 2 ? '#5d7498' : '#475a78')) : th === 'cream' ? (lv <= 1 ? '#fffaf0' : '#f6efdc') : (lv <= 1 ? '#ffffff' : '#f4f7fb');
        const maxlv = tier === 'far' ? 1 : tier === 'mid' ? (k >= 0.8 ? 3 : 2) : 4;
        g.lineCap = 'round'; g.lineJoin = 'round';
        for (const r of cfRail) if (seen(r.bb, st, 20)) {                                   // the railway: a grey bed with sleepers
          g.strokeStyle = th === 'dark' ? '#8aa0c0' : '#6d7a8e'; g.lineWidth = Math.max(2, CF.rw * k); g.beginPath(); for (let i = 0; i < r.p.length; i += 2) { const x = r.p[i] * k + st.tx, y = r.p[i + 1] * k + st.ty; i ? g.lineTo(x, y) : g.moveTo(x, y); } g.stroke();
          g.strokeStyle = th === 'dark' ? '#0e1622' : '#ffffff'; g.lineWidth = Math.max(1, CF.rw * k * 0.5); g.setLineDash([Math.max(3, 4 * k * 3), Math.max(3, 4 * k * 3)]); g.stroke(); g.setLineDash([]);
        }
        for (const pass of [0, 1]) for (let lv = maxlv; lv >= 0; lv--) {                    // pass 0 = casings of every level, pass 1 = fills (so crossings merge)
          const wpx = Math.max(lv <= 1 ? 1.6 : 1, CF.w[lv] * k);
          for (const br of [false, true]) {
            g.beginPath(); let any = false;
            for (const s of cfS) { if (s.lv !== lv || (s.k === 3) !== br || !seen(s.bb, st, wpx + 4)) continue; any = true; for (let i = 0; i < s.p.length; i += 2) { const x = s.p[i] * k + st.tx, y = s.p[i + 1] * k + st.ty; i ? g.lineTo(x, y) : g.moveTo(x, y); } }
            if (!any) continue;
            if (pass === 0) { g.strokeStyle = br ? P.accent : cas; g.lineWidth = wpx + (tier === 'far' ? 1.4 : 2.2); } else { g.strokeStyle = br ? P.panel : fill(lv); g.lineWidth = wpx; }
            g.stroke();
          }
        }
      }

      function cfBlocks(g, st, P, tier, th, dark) {
        const k = st.k, rp = RAMP[th], ref = floorRef(), tint = TINT[th];
        if (tier === 'far') {                                        // a faint colour by district, deeper where the land is dear
          for (const b of cfB) {
            if (!seen(b.bb, st, 4)) continue;
            const c = hex2rgb(dcol[b.dk] || '#9fb6d4'); g.fillStyle = rgbs(c, (dark ? 0.2 : 0.3) + b.lv * (dark ? 0.4 : 0.42));
            g.beginPath(); polyPath(g, b.p, st); g.fill();
          }
          return;
        }
        const list = cfB.filter(b => seen(b.bb, st, 60));
        // shadows of the tall ones first, in one batched path (the union of every offset copy)
        g.fillStyle = dark ? 'rgba(0,0,0,.42)' : 'rgba(40,52,80,.22)'; g.beginPath(); let any = false;
        for (const b of list) { const h = b.fl * (FH[b.bt] || 3.2); if (h < 5) continue; const sx = Math.min(h * SH[0], 150) * k, sy = Math.min(h * SH[1], 90) * k; if (sx < 1.2) continue; any = true; for (const f of [0.17, 0.33, 0.5, 0.67, 0.83, 1]) polyPath(g, b.p, st, sx * f, sy * f); }
        if (any) g.fill();
        const near = tier === 'near';
        list.sort((a, b) => a.cy - b.cy);
        for (const b of list) {
          const t = Math.pow(Math.min(1, b.fl / ref), 0.72), base = mixRgb(rp[0], rp[1], t), col = tint[b.bt] ? mixRgb(base, tint[b.bt], b.bt === 'slum' ? 0.55 : 0.3) : base;
          if (near) {                                                // near: the block is only a ground patch; the buildings are drawn from the lots (below)
            g.fillStyle = rgbs(mixRgb(col, hexRgb(P.ground), 0.6), 0.9); g.beginPath(); polyPath(g, b.p, st); g.fill();
            continue;
          }
          const h = b.fl * (FH[b.bt] || 3.2), lift = Math.min(26, h * 0.3 * k), f = 0.9;              // a gap between blocks: the street shows round every mass
          g.fillStyle = rgbs(mixRgb(col, [0, 0, 0], dark ? 0.55 : 0.28)); g.beginPath(); polyIn(g, b.p, b.cx, b.cy, f, st, 0); g.fill();
          if (lift > 1) { g.strokeStyle = rgbs(mixRgb(col, [0, 0, 0], dark ? 0.55 : 0.28)); g.lineWidth = Math.max(1.4, lift * 0.9); g.beginPath(); polyIn(g, b.p, b.cx, b.cy, f, st, -lift * 0.5); g.stroke(); }
          g.fillStyle = rgbs(col); g.beginPath(); polyIn(g, b.p, b.cx, b.cy, f, st, -lift); g.fill();
          g.strokeStyle = dark ? 'rgba(170,205,255,.22)' : 'rgba(60,50,40,.30)'; g.lineWidth = 0.8; g.stroke();
          if (b.fl <= 5 && (b.bb[2] - b.bb[0]) * k > 26 && (b.bb[3] - b.bb[1]) * k > 26) {          // a low block has a courtyard: lighter, never one solid slab
            g.fillStyle = rgbs(mixRgb(col, hexRgb(P.ground), 0.55), 0.85); g.beginPath(); polyIn(g, b.p, b.cx, b.cy, f * 0.46, st, -lift); g.fill();
          }
        }
      }

      function cfLoad(st) {
        if (!d.cf.bid) return;
        const [wx, wy] = st.centerWorld(), need = cfB.filter(b => seen(b.bb, st, 0) && !lotsBy.has(d.cf.bid[b.i]) && !lotPend.has(d.cf.bid[b.i])).sort((a, b) => Math.hypot(a.cx - wx, a.cy - wy) - Math.hypot(b.cx - wx, b.cy - wy)).slice(0, 72);
        for (const b of need) { lotPend.add(d.cf.bid[b.i]); lotQ.push(d.cf.bid[b.i]); }
        if (!lotBusy && lotQ.length) cfPump();
      }
      async function cfPump() {
        lotBusy = true;
        while (lotQ.length) {
          const chunk = lotQ.splice(0, 24);
          try {
            const r = await G.fetchJson(G.api({ layer: 'town', id: d.id, lane: 'cf:' + chunk.join(','), view: G.state.view === 'author' ? 'author' : '' }), 120000);
            for (const id of chunk) lotsBy.set(id, (r.cf_lots && r.cf_lots[id]) || []);
          } catch (e) { for (const id of chunk) lotsBy.set(id, []); }
          for (const id of chunk) lotPend.delete(id);
          if (cfStage) cfStage.redraw();
        }
        lotBusy = false;
      }

      // convex hull of a footprint and the same footprint pushed by (sx, sy): the swept shadow of a prism
      function hullOf(px, sx, sy) {
        const P = []; for (let q = 0; q < px.length; q += 2) { P.push([px[q], px[q + 1]], [px[q] + sx, px[q + 1] + sy]); }
        P.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
        const cr = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]), lo = [], up = [];
        for (const p of P) { while (lo.length >= 2 && cr(lo[lo.length - 2], lo[lo.length - 1], p) <= 0) lo.pop(); lo.push(p); }
        for (let i = P.length - 1; i >= 0; i--) { const p = P[i]; while (up.length >= 2 && cr(up[up.length - 2], up[up.length - 1], p) <= 0) up.pop(); up.push(p); }
        return lo.slice(0, -1).concat(up.slice(0, -1));
      }
      function cfLots(g, st, P, th, dark) {
        const k = st.k, cls = CF.era === 'classical', pal = cls ? ROOF.cls : ROOF.mod, dim = dark ? 0.62 : 1, bl = [];
        for (const b of cfB) { const id = d.cf.bid[b.i], L = lotsBy.get(id); if (L && seen(b.bb, st, 120)) for (let j = 0; j < L.length; j++) bl.push([b, L[j], j]); }
        // the footprints with their pixel positions, tallest-last by footprint y so lower ones overpaint higher ones
        const items = [];
        for (const [b, l, j] of bl) {
          const f = l[3], n = f.length / 2; let cx = 0, cy = 0; for (let q = 0; q < f.length; q += 2) { cx += f[q]; cy += f[q + 1]; } cx /= n; cy /= n;
          const bt = CF.bt[l[0]], h = l[1] * (FH[bt] || 3.2), px = new Float32Array(f.length);
          let ok = false; for (let q = 0; q < f.length; q += 2) { px[q] = f[q] * k + st.tx; px[q + 1] = f[q + 1] * k + st.ty; if (px[q] > -150 && px[q] < st.w + 150 && px[q + 1] > -250 && px[q + 1] < st.h + 150) ok = true; }
          if (ok) items.push({ b, bt, fl: l[1], roof: CF.rf[l[2]], f, px, cx, cy, h, n, seed: (b.i * 131 + j * 17) | 0 });
        }
        items.sort((a, b) => a.cy - b.cy);
        g.fillStyle = dark ? 'rgba(0,0,0,.45)' : 'rgba(40,52,80,.26)'; g.beginPath(); let any = false;                         // shadows, one batched path
        for (const it of items) { if (it.h < 4.5 || it.n < 3) continue; const sx = Math.min(it.h * SH[0], 180) * k, sy = Math.min(it.h * SH[1], 110) * k; if (sx < 0.8 && sy < 0.8) continue; any = true; const hl = hullOf(it.px, sx, sy); g.moveTo(hl[0][0], hl[0][1]); for (let q = 1; q < hl.length; q++) g.lineTo(hl[q][0], hl[q][1]); g.closePath(); }
        if (any) g.fill();
        for (const it of items) {
          const p = it.px, n = it.n, tones = pal[it.bt] || pal.townhouse;
          let rc = tones[(it.bt === 'slum' ? it.seed : it.b.i * 5 + (it.seed & 3)) % tones.length]; rc = dim < 1 ? shadeHex(rc, dim) : rc;
          const rcHex = rc.charAt(0) === '#' ? rc : null, lift = Math.min(it.h * 0.3 * k, 150);
          const wpx = Math.hypot(p[2] - p[0], p[3] - p[1]);
          g.fillStyle = rc;
          if (n !== 4) { g.beginPath(); g.moveTo(p[0], p[1] - lift); for (let q = 2; q < p.length; q += 2) g.lineTo(p[q], p[q + 1] - lift); g.closePath(); g.fill(); continue; }
          if (wpx < 2.2 && Math.hypot(p[6] - p[0], p[7] - p[1]) < 2.2) { g.fillRect(p[0] - 1, p[1] - 1 - lift, 2.4, 2.4); continue; }
          const mid = (a, b) => [(p[a] + p[b]) / 2, (p[a + 1] + p[b + 1]) / 2];
          if (lift > 1.2) {                                          // walls: the two sides that face the viewer (south), darker on the shadowed one
            const cxm = (p[0] + p[2] + p[4] + p[6]) / 4, cym = (p[1] + p[3] + p[5] + p[7]) / 4;
            for (let q = 0; q < 4; q++) {
              const q2 = (q + 1) % 4, mx = (p[q * 2] + p[q2 * 2]) / 2 - cxm, my = (p[q * 2 + 1] + p[q2 * 2 + 1]) / 2 - cym;
              if (my <= 0.25) continue;
              const base = rcHex ? shadeHex(rcHex, mx > 0 ? 0.74 : 0.58) : rc;
              g.fillStyle = base; g.beginPath(); g.moveTo(p[q * 2], p[q * 2 + 1]); g.lineTo(p[q2 * 2], p[q2 * 2 + 1]); g.lineTo(p[q2 * 2], p[q2 * 2 + 1] - lift); g.lineTo(p[q * 2], p[q * 2 + 1] - lift); g.closePath(); g.fill();
            }
          }
          const T = [[p[0], p[1] - lift], [p[2], p[3] - lift], [p[4], p[5] - lift], [p[6], p[7] - lift]];
          g.beginPath(); g.moveTo(T[0][0], T[0][1]); for (let q = 1; q < 4; q++) g.lineTo(T[q][0], T[q][1]); g.closePath(); g.fillStyle = rc; g.fill();
          const big = wpx > 5, l1 = wpx, l2 = Math.hypot(p[6] - p[0], p[7] - p[1]), edge = rcHex ? shadeHex(rcHex, 0.66) : 'rgba(0,0,0,.4)';
          if (it.roof === 'gable' && big) {                          // gable: ridge line + two tones
            const along = l1 >= l2, A = along ? [(T[0][0] + T[3][0]) / 2, (T[0][1] + T[3][1]) / 2] : [(T[0][0] + T[1][0]) / 2, (T[0][1] + T[1][1]) / 2], B = along ? [(T[1][0] + T[2][0]) / 2, (T[1][1] + T[2][1]) / 2] : [(T[3][0] + T[2][0]) / 2, (T[3][1] + T[2][1]) / 2];
            g.fillStyle = rcHex ? shadeHex(rcHex, 0.86) : rc; g.beginPath(); g.moveTo(T[0][0], T[0][1]); g.lineTo(along ? T[1][0] : T[3][0], along ? T[1][1] : T[3][1]); g.lineTo(B[0], B[1]); g.lineTo(A[0], A[1]); g.closePath(); g.fill();
            g.strokeStyle = rcHex ? shadeHex(rcHex, 1.25) : edge; g.lineWidth = Math.max(0.8, k * 0.5); g.beginPath(); g.moveTo(A[0], A[1]); g.lineTo(B[0], B[1]); g.stroke();
          } else if (it.roof === 'sawtooth' && big) {                // sawtooth: parallel ridges
            g.save(); g.beginPath(); g.moveTo(T[0][0], T[0][1]); for (let q = 1; q < 4; q++) g.lineTo(T[q][0], T[q][1]); g.closePath(); g.clip();
            g.strokeStyle = edge; g.lineWidth = Math.max(0.9, k * 0.9); const along = l1 < l2, ns = Math.max(3, ((along ? l2 : l1) / Math.max(k * 5.5, 3.5)) | 0); g.beginPath();
            for (let q = 1; q < ns; q++) { const u = q / ns; if (along) { g.moveTo(T[0][0] + (T[3][0] - T[0][0]) * u, T[0][1] + (T[3][1] - T[0][1]) * u); g.lineTo(T[1][0] + (T[2][0] - T[1][0]) * u, T[1][1] + (T[2][1] - T[1][1]) * u); } else { g.moveTo(T[0][0] + (T[1][0] - T[0][0]) * u, T[0][1] + (T[1][1] - T[0][1]) * u); g.lineTo(T[3][0] + (T[2][0] - T[3][0]) * u, T[3][1] + (T[2][1] - T[3][1]) * u); } }
            g.stroke(); g.restore();
          } else if (it.roof === 'tin') {                            // corrugated tin: a lighter patch in a mixed tone
            if (wpx > 4) { const c2 = [(T[0][0] + T[2][0]) / 2, (T[0][1] + T[2][1]) / 2]; g.fillStyle = rcHex ? shadeHex(rcHex, 1.12 - hash(it.seed) * 0.25) : rc; g.beginPath(); for (let q = 0; q < 4; q++) { const x = (T[q][0] + c2[0]) / 2, y = (T[q][1] + c2[1]) / 2; q ? g.lineTo(x, y) : g.moveTo(x, y); } g.closePath(); g.fill(); }
            g.strokeStyle = 'rgba(40,30,25,.45)'; g.lineWidth = 0.7; g.beginPath(); g.moveTo(T[0][0], T[0][1]); for (let q = 1; q < 4; q++) g.lineTo(T[q][0], T[q][1]); g.closePath(); g.stroke();
          } else if (it.roof === 'flat' && (it.bt === 'tower' || it.bt === 'office') && wpx > 7) {   // flat roof with a plant box
            const c2 = [(T[0][0] + T[2][0]) / 2, (T[0][1] + T[2][1]) / 2]; g.fillStyle = rcHex ? shadeHex(rcHex, 1.14) : rc; g.beginPath(); for (let q = 0; q < 4; q++) { const x = (T[q][0] + c2[0]) / 2, y = (T[q][1] + c2[1]) / 2; q ? g.lineTo(x, y) : g.moveTo(x, y); } g.closePath(); g.fill();
            g.strokeStyle = edge; g.lineWidth = Math.max(0.7, k * 0.45); g.beginPath(); g.moveTo(T[0][0], T[0][1]); for (let q = 1; q < 4; q++) g.lineTo(T[q][0], T[q][1]); g.closePath(); g.stroke();
          } else { g.strokeStyle = edge; g.lineWidth = Math.max(0.6, k * 0.35); g.beginPath(); g.moveTo(T[0][0], T[0][1]); for (let q = 1; q < 4; q++) g.lineTo(T[q][0], T[q][1]); g.closePath(); g.stroke(); }
        }
      }

      // a marker (shape by kind, colour by group) - drawn only when its box is free, and written into the labeler so no text lands on it
      function chip(g, lab, P, x, y, shape, col, r, name) {
        const b = [x - r - 1, y - r - 1, x + r + 1, y + r + 1]; if (!lab.free(b)) return false;
        lab.boxes.push(b); g.fillStyle = col; g.strokeStyle = P.bg; g.lineWidth = 1.6; g.beginPath();
        if (shape === 'sq') g.rect(x - r, y - r, 2 * r, 2 * r); else if (shape === 'dia') { g.moveTo(x, y - r * 1.25); g.lineTo(x + r * 1.25, y); g.lineTo(x, y + r * 1.25); g.lineTo(x - r * 1.25, y); g.closePath(); }
        else if (shape === 'tri') { g.moveTo(x, y - r * 1.2); g.lineTo(x + r * 1.1, y + r * 0.9); g.lineTo(x - r * 1.1, y + r * 0.9); g.closePath(); }
        else if (shape === 'hex') { for (let q = 0; q < 6; q++) { const a = q * Math.PI / 3; q ? g.lineTo(x + Math.cos(a) * r * 1.1, y + Math.sin(a) * r * 1.1) : g.moveTo(x + Math.cos(a) * r * 1.1, y + Math.sin(a) * r * 1.1); } g.closePath(); }
        else if (shape === 'shield') { g.moveTo(x - r, y - r); g.lineTo(x + r, y - r); g.lineTo(x + r, y); g.lineTo(x, y + r * 1.2); g.lineTo(x - r, y); g.closePath(); }
        else g.arc(x, y, r, 0, 7);
        g.fill(); g.stroke();
        return true;
      }
      const NODE = { spaceport: ['tri', 3], rail_station: ['sq', 3], maglev_station: ['sq', 3], harbour: ['dia', 3], ferry: ['dia', 2], space_elevator: ['tri', 3], flyer_pad: ['tri', 1], tram_stop: ['circ', 1], bus_stop: ['circ', 0], pod_stop: ['circ', 0] };   // [shape, rank: 3 = shown at every zoom]
      const SHAPE = { government: 'sq', religion: 'tri', trade: 'dia', leisure: 'circ', industry: 'hex', military: 'shield', underground: 'sq' };

      function cfMarks(g, st, P, lab, tier, th) {
        cfChips = [];
        const k = st.k, near = tier === 'near', nodeCol = th === 'dark' ? '#4bc4ff' : P.accent;
        const mk = (x, y, shape, col, r, name, rank, text) => {
          const [sx, sy] = st.toScreen(x, y); if (sx < -20 || sy < -20 || sx > st.w + 20 || sy > st.h + 20) return;
          if (!chip(g, lab, P, sx, sy, shape, col, r, name)) return;
          cfChips.push({ x: sx, y: sy, r: r + 4, name, rank });
          if (text) lab.put(name, sx + r, sy, { size: 11, color: P.text, gap: 2 });
        };
        for (const n of CF.nd) {                                     // transport nodes: the big ones at every zoom, stops only near
          const sp = NODE[n[0]] || ['circ', 1]; if (tier === 'far' && sp[1] < 3) continue; if (tier === 'mid' && sp[1] < 1) continue; if (!near && sp[1] < 2 && k < 0.8) continue;
          mk(n[1], n[2], sp[0], nodeCol, sp[1] >= 3 ? 6 : 4.2, n[3], 9, sp[1] >= 2 && tier !== 'far');
        }
        if (tier === 'far') return;
        const lb = CF.lb.slice().sort((a, b) => (GROUP[a[1]] ? GROUP[a[1]][0] : 9) - (GROUP[b[1]] ? GROUP[b[1]][0] : 9)), cap = near ? 140 : 40; let n = 0;
        for (const l of lb) {
          if (n >= cap) break; const gr = GROUP[l[1]] || [9, '#9fb6d4'];
          const [sx, sy] = st.toScreen(l[2], l[3]); if (sx < 0 || sy < 0 || sx > st.w || sy > st.h) continue;
          const col = th === 'dark' ? gr[1] : shadeHex(gr[1], 0.78);
          const before = lab.boxes.length; mk(l[2], l[3], SHAPE[l[1]] || 'circ', col, near ? 4.6 : 3.8, l[4], 5, near || (tier === 'mid' && n < 14));
          if (lab.boxes.length > before) n++;
        }
      }

      function drawCF(g, st, P, lab, S) {
        cfStage = st; const tier = tierOf(st), th = themeOf(P), dark = th === 'dark';
        // the land inside the limit, a little lighter than the page
        g.fillStyle = dark ? '#101a29' : P.ground; g.beginPath(); d.limit.forEach((p, i) => { const [x, y] = S(p[0], p[1]); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.closePath(); g.fill();
        if (tier === 'mid') { cfRoads(g, st, P, tier, th); cfBlocks(g, st, P, tier, th, dark); }       // masses stand ON the streets
        else { cfBlocks(g, st, P, tier, th, dark); cfRoads(g, st, P, tier, th); if (tier === 'near') { cfLoad(st); cfLots(g, st, P, th, dark); } }
        return tier;
      }

      function drawL1(g, st, P, lab) {
        const k = st.k, kf = k / (st.fitK || k), S = (x, y) => st.toScreen(x, y);
        const dark = P.bg.charAt(1) === '0';
        // fields round the wall (a faint deterministic scatter)
        g.fillStyle = P.fields; g.globalAlpha = 0.55;
        let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
        for (let i = 0; i < 34; i++) { const a = rnd() * 6.283, rad = R * (1.14 + rnd() * 0.4), w = R * (0.14 + rnd() * 0.12), h = R * (0.08 + rnd() * 0.08); const [sx, sy] = S(Math.cos(a) * rad, Math.sin(a) * rad); g.fillRect(sx - w * k / 2, sy - h * k / 2, w * k, h * k); }
        g.globalAlpha = 1;
        // sea / river / canals
        if (d.sea && d.flow) {
          const fl = d.flow, pr = [-fl[1], fl[0]], sd = d.sea.s, pts = [];
          for (let i = -30; i <= 30; i++) pts.push([pr[0] * (i / 30 * 2.4 * R) + fl[0] * sd, pr[1] * (i / 30 * 2.4 * R) + fl[1] * sd]);
          pts.push([pr[0] * 2.4 * R + fl[0] * 3.4 * R, pr[1] * 2.4 * R + fl[1] * 3.4 * R], [-pr[0] * 2.4 * R + fl[0] * 3.4 * R, -pr[1] * 2.4 * R + fl[1] * 3.4 * R]);
          g.fillStyle = P.water; g.beginPath(); pts.forEach((p, i) => { const [x, y] = S(p[0], p[1]); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.closePath(); g.fill();
        }
        if (d.river) {
          const pts = d.river.pts, hw = d.river.hw, L = [], Rr = [];
          for (let i = 0; i < pts.length; i++) {
            const a = pts[Math.max(i - 1, 0)], b = pts[Math.min(i + 1, pts.length - 1)], tx = b[0] - a[0], ty = b[1] - a[1], n = Math.hypot(tx, ty) || 1, nx = -ty / n, ny = tx / n, w = hw[i] || hw[0] || 10;
            L.push(S(pts[i][0] + nx * w, pts[i][1] + ny * w)); Rr.push(S(pts[i][0] - nx * w, pts[i][1] - ny * w));
          }
          g.fillStyle = P.water; g.beginPath(); L.concat(Rr.reverse()).forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath(); g.fill();
        }
        g.strokeStyle = P.water; g.lineWidth = Math.max(2, 36 * k); for (const c of d.canals || []) { g.beginPath(); c.forEach((p, i) => { const [x, y] = S(p[0], p[1]); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.stroke(); }
        // spaceport pad
        if (d.spaceport && d.spaceport.w) { const [sx, sy] = S(d.spaceport.x - d.spaceport.w / 2, d.spaceport.y - d.spaceport.h / 2); g.strokeStyle = P.accent; g.lineWidth = 1.2; g.setLineDash([6, 4]); g.strokeRect(sx, sy, d.spaceport.w * k, d.spaceport.h * k); g.setLineDash([]); }
        let tier = null;
        if (CF) tier = drawCF(g, st, P, lab, S);
        else {
          // blocks, faint colour by district
          for (const b of d.blocks) {
            const c = hex2rgb(dcol[b[4]] || '#9fb6d4'), [sx, sy] = S(b[0] - b[2] / 2, b[1] - b[3] / 2), w = b[2] * k, h = b[3] * k;
            if (sx > st.w || sy > st.h || sx + w < 0 || sy + h < 0) continue;
            g.fillStyle = 'rgba(' + c.join(',') + ',' + (dark ? 0.26 : 0.38) + ')'; g.strokeStyle = 'rgba(' + c.join(',') + ',' + (dark ? 0.6 : 0.75) + ')'; g.lineWidth = 1;
            g.beginPath(); g.roundRect ? g.roundRect(sx, sy, w, h, Math.min(3, w / 4)) : g.rect(sx, sy, w, h); g.fill(); g.stroke();
          }
          // roads
          g.lineJoin = 'round'; g.strokeStyle = P.road; g.lineCap = 'round';
          for (const r of d.roads) { g.lineWidth = Math.max(1.6, (r.k === 'main' ? 70 : 38) * k); g.globalAlpha = 0.85; g.beginPath(); r.p.forEach((p, i) => { const [x, y] = S(p[0], p[1]); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.stroke(); }
          g.globalAlpha = 1;
        }
        // the wall (limit)
        g.strokeStyle = d.wall_kind !== 'none' ? (CF ? { dark: '#a9bedb', cream: '#7a6f58', light: '#5f7392' }[themeOf(P)] : '#d6be8c') : P.dim; g.lineWidth = d.wall_kind !== 'none' ? Math.max(2.5, (CF ? 14 : 110) * k) : 1.2; if (d.wall_kind === 'none') g.setLineDash([4, 6]);
        g.beginPath(); d.limit.forEach((p, i) => { const [x, y] = S(p[0], p[1]); i ? g.lineTo(x, y) : g.moveTo(x, y); }); g.closePath(); g.stroke(); g.setLineDash([]);
        for (const b of d.bridges) { const [sx, sy] = S(b.x, b.y); g.fillStyle = P.road; g.fillRect(sx - 7, sy - 3, 14, 6); }
        for (const q of d.gates) { const [sx, sy] = S(q.x, q.y); g.fillStyle = P.bg; g.strokeStyle = '#d6be8c'; g.lineWidth = 2; g.beginPath(); g.arc(sx, sy, 4.5, 0, 7); g.fill(); g.stroke(); lab.block(sx, sy, 6); }
        { const [sx, sy] = S(d.market[0], d.market[1]); g.strokeStyle = P.strong; g.lineWidth = 1.5; g.strokeRect(sx - 7, sy - 7, 14, 14); lab.block(sx, sy, 9); }
        // the PC's place and born-during-play plots
        if (d.here_in) { const q = d.districts.find(x => x.pid === d.here_in); if (q) { const [sx, sy] = S(q.c[0], q.c[1]); g.strokeStyle = P.you; g.lineWidth = 2.4; g.beginPath(); g.arc(sx, sy, 13, 0, 7); g.stroke(); lab.block(sx, sy, 14); } }
        // district names, biggest first
        for (const q of d.districts.slice().sort((a, b) => (b.area || 0) - (a.area || 0) || b.pop - a.pop)) {
          if (tier === 'near') break;                                                         // cityform near zoom: the buildings speak, not the district names
          const [sx, sy] = S(q.c[0], q.c[1]); if (sx < 0 || sy < 0 || sx > st.w || sy > st.h) continue;
          for (const [dx, dy] of [[0, 0], [0, -16], [0, 16], [0, -32], [0, 32], [-70, 0], [70, 0], [-70, -16], [70, 16], [-70, 16], [70, -16]]) if (lab.put(q.n, sx + dx, sy + dy, { at: 'c', bold: true, size: 12, color: P.strong, gap: 0 })) break;   // a collision tries other spots, else hides (re-checked every zoom)
        }
        if (CF) cfMarks(g, st, P, lab, tier, themeOf(P));
        // a lane offers itself when zoomed in
        laneNear = null;
        if (kf >= 2.4) {
          const [wx, wy] = st.centerWorld(); let bd = 1e18;
          for (const l of d.lanes) { if (wx >= l.b[0] && wx <= l.b[2] && wy >= l.b[1] && wy <= l.b[3]) { const dd = Math.hypot(l.x - wx, l.y - wy); if (dd < bd) { bd = dd; laneNear = l; } } }
          if (!laneNear) for (const l of d.lanes) { const dd = Math.hypot(l.x - wx, l.y - wy); if (dd < bd && dd * k < 220) { bd = dd; laneNear = l; } }
          if (laneNear) {
            const [x0, y0] = S(laneNear.b[0], laneNear.b[1]), [x1, y1] = S(laneNear.b[2], laneNear.b[3]);
            g.strokeStyle = P.accent; g.lineWidth = 1.8; g.setLineDash([7, 4]); g.strokeRect(x0, y0, x1 - x0, y1 - y0); g.setLineDash([]);
            const txt = t('lane') + ' · ' + laneNear.n + ' ' + t('houses'); g.font = '600 12px ' + G.fontFamily(); const w = g.measureText(txt).width + 26;
            const px = Math.min(Math.max((x0 + x1) / 2 - w / 2, 6), st.w - w - 6), py = Math.min(Math.max(y1 + 8, 6), st.h - 30);
            g.fillStyle = P.panel; g.strokeStyle = P.accent; g.beginPath(); g.roundRect ? g.roundRect(px, py, w, 24, 12) : g.rect(px, py, w, 24); g.fill(); g.stroke();
            g.fillStyle = P.strong; g.fillText(txt + ' ↓', px + 13, py + 16);
            laneNear._pill = [px, py, w, 24];
          }
        } else if (kf >= 1.2) { lab.put(t('tap_lane'), 14, st.h - 14, { at: 'c', color: P.muted, size: 11, gap: 0 }); }
        else lab.put(t('zoom_for_numbers'), 14, st.h - 14, { at: 'c', color: P.muted, size: 11, gap: 0 });
      }

      function drawL3(g, st, P, lab) {
        const k = st.k, S = (x, y) => st.toScreen(x, y);
        const north = lane.lots.filter(l => l.side === 'N' && !l.back), south = lane.lots.filter(l => l.side === 'S' && !l.back);
        const ntop = north.length ? Math.max(...north.map(l => l.y + l.d / 2)) : 0, sbot = south.length ? Math.min(...south.map(l => l.y - l.d / 2)) : ntop + 5;
        const xs0 = Math.min(...lane.lots.map(l => l.x - l.w / 2)) - 4, xs1 = Math.max(...lane.lots.map(l => l.x + l.w / 2)) + 4;
        g.fillStyle = P.road; g.globalAlpha = 0.5; const [bx0, by0] = S(xs0, ntop), [bx1, by1] = S(xs1, sbot); g.fillRect(bx0, by0, bx1 - bx0, by1 - by0); g.globalAlpha = 1;
        g.fillStyle = P.strong; g.font = '600 12px ' + G.fontFamily(); g.fillText(lane.name, Math.max(8, bx0 + 8), (by0 + by1) / 2 + 4);
        for (const l of lane.lots) {
          const [x0, y0] = S(l.x - l.w / 2, l.y - l.d / 2), w = l.w * k, h = l.d * k;
          if (x0 > st.w || y0 > st.h || x0 + w < 0 || y0 + h < 0) continue;
          l._r = [x0, y0, w, h];
          if (l.back) { g.strokeStyle = P.dim; g.lineWidth = 1; g.strokeRect(x0 + 1, y0, w - 2, h); }
          else {
            g.fillStyle = P.room; g.strokeStyle = P.wall; g.lineWidth = l.real ? 1.5 : 1; g.globalAlpha = l.real ? 1 : 0.8; g.fillRect(x0, y0, w, h); g.strokeRect(x0, y0, w, h); g.globalAlpha = 1;
            const dx = x0 + w / 2; g.fillStyle = P.muted; if (l.side === 'N') g.fillRect(dx - 3, y0 + h - 2, 6, 3); else g.fillRect(dx - 3, y0 - 1, 6, 3);
          }
          if (l.born) { g.strokeStyle = P.born; g.lineWidth = 2; g.setLineDash([6, 4]); g.strokeRect(x0 + 2, y0 + 2, w - 4, h - 4); g.setLineDash([]); }
          if (l.here) { g.strokeStyle = P.you; g.lineWidth = 2.5; g.strokeRect(x0 - 2, y0 - 2, w + 4, h + 4); }
          if (pick === l) { g.strokeStyle = P.accent; g.lineWidth = 2.4; g.strokeRect(x0 - 1, y0 - 1, w + 2, h + 2); }
          g.font = (l.real ? '700 ' : '500 ') + '13px ' + G.fontFamily(); const tw = g.measureText(l.no).width;
          g.fillStyle = l.real ? P.strong : P.muted; g.textAlign = 'center';
          if (tw + 6 <= w) g.fillText(l.no, x0 + w / 2, y0 + h / 2 + 4);
          else if (w > 13 && h > tw + 6) { g.save(); g.translate(x0 + w / 2 + 4, y0 + h / 2); g.rotate(-Math.PI / 2); g.fillText(l.no, 0, 0); g.restore(); }
          g.textAlign = 'left';
        }
      }
      const obj = {
        cfIdle: () => !lotBusy && !lotQ.length,
        cfTier: st => CF ? tierOf(st) : null,
        bounds: () => bounds, minZoom: lane ? 0.8 : 0.7, maxZoom: lane ? 30 : 40,
        legend() {
          if (lane) return '<span class="mg-key"><i class="mg-dot mg-born"></i>' + esc(t('born')) + '</span><span class="mg-key mg-fine">' + esc(lane.name) + '</span>';
          const seen = {}; return d.districts.filter(q => !seen[q.k] && (seen[q.k] = 1)).map(q => '<span class="mg-key"><i class="mg-dot" style="background:' + dcol[q.k] + '"></i>' + esc(q.th) + '</span>').join('') + '<span class="mg-key"><i class="mg-dot mg-fields"></i>' + esc(t('fields')) + '</span>';
        },
        intro() {
          if (lane) return '<div class="mg-note">' + esc(d.name) + ' › ' + esc(lane.name) + ' · ' + lane.lots.filter(l => !l.back).length + ' ' + esc(t('houses')) + ' <button type="button" class="mg-go mg-inline" data-open="town" data-id="' + esc(d.id) + '">‹ ' + esc(t('back')) + '</button></div>';
          return '<div class="mg-note">' + esc(d.name) + ' · ' + esc(d.template_th) + ' · ' + esc(t('pop')) + ' ' + d.pop.toLocaleString() + '</div>';
        },
        draw(g, st, P, lab) { lane ? drawL3(g, st, P, lab) : drawL1(g, st, P, lab); },
        hit(st, sx, sy) {
          if (lane) { for (const l of lane.lots) { const r = l._r; if (r && sx >= r[0] && sx <= r[0] + r[2] && sy >= r[1] && sy <= r[1] + r[3] && !l.back) return l; } return null; }
          if (CF) for (const c of cfChips) if (Math.hypot(sx - c.x, sy - c.y) <= c.r) return { chip: c };
          if (laneNear && laneNear._pill) { const p = laneNear._pill; if (sx >= p[0] && sx <= p[0] + p[2] && sy >= p[1] && sy <= p[1] + p[3]) return { lane: laneNear }; }
          const [wx, wy] = st.toWorld(sx, sy);
          for (const l of d.lanes) if (wx >= l.b[0] && wx <= l.b[2] && wy >= l.b[1] && wy <= l.b[3]) return { lane: l, soft: true };
          return null;
        },
        tap(st, sx, sy, h) {
          if (lane) {
            if (!h) { pick = null; X.setInfo(obj.intro()); st.redraw(); return; }
            pick = h; const bits = [h.addr, h.k, t('people') + ' ' + h.occ];
            X.setInfo('<div class="mg-card"><b>' + esc(t('houseno') + h.no) + (h.here ? ' · ' + esc(t('here')) : '') + (h.born ? ' · ' + esc(t('born')) : '') + '</b><small>' + esc(bits.join(' · ')) + '</small>' +
              (h.real ? '<button type="button" class="mg-go" data-open="dwelling" data-id="' + esc(h.id) + '">' + esc(t('enter')) + ' ›</button>' : '<small class="mg-fine">' + esc(t('unknown')) + '</small>') + '</div>');
            st.redraw(); return;
          }
          if (!h) { pick = null; X.setInfo(obj.intro()); st.redraw(); return; }
          if (h.chip) { X.setInfo('<div class="mg-card"><b>' + esc(h.chip.name) + '</b><small>' + esc(d.name) + '</small></div>'); return; }
          const l = h.lane; pick = l;
          X.setInfo('<div class="mg-card"><b>' + esc(t('lane')) + ' · ' + l.n + ' ' + esc(t('houses')) + '</b><small>' + esc(d.name) + '</small><button type="button" class="mg-go" data-open="town" data-id="' + esc(d.id) + '" data-lane="' + esc(l.id) + '">' + esc(t('enter')) + ' ›</button></div>');
          st.redraw();
          if (h.lane && !h.soft) X.open('town', d.id, { lane: l.id });
        }
      };
      return obj;
    }
  });
})();
