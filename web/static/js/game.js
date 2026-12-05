// Game page logic
const chat    = document.getElementById('chat');
const input   = document.getElementById('input');
const btnSend = document.getElementById('btn-send');
const btnUndo = document.getElementById('btn-undo');
let busy = false;
let undoLeft = 0;
let stick = true;            // auto-follow the stream only while the user is parked at the bottom
let abortCtrl = null;        // AbortController for the in-flight /api/send (Stop button)
let lastUserText = '';       // most recent player input (for regenerate)

// Clean SVG icons (matches the Jarvis/PulsarPrime set — GPT/DeepSeek-style)
const ICON = {
  send:  '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 19V5M5 12l7-7 7 7"/></svg>',
  stop:  '<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2.5"/></svg>',
  edit:  '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M14 6l4 4"/></svg>',
  regen: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 5v6h-6"/></svg>',
  copy:  '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8"/></svg>',
  check: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12l5 5 9-10"/></svg>',
};

function setUndoBtn() {
  if (btnUndo) btnUndo.disabled = busy || undoLeft <= 0;
}

// ─── Send/Stop button state ───────────────────────────────────────────────────
function setSending(on) {
  busy = on;
  input.disabled = on;
  if (on) {
    btnSend.classList.add('stop'); btnSend.title = 'หยุด'; btnSend.innerHTML = ICON.stop;
    btnSend.onclick = stopGen; btnSend.disabled = false;
  } else {
    btnSend.classList.remove('stop'); btnSend.title = 'ส่ง'; btnSend.innerHTML = ICON.send;
    btnSend.onclick = () => sendMessage(); btnSend.disabled = false;
  }
  setUndoBtn();
}

function stopGen() { if (abortCtrl) abortCtrl.abort(); }

// ─── Stats ───────────────────────────────────────────────────────────────────
function renderPips(containerId, value) {
  const el = document.getElementById(containerId);
  if (!el) return;
  // a living character (value>0) always keeps at least one pip; full only at the top
  const pips = value <= 0 ? 0 : Math.min(10, Math.max(1, Math.ceil(value / 10)));
  el.innerHTML = Array.from({length:10}, (_,i) =>
    `<div class="stat-pip${i < pips ? ' filled' : ''}"></div>`
  ).join('');
}

function updateStats(s) {
  if (!s) return;
  const set = (id, val) => { const el=document.getElementById(id); if(el) el.textContent=val; };
  set('s-turn',     s.turn);
  set('s-hp',       s.hp);
  set('s-st',       s.stamina);
  set('s-mn',       s.mental);
  set('s-loc',      s.location || '—');
  set('s-laws',     s.laws);
  set('s-gdate',    s.gdate || '—');
  set('s-gtime',    s.gtime || '');
  set('s-items',    s.items);
  set('s-currency', s.currency);
  renderPips('s-hp-bar', s.hp);
  renderPips('s-st-bar', s.stamina);
  renderPips('s-mn-bar', s.mental);
  // PC name (hide chip + separator when empty)
  const pcEl = document.getElementById('s-pc');
  if (pcEl) {
    const has = !!s.pc;
    pcEl.textContent = s.pc || '';
    const w = document.getElementById('s-pc-wrap');
    if (w) w.style.display = has ? '' : 'none';
  }
  // Status effects (hide when none)
  const fxEl = document.getElementById('s-fx'), fxWrap = document.getElementById('s-fx-wrap');
  if (fxEl) {
    const fx = (s.fx && s.fx !== 'none') ? s.fx : '';
    fxEl.textContent = fx.replace(/\|/g, ', ');
    if (fxWrap) fxWrap.style.display = fx ? '' : 'none';
  }
  if (typeof s.undo === 'number') { undoLeft = s.undo; setUndoBtn(); }
}

// ─── Tracker drawer ───────────────────────────────────────────────────────────
function trackerOpen() {
  const p = document.getElementById('tracker-panel');
  return p && p.classList.contains('open');
}

function toggleTracker() {
  const p = document.getElementById('tracker-panel'), o = document.getElementById('tracker-overlay');
  if (!p) return;
  const open = p.classList.toggle('open');
  if (o) o.classList.toggle('open', open);
  if (open) loadTracker();
}

