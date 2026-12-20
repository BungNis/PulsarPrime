/* MAPGEN G6 · layer 1 · space. Systems as the PC knows them (named = known / been, dashed ring = rumour), the dim crowd of the unknown (folded into
   cells when zoomed out), jump edges (solid = known both ends · dashed = a way out toward the unknown), the jump-range ring, the fuel bar, faction
   names, strange-system marks. The server decides what is known; nothing here can show a name it was not sent. */
(function () {
  'use strict';
  const G = window.PPMapGen, esc = G.esc, t = G.t;
  const FAC = ['#4bc4ff', '#ff8fc0', '#8be28a', '#b9a6ff', '#ffb27a', '#5ee2e8', '#e6e08a', '#ff7f7f'];
  const FAC_L = ['#1f6fe0', '#c23a7a', '#2f8a46', '#7054c9', '#c2631f', '#12878c', '#8a7e12', '#b84040'];
  const facCol = (P, f) => (P.bg.charAt(1) === '0' ? FAC : FAC_L)[((f % FAC.length) + FAC.length) % FAC.length];
  const ODD_TH = { derelict_station: 'ซากสถานี', lost_fleet: 'กองยานหาย', signal_source: 'ต้นกำเนิดสัญญาณ', ancient_ruin_world: 'ดาวซากโบราณ', megastructure: 'โครงสร้างยักษ์',
    terraformed_relic: 'ดาวที่ถูกปรับแต่ง', time_anomaly: 'เวลาเพี้ยน', hidden_vault: 'ห้องนิรภัยลับ' };
  function dashed(g, a) { g.setLineDash(a); }

  G.register('space', {
    async load(id, opts) {
      opts = opts || {};
      const s = G.state;
      const focus = opts.focus != null ? opts.focus : (s.cur && s.cur.layer === 'system' ? (s.cur.data.sys) : (s.hereInfo && s.hereInfo.sys));
      return G.fetchJson(G.api({ layer: 'space', zoom: 1, view: s.view === 'author' ? 'author' : '', _f: focus == null ? '' : focus }), 30000);
    },
    make(stage, d0, X) {
      let d = d0, busy = false, timer = 0, pick = null, fetchedKey = '';
      const b0 = d.bounds;
      const bw = b0[2] - b0[0];
      const here = d.here;
      const obj = {
        data: () => d,
        bounds: () => (here && here.x != null ? zoomBox() : b0),
        minZoom: 0.7, maxZoom: 80,
        legend() {
          return '<span class="mg-key"><i class="mg-dot mg-ring"></i>' + esc(t('known')) + '</span><span class="mg-key"><i class="mg-dot mg-dash"></i>' + esc(t('rumour')) + '</span>' +
            '<span class="mg-key"><i class="mg-dot mg-unk"></i>' + esc(t('crowd')) + '</span><span class="mg-key mg-fine">— ' + esc(t('known')) + ' · - - ' + esc(t('way_out')) + '</span>';
        },
        intro() {
          return '<div class="mg-note">' + esc(t('range')) + ' ' + d.range_ly + ' ' + esc(t('ly')) + (d.fuel ? ' · ' + esc(t('fuel')) + ' ' + d.fuel.now + '/' + d.fuel.tank : ' · ' + esc(t('fuel')) + ' ' + esc(t('unlimited'))) + '</div>';
        },
        draw(g, st, P, lab) {
          const [x0, y0] = st.toWorld(0, 0), [x1, y1] = st.toWorld(st.w, st.h);
          const k = st.k, kf = k / (st.fitK || k);
          // faction glows (only the ones the PC has met)
          for (const f of d.factions) {
            const [sx, sy] = st.toScreen(f.x, f.y); const R = Math.max(40, Math.sqrt(f.n) * 9 * k * 0.9);
            const gr = g.createRadialGradient(sx, sy, 0, sx, sy, R); const c = facCol(P, f.id);
            gr.addColorStop(0, c + '30'); gr.addColorStop(1, c + '00'); g.fillStyle = gr; g.fillRect(sx - R, sy - R, 2 * R, 2 * R);
          }
          // the unknown crowd
          g.fillStyle = P.unk;
          for (const c of d.cells) { const [sx, sy] = st.toScreen(c[0], c[1]); const r = Math.min(7, 0.8 + Math.sqrt(c[2]) * 0.55); g.globalAlpha = Math.min(0.9, 0.35 + c[2] / 40); g.beginPath(); g.arc(sx, sy, r, 0, 7); g.fill(); }
          g.globalAlpha = 1;
          for (const p of d.dots) { const [sx, sy] = st.toScreen(p[0], p[1]); g.fillRect(sx - 1, sy - 1, 2, 2); }
          // range ring
          if (here && d.range_ly) {
            const [sx, sy] = st.toScreen(here.x, here.y), R = d.range_ly * k;
            g.fillStyle = P.accentSoft; g.beginPath(); g.arc(sx, sy, R, 0, 7); g.fill();
            g.strokeStyle = P.accent; g.lineWidth = 1.2; dashed(g, [5, 5]); g.beginPath(); g.arc(sx, sy, R, 0, 7); g.stroke(); dashed(g, []);
            if (R > 60) lab.put(t('range') + ' ' + d.range_ly + ' ' + t('ly'), sx, sy - R, { at: 'c', color: P.accent, size: 11, gap: 0 });
          }
          // edges
          g.lineWidth = 1;
          for (const e of d.edges) {
            const a = st.toScreen(e[0], e[1]), b = st.toScreen(e[2], e[3]);
            g.strokeStyle = e[4] ? P.line : P.dim; dashed(g, e[4] ? [] : [3, 4]); g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
          }
          dashed(g, []);
          // systems
          const sys = d.systems.slice().sort((a, b) => (b.here ? 9 : 0) + (b.hub ? 2 : 0) + (b.s === 'been' ? 1 : 0) - ((a.here ? 9 : 0) + (a.hub ? 2 : 0) + (a.s === 'been' ? 1 : 0)));
          for (const s of sys) {
            const [sx, sy] = st.toScreen(s.x, s.y); if (sx < -20 || sy < -20 || sx > st.w + 20 || sy > st.h + 20) continue;
            s._sx = sx; s._sy = sy;
            const col = s.own != null && s.own >= 0 ? facCol(P, s.own) : P.muted;
            const r = (s.hub ? 5.5 : 3.8) + (s.here ? 1.5 : 0);
            if (s.s === 'rumour') { g.strokeStyle = P.muted; g.lineWidth = 1.2; dashed(g, [2, 2]); g.beginPath(); g.arc(sx, sy, r, 0, 7); g.stroke(); dashed(g, []); }
            else {
              g.fillStyle = s.col && P.bg.charAt(1) === '0' ? s.col : col; g.beginPath(); g.arc(sx, sy, r, 0, 7); g.fill();
              g.strokeStyle = col; g.lineWidth = s.hub ? 2 : 1.2; g.beginPath(); g.arc(sx, sy, r + (s.hub ? 3 : 1.8), 0, 7); g.stroke();
            }
            if (s.odd || s.feat) { g.strokeStyle = P.warn; g.lineWidth = 1.4; g.beginPath(); g.moveTo(sx - 9, sy - 9); g.lineTo(sx - 4, sy - 4); g.moveTo(sx + 9, sy - 9); g.lineTo(sx + 4, sy - 4); g.stroke(); }
            if (s.here) { g.strokeStyle = P.you; g.lineWidth = 2; g.beginPath(); g.arc(sx, sy, r + 6, 0, 7); g.stroke(); }
            if (pick && pick.i === s.i) { g.strokeStyle = P.strong; g.lineWidth = 1.6; g.beginPath(); g.arc(sx, sy, r + 9, 0, 7); g.stroke(); }
            lab.block(sx, sy, r + 3);
          }
          // faction names (big and faint while zoomed out, small once the stars are named)
          for (const f of d.factions) {
            const [sx, sy] = st.toScreen(f.x, f.y); if (sx < 0 || sy < 0 || sx > st.w || sy > st.h) continue;
            g.font = '700 ' + (kf < 3 ? 15 : 12) + 'px ' + G.fontFamily(); g.fillStyle = facCol(P, f.id);
            g.lineJoin = 'round'; g.lineWidth = 3.2; g.strokeStyle = P.halo; g.textAlign = 'left'; g.globalAlpha = 0.9; const wf = g.measureText(f.name).width; let tx = sx - wf / 2, ty = sy + 3; let ok = false; for (const [dx, dy] of [[0, 0], [0, -22], [0, 22], [0, -44], [0, 44], [-40, 0], [40, 0]]) { const bb = [tx + dx - 2, ty + dy - 13, tx + dx + wf + 2, ty + dy + 4]; if (lab.free(bb)) { lab.boxes.push(bb); g.lineJoin = 'round'; g.lineWidth = 3.2; g.strokeStyle = P.halo; g.strokeText(f.name, tx + dx, ty + dy); g.fillText(f.name, tx + dx, ty + dy); ok = true; break; } } g.globalAlpha = 1;
          }
          let n = 0;
          for (const s of sys) {
            if (s._sx == null || s._sx < 0 || s._sx > st.w || s._sy < 0 || s._sy > st.h) continue;
            if (n > 70 && !s.here) continue;
            const show = s.here || s.hub || s.odd || kf > 2.2 || s.s === 'been' || n < 22;
            if (!show) continue;
            const txt = s.here ? s.n + ' · ' + t('you') : s.n;
            if (lab.put(txt, s._sx, s._sy, { color: s.here ? P.you : s.s === 'rumour' ? P.muted : P.text, bold: s.here || s.hub, size: s.hub ? 12 : 11.5 })) n++;
          }
          // the fuel bar, in the corner (screen space)
          const bx = 12, by = st.h - 34;
          g.fillStyle = P.panel; g.globalAlpha = 0.92; g.beginPath(); g.roundRect ? g.roundRect(bx, by, 150, 24, 8) : g.rect(bx, by, 150, 24); g.fill(); g.globalAlpha = 1;
          g.strokeStyle = P.line; g.lineWidth = 1; g.stroke();
          g.font = '600 11px ' + G.fontFamily(); g.fillStyle = P.muted; g.fillText(t('fuel'), bx + 8, by + 16);
          if (d.fuel && d.fuel.tank) {
            const tank = Math.min(10, d.fuel.tank), on = Math.round(tank * d.fuel.now / d.fuel.tank);
            for (let i = 0; i < tank; i++) { g.fillStyle = i < on ? P.accent : 'transparent'; g.strokeStyle = P.accent; g.fillRect(bx + 52 + i * 9, by + 7, 7, 10); g.strokeRect(bx + 52 + i * 9, by + 7, 7, 10); }
          } else { g.fillStyle = P.accent; g.fillText('∞ ' + t('unlimited'), bx + 52, by + 16); }
        },
        hit(st, sx, sy) {
          let best = null, bd = 14;
          for (const s of d.systems) { if (s._sx == null) continue; const dd = Math.hypot(s._sx - sx, s._sy - sy); if (dd < bd) { bd = dd; best = s; } }
          return best;
        },
        tap(st, sx, sy, s) {
          if (!s) { pick = null; X.setInfo(obj.intro()); st.redraw(); return; }
          const again = pick && pick.i === s.i; pick = s;
          const star = s.star ? ' · ' : '';
          const dist = here ? Math.hypot(s.x - here.x, s.y - here.y) : null;
          const fac = s.own != null && s.own >= 0 ? (d.factions.find(f => f.id === s.own) || {}).name : '';
          const bits = [t(s.s)];
          if (fac) bits.push(fac);
          if (dist != null && !s.here) bits.push(dist.toFixed(1) + ' ' + t('ly') + (dist <= d.range_ly ? ' · ' + t('near') : ''));
          if (s.odd_th || s.feat_th) bits.push(s.odd_th || s.feat_th);
          X.setInfo('<div class="mg-card"><b>' + esc(s.n) + (s.here ? ' · ' + esc(t('here')) : '') + '</b><small>' + esc(bits.join(' · ')) + '</small>' +
            '<button type="button" class="mg-go" data-open="system" data-id="' + esc(s.id) + '">' + esc(t('enter')) + ' ›</button></div>');
          st.redraw();
          if (again) X.open('system', s.id, {});
        },
        // zoomed: ask the server for the view's own crowd (named systems, cells) — debounced
        onView(st, moving) {
          if (moving) return;
          clearTimeout(timer);
          timer = setTimeout(async () => {
            const [cx, cy] = st.centerWorld();
            const span = Math.max(st.w, st.h) / st.k;
            const zoom = Math.max(1, Math.min(64, Math.round((bw / span) * 4) / 4));
            const key = zoom + '|' + Math.round(cx / (span / 8)) + '|' + Math.round(cy / (span / 8));
            if (key === fetchedKey || zoom < 1.2 && !d.cells.length) return;
            fetchedKey = key;
            try {
              const nd = await G.fetchJson(G.api({ layer: 'space', zoom, cx: cx.toFixed(1), cy: cy.toFixed(1), view: G.state.view === 'author' ? 'author' : '' }), 20000);
              if (nd && nd.ok && G.state.stage === st) { d = nd; st.redraw(); }
            } catch (e) { /* keep the picture we have */ }
          }, 260);
        }
      };
      function zoomBox() {
        // open on the PC's neighbourhood: about 2.6 jump ranges around the PC's system, never tighter than the whole galaxy allows
        const r = Math.max(10, (d.range_ly || 7) * 2.6);
        const b = [here.x - r * 1.5, here.y - r, here.x + r * 1.5, here.y + r];
        return [Math.max(b0[0], b[0]), Math.max(b0[1], b[1]), Math.min(b0[2], b[2]), Math.min(b0[3], b[3])];
      }
      return obj;
    }
  });
})();
