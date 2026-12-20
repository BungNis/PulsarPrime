/* PLANET P5 · layers `ground` (regional 2D map of a body) and `ground_local` (one hex, ~30 x 20 km) + the shared planet "look" (G.planetLook).
   Ported from the approved sample docs/misc/design/planet3d_sample_2026-12-18 (template_planet.html: surface colours / per-form variant; ground2d.js: painted regional + local 2D maps,
   haloed labels, site / zone / travel cards). The random generation of the sample is gone: every number comes from the server (screen layers `planet` and `ground`, docs/plans/planet/P4_payload.md).
   The hex field is painted smoothly (bilinear relief + warped hex lookup + grain), so the map is not made of hexagons. Hazard zones are FIXED hatched areas (no storms).
   Roads only appear when zoomed in, minor tracks deeper. The travel panel (P6) plans a route with the server's layer `route` (planning only: it never moves anyone or writes anything).
   Panels follow the theme (blue accents); site / faction colours inside the map are map data. Thai text: no letter-spacing. */
(function () {
  'use strict';
  const G = window.PPMapGen;
  if (!G) return;
  const esc = G.esc;

  // ---------------------------------------------------------------- strings
  const TX = {
    th: {
      globe: 'ลูกโลก', globe_b: 'กลับลูกโลก', region_map: 'แผนที่ภูมิภาค', local_map: 'แผนที่ท้องถิ่น', back_region: 'กลับแผนที่ภูมิภาค', borders: 'เขตแดน', deposits: 'แหล่งแร่', roads: 'ถนน',
      travel: 'การเดินทาง', vehicle: 'พาหนะ', route: 'วางเส้นทาง', clear: 'ล้าง', go: 'เดินทาง', plan_only: 'เป็นการวางแผนเท่านั้น ไม่ได้ย้ายตัวละคร — การเดินทางจริงเกิดผ่านเรื่องเล่า', p6_local: 'วางเส้นทางได้ที่แผนที่ภูมิภาค (กด “กลับแผนที่ภูมิภาค”)', t_from: 'จาก', t_to: 'ถึง', t_none: 'ยังไม่เลือก', pick_a: 'คลิกจุดบนแผนที่เป็นต้นทาง (เมือง/ฐาน หรือพื้นที่ใดก็ได้)', pick_b: 'คลิกอีกจุดเป็นปลายทาง', calc: 'กำลังคำนวณ…', t_dist: 'ระยะทาง', t_time: 'เวลา', t_road: 'ใช้ถนน', t_cross: 'ข้ามแม่น้ำ', t_haz: 'เขตอันตรายที่ผ่าน', t_bridge: 'สะพาน', t_ford: 'ต้องข้ามเอง', no_veh: 'ดาวนี้ไม่มีพาหนะที่ใช้ได้', t_days_walk: 'เดินวันละ ~10 ชม.', t_cell: 'พื้นที่', hr: 'ชม.', day: 'วัน', min: 'นาที', route_fail: 'คำนวณเส้นทางไม่ได้', leg_route: 'เส้นทางที่วางไว้', fold: 'พับ/กาง',
      foot: 'เดินเท้า', animal: 'สัตว์พาหนะ', car: 'รถ', flyer: 'ยานบินในบรรยากาศ', boat: 'เรือ', rover: 'รถสำรวจ', hopper: 'ยานกระโดด',
      region: 'เขต', terrain: 'ภูมิประเทศ', people: 'คน', none_live: 'ไม่มีคนอยู่ประจำ', hazard: 'เขตอันตราย', res: 'แหล่งแร่', sits: 'เหตุการณ์ในเขตนี้', things: 'สิ่งที่อยู่ในเขตนี้',
      territory: 'ดินแดน', faction: 'ฝ่าย', rank: 'ขนาด', open_local: 'ลงแผนที่ท้องถิ่น', close: 'ปิด', hint_hex: 'คลิกเพื่อลงแผนที่ท้องถิ่น', zoom_hex: 'ซูมเข้าให้ใกล้ แล้วคลิกพื้นที่เพื่อลงแผนที่ท้องถิ่น',
      help_reg: 'ลากเลื่อน · ล้อเมาส์ซูม · ถนนโผล่เมื่อซูมเข้า · คลิกจุด/เขตเพื่อดูการ์ด', help_loc: 'ลากเลื่อน · ล้อเมาส์ซูม · ถนนและทางเท้าเห็นเสมอ',
      km: 'กม.', m: 'ม.', unknown: 'ไม่ทราบ', masked: 'ถูกปิดบัง', pc: 'คุณอยู่ที่นี่', hex_of: 'พื้นที่ในเขต', temp: 'อุณหภูมิ', moist: 'ความชื้น', elev: 'ความสูง', river: 'แม่น้ำ',
      has_river: 'มีแม่น้ำไหลผ่าน', no_river: 'ไม่มี', win: 'กรอบ', sub_note: 'ภาพพื้นผิวขยายจากข้อมูล 10 กม./ช่อง', lat: 'ละติจูด', lon: 'ลองจิจูด', leg_site: 'เมือง/ฐาน', leg_haz: 'เขตอันตราย (ลายแดง, อยู่กับที่)', leg_river: 'แม่น้ำ',
      leg_road: 'ถนน (ซูมเข้า)', leg_track: 'ทาง', leg_roof: 'หลังคา', leg_field: 'ที่นา', leg_dep: 'แหล่งแร่', failed: 'เปิดแผนที่ไม่ได้',
      temp_w: ['เยือกแข็ง', 'หนาว', 'อบอุ่น', 'ร้อน', 'ร้อนจัด'], moist_w: ['แห้งแล้ง', 'แห้ง', 'ปานกลาง', 'ชื้น', 'ชุ่มฉ่ำ']
    },
    en: {
      globe: 'Globe', globe_b: 'Back to globe', region_map: 'Regional map', local_map: 'Local map', back_region: 'Back to regional map', borders: 'Borders', deposits: 'Deposits', roads: 'Roads',
      travel: 'Travel', vehicle: 'Vehicle', route: 'Plan route', clear: 'Clear', go: 'Travel', plan_only: 'Planning only: nobody moves - the real journey happens through the story', p6_local: 'Plan routes on the regional map (use "Back to regional map")', t_from: 'From', t_to: 'To', t_none: 'not chosen', pick_a: 'Click a point on the map as the start (a town / base, or any area)', pick_b: 'Click another point as the destination', calc: 'Calculating...', t_dist: 'Distance', t_time: 'Time', t_road: 'On roads', t_cross: 'River crossings', t_haz: 'Hazard zones passed', t_bridge: 'bridge', t_ford: 'cross on your own', no_veh: 'No vehicle can be used on this world', t_days_walk: 'about 10 h of travel a day', t_cell: 'Area', hr: 'h', day: 'd', min: 'min', route_fail: 'No route could be found', leg_route: 'Planned route', fold: 'Fold / open',
      foot: 'On foot', animal: 'Riding animal', car: 'Car', flyer: 'Atmospheric flyer', boat: 'Boat', rover: 'Rover', hopper: 'Hopper',
      region: 'Region', terrain: 'Terrain', people: 'People', none_live: 'Nobody lives here permanently', hazard: 'Hazard zone', res: 'Deposits', sits: 'Happening in this region', things: 'In this region',
      territory: 'Territory', faction: 'Faction', rank: 'Size', open_local: 'Open the local map', close: 'Close', hint_hex: 'Click to open the local map', zoom_hex: 'Zoom in, then click an area to open its local map',
      help_reg: 'Drag to pan · wheel to zoom · roads appear when zoomed in · click a point / region for its card', help_loc: 'Drag to pan · wheel to zoom · roads and footpaths always shown',
      km: 'km', m: 'm', unknown: 'unknown', masked: 'hidden', pc: 'You are here', hex_of: 'Area in region', temp: 'Temperature', moist: 'Moisture', elev: 'Height', river: 'River',
      has_river: 'A river runs through', no_river: 'none', win: 'Window', sub_note: 'Ground drawn from 10 km cells, enlarged', lat: 'Latitude', lon: 'Longitude', leg_site: 'Town / base', leg_haz: 'Hazard zone (red hatch, fixed)', leg_river: 'River',
      leg_road: 'Road (zoomed in)', leg_track: 'Track', leg_roof: 'Roofs', leg_field: 'Fields', leg_dep: 'Deposit', failed: 'The map did not open',
      temp_w: ['Frozen', 'Cold', 'Mild', 'Hot', 'Scorching'], moist_w: ['Arid', 'Dry', 'Moderate', 'Humid', 'Drenched']
    }
  };
  const tx = k => { const L = TX[(window.I18N && I18N.lang) || 'th'] || TX.th; return L[k] != null ? L[k] : TX.th[k] != null ? TX.th[k] : k; };

  // ---------------------------------------------------------------- the look (colours per ground kind + per-body variant) - shared with planet3d.js
  const BIOME = {
    deep: ['#0a2452', 'ทะเลลึก'], sea: ['#15508e', 'ทะเล'], shelf: ['#2a78b0', 'ไหล่ทวีปน้ำตื้น'], trench: ['#061636', 'ร่องลึกก้นสมุทร'],
    beach: ['#d4c48c', 'ชายฝั่ง'], grass: ['#5c8c3c', 'ทุ่งหญ้า'], forest: ['#2e5a2a', 'ป่า'], jungle: ['#1d4a1c', 'ป่าดิบชื้น'], steppe: ['#a49c5c', 'ทุ่งแห้ง'],
    desert: ['#d0a464', 'ทะเลทราย'], tundra: ['#8a9282', 'ทุนดรา'], mountain: ['#7a6e5e', 'เทือกเขา'], snow: ['#eef2f8', 'ยอดหิมะ'], ice: ['#e4ecf6', 'แผ่นน้ำแข็ง'],
    scorch: ['#c8743a', 'ด้านกลางวันร้อนจัด'], dune: ['#d8a258', 'ทะเลทรายด้านกลางวัน'], twilight: ['#6a8a48', 'แถบสนธยา'], frost: ['#7e8ea6', 'ด้านกลางคืน'], glacier: ['#c8d6ea', 'ธารน้ำแข็งด้านมืด'],
    basalt: ['#3a3434', 'ที่ราบหินบะซอลต์'], highland: ['#8a5a3e', 'ที่สูงสนิมแดง'], canyon: ['#241c1a', 'หุบเหวลึก'], polar: ['#a89c94', 'แอ่งขั้ว (เย็นกว่า)'],
    island: ['#4a7a44', 'หมู่เกาะ'], reef: ['#3aa0a8', 'แนวปะการังหิน'],
    mare: ['#4a4644', 'ที่ราบมืด'], lunarhigh: ['#a49c94', 'ที่สูงสว่าง'], crater: ['#6a645e', 'หลุมอุกกาบาต'],
    iceplain: ['#dce8f2', 'ที่ราบน้ำแข็ง'], lineae: ['#b88a6a', 'รอยแยกเปลือก'], chaos: ['#c4b4a4', 'เขตน้ำแข็งแตกระเกะระกะ'], vent: ['#9cc4dc', 'เขตน้ำพุร้อนขั้วใต้'],
    basin: ['#5a5048', 'แอ่งอุกกาบาตยักษ์'], rift: ['#2a2220', 'หุบรอยแยกเปลือกดาว'], volcanic: ['#2c2422', 'ทุ่งภูเขาไฟ'], cryo: ['#b8d8e8', 'ภูเขาไฟน้ำแข็ง'], salt: ['#e8e2d4', 'ที่ราบเกลือ'],
    melt: ['#d06a2a', 'แอ่งหินหลอมด้านกลางวัน'], nightfrost: ['#9aa8c0', 'น้ำแข็งด้านกลางคืน'], regolith: ['#5a524c', 'ฝุ่นหิน'], metal: ['#8a96a8', 'สายแร่โลหะ'], rockpit: ['#3e3a36', 'หลุมเหมือง/หลุมชน']
  };
  const VEG = new Set(['grass', 'forest', 'jungle', 'steppe', 'twilight', 'island']);
  const ICY = new Set(['ice', 'snow', 'glacier', 'iceplain', 'chaos', 'vent', 'nightfrost', 'polar', 'cryo']);
  const VEGHUE = { green: 0, teal: 0.1, purple: 0.45, red: -0.27, gold: -0.12 };
  const SEA_FALLBACK = new Set(['deep', 'sea', 'shelf', 'trench']);
  const clamp = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
  const hexRGB = c => { const n = parseInt(c.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
  const mix = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  function rgb2hsl(r, g, b) {
    r /= 255; g /= 255; b /= 255; const mx = Math.max(r, g, b), mn = Math.min(r, g, b); let h = 0, s = 0; const l = (mx + mn) / 2;
    if (mx !== mn) { const d = mx - mn; s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn); h = mx === r ? (g - b) / d + (g < b ? 6 : 0) : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; h /= 6; }
    return [h, s, l];
  }
  function hsl2rgb(h, s, l) {
    if (s === 0) return [l * 255, l * 255, l * 255];
    const f = (p, q, t) => { t = ((t % 1) + 1) % 1; return t < 1 / 6 ? p + (q - p) * 6 * t : t < 1 / 2 ? q : t < 2 / 3 ? p + (q - p) * (2 / 3 - t) * 6 : p; };
    const q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
    return [f(p, q, h + 1 / 3) * 255, f(p, q, h) * 255, f(p, q, h - 1 / 3) * 255];
  }
  function hueShift(c, dh, ds, dl) { const o = rgb2hsl(c[0], c[1], c[2]); return hsl2rgb(((o[0] + dh) % 1 + 1) % 1, clamp(o[1] * ds), clamp(o[2] * dl)); }
  function biomeColor(V, methane, bb) {
    const def = BIOME[bb] || ['#808080', bb];
    const c = hexRGB(def[0]);
    if (SEA_FALLBACK.has(bb)) return hueShift(methane ? mix(c, [74, 52, 22], 0.6) : c, V.hue * 0.4, 1, 0.92 + (V.light - 1) * 0.3);
    if (VEG.has(bb)) return hueShift(c, V.hue + (VEGHUE[V.veg] || 0), 1.05, V.light);
    if (bb === 'lineae') return hexRGB(V.linCol || '#b88a6a');
    if (bb === 'melt') return hueShift(c, V.hue * 0.5, 1.1, 1);
    if (ICY.has(bb)) { const t = ({ white: [244, 248, 255], blue: [140, 185, 255], tan: [214, 184, 146], pink: [240, 186, 196], grey: [160, 166, 178] })[V.ice] || [244, 248, 255]; return mix(c, t, 0.45); }
    const T = ({ rust: [0, 1, 1], grey: [0, 0.35, 1], sulfur: [0.09, 1.25, 1.15], pale: [0.02, 0.5, 1.3], dark: [0, 0.7, 0.62] })[V.rock] || [0, 1, 1];
    return hueShift(c, V.hue + T[0], T[1], V.light * T[2]);
  }
  const bTh = k => (BIOME[k] ? BIOME[k][1] : k);
  const TIERK = { public: 'pub', pub: 'pub', corporate: 'corp', corp: 'corp', government: 'gov', gov: 'gov', military: 'mil', mil: 'mil', underground: 'under', under: 'under' };
  const tierOf = s => { const t = (s.tiers || [])[0]; return TIERK[t] || 'pub'; };
  const TIERTH = { pub: 'พลเรือน', corp: 'บริษัท', gov: 'รัฐบาล', mil: 'ทหาร', under: 'ใต้ดิน' };
  const TIERCOL = { pub: '#e8f0ff', corp: '#ffd84d', gov: '#d3a6ff', mil: '#ff6b5b', under: '#5fe0b0' };
  const SITE_TH = { capital: 'เมืองหลวง', city: 'เมือง', town: 'เมืองเล็ก', outpost: 'ฐานบุกเบิก', native: 'นครชาวพื้นเมือง', village: 'หมู่บ้านชาวพื้นเมือง', dome: 'เมืองโดม', undercity: 'เมืองใต้ดิน', iceCity: 'เมืองใต้น้ำแข็ง',
    floating: 'เมืองลอยน้ำ', seafloor: 'โดมก้นทะเล', spin: 'ถ้ำหมุนในตัวหิน', spaceport: 'ท่าอวกาศ', dock: 'ท่าจอดผิว', elevator: 'ลิฟต์อวกาศ', farm: 'ฟาร์ม', greenhouse: 'เรือนกระจก', mine: 'เหมือง', factory: 'เขตโรงงาน',
    solar: 'ทุ่งแผงพลังงาน', rig: 'แท่นขุดกลางทะเล', drill: 'ปล่องเจาะทะลุน้ำแข็ง', massdriver: 'รางยิงสินค้า', claim: 'แปลงสัมปทาน', icemine: 'เหมืองน้ำแข็ง', research: 'สถานีวิจัย', observ: 'หอดูดาว', prison: 'เรือนจำ',
    reserve: 'เขตสงวนชาวพื้นเมือง', milbase: 'ฐานทัพ', defense: 'ปืนป้องกันวงโคจร', listening: 'สถานีดักฟัง', secretbase: 'ฐานลับ', stateproj: 'โครงการรัฐ', blackmkt: 'ตลาดมืด', den: 'รังโจร', smuggle: 'ลานลักลอบ', stash: 'คลังของเถื่อน',
    ruins: 'ซากอารยธรรมเก่า', crash: 'ซากยานตก', cave: 'ระบบถ้ำ' };
  const POP = { capital: 'หลายล้านคน', city: 'หลายแสนคน', native: 'หลายแสน (ชาวพื้นเมือง)', town: 'หลายหมื่นคน', dome: 'หลายหมื่นคน', undercity: 'หลายหมื่นคน', iceCity: 'หลายหมื่นคน', floating: 'หลายหมื่นคน', seafloor: 'หลายพันคน', spin: 'หลายพันคน', village: 'หลายพัน (ชาวพื้นเมือง)', outpost: 'หลายร้อยคน' };
  const POPRANK = ['capital', 'city', 'native', 'town', 'dome', 'undercity', 'iceCity', 'floating', 'seafloor', 'spin', 'village', 'outpost'];
  const URBAN = new Set(POPRANK);
  const GL = { fe: 'Fe', rare: 'RE', pgm: 'Au', rad: '\u2622', si: 'Si', water: 'H\u2082O', he3: 'He\u00b3', hc: 'CH\u2084', d2: 'D\u2082', bio: '\u2740', gene: 'DNA', exo: '\u2726' };
  const GC = { fe: '#b8c4d8', rare: '#e8a0ff', pgm: '#ffe066', rad: '#9dff6a', si: '#d8c8a0', water: '#6fd0ff', he3: '#7fffe8', hc: '#ffb066', d2: '#8ab0ff', bio: '#78e070', gene: '#7ff0b8', exo: '#ff6ae0' };
  const VEHS = ['foot', 'animal', 'car', 'flyer', 'boat', 'rover', 'hopper'];

  // ---------------------------------------------------------------- noise (periodic in x so the globe has no seam)
  function h2(i, j, s) { let h = Math.imul(i, 374761393) + Math.imul(j, 668265263) + Math.imul(s | 0, 1274126177) | 0; h = Math.imul(h ^ (h >>> 13), 1274126177); h ^= h >>> 16; return (h >>> 0) / 4294967296; }
  function noiseP(cols, fq, seed) {
    const P = Math.max(2, Math.round(cols * fq)), f = P / cols;
    return (gx, gy) => {
      const x = gx * f, y = gy * f, xi = Math.floor(x), yi = Math.floor(y); let fx = x - xi, fy = y - yi; fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy);
      const x0 = ((xi % P) + P) % P, x1 = (x0 + 1) % P;
      const a = h2(x0, yi, seed), b = h2(x1, yi, seed), c = h2(x0, yi + 1, seed), d = h2(x1, yi + 1, seed);
      return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy;
    };
  }
  function vn2(x, y, s) { const xi = Math.floor(x), yi = Math.floor(y); let fx = x - xi, fy = y - yi; fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy); const a = h2(xi, yi, s), b = h2(xi + 1, yi, s), c = h2(xi, yi + 1, s), d = h2(xi + 1, yi + 1, s); return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy; }
  const hashStr = t => { let h = 2166136261; for (const c of String(t)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };

  // ---------------------------------------------------------------- decode the payload grid (zlib+base64)
  async function inflate(b64, Ctor) {
    const bin = atob(b64); const u8 = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    const ds = new DecompressionStream('deflate');
    const buf = await new Response(new Blob([u8]).stream().pipeThrough(ds)).arrayBuffer();
    return new Ctor(buf);
  }
  async function decodePlanet(d) {
    if (d._dec) return d._dec;
    d._dec = (async () => {
      const g = d.grid, rows = g.rows, cols = g.cols;
      const [elev, bio, reg] = await Promise.all([inflate(g.elev, Uint8Array), inflate(g.bio, Uint8Array), inflate(g.reg, Uint16Array)]);
      const V = d.planet.variant || {}, methane = /มีเทน/.test(JSON.stringify(d.planet.climate || ''));
      const lut = g.labels.map((l, i) => biomeColor(V, methane, l)), sea = g.labels.map((l, i) => !!(g.label_sea && g.label_sea[i]));
      return { rows, cols, elev, bio, reg, lut, sea, V, methane, seaLevel: g.sea_level != null ? g.sea_level : 0.5, labels: g.labels };
    })();
    return d._dec;
  }
  function b64bytes(s) { const bin = atob(s); const u8 = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i); return u8; }

  // ---------------------------------------------------------------- painting the hex field smoothly: terrain canvas (+ region id per pixel)
  // v = {x0,y0,x1,y1} in grid coords (x = col + .5 + .5*(row&1), y = row + .5); o.fine = extra detail octave (grain / relief) for zoomed views
  function paintField(D, v, Wp, Hp, o) {
    o = o || {};
    const { rows, cols, elev, bio, reg, lut, sea } = D;
    const dx = (v.x1 - v.x0) / Wp, dy = (v.y1 - v.y0) / Hp, pxc = Math.max(dx, dy);       // cells per pixel
    const UL = new Uint8Array(4), UW = new Float32Array(4), CI = new Int32Array(4), CW = new Float32Array(4), CR = new Float32Array(Wp * Hp * 3), seaA = new Uint8Array(Wp * Hp), hgt = new Float32Array(Wp * Hp), lab = new Uint8Array(Wp * Hp), regA = o.reg ? new Uint16Array(Wp * Hp) : null;
    const nwx = noiseP(cols, 0.55, 11), nwy = noiseP(cols, 0.55, 12), nw2x = noiseP(cols, 1.9, 13), nw2y = noiseP(cols, 1.9, 14);
    const fd1 = 1 / (8 * pxc), HO = [[0.9, noiseP(cols, 0.9, 15)], [2.5, noiseP(cols, 2.5, 16)]];       // relief octaves: slope stays about the same at every octave (amp ~ 0.04 / freq)
    if (fd1 > 3) { HO.push([Math.min(fd1, 60), noiseP(cols, Math.min(fd1, 60), 17)]); HO.push([Math.min(fd1 * 2.4, 140), noiseP(cols, Math.min(fd1 * 2.4, 140), 20)]); }
    const wrapC = c => ((c % cols) + cols) % cols;
    for (let py = 0; py < Hp; py++) {
      const gy = v.y0 + (py + 0.5) * dy;
      for (let px = 0; px < Wp; px++) {
        const gx = v.x0 + (px + 0.5) * dx, i = py * Wp + px;
        const wx = gx + (nwx(gx, gy) - 0.5) * 1.1 + (nw2x(gx, gy) - 0.5) * 0.7, wy = gy + (nwy(gx, gy) - 0.5) * 1.1 + (nw2y(gx, gy) - 0.5) * 0.7;
        // smooth labels: bilinear weights of the 4 cells around the warped point (hex grid stays internal), sharpened, argmax decides label/region
        const lfx = wx - 0.75, lfy = wy - 0.5, lx0 = Math.floor(lfx), ly0 = Math.floor(lfy), ltx = lfx - lx0, lty = lfy - ly0;
        const lya = ly0 < 0 ? 0 : ly0 >= rows ? rows - 1 : ly0, lyb = ly0 + 1 < 0 ? 0 : ly0 + 1 >= rows ? rows - 1 : ly0 + 1, lxa = wrapC(lx0), lxb = wrapC(lx0 + 1);
        CI[0] = lya * cols + lxa; CI[1] = lya * cols + lxb; CI[2] = lyb * cols + lxa; CI[3] = lyb * cols + lxb;
        CW[0] = (1 - ltx) * (1 - lty); CW[1] = ltx * (1 - lty); CW[2] = (1 - ltx) * lty; CW[3] = ltx * lty;
        // relief: bilinear of the cell elevations (the half-row offset is averaged out)
        let fx = gx - 0.75, fy = gy - 0.5; let x0 = Math.floor(fx), y0 = Math.floor(fy); const tx_ = fx - x0, ty_ = fy - y0;
        let ya = y0 < 0 ? 0 : y0 >= rows ? rows - 1 : y0, yb = y0 + 1 < 0 ? 0 : y0 + 1 >= rows ? rows - 1 : y0 + 1; const xa = wrapC(x0), xb = wrapC(x0 + 1);
        const e = ((elev[ya * cols + xa] * (1 - tx_) + elev[ya * cols + xb] * tx_) * (1 - ty_) + (elev[yb * cols + xa] * (1 - tx_) + elev[yb * cols + xb] * tx_) * ty_) / 255;
        let h = e; for (let q = 0; q < HO.length; q++) h += (HO[q][1](gx, gy) - 0.5) * 0.04 / HO[q][0];
        hgt[i] = h;
        let bw = -1, bi = 0, nu = 0, wS = 0, wL = 0;
        for (let q = 0; q < 4; q++) { const l = bio[CI[q]]; if (CW[q] > bw) { bw = CW[q]; bi = CI[q]; } let u = 0; for (; u < nu; u++) if (UL[u] === l) break; if (u === nu) { UL[nu++] = l; UW[u] = 0; } if (sea[l]) wS += CW[q]; else wL += CW[q]; }
        const isS = wS < 1e-6 ? false : wL < 1e-6 ? true : h < D.seaLevel;
        let tot = 0, cr = 0, cg = 0, cb = 0, kb = -1, kl = bio[bi];
        for (let u = 0; u < nu; u++) {
          const l = UL[u]; if (sea[l] !== isS) continue; const M = memOf(D, l);
          const w = (M[CI[0]] * (1 - ltx) + M[CI[1]] * ltx) * (1 - lty) + (M[CI[2]] * (1 - ltx) + M[CI[3]] * ltx) * lty, w3 = w * w * w; const cc = lut[l];
          tot += w3; cr += cc[0] * w3; cg += cc[1] * w3; cb += cc[2] * w3; if (w > kb) { kb = w; kl = l; }
        }
        if (tot < 1e-12) { const cc = lut[bio[bi]]; cr = cc[0]; cg = cc[1]; cb = cc[2]; tot = 1; kl = bio[bi]; }
        lab[i] = kl; seaA[i] = isS ? 1 : 0; if (regA) regA[i] = reg[bi];
        CR[i * 3] = cr / tot; CR[i * 3 + 1] = cg / tot; CR[i * 3 + 2] = cb / tot;
      }
    }
    const c = document.createElement('canvas'); c.width = Wp; c.height = Hp; const x = c.getContext('2d'); const im = x.createImageData(Wp, Hp); const dd = im.data;
    const grain = noiseP(cols, Math.min(60, 1 / (7 * pxc)), 18), grain2 = noiseP(cols, Math.min(160, 1 / (3 * pxc)), 19);
    const sea0 = D.seaLevel, dark = [4, 16, 42];
    for (let py = 0; py < Hp; py++) {
      const gy = v.y0 + (py + 0.5) * dy;
      for (let px = 0; px < Wp; px++) {
        const i = py * Wp + px, gx = v.x0 + (px + 0.5) * dx;
        const isSea = seaA[i] === 1;
        const hl = hgt[py * Wp + (px > 0 ? px - 1 : px)], hr = hgt[py * Wp + (px < Wp - 1 ? px + 1 : px)], hu = hgt[(py > 0 ? py - 1 : py) * Wp + px], hd = hgt[(py < Hp - 1 ? py + 1 : py) * Wp + px];
        const slope = ((hl - hr) * 0.75 + (hu - hd) * 0.55) / (2 * pxc);       // light from the north-west
        let sh = clamp(1 + slope * (isSea ? 0.5 : 2.2), 0.62, 1.38);
        const n = (grain(gx, gy) - 0.5) * 0.13 + (grain2(gx, gy) - 0.5) * 0.05;
        const k2 = sh + n;
        let R = CR[i * 3] * k2, Gc = CR[i * 3 + 1] * k2, B = CR[i * 3 + 2] * k2;
        if (isSea) { const t = clamp((sea0 - hgt[i]) * 1.4, 0, 0.5); R += (dark[0] - R) * t; Gc += (dark[1] - Gc) * t; B += (dark[2] - B) * t; }
        const o4 = i * 4; dd[o4] = R < 0 ? 0 : R > 255 ? 255 : R; dd[o4 + 1] = Gc < 0 ? 0 : Gc > 255 ? 255 : Gc; dd[o4 + 2] = B < 0 ? 0 : B > 255 ? 255 : B; dd[o4 + 3] = 255;
      }
    }
    x.putImageData(im, 0, 0);
    return { canvas: c, reg: regA, W: Wp, H: Hp };
  }

  // soft membership of one biome label over the hex grid (blurred one-hot, cached): lets boundaries curve instead of stepping
  function memOf(D, l) {
    const m = D.mem || (D.mem = {}); if (m[l]) return m[l];
    const { rows, cols, bio } = D, F = new Float32Array(rows * cols), T = new Float32Array(rows * cols);
    for (let i = 0; i < F.length; i++) F[i] = bio[i] === l ? 1 : 0;
    for (let pass = 0; pass < 2; pass++) {
      for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) T[r * cols + c] = (F[r * cols + (c + cols - 1) % cols] + F[r * cols + c] * 2 + F[r * cols + (c + 1) % cols]) * 0.25;
      for (let r = 0; r < rows; r++) { const ra = r > 0 ? r - 1 : 0, rb = r < rows - 1 ? r + 1 : r; for (let c = 0; c < cols; c++) F[r * cols + c] = (T[ra * cols + c] + T[r * cols + c] * 2 + T[rb * cols + c]) * 0.25; }
    }
    return (m[l] = F);
  }
  // marching squares on a Float32 field -> flat segment list in field coords (i, j)
  const MS = [null, [[3, 0]], [[0, 1]], [[3, 1]], [[1, 2]], [[3, 0], [1, 2]], [[0, 2]], [[3, 2]], [[2, 3]], [[0, 2]], [[0, 1], [2, 3]], [[1, 2]], [[1, 3]], [[0, 1]], [[0, 3]], null];
  function marching(F, w, h, thr, out, tf) {
    const edge = (e, i, j, a, b, c, d) => {
      const iv = (p, q) => { const dn = q - p; return Math.abs(dn) < 1e-9 ? 0.5 : (thr - p) / dn; };
      if (e === 0) return [i + iv(a, b), j]; if (e === 1) return [i + 1, j + iv(b, c)]; if (e === 2) return [i + iv(d, c), j + 1]; return [i, j + iv(a, d)];
    };
    for (let j = 0; j < h - 1; j++) for (let i = 0; i < w - 1; i++) {
      const a = F[j * w + i], b = F[j * w + i + 1], c = F[(j + 1) * w + i + 1], d = F[(j + 1) * w + i];
      const idx = (a >= thr ? 1 : 0) | (b >= thr ? 2 : 0) | (c >= thr ? 4 : 0) | (d >= thr ? 8 : 0); const cs = MS[idx]; if (!cs) continue;
      for (const [e1, e2] of cs) { const p = edge(e1, i, j, a, b, c, d), q = edge(e2, i, j, a, b, c, d); out.push(tf ? tf(p[0], p[1]) : p[0], tf ? tf(p[0], p[1], 1) : p[1], tf ? tf(q[0], q[1]) : q[0], tf ? tf(q[0], q[1], 1) : q[1]); }
    }
  }
  function blurF(F, w, h, r) {                 // two box passes
    const T = new Float32Array(w * h);
    for (let pass = 0; pass < 2; pass++) {
      for (let j = 0; j < h; j++) { let s = 0, n = 0; const o = j * w; for (let i = -r; i <= r; i++) if (i >= 0 && i < w) { s += F[o + i]; n++; } for (let i = 0; i < w; i++) { T[o + i] = s / n; const a = i - r, b = i + r + 1; if (a >= 0) { s -= F[o + a]; n--; } if (b < w) { s += F[o + b]; n++; } } }
      for (let i = 0; i < w; i++) { let s = 0, n = 0; for (let j = -r; j <= r; j++) if (j >= 0 && j < h) { s += T[j * w + i]; n++; } for (let j = 0; j < h; j++) { F[j * w + i] = s / n; const a = j - r, b = j + r + 1; if (a >= 0) { s -= T[a * w + i]; n--; } if (b < h) { s += T[b * w + i]; n++; } } }
    }
  }
  // territory tint canvas + smooth border segments (grid coords) from the region id per pixel
  function buildTerritory(d, base) {
    const { W, H, reg } = base, cols = d.grid.cols, rows = d.grid.rows; const terr = d.territory || [];
    const regFac = new Int16Array(d.regions.length).fill(-1); terr.forEach((t, k) => t.regions.forEach(ri => { if (ri < regFac.length) regFac[ri] = k; }));
    const c = document.createElement('canvas'); c.width = W; c.height = H; const x = c.getContext('2d'); const im = x.createImageData(W, H); const dd = im.data;
    const alpha = new Float32Array(W * H), segs = [];
    const M = new Float32Array(W * H);
    terr.forEach((t, k) => {
      let any = false; for (let i = 0; i < W * H; i++) { const m = regFac[reg[i]] === k ? 1 : 0; M[i] = m; if (m) any = true; }
      if (!any) { segs.push([]); return; }
      blurF(M, W, H, 2);
      for (let i = 0; i < W * H; i++) { const a = clamp((M[i] - 0.35) / 0.3); const sm = a * a * (3 - 2 * a) * 0.30; if (sm > alpha[i]) { alpha[i] = sm; const o = i * 4; dd[o] = t.c[0]; dd[o + 1] = t.c[1]; dd[o + 2] = t.c[2]; dd[o + 3] = sm * 255; } }
      const sg = []; marching(M, W, H, 0.5, sg); const sx = cols / W, sy = rows / H;
      for (let i = 0; i < sg.length; i += 2) { sg[i] = (sg[i] + 0.5) * sx; sg[i + 1] = (sg[i + 1] + 0.5) * sy; }
      segs.push(sg);
    });
    x.putImageData(im, 0, 0);
    return { canvas: c, segs };
  }

  // keep the heavy painted base of the last bodies (the globe and the regional map share it)
  const BASE = [];
  function sigOf(d) { return d.id + '|' + (d.author ? 'a' : 'p') + '|' + d.grid.elev.length + '|' + d.grid.elev.slice(8, 40) + d.grid.reg.slice(8, 40) + '|' + d.regions.length; }
  async function baseOf(d) {
    const sig = sigOf(d); let hit = BASE.find(b => b.sig === sig);
    if (hit) return hit.base;
    const D = await decodePlanet(d);
    const Wp = Math.round(clamp(D.cols * 2.5, 1024, 1500)), Hp = Math.round(Wp * D.rows / D.cols);
    const t0 = performance.now();
    const base = paintField(D, { x0: 0, y0: 0, x1: D.cols, y1: D.rows }, Wp, Hp, { reg: true });
    base.D = D; base.paintMs = Math.round(performance.now() - t0);
    BASE.unshift({ sig, base }); if (BASE.length > 2) BASE.length = 2;
    return base;
  }
  async function loadPlanet(id) {
    const d = await G.fetchJson(G.api({ layer: 'planet', id, view: G.state.view === 'author' ? 'author' : '' }), 60000);
    if (!d || d.ok === false) return d;
    await decodePlanet(d); return d;
  }

  G.planetLook = { mkCards, BIOME, bTh, biomeColor, hexRGB, mix, clamp, decodePlanet, baseOf, loadPlanet, buildTerritory, noiseP, vn2, h2, hashStr, tierOf, TIERTH, TIERCOL, SITE_TH, POP, POPRANK, URBAN, GL, GC, TX, tx, paintField, marching, blurF, b64bytes };

  // ---------------------------------------------------------------- small shared UI helpers
  const fmtKm = k => (k < 1 ? Math.round(k * 1000) + ' ' + tx('m') : (k < 20 ? k.toFixed(1) : Math.round(k)) + ' ' + tx('km'));
  function haloText(g, s, x, y, color, font, align, halo) {
    g.font = font; g.textAlign = align || 'left'; g.textBaseline = 'middle'; g.lineJoin = 'round'; g.lineWidth = 3.4; g.strokeStyle = halo; g.strokeText(s, x, y); g.fillStyle = color; g.fillText(s, x, y);
  }
  function hatchPattern(g, color) {
    const c = document.createElement('canvas'); c.width = c.height = 10; const x = c.getContext('2d'); x.strokeStyle = color; x.lineWidth = 1.6; x.beginPath(); x.moveTo(-1, 11); x.lineTo(11, -1); x.moveTo(-1, 1); x.lineTo(1, -1); x.moveTo(9, 11); x.lineTo(11, 9); x.stroke();
    return g.createPattern(c, 'repeat');
  }
  const wordOf = (v, arr) => arr[Math.min(arr.length - 1, Math.floor(clamp(v, 0, 0.9999) * arr.length))];
  function scaleBar(g, st, P, kmPerWorld) {         // kmPerWorld = km in one world unit (a hex cell for the regional map, 1 for the local one)
    const kmPx = st.k / kmPerWorld; const nice = [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000];
    let L = nice[0]; for (const n of nice) { if (n * kmPx <= 150) L = n; }
    const w = L * kmPx, x = st.w - w - 18, y = st.h - 20;
    g.fillStyle = P.halo; g.fillRect(x - 8, y - 15, w + 16, 31);
    g.strokeStyle = P.strong; g.lineWidth = 2; g.beginPath(); g.moveTo(x, y - 3); g.lineTo(x, y + 3); g.moveTo(x, y); g.lineTo(x + w, y); g.moveTo(x + w, y - 3); g.lineTo(x + w, y + 3); g.stroke();
    g.fillStyle = P.strong; g.font = '12px ' + G.fontFamily(); g.textAlign = 'center'; g.textBaseline = 'alphabetic'; g.fillText(fmtKm(L), x + w / 2, y - 6);
  }
  function compass(g, st, P) {
    const x = 28, y = st.h - 34; g.strokeStyle = P.muted; g.fillStyle = P.muted; g.lineWidth = 1.4; g.beginPath(); g.arc(x, y, 14, 0, 7); g.stroke();
    g.beginPath(); g.moveTo(x, y - 11); g.lineTo(x - 4, y + 4); g.lineTo(x + 4, y + 4); g.closePath(); g.fill();
    g.font = '700 11px sans-serif'; g.textAlign = 'center'; g.textBaseline = 'alphabetic'; g.fillStyle = P.strong; g.fillText('N', x, y - 18);
  }
  function smoothPts(pts, step, jit, seed) {          // subdivide + deterministic sideways wobble (0 at both ends) + chaikin
    if (pts.length < 2) return pts.slice();
    let out = [pts[0]];
    for (let i = 0; i + 1 < pts.length; i++) {
      const a = pts[i], b = pts[i + 1], L = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(1, Math.round(L / step)), nx = -(b[1] - a[1]) / (L || 1), ny = (b[0] - a[0]) / (L || 1);
      for (let k = 1; k <= n; k++) { const u = k / n; let w = k < n ? (vn2(a[0] * 1.7 + u * L * 0.9 + seed, a[1] * 1.7 + seed * 2, seed) - 0.5) * 2 * jit * Math.min(step, L / 2) : 0; out.push([a[0] + (b[0] - a[0]) * u + nx * w, a[1] + (b[1] - a[1]) * u + ny * w]); }
    }
    for (let it = 0; it < 2; it++) { const q = [out[0]]; for (let i = 0; i + 1 < out.length; i++) { const a = out[i], b = out[i + 1]; q.push([a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25], [a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75]); } q.push(out[out.length - 1]); out = q; }
    return out;
  }
  function strokeSmooth(g, pts) { g.beginPath(); pts.forEach((p, i) => { if (i) g.lineTo(p[0], p[1]); else g.moveTo(p[0], p[1]); }); }
  function putL(lab, s, x, y, o) { lab.g.textAlign = 'left'; lab.g.textBaseline = 'alphabetic'; return lab.put(s, x, y, o); }
  function pcSite(d) {
    const hi = G.state.hereInfo, here = hi && (hi.here || hi.place || hi.id); if (!here || !d.sites) return null;
    return d.sites.find(s => s.place_id && (here === s.place_id || String(here).indexOf(s.place_id + '_') === 0)) || null;
  }
  function pcIcon(g, x, y, P) {
    g.save(); g.translate(x, y); g.fillStyle = P.you; g.strokeStyle = P.panel; g.lineWidth = 2; g.beginPath(); g.moveTo(0, -17); g.lineTo(9, 3); g.lineTo(0, -2); g.lineTo(-9, 3); g.closePath(); g.fill(); g.stroke(); g.restore();
  }

  // ---------------------------------------------------------------- DOM overlay (panels / cards) on the 2D stage - the classes are the shared .s3-* / .s4-* panels of mapgen.css
  function makeOverlay(host, topHtml) {
    const ov = document.createElement('div'); ov.className = 's3-overlay s5-ov'; host.appendChild(ov);
    host.classList.add('s5-host');
    ov.innerHTML = '<div class="s3-top s5-top">' + topHtml + '</div><aside class="s4-list s3-panel s5-travel"></aside><div class="s3-card s4-card s3-panel s5-card" hidden role="status" aria-live="polite"></div>' +
      '<div class="s4-tip s3-panel s5-tip" hidden role="tooltip"></div>';
    return { root: ov, card: ov.querySelector('.s5-card'), travel: ov.querySelector('.s5-travel'), tip: ov.querySelector('.s5-tip') };
  }
  function travelHtml(open) {                   // the local map: the planner lives on the regional map
    return '<div class="s3-ph"><b>' + esc(tx('travel')) + '</b><button type="button" class="s3-btn s3-sq" data-pg="fold" aria-expanded="' + open + '" aria-label="' + esc(tx('fold')) + '">' + (open ? '&minus;' : '+') + '</button></div>' +
      (open ? '<span class="s3-fine s5-p6">' + esc(tx('p6_local')) + '</span>' : '');
  }
  // time in Thai: minutes / hours / days (walking and riding count a travelling day as ~10 hours)
  function fmtTime(h, veh, dayH) {
    if (!(h > 0)) return '0 ' + tx('min');
    if (h < 1) return Math.max(1, Math.round(h * 60)) + ' ' + tx('min');
    if (dayH) { if (h < dayH) return h.toFixed(1) + ' ' + tx('hr'); const d = h / dayH; return d.toFixed(d < 10 ? 1 : 0) + ' ' + tx('day') + ' (' + tx('t_days_walk') + ')'; }
    if (h < 24) return h.toFixed(1) + ' ' + tx('hr');
    const d = Math.floor(h / 24); return d + ' ' + tx('day') + ' ' + Math.round(h - d * 24) + ' ' + tx('hr');
  }
  function bars(v) { return '<span class="s5-bar">' + '\u25ae'.repeat(v) + '<i>' + '\u25ae'.repeat(Math.max(0, 3 - v)) + '</i></span>'; }

  // ---------------------------------------------------------------- cards (shared by the globe and both 2D maps)
  function mkCards(d) {
    const regs = d.regions, terrList = d.territory || []; const nameBy = i => (regs[i] || {}).name || '';
    const facOfRegion = {}; terrList.forEach((t, k) => t.regions.forEach(ri => { facOfRegion[ri] = k; }));
    const closeB = () => '<button type="button" class="s3-btn s3-sq" data-pg="close" aria-label="' + esc(tx('close')) + '">&times;</button>';
    function siteCard(s) {
      const tier = tierOf(s), fac = typeof s.faction === 'number' && terrList[s.faction] ? terrList[s.faction].th : '';
      return '<b>' + esc(s.restricted ? tx('masked') : s.th) + '</b> ' + closeB() + '' +
        '<div class="s5-k">' + esc(s.icon || '') + ' ' + esc(SITE_TH[s.t] || s.t) + ' · <span class="k-' + tier + '">' + esc(TIERTH[tier]) + '</span></div>' +
        (POP[s.t] ? '<div>' + esc(tx('people')) + ': ' + esc(POP[s.t]) + '</div>' : '') + (fac ? '<div>' + esc(tx('faction')) + ': ' + esc(fac) + '</div>' : '') +
        (regs[s.region] ? '<div>' + esc(tx('region')) + ': ' + esc(nameBy(s.region)) + '</div>' : '') + (s.hook ? '<div class="s3-hint">' + esc(s.hook) + '</div>' : '') +
        '<div class="s3-acts"><button type="button" class="s3-go" data-pg="local" data-c="' + s.cell[0] + '" data-r="' + s.cell[1] + '">' + esc(tx('open_local')) + ' &rsaquo;</button></div>';
    }
    function regionCard(r, globe) {
      if (!r) return ''; const fk = facOfRegion[r.i]; const pops = POPRANK.filter(t => d.sites.some(s => s.region === r.i && s.t === t));
      const sits = d.situations.filter(q => q.region === r.i), things = d.sites.filter(s => s.region === r.i);
      return '<b>' + esc(r.name) + '</b> ' + closeB() + '' +
        '<div class="s5-k">' + esc(tx('terrain')) + ': ' + esc(r.mix.map(bTh).join(' · ')) + '</div><div>' + esc(tx('people')) + ': ' + esc(pops.length ? POP[pops[0]] : tx('none_live')) + '</div>' +
        (fk != null ? '<div>' + esc(tx('territory')) + ': ' + esc(terrList[fk].th) + '</div>' : '') +
        (r.hazard ? '<div class="s5-warn">\u26a0 ' + esc(r.hazard.th) + ' - ' + esc(r.hazard.why) + '</div>' : '') + (r.res && r.res.length ? '<div>\u25c6 ' + esc(tx('res')) + ': ' + esc(r.res.join(' · ')) + '</div>' : '') +
        sits.map(q => '<div class="s5-sit ' + esc(q.tone) + '"><b>' + esc(q.th) + '</b><br>' + esc(q.why) + (q.offer ? '<br><i>' + esc(q.offer) + '</i>' : '') + '</div>').join('') +
        (things.length ? '<div class="s5-k">' + esc(tx('things')) + '</div><ul>' + things.map(s => '<li class="k-' + tierOf(s) + '">' + esc(s.icon || '') + ' ' + esc(s.restricted ? tx('masked') : s.th) + '</li>').join('') + '</ul>' : '') +
        (globe ? '<div class="s3-acts"><button type="button" class="s3-go" data-pg="regional" data-i="' + r.i + '">' + esc(tx('region_map')) + ' &rsaquo;</button></div>' : '<div class="s3-fine">' + esc(tx('zoom_hex')) + '</div>');
    }
    function hazCard(h) { return '<b class="k-mil">\u26a0 ' + esc(h.th) + '</b> ' + closeB() + '<div class="s5-k">' + esc(nameBy(h.region)) + '</div><div class="s5-warn">' + esc(h.why) + '</div>'; }
    function depCard(dp) { return '<b style="color:' + (GC[dp.k] || 'inherit') + '">\u25c6 ' + esc(dp.th) + '</b> ' + closeB() + '<div class="s5-k">' + esc(nameBy(dp.region)) + '</div><div>' + bars(dp.v) + '</div>'; }
    return { siteCard, regionCard, hazCard, depCard, nameBy, closeB };
  }

  // ================================================================ regional 2D map (layer `ground`)
  G.register('ground', {
    async load(id) { const d = await loadPlanet(id); return d && d.ok !== false ? Object.assign({}, d, { name: d.name + ' \u00b7 ' + tx('region_map') }) : d; },
    make(stage, d, X) { return buildRegional(stage, d, X); }
  });

  function buildRegional(stage, d, X) {
    const cols = d.grid.cols, rows = d.grid.rows, ckm = d.grid.cell_km;
    const hosts = stage.host;
    let base = null, terr = null, det = null, detTimer = 0, alive = true, hoverHex = null, selected = null, fold = true, showBorders = true, showDeps = true;
    const rt = { on: false, a: null, b: null, veh: null, avail: null, vehs: null, res: null, busy: false, err: '', seq: 0 };
    const regs = d.regions, terrList = d.territory || [], C = mkCards(d);
    const pc = pcSite(d);
    const rivSm = (d.rivers || []).map((R, i) => Object.assign({}, R, { sm: smoothPts(R.pts, 0.7, 0.8, i * 13 + 1) })), roadSm = (d.roads || []).map((R, i) => Object.assign({}, R, { sm: smoothPts(R.pts, 0.7, 0.2, i * 7 + 2) }));
    const hasDeps = (d.deposits || []).length > 0;
    const posOf = (x, y) => [x, y];
    const topHtml = '<button type="button" class="s3-btn" data-pg="globe"><span aria-hidden="true">&lsaquo;</span> ' + esc(tx('globe_b')) + '</button>' +
      '<label class="s3-chk" data-pg-chk="borders"><input type="checkbox" checked data-pg="borders"> ' + esc(tx('borders')) + '</label>' + (hasDeps ? '<label class="s3-chk"><input type="checkbox" checked data-pg="deps"> ' + esc(tx('deposits')) + '</label>' : '');
    const ui = makeOverlay(hosts, topHtml);
    const viewQ = () => (G.state.view === 'author' ? 'author' : '');
    const vehTh = k => (rt.vehs && rt.vehs[k] && rt.vehs[k].th) || tx(k);
    const endTxt = e => e ? esc(e.label) : '<i>' + esc(tx('t_none')) + '</i>';
    function travelPanel() {
      let h = '<div class="s3-ph"><b>' + esc(tx('travel')) + '</b><button type="button" class="s3-btn s3-sq" data-pg="fold" aria-expanded="' + !fold + '" aria-label="' + esc(tx('fold')) + '">' + (fold ? '+' : '&minus;') + '</button></div>';
      if (fold) return h;
      const av = rt.avail || [];
      h += '<label class="s5-lab">' + esc(tx('vehicle')) + '<select class="s5-sel" data-pg="veh"' + (av.length ? '' : ' disabled') + '>' + av.map(v => '<option value="' + v + '"' + (v === rt.veh ? ' selected' : '') + '>' + esc(vehTh(v)) + '</option>').join('') + '</select></label>';
      if (rt.avail && !av.length) h += '<div class="s5-warn">' + esc(tx('no_veh')) + '</div>';
      h += '<div class="s5-ft"><span>' + esc(tx('t_from')) + '</span> <b>' + endTxt(rt.a) + '</b></div><div class="s5-ft"><span>' + esc(tx('t_to')) + '</span> <b>' + endTxt(rt.b) + '</b></div>';
      h += '<div class="s3-acts"><button type="button" class="s3-btn" data-pg="plan" aria-pressed="' + rt.on + '"' + (av.length ? '' : ' disabled') + '>' + esc(tx('route')) + '</button><button type="button" class="s3-btn" data-pg="clear"' + (rt.a || rt.b ? '' : ' disabled') + '>' + esc(tx('clear')) + '</button></div>';
      if (rt.on && !rt.a) h += '<span class="s3-fine s5-hint">' + esc(tx('pick_a')) + '</span>';
      else if (rt.on && !rt.b) h += '<span class="s3-fine s5-hint">' + esc(tx('pick_b')) + '</span>';
      if (rt.busy) h += '<span class="s3-fine">' + esc(tx('calc')) + '</span>';
      const r = rt.res;
      if (r && r.ok) {
        h += '<table class="s5-tb s5-rt"><tr><td>' + esc(tx('t_dist')) + '</td><td><b>' + r.km.toFixed(r.km < 20 ? 1 : 0).replace(/\B(?=(\d{3})+(?!\d))/g, ',') + ' ' + esc(tx('km')) + '</b></td></tr><tr><td>' + esc(tx('t_time')) + '</td><td><b>' + esc(fmtTime(r.hours, r.vehicle, rt.vehs && rt.vehs[r.vehicle] && rt.vehs[r.vehicle].day_h)) + '</b></td></tr>';
        if (r.via_roads_km > 1) h += '<tr><td>' + esc(tx('t_road')) + '</td><td>~' + Math.round(r.via_roads_km).toLocaleString('en') + ' ' + esc(tx('km')) + '</td></tr>';
        if ((r.crossings || []).length) { const br = r.crossings.filter(c => c.bridge).length, fd = r.crossings.length - br; h += '<tr><td>' + esc(tx('t_cross')) + '</td><td>' + r.crossings.length + ' (' + esc(tx('t_bridge')) + ' ' + br + (fd ? ' · ' + esc(tx('t_ford')) + ' ' + fd : '') + ')</td></tr>'; }
        if ((r.hazards || []).length) h += '<tr><td>' + esc(tx('t_haz')) + '</td><td>' + r.hazards.map(esc).join(' · ') + '</td></tr>';
        h += '</table>' + (r.warnings || []).map(w => '<div class="s5-warn">\u26a0 ' + esc(w) + '</div>').join('');
      } else if (r) h += '<div class="s5-warn">' + esc(r.why_th || tx('route_fail')) + '</div>';
      else if (rt.err) h += '<div class="s5-warn">' + esc(rt.err) + '</div>';
      return h + '<span class="s3-fine s5-p6">' + esc(tx('plan_only')) + '</span>';
    }
    function paintTravel() { ui.travel.innerHTML = travelPanel(); stage.canvas.style.cursor = rt.on ? 'crosshair' : ''; if (!fold && !rt.avail && !rt.loading) loadAvail(); }
    async function loadAvail() {
      rt.loading = true;
      try { const j = await G.fetchJson(G.api({ layer: 'route', id: d.id, lane: 'avail', view: viewQ() }), 30000); if (!alive) return; if (j && j.ok !== false) { rt.avail = j.avail || []; rt.vehs = j.vehicles || {}; rt.veh = rt.veh && rt.avail.includes(rt.veh) ? rt.veh : rt.avail[0] || null; } else { rt.avail = []; rt.err = tx('route_fail'); } }
      catch (e) { if (alive) { rt.avail = []; rt.err = tx('route_fail'); } }
      rt.loading = false; if (alive) paintTravel();
    }
    async function requestRoute() {
      if (!rt.a || !rt.b || !rt.veh) return; const my = ++rt.seq; rt.busy = true; rt.res = null; rt.err = ''; paintTravel(); stage.redraw();
      let j = null;
      try { j = await G.fetchJson(G.api({ layer: 'route', id: d.id, lane: rt.a.cell.join(',') + ';' + rt.b.cell.join(',') + ';' + rt.veh, view: viewQ() }), 30000); } catch (e) { j = null; }
      if (!alive || my !== rt.seq) return; rt.busy = false;
      if (j && j.ok) { rt.res = j; rt.sm = smoothPts(j.path, 0.7, 0, 5); } else if (j && j.why) { rt.res = j; rt.sm = null; } else { rt.res = null; rt.sm = null; rt.err = (j && j.error_code) || tx('route_fail'); }
      paintTravel(); stage.canvas.dataset.route = rt.res && rt.res.ok ? '1' : ''; if (rt.res && rt.res.ok) fitRoute(); else stage.redraw();
    }
    function fitRoute() {
      const P0 = rt.res.path; let x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9; P0.forEach(p => { x0 = Math.min(x0, p[0]); x1 = Math.max(x1, p[0]); y0 = Math.min(y0, p[1]); y1 = Math.max(y1, p[1]); });
      const bw = Math.max(3, x1 - x0), bh = Math.max(3, y1 - y0), k = 0.62 * Math.min(stage.w / bw, stage.h / bh), z = clamp(k / (stage.fitK || 1), 1, 40); focusAt((x0 + x1) / 2, (y0 + y1) / 2, z);
    }
    function pickAt(st, sx, sy, h) {
      let e = null;
      if (h && h.t === 'site') e = { cell: h.s.cell.slice(), label: h.s.restricted ? tx('masked') : h.s.th };
      else { const c = hexAt(st, sx, sy); if (c) { const ri = regIdxAt(c[0], c[1]), rg = regs[ri]; e = { cell: c, label: (rg ? rg.name + ' · ' : '') + tx('t_cell') + ' ' + c[0] + ',' + c[1] }; } }
      if (!e) return;
      if (rt.a && rt.b) { rt.a = null; rt.b = null; rt.res = null; rt.sm = null; rt.seq++; rt.busy = false; }
      if (!rt.a) rt.a = e; else rt.b = e;
      paintTravel(); stage.redraw(); if (rt.a && rt.b) requestRoute();
    }
    function drawRoute(g, st, P) {
      if (rt.res && rt.res.ok && rt.sm && rt.sm.length > 1) {
        const wrapN = rt.sm.some(p => p[0] < 0 || p[0] > cols) ? [-cols, 0, cols] : [0];
        g.save(); g.lineCap = 'round'; g.lineJoin = 'round';
        wrapN.forEach(s0 => { const pts = rt.sm.map(p => st.toScreen(p[0] + s0, p[1]));
          g.beginPath(); pts.forEach((p, i) => { if (i) g.lineTo(p[0], p[1]); else g.moveTo(p[0], p[1]); });
          g.setLineDash([]); g.strokeStyle = 'rgba(20,14,4,.9)'; g.lineWidth = 6.5; g.stroke(); g.setLineDash([11, 6]); g.strokeStyle = '#ffd24a'; g.lineWidth = 3.4; g.stroke(); });
        (rt.res.crossings || []).forEach(c => { [-cols, 0, cols].forEach(s0 => { const [x, y] = st.toScreen(c.x + s0, c.y); if (x < -10 || x > st.w + 10 || y < -10 || y > st.h + 10) return;
          g.setLineDash([]); g.beginPath(); g.moveTo(x, y - 6); g.lineTo(x + 6, y); g.lineTo(x, y + 6); g.lineTo(x - 6, y); g.closePath(); g.fillStyle = c.bridge ? '#f8edc8' : '#5fb0ff'; g.fill(); g.lineWidth = 1.6; g.strokeStyle = '#0d1424'; g.stroke(); }); });
        g.restore();
      }
      [[rt.a, 'A', '#45b86a'], [rt.b, 'B', '#e0553f']].forEach(([e, ch, col]) => { if (!e) return;
        const x0 = e.cell[0] + 0.5 + 0.5 * (e.cell[1] & 1), y0 = e.cell[1] + 0.5;
        [-cols, 0, cols].forEach(s0 => { const [x, y] = st.toScreen(x0 + s0, y0); if (x < -20 || x > st.w + 20 || y < -20 || y > st.h + 20) return;
          g.beginPath(); g.arc(x, y, 10, 0, 7); g.fillStyle = col; g.fill(); g.lineWidth = 2.4; g.strokeStyle = '#0d1424'; g.stroke(); g.font = '800 12px ' + G.fontFamily(); g.fillStyle = '#fff'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(ch, x, y + 0.5); }); });
    }
    paintTravel();
    stage.canvas.setAttribute('aria-label', d.name + ' · ' + tx('region_map'));

    baseOf(d).then(b => {
      if (!alive) return; base = b; terr = b._terr || (b._terr = buildTerritory(d, b)); stage.canvas.dataset.base = '1'; stage.redraw();
      if (G._pgFocus != null) { const r = regs[G._pgFocus]; G._pgFocus = null; if (r) focusAt(r.center[0] + 0.5 + 0.5 * (r.center[1] & 1), r.center[1] + 0.5, 6); }
    });

    function focusAt(x, y, z) { const k = stage.fitK * z; stage.k = k; stage.tx = stage.w / 2 - x * k; stage.ty = stage.h / 2 - y * k; stage.redraw(); obj.onView(stage); }
    // zoomed view detail (re-painted from the hex field at the pixels the screen really has)
    function ensureDetail(st) {
      clearTimeout(detTimer);
      if (!base || st.k < base.W / cols * 1.4) { det = null; return; }
      detTimer = setTimeout(() => {
        if (!alive || !st.canvas.isConnected) return;
        const [x0, y0] = st.toWorld(0, 0), [x1, y1] = st.toWorld(st.w, st.h); const mx = (x1 - x0) * 0.08, my = (y1 - y0) * 0.08;
        const v = { x0: Math.max(0, x0 - mx), y0: Math.max(0, y0 - my), x1: Math.min(cols, x1 + mx), y1: Math.min(rows, y1 + my) }; if (v.x1 <= v.x0 || v.y1 <= v.y0) return;
        const Wp = Math.round(Math.min(1100, (v.x1 - v.x0) * st.k)), Hp = Math.round(Math.min(780, (v.y1 - v.y0) * st.k)); if (Wp < 32 || Hp < 32) return;
        const fine = clamp((st.k / (base.W / cols)) / 6, 0.6, 3) * 5;
        const t0 = performance.now(); const p = paintField(base.D, v, Wp, Hp, { fine: fine }); det = { v, canvas: p.canvas, k: st.k }; stage.canvas.dataset.detailMs = Math.round(performance.now() - t0); st.redraw();
      }, 180);
    }

    let hits = [];
    const zoomOf = st => st.k / (st.fitK || 1);
    const sitePx = (st, s) => st.toScreen(s.x, s.y);
    function drawRoads(g, st, P, z) {
      const alpha = clamp((z - 2.2) / 0.8); if (alpha <= 0 || !roadSm.length) return;
      const deep = clamp((z - 5) / 1.2);
      const W0 = { hwy: 4.2, road: 3.2, track: 2.2 };
      g.save(); g.lineCap = 'round'; g.lineJoin = 'round';
      const list = roadSm.filter(r => !r.minor || deep > 0);
      const line = (r, w, col, dash) => {
        const wrapN = r.sm.some(p => p[0] < 0 || p[0] > cols) ? [-cols, 0, cols] : [0];
        wrapN.forEach(sh => {
          g.beginPath(); const pts = r.sm.map(p => st.toScreen(p[0] + sh, p[1])); pts.forEach((p, i) => { if (i) g.lineTo(p[0], p[1]); else g.moveTo(p[0], p[1]); });
          g.lineWidth = w; g.strokeStyle = col; g.setLineDash(dash || []); g.stroke();
        });
      };
      list.forEach(r => { g.globalAlpha = (r.minor ? deep : alpha); line(r, W0[r.cls] + 2.6, 'rgba(38,26,14,.92)'); });
      list.forEach(r => { g.globalAlpha = (r.minor ? deep : alpha); line(r, W0[r.cls], r.cls === 'track' ? '#cdb88e' : r.cls === 'hwy' ? '#f8edc8' : '#e6d6a8', r.cls === 'track' ? [7, 3] : null); });
      g.restore();
    }
    function drawRivers(g, st, P, z) {
      if (!rivSm.length) return; const col = base && base.D.methane ? '#a87a3a' : '#2f7fc4', edge = base && base.D.methane ? '#6a4a1e' : '#1c4f86';
      g.save(); g.lineCap = 'round'; g.lineJoin = 'round';
      rivSm.forEach(R => {
        const wrapN = R.sm.some(p => p[0] < 0 || p[0] > cols) ? [-cols, 0, cols] : [0];
        wrapN.forEach(sh => {
          const sp = R.sm.map(p => st.toScreen(p[0] + sh, p[1])); if (sp.length < 2) return;
          g.beginPath(); g.moveTo(sp[0][0], sp[0][1]); for (let i = 1; i < sp.length - 1; i++) g.quadraticCurveTo(sp[i][0], sp[i][1], (sp[i][0] + sp[i + 1][0]) / 2, (sp[i][1] + sp[i + 1][1]) / 2); g.lineTo(sp[sp.length - 1][0], sp[sp.length - 1][1]);
          const w = Math.max(1.1, (0.55 + R.w * 0.4) * Math.min(2.6, 0.6 + z * 0.14)); g.strokeStyle = edge; g.lineWidth = w + 1.4; g.stroke(); g.strokeStyle = col; g.lineWidth = w; g.stroke();
        });
      });
      g.restore();
    }
    function drawHazards(g, st, P, lab, z) {
      const pat = hatchPattern(g, 'rgba(255,90,74,.85)');
      (d.hazards || []).forEach((h, i) => {
        const R = Math.max(2.6, 3.2) * 1;      // fixed zone, about three hexes wide
        const [sx, sy] = st.toScreen(h.x, h.y), r = R * st.k; if (sx < -r || sx > st.w + r || sy < -r || sy > st.h + r) return;
        g.beginPath(); g.ellipse(sx, sy, r, r * 0.86, 0, 0, 7); g.fillStyle = 'rgba(210,50,40,.13)'; g.fill(); g.save(); g.translate(0, 0); g.fillStyle = pat; g.globalAlpha = 0.65; g.fill(); g.restore();
        g.setLineDash([9, 5]); g.strokeStyle = 'rgba(255,90,74,.95)'; g.lineWidth = 1.8; g.stroke(); g.setLineDash([]);
        hits.push({ t: 'haz', h, i, x: sx, y: sy, r: r * 0.9, pr: 2 });
        putL(lab, '\u26a0 ' + h.th, sx, sy + r * 0.86 + 12, { at: 'c', size: 12, bold: true, color: P.warn, gap: 0 });
      });
    }
    function drawSites(g, st, P, lab, z) {
      const order = (d.sites || []).slice().sort((a, b) => (b.rank || 0) - (a.rank || 0));
      const marks = [];
      order.forEach(s => {
        const sh = [0]; if (s.x < 1.5) sh.push(cols); if (s.x > cols - 1.5) sh.push(-cols);
        sh.forEach(w => {
          const [x, y] = st.toScreen(s.x + w, s.y); if (x < -30 || x > st.w + 30 || y < -30 || y > st.h + 30) return;
          const tier = tierOf(s), rk = s.rank || 2, r = (s.restricted ? 8 : 5.5 + rk * 0.38) * (0.92 + 0.08 * Math.min(z, 4));
          marks.push({ s, x, y, r, tier });
        });
      });
      marks.forEach(m => lab.block(m.x, m.y, m.r + 2));
      marks.forEach(m => {
        const { s, x, y, r, tier } = m; const sel = selected && selected.t === 'site' && selected.s === s;
        g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = s.restricted ? '#7a1a1a' : TIERCOL[tier]; g.fill(); g.lineWidth = sel ? 3 : 2; g.strokeStyle = sel ? P.accent : '#0d1424'; g.stroke();
        g.font = '700 ' + Math.round(r * 1.25) + 'px "Noto Sans Thai","Noto Sans Symbols",sans-serif'; g.fillStyle = s.restricted ? '#fff' : '#0d1424'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(s.restricted ? '\u26d4' : (s.icon || '\u2022'), x, y + 0.5);
        hits.push({ t: 'site', s, x, y, r: r + 4, pr: 9 });
        putL(lab, s.restricted ? tx('masked') : s.th, x, y, { size: 12, bold: (s.rank || 0) >= 7, gap: r + 4, color: P.strong });
      });
      if (pc) { const [x, y] = st.toScreen(pc.x, pc.y); pcIcon(g, x, y - 12, P); }
    }
    function drawDeposits(g, st, P, lab, z) {
      if (!showDeps) return;
      (d.deposits || []).forEach(dp => {
        const [x, y] = st.toScreen(dp.x, dp.y); if (x < -20 || x > st.w + 20 || y < -20 || y > st.h + 20) return; const r = 6 + dp.v * 0.9;
        g.beginPath(); g.moveTo(x, y - r); g.lineTo(x + r, y); g.lineTo(x, y + r); g.lineTo(x - r, y); g.closePath(); g.fillStyle = GC[dp.k] || '#fff'; g.globalAlpha = dp.taken ? 0.55 : 0.92; g.fill(); g.globalAlpha = 1; g.strokeStyle = '#101624'; g.lineWidth = 1.6; g.stroke();
        g.font = '700 8.5px sans-serif'; g.fillStyle = '#0c1220'; g.textAlign = 'center'; g.textBaseline = 'middle'; const lb = GL[dp.k]; if (lb && lb.length <= 3) g.fillText(lb, x, y + 0.5);
        hits.push({ t: 'dep', dp, x, y, r: r + 3, pr: 6 });
        if (z >= 2) putL(lab, dp.th, x, y, { size: 11, gap: r + 3, color: P.accent });
      });
    }
    function drawTerritory(g, st, P, lab, z) {
      if (!showBorders || !terr) return;
      const [ax, ay] = st.toScreen(0, 0); g.imageSmoothingEnabled = true; g.drawImage(terr.canvas, ax, ay, cols * st.k, rows * st.k);
      terrList.forEach((t, k) => {
        const sg = terr.segs[k]; if (!sg || !sg.length) return; const c = t.c;
        g.beginPath(); for (let i = 0; i < sg.length; i += 4) { const [px, py] = st.toScreen(sg[i], sg[i + 1]), [qx, qy] = st.toScreen(sg[i + 2], sg[i + 3]); if (Math.max(px, qx) < -5 || Math.min(px, qx) > st.w + 5 || Math.max(py, qy) < -5 || Math.min(py, qy) > st.h + 5) continue; g.moveTo(px, py); g.lineTo(qx, qy); }
        g.lineCap = 'round'; g.strokeStyle = 'rgba(14,16,28,.5)'; g.lineWidth = 4.2; g.stroke(); g.strokeStyle = 'rgba(' + c[0] + ',' + c[1] + ',' + c[2] + ',.28)'; g.lineWidth = 9; g.stroke(); g.strokeStyle = 'rgb(' + c[0] + ',' + c[1] + ',' + c[2] + ')'; g.lineWidth = 1.8; g.stroke();
      });
    }
    function terrLabels(g, st, P, lab, z) {
      if (z > 3.6) return;
      terrList.forEach((t, k) => {
        let best = null; t.regions.forEach(ri => { const r = regs[ri]; if (r && (!best || r.cells > best.cells)) best = r; }); if (!best) return;
        const [x, y] = st.toScreen(best.center[0] + 0.5 + 0.5 * (best.center[1] & 1), best.center[1] + 0.5);
        putL(lab, t.th, x, y + 14, { at: 'c', size: 12.5, bold: true, color: 'rgb(' + Math.min(255, t.c[0]) + ',' + Math.min(255, t.c[1]) + ',' + Math.min(255, t.c[2]) + ')', gap: 0 });
      });
    }
    function regionNames(g, st, P, lab, z) {
      if (z > 4.2) return;
      regs.slice().sort((a, b) => b.cells - a.cells).forEach(r => {
        const [x, y] = st.toScreen(r.center[0] + 0.5 + 0.5 * (r.center[1] & 1), r.center[1] + 0.5); if (x < 0 || x > st.w || y < 0 || y > st.h) return;
        putL(lab, r.name, x, y, { at: 'c', size: 13, color: r.sea ? P.accent : P.text, gap: 0 });
      });
    }
    function drawHex(g, st, P) {
      if (!hoverHex) return; const [c, r] = hoverHex, x = c + 0.5 + 0.5 * (r & 1), y = r + 0.5; const [ax, ay] = st.toScreen(x - 0.5, y - 0.5), [bx, by] = st.toScreen(x + 0.5, y + 0.5);
      g.fillStyle = P.accentSoft; g.fillRect(ax, ay, bx - ax, by - ay); g.strokeStyle = P.accent; g.lineWidth = 1.6; g.setLineDash([5, 3]); g.strokeRect(ax, ay, bx - ax, by - ay); g.setLineDash([]);
      const wk = 30 / ckm, hk = 20 / ckm, [wx0, wy0] = st.toScreen(x - wk / 2, y - hk / 2), [wx1, wy1] = st.toScreen(x + wk / 2, y + hk / 2); g.strokeStyle = P.strong; g.lineWidth = 1; g.strokeRect(wx0, wy0, wx1 - wx0, wy1 - wy0);
      haloText(g, tx('hint_hex'), (ax + bx) / 2, ay - 9, P.strong, '600 12px ' + G.fontFamily(), 'center', P.halo);
    }
    const hexAt = (st, sx, sy) => { const [wx, wy] = st.toWorld(sx, sy); if (wy < 0 || wy >= rows) return null; const r = Math.floor(wy), c = ((Math.floor(wx - 0.5 * (r & 1)) % cols) + cols) % cols; return [c, r]; };

    const obj = {
      bounds: () => [0, 0, cols, rows], minZoom: 0.85, maxZoom: 140,
      legend() {
        return '<span class="mg-key"><i class="mg-dot" style="background:#e8f0ff;border:2px solid #0d1424"></i>' + esc(tx('leg_site')) + '</span><span class="mg-key"><i class="mg-dot s5-hz"></i>' + esc(tx('leg_haz')) + '</span>' +
          '<span class="mg-key"><i class="mg-dot s5-rv"></i>' + esc(tx('leg_river')) + '</span><span class="mg-key"><i class="mg-dot s5-rd"></i>' + esc(tx('leg_road')) + '</span>' + (hasDeps ? '<span class="mg-key">\u25c6 ' + esc(tx('leg_dep')) + '</span>' : '') +
          '<span class="mg-key mg-fine">' + esc(tx('help_reg')) + '</span>';
      },
      intro() { return '<div class="mg-note">' + esc(d.name) + ' · ' + esc(d.planet.form_th || '') + ' · ' + cols + ' x ' + rows + ' · ~' + Math.round(ckm) + ' ' + esc(tx('km')) + '</div>'; },
      draw(g, st, P, lab) {
        hits = [];
        const z = zoomOf(st); const [ax, ay] = st.toScreen(0, 0); const w = cols * st.k, h = rows * st.k;
        if (base) { g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high'; g.drawImage(base.canvas, ax, ay, w, h); if (det && st.k >= det.k * 0.55 && st.k <= det.k * 1.8) { const [d0x, d0y] = st.toScreen(det.v.x0, det.v.y0), [d1x, d1y] = st.toScreen(det.v.x1, det.v.y1); g.drawImage(det.canvas, d0x, d0y, d1x - d0x, d1y - d0y); } }
        else { g.fillStyle = P.ground; g.fillRect(ax, ay, w, h); g.fillStyle = P.muted; g.font = '13px ' + G.fontFamily(); g.textAlign = 'left'; g.fillText(G.t('loading'), ax + 14, ay + 26); }
        g.strokeStyle = P.line; g.lineWidth = 1; g.strokeRect(ax + 0.5, ay + 0.5, w, h);
        g.save(); g.beginPath(); g.rect(Math.max(0, ax), Math.max(0, ay), Math.min(st.w, ax + w) - Math.max(0, ax), Math.min(st.h, ay + h) - Math.max(0, ay)); g.clip();
        drawTerritory(g, st, P, lab, z); drawRivers(g, st, P, z); drawRoads(g, st, P, z); drawHex(g, st, P);
        g.restore();
        drawRoute(g, st, P);
        drawHazards(g, st, P, lab, z); drawDeposits(g, st, P, lab, z); drawSites(g, st, P, lab, z); terrLabels(g, st, P, lab, z); regionNames(g, st, P, lab, z);
        scaleBar(g, st, P, ckm); compass(g, st, P);
      },
      hit(st, sx, sy) {
        let best = null; for (const h of hits) { const dd = Math.hypot(h.x - sx, h.y - sy); if (dd <= h.r + 2 && (!best || h.pr > best.pr || (h.pr === best.pr && dd < best.dd))) best = Object.assign({ dd }, h); }
        const hx = zoomOf(st) >= 6 ? hexAt(st, sx, sy) : null;
        if ((hx ? hx.join() : '') !== (hoverHex ? hoverHex.join() : '')) { hoverHex = hx; st.redraw(); }
        if (best) return best; if (hx) return { t: 'hex', c: hx[0], r: hx[1] };
        const [wx, wy] = st.toWorld(sx, sy); if (wy >= 0 && wy < rows) { const hr = hexAt(st, sx, sy); if (hr) return { t: 'region', r: d.regions[d.regions.length ? regIdxAt(hr[0], hr[1]) : 0] || null }; }
        return null;
      },
      tap(st, sx, sy, h) {
        if (rt.on) { pickAt(st, sx, sy, h); return; }
        if (!h) { closeCard(); return; }
        if (h.t === 'hex') { openLocal(h.c, h.r); return; }
        selected = h.t === 'site' ? h : null; showCard(h); st.redraw();
      },
      onView(st, dragging) { if (!dragging) ensureDetail(st); },
      act() { }
    };
    // region of a hex from the decoded reg grid (base.D is there once painted)
    function regIdxAt(c, r) { const Dd = base && base.D; return Dd ? Dd.reg[r * cols + c] : 0; }
    function openLocal(c, r) { Promise.resolve(X.open('ground_local', d.id + '|' + c + ',' + r, {})); }

    function showCard(h) {
      let html = '';
      if (h.t === 'site') html = C.siteCard(h.s);
      else if (h.t === 'region') html = C.regionCard(h.r);
      else if (h.t === 'haz') html = C.hazCard(h.h);
      else if (h.t === 'dep') html = C.depCard(h.dp);
      if (!html) { closeCard(); return; } ui.card.innerHTML = html; ui.card.hidden = false;
    }
    function closeCard() { selected = null; ui.card.hidden = true; stage.redraw(); }
    ui.root.addEventListener('click', e => {
      const b = e.target.closest('[data-pg]'); if (!b) return; const a = b.dataset.pg;
      if (a === 'globe') { Promise.resolve(X.open('planet', d.id, {})); }
      else if (a === 'close') closeCard();
      else if (a === 'fold') { fold = !fold; paintTravel(); }
      else if (a === 'plan') { rt.on = !rt.on; paintTravel(); }
      else if (a === 'clear') { rt.a = rt.b = null; rt.res = null; rt.sm = null; rt.err = ''; rt.seq++; rt.busy = false; rt.on = false; stage.canvas.dataset.route = ''; paintTravel(); stage.redraw(); }
      else if (a === 'borders') { showBorders = b.checked; stage.redraw(); }
      else if (a === 'deps') { showDeps = b.checked; stage.redraw(); }
      else if (a === 'local') openLocal(+b.dataset.c, +b.dataset.r);
    });
    ui.root.addEventListener('change', e => { const s = e.target.closest('select[data-pg=veh]'); if (!s) return; rt.veh = s.value; if (rt.a && rt.b) requestRoute(); else paintTravel(); });
    stage.canvas.tabIndex = 0;
    stage.canvas.addEventListener('keydown', e => { if (e.key === 'Escape') { if (rt.on) { rt.on = false; paintTravel(); } else closeCard(); } else if (e.key === '+' || e.key === '=') stage.zoomBy(1.4); else if (e.key === '-') stage.zoomBy(1 / 1.4); });
    // a handle for the render probe
    G.ground2d = { data: d, stage, travel: rt, pick: (a, b, veh) => { rt.on = true; fold = false; if (veh) rt.veh = veh; const mk = c => { const s = d.sites.find(x => x.id === c); return s ? { cell: s.cell.slice(), label: s.th } : { cell: c, label: tx('t_cell') + ' ' + c.join(',') }; }; rt.a = mk(a); rt.b = mk(b); paintTravel(); return loadAvail().then(() => { if (veh) rt.veh = veh; return requestRoute(); }); }, base: () => base, focus: focusAt, regions: regs, hexes: () => hoverHex, alive: () => alive, card: () => ui.card, openLocal, showSite: i => { const s = d.sites[i]; if (s) { selected = { t: 'site', s }; showCard(selected); stage.redraw(); } },
      showRegion: i => { showCard({ t: 'region', r: regs[i] }); }, hits: () => hits.length, detailMs: () => +(stage.canvas.dataset.detailMs || 0), sizes: () => ({ base: base && [base.W, base.H], paintMs: base && base.paintMs }) };
    const origDestroy = stage.destroy.bind(stage); stage.destroy = function () { alive = false; clearTimeout(detTimer); origDestroy(); };
    return obj;
  }

  // ================================================================ local 2D map (layer `ground_local`): one hex, ~30 x 20 km
  G.register('ground_local', {
    async load(id) {
      const m = /^(.+)\|(\d+),(\d+)$/.exec(String(id || '')); if (!m) return { ok: false, error_code: 'no_lane' };
      const url = G.api({ layer: 'ground', id: m[1], lane: m[2] + ',' + m[3], view: G.state.view === 'author' ? 'author' : '' });
      const d = await G.fetchJson(url, 60000); if (!d || d.ok === false) return d;
      let pl = null; try { pl = await loadPlanet(m[1]); } catch (e) { pl = null; }
      return Object.assign({}, d, { pid: m[1], id: id, name: (d.hex && d.hex.region_name) ? d.hex.region_name : (pl && pl.name) || m[1], _pl: pl && pl.ok !== false ? pl : null });
    },
    make(stage, d, X) { return buildLocal(stage, d, X); }
  });

  function buildLocal(stage, d, X) {
    const hex = d.hex, win = d.window, WK = win.w_km, HK = win.h_km, pl = d._pl;
    const V = (pl && pl.planet.variant) || {}, methane = !!(pl && /มีเทน/.test(JSON.stringify(pl.planet.climate || '')));
    const sub = d.sub, n = sub.n, subKm = sub.sub_km, ext = n * subKm;
    const subE = (() => { const u8 = b64bytes(sub.elev), a = new Uint16Array(u8.buffer, u8.byteOffset, u8.length >> 1); return a; })(), subB = b64bytes(sub.bio);
    const labLut = sub.labels.map(l => biomeColor(V, methane, l)), labSea = sub.labels.map((l, i) => !!(sub.label_sea && sub.label_sea[i]));
    let canvas = null, alive = true, selected = null, fold = true, hits = [];
    const seed = hashStr(d.id);
    const crop = d.crop_colors || [];
    const sites = d.sites || [], ptsOf = new Map();
    const siteById = {}; sites.forEach(s => { siteById[s.id] = s; });
    const topHtml = '<button type="button" class="s3-btn" data-pg="up"><span aria-hidden="true">&lsaquo;</span> ' + esc(tx('back_region')) + '</button>';
    const ui = makeOverlay(stage.host, topHtml);
    function paintTravel() { ui.travel.innerHTML = travelHtml(!fold); } paintTravel();
    stage.canvas.setAttribute('aria-label', d.name + ' · ' + tx('local_map'));

    // ground painting: the 10 km cells enlarged smoothly + relief grain + contour lines
    function paintGround() {
      const t0 = performance.now(); const Wp = 1200, Hp = Math.round(Wp * HK / WK), dx = WK / Wp, dy = HK / Hp;
      const hg = new Float32Array(Wp * Hp), lb = new Uint8Array(Wp * Hp);
      const nwx = (x, y) => vn2(x * 0.35 + 5, y * 0.35 + 3, seed + 1), nwy = (x, y) => vn2(x * 0.35 + 9, y * 0.35 + 7, seed + 2), nh = (x, y) => vn2(x * 0.5, y * 0.5, seed + 3), nh2 = (x, y) => vn2(x * 1.7, y * 1.7, seed + 4), nh3 = (x, y) => vn2(x * 5.3, y * 5.3, seed + 5);
      for (let py = 0; py < Hp; py++) {
        const ykm = HK / 2 - (py + 0.5) * dy;
        for (let px = 0; px < Wp; px++) {
          const xkm = -WK / 2 + (px + 0.5) * dx, i = py * Wp + px;
          const wx = xkm + (nwx(xkm, ykm) - 0.5) * 3.2, wy = ykm + (nwy(xkm, ykm) - 0.5) * 3.2;
          const ci = clamp(Math.floor((wx / ext + 0.5) * n), 0, n - 1), ri = clamp(Math.floor((0.5 - wy / ext) * n), 0, n - 1); lb[i] = subB[ri * n + ci];
          const fx = clamp((xkm / ext + 0.5) * n - 0.5, 0, n - 1.001), fy = clamp((0.5 - ykm / ext) * n - 0.5, 0, n - 1.001), x0 = fx | 0, y0 = fy | 0, tx_ = fx - x0, ty_ = fy - y0;
          const e = ((subE[y0 * n + x0] * (1 - tx_) + subE[y0 * n + x0 + 1] * tx_) * (1 - ty_) + (subE[(y0 + 1) * n + x0] * (1 - tx_) + subE[(y0 + 1) * n + x0 + 1] * tx_) * ty_) / 65535;
          hg[i] = e + (nh(xkm, ykm) - 0.5) * 0.02 + (nh2(xkm, ykm) - 0.5) * 0.01 + (nh3(xkm, ykm) - 0.5) * 0.004;
        }
      }
      const c = document.createElement('canvas'); c.width = Wp; c.height = Hp; const x = c.getContext('2d'); const im = x.createImageData(Wp, Hp), o = im.data, sea0 = pl ? pl.grid.sea_level : 0.5;
      for (let py = 0; py < Hp; py++) for (let px = 0; px < Wp; px++) {
        const i = py * Wp + px, l = lb[i], isSea = labSea[l];
        const hl = hg[py * Wp + (px > 0 ? px - 1 : px)], hr = hg[py * Wp + (px < Wp - 1 ? px + 1 : px)], hu = hg[(py > 0 ? py - 1 : py) * Wp + px], hd = hg[(py < Hp - 1 ? py + 1 : py) * Wp + px];
        const sh = clamp(1 + ((hl - hr) * 0.75 + (hu - hd) * 0.55) / (2 * dx) * (isSea ? 0.02 : 0.14), 0.6, 1.4);
        const gn = (vn2(px * 0.15, py * 0.15, seed + 6) - 0.5) * 0.14 + (vn2(px * 0.5, py * 0.5, seed + 7) - 0.5) * 0.06;
        const col = labLut[l], k2 = sh + gn; let R = col[0] * k2, Gc = col[1] * k2, B = col[2] * k2;
        if (isSea) { const t = clamp((sea0 - hg[i]) * 1.6, 0, 0.5); R += (4 - R) * t; Gc += (16 - Gc) * t; B += (42 - B) * t; }
        const o4 = i * 4; o[o4] = clamp(R, 0, 255); o[o4 + 1] = clamp(Gc, 0, 255); o[o4 + 2] = clamp(B, 0, 255); o[o4 + 3] = 255;
      }
      x.putImageData(im, 0, 0);
      // contour lines (elevation steps of the payload)
      const ct = d.contour || { step: 0.01, lo: 0, hi: 1 }; const segMinor = [], segMajor = [];
      for (let lv = Math.ceil(ct.lo / ct.step) * ct.step, k = 0; lv <= ct.hi + 1e-9; lv += ct.step, k++) { const out = (Math.round(lv / ct.step) % 5 === 0) ? segMajor : segMinor; marching(hg, Wp, Hp, lv, out); }
      const line = (S, w, a) => { x.beginPath(); for (let i = 0; i < S.length; i += 4) { x.moveTo(S[i] + 0.5, S[i + 1] + 0.5); x.lineTo(S[i + 2] + 0.5, S[i + 3] + 0.5); } x.lineWidth = w; x.strokeStyle = 'rgba(50,34,18,' + a + ')'; x.stroke(); };
      x.lineCap = 'round'; line(segMinor, 0.8, 0.2); line(segMajor, 1.3, 0.38);
      canvas = c; stage.canvas.dataset.local = '1'; stage.canvas.dataset.paintMs = Math.round(performance.now() - t0); stage.redraw();
    }
    setTimeout(() => { if (alive) paintGround(); }, 0);

    // vector features
    const roads = (d.roads || []).map((r, i) => Object.assign({}, r, { sm: smoothPts(r.pts, 0.9, 0.35, i * 7 + 3) }));
    const rivers = (d.river || []).map((r, i) => Object.assign({}, r, { sm: smoothPts(r.pts, 0.9, 0.3, i * 11 + 5) }));
    const W2 = p => [p[0], -p[1]];                      // km north -> screen down
    const sc = st => st.k;                              // px per km
    const S = (st, x, y) => st.toScreen(x, -y);
    const inView = (st, x, y, m) => { const [px, py] = S(st, x, y); return px > -m && px < st.w + m && py > -m && py < st.h + m; };

    function drawFeatures(g, st, P, lab) {
      const k = sc(st); g.save(); g.lineJoin = 'round';
      // fields
      (d.fields || []).forEach(f => {
        const q = [[f[0], f[1]], [f[2], f[3]], [f[4], f[5]], [f[6], f[7]]]; if (!inView(st, q[0][0], q[0][1], 120)) return;
        const sp = q.map(p => S(st, p[0], p[1])); g.beginPath(); sp.forEach((p, i) => { if (i) g.lineTo(p[0], p[1]); else g.moveTo(p[0], p[1]); }); g.closePath(); g.globalAlpha = 0.82; g.fillStyle = crop[f[8]] || '#b6cf7c'; g.fill();
        const fl = f[9] | 0, dl = Math.min(Math.hypot(sp[1][0] - sp[0][0], sp[1][1] - sp[0][1]), Math.hypot(sp[3][0] - sp[0][0], sp[3][1] - sp[0][1]));
        if ((fl & 1) && dl > 16) { g.globalAlpha = 0.3; g.strokeStyle = '#5a4a24'; g.lineWidth = 0.8; g.beginPath(); const nn = Math.floor(dl / 6); for (let j = 1; j < nn; j++) { const u = j / nn; if (fl & 2) { g.moveTo(sp[0][0] + (sp[3][0] - sp[0][0]) * u, sp[0][1] + (sp[3][1] - sp[0][1]) * u); g.lineTo(sp[1][0] + (sp[2][0] - sp[1][0]) * u, sp[1][1] + (sp[2][1] - sp[1][1]) * u); } else { g.moveTo(sp[0][0] + (sp[1][0] - sp[0][0]) * u, sp[0][1] + (sp[1][1] - sp[0][1]) * u); g.lineTo(sp[3][0] + (sp[2][0] - sp[3][0]) * u, sp[3][1] + (sp[2][1] - sp[3][1]) * u); } } g.stroke(); }
        g.globalAlpha = 0.9; g.strokeStyle = '#4f6a2e'; g.lineWidth = 1.2; g.beginPath(); sp.forEach((p, i) => { if (i) g.lineTo(p[0], p[1]); else g.moveTo(p[0], p[1]); }); g.closePath(); g.stroke();
      });
      g.globalAlpha = 1;
      // built-up ground
      (d.settlements || []).forEach(s => { if (!inView(st, s.x, s.y, 300)) return; const [x, y] = S(st, s.x, s.y), R = s.R * 1.5 * k; const gr = g.createRadialGradient(x, y, 0, x, y, R); gr.addColorStop(0, 'rgba(214,196,160,.55)'); gr.addColorStop(0.75, 'rgba(204,184,146,.35)'); gr.addColorStop(1, 'rgba(200,180,140,0)'); g.fillStyle = gr; g.beginPath(); g.arc(x, y, R, 0, 7); g.fill(); });
      // rivers
      if (rivers.length) { const col = methane ? '#a87a3a' : '#2f7fc4', edge = methane ? '#6a4a1e' : '#1c4f86'; g.lineCap = 'round'; rivers.forEach(R => { const sp = R.sm.map(p => S(st, p[0], p[1])); if (sp.length < 2) return; g.beginPath(); sp.forEach((p, i) => { if (i) g.lineTo(p[0], p[1]); else g.moveTo(p[0], p[1]); }); const w = Math.max(2, (0.05 + 0.04 * R.w) * k); g.strokeStyle = edge; g.lineWidth = w + 1.6; g.stroke(); g.strokeStyle = col; g.lineWidth = w; g.stroke(); }); }
      // roads
      g.lineCap = 'round'; const W0 = { hwy: 0.075, road: 0.05, track: 0.03 }, PX = { hwy: 4.4, road: 3.4, track: 2.2 };
      const trace = r => { g.beginPath(); r.sm.forEach((p, i) => { const [x, y] = S(st, p[0], p[1]); if (i) g.lineTo(x, y); else g.moveTo(x, y); }); return Math.max(PX[r.cls] * 0.9, W0[r.cls] * k); };
      roads.forEach(r => { const w = trace(r); g.strokeStyle = 'rgba(38,26,14,.95)'; g.lineWidth = w + 2.8; g.stroke(); });
      roads.forEach(r => { const w = trace(r); g.strokeStyle = r.cls === 'track' ? '#cdb88e' : r.cls === 'hwy' ? '#f8edc8' : '#e6d6a8'; g.lineWidth = w; if (r.cls === 'track') g.setLineDash([7, 3]); g.stroke(); g.setLineDash([]); });
      // footpaths
      g.setLineDash([4, 4]); (d.paths || []).forEach(pth => {
        if (!inView(st, pth[0][0], pth[0][1], 300) && !inView(st, pth[2][0], pth[2][1], 300)) return; const a = S(st, pth[0][0], pth[0][1]), m = S(st, pth[1][0], pth[1][1]), b = S(st, pth[2][0], pth[2][1]);
        g.beginPath(); g.moveTo(a[0], a[1]); g.quadraticCurveTo(m[0] * 2 - (a[0] + b[0]) / 2, m[1] * 2 - (a[1] + b[1]) / 2, b[0], b[1]); g.strokeStyle = 'rgba(244,232,200,.55)'; g.lineWidth = 2.6; g.stroke(); g.strokeStyle = 'rgba(70,40,20,.95)'; g.lineWidth = 1.2; g.stroke();
      }); g.setLineDash([]);
      // special grounds per site
      sites.forEach(s => {
        if (!inView(st, s.x, s.y, 200)) return; const [x, y] = S(st, s.x, s.y), t = s.t;
        if (t === 'spaceport' || t === 'dock') { g.save(); g.translate(x, y); g.rotate(-0.25); g.fillStyle = '#7d8088'; g.strokeStyle = '#2a2c34'; g.lineWidth = 1; g.fillRect(-0.7 * k, -0.05 * k, 1.4 * k, 0.1 * k); g.strokeRect(-0.7 * k, -0.05 * k, 1.4 * k, 0.1 * k); g.setLineDash([6, 5]); g.strokeStyle = '#f0f0f0'; g.beginPath(); g.moveTo(-0.62 * k, 0); g.lineTo(0.62 * k, 0); g.stroke(); g.setLineDash([]); g.restore(); }
        if (t === 'dome' || t === 'undercity' || t === 'iceCity') { g.beginPath(); g.arc(x, y, 0.62 * k, 0, 7); g.fillStyle = 'rgba(160,210,255,.14)'; g.fill(); g.strokeStyle = 'rgba(190,230,255,.9)'; g.lineWidth = 2; g.stroke(); }
        if (t === 'milbase') { g.strokeStyle = '#8a2c24'; g.lineWidth = 1.6; g.setLineDash([5, 3]); g.strokeRect(x - 0.6 * k, y - 0.48 * k, 1.2 * k, 0.96 * k); g.setLineDash([]); }
        if (t === 'solar') { for (let i = 0; i < 18; i++) { g.fillStyle = '#2a3f78'; g.strokeStyle = '#8fb0f0'; g.lineWidth = 0.8; const px = x + ((i % 6) - 2.5) * 0.17 * k, py = y + (Math.floor(i / 6) - 1) * 0.14 * k; g.fillRect(px, py, 0.14 * k, 0.1 * k); g.strokeRect(px, py, 0.14 * k, 0.1 * k); } }
      });
      // streets + roofs
      (d.settlements || []).forEach(s => {
        if (!inView(st, s.x, s.y, 300)) return;
        (s.streets || []).forEach(q => { const [x1, y1] = S(st, q[0], q[1]), [x2, y2] = S(st, q[2], q[3]); g.strokeStyle = q[4] ? 'rgba(76,56,36,.8)' : 'rgba(76,56,36,.5)'; g.lineWidth = Math.max(q[4] ? 1.8 : 1, (q[4] ? 0.04 : 0.024) * k); g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); });
        const cols5 = ['#a86a52', '#8a5a48', '#b88a62', '#7a6a60', '#c4a070'];
        (s.roofs || []).forEach(q => {
          const [x, y] = S(st, q[0], q[1]); const w = Math.max(3.2, q[2] * k), h = Math.max(2.6, q[3] * k); g.save(); g.translate(x, y); g.rotate(-q[4]);
          if (w > 4) { g.fillStyle = 'rgba(0,0,0,.25)'; g.fillRect(-w / 2 + 1.2, -h / 2 + 1.2, w, h); }
          g.fillStyle = q[5] ? '#b8956a' : cols5[q[6] | 0];
          if (q[5]) { g.beginPath(); g.arc(0, 0, Math.max(w, h) / 2, 0, 7); g.fill(); g.strokeStyle = '#4a3418'; g.lineWidth = 0.9; g.stroke(); }
          else { g.fillRect(-w / 2, -h / 2, w, h); if (w > 5) { g.strokeStyle = 'rgba(40,24,14,.7)'; g.lineWidth = 0.7; g.strokeRect(-w / 2, -h / 2, w, h); } }
          g.restore();
        });
      });
      // hamlets
      (d.hamlets || []).forEach(h => { if (!inView(st, h.x, h.y, 60)) return; const [x, y] = S(st, h.x, h.y); g.fillStyle = h.nat ? '#8fd6a0' : '#b88a62'; g.strokeStyle = '#3a2814'; g.lineWidth = 1; for (let i = 0; i < 4; i++) { const a = i * 1.9 + h.x * 7, rr = 0.04 * k * (0.6 + (i % 2) * 0.5); g.fillRect(x + Math.cos(a) * rr * 2 - 2.2, y + Math.sin(a) * rr * 2 - 2, 4.4, 4); } });
      // mines (pits)
      (d.pits || []).forEach(p => {
        if (!inView(st, p.x, p.y, 120)) return; const [x, y] = S(st, p.x, p.y), R = p.R * k, cs = ['#4a4238', '#3a322a', '#2a241e', '#1a1612']; g.save(); g.translate(x, y); g.rotate(-p.a);
        for (let j = 0; j < 4; j++) { g.beginPath(); g.ellipse(0, 0, R * (1 - j * 0.2), R * 0.72 * (1 - j * 0.2), 0, 0, 7); g.fillStyle = cs[j]; g.fill(); g.strokeStyle = 'rgba(0,0,0,.5)'; g.lineWidth = 1; g.stroke(); } g.restore();
      });
      // misc: walls / camps / wrecks
      (d.misc || []).forEach(m => {
        if (!inView(st, m.x, m.y, 100)) return; const [x, y] = S(st, m.x, m.y); g.save(); g.translate(x, y); g.rotate(-m.a);
        if (m.k === 'wall') { g.strokeStyle = '#d8d0b8'; g.lineWidth = Math.max(2, 0.014 * k); g.beginPath(); g.moveTo(-(m.L || 0.3) * k / 2, 0); g.lineTo((m.L || 0.3) * k / 2, 0); g.stroke(); }
        if (m.k === 'tent') { g.fillStyle = '#c8b890'; g.strokeStyle = '#3a2c18'; g.lineWidth = 1; g.beginPath(); g.moveTo(0, -6); g.lineTo(5, 4); g.lineTo(-5, 4); g.closePath(); g.fill(); g.stroke(); }
        if (m.k === 'crash') { g.strokeStyle = 'rgba(20,14,10,.55)'; g.lineWidth = 8; g.lineCap = 'round'; g.beginPath(); g.moveTo(-0.9 * k, 0); g.lineTo(-0.1 * k, 0); g.stroke(); g.fillStyle = '#8a8f9a'; g.strokeStyle = '#20242c'; g.lineWidth = 1.4; g.beginPath(); g.ellipse(0, 0, Math.max(5, 0.14 * k), Math.max(2.5, 0.05 * k), 0, 0, 7); g.fill(); g.stroke(); }
        g.restore();
      });
      g.restore();
      // zone tint when the hex itself is a hazard
      if (hex.hazard) { g.save(); const [ax, ay] = S(st, -WK / 2, HK / 2), [bx, by] = S(st, WK / 2, -HK / 2); g.fillStyle = hatchPattern(g, 'rgba(255,90,74,.5)'); g.globalAlpha = 0.5; g.fillRect(ax, ay, bx - ax, by - ay); g.restore(); }
      // site marks + labels
      sites.forEach(s => {
        const [x, y] = S(st, s.x, s.y); if (x < -30 || x > st.w + 30 || y < -30 || y > st.h + 30) return; const tier = tierOf(s), r = 5.5 + (s.rank || 2) * 0.38;
        lab.block(x, y, r + 2); g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = TIERCOL[tier]; g.fill(); const sel = selected && selected.s === s; g.lineWidth = sel ? 3 : 2; g.strokeStyle = sel ? P.accent : '#0d1424'; g.stroke();
        g.font = '700 ' + Math.round(r * 1.25) + 'px "Noto Sans Thai","Noto Sans Symbols",sans-serif'; g.fillStyle = '#0d1424'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(s.icon || '\u2022', x, y + 0.5);
        hits.push({ t: 'site', s, x, y, r: r + 4, pr: 9 }); putL(lab, s.th, x, y, { size: 12, bold: true, gap: r + 4, color: P.strong });
      });
      const pcs = pl ? pcSite(pl) : null; if (pcs && siteById[pcs.id]) { const s = siteById[pcs.id]; const [x, y] = S(st, s.x, s.y); pcIcon(g, x, y - 12, P); }
    }

    const obj = {
      bounds: () => [-WK / 2, -HK / 2, WK / 2, HK / 2], minZoom: 0.9, maxZoom: 26,
      legend() {
        return '<span class="mg-key"><i class="mg-dot" style="background:#e8f0ff;border:2px solid #0d1424"></i>' + esc(tx('leg_site')) + '</span><span class="mg-key"><i class="mg-dot s5-rv"></i>' + esc(tx('leg_river')) + '</span>' +
          '<span class="mg-key"><i class="mg-dot s5-rd"></i>' + esc(tx('leg_road')) + ' / ' + esc(tx('leg_track')) + '</span><span class="mg-key"><i class="mg-dot s5-roof"></i>' + esc(tx('leg_roof')) + '</span><span class="mg-key"><i class="mg-dot mg-fields"></i>' + esc(tx('leg_field')) + '</span>' +
          '<span class="mg-key mg-fine">' + esc(tx('help_loc')) + ' · ' + esc(tx('sub_note')) + '</span>';
      },
      intro() { return '<div class="mg-note">' + esc(hex.region_name || d.name) + ' · ' + esc(hex.label_th || '') + ' · ' + esc(tx('local_map')) + ' ' + WK + ' x ' + HK + ' ' + esc(tx('km')) + '</div>'; },
      draw(g, st, P, lab) {
        hits = [];
        const [ax, ay] = S(st, -WK / 2, HK / 2), [bx, by] = S(st, WK / 2, -HK / 2);
        if (canvas) { g.imageSmoothingEnabled = true; g.imageSmoothingQuality = 'high'; g.drawImage(canvas, ax, ay, bx - ax, by - ay); } else { g.fillStyle = P.ground; g.fillRect(ax, ay, bx - ax, by - ay); g.fillStyle = P.muted; g.font = '13px ' + G.fontFamily(); g.textAlign = 'left'; g.fillText(G.t('loading'), ax + 14, ay + 26); }
        g.save(); g.beginPath(); g.rect(ax, ay, bx - ax, by - ay); g.clip();
        if (canvas) drawFeatures(g, st, P, lab);
        g.restore(); g.strokeStyle = P.line; g.lineWidth = 1.5; g.strokeRect(ax, ay, bx - ax, by - ay);
        scaleBar(g, st, P, 1); compass(g, st, P);
      },
      hit(st, sx, sy) { let best = null; for (const h of hits) { const dd = Math.hypot(h.x - sx, h.y - sy); if (dd <= h.r + 2 && (!best || h.pr > best.pr)) best = h; } return best; },
      tap(st, sx, sy, h) { if (!h) { selected = null; showHex(); st.redraw(); return; } selected = h; showSite(h.s); st.redraw(); },
      act() { }
    };
    function hexCard() {
      const f = hex.faction != null && pl && pl.territory && pl.territory[hex.faction] ? pl.territory[hex.faction].th : '';
      return '<b>' + esc(hex.region_name || d.name) + '</b>' + '<div class="s5-k">' + esc(tx('hex_of')) + ' · ' + esc(hex.label_th || '') + '</div>' +
        '<table class="s5-tb"><tr><td>' + esc(tx('lat')) + ' / ' + esc(tx('lon')) + '</td><td>' + hex.lat + '\u00b0 / ' + hex.lon + '\u00b0</td></tr><tr><td>' + esc(tx('temp')) + '</td><td>' + esc(wordOf(hex.temp, tx('temp_w'))) + '</td></tr>' +
        '<tr><td>' + esc(tx('moist')) + '</td><td>' + esc(wordOf(hex.moist, tx('moist_w'))) + '</td></tr><tr><td>' + esc(tx('river')) + '</td><td>' + esc(hex.river ? tx('has_river') : tx('no_river')) + '</td></tr>' + (f ? '<tr><td>' + esc(tx('territory')) + '</td><td>' + esc(f) + '</td></tr>' : '') + '</table>' +
        (hex.hazard ? '<div class="s5-warn">\u26a0 ' + esc(hex.hazard.th || '') + (hex.hazard.why ? ' - ' + esc(hex.hazard.why) : '') + '</div>' : '') + '<div class="s3-fine">' + esc(tx('win')) + ' ' + WK + ' x ' + HK + ' ' + esc(tx('km')) + '</div>';
    }
    function showHex() { ui.card.innerHTML = hexCard(); ui.card.hidden = false; }
    function showSite(s) {
      const tier = tierOf(s);
      ui.card.innerHTML = '<b>' + esc(s.th) + '</b> <button type="button" class="s3-btn s3-sq" data-pg="hex" aria-label="' + esc(tx('close')) + '">&times;</button><div class="s5-k">' + esc(s.icon || '') + ' ' + esc(SITE_TH[s.t] || s.t) + ' · <span class="k-' + tier + '">' + esc(TIERTH[tier]) + '</span></div>' +
        (POP[s.t] ? '<div>' + esc(tx('people')) + ': ' + esc(POP[s.t]) + '</div>' : ''); ui.card.hidden = false;
    }
    showHex();
    ui.root.addEventListener('click', e => {
      const b = e.target.closest('[data-pg]'); if (!b) return; const a = b.dataset.pg;
      if (a === 'up') { Promise.resolve(X.open('ground', d.pid, {})); } else if (a === 'fold') { fold = !fold; paintTravel(); } else if (a === 'hex') { selected = null; showHex(); stage.redraw(); }
    });
    stage.canvas.tabIndex = 0;
    stage.canvas.addEventListener('keydown', e => { if (e.key === 'Escape') { selected = null; showHex(); stage.redraw(); } else if (e.key === '+' || e.key === '=') stage.zoomBy(1.4); else if (e.key === '-') stage.zoomBy(1 / 1.4); });
    G.groundLocal = { data: d, stage, painted: () => !!canvas, alive: () => alive, paintMs: () => +(stage.canvas.dataset.paintMs || 0) };
    const origDestroy = stage.destroy.bind(stage); stage.destroy = function () { alive = false; origDestroy(); };
    return obj;
  }
})();