async function loadTracker() {
  const body = document.getElementById('tracker-body');
  if (!body) return;
  body.innerHTML = '<div class="tk-empty">กำลังโหลด…</div>';
  const row = (k, v) => v ? `<div class="tk-row"><span class="tk-k">${k}</span><span class="tk-v">${escapeHtml(String(v))}</span></div>` : '';
  const list = v => Array.isArray(v) ? v.filter(Boolean).join(' / ') : (v || '');
  const clean = v => (v && v !== 'none') ? v : '';
  try {
    const d = await (await fetch('/api/tracker')).json();
    if (d.empty) { body.innerHTML = '<div class="tk-empty">ยังไม่มีเทิร์น</div>'; return; }
    const x = d.decoded || {}, sm = d.summary || {};
    let h = `<div class="tk-turn">เทิร์น ${d.turn}</div>`;
    h += row('📅 วัน', x.date) + row('🕐 เวลา', x.time) + row('📍 ที่อยู่', x.location);
    h += row('❤ HP', x.hp) + row('⚡ ST', x.stamina) + row('🧠 MN', x.mental);
    h += row('✨ สถานะ', clean(x.fx)) + row('🎒 ของ', clean(x.inventory));
    h += row('👥 NPC', clean(x.npcs)) + row('⚖ กฎ', clean(x.laws));
    h += row('🔒 Chk', x.chk) + row('⚠ E', x.error);
    let s = row('การกระทำ', sm.player_action) + row('บทพูด', list(sm.key_dialogue))
          + row('โลกเปลี่ยน', list(sm.world_changes)) + row('ความรู้ใหม่', list(sm.new_knowledge))
          + row('โน้ต', sm.important_notes);
    if (s) h += `<div class="tk-sec">สรุปเทิร์น</div>${s}`;
    h += `<div class="tk-sec">สตริงดิบ</div><pre class="tk-raw">${escapeHtml(d.raw || '')}</pre>`;
    body.innerHTML = h;
  } catch (e) {
    body.innerHTML = `<div class="tk-empty">โหลดไม่ได้: ${e.message}</div>`;
  }
}

// ─── Render restored turns into the chat ─────────────────────────────────────
function renderTurns(turns) {
  turns.forEach(t => {
    if (t.player)   addMsg('user', t.player);
    if (t.narrator) addMsg('ai', t.narrator);
  });
}

