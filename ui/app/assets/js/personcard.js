/* personcard.js — PCARD (10-23) · ONE character card for the 📖 story book (wingman.html) and the play window (play.html)
   (docs/plans/แผนการ์ดหน้าเล่นแบบวิงแมน (PCARD).md). เจ้านาย: "ฉันต้องการการจัดเรียงแบบของ วิงแมน เหมือน การ์ดตัวละครในวิงแมน"
   → "ขอแบบเดียวกับหน้าที่แสดงในวิงแมนเลย" · the full author data on both pages ("ไม่ต้องห่วงสปอยแล้ว").
   Data: GET /api/v2/wingman/sheet?who= (sheet.py build: sections + head + the X-ray body) · gaps and the roster from /book.
   The head (initial of the called name · name · role · chips) → a strip of jumps to each section → the sections as the
   book drew them (a grid of k / v / word / bar · "?" = not written yet) with the wounds (X-ray + list) after the body.
   PPCard.html(sheet, opts) → string · PPCard.mount(root, sheet, opts) draws the figure and answers clicks inside the card.
   opts: {gaps, roster, fill: 'room' | 'tab'} · mount opts: {onFill(m)} — the page decides what a gap's button does. */
(function () {
  'use strict';
  const T = (k, v) => I18N.t(k, v);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[m]));
  const loc = (v) => v == null ? '' : (typeof v === 'object' && !Array.isArray(v) ? (v[I18N.lang] || v.th || v.en || '') : String(v));
  const chip = (t, cls) => `<span class="sb-chip${cls ? ' ' + cls : ''}">${esc(t)}</span>`;
  // UIPASS A5 · a roster tier is a code (main/support/extra) — show the word Wingman's own list uses
  const tierWord = (t) => { const k = 'wm2.npc_g_' + t; const w = T(k); return w && w !== k ? w : String(t || ''); };
  const sid = (id) => 'sb-cs-' + String(id).replace(/[^A-Za-z0-9_-]/g, '-');

  // Q3 · the circle: the first letter of the name the story calls them by — a short alias (ยูจิ), else the given name
  // (the last word: นากุโมะ ฮานะ → ฮ) — so a married couple do not both read "น". A Thai leading vowel is not the letter.
  function initial(sh) {
    const name = String(sh.name || '?').trim();
    let a = String((sh.head && sh.head.alias) || '').trim();
    // UIPASS A6 · the "called name" can be a role ("ทหารใหม่" drew ท, which reads like "n") — an alias counts only
    // when it is part of the name on the card; otherwise the name's own rule below picks the letter
    if (a && name.indexOf(a) < 0) a = '';
    const word = a && a.length <= 12 && !/\s/.test(a) ? a : (name.split(/\s+/).pop() || name);
    const ch = Array.from(word);
    return (/^[เแโใไ]$/.test(ch[0] || '') && ch[1] ? ch[1] : ch[0]) || '?';
  }

  function kv(r) {
    const v = r.v == null || r.v === '' ? '?' : loc(r.v);
    const long = v.length > 90 || String(r.word || '').length > 120;
    const bad = r.bar && (r.bar.worse === 'low' ? r.bar.v < r.bar.max * 0.4 : r.bar.worse === 'high' ? r.bar.v > r.bar.max * 0.6 : false);
    const bar = r.bar && r.bar.max ? `<div class="sb-bar${bad ? ' bad' : ''}"><i style="width:${Math.max(0, Math.min(100, r.bar.v / r.bar.max * 100))}%"></i></div>` : '';
    return `<div class="sb-kv${long ? ' long' : ''}${r.v == null ? ' unset' : ''}"><div class="k">${esc(loc(r.k))}</div><div class="v">${esc(v)}</div>` +
      `${r.word ? `<div class="w">${esc(r.word)}</div>` : ''}${bar}</div>`;
  }

  // Q8 · the wounds: the figure (small) beside its numbered list — the same X-ray the play window always had
  function woundsHtml(sh) {
    const b = sh.body;
    if (!b || !b.parts || !window.PPXray) return '';
    return `<section class="sb-chsec" id="sb-cs-wounds"><h2>${esc(T('pcard.wounds'))}<span class="n" id="pcx-count"></span></h2>` +
      (b.shape_ready === false ? `<div class="pcx-note">${esc(T('play.pc_shape_wait'))}</div>` : '') +
      `<div class="pcd-wound"><div class="pcx-stage"><svg class="pcx" id="pcx-svg" role="img" aria-label="${esc(T('play.pc_figure'))}"></svg></div>` +
      `<div class="pcd-wl"><div class="pcx-readout" id="pcx-readout"></div><ol class="pcx-list" id="pcx-list"></ol></div></div></section>`;
  }

  const SKIP = { 'Name': 1, 'Race': 1, 'Body sex': 1, 'Age': 1, 'Home': 1, 'Role': 1 };
  // SHAREKIT ③ · the card's picture: /portrait?who=&v= (v = its time, so a new one is not a cached old one)
  const picUrl = (who, v) => '/api/v2/wingman/portrait?who=' + encodeURIComponent(who) + '&v=' + encodeURIComponent(v);
  function say(msg) {
    const t = document.getElementById('toast'); if (!t) return;
    t.textContent = msg; t.classList.add('show');
    clearTimeout(say._t); say._t = setTimeout(() => t.classList.remove('show'), 2600);
  }
  // A picture is shrunk in the page (canvas, longest side ≤ 1024 px, JPEG) — the server only checks the bytes.
  function shrink(file) {
    return new Promise((ok, no) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        const k = Math.min(1, 1024 / Math.max(img.naturalWidth, img.naturalHeight));
        const c = document.createElement('canvas');
        c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k));
        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        ok(c.toDataURL('image/jpeg', 0.88));
      };
      img.onerror = () => { URL.revokeObjectURL(url); no(new Error('bad-image')); };
      img.src = url;
    });
  }
  function paintPic(root, who, v) {
    const av = root.querySelector('.sb-av');
    const s = root._pcard;
    if (s && s.sh.head) s.sh.head.portrait = v;
    if (av) { av.classList.toggle('has-pic', !!v); av.innerHTML = v ? `<img src="${picUrl(who, v)}" alt="">` : esc(initial(s ? s.sh : { name: '?' })); }
    const b = root.querySelector('[data-pcact="pic"]'); if (b) b.textContent = T(v ? 'pcard.pic_change' : 'pcard.pic_set');
    const off = root.querySelector('[data-pcact="pic-off"]');
    if (v && !off && b) b.insertAdjacentHTML('afterend', `<button type="button" class="btn small ghost" data-pcact="pic-off" title="${esc(T('pcard.pic_off_hint'))}">${esc(T('pcard.pic_off'))}</button>`);
    if (!v && off) off.remove();
  }
  async function pickPic(root, who) {
    const inp = document.createElement('input');
    inp.type = 'file'; inp.accept = 'image/png,image/jpeg,image/webp';
    inp.onchange = async () => {
      const f = inp.files && inp.files[0]; if (!f) return;
      try {
        const data = await shrink(f);
        const r = await fetch('/api/v2/wingman/portrait', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ who, image: data }) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok || !j.ok) throw new Error(j.code || 'failed');
        paintPic(root, who, j.v || Date.now()); say(T('pcard.pic_done'));
      } catch (_e) { say(T('pcard.pic_failed')); }
    };
    inp.click();
  }
  async function shareCard(btn, who) {
    btn.disabled = true;
    try {
      const r = await fetch('/api/v2/wingman/card/export?who=' + encodeURIComponent(who));
      if (!r.ok) throw new Error('failed');
      const cd = r.headers.get('Content-Disposition') || '';
      const m = /filename\*=UTF-8''([^;]+)/.exec(cd);
      const name = m ? decodeURIComponent(m[1]) : 'card.ppcard';
      const a = document.createElement('a'); a.href = URL.createObjectURL(await r.blob()); a.download = name;
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      say(T('pcard.card_done', { name }));
    } catch (_e) { say(T('pcard.card_failed')); }
    btn.disabled = false;
  }

  function html(sh, opts) {
    opts = opts || {};
    const who = sh.who;
    const idn = (sh.sections.find((s) => s.id === 'identity') || { rows: [] }).rows;
    const f = (k) => { const r = idn.find((x) => x.k && x.k.en === k); return r ? r.v : ''; };
    const sex = f('Body sex'), age = loc(f('Age')), home = (sh.head && sh.head.home_name) || f('Home');
    const q = (v) => (v == null || v === '' ? '?' : v);
    const heads = [[T('sb.race'), q(f('Race'))], [T('sb.sex'), sex === 'female' ? T('sb.female') : sex === 'male' ? T('sb.male') : q(sex)],
      [T('sb.age'), age === '' ? T('sb.age_na') : (/^\d+$/.test(age) ? T('sb.age_n', { n: age }) : age)], [T('sb.home'), q(home)]]
      .filter(([, v]) => !(opts.fill === 'tab' && v === '?'))      // UIPASS A5 · no "บ้าน: ?" in play
      .map(([k, v]) => chip(k + ': ' + v)).join('') +
      (sh.head && sh.head.src === 'gen' ? chip(T('pcard.gen'), 'gen') : '') +        // NPCGEN N4 · drawn by the card maker
      (sh.head && sh.head.stranger ? chip(T('pcard.stranger'), 'warn') : '') +
      (sh.head && sh.head.pc_believes ? chip(T('pcard.believes', { n: sh.head.pc_believes }), 'warn') : '');
    const gap = opts.gaps || [];
    const rows = who === 'pc' ? [] : ((gap[0] || {}).rows || []);
    const ros = opts.roster || null;
    const secs = [];
    const jumps = [];
    const seen = {};
    const push = (id, title, inner, n) => {
      secs.push(`<section class="sb-chsec" id="${sid(id)}"><h2>${esc(title)}<span class="n">${n}</span></h2>${inner}</section>`);
      const base = String(id).split(':')[0];
      if (seen[base]) return;
      seen[base] = 1;
      jumps.push(`<a href="#" data-jump="${sid(id)}">${esc(base === 'rel' ? T('pcard.rel') : base === 'intim' ? T('pcard.intim') : title)}</a>`);
    };
    const play = opts.fill === 'tab';            // UIPASS A5/A7 · the play window shows what is known; the book shows every row
    const empty = (r) => (r.v == null || r.v === '') && !(r.bar && r.bar.max) && !r.word;
    sh.sections.forEach((s) => {
      let rs = s.rows.filter((r) => !(s.id === 'identity' && r.k && SKIP[r.k.en]));
      let unknown = '';
      if (play) {
        const gone = rs.filter(empty);
        rs = rs.filter((r) => !empty(r));
        if (gone.length) unknown = `<p class="sb-unknown">${esc(T('pcard.unknown', { what: gone.map((r) => loc(r.k)).join(' · ') }))}</p>`;
      }
      if (rs.length) push(s.id, loc(s.title), `<div class="sb-grid">${rs.map(kv).join('')}</div>${unknown}`, rs.length);
      if (s.id === 'body') { const w = woundsHtml(sh); if (w) { secs.push(w); jumps.push(`<a href="#" data-jump="sb-cs-wounds">${esc(T('pcard.wounds'))}</a>`); } }
    });
    const fillAttr = (m) => esc(JSON.stringify(m));
    const pv = (sh.head && sh.head.portrait) || 0;
    const tab = opts.fill === 'tab';
    return `<div class="pcard" data-who="${esc(who)}"><p class="sb-lead">${esc(who === 'pc' ? T('sb.pc_lead') : T('sb.npc_lead', { tier: tierWord((ros && ros.tier) || ''), done: ros ? ros.done : '?', total: ros ? ros.total : '?' }))}</p>` +
      `<div class="sb-hero"><div class="sb-av${pv ? ' has-pic' : ''}" aria-hidden="true">${pv ? `<img src="${picUrl(who, pv)}" alt="">` : esc(initial(sh))}</div><div><p class="sb-name">${esc(sh.name)}</p>` +
      (f('Role') || !tab ? `<p class="sb-role">${esc(f('Role') || '?')}</p>` : '') +
      `<div class="sb-meta">${heads}</div>` +
      // SHAREKIT ③ · the card's picture + share this card as a .ppcard (every new button says what it does)
      `<div class="pcd-acts"><button type="button" class="btn small" data-pcact="pic" title="${esc(T('pcard.pic_hint'))}">${esc(T(pv ? 'pcard.pic_change' : 'pcard.pic_set'))}</button>` +
      (pv ? `<button type="button" class="btn small ghost" data-pcact="pic-off" title="${esc(T('pcard.pic_off_hint'))}">${esc(T('pcard.pic_off'))}</button>` : '') +
      `<button type="button" class="btn small" data-pcact="card" title="${esc(T('pcard.card_hint'))}">${esc(T('pcard.card_share'))}</button></div>` +
      `</div></div>` +
      (rows.length && !tab ? `<div class="sb-prog">${rows.map((r) => `<button type="button" class="sb-st no" data-pcfill="${fillAttr({ room: 'npc', who, skill: r.skill, label: { th: r.label, en: r.label } })}">⚠ ${esc(r.label)}</button>`).join('')}</div>` : '') +
      (gap.length ? `<div class="sb-note warn">${gap.map((m) => esc(loc(m.label))).join('<br>')} <button class="sb-fill" type="button" data-pcfill="${fillAttr(gap[0])}">` +
        `${esc(tab ? T('pcard.open_wm', { room: T('sb.room_' + gap[0].room) }) : T('sb.fill', { room: T('sb.room_' + gap[0].room) }))}</button></div>` : '') +
      (jumps.length > 1 ? `<nav class="sb-toc pcd-jump" aria-label="${esc(T('pcard.jump'))}">${jumps.join('')}</nav>` : '') +
      secs.join('') + '</div>';
  }

  /* ---- the wounds' figure and list (moved from pcpanel.js — one owner) ---- */
  function itemTitle(it) {
    if (it.kind === 'wound') {
      const w = it.w;
      if (w.hidden) return T('play.pc_hidden', { region: w.region_th });
      if (w.stump_of) return T('play.pc_stump', { part: w.stump_th });
      return w.part_th + (w.back ? ' · ' + T('play.pc_back') : '');
    }
    if (it.kind === 'lost') return it.l.part_th + ' · ' + it.l.verb;
    return it.m.part_th + ' · ' + it.m.kind_th;
  }
  function itemLines(it) {
    if (it.kind === 'lost' || it.kind === 'mark') return [T('play.pc_permanent')];
    const w = it.w;
    if (w.hidden) return [T('play.pc_hidden_line')];
    const l1 = [w.type_th, w.sev_th, w.stage_th, w.infect_th].filter(Boolean).join(' · ');
    const l2 = w.treat_th.length ? w.treat_th.join(', ') : T('play.pc_untreated');
    const l3 = w.heal_left == null ? T('play.pc_permanent')
      : T('play.pc_heal_days', { n: w.heal_left.days }) + (w.heal_left.slow ? ' · ' + T('play.pc_heal_slow') : '');
    return [l1, l2, l3].concat(!w.hidden && !w.known ? [T('play.pc_unknown_author')] : []);
  }
  function partOf(it) {
    if (it.kind === 'wound') return it.w.hidden ? null : (it.w.stump_of || it.w.part);
    return it.kind === 'lost' ? it.l.part : it.m.part;
  }

  function paintList(st) {
    const root = st.root, ol = root.querySelector('#pcx-list'), ro = root.querySelector('#pcx-readout');
    if (!ol) return;
    const parts = st.body.parts || {};
    let rows = st.list;
    if (st.pick) {
      const reg = (parts[st.pick] || {}).region;
      rows = st.list.filter((it) => partOf(it) === st.pick || (it.kind === 'wound' && it.w.hidden && it.w.region === reg));
      ro.innerHTML = '<b>' + esc((parts[st.pick] || {}).th || st.pick) + '</b>' +
        '<button type="button" class="pcx-all" id="pcx-all">' + esc(T('play.pc_show_all')) + '</button>';
    } else {
      ro.innerHTML = '<span>' + esc(T(st.list.length ? 'play.pc_pick_hint' : 'play.pc_no_wounds')) + '</span>';
    }
    if (st.pick && !rows.length) {
      ol.innerHTML = '<li class="pcx-none">' + esc(T('play.pc_none_here', { part: (parts[st.pick] || {}).th || st.pick })) + '</li>';
      return;
    }
    ol.innerHTML = rows.map((it) => '<li class="pcx-item ' + it.cls + '" data-n="' + it.n + '" tabindex="0">' +
      '<span class="pcx-n">' + it.n + '</span><div class="pcx-it"><b>' + esc(itemTitle(it)) + '</b>' +
      itemLines(it).map((l) => '<span>' + esc(l) + '</span>').join('') + '</div></li>').join('');
  }
  function choosePart(st, id) {
    st.pick = (id && st.pick !== id) ? id : null;
    PPXray.focus(st.root.querySelector('#pcx-svg'), st.pick ? { part: st.pick } : null);
    paintList(st);
  }
  function chooseItem(st, n) {
    if (!st.list.find((x) => x.n === n)) return;
    PPXray.focus(st.root.querySelector('#pcx-svg'), { n });
    st.root.querySelectorAll('#pcx-list .pcx-item').forEach((li) => li.classList.toggle('focus', +li.dataset.n === n));
    const li = st.root.querySelector('#pcx-list .pcx-item[data-n="' + n + '"]');
    if (li) li.scrollIntoView({ block: 'nearest' });
  }

  // Q12 · a jump lands the section's heading just under the strip (the strip sticks to the top and can be two rows high)
  function jump(root, id) {
    const t = root.querySelector('#' + CSS.escape(id)), strip = root.querySelector('.pcd-jump');
    if (!t) return;
    const under = strip ? strip.getBoundingClientRect().height : 0;
    root.scrollTop += t.getBoundingClientRect().top - root.getBoundingClientRect().top - under - 6;
  }

  // the card is in the page: draw the figure, keep the part picked on a redraw of the same person, answer clicks
  function mount(root, sh, opts) {
    const prev = root._pcard;
    const st = { root, sh, body: sh.body || {}, list: [], pick: prev && prev.sh.who === sh.who ? prev.pick : null, opts: opts || {} };
    root._pcard = st;
    const svg = root.querySelector('#pcx-svg');
    if (svg && window.PPXray) {
      st.list = PPXray.render(svg, st.body, { label: (it) => itemTitle(it) });
      svg.dataset.drawn = st.body.drawn || '';
      const cov = new Set((st.body.gear && st.body.gear.covered) || []);     // what is worn: an outline over the parts it covers
      svg.querySelectorAll('.seg[data-id]').forEach((p) => p.classList.toggle('worn', cov.has(p.dataset.id)));
      const cnt = root.querySelector('#pcx-count');
      if (cnt) cnt.textContent = String(st.list.length);
      if (st.pick && !(st.body.parts || {})[st.pick]) st.pick = null;
      paintList(st);
      if (st.pick) PPXray.focus(svg, { part: st.pick });
    }
    if (window.PPRepair && sh.who) PPRepair.paintCard(root, sh.who);      // FB9 F2 · "⚠️ เครื่องอ่านคำนี้ไม่ออก" + ซ่อมให้
    if (root.dataset.pcardBound) return;
    root.dataset.pcardBound = '1';
    root.addEventListener('click', (e) => {
      const s = root._pcard;
      if (!s || !e.target.closest('.pcard')) return;
      const act = e.target.closest('[data-pcact]');
      if (act) {
        const who = s.sh.who;
        if (act.dataset.pcact === 'pic') pickPic(root, who);
        else if (act.dataset.pcact === 'card') shareCard(act, who);
        else if (act.dataset.pcact === 'pic-off') fetch('/api/v2/wingman/portrait?who=' + encodeURIComponent(who), { method: 'DELETE' })
          .then((r) => r.json()).then(() => { paintPic(root, who, 0); say(T('pcard.pic_gone')); }).catch(() => say(T('pcard.pic_failed')));
        return;
      }
      const j = e.target.closest('[data-jump]');
      if (j) { e.preventDefault(); jump(root, j.dataset.jump); return; }
      const fb = e.target.closest('[data-pcfill]');
      if (fb) { let m = null; try { m = JSON.parse(fb.dataset.pcfill); } catch (_e) { /* bad json */ } if (m && s.opts.onFill) s.opts.onFill(m); return; }
      if (e.target.closest('#pcx-all')) { choosePart(s, null); return; }
      const call = e.target.closest('.call[data-n]');
      if (call) { chooseItem(s, +call.dataset.n); return; }
      const li = e.target.closest('.pcx-item[data-n]');
      if (li) { chooseItem(s, +li.dataset.n); return; }
      const seg = e.target.closest('.seg[data-id],.lost[data-id]');
      if (seg) choosePart(s, seg.dataset.id);
    });
    root.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const s = root._pcard, t = e.target.closest('.call[data-n],.pcx-item[data-n]');
      if (!s || !t) return;
      e.preventDefault();
      chooseItem(s, +t.dataset.n);
    });
  }

  async function fetchSheet(who) {
    try {
      const r = await fetch('/api/v2/wingman/sheet?who=' + encodeURIComponent(who), { cache: 'no-store' });
      return await r.json();
    } catch (_e) { return null; }
  }

  window.PPCard = { html, mount, initial, fetchSheet };
})();
