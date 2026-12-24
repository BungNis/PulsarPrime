/* PLANET P5 · layer `planet` · a rocky body as a 3D globe (three.js r158, global build). Ported from the approved sample docs/misc/design/planet3d_sample_2026-12-18/template_planet.html:
   the per-form look (colours / sea / ice caps / craters through `planet.variant`), regions you can click, region + body cards, site icons that turn into words when you come close.
   Nothing is generated here: every number is the server's answer of /api/v2/cosmos/screen?layer=planet (docs/plans/planet/P4_payload.md). The equirectangular texture is painted client-side from the
   hex field (ground.js, G.planetLook). Hazard zones are fixed marks (no storms). The 3D space stays dark in every theme; the panels, buttons and text around it follow the theme (.s3-* / .s4-* / .s5-* in mapgen.css).
   No WebGL (or a refused context) -> this layer is never entered: the system screen falls back to the old `surface` layer. Thai text: no letter-spacing. Every three.js resource is disposed on close. */
(function () {
  'use strict';
  const G = window.PPMapGen, T = window.THREE, L = G && G.planetLook;
  if (!G || !T || !L) return;
  const esc = G.esc;
  const webgl = (function () { try { const c = document.createElement('canvas'); return !!(c.getContext('webgl') || null); } catch (e) { return false; } })();
  if (!webgl) return;
  const { clamp, tierOf, TIERTH, TIERCOL, SITE_TH, POP, POPRANK, bTh, GC } = L;

  const TX = {
    th: { back: 'กลับระบบดาว', home: 'มุมเริ่มต้น', region_map: 'แผนที่ภูมิภาค', borders: 'เขตแดน', list: 'เขตบนดาว', fold: 'พับ/กางรายการ', body: 'ภาพรวมดาว', back_body: 'กลับภาพรวมดาว', level_F: 'มีอาณานิคมตั้งรกราก', level_L: 'มีฐาน/สิ่งก่อสร้างบางส่วน', level_E: 'ยังไม่มีคนอยู่ — มีแค่ร่องรอยสำรวจ',
      sits: 'สถานการณ์ตอนนี้', quiet: 'เงียบสงบ ไม่มีเหตุการณ์', climate: 'ภูมิอากาศและสภาพแวดล้อม', res: 'ทรัพยากร', none_res: 'ไม่มี', life: 'สิ่งมีชีวิต', no_life: 'ไม่มีสิ่งมีชีวิตพื้นถิ่น', natives: 'ชาวพื้นเมือง', danger: 'สัตว์ท้องถิ่นอันตราย',
      live: 'ที่คนอยู่', how: 'ที่คนอยู่และเขต', regions: 'เขต', hazards: 'เขตอันตราย', gravity: 'แรงโน้มถ่วง', radius: 'รัศมี', level_words: ['ไม่มี', 'น้อย', 'ปานกลาง', 'มาก'], sys: 'ระบบ', pick: 'คลิกเพื่อเลือกเขตนี้', site_go: 'คลิกเพื่อดูการ์ด',
      canvas_l: 'ดาวเคราะห์ 3 มิติ — ลากเพื่อหมุน ล้อเมาส์เพื่อซูม คลิกเขตเพื่อดูการ์ด', help: 'ชี้ = เขตขึ้นกรอบ + ทูลทิป · คลิก = เลือกเขต ซูมเข้า + การ์ด · ลาก = หมุน · ล้อเมาส์ = ซูม · Esc = กลับภาพรวม · ลายแดงเฉียง = เขตอันตราย (อยู่กับที่) · ป้ายขึ้นชื่อเมื่อซูมใกล้',
      leg_haz: 'เขตอันตราย (อยู่กับที่)', leg_terr: 'ดินแดนฝ่ายต่าง ๆ', leg_site: 'จุดที่คนอยู่/สิ่งก่อสร้าง', tier_pub: 'พลเรือน', tier_corp: 'บริษัท', tier_gov: 'รัฐบาล', tier_mil: 'ทหาร', tier_under: 'ใต้ดิน', loading: 'กำลังสร้างผิวดาว…' },
    en: { back: 'Back to system', home: 'Reset view', region_map: 'Regional map', borders: 'Borders', list: 'Regions', fold: 'Fold / open the list', body: 'Planet overview', back_body: 'Back to overview', level_F: 'Settled colony', level_L: 'A few bases / structures', level_E: 'Nobody lives here - only survey traces',
      sits: 'What is happening now', quiet: 'Quiet, nothing going on', climate: 'Climate and surroundings', res: 'Resources', none_res: 'none', life: 'Life', no_life: 'No native life', natives: 'Natives', danger: 'Dangerous local animals',
      live: 'Where people live', how: 'Settlement and regions', regions: 'Regions', hazards: 'Hazard zones', gravity: 'Gravity', radius: 'Radius', level_words: ['None', 'Little', 'Moderate', 'Plenty'], sys: 'System', pick: 'Click to select this region', site_go: 'Click for its card',
      canvas_l: '3D planet - drag to rotate, wheel to zoom, click a region for its card', help: 'Hover = region outline + tooltip · click = select region, zoom + card · drag = rotate · wheel = zoom · Esc = back to overview · red hatch = hazard zone (fixed) · names appear when close',
      leg_haz: 'Hazard zone (fixed)', leg_terr: 'Territories', leg_site: 'Settlements / structures', tier_pub: 'Civil', tier_corp: 'Corporate', tier_gov: 'Government', tier_mil: 'Military', tier_under: 'Underground', loading: 'Building the surface…' }
  };
  const tx = k => { const Lg = TX[(window.I18N && I18N.lang) || 'th'] || TX.th; return Lg[k] != null ? Lg[k] : TX.th[k] != null ? TX.th[k] : k; };

  // ---------------------------------------------------------------- 3D noise (clouds / asteroid shape)
  function h3(i, j, k, s) { let h = Math.imul(i, 374761393) + Math.imul(j, 668265263) + Math.imul(k, 1440662683) + Math.imul(s, 1274126177) | 0; h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296; }
  function vn3(x, y, z, s) {
    const xi = Math.floor(x), yi = Math.floor(y), zi = Math.floor(z); let xf = x - xi, yf = y - yi, zf = z - zi; xf = xf * xf * (3 - 2 * xf); yf = yf * yf * (3 - 2 * yf); zf = zf * zf * (3 - 2 * zf);
    const l = (a, b, t) => a + (b - a) * t;
    return l(l(l(h3(xi, yi, zi, s), h3(xi + 1, yi, zi, s), xf), l(h3(xi, yi + 1, zi, s), h3(xi + 1, yi + 1, zi, s), xf), yf), l(l(h3(xi, yi, zi + 1, s), h3(xi + 1, yi, zi + 1, s), xf), l(h3(xi, yi + 1, zi + 1, s), h3(xi + 1, yi + 1, zi + 1, s), xf), yf), zf);
  }
  function fbm3(x, y, z, s, oct, f0) { let v = 0, a = 0.5, f = f0, t = 0; for (let o = 0; o < oct; o++) { v += a * vn3(x * f + 17.3, y * f - 4.1, z * f + 9.7, s + o * 31); t += a; a *= 0.5; f *= 2.03; } return v / t; }
  // three.js SphereGeometry: u -> phi, v -> theta (from the top). Grid (x, y) -> direction.
  function dirOf(u, v) { const ph = u * Math.PI * 2, th = (1 - v) * Math.PI; return [-Math.cos(ph) * Math.sin(th), Math.cos(th), Math.sin(ph) * Math.sin(th)]; }
  const hexRGB = L.hexRGB;

  // ---------------------------------------------------------------- the stage: a renderer + a label/overlay layer owned by this layer (core.js L.stage hook)
  class PStage {
    constructor(host) {
      this.three = true; this.host = host; this.layer = null; this.dead = false;
      this.canvas = document.createElement('canvas'); this.canvas.className = 's3-canvas s5-canvas'; this.canvas.tabIndex = 0;
      this.canvas.setAttribute('role', 'application'); this.canvas.setAttribute('aria-label', tx('canvas_l'));
      this.renderer = new T.WebGLRenderer({ canvas: this.canvas, antialias: true });       // throws without WebGL: the caller falls back to the old surface layer
      host.classList.add('s3-stage', 's4-stage', 's5-host'); host.appendChild(this.canvas);
      this.ui = document.createElement('div'); this.ui.className = 's3-overlay s4-overlay s5-ov'; host.appendChild(this.ui);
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
      this.host.classList.remove('s3-stage', 's4-stage', 's5-host'); this.canvas.remove(); this.ui.remove();
      try { this.renderer.dispose(); if (this.renderer.forceContextLoss) this.renderer.forceContextLoss(); } catch (e) { /* the context is gone anyway */ }
    }
  }

  G.register('planet', {
    async load(id) {
      const d = await L.loadPlanet(id);
      if (!d || d.ok === false) return d;
      d._base = await L.baseOf(d);
      return d;
    },
    stage(el, d) {
      if (!d || d.layer !== 'planet') return null;
      try { return new PStage(el); } catch (e) { console.warn('[planet3d] no WebGL stage', e); return null; }
    },
    make(stage, d, X) {
      if (!stage.three) return G.layers.ground.make(stage, d, X);        // the context was refused: the regional 2D map still shows the same payload
      return build(stage, d, X);
    }
  });

  // ---------------------------------------------------------------- the scene
  function build(stage, D, X) {
    const renderer = stage.renderer, cv = stage.canvas, UI = stage.ui;
    const T0 = performance.now();
    const base = D._base, DD = base.D, cols = D.grid.cols, rows = D.grid.rows, W = base.W, H = base.H;
    const regs = D.regions, terrList = D.territory || [], sites = D.sites || [], hazards = D.hazards || [];
    const form = D.planet.form, rad = new T.Vector3(); const RAD = 10;
    const climate = D.planet.climate || [], skyTxt = ((climate.find(c => c[0] === 'ท้องฟ้า') || [])[1]) || '', wxTxt = ((climate.find(c => c[0] === 'สภาพอากาศ') || [])[1]) || '';
    const locked = climate.some(c => /หันหน้าเดียว/.test(c[1] || ''));
    const air = /ดำสนิท/.test(skyTxt) ? null : /ชมพู/.test(skyTxt) ? 'thin' : /เหลืองขาว/.test(skyTxt) ? 'thick_hot' : /ส้ม/.test(skyTxt) && !/ฟ้า/.test(skyTxt) ? 'methane' : /ฟ้า/.test(skyTxt) ? 'breathable' : null;
    const C = L.mkCards(D);
    const scene = new T.Scene(); scene.background = new T.Color(0x02040a);
    const camera = new T.PerspectiveCamera(40, 1, 0.05, 5000);
    const rig = { target: new T.Vector3(), theta: 0.3, phi: 1.22, dist: 38, min: RAD * 1.25, max: RAD * 9 };
    const anim = [], tweens = [], labels = [], disposables = [];
    let alive = true, raf = 0, frames = 0, firstMs = 0, selRegion = -1, hoverRegion = -1, selSite = null, showTerr = false, mouse = { x: -9, y: -9, in: false, moved: false }, listOpen = false, hoverSite = null, busy = false;

    // sun: for a tidally locked / eyeball body the day side is where the hot ground is painted
    const SUN = (function () {
      const v = new T.Vector3(1, 0.15, 0.35); if (form !== 'eyeball' && form !== 'hotrock' && !locked) return v.normalize();
      const hot = new Set(['scorch', 'melt', 'dune']), idx = []; DD.labels.forEach((l, i) => { if (hot.has(l)) idx.push(i); }); if (!idx.length) return v.normalize();
      const s = new T.Vector3(); let n = 0;
      for (let r = 0; r < rows; r += 2) for (let c = 0; c < cols; c += 2) if (idx.indexOf(DD.bio[r * cols + c]) >= 0) { const q = dirOf((c + 0.5) / cols, 1 - (r + 0.5) / rows); s.x += q[0]; s.y += q[1]; s.z += q[2]; n++; }
      return n ? s.normalize() : v.normalize();
    })();
    const shapeAt = (form === 'asteroid') ? (dx, dy, dz) => 0.72 + 0.5 * fbm3(dx, dy, dz, 99, 3, 0.9) + dx * dx * 0.35 : () => 1;
    const pos = (x, y, h) => { const q = dirOf(x / cols, 1 - y / rows); const sh = shapeAt(q[0], q[1], q[2]); return { dir: new T.Vector3(q[0], q[1], q[2]), p: new T.Vector3(q[0], q[1], q[2]).multiplyScalar(RAD * sh * (h || 1)) }; };
    const gridXY = r => [r.center[0] + 0.5 + 0.5 * (r.center[1] & 1), r.center[1] + 0.5];

    // stars + sun glow
    (function () { const p = [], c = []; let s = 4; const rn = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); for (let i = 0; i < 3500; i++) { const u = rn() * 2 - 1, t = rn() * Math.PI * 2, dd = 2000; p.push(dd * Math.sqrt(1 - u * u) * Math.cos(t), dd * u, dd * Math.sqrt(1 - u * u) * Math.sin(t)); const k = 0.3 + 0.7 * rn(); c.push(k * 0.9, k * 0.92, k); }
      const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(p, 3)); g.setAttribute('color', new T.Float32BufferAttribute(c, 3)); scene.add(new T.Points(g, new T.PointsMaterial({ size: 1.5, sizeAttenuation: false, vertexColors: true }))); })();
    function glowTex(rgb, soft) { const c = document.createElement('canvas'); c.width = c.height = 128; const x = c.getContext('2d'); const g = x.createRadialGradient(64, 64, 0, 64, 64, 64); g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.12, 'rgba(' + rgb + ',0.95)'); g.addColorStop(soft, 'rgba(' + rgb + ',0.2)'); g.addColorStop(1, 'rgba(' + rgb + ',0)'); x.fillStyle = g; x.fillRect(0, 0, 128, 128); const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; return t; }
    const sunSpr = new T.Sprite(new T.SpriteMaterial({ map: glowTex('255,244,220', 0.35), blending: T.AdditiveBlending, depthWrite: false, transparent: true })); sunSpr.scale.set(120, 120, 1); sunSpr.position.copy(SUN).multiplyScalar(900); scene.add(sunSpr);
    const dl = new T.DirectionalLight(0xfff4dc, 2.4); dl.position.copy(SUN).multiplyScalar(100); scene.add(dl); scene.add(new T.AmbientLight(0x6070a0, 0.2));
    const spin = new T.Group(); scene.add(spin);

    // the globe: the painted terrain canvas is the texture
    const geo = new T.SphereGeometry(RAD, 128, 80);
    if (form === 'asteroid') { const p = geo.attributes.position; for (let i = 0; i < p.count; i++) { const v = new T.Vector3().fromBufferAttribute(p, i).normalize(); p.setXYZ(i, ...v.multiplyScalar(RAD * shapeAt(v.x, v.y, v.z)).toArray()); } geo.computeVertexNormals(); }
    const tex = new T.CanvasTexture(base.canvas); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 4;
    // SATLOOK · height / water / ice of the painter light the ground: relief, sun glint on water, haze, a night side you can still read
    const dtex = new T.CanvasTexture(base.data); dtex.wrapS = T.RepeatWrapping; dtex.anisotropy = 4;
    const airC = ({ breathable: '#7fb8ff', thin: '#c89a7a', thick_hot: '#ffcf8a', methane: '#e0a050' })[air];
    const cloudy = !!airC && air !== 'thin' && /เมฆ|หมอก/.test(wxTxt);
    const NOISE = 'float h31(vec3 p){p=fract(p*.1031);p+=dot(p,p.zyx+31.32);return fract((p.x+p.y)*p.z);} float vn(vec3 p){vec3 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(mix(h31(i),h31(i+vec3(1,0,0)),f.x),mix(h31(i+vec3(0,1,0)),h31(i+vec3(1,1,0)),f.x),f.y),mix(mix(h31(i+vec3(0,0,1)),h31(i+vec3(1,0,1)),f.x),mix(h31(i+vec3(0,1,1)),h31(i+vec3(1,1,1)),f.x),f.y),f.z);} float fbm(vec3 p){float a=.5,v=0.;for(int i=0;i<7;i++){v+=a*vn(p);p=p*2.03+vec3(17.1,9.2,4.7);a*=.5;}return v;}';
    let cloudRT = null;
    if (cloudy) {                                              // painted once on the graphics card, then it is only a picture
      cloudRT = new T.WebGLRenderTarget(2048, 1024, { depthBuffer: false, generateMipmaps: true, minFilter: T.LinearMipmapLinearFilter }); cloudRT.texture.wrapS = T.RepeatWrapping;
      const sd = (L.hashStr(D.id) % 997) / 7, qs = new T.Scene(), qc = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1);
      const qm = new T.ShaderMaterial({ uniforms: { sd: { value: sd }, lo: { value: air === 'breathable' ? 0.49 : 0.52 } }, depthTest: false, depthWrite: false, vertexShader: 'varying vec2 vUv; void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}',
        fragmentShader: 'varying vec2 vUv; uniform float sd,lo; ' + NOISE + ` void main(){ float ph=vUv.x*6.2831853, th=(1.-vUv.y)*3.14159265; vec3 d=vec3(-cos(ph)*sin(th),cos(th),sin(ph)*sin(th));
          for(int i=0;i<7;i++){ float k=float(i); vec3 c=normalize(vec3(h31(vec3(k,sd,1.))-.5,(h31(vec3(k,sd,2.))-.5)*1.1,h31(vec3(k,sd,3.))-.5)); float q=distance(d,c), a=2.6*exp(-q*q*26.)*(c.y>0.?1.:-1.); d=d*cos(a)+cross(c,d)*sin(a)+c*dot(c,d)*(1.-cos(a)); }
          vec3 p=d*vec3(2.1,3.4,2.1)+sd; vec3 w=vec3(fbm(p+3.1),fbm(p+7.7),fbm(p+12.9))-.5; float n=fbm(p*1.25+w*1.9), big=vn(d*1.6+sd*2.);
          float belt=.05*cos(d.y*9.)-.03; float a=smoothstep(lo-.02,lo+.24,n+(big-.5)*.24+belt); float fine=fbm(p*6.+w*4.); a*=.35+.65*smoothstep(.28,.66,fine); a*=.82+.18*fbm(p*14.); gl_FragColor=vec4(vec3(clamp(a,0.,1.)),1.); }` });
      const qg = new T.PlaneGeometry(2, 2); qs.add(new T.Mesh(qg, qm)); renderer.setRenderTarget(cloudRT); renderer.render(qs, qc); renderer.setRenderTarget(null); qg.dispose(); qm.dispose();
    }
    const cu = { value: 0 }, VS = 'varying vec2 vUv; varying vec3 vO,vN,vW; void main(){ vUv=uv; vO=normalize(normal); vN=normalize(mat3(modelMatrix)*normal); vec4 w=modelMatrix*vec4(position,1.); vW=w.xyz; gl_Position=projectionMatrix*viewMatrix*w; }';
    const globe = new T.Mesh(geo, new T.ShaderMaterial({ uniforms: { map: { value: tex }, dat: { value: dtex }, cl: { value: cloudRT ? cloudRT.texture : dtex }, hasC: { value: cloudRT ? 1 : 0 }, cu, sun: { value: SUN }, px: { value: new T.Vector2(1 / W, 1 / H) }, air: { value: new T.Color(airC || '#000000') }, hz: { value: airC ? (air === 'thin' ? 0.10 : air === 'breathable' ? 0.30 : 0.42) : 0 } }, vertexShader: VS,
      fragmentShader: `uniform sampler2D map,dat,cl; uniform vec3 sun,air; uniform vec2 px; uniform float hasC,hz,cu; varying vec2 vUv; varying vec3 vO,vN,vW;
        void main(){ vec3 V=normalize(cameraPosition-vW), G=normalize(vN); vec4 q=texture2D(dat,vUv); float water=q.g;
          float hl=texture2D(dat,vUv-vec2(px.x,0.)).r, hr=texture2D(dat,vUv+vec2(px.x,0.)).r, hd=texture2D(dat,vUv-vec2(0.,px.y)).r, hu=texture2D(dat,vUv+vec2(0.,px.y)).r;
          vec3 O=normalize(vO), E=normalize(vec3(O.z,0.,-O.x)+vec3(1e-5)), Nn=normalize(vec3(0.,1.,0.)-O*O.y+vec3(0.,1e-5,0.)); float bump=(1.-water)*2.2; vec2 g=clamp(vec2(hr-hl,hu-hd)*bump,-.6,.6);
          vec3 n=normalize(O-E*g.x-Nn*g.y); mat3 R=mat3(viewMatrix); vec3 N=normalize(G+(n-O)); 
          float d0=dot(G,sun), d=dot(N,sun), day=smoothstep(-.12,.22,d0), lit=max(d,0.)*day; vec3 c=texture2D(map,vUv).rgb;
          float sh=hasC>0.5?texture2D(cl,vUv-vec2(cu/6.2831853,0.)+vec2(.0035,.002)).r:0.; lit*=1.-.55*sh;
          vec3 warm=mix(vec3(1.35,.72,.42),vec3(1.),smoothstep(0.,.35,d0)); vec3 col=c*(lit*1.55*warm+day*.075*vec3(.8,.9,1.1));
          col+=c*(1.-day)*vec3(.105,.135,.21)+(1.-day)*vec3(.0012,.0022,.005);
          vec3 Hh=normalize(sun+V); float gl=max(dot(G,Hh),0.); float sp=pow(gl,500.)*.38+pow(gl,70.)*.08+pow(gl,10.)*.03; col+=vec3(1.,.93,.8)*sp*water*day*(1.-.8*sh);
          float rim=1.-max(dot(G,V),0.); col=mix(col,air*(.06+.95*day)*.85,hz*(.22+.78*pow(rim,2.4))*(.12+.88*day)); col+=air*hz*.02*(1.-day)*rim;
          gl_FragColor=vec4(col,1.); gl_FragColor.rgb=gl_FragColor.rgb/(1.+max(vec3(0.),gl_FragColor.rgb-.65)*.55);
          #include <colorspace_fragment>
        }` })); spin.add(globe);

    // overlay: region borders, hazard hatch, territory tint (optional), hover / selected region
    const reg = base.reg, border = new Uint8Array(W * H);
    for (let py = 0; py < H; py++) for (let px = 0; px < W; px++) { const i = py * W + px, k = reg[i]; if (reg[py * W + ((px + 1) % W)] !== k || (py < H - 1 && reg[i + W] !== k)) border[i] = 1; }
    const oc = document.createElement('canvas'); oc.width = W; oc.height = H; const ox = oc.getContext('2d');
    const stat = document.createElement('canvas'); stat.width = W; stat.height = H; (function () {
      const x = stat.getContext('2d'), im = x.createImageData(W, H), o = im.data; for (let i = 0; i < W * H; i++) if (border[i]) { const q = i * 4; o[q] = 220; o[q + 1] = 235; o[q + 2] = 255; o[q + 3] = 26; }
      x.putImageData(im, 0, 0);
      const pat = (() => { const c = document.createElement('canvas'); c.width = c.height = 10; const y = c.getContext('2d'); y.strokeStyle = 'rgba(255,80,66,.9)'; y.lineWidth = 2; y.beginPath(); y.moveTo(-1, 11); y.lineTo(11, -1); y.moveTo(-1, 1); y.lineTo(1, -1); y.moveTo(9, 11); y.lineTo(11, 9); y.stroke(); return x.createPattern(c, 'repeat'); })();
      hazards.forEach(h => { const cx = h.x / cols * W, cy = h.y / rows * H, lat = (0.5 - h.y / rows) * Math.PI, ry = 3.2 / rows * H * 1.0, rx = Math.min(W / 4, ry / Math.max(0.12, Math.cos(lat)) * 1.0);
        x.save(); x.beginPath(); x.ellipse(cx, cy, rx, ry, 0, 0, 7); x.fillStyle = 'rgba(210,50,40,.16)'; x.fill(); x.fillStyle = pat; x.globalAlpha = 0.8; x.fill(); x.globalAlpha = 1; x.strokeStyle = 'rgba(255,90,74,.9)'; x.lineWidth = 2; x.stroke(); x.restore(); });
    })();
    const hl = document.createElement('canvas'); hl.width = W; hl.height = H; const hlx = hl.getContext('2d'), hlim = hlx.createImageData(W, H);
    const otex = new T.CanvasTexture(oc); otex.colorSpace = T.SRGBColorSpace;
    const overlay = new T.Mesh(geo.clone().scale(1.004, 1.004, 1.004), new T.MeshBasicMaterial({ map: otex, transparent: true, depthWrite: false })); spin.add(overlay);
    let ovDirty = true;
    function paintOverlay() {
      ovDirty = false; ox.clearRect(0, 0, W, H);
      if (showTerr) { const tr = base._terr || (base._terr = L.buildTerritory(D, base)); ox.drawImage(tr.canvas, 0, 0); }
      ox.drawImage(stat, 0, 0);
      const d = hlim.data; d.fill(0); const ks = [[selRegion, 255, 211, 107, 46, 240], [hoverRegion, 127, 211, 255, 52, 240]];
      for (const [k, r, g, b, a, ab] of ks) { if (k < 0) continue; for (let i = 0; i < W * H; i++) if (reg[i] === k) { const q = i * 4; if (border[i]) { d[q] = r; d[q + 1] = g; d[q + 2] = b; d[q + 3] = ab; } else if (d[q + 3] < a) { d[q] = r; d[q + 1] = g; d[q + 2] = b; d[q + 3] = a; } } }
      hlx.putImageData(hlim, 0, 0); ox.drawImage(hl, 0, 0); otex.needsUpdate = true;
    }

    // night lights (only on the dark side)
    (function () {
      const lw = 2048, lh = 1024, lc = document.createElement('canvas'); lc.width = lw; lc.height = lh; const lx = lc.getContext('2d'); lx.fillStyle = '#000'; lx.fillRect(0, 0, lw, lh); lx.globalCompositeOperation = 'lighter';
      const SZ = { capital: 26, city: 18, native: 11, town: 9, dome: 9, undercity: 5, floating: 7, spaceport: 8, outpost: 5, village: 5 }; let any = false;
      sites.forEach(s => { const sz = SZ[s.t]; if (!sz || s.restricted) return; any = true; const u = s.x / cols * lw, v = s.y / rows * lh, col = s.t === 'native' || s.t === 'village' ? '190,255,205' : '255,205,130', st = 1 / Math.max(0.25, Math.sin(Math.PI * s.y / rows));
        let q = L.hashStr(D.id + s.id); const rn = () => ((q = (Math.imul(q, 1664525) + 1013904223) >>> 0) / 4294967296), dot = (x, y, r, a) => { const gg = lx.createRadialGradient(x, y, 0, x, y, r); gg.addColorStop(0, 'rgba(' + col + ',' + a + ')'); gg.addColorStop(1, 'rgba(0,0,0,0)'); lx.fillStyle = gg; lx.fillRect(x - r, y - r, r * 2, r * 2); };
        dot(u, v, sz * 1.5, 0.6); dot(u, v, sz * 0.7, 0.9); dot(u, v, sz * 0.4, 1); const arms = 3 + Math.floor(rn() * 3), a0 = rn() * 6.3;                     // a bright core, streets running out of it, loose suburbs
        for (let k = 0; k < sz * 7; k++) { const arm = rn() < 0.6, t = Math.pow(rn(), 1.6) * sz * (arm ? 1.5 : 1), an = arm ? a0 + Math.floor(rn() * arms) * 6.283 / arms + (rn() - 0.5) * 0.28 : rn() * 6.283; dot(u + Math.cos(an) * t * st, v + Math.sin(an) * t, 0.9 + rn() * 1.1, 0.25 + rn() * 0.6); } });
      if (!any) return; const lt = new T.CanvasTexture(lc);
      spin.add(new T.Mesh(geo.clone().scale(1.002, 1.002, 1.002), new T.ShaderMaterial({ uniforms: { map: { value: lt }, sun: { value: SUN } }, transparent: true, depthWrite: false, blending: T.AdditiveBlending,
        vertexShader: 'varying vec2 vUv; varying vec3 vN; void main(){ vUv=uv; vN=normalize(mat3(modelMatrix)*normal); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
        fragmentShader: 'uniform sampler2D map; uniform vec3 sun; varying vec2 vUv; varying vec3 vN; void main(){ float n=smoothstep(0.12,-0.16,dot(normalize(vN),sun)); gl_FragColor=vec4(texture2D(map,vUv).rgb*n*1.7,1.0); }' })));
    })();
    // air glow + clouds (read from the sky / weather lines of the climate card)
    if (airC) {
      scene.add(new T.Mesh(new T.SphereGeometry(RAD * 1.055, 96, 64), new T.ShaderMaterial({ uniforms: { c: { value: new T.Color(airC) }, sun: { value: SUN } }, transparent: true, depthWrite: false, side: T.BackSide, blending: T.AdditiveBlending,
        vertexShader: 'varying vec3 vN; varying vec3 vV; void main(){ vN=normalize(mat3(modelMatrix)*normal); vec4 w=modelMatrix*vec4(position,1.0); vV=normalize(cameraPosition-w.xyz); gl_Position=projectionMatrix*viewMatrix*w; }',
        fragmentShader: 'uniform vec3 c; uniform vec3 sun; varying vec3 vN; varying vec3 vV; void main(){ float k=abs(dot(normalize(vN),normalize(vV))); float f=pow(smoothstep(0.0,0.32,k),1.6); float s=dot(-normalize(vN),-sun); float d=smoothstep(-0.35,0.45,s); vec3 t=mix(vec3(1.0,0.5,0.25),vec3(1.0),smoothstep(-0.05,0.4,s)); gl_FragColor=vec4(c*t*f*(0.03+d)*' + (air === 'thin' ? '0.55' : '1.15') + ',1.0); }' })));
      if (cloudRT) {
        const col = air === 'breathable' ? [1, 1, 1] : air === 'methane' ? [0.85, 0.55, 0.28] : [0.9, 0.72, 0.42];
        const clouds = new T.Mesh(new T.SphereGeometry(RAD * 1.012, 96, 64), new T.ShaderMaterial({ uniforms: { cl: { value: cloudRT.texture }, sun: { value: SUN }, col: { value: new T.Vector3(...col) }, near: { value: 1 } }, transparent: true, depthWrite: false, vertexShader: VS,
          fragmentShader: `uniform sampler2D cl; uniform vec3 sun,col; uniform float near; varying vec2 vUv; varying vec3 vO,vN,vW; void main(){ vec3 V=normalize(cameraPosition-vW), G=normalize(vN); float a=texture2D(cl,vUv).r, b=texture2D(cl,vUv+vec2(.004,.003)).r; float d0=dot(G,sun), day=smoothstep(-.14,.25,d0);
            float sd=clamp(1.+(a-b)*1.8,.62,1.25); vec3 warm=mix(vec3(1.3,.62,.38),vec3(1.),smoothstep(-.02,.34,d0)); vec3 c=col*(max(d0,0.)*.92*sd*warm+day*.10+(1.-day)*vec3(.012,.016,.028)); float e=max(dot(G,V),0.); gl_FragColor=vec4(c,a*.94*near*(.25+.75*day)*smoothstep(0.,.22,e));
            #include <colorspace_fragment>
          }` })); spin.add(clouds); anim.push(t => { clouds.rotation.y = t / 160000; cu.value = clouds.rotation.y; clouds.material.uniforms.near.value = clamp((rig.dist - RAD * 1.5) / (RAD * 1.5), 0.12, 1); });       // thins out when you come close
      }
    }

    // ---------------------------------------------------------------- labels (DOM over the canvas; greedy no-overlap like system3d)
    const labEl = document.createElement('div'); labEl.className = 's4-labels s5-labels'; labEl.style.cssText = 'position:absolute;inset:0;pointer-events:none;overflow:hidden'; UI.appendChild(labEl);
    function addLabel(o) {
      const el = document.createElement(o.onClick ? 'button' : 'div'); el.className = 's4-lb ' + o.cls; if (o.onClick) { el.type = 'button'; el.addEventListener('click', e => { e.stopPropagation(); o.onClick(); }); }
      el.innerHTML = o.full; labEl.appendChild(el); const rec = Object.assign({ el, mode: 'f', on: false, sx: 0, sy: 0, w: 0, h: 0 }, o); labels.push(rec); return rec;
    }
    const sitePins = [], towns = [];
    sites.forEach(s => {
      const P_ = pos(s.x, s.y, 1.008), tier = tierOf(s), nm = s.restricted ? '\u26d4' : (s.here ? '\ud83d\udccd ' : '') + s.th, ic = s.restricted ? '\u26d4' : (s.icon || '\u2022');
      const pin = new T.Mesh(new T.SphereGeometry(G.models ? 0.035 : 0.09, 8, 6), new T.MeshBasicMaterial({ color: new T.Color(TIERCOL[tier]) })); pin.position.copy(P_.p); spin.add(pin);
      if (G.models) {                                              // MAPMODEL · a little town / port / mine standing on the ground; a hidden place shows only that it is closed
        const m = new T.Matrix4(), gap = Math.min(...sites.map(o => (o === s ? 9 : pos(o.x, o.y, 1.001).p.distanceTo(P_.p)))), k = Math.max(0.075, Math.min(0.2 + Math.min(10, s.rank || 2) * 0.012, gap * 0.55));        // neighbours share the ground instead of standing in each other
        m.compose(P_.dir.clone().multiplyScalar(RAD * 1.001), new T.Quaternion().setFromUnitVectors(new T.Vector3(0, 1, 0), P_.dir), new T.Vector3(k, k, k));
        towns.push({ kind: s.restricted ? 'masked' : G.models.SITE[s.t] || 'camp', col: new T.Color(TIERCOL[tier]).getHex(), seed: L.hashStr(String(s.id)), m });
      }
      const lb = addLabel({ kind: 'site', cls: 's4-mk k-' + tier, full: '<span class="k-' + tier + '">' + esc(ic) + ' ' + esc(nm) + '</span>', short: '<span class="k-' + tier + '">' + esc(ic) + '</span>', near: s.here ? 99 : 26, dir: P_.dir, obj: pin, pri: s.here ? 9 : 3 + (s.rank || 0) * 0.1, site: s });
      sitePins.push({ s, pin, lb });
    });
    if (towns.length) spin.add(G.models.bake(towns, { hull: G.models.hullMat({ dir: SUN, fill: 0.42 }), lamp: G.models.lampMat(), halo: G.models.haloMat(0.09) }));
    hazards.forEach(h => {
      const P_ = pos(h.x, h.y, 1.006); const ring = new T.Mesh(new T.RingGeometry(0.3, 0.44, 40), new T.MeshBasicMaterial({ color: 0xff5a4a, side: T.DoubleSide, transparent: true, opacity: 0.9, depthWrite: false })); ring.position.copy(P_.p); spin.add(ring); ring.lookAt(P_.p.clone().multiplyScalar(2));
      addLabel({ kind: 'haz', cls: 's4-mk k-mil', full: '\u26a0 ' + esc(h.th), short: '\u26a0', near: 22, dir: P_.dir, obj: ring, pri: 2, haz: h });
    });
    regs.forEach(r => { const xy = gridXY(r), P_ = pos(xy[0], xy[1], 1.0); addLabel({ kind: 'reg', cls: 's5-rg' + (r.sea ? ' sea' : ''), full: esc(r.name), near: 21, dir: P_.dir, obj: { position: P_.p }, pri: 0.5, region: r }); });

    // ---------------------------------------------------------------- UI (panels follow the theme; canvas stays dark)
    const pools = (kind) => '<span class="mg-key"><i class="mg-dot" style="background:' + TIERCOL[kind] + '"></i>' + esc(tx('tier_' + kind)) + '</span>';
    const mk = (tag, cls, html) => { const e = document.createElement(tag); e.className = cls; e.innerHTML = html || ''; UI.appendChild(e); return e; };
    const hasTerr = terrList.length > 0;
    const top = mk('div', 's3-top s4-top s3-ui', '<button type="button" class="s3-btn s4-back" data-p5="back"><span aria-hidden="true">&lsaquo;</span> ' + esc(tx('back')) + '</button>' +
      '<button type="button" class="s3-go s5-go" data-p5="regional">' + esc(tx('region_map')) + ' &rsaquo;</button>' + (hasTerr ? '<label class="s3-chk"><input type="checkbox" data-p5="terr"> ' + esc(tx('borders')) + '</label>' : '') +
      '<button type="button" class="s3-btn" data-p5="home">' + esc(tx('home')) + '</button>');
    const listEl = mk('aside', 's4-list s3-panel s3-ui', ''); const cardEl = mk('div', 's3-card s4-card s3-panel s3-ui s5-card', ''); cardEl.setAttribute('role', 'status'); cardEl.setAttribute('aria-live', 'polite');
    const tip = mk('div', 's4-tip s3-panel s5-tip', ''); tip.hidden = true; tip.setAttribute('role', 'tooltip');
    function paintList() {
      let h = '<div class="s3-ph"><b>' + esc(tx('list')) + ' ' + regs.length + '</b><button type="button" class="s3-btn s3-sq" data-p5="fold" aria-expanded="' + listOpen + '" aria-label="' + esc(tx('fold')) + '">' + (listOpen ? '&minus;' : '+') + '</button></div>';
      if (listOpen) h += '<ul class="s4-bl">' + regs.map(r => '<li><button type="button" data-p5="reg" data-i="' + r.i + '"' + (selRegion === r.i ? ' aria-current="true"' : '') + '>' + esc(r.name) + '<small>' + esc(bTh(r.main)) + (r.hazard ? ' \u26a0' : '') + '</small></button></li>').join('') + '</ul>';
      listEl.innerHTML = h;
    }
    paintList();
    function bodyCard() {
      const P = D.planet, lvl = tx('level_' + D.level);
      const sitsH = D.situations.length ? D.situations.map(q => '<div class="s5-sit ' + esc(q.tone) + '"><b>' + esc(q.th) + '</b>' + (regs[q.region] ? ' · ' + esc(regs[q.region].name) : '') + '<br>' + esc(q.why) + (q.offer ? '<br><i>' + esc(q.offer) + '</i>' : '') + '</div>').join('') : '<div class="s5-k">' + esc(tx('quiet')) + '</div>';
      const pops = POPRANK.filter(t => sites.some(s => s.t === t)).map(t => (SITE_TH[t] || t) + ' ' + sites.filter(s => s.t === t).length);
      const res = P.resources || [], bar = v => '<span class="s5-bar">' + '\u25ae'.repeat(v) + '<i>' + '\u25ae'.repeat(3 - v) + '</i></span> ' + esc(tx('level_words')[v]);
      const lf = P.life;
      return '<b>' + esc(D.name) + '</b><div class="s5-k">' + esc(P.form_th || '') + ' · ' + esc(tx('sys')) + ' ' + esc(String(D.sys)) + '</div>' + (lvl ? '<div class="s5-k">' + esc(lvl) + '</div>' : '') +
        '<h5>' + esc(tx('sits')) + '</h5>' + sitsH +
        '<details open><summary>' + esc(tx('climate')) + '</summary><table class="s5-tb">' + climate.map(c => '<tr><td>' + esc(c[0]) + '</td><td>' + esc(c[1]) + '</td></tr>').join('') + '</table></details>' +
        '<details open><summary>' + esc(tx('res')) + '</summary><table class="s5-tb">' + res.filter(x => x.v).map(x => '<tr><td>' + esc(x.th) + '</td><td>' + bar(x.v) + '</td></tr>').join('') + '</table><div class="s3-fine">' + esc(tx('none_res')) + ': ' + res.filter(x => !x.v).map(x => esc(x.th)).join(' · ') + '</div></details>' +
        '<details' + (lf ? ' open' : '') + '><summary>' + esc(tx('life')) + '</summary>' + (lf ? ((lf.list || []).length ? '<ul>' + lf.list.map(x => '<li>' + esc(x) + '</li>').join('') + '</ul>' : '') + (lf.natives ? '<div>' + esc(tx('natives')) + ': ' + esc(lf.natives.tech) + ' · ' + esc(lf.natives.mood) + '</div>' : '') + '<div class="s5-k">' + esc(tx('danger')) + ': ' + esc(lf.danger) + '</div>' : '<div class="s5-k">' + esc(tx('no_life')) + '</div>') + '</details>' +
        '<details><summary>' + esc(tx('how')) + '</summary>' + esc(tx('regions')) + ' ' + regs.length + ' · ' + esc(tx('hazards')) + ' ' + hazards.length + '<br>' + esc(tx('live')) + ': ' + esc(pops.join(' · ') || '-') + '<br>' + esc(tx('gravity')) + ' ' + (P.gravity_g != null ? P.gravity_g : '-') + ' g · ' + esc(tx('radius')) + ' ' + (P.radius_km != null ? Math.round(P.radius_km) : '-') + ' km</details>';
    }
    function showBody() { selRegion = -1; selSite = null; ovDirty = true; cardEl.innerHTML = bodyCard(); cardEl.hidden = false; paintList(); }
    function showRegion(i) {
      const r = regs[i]; if (!r) return; selRegion = i; selSite = null; ovDirty = true; cardEl.innerHTML = '<button type="button" class="s5-backlink" data-p5="body">&larr; ' + esc(tx('back_body')) + '</button>' + C.regionCard(r, true); cardEl.hidden = false; paintList();
    }
    function showSite(s) {
      selSite = s; selRegion = s.region != null ? s.region : -1; ovDirty = true; cardEl.innerHTML = '<button type="button" class="s5-backlink" data-p5="body">&larr; ' + esc(tx('back_body')) + '</button>' + C.siteCard(s); cardEl.hidden = false; paintList();
    }
    showBody();
    function goBack() { const st = G.state.stack; const prev = st[st.length - 2]; if (prev) X.open(prev.layer, prev.id, {}); }
    function openRegional(focus) { G._pgFocus = focus != null ? focus : null; Promise.resolve(X.open('ground', D.id, {})); }

    // ---------------------------------------------------------------- camera
    const ease = k => (k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2);
    const reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
    function tween(dur, fn, done) { if (reduced) { fn(1); if (done) done(); return; } tweens.push({ t0: performance.now(), dur, fn, done }); }
    function placeCam() { const sp = Math.sin(rig.phi); camera.position.set(rig.target.x + rig.dist * sp * Math.sin(rig.theta), rig.target.y + rig.dist * Math.cos(rig.phi), rig.target.z + rig.dist * sp * Math.cos(rig.theta)); camera.lookAt(rig.target); }
    function faceDir(dir, dist) {
      const wd = dir.clone().applyEuler(spin.rotation).normalize(), th1 = Math.atan2(wd.x, wd.z), ph1 = clamp(Math.acos(clamp(wd.y, -1, 1)), 0.2, 2.94), t0 = rig.theta, p0 = rig.phi, d0 = rig.dist;
      let dth = th1 - t0; dth = Math.atan2(Math.sin(dth), Math.cos(dth)); const dd = dist == null ? d0 : dist; tweens.length = 0;
      tween(850, q => { const e = ease(q); rig.theta = t0 + dth * e; rig.phi = p0 + (ph1 - p0) * e; rig.dist = d0 + (dd - d0) * e; });
    }
    function homeView(animate) {
      const me = sites.find(s => s.here), md = me ? pos(me.x, me.y, 1).dir.clone().applyEuler(spin.rotation).normalize() : null;   // STARTPIN · open facing the character
      const th = md ? Math.atan2(md.x, md.z) : Math.atan2(SUN.x, SUN.z) - (form === 'eyeball' ? 1.3 : 0.6), ph = md ? clamp(Math.acos(clamp(md.y, -1, 1)), 0.35, 2.6) : 1.22, d0 = rig.dist, t0 = rig.theta, p0 = rig.phi; let dth = th - t0; dth = Math.atan2(Math.sin(dth), Math.cos(dth)); tweens.length = 0;
      const set = q => { const e = ease(q); rig.theta = t0 + dth * e; rig.phi = p0 + (ph - p0) * e; rig.dist = d0 + (38 - d0) * e; };
      if (animate) tween(700, set); else set(1);
    }
    function pickRegion(i, fly) { const r = regs[i]; if (!r) return; showRegion(i); const xy = gridXY(r), P_ = pos(xy[0], xy[1], 1); if (fly !== false) faceDir(P_.dir, RAD * 2.2); }
    function pickSite(s, fly) { showSite(s); const P_ = pos(s.x, s.y, 1); if (fly !== false) faceDir(P_.dir, RAD * 1.7); }

    // ---------------------------------------------------------------- input
    const ray = new T.Raycaster(), mv = new T.Vector2(); let drag = null, moved = 0; const pts = new Map(); let pinch = null; const keys = {};
    function ndc(e) { mv.set((e.offsetX / stage.w) * 2 - 1, -(e.offsetY / stage.h) * 2 + 1); }
    function regionAt() { ray.setFromCamera(mv, camera); const h = ray.intersectObject(globe, false)[0]; if (!h || !h.uv) return -1; const px = Math.min(W - 1, (h.uv.x * W) | 0), py = Math.min(H - 1, ((1 - h.uv.y) * H) | 0); return reg[py * W + px]; }
    function siteNear(mx, my) { let best = null, bd = 15; sitePins.forEach(sp => { const l = sp.lb; if (!l.vis) return; const dd = Math.hypot(l.sx - mx, l.sy - my); if (dd < bd) { bd = dd; best = sp; } }); return best; }
    cv.addEventListener('contextmenu', e => e.preventDefault());
    cv.addEventListener('pointerdown', e => {
      cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pts.size === 1) { drag = { x: e.clientX, y: e.clientY }; moved = 0; cv.classList.add('drag'); tweens.length = 0; }
      else if (pts.size === 2) { const [a, b] = [...pts.values()]; pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), dist: rig.dist }; }
    });
    cv.addEventListener('pointermove', e => {
      ndc(e); mouse.x = e.offsetX; mouse.y = e.offsetY; mouse.in = true; mouse.moved = true;
      const p = pts.get(e.pointerId); if (!p) return;
      if (pts.size === 2 && pinch) { p.x = e.clientX; p.y = e.clientY; const [a, b] = [...pts.values()]; const dd = Math.hypot(a.x - b.x, a.y - b.y); rig.dist = clamp(pinch.dist * pinch.d / Math.max(1, dd), rig.min, rig.max); moved = 99; return; }
      if (!drag) return; const dx = e.clientX - drag.x, dy = e.clientY - drag.y; moved += Math.abs(dx) + Math.abs(dy); drag.x = e.clientX; drag.y = e.clientY; p.x = e.clientX; p.y = e.clientY;
      const k = clamp(rig.dist / 38, 0.35, 1.6); rig.theta -= dx * 0.005 * k; rig.phi = clamp(rig.phi - dy * 0.005 * k, 0.15, 2.99);
    });
    const up = e => { const had = pts.delete(e.pointerId), was = drag; if (!pts.size) { drag = null; pinch = null; cv.classList.remove('drag'); } if (had && was && moved < 5 && e.type === 'pointerup' && !pinch) { ndc(e); clickAt(e.offsetX, e.offsetY); } if (pts.size < 2) pinch = null; };
    cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
    cv.addEventListener('pointerleave', () => { mouse.in = false; mouse.moved = true; });
    cv.addEventListener('wheel', e => { e.preventDefault(); tweens.length = 0; rig.dist = clamp(rig.dist * Math.pow(1.0012, e.deltaY), rig.min, rig.max); }, { passive: false });
    cv.addEventListener('keydown', e => {
      const k = e.key.toLowerCase();
      if (k === 'escape') { if (selRegion >= 0 || selSite) { showBody(); homeView(true); } e.preventDefault(); }
      else if (k === '+' || k === '=') { api.zoomBy(1.3); e.preventDefault(); } else if (k === '-' || k === '_') { api.zoomBy(1 / 1.3); e.preventDefault(); }
      else if (/^arrow/.test(k)) { keys[k] = 1; e.preventDefault(); }
    });
    cv.addEventListener('keyup', e => { delete keys[e.key.toLowerCase()]; });
    cv.addEventListener('blur', () => { for (const k in keys) delete keys[k]; });
    function clickAt(mx, my) {
      const sp = siteNear(mx, my); if (sp) { pickSite(sp.s, true); return; }
      const k = regionAt(); if (k >= 0) pickRegion(k, true);
    }
    UI.addEventListener('click', e => {
      const b = e.target.closest('[data-p5]'); if (!b) return; const a = b.dataset.p5;
      if (a === 'back') goBack(); else if (a === 'regional') openRegional(null); else if (a === 'home') { showBody(); homeView(true); }
      else if (a === 'fold') { listOpen = !listOpen; paintList(); } else if (a === 'reg') pickRegion(+b.dataset.i, true); else if (a === 'body') { showBody(); homeView(true); }
      else if (a === 'close') { showBody(); } else if (a === 'terr') { showTerr = b.checked; ovDirty = true; }
      else if (a === 'regional') openRegional(+b.dataset.i);
      else if (a === 'local') { Promise.resolve(X.open('ground_local', D.id + '|' + b.dataset.c + ',' + b.dataset.r, {})); }
    });
    // the region card's own "regional map" button carries data-pg=regional (shared card builder)
    UI.addEventListener('click', e => { const b = e.target.closest('[data-pg]'); if (!b) return; const a = b.dataset.pg; if (a === 'regional') openRegional(+b.dataset.i); else if (a === 'local') Promise.resolve(X.open('ground_local', D.id + '|' + b.dataset.c + ',' + b.dataset.r, {})); else if (a === 'close') showBody(); });

    // ---------------------------------------------------------------- per-frame: labels, hover
    const tmp = new T.Vector3(), nrm = new T.Vector3(), cpos = new T.Vector3();
    function layoutLabels() {
      const boxes = [], Wd = stage.w, Hd = stage.h; const order = labels.slice().sort((a, b) => b.pri - a.pri);
      cpos.copy(camera.position);
      for (const l of labels) { l.vis = false; }
      const hide = l => { if (l.el.style.display !== 'none') l.el.style.display = 'none'; l.on = false; };
      for (const l of order) {
        l.obj.position && (l.obj.getWorldPosition ? l.obj.getWorldPosition(tmp) : tmp.copy(l.obj.position).applyEuler(spin.rotation));
        nrm.copy(l.dir).applyEuler(spin.rotation); const toCam = tmp.clone().sub(cpos).multiplyScalar(-1).normalize(); const face = nrm.dot(toCam);
        const far = cpos.distanceTo(tmp); let show = face > (l.kind === 'reg' ? 0.34 : 0.12);
        if (l.kind === 'reg' && far > l.near) show = false;
        if (!show) { hide(l); continue; }
        tmp.project(camera); if (tmp.z > 1) { hide(l); continue; }
        const sx = (tmp.x * 0.5 + 0.5) * Wd, sy = (-tmp.y * 0.5 + 0.5) * Hd; l.sx = sx; l.sy = sy;
        const mode = l.short !== undefined && far > l.near ? 's' : 'f';
        if (mode !== l.mode || !l.w) { l.mode = mode; l.el.innerHTML = mode === 's' ? l.short : l.full; l.el.classList.toggle('ic', mode === 's'); l.el.style.display = 'block'; l.w = l.el.offsetWidth; l.h = l.el.offsetHeight; }
        const bx = mode === 's' ? [sx - l.w / 2 - 2, sy - l.h / 2, sx + l.w / 2 + 2, sy + l.h / 2] : l.kind === 'reg' ? [sx - l.w / 2, sy - l.h / 2, sx + l.w / 2, sy + l.h / 2] : [sx + 8, sy - l.h / 2, sx + 8 + l.w, sy + l.h / 2];
        if (bx[0] < 0 || bx[2] > Wd || bx[1] < 44 || bx[3] > Hd) { hide(l); continue; }
        const clash = boxes.some(o => bx[0] < o[2] && bx[2] > o[0] && bx[1] < o[3] && bx[3] > o[1]);
        if (clash && l.pri < 3.5 && mode !== 's') { hide(l); continue; }
        if (clash && mode === 's' && l.kind !== 'site') { hide(l); continue; }
        boxes.push(bx); l.vis = true; l.on = true; l.el.style.display = 'block';
        if (l.kind === 'reg' || mode === 's') l.el.style.transform = 'translate(-50%,-50%)'; else l.el.style.transform = 'translate(8px,-50%)';
        l.el.style.left = Math.round(sx) + 'px'; l.el.style.top = Math.round(sy) + 'px';
      }
    }
    function paintHover() {
      if (!mouse.moved) return; mouse.moved = false;
      if (drag || !mouse.in) { if (hoverRegion !== -1) { hoverRegion = -1; ovDirty = true; } tip.hidden = true; hoverSite = null; cv.classList.remove('hot'); return; }
      const sp = siteNear(mouse.x, mouse.y); hoverSite = sp;
      const k = sp ? -1 : regionAt(); cv.classList.toggle('hot', k >= 0 || !!sp);
      if (k !== hoverRegion) { hoverRegion = k; ovDirty = true; }
      let h = '';
      if (sp) { const s = sp.s, tier = tierOf(s); h = '<b>' + esc(s.icon || '') + ' ' + esc(s.restricted ? '\u26d4' : s.th) + '</b><br><span class="k-' + tier + '">' + esc(SITE_TH[s.t] || s.t) + ' · ' + esc(TIERTH[tier]) + '</span>' + (POP[s.t] ? '<br>' + esc(POP[s.t]) : '') + '<div class="go">' + esc(tx('site_go')) + '</div>'; }
      else if (k >= 0) {
        const r = regs[k], pops = POPRANK.filter(t => sites.some(s => s.region === k && s.t === t)), here = sites.filter(s => s.region === k);
        h = '<b>' + esc(r.name) + '</b><br>' + esc(bTh(r.main)) + ' · ' + esc(pops.length ? POP[pops[0]] : L.tx('none_live')) + (r.hazard ? '<br><span class="k-mil">\u26a0 ' + esc(r.hazard.th) + '</span>' : '') +
          (r.res && r.res.length ? '<br><span class="s5-res">\u25c6 ' + esc(r.res.join(' · ')) + '</span>' : '') + (here.length ? '<br>' + here.slice(0, 4).map(s => '<span class="k-' + tierOf(s) + '">' + esc(s.icon || '') + ' ' + esc(s.restricted ? '\u26d4' : s.th) + '</span>').join('<br>') : '') + (selRegion === k ? '' : '<div class="go">' + esc(tx('pick')) + '</div>');
      }
      if (!h) { tip.hidden = true; return; }
      tip.innerHTML = h; tip.hidden = false; const tw = tip.offsetWidth, th = tip.offsetHeight; tip.style.left = Math.max(6, Math.min(stage.w - tw - 6, mouse.x + 16)) + 'px'; tip.style.top = Math.max(50, Math.min(stage.h - th - 6, mouse.y + 12)) + 'px';
    }
    function frame(t) {
      if (!alive) return; raf = requestAnimationFrame(frame);
      const dt = 1 / 60;
      for (let i = tweens.length - 1; i >= 0; i--) { const w = tweens[i], k = Math.min(1, (t - w.t0) / w.dur); w.fn(k); if (k >= 1) { tweens.splice(i, 1); if (w.done) w.done(); } }
      if (keys.arrowleft) rig.theta += 1.4 * dt; if (keys.arrowright) rig.theta -= 1.4 * dt; if (keys.arrowup) rig.phi = Math.max(0.15, rig.phi - 1.1 * dt); if (keys.arrowdown) rig.phi = Math.min(2.99, rig.phi + 1.1 * dt);
      for (const f of anim) f(t, dt);
      if (!locked && selRegion < 0 && !selSite && !drag && !reduced) spin.rotation.y += (form === 'asteroid' ? 0.0045 : 0.0006) * (dt * 60) * 0.1;
      spin.updateMatrixWorld(true);
      camera.aspect = stage.w / stage.h; camera.setViewOffset(stage.w, stage.h, Math.min(150, stage.w * 0.17), 0, stage.w, stage.h); camera.updateProjectionMatrix(); placeCam(); camera.updateMatrixWorld();
      if (ovDirty) paintOverlay();
      renderer.render(scene, camera); layoutLabels(); paintHover();
      frames++; if (frames === 1) { firstMs = Math.round(performance.now() - T0); } cv.dataset.painted = frames;
    }

    const api = {
      data: () => D,
      legend() {
        return '<span class="mg-key"><i class="mg-dot s5-hz"></i>' + esc(tx('leg_haz')) + '</span>' + ['pub', 'corp', 'gov', 'mil', 'under'].filter(k => sites.some(s => tierOf(s) === k)).map(pools).join('') +
          (hasTerr ? '<span class="mg-key mg-fine">' + esc(tx('leg_terr')) + ': ' + terrList.map(t => '<i class="mg-dot" style="background:rgb(' + t.c.join(',') + ')"></i>' + esc(t.th)).join(' ') + '</span>' : '') + '<span class="mg-key mg-fine">' + esc(tx('help')) + '</span>';
      },
      intro() { return '<div class="mg-note">' + esc(D.name) + ' · ' + esc(D.planet.form_th || '') + ' · ' + esc(tx('sys')) + ' ' + esc(String(D.sys)) + ' · ' + regs.length + ' ' + esc(tx('regions')) + '</div>'; },
      bounds: () => null, onResize() {},
      start() { rig.target.set(0, 0, 0); homeView(false); raf = requestAnimationFrame(frame); },
      stop() { alive = false; cancelAnimationFrame(raf); disposeAll(); },
      dirty() {}, fit() { showBody(); homeView(true); },
      zoomBy(f) { tweens.length = 0; const d = clamp(rig.dist / f, rig.min, rig.max), d0 = rig.dist; tween(250, k => { rig.dist = d0 + (d - d0) * ease(k); }); },
      act() { }
    };
    function disposeAll() {
      const seen = new Set();
      const dt = m => { for (const k in m) { const v = m[k]; if (v && v.isTexture && !seen.has(v)) { seen.add(v); v.dispose(); } else if (v && v.value && v.value.isTexture && !seen.has(v.value)) { seen.add(v.value); v.value.dispose(); } } if (m.uniforms) for (const k in m.uniforms) { const v = m.uniforms[k].value; if (v && v.isTexture && !seen.has(v)) { seen.add(v); v.dispose(); } } };
      scene.traverse(o => { if (o.geometry) o.geometry.dispose(); const ms = o.material ? (Array.isArray(o.material) ? o.material : [o.material]) : []; ms.forEach(m => { dt(m); m.dispose(); }); });
      geo.dispose(); if (cloudRT) cloudRT.dispose(); scene.clear(); labels.length = 0; anim.length = 0; tweens.length = 0;
    }
    // a handle for the render probe (tools/probes/planet_p5_shots.py)
    G.planet3d = { data: D, rig, regions: regs, sites: sitePins, firstMs: () => firstMs, timing: { build_ms: Math.round(performance.now() - T0), paint_ms: base.paintMs }, idle: () => !tweens.length, alive: () => alive,
      info: () => ({ geometries: renderer.info.memory.geometries, textures: renderer.info.memory.textures, programs: (renderer.info.programs || []).length, labels: labels.length }),
      shown: () => labels.filter(l => l.on).map(l => l.el.textContent), pickRegion: (i, fly) => pickRegion(i, fly), pickSite: (i, fly) => pickSite(sites[i], fly), body: () => showBody(), terr: on => { showTerr = !!on; ovDirty = true; const c = UI.querySelector('[data-p5=terr]'); if (c) c.checked = !!on; },
      view: (th, ph, dist) => { tweens.length = 0; if (th != null) rig.theta = th; if (ph != null) rig.phi = ph; if (dist != null) rig.dist = dist; }, faceRegion: i => { const r = regs[i], xy = gridXY(r), P_ = pos(xy[0], xy[1], 1); const wd = P_.dir.clone().applyEuler(spin.rotation).normalize(); rig.theta = Math.atan2(wd.x, wd.z); rig.phi = clamp(Math.acos(clamp(wd.y, -1, 1)), 0.2, 2.94); return r.name; },
      faceSite: i => { const s = sites[i], P_ = pos(s.x, s.y, 1); const wd = P_.dir.clone().applyEuler(spin.rotation).normalize(); rig.theta = Math.atan2(wd.x, wd.z); rig.phi = clamp(Math.acos(clamp(wd.y, -1, 1)), 0.2, 2.94); return s.th; },
      listOpen: o => { listOpen = !!o; paintList(); }, hoverAt: (x, y) => { mouse.x = x; mouse.y = y; mouse.in = true; mouse.moved = true; mv.set((x / stage.w) * 2 - 1, -(y / stage.h) * 2 + 1); return 1; }, hoverOff: () => { mouse.in = false; mouse.moved = true; } };
    return api;
  }
})();