// ─── Markdown (small built-in renderer, offline, no deps) ─────────────────────
function escapeHtml(s) {
  return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')
          .replace(/"/g,'&quot;').replace(/'/g,'&#39;');   // also neutralize quotes so a markdown
}                                                          // link URL can't break out of href="…"

function mdInline(s) {                 // s is already HTML-escaped
  // Pull inline `code` out first so its literal contents (which may contain * or **)
  // survive the unmatched-asterisk cleanup below untouched, then restore verbatim.
  // Sentinel  is a private-use char that cannot appear in escaped narration text.
  const codes = [];
  s = s.replace(/`([^`]+)`/g, function (_, c) { return '' + (codes.push(c) - 1) + ''; });
  s = s
    // emphasis requires non-space, non-asterisk boundaries (CommonMark-ish) so
    // stray math like "5 * 3" isn't italicized and a closer is actually needed.
    // Bold is ** only — __snake__ is left as-is so identifiers like __init__ stay literal.
    .replace(/\*\*([^*\s](?:[^*]*?[^*\s])?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*\s](?:[^*\n]*?[^*\s])?)\*/g, '<em>$1</em>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/\*\*?/g, '');             // drop any leftover unmatched * / ** so the LLM's unclosed
                                        // bold/italic never shows up as raw asterisks in the story
  return s.replace(/(\d+)/g, function (_, i) { return '<code>' + codes[i] + '</code>'; });
}

function mdToHtml(text) {
  const lines = escapeHtml(text).split('\n');
  let html = '', listType = null, inQuote = false;
  const closeList  = () => { if (listType) { html += `</${listType}>`; listType = null; } };
  const closeQuote = () => { if (inQuote) { html += '</blockquote>'; inQuote = false; } };
  for (const line of lines) {
    if (/^\s*([-*_])\1{2,}\s*$/.test(line)) { closeList(); closeQuote(); html += '<hr>'; continue; }
    const h = line.match(/^\s*(#{1,6})\s+(.*)$/);
    if (h) { closeList(); closeQuote(); const lv = h[1].length; html += `<h${lv}>${mdInline(h[2])}</h${lv}>`; continue; }
    const q = line.match(/^\s*&gt;\s?(.*)$/);   // '>' was HTML-escaped to '&gt;' above
    if (q) { closeList(); if (!inQuote) { html += '<blockquote>'; inQuote = true; } html += mdInline(q[1]) + '<br>'; continue; }
    closeQuote();
    const ul = line.match(/^\s*[-*+]\s+(.*)$/);
    if (ul) { if (listType !== 'ul') { closeList(); html += '<ul>'; listType = 'ul'; } html += `<li>${mdInline(ul[1])}</li>`; continue; }
    // ordered list: only START at "1." so a narration line like "1888. ลอนดอน…"
    // (year + period) isn't turned into a numbered item; once open, any number continues it.
    const ol = line.match(/^\s*(\d+)\.\s+(.*)$/);
    if (ol && (listType === 'ol' || ol[1] === '1')) {
      if (listType !== 'ol') { closeList(); html += '<ol>'; listType = 'ol'; }
      html += `<li>${mdInline(ol[2])}</li>`; continue;
    }
    closeList();
    if (/^\s*$/.test(line)) { html += '<br>'; continue; }
    html += mdInline(line) + '<br>';
  }
  closeList(); closeQuote();
  return html.replace(/(<br>)+$/, '');
}

// ─── Message Rendering ────────────────────────────────────────────────────────
function addMsg(role, text) {
  const wrap  = document.createElement('div');
  wrap.className = `msg ${role}`;
  const label  = document.createElement('div');
  label.className = 'msg-label';
  label.textContent = role === 'ai' ? 'Narrator' : 'You';
  const bubble = document.createElement('div');
  bubble.className = 'bubble';
  if (role === 'ai') { bubble._raw = text || ''; bubble.innerHTML = mdToHtml(bubble._raw); }
  else               { bubble.textContent = text; }   // user input stays plain (safe)
  wrap.appendChild(label);
  wrap.appendChild(bubble);
  chat.appendChild(wrap);
  scrollBottom();
  return bubble;
}

function addSystem(text, cls = '') {
  const el = document.createElement('div');
  el.className = `system-msg ${cls}`;
  el.textContent = text;
  chat.appendChild(el);
  scrollBottom();
  return el;
}

function addTyping() {
  const el = document.createElement('div');
  el.className = 'typing';
  el.id = 'typing-indicator';
  el.innerHTML = '<div class="typing-dots"><span></span><span></span><span></span></div><span>Narrator is writing…</span>';
  chat.appendChild(el);
  scrollBottom();
  return el;
}

function removeTyping() {
  const el = document.getElementById('typing-indicator');
  if (el) el.remove();
}

function atBottom() {
  return chat.scrollHeight - chat.scrollTop - chat.clientHeight < 80;
}

// Only follow new content when the user is parked at the bottom; if they scrolled
// up to read, leave the viewport where it is (force=true overrides, e.g. own send).
function scrollBottom(force) {
  if (force || stick) chat.scrollTop = chat.scrollHeight;
}

function scrollDown() {
  stick = true;
  chat.scrollTop = chat.scrollHeight;
  const b = document.getElementById('scroll-bottom');
  if (b) b.classList.remove('show');
}

chat.addEventListener('scroll', () => {
  stick = atBottom();
  const b = document.getElementById('scroll-bottom');
  if (b) b.classList.toggle('show', !stick);
});

// ─── Send Message ─────────────────────────────────────────────────────────────
async function sendMessage(textArg) {
  const text = (typeof textArg === 'string' ? textArg : input.value).trim();
  if (!text || busy) return;

  lastUserText = text;
  stick = true;                       // a fresh send jumps to and follows from the bottom
  setSending(true);
  if (typeof textArg !== 'string') { input.value = ''; input.style.height = 'auto'; }

  addMsg('user', text);
  refreshActions();
  scrollBottom(true);

  let aiBubble = null;
  let typing   = null;
  abortCtrl = new AbortController();

  try {
    const res = await fetch('/api/send', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({input: text}),
      signal: abortCtrl.signal,
    });

    if (!res.ok) throw new Error(`HTTP ${res.status}`);

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, {stream: true});

      const lines = buffer.split('\n');
      buffer = lines.pop();

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        let data;
        try { data = JSON.parse(line.slice(6)); } catch { continue; }

        if (data.type === 'auditor_start') {
          const el = addSystem(`⚙ Turn ${data.turn} — Auditor processing…`);
          el.id = 'auditor-status';
        }
        else if (data.type === 'auditor_ok') {
          const s = document.getElementById('auditor-status');
          if (s) s.remove();
          if (data.new_law) {
            addSystem(`⚖ New law: ${data.new_law.law_name || data.new_law.law_id}`, 'law');
          }
          typing = addTyping();
        }
        else if (data.type === 'auditor_fail') {
          const s = document.getElementById('auditor-status');
          if (s) s.remove();
          addSystem('⚠ Auditor offline — fallback mode', 'fail');
          typing = addTyping();
        }
        else if (data.type === 'narrator_chunk') {
          if (typing) { removeTyping(); typing = null; }
          if (!aiBubble) aiBubble = addMsg('ai', '');
          aiBubble._raw = (aiBubble._raw || '') + data.text;
          aiBubble.innerHTML = mdToHtml(aiBubble._raw);
          scrollBottom();
        }
        else if (data.type === 'done') {
          removeTyping();
          updateStats(data.stats);
          if (trackerOpen()) loadTracker();
        }
      }
    }
  } catch(e) {
    removeTyping();
    if (e.name === 'AbortError') {                 // user hit Stop — server finalized the partial turn
      addSystem('⏹ หยุดการตอบแล้ว');
      try { updateStats(await (await fetch('/api/state')).json()); } catch (_) {}
    } else {
      addSystem(`✗ Error: ${e.message}`, 'fail');
    }
  }

  abortCtrl = null;
  setSending(false);
  refreshActions();
  input.focus();
}

// ─── Edit / Regenerate (last turn) ────────────────────────────────────────────
// Echo is server-stateful: each turn mutates the campaign. So "edit my message" and
// "regenerate" both = roll the last turn back via /api/undo, then resend (edited or same).
function lastUserDomText() {
  const us = chat.querySelectorAll('.msg.user .bubble');
  return us.length ? (us[us.length - 1].textContent || '') : '';
}

function refreshActions() {
  chat.querySelectorAll('.msg .actions').forEach(a => a.remove());
  if (busy) return;                                // no action bars while streaming
  const users = chat.querySelectorAll('.msg.user');
  const ais   = chat.querySelectorAll('.msg.ai');
  if (users.length) addActionBar(users[users.length - 1], 'user');
  if (ais.length)   addActionBar(ais[ais.length - 1], 'ai');
}

function addActionBar(msgEl, role) {
  if (msgEl.querySelector('.actions')) return;
  const bar = document.createElement('div');
  bar.className = 'actions';
  if (role === 'ai') {
    bar.innerHTML = `<button class="act-btn act-copy" title="คัดลอก">${ICON.copy}</button>`
                  + `<button class="act-btn act-regen" title="ให้ตอบใหม่">${ICON.regen}</button>`;
    bar.querySelector('.act-copy').onclick  = (e) => copyMsg(msgEl, e.currentTarget);
    bar.querySelector('.act-regen').onclick = regenerate;
  } else {
    bar.innerHTML = `<button class="act-btn act-edit" title="แก้ไขข้อความ">${ICON.edit}</button>`;
    bar.querySelector('.act-edit').onclick = () => startEdit(msgEl);
  }
  msgEl.appendChild(bar);
}

function copyMsg(msgEl, btn) {
  const bubble = msgEl.querySelector('.bubble');
  const text = (bubble && (bubble._raw || bubble.textContent)) || '';
  const done = () => { const o = btn.innerHTML; btn.innerHTML = ICON.check; setTimeout(() => (btn.innerHTML = o), 1100); };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(done).catch(() => {});
  } else {
    const ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    try { document.execCommand('copy'); done(); } catch (_) {}
    document.body.removeChild(ta);
  }
}

async function rollbackLastTurn() {
  const r = await (await fetch('/api/undo', { method: 'POST' })).json();
  if (!r.ok) throw new Error(r.error || 'undo failed');
  chat.innerHTML = '';
  renderTurns(r.turns || []);
  updateStats(r.stats);
}

async function regenerate() {
  if (busy) return;
  if (undoLeft <= 0) { addSystem('ไม่มีเทิร์นให้ตอบใหม่', 'fail'); return; }
  const text = lastUserDomText() || lastUserText;
  setSending(true);
  try { await rollbackLastTurn(); }
  catch (e) { addSystem(`✗ ${e.message}`, 'fail'); setSending(false); refreshActions(); return; }
  setSending(false);
  if (text) sendMessage(text); else refreshActions();
}

function startEdit(msgEl) {
  if (busy) return;
  if (undoLeft <= 0) { addSystem('แก้ไขได้เฉพาะเทิร์นล่าสุด (ไม่มีเทิร์นให้ย้อน)', 'fail'); return; }
  const bubble = msgEl.querySelector('.bubble');
  const actionsBar = msgEl.querySelector('.actions');
  const box = document.createElement('div');
  box.className = 'edit-box';
  box.innerHTML = '<textarea class="edit-area"></textarea>'
    + '<div class="edit-actions"><button class="btn-ghost">ยกเลิก</button>'
    + '<button class="btn-primary">ส่งใหม่</button></div>';
  const ta = box.querySelector('.edit-area');
  ta.value = bubble.textContent || '';
  if (actionsBar) actionsBar.style.display = 'none';
  bubble.replaceWith(box);
  const grow = () => { ta.style.height = 'auto'; ta.style.height = ta.scrollHeight + 'px'; };
  ta.focus(); grow();
  ta.addEventListener('input', grow);
  ta.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); box.querySelector('.btn-primary').click(); }
    if (e.key === 'Escape') box.querySelector('.btn-ghost').click();
  });
  box.querySelector('.btn-ghost').onclick = () => {
    box.replaceWith(bubble);
    if (actionsBar) actionsBar.style.display = '';
  };
  box.querySelector('.btn-primary').onclick = async () => {
    const v = ta.value.trim();
    if (!v) return;
    setSending(true);
    try { await rollbackLastTurn(); }
    catch (e) { addSystem(`✗ ${e.message}`, 'fail'); setSending(false); refreshActions(); return; }
    setSending(false);
    sendMessage(v);
  };
}

// ─── Undo / Rewind ────────────────────────────────────────────────────────────
async function undoTurn() {
  if (busy || undoLeft <= 0) return;
  if (!confirm('ย้อนกลับ 1 เทิร์น? เทิร์นล่าสุดจะถูกลบถาวร (กดซ้ำเพื่อย้อนต่อได้)')) return;

  setSending(true);
  try {
    const res  = await fetch('/api/undo', { method: 'POST' });
    const data = await res.json();
    if (!data.ok) throw new Error(data.error || 'undo failed');
    chat.innerHTML = '';
    addSystem(`↩ ย้อนเทิร์น ${data.undone_turn} แล้ว — เหลือย้อนได้ ${data.undo_left} เทิร์น`);
    renderTurns(data.turns || []);
    updateStats(data.stats);
    if (trackerOpen()) loadTracker();
  } catch (e) {
    addSystem(`✗ ย้อนไม่ได้: ${e.message}`, 'fail');
  }
  setSending(false);
  refreshActions();
  scrollBottom(true);
  input.focus();
}

// ─── Input Handling ───────────────────────────────────────────────────────────
input.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

input.addEventListener('input', () => {
  input.style.height = 'auto';                       // measure true content height (consistent every time)
  input.style.height = Math.min(input.scrollHeight, 120) + 'px';
});

document.addEventListener('keydown', e => {           // Esc closes the tracker drawer
  if (e.key === 'Escape' && trackerOpen()) toggleTracker();
});

// ─── Init ─────────────────────────────────────────────────────────────────────
window.addEventListener('DOMContentLoaded', async () => {
  updateStats(STATS);
  setSending(false);                  // normalize send button (idle ↑) + wire its onclick

  // Restore this campaign's chat history (all date files, newest 100 turns)
  try {
    const res  = await fetch('/api/history');
    const data = await res.json();
    if (data.turns && data.turns.length > 0) {
      addSystem('— กู้ประวัติการเล่นแล้ว —');
      data.turns.forEach(t => {
        if (t.player)   { addMsg('user', t.player); lastUserText = t.player; }
        if (t.narrator) addMsg('ai', t.narrator);
      });
    } else {
      addSystem('— เริ่มเล่นใหม่ — พิมพ์เพื่อเริ่ม —');
    }
  } catch(e) {
    addSystem('— พร้อม —');
  }

  refreshActions();
  scrollBottom(true);
  input.focus();
});
