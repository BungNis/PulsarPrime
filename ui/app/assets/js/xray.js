/* ===== PulsarPrime — X-ray body figure (PPXray) · v2 phase 3 · 3-g =====
   The PC tab's body map. Ported from docs/misc/design/body_xray_prototype.html (every line computed from
   proportions, 1 unit = one head height, nothing traced) and re-keyed to the engine's own part ids
   (web/v2/data/races/human/body.json) — the prototype used its own names (upperarm_l, finger_ring_r …)
   and had no eye/ear/tooth/elbow/wrist/knee pieces, so a wound there had nowhere to land.

   Every part id the engine can put a wound on has an ANCHOR here (PPXray.anchors()) — the gate test
   compares that list with /api/v2/pc_body's parts, so a part added to body.json without a place on the
   figure turns the test red instead of drawing a wound nowhere.

   Six shapes (body_shapes.json · 3-g step two). The geometry below is written once, for adult_m; every other
   shape is that figure re-mapped piece by piece (MAP): the head scales with head_r · the torso's width follows
   shoulder → chest → waist → hip down its height and its length torso_len · each limb is re-laid along bones
   of the new lengths with its thickness scaled · hands and feet scale whole. adult_m maps to itself (MAP =
   null), so its drawing is byte-for-byte the step-one drawing (tested).

   x is measured from the body's midline — positive = screen right = the character's LEFT (a figure
   facing you) · y from the top of the head. Pure SVG, no library. */
