/* ===== PulsarPrime — MAPGEN G6 · on-screen maps · core =====
   One canvas that pans / zooms / taps, a stack of layers (space > system > surface > town > building) and the path back up.
   The picture is drawn FROM /api/v2/cosmos/screen and never feeds a number back (plan 6A.6). Fog is decided on the server: what
   arrives here is already only what the PC knows. Thai text: no letter-spacing (the marks above the line would be cut).
   Layers register themselves in PPMapGen.layers: { load(url-args) → data, make(host, data) → { bounds, draw, hit, info, ... } }. */
window.PPMapGen = (function () {
  'use strict';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const TXT = {
    th: {
      space: 'อวกาศ', system: 'ระบบดาว', surface: 'ผิวดาว', town: 'เมือง', dwelling: 'ที่อยู่/ยาน', legacy: 'ผังที่แบบเดิม', here: 'คุณอยู่ที่นี่', enter: 'เข้าไปดู',
      zoom_in: 'ขยาย', zoom_out: 'ย่อ', fit: 'พอดีจอ', loading: 'กำลังวาดแผนที่…', failed: 'เปิดแผนที่ไม่ได้', none: 'ไม่มีอะไรให้แสดงที่นี่',
      been: 'เคยไป', known: 'รู้จัก', rumour: 'ข่าวลือ', unknown: 'ยังไม่รู้จัก', fuel: 'เชื้อเพลิง', unlimited: 'ไม่จำกัด', range: 'ระยะกระโดด', ly: 'ปีแสง',
      au: 'หน่วยดาราศาสตร์', day: 'วันที่', hab: 'เขตอยู่ได้', frost: 'เส้นน้ำแข็ง', edge: 'ขอบกระโดดปลอดภัย', flyin: 'เส้นบินเข้า', days: 'วัน', near: 'ใกล้',
      born: 'เกิดตอนเล่น', houseno: 'บ้านเลขที่ ', lane: 'ซอย', houses: 'หลัง', people: 'คน', floor: 'ชั้น', level: 'ระดับ', top: 'มุมบน', side: 'มุมข้าง', back: 'กลับ', open_floor: 'แตะชั้นเพื่อดูมุมบน',
      zero_g: 'ไร้น้ำหนัก', gravity: 'แรงโน้มถ่วง', pop: 'ประชากร', no_sys: 'ยังไม่ได้ไปที่นี่ จึงยังไม่รู้ว่ามีอะไรอยู่ข้างใน', hand: 'ที่ทำมือ ไม่รู้วงโคจรจริง',
      may_wrong: 'แผนที่ของยุคนี้ อาจคลาดจากความจริง', zoom_for_numbers: 'ซูมเข้าเพื่อดูบ้านเลขที่', tap_lane: 'แตะซอยเพื่อดูบ้านทุกหลัง', crowd: 'ดาวที่ยังไม่รู้จัก', fields: 'ทุ่งนา',
      you: 'คุณ', hub: 'ศูนย์กลาง', way_out: 'ทางออกที่ยังไม่รู้จัก', hex_note: 'ภาพจากตัวสร้าง ไม่ได้วาดมือ', ring: 'วงแหวน', modules: 'โมดูลต่อกัน'
    },
    en: {
      space: 'Space', system: 'System', surface: 'Surface', town: 'Town', dwelling: 'Building / ship', legacy: 'Old place tree', here: 'You are here', enter: 'Open',
      zoom_in: 'Zoom in', zoom_out: 'Zoom out', fit: 'Fit', loading: 'Drawing the map…', failed: 'The map did not open', none: 'Nothing to show here',
      been: 'Been', known: 'Known', rumour: 'Rumour', unknown: 'Unknown', fuel: 'Fuel', unlimited: 'unlimited', range: 'Jump range', ly: 'ly',
      au: 'AU', day: 'Day', hab: 'Habitable zone', frost: 'Frost line', edge: 'Safe jump edge', flyin: 'Fly-in line', days: 'days', near: 'near',
      born: 'Born in play', houseno: 'No. ', lane: 'Lane', houses: 'houses', people: 'people', floor: 'Floor', level: 'Level', top: 'Top view', side: 'Side view', back: 'Back', open_floor: 'Tap a floor for its top view',
      zero_g: 'Zero-g', gravity: 'Gravity', pop: 'Population', no_sys: 'You have not been here, so what is inside is not known', hand: 'Hand-made, true orbits unknown',
      may_wrong: 'A map of this era - it may be wrong', zoom_for_numbers: 'Zoom in for house numbers', tap_lane: 'Tap a lane to see every house', crowd: 'Unknown stars', fields: 'Fields',
      you: 'You', hub: 'Hub', way_out: 'Way out to the unknown', hex_note: 'Made by the generator, not hand-drawn', ring: 'Ring', modules: 'Modules joined'
    }
  };
  const t = k => ((TXT[(window.I18N && I18N.lang) || 'th'] || TXT.th)[k]) || TXT.th[k] || k;

  // ---- palette: the three themes (blue accents; yellow only for the "born during play" dashed frame) ----
  const PAL = {
    dark: { bg: '#080b12', panel: '#101722', line: 'rgba(150,195,255,.28)', text: '#dfeaff', strong: '#f2f7ff', muted: '#9fc0ec', dim: 'rgba(159,192,236,.45)', accent: '#4bc4ff',
            accentSoft: 'rgba(75,196,255,.16)', good: '#7fdc9a', warn: '#ff9d7a', born: '#ffd27a', halo: 'rgba(8,11,18,.88)', room: '#121b2a', wall: '#8fb6e8', shadow: 'rgba(143,182,232,.13)',
            you: '#4bc4ff', unk: 'rgba(160,185,225,.32)', ground: '#0e1622', water: '#285f94', road: '#b9a789', fields: 'rgba(76,100,58,.55)' },
    light: { bg: '#f3f6fb', panel: '#ffffff', line: 'rgba(47,107,216,.34)', text: '#243244', strong: '#0f1a2b', muted: '#506078', dim: 'rgba(80,96,120,.5)', accent: '#1f6fe0',
             accentSoft: 'rgba(31,111,224,.14)', good: '#1f8a52', warn: '#c2531f', born: '#c28a00', halo: 'rgba(255,255,255,.9)', room: '#ffffff', wall: '#3d6fb4', shadow: 'rgba(47,107,216,.10)',
             you: '#1f6fe0', unk: 'rgba(60,85,125,.35)', ground: '#e9eef6', water: '#7fb0e2', road: '#8d7e60', fields: 'rgba(120,150,90,.45)' },
    cream: { bg: '#f1e8d2', panel: '#fbf5e6', line: 'rgba(96,120,152,.40)', text: '#463c2c', strong: '#2f2717', muted: '#6e6148', dim: 'rgba(110,97,72,.55)', accent: '#3f6ea6',
             accentSoft: 'rgba(63,110,166,.16)', good: '#3d7d4e', warn: '#b0522a', born: '#b07f00', halo: 'rgba(251,245,230,.92)', room: '#fdf9ee', wall: '#53749c', shadow: 'rgba(96,120,152,.12)',
             you: '#3f6ea6', unk: 'rgba(110,97,72,.38)', ground: '#e6dcc2', water: '#8db0cf', road: '#8a7a56', fields: 'rgba(130,140,80,.4)' }
  };
  function palette() {
    const th = document.documentElement.getAttribute('data-theme') || 'dark';
    return PAL[th] || PAL.dark;
  }
  function fontFamily() { return getComputedStyle(document.body).fontFamily || 'sans-serif'; }

  // ---- a canvas that pans / zooms / taps ----
  class Stage {
    constructor(host, opts) {
      this.host = host; this.opts = opts || {};
      this.canvas = document.createElement('canvas');
      this.canvas.className = 'mg-canvas';
      this.canvas.setAttribute('role', 'img');
      host.appendChild(this.canvas);
      this.ctx = this.canvas.getContext('2d');
      this.k = 1; this.tx = 0; this.ty = 0; this.layer = null; this.P = palette();
      this.pointers = new Map(); this.drag = null; this.raf = 0; this.w = 0; this.h = 0;
      this.minK = 0.2; this.maxK = 400;
      this.bind();
      this.ro = new ResizeObserver(() => this.resize());
      this.ro.observe(host);
      this.mo = new MutationObserver(() => { this.P = palette(); this.redraw(); });
      this.mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
      this.resize();
    }
    destroy() { this.ro.disconnect(); this.mo.disconnect(); cancelAnimationFrame(this.raf); this.canvas.remove(); }
    resize() {
      const r = this.host.getBoundingClientRect();
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      this.w = Math.max(80, Math.round(r.width)); this.h = Math.max(80, Math.round(r.height));
      this.canvas.width = this.w * dpr; this.canvas.height = this.h * dpr;
      this.canvas.style.width = this.w + 'px'; this.canvas.style.height = this.h + 'px';
      this.dpr = dpr;
      if (this.layer && this.layer.onResize) this.layer.onResize(this);
      this.redraw();
    }
    setLayer(layer) { this.layer = layer; this.fit(); }
    fit(pad) {
      const b = this.layer && this.layer.bounds ? this.layer.bounds() : null;
      if (!b) { this.k = 1; this.tx = this.w / 2; this.ty = this.h / 2; this.redraw(); return; }
      pad = pad == null ? 18 : pad;
      const bw = Math.max(1e-9, b[2] - b[0]), bh = Math.max(1e-9, b[3] - b[1]);
      this.k = Math.min((this.w - 2 * pad) / bw, (this.h - 2 * pad) / bh);
      this.fitK = this.k;
      this.tx = this.w / 2 - (b[0] + b[2]) / 2 * this.k; this.ty = this.h / 2 - (b[1] + b[3]) / 2 * this.k;
      this.minK = this.k * (this.layer.minZoom || 0.6); this.maxK = this.k * (this.layer.maxZoom || 64);
      this.redraw();
      if (this.layer.onView) this.layer.onView(this);
    }
    toScreen(x, y) { return [x * this.k + this.tx, y * this.k + this.ty]; }
    toWorld(sx, sy) { return [(sx - this.tx) / this.k, (sy - this.ty) / this.k]; }
    centerWorld() { return this.toWorld(this.w / 2, this.h / 2); }
    zoomAt(sx, sy, f) {
      const nk = Math.min(this.maxK, Math.max(this.minK, this.k * f));
      f = nk / this.k;
      this.tx = sx - (sx - this.tx) * f; this.ty = sy - (sy - this.ty) * f; this.k = nk;
      this.redraw();
      if (this.layer && this.layer.onView) this.layer.onView(this);
    }
    zoomBy(f) { this.zoomAt(this.w / 2, this.h / 2, f); }
    redraw() {
      if (this.raf) return;
      this.raf = requestAnimationFrame(() => { this.raf = 0; this.paint(); });
    }
    paint() {
      const g = this.ctx, P = this.P;
      g.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
      g.clearRect(0, 0, this.w, this.h);
      g.fillStyle = P.bg; g.fillRect(0, 0, this.w, this.h);
      g.font = '500 12px ' + fontFamily();
      g.textBaseline = 'alphabetic';
      if (this.layer && this.layer.draw) { this.lab = new Labeler(g, P, this.w, this.h); this.layer.draw(g, this, P, this.lab); }
      this.painted = (this.painted || 0) + 1;
      this.canvas.dataset.painted = this.painted;
    }
    bind() {
      const c = this.canvas;
      c.style.touchAction = 'none';
      c.addEventListener('pointerdown', e => {
        c.setPointerCapture(e.pointerId);
        this.pointers.set(e.pointerId, { x: e.offsetX, y: e.offsetY });
        this.drag = { x: e.offsetX, y: e.offsetY, tx: this.tx, ty: this.ty, moved: 0, n: this.pointers.size };
        if (this.pointers.size === 2) { const [a, b] = [...this.pointers.values()]; this.pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), k: this.k, mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2 }; }
      });
      c.addEventListener('pointermove', e => {
        const p = this.pointers.get(e.pointerId);
        if (!p) { this.hover(e.offsetX, e.offsetY); return; }
        p.x = e.offsetX; p.y = e.offsetY;
        if (this.pointers.size === 2 && this.pinch) {
          const [a, b] = [...this.pointers.values()]; const d = Math.hypot(a.x - b.x, a.y - b.y);
          this.zoomAt(this.pinch.mx, this.pinch.my, (this.pinch.k * d / this.pinch.d) / this.k); this.drag.moved = 99; return;
        }
        if (!this.drag) return;
        const dx = e.offsetX - this.drag.x, dy = e.offsetY - this.drag.y;
        this.drag.moved = Math.max(this.drag.moved, Math.hypot(dx, dy));
        if (this.drag.moved > 4 && !(this.layer && this.layer.noPan)) { this.tx = this.drag.tx + dx; this.ty = this.drag.ty + dy; this.redraw(); if (this.layer && this.layer.onView) this.layer.onView(this, true); }
      });
      const up = e => {
        const had = this.pointers.delete(e.pointerId);
        if (had && this.drag && this.drag.moved <= 4 && this.pointers.size === 0 && e.type === 'pointerup') this.tap(e.offsetX, e.offsetY);
        if (this.pointers.size < 2) this.pinch = null;
        if (!this.pointers.size) { this.drag = null; if (this.layer && this.layer.onView) this.layer.onView(this); }
      };
      c.addEventListener('pointerup', up); c.addEventListener('pointercancel', up);
      c.addEventListener('wheel', e => {
        if (this.layer && this.layer.noZoom) return;
        e.preventDefault();
        this.zoomAt(e.offsetX, e.offsetY, Math.exp(-e.deltaY * 0.0016));
      }, { passive: false });
      c.addEventListener('dblclick', e => { e.preventDefault(); if (!(this.layer && this.layer.noZoom)) this.zoomAt(e.offsetX, e.offsetY, 2); });
    }
    hover(sx, sy) {
      if (!this.layer || !this.layer.hit) return;
      const h = this.layer.hit(this, sx, sy);
      this.canvas.style.cursor = h ? 'pointer' : (this.layer.noPan ? 'default' : 'grab');
    }
    tap(sx, sy) { if (this.layer && this.layer.tap) this.layer.tap(this, sx, sy, this.layer.hit ? this.layer.hit(this, sx, sy) : null); }
  }

  // greedy label placement: a label that would cover an earlier one (or a marker) is dropped, never overlapped
  class Labeler {
    constructor(g, P, w, h) { this.g = g; this.P = P; this.w = w; this.h = h; this.boxes = []; }
    block(x, y, r) { this.boxes.push([x - r, y - r, x + r, y + r]); }
    free(b) {
      if (b[0] < 2 || b[1] < 2 || b[2] > this.w - 2 || b[3] > this.h - 2) return false;
      return !this.boxes.some(o => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]);
    }
    // text near (x, y): tries right / left / above / below; returns true when drawn
    put(s, x, y, o) {
      o = o || {}; const g = this.g, P = this.P;
      const size = o.size || 12; g.font = (o.bold ? '700 ' : '500 ') + size + 'px ' + fontFamily();
      const w = g.measureText(s).width, h = size * 1.35, gap = o.gap == null ? 7 : o.gap;
      const spots = o.at === 'c' ? [[-w / 2, h * 0.3]] : [[gap, h * 0.3], [-w - gap, h * 0.3], [-w / 2, -gap - 2], [-w / 2, h + gap - 2]];
      for (const sp of spots) {
        const bx = x + sp[0], by = y + sp[1];
        const b = [bx - 1, by - h * 0.85, bx + w + 1, by + h * 0.2];
        if (!this.free(b)) continue;
        this.boxes.push(b);
        g.lineJoin = 'round'; g.lineWidth = 3.2; g.strokeStyle = P.halo; g.strokeText(s, bx, by);
        g.fillStyle = o.color || P.text; g.fillText(s, bx, by);
        return true;
      }
      return false;
    }
  }

  // ---- the shell: breadcrumb + canvas + info + legend ----
  const cache = new Map();
  async function fetchJson(url, ttl) {
    const hit = cache.get(url);
    if (hit && Date.now() - hit.t < (ttl == null ? 45000 : ttl)) return hit.d;
    const r = await fetch(url, { cache: 'no-store' });
    const d = await r.json();
    cache.set(url, { t: Date.now(), d });
    if (cache.size > 80) cache.delete(cache.keys().next().value);
    return d;
  }
  function q(o) { return Object.keys(o).filter(k => o[k] != null && o[k] !== '').map(k => encodeURIComponent(k) + '=' + encodeURIComponent(o[k])).join('&'); }
  const api = (o) => '/api/v2/cosmos/screen?' + q(o);

  const layers = {};
  const S = { host: null, stage: null, stack: [], cur: null, hereInfo: null, view: 'player', onLegacy: null, token: 0 };

  function shellHtml() {
    return '<div class="mg-bar"><nav class="mg-crumbs" aria-label="' + esc(t('space')) + '"></nav>' +
      '<span class="mg-tools"><button type="button" class="mg-btn" data-act="zout" aria-label="' + esc(t('zoom_out')) + '">−</button>' +
      '<button type="button" class="mg-btn" data-act="zin" aria-label="' + esc(t('zoom_in')) + '">+</button>' +
      '<button type="button" class="mg-btn" data-act="fit">' + esc(t('fit')) + '</button>' +
      '<button type="button" class="mg-btn mg-old" data-act="legacy">' + esc(t('legacy')) + '</button></span></div>' +
      '<div class="mg-stage"></div><div class="mg-info" aria-live="polite"></div><div class="mg-legend"></div>';
  }

  function renderCrumbs() {
    const nav = S.host.querySelector('.mg-crumbs');
    nav.innerHTML = S.stack.map((c, i) => (i ? '<span class="mg-sep">›</span>' : '') + '<button type="button" class="mg-crumb" data-i="' + i + '"' +
      (i === S.stack.length - 1 ? ' aria-current="true"' : '') + '>' + esc(c.name || t(c.layer)) + '</button>').join('');
  }

  async function open(layer, id, opts) {
    opts = opts || {};
    const tok = ++S.token;
    const info = S.host.querySelector('.mg-info');
    const L = layers[layer];
    if (!L) return;
    S.host.classList.add('mg-loading');
    let d;
    try { d = await L.load(id, opts); } catch (e) { console.warn('[mapgen] load failed', layer, e); d = { ok: false, error_code: 'fetch' }; }
    if (tok !== S.token) return;
    S.host.classList.remove('mg-loading');
    if (!d || d.ok === false) {
      info.innerHTML = '<div class="mg-note">' + esc(d && d.error_code === 'unknown_system' ? t('no_sys') : t('failed')) + '</div>';
      return false;
    }
    if (S.stage) S.stage.destroy();
    S.host.querySelector('.mg-stage').innerHTML = '';
    S.cur = { layer, id: d.id || id, data: d };
    // the path: opened from the here-stack, or pushed on, or cut back to an earlier crumb
    if (opts.stack) S.stack = opts.stack.slice();
    const ix = S.stack.findIndex(c => c.layer === layer);
    const crumb = { layer, id: d.id || id, name: d.name || t(layer) };
    if (ix >= 0) { S.stack = S.stack.slice(0, ix); S.stack.push(crumb); } else S.stack.push(crumb);
    renderCrumbs();
    // a layer may own its stage (SPACE3D S5a: the 3D galaxy brings its own WebGL canvas): L.stage(el, data) -> an object with destroy/zoomBy/fit/redraw/setLayer, or null for the 2D one
    const stageEl = S.host.querySelector('.mg-stage');
    S.stage = (L.stage && L.stage(stageEl, d)) || new Stage(stageEl);
    S.host.dataset.three = S.stage.three ? '1' : '';
    const obj = L.make(S.stage, d, { open, state: S, t, esc, setInfo, palette });
    S.layerObj = obj;
    S.stage.setLayer(obj);
    S.host.querySelector('.mg-legend').innerHTML = obj.legend ? obj.legend() : '';
    setInfo(obj.intro ? obj.intro() : '');
    S.host.dataset.layer = layer;
    S.host.dataset.ready = '1';
    return true;
  }
  function setInfo(html) { const el = S.host && S.host.querySelector('.mg-info'); if (el) el.innerHTML = html || ''; }

  // STARTPIN · a world opens on its globe (towns, the author's places, 📍), like a click in the system view; no globe (old galaxy / no WebGL) = the old surface picture
  async function enter(layer, id, opts) {
    if (layer === 'surface' && layers.planet) {
      const before = (opts.stack || S.stack).slice(), at = before.findIndex(c => c.layer === 'surface');
      if (await open('planet', id, { stack: at >= 0 ? before.slice(0, at) : before })) return true;
      return open(layer, id, { stack: before });
    }
    return open(layer, id, opts);
  }

  // mount into a pane: info = the answer of ?layer=here (cosmos on), opts.legacy(focus) draws the old place tree
  async function mount(el, info, opts) {
    opts = opts || {};
    if (S.stage) { S.stage.destroy(); S.stage = null; }
    S.host = el; S.hereInfo = info; S.onLegacy = opts.legacy || null; S.view = opts.view || 'player'; S.stack = [];
    el.classList.add('mg-root'); el.innerHTML = shellHtml();
    el.onclick = e => {
      const b = e.target.closest('[data-act]');
      if (b && S.stage) {
        const a = b.dataset.act;
        if (a === 'zin') S.stage.zoomBy(1.5); else if (a === 'zout') S.stage.zoomBy(1 / 1.5); else if (a === 'fit') S.stage.fit();
        else if (a === 'legacy' && S.onLegacy) S.onLegacy(S.cur && S.cur.layer === 'dwelling' ? S.cur.id : (S.cur && S.cur.data && S.cur.data.here_in) || (S.hereInfo && S.hereInfo.here) || null);
        else if (S.layerObj && S.layerObj.act) S.layerObj.act(a, b.dataset);
        return;
      }
      const cr = e.target.closest('.mg-crumb[data-i]');
      if (cr) { const c = S.stack[+cr.dataset.i]; if (c) enter(c.layer, c.id, {}); return; }
      const go = e.target.closest('[data-open]');
      if (go) { open(go.dataset.open, go.dataset.id, { lane: go.dataset.lane }); return; }
      if (S.layerObj && S.layerObj.click) S.layerObj.click(e);
    };
    const start = opts.at || (info && info.layer ? { layer: info.layer, id: info.id, stack: info.stack } : { layer: 'space', id: '' });
    return enter(start.layer, start.id, { stack: start.stack || [] });
  }
  function reset() { cache.clear(); }

  function register(name, impl) { layers[name] = impl; }
  return { mount, open, register, layers, fetchJson, api, q, esc, t, palette, Stage, Labeler, reset, state: S, fontFamily };
})();
