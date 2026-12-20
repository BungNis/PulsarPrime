/* wizard.js — WIZARD W2/W3 (12-14) · the Wingman's "ตั้งค่าแบบถามครบ" questionnaire.
   Plan: docs/plans/แผนลงมือ วิงแมนถามครบหมวดตั้งค่าตัวละคร (WIZARD 12-14).md
   One window over wingman.html: 12 fixed categories (Core 7 + Deep 5) · 3–6 questions each · the answers are the
   author's facts, written verbatim by the backend (GET/POST /api/v2/wingman/wizard…). Nothing is written to a card
   until the author reads the summary and presses เขียน; big cards then wait for the author's own save.
   PPWizard.mount({call, toast, onChanged}) once · open({who}) · close() · isOpen(). */
(function () {
  'use strict';
  const T = (k, v) => I18N.t(k, v);
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"]/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[m]));
  const loc = (v) => v == null ? '' : (typeof v === 'object' && !Array.isArray(v) ? (v[I18N.lang] || v.th || v.en || '') : String(v));
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const blank = (v) => v == null || v === '' || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length);
  const clone = (v) => JSON.parse(JSON.stringify(v == null ? null : v));

  let O = null, back = null, nav = null, main = null, headWho = null, headPick = null, footState = null, lastFocus = null;
  let D = null, A = {}, INF = new Set(), CUR = 0, busy = false, timer = 0, lastCat = -1;
  const API = '/api/v2/wingman';
  const campId = () => { try { return new URLSearchParams(location.search).get('id') || ''; } catch (_e) { return ''; } };
  const lsGet = (k) => { try { return localStorage.getItem(k); } catch (_e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (_e) { /* private mode */ } };

  // ---------------------------------------------------------------- frame
  function build() {
    back = el('div', 'wz-back'); back.id = 'wz-back'; back.hidden = true;
    const win = el('div', 'wz-win'); win.setAttribute('role', 'dialog'); win.setAttribute('aria-modal', 'true');
    const head = el('div', 'wz-head');
    head.appendChild(el('b', 'wz-title', T('wz.title')));
    headWho = el('span', 'wz-who'); head.appendChild(headWho);
    headPick = el('select', 'wz-pick'); headPick.addEventListener('change', async () => {
      clearTimeout(timer); if (D) await saveCat(CUR, false);
      open({ who: headPick.value || '' });
    });
    head.appendChild(headPick);
    const x = el('button', 'wz-x', '✕'); x.type = 'button'; x.title = T('common.close'); x.setAttribute('aria-label', T('common.close'));
    x.addEventListener('click', close); head.appendChild(x);
    const body = el('div', 'wz-body');
    nav = el('nav', 'wz-nav'); nav.setAttribute('role', 'tablist');
    main = el('section', 'wz-main');
    body.append(nav, main);
    const foot = el('footer', 'wz-foot');
    footState = el('span', 'wz-state');
    const acts = el('div', 'wz-acts');
    const bSkip = el('button', 'wz-btn', T('wz.skip')); bSkip.type = 'button';
    bSkip.addEventListener('click', () => next(true));
    const bSave = el('button', 'wz-btn', T('wz.save')); bSave.type = 'button';
    bSave.addEventListener('click', () => saveCat(CUR, true));
    const bNext = el('button', 'wz-btn', T('wz.next')); bNext.type = 'button';
    bNext.addEventListener('click', () => next(false));
    const bSend = el('button', 'wz-btn primary', T('wz.send')); bSend.type = 'button';
    bSend.addEventListener('click', showSummary);
    acts.append(bSkip, bSave, bNext, bSend);
    foot.append(footState, acts);
    win.append(head, body, foot);
    back.appendChild(win);
    back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });
    document.body.appendChild(back);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !back.hidden) { e.preventDefault(); close(); } });
  }

  function mount(opts) { O = opts; if (!back) build(); }
  function isOpen() { return !!back && !back.hidden; }
  function close() {
    if (!back || back.hidden) return;
    flush();
    back.hidden = true;
    document.body.classList.remove('wz-open');
    if (lastFocus && lastFocus.focus) lastFocus.focus();
  }

  async function open(opts) {
    if (!back) return;
    if (busy) return;
    lastFocus = document.activeElement;
    back.hidden = false;
    document.body.classList.add('wz-open');
    main.textContent = '';
    main.appendChild(el('div', 'wz-load', T('wz.loading')));
    const who = (opts && opts.who) || lsGet('pp.wz.who.' + campId()) || '';
    if (who) lsSet('pp.wz.who.' + campId(), who);
    const r = await O.call('/wizard?room=npc' + (who ? '&who=' + encodeURIComponent(who) : ''));
    if (!r.ok) { main.textContent = ''; main.appendChild(el('div', 'wz-err', r.error || T('wz.failed'))); return; }
    D = r.data;
    D._who = who;
    A = clone(D.draft || {}) || {};
    // editing an existing person: the card's own values fill what the draft does not hold (the author confirms them on save)
    if (who && D.prefill) Object.keys(D.prefill).forEach((qid) => {
      if (blank(A[qid])) A[qid] = clone(D.prefill[qid]);
      else if (isGroup(qid) && typeof A[qid] === 'object' && typeof D.prefill[qid] === 'object') {
        Object.keys(D.prefill[qid]).forEach((k) => { if (blank(A[qid][k])) A[qid][k] = clone(D.prefill[qid][k]); });
      }
    });
    INF.clear(); lastCat = -1;
    headWho.textContent = who ? (T('wz.edit_who', { who: personName(who) })) : T('wz.new_who');
    if (headPick) {
      headPick.textContent = '';
      headPick.appendChild(new Option(T('wz.new_who'), ''));
      ((D.options && D.options.people) || []).filter((o) => o.value !== 'pc').forEach((o) => headPick.appendChild(new Option(o.th || o.value, o.value)));
      if (who && !Array.from(headPick.options).some((o) => o.value === who)) headPick.appendChild(new Option(who, who));
      headPick.value = who || '';
    }
    CUR = firstOpenCat();
    if (opts && opts.cat) {
      const i = cats().findIndex((c) => c.id === opts.cat);
      if (i >= 0) CUR = i;
    }
    renderNav(); renderCat();
  }

  function personName(who) {
    const pf = (D && D.prefill) || {};
    const nm = pf['identity.name'];
    return nm || who;
  }

  // ---------------------------------------------------------------- question helpers
  const qs = () => (D && D.questions) || [];
  const cats = () => (D && D.categories) || [];
  const catQs = (c) => qs().filter((q) => q.cat === c);
  const qid = (q) => q.id;
  function isGroup(id) { const q = qs().find((x) => x.id === id); return q && q.type === 'group'; }
  function optsOf(q) {
    if (q.options) return q.options;
    const rows = (D.options || {})[q.options_from] || [];
    return rows.map((o) => ({ value: o.value, th: o.th || o.value }));
  }
  function olabel(o) {
    if (!o) return '';
    const v = I18N.lang === 'th' ? (o.th || o.en) : (o.en || o.th);
    return v || o.value;
  }
  function optLabel(v) {
    for (const c of cats()) for (const q of catQs(c.id)) {
      for (const o of (q.options || [])) if (o.value === v) return olabel(o);
      for (const f of (q.fields || [])) for (const o of (f.options || [])) if (o.value === v) return olabel(o);
    }
    for (const tok of Object.keys(D.options || {})) for (const o of D.options[tok] || []) if (o.value === v) return olabel(o);
    return v;
  }
  function leaves(q) { return q.type === 'group' ? (q.fields || []) : [q]; }
  function catStats(c) {
    let total = 0, done = 0;
    catQs(c).forEach((q) => {
      if (q.gate === 'mature' && !D.mature) return;
      const ls = leaves(q).filter((f) => !(f.gate === 'mature' && !D.mature));
      total += ls.length;
      const v = A[q.id];
      if (q.type === 'group') { if (v && typeof v === 'object') done += ls.filter((f) => !blank(v[f.key])).length; }
      else if (!blank(v)) done += 1;
    });
    return { total, done, state: !done ? 'empty' : (done >= total ? 'full' : 'partial') };
  }
  function firstOpenCat() {
    const i = cats().findIndex((c) => catStats(c.id).state !== 'full');
    return i < 0 ? 0 : i;
  }

  // ---------------------------------------------------------------- the left rail
  function renderNav() {
    nav.textContent = '';
    cats().forEach((c, i) => {
      const st = catStats(c.id);
      const b = el('button', 'wz-cat ' + st.state + (i === CUR ? ' on' : ''));
      b.type = 'button'; b.setAttribute('role', 'tab'); b.dataset.i = String(i);
      b.appendChild(el('span', 'wz-cdot', st.state === 'full' ? '✓' : (st.state === 'partial' ? '◐' : '⬜')));
      b.appendChild(el('span', 'wz-cname', loc(c.name)));
      b.appendChild(el('span', 'wz-ccount', st.done + '/' + st.total));
      b.addEventListener('click', () => go(i));
      nav.appendChild(b);
    });
  }

  async function go(i) {
    if (i === CUR) return;
    await saveCat(CUR, false);
    CUR = i;
    renderNav(); renderCat();
  }

  function next(skip) {
    if (skip) { const s = catStats(cats()[CUR].id); if (s.state === 'empty') toast(T('wz.skipped')); }
    if (CUR < cats().length - 1) go(CUR + 1);
    else showSummary();
  }

  // ---------------------------------------------------------------- one category
  function renderCat() {
    main.textContent = '';
    const c = cats()[CUR];
    if (!c) return;
    const head = el('div', 'wz-cathead');
    const h = el('div', '', '');
    h.appendChild(el('h2', 'wz-h2', loc(c.name)));
    h.appendChild(el('p', 'wz-desc', loc(c.desc)));
    head.appendChild(h);
    if (c.mature && !D.mature) {
      main.appendChild(head);
      main.appendChild(el('div', 'wz-note', T('wz.mature_off')));
      paintFoot(); return;
    }
    const prop = el('button', 'wz-btn ghost', T('wz.ai')); prop.type = 'button'; prop.title = T('wz.ai_tip');
    prop.addEventListener('click', () => propose(c.id, prop));
    head.appendChild(prop);
    main.appendChild(head);
    const form = el('div', 'wz-form');
    catQs(c.id).forEach((q) => {
      if (q.gate === 'mature' && !D.mature) return;
      form.appendChild(questionNode(q));
    });
    main.appendChild(form);
    paintFoot();
  }

  function paintFoot() {
    if (!footState) return;
    const withAns = cats().filter((c) => catStats(c.id).done > 0).length;
    footState.textContent = T('wz.foot', { n: withAns, m: cats().length });
  }

  function questionNode(q) {
    const wrap = el('div', 'wz-q' + (INF.has(q.id) ? ' inferred' : ''));
    const lab = el('div', 'wz-qlab');
    lab.appendChild(el('span', '', loc(q.q)));
    if (INF.has(q.id)) lab.appendChild(el('span', 'wz-tag', T('wz.tag_ai')));
    if (q.required) lab.appendChild(el('span', 'wz-req', '*'));
    wrap.appendChild(lab);
    wrap.appendChild(bindNode(q, () => A[q.id], (v) => setQ(q.id, v), q.id));
    return wrap;
  }

  function setQ(id, v) {
    if (blank(v)) delete A[id];
    else A[id] = v;
    INF.delete(id);
    schedule(); paintFoot(); renderNav();
  }

  // a control for any definition; get()/set() read and write the value slot
  function bindNode(q, get, set, id) {
    const typ = q.type;
    const v = get();
    if (typ === 'text' || typ === 'longtext') {
      const inp = typ === 'longtext' ? el('textarea', 'wz-inp') : el('input', 'wz-inp');
      if (typ === 'longtext') inp.rows = 3; else inp.type = 'text';
      if (q.max) inp.maxLength = q.max;
      inp.value = v == null ? '' : String(v);
      inp.addEventListener('input', () => set(inp.value));
      return inp;
    }
    if (typ === 'number') {
      const inp = el('input', 'wz-inp'); inp.type = 'number';
      if (q.min != null) inp.min = q.min;
      if (q.max != null) inp.max = q.max;
      inp.value = v == null ? '' : String(v);
      inp.addEventListener('input', () => set(inp.value === '' ? '' : Number(inp.value)));
      return inp;
    }
    if (typ === 'bool') {
      const l = el('label', 'wz-check');
      const inp = el('input'); inp.type = 'checkbox'; inp.checked = v === true;
      inp.addEventListener('change', () => set(inp.checked));
      l.append(inp, el('span', '', T('wz.yesno')));
      return l;
    }
    if (typ === 'choice') {
      if (q.multi) return multiNode(q, get, set);
      return selectNode(q, get, set);
    }
    if (typ === 'tags') return tagsNode(q, get, set);
    if (typ === 'group') {
      const box = el('div', 'wz-group');
      (q.fields || []).filter((f) => !(f.gate === 'mature' && !D.mature)).forEach((f) => {
        const row = el('div', 'wz-sub');
        const t = el('label', 'wz-sublab', loc(f.q));
        if (f.required) t.appendChild(el('span', 'wz-req', ' *'));
        row.appendChild(t);
        row.appendChild(bindNode(f, () => (get() || {})[f.key], (x) => {
          const g = Object.assign({}, get() || {});
          if (blank(x)) delete g[f.key]; else g[f.key] = x;
          set(Object.keys(g).length ? g : '');
        }, id + '.' + f.key));
        box.appendChild(row);
      });
      return box;
    }
    if (typ === 'rows') return rowsNode(q, get, set);
    const p = el('div', 'wz-note', typ);
    return p;
  }

  function selectNode(q, get, set) {
    const opts = optsOf(q);
    if (opts.length && opts.length <= 8) {                 // Claude-Code style: the options are chips, one is on
      const box = el('div', 'wz-opts');
      box.setAttribute('role', 'radiogroup');
      const paint = () => {
        const cur = get();
        box.textContent = '';
        opts.forEach((o) => {
          const on = String(cur) === String(o.value);
          const b = el('button', 'wz-opt' + (on ? ' on' : ''), olabel(o));
          b.type = 'button'; b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', on ? 'true' : 'false');
          b.addEventListener('click', (e) => { e.preventDefault(); set(on ? '' : o.value); paint(); });
          box.appendChild(b);
        });
        if (!blank(cur) && !opts.some((o) => String(o.value) === String(cur))) {
          box.appendChild(el('span', 'wz-note', String(cur)));
        }
      };
      paint();
      return box;
    }
    const box = el('div', 'wz-selectrow');                 // a long catalog (people · places) stays a select
    const sel = el('select', 'wz-inp');
    sel.appendChild(new Option('—', ''));
    opts.forEach((o) => sel.appendChild(new Option(olabel(o), String(o.value))));
    const cur = get();
    sel.value = blank(cur) ? '' : String(cur);
    sel.addEventListener('change', () => set(sel.value === '' ? '' : coerce(sel.value)));
    box.append(sel);
    return box;
  }
  function coerce(x) { return /^-?\d+(\.\d+)?$/.test(String(x)) ? Number(x) : x; }

  function multiNode(q, get, set) {
    const box = el('div', 'wz-chips');
    const cur = () => Array.isArray(get()) ? get() : [];
    optsOf(q).forEach((o) => {
      const l = el('label', 'wz-chip');
      const inp = el('input'); inp.type = 'checkbox'; inp.value = String(o.value);
      inp.checked = cur().map(String).includes(String(o.value));
      inp.addEventListener('change', () => {
        let vals = cur().map(String);
        if (inp.checked) {
          if (q.max && vals.length >= q.max) { inp.checked = false; toast(T('wz.max', { n: q.max })); return; }
          vals.push(String(o.value));
        } else vals = vals.filter((x) => x !== String(o.value));
        const all = optsOf(q).map((x) => String(x.value));
        set(vals.map((x) => (all.includes(x) ? o2val(q, x) : x)));
      });
      l.append(inp, el('span', '', olabel(o)));
      box.appendChild(l);
    });
    return box;
  }
  function o2val(q, s) { const o = optsOf(q).find((x) => String(x.value) === String(s)); return o ? o.value : s; }

  function tagsNode(q, get, set) {
    const box = el('div', 'wz-tags');
    const list = () => Array.isArray(get()) ? get().slice() : [];
    const paint = () => {
      box.textContent = '';
      list().forEach((val, i) => {
        const row = el('div', 'wz-tagrow');
        const inp = el('input', 'wz-inp'); inp.type = 'text'; inp.value = val;
        inp.addEventListener('input', () => { const a = list(); a[i] = inp.value; set(a.filter((x) => String(x).trim())); });
        const x = el('button', 'wz-btn ghost', '✕'); x.type = 'button';
        x.addEventListener('click', () => { const a = list(); a.splice(i, 1); set(a); paint(); });
        row.append(inp, x); box.appendChild(row);
      });
      const add = el('button', 'wz-btn ghost', T('wz.add')); add.type = 'button';
      add.disabled = q.max ? list().length >= q.max : false;
      add.addEventListener('click', () => { const a = list(); a.push(''); set(a); paint(); });
      box.appendChild(add);
    };
    paint();
    return box;
  }

  function rowsNode(q, get, set) {
    const box = el('div', 'wz-rows');
    const list = () => Array.isArray(get()) ? get() : [];
    const paint = () => {
      box.textContent = '';
      list().forEach((row, i) => {
        const card = el('div', 'wz-row');
        const top = el('div', 'wz-rowtop');
        top.appendChild(el('b', '', T('wz.row', { n: i + 1 })));
        const x = el('button', 'wz-btn ghost', '✕'); x.type = 'button';
        x.addEventListener('click', () => { const a = list().slice(); a.splice(i, 1); set(a); paint(); });
        top.appendChild(x); card.appendChild(top);
        (q.fields || []).forEach((f) => {
          const line = el('div', 'wz-sub');
          const lb = el('label', 'wz-sublab', loc(f.q));
          if (f.required) lb.appendChild(el('span', 'wz-req', ' *'));
          line.appendChild(lb);
          line.appendChild(bindNode(f, () => (list()[i] || {})[f.key], (val) => {
            const a = list().slice();
            const rr = Object.assign({}, a[i] || {});
            if (blank(val)) delete rr[f.key]; else rr[f.key] = val;
            a[i] = rr; set(a);
          }, q.id + '#' + i + '.' + f.key));
          card.appendChild(line);
        });
        box.appendChild(card);
      });
      const add = el('button', 'wz-btn ghost', T('wz.addrow')); add.type = 'button';
      add.disabled = q.max ? list().length >= q.max : false;
      add.addEventListener('click', () => { const a = list().slice(); a.push({}); set(a); paint(); });
      box.appendChild(add);
    };
    paint();
    return box;
  }

  // ---------------------------------------------------------------- draft saving
  function answersOf(cat) {
    const out = {};
    catQs(cat).forEach((q) => { if (!blank(A[q.id])) out[q.id] = A[q.id]; });
    return out;
  }
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(() => saveCat(CUR, false), 800);
  }
  function flush() { clearTimeout(timer); if (D) saveCat(CUR, false); }

  async function saveCat(i, tell) {
    if (!D || busy) return;
    const c = cats()[i];
    if (!c) return;
    const r = await O.call('/wizard/answers', { who: D._who || null, cat: c.id, answers: answersOf(c.id) });
    if (r.ok) { if (r.data.status) D.status = r.data.status; if (tell) toast(T('wz.saved')); }
    else if (tell) toast((r.data && r.data.errors || []).join(' · ') || T('wz.save_failed'));
    paintFoot(); renderNav();
  }

  async function saveAll() {
    for (let i = 0; i < cats().length; i++) {
      const c = cats()[i];
      if (!catQs(c.id).length) continue;
      const r = await O.call('/wizard/answers', { who: D._who || null, cat: c.id, answers: answersOf(c.id) });
      if (!r.ok) return (r.data && r.data.errors || [r.error]);
    }
    return null;
  }

  // ---------------------------------------------------------------- AI propose (W4)
  async function propose(cat, btn) {
    if (busy) return;
    busy = true; btn.disabled = true;
    try {
      const r = await O.call('/wizard/propose', { who: D._who || null, cat, lang: I18N.lang });
      if (!r.ok) { toast((r.data && r.data.error) || T('wz.ai_failed')); return; }
      const got = (r.data && r.data.answers) || {};
      let n = 0;
      Object.keys(got).forEach((id) => {
        if (blank(A[id])) { A[id] = clone(got[id]); INF.add(id); n += 1; return; }
        const q = qs().find((x) => x.id === id);
        if (q && q.type === 'group' && typeof got[id] === 'object') {
          const g = Object.assign({}, A[id]);
          Object.keys(got[id]).forEach((k) => { if (blank(g[k])) { g[k] = got[id][k]; n += 1; } });
          if (Object.keys(g).length) A[id] = g;
          if (n) INF.add(id);
        }
      });
      toast(n ? T('wz.ai_done', { n }) : T('wz.ai_none'));
      renderCat(); renderNav();
    } finally { busy = false; btn.disabled = false; }
  }

  // ---------------------------------------------------------------- summary → write
  async function showSummary() {
    if (busy) return;
    busy = true;
    const errs = await saveAll();
    busy = false;
    if (errs) { toast(String(errs).slice(0, 300)); return; }
    main.textContent = '';
    const head = el('div', 'wz-cathead');
    head.appendChild(el('h2', 'wz-h2', T('wz.summary')));
    main.appendChild(head);
    main.appendChild(el('p', 'wz-desc', T('wz.summary_desc')));
    const ul = el('ul', 'wz-sumlist');
    cats().forEach((c) => {
      const st = catStats(c.id);
      if (!st.done) return;
      const li = el('li', '');
      li.appendChild(el('b', '', loc(c.name) + '  '));
      const bits = [];
      catQs(c.id).forEach((q) => {
        const v = A[q.id];
        if (blank(v)) return;
        if (q.type === 'group') {
          (q.fields || []).forEach((f) => {
            if (!blank(v[f.key])) bits.push(loc(f.q) + ': ' + fmt(f, v[f.key]));
          });
        } else if (q.type === 'rows') bits.push(loc(q.q) + ' · ' + v.length + T('wz.rows_n'));
        else bits.push(loc(q.q) + ': ' + fmt(q, v));
      });
      li.appendChild(document.createTextNode(bits.join(' · ')));
      ul.appendChild(li);
    });
    main.appendChild(ul);
    const gaps = cats().filter((c) => catStats(c.id).done === 0).map((c) => loc(c.name));
    if (gaps.length) main.appendChild(el('p', 'wz-note', T('wz.summary_gaps', { what: gaps.join(' · ') })));
    const acts = el('div', 'wz-sumacts');
    const backb = el('button', 'wz-btn', T('wz.back')); backb.type = 'button';
    backb.addEventListener('click', () => { renderNav(); renderCat(); });
    const go = el('button', 'wz-btn primary', T('wz.write')); go.type = 'button';
    go.addEventListener('click', () => apply(go));
    acts.append(backb, go);
    main.appendChild(acts);
  }

  function fmt(q, v) {
    if (q.type === 'bool') return v ? T('wz.yes') : T('wz.no');
    if (Array.isArray(v)) return v.map((x) => optLabel(x)).join(' · ');
    return optLabel(v);
  }

  async function apply(btn) {
    if (busy) return;
    busy = true; btn.disabled = true;
    main.textContent = '';
    main.appendChild(el('div', 'wz-load', T('wz.writing')));
    const r = await O.call('/wizard/apply', { who: D._who || null, lang: I18N.lang });
    busy = false;
    const d = r.data || {};
    main.textContent = '';
    const head = el('div', 'wz-cathead');
    head.appendChild(el('h2', 'wz-h2', r.ok ? T('wz.done_title') : T('wz.done_fail')));
    main.appendChild(head);
    if (d.who) {
      lsSet('pp.wz.who.' + campId(), d.who);
      headWho.textContent = T('wz.done_who', { who: d.who });
      if (headPick && !Array.from(headPick.options).some((o) => o.value === d.who)) {
        headPick.appendChild(new Option(d.who, d.who));
      }
      if (headPick) headPick.value = d.who;
    }
    const st = el('ul', 'wz-sumlist');
    st.appendChild(el('li', '', T('wz.done_applied', { n: (d.applied || []).length })));
    if ((d.pending || []).length) st.appendChild(el('li', 'warn', T('wz.done_pending', { n: d.pending.length })));
    (d.failed || []).forEach((f) => st.appendChild(el('li', 'bad', (f.error || '') + '  ' + (f.id || ''))));
    (d.gaps || []).forEach((g) => st.appendChild(el('li', 'warn', g)));
    (d.errors || []).forEach((g) => st.appendChild(el('li', 'bad', g)));
    main.appendChild(st);
    const acts = el('div', 'wz-sumacts');
    const ok = el('button', 'wz-btn primary', T('wz.close')); ok.type = 'button';
    ok.addEventListener('click', () => { close(); if (O.onChanged) O.onChanged(); });
    acts.appendChild(ok);
    main.appendChild(acts);
    if (O.onChanged) O.onChanged();
  }

  function toast(s) { if (O && O.toast) O.toast(s); }

  window.PPWizard = { mount, open, close, isOpen };
})();
