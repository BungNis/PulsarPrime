/* MAPGEN G6 · layer 3 · a planet's surface: the raster the server drew for the character's era (satellite / hologram imagery, or an ink-on-paper
   map with the fog and the drift that era's map-makers had) and the labels as a vector list over it. The raster is fetched through fetch() (so the
   page's campaign address rides along) and painted on the stage; the labels are drawn crisp at every zoom and never cover each other. */
(function () {
  'use strict';
  const G = window.PPMapGen, esc = G.esc, t = G.t;

  G.register('surface', {
    async load(id) { return G.fetchJson(G.api({ layer: 'surface', id, view: G.state.view === 'author' ? 'author' : '' }), 60000); },
    make(stage, d, X) {
      let img = null, pick = null;
      const W = d.size[0], H = d.size[1];
      fetch(d.raster, { cache: 'force-cache' }).then(r => r.blob()).then(b => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = URL.createObjectURL(b); }))
        .then(i => { img = i; stage.canvas.dataset.raster = '1'; stage.redraw(); }).catch(e => console.warn('[mapgen] raster failed', e));
      const labs = d.labels.map(l => Object.assign({}, l, { wx: l.x * W, wy: l.y * H }));
      const obj = {
        bounds: () => [0, 0, W, H], minZoom: 0.9, maxZoom: 10,
        legend() { return '<span class="mg-key">' + esc(d.look === 'satellite' || d.look === 'hologram' ? '' : t('may_wrong')) + '</span>' + (d.fog ? '<span class="mg-key mg-fine">' + esc(t('may_wrong')) + '</span>' : ''); },
        intro() {
          return '<div class="mg-note">' + esc(d.name) + ' · ' + esc(t('gravity')) + ' ' + d.gravity + ' g' + (d.towns.length ? ' · ' + d.towns.map(x => '<button type="button" class="mg-go mg-inline" data-open="town" data-id="' + esc(x.id) + '">' + esc(x.name) + ' ›</button>').join(' ') : '') + '</div>';
        },
        draw(g, st, P, lab) {
          const [x0, y0] = st.toScreen(0, 0);
          if (img) { g.imageSmoothingQuality = 'high'; g.drawImage(img, x0, y0, W * st.k, H * st.k); }
          else { g.fillStyle = P.ground; g.fillRect(x0, y0, W * st.k, H * st.k); g.fillStyle = P.muted; g.fillText(t('loading'), x0 + 14, y0 + 24); }
          g.strokeStyle = P.line; g.lineWidth = 1; g.strokeRect(x0 + 0.5, y0 + 0.5, W * st.k, H * st.k);
          for (const r of d.ruins) { const [sx, sy] = st.toScreen(r.x * W, r.y * H); g.strokeStyle = '#ffe1a0'; g.lineWidth = 1.4; g.beginPath(); g.moveTo(sx - 3, sy - 3); g.lineTo(sx + 3, sy + 3); g.moveTo(sx - 3, sy + 3); g.lineTo(sx + 3, sy - 3); g.stroke(); }
          for (const l of labs) {
            const [sx, sy] = st.toScreen(l.wx, l.wy); l._sx = sx; l._sy = sy;
            if (l.k === 'continent') continue;
            g.fillStyle = '#fff'; g.strokeStyle = 'rgba(16,32,46,.95)'; g.lineWidth = 1.6; const r = l.cap ? 4.5 : 3;
            g.beginPath(); g.arc(sx, sy, r, 0, 7); g.fill(); g.stroke();
            if (l.cap) { g.strokeStyle = '#fff'; g.beginPath(); g.arc(sx, sy, 8, 0, 7); g.stroke(); }
            if (pick === l) { g.strokeStyle = P.accent; g.lineWidth = 2; g.beginPath(); g.arc(sx, sy, 12, 0, 7); g.stroke(); }
            lab.block(sx, sy, r + 3);
          }
          const sat = d.look === 'satellite' || d.look === 'hologram';
          for (const l of labs.slice().sort((a, b) => (b.cap ? 1 : 0) - (a.cap ? 1 : 0))) {
            if (l._sx < 0 || l._sx > st.w || l._sy < 0 || l._sy > st.h) continue;
            if (l.k === 'continent') { lab.put(l.n, l._sx, l._sy, { at: 'c', size: 16, bold: true, color: sat ? 'rgba(255,255,255,.75)' : P.muted, gap: 0 }); continue; }
            if (!l.cap && st.k < (st.fitK || 1) * 1.5 && l.k !== 'city') continue;
            lab.put(l.n, l._sx, l._sy, { size: l.cap ? 13 : 11.5, bold: l.cap, color: sat ? '#ffffff' : P.strong });
          }
        },
        hit(st, sx, sy) {
          let best = null, bd = 14;
          for (const l of labs) { if (l._sx == null || l.k === 'continent') continue; const dd = Math.hypot(l._sx - sx, l._sy - sy); if (dd < bd) { bd = dd; best = l; } }
          return best;
        },
        tap(st, sx, sy, l) {
          if (!l) { pick = null; X.setInfo(obj.intro()); st.redraw(); return; }
          pick = l;
          X.setInfo('<div class="mg-card"><b>' + esc(l.n) + '</b><small>' + esc((l.cap ? t('hub') + ' · ' : '') + (l.pop ? t('pop') + ' ' + l.pop.toLocaleString() : '')) + '</small>' +
            (d.towns.length ? d.towns.map(x => '<button type="button" class="mg-go" data-open="town" data-id="' + esc(x.id) + '">' + esc(x.name) + ' ›</button>').join('') : '') + '</div>');
          st.redraw();
        }
      };
      return obj;
    }
  });
})();
