/* MAPGEN G6 · layer 2 · a star system at the game day: the star, the habitable zone, the frost line, the safe jump edge, planets on their orbits
   (positions from the server's Kepler solve for this day), belts, and the fly-in line from where a ship emerges. Radii are drawn on a square-root scale
   (inner worlds would otherwise sit on top of the star). A hand-made system has no true orbits: its worlds sit on evenly spaced rings and say so. */
(function () {
  'use strict';
  const G = window.PPMapGen, esc = G.esc, t = G.t;
  const KIND_COL = { rocky: '#c9a77e', lava: '#e0743c', ice: '#a8d4f2', gas_giant: '#e3b273', ice_giant: '#86c4e8', ocean: '#4f93d8', desert: '#d9b56a', super_earth: '#9fc08e', earthlike: '#6fbf7e',
    dwarf: '#b7b0a6', airless: '#a9a39b', hot_jupiter: '#e89a5a' };
  const KIND_TH = { rocky: 'หิน', lava: 'ลาวา', ice: 'น้ำแข็ง', gas_giant: 'แก๊สยักษ์', ice_giant: 'น้ำแข็งยักษ์', ocean: 'มหาสมุทร', desert: 'ทะเลทราย', super_earth: 'ซูเปอร์เอิร์ธ', earthlike: 'คล้ายโลก' };
  const R_MAX = 250;

  G.register('system', {
    async load(id) { return G.fetchJson(G.api({ layer: 'system', id, view: G.state.view === 'author' ? 'author' : '' }), 20000); },
    make(stage, d, X) {
      let pick = null;
      const edge = Math.max(d.edge_au || 1, 0.5);
      const rr = au => R_MAX * Math.sqrt(Math.max(0, au) / edge);
      const pos = (x, y) => { const a = Math.hypot(x, y) || 1; const r = rr(a); return [x / a * r, y / a * r]; };
      const bodies = d.bodies || [];
      const obj = {
        bounds: () => [-R_MAX - 34, -R_MAX - 34, R_MAX + 34, R_MAX + 34],
        minZoom: 0.8, maxZoom: 14,
        legend() {
          return d.hand ? '<span class="mg-key">' + esc(t('hand')) + '</span>' :
            '<span class="mg-key"><i class="mg-dot mg-hab"></i>' + esc(t('hab')) + '</span><span class="mg-key">' + esc(t('frost')) + ' = ' + '- - -</span><span class="mg-key">' + esc(t('edge')) +
            '</span><span class="mg-key">' + esc(t('flyin')) + ' = ···</span>';
        },
        intro() {
          if (!d.detail) return '<div class="mg-note">' + esc(t('no_sys')) + '</div>';
          return '<div class="mg-note">' + esc(d.name) + ' · ' + esc(d.star.th || '') + (d.stage_th ? ' · ' + esc(d.stage_th) : '') + ' · ' + esc(t('day')) + ' ' + Math.floor(d.day) + '</div>';
        },
        draw(g, st, P, lab) {
          const k = st.k, [ox, oy] = st.toScreen(0, 0);
          // the safe edge, frost line, habitable band
          const circ = (r, fill, stroke, dash, w) => { g.beginPath(); g.arc(ox, oy, r * k, 0, 7); if (fill) { g.fillStyle = fill; g.fill(); } if (stroke) { g.strokeStyle = stroke; g.lineWidth = w || 1; g.setLineDash(dash || []); g.stroke(); g.setLineDash([]); } };
          if (d.detail && !d.hand) {
            circ(R_MAX, null, P.accent, [7, 6], 1.1);
            lab.put(t('edge'), ox, oy + R_MAX * k + 14, { at: 'c', color: P.muted, size: 11, gap: 0 });
            if (d.hab_zone) {
              const a = rr(d.hab_zone[0]) * k, b = rr(d.hab_zone[1]) * k;
              g.beginPath(); g.arc(ox, oy, b, 0, 7); g.arc(ox, oy, a, 0, 7, true); g.fillStyle = P.good + '2e'; g.fill('evenodd');
              g.strokeStyle = P.good + '88'; g.lineWidth = 1; g.beginPath(); g.arc(ox, oy, b, 0, 7); g.stroke(); g.beginPath(); g.arc(ox, oy, a, 0, 7); g.stroke();
              lab.put(t('hab'), ox, oy + (a + b) / 2 + 13, { at: 'c', color: P.good, size: 11, gap: 0 });
            }
            if (d.frost_line) { circ(rr(d.frost_line), null, P.muted, [3, 5], 1); lab.put(t('frost'), ox, oy - rr(d.frost_line) * k - 2, { at: 'c', color: P.muted, size: 11, gap: 0 }); }
            for (const o of d.objects || []) {                           // belts as dotted bands · a dust disc as a faint annulus
              const a = rr(o.au) * k;
              if (o.au_to && o.au_to > o.au * 1.6) {
                const b = rr(o.au_to) * k; g.beginPath(); g.arc(ox, oy, b, 0, 7); g.arc(ox, oy, a, 0, 7, true); g.fillStyle = P.dim; g.globalAlpha = 0.1; g.fill('evenodd'); g.globalAlpha = 1;
                g.strokeStyle = P.dim; g.lineWidth = 1; g.setLineDash([1, 4]); g.beginPath(); g.arc(ox, oy, b, 0, 7); g.stroke(); g.setLineDash([]);
              } else {
                const bnd = Math.max(5, (rr(o.au + (o.width || 0.1)) - rr(o.au)) * k);
                g.strokeStyle = P.dim; g.lineWidth = Math.min(12, bnd); g.setLineDash([1, 5]); g.beginPath(); g.arc(ox, oy, a, 0, 7); g.stroke(); g.setLineDash([]);
              }
              if (o.th) lab.put(o.th, ox + a * 0.7071 + 4, oy - a * 0.7071 - 2, { color: P.muted, size: 10.5 });
            }
          }
          // orbits
          g.lineWidth = 1; g.strokeStyle = P.line;
          const placed = [];
          if (d.hand) {
            bodies.forEach((b, i) => {
              const r = (b.type === 'station' ? 0.2 : 0.36 + 0.5 * (i / Math.max(1, bodies.length - 1))) * R_MAX;
              b._r = r; b._a = ((i * 2.399963) % (2 * Math.PI)) - 0.6;
              circ(r, null, P.line, b.type === 'station' ? [2, 3] : [], 1);
            });
          } else {
            for (const b of bodies) { circ(rr(b.au), null, P.line, [], 1); }
          }
          // fly-in (a dotted curve from where a ship emerges to the target at its arrival)
          if (d.flyin) {
            const a = pos(d.flyin.from[0], d.flyin.from[1]), z = pos(d.flyin.to[0], d.flyin.to[1]);
            const A = st.toScreen(a[0], a[1]), Z = st.toScreen(z[0], z[1]);
            g.strokeStyle = P.accent; g.lineWidth = 1.6; g.setLineDash([2, 5]); g.beginPath(); g.moveTo(A[0], A[1]);
            g.quadraticCurveTo((A[0] + Z[0]) / 2 + (Z[1] - A[1]) * 0.22, (A[1] + Z[1]) / 2 - (Z[0] - A[0]) * 0.22, Z[0], Z[1]); g.stroke(); g.setLineDash([]);
            g.fillStyle = P.accent; g.beginPath(); g.arc(A[0], A[1], 4, 0, 7); g.fill();
            lab.put(t('flyin') + ' ' + d.flyin.days + ' ' + t('days'), A[0], A[1], { color: P.accent, size: 11 });
          }
          // the star
          const sc = d.star.col || '#ffe9a8', sr = Math.max(7, 13 * Math.min(1.4, Math.cbrt(d.star.lum || 1)) * Math.min(2, k * 0.9)) ;
          const gr = g.createRadialGradient(ox, oy, 0, ox, oy, sr * 3.2); gr.addColorStop(0, sc + 'cc'); gr.addColorStop(0.35, sc + '40'); gr.addColorStop(1, sc + '00');
          g.fillStyle = gr; g.fillRect(ox - sr * 3.2, oy - sr * 3.2, sr * 6.4, sr * 6.4);
          g.fillStyle = sc; g.beginPath(); g.arc(ox, oy, sr, 0, 7); g.fill(); g.strokeStyle = P.strong; g.lineWidth = 1; g.globalAlpha = 0.5; g.stroke(); g.globalAlpha = 1;
          lab.block(ox, oy, sr + 3);
          if (!d.detail) { lab.put(d.name, ox, oy + sr + 18, { at: 'c', bold: true, size: 13 }); lab.put(d.star.th || '', ox, oy + sr + 36, { at: 'c', color: P.muted }); return; }
          // the worlds
          for (const b of bodies) {
            let x, y;
            if (d.hand) { x = Math.cos(b._a) * b._r; y = Math.sin(b._a) * b._r; } else [x, y] = pos(b.x, b.y);
            const [sx, sy] = st.toScreen(x, y); b._sx = sx; b._sy = sy;
            const rad = b.type === 'station' ? 4 : b.type === 'ship' ? 4 : Math.max(4, Math.min(13, 3.2 + 4.2 * Math.pow(b.radius || 1, 0.45))) * Math.min(1.6, 0.8 + k * 0.4);
            b._rad = rad;
            if (b.hab && !d.hand) { g.strokeStyle = P.good; g.lineWidth = 2; g.beginPath(); g.arc(sx, sy, rad + 4, 0, 7); g.stroke(); }
            if (b.here) { g.strokeStyle = P.you; g.lineWidth = 2; g.beginPath(); g.arc(sx, sy, rad + 8, 0, 7); g.stroke(); }
            if (b.type === 'station') { g.fillStyle = P.accent; g.fillRect(sx - 4, sy - 4, 8, 8); }
            else if (b.type === 'ship') { g.fillStyle = P.accent; g.beginPath(); g.moveTo(sx, sy - 6); g.lineTo(sx + 5, sy + 5); g.lineTo(sx - 5, sy + 5); g.closePath(); g.fill(); }
            else {
              g.fillStyle = KIND_COL[b.kind] || (d.hand ? P.muted : '#b8a58c'); g.beginPath(); g.arc(sx, sy, rad, 0, 7); g.fill();
              if (b.rings) { g.strokeStyle = P.muted; g.lineWidth = 1.4; g.beginPath(); g.ellipse(sx, sy, rad * 1.9, rad * 0.55, -0.4, 0, 7); g.stroke(); }
              if (b.moons && b.moons.length) { g.fillStyle = P.muted; for (let m = 0; m < Math.min(3, b.moons[0].n || b.moons.length); m++) { g.beginPath(); g.arc(sx + rad + 5 + m * 5, sy - rad - 2, 1.6, 0, 7); g.fill(); } }
            }
            if (pick && pick.pid === b.pid) { g.strokeStyle = P.strong; g.lineWidth = 1.5; g.beginPath(); g.arc(sx, sy, rad + 10, 0, 7); g.stroke(); }
            lab.block(sx, sy, rad + 3);
          }
          for (const b of bodies.slice().sort((a, c) => (c.here ? 1 : 0) - (a.here ? 1 : 0))) {
            if (b._sx == null) continue;
            const sub = b.here ? ' · ' + t('you') : '';
            lab.put(b.name + sub, b._sx, b._sy, { color: b.here ? P.you : P.text, bold: b.here, size: 11.5, gap: b._rad + 5 });
          }
          lab.put(d.name + ' · ' + (d.star.th || ''), 14, 20, { at: 'c', color: P.muted, size: 11, gap: 0 });
        },
        hit(st, sx, sy) {
          let best = null, bd = 16;
          for (const b of bodies) { if (b._sx == null) continue; const dd = Math.hypot(b._sx - sx, b._sy - sy) - (b._rad || 0); if (dd < bd) { bd = dd; best = b; } }
          return best;
        },
        tap(st, sx, sy, b) {
          if (!b) { pick = null; X.setInfo(obj.intro()); st.redraw(); return; }
          const again = pick && pick.pid === b.pid; pick = b;
          const bits = [];
          if (b.th) bits.push(KIND_TH[b.kind] || b.th);
          if (b.au != null) bits.push(b.au + ' ' + t('au'));
          if (b.g != null) bits.push(t('gravity') + ' ' + b.g + ' g');
          if (b.hab) bits.push(t('hab'));
          const surf = !d.hand && b.surface && b.surface !== 'gas_giant_layer' && b.type === 'planet';
          X.setInfo('<div class="mg-card"><b>' + esc(b.name) + (b.here ? ' · ' + esc(t('here')) : '') + '</b><small>' + esc(bits.join(' · ')) + '</small>' +
            (surf ? '<button type="button" class="mg-go" data-open="surface" data-id="' + esc(b.pid) + '">' + esc(t('surface')) + ' ›</button>' : '') +
            (d.hand || b.known ? '<button type="button" class="mg-go mg-alt" data-act="legacy-at" data-pid="' + esc(b.pid) + '">' + esc(t('legacy')) + '</button>' : '') + '</div>');
          st.redraw();
          if (again && surf) X.open('surface', b.pid, {});
        },
        act(a, ds) { if (a === 'legacy-at' && G.state.onLegacy) G.state.onLegacy(ds.pid); }
      };
      return obj;
    }
  });
})();