(function () {
  'use strict';
  const U = 112, CX = 450, TOP = 34;
  const X = x => CX + x * U, Y = y => TOP + y * U, f = n => n.toFixed(1);
  let MAP = null;                               // the current piece's shape map (null = adult_m / render time)
  const mp = p => MAP ? MAP(p) : p;
  const pt = p => { const q = mp(p); return f(X(q[0])) + ',' + f(Y(q[1])); };
  function jac(c) {                             // local stretch of the map at c → radii of circles/ellipses
    if (!MAP) return [1, 1];
    const e = .01, m = MAP(c), a = MAP([c[0] + e, c[1]]), b = MAP([c[0], c[1] + e]);
    return [Math.hypot(a[0] - m[0], a[1] - m[1]) / e, Math.hypot(b[0] - m[0], b[1] - m[1]) / e];
  }
  const add = (a, b) => [a[0] + b[0], a[1] + b[1]], sub = (a, b) => [a[0] - b[0], a[1] - b[1]], mul = (a, k) => [a[0] * k, a[1] * k];
  const len = a => Math.hypot(a[0], a[1]), norm = a => mul(a, 1 / len(a)), lerp = (a, b, t) => add(a, mul(sub(b, a), t));
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function cr(pts, closed = true) {            // Catmull-Rom → cubic Bézier
    const n = pts.length; let d = 'M' + pt(pts[0]); const last = closed ? n : n - 1;
    for (let i = 0; i < last; i++) {
      const p0 = pts[closed ? (i - 1 + n) % n : Math.max(i - 1, 0)], p1 = pts[i], p2 = pts[(i + 1) % n], p3 = pts[closed ? (i + 2) % n : Math.min(i + 2, n - 1)];
      const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6], c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
      d += 'C' + pt(c1) + ' ' + pt(c2) + ' ' + pt(p2);
    }
    return d + (closed ? 'Z' : '');
  }
  const mirrorHalf = r => r.concat(r.slice(1, -1).reverse().map(p => [-p[0], p[1]]));
  // one side of a mirrored outline, closed straight down the midline (chest_l · hip_r …)
  const half = (r, s) => cr(r.map(p => [p[0] * s, p[1]]), false) + 'L' + pt([0, r[0][1]]) + 'Z';
  const sx = (p, s) => [p[0] * s, p[1]];
  function wAt(prof, t) {
    if (t <= prof[0][0]) return prof[0][1];
    for (let i = 0; i < prof.length - 1; i++) {
      const [t0, w0] = prof[i], [t1, w1] = prof[i + 1];
      if (t <= t1) { const u = (t - t0) / (t1 - t0), s = u * u * (3 - 2 * u); return w0 + (w1 - w0) * s; }
    }
    return prof[prof.length - 1][1];
  }
  function capsule(a, b, prof, n = 18, cap = .85) {
    const ax = sub(b, a), u = norm(ax), nr = [-u[1], u[0]], s1 = [], s2 = [];
    for (let k = 0; k <= n; k++) { const t = k / n, p = add(a, mul(ax, t)), w = wAt(prof, t); s1.push(add(p, mul(nr, w))); s2.push(sub(p, mul(nr, w))); }
    return [sub(a, mul(u, wAt(prof, 0) * cap)), ...s1, add(b, mul(u, wAt(prof, 1) * cap)), ...s2.reverse()];
  }
  const longBone = (e0, s, e1) => [[0, e0], [.07, e0 * .92], [.2, s], [.8, s], [.93, e1 * .92], [1, e1]];
  function ellPath(c, rx, ry) {
    const [jx, jy] = jac(c); c = mp(c); rx *= jx; ry *= jy;
    return `M${f(X(c[0] - rx))},${f(Y(c[1]))}a${f(rx * U)},${f(ry * U)} 0 1,0 ${f(2 * rx * U)},0a${f(rx * U)},${f(ry * U)} 0 1,0 ${f(-2 * rx * U)},0Z`;
  }
  function ellM(c, rx, ry, cls) { const [jx, jy] = jac(c); c = mp(c); return `<ellipse cx="${f(X(c[0]))}" cy="${f(Y(c[1]))}" rx="${f(rx * jx * U)}" ry="${f(ry * jy * U)}" class="${cls}"/>`; }
  function circM(c, r, cls) { const [jx, jy] = jac(c); c = mp(c); return `<circle cx="${f(X(c[0]))}" cy="${f(Y(c[1]))}" r="${f(r * (MAP ? (jx + jy) / 2 : 1) * U)}" class="${cls}"/>`; }
  function rectM(x0, y0, w, h, rx) {
    if (!MAP) return `<rect x="${f(X(x0))}" y="${f(Y(y0))}" width="${f(w * U)}" height="${f(h * U)}" rx="${rx}" class="bone"/>`;
    const a = MAP([x0, y0]), b = MAP([x0 + w, y0 + h]);
    return `<rect x="${f(X(Math.min(a[0], b[0])))}" y="${f(Y(a[1]))}" width="${f(Math.abs(b[0] - a[0]) * U)}" height="${f((b[1] - a[1]) * U)}" rx="${rx}" class="bone"/>`;
  }

  /* ── the shape maps (3-g step two). P = this shape's row of body_shapes.json, R = adult_m's. ── */
  const clamp01 = t => Math.max(0, Math.min(1, t));
  function plin(pts, y) {
    if (y <= pts[0][0]) return pts[0][1];
    for (let i = 0; i < pts.length - 1; i++) if (y <= pts[i + 1][0]) { const [a, va] = pts[i], [b, vb] = pts[i + 1]; return va + (vb - va) * (y - a) / (b - a); }
    return pts[pts.length - 1][1];
  }
  function mapper(P, R) {
    if (!P || !R || Object.keys(R).every(k => P[k] === R[k])) return null;       // adult_m: itself, byte for byte
    const q = k => (P[k] != null && R[k]) ? P[k] / R[k] : 1;
    const kh = q('head_r'), kn = q('neck_w'), ks = q('shoulder_w'), kc = q('chest_w'), kw = q('waist_w'), khp = q('hip_w'), kt = q('torso_len');
    const V = y => y < 1.39 ? y * kh : 1.39 * kh + (y - 1.39) * kt;
    const WX = [[1.3, ks], [1.62, ks], [2.05, kc], [2.6, (kc + kw) / 2], [3.0, kw], [3.5, khp], [4.2, khp]];
    const M = {
      head: p => [p[0] * kh, p[1] * kh],
      neck: p => { const t = clamp01((p[1] - 1.05) / .33), sm = t * t * (3 - 2 * t); return [p[0] * (kn + (ks - kn) * sm), V(p[1])]; },
      torso: p => [p[0] * plin(WX, p[1]), V(p[1])],
    };
    // a limb = two bones + an end piece; a point keeps its place ALONG its bone and its offset ACROSS it (scaled)
    function limb(tag, A0, B0, C0, A, l1, l2, w1, w2, kEnd) {
      const B = add(A, mul(sub(B0, A0), l1)), C = add(B, mul(sub(C0, B0), l2)), wm = (w1 + w2) / 2;
      const bone = (P0, Q0, P1, Q1, wf) => p => {
        const u0 = norm(sub(Q0, P0)), L0 = len(sub(Q0, P0)), n0 = [-u0[1], u0[0]];
        const u1 = norm(sub(Q1, P1)), L1 = len(sub(Q1, P1)), n1 = [-u1[1], u1[0]];
        const d = sub(p, P0), t = (d[0] * u0[0] + d[1] * u0[1]) / L0, lat = d[0] * n0[0] + d[1] * n0[1];
        return add(add(P1, mul(u1, t * L1)), mul(n1, lat * wf(t)));
      };
      M[tag[0]] = bone(A0, B0, A, B, t => t > .8 ? w1 + (wm - w1) * (t - .8) / .2 : w1);
      M[tag[1]] = bone(B0, C0, B, C, t => t < .2 ? wm + (w2 - wm) * t / .2 : w2);
      M[tag[2]] = p => add(C, mul(sub(p, C0), kEnd));
    }
    for (const { s, k } of SIDES) {
      limb(['ua_' + k, 'fa_' + k, 'hand_' + k], [s * .84, 1.55], [s * 1.02, 2.9], [s * 1.18, 3.93], [s * .84 * ks, V(1.55)],
           q('upper_arm_len'), q('forearm_len'), q('upper_arm_w'), q('forearm_w'), q('hand_len'));
      limb(['th_' + k, 'sh_' + k, 'foot_' + k], [s * .4, 3.7], [s * .37, 5.62], [s * .33, 7.35], [s * .4 * khp, V(3.7)],
           q('thigh_len'), q('shin_len'), q('thigh_w'), q('shin_w'), q('foot_len'));
    }
    return M;
  }

  const HEAD = [[0, 0], [.2, .02], [.33, .1], [.385, .26], [.385, .43], [.36, .6], [.31, .76], [.23, .9], [.12, .985], [0, 1]];
  const NECK = [[0, .84], [.19, .84], [.2, 1.05], [.25, 1.3], [.13, 1.37], [0, 1.38]];
  const CHEST = [[0, 1.39], [.28, 1.36], [.6, 1.41], [.86, 1.5], [.9, 1.62], [.8, 1.82], [.77, 2.05], [.72, 2.3], [.6, 2.5], [.3, 2.56], [0, 2.58]];
  const ABD = [[0, 2.61], [.32, 2.59], [.6, 2.54], [.63, 2.75], [.58, 3.0], [.62, 3.28], [.32, 3.33], [0, 3.34]];
  const PELV = [[0, 3.37], [.34, 3.35], [.63, 3.33], [.73, 3.5], [.78, 3.72], [.66, 3.84], [.42, 3.99], [.16, 4.1], [0, 4.13]];
  const SIDES = [{ s: 1, k: 'l' }, { s: -1, k: 'r' }];
  const FINGERS = [
    { k: 'index', l: .085, a: .38, len: .29, w: .03 },
    { k: 'middle', l: .028, a: .40, len: .33, w: .031 },
    { k: 'ring', l: -.03, a: .39, len: .305, w: .029 },
    { k: 'pinky', l: -.085, a: .36, len: .24, w: .026 }];

  /* ── geometry, built once: every piece is keyed by the engine's part id ──
     skin[id]  = {d, at, axis}  a hover/click target and the shape a wound fills
     organ[id] = [d, …]         internal organs (fills when a known internal wound sits there)
     bone[]    = {svg, id}      bone pieces, keyed so a lost part takes its bones with it
     anchor[id]= [x, y]         where a wound's dot and leader line start (every part has one) */
  function build(P, R, sex) {
    const MM = mapper(P, R);
    const use = name => { MAP = MM ? MM[name] : null; };
    const skin = {}, organ = {}, bone = [], anchor = {}, order = [], deco = [], over = [];
    const seg = (id, d, at, axis) => { skin[id] = { d, at: mp(at), axis: axis || [1, 0] }; anchor[id] = mp(at); order.push(id); };
    const ellSeg = (id, c, rx, ry) => seg(id, ellPath(c, rx, ry), c);
    const org = (id, d, at) => { (organ[id] = organ[id] || []).push(d); if (at) anchor[id] = mp(at); };
    const bn = (id, svg) => bone.push({ id, svg });
    const bp = (id, d, cls = 'bone', extra = '') => bn(id, `<path d="${d}" class="${cls}" ${extra}/>`);
    const bc = (id, c, r, cls = 'bone') => bn(id, circM(c, r, cls));
    const at = (id, p) => { anchor[id] = mp(p); };
    const geo = {};

    /* legs first so the pelvis overlaps them */
    for (const { s, k } of SIDES) {
      const Hip = [s * .4, 3.7], K = [s * .37, 5.62], A = [s * .33, 7.35];
      geo['leg' + k] = { Hip, K, A };
      use('th_' + k);
      seg('thigh_' + k, cr(capsule(Hip, K, [[0, .37], [.15, .365], [.45, .31], [.8, .225], [1, .205]])), lerp(Hip, K, .42), norm(sub(K, Hip)));
      use('sh_' + k);
      seg('shin_' + k, cr(capsule(K, A, [[0, .205], [.18, .225], [.35, .2], [.7, .135], [1, .11]])), lerp(K, A, .45), norm(sub(A, K)));
      use('foot_' + k);
      const FT = [[-.1, -.03], [.1, -.03], [.155, .18], [.17, .34], [.12, .43], [.02, .45], [-.1, .44], [-.155, .36], [-.15, .15]].map(p => [A[0] + s * p[0], A[1] + p[1]]);
      seg('foot_' + k, cr(FT), [A[0], A[1] + .2], [0, 1]);
      ellSeg('toes_' + k, [A[0] + s * .01, A[1] + .39], .14, .06);
      use('sh_' + k);
      ellSeg('knee_' + k, K, .12, .12);
      use('foot_' + k);
      ellSeg('ankle_' + k, A, .085, .07);
    }
    use('torso');
    seg('hip_l', half(PELV, 1), [.45, 3.6]);
    seg('hip_r', half(PELV, -1), [-.45, 3.6]);
    seg('groin', cr([[-.16, 3.74], [.16, 3.74], [.1, 3.98], [0, 4.1], [-.1, 3.98]]), [0, 3.86]);
    if (sex === 'f') { ellSeg('genitals_f', [0, 3.99], .05, .065); }
    else { ellSeg('genitals_m', [0, 3.99], .06, .075); at('testes', [0, 4.07]); }
    /* the abdomen is one outline cut four ways (clipPath) — upper · lower in the middle, a flank each side */
    const abd = cr(mirrorHalf(ABD));
    seg('flank_l', abd, [.52, 2.9]); skin.flank_l.clip = 'pcx-c-fl';
    seg('flank_r', abd, [-.52, 2.9]); skin.flank_r.clip = 'pcx-c-fr';
    seg('abdomen_upper', abd, [0, 2.78]); skin.abdomen_upper.clip = 'pcx-c-au';
    seg('abdomen_lower', abd, [0, 3.14]); skin.abdomen_lower.clip = 'pcx-c-al';
    seg('chest_l', half(CHEST, 1), [.42, 1.95]);
    seg('chest_r', half(CHEST, -1), [-.42, 1.95]);
    if (P && P.bust > 0) for (const s of [1, -1]) {        // breasts: a soft lower curve on each side of the chest
      const b = P.bust;
      over.push(`<path d="${cr([[s * .1, 1.82], [s * .16, 1.98 + b * .9], [s * .38, 2.06 + b * 1.1], [s * .6, 1.98 + b * .6], [s * .66, 1.84]], false)}" class="bust"/>`);
    }
    use('neck');
    seg('neck', cr(mirrorHalf(NECK)), [.12, 1.05], [0, 1]);
    ellSeg('throat', [0, 1.18], .085, .11);
    use('head');
    seg('skull', cr(mirrorHalf(HEAD)), [0, .12]);
    ellSeg('ear_l', [.4, .5], .045, .11);
    ellSeg('ear_r', [-.4, .5], .045, .11);
    ellSeg('forehead', [0, .25], .25, .085);
    ellSeg('eye_l', [.135, .45], .075, .042);
    ellSeg('eye_r', [-.135, .45], .075, .042);
    ellSeg('cheek_l', [.215, .63], .085, .075);
    ellSeg('cheek_r', [-.215, .63], .085, .075);
    ellSeg('nose', [0, .6], .045, .085);
    seg('jaw', cr([[-.28, .8], [-.2, .9], [0, .975], [.2, .9], [.28, .8], [.2, .86], [0, .93], [-.2, .86]]), [.18, .9]);
    ellSeg('mouth', [0, .785], .1, .035);
    at('teeth', [.05, .775]); at('tongue', [-.03, .795]); at('head', [0, .35]);
    use('torso'); at('torso', [0, 2.45]);

    /* arms + hands (anatomical position: palms forward, thumbs out) */
    for (const { s, k } of SIDES) {
      const Sh = [s * .84, 1.55], E = [s * 1.02, 2.9], W = [s * 1.18, 3.93];
      const d = norm(sub(W, E)), lat = s > 0 ? [d[1], -d[0]] : [-d[1], d[0]];
      const H = (a, l) => add(add(W, mul(d, a)), mul(lat, l));
      use('fa_' + k);
      seg('forearm_' + k, cr(capsule(E, W, [[0, .145], [.2, .158], [.55, .128], [.85, .1], [1, .092]])), lerp(E, W, .5), d);
      use('ua_' + k);
      seg('upper_arm_' + k, cr(capsule(Sh, E, [[0, .215], [.12, .235], [.35, .19], [.6, .168], [.85, .145], [1, .138]])), lerp(Sh, E, .5), norm(sub(E, Sh)));
      use('hand_' + k);
      const fing = [];
      for (const F of FINGERS) {
        const B = H(F.a - .03, F.l), dir = norm(add(d, mul(lat, F.l * .55))), tip = add(B, mul(dir, F.len));
        fing.push({ ...F, B, dir, tip });
        seg(F.k + '_' + k, cr(capsule(B, tip, [[0, F.w * 1.1], [.5, F.w], [1, F.w * .85]], 12)), add(B, mul(dir, F.len * .55)), dir);
      }
      const Bt = H(.13, .13), dT = norm(add(mul(d, .9), mul(lat, .44)));
      fing.push({ k: 'thumb', B: Bt, dir: dT, len: .27, w: .037 });
      seg('thumb_' + k, cr(capsule(Bt, add(Bt, mul(dT, .27)), [[0, .042], [.5, .037], [1, .03]], 12)), add(Bt, mul(dT, .15)), dT);
      seg('hand_' + k, cr([H(-.02, -.1), H(-.02, .1), H(.1, .14), H(.3, .15), H(.39, .13), H(.41, .02), H(.4, -.1), H(.36, -.14), H(.12, -.125)]), H(.2, 0), d);
      use('fa_' + k);
      ellSeg('elbow_' + k, E, .1, .1);
      use('hand_' + k);
      ellSeg('wrist_' + k, W, .085, .075);
      use('torso');
      ellSeg('shoulder_' + k, [s * .8, 1.57], .17, .15);
      geo['arm' + k] = { Sh, E, W, d, lat, H, fing };
    }

    /* ── internal organs (screen-left = the character's right) ── */
    use('torso');
    org('lung_r', cr([[-.12, 1.44], [-.22, 1.42], [-.36, 1.52], [-.5, 1.75], [-.58, 2.05], [-.6, 2.32], [-.52, 2.4], [-.34, 2.3], [-.16, 2.28], [-.07, 2.05], [-.07, 1.7]]), [-.34, 1.95]);
    org('lung_l', cr([[.12, 1.44], [.22, 1.42], [.36, 1.52], [.5, 1.75], [.58, 2.05], [.6, 2.32], [.52, 2.42], [.36, 2.36], [.26, 2.3], [.2, 2.14], [.12, 2.0], [.07, 1.75]]), [.36, 1.9]);
    deco.push(`<path d="${cr([[0, .93], [0, 1.3], [0, 1.62]], false)}" class="organ-line" stroke-width="${f(.045 * U)}"/>`,
              `<path d="${cr([[-.16, 1.8], [-.06, 1.68], [0, 1.62], [.06, 1.68], [.16, 1.8]], false)}" class="organ-line" stroke-width="${f(.03 * U)}"/>`);
    org('heart', cr([[-.08, 1.9], [.04, 1.86], [.16, 1.92], [.25, 2.05], [.27, 2.2], [.2, 2.3], [.08, 2.32], [-.06, 2.26], [-.13, 2.12], [-.12, 1.98]]), [.08, 2.1]);
    org('liver', cr([[-.6, 2.34], [-.4, 2.3], [-.15, 2.33], [.08, 2.4], [.16, 2.47], [.02, 2.56], [-.25, 2.64], [-.5, 2.68], [-.6, 2.56]]), [-.36, 2.48]);
    org('stomach', cr([[.1, 2.42], [.26, 2.37], [.4, 2.43], [.44, 2.58], [.36, 2.74], [.2, 2.8], [.06, 2.74], [.08, 2.6]]), [.25, 2.6]);
    org('spleen', cr([[.46, 2.4], [.56, 2.44], [.58, 2.56], [.5, 2.61], [.45, 2.52]]), [.52, 2.5]);
    org('kidney_r', ellPath([-.24, 2.82], .075, .12), [-.24, 2.82]);
    org('kidney_l', ellPath([.24, 2.77], .075, .12), [.24, 2.77]);
    org('intestines', cr([[-.06, 3.22], [-.36, 3.2], [-.42, 3.0], [-.4, 2.88], [-.1, 2.86], [.2, 2.88], [.42, 2.9], [.44, 3.06], [.42, 3.25], [.28, 3.38], [.1, 3.44], [.02, 3.52]], false), [0, 3.1]);
    {
      const pts = [];
      for (let r = 0; r < 4; r++) {
        const y = 2.99 + r * .07, dir = r % 2 ? -1 : 1;
        for (let i = 0; i <= 10; i++) { const x = dir * (-.28 + i * .056); pts.push([x, y + Math.sin(i * 1.9 + r) * .018]); }
      }
      org('intestines', cr(pts, false));
    }
    org('bladder', ellPath([0, 3.8], .11, .075), [0, 3.8]);
    if (sex === 'f') {
      org('uterus', ellPath([0, 3.62], .085, .07), [0, 3.62]);
      org('ovary_l', ellPath([.19, 3.56], .035, .025), [.19, 3.56]);
      org('ovary_r', ellPath([-.19, 3.56], .035, .025), [-.19, 3.56]);
    }
    deco.push(`<path d="${cr([[-.6, 2.36], [-.32, 2.22], [0, 2.31], [.32, 2.22], [.6, 2.38]], false)}" class="organ-line" stroke-width="1.2"/>`);
    use('head');
    org('brain', ellPath([0, .3], .305, .225), [0, .3]);
    deco.push(`<path d="${cr([[0, .09], [.01, .2], [-.01, .32], [0, .5]], false)}" class="organ-line" stroke-width="1.2"/>`);
    for (const s of [1, -1]) for (let i = 0; i < 5; i++) {
      const y = .14 + i * .07, pts = [];
      for (let j = 0; j <= 5; j++) { const x = s * (.04 + j * .045); pts.push([x, y + Math.sin(j * 2.1 + i) * .022 + (j * j) * .004]); }
      deco.push(`<path d="${cr(pts, false)}" class="organ-line" stroke-width="1"/>`);
    }
    // the organs drawn as open lines (intestines) are stroked, the rest filled
    const OPEN = { intestines: true };

    /* ── bones ── */
    use('head');
    {
      const SK = [[0, .04], [.2, .06], [.31, .14], [.35, .3], [.34, .46], [.32, .58], [.27, .64], [.22, .7], [.14, .76], [0, .77]];
      const nasal = cr([[0, .55], [.03, .6], [.055, .66], [.03, .7], [0, .69], [-.03, .7], [-.055, .66], [-.03, .6]]);
      bp('skull', cr(mirrorHalf(SK)) + ellPath([.135, .45], .095, .075) + ellPath([-.135, .45], .095, .075) + nasal);
      bp('cheek_l', `M${pt([.33, .58])}L${pt([.2, .6])}`, 'bone-s faint', `stroke-width="2.4"`);
      bp('cheek_r', `M${pt([-.33, .58])}L${pt([-.2, .6])}`, 'bone-s faint', `stroke-width="2.4"`);
      bp('jaw', cr([[-.305, .58], [-.31, .76], [-.27, .87], [-.14, .955], [0, .975], [.14, .955], [.27, .87], [.31, .76], [.305, .58]], false), 'bone-s', `stroke-width="${f(.045 * U)}"`);
      for (const row of [{ y: .74, h: .045 }, { y: .8, h: .04 }]) for (let i = 0; i < 10; i++) {
        const x = -.135 + (i + .5) * .027, y = row.y + x * x * 1.4;
        bn('teeth', rectM(x - .011, y, .022, row.h, '1.5'));
      }
    }
    {
      const groups = [{ id: 'spine_neck', n: 7, y0: .9, y1: 1.36, w0: .05, w1: .062 }, { id: 'spine_chest', n: 12, y0: 1.38, y1: 2.58, w0: .064, w1: .085 },
                      { id: 'spine_lower', n: 5, y0: 2.6, y1: 3.3, w0: .092, w1: .11 }];
      groups.forEach((g, gi) => {
        use(gi === 0 ? 'neck' : 'torso');
        const h = (g.y1 - g.y0) / g.n;
        for (let i = 0; i < g.n; i++) {
          const t = i / (g.n - 1), w = g.w0 + (g.w1 - g.w0) * t, y = g.y0 + i * h;
          bn(g.id, rectM(-w, y, 2 * w, h * .8, f(h * .25 * U)));
          if (gi === 2) bp(g.id, `M${pt([-w, y + h * .4])}L${pt([-w - .07, y + h * .35])}M${pt([w, y + h * .4])}L${pt([w + .07, y + h * .35])}`, 'bone-s', `stroke-width="3"`);
        }
      });
      use('neck'); at('spine_neck', [0, 1.12]);
      use('torso'); at('spine_chest', [0, 1.98]); at('spine_lower', [0, 2.95]);
      bp('spine_lower', cr([[-.14, 3.33], [.14, 3.33], [.1, 3.5], [.04, 3.66], [0, 3.69], [-.04, 3.66], [-.1, 3.5]]));
      for (let i = 0; i < 4; i++) for (const s of [1, -1]) bc('spine_lower', [s * .055, 3.39 + i * .065], .012);
    }
    {
      bp('ribs', cr([[-.06, 1.45], [.06, 1.45], [.05, 1.6], [.035, 1.63], [.04, 2.2], [0, 2.25], [-.04, 2.2], [-.035, 1.63], [-.05, 1.6]]));
      bp('ribs', cr([[-.02, 2.25], [.02, 2.25], [0, 2.33]]));
      const Wd = [.28, .4, .48, .54, .58, .61, .62, .62, .61, .58, .5, .4];
      for (const s of [1, -1]) for (let i = 1; i <= 12; i++) {
        const yp = 1.4 + (i - 1) * .083, w = Wd[i - 1];
        let ax, ay;
        if (i <= 7) { ax = .12 + i * .006; ay = yp + .2 + i * .02; } else if (i <= 10) { ax = .16 + (i - 7) * .1; ay = yp + .2 + (10 - i) * .01; } else { ax = w - .05; ay = yp + .17; }
        const pts = [[s * .06, yp], [s * w * .62, yp - .05], [s * w, yp + .05], [s * (w - .02), yp + .16], [s * (ax + (w - ax) * .45), ay - .02], [s * ax, ay]];
        bp('ribs', cr(pts, false), 'bone-s', `stroke-width="${f(.032 * U)}"`);
        if (i <= 7) bp('ribs', cr([[s * ax, ay], [s * .05, 1.5 + i * .095]], false), 'cart', `stroke-width="${f(.026 * U)}"`);
        else if (i <= 10) bp('ribs', cr([[s * ax, ay], [s * (ax - .08), ay - .07]], false), 'cart', `stroke-width="${f(.022 * U)}"`);
      }
      at('ribs', [-.56, 2.08]);
      for (const { s, k } of SIDES) {
        bp('shoulder_' + k, cr([[s * .07, 1.43], [s * .3, 1.37], [s * .52, 1.5], [s * .78, 1.47]], false), 'bone-s', `stroke-width="${f(.04 * U)}"`);
        bp('shoulder_' + k, cr([[s * .42, 1.5], [s * .76, 1.5], [s * .7, 1.64], [s * .5, 2.25]]), 'bone faint');
      }
    }
    use('torso');
    for (const { s, k } of SIDES) {
      const IL = [[.08, 3.42], [.16, 3.3], [.34, 3.24], [.54, 3.27], [.64, 3.37], [.62, 3.47], [.52, 3.55], [.44, 3.58], [.42, 3.66], [.44, 3.74], [.38, 3.84], [.3, 3.92], [.2, 3.93], [.1, 3.9], [.04, 3.86], [.05, 3.74], [.1, 3.66], [.1, 3.52]].map(p => sx(p, s));
      bp('hip_' + k, cr(IL) + ellPath([s * .21, 3.82], .06, .045));
      bp('hip_' + k, cr([[s * .12, 3.5], [s * .3, 3.42], [s * .52, 3.4]], false), 'bone-s faint', `stroke-width="1.6"`);
      bc('hip_' + k, [s * .36, 3.66], .095, 'bone faint');
    }
    for (const { s, k } of SIDES) {
      const { E, W, lat, H, fing } = geo['arm' + k];
      use('torso');
      bc('shoulder_' + k, [s * .8, 1.56], .075);
      use('ua_' + k);
      bp('upper_arm_' + k, cr(capsule([s * .81, 1.6], sub(E, [0, .02]), longBone(.065, .038, .085), 16, .6)));
      const uA = add(add(E, mul(lat, -.035)), [0, -.05]), uB = add(W, mul(lat, -.05));
      const rA = add(E, mul(lat, .045)), rB = add(W, mul(lat, .05));
      use('fa_' + k);
      bp('forearm_' + k, cr(capsule(uA, uB, [[0, .045], [.1, .03], [.25, .024], [.9, .018], [1, .022]], 16, .6)));
      bp('forearm_' + k, cr(capsule(rA, rB, [[0, .024], [.15, .02], [.75, .026], [.95, .042], [1, .04]], 16, .6)));
      use('hand_' + k);
      for (let i = 0; i < 4; i++) for (let j = 0; j < 2; j++) bc('wrist_' + k, H(.04 + j * .055, -.075 + i * .05), .022);
      for (const F of fing) {
        const id = F.k + '_' + k;
        const mcA = F.k === 'thumb' ? H(.08, .075) : H(.13, F.l * .75), mcB = F.k === 'thumb' ? add(F.B, mul(F.dir, .05)) : H(F.a - .02, F.l);
        bp('hand_' + k, cr(capsule(mcA, mcB, [[0, .016], [.15, .011], [.85, .011], [1, .017]], 10, .6)));
        const segs = F.k === 'thumb' ? [.5, .4] : [.44, .31, .25];
        let p = F.k === 'thumb' ? add(mcB, mul(F.dir, .015)) : add(F.B, mul(F.dir, .012));
        segs.forEach((q, i) => {
          const L2 = F.len * q - .014, e = add(p, mul(F.dir, L2)), w = .012 - i * .0015;
          bp(id, cr(capsule(p, e, [[0, w * 1.2], [.5, w * .8], [1, w]], 8, .6))); p = add(e, mul(F.dir, .014));
        });
      }
    }
    for (const { s, k } of SIDES) {
      const { K, A } = geo['leg' + k];
      const Fh = [s * .33, 3.64], Gt = [s * .53, 3.74];
      use('th_' + k);
      bc('thigh_' + k, Fh, .085);
      bp('thigh_' + k, cr(capsule(Fh, Gt, [[0, .05], [1, .06]], 8, .5)));
      bp('thigh_' + k, cr(capsule([s * .5, 3.72], [s * .38, 5.53], [[0, .09], [.12, .068], [.25, .055], [.8, .06], [.94, .125], [1, .12]], 18, .5)));
      use('sh_' + k);
      bn('knee_' + k, ellM([s * .37, 5.52], .07, .085, 'bone'));
      const tA = add(K, [-s * .03, .05]), tB = add(A, [-s * .03, -.02]);
      bp('shin_' + k, cr(capsule(tA, tB, [[0, .125], [.1, .09], [.25, .055], [.85, .05], [.97, .075], [1, .07]], 18, .5)));
      bp('shin_' + k, cr(capsule(add(K, [s * .11, .13]), add(A, [s * .1, .02]), [[0, .032], [.1, .022], [.9, .022], [1, .036]], 14, .6)));
      const FB = (l, y) => [A[0] + s * l, A[1] + y];
      use('foot_' + k);
      bn('ankle_' + k, ellM([A[0], A[1] + .06], .07, .05, 'bone'));
      for (const l of [-.09, -.03, .03, .09]) bp('foot_' + k, cr(capsule(FB(l, .13), FB(l, .17), [[0, .024], [1, .024]], 6, .8)));
      [-.1, -.05, 0, .05, .095].forEach((l, i) => {
        const w = i === 0 ? .026 : .016;
        bp('foot_' + k, cr(capsule(FB(l * .9, .2), FB(l, .33), [[0, w * 1.1], [.5, w * .7], [1, w]], 8, .6)));
        const segs = i === 0 ? [[.345, .39], [.395, .44]] : [[.345, .375], [.38, .405], [.41, .43]];
        for (const [y0, y1] of segs) bp('toes_' + k, cr(capsule(FB(l, y0), FB(l, y1), [[0, w * .9], [1, w * .8]], 6, .6)));
      });
    }
    const J = [];
    const jm = (name, p) => { use(name); J.push(mp(p)); };
    jm('neck', [0, 1.37]); jm('torso', [0, 2.0]);
    for (const { k } of SIDES) {
      const a = geo['arm' + k], l = geo['leg' + k];
      jm('ua_' + k, a.Sh); jm('fa_' + k, a.E); jm('hand_' + k, a.W); jm('th_' + k, l.Hip); jm('sh_' + k, l.K); jm('foot_' + k, l.A);
    }
    const region = {};
    for (const [r, p, name] of [['head', [0, .33], 'head'], ['neck', [0, 1.12], 'neck'], ['torso', [0, 2.45], 'torso'],
                                ['arm_l', [1.02, 2.95], 'fa_l'], ['arm_r', [-1.02, 2.95], 'fa_r'], ['leg_l', [.37, 4.9], 'th_l'], ['leg_r', [-.37, 4.9], 'th_r']]) {
      use(name); region[r] = mp(p);
    }
    use('foot_l'); const sole = mp([.33, 7.8])[1];
    MAP = null;                                   // render time draws in figure space, unmapped
    return { skin, organ, OPEN, bone, anchor, order, deco, over, joints: J, region, sole };
  }
  const CACHE = {};
  function shape(data) {
    const key = (data && data.drawn || 'adult_m') + '|' + (data && data.sex === 'f' ? 'f' : 'm');
    if (!CACHE[key]) CACHE[key] = build(data && data.shape_dims, data && data.shape_ref, data && data.sex);
    return CACHE[key];
  }
  let G = shape({});

  /* ── what goes on the figure, numbered once so the list under it uses the same numbers ── */
  function items(data) {
    const out = [];
    for (const w of data.wounds || []) out.push({ kind: 'wound', w });
    const stumped = new Set((data.wounds || []).map(w => w.stump_of).filter(Boolean));
    for (const l of data.lost || []) if (!stumped.has(l.part)) out.push({ kind: 'lost', l });
    for (const m of data.marks || []) out.push({ kind: 'mark', m });
    out.forEach((it, i) => { it.n = i + 1; });
    return out;
  }

  const BANDAGE = { bandage_clean: 1, bandage_dirty: 1, tourniquet: 1, pressure: 1, field_care: 1 };
  const SPLINT = { splint: 1, cast: 1 };

  function wear(it) {                // → {at, cls, id} : where the item sits and the colour class it takes
    if (it.kind === 'wound') {
      const w = it.w;
      if (w.hidden) return { at: G.region[w.region] || [0, 2.4], cls: 'unk', id: null };
      const id = w.stump_of || w.part;
      return { at: G.anchor[id] || G.region[w.region] || [0, 2.4], cls: 'w-' + w.sev, id };
    }
    if (it.kind === 'lost') return { at: G.anchor[it.l.part] || [0, 2.4], cls: 'lostc', id: it.l.part };
    return { at: G.anchor[it.m.part] || [0, 2.4], cls: 'scarc', id: it.m.part };
  }

  /* badges in two columns beside the body, pushed apart so no two overlap (the gate measures it) */
  const COL = 1.8, GAP = .42, YMIN = .05;      // GAP: badge r 21 + stroke 2, both sides, + air
  function layout(list) {
    const YMAX = G.sole - .08;                   // the lowest badge sits by this shape's own feet
    const L = [], R = [];
    for (const it of list) {
      const x = it.at[0];
      (x > .02 ? R : x < -.02 ? L : (R.length <= L.length ? R : L)).push(it);
    }
    for (const col of [L, R]) {
      col.sort((a, b) => a.at[1] - b.at[1] || a.n - b.n);
      let y = -Infinity;
      for (const it of col) { it.by = Math.max(it.at[1], y + GAP, YMIN); y = it.by; }
      let lim = YMAX;
      for (let i = col.length - 1; i >= 0; i--) { if (col[i].by > lim) col[i].by = lim; lim = col[i].by - GAP; }
    }
    for (const it of L) it.side = -1;
    for (const it of R) it.side = 1;
  }

  function render(svg, data, opts) {
    opts = opts || {};
    G = shape(data);
    const lostSet = new Set();
    for (const l of data.lost || []) for (const p of l.all || [l.part]) lostSet.add(p);
    const list = items(data).map(it => Object.assign(it, wear(it)));
    layout(list);

    const skin = [], lost = [], organs = [], bones = [], wounds = [], calls = [];
    for (const id of G.order) {
      const s = G.skin[id];
      const clip = s.clip ? ` clip-path="url(#${s.clip})"` : '';
      if (lostSet.has(id)) lost.push(`<path d="${s.d}" class="lost" data-id="${id}"${clip}/>`);
      else skin.push(`<path d="${s.d}" class="seg" data-id="${id}"${clip}/>`);
    }
    for (const id in G.organ) {
      if (lostSet.has(id)) continue;
      for (const d of G.organ[id]) organs.push(`<path d="${d}" class="${G.OPEN[id] ? 'organ-line' : 'organ'}" data-id="${id}"${G.OPEN[id] ? ` stroke-width="${f(.05 * U)}"` : ''}/>`);
    }
    for (const b of G.bone) if (!lostSet.has(b.id)) bones.push(b.svg);
    const bonesOf = id => G.bone.filter(b => b.id === id && !lostSet.has(id)).map(b => b.svg).join('');

    for (const it of list) {
      const n = it.n, at = it.at, c = it.cls;
      let g = `<g class="${c}" data-n="${n}">`;
      if (it.kind === 'wound' && it.w.hidden) {
        g += `<circle cx="${f(X(at[0]))}" cy="${f(Y(at[1]))}" r="${f(.12 * U)}" class="unk pulse"/><text x="${f(X(at[0]))}" y="${f(Y(at[1]) + 5)}" class="unk-t">?</text>`;
      } else if (it.kind === 'wound') {
        const w = it.w, id = it.id, s = G.skin[id];
        const organ = G.organ[id];
        if (w.stump_of) {
          const ax = (G.skin[w.stump_of] || {}).axis || [0, 1], n2 = [-ax[1], ax[0]];
          g += `<path d="M${pt(add(at, mul(n2, .05)))}L${pt(add(at, mul(n2, -.05)))}" class="w-line" stroke-width="3"/>`;
        } else if (organ) {
          for (const d of organ) g += G.OPEN[id] ? `<path d="${d}" class="w-line" stroke-width="${f(.05 * U)}" stroke-opacity=".8"/>` : `<path d="${d}" class="w-fill"/>`;
        } else if (s) {
          g += `<path d="${s.d}" class="w-fill"${s.clip ? ` clip-path="url(#${s.clip})"` : ''}/>`;
        }
        if (w.cat === 'bone') {
          const bs = bonesOf(id);
          if (bs) g += `<g class="w-bone">${bs}</g>`;
          const ax = (s || {}).axis || [1, 0], nn = [-ax[1], ax[0]];
          const z = [add(at, mul(nn, -.07)), add(add(at, mul(nn, -.025)), mul(ax, .025)), add(at, mul(nn, .005)), add(add(at, mul(nn, .035)), mul(ax, -.02)), add(at, mul(nn, .07))];
          g += `<path d="M${z.map(pt).join('L')}" class="w-line" stroke-width="2.4"/>`;
        } else if (w.cat === 'sharp' || w.cat === 'projectile' || !s && !organ && !w.stump_of) {
          g += `<ellipse cx="${f(X(at[0]))}" cy="${f(Y(at[1]))}" rx="${f(.045 * U)}" ry="${f(.06 * U)}" class="w-dot${w.bleeding ? ' pulse' : ''}" opacity=".55"/>` +
               `<ellipse cx="${f(X(at[0]))}" cy="${f(Y(at[1]))}" rx="${f(.025 * U)}" ry="${f(.035 * U)}" class="w-dot"/>`;
        }
        if (w.hidden === undefined && !w.known) g += `<circle cx="${f(X(at[0]))}" cy="${f(Y(at[1]))}" r="${f(.1 * U)}" class="unk"/>`;
        const ax = (s || {}).axis || [1, 0], nn = [-ax[1], ax[0]];
        if ((w.treat || []).some(m => BANDAGE[m])) {
          for (const q of [-.06, 0, .06]) { const c0 = add(at, mul(ax, q)); g += `<path d="M${pt(add(c0, mul(nn, .2)))}L${pt(add(c0, mul(nn, -.2)))}" class="bandage"/>`; }
        }
        if ((w.treat || []).some(m => SPLINT[m])) {
          for (const q of [-.13, .13]) { const c0 = add(at, mul(nn, q)); g += `<path d="M${pt(add(c0, mul(ax, -.3)))}L${pt(add(c0, mul(ax, .3)))}" class="bandage"/>`; }
        }
      } else if (it.kind === 'mark') {
        const a = add(at, [-.05, -.05]), b = add(at, [.05, .05]);
        g += `<path d="${cr([a, add(lerp(a, b, .5), [.012, -.012]), b], false)}" class="scar"/>`;
        for (const t of [.25, .5, .75]) { const p = lerp(a, b, t); g += `<path d="M${pt(add(p, [-.018, .016]))}L${pt(add(p, [.018, -.016]))}" class="scar" stroke-width="1.2"/>`; }
      }
      wounds.push(g + '</g>');

      // leader line + numbered badge
      const bx = X(it.side * COL), by = Y(it.by), ax0 = X(at[0]), ay0 = Y(at[1]), r = 21;
      const elbow = X(it.side * (COL - .3));
      const back = it.kind === 'wound' && it.w.back;
      calls.push(`<g class="call ${c}" data-n="${n}" role="button" tabindex="0" aria-label="${esc(opts.label ? opts.label(it) : '#' + n)}">` +
        `<path d="M${f(ax0)},${f(ay0)}L${f(elbow)},${f(by)}L${f(bx - it.side * r)},${f(by)}" class="call-line"/>` +
        `<circle cx="${f(ax0)}" cy="${f(ay0)}" r="3.2" class="call-dot"/>` +
        `<circle cx="${f(bx)}" cy="${f(by)}" r="${r}" class="badge${back ? ' back' : ''}"/>` +
        `<text x="${f(bx)}" y="${f(by + 7.8)}" class="badge-t">${n}</text>` +
        (back ? `<text x="${f(bx)}" y="${f(by + r + 13)}" class="badge-sub">หลัง</text>` : '') + '</g>');
    }

    const clip = (id, x0, y0, x1, y1) => `<clipPath id="${id}"><rect x="${f(X(x0))}" y="${f(Y(y0))}" width="${f((x1 - x0) * U)}" height="${f((y1 - y0) * U)}"/></clipPath>`;
    const vb = [X(-2.02), Y(-.12), 4.04 * U, (G.sole + .22) * U].map(f).join(' ');   // the frame ends under this shape's feet (adult_m: 8.02)
    svg.setAttribute('viewBox', vb);
    svg.innerHTML = `<defs>
  <pattern id="pcx-mesh" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" class="mbase"/><path d="M0 .3H6M.3 0V6" class="mline"/></pattern>
  <filter id="pcx-glow" x="-10%" y="-10%" width="120%" height="120%"><feGaussianBlur in="SourceGraphic" stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
  ${clip('pcx-c-fl', .4, 2.4, 1, 3.5)}${clip('pcx-c-fr', -1, 2.4, -.4, 3.5)}${clip('pcx-c-au', -.4, 2.4, .4, 2.96)}${clip('pcx-c-al', -.4, 2.96, .4, 3.5)}
</defs>
<g class="g-skin">${skin.join('')}</g>
<g class="g-lost">${lost.join('')}</g>
<g class="g-organ">${organs.join('')}${G.deco.join('')}</g>
<g class="g-bone bones">${bones.join('')}</g>${G.over.length ? `<g class="g-over">${G.over.join('')}</g>` : ''}
<g class="g-joint">${G.joints.map(j => `<circle cx="${f(X(j[0]))}" cy="${f(Y(j[1]))}" r="${f(.045 * U)}" class="jring"/><circle cx="${f(X(j[0]))}" cy="${f(Y(j[1]))}" r="${f(.018 * U)}" class="joint"/>`).join('')}</g>
<g class="g-wound">${wounds.join('')}</g>
<g class="g-call">${calls.join('')}</g>`;
    return list;
  }

  /* one part or one numbered item lit; everything else stays as it was */
  function focus(svg, sel) {
    svg.querySelectorAll('.focus').forEach(e => e.classList.remove('focus'));
    if (!sel) return;
    if (sel.n != null) svg.querySelectorAll(`[data-n="${sel.n}"]`).forEach(e => e.classList.add('focus'));
    if (sel.part) svg.querySelectorAll(`.seg[data-id="${sel.part}"],.lost[data-id="${sel.part}"]`).forEach(e => e.classList.add('focus'));
  }

  window.PPXray = {
    render, focus, items,
    anchors: (data) => Object.keys(shape(data || {}).anchor),   // every part the figure can put a wound on (gate test)
    skinIds: () => G.order.slice(),
    drawn: ['adult_m', 'adult_f', 'teen_m', 'teen_f', 'child_m', 'child_f'],
  };
})();
