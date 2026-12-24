/* SPACE3D S5a · layer 1 · space, in 3D (raw WebGL, no library). Ported from the approved sample docs/misc/design/galaxy3d_sample_2026-12-18/template_v5.html.
   The whole galaxy is a crisp backdrop made HERE from the world's seed (shape / arms / twist come in the payload); the surveyed region lies along one arm
   (data frame: x across the arm, z along it). Everything drawn comes from /api/v2/cosmos/screen?layer=space3d (screen.space3d): the server decides the fog -
   an unknown system arrives as an anonymous position, never a name, an id or a lane. No WebGL -> this file does not register and space.js stays the layer.
   The space is dark in every theme; the panels, buttons and text around it follow the theme (CSS variables, .s3-* in mapgen.css). Thai text: no letter-spacing. */
(function () {
  'use strict';
  const G = window.PPMapGen;
  if (!G) return;
  const OLD = G.layers.space;
  const esc = G.esc;
  const webgl = (function () { try { const c = document.createElement('canvas'); return !!(c.getContext('webgl') || null); } catch (e) { return false; } })();
  if (!webgl || !OLD) return;

  const TX = {
    th: { here: 'ยานของเรา', galaxy: 'ทั้งกาแล็กซี', search: 'ค้นหาชื่อระบบ…', search_l: 'ค้นหาชื่อระบบ', none_found: 'ไม่พบในแผนที่ที่ถืออยู่', maps: 'แผนที่ที่ถืออยู่', pub: 'พลเรือน / สาธารณะ (ทุกคนมี)',
      sees: 'แต่ละระดับเห็นอะไร', tgl: 'พับ/กางแผงแผนที่', frontier: 'แนวชายแดน', human: 'เขตมนุษย์ · สำรวจแล้ว', systems: 'ระบบ', core: 'แกนกาแล็กซี', unexplored: 'ยังไม่สำรวจ',
      unk_title: 'ระบบที่ยังไม่ได้สำรวจ', unk_body: 'อยู่นอกแผนที่ที่ถืออยู่ · ไม่รู้ชื่อ ไม่รู้เส้นทาง', bg_star: 'ดาวนอกเขตที่สำรวจ', bg_body: 'ยังไม่มีในแผนที่ใด ๆ — ซูมดูได้ แต่ไม่มีชื่อ เส้นทาง หรือข้อมูล',
      faction: 'เขต', gate: 'ประตูรูหนอน', nofac: 'ไม่มีฝ่ายครอง', hint: 'ป้ายใบ้: ระบบนี้มีบางอย่างที่แผนที่ที่ถืออยู่ไม่แสดง', dist: 'ห่างจากยาน', set_dest: 'ตั้งเป็นปลายทาง', open: 'เข้าไปดู', ly: 'ปีแสง',
      choke: 'คอขวด', choke_big: 'คอขวดใหญ่', choke_mid: 'คอขวดกลาง', choke_small: 'คอขวดเล็ก', choke_note: 'อยู่บนเส้นทางเดียวที่เชื่อมไปอีกฝั่ง ถ้าปิดเส้นนี้ {n} ระบบจะถูกตัดขาด',
      route_to: 'เส้นทางไป', jumps: 'ทอด', see_dest: 'ดูปลายทาง', clear: 'ยกเลิก', no_route: 'ไปไม่ได้ด้วยแผนที่ที่ถืออยู่', dest: 'ปลายทาง', secret_lanes: 'ใช้เส้นลับ {n} เส้น',
      rumour: 'ข่าวลือ', known: 'รู้จัก', been: 'เคยไป', range: 'ระยะกระโดด', fuel: 'เชื้อเพลิง', unlimited: 'ไม่จำกัด', help: 'ลาก = เลื่อน · คลิกขวาลากหรือ Q / E = หมุน · ล้อเมาส์หรือ + / − = ซูม · คลิกดาว = ข้อมูล · Esc = ปิดการ์ด',
      tier_note: 'ติ๊กออก = ซ่อนชั้นแผนที่ใบนั้นจากจอ (ใช้ดูว่าใบไหนเห็นอะไร) · เส้นที่ไม่มีในแผนที่ที่ถือจะไม่ถูกวาดและใช้วางเส้นทางไม่ได้',
      lane_frontier: 'เส้นทางแนวชายแดน', lane_smuggle: 'เส้นทางลักลอบ', lane_secret_military: 'เส้นทางลับของทหาร', fcl: 'ผลสำรวจชายแดน {n} กระจุก', arm: 'เขตอารยธรรมอยู่บนแขนกังหัน', shapes: { spiral2: 'กังหัน 2 แขน', spiral3: 'กังหัน 3 แขน', spiral4: 'กังหัน 4 แขน', barred: 'กังหันมีคาน', flocculent: 'กังหันปุย', ring: 'วงแหวน', barring: 'วงแหวนมีคาน', lenticular: 'เลนส์', elliptical: 'ทรงรี', irregular: 'ไร้รูปทรง', tidal: 'คู่ดึงดูดกัน', polar: 'วงแหวนตั้งฉาก' },
      lg_halo: 'แสงฟ้ารอบนอก = เขตมนุษย์', lg_fill: 'สีพื้น+ขอบหนา = ฝ่าย', lg_sec: 'เส้นขาวบาง = ขอบเซกเตอร์ (ซูมเข้าถึงเห็น)', lg_dim: 'จุดจาง = ยังไม่สำรวจ', lg_lane: 'เส้นทางสาธารณะ', lg_choke: '◆ คอขวด = เส้นทางเดียวที่เชื่อมสองฝั่ง', shape: 'รูปทรง', fromseed: 'สุ่มจาก seed',
      view: 'มุมมอง 3 มิติของแผนที่อวกาศ', canvas_l: 'แผนที่กาแล็กซี 3 มิติ — ลากเพื่อเลื่อน ล้อเมาส์เพื่อซูม', ship: 'ยาน', sector_l: 'เซกเตอร์' },
    en: { here: 'Our ship', galaxy: 'Whole galaxy', search: 'Find a system…', search_l: 'Find a system', none_found: 'Not on the maps you hold', maps: 'Maps held', pub: 'Civilian / public (everyone has it)',
      sees: 'What each tier sees', tgl: 'Fold / open the map panel', frontier: 'Frontier', human: 'Human space · surveyed', systems: 'systems', core: 'Galactic core', unexplored: 'Unexplored',
      unk_title: 'An unexplored system', unk_body: 'Outside the maps you hold - no name, no lanes known', bg_star: 'A star beyond the survey', bg_body: 'On no map - you can zoom to it, but it has no name, lane or data',
      faction: 'Domain', gate: 'Wormhole gate', nofac: 'No ruling faction', hint: 'Hint: something here is not on the maps you hold', dist: 'From the ship', set_dest: 'Set as destination', open: 'Open', ly: 'ly',
      choke: 'Chokepoint', choke_big: 'Major chokepoint', choke_mid: 'Mid chokepoint', choke_small: 'Minor chokepoint', choke_note: 'The only lane to the other side - close it and {n} systems are cut off',
      route_to: 'Route to', jumps: 'jumps', see_dest: 'See destination', clear: 'Clear', no_route: 'cannot be reached with the maps you hold', dest: 'Destination', secret_lanes: 'uses {n} secret lanes',
      rumour: 'Rumour', known: 'Known', been: 'Been', range: 'Jump range', fuel: 'Fuel', unlimited: 'unlimited', help: 'Drag = pan · right-drag or Q / E = turn · wheel or + / − = zoom · click a star = info · Esc = close the card',
      tier_note: 'Untick = hide that map layer from the screen (to see what each one adds) · lanes not on a held map are not drawn and cannot be routed',
      lane_frontier: 'Frontier lanes', lane_smuggle: 'Smuggler lanes', lane_secret_military: 'Secret military lanes', fcl: 'Frontier survey: {n} clusters', arm: 'Civilised space lies on a spiral arm', shapes: { spiral2: '2-arm spiral', spiral3: '3-arm spiral', spiral4: '4-arm spiral', barred: 'Barred spiral', flocculent: 'Flocculent spiral', ring: 'Ring galaxy', barring: 'Barred ring', lenticular: 'Lenticular', elliptical: 'Elliptical', irregular: 'Irregular', tidal: 'Interacting pair', polar: 'Polar-ring galaxy' },
      lg_halo: 'Blue glow = human space', lg_fill: 'Fill + thick edge = faction', lg_sec: 'Thin white line = sector edge (zoom in)', lg_dim: 'Dim dot = unexplored', lg_lane: 'Public lane', lg_choke: '◆ Chokepoint = the only lane between two sides', shape: 'Shape', fromseed: 'from the seed',
      view: '3D view of the space map', canvas_l: '3D galaxy map - drag to pan, wheel to zoom', ship: 'Ship', sector_l: 'Sector' }
  };
  const tx = k => ((TX[(window.I18N && I18N.lang) || 'th'] || TX.th)[k]) || TX.th[k] || k;

  // ---------------------------------------------------------------- tiny math
  const M4 = {
    persp(f, a, n, fa) { const t = 1 / Math.tan(f / 2), nf = 1 / (n - fa); return [t / a, 0, 0, 0, 0, t, 0, 0, 0, 0, (fa + n) * nf, -1, 0, 0, 2 * fa * n * nf, 0]; },
    look(e, c, u) {
      let z = [e[0] - c[0], e[1] - c[1], e[2] - c[2]]; let l = Math.hypot(...z); z = z.map(v => v / l);
      let x = [u[1] * z[2] - u[2] * z[1], u[2] * z[0] - u[0] * z[2], u[0] * z[1] - u[1] * z[0]]; l = Math.hypot(...x); x = x.map(v => v / l);
      const y = [z[1] * x[2] - z[2] * x[1], z[2] * x[0] - z[0] * x[2], z[0] * x[1] - z[1] * x[0]];
      return [x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0, -(x[0] * e[0] + x[1] * e[1] + x[2] * e[2]), -(y[0] * e[0] + y[1] * e[1] + y[2] * e[2]), -(z[0] * e[0] + z[1] * e[1] + z[2] * e[2]), 1];
    },
    mul(a, b) { const o = new Array(16); for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) { let s = 0; for (let k = 0; k < 4; k++) s += a[k * 4 + j] * b[i * 4 + k]; o[i * 4 + j] = s; } return o; }
  };
  function rng(seed) { let a = seed >>> 0; return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
  const gauss = r => { let u = 0, v = 0; while (!u) u = r(); v = r(); return Math.sqrt(-2 * Math.log(u)) * Math.cos(6.2831853 * v); };
  const smooth = (a, b, x) => Math.min(1, Math.max(0, (x - a) / (b - a)));
  const hex = h => { const n = parseInt(String(h).replace('#', ''), 16); return [(n >> 16 & 255) / 255, (n >> 8 & 255) / 255, (n & 255) / 255]; };
  const rgb = c => 'rgb(' + c.map(v => Math.round(v * 255)).join(',') + ')';

  const FAC_COL = [[.25, .55, 1], [1, .42, .35], [.35, .9, .55], [.8, .45, 1], [.35, .85, .9], [1, .55, .8]];
  const TIER_COL = { corporate: [.37, .89, .75], government: [.78, .55, 1], military: [1, .32, .28] };
  const TIER_CLS = { corporate: 'corp', government: 'gov', military: 'mil' };
  const LANE_CLS = { frontier: 1, smuggle: 2, secret_military: 3 };

  const VS_PT = `attribute vec3 p; attribute vec3 c; attribute float s; attribute float a;
    uniform mat4 mvp; uniform float scale; uniform float minPx; uniform float maxPx; uniform float gain;
    varying vec3 vc; varying float va;
    void main(){ vec4 q = mvp * vec4(p, 1.0); gl_Position = q; float px = s * scale / max(q.w, 0.001);
      gl_PointSize = clamp(px, minPx, maxPx); va = a * gain * clamp(px / minPx, 0.15, 1.0); vc = c; }`;
  const FS_PT = `precision mediump float; varying vec3 vc; varying float va; uniform float add;
    void main(){ float r = length(gl_PointCoord - 0.5) * 2.0; if (r > 1.0) discard; float f = exp(-r * r * 3.2);
      if (add > 0.5) gl_FragColor = vec4(vc * f * va, 1.0); else gl_FragColor = vec4(vc, f * va); }`;
  const VS_LN = `attribute vec3 p; attribute vec4 c; uniform mat4 mvp; varying vec4 vc; void main(){ gl_Position = mvp * vec4(p, 1.0); vc = c; }`;
  const FS_LN = `precision mediump float; varying vec4 vc; uniform float gain; void main(){ gl_FragColor = vec4(vc.rgb * vc.a * gain, 1.0); }`;
  const VS_TX = `attribute vec3 p; attribute vec2 uv; uniform mat4 mvp; varying vec2 v; void main(){ gl_Position = mvp * vec4(p, 1.0); v = uv; }`;
  const FS_TX = `precision mediump float; varying vec2 v; uniform sampler2D t; uniform float gain; void main(){ vec4 c = texture2D(t, v); gl_FragColor = vec4(c.rgb, c.a * gain); }`;

  let lastCam = null, lastKey = '';

  // ---------------------------------------------------------------- the stage: a canvas + a label layer, owned by this layer (core.js L.stage hook)
  class GLStage {
    constructor(host) {
      this.three = true; this.host = host; this.layer = null; this.dead = false;
      this.canvas = document.createElement('canvas'); this.canvas.className = 's3-canvas'; this.canvas.tabIndex = 0;
      this.canvas.setAttribute('role', 'application'); this.canvas.setAttribute('aria-label', tx('canvas_l'));
      this.gl = this.canvas.getContext('webgl', { antialias: true, premultipliedAlpha: false });
      if (!this.gl) throw new Error('no webgl');
      host.classList.add('s3-stage'); host.appendChild(this.canvas);
      this.ui = document.createElement('div'); this.ui.className = 's3-overlay'; host.appendChild(this.ui);
      this.w = 1; this.h = 1; this.dpr = 1;
      this.ro = new ResizeObserver(() => this.resize()); this.ro.observe(host);
      this.resize();
    }
    resize() { const r = this.host.getBoundingClientRect(); this.dpr = Math.min(2, window.devicePixelRatio || 1); this.w = Math.max(120, Math.round(r.width)); this.h = Math.max(120, Math.round(r.height));
      this.canvas.width = this.w * this.dpr; this.canvas.height = this.h * this.dpr; this.canvas.style.width = this.w + 'px'; this.canvas.style.height = this.h + 'px'; this.gl.viewport(0, 0, this.canvas.width, this.canvas.height); this.redraw(); }
    setLayer(l) { this.layer = l; if (l && l.start) l.start(); }
    zoomBy(f) { if (this.layer && this.layer.zoomBy) this.layer.zoomBy(f); }
    fit() { if (this.layer && this.layer.fit) this.layer.fit(); }
    redraw() { if (this.layer && this.layer.dirty) this.layer.dirty(); }
    centerWorld() { return [0, 0]; }
    destroy() { this.dead = true; this.ro.disconnect(); if (this.layer && this.layer.stop) this.layer.stop(); this.host.classList.remove('s3-stage'); this.canvas.remove(); this.ui.remove(); }
  }

  G.register('space', {
    async load(id, opts) {
      opts = opts || {};
      const s = G.state;
      const view = s.view === 'author' ? 'author' : '';
      let d = null;
      try { d = await G.fetchJson(G.api({ layer: 'space3d', view }), 30000); } catch (e) { d = null; }
      if (d && d.ok && d.layer === 'space3d') return d;
      return OLD.load(id, opts);                                  // the payload failed: the 2D map still answers
    },
    stage(el, d) {
      if (!d || d.layer !== 'space3d') return null;
      try { return new GLStage(el); } catch (e) { console.warn('[space3d] no WebGL stage', e); return null; }
    },
    make(stage, d, X) {
      if (!stage.three || d.layer !== 'space3d') return OLD.make(stage, d, X);
      return build(stage, d, X);
    }
  });

  function build(stage, D, X) {
    const gl = stage.gl, cv = stage.canvas, UI = stage.ui, G_ = G;
    const n = D.n_known, nu = D.unk.length / 3, N = n + nu, arm = D.layout === 'armband', BD = D.backdrop;
    // GALSHAPE 12-22 · the shape is this world's own (server: backdrop.look). The surveyed region is a patch of that galaxy in BOTH layouts: an old round world keeps every distance
    // and only sits at a place on the disc instead of pretending to be the whole galaxy
    const LOOK = BD.look || BD.shape, SPIRAL = LOOK === 'barred' || LOOK === 'tidal' || LOOK === 'flocculent' || /^spiral/.test(LOOK);
    // the surveyed region always lies INSIDE the star band it belongs to (owner 12-22): the galaxy is as big as it takes for the band to be wider than the region, F0 = where on the disc
    const HALF = (() => { let m = 60; const w = a => { for (let i = 0; i < a.length; i++) m = Math.max(m, Math.abs(a[i])); }; w(D.x); for (let u = 0; u < D.unk.length; u += 3) m = Math.max(m, Math.abs(D.unk[u])); return m; })();
    const F0 = { ring: 0.58, barring: 0.55, elliptical: 0.24, lenticular: 0.27, irregular: 0.28, polar: 0.2, flocculent: 0.45 }[LOOK] || 0.5;
    const R_BG = Math.max(1650, HALF / 0.045), SC = R_BG / 1650;
    const ZMIN = 5, ZMAX = R_BG * 3.15, D_GAL = R_BG * 2.06;
    const key = D.layout + '|' + N + '|' + BD.seed + '|' + LOOK;

    // ---- the data in one index space: 0..n-1 = systems the PC knows, n.. = anonymous positions
    const RX = new Float32Array(N), RZ = new Float32Array(N), YS = new Float32Array(N);
    for (let k = 0; k < n; k++) { RX[k] = D.x[k]; RZ[k] = D.z[k]; YS[k] = D.y[k]; }
    for (let u = 0; u < nu; u++) { RX[n + u] = D.unk[3 * u]; RZ[n + u] = D.unk[3 * u + 1]; YS[n + u] = D.unk[3 * u + 2]; }
    const NAME = D.n, LOW = NAME.map(s => s.toLowerCase());
    const STARS = D.stars.map(s => ({ id: s[0], th: s[1], col: hex(s[2]) }));
    const SECS = D.sectors.map(s => ({ n: s[0], c: s[3] }));
    const FACN = {}; for (const f of D.factions) FACN[f.id] = f.name;
    const PINS = {}; for (const [k, id] of D.pins) PINS[k] = id;
    const sysId = k => PINS[k] || 'cs' + D.i[k];
    const isFr = k => k < n && (D.fl[k] & 16) > 0;
    const TYPES = D.marks.types;                                   // [id, icon, th, zoom_ly, tiers]
    const MARKS = {}; for (const [k, t, f] of D.marks.rows) (MARKS[k] = MARKS[k] || []).push([f, t]);
    const MARK_LIST = D.marks.rows.map(r => [r[0], r[2], r[1]]).sort((a, b) => TYPES[b[2]][3] - TYPES[a[2]][3]);
    const TT = D.tier_table;
    const held = D.tiers.map((h, ix) => Object.assign({ ix, on: true }, h));
    const CHOKE_E = new Set(), CHOKE_INFO = {}, CHOKE_LIST = (D.choke || []).slice().sort((a, b) => b[2] - a[2]);
    for (const [a, b, s] of CHOKE_LIST) { CHOKE_E.add(Math.min(a, b) + ',' + Math.max(a, b)); CHOKE_INFO[a] = Math.max(CHOKE_INFO[a] || 0, s); CHOKE_INFO[b] = Math.max(CHOKE_INFO[b] || 0, s); }
    const EDGES = []; for (let e = 0; e < D.edges.length; e += 3) EDGES.push([D.edges[e], D.edges[e + 1], D.edges[e + 2]]);
    const hereK = D.here ? D.here.k : -1;
    let alive = true, needs = true;
    const dirty = () => { needs = true; };

    // ---- what the ticked held maps show
    const hOn = () => held.filter(h => h.on);
    const laneOK = cls => cls === 0 || hOn().some(h => ((TT[h.tier] || {}).lanes || []).some(l => LANE_CLS[l] === cls));
    const frontierOK = () => hOn().some(h => ((TT[h.tier] || {}).fc || 0) > 0);
    const visSys = k => k < n && (!isFr(k) || frontierOK());
    function markTier(f, t) {
      const tiers = TYPES[t][4] || [];
      if (tiers.includes('public')) return 'public';
      const h = hOn().find(h => tiers.includes(h.tier) && (!((TT[h.tier] || {}).per_faction) || f < 0 || h.faction === f || h.faction == null));
      return h ? h.tier : null;
    }
    const tierCls = tr => tr === 'public' ? 'pub' : (TIER_CLS[tr] || 'pub');

    // ---- GL helpers
    function prog(vs, fs) {
      const p = gl.createProgram();
      for (const [t, s] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) { const sh = gl.createShader(t); gl.shaderSource(sh, s); gl.compileShader(sh); if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(sh)); gl.attachShader(p, sh); }
      gl.linkProgram(p); return p;
    }
    const PT = prog(VS_PT, FS_PT), LN = prog(VS_LN, FS_LN), TXP = prog(VS_TX, FS_TX);
    const U = {}; const uni = (p, nm) => { const k = (p === PT ? 'P' : p === LN ? 'L' : 'T') + nm; return U[k] || (U[k] = gl.getUniformLocation(p, nm)); };
    const bufs = [];
    function buf(arr) { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.STATIC_DRAW); bufs.push(b); return b; }
    function free(b) { if (!b) return; for (const k of ['p', 'c', 's', 'a', 'uv']) if (b[k]) { gl.deleteBuffer(b[k]); const i = bufs.indexOf(b[k]); if (i >= 0) bufs.splice(i, 1); } }
    function attr(p, name, b, k) { const l = gl.getAttribLocation(p, name); if (l < 0) return; gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, k, gl.FLOAT, false, 0, 0); }
    const WP = new Float32Array(N * 3);
    const W = i => [WP[3 * i], WP[3 * i + 1], WP[3 * i + 2]];
    function lineBuf(pairs, colOf) { const lp = [], lc = []; for (const [i, j, k] of pairs) { lp.push(...W(i), ...W(j)); const c = colOf(k); lc.push(...c, ...c); } return { n: lp.length / 3, p: buf(lp), c: buf(lc) }; }

    // ---- the whole galaxy + the region laid along one arm (armband) or straight on the disc
    const ARM = { rot0: BD.rot0, twist: BD.twist, bar: BD.bar };
    const armAt = f => { const a = ARM.rot0 + f * ARM.twist + (ARM.bar ? 0.5 : 0), rr = f * R_BG + ARM.bar * R_BG * 0.6 * (1 - f); return [Math.cos(a) * rr, Math.sin(a) * rr]; };
    function placeRegion() {
      if (!arm) { const c = armAt(F0); for (let i = 0; i < N; i++) { WP[3 * i] = c[0] + RX[i]; WP[3 * i + 1] = YS[i]; WP[3 * i + 2] = c[1] + RZ[i]; } return; }
      const f0 = F0, h = 1e-3, A = armAt(f0 + h), B = armAt(f0 - h), L = Math.hypot(A[0] - B[0], A[1] - B[1]) / (2 * h);
      for (let i = 0; i < N; i++) {
        const along = RZ[i], across = RX[i], f = f0 + along / L;
        const c = armAt(f), c2 = armAt(f + h), tx_ = c2[0] - c[0], tz = c2[1] - c[1], tl = Math.hypot(tx_, tz);
        WP[3 * i] = c[0] - tz / tl * across; WP[3 * i + 1] = YS[i]; WP[3 * i + 2] = c[1] + tx_ / tl * across;
      }
    }
    function makeBackground() {
      const r = rng(BD.seed), arms = BD.arms, bar = BD.bar;
      placeRegion();
      // painted stars keep out of the surveyed ground only (dense cells of real systems); the thin frontier around it melts into the band, so no dark moat
      const occ = new Set(), DC = new Map(), dk = i => Math.floor(WP[3 * i] / 36) + ',' + Math.floor(WP[3 * i + 2] / 36); for (let i = 0; i < N; i++) { const k = dk(i); DC.set(k, (DC.get(k) || 0) + 1); }
      const cnt = [...DC.values()].sort((a, b) => a - b), dense = (cnt[Math.floor(cnt.length * 0.6)] || 0) * 0.45; for (let i = 0; i < N; i++) if (DC.get(dk(i)) >= dense) occ.add(Math.floor(WP[3 * i] / 12) + ',' + Math.floor(WP[3 * i + 2] / 12));
      const TEMP = [[.66, .76, 1], [.86, .9, 1], [1, .97, .9], [1, .9, .72], [1, .78, .58]];
      const pos = [], col = [], siz = [], alp = [], haze = [];
      const q0 = [0, 0, 0, 0, 0], TAU = 6.2831853, R = R_BG;                                     // q0 = x, y, z, warmth, dimness of the star being placed
      const put = (x, y, z, w, d) => { q0[0] = x; q0[1] = y; q0[2] = z; q0[3] = w; q0[4] = d; };
      const bulge = (k, flat) => { const rr = Math.abs(gauss(r)) * R * k, a = r() * TAU; put(Math.cos(a) * rr, gauss(r) * R * k * flat, Math.sin(a) * rr * 0.85, 2, 1); };
      const disc = (scale, thick, w, d) => { const rr = Math.min(R * 1.08, -Math.log(1 - r() * 0.985) * R * scale), a = r() * TAU; put(Math.cos(a) * rr, gauss(r) * thick * SC, Math.sin(a) * rr, w, d); };
      const armStar = (n, tw, wide) => { const k = Math.floor(r() * n), d = Math.pow(r(), 0.8) * R, f = d / R, a = ARM.rot0 + k * TAU / n + f * tw + gauss(r) * (0.2 * (1 - f) + 0.06) * wide + (bar ? 0.5 : 0), rr = d + bar * R * 0.6 * (1 - f); put(Math.cos(a) * rr, gauss(r) * (10 + 34 * (1 - f)) * SC, Math.sin(a) * rr, 0, 1); if (r() < 0.012) haze.push([q0[0], q0[1], q0[2], 0]); };
      const ringStar = (at, w, warm) => { const a = r() * TAU, rr = R * (at + gauss(r) * w); put(Math.cos(a) * rr, gauss(r) * 14 * SC, Math.sin(a) * rr, warm, 1); if (r() < 0.008) haze.push([q0[0], q0[1], q0[2], 0]); };
      const barStar = (len, wide) => { const u = (r() * 2 - 1) * R * len; put(u, gauss(r) * 16 * SC, gauss(r) * R * wide, 1.5, 1); };
      const spots = Array.from({ length: LOOK === 'irregular' ? 26 : 150 }, () => { const a = r() * TAU, d = Math.sqrt(r()) * (LOOK === 'irregular' ? 0.75 : 0.95) * R; return [Math.cos(a) * d, Math.sin(a) * d, a, (0.35 + r()) * R, d]; });
      const c0 = armAt(F0), side = Math.atan2(c0[1], c0[0]);
      const twin = [Math.cos(side + 2.7) * R * 1.32, R * 0.12, Math.sin(side + 2.7) * R * 1.32];                             // the companion of a pair stands on the far side from the PC
      const home = () => { const f = F0 + gauss(r) * 0.085, c = armAt(f); put(c[0] + gauss(r) * R * 0.036, gauss(r) * 16 * SC, c[1] + gauss(r) * R * 0.036, 0, 1); if (r() < 0.01) haze.push([q0[0], q0[1], q0[2], 0]); };      // the piece of star band the PC's region lives in, for shapes made of loose patches
      const SHAPES = {
        spiral(t) { if (t < 0.15) bulge(0.11, 0.36); else if (bar && t < 0.23) barStar(bar, 0.035); else if (t < 0.7) armStar(arms, ARM.twist, 1); else disc(0.3, 22, 1, 0.55); },
        flocculent(t) {                                          // many short torn pieces of arm, no grand design
          if (t < 0.1) bulge(0.07, 0.4); else if (t < 0.18) home(); else if (t < 0.66) { const k = spots[Math.floor(Math.pow(r(), 1.2) * spots.length)], u = gauss(r) * 0.2 * (0.5 + 200 * SC / Math.max(150 * SC, k[4])), rr = k[4] * (1 + u * 0.34) + gauss(r) * 20 * SC, a = k[2] + u; put(Math.cos(a) * rr, gauss(r) * 16 * SC, Math.sin(a) * rr, 0, 1); if (r() < 0.01) haze.push([q0[0], q0[1], q0[2], r() < 0.3 ? 1 : 0]); } else disc(0.32, 24, 1, 0.6); },
        ring(t) { if (t < 0.24) bulge(0.085, 0.75); else if (t < 0.86) ringStar(0.58, 0.075, 0); else disc(0.4, 20, 1, 0.35); },
        barring(t) { if (t < 0.12) bulge(0.08, 0.4); else if (t < 0.28) barStar(0.5, 0.04); else if (t < 0.68) ringStar(0.55, 0.045, 0.3); else if (t < 0.84) { const u = r(), a = Math.floor(r() * 2) * Math.PI + u * 2.4 + gauss(r) * 0.1, rr = R * (0.55 + 0.45 * u); put(Math.cos(a) * rr, gauss(r) * 14 * SC, Math.sin(a) * rr, 0, 0.8); if (r() < 0.006) haze.push([q0[0], q0[1], q0[2], 0]); } else disc(0.3, 20, 1, 0.4); },
        lenticular(t) { if (t < 0.34) bulge(0.15, 0.55); else if (t < 0.92) disc(0.26, 16, 1.7, 0.85); else ringStar(0.72, 0.04, 1.4); },
        elliptical() { const u = Math.min(0.96, r()), rr = R * 0.21 * Math.pow(1 / (Math.pow(u, -0.5) - 0.98), 0.62), a = r() * TAU, v = r() * 2 - 1, w = Math.sqrt(1 - v * v), k = rr > R * 1.15 ? R * 0.3 * r() : rr; put(Math.cos(a) * w * k, v * k * 0.5, Math.sin(a) * w * k * 0.74, 2.4, 0.8); },
        irregular(t) {                                           // no centre to speak of: patches and star-forming clouds, thrown to one side
          if (t < 0.09) home(); else if (t < 0.62) { const k = spots[Math.floor(Math.pow(r(), 1.5) * spots.length)], w = k[3] * 0.1; put(k[0] + gauss(r) * w * 1.5 + R * 0.1, gauss(r) * 40 * SC, k[1] + gauss(r) * w, 0, 1); if (r() < 0.012) haze.push([q0[0], q0[1], q0[2], r() < 0.55 ? 1 : 0]); } else if (t < 0.72) { const u = gauss(r); put(u * R * 0.3 + R * 0.08, gauss(r) * 30 * SC, u * R * 0.12 + gauss(r) * R * 0.06, 1, 0.9); } else { const rr = Math.abs(gauss(r)) * R * 0.5, a = r() * TAU; put(Math.cos(a) * rr * 1.2, gauss(r) * 46 * SC, Math.sin(a) * rr * 0.85, 0.8, 0.6); } },
        tidal(t) {                                               // two galaxies passing: a bridge between them and a long tail thrown out behind
          if (t < 0.13) bulge(0.1, 0.4); else if (t < 0.48) armStar(2, ARM.twist, 1.15); else if (t < 0.64) disc(0.28, 22, 1, 0.55);
          else if (t < 0.78) { const rr = Math.abs(gauss(r)) * R * 0.13, a = r() * TAU, y = gauss(r) * R * 0.03; put(twin[0] + Math.cos(a) * rr, twin[1] + Math.sin(a) * rr * 0.6 + y, twin[2] + Math.sin(a) * rr * 0.7, 1.6, 1); }
          else if (t < 0.89) { const u = r(), b = side + 2.7 - 0.5 * Math.sin(u * Math.PI), rr = R * (0.35 + 0.97 * u); put(Math.cos(b) * rr + gauss(r) * 34 * SC, twin[1] * u + gauss(r) * 20 * SC, Math.sin(b) * rr + gauss(r) * 34 * SC, 0.2, 0.7); if (r() < 0.01) haze.push([q0[0], q0[1], q0[2], 0]); }
          else { const u = Math.pow(r(), 0.8), b = side - 1.1 - u * 1.5, rr = R * (0.8 + 0.85 * u); put(Math.cos(b) * rr + gauss(r) * (24 + 70 * u) * SC, R * 0.18 * u * u + gauss(r) * 24 * SC, Math.sin(b) * rr + gauss(r) * (24 + 70 * u) * SC, 0, 0.7); } },
        polar(t) {                                               // a disc wearing a second ring of stars that stands upright
          if (t < 0.2) bulge(0.09, 0.7); else if (t < 0.7) disc(0.2, 15, 1.5, 0.8); else { const a = r() * TAU, rr = R * (0.74 + gauss(r) * 0.05), h = Math.cos(a) * rr, o = gauss(r) * 18 * SC, b = side + Math.PI / 2; put(Math.cos(b) * h - Math.sin(b) * o, Math.sin(a) * rr, Math.sin(b) * h + Math.cos(b) * o, 0, 0.95); if (r() < 0.007) haze.push([q0[0], q0[1], q0[2], r() < 0.2 ? 1 : 0]); } }
      };
      const GC_ = R * 0.03, BANDH = new Map();                     // where the galaxy's own stars are, counted before the surveyed ground is cleared (read by the probe inBand)
      const shape = SHAPES[LOOK] || SHAPES.spiral;
      for (let i = 0; i < 260000; i++) {
        shape(r()); const x = q0[0], y = q0[1], z = q0[2], warm = q0[3]; if (Math.abs(y) < R * 0.15) { const k = Math.floor(x / GC_) + ',' + Math.floor(z / GC_); BANDH.set(k, (BANDH.get(k) || 0) + 1); }
        if (Math.abs(y) < 60 && occ.has(Math.floor(x / 12) + ',' + Math.floor(z / 12))) continue;
        const ti = Math.min(4, Math.floor(r() * 3.2 + warm * r()));
        pos.push(x, y, z); col.push(...TEMP[ti]); siz.push((0.9 + Math.pow(r(), 3) * 1.8) * Math.min(1, SC)); alp.push((0.35 + r() * 0.6) * q0[4]);
      }
      const nBand = siz.length;
      if (N) for (let i = 0; i < 24000; i++) {                   // the band goes on right up to the edge of the region: neighbours nobody has surveyed
        const k = Math.floor(r() * N), w = HALF * (0.12 + 0.75 * r() * r()), x = WP[3 * k] + gauss(r) * w, z = WP[3 * k + 2] + gauss(r) * w; if (occ.has(Math.floor(x / 12) + ',' + Math.floor(z / 12))) continue;
        pos.push(x, gauss(r) * 14, z); col.push(...TEMP[Math.min(4, Math.floor(r() * 3.4))]); siz.push(0.9 + Math.pow(r(), 3) * 1.6); alp.push(0.3 + r() * 0.5);
      }
      const gp = [], gc = [], gs = [], ga = [];
      const glow = (p, c, s, a) => { gp.push(p[0], p[1], p[2]); gc.push(...c); gs.push(s); ga.push(a); };
      const CORE = { elliptical: [0.5, 0.75], lenticular: [0.34, 0.75], ring: [0.2, 0.85], irregular: [0.24, 0.22], flocculent: [0.14, 0.5], polar: [0.22, 0.8] }[LOOK] || [0.2, 0.6];
      glow([0, 0, 0], [1, .8, .55], R_BG * CORE[0], CORE[1]); if (LOOK !== 'irregular') glow([0, 0, 0], [1, .92, .8], R_BG * 0.06, 0.9);
      glow([0, 0, 0], LOOK === 'elliptical' || LOOK === 'lenticular' ? [.62, .5, .36] : [.32, .4, .7], R_BG * 1.15, LOOK === 'ring' ? 0.07 : 0.16);
      if (LOOK === 'tidal') { glow(twin, [1, .8, .55], R_BG * 0.16, 0.6); glow(twin, [1, .92, .8], R_BG * 0.05, 0.8); }
      for (const h of haze) glow(h, h[3] || r() < 0.12 ? [.9, .45, .7] : [.42, .52, .95], (90 + r() * 120) * SC, 0.022);
      const sp = [], sc = [], ss = [], sa = [];
      for (let i = 0; i < 9000; i++) { const u = r() * 2 - 1, a = r() * 6.283, q = Math.sqrt(1 - u * u); { const D1 = 15000 * Math.max(1, SC); sp.push(q * Math.cos(a) * D1, u * D1, q * Math.sin(a) * D1); } sc.push(...TEMP[Math.floor(r() * 5)]); ss.push(1); sa.push(0.25 + r() * 0.6); }
      // far galaxies in the sky, every one a kind of its own (disc / edge-on / ball / ring / pair), so the dark is not just dots
      for (let g = 0; g < 34; g++) {
        const u = r() * 2 - 1, a0 = r() * TAU, w = Math.sqrt(1 - u * u), D0 = 14000 * Math.max(1, SC), c = [w * Math.cos(a0) * D0, u * D0, w * Math.sin(a0) * D0], kind = g % 6, big = (90 + Math.pow(r(), 2) * 420) * Math.max(1, SC), warmG = kind === 2 || r() < 0.3;
        let ax = [r() - 0.5, r() - 0.5, r() - 0.5], ay = [r() - 0.5, r() - 0.5, r() - 0.5]; const nrm = v => { const l = Math.hypot(...v) || 1; return v.map(q => q / l); }; ax = nrm(ax); const dt = ax[0] * ay[0] + ax[1] * ay[1] + ax[2] * ay[2]; ay = nrm(ay.map((q, i) => q - ax[i] * dt)); const sq = kind === 1 ? 0.12 : kind === 2 ? 0.7 : 0.35 + r() * 0.6, tw = 4 + r() * 3;
        const n0 = Math.round(120 + big * 0.55 / Math.max(1, SC)); for (let i = 0; i < n0; i++) { let d = Math.pow(r(), 1.4), a = r() * TAU, ox = 0; if (kind === 0 || kind === 3) a = Math.floor(r() * 2) * Math.PI + d * tw + gauss(r) * 0.25; if (kind === 4) d = r() < 0.25 ? r() * 0.18 : 0.8 + gauss(r) * 0.07; if (kind === 5 && r() < 0.4) { d *= 0.45; ox = 1.1; } const px = (Math.cos(a) * d + ox) * big, py = Math.sin(a) * d * big * sq; sp.push(c[0] + ax[0] * px + ay[0] * py, c[1] + ax[1] * px + ay[1] * py, c[2] + ax[2] * px + ay[2] * py); sc.push(...(warmG || d < 0.25 ? [1, .86, .66] : [.72, .82, 1])); ss.push(1); sa.push(0.16 + 0.3 * (1 - d)); }
        glow(c, warmG ? [1, .82, .6] : [.7, .78, 1], big * 0.9, 0.2);
      }
      return { nBand, band: { h: BANDH, c: GC_ }, bp: new Float32Array(pos), b: { n: siz.length, p: buf(pos), c: buf(col), s: buf(siz), a: buf(alp) }, g: { n: gs.length, p: buf(gp), c: buf(gc), s: buf(gs), a: buf(ga) }, sky: { n: ss.length, p: buf(sp), c: buf(sc), s: buf(ss), a: buf(sa) } };
    }

    // ---- territory: ONE texture on the galactic plane (armband only - a disc world has no sectors, so none is painted)
    let TER = null;
    function computeTerritory() {
      // splat each system's gaussian into a grid (a precomputed kernel), once for the total and once per sector / per faction: the winner of each pixel keeps its label
      let x0 = 1e9, x1 = -1e9, z0 = 1e9, z1 = -1e9; const mem = [];
      for (let i = 0; i < n; i++) { if (D.sec[i] < 0 || isFr(i)) continue; mem.push(i); x0 = Math.min(x0, WP[3 * i]); x1 = Math.max(x1, WP[3 * i]); z0 = Math.min(z0, WP[3 * i + 2]); z1 = Math.max(z1, WP[3 * i + 2]); }
      if (!mem.length) return;
      x0 -= 24; x1 += 24; z0 -= 24; z1 += 24;
      let PX = 1.7; while ((x1 - x0) * PX > 4096 || (z1 - z0) * PX > 4096 || (x1 - x0) * (z1 - z0) * PX * PX > 620000) PX *= 0.93;
      const w = Math.ceil((x1 - x0) * PX), h = Math.ceil((z1 - z0) * PX), Rp = Math.ceil(13 * PX), KS = 2 * Rp + 1, sig2 = 2 * 4.3 * 4.3, thr = 0.3;
      const kern = new Float32Array(KS * KS);
      for (let dy = -Rp; dy <= Rp; dy++) for (let dx = -Rp; dx <= Rp; dx++) { const d2 = (dx * dx + dy * dy) / (PX * PX); kern[(dy + Rp) * KS + dx + Rp] = d2 > 169 ? 0 : Math.exp(-d2 / sig2); }
      const T = new Float32Array(w * h), Wk = new Float32Array(w * h);
      const splat = (i, arr, box) => { const px = Math.floor((WP[3 * i] - x0) * PX), pz = Math.floor((WP[3 * i + 2] - z0) * PX);
        for (let dy = -Rp; dy <= Rp; dy++) { const y = pz + dy; if (y < 0 || y >= h) continue; for (let dx = -Rp; dx <= Rp; dx++) { const x = px + dx; if (x < 0 || x >= w) continue; arr[y * w + x] += kern[(dy + Rp) * KS + dx + Rp]; } }
        if (box) { box[0] = Math.min(box[0], pz - Rp); box[1] = Math.max(box[1], pz + Rp); } };
      for (const i of mem) splat(i, T);
      const labelPass = (groupOf, nothing) => {
        const groups = new Map(); for (const i of mem) { const g = groupOf(i); let a = groups.get(g); if (!a) groups.set(g, a = []); a.push(i); }
        const best = new Float32Array(w * h), lab = new Int16Array(w * h).fill(nothing);
        for (const [g, list] of groups) { const box = [1e9, -1e9]; for (const i of list) splat(i, Wk, box); const y0 = Math.max(0, box[0]), y1 = Math.min(h - 1, box[1]);
          for (let k = y0 * w; k < (y1 + 1) * w; k++) { const v = Wk[k]; if (v > 0) { if (v > best[k]) { best[k] = v; lab[k] = g; } Wk[k] = 0; } } }
        return lab;
      };
      const secLab = labelPass(i => D.sec[i], -1), facLab = labelPass(i => D.own[i], -2);
      const secL = new Int16Array(w * h).fill(-1), facL = new Int8Array(w * h).fill(-2);
      for (let k = 0; k < w * h; k++) if (T[k] >= thr) { secL[k] = secLab[k]; facL[k] = facLab[k]; }
      { const seen = new Uint8Array(w * h), q = new Int32Array(w * h), MIN = Math.round(1200 * PX * PX);
        for (let st = 0; st < w * h; st++) { if (seen[st] || secL[st] < 0) continue; const f = facL[st]; let m = 0, qh = 0; q[m++] = st; seen[st] = 1; const nbc = {};
          while (qh < m) { const v = q[qh++], x = v % w, y = (v / w) | 0;
            for (const u of [x > 0 ? v - 1 : -1, x < w - 1 ? v + 1 : -1, y > 0 ? v - w : -1, y < h - 1 ? v + w : -1]) { if (u < 0 || secL[u] < 0) continue;
              if (facL[u] !== f) { nbc[facL[u]] = (nbc[facL[u]] || 0) + 1; continue; } if (!seen[u]) { seen[u] = 1; q[m++] = u; } } }
          if (m < MIN) { const to = Object.keys(nbc).sort((a, b) => nbc[b] - nbc[a])[0]; if (to !== undefined) for (let k = 0; k < m; k++) facL[q[k]] = +to; } } }
      const p = [x0, -0.4, z0, x1, -0.4, z0, x1, -0.4, z1, x0, -0.4, z0, x1, -0.4, z1, x0, -0.4, z1], uv = [0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1];
      TER = { w, h, PX, secL, facL, texF: gl.createTexture(), texS: gl.createTexture(), p: buf(p), uv: buf(uv) };
      paintTerritory();
    }
    function upload(tex, cvs) {
      const sm = document.createElement('canvas'); sm.width = cvs.width; sm.height = cvs.height; const sx = sm.getContext('2d'); sx.filter = 'blur(0.9px)'; sx.drawImage(cvs, 0, 0);
      gl.bindTexture(gl.TEXTURE_2D, tex); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, sm);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    }
    function paintTerritory() {
      const { w, h, PX, secL, facL } = TER;
      const mk = () => { const c = document.createElement('canvas'); c.width = w; c.height = h; const x = c.getContext('2d'); return [c, x, x.createImageData(w, h)]; };
      const [cF, xF, iF] = mk(), [cS, xS, iS] = mk(), dF = iF.data, dS = iS.data;
      const S = (x, y) => (x < 0 || y < 0 || x >= w || y >= h) ? -1 : secL[y * w + x], F = (x, y) => (x < 0 || y < 0 || x >= w || y >= h) ? -2 : facL[y * w + x];
      const HALO = Math.max(3, Math.round(4.1 * PX)), dist = new Uint8Array(w * h).fill(255), q = new Int32Array(w * h); let m = 0, qh = 0;
      for (let k = 0; k < w * h; k++) if (secL[k] >= 0) { dist[k] = 0; q[m++] = k; }
      while (qh < m) { const v = q[qh++], dv = dist[v]; if (dv >= HALO) continue; const x = v % w;
        for (const u of [x > 0 ? v - 1 : -1, x < w - 1 ? v + 1 : -1, v - w, v + w]) if (u >= 0 && u < w * h && dist[u] > dv + 1) { dist[u] = dv + 1; q[m++] = u; } }
      const fbd = new Uint8Array(w * h);                           // faction border: a pixel within ~1.3 ly of a different faction / the outside
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const k = y * w + x, f = facL[k]; if (secL[k] < 0) continue;
        if ((x + 1 < w && facL[k + 1] !== f) || (x + 1 >= w) || (y + 1 < h && facL[k + w] !== f) || (y + 1 >= h) || x === 0 || y === 0 || (x > 0 && facL[k - 1] !== f) || (y > 0 && facL[k - w] !== f)) fbd[k] = 1; }
      { const src = fbd.slice(); const r = PX > 1.3 ? 2 : 1;
        for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { if (!src[y * w + x]) continue; for (let dy = -r; dy <= r; dy++) { const yy = y + dy; if (yy < 0 || yy >= h) continue; for (let dx = -r; dx <= r; dx++) { const xx = x + dx; if (xx >= 0 && xx < w) fbd[yy * w + xx] = 1; } } } }
      const put = (d, o, c, a) => { d[o] = c[0] * 255; d[o + 1] = c[1] * 255; d[o + 2] = c[2] * 255; d[o + 3] = a * 255; };
      for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
        const k = y * w + x, o = k * 4, s = secL[k];
        if (s < 0) { const dd = dist[k]; if (dd > 0 && dd <= HALO) put(dF, o, [.62, .82, 1], 0.55 * (1 - (dd - 1) / HALO)); continue; }
        const f = facL[k];
        if (f >= 0) {
          const fb = fbd[k];
          if (fb) put(dF, o, FAC_COL[f % FAC_COL.length].map(v => Math.min(1, v * 1.15)), 0.95); else put(dF, o, FAC_COL[f % FAC_COL.length], 0.15);
        }
        const a = S(x + 1, y), b = S(x, y + 1);
        if ((a >= 0 && a !== s) || (b >= 0 && b !== s)) put(dS, o, [.92, .95, 1], 0.6);
      }
      xF.putImageData(iF, 0, 0); xS.putImageData(iS, 0, 0); upload(TER.texF, cF); upload(TER.texS, cS);
    }

    // ---- stars + lanes (rebuilt when a held map is ticked / unticked)
    let G0 = null, PB = null, LB = null, WB = null, RB = null, RP = null, HB = null, SEC_C = [], FAC_C = {};
    const BIG = new Set(['red_giant', 'star_o', 'star_b', 'supergiant']);
    function buildStars() {
      free(PB);
      const p = [], c = [], s = [], a = [];
      for (let i = 0; i < N; i++) {
        p.push(...W(i));
        if (i >= n) { c.push(.74, .8, .9); s.push(1.3); a.push(0.42); continue; }
        if (!visSys(i)) { c.push(0, 0, 0); s.push(0.01); a.push(0); continue; }
        const st = D.col[i] >= 0 ? STARS[D.col[i]] : null, kid = st ? st.id : '';
        if (!st) { c.push(.74, .82, .95); s.push(1.5); a.push(D.s[i] === 1 ? 0.55 : 0.8); continue; }
        c.push(...st.col); s.push((D.fl[i] & 1) ? 2.4 : BIG.has(kid) ? 2.0 : 1.5); a.push(isFr(i) ? 0.85 : 1);
      }
      PB = { n: N, p: buf(p), c: buf(c), s: buf(s), a: buf(a) };
    }
    function visEdges() { return EDGES.filter(e => visSys(e[0]) && visSys(e[1]) && (e[2] & 8 || laneOK((e[2] >> 1) & 3))); }
    function buildLanes() {
      free(LB);
      free(WB); const wp = [], wc = [];                            // wormhole / long lanes: thin dashed violet, low alpha, never the chokepoint style
      for (const e of visEdges()) { if (!(e[2] & 8)) continue; const a = W(e[0]), b = W(e[1]), L = Math.hypot(b[0] - a[0], b[2] - a[2]) || 1, ND = Math.max(2, Math.round(L / 6));
        for (let k = 0; k < ND; k++) { const t0 = k / ND, t1 = (k + 0.5) / ND; wp.push(a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0, a[2] + (b[2] - a[2]) * t0, a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1, a[2] + (b[2] - a[2]) * t1); wc.push(.7, .5, 1, .5, .7, .5, 1, .5); } }
      WB = { n: wp.length / 3, p: buf(wp), c: buf(wc) };
      LB = lineBuf(visEdges().filter(e => !(e[2] & 8)).map(e => [e[0], e[1], (e[2] & 1) ? -1 : (e[2] >> 1) & 3]), k => k === -1 ? [1, .58, .18, 2.2] : k === 0 ? [.3, .8, .86, .62] : k === 1 ? [...TIER_COL.corporate, 1.5] : k === 2 ? [...TIER_COL.government, 1.5] : [...TIER_COL.military, 1.8]);
    }
    function buildRegion() {
      buildStars();
      SEC_C = SECS.map(() => [0, 0, 0]); FAC_C = {};
      for (let i = 0; i < n; i++) { if (!visSys(i)) continue; const w = W(i); if (D.sec[i] >= 0) { const q = SEC_C[D.sec[i]]; q[0] += w[0]; q[1] += w[2]; q[2]++; }
        if (D.own[i] >= 0 && !isFr(i)) { const f = FAC_C[D.own[i]] || (FAC_C[D.own[i]] = [0, 0, 0]); f[0] += w[0]; f[1] += w[2]; f[2]++; } }
      computeTerritory(); buildLanes();
    }

    // ---- route planning: only lanes on the maps held (client-side; the engine's own travel is untouched)
    let route = null;
    function dijkstra(src, dst) {
      const adj = Array.from({ length: n }, () => []);
      for (const e of visEdges()) { const cls = (e[2] >> 1) & 3; adj[e[0]].push(e[1], cls); adj[e[1]].push(e[0], cls); }
      const dd = new Float64Array(n).fill(Infinity), prev = new Int32Array(n).fill(-1), sec = new Uint8Array(n), hp = [];
      const len = (i, j) => Math.hypot(RX[i] - RX[j], RZ[i] - RZ[j]);
      const push = (d, v) => { hp.push([d, v]); let k = hp.length - 1; while (k) { const q = (k - 1) >> 1; if (hp[q][0] <= hp[k][0]) break; [hp[q], hp[k]] = [hp[k], hp[q]]; k = q; } };
      const pop = () => { const top = hp[0], last = hp.pop(); if (hp.length) { hp[0] = last; let k = 0; for (;;) { const l = 2 * k + 1, r = l + 1; let m = k; if (l < hp.length && hp[l][0] < hp[m][0]) m = l; if (r < hp.length && hp[r][0] < hp[m][0]) m = r; if (m === k) break; [hp[m], hp[k]] = [hp[k], hp[m]]; k = m; } } return top; };
      dd[src] = 0; push(0, src);
      while (hp.length) { const [d0, v] = pop(); if (d0 > dd[v]) continue; if (v === dst) break;
        const A = adj[v]; for (let k = 0; k < A.length; k += 2) { const w = A[k], nd = d0 + len(v, w); if (nd < dd[w]) { dd[w] = nd; prev[w] = v; sec[w] = A[k + 1] >= 2 ? 1 : 0; push(nd, w); } } }
      if (!isFinite(dd[dst])) return null;
      const path = []; let secret = 0; for (let v = dst; v >= 0; v = prev[v]) { path.push(v); if (sec[v]) secret++; } path.reverse();
      return { path, ly: dd[dst], secret };
    }
    function planTo(dest) {
      free(RB); free(RP); RB = null; RP = null;
      const r = hereK >= 0 ? dijkstra(hereK, dest) : null;
      if (!r) { route = { dest, path: [], ly: 0, secret: 0, none: true }; showRoute(); return; }
      route = Object.assign(r, { dest });
      const pairs = []; for (let k = 0; k + 1 < r.path.length; k++) pairs.push([r.path[k], r.path[k + 1], 0]);
      RB = lineBuf(pairs, () => [.4, .95, 1, 1]);
      const rp = []; for (const v of r.path) rp.push(...W(v)); RP = { n: r.path.length, p: buf(rp), c: buf(r.path.flatMap(() => [.45, .95, 1])), s: buf(r.path.map(() => 2.2)), a: buf(r.path.map(() => 1)) };
      showRoute();
    }
    function clearRoute() { free(RB); free(RP); RB = null; RP = null; route = null; showRoute(); }

    // ---- camera
    const cam = { t: [0, 0, 0], d: D_GAL, yaw: 0.6, goal: null };
    const tiltOf = d => { const z = Math.min(1, Math.max(0, (Math.log(d) - Math.log(40)) / (Math.log(3500 * SC + 40) - Math.log(40)))); return (6 + 56 * z) * Math.PI / 180; };
    let VP = null;
    const eye = () => { const p = tiltOf(cam.d); return [cam.t[0] + cam.d * Math.sin(p) * Math.sin(cam.yaw), cam.t[1] + cam.d * Math.cos(p), cam.t[2] + cam.d * Math.sin(p) * Math.cos(cam.yaw)]; };
    function project(w) { const m = VP, x = m[0] * w[0] + m[4] * w[1] + m[8] * w[2] + m[12], y = m[1] * w[0] + m[5] * w[1] + m[9] * w[2] + m[13], ww = m[3] * w[0] + m[7] * w[1] + m[11] * w[2] + m[15];
      if (ww <= 0.01) return null; return [(x / ww * 0.5 + 0.5) * stage.w, (1 - (y / ww * 0.5 + 0.5)) * stage.h, ww]; }
    function flyTo(t, d) { cam.goal = { t: t.slice(), d: Math.min(ZMAX, Math.max(ZMIN, d)) }; dirty(); }
    const hereW = () => (hereK >= 0 ? W(hereK) : [0, 0, 0]);

    // ---- DOM: toolbar, maps panel, card, route chip, labels
    UI.innerHTML = '<div class="s3-labels"></div>' +
      '<div class="s3-ship" hidden><div class="s3-ring"></div><svg viewBox="-14 -14 28 28" aria-hidden="true"><path d="M0,-12 L8,9 L0,4 L-8,9 Z" fill="#39b4ff" stroke="#e9f7ff" stroke-width="1.4" stroke-linejoin="round"/></svg></div>' +
      '<div class="s3-dest" hidden><div class="s3-ring"></div><svg viewBox="0 0 30 36" aria-hidden="true"><path d="M3,2 L3,35" stroke="#ffd9ec" stroke-width="2.4"/><path d="M4,3 L27,9 L4,16 Z" fill="#ff8fc0" stroke="#fff0f7" stroke-width="1.2"/></svg><span></span></div>' +
      '<button type="button" class="s3-arrow s3-panel" hidden><b><svg viewBox="0 0 12 12" width="16" height="16" aria-hidden="true"><path d="M1,3 L11.5,6 L1,9 Z" fill="#ff8fc0"/></svg></b><span></span></button>' +
      '<div class="s3-top s3-ui"><button type="button" class="s3-btn" data-s3="here"><span aria-hidden="true">&#9679;</span> ' + esc(tx('here')) + '</button>' +
      '<button type="button" class="s3-btn" data-s3="galaxy">' + esc(tx('galaxy')) + '</button>' +
      '<button type="button" class="s3-btn s3-sq" data-s3="in" aria-label="' + esc(G.t('zoom_in')) + '">+</button><button type="button" class="s3-btn s3-sq" data-s3="out" aria-label="' + esc(G.t('zoom_out')) + '">&minus;</button>' +
      '<input class="s3-q" type="search" placeholder="' + esc(tx('search')) + '" aria-label="' + esc(tx('search_l')) + '" autocomplete="off"></div>' +
      '<div class="s3-qres s3-panel" role="listbox" hidden></div>' +
      '<aside class="s3-maps s3-panel s3-ui"></aside><div class="s3-card s3-panel s3-ui" role="status" aria-live="polite" hidden></div><div class="s3-route s3-panel s3-ui" hidden></div>';
    const q$ = s => UI.querySelector(s);
    const LBL = q$('.s3-labels'), shipEl = q$('.s3-ship'), destEl = q$('.s3-dest'), arrowEl = q$('.s3-arrow'), cardEl = q$('.s3-card'), routeEl = q$('.s3-route'), mapsEl = q$('.s3-maps'), qEl = q$('.s3-q'), qres = q$('.s3-qres');
    const pool = [];
    function label(i, txt, cls, x, y, op) { let e = pool[i]; if (!e) { e = pool[i] = document.createElement('div'); LBL.appendChild(e); }
      if (e._t !== txt) { e.textContent = txt; e._t = txt; } const cn = 's3-lb ' + cls; if (e.className !== cn) e.className = cn; e.style.left = x + 'px'; e.style.top = y + 'px'; e.style.opacity = op; e.style.display = ''; }
    const PRIO = []; { const ix = []; for (let i = 0; i < n; i++) ix.push(i); ix.sort((a, b) => ((D.fl[b] >> 1 & 1) - (D.fl[a] >> 1 & 1)) || ((D.fl[b] & 1) - (D.fl[a] & 1))); PRIO.push(...ix); }

    function showRoute() {
      if (!route) { routeEl.hidden = true; return; }
      if (route.none) { routeEl.innerHTML = '<b>' + esc(NAME[route.dest]) + '</b> ' + esc(tx('no_route')) + ' <button type="button" class="s3-btn" data-s3="clr">' + esc(tx('clear')) + '</button>'; routeEl.hidden = false; return; }
      const jumps = route.path.length - 1;
      routeEl.innerHTML = esc(tx('route_to')) + ' <b>' + esc(NAME[route.dest]) + '</b> · ' + jumps + ' ' + esc(tx('jumps')) + ' · ' + route.ly.toFixed(0) + ' ' + esc(tx('ly')) +
        (route.secret ? ' · ' + esc(tx('secret_lanes').replace('{n}', route.secret)) : '') + '<br><button type="button" class="s3-btn" data-s3="see">' + esc(tx('see_dest')) + '</button> <button type="button" class="s3-btn" data-s3="clr">' + esc(tx('clear')) + '</button>';
      routeEl.hidden = false;
    }

    // ---- the maps panel (held tiers + what each tier sees)
    function mapsPanel() {
      const open = mapsEl.dataset.open !== '0';
      let h = '<div class="s3-ph"><b>' + esc(tx('maps')) + '</b><button type="button" class="s3-btn s3-sq" data-s3="fold" aria-expanded="' + open + '" aria-label="' + esc(tx('tgl')) + '">' + (open ? '&minus;' : '+') + '</button></div>';
      if (open) {
        h += '<label class="s3-chk on"><input type="checkbox" checked disabled> ' + esc(tx('pub')) + '</label>';
        for (const hd of held) {
          const row = TT[hd.tier] || {}, f = hd.faction != null ? FACN[hd.faction] : '';
          h += '<label class="s3-chk t-' + (TIER_CLS[hd.tier] || 'pub') + (hd.on ? ' on' : '') + '"><input type="checkbox" data-hold="' + hd.ix + '"' + (hd.on ? ' checked' : '') + '> ' + esc((row.th || hd.tier) + (f ? ' · ' + f : '')) + '</label>';
        }
        h += '<details class="s3-sees"><summary>' + esc(tx('sees')) + '</summary><small class="s3-fine">' + esc(tx('tier_note')) + '</small>';
        for (const [tid, row] of Object.entries(TT)) {
          const extra = [];
          for (const l of row.lanes || []) if (l !== 'public') extra.push(tx('lane_' + l));
          if (row.fc) extra.push(tx('fcl').replace('{n}', row.fc));
          h += '<div class="s3-tl c-' + (TIER_CLS[tid] || 'pub') + '">' + esc(row.th) + '</div><div class="s3-ti">' + esc(extra.join(' · ')) + (extra.length ? ' · ' : '') + esc((row.marks || []).map(m => m[0] + '\uFE0E ' + m[1]).join(' · ')) + '</div>';
        }
        h += '</details>';
      }
      mapsEl.innerHTML = h;
    }
    mapsEl.addEventListener('change', e => {
      const el = e.target.closest('input[data-hold]'); if (!el) return;
      const hd = held[+el.dataset.hold]; hd.on = el.checked; mapsPanel(); buildStars(); buildLanes(); if (route) planTo(route.dest); if (hover >= 0) HB = lineBuf(lanesOf(hover), () => [1, 1, 1, 1]); hideCard(); dirty();
    });

    // ---- the card
    let picked = -1;
    function hideCard() { cardEl.hidden = true; picked = -1; dirty(); }
    function showCard(k, fly) {
      picked = k;
      if (k >= n) { cardEl.innerHTML = '<b>' + esc(tx('unk_title')) + '</b><br>' + esc(tx('unk_body')); cardEl.hidden = false; if (fly) flyTo(W(k), 40); dirty(); return; }
      const st = D.col[k] >= 0 ? STARS[D.col[k]] : null, o = D.own[k];
      let h = '<b>' + esc(NAME[k]) + '</b>' + (k === hereK ? ' · <span class="s3-you">' + esc(G.t('here')) + '</span>' : '') + '<br>' + esc([st ? st.th : '', tx(D.s[k] === 3 ? 'been' : D.s[k] === 1 ? 'rumour' : 'known')].filter(Boolean).join(' · '));
      if (D.s[k] >= 2) h += '<br>' + esc(o >= 0 ? (FACN[o] || '') : tx('nofac')) + (arm ? ' · ' + esc(D.sec[k] >= 0 ? SECS[D.sec[k]].n : tx('frontier')) : '');
      if (CHOKE_INFO[k]) { const m = CHOKE_INFO[k]; h += '<br><span class="s3-ck">&#9670; ' + esc(m >= 150 ? tx('choke_big') : m >= 30 ? tx('choke_mid') : tx('choke_small')) + ' — ' + esc(tx('choke_note').replace('{n}', m.toLocaleString())) + '</span>'; }
      for (const [f, t] of MARKS[k] || []) { const tr = markTier(f, t); if (!tr) continue; h += '<br><span class="m-' + tierCls(tr) + '">' + esc(TYPES[t][1]) + '\uFE0E ' + esc(TYPES[t][2]) + '</span>'; }
      if ((MARKS[k] || []).some(([f, t]) => !markTier(f, t))) h += '<div class="s3-hint">' + esc(tx('hint')) + '</div>';
      if (hereK >= 0 && k !== hereK) h += '<br>' + esc(tx('dist')) + ' ' + Math.hypot(RX[k] - RX[hereK], RZ[k] - RZ[hereK]).toFixed(1) + ' ' + esc(tx('ly'));
      h += '<div class="s3-acts"><button type="button" class="s3-go" data-s3="open" data-k="' + k + '">' + esc(tx('open')) + ' &rsaquo;</button>' +
        (k !== hereK && hereK >= 0 ? ' <button type="button" class="s3-btn" data-s3="plan" data-k="' + k + '">' + esc(tx('set_dest')) + '</button>' : '') + '</div>';
      cardEl.innerHTML = h; cardEl.hidden = false;
      if (fly) flyTo(W(k), 40);
      dirty();
    }
    const openSystem = k => { const s = D.s[k]; if (k < n && s > 0) X.open('system', sysId(k), {}); };

    // ---- search
    qEl.addEventListener('input', () => {
      const t = qEl.value.trim().toLowerCase(); if (!t) { qres.hidden = true; return; }
      const hit = []; for (let i = 0; i < n && hit.length < 8; i++) if (visSys(i) && LOW[i].includes(t)) hit.push(i);
      qres.innerHTML = hit.length ? hit.map(i => '<div role="option" tabindex="0" data-i="' + i + '">' + esc(NAME[i]) + ' <small>' + esc(arm ? (D.sec[i] >= 0 ? SECS[D.sec[i]].n : tx('frontier')) : '') + '</small></div>').join('') : '<div><small>' + esc(tx('none_found')) + '</small></div>';
      qres.hidden = false;
    });
    const pickRes = el => { const i = +el.dataset.i; qres.hidden = true; qEl.value = NAME[i]; flyTo(W(i), 60); showCard(i, false); };
    qres.addEventListener('click', e => { const el = e.target.closest('[data-i]'); if (el) pickRes(el); });
    qres.addEventListener('keydown', e => { if (e.key === 'Enter') { const el = e.target.closest('[data-i]'); if (el) pickRes(el); } });
    qEl.addEventListener('keydown', e => { e.stopPropagation(); if (e.key === 'Enter') { const el = qres.querySelector('[data-i]'); if (el) pickRes(el); } if (e.key === 'Escape') { qres.hidden = true; qEl.blur(); } });

    // ---- clicks on the overlay buttons
    UI.addEventListener('click', e => {
      const b = e.target.closest('[data-s3]'); if (!b) return;
      const a = b.dataset.s3, k = +b.dataset.k;
      if (a === 'here') flyTo(hereW(), 90); else if (a === 'galaxy') api.fit();
      else if (a === 'in') api.zoomBy(1.6); else if (a === 'out') api.zoomBy(1 / 1.6);
      else if (a === 'see') { if (route) flyTo(W(route.dest), 60); } else if (a === 'clr') clearRoute();
      else if (a === 'open') openSystem(k); else if (a === 'plan') planTo(k);
      else if (a === 'fold') { mapsEl.dataset.open = mapsEl.dataset.open === '0' ? '1' : '0'; mapsPanel(); }
      e.stopPropagation();
    });
    arrowEl.addEventListener('click', e => { if (route) flyTo(W(route.dest), 60); e.stopPropagation(); });

    // ---- draw
    const dprH = () => cv.height;
    function drawPoints(B, add, gain, minPx, maxPx) {
      if (!B) return;
      gl.useProgram(PT); attr(PT, 'p', B.p, 3); attr(PT, 'c', B.c, 3); attr(PT, 's', B.s, 1); attr(PT, 'a', B.a, 1);
      gl.uniformMatrix4fv(uni(PT, 'mvp'), false, VP); gl.uniform1f(uni(PT, 'scale'), dprH() / 2 / Math.tan(0.5));
      gl.uniform1f(uni(PT, 'minPx'), minPx); gl.uniform1f(uni(PT, 'maxPx'), maxPx); gl.uniform1f(uni(PT, 'gain'), gain); gl.uniform1f(uni(PT, 'add'), add ? 1 : 0);
      if (add) gl.blendFunc(gl.ONE, gl.ONE); else gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
      gl.drawArrays(gl.POINTS, 0, B.n);
    }
    function drawLines(B, gain) { if (!B || !B.n) return; gl.useProgram(LN); attr(LN, 'p', B.p, 3); attr(LN, 'c', B.c, 4); gl.uniformMatrix4fv(uni(LN, 'mvp'), false, VP);
      gl.uniform1f(uni(LN, 'gain'), gain); gl.blendFunc(gl.ONE, gl.ONE); gl.drawArrays(gl.LINES, 0, B.n); }
    function drawTerritory(tex, gain) {
      if (!TER || gain <= 0.01) return; gl.useProgram(TXP); attr(TXP, 'p', TER.p, 3); attr(TXP, 'uv', TER.uv, 2);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, tex); gl.uniform1i(uni(TXP, 't'), 0);
      gl.uniformMatrix4fv(uni(TXP, 'mvp'), false, VP); gl.uniform1f(uni(TXP, 'gain'), gain);
      gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA); gl.drawArrays(gl.TRIANGLES, 0, 6);
    }
    const keys = {};
    let hover = -1, mouse = null, drag = null, lastT = 0;
    function lanesOf(k) { const out = []; if (k >= n) return out; for (const e of visEdges()) if (e[0] === k || e[1] === k) out.push([e[0], e[1], 0]); return out; }
    function nearest(x, y, r) { let best = -1, bd = r * r; for (let i = 0; i < N; i++) { if (i < n && !visSys(i)) continue; const s = project(W(i)); if (!s) continue; const d = (s[0] - x) ** 2 + (s[1] - y) ** 2; if (d < bd) { bd = d; best = i; } } return best; }

    function frame(now) {
      if (!alive || stage.dead) return;
      requestAnimationFrame(frame);
      const dt = Math.min(0.1, (now - (lastT || now)) / 1000) || 0.016; lastT = now;
      const f60 = 1 - Math.pow(1 - 0.09, dt * 60);
      if (cam.goal) { const g = cam.goal; for (let k = 0; k < 3; k++) cam.t[k] += (g.t[k] - cam.t[k]) * f60; cam.d *= Math.pow(g.d / cam.d, f60);
        if (Math.hypot(g.t[0] - cam.t[0], g.t[2] - cam.t[2]) < 0.3 && Math.abs(Math.log(g.d / cam.d)) < 0.01) cam.goal = null; needs = true; }
      if (keys.q) { cam.yaw -= 1.2 * dt; needs = true; } if (keys.e) { cam.yaw += 1.2 * dt; needs = true; }
      if (keys.arrowleft || keys.arrowright || keys.arrowup || keys.arrowdown) { const k = cam.d * 0.9 * dt, c = Math.cos(cam.yaw), s = Math.sin(cam.yaw), dx = (keys.arrowright ? 1 : 0) - (keys.arrowleft ? 1 : 0), dy = (keys.arrowdown ? 1 : 0) - (keys.arrowup ? 1 : 0);
        cam.t[0] += (dx * c + dy * s) * k; cam.t[2] += (-dx * s + dy * c) * k; needs = true; }
      if (!needs) return; needs = false;
      const W_ = stage.w, H_ = stage.h;
      const e = eye(), V = M4.look(e, cam.t, [0, 1, 0]), Pm = M4.persp(1.0, W_ / H_, Math.max(0.2, cam.d * 0.01), 40000 * Math.max(1, SC)); VP = M4.mul(Pm, V);
      gl.clearColor(0.018, 0.026, 0.055, 1); gl.clear(gl.COLOR_BUFFER_BIT); gl.enable(gl.BLEND);
      const near = smooth(1400, 350, cam.d), close = smooth(160, 25, cam.d);
      drawPoints(G0.sky, true, 0.9, 1, 1.6);
      drawPoints(G0.g, true, 0.75 * (1 - 0.5 * close), 1, 4096);
      drawPoints(G0.b, true, LOOK === 'irregular' || LOOK === 'flocculent' ? 1.35 : 1.0, 1, 2.3 + 4 * close);
      if (TER) { drawTerritory(TER.texF, 1 - 0.3 * close); drawTerritory(TER.texS, smooth(1500, 650, cam.d)); }
      drawLines(LB, (0.08 + 0.92 * near + 0.8 * close) * (RB ? 0.35 : 1) * (arm ? 1 : 0.6 + 2 * near));
      drawLines(WB, 0.55 + 0.6 * near); drawLines(RB, 3); drawLines(HB, 2.5); if (RP) drawPoints(RP, true, 1.4, 3, 7 + 8 * close);
      drawPoints(PB, true, 0.35 * Math.min(1, 0.25 + 1.2 / SC) + 0.75 * near + (arm ? 0 : 0.45 * near), 1.2, 9 + 11 * close);
      cv.dataset.painted = (+cv.dataset.painted || 0) + 1;
      // hover pick
      if (mouse && !drag && cam.d < 900) { const h = nearest(mouse[0], mouse[1], 16); if (h !== hover) { hover = h; free(HB); HB = h < 0 ? null : lineBuf(lanesOf(h), () => [1, 1, 1, 1]); needs = true; } mouse = null; }
      // ---- labels
      let li = 0; const boxes = [];
      const sr = stage.host.getBoundingClientRect();
      for (const el of UI.querySelectorAll('.s3-ui, .s3-qres')) if (!el.hidden && getComputedStyle(el).display !== 'none') { const r = el.getBoundingClientRect(); if (r.width) boxes.push([r.left - sr.left - 4, r.top - sr.top - 4, r.right - sr.left + 4, r.bottom - sr.top + 4]); }
      const fr = (x, y, w, h) => { for (const b of boxes) if (x < b[2] && x + w > b[0] && y < b[3] && y + h > b[1]) return false; boxes.push([x, y, x + w, y + h]); return true; };
      const tw = s => s.length * 6.6 + 10;
      const regionN = arm ? D.fl.reduce((m, f) => m + ((f & 16) ? 0 : 1), 0) : D.n_total || N;
      if (hereK >= 0 && near < 0.3) { const s = project(hereW()); if (s) label(li++, tx('human') + ' ' + regionN.toLocaleString() + ' ' + tx('systems'), 's3-big', s[0], s[1] - 60, 1 - near / 0.3); }
      if (LOOK !== 'irregular' && near < 0.5) { const s = project([0, 0, 0]); if (s) label(li++, tx('core'), 's3-core', s[0], s[1] + 34, 1 - near / 0.5); }
      if (hover >= 0) { const s = project(W(hover)); if (s) { label(li++, hover < n ? NAME[hover] : tx('unexplored'), 's3-hov', s[0], s[1], 1); fr(s[0], s[1] - 26, tw(hover < n ? NAME[hover] : tx('unexplored')), 20); } }
      const fo = smooth(300, 700, cam.d) * smooth(2400, 1300, cam.d);
      if (fo > 0.02) for (const o in FAC_C) { const a = FAC_C[o], s = project([a[0] / a[2], 0, a[1] / a[2]]); if (s) { label(li++, FACN[o] || '', 's3-fac', s[0], s[1], fo); fr(s[0] - 60, s[1] - 12, 120, 24); } }
      const so = smooth(25, 60, cam.d) * smooth(1000, 650, cam.d);
      if (so > 0.02) for (let k = 0; k < SECS.length; k++) { const a = SEC_C[k]; if (!a[2]) continue; const s = project([a[0] / a[2], 0, a[1] / a[2]]); if (!s) continue;
        const w = tw(SECS[k].n) + 8; if (fr(s[0] - w / 2, s[1] - 10, w, 20)) label(li++, SECS[k].n, 's3-sec', s[0], s[1], so); }
      if (cam.d < 1400) for (const [i, j, side] of CHOKE_LIST) {
        if (!visSys(i) || !visSys(j)) continue;
        const lv = side >= 150 ? 2 : side >= 30 ? 1 : 0, show = [380, 900, 1400][lv]; if (cam.d > show) continue;
        const a = W(i), b = W(j), s = project([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2]); if (!s || s[0] < -20 || s[0] > W_ + 20 || s[1] < -20 || s[1] > H_ + 20) continue;
        if (!fr(s[0] - 7, s[1] - 8, 14, 16)) continue; label(li++, '\u25C6', 's3-choke c' + lv, s[0], s[1], smooth(show, show * 0.7, cam.d));
        if (lv >= 1 && cam.d < 200 && fr(s[0] - 28, s[1] + 8, 56, 16)) label(li++, lv === 2 ? tx('choke_big') : tx('choke'), 's3-chokeT', s[0], s[1] + 16, smooth(200, 130, cam.d)); }
      if (cam.d < 160) for (let k = 0; k < n; k++) { if (!(D.fl[k] & 32) || !visSys(k)) continue; const s = project(W(k)); if (!s || s[0] < -40 || s[0] > W_ + 40 || s[1] < -20 || s[1] > H_ + 20) continue;
        const words = cam.d < 70, txt = '\u25CE\uFE0E' + (words ? ' ' + tx('gate') : ''); if (!fr(s[0] + 6, s[1] - 2, words ? tw(txt) : 14, 15)) continue; label(li++, txt, 's3-gate', s[0], s[1], 1); }
      if (cam.d < 1500) for (const [k, f, t] of MARK_LIST) {
        const T = TYPES[t]; if (cam.d > T[3] || !visSys(k)) continue; const tier = markTier(f, t); if (!tier) continue;
        const s = project(W(k)); if (!s || s[0] < -40 || s[0] > W_ + 40 || s[1] < -20 || s[1] > H_ + 20) continue;
        const words = cam.d < Math.min(T[3] * 0.25, 200), txt = T[1] + '\uFE0E' + (words ? ' ' + T[2] : '');
        if (!fr(s[0] + 6, s[1] - 2, words ? tw(txt) : 14, 15)) continue; label(li++, txt, 's3-mk k-' + tierCls(tier) + (words ? '' : ' ic'), s[0], s[1], 1); }
      if (cam.d < 170) {
        const op = smooth(170, 110, cam.d); let shown = 0;
        const one = (i, cls) => { if (i < 0 || i >= n || !visSys(i)) return; const s = project(W(i)); if (!s || s[0] < -50 || s[0] > W_ + 50 || s[1] < -20 || s[1] > H_ + 20) return; if (!fr(s[0] + 6, s[1] - 9, tw(NAME[i]), 17)) return; label(li++, NAME[i], 's3-sys' + cls, s[0], s[1], op); shown++; };
        one(hereK, ' here'); if (route && route.path) for (const i of route.path) one(i, ' route');
        for (const i of PRIO) { if (shown > 90) break; one(i, ''); }
      }
      for (let k = li; k < pool.length; k++) if (pool[k] && pool[k].style.display !== 'none') pool[k].style.display = 'none';
      // ship
      if (hereK >= 0) { const s = project(hereW()); if (s) { shipEl.hidden = false; shipEl.style.left = s[0] + 'px'; shipEl.style.top = s[1] + 'px'; } else shipEl.hidden = true; }
      if (route && !route.none) {
        const d = W(route.dest), s2 = project(d), inView = s2 && s2[0] > 12 && s2[0] < W_ - 12 && s2[1] > 12 && s2[1] < H_ - 12;
        destEl.hidden = !inView; if (inView) { destEl.style.left = s2[0] + 'px'; destEl.style.top = s2[1] + 'px'; destEl.querySelector('span').textContent = tx('dest') + ': ' + NAME[route.dest]; }
        if (!inView) {
          let dx, dy; if (s2) { dx = s2[0] - W_ / 2; dy = s2[1] - H_ / 2; } else { dx = d[0] - cam.t[0]; dy = d[2] - cam.t[2]; }
          const k = Math.min((W_ / 2 - 100) / Math.max(1e-6, Math.abs(dx)), (H_ / 2 - 50) / Math.max(1e-6, Math.abs(dy)));
          arrowEl.style.left = Math.min(W_ - 110, Math.max(120, W_ / 2 + dx * k)) + 'px'; arrowEl.style.top = Math.min(H_ - 70, Math.max(50, H_ / 2 + dy * k)) + 'px'; arrowEl.hidden = false;
          arrowEl.querySelector('b').style.transform = 'rotate(' + Math.atan2(dy, dx) + 'rad)';
          arrowEl.querySelector('span').textContent = tx('dest') + ' ' + NAME[route.dest] + ' · ' + Math.hypot(RX[route.dest] - RX[hereK], RZ[route.dest] - RZ[hereK]).toFixed(0) + ' ' + tx('ly');
        } else arrowEl.hidden = true;
      } else { destEl.hidden = true; arrowEl.hidden = true; }
      lastCam = { t: cam.t.slice(), d: cam.d, yaw: cam.yaw }; lastKey = key;
    }

    // ---- input
    const pts = new Map(); let pinch = null;
    cv.addEventListener('contextmenu', e => e.preventDefault());
    cv.addEventListener('pointerdown', e => { cv.focus({ preventScroll: true }); cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.offsetX, e.offsetY]); cam.goal = null;
      drag = { x: e.offsetX, y: e.offsetY, b: e.button, moved: 0 };
      if (pts.size === 2) { const [a, b] = [...pts.values()]; pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), cd: cam.d }; } cv.classList.add('drag'); });
    cv.addEventListener('pointermove', e => {
      if (!pts.has(e.pointerId)) { mouse = [e.offsetX, e.offsetY]; needs = true; return; }
      pts.set(e.pointerId, [e.offsetX, e.offsetY]);
      if (pts.size === 2 && pinch) { const [a, b] = [...pts.values()]; const d = Math.hypot(a[0] - b[0], a[1] - b[1]); cam.d = Math.min(ZMAX, Math.max(ZMIN, pinch.cd * pinch.d / Math.max(1, d))); drag.moved = 99; needs = true; return; }
      if (!drag) return;
      const dx = e.offsetX - drag.x, dy = e.offsetY - drag.y; drag.x = e.offsetX; drag.y = e.offsetY; drag.moved += Math.abs(dx) + Math.abs(dy);
      if (drag.b === 2 || e.shiftKey) { cam.yaw -= dx * 0.005; needs = true; return; }
      const k = cam.d * 0.0016, c = Math.cos(cam.yaw), s = Math.sin(cam.yaw); cam.t[0] += (-dx * c - dy * s) * k; cam.t[2] += (dx * s - dy * c) * k; needs = true; });
    const up = e => { const had = pts.delete(e.pointerId); if (had && drag && drag.moved < 4 && drag.b === 0 && e.type === 'pointerup') pick(e.offsetX, e.offsetY, false); if (!pts.size) { drag = null; pinch = null; cv.classList.remove('drag'); } };
    cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
    cv.addEventListener('pointerleave', () => { mouse = null; });
    cv.addEventListener('wheel', e => { e.preventDefault(); cam.goal = null; cam.d = Math.min(ZMAX, Math.max(ZMIN, cam.d * Math.exp(e.deltaY * 0.0022))); needs = true; }, { passive: false });
    cv.addEventListener('dblclick', e => { e.preventDefault(); pick(e.offsetX, e.offsetY, true); });
    cv.addEventListener('keydown', e => {
      const k = e.key.toLowerCase();
      if (k === '+' || k === '=') { api.zoomBy(1.5); e.preventDefault(); } else if (k === '-' || k === '_') { api.zoomBy(1 / 1.5); e.preventDefault(); }
      else if (k === 'escape') { if (!cardEl.hidden || !qres.hidden) { hideCard(); qres.hidden = true; e.stopPropagation(); } else if (route) { clearRoute(); e.stopPropagation(); } }
      else if (k === 'enter' && picked >= 0 && picked < n) openSystem(picked);
      else if (['q', 'e', 'arrowleft', 'arrowright', 'arrowup', 'arrowdown'].includes(k)) { keys[k] = true; e.preventDefault(); }
    });
    cv.addEventListener('keyup', e => { keys[e.key.toLowerCase()] = false; });
    cv.addEventListener('blur', () => { for (const k in keys) keys[k] = false; });
    function pick(x, y, fly) {
      const best = nearest(x, y, 16);
      if (best < 0) {
        const bp = G0.bp; let bb = -1, bd = 10 * 10;
        if (cam.d < 900) for (let k = 0; k < bp.length; k += 3) { const s = project([bp[k], bp[k + 1], bp[k + 2]]); if (!s) continue; const dd = (s[0] - x) ** 2 + (s[1] - y) ** 2; if (dd < bd) { bd = dd; bb = k; } }
        if (bb < 0) { hideCard(); return; }
        cardEl.innerHTML = '<b>' + esc(tx('bg_star')) + '</b><br>' + esc(tx('bg_body')); cardEl.hidden = false; picked = -1; if (fly) flyTo([bp[bb], bp[bb + 1], bp[bb + 2]], 40); dirty(); return;
      }
      if (!fly && best === picked && best < n) { openSystem(best); return; }           // a second tap on the picked system goes in (as space.js did)
      showCard(best, fly);
    }

    // ---- start
    const api = {
      data: () => D,
      legend() {
        const sh = (tx('shapes') || {})[LOOK] || LOOK;
        return '<span class="mg-key"><i class="mg-dot"></i>' + esc(arm ? tx('shape') + ': ' + sh + ' (' + tx('fromseed') + ')' + (SPIRAL ? ' · ' + tx('arm') : '') : tx('shape') + ': ' + sh + ' (' + tx('fromseed') + ')') + '</span>' +
          (arm ? '<span class="mg-key">' + esc(tx('lg_halo')) + '</span><span class="mg-key">' + esc(tx('lg_fill')) + '</span><span class="mg-key">' + esc(tx('lg_sec')) + '</span>' : '') +
          '<span class="mg-key"><i class="mg-dot mg-unk"></i>' + esc(tx('lg_dim')) + '</span><span class="mg-key">' + esc(tx('lg_lane')) + '</span>' + (arm ? '<span class="mg-key">' + esc(tx('lg_choke')) + '</span>' : '') +
          '<span class="mg-key mg-fine">' + esc(tx('help')) + '</span>';
      },
      intro() {
        return '<div class="mg-note">' + esc(tx('range')) + ' ' + D.range_ly + ' ' + esc(tx('ly')) + (D.fuel ? ' · ' + esc(tx('fuel')) + ' ' + D.fuel.now + '/' + D.fuel.tank : ' · ' + esc(tx('fuel')) + ' ' + esc(tx('unlimited'))) + '</div>';
      },
      bounds: () => null,
      start() { requestAnimationFrame(frame); },
      stop() { alive = false; for (const b of bufs) gl.deleteBuffer(b); bufs.length = 0; const lose = gl.getExtension('WEBGL_lose_context'); if (lose) lose.loseContext(); },
      dirty,
      fit() { flyTo([0, 0, 0], D_GAL); },
      zoomBy(f) { const t = cam.goal ? cam.goal.t : cam.t, d = cam.goal ? cam.goal.d : cam.d; flyTo(t, d / f); },
      act() { /* all the buttons are handled inside the overlay */ }
    };
    const T0 = performance.now(); G0 = makeBackground(); const T1 = performance.now(); buildRegion(); mapsPanel(); const T2 = performance.now();
    if (lastCam && lastKey === key) { cam.t = lastCam.t.slice(); cam.d = lastCam.d; cam.yaw = lastCam.yaw; }
    else { cam.t = [0, 0, 0]; cam.d = D_GAL; setTimeout(() => { if (alive && hereK >= 0) flyTo(hereW(), 110); }, 700); }
    // a handle for the render probe (tools/probes/space3d_s5_shots.py) - read-only helpers
    G.space3d = { inBand: () => {                                    // probe: how many region systems have the galaxy's OWN stars around them (the filler above is not counted)
      const c = G0.band.c, H = G0.band.h, need = 260000 / (Math.PI * R_BG * R_BG) * c * c; let ok = 0, far = 0;      // need = the density of a galaxy spread evenly over its disc
      for (let i = 0; i < N; i++) { const x = WP[3 * i], z = WP[3 * i + 2]; if ((H.get(Math.floor(x / c) + ',' + Math.floor(z / c)) || 0) >= need) ok++; far = Math.max(far, Math.hypot(x, z) / R_BG); }
      return { share: +(ok / N).toFixed(3), reach: +far.toFixed(2), half: Math.round(HALF), R: Math.round(R_BG) }; }, timing: { background_ms: Math.round(T1 - T0), region_ms: Math.round(T2 - T1) }, cam, flyTo, W, project: k => project(W(k)), planTo, clearRoute, showCard, hide: hideCard, data: D, N, n, hereK, nearestTo: (x, y) => nearest(x, y, 16), toggle: (ix, on) => { held[ix].on = on; mapsPanel(); buildStars(); buildLanes(); if (route) planTo(route.dest); dirty(); }, dirty, painted: () => +cv.dataset.painted || 0, goal: () => cam.goal };
    return api;
  }
})();
