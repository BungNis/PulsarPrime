/* ===== PulsarPrime — ChatKit =====
   Stateless chat-rendering helpers shared by the two chat surfaces:
     · play.js   — the Play story chat        (POST /api/send)
     · edit.js   — the Wingman co-builder chat  (POST /api/build/send)
   Each screen owns its own threads / history / send / undo wiring; ChatKit only
   provides the pieces that are identical between them (bubble rendering, live
   streaming bubble, the SSE-over-POST reader, textarea autosize). Keeping these
   here means the co-builder chat moved out of Play doesn't duplicate the engine. */
(function () {
  'use strict';

  const renderMd = (text) => window.PPMarkdown.render(text);

  const ICON = {
    copy:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>',
    edit:  '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>',
    rewind: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M11 19 4 12l7-7"/><path d="M20 19l-7-7 7-7"/></svg>',
    branch: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10"/><path d="M18 9v2a4 4 0 0 1-4 4H8"/></svg>',
    regen: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/></svg>',
  };

  function actBtn(label, svg, onClick) {
    const btn = document.createElement('button');
    btn.className = 'act-btn'; btn.type = 'button'; btn.title = label;
    btn.innerHTML = svg + '<span>' + label + '</span>';
    btn.addEventListener('click', (e) => { e.stopPropagation(); onClick(); });
    return btn;
  }

  // Index of the AI reply that 'regenerate' acts on = the last AI message with a backend ref,
  // skipping any trailing system notes (build modes append a harvest note after the AI reply).
  function lastRegenAiIndex(arr) {
    for (let i = arr.length - 1; i >= 0; i--) {
      if (arr[i].role === 'note' || arr[i].role === 'skip') continue;   // the time summary sits under the prose it belongs to
      if (arr[i].role === 'ai' && (arr[i].tid != null || arr[i].bt != null)) return i;
      return -1;                                    // a user turn came after the last AI → not regenerable
    }
    return -1;
  }

  // Build one message row. `h` supplies the per-screen action handlers:
  //   { copy(m), edit(m, bubbleEl), regen(), rewind(m), canRewind(m), branch(m), canBranch(m) }
  //   — any may be omitted to hide that action. rewind/branch sit on a player line only, and only
  //   where their can* handler says the turn can be kept-to / forked from (Play).
  function bubbleRow(m, i, regenIdx, h) {
    h = h || {};
    const row = document.createElement('div');
    row.className = 'msg ' + (m.role === 'user' ? 'user' : m.role === 'note' ? 'note ai' : 'ai');
    const col = document.createElement('div'); col.className = 'msg-col';
    const b = document.createElement('div'); b.className = 'bubble';
    if (m.role === 'user' && m.cmd) { b.textContent = m.cmd; b.classList.add('cmd'); }   // 10-19 · a / command (▶ เล่นต่อ)
    else if (m.role === 'user') b.textContent = m.text;                  // user input verbatim (no markup)
    else if (m.role === 'note' && m.quiet) {                             // UIPASS A9 · nothing changed → a small ✓; press = the recap
      const q = document.createElement('button'); q.type = 'button'; q.className = 'note-quiet'; q.textContent = '✓';
      q.title = I18N.t('play.audi_nochange'); q.setAttribute('aria-label', I18N.t('play.audi_nochange')); q.setAttribute('aria-expanded', 'false');
      const full = document.createElement('div'); full.className = 'md'; full.hidden = true; full.innerHTML = renderMd(m.text);
      q.addEventListener('click', () => { full.hidden = !full.hidden; q.setAttribute('aria-expanded', String(!full.hidden)); });
      b.append(q, full);
    }
    else { b.innerHTML = renderMd(m.text); b.classList.add('md'); }      // AI / note → Markdown
    col.appendChild(b);
    if (m.role !== 'note') {
      const hasRef = (m.tid != null || m.bt != null);
      const acts = document.createElement('div'); acts.className = 'msg-actions';
      if (h.copy) acts.appendChild(actBtn(I18N.t('common.copy'), ICON.copy, () => h.copy(m)));
      if (hasRef && h.edit) acts.appendChild(actBtn(I18N.t('common.edit'), ICON.edit, () => h.edit(m, b)));
      if (m.role === 'user' && hasRef && h.rewind && (!h.canRewind || h.canRewind(m)))
        acts.appendChild(actBtn(I18N.t('play.rewind_here'), ICON.rewind, () => h.rewind(m)));
      // BRANCH 11-13 · fork the story here into a new timeline (a real campaign of its own).
      if (m.role === 'user' && hasRef && h.branch && (!h.canBranch || h.canBranch(m)))
        acts.appendChild(actBtn(I18N.t('play.branch_here'), ICON.branch, () => h.branch(m)));
      if (m.role === 'ai' && hasRef && i === regenIdx && h.regen)
        acts.appendChild(actBtn(I18N.t('common.regenerate'), ICON.regen, () => h.regen()));
      col.appendChild(acts);
    }
    row.appendChild(col);
    return row;
  }

  // Inline "edit this message" affordance over an existing bubble. `onSave(text)` persists;
  // it should resolve on success and reject on failure.
  function startEditMsg(m, b, onSave) {
    const col = b.parentNode;
    if (col.querySelector('.edit-area')) return;      // already editing
    const wrap = document.createElement('div'); wrap.className = 'edit-area';
    const ta = document.createElement('textarea'); ta.className = 'edit-ta'; ta.value = m.text;
    const bar = document.createElement('div'); bar.className = 'edit-bar';
    const cancel = document.createElement('button'); cancel.className = 'pg-btn ghost';   cancel.textContent = I18N.t('common.cancel');
    const save   = document.createElement('button'); save.className   = 'pg-btn primary'; save.textContent   = I18N.t('common.save');
    bar.append(cancel, save); wrap.append(ta, bar);
    b.style.display = 'none';
    col.insertBefore(wrap, b.nextSibling);
    const grow = () => { ta.style.height = 'auto'; ta.style.height = ta.scrollHeight + 'px'; };
    grow(); ta.focus();
    ta.addEventListener('input', grow);
    function close() { wrap.remove(); b.style.display = ''; }
    cancel.addEventListener('click', close);
    ta.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); close(); } });
    save.addEventListener('click', async () => {
      const txt = ta.value.trim();
      if (!txt || txt === m.text) { close(); return; }
      save.disabled = true;
      try { await onSave(txt); } catch (e) { save.disabled = false; throw e; }
    });
  }

  // A live AI bubble (typing dots until the first text arrives). `log` = the .chat-log element.
  // Is the scroll container within STICK px of the bottom? (i.e. the reader is "following" the stream)
  const STICK = 80;
  function nearBottom(el) {
    if (!el) return true;
    return (el.scrollHeight - el.scrollTop - el.clientHeight) < STICK;
  }

  // A streaming AI bubble. Renders Markdown live as chunks arrive (rAF-throttled so we don't re-parse
  // on every tiny chunk), and only sticks the view to the bottom when the reader is already there —
  // scroll up to read back mid-stream and you stay put (measured just before each DOM growth). scrollEl
  // is the scroll container (Play's #scroll / Edit's .edit-scroll); pass null to opt out of auto-scroll.
  function liveBubble(log, scrollEl) {
    const row = document.createElement('div');
    row.className = 'msg ai typing';
    row.innerHTML = '<div class="bubble"><i></i><i></i><i></i></div>';
    const stickIfFollowing = nearBottom(scrollEl);   // right after send the reader is at the bottom
    log.appendChild(row);
    if (stickIfFollowing && scrollEl) scrollEl.scrollTop = scrollEl.scrollHeight;
    const bub = row.querySelector('.bubble');
    let started = false, full = '', raf = 0;

    function paint() {
      raf = 0;
      const stick = nearBottom(scrollEl);            // measure against the pre-update layout
      bub.innerHTML = renderMd(full);
      if (stick && scrollEl) scrollEl.scrollTop = scrollEl.scrollHeight;
    }
    function schedule() { if (!raf) raf = requestAnimationFrame(paint); }
    function begin() { if (!started) { started = true; row.classList.remove('typing'); bub.classList.add('md'); full = ''; } }

    // flow(): the prose is let out at a reading pace instead of as fast as the model sends it (10-17: a whole
    // held draft landed in about a second). Paced by WORDS, 50-100 a second — Thai has no spaces, so the words
    // come from Intl.Segmenter; the rate climbs toward 100 as the backlog grows, so a long turn doesn't trail
    // far behind the model. A timer, not rAF: a tab in the background still drains (throttled ticks just let
    // out more per tick), so drain() can never hang on a hidden tab.
    let q = [], qWords = 0, tick = 0, last = 0, owed = 0, waiters = [];
    function flush() {
      if (tick) { clearInterval(tick); tick = 0; }
      if (q.length) { full += q.map(s => s.t).join(''); q = []; qWords = 0; }
      owed = 0;
      waiters.splice(0).forEach(r => r());
    }
    function step() {
      const now = performance.now();
      const rate = Math.min(FLOW_MAX, Math.max(FLOW_MIN, qWords / 1.5));
      owed += (now - last) / 1000 * rate; last = now;
      let out = '';
      while (q.length && (!q[0].w || owed >= 1)) {
        const s = q.shift();
        if (s.w) { owed -= 1; qWords -= 1; }
        out += s.t;
      }
      if (out) { full += out; paint(); }
      if (!q.length) { if (tick) { clearInterval(tick); tick = 0; } owed = 0; waiters.splice(0).forEach(r => r()); }
    }

    return {
      append(text) { begin(); flush(); full += text; schedule(); },
      flow(text) {
        begin();
        for (const s of words(text)) { q.push(s); if (s.w) qWords += 1; }
        if (!tick && q.length) { last = performance.now(); tick = setInterval(step, 30); step(); }
      },
      drain() { return q.length ? new Promise(r => waiters.push(r)) : Promise.resolve(); },
      set(text) {
        begin(); q = []; qWords = 0; flush(); full = text;
        const stick = nearBottom(scrollEl);
        bub.innerHTML = renderMd(full);
        if (stick && scrollEl) scrollEl.scrollTop = scrollEl.scrollHeight;
      },
      started() { return started; },
      remove() { if (raf) cancelAnimationFrame(raf); flush(); row.remove(); },
    };
  }
  const FLOW_MIN = 50, FLOW_MAX = 100;              // words per second
  const SEG = (typeof Intl !== 'undefined' && Intl.Segmenter) ? new Intl.Segmenter('th', { granularity: 'word' }) : null;
  function words(text) {                            // [{t, w}] — w: counts against the pace (spaces/punctuation ride free)
    if (SEG) return Array.from(SEG.segment(text), s => ({ t: s.segment, w: !!s.isWordLike }));
    const out = [];                                 // no Segmenter: ~4 characters a word
    for (let i = 0; i < text.length; i += 4) out.push({ t: text.slice(i, i + 4), w: /\S/.test(text.slice(i, i + 4)) });
    return out;
  }

  // SSE-over-POST reader (the endpoints are POST, so EventSource is out — we read the stream).
  async function streamPost(url, body, onEvent) {
    const form = typeof FormData !== 'undefined' && body instanceof FormData;   // 8F · a file upload streams the same way
    const r = await fetch(url, form ? { method: 'POST', body } : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    if (!r.ok || !r.body) {
      let e = {}; try { e = await r.json(); } catch (_x) { /* non-JSON */ }
      const err = new Error(e.error || ('HTTP ' + r.status));
      err.status = r.status;          // callers that must tell "refused" apart from "broke" read these
      err.code = e.error_code || '';  // (e.g. 409 turn_in_flight is a normal answer, not a failure)
      err.detail = e;
      throw err;
    }
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const frame = buf.slice(0, i); buf = buf.slice(i + 2);
        const line = frame.split('\n').find(l => l.startsWith('data:'));
        if (!line) continue;
        let data; try { data = JSON.parse(line.slice(5).trim()); } catch (_x) { continue; }
        onEvent(data);
      }
    }
  }

  function autosize(field, max) {
    field.style.height = 'auto';
    field.style.height = Math.min(field.scrollHeight, max || 160) + 'px';
  }

  async function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) { await navigator.clipboard.writeText(text); return; }
    const ta = document.createElement('textarea'); ta.value = text; document.body.appendChild(ta);
    ta.select(); document.execCommand('copy'); ta.remove();
  }

  window.PPChatKit = {
    renderMd, ICON, actBtn, lastRegenAiIndex, bubbleRow, startEditMsg, liveBubble, nearBottom,
    streamPost, autosize, copyText,
  };
})();
