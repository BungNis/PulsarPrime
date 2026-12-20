/* SPACE3D S5b · layer 2 · a star system, in 3D (three.js r158, global build). Ported from the approved sample docs/misc/design/system3d_sample_2026-12-18/template_sys.html:
   log-compressed distances, hand-drawn planet surfaces, inclined orbits, belts / trojans / comets, habitable zone + frost line + jump edge, lane exits, the special systems
   (accreting black hole, quiet black hole, nursery nebula) and named big moons. Everything drawn comes from /api/v2/cosmos/screen?layer=system (screen.system): the 2D keys
   (bodies, zones, hab_zone ...) plus the S4 keys x3 / jump_edge_au / exits / smarks. A system without detail (never been there) or a hand-made one (hand) has no x3, so system.js
   (the 2D screen) stays its layer; so does a machine without WebGL. The space is dark in every theme; the panels, buttons and text around it follow the theme (.s4-* in mapgen.css).
   Thai text: no letter-spacing. Every three.js resource is disposed when the layer closes (stage.destroy). */
(function () {
  'use strict';
  const G = window.PPMapGen, T = window.THREE;
  if (!G || !T) return;
  const OLD = G.layers.system;
  const esc = G.esc;
  const webgl = (function () { try { const c = document.createElement('canvas'); return !!(c.getContext('webgl') || null); } catch (e) { return false; } })();
  if (!webgl || !OLD) return;

  const TX = {
    th: { back: 'กลับอวกาศ', home: 'มุมเริ่มต้น', here_sys: 'ในระบบนี้', fold: 'พับ/กางรายการ', star: 'ดาวฤกษ์', you: 'คุณอยู่ที่นี่', ship: 'ยานของเรา', surf: 'ลงสู่ผิวดาว', surf_hint: 'คลิกที่ดาวเพื่อลงสู่ผิวดาว',
      no_ground: 'ไม่มีพื้นดิน', no_ground_note: 'ดาวก๊าซ/น้ำแข็งยักษ์ ไม่มีพื้นดินให้ลงและไม่มีแผนที่ผิว', moon_note: 'ดวงจันทร์ใหญ่ — มีชื่อ แต่ยังไม่เปิดแผนที่ผิวในหน้านี้', moon_small: 'ก้อนหินเล็ก ไม่มีชื่อและไม่มีแผนที่',
      moons: 'ดวงจันทร์', rings: 'มีวงแหวน', hab: 'เขตอยู่อาศัยได้', frost: 'เส้นน้ำแข็ง', edge: 'ขอบกระโดดปลอดภัย', emerge: 'จุดโผล่จากการกระโดด', flyin: 'เส้นบินเข้า', days: 'วัน', au: 'AU', g: 'แรงโน้มถ่วง',
      zone: 'โซน', radius: 'รัศมี', earth: 'เท่าโลก', lane_to: 'ไฮเปอร์เลน →', lane_unknown: 'ทางออกที่ยังไม่รู้จัก', lane_short: 'ไม่รู้จัก', lane_go: 'คลิกเพื่อกลับไปดูที่แผนที่อวกาศ', lane_nogo: 'ยังไม่รู้จักปลายทางนี้', ly: 'ปีแสง',
      belt_rock: 'แถบหิน', belt_ice: 'แถบน้ำแข็ง', belt_dust: 'จานฝุ่น', trojan: 'ดาวเคราะห์น้อยโทรจัน', lagr: 'จุดลากรองจ์', comet: 'ดาวหาง', derelict: 'ซากสถานี', nursery_disc: 'จานก่อกำเนิดดาวเคราะห์ (ช่องว่าง = ดาวเคราะห์กำลังเกิด)',
      nursery_none: 'ยังไม่มีดาวเคราะห์ — ระบบอายุไม่กี่ล้านปี', feeder: 'ดาวคู่ที่ถูกกลืนมวล', feeder_note: 'เปลือกนอกไหลเข้าจานของหลุมดำ', bh_acc: 'จานร้อนจัดปล่อยรังสีเอกซ์ · ลำพลังงานพุ่งจากขั้ว · ห้ามเข้าใกล้',
      bh_quiet: 'หลุมดำสงบ ไม่มีจานพอกพูนมวล — มองไม่เห็นด้วยตา เห็นจากแสงดาวข้างหลังที่ถูกบิด', nursery: 'อยู่กลางเนบิวลาก่อกำเนิดดาว · หมอกบังเซนเซอร์ · ซ่อนตัวง่าย', pulsar_note: 'ลำแสงกวาดรังสีเป็นจังหวะ · เศษซากซูเปอร์โนวาเก่ารอบดาว',
      companion: 'ดาวคู่', mass: 'มวล', sun: 'เท่าดวงอาทิตย์', sep: 'ห่างจากดาวหลัก', tier_pub: 'พลเรือน (สาธารณะ)', tier_corp: 'บริษัท', tier_gov: 'รัฐบาล', tier_mil: 'ทหาร', tier_under: 'ใต้ดิน', tier_front: 'ชายแดน', tier_nat: 'ธรรมชาติ', tier_news: 'ข่าว',
      near: 'ใกล้', legacy: 'ผังที่แบบเดิม', canvas_l: 'ระบบดาว 3 มิติ — ลากเพื่อหมุน ล้อเมาส์เพื่อซูม', help: 'ชี้ = กรอบเลือก · คลิกดาวเคราะห์ = ลงผิวดาว · ลาก = หมุน · คลิกขวาลาก = เลื่อน · ล้อเมาส์หรือ + / − = ซูม · Esc = ปิดการ์ด / มุมเริ่มต้น',
      distort: 'ระยะบนจอบีบแบบลอการิทึม ไม่ตามสัดส่วนจริง', day: 'วันที่', hint_lane: 'ทางออก', marks: 'ป้ายในระบบ', close_card: 'ปิดการ์ด', hover_go: 'คลิกเพื่อดู', hover_surf: 'คลิกเพื่อลงสู่ผิวดาว ›', hover_nog: 'ไม่มีพื้นดิน · คลิกเพื่อดูข้อมูล',
      hover_moon: 'ดวงจันทร์ใหญ่', hover_exit: 'คลิกเพื่อกลับไปที่แผนที่อวกาศ ›', leg_exit: 'ลูกศรที่ขอบ = ทางออกสู่ระบบข้างเคียง', dark_kinds: { rocky: 'ดาวหิน', super_earth: 'ซูเปอร์เอิร์ธ', ocean_world: 'ดาวมหาสมุทร', desert: 'ดาวทะเลทราย', ice: 'ดาวน้ำแข็ง', lava: 'ดาวลาวา', gas_giant: 'ดาวก๊าซยักษ์', hot_jupiter: 'พฤหัสร้อน', ice_giant: 'ดาวน้ำแข็งยักษ์' },
      moon_kinds: { rock_moon: 'ดวงจันทร์หิน', ice_moon: 'ดวงจันทร์น้ำแข็ง', subsurface_ocean_moon: 'ดวงจันทร์มีทะเลใต้น้ำแข็ง', volcanic_moon: 'ดวงจันทร์ภูเขาไฟ', methane_moon: 'ดวงจันทร์ทะเลสาบมีเทน', habitable_moon: 'ดวงจันทร์อยู่อาศัยได้' },
      mult: { single_star: 'ดาวเดี่ยว', close_binary: 'ดาวคู่ชิด', wide_binary: 'ดาวคู่ห่าง', hierarchical_triple: 'ระบบดาวสามดวง', chaotic_triple: 'ดาวสามดวงไร้ระเบียบ' } },
    en: { back: 'Back to space', home: 'Reset view', here_sys: 'In this system', fold: 'Fold / open the list', star: 'Star', you: 'You are here', ship: 'Our ship', surf: 'Go down to the surface', surf_hint: 'Click a planet to go down',
      no_ground: 'No ground', no_ground_note: 'A gas / ice giant has no ground to land on and no surface map', moon_note: 'A big moon - named, but its surface map is not opened from this screen yet', moon_small: 'A small rock - no name, no map',
      moons: 'Moons', rings: 'Has rings', hab: 'Habitable zone', frost: 'Frost line', edge: 'Safe jump edge', emerge: 'Jump emergence', flyin: 'Fly-in line', days: 'days', au: 'AU', g: 'Gravity',
      zone: 'Zone', radius: 'Radius', earth: 'Earths', lane_to: 'Hyperlane →', lane_unknown: 'A way out to the unknown', lane_short: 'unknown', lane_go: 'Click to go back to the space map', lane_nogo: 'This destination is not known', ly: 'ly',
      belt_rock: 'Rock belt', belt_ice: 'Ice belt', belt_dust: 'Dust disc', trojan: 'Trojan asteroids', lagr: 'Lagrange point', comet: 'Comet', derelict: 'Derelict station', nursery_disc: 'Proto-planetary disc (gaps = planets forming)',
      nursery_none: 'No planets yet - the system is a few million years old', feeder: 'Companion being eaten', feeder_note: 'Its outer layers stream into the black hole disc', bh_acc: 'A white-hot disc gives off X-rays - jets leave the poles - keep away',
      bh_quiet: 'A quiet black hole: no disc, invisible - seen only by the bent light of stars behind it', nursery: 'Inside a star-forming nebula - the fog blinds sensors - easy to hide', pulsar_note: 'Beams sweep radiation in pulses - the remnant of an old supernova surrounds the star',
      companion: 'Companion star', mass: 'Mass', sun: 'Suns', sep: 'From the primary', tier_pub: 'Civilian (public)', tier_corp: 'Corporate', tier_gov: 'Government', tier_mil: 'Military', tier_under: 'Underground', tier_front: 'Frontier', tier_nat: 'Natural', tier_news: 'News',
      near: 'near', legacy: 'Old place tree', canvas_l: '3D star system - drag to turn, wheel to zoom', help: 'Hover = frame · click a planet = go down · drag = turn · right-drag = pan · wheel or + / − = zoom · Esc = close card / reset view',
      distort: 'Distances are log-compressed, not to scale', day: 'Day', hint_lane: 'Exit', marks: 'Marks', close_card: 'Close', hover_go: 'Click to look', hover_surf: 'Click to go down ›', hover_nog: 'No ground · click for info',
      hover_moon: 'Big moon', hover_exit: 'Click to return to the space map ›', leg_exit: 'Arrows at the rim = exits to neighbouring systems', dark_kinds: { rocky: 'Rocky', super_earth: 'Super-Earth', ocean_world: 'Ocean world', desert: 'Desert', ice: 'Icy', lava: 'Lava', gas_giant: 'Gas giant', hot_jupiter: 'Hot Jupiter', ice_giant: 'Ice giant' },
      moon_kinds: { rock_moon: 'Rock moon', ice_moon: 'Ice moon', subsurface_ocean_moon: 'Moon with a sub-ice ocean', volcanic_moon: 'Volcanic moon', methane_moon: 'Methane-lake moon', habitable_moon: 'Habitable moon' },
      mult: { single_star: 'Single star', close_binary: 'Close binary', wide_binary: 'Wide binary', hierarchical_triple: 'Triple system', chaotic_triple: 'Chaotic triple' } }
  };
  const tx = k => ((TX[(window.I18N && I18N.lang) || 'th'] || TX.th)[k]) || TX.th[k] || k;
  const KINDS = () => tx('dark_kinds'), MOONS = () => tx('moon_kinds');

  // in-system mark -> the colour group of its map tier (the payload sends no tier; this mirrors data/cosmos/system_marks.json "group")
  const GROUP = { s_flare: 'nat', s_radbelt: 'nat', s_hab: 'nat', s_frost: 'nat', s_skim: 'nat', s_debris: 'nat', s_port: 'pub', s_lane_in: 'pub', s_lane_out: 'pub', s_holding: 'pub', s_customs: 'pub', s_relay: 'pub', s_lodging: 'pub', s_market: 'pub', s_guild: 'pub',
    s_quarantine: 'gov', s_concession: 'corp', s_depot: 'corp', s_freight: 'corp', s_sensor: 'gov', s_police: 'gov', s_nofly: 'gov', s_platform: 'mil', s_hidden_base: 'mil', s_jump_mines: 'mil', s_ambush: 'mil', s_hideout: 'under', s_drop: 'under', s_blind: 'under',
    s_subsurface: 'front', s_naming: 'front', s_ancient: 'front', s_rescue: 'news', s_closure: 'news', s_comet: 'news' };
  const LOOK = { s_port: 'ring', s_concession: 'rig', s_depot: 'rig', s_subsurface: 'lab', s_naming: 'lab', s_platform: 'mil', s_hidden_base: 'mil', s_police: 'mil', s_jump_mines: 'mil', s_ambush: 'mil', s_debris: 'wreck', s_ancient: 'wreck', s_hideout: 'hide', s_drop: 'hide',
    s_nofly: 'zone', s_quarantine: 'zone', s_flare: 'zone', s_radbelt: 'zone', s_lane_in: 'line', s_lane_out: 'line', s_freight: 'line', s_blind: 'line' };
  const TIERCOL = { pub: 0xcfe0ff, corp: 0x5ee2c0, gov: 0xd3a6ff, mil: 0xff7b6b, under: 0xff9ad5, front: 0xffa860, nat: 0x9fb4dd, news: 0xff9a7a };
  const CHILD = new Set(['s_lane_in', 's_lane_out', 's_holding', 's_lodging', 's_market', 's_guild', 's_customs']);

  // ---------------------------------------------------------------- small helpers
  function rng(seed) { let s = (seed >>> 0) || 1; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
  function hashStr(t) { let h = 2166136261; for (const c of String(t)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }
  const R = au => 10 + 13 * Math.log(1 + Math.max(0, au) / 0.06);
  const rad = d => (d || 0) * Math.PI / 180;
  const hexRGB = c => { const n = parseInt(String(c || '#ffe9a8').replace('#', ''), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  function ramp(stops, t) { t = Math.max(0, Math.min(1, t)); for (let i = 1; i < stops.length; i++) if (t <= stops[i][0]) { const [t0, c0] = stops[i - 1], [t1, c1] = stops[i]; return mix(hexRGB(c0), hexRGB(c1), (t - t0) / (t1 - t0 || 1)); } return hexRGB(stops[stops.length - 1][1]); }
  function hueShift(c, dh, ds, dl) { ds = ds == null ? 1 : ds; dl = dl == null ? 1 : dl; const col = new T.Color(c[0] / 255, c[1] / 255, c[2] / 255); const hsl = {}; col.getHSL(hsl); col.setHSL((hsl.h + dh + 1) % 1, Math.min(1, hsl.s * ds), Math.min(1, hsl.l * dl)); return [col.r * 255, col.g * 255, col.b * 255]; }
  function noiseField(seed, W, H, oct, base) {
    oct = oct || 5; base = base || 4;
    const r = rng(seed), N = 64, g = new Float32Array(N * N); for (let i = 0; i < g.length; i++) g[i] = r();
    const at = (x, y) => g[((y % N + N) % N) * N + ((x % N + N) % N)]; const sm = t => t * t * (3 - 2 * t);
    const out = new Float32Array(W * H);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      let v = 0, a = 0.5, f = base, tot = 0;
      for (let o = 0; o < oct; o++) { const per = f, fx = (x / W) * per, fy = (y / H) * per * 0.5; const x0 = Math.floor(fx), y0 = Math.floor(fy), tx_ = sm(fx - x0), ty = sm(fy - y0); const w = xx => ((xx % per) + per) % per;
        v += (at(w(x0), y0) * (1 - tx_) * (1 - ty) + at(w(x0 + 1), y0) * tx_ * (1 - ty) + at(w(x0), y0 + 1) * (1 - tx_) * ty + at(w(x0 + 1), y0 + 1) * tx_ * ty) * a; tot += a; a *= 0.5; f *= 2; }
      out[y * W + x] = v / tot;
    }
    return out;
  }

  // ---------------------------------------------------------------- the stage: a renderer + a label layer, owned by this layer (core.js L.stage hook)
  class TStage {
    constructor(host) {
      this.three = true; this.host = host; this.layer = null; this.dead = false;
      this.canvas = document.createElement('canvas'); this.canvas.className = 's3-canvas s4-canvas'; this.canvas.tabIndex = 0;
      this.canvas.setAttribute('role', 'application'); this.canvas.setAttribute('aria-label', tx('canvas_l'));
      this.renderer = new T.WebGLRenderer({ canvas: this.canvas, antialias: true });       // throws when there is no WebGL: the caller falls back to the 2D screen
      host.classList.add('s3-stage', 's4-stage'); host.appendChild(this.canvas);
      this.ui = document.createElement('div'); this.ui.className = 's3-overlay s4-overlay'; host.appendChild(this.ui);
      this.w = 1; this.h = 1;
      this.ro = new ResizeObserver(() => this.resize()); this.ro.observe(host);
      this.resize();
    }
    resize() {
      const r = this.host.getBoundingClientRect(); this.w = Math.max(160, Math.round(r.width)); this.h = Math.max(160, Math.round(r.height));
      this.renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1)); this.renderer.setSize(this.w, this.h, false);
      this.canvas.style.width = this.w + 'px'; this.canvas.style.height = this.h + 'px';
      if (this.layer && this.layer.onResize) this.layer.onResize(this.w, this.h);
    }
    setLayer(l) { this.layer = l; if (l && l.start) l.start(); }
    zoomBy(f) { if (this.layer && this.layer.zoomBy) this.layer.zoomBy(f); }
    fit() { if (this.layer && this.layer.fit) this.layer.fit(); }
    redraw() {}
    centerWorld() { return [0, 0]; }
    destroy() {
      this.dead = true; this.ro.disconnect();
      if (this.layer && this.layer.stop) this.layer.stop();
      this.host.classList.remove('s3-stage', 's4-stage'); this.canvas.remove(); this.ui.remove();
      try { this.renderer.dispose(); if (this.renderer.forceContextLoss) this.renderer.forceContextLoss(); } catch (e) { /* the context is gone anyway */ }
    }
  }

  G.register('system', {
    load: OLD.load,
    stage(el, d) {
      if (!d || !d.detail || d.hand || !d.x3 || !d.layer || d.layer !== 'system') return null;
      try { return new TStage(el); } catch (e) { console.warn('[system3d] no WebGL stage', e); return null; }
    },
    make(stage, d, X) {
      if (!stage.three) return OLD.make(stage, d, X);
      return build(stage, d, X);
    }
  });

  // ---------------------------------------------------------------- the scene
  function build(stage, D, X) {
    const renderer = stage.renderer, cv = stage.canvas, UI = stage.ui;
    const T0 = performance.now();
    const scene = new T.Scene(); scene.background = new T.Color(0x02040a);
    const camera = new T.PerspectiveCamera(45, 1, 0.05, 8000);
    const X3 = D.x3 || {}, SP = (X3.star || {}).special || null, COMP = (X3.star || {}).companions || [];
    const star = D.star || {}, bh = star.kind === 'black_hole_stellar' && !!SP && (SP.kind === 'bh_accreting' || SP.kind === 'bh_quiet');
    const feeding = bh && SP.kind === 'bh_accreting', nursery = !!SP && SP.kind === 'nursery', pulsar = star.kind === 'pulsar';
    const eAU = D.jump_edge_au || D.edge_au || 10, eR = R(eAU);
    const bodies = (D.bodies || []).filter(b => b.type === 'planet');
    const anim = [], labels = [], pickables = [], tweens = [];
    const A = { planet: {}, moon: {}, belt: {}, comet: {}, lagr: {}, eR, ea: rad((X3.emergence || {}).angle_deg), starR: 4, derelict: null };
    let alive = true, hover = null, selected = null, busy = false, mouse = new T.Vector2(-9, -9), mouseMoved = false, drag = null, moved = 0, cardUnder = null;
    const rig = { target: new T.Vector3(), theta: 0.5, phi: 1.12, dist: 200, min: 3, max: 900 };

    // ---- gl pieces
    let DOT = null;
    const dotTex = () => { if (DOT) return DOT; const c = document.createElement('canvas'); c.width = c.height = 32; const x = c.getContext('2d'); const g = x.createRadialGradient(16, 16, 0, 16, 16, 16); g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.5, 'rgba(255,255,255,0.85)'); g.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = g; x.fillRect(0, 0, 32, 32); DOT = new T.CanvasTexture(c); return DOT; };
    function canvasTex(W, H, px, after) {
      const c = document.createElement('canvas'); c.width = W; c.height = H; const x = c.getContext('2d'); const im = x.createImageData(W, H);
      for (let y = 0; y < H; y++) for (let i = 0; i < W; i++) { const q = px(i, y), o = (y * W + i) * 4; im.data[o] = q[0]; im.data[o + 1] = q[1]; im.data[o + 2] = q[2]; im.data[o + 3] = q[3] === undefined ? 255 : q[3]; }
      x.putImageData(im, 0, 0); if (after) after(x, W, H); const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.wrapS = T.RepeatWrapping; t.anisotropy = 4; return t;
    }
    function craters(r, n, dark) { dark = dark == null ? 0.35 : dark; return (x, W, H) => { for (let i = 0; i < n; i++) { const cx = r() * W, cy = H * 0.1 + r() * H * 0.8, rd = 1.5 + Math.pow(r(), 3) * 12;
      x.fillStyle = 'rgba(0,0,0,' + (dark * (0.4 + r() * 0.6)) + ')'; x.beginPath(); x.arc(cx, cy, rd, 0, 7); x.fill(); x.strokeStyle = 'rgba(255,255,255,' + (0.18 + r() * 0.15) + ')'; x.lineWidth = 1; x.beginPath(); x.arc(cx - 0.6, cy - 0.6, rd, 3.6, 5.6); x.stroke(); } }; }
    // what the payload knows of a world -> the look the sample's 9 hand-drawn kinds need
    function look(b) {
      const k = b.kind, z = b.zone || '', sf = b.surface || '';
      const temp = b.hab ? 'temperate' : z === 'hot' ? (b.au < 0.35 ? 'scorching' : 'hot') : /ice|cold|frost/.test(z) ? 'cold' : k === 'ice' ? 'frozen' : 'cold';
      const wet = k === 'ocean_world' ? 'global_ocean' : (sf === 'earthlike' ? 'partial_sea' : 'none');
      const atm = sf === 'earthlike' ? 'breathable' : (sf === 'airless' || sf === 'tidal_locked') ? 'none' : 'thin';
      return { k, tc: temp, water: wet, atm };
    }
    function planetTex(b) {
      const W = 256, H = 128, s = hashStr(b.id + b.name), n = noiseField(s, W, H), m = noiseField(s + 7, W, H, 3), L = look(b), k = L.k, tc = L.tc;
      if (k === 'gas_giant' || k === 'hot_jupiter' || k === 'ice_giant') {
        const pal = k === 'hot_jupiter' ? [[0, '#3a1208'], [0.35, '#8a3415'], [0.6, '#d0702a'], [0.8, '#f0b060'], [1, '#5a1c0c']]
          : k === 'ice_giant' ? (s % 2 ? [[0, '#2a5f8a'], [0.4, '#4f9cc8'], [0.7, '#86c8e4'], [1, '#c9eef6']] : [[0, '#1f3f9a'], [0.5, '#3f6fd8'], [1, '#9cc0ff']])
          : [[0, '#6b4a2e'], [0.25, '#b48a5c'], [0.45, '#e8d2a8'], [0.6, '#c98d52'], [0.8, '#f2e2c0'], [1, '#8c5e36']];
        const bands = k === 'ice_giant' ? 3 : 9, dh = ((s % 100) / 100 - 0.5) * 0.08;
        return canvasTex(W, H, (x, y) => hueShift(ramp(pal, (0.5 + 0.5 * Math.sin((y / H) * Math.PI * bands + n[y * W + x] * (k === 'ice_giant' ? 1.2 : 3.4))) * 0.85 + m[y * W + x] * 0.15), dh));
      }
      if (k === 'lava') return canvasTex(W, H, (x, y) => { const v = n[y * W + x]; return Math.abs(v - 0.5) < 0.035 ? ramp([[0, '#ff7a1a'], [1, '#ffd060']], m[y * W + x]) : ramp([[0, '#120b08'], [1, '#3a2418']], v); });
      if (k === 'ice') return canvasTex(W, H, (x, y) => ramp([[0, '#7f9fc0'], [0.5, '#d6e6f4'], [1, '#ffffff']], n[y * W + x] * 0.8 + m[y * W + x] * 0.2));
      if (k === 'ocean_world') return canvasTex(W, H, (x, y) => mix(ramp([[0, '#0a2a6a'], [1, '#2a7ac8']], n[y * W + x]), [245, 248, 255], Math.min(1, Math.max(0, m[y * W + x] - 0.55) * 3)));
      if (k === 'desert') return canvasTex(W, H, (x, y) => ramp([[0, '#7a4a22'], [0.5, '#d29a5a'], [1, '#f2d29a']], n[y * W + x]));
      const wet = L.water === 'partial_sea' || L.water === 'global_ocean', sea = 0.5;
      const land = tc === 'scorching' ? [[0, '#4a3020'], [0.5, '#9a6a3a'], [1, '#e0b070']] : tc === 'hot' ? [[0, '#5a4030'], [1, '#c09060']] : tc === 'temperate' ? [[0, '#2f5a2a'], [0.5, '#7a8a4a'], [1, '#c8b890']] : tc === 'cold' ? [[0, '#5a5a62'], [1, '#c8ccd8']] : [[0, '#8a9ab0'], [1, '#f0f4ff']];
      return canvasTex(W, H, (x, y) => {
        const v = n[y * W + x]; let c = wet && v < sea ? ramp([[0, '#0b2a5a'], [1, '#1f5c9a']], v / sea) : ramp(land, (v - (wet ? sea : 0)) / (1 - (wet ? sea : 0)));
        if ((tc === 'cold' || tc === 'temperate') && Math.abs(y / H - 0.5) * 2 > 0.84) c = [236, 242, 250];
        if (L.atm === 'breathable') c = mix(c, [250, 252, 255], Math.min(1, Math.max(0, m[y * W + x] - 0.58) * 3));
        return c;
      }, (x) => { if (L.atm === 'none') craters(rng(s), 10, 0.3)(x, W, H); });
    }
    function moonTex(m, small) {
      const W = small ? 64 : 128, H = small ? 32 : 64, s = hashStr(m.id + m.kind), r = rng(s), n = noiseField(s, W, H, 4, 3 + (s % 3)), q = noiseField(s + 3, W, H, 3, 2);
      const dh = (r() - 0.5) * 0.12, dl = 0.8 + r() * 0.4;
      if (m.kind === 'volcanic_moon') return canvasTex(W, H, (x, y) => { const v = n[y * W + x], w = q[y * W + x]; const c = v > 0.62 ? ramp([[0, '#2a1a10'], [1, '#101010']], v) : w > 0.6 ? [240, 120, 40] : ramp([[0, '#c89a2a'], [0.5, '#e8d060'], [1, '#f4ecb0']], v + w * 0.3); return hueShift(c, dh * 0.5, 1, dl); }, craters(r, 4, 0.5));
      if (m.kind === 'ice_moon') return canvasTex(W, H, (x, y) => hueShift(ramp([[0, '#b8c8d8'], [1, '#ffffff']], n[y * W + x]), dh, 1, dl), (x) => { x.strokeStyle = 'rgba(' + (140 + r() * 60) + ',' + (70 + r() * 40) + ',40,0.55)'; x.lineWidth = 0.8; for (let i = 0; i < 18; i++) { x.beginPath(); let px = r() * W, py = r() * H; x.moveTo(px, py); for (let k = 0; k < 6; k++) { px += (r() - 0.5) * 30; py += (r() - 0.5) * 12; x.lineTo(px, py); } x.stroke(); } craters(r, 6, 0.2)(x, W, H); });
      if (m.kind === 'subsurface_ocean_moon') return canvasTex(W, H, (x, y) => hueShift(mix(ramp([[0, '#9ab8d0'], [1, '#e8f2fa']], n[y * W + x]), [150, 110, 80], Math.max(0, q[y * W + x] - 0.55) * 2.4), dh, 1, dl), (x) => { x.strokeStyle = 'rgba(120,80,50,0.6)'; x.lineWidth = 1.1; for (let i = 0; i < 10; i++) { x.beginPath(); const py = r() * H; x.moveTo(0, py); x.bezierCurveTo(W * 0.3, py + (r() - 0.5) * 30, W * 0.7, py + (r() - 0.5) * 30, W, py + (r() - 0.5) * 10); x.stroke(); } });
      if (m.kind === 'methane_moon') return canvasTex(W, H, (x, y) => hueShift(ramp([[0, '#a85a1a'], [0.5, '#d89040'], [1, '#f0c070']], 0.5 + 0.5 * Math.sin((y / H) * 6 + n[y * W + x] * 2) * 0.4 + q[y * W + x] * 0.3), dh, 1, dl));
      if (m.kind === 'habitable_moon') return planetTex({ id: m.id, name: m.name || m.id, kind: 'rocky', hab: true, surface: 'earthlike', zone: 'habitable', au: 1 });
      const base = [['#6a6a6a', '#b8b8b8'], ['#5a4a3a', '#a89070'], ['#6a4038', '#b07a60'], ['#3a3a44', '#8a8a98']][s % 4];
      return canvasTex(W, H, (x, y) => hueShift(ramp([[0, base[0]], [1, base[1]]], n[y * W + x] * 0.8 + q[y * W + x] * 0.2), dh * 0.5, 1, dl), craters(r, 26 + (s % 20), 0.45));
    }
    function potato(seed) {
      const g = new T.IcosahedronGeometry(1, 2), p = g.attributes.position, r = rng(seed), a = [r() * 6, r() * 6, r() * 6], f = [1.5 + r() * 2, 1.5 + r() * 2, 1.5 + r() * 2];
      for (let i = 0; i < p.count; i++) { const v = new T.Vector3().fromBufferAttribute(p, i); const k = 1 + 0.22 * Math.sin(v.x * f[0] + a[0]) * Math.cos(v.y * f[1] + a[1]) + 0.12 * Math.sin(v.z * f[2] + a[2]); v.multiplyScalar(k); v.x *= 1.35; p.setXYZ(i, v.x, v.y, v.z); }
      g.computeVertexNormals(); return g;
    }
    function glowTex(rgbs, soft) { const c = document.createElement('canvas'); c.width = c.height = 128; const x = c.getContext('2d'); const g = x.createRadialGradient(64, 64, 0, 64, 64, 64);
      g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.12, 'rgba(' + rgbs + ',0.95)'); g.addColorStop(soft == null ? 0.5 : soft, 'rgba(' + rgbs + ',0.22)'); g.addColorStop(1, 'rgba(' + rgbs + ',0)'); x.fillStyle = g; x.fillRect(0, 0, 128, 128); const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; return t; }
    const GLOWS = {};
    function glowSprite(color, size, soft) { const key = color + '|' + soft; const map = GLOWS[key] || (GLOWS[key] = glowTex(hexRGB(color).join(','), soft)); const s = new T.Sprite(new T.SpriteMaterial({ map, blending: T.AdditiveBlending, depthWrite: false, transparent: true })); s.scale.set(size, size, 1); return s; }
    function ringTex(seed) { const r = rng(seed); const bands = Array.from({ length: 40 }, () => r()); return canvasTex(256, 4, (x) => { const t = x / 255; const v = bands[Math.floor(t * 39)]; return [210 + 30 * v, 190 + 30 * v, 160 + 20 * v, (t < 0.04 || t > 0.97) ? 0 : (0.25 + 0.65 * v) * 255]; }); }
    function discTex(inner, stops) { return canvasTex(256, 4, (x) => { const t = x / 255; const c = ramp(stops, t); const a = t < inner ? 0 : Math.pow(1 - t, 1.3) * 255 * (0.75 + 0.25 * Math.sin(t * 90)); return [c[0], c[1], c[2], a]; }); }
    function radialUV(mesh, r0, r1) { const uv = mesh.geometry.attributes.uv, ps = mesh.geometry.attributes.position; for (let i = 0; i < uv.count; i++) { const v = new T.Vector3().fromBufferAttribute(ps, i); uv.setXY(i, (v.length() - r0) / (r1 - r0), 0.5); } }
    function cloudTex(seed, c) { const n = noiseField(seed, 128, 128, 5, 3); return canvasTex(128, 128, (x, y) => { const d = Math.hypot(x - 64, y - 64) / 64; const a = Math.max(0, n[y * 128 + x] - 0.42) * 2.2 * Math.max(0, 1 - d * d); return [c[0], c[1], c[2], Math.min(1, a) * 255]; }); }
    function points(pos, col, o) { if (o.sizeAttenuation !== false) o = Object.assign({ map: dotTex(), alphaTest: 0.02 }, o); const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); g.setAttribute('color', new T.Float32BufferAttribute(col, 3)); return new T.Points(g, new T.PointsMaterial(Object.assign({ vertexColors: true, depthWrite: false, transparent: true }, o))); }
    function starfield(n, radius, seed) {
      const r = rng(seed), pos = [], col = [];
      for (let i = 0; i < n; i++) { const u = r() * 2 - 1, t = r() * Math.PI * 2, d = radius * (0.6 + 0.4 * r()); pos.push(d * Math.sqrt(1 - u * u) * Math.cos(t), d * u, d * Math.sqrt(1 - u * u) * Math.sin(t)); const w = r(); const c = w < 0.15 ? [1, 0.82, 0.7] : w < 0.3 ? [0.75, 0.85, 1] : [0.9, 0.92, 1]; const k = 0.35 + 0.65 * r(); col.push(c[0] * k, c[1] * k, c[2] * k); }
      scene.add(points(pos, col, { size: 1.6, sizeAttenuation: false, fog: false }));
    }
    function onOrbit(r, ang, inc, node) { const v = new T.Vector3(Math.cos(ang) * r, 0, Math.sin(ang) * r); v.applyAxisAngle(new T.Vector3(1, 0, 0), inc || 0); v.applyAxisAngle(new T.Vector3(0, 1, 0), node || 0); return v; }
    function addOrbit(r, inc, node, color, op, dashed, parent) {
      const pts = []; for (let i = 0; i <= 256; i++) { const a = (i / 256) * Math.PI * 2; pts.push(new T.Vector3(Math.cos(a) * r, 0, Math.sin(a) * r)); }
      const m = dashed ? new T.LineDashedMaterial({ color, transparent: true, opacity: op, dashSize: 1.6, gapSize: 1.2 }) : new T.LineBasicMaterial({ color, transparent: true, opacity: op });
      const l = new T.Line(new T.BufferGeometry().setFromPoints(pts), m); if (dashed) l.computeLineDistances();
      const grp = new T.Group(); grp.rotation.y = node || 0; const tilt = new T.Group(); tilt.rotation.x = inc || 0; tilt.add(l); grp.add(tilt); (parent || scene).add(grp); return grp;
    }
    function belt(rIn, rOut, n, seed, colA, colB, thick, gaps) {
      const r = rng(seed), pos = [], col = [], a = new T.Color(colA), b = new T.Color(colB);
      for (let i = 0; i < n; i++) { const t = r() * Math.PI * 2; const d = rIn + (rOut - rIn) * (gaps ? r() : 0.5 + (r() + r() + r() - 1.5) / 3); if (gaps && gaps.some(g => d > g[0] && d < g[1])) continue; pos.push(Math.cos(t) * d, (r() - 0.5) * thick, Math.sin(t) * d); const c = a.clone().lerp(b, r()); col.push(c.r, c.g, c.b); }
      const p = points(pos, col, { size: 0.28, opacity: 0.85 }); scene.add(p); return p;
    }
    function addHit(pos, rr, data) { const h = new T.Mesh(new T.SphereGeometry(rr, 8, 6), new T.MeshBasicMaterial({ visible: false })); h.position.copy(pos); h.userData = data; scene.add(h); pickables.push(h); return h; }

    // ---- labels: DOM over the canvas, placed by priority, never on top of each other (the greedy placement of core.js Labeler, in the DOM)
    const LBL = document.createElement('div'); LBL.className = 's3-labels s4-labels';
    function label(obj, text, cls, o) {
      o = o || {}; const el = document.createElement(o.onClick ? 'button' : 'div'); el.className = 's4-lb ' + cls; if (o.onClick) { el.type = 'button'; el.addEventListener('click', e => { e.stopPropagation(); o.onClick(); }); }
      if (o.html) el.innerHTML = text; else el.textContent = text; if (o.aria) el.setAttribute('aria-label', o.aria); LBL.appendChild(el);
      const L = { el, obj, v: new T.Vector3(), dy: o.dy || 0, pri: o.pri == null ? 5 : o.pri, near: o.near || 0, full: text, short: o.short, mode: null, w: 0, h: 0, html: !!o.html, always: !!o.always };
      labels.push(L); return L;
    }
    // ---- tooltip / reticle / card
    UI.appendChild(LBL);
    const mk = (tag, cls, html) => { const e = document.createElement(tag); e.className = cls; if (html) e.innerHTML = html; UI.appendChild(e); return e; };
    const ret = mk('div', 's4-ret', '<div class="s4-spin"></div><i></i><i></i><i></i><i></i>'); ret.hidden = true;
    const tip = mk('div', 's4-tip s3-panel', ''); tip.hidden = true; tip.setAttribute('role', 'tooltip');
    const flash = mk('div', 's4-flash', ''); flash.setAttribute('aria-hidden', 'true');
    const top = mk('div', 's3-top s4-top s3-ui', '<button type="button" class="s3-btn s4-back" data-s4="back"><span aria-hidden="true">&lsaquo;</span> ' + esc(tx('back')) + '</button>' +
      '<button type="button" class="s3-btn" data-s4="home"><span aria-hidden="true">&#10227;</span> ' + esc(tx('home')) + '</button>');
    const listEl = mk('aside', 's4-list s3-panel s3-ui', ''); listEl.dataset.open = '0'; const cardEl = mk('div', 's3-card s4-card s3-panel s3-ui', ''); cardEl.hidden = true; cardEl.setAttribute('role', 'status'); cardEl.setAttribute('aria-live', 'polite');

    // ---- the centre pieces
    const sysName = D.name || '';
    function blackHole(R0) {
      const grp = new T.Group(); scene.add(grp);
      grp.add(new T.Mesh(new T.SphereGeometry(R0, 48, 32), new T.MeshBasicMaterial({ color: 0x000000 })));
      const lens = new T.Mesh(new T.RingGeometry(R0 * 1.02, R0 * 1.5, 96), new T.MeshBasicMaterial({ map: discTex(0, [[0, '#ffffff'], [0.15, '#ffe0b0'], [1, '#402010']]), transparent: true, blending: T.AdditiveBlending, depthWrite: false, side: T.DoubleSide }));
      radialUV(lens, R0 * 1.02, R0 * 1.5); grp.add(lens); anim.push(() => { lens.quaternion.copy(camera.quaternion); });
      if (feeding) {
        const r0 = R0 * 1.6, r1 = R0 * 9; const disc = new T.Mesh(new T.RingGeometry(r0, r1, 160, 2), new T.MeshBasicMaterial({ map: discTex(0, [[0, '#ffffff'], [0.12, '#fff0c0'], [0.35, '#ffa040'], [0.7, '#c03010'], [1, '#300800']]), transparent: true, side: T.DoubleSide, blending: T.AdditiveBlending, depthWrite: false }));
        radialUV(disc, r0, r1); disc.rotation.x = -Math.PI / 2 + 0.25 + rad(SP.disc && SP.disc.tilt_deg) * 0.4; grp.add(disc); anim.push(t => { disc.rotation.z = t / 1600; });
        const halo = disc.clone(); halo.material = disc.material.clone(); halo.material.opacity = 0.35; halo.scale.setScalar(0.62); halo.rotation.set(0, 0, 0); grp.add(halo); anim.push(() => { halo.quaternion.copy(camera.quaternion); });
        [1, -1].forEach(d => { const j = new T.Mesh(new T.CylinderGeometry(0.15, 1.6, 60, 16, 1, true), new T.MeshBasicMaterial({ color: 0x8fd8ff, transparent: true, opacity: 0.28, blending: T.AdditiveBlending, depthWrite: false, side: T.DoubleSide })); j.position.y = d * 31; if (d < 0) j.rotation.x = Math.PI; grp.add(j); });
        grp.rotation.z = 0.12;
        const cmp = SP.companion || COMP[0] || {}, cR = R(cmp.sep_au || 0.05) + 8, ang = rad(cmp.angle0_deg == null ? 35 : cmp.angle0_deg), cpos = onOrbit(cR, ang, 0, 0);
        const comp = new T.Mesh(new T.SphereGeometry(3.4, 40, 28), new T.MeshBasicMaterial({ color: '#bcd4ff' })); comp.position.copy(cpos); comp.scale.set(1.25, 1, 1); comp.lookAt(0, 0, 0); comp.add(glowSprite('#9fc0ff', 22, 0.4)); scene.add(comp);
        const sp = [], sc2 = [], rr = rng(77); for (let i = 0; i < 2000; i++) { const k = rr(); const a = ang - k * 2.4; const rd = cR * (1 - k) + r0 * 1.1 * k; sp.push(Math.cos(a) * rd + (rr() - 0.5) * (1.6 - k), (rr() - 0.5) * (1 - k) * 1.5, Math.sin(a) * rd + (rr() - 0.5) * (1.6 - k)); const c = new T.Color('#a8c8ff').lerp(new T.Color('#ffb060'), k); sc2.push(c.r, c.g, c.b); }
        scene.add(points(sp, sc2, { size: 0.35, blending: T.AdditiveBlending, opacity: 0.8 }));
        const h = addHit(cpos, 5, { kind: 'feeder', size: 4, name: tx('feeder') }); label(h, tx('feeder'), 's4-star', { dy: 4, pri: 1 });
        scene.add(new T.PointLight('#ffb070', 2.2, 0, 0));
      } else {
        const shadow = glowSprite('#6a5aff', R0 * 10, 0.3); shadow.material.opacity = 0.25; grp.add(shadow);
        const ein = new T.Mesh(new T.RingGeometry(R0 * 1.9, R0 * 2.25, 128), new T.MeshBasicMaterial({ map: discTex(0, [[0, '#ffffff'], [0.5, '#b8c8ff'], [1, '#202060']]), transparent: true, opacity: 0.9, blending: T.AdditiveBlending, depthWrite: false, side: T.DoubleSide })); radialUV(ein, R0 * 1.9, R0 * 2.25); grp.add(ein); anim.push(() => { ein.quaternion.copy(camera.quaternion); });
        const rr = rng(D.sys || 1), sp = [], sc2 = []; for (let i = 0; i < 700; i++) { const a = rr() * Math.PI * 2, d = R0 * (2.1 + Math.pow(rr(), 3) * 4); sp.push(Math.cos(a) * d, Math.sin(a) * d, 0); sc2.push(0.85, 0.9, 1); } const smear = points(sp, sc2, { size: 0.22, opacity: 0.8, blending: T.AdditiveBlending }); grp.add(smear); anim.push(() => { smear.quaternion.copy(camera.quaternion); });
      }
    }
    function nebulaFog() {
      scene.fog = new T.FogExp2(0x120a22, 0.0016); const rr = rng((D.sys || 1) * 3), cols = [[255, 110, 190], [110, 200, 235], [200, 120, 255], [255, 170, 120]];
      for (let i = 0; i < 30; i++) { const c = new T.Sprite(new T.SpriteMaterial({ map: cloudTex((D.sys || 1) * 10 + i, cols[i % 4]), transparent: true, opacity: 0.16 + rr() * 0.12, depthWrite: false, blending: T.AdditiveBlending, fog: false }));
        const d = eR * (0.5 + rr() * 1.3), a = rr() * Math.PI * 2; c.position.set(Math.cos(a) * d, (rr() - 0.5) * eR * 0.6, Math.sin(a) * d); c.scale.setScalar(eR * (0.6 + rr() * 0.9)); scene.add(c); }
      const pil = new T.Sprite(new T.SpriteMaterial({ map: cloudTex(999, [255, 140, 90]), transparent: true, opacity: 0.4, depthWrite: false, blending: T.AdditiveBlending, fog: false })); pil.scale.set(eR * 0.7, eR * 1.4, 1); pil.position.set(-eR * 0.9, eR * 0.2, -eR * 0.6); scene.add(pil);
    }
    function protoDisc() {
      const dd = SP.disc || {}, r0 = R(Math.max(0.05, dd.inner_au || 0.1) * 0.5), r1 = Math.min(eR * 0.95, R(dd.outer_au || eAU * 0.9));
      const gaps = (dd.gaps || []).map(g => [Math.max(r0, R(g[0])), Math.min(r1, R(g[1]))]).filter(g => g[1] > g[0]);
      const d = belt(r0, r1, 9000, (D.sys || 1) + 5, 0x8a5a3a, 0xf0c890, 2.2, gaps); anim.push(t => { d.rotation.y = t / 40000; });
      const glow = new T.Mesh(new T.RingGeometry(r0, r1, 128), new T.MeshBasicMaterial({ map: discTex(0, [[0, '#ffe0b0'], [0.5, '#a06040'], [1, '#201008']]), transparent: true, opacity: 0.45, side: T.DoubleSide, depthWrite: false, blending: T.AdditiveBlending }));
      radialUV(glow, r0, r1); glow.rotation.x = -Math.PI / 2; scene.add(glow);
      const lo = new T.Object3D(); lo.position.copy(onOrbit((r0 + r1) / 2, 2.4, 0, 0)); scene.add(lo); label(lo, tx('nursery_disc'), 's4-obj', { pri: 6 });
    }

    // ---------------------------------------------------------------- build the system
    starfield(3600, 3000, (D.sys || 1) * 7 + 11);
    if (nursery) nebulaFog();
    let starR;
    if (bh) { starR = feeding ? 3.4 : 3; blackHole(starR); }
    else {
      const sk = star.kind;
      starR = pulsar ? 1.1 : (sk === 'white_dwarf' || sk === 'neutron_star') ? 1.7 : (sk === 'red_giant' || sk === 'supergiant') ? 8 : (sk === 'star_b' || sk === 'star_o' || sk === 'wolf_rayet') ? 6.5 : (sk === 'star_a' || sk === 'star_f') ? 5.4 : sk === 'star_g' ? 5 : 4.2;
      const col = star.col || '#ffe9a8';
      const nz = noiseField(D.sys || 1, 128, 64, 4), c0 = hexRGB(col);
      const sTex = canvasTex(128, 64, (x, y) => mix(c0, [255, 255, 255], 0.15 + 0.45 * nz[y * 128 + x]));
      const sm = new T.Mesh(new T.SphereGeometry(starR, 48, 32), new T.MeshBasicMaterial({ map: sTex, fog: false })); scene.add(sm);
      sm.add(glowSprite(col, starR * (pulsar ? 22 : 7), 0.4)); if (!pulsar) { const h2 = glowSprite(col, starR * 16, 0.25); h2.material.opacity = 0.35; sm.add(h2); }
      anim.push(t => { sm.rotation.y = t / 9000; });
      if (pulsar) {
        const beams = new T.Group(); beams.rotation.z = 0.5;
        [1, -1].forEach(d => { const c = new T.Mesh(new T.ConeGeometry(2.2, 46, 24, 1, true), new T.MeshBasicMaterial({ color: 0xc9a0ff, transparent: true, opacity: 0.22, blending: T.AdditiveBlending, depthWrite: false, side: T.DoubleSide })); c.position.y = d * 23; if (d > 0) c.rotation.x = Math.PI; beams.add(c); });
        scene.add(beams); anim.push(t => { beams.rotation.y = t / 260; });
        const rr = rng(9), sp = [], sc2 = []; for (let i = 0; i < 3000; i++) { const u = rr() * 2 - 1, th = rr() * Math.PI * 2, d = 30 + rr() * 10 * rr(); sp.push(d * Math.sqrt(1 - u * u) * Math.cos(th), d * u * 0.8, d * Math.sqrt(1 - u * u) * Math.sin(th)); const w = rr(); sc2.push(0.5 + 0.4 * w, 0.25 + 0.2 * rr(), 0.7 + 0.3 * w); }
        const shell = points(sp, sc2, { size: 0.5, opacity: 0.32, blending: T.AdditiveBlending }); scene.add(shell); anim.push(t => { shell.rotation.y = t / 60000; });
      }
      scene.add(new T.PointLight(col, pulsar ? 1.4 : 3.2, 0, 0));
    }
    A.starR = starR;
    scene.add(new T.AmbientLight(0x8090b0, pulsar || bh ? 0.9 : 0.22));
    const starHit = addHit(new T.Vector3(), starR * 1.4, { kind: 'star', size: starR });
    label(starHit, sysName, 's4-star', { dy: starR * 1.4, pri: 0, always: true });

    // companion stars (the accreting black hole draws its own)
    const compPos = {};
    COMP.forEach((c, i) => {
      if (feeding && (i === 0 || c.id === (SP.companion || {}).id)) return;
      const parent = c.of === 'A' ? new T.Vector3() : (compPos[c.of] || new T.Vector3());
      const sepR = c.of === 'A' ? Math.max(R(c.sep_au), starR * 3 + 8) : 5.5;
      const p = parent.clone().add(onOrbit(sepR, rad(c.angle0_deg), c.of === 'A' ? 0.05 : 0.2, 0)); compPos[c.id] = p;
      const rc = { O: 4.6, B: 3.8, A: 3, F: 2.6, G: 2.3, K: 2, M: 1.6 }[c.class] || 2.2;
      const m = new T.Mesh(new T.SphereGeometry(rc, 32, 24), new T.MeshBasicMaterial({ color: c.color || '#ffb27a', fog: false })); m.position.copy(p); m.add(glowSprite(c.color || '#ffb27a', rc * 8, 0.4)); scene.add(m);
      if (c.of === 'A') addOrbit(sepR, 0.05, 0, 0xffa070, 0.25, true);
      const nm = sysName + ' ' + c.id; const h = addHit(p, Math.max(rc * 1.6, 3.2), { kind: 'companion', size: rc, c, name: nm }); label(h, nm, 's4-star', { dy: rc + 1, pri: 1 });
    });

    // zones, frost line, jump edge
    const hz = D.hab_zone;
    if (hz && hz[1] > hz[0] && R(hz[1]) - R(hz[0]) > 2.5 && !nursery && !bh) {
      const z = new T.Mesh(new T.RingGeometry(R(hz[0]), R(hz[1]), 128), new T.MeshBasicMaterial({ color: 0x3fd07a, transparent: true, opacity: 0.09, side: T.DoubleSide, depthWrite: false }));
      z.rotation.x = -Math.PI / 2; scene.add(z); const zo = new T.Object3D(); zo.position.set(0, 0, R((hz[0] + hz[1]) / 2)); scene.add(zo); label(zo, tx('hab'), 's4-zone', { pri: 7 });
    }
    if (D.frost_line && !bh && !nursery) { addOrbit(R(D.frost_line), 0, 0, 0x8fd0ff, 0.28, true); const fo = new T.Object3D(); fo.position.copy(onOrbit(R(D.frost_line), 2.3, 0, 0)); scene.add(fo); label(fo, tx('frost'), 's4-obj', { pri: 7 }); }
    addOrbit(eR, 0, 0, 0x39b4ff, 0.35, true);
    const eo = new T.Object3D(); eo.position.copy(onOrbit(eR, -2.2, 0, 0)); scene.add(eo); label(eo, tx('edge') + ' · ' + eAU.toFixed(1) + ' ' + tx('au'), 's4-edge', { pri: 7 });

    // belts / dust (the nursery draws its own disc)
    (X3.belts || []).forEach((o, i) => {
      if (o.id === 'dust_disc' && nursery) return;
      const w = o.width_au || o.au * 0.15, to = o.au_to && o.au_to > o.au ? o.au_to : o.au + w / 2, from = o.au_to && o.au_to > o.au ? o.au : Math.max(0.01, o.au - w / 2);
      const r0 = R(from), r1 = Math.max(R(to), r0 + 1.2); A.belt[o.idx != null ? o.idx : i] = (r0 + r1) / 2;
      const ice = o.kind === 'ice', dust = o.kind === 'dust';
      belt(r0, r1, dust ? 5000 : ice ? 3200 : 2600, (D.sys || 1) * 7 + i, dust ? 0x8a5a3a : ice ? 0x9fc8e8 : 0x9a8a78, dust ? 0xf0c890 : ice ? 0xe8f4ff : 0xd0b898, 1.4 + (o.incl_spread_deg || 0) * 0.12);
      const lo = new T.Object3D(); lo.position.copy(onOrbit(A.belt[o.idx != null ? o.idx : i], 4.1 + i, 0, 0)); scene.add(lo); label(lo, tx(dust ? 'belt_dust' : ice ? 'belt_ice' : 'belt_rock'), 's4-obj', { pri: 6 });
    });
    if (nursery) protoDisc();
    if (X3.derelict) { const dp = onOrbit(R(X3.derelict.au), rad(X3.derelict.angle0_deg), 0, 0); A.derelict = dp; }
    // comets
    (X3.comets || []).slice(0, 3).forEach((o, i) => {
      const p = onOrbit(Math.min(R(o.au), eR * 0.92), rad(o.angle0_deg), rad(o.incl), rad(o.node)); A.comet[o.n] = p;
      const nuc = new T.Mesh(new T.SphereGeometry(0.35, 8, 6), new T.MeshBasicMaterial({ color: 0xe8f6ff })); nuc.position.copy(p); scene.add(nuc);
      const dir = p.clone().normalize(), tail = [], tc = [], rr = rng(hashStr(String(o.n) + 'c'));
      for (let k = 0; k < 360; k++) { const d = rr() * 9, sp = d * 0.18; tail.push(p.x + dir.x * d + (rr() - 0.5) * sp, p.y + (rr() - 0.5) * sp, p.z + dir.z * d + (rr() - 0.5) * sp); const f = 1 - d / 9; tc.push(0.6 * f, 0.85 * f, f); }
      scene.add(points(tail, tc, { size: 0.3, blending: T.AdditiveBlending }));
      if (i === 0) label(nuc, tx('comet'), 's4-obj', { dy: 0.5, pri: 6 });
    });
    if (nursery && !bodies.length) { const no = new T.Object3D(); no.position.set(0, -starR * 2.2, 0); scene.add(no); label(no, tx('nursery_none'), 's4-obj', { pri: 6 }); }

    // planets, rings, moons
    const planetAng = {};
    bodies.forEach(b => {
      const inc = rad(b.incl), node = rad(b.node), rd = R(b.au); addOrbit(rd, inc, node, 0x5d7bb0, 0.45);
      const ang = Math.atan2(b.y, b.x); planetAng[b.id] = ang - node;
      const p = onOrbit(rd, ang - node, inc, node), sz = Math.min(6.2, 1.1 + 1.45 * Math.sqrt(b.radius || 1)), tex = planetTex(b), giant = b.kind === 'gas_giant' || b.kind === 'hot_jupiter' || b.kind === 'ice_giant';
      A.planet[b.id] = { p, sz, b };
      const mat = b.kind === 'lava' ? new T.MeshStandardMaterial({ map: tex, emissiveMap: tex, emissive: 0xff7a2a, emissiveIntensity: 0.6, roughness: 1 }) : new T.MeshStandardMaterial({ map: tex, roughness: 1, metalness: 0 });
      const m = new T.Mesh(new T.SphereGeometry(sz, 40, 28), mat); m.position.copy(p); m.rotation.z = rad((hashStr(b.id) % 40) - 5); scene.add(m);
      anim.push(t => { m.rotation.y = t / (giant ? 22000 : 30000); });
      if (!giant && (b.surface === 'earthlike' || b.hab)) { const a = glowSprite(b.surface === 'earthlike' ? '#7fb8ff' : '#ffd8a0', sz * 3.1, 0.5); a.material.opacity = 0.35; a.position.copy(p); scene.add(a); }
      if (b.ring3) { const r3 = b.ring3, rg = new T.Mesh(new T.RingGeometry(sz * Math.max(1.15, r3.inner), sz * Math.max(1.6, r3.outer), 96, 1), new T.MeshStandardMaterial({ map: ringTex(hashStr(b.id)), transparent: true, side: T.DoubleSide, depthWrite: false, roughness: 1 }));
        radialUV(rg, sz * Math.max(1.15, r3.inner), sz * Math.max(1.6, r3.outer)); rg.rotation.x = -Math.PI / 2 + rad(r3.tilt_deg) + 0.25; rg.rotation.y = 0.25; rg.position.copy(p); scene.add(rg); }
      const ms = (b.moons3 || []), big = ms.filter(x => x.big), small = ms.filter(x => !x.big).slice(0, 5), shown = big.concat(small);
      shown.forEach((mn, i) => {
        const mr = rng(hashStr(mn.id)), d = sz * (1.9 + i * 0.7) + (b.ring3 ? sz * 0.9 : 0), a = rad(mn.angle0_deg == null ? mr() * 360 : mn.angle0_deg);
        const msz = mn.big ? Math.max(0.55, sz * (0.2 + mr() * 0.1)) : Math.max(0.16, sz * (0.05 + mr() * 0.05));
        const geo = mn.irregular ? potato(hashStr(mn.id)) : new T.SphereGeometry(1, mn.big ? 24 : 12, mn.big ? 16 : 8);
        const mm = new T.Mesh(geo, new T.MeshStandardMaterial({ map: moonTex(mn, !mn.big), roughness: 1 })); mm.scale.setScalar(msz);
        const pivot = new T.Group(); pivot.position.copy(p); pivot.rotation.x = rad(mn.incl) * 2; mm.position.set(Math.cos(a) * d, 0, Math.sin(a) * d); mm.rotation.set(mr() * 3, mr() * 3, 0); pivot.add(mm); scene.add(pivot);
        pivot.updateMatrixWorld(); const wp = new T.Vector3(); mm.getWorldPosition(wp); A.moon[mn.id] = wp;
        if (mn.kind === 'methane_moon' && mn.big) { const hz2 = glowSprite('#ffb060', msz * 3.2, 0.5); hz2.material.opacity = 0.35; hz2.position.copy(wp); scene.add(hz2); }
        if (mn.big) { const h = addHit(wp, Math.max(1.2, msz * 1.6), { kind: 'moon', b, m: mn, size: msz, name: mn.name || mn.id }); label(h, mn.name || mn.id, 's4-moon', { dy: msz + 0.5, near: 45, pri: 3 }); }
      });
      const h = addHit(p, Math.max(sz * 1.5, 2.6), { kind: 'planet', b, size: sz, name: b.name }); label(h, b.name + (b.here ? ' · ' + tx('you') : ''), b.here ? 's4-planet here' : 's4-planet', { dy: sz + 1.2, pri: b.here ? 0 : 1, always: true });
    });
    // trojans + lagrange points follow their planet
    (X3.trojans || []).concat((X3.lagrange || []).map(l => Object.assign({ lag: true }, l))).forEach(o => {
      const pl = A.planet[o.of]; if (!pl) return; const b = pl.b, p = onOrbit(R(b.au), planetAng[o.of] + rad(o.angle_offset_deg == null ? 60 : o.angle_offset_deg), rad(b.incl), rad(b.node));
      if (!o.lag) { const cl = [], cc = [], r = rng(hashStr(o.of + 't')); for (let i = 0; i < 300; i++) { cl.push(p.x + (r() - 0.5) * 6, p.y + (r() - 0.5) * 1.2, p.z + (r() - 0.5) * 6); cc.push(0.7, 0.62, 0.52); } scene.add(points(cl, cc, { size: 0.3 })); }
      else { const d = new T.Mesh(new T.OctahedronGeometry(0.6), new T.MeshBasicMaterial({ color: 0x9fb4dd, wireframe: true })); d.position.copy(p); scene.add(d); anim.push(t => { d.rotation.y = t / 800; }); A.lagr[o.of] = p; }
      const lo = new T.Object3D(); lo.position.copy(p); scene.add(lo); label(lo, tx(o.lag ? 'lagr' : 'trojan'), 's4-obj', { dy: 1.2, pri: 6 });
    });
    if (A.derelict) { const g = new T.Group(), r = rng(7); for (let i = 0; i < 5; i++) { const bx = new T.Mesh(new T.BoxGeometry(0.2 + r() * 0.5, 0.15, 0.3 + r() * 0.6), new T.MeshStandardMaterial({ color: 0x6a6a70, metalness: 0.55, roughness: 0.4 })); bx.position.set((r() - 0.5) * 1.6, (r() - 0.5) * 0.6, (r() - 0.5) * 1.6); bx.rotation.set(r() * 3, r() * 3, 0); g.add(bx); } g.position.copy(A.derelict); scene.add(g);
      const h = addHit(A.derelict, 1.6, { kind: 'derelict', size: 1.2, name: tx('derelict') }); label(h, '\u2715 ' + tx('derelict'), 's4-obj', { dy: 1.6, pri: 4, near: 80 }); }

    // ---- in-system marks (smarks): the server already filtered them by the held maps; here they only get a place
    const SM = D.smarks || { types: [], rows: [] }, TY = SM.types || [], marks = [];
    const slots = {}, lineMarks = [];
    function slot(key) { slots[key] = (slots[key] || 0) + 1; return slots[key] - 1; }
    const hAng = s => (hashStr(s) % 6283) / 1000;
    function resolve(at, tid, ix) {
      if (!at || typeof at !== 'object') return null;
      if (at.comet != null && A.comet[at.comet]) return A.comet[at.comet].clone().add(new T.Vector3(0, 1.1, 0));
      if (at.moon && A.moon[at.moon]) { const n = slot('m:' + at.moon); return A.moon[at.moon].clone().add(new T.Vector3(1.2, 0.8 + n * 0.8, 0)); }
      if (at.body && A.planet[at.body]) { const pl = A.planet[at.body], n = slot('b:' + at.body), a = n * 0.95 + 0.4; const o = new T.Vector3(Math.cos(a) * (pl.sz * 1.9 + 1.4), 0.9 + (n % 3) * 0.7, Math.sin(a) * (pl.sz * 1.9 + 1.4));
        if (at.behind) o.set(pl.p.x, 0, pl.p.z).setLength(pl.sz * 1.4).setY(0.4); return pl.p.clone().add(o); }
      if (at.lagrange != null && at.of && A.lagr[at.of]) return A.lagr[at.of].clone().add(new T.Vector3(0, 1.2, 0));
      if (at.belt != null && A.belt[at.belt] !== undefined) { const n = slot('bt:' + at.belt); return onOrbit(A.belt[at.belt], 0.9 + n * 0.55 + at.belt * 1.7, 0, 0).add(new T.Vector3(0, 1.2, 0)); }
      if (at.emergence) { const n = slot('em'); return onOrbit(eR, A.ea + 0.06 + n * 0.07, 0, 0).add(new T.Vector3(0, 1.5 + (n % 2) * 1.2, 0)); }
      if (at.edge) { const n = slot('ed'); return onOrbit(eR, rad(at.angle_deg) + n * 0.05, 0, 0).add(new T.Vector3(0, 1, 0)); }
      if (at.star) { const n = slot('st'); return onOrbit(starR * 2.4 + 6 + n * 2.2, 2.2 + n * 1.3, 0, 0).add(new T.Vector3(0, 1.5, 0)); }
      if (at.orbit && at.obj === 'derelict_station' && A.derelict) return A.derelict.clone().add(new T.Vector3(0, 1.3, 0));
      if (at.zone) { const n = slot('z:' + at.zone); return onOrbit((R(at.au_from || 0) + R(at.au_to || 1)) / 2, hAng(tid + at.zone) + n, 0, 0).add(new T.Vector3(0, 0.6, 0)); }
      if (at.au != null) { const n = slot('au:' + Math.round(at.au * 10)); return onOrbit(R(at.au), hAng(tid + ix) + n * 0.4, 0, 0).add(new T.Vector3(0, 1, 0)); }
      return null;
    }
    SM.rows.forEach((row, ix) => {
      const ti = TY[row[0]]; if (!ti) return; const tid = ti[0], at = row[1], grp = GROUP[tid] || 'pub', col = TIERCOL[grp], look = LOOK[tid] || 'dot';
      if (tid === 's_hab' || tid === 's_frost') return;                                // drawn already as the ring / dashed orbit with their own words
      if (look === 'line' && at && at.from && at.to) { const a = resolve(at.from, tid, ix), b = resolve(at.to, tid, ix); if (a && b) lineMarks.push({ a, b, col, tid, ix, ti, grp, row }); return; }
      const p = resolve(at, tid, ix); if (!p) return;
      const g = new T.Group(); g.position.copy(p); scene.add(g); const mat = c => new T.MeshStandardMaterial({ color: c, metalness: 0.55, roughness: 0.4, emissive: c, emissiveIntensity: 0.18 });
      if (look === 'ring') { g.add(new T.Mesh(new T.TorusGeometry(0.7, 0.16, 8, 24), mat(0xc8d4e8))); const hub = new T.Mesh(new T.CylinderGeometry(0.16, 0.16, 1.2, 8), mat(col)); hub.rotation.x = Math.PI / 2; g.add(hub); anim.push(t => { g.rotation.y = t / 1800; }); }
      else if (look === 'rig') { for (let i = 0; i < 3; i++) { const b2 = new T.Mesh(new T.BoxGeometry(0.5, 0.35, 0.8), mat(i ? 0x9a8a70 : col)); b2.position.set((i - 1) * 0.55, (i % 2) * 0.25, 0); b2.rotation.y = i * 0.5; g.add(b2); } }
      else if (look === 'lab') { g.add(new T.Mesh(new T.SphereGeometry(0.5, 16, 12), mat(0xe8eef8))); const rr2 = new T.Mesh(new T.TorusGeometry(0.85, 0.05, 6, 32), mat(col)); rr2.rotation.x = 1.2; g.add(rr2); }
      else if (look === 'mil') g.add(new T.Mesh(new T.OctahedronGeometry(0.65), new T.MeshStandardMaterial({ color: col, flatShading: true, emissive: col, emissiveIntensity: 0.25 })));
      else if (look === 'wreck') { const r = rng(ix + 3); for (let i = 0; i < 4; i++) { const b2 = new T.Mesh(new T.BoxGeometry(0.2 + r() * 0.5, 0.15, 0.3 + r() * 0.6), mat(0x6a6a70)); b2.position.set((r() - 0.5) * 1.6, (r() - 0.5) * 0.6, (r() - 0.5) * 1.6); b2.rotation.set(r() * 3, r() * 3, 0); g.add(b2); } }
      else if (look === 'hide') { g.add(new T.Mesh(new T.BoxGeometry(0.6, 0.4, 0.6), new T.MeshStandardMaterial({ color: 0x1a2a24, emissive: col, emissiveIntensity: 0.12 }))); g.add(new T.LineSegments(new T.EdgesGeometry(new T.BoxGeometry(0.6, 0.4, 0.6)), new T.LineBasicMaterial({ color: col }))); }
      else if (look === 'zone' && at.zone && at.au_to > at.au_from) { g.position.set(0, 0, 0); const rg = new T.Mesh(new T.RingGeometry(R(at.au_from), Math.max(R(at.au_to), R(at.au_from) + 0.8), 128), new T.MeshBasicMaterial({ color: col, transparent: true, opacity: tid === 's_flare' ? 0.07 : 0.1, side: T.DoubleSide, depthWrite: false })); rg.rotation.x = -Math.PI / 2; g.add(rg); }
      else if (look === 'zone') g.add(new T.Mesh(new T.SphereGeometry(2.6, 20, 14), new T.MeshBasicMaterial({ color: col, wireframe: true, transparent: true, opacity: 0.22 })));
      else { const d = glowSprite('#' + col.toString(16).padStart(6, '0'), 2.2, 0.4); g.add(d); }
      const isChild = CHILD.has(tid) || !!(row[2] >= 0), hp = (look === 'zone' && at.zone) ? p : p;
      const h = addHit(hp, 1.6, { kind: 'mark', size: 1.2, tid, ti, grp, name: ti[2], at, child: isChild, row }); marks.push(h);
      label(h, ti[1] + '\uFE0E ' + ti[2], 's4-mk k-' + grp, { pri: isChild ? 3 : 2, near: isChild ? 38 : 70, short: isChild ? undefined : ti[1] + '\uFE0E', aria: ti[2] });
    });
    lineMarks.forEach(lm => {
      const gm = new T.Line(new T.BufferGeometry().setFromPoints([lm.a, lm.b]), new T.LineDashedMaterial({ color: lm.col, dashSize: 1.2, gapSize: 0.9, transparent: true, opacity: 0.75 })); gm.computeLineDistances(); scene.add(gm);
      const mid = lm.a.clone().lerp(lm.b, 0.5); const h = addHit(mid, 1.4, { kind: 'mark', size: 1, tid: lm.tid, ti: lm.ti, grp: lm.grp, name: lm.ti[2], at: lm.row[1], child: true, row: lm.row });
      label(h, lm.ti[1] + '\uFE0E ' + lm.ti[2], 's4-mk k-' + lm.grp, { pri: 3, near: 38, aria: lm.ti[2] });
    });

    // lane exits: an arrow at the rim toward each neighbour (known lanes only come from the server)
    const exits = D.exits || [];
    exits.forEach((e, i) => {
      const a = rad(e.bearing_deg) + (i % 3) * 0.0, p = new T.Vector3(Math.cos(a) * (eR + 9), 0, Math.sin(a) * (eR + 9)), known = !!e.to;
      const col = known ? 0x7fd3ff : 0x6c86a8;
      const arrow = new T.Mesh(new T.ConeGeometry(1.1, 3.2, 4), new T.MeshBasicMaterial({ color: col, transparent: true, opacity: known ? 0.85 : 0.5 })); arrow.position.copy(p); arrow.rotation.z = -Math.PI / 2; arrow.rotation.y = -a; scene.add(arrow);
      const lm = e.solid === false ? new T.LineDashedMaterial({ color: 0x3f8fc8, dashSize: 1, gapSize: 1, transparent: true, opacity: 0.6 }) : new T.LineBasicMaterial({ color: 0x3f8fc8, transparent: true, opacity: 0.7 });
      const ln = new T.Line(new T.BufferGeometry().setFromPoints([new T.Vector3(Math.cos(a) * eR, 0, Math.sin(a) * eR), p]), lm); if (e.solid === false) ln.computeLineDistances(); scene.add(ln);
      const nm = known ? e.name : tx('lane_unknown');
      const h = addHit(p, 3, { kind: 'exit', size: 1.8, e, name: nm });
      label(h, '\u27F6 ' + (known ? nm : tx('lane_short')), 's4-exit' + (known ? '' : ' dim'), { dy: 2.6, pri: known ? 1 : 4, always: known, onClick: () => takeExit(e), aria: tx('lane_to') + ' ' + nm });
    });

    // the ship's fly-in: the emergence ring + the dotted line to the target world (+ our ship where the PC is)
    const hereBody = bodies.find(b => b.here);
    if (D.flyin && X3.emergence && X3.emergence.au) {
      const ep = new T.Vector3(Math.cos(A.ea) * eR, 0, Math.sin(A.ea) * eR), tp = A.planet[(D.flyin.target || '').replace(/^cs\d+_/, '')];
      const ring = new T.Mesh(new T.RingGeometry(1.6, 2.1, 32), new T.MeshBasicMaterial({ color: 0x39b4ff, transparent: true, opacity: 0.7, side: T.DoubleSide })); ring.rotation.x = -Math.PI / 2; ring.position.copy(ep); scene.add(ring); label(ring, tx('emerge'), 's4-edge', { dy: 2.2, pri: 5 });
      if (tp) { const dock = tp.p.clone().add(new T.Vector3(tp.sz * 2.2, 1.2, 0));
        const path = new T.Line(new T.BufferGeometry().setFromPoints([ep, dock]), new T.LineDashedMaterial({ color: 0x7fd3ff, dashSize: 1.4, gapSize: 1, transparent: true, opacity: 0.8 })); path.computeLineDistances(); scene.add(path);
        const mid = ep.clone().lerp(dock, 0.5); const lo = new T.Object3D(); lo.position.copy(mid); scene.add(lo); label(lo, tx('flyin') + ' ' + D.flyin.days + ' ' + tx('days'), 's4-edge', { pri: 6, dy: 1 }); }
    }
    if (hereBody && A.planet[hereBody.id]) { const pl = A.planet[hereBody.id], sp = pl.p.clone().add(new T.Vector3(pl.sz * 2.2, 1.2, 0)); const ship = makeShip(1.25); ship.position.copy(sp); scene.add(ship); label(ship, tx('ship'), 's4-ship', { pri: 0, dy: 1.6 }); anim.push(t => { ship.children[2].material.opacity = 0.4 + 0.25 * Math.sin(t / 300); }); }
    function makeShip(scale) {
      const g = new T.BufferGeometry(), P = [[0, 0, -1.4], [-0.95, 0, 0.9], [0.95, 0, 0.9], [0, 0.42, 0.35], [0, -0.26, 0.35]], F = [[0, 3, 1], [0, 2, 3], [1, 3, 2], [0, 1, 4], [0, 4, 2], [1, 2, 4]];
      const pos = []; F.forEach(f => f.forEach(i => pos.push(...P[i]))); g.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); g.computeVertexNormals();
      const grp = new T.Group(); grp.add(new T.Mesh(g, new T.MeshStandardMaterial({ color: 0x39b4ff, emissive: 0x0d4a80, roughness: 0.35, metalness: 0.3, flatShading: true })), new T.LineSegments(new T.EdgesGeometry(g), new T.LineBasicMaterial({ color: 0xe9f7ff })));
      const halo = glowSprite('#39b4ff', 5, 0.45); halo.material.opacity = 0.55; grp.add(halo); grp.scale.setScalar(scale); return grp;
    }
    labels.sort((a, b) => a.pri - b.pri);

    // ---------------------------------------------------------------- the camera
    const frameR = Math.max(eR + 12, COMP.some(c => c.of === 'A') ? Math.max(...COMP.filter(c => c.of === 'A').map(c => R(c.sep_au))) + 10 : 0);
    rig.max = frameR * 4;
    const homeDist = frameR * 2.3;
    const ease = k => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const tween = (dur, fn, done) => { if (reduced) { fn(1); if (done) done(); return; } tweens.push({ t0: performance.now(), dur, fn, done }); };
    const flyTo = (target, dist, dur, done) => { const t0 = rig.target.clone(), d0 = rig.dist, t1 = target.clone(); tween(dur || 900, k => { const e = ease(k); rig.target.lerpVectors(t0, t1, e); rig.dist = d0 + (dist - d0) * e; }, done); };
    function placeCam() { const sp = Math.sin(rig.phi); camera.position.set(rig.target.x + rig.dist * sp * Math.sin(rig.theta), rig.target.y + rig.dist * Math.cos(rig.phi), rig.target.z + rig.dist * sp * Math.cos(rig.theta)); camera.lookAt(rig.target); }
    function homeView(fly) { if (fly) { flyTo(new T.Vector3(), homeDist, 800); const p0 = rig.phi, t0 = rig.theta; tween(800, k => { const e = ease(k); rig.phi = p0 + (1.12 - p0) * e; rig.theta = t0 + (0.5 - t0) * e; }); } else { rig.target.set(0, 0, 0); rig.dist = homeDist; rig.phi = 1.12; rig.theta = 0.5; } }
    function enterAnim() {                                                                  // the second half of the sample's fly-in: a flash, then the camera tilts down into the system
      rig.target.set(0, 0, 0); rig.dist = homeDist * 2.2; rig.phi = 0.7; rig.theta = 1.6;
      if (!reduced) { flash.style.opacity = '1'; requestAnimationFrame(() => { flash.style.transition = 'opacity .55s ease-out'; flash.style.opacity = '0'; }); }
      const p0 = rig.phi, t0 = rig.theta, d0 = rig.dist; tween(1500, k => { const e = ease(k); rig.dist = d0 + (homeDist - d0) * e; rig.phi = p0 + (1.12 - p0) * e; rig.theta = t0 + (0.5 - t0) * e; });
    }

    // ---------------------------------------------------------------- cards
    const hasGround = b => !!b && b.type === 'planet' && !!b.surface && b.surface !== 'gas_giant_layer' && !/giant|jupiter/.test(b.kind || '');
    const zoneTh = id => ((D.zones || []).find(z => z.id === id) || {}).th || '';
    function hideCard() { cardEl.hidden = true; selected = null; cardUnder = null; }
    function bodyCard(b) {
      const bits = [KINDS()[b.kind] || b.kind, b.au + ' ' + tx('au')];
      let h = '<button type="button" class="s4-x" data-s4="close" aria-label="' + esc(tx('close_card')) + '">&#10005;</button><b>' + esc(b.name) + '</b>' + (b.here ? ' · <span class="s3-you">' + esc(G.t('here')) + '</span>' : '') + '<br><span class="s4-k">' + esc(bits.join(' · ')) + '</span>';
      if (b.g != null) h += '<br>' + esc(tx('g')) + ' ' + b.g + ' g' + (b.radius ? ' · ' + esc(tx('radius')) + ' ' + b.radius + ' ' + esc(tx('earth')) : '');
      if (b.zone) h += '<br>' + esc(zoneTh(b.zone) || b.zone) + (b.hab ? ' · ' + esc(tx('hab')) : '');
      const nm = (b.moons3 || []).length; if (nm) h += '<br>' + esc(tx('moons')) + ' ' + nm + (b.ring3 ? ' · ' + esc(tx('rings')) : ''); else if (b.ring3) h += '<br>' + esc(tx('rings'));
      const here = marksAt(b.id); if (here.length) h += '<ul class="s4-ul">' + here.map(m => '<li class="k-' + m.grp + '">' + esc(m.ti[1]) + '\uFE0E ' + esc(m.ti[2]) + '</li>').join('') + '</ul>';
      if (hasGround(b)) h += '<div class="s3-acts"><button type="button" class="s3-go" data-s4="surface" data-id="' + esc(b.pid) + '">' + esc(tx('surf')) + ' &rsaquo;</button>' + (b.known ? ' <button type="button" class="s3-btn" data-s4="legacy" data-id="' + esc(b.pid) + '">' + esc(tx('legacy')) + '</button>' : '') + '</div>';
      else h += '<div class="s3-hint"><b class="s4-ng">' + esc(tx('no_ground')) + '</b> · ' + esc(tx('no_ground_note')) + '</div>';
      return h;
    }
    function marksAt(bid) { return marks.map(h => h.userData).filter(u => u.at && (u.at.body === bid)); }
    function showCard(u, fly) {
      selected = u; let h = '';
      const x = '<button type="button" class="s4-x" data-s4="close" aria-label="' + esc(tx('close_card')) + '">&#10005;</button>';
      if (u.kind === 'planet') { h = bodyCard(u.b); if (fly) flyTo(u.pos || A.planet[u.b.id].p, Math.max(u.size * 7, 14), 900); }
      else if (u.kind === 'moon') { const m = u.m; h = x + '<b>' + esc(m.name || m.id) + '</b><br><span class="s4-k">' + esc((MOONS()[m.kind] || m.kind) + ' · ' + tx('moons') + ' ' + u.b.name) + '</span><br>' + esc(tx('radius')) + ' ' + Math.round(m.radius_km) + ' km<div class="s3-hint">' + esc(tx('moon_note')) + '</div>'; }
      else if (u.kind === 'star') { h = x + '<b>' + esc(sysName) + '</b><br><span class="s4-k">' + esc((star.th || '') + (D.stage_th ? ' · ' + D.stage_th : '') + ' · ' + (tx('mult')[(D.multiplicity || {}).kind] || '')) + '</span>';
        h += '<br>' + esc(tx('day')) + ' ' + Math.floor(D.day || 0); if (bh) h += '<div class="s3-hint">' + esc(tx(feeding ? 'bh_acc' : 'bh_quiet')) + '</div>'; if (pulsar) h += '<div class="s3-hint">' + esc(tx('pulsar_note')) + '</div>'; if (nursery) h += '<div class="s3-hint">' + esc(tx('nursery')) + '</div>'; }
      else if (u.kind === 'companion') { const c = u.c; h = x + '<b>' + esc(u.name) + '</b><br><span class="s4-k">' + esc(tx('companion') + ' · ' + c.class) + '</span><br>' + esc(tx('mass')) + ' ' + c.mass_sun + ' ' + esc(tx('sun')) + '<br>' + esc(tx('sep')) + ' ' + c.sep_au + ' ' + esc(tx('au')); }
      else if (u.kind === 'feeder') h = x + '<b>' + esc(tx('feeder')) + '</b><br><span class="s4-k">' + esc(tx('feeder_note')) + '</span>';
      else if (u.kind === 'mark') h = x + '<b>' + esc(u.ti[1]) + '\uFE0E ' + esc(u.ti[2]) + '</b><br><span class="s4-k k-' + u.grp + '">' + esc(tx('tier_' + u.grp)) + '</span>';
      else if (u.kind === 'exit') { const e = u.e; h = x + '<b>' + esc(e.to ? tx('lane_to') + ' ' + e.name : tx('lane_unknown')) + '</b><br><span class="s4-k">' + esc(e.dist_ly + ' ' + tx('ly') + (e.lane && e.lane !== 'public' ? ' · ' + e.lane : '')) + '</span>' + (e.to ? '<div class="s3-acts"><button type="button" class="s3-go" data-s4="exit" data-i="' + exits.indexOf(e) + '">' + esc(tx('lane_go').replace('คลิกเพื่อ', '')) + ' &rsaquo;</button></div>' : '<div class="s3-hint">' + esc(tx('lane_nogo')) + '</div>'); }
      else if (u.kind === 'derelict') h = x + '<b>' + esc(tx('derelict')) + '</b>';
      cardEl.innerHTML = h; cardEl.hidden = false; cardUnder = u;
      if (fly && u.kind !== 'planet') { const p = pickPos(u); if (p) flyTo(p, Math.max(u.size * 7, u.kind === 'mark' ? 10 : 14), 900); }
    }
    const pickPos = u => { const o = pickables.find(p => p.userData === u); return o ? o.position : null; };

    // ---------------------------------------------------------------- going out / down
    function goSpace(exit) {
      if (busy) return; busy = true;
      Promise.resolve(X.open('space', '', {})).then(ok => {
        busy = false; if (!ok || !exit) return;
        const S = G.space3d; if (!S || !S.data) return;
        const m = /^cs(\d+)$/.exec(exit.to || ''); let k = m ? S.data.i.indexOf(+m[1]) : -1;
        if (k < 0 && S.data.pins) { const pr = S.data.pins.find(p => p[1] === exit.to); if (pr) k = pr[0]; }
        if (k < 0) return;
        S.showCard(k, false); setTimeout(() => { if (G.space3d === S) S.flyTo(S.W(k), 60); }, 850);
      });
    }
    function takeExit(e) { if (busy) return; if (!e.to) { showCard({ kind: 'exit', e, size: 1.8, name: tx('lane_unknown') }, false); return; } goSpace(e); }
    function descend(b) {
      if (busy) return; busy = true; const pl = A.planet[b.id];
      const go = () => Promise.resolve(G.layers.planet ? X.open('planet', b.pid, {}) : false).then(ok => (ok ? true : X.open('surface', b.pid, {}))).then(ok => { if (!ok && alive) { busy = false; flash.style.transition = 'opacity .3s'; flash.style.opacity = '0'; } });
      if (reduced) { go(); return; }
      flyTo(pl.p, Math.max(pl.sz * 2.2, 3), 650, () => { flash.style.transition = 'opacity .3s ease-in'; flash.style.opacity = '1'; setTimeout(() => { if (alive) go(); }, 320); });
    }
    function pickPlanet(b, fly) { showCard({ kind: 'planet', b, size: A.planet[b.id].sz, name: b.name, pos: A.planet[b.id].p }, fly); }

    // ---------------------------------------------------------------- the list (a keyboard way to every world) + overlay clicks
    function paintList() {
      const open = listEl.dataset.open !== '0';
      let h = '<div class="s3-ph"><b>' + esc(tx('here_sys')) + '</b><button type="button" class="s3-btn s3-sq" data-s4="fold" aria-expanded="' + open + '" aria-label="' + esc(tx('fold')) + '">' + (open ? '&minus;' : '+') + '</button></div>';
      if (open) {
        h += '<ul class="s4-bl"><li><button type="button" data-s4="star">' + esc(sysName) + ' <small>' + esc(star.th || tx('star')) + '</small></button></li>';
        bodies.forEach(b => { h += '<li><button type="button" data-s4="body" data-id="' + esc(b.id) + '">' + esc(b.name) + (b.here ? ' <span class="s3-you">' + esc(tx('you')) + '</span>' : '') + ' <small>' + esc((KINDS()[b.kind] || b.kind) + ' · ' + b.au + ' ' + tx('au')) + '</small></button></li>'; });
        h += '</ul>';
      }
      listEl.innerHTML = h;
    }
    paintList();
    UI.addEventListener('click', e => {
      const b = e.target.closest('[data-s4]'); if (!b) return; const a = b.dataset.s4;
      if (a === 'back') goSpace(null); else if (a === 'home') homeView(true);
      else if (a === 'close') hideCard();
      else if (a === 'fold') { listEl.dataset.open = listEl.dataset.open === '0' ? '1' : '0'; paintList(); }
      else if (a === 'star') showCard({ kind: 'star', size: starR, name: sysName }, true);
      else if (a === 'body') { const bd = bodies.find(x => x.id === b.dataset.id); if (bd) pickPlanet(bd, true); }
      else if (a === 'surface') { const bd = bodies.find(x => x.pid === b.dataset.id); if (bd) descend(bd); }
      else if (a === 'legacy') { if (G.state.onLegacy) G.state.onLegacy(b.dataset.id); }
      else if (a === 'exit') { const ex = exits[+b.dataset.i]; if (ex) takeExit(ex); }
    });

    // ---------------------------------------------------------------- picking, hover reticle, tooltip
    const ray = new T.Raycaster(), tmp = new T.Vector3();
    function screenOf(v) { tmp.copy(v).project(camera); return { x: (tmp.x * 0.5 + 0.5) * stage.w, y: (-tmp.y * 0.5 + 0.5) * stage.h, back: tmp.z > 1 }; }
    function pxRadius(pos, r) { const c = screenOf(pos), right = new T.Vector3().setFromMatrixColumn(camera.matrix, 0), e = screenOf(pos.clone().addScaledVector(right, r)); return Math.hypot(e.x - c.x, e.y - c.y); }
    function pick() { ray.setFromCamera(mouse, camera); const h = ray.intersectObjects(pickables, false)[0]; return h ? h.object : null; }
    function tipHtml(u) {
      if (u.kind === 'planet') { const b = u.b; return '<b>' + esc(b.name) + '</b><br>' + esc((KINDS()[b.kind] || b.kind) + ' · ' + b.au + ' ' + tx('au') + (b.g != null ? ' · ' + b.g + ' g' : '')) + '<div class="go">' + esc(hasGround(b) ? tx('hover_surf') : tx('hover_nog')) + '</div>'; }
      if (u.kind === 'moon') return '<b>' + esc(u.m.name || u.m.id) + '</b><br>' + esc(MOONS()[u.m.kind] || u.m.kind) + '<div class="go">' + esc(tx('hover_go')) + '</div>';
      if (u.kind === 'star') return '<b>' + esc(sysName) + '</b><br>' + esc(star.th || '') + '<div class="go">' + esc(tx('hover_go')) + '</div>';
      if (u.kind === 'companion') return '<b>' + esc(u.name) + '</b><br>' + esc(tx('companion') + ' · ' + u.c.class);
      if (u.kind === 'feeder') return '<b>' + esc(tx('feeder')) + '</b><br>' + esc(tx('feeder_note'));
      if (u.kind === 'mark') return '<b>' + esc(u.ti[1]) + '\uFE0E ' + esc(u.ti[2]) + '</b><br><span class="k-' + u.grp + '">' + esc(tx('tier_' + u.grp)) + '</span>';
      if (u.kind === 'exit') return '<b>' + esc(u.e.to ? tx('lane_to') + ' ' + u.e.name : tx('lane_unknown')) + '</b><br>' + esc(u.e.dist_ly + ' ' + tx('ly')) + (u.e.to ? '<div class="go">' + esc(tx('hover_exit')) + '</div>' : '');
      if (u.kind === 'derelict') return '<b>' + esc(tx('derelict')) + '</b>';
      return '';
    }
    function paintReticle() {
      const o = (!drag && !busy && mouseMoved ? pick() : null) || null; hover = o; const show = o || (selected && pickables.find(p => p.userData === selected || (p.userData.kind === selected.kind && p.userData.name === selected.name))) || null;
      cv.classList.toggle('hot', !!o);
      if (!show) { ret.hidden = true; tip.hidden = true; return; }
      const c = screenOf(show.position); if (c.back) { ret.hidden = true; tip.hidden = true; return; }
      const sz = Math.max(30, Math.min(220, pxRadius(show.position, show.userData.size) * 2.6 + 18));
      ret.hidden = false; ret.style.left = c.x + 'px'; ret.style.top = c.y + 'px'; ret.style.width = ret.style.height = sz + 'px'; ret.classList.toggle('sel', !o);
      if (!o) { tip.hidden = true; return; }
      tip.innerHTML = tipHtml(o.userData); tip.hidden = false;
      const tw = tip.offsetWidth || 220, th = tip.offsetHeight || 60;
      tip.style.left = Math.max(6, Math.min(stage.w - tw - 6, c.x + sz / 2 + 12)) + 'px'; tip.style.top = Math.max(50, Math.min(stage.h - th - 6, c.y - sz / 2)) + 'px';
    }
    function clickAt() {
      if (busy) return; const o = pick(); if (!o) { return; } const u = o.userData;
      if (u.kind === 'exit') { takeExit(u.e); return; }
      if (u.kind === 'planet') { if (hasGround(u.b)) { showCard({ kind: 'planet', b: u.b, size: u.size, name: u.name, pos: o.position }, false); descend(u.b); } else showCard(u, true); return; }
      showCard(u, true);
    }

    // ---------------------------------------------------------------- input
    const pts = new Map(); let pinch = null;
    cv.addEventListener('contextmenu', e => e.preventDefault());
    cv.addEventListener('pointerdown', e => { cv.focus({ preventScroll: true }); cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.offsetX, e.offsetY]); drag = { x: e.offsetX, y: e.offsetY, b: e.button }; moved = 0; cv.classList.add('drag');
      if (pts.size === 2) { const [a, b] = [...pts.values()]; pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]), dist: rig.dist }; moved = 99; } });
    const up = e => { const had = pts.delete(e.pointerId), was = drag; if (!pts.size) { drag = null; pinch = null; cv.classList.remove('drag'); } if (had && was && moved < 5 && was.b === 0 && e.type === 'pointerup' && !pinch) { mouse.set((e.offsetX / stage.w) * 2 - 1, -(e.offsetY / stage.h) * 2 + 1); clickAt(); } if (pts.size < 2) pinch = null; };
    cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
    cv.addEventListener('pointerleave', () => { mouseMoved = false; mouse.set(-9, -9); });
    cv.addEventListener('pointermove', e => {
      mouse.set((e.offsetX / stage.w) * 2 - 1, -(e.offsetY / stage.h) * 2 + 1); mouseMoved = true;
      if (!pts.has(e.pointerId)) return; pts.set(e.pointerId, [e.offsetX, e.offsetY]);
      if (pts.size === 2 && pinch) { const [a, b] = [...pts.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]); rig.dist = Math.max(rig.min, Math.min(rig.max, pinch.dist * pinch.d / Math.max(1, d))); return; }
      if (!drag) return; const dx = e.offsetX - drag.x, dy = e.offsetY - drag.y; moved += Math.abs(dx) + Math.abs(dy); drag.x = e.offsetX; drag.y = e.offsetY; tweens.length = 0;
      if (drag.b === 0) { rig.theta -= dx * 0.005; rig.phi = Math.max(0.12, Math.min(1.5, rig.phi - dy * 0.005)); }
      else { const s = rig.dist * 0.0016, right = new T.Vector3().setFromMatrixColumn(camera.matrix, 0), fwd = new T.Vector3(Math.sin(rig.theta), 0, Math.cos(rig.theta)); rig.target.addScaledVector(right, -dx * s).addScaledVector(fwd, -dy * s); }
    });
    cv.addEventListener('wheel', e => { e.preventDefault(); tweens.length = 0; rig.dist = Math.max(rig.min, Math.min(rig.max, rig.dist * Math.pow(1.0015, e.deltaY))); }, { passive: false });
    const keys = {};
    cv.addEventListener('keydown', e => {
      const k = e.key.toLowerCase();
      if (k === '+' || k === '=') { api.zoomBy(1.5); e.preventDefault(); } else if (k === '-' || k === '_') { api.zoomBy(1 / 1.5); e.preventDefault(); }
      else if (k === 'escape') { e.stopPropagation(); if (!cardEl.hidden) hideCard(); else homeView(true); }
      else if (k === 'enter' && cardUnder && cardUnder.kind === 'planet' && hasGround(cardUnder.b)) descend(cardUnder.b);
      else if (['q', 'e', 'arrowleft', 'arrowright', 'arrowup', 'arrowdown'].includes(k)) { keys[k] = true; tweens.length = 0; e.preventDefault(); }
    });
    cv.addEventListener('keyup', e => { keys[e.key.toLowerCase()] = false; });
    cv.addEventListener('blur', () => { for (const k in keys) keys[k] = false; });

    // ---------------------------------------------------------------- the frame loop
    let raf = 0, frames = 0, firstMs = 0, blockT = 0, blocked = [];
    function layoutLabels() {
      const W_ = stage.w, H_ = stage.h, boxes = [], hit = (b, list) => list.some(o => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]);
      const now = performance.now();
      if (now - blockT > 250) { blockT = now; blocked = []; const sr = UI.getBoundingClientRect(); for (const el of UI.querySelectorAll('.s3-ui')) { if (el.hidden) continue; const r = el.getBoundingClientRect(); if (r.width) blocked.push([r.left - sr.left - 4, r.top - sr.top - 4, r.right - sr.left + 4, r.bottom - sr.top + 4]); } }
      const off = L => { if (L.on !== false) { L.el.style.display = 'none'; L.on = false; } };
      for (const L of labels) {
        L.obj.getWorldPosition(L.v); const s = screenOf(L.v);
        if (s.back || s.x < -80 || s.x > W_ + 80 || s.y < -40 || s.y > H_ + 40) { off(L); continue; }
        const cd = camera.position.distanceTo(L.v);
        if (L.near) { const far = cd > L.near; const mode = far ? 'short' : 'full'; if (mode !== L.mode) { L.mode = mode; L.w = 0; if (L.short !== undefined) { L.el.textContent = far ? L.short : L.full; L.el.classList.toggle('ic', far); L.hidden = false; } else L.hidden = far; } }
        if (L.hidden) { off(L); continue; }
        const r = L.dy ? pxRadius(L.v, L.dy) : 0, x = s.x, y = s.y + r;
        if (!L.w) { L.el.style.display = 'block'; L.el.style.visibility = 'hidden'; L.w = L.el.offsetWidth || 60; L.h = L.el.offsetHeight || 18; L.el.style.visibility = ''; }
        const w = L.w, h = L.h, cls = L.el.className;
        const cands = /s4-exit/.test(cls) ? [[x - w / 2, y - h / 2]] : /s4-mk/.test(cls) ? [[x + 8, y - h / 2], [x - w - 8, y - h / 2]] : [[x - w / 2, y], [x - w / 2, y + h], [x - w / 2, s.y - r - h - 2]];
        if (L.always && !/s4-exit/.test(cls)) cands.push([x + r + 6, s.y - h / 2], [x - w - r - 6, s.y - h / 2]);
        let pl = null;
        for (const c of cands) { const b = [c[0], c[1], c[0] + w, c[1] + h]; if (!hit(b, blocked) && !hit(b, boxes)) { pl = c; break; } }
        if (!pl && L.pri === 0 && !hit([cands[0][0], cands[0][1], cands[0][0] + w, cands[0][1] + h], blocked)) pl = cands[0];
        if (!pl) { off(L); continue; }
        boxes.push([pl[0], pl[1], pl[0] + w, pl[1] + h]); L.on = true; L.el.style.display = 'block'; L.el.style.left = Math.round(pl[0]) + 'px'; L.el.style.top = Math.round(pl[1]) + 'px';
      }
    }
    function frame(t) {
      if (!alive) return; raf = requestAnimationFrame(frame);
      for (let i = tweens.length - 1; i >= 0; i--) { const w = tweens[i], k = Math.min(1, (t - w.t0) / w.dur); w.fn(k); if (k >= 1) { tweens.splice(i, 1); if (w.done) w.done(); } }
      const dt = 1 / 60; if (keys.q || keys.arrowleft) rig.theta += 1.6 * dt; if (keys.e || keys.arrowright) rig.theta -= 1.6 * dt; if (keys.arrowup) rig.phi = Math.max(0.12, rig.phi - 1.2 * dt); if (keys.arrowdown) rig.phi = Math.min(1.5, rig.phi + 1.2 * dt);
      for (const f of anim) f(t);
      camera.aspect = stage.w / stage.h; camera.updateProjectionMatrix(); placeCam(); camera.updateMatrixWorld();
      renderer.render(scene, camera); layoutLabels(); paintReticle();
      frames++; if (frames === 1) { firstMs = Math.round(performance.now() - T0); } cv.dataset.painted = frames;
    }

    // ---------------------------------------------------------------- the layer object
    const api = {
      data: () => D,
      legend() {
        return '<span class="mg-key"><i class="mg-dot mg-hab"></i>' + esc(tx('hab')) + '</span><span class="mg-key">' + esc(tx('frost')) + ' = - - -</span><span class="mg-key">' + esc(tx('edge')) + '</span><span class="mg-key">' + esc(tx('leg_exit')) + '</span>' +
          '<span class="mg-key mg-fine">' + esc(tx('distort')) + '</span><span class="mg-key mg-fine">' + esc(tx('help')) + '</span>';
      },
      intro() { return '<div class="mg-note">' + esc(D.name) + ' · ' + esc(star.th || '') + (D.stage_th ? ' · ' + esc(D.stage_th) : '') + ' · ' + esc(tx('day')) + ' ' + Math.floor(D.day || 0) + '</div>'; },
      bounds: () => null,
      onResize() {},
      start() { enterAnim(); raf = requestAnimationFrame(frame); },
      stop() {
        alive = false; cancelAnimationFrame(raf); disposeAll();
      },
      dirty() {}, fit() { homeView(true); },
      zoomBy(f) { tweens.length = 0; const d = Math.max(rig.min, Math.min(rig.max, rig.dist / f)); const d0 = rig.dist; tween(250, k => { rig.dist = d0 + (d - d0) * ease(k); }); },
      act() { /* every button is handled inside the overlay */ }
    };
    function disposeAll() {
      const seen = new Set();
      const tex = m => { for (const k in m) { const v = m[k]; if (v && v.isTexture && !seen.has(v)) { seen.add(v); v.dispose(); } } };
      scene.traverse(o => { if (o.geometry) o.geometry.dispose(); const ms = o.material ? (Array.isArray(o.material) ? o.material : [o.material]) : []; ms.forEach(m => { tex(m); m.dispose(); }); });
      if (DOT) DOT.dispose(); Object.values(GLOWS).forEach(t => t.dispose());
      scene.clear(); pickables.length = 0; labels.length = 0; anim.length = 0; tweens.length = 0;
    }
    // a handle for the render probe (tools/probes/space3d_s5b_shots.py) - read-only helpers
    G.system3d = { data: D, rig, bodies, marks: () => marks.map(h => h.userData.ti[0]), exits, screenOf: name => { const o = pickables.find(p => p.userData.name === name); return o ? screenOf(o.position) : null; },
      hoverOn: name => { const o = pickables.find(p => p.userData.name === name); if (!o) return 0; const c = screenOf(o.position); mouse.set((c.x / stage.w) * 2 - 1, -(c.y / stage.h) * 2 + 1); mouseMoved = true; return [c.x, c.y]; },
      hoverOff: () => { mouseMoved = false; mouse.set(-9, -9); }, select: (bid, fly) => { const b = bodies.find(x => x.id === bid); if (b) pickPlanet(b, !!fly); return !!b; }, selectStar: () => showCard({ kind: 'star', size: starR, name: sysName }, false),
      clickBody: bid => { const b = bodies.find(x => x.id === bid); if (!b) return false; if (hasGround(b)) descend(b); else showCard({ kind: 'planet', b, size: A.planet[b.id].sz, name: b.name }, true); return true; },
      goto: (bid, d) => { const pl = A.planet[bid]; if (!pl) return false; rig.target.copy(pl.p); rig.dist = d || pl.sz * 6; return true; }, home: () => homeView(false), idle: () => !busy && !tweens.length, hasGround,
      timing: { build_ms: Math.round(performance.now() - T0) }, firstMs: () => firstMs, info: () => ({ geometries: renderer.info.memory.geometries, textures: renderer.info.memory.textures, programs: (renderer.info.programs || []).length, labels: labels.length, pickables: pickables.length }),
      shown: () => labels.filter(l => l.on).map(l => l.el.textContent), alive: () => alive };
    return api;
  }
})();
