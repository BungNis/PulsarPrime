/* MAPMODEL 12-22 · small 3D models for the map (stations, ships, wrecks, towns) - shared by the star-system view and the globe.
   PPMapGen.models.make(kind, { col, seed, scale }) -> { group, tick(t) }. One model = one merged mesh for the hull, one for the lamps, and only where needed a turning part and a
   blinking part, so a busy system stays at a few draw calls per model. A picture only: what is where still comes from the server. Units: radius about 1; ground models stand on y = 0. */
(function () {
  'use strict';
  const G = window.PPMapGen, T = window.THREE; if (!G || !T) return;
  const HULL = 0xc3cddc, DARK = 0x4a5568, MID = 0x8492a8, PANEL = 0x24508f, GOLD = 0xc9a45a, RUST = 0x7d6a5c, ROCK = 0x77695c, WIN = 0xffe2a0, CYAN = 0x8fe4ff, RED = 0xff4a3a, BLUE = 0x4a8cff, GREEN = 0x6dff9a;
  const rngOf = seed => { let s = (seed >>> 0) || 1; return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296); };
  const PI = Math.PI, H = PI / 2;

  // ---- a list of coloured parts that ends up as one geometry
  class Parts {
    constructor() { this.l = []; }
    add(g, c, p, r, s) { const o = new T.Object3D(); if (p) o.position.set(p[0], p[1], p[2]); if (r) o.rotation.set(r[0], r[1], r[2]); if (s) (typeof s === 'number' ? o.scale.setScalar(s) : o.scale.set(s[0], s[1], s[2])); o.updateMatrix(); this.l.push([g, c, o.matrix]); return this; }
    box(w, h, d, c, p, r) { return this.add(new T.BoxGeometry(w, h, d), c, p, r); }
    cyl(a, b, h, c, p, r, n) { return this.add(new T.CylinderGeometry(a, b, h, n || 12), c, p, r); }
    ball(q, c, p, s) { return this.add(new T.SphereGeometry(q, 14, 10), c, p, null, s); }
    ring(R, q, c, p, r, n) { return this.add(new T.TorusGeometry(R, q, 8, n || 40), c, p, r); }
    dome(q, c, p) { return this.add(new T.SphereGeometry(q, 16, 8, 0, PI * 2, 0, H), c, p); }
    rod(a, b, q, c) { const A = new T.Vector3(...a), D = new T.Vector3(...b).sub(A), L = D.length(), o = new T.Object3D(); o.position.copy(A).addScaledVector(D, 0.5); o.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), D.normalize()); o.updateMatrix(); this.l.push([new T.CylinderGeometry(q, q, L, 6), c, o.matrix]); return this; }
    spots() { if (!this.l.length) return null; const p = [], c = [], K = new T.Color(); this.l.forEach(([g, k, m]) => { if (g.type === 'TorusGeometry' || g.type === 'CylinderGeometry' && g.parameters.radiusTop > 0.15) return; K.set(k); p.push(m.elements[12], m.elements[13], m.elements[14]); c.push(K.r, K.g, K.b); }); if (!p.length) return null; const o = new T.BufferGeometry(); o.setAttribute('position', new T.Float32BufferAttribute(p, 3)); o.setAttribute('color', new T.Float32BufferAttribute(c, 3)); return o; }
    geo() {
      if (!this.l.length) return null; const pos = [], nor = [], col = [], K = new T.Color();
      this.l.forEach(([g0, c, m]) => { const g = g0.index ? g0.toNonIndexed() : g0; g.applyMatrix4(m); pos.push(g.attributes.position.array); nor.push(g.attributes.normal.array); K.set(c); const n = g.attributes.position.count, a = new Float32Array(n * 3); for (let i = 0; i < n; i++) { a[i * 3] = K.r; a[i * 3 + 1] = K.g; a[i * 3 + 2] = K.b; } col.push(a); });
      const cat = L => { let n = 0; L.forEach(a => { n += a.length; }); const o = new Float32Array(n); n = 0; L.forEach(a => { o.set(a, n); n += a.length; }); return o; };
      const out = new T.BufferGeometry(); out.setAttribute('position', new T.BufferAttribute(cat(pos), 3)); out.setAttribute('normal', new T.BufferAttribute(cat(nor), 3)); out.setAttribute('color', new T.BufferAttribute(cat(col), 3)); return out;
    }
  }
  function rockGeo(q, seed, flat) {
    const g = new T.IcosahedronGeometry(q, 3), p = g.attributes.position, r = rngOf(seed), K = Array.from({ length: 7 }, () => [r() * 6 - 3, r() * 6 - 3, r() * 6 - 3, r() * 6.3]);
    for (let i = 0; i < p.count; i++) { const x = p.getX(i) / q, y = p.getY(i) / q, z = p.getZ(i) / q; let v = 0; K.forEach((k, j) => { v += Math.sin(x * k[0] * (1 + j * 0.5) + y * k[1] * (1 + j * 0.5) + z * k[2] * (1 + j * 0.5) + k[3]) / (2 + j); }); const f = 1 + v * 0.14; p.setXYZ(i, p.getX(i) * f, p.getY(i) * f * (flat || 0.8), p.getZ(i) * f); }
    g.computeVertexNormals(); return g;
  }
  function wing(b, x, z, w, d, ry) { b.box(w, 0.025, d, PANEL, [x, 0, z], [0, ry || 0, 0]); const n = Math.max(2, Math.round(w / 0.16)); for (let i = 1; i < n; i++) b.box(0.012, 0.034, d, 0x5b86c8, [x - w / 2 + i * w / n, 0, z], [0, ry || 0, 0]); }
  function dish(b, p, q, r) { b.add(new T.ConeGeometry(q, q * 0.45, 20, 1, true), HULL, p, r); }
  function ship(b, l, p, ry, s, c) {                    // a small freighter / cutter seen from afar
    const o = (x, y, z) => { const a = Math.cos(ry), e = Math.sin(ry); return [p[0] + (x * a + z * e) * s, p[1] + y * s, p[2] + (-x * e + z * a) * s]; };
    b.box(0.22 * s, 0.16 * s, 0.7 * s, c || MID, o(0, 0, 0), [0, ry, 0]).box(0.12 * s, 0.1 * s, 0.2 * s, HULL, o(0, 0.1, -0.24), [0, ry, 0]).box(0.6 * s, 0.03 * s, 0.22 * s, DARK, o(0, 0, 0.16), [0, ry, 0]);
    l.ball(0.05 * s, CYAN, o(-0.07, 0, 0.36)).ball(0.05 * s, CYAN, o(0.07, 0, 0.36)).box(0.09 * s, 0.03 * s, 0.02 * s, WIN, o(0, 0.12, -0.35), [0, ry, 0]);
  }
  const lampsRound = (l, R, n, y, c, q) => { for (let i = 0; i < n; i++) { const a = i / n * PI * 2; l.box(q || 0.05, 0.03, q || 0.05, c, [Math.cos(a) * R, y, Math.sin(a) * R], [0, -a, 0]); } };

  // ---- the models: b hull · l lamps · sb / sl the turning part · k blinking lamps · col = the colour of the map tier it belongs to
  const M = {
    port(b, l, sb, sl, k, c, r, dead) {                                  // a space port: a turning double ring round a still spine with docking arms
      const W2 = dead ? RED : WIN; sb.ring(0.82, 0.075, HULL, [0, 0.12, 0], [H, 0, 0], 56).ring(0.82, 0.05, MID, [0, -0.16, 0], [H, 0, 0], 56);
      for (let i = 0; i < 6; i++) { const a = i / 6 * PI * 2; sb.rod([0.14 * Math.cos(a), 0, 0.14 * Math.sin(a)], [0.8 * Math.cos(a), 0.1, 0.8 * Math.sin(a)], 0.022, MID).rod([0.8 * Math.cos(a), 0.12, 0.8 * Math.sin(a)], [0.8 * Math.cos(a), -0.16, 0.8 * Math.sin(a)], 0.03, DARK).box(0.16, 0.12, 0.2, i % 2 ? c : HULL, [0.82 * Math.cos(a), 0.12, 0.82 * Math.sin(a)], [0, -a, 0]); }
      if (!dead) { lampsRound(sl, 0.895, 28, 0.12, W2, 0.075); lampsRound(sl, 0.872, 14, -0.16, CYAN, 0.05); lampsRound(sl, 0.82, 14, 0.2, W2, 0.04); }
      b.cyl(0.13, 0.13, 1.5, HULL, [0, 0, 0]).cyl(0.2, 0.2, 0.18, MID, [0, 0.5, 0]).cyl(0.24, 0.16, 0.16, c, [0, -0.52, 0]).cyl(0.02, 0.02, 0.5, DARK, [0, 1, 0]); dish(b, [0, 0.84, 0], 0.17, [PI, 0, 0]);
      [0, 1, 2].forEach(i => { const a = i * 2.094 + 0.5, x = Math.cos(a), z = Math.sin(a); b.rod([0, -0.6, 0], [x * 0.62, -0.68, z * 0.62], 0.03, DARK); if (!dead) ship(b, l, [x * 0.72, -0.72, z * 0.72], -a, 0.42, i ? MID : c); });
      l.cyl(0.135, 0.135, 0.035, W2, [0, 0.33, 0]).cyl(0.135, 0.135, 0.035, W2, [0, -0.33, 0]); k.ball(0.04, RED, [0, 1.26, 0]).ball(0.035, dead ? RED : GREEN, [0, -0.78, 0]);
    },
    closed(b, l, sb, sl, k, c, r) { M.port(b, l, sb, sl, k, c, r, true); k.ring(1.02, 0.018, RED, [0, 0, 0], [H, 0, 0]); },
    habitat(b, l, sb, sl, k, c) {                                        // lodging: two turning drums with rows of windows
      sb.cyl(0.36, 0.36, 0.95, HULL, [0, 0, 0], [0, 0, H], 24).ring(0.37, 0.03, c, [0.3, 0, 0], [0, H, 0]).ring(0.37, 0.03, c, [-0.3, 0, 0], [0, H, 0]); for (let j = -2; j <= 2; j++) for (let i = 0; i < 16; i++) { const a = i / 16 * PI * 2; if ((i + j) % 3) sl.box(0.07, 0.03, 0.03, WIN, [j * 0.16, Math.cos(a) * 0.365, Math.sin(a) * 0.365], [a, 0, 0]); }
      b.cyl(0.09, 0.09, 1.5, DARK, [0, 0, 0], [0, 0, H]).box(0.2, 0.2, 0.2, MID, [0.72, 0, 0]).box(0.2, 0.2, 0.2, MID, [-0.72, 0, 0]); wing(b, 0.72, 0.42, 0.24, 0.6); wing(b, 0.72, -0.42, 0.24, 0.6); k.ball(0.035, GREEN, [-0.86, 0, 0]);
    },
    market(b, l, sb, sl, k, c, r) {                                      // a trade hub: modules on a cross, bright signs, craft around it
      b.box(0.34, 0.34, 0.34, HULL, [0, 0, 0]); [[1, 0], [-1, 0], [0, 1], [0, -1]].forEach(([x, z], i) => { b.rod([0, 0, 0], [x * 0.7, 0, z * 0.7], 0.045, DARK).box(0.3, 0.22 + r() * 0.2, 0.3, i % 2 ? c : MID, [x * 0.68, 0, z * 0.68]).box(0.16, 0.12, 0.16, HULL, [x * 0.42, 0.06, z * 0.42]); l.box(0.22, 0.05, 0.22, [WIN, 0xff8ad0, CYAN, GREEN][i], [x * 0.68, 0.24, z * 0.68]); ship(b, l, [x * 0.8 + z * 0.3, -0.24, z * 0.8 + x * 0.3], i, 0.3, RUST); });
      b.cyl(0.02, 0.02, 0.5, DARK, [0, 0.4, 0]); l.box(0.36, 0.05, 0.02, WIN, [0, 0.03, 0.175]).box(0.02, 0.05, 0.36, WIN, [0.175, 0.03, 0]); sl.ring(0.2, 0.02, 0xff8ad0, [0, 0.62, 0], [H, 0, 0]);
    },
    guild(b, l, sb, sl, k, c) {                                          // a tall office spire with a halo
      b.cyl(0.05, 0.22, 1.1, HULL, [0, 0.2, 0], null, 6).cyl(0.22, 0.05, 0.6, MID, [0, -0.62, 0], null, 6).cyl(0.42, 0.42, 0.06, c, [0, -0.33, 0], null, 6); for (let i = 0; i < 4; i++) l.cyl(0.2 - i * 0.032, 0.206 - i * 0.032, 0.03, WIN, [0, -0.14 + i * 0.22, 0], null, 6); sl.ring(0.55, 0.014, CYAN, [0, 0.1, 0], [H, 0, 0]); k.ball(0.035, RED, [0, 0.8, 0]);
    },
    gate(b, l, sb, sl, k, c) {                                           // customs: ships pass through a lit frame
      for (let i = 0; i < 8; i++) { const a = i / 8 * PI * 2, x = Math.cos(a) * 0.72, y = Math.sin(a) * 0.72; b.box(0.2, 0.56, 0.2, i % 2 ? HULL : MID, [x, y, 0], [0, 0, a]); l.box(0.035, 0.36, 0.22, i % 2 ? c : GREEN, [x * 0.86, y * 0.86, 0], [0, 0, a]); }
      b.box(0.36, 0.26, 0.3, HULL, [0.98, 0, 0]); l.box(0.02, 0.07, 0.22, WIN, [1.165, 0.04, 0]); wing(b, 1.42, 0, 0.44, 0.34); ship(b, l, [0, 0, 0.5], 0, 0.45, RUST); k.ball(0.04, 0xffc04a, [0, 0.9, 0]);
    },
    relay(b, l, sb, sl, k, c) {                                          // a relay: one great dish on a truss
      for (let i = 0; i < 6; i++) b.box(0.1, 0.02, 0.1, MID, [0, -0.75 + i * 0.16, 0]); [[1, 1], [-1, 1], [1, -1], [-1, -1]].forEach(([x, z]) => b.rod([x * 0.05, -0.8, z * 0.05], [x * 0.05, 0.12, z * 0.05], 0.012, DARK));
      b.box(0.28, 0.24, 0.28, HULL, [0, 0.12, 0]).box(0.22, 0.18, 0.22, c, [0, -0.82, 0]); sb.add(new T.SphereGeometry(0.75, 28, 10, 0, PI * 2, 0, 0.95), HULL, [0, -0.12, 0.62], [-H, 0, 0]); sb.l[0][0].scale(1, 1, 1); [0, 2.09, 4.19].forEach(a => sb.rod([Math.cos(a) * 0.5, 0.12 + Math.sin(a) * 0.5, 0.1], [0, 0.12, 0.62], 0.012, DARK)); sb.ball(0.05, GOLD, [0, 0.12, 0.62]);
      wing(b, 0.62, 0, 0.9, 0.3); wing(b, -0.62, 0, 0.9, 0.3); k.ball(0.04, RED, [0, 0.12, 0.7]).ball(0.035, RED, [0, -0.95, 0]);
    },
    sensor(b, l, sb, sl, k, c) {                                         // a sensor buoy
      b.ball(0.26, HULL, [0, 0, 0]).ring(0.3, 0.035, c, [0, 0, 0], [H, 0, 0]); [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]].forEach(v => { b.rod([0, 0, 0], v.map(q => q * 0.72), 0.014, DARK); k.ball(0.03, c, v.map(q => q * 0.72)); }); sb.ring(0.52, 0.012, MID, [0, 0, 0], [0.5, 0, 0]); l.cyl(0.05, 0.05, 0.03, CYAN, [0, 0.25, 0.08]); 
    },
    police(b, l, sb, sl, k, c) {
      b.box(0.8, 0.3, 0.5, HULL, [0, 0, 0]).box(0.4, 0.2, 0.34, MID, [0, 0.24, 0]).box(0.14, 0.14, 0.9, DARK, [0.3, -0.12, 0]).box(0.14, 0.14, 0.9, DARK, [-0.3, -0.12, 0]).cyl(0.02, 0.02, 0.4, DARK, [0, 0.5, 0]); b.box(0.82, 0.05, 0.52, BLUE, [0, -0.02, 0]); for (let i = -3; i <= 3; i++) l.box(0.06, 0.04, 0.02, WIN, [i * 0.1, 0.09, 0.255]).box(0.06, 0.04, 0.02, WIN, [i * 0.05, 0.27, 0.175]);
      ship(b, l, [0.32, -0.1, 0.7], 0.2, 0.42, 0xe6ecf6); ship(b, l, [-0.32, -0.1, 0.7], -0.2, 0.42, 0xe6ecf6); k.box(0.1, 0.05, 0.1, RED, [-0.12, 0.37, 0]); sl.box(0.1, 0.05, 0.1, BLUE, [0.12, 0.37, 0]);
    },
    depot(b, l, sb, sl, k, c) {                                          // an orbital store: tanks and container stacks
      b.box(1.5, 0.08, 0.12, DARK, [0, 0, 0]); for (let i = 0; i < 4; i++) [1, -1].forEach(s => b.cyl(0.15, 0.15, 0.4, i % 2 ? HULL : GOLD, [-0.55 + i * 0.36, 0, s * 0.3], [H, 0, 0], 16).ball(0.15, i % 2 ? HULL : GOLD, [-0.55 + i * 0.36, 0, s * 0.5]).ring(0.153, 0.012, DARK, [-0.55 + i * 0.36, 0, s * 0.3]));
      const CO = [c, RUST, 0x3f7fb0, 0x5c8f62]; for (let i = 0; i < 12; i++) b.box(0.18, 0.1, 0.13, CO[i % 4], [-0.45 + (i % 6) * 0.19, 0.11 + (i > 5 ? 0.11 : 0), 0]); b.box(0.2, 0.24, 0.24, HULL, [0.8, 0.04, 0]); l.box(0.02, 0.06, 0.18, WIN, [0.905, 0.08, 0]); k.ball(0.035, RED, [-0.78, 0.05, 0]).ball(0.035, GREEN, [0.8, 0.2, 0]);
    },
    mine(b, l, sb, sl, k, c, r, seed) {                                  // a claim: a rock with a drill rig bolted on
      b.add(rockGeo(0.62, seed), ROCK, [0, -0.25, 0]); [[0.3, 0.3], [-0.3, 0.3], [0.3, -0.3], [-0.3, -0.3]].forEach(([x, z]) => b.rod([x, 0.02, z], [x * 0.3, 0.72, z * 0.3], 0.025, GOLD)); b.box(0.46, 0.06, 0.46, DARK, [0, 0.4, 0]).box(0.2, 0.16, 0.2, c, [0, 0.5, 0.12]).cyl(0.05, 0.05, 0.7, MID, [0, 0.35, 0]); b.rod([0.15, 0.42, 0], [0.75, 0.55, 0.1], 0.02, GOLD).box(0.26, 0.16, 0.18, RUST, [0.84, 0.5, 0.1]);
      l.box(0.3, 0.02, 0.02, WIN, [0, 0.44, 0.24]).box(0.02, 0.02, 0.3, WIN, [0.24, 0.44, 0]).ball(0.05, 0xff9a3c, [0, 0.08, 0]); k.ball(0.035, RED, [0, 0.8, 0]);
    },
    probe(b, l, sb, sl, k, c) {                                          // a survey craft
      b.cyl(0.17, 0.17, 0.42, GOLD, [0, 0, 0], null, 6).box(0.24, 0.05, 0.24, DARK, [0, -0.23, 0]); dish(b, [0, 0.36, 0], 0.32, [PI, 0, 0]); wing(b, 0.62, 0, 0.8, 0.28); wing(b, -0.62, 0, 0.8, 0.28); b.rod([0, 0, 0.1], [0, -0.1, 0.85], 0.01, MID); l.cyl(0.06, 0.06, 0.03, CYAN, [0, 0, 0.17], [H, 0, 0]); k.ball(0.03, c, [0, -0.1, 0.86]); sl.ring(0.42, 0.008, CYAN, [0, -0.35, 0], [H, 0, 0]);
    },
    platform(b, l, sb, sl, k, c) {                                       // a defence platform: four turrets
      b.cyl(0.42, 0.52, 0.18, DARK, [0, 0, 0], null, 8).cyl(0.3, 0.3, 0.3, MID, [0, 0.12, 0], null, 8).cyl(0.52, 0.2, 0.26, DARK, [0, -0.22, 0], null, 8); for (let i = 0; i < 4; i++) { const a = i * H + PI / 4, x = Math.cos(a), z = Math.sin(a); b.rod([x * 0.3, 0, z * 0.3], [x * 0.74, 0, z * 0.74], 0.05, MID).cyl(0.13, 0.16, 0.12, HULL, [x * 0.78, 0.06, z * 0.78]).ball(0.12, c, [x * 0.78, 0.13, z * 0.78], [1, 0.7, 1]); [0.045, -0.045].forEach(o => b.rod([x * 0.8 - z * o, 0.16, z * 0.8 + x * o], [x * 1.2 - z * o, 0.24, z * 1.2 + x * o], 0.018, DARK)); }
      lampsRound(l, 0.45, 8, 0.1, RED, 0.05); sb.box(0.5, 0.04, 0.06, HULL, [0, 0.4, 0]); k.ball(0.04, RED, [0, 0.34, 0]);
    },
    base(b, l, sb, sl, k, c, r, seed) {                                  // a base cut into a rock
      b.add(rockGeo(0.78, seed), 0x5d5752, [0, 0, 0]); for (let i = 0; i < 3; i++) { const a = i * 0.75 - 0.75, x = Math.sin(a) * 0.74, z = Math.cos(a) * 0.74; b.box(0.3, 0.2, 0.16, DARK, [x, 0, z], [0, a, 0]); l.box(0.22, 0.11, 0.02, i === 1 ? CYAN : WIN, [Math.sin(a) * 0.83, 0, Math.cos(a) * 0.83], [0, a, 0]); }
      b.cyl(0.1, 0.14, 0.24, MID, [0, 0.62, 0]); dish(b, [0, 0.82, 0], 0.16, [PI - 0.4, 0, 0]); b.box(0.24, 0.14, 0.24, c, [0.34, 0.48, 0]); k.ball(0.035, RED, [0, 0.94, 0]);
    },
    mines(b, l, sb, sl, k, c, r) {                                       // a net of jump mines
      [[0, 0, 0], [0.7, 0.3, 0.2], [-0.6, -0.2, 0.45], [0.25, -0.4, -0.6], [-0.45, 0.45, -0.5]].forEach((p, i) => { b.ball(0.13, DARK, p); for (let j = 0; j < 8; j++) { const u = j % 2 ? 0.6 : -0.6, a = j / 8 * PI * 2; b.rod(p, [p[0] + Math.cos(a) * 0.21, p[1] + u * 0.24, p[2] + Math.sin(a) * 0.21], 0.014, MID); } (i % 2 ? l : k).ball(0.045, RED, [p[0], p[1] + 0.13, p[2]]); });
    },
    raiders(b, l, sb, sl, k, c, r) { [[0, 0, 0], [0.55, 0.12, 0.42], [-0.55, -0.1, 0.42]].forEach((p, i) => { b.add(new T.ConeGeometry(0.17, 0.72, 4), i ? 0x3a3f4c : 0x59404a, p, [-H, 0, 0], [1.5, 1, 0.55]); b.box(0.62, 0.03, 0.16, 0x2b3040, [p[0], p[1], p[2] + 0.2]); l.ball(0.05, 0xff7a3a, [p[0] - 0.08, p[1], p[2] + 0.38]).ball(0.05, 0xff7a3a, [p[0] + 0.08, p[1], p[2] + 0.38]); }); },
    hideout(b, l, sb, sl, k, c, r, seed) { b.add(rockGeo(0.6, seed), 0x4f4a48, [0.1, 0, 0]).add(rockGeo(0.3, seed + 3), 0x5a544f, [-0.72, 0.18, 0.3]).add(rockGeo(0.22, seed + 5), 0x5a544f, [0.5, -0.42, 0.55]); ship(b, l, [-0.5, -0.14, -0.35], 0.7, 0.55, 0x3a4a44); b.box(0.24, 0.16, 0.1, DARK, [-0.42, 0.05, 0.18], [0, -0.9, 0]); l.box(0.02, 0.08, 0.14, c, [-0.5, 0.05, 0.24], [0, 0.7, 0]); },
    cargo(b, l, sb, sl, k, c, r) { const CO = [c, RUST, MID, 0x3f7fb0]; for (let i = 0; i < 7; i++) b.box(0.34, 0.2, 0.2, CO[i % 4], [(r() - 0.5) * 1.3, (r() - 0.5) * 0.7, (r() - 0.5) * 1.1], [r() * 0.8, r() * 3, r() * 0.8]); k.ball(0.04, c, [0, 0.5, 0]); b.rod([0, 0, 0], [0, 0.48, 0], 0.01, DARK); },
    parked(b, l, sb, sl, k) { [[-0.55, 0, 0, HULL], [0, 0.14, 0.12, RUST], [0.55, -0.05, 0, MID]].forEach(p => ship(b, l, p, 0, 0.85, p[3])); k.ball(0.035, 0xffc04a, [0, 0.45, 0]); },
    tanker(b, l, sb, sl, k, c) { b.cyl(0.05, 0.05, 1.3, DARK, [0, 0, 0], [H, 0, 0]); [-0.32, 0.02, 0.36].forEach((z, i) => b.ball(0.23, i % 2 ? HULL : GOLD, [0, 0, z])); b.box(0.22, 0.2, 0.22, MID, [0, 0, 0.7]).add(new T.ConeGeometry(0.42, 0.34, 24, 1, true), c, [0, 0, -0.72], [H, 0, 0]); l.box(0.16, 0.04, 0.02, WIN, [0, 0.05, 0.815]).ring(0.42, 0.014, CYAN, [0, 0, -0.89]); k.ball(0.035, RED, [0, 0.18, 0.7]); },
    rescue(b, l, sb, sl, k) { b.box(0.3, 0.24, 1, HULL, [0, 0, 0], [0.3, 0.4, 0.5]).box(0.9, 0.05, 0.3, MID, [0.05, 0, 0.15], [0.3, 0.4, 0.5]).box(0.2, 0.14, 0.2, RUST, [0.5, 0.35, 0.1], [1, 0.4, 0.2]).box(0.12, 0.05, 0.2, RUST, [-0.5, -0.3, 0.3], [0.2, 1, 0.5]); k.ball(0.09, RED, [0, 0.42, -0.1]).ring(0.72, 0.016, RED, [0, 0, 0], [H, 0, 0]); },
    wreck(b, l, sb, sl, k, c, r) {                                       // a broken long hull with torn ribs
      b.box(0.34, 0.26, 0.7, RUST, [-0.1, 0, -0.52], [0.1, 0.1, 0.2]).box(0.3, 0.24, 0.5, 0x5f5a58, [0.16, 0.12, 0.5], [-0.3, 0.3, -0.4]); for (let i = 0; i < 5; i++) b.ring(0.19, 0.016, DARK, [-0.04 + i * 0.03, 0.02 + i * 0.02, -0.14 + i * 0.1], [0.1, 0.15, 0], 16); for (let i = 0; i < 12; i++) b.box(0.05 + r() * 0.16, 0.03, 0.05 + r() * 0.2, i % 3 ? 0x5f5a58 : RUST, [(r() - 0.5) * 1.7, (r() - 0.5) * 0.9, (r() - 0.5) * 1.5], [r() * 3, r() * 3, r() * 3]); l.ball(0.022, 0xff8a3a, [-0.02, 0.05, -0.16]);
    },
    derelict(b, l, sb, sl, k, c, r) {                                    // a dead station: a ring with a bite out of it
      b.add(new T.TorusGeometry(0.82, 0.075, 8, 40, 4.6), RUST, [0, 0, 0], [H, 0.12, 0]).add(new T.TorusGeometry(0.82, 0.07, 8, 10, 0.8), 0x5f5a58, [0.34, 0.24, -0.3], [H + 0.4, 0.3, 5]); b.cyl(0.13, 0.13, 1.1, 0x6a6a70, [0, 0, 0], [0.12, 0, 0]); [0, 1.4, 2.8, 4.2].forEach((a, i) => b.rod([0, 0, 0], [Math.cos(a) * (i === 2 ? 0.45 : 0.8), 0, Math.sin(a) * (i === 2 ? 0.45 : 0.8)], 0.022, DARK)); wing(b, 0.1, 1.1, 0.5, 0.2, 0.5); for (let i = 0; i < 14; i++) b.box(0.04 + r() * 0.14, 0.03, 0.04 + r() * 0.14, i % 2 ? RUST : 0x5f5a58, [0.5 + (r() - 0.3) * 1.2, (r() - 0.5) * 0.9, -0.5 + (r() - 0.6)], [r() * 3, r() * 3, 0]); k.ball(0.028, 0xff8a3a, [0, 0.4, 0.12]);
    },
    ourship(b, l, sb, sl, k, c) {                                        // the character's ship: blue, pointing -z
      const g = new T.BufferGeometry(), P = [[0, 0.02, -1.5], [-0.34, 0, 0.7], [0.34, 0, 0.7], [0, 0.3, 0.35], [0, -0.2, 0.35], [0, 0.1, 0.85]], F = [[0, 3, 1], [0, 2, 3], [1, 3, 5], [3, 2, 5], [0, 1, 4], [0, 4, 2], [1, 5, 4], [4, 5, 2]], q = []; F.forEach(f => f.forEach(i => q.push(...P[i]))); g.setAttribute('position', new T.Float32BufferAttribute(q, 3)); g.computeVertexNormals(); b.add(g, 0x5cc0ff);
      const w = s => { const h = new T.BufferGeometry(), a = [s * 0.2, 0.02, -0.3], d = [s * 1.12, -0.05, 0.75], e = [s * 0.3, 0.02, 0.7], u = [s * 0.35, 0.09, 0.4], z = []; (s > 0 ? [[a, u, d], [u, e, d], [a, d, e], [a, e, u]] : [[a, d, u], [u, d, e], [a, e, d], [a, u, e]]).forEach(f => f.forEach(v => z.push(...v))); h.setAttribute('position', new T.Float32BufferAttribute(z, 3)); h.computeVertexNormals(); b.add(h, 0x2a78c8); }; w(1); w(-1);
      b.cyl(0.1, 0.13, 0.4, DARK, [0.24, 0.03, 0.72], [H, 0, 0]).cyl(0.1, 0.13, 0.4, DARK, [-0.24, 0.03, 0.72], [H, 0, 0]); l.cyl(0.09, 0.09, 0.04, 0xbff0ff, [0.24, 0.03, 0.93], [H, 0, 0]).cyl(0.09, 0.09, 0.04, 0xbff0ff, [-0.24, 0.03, 0.93], [H, 0, 0]).ball(0.09, 0xeaffff, [0, 0.2, -0.28], [0.7, 0.6, 1.8]); k.ball(0.035, RED, [-1.1, -0.04, 0.72]).ball(0.035, GREEN, [1.1, -0.04, 0.72]);
    },

    // ---- on the ground (y up, standing on 0)
    city(b, l, sb, sl, k, c, r, seed, big) {
      const n = big === 2 ? 46 : big === 1 ? 28 : 14, R = big === 2 ? 1 : big === 1 ? 0.8 : 0.6; b.cyl(R * 1.08, R * 1.12, 0.03, 0x59626f, [0, 0.015, 0], null, 24);
      for (let i = 0; i < n; i++) { const d = Math.pow(r(), 0.7) * R, a = r() * 6.283, w = 0.07 + r() * 0.08, h = (0.08 + Math.pow(1 - d / R, 1.6) * (big === 2 ? 1.05 : big ? 0.7 : 0.32)) * (0.6 + r() * 0.7), x = Math.cos(a) * d, z = Math.sin(a) * d, q = r() * 1.5; b.box(w, h, w, r() < 0.12 ? c : [HULL, MID, 0xa9b4c4][i % 3], [x, h / 2, z], [0, q, 0]); if (h > 0.14) for (let y = 0.07; y < h - 0.03; y += 0.11) l.box(w * 1.04, 0.022, w * 0.7, i % 5 ? WIN : CYAN, [x, y, z], [0, q, 0]); else l.box(w * 0.5, 0.012, w * 0.5, WIN, [x, h + 0.004, z]); }
      if (big === 2) { b.cyl(0.02, 0.07, 1.45, HULL, [0, 0.72, 0], null, 8); k.ball(0.04, RED, [0, 1.47, 0]); }
    },
    capital(b, l, sb, sl, k, c, r, s) { M.city(b, l, sb, sl, k, c, r, s, 2); }, bigcity(b, l, sb, sl, k, c, r, s) { M.city(b, l, sb, sl, k, c, r, s, 1); },
    domes(b, l, sb, sl, k, c) { [[0, 0, 0.5], [0.66, 0.2, 0.28], [-0.5, 0.5, 0.3], [-0.3, -0.6, 0.24]].forEach(([x, z, q], i) => { b.dome(q, i ? 0x9fc8dc : 0xb9dcec, [x, 0, z]).ring(q, 0.03, HULL, [x, 0.02, z], [H, 0, 0]); l.ring(q * 0.72, 0.012, WIN, [x, q * 0.7, z], [H, 0, 0]); if (i) b.rod([0, 0.05, 0], [x, 0.05, z], 0.05, MID); }); k.ball(0.03, RED, [0, 0.54, 0]); },
    huts(b, l, sb, sl, k, c, r) { for (let i = 0; i < 11; i++) { const a = r() * 6.283, d = 0.15 + r() * 0.6, x = Math.cos(a) * d, z = Math.sin(a) * d, q = 0.09 + r() * 0.05; b.cyl(q, q, 0.1, 0xb39a78, [x, 0.05, z], null, 8).add(new T.ConeGeometry(q * 1.35, 0.13, 8), 0x7b5b3c, [x, 0.16, z]); } b.cyl(0.13, 0.2, 0.5, 0xcbb48e, [0, 0.25, 0], null, 6); l.ball(0.06, 0xffa040, [0.05, 0.06, 0.24]).ball(0.045, GREEN, [0, 0.53, 0]); },
    camp(b, l, sb, sl, k, c, r) { for (let i = 0; i < 4; i++) { const a = i * 1.57 + 0.4; b.cyl(0.13, 0.13, 0.42, i % 2 ? c : HULL, [Math.cos(a) * 0.4, 0.08, Math.sin(a) * 0.4], [H, 0, a]); l.ball(0.03, WIN, [Math.cos(a) * 0.62, 0.1, Math.sin(a) * 0.62]); } b.dome(0.24, HULL, [0, 0, 0]).cyl(0.015, 0.015, 0.7, DARK, [0, 0.35, 0]); k.ball(0.035, RED, [0, 0.72, 0]); },
    launch(b, l, sb, sl, k, c) { [[0, 0.1, 0.44], [0.7, -0.45, 0.28], [-0.66, -0.4, 0.28]].forEach(([x, z, q]) => { b.cyl(q, q * 1.04, 0.05, 0x5b6472, [x, 0.025, z], null, 28); l.ring(q * 0.86, 0.014, 0xffc04a, [x, 0.055, z], [H, 0, 0]); }); b.cyl(0.09, 0.12, 0.62, HULL, [0, 0.36, 0.1]).add(new T.ConeGeometry(0.09, 0.2, 12), c, [0, 0.77, 0.1]).box(0.05, 0.75, 0.05, GOLD, [0.2, 0.38, 0.1]).cyl(0.05, 0.08, 0.5, HULL, [-0.2, 0.25, -0.66]).cyl(0.13, 0.08, 0.1, MID, [-0.2, 0.52, -0.66]); l.cyl(0.125, 0.125, 0.025, CYAN, [-0.2, 0.54, -0.66]); ship(b, l, [0.7, 0.14, -0.45], 0.6, 0.5, MID); k.ball(0.035, RED, [0.2, 0.78, 0.1]); },
    lift(b, l, sb, sl, k, c) { b.cyl(0.3, 0.55, 0.3, HULL, [0, 0.15, 0], null, 8).cyl(0.014, 0.014, 4, 0xdfe8f5, [0, 2.1, 0], null, 6).box(0.16, 0.2, 0.16, c, [0, 1.3, 0]).cyl(0.2, 0.12, 0.12, MID, [0, 4.05, 0]); l.box(0.17, 0.04, 0.17, WIN, [0, 1.32, 0]).cyl(0.205, 0.205, 0.03, CYAN, [0, 4.06, 0]); k.ball(0.04, RED, [0, 4.16, 0]); },
    farm(b, l, sb, sl, k, c) { for (let i = 0; i < 4; i++) for (let j = 0; j < 3; j++) b.box(0.34, 0.02, 0.36, [0x6d8f3a, 0x9aa84a, 0x4f7a3c, 0xb09a4e][(i * 3 + j) % 4], [-0.54 + i * 0.36, 0.01, -0.4 + j * 0.38]); b.cyl(0.08, 0.08, 0.32, HULL, [0.72, 0.16, 0.4]).cyl(0.08, 0.08, 0.32, HULL, [0.72, 0.16, 0.2]).dome(0.08, c, [0.72, 0.32, 0.4]).box(0.22, 0.14, 0.16, 0xb0563a, [0.72, 0.07, -0.05]); l.box(0.1, 0.03, 0.165, WIN, [0.72, 0.09, -0.05]); },
    green(b, l) { for (let i = 0; i < 4; i++) { b.add(new T.CylinderGeometry(0.17, 0.17, 1, 14, 1, false, H, PI), 0x9fdcb8, [-0.57 + i * 0.38, 0, 0], [-H, 0, 0]); l.box(0.02, 0.012, 0.86, 0xd8ff9a, [-0.57 + i * 0.38, 0.175, 0]); } },
    pit(b, l, sb, sl, k, c) { [0.72, 0.56, 0.4].forEach((q, i) => b.cyl(q, q + 0.06, 0.05, [0x8b7355, 0x6f5a43, 0x4d3f30][i], [0, 0.025 + i * 0.012, 0], null, 18)); [[0.5, 0.45], [0.72, 0.45], [0.61, 0.62]].forEach(([x, z], i) => b.rod([x, 0, z], [0.61, 0.62, 0.5], 0.02, GOLD)); b.cyl(0.05, 0.05, 0.05, DARK, [0.61, 0.62, 0.5], [H, 0, 0]).box(0.26, 0.16, 0.2, c, [-0.62, 0.08, 0.52]).rod([-0.5, 0.14, 0.45], [0.1, 0.07, 0.05], 0.025, MID); l.box(0.18, 0.03, 0.205, WIN, [-0.62, 0.1, 0.52]).ball(0.035, 0xffb050, [0.1, 0.1, 0.05]); k.ball(0.03, RED, [0.61, 0.68, 0.5]); },
    plant(b, l, sb, sl, k, c) { b.box(0.8, 0.22, 0.44, MID, [0, 0.11, 0.1]).box(0.4, 0.34, 0.3, HULL, [-0.36, 0.17, -0.3]); [0.1, 0.34, 0.58].forEach(x => { b.cyl(0.05, 0.075, 0.62, RUST, [x, 0.31, -0.32]); k.ball(0.022, RED, [x, 0.63, -0.32]); }); b.cyl(0.14, 0.14, 0.2, c, [0.62, 0.1, 0.24]); for (let i = 0; i < 5; i++) l.box(0.08, 0.05, 0.02, 0xffa850, [-0.3 + i * 0.15, 0.13, 0.325]); },
    solar(b) { for (let i = 0; i < 4; i++) for (let j = 0; j < 3; j++) b.box(0.34, 0.02, 0.3, PANEL, [-0.6 + i * 0.4, 0.12, -0.4 + j * 0.4], [0.5, 0, 0]).box(0.02, 0.12, 0.02, MID, [-0.6 + i * 0.4, 0.05, -0.4 + j * 0.4]); },
    rig(b, l, sb, sl, k, c) { [[1, 1], [-1, 1], [1, -1], [-1, -1]].forEach(([x, z]) => b.cyl(0.05, 0.06, 0.4, GOLD, [x * 0.34, 0.2, z * 0.34])); b.box(0.9, 0.07, 0.9, DARK, [0, 0.42, 0]).box(0.26, 0.24, 0.26, HULL, [-0.26, 0.57, 0.24]).cyl(0.03, 0.12, 0.62, c, [0.18, 0.76, -0.12], null, 4).rod([-0.4, 0.46, -0.3], [-0.72, 0.75, -0.6], 0.02, GOLD); l.box(0.2, 0.04, 0.265, WIN, [-0.26, 0.6, 0.24]).ball(0.05, 0xff8a30, [-0.73, 0.8, -0.61]); k.ball(0.035, RED, [0.18, 1.1, -0.12]); },
    rail(b, l, sb, sl, k, c) { b.box(0.1, 0.05, 1.9, MID, [0, 0.36, 0], [-0.32, 0, 0]); for (let i = 0; i < 7; i++) b.ring(0.12, 0.02, c, [0, 0.36 + (i - 3) * 0.086, (i - 3) * 0.26], [-0.32, 0, 0], 14).box(0.03, 0.1 + i * 0.09, 0.03, DARK, [0, 0.03 + i * 0.045, (i - 3) * 0.26]); b.box(0.3, 0.2, 0.26, HULL, [0.2, 0.1, -0.8]); k.ball(0.04, CYAN, [0, 0.68, 0.95]); },
    lab(b, l, sb, sl, k, c) { b.dome(0.28, HULL, [0, 0, 0]).box(0.4, 0.14, 0.2, MID, [0.42, 0.07, 0.1]).box(0.2, 0.14, 0.4, MID, [-0.1, 0.07, 0.42]).cyl(0.03, 0.05, 0.3, MID, [-0.46, 0.15, -0.3]); dish(b, [-0.46, 0.4, -0.3], 0.26, [PI - 0.5, 0, 0]); l.box(0.3, 0.03, 0.205, CYAN, [0.42, 0.1, 0.1]).ring(0.24, 0.01, WIN, [0, 0.14, 0], [H, 0, 0]); k.ball(0.03, GREEN, [-0.4, 0.55, -0.24]); },
    scope(b, l, sb, sl, k) { b.cyl(0.3, 0.32, 0.22, HULL, [0, 0.11, 0], null, 20).dome(0.3, 0xdfe6f0, [0, 0.22, 0]).cyl(0.06, 0.06, 0.4, DARK, [0, 0.42, 0.18], [0.8, 0, 0]).box(0.24, 0.12, 0.2, MID, [0.46, 0.06, 0]); l.box(0.16, 0.03, 0.205, WIN, [0.46, 0.08, 0]); },
    fort(b, l, sb, sl, k, c) { b.cyl(0.8, 0.86, 0.14, DARK, [0, 0.07, 0], null, 6).cyl(0.68, 0.68, 0.15, 0x59626f, [0, 0.075, 0], null, 6).box(0.36, 0.26, 0.3, MID, [0, 0.26, 0]).box(0.2, 0.12, 0.16, c, [0, 0.45, 0]); for (let i = 0; i < 6; i++) { const a = i * PI / 3, x = Math.cos(a) * 0.76, z = Math.sin(a) * 0.76; b.cyl(0.07, 0.09, 0.26, HULL, [x, 0.13, z], null, 6); l.ball(0.028, RED, [x, 0.29, z]); } ship(b, l, [0.36, 0.2, 0.3], 0.8, 0.36, DARK); k.ball(0.035, RED, [0, 0.55, 0]); },
    gun(b, l, sb, sl, k, c) { b.cyl(0.42, 0.52, 0.18, DARK, [0, 0.09, 0], null, 8).ball(0.3, MID, [0, 0.26, 0], [1, 0.8, 1]); [0.09, -0.09].forEach(x => b.rod([x, 0.32, 0], [x, 0.95, 0.72], 0.05, HULL)); b.box(0.3, 0.16, 0.2, c, [0, 0.3, -0.2]); k.ball(0.04, RED, [0, 0.5, -0.1]); },
    ears(b, l, sb, sl, k, c) { [[-0.4, 0.1, 0.3], [0.32, 0.3, 0.24], [0.2, -0.4, 0.34]].forEach(([x, z, q]) => { b.cyl(0.025, 0.05, 0.3, DARK, [x, 0.15, z]); dish(b, [x, 0.42, z], q, [PI - 0.6, 0, 0]); }); b.box(0.22, 0.12, 0.2, c, [-0.2, 0.06, -0.42]); k.ball(0.03, RED, [0.2, 0.62, -0.32]); },
    ruin(b, l, sb, sl, k, c, r) { b.box(0.9, 0.06, 0.6, 0x9a8d78, [0, 0.03, 0]); for (let i = 0; i < 8; i++) { const h = 0.15 + r() * 0.5; b.cyl(0.05, 0.055, h, 0xb8a88c, [-0.36 + (i % 4) * 0.24, h / 2, i < 4 ? 0.22 : -0.22], null, 8); } b.box(0.5, 0.05, 0.08, 0xa89a82, [0.1, 0.09, 0.42], [0, 0.4, 0.1]).add(new T.ConeGeometry(0.3, 0.42, 4), 0xa3957d, [0.75, 0.2, -0.3], [0, 0.7, 0]); l.ball(0.03, 0x7af0ff, [0.75, 0.44, -0.3]); },
    crash(b, l, sb, sl, k, c, r) { b.cyl(0.7, 0.7, 0.015, 0x3a332d, [0, 0.008, 0.1], null, 14).box(0.28, 0.24, 0.8, RUST, [0, 0.16, 0], [0.35, 0.3, 0.2]).box(0.7, 0.04, 0.24, 0x5f5a58, [0.2, 0.08, 0.2], [0, 0.5, 0.3]); for (let i = 0; i < 7; i++) b.box(0.07, 0.05, 0.1, 0x5f5a58, [(r() - 0.5) * 1.2, 0.03, (r() - 0.5) * 1.2], [r(), r() * 3, r()]); l.ball(0.05, 0xff8a30, [0, 0.12, 0.42]); },
    camp2(b, l, sb, sl, k, c, r, seed) { b.add(rockGeo(0.42, seed, 0.5), 0x5a5048, [0.1, 0.05, -0.2]); [[-0.4, 0.2], [0.1, 0.42], [0.5, 0.25]].forEach(([x, z]) => b.add(new T.ConeGeometry(0.15, 0.2, 4), 0x4c4640, [x, 0.1, z], [0, 0.6, 0])); l.ball(0.05, 0xff9a40, [-0.12, 0.05, 0.22]).box(0.14, 0.1, 0.02, c, [0.05, 0.1, 0.13]); },
    masked(b, l, sb, sl, k) { b.add(new T.ConeGeometry(0.4, 0.62, 4), 0x7a1a1a, [0, 0.31, 0]); k.ring(0.55, 0.03, RED, [0, 0.03, 0], [H, 0, 0]); }
  };
  // a map site / a mark in space -> its model
  const SITE = { capital: 'capital', city: 'bigcity', town: 'city', outpost: 'camp', native: 'huts', village: 'huts', dome: 'domes', undercity: 'domes', iceCity: 'domes', floating: 'rig', seafloor: 'domes', spin: 'domes', spaceport: 'launch', dock: 'launch', elevator: 'lift', farm: 'farm', greenhouse: 'green', mine: 'pit', factory: 'plant',
    solar: 'solar', rig: 'rig', drill: 'rig', massdriver: 'rail', claim: 'pit', icemine: 'pit', research: 'lab', observ: 'scope', prison: 'fort', reserve: 'huts', milbase: 'fort', defense: 'gun', listening: 'ears', secretbase: 'fort', stateproj: 'lab', blackmkt: 'camp2', den: 'camp2', smuggle: 'launch', stash: 'camp2', ruins: 'ruin', crash: 'crash', cave: 'camp2' };
  const MARK = { s_port: 'port', s_lodging: 'habitat', s_market: 'market', s_guild: 'guild', s_customs: 'gate', s_relay: 'relay', s_sensor: 'sensor', s_police: 'police', s_depot: 'depot', s_concession: 'mine', s_subsurface: 'probe', s_naming: 'probe', s_platform: 'platform', s_hidden_base: 'base', s_jump_mines: 'mines', s_ambush: 'raiders', s_debris: 'wreck',
    s_ancient: 'wreck', s_hideout: 'hideout', s_drop: 'cargo', s_rescue: 'rescue', s_closure: 'closed', s_holding: 'parked', s_skim: 'tanker' };
  // LIGHT · the look of a model comes from its light, not from its detail: a warm key from the star, cool sky fill from above, a bright rim against the dark, panel seams, and soft halos on the lamps
  function hullMat(o) {
    o = o || {}; const U = { uStar: { value: o.star || new T.Vector3() }, uFill: { value: o.fill == null ? 0.34 : o.fill }, uRim: { value: o.rim == null ? 0.9 : o.rim }, uSeam: { value: o.seam == null ? 1 : o.seam } };
    return new T.ShaderMaterial({ side: T.DoubleSide, vertexColors: true, uniforms: Object.assign(U, { uDir: { value: o.dir || new T.Vector3() } }),
      vertexShader: 'varying vec3 vC,vN,vW,vL,vM; void main(){ vC=color; vL=position; vM=normal; mat3 m=mat3(modelMatrix); vN=normalize(m*normal); vec4 w=modelMatrix*vec4(position,1.); vW=w.xyz; gl_Position=projectionMatrix*viewMatrix*w; }',
      fragmentShader: `uniform vec3 uStar,uDir; uniform float uFill,uRim,uSeam; varying vec3 vC,vN,vW,vL,vM;
        void main(){ vec3 V=normalize(cameraPosition-vW), N=normalize(vN); if(dot(N,V)<0.) N=-N; vec3 L=dot(uDir,uDir)>.01?normalize(uDir):normalize(uStar-vW);
          vec3 a=abs(vM); vec2 q=(a.y>a.x&&a.y>a.z?vL.xz:a.x>a.z?vL.zy:vL.xy)*9.; vec2 g=abs(fract(q)-.5); float px=length(fwidth(q)); float seam=1.-uSeam*.22*smoothstep(.5-.05-px,.5,max(g.x,g.y))*clamp(1.2-px*2.5,0.,1.); float plate=1.+uSeam*(fract(sin(dot(floor(q),vec2(12.99,78.2)))*43758.5)-.5)*.14*clamp(1.2-px*1.5,0.,1.);
          float d=dot(N,L), key=smoothstep(-.12,1.,d); vec3 c=vC*seam*plate; vec3 H=normalize(L+V); float sp=pow(max(dot(N,H),0.),46.)*step(0.,d);
          c*=c*.55+.62; float under=.62+.38*smoothstep(-.7,.5,N.y); vec3 col=c*key*under*vec3(1.42,1.27,1.05); col+=c*uFill*mix(vec3(.20,.20,.34),vec3(.74,.95,1.38),smoothstep(-.8,1.,N.y+.35*V.y)); col+=vec3(1.,.93,.82)*sp*.4;
          float f=pow(1.-max(dot(N,V),0.),3.); col+=uRim*f*mix(vec3(.10,.22,.42),vec3(.62,.60,.56),smoothstep(-.4,.7,d))*(.4+c);
          gl_FragColor=vec4(col/(1.+max(vec3(0.),col-.7)*.5),1.);
          #include <colorspace_fragment>
        }` });
  }
  const lampMat = () => new T.MeshBasicMaterial({ vertexColors: true });
  const DOTS = () => { const c = document.createElement('canvas'); c.width = c.height = 64; const x = c.getContext('2d'), g = x.createRadialGradient(32, 32, 0, 32, 32, 32); g.addColorStop(0, 'rgba(255,255,255,1)'); g.addColorStop(0.18, 'rgba(255,255,255,.55)'); g.addColorStop(0.5, 'rgba(255,255,255,.13)'); g.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = g; x.fillRect(0, 0, 64, 64); return new T.CanvasTexture(c); };
  const haloMat = size => new T.PointsMaterial({ size: size || 0.34, map: DOTS(), vertexColors: true, transparent: true, opacity: 0.8, depthTest: true, toneMapped: false, blending: T.AdditiveBlending, depthWrite: false });
  const CACHE = new Map();
  function make(kind, o) {
    o = o || {}; if (!M[kind]) return null; const seed = (o.seed || 7) % 5, key = kind + '|' + (o.col || 0) + '|' + seed; let g = CACHE.get(key);
    if (!g) { const p = [0, 1, 2, 3, 4].map(() => new Parts()); M[kind](p[0], p[1], p[2], p[3], p[4], o.col || HULL, rngOf(seed * 7919 + 11), seed + 1); const h = [p[1], p[3], p[4]].map(x => x.spots()); g = p.map(x => x.geo()).concat(h); if (CACHE.size > 160) CACHE.clear(); CACHE.set(key, g); }
    if (o.parts) return g;
    const group = new T.Group(), hull = o.hull || hullMat(), lamp = o.lamp || lampMat();
    const turn = new T.Group(); if (g[0]) group.add(new T.Mesh(g[0], hull)); if (g[1]) group.add(new T.Mesh(g[1], lamp)); if (g[2]) turn.add(new T.Mesh(g[2], hull)); if (g[3]) turn.add(new T.Mesh(g[3], lamp)); if (o.halo) { if (g[5]) group.add(new T.Points(g[5], o.halo)); if (g[6]) turn.add(new T.Points(g[6], o.halo)); }
    if (turn.children.length) group.add(turn);
    const bl = g[4] ? new T.Mesh(g[4], lamp) : null; if (bl) { if (o.halo && g[7]) bl.add(new T.Points(g[7], o.halo)); group.add(bl); } group.scale.setScalar(o.scale || 1); const ph = (o.seed || 0) % 1000;
    const still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
    return { group, tick(t) { if (still) return; if (turn.children.length) turn.rotation.y = kind === 'relay' ? Math.sin(t / 9000) * 0.5 : t / 5200; if (bl) bl.visible = ((t + ph) % 1700) < 850; } };
  }
  // many models that never move (the towns of a globe) as three meshes: list = [{ kind, col, seed, m: Matrix4 }]
  function bake(list, mats) {
    const buckets = [[], [], []]; list.forEach(q => { const g = make(q.kind, { col: q.col, seed: q.seed, parts: true }); if (!g) return; [[0, 0], [2, 0], [1, 1], [3, 1], [4, 1], [5, 2], [6, 2], [7, 2]].forEach(([i, b]) => { if (g[i]) buckets[b].push(g[i].clone().applyMatrix4(q.m)); }); });
    const join = L => { const o = new T.BufferGeometry(); (L[0].attributes.normal ? ['position', 'normal', 'color'] : ['position', 'color']).forEach(k => { let n = 0; L.forEach(g => { n += g.attributes[k].array.length; }); const a = new Float32Array(n); n = 0; L.forEach(g => { a.set(g.attributes[k].array, n); n += g.attributes[k].array.length; }); o.setAttribute(k, new T.BufferAttribute(a, 3)); }); return o; };
    const group = new T.Group(); if (buckets[0].length) group.add(new T.Mesh(join(buckets[0]), mats.hull)); if (buckets[1].length) group.add(new T.Mesh(join(buckets[1]), mats.lamp)); if (buckets[2].length && mats.halo) group.add(new T.Points(join(buckets[2]), mats.halo)); return group;
  }
  G.models = { make, bake, hullMat, haloMat, lampMat, SITE, MARK, kinds: Object.keys(M) };
})();
