/* ===== PulsarPrime — UI helpers (shared) =====
   Tiny loading-indicator helpers shared by every app page (menu / campaign / play /
   edit / settings). Two pieces, both leaning on CSS in app.css so the look stays
   consistent with the rest of the app:
     · btnBusy(btn, on, busyLabel) — put a button into / out of its loading state:
         disable it, swap its leading icon for a ring spinner (.loading), and
         optionally replace its label <span> text while it works.
     · hideBoot() — fade out and remove the per-page #boot-loader overlay once the
         page's first data load has settled. */
(function () {
  'use strict';

  // Toggle a button's busy state. Re-entrant-safe: repeated on/off calls are no-ops,
  // and the original label is remembered so off() always restores it.
  function btnBusy(btn, on, busyLabel) {
    if (!btn) return;
    const span = btn.querySelector('span');
    if (on) {
      if (btn.dataset.busy) return;               // already busy
      btn.dataset.busy = '1';
      btn.disabled = true;
      btn.classList.add('loading');
      if (span && busyLabel != null) { btn.dataset.lbl = span.textContent; span.textContent = busyLabel; }
    } else {
      btn.disabled = false;
      btn.classList.remove('loading');
      if (!btn.dataset.busy) return;
      delete btn.dataset.busy;
      if (span && btn.dataset.lbl != null) { span.textContent = btn.dataset.lbl; delete btn.dataset.lbl; }
    }
  }

  // Remove the boot overlay (call it once the page's initial load is done). Safe to call
  // when there is no overlay, and idempotent.
  function hideBoot() {
    const el = document.getElementById('boot-loader');
    if (!el || el.classList.contains('done')) return;
    el.classList.add('done');
    setTimeout(() => { if (el.parentNode) el.remove(); }, 350);
  }

  // ── AI connection status ──────────────────────────────────────────────────
  // A pill in the topbar (green online / red offline / amber checking) plus a
  // dismissible "API not connected" alert while offline. The authoritative source is
  // GET /api/ai/health (config check; ?probe=1 live-pings the model endpoints), and page
  // scripts nudge it from real AI calls: aiOnline() on a successful turn, aiTrouble()
  // (re-check) after a failed one.
  let aiState = 'checking';
  let aiDismissed = false;   // user closed the offline alert for the current offline spell

  function ensureStatusEls() {
    let pill = document.getElementById('ai-status');
    if (!pill) {
      const bar = document.querySelector('.topbar');
      if (bar) {
        pill = document.createElement('button');
        pill.type = 'button'; pill.id = 'ai-status'; pill.className = 'ai-status checking';
        pill.title = I18N.t('ai.pill_title');
        pill.innerHTML = '<span class="dot"></span><span class="lbl">' + I18N.t('ai.checking') + '</span>';
        pill.addEventListener('click', () => checkAiHealth(true));
        const actions = bar.querySelector('.actions');
        if (actions) actions.insertBefore(pill, actions.firstChild); else bar.appendChild(pill);
      }
    }
    let alert = document.getElementById('ai-offline-bar');
    if (!alert) {
      alert = document.createElement('div');
      alert.id = 'ai-offline-bar'; alert.className = 'ai-offline-bar'; alert.hidden = true;
      alert.innerHTML =
        '<span class="warn">⚠</span>' +
        '<span class="msg"><b>' + I18N.t('ai.alert_title') + '</b> — ' + I18N.t('ai.alert_body') + '</span>' +
        '<a href="settings.html">' + I18N.t('ai.settings') + '</a>' +
        '<button class="x" type="button" title="' + I18N.t('common.close') + '" aria-label="' + I18N.t('common.close') + '">×</button>';
      alert.querySelector('.x').addEventListener('click', () => { aiDismissed = true; alert.hidden = true; });
      (document.getElementById('menu-notices') || document.body).appendChild(alert);
    }
    return { pill, alert };
  }

  // state ∈ {online, offline, checking}. detail.missing = slot names not configured;
  // detail.reachable === false means configured but the endpoint didn't answer a probe.
  function setAiStatus(state, detail) {
    detail = detail || {};
    const { pill, alert } = ensureStatusEls();
    const prev = aiState; aiState = state;
    if (state === 'online' && prev !== 'online') aiDismissed = false;   // fresh spell → allow the alert again
    if (pill) {
      pill.classList.remove('online', 'offline', 'checking');
      pill.classList.add(state);
      const lbl = pill.querySelector('.lbl');
      if (lbl) lbl.textContent = state === 'online' ? I18N.t('ai.online')
                              : state === 'offline' ? I18N.t('ai.offline') : I18N.t('ai.checking');
    }
    if (alert) {
      const msg = alert.querySelector('.msg');
      if (state === 'offline' && msg) {
        const extra = (detail.missing && detail.missing.length)
          ? I18N.t('ai.not_configured', { slots: detail.missing.join(', ') })
          : (detail.reachable === false ? I18N.t('ai.unreachable') : '');
        msg.innerHTML = '<b>' + I18N.t('ai.alert_title') + '</b> — ' + I18N.t('ai.alert_body') + extra;
      }
      alert.hidden = !(state === 'offline' && !aiDismissed);
    }
  }

  // Ask the backend. probe=true also live-pings the model endpoints (slower; used on pill click).
  async function checkAiHealth(probe) {
    setAiStatus('checking');
    try {
      const r = await fetch('/api/ai/health' + (probe ? '?probe=1' : ''));
      const d = await r.json();
      setAiStatus(d.ok ? 'online' : 'offline', d);
      return d;
    } catch (e) {
      setAiStatus('offline', { reachable: false });   // couldn't even reach the engine
      return { ok: false, reachable: false };
    }
  }

  function aiOnline()  { if (aiState !== 'online') setAiStatus('online'); }   // a real AI turn succeeded
  function aiTrouble() { return checkAiHealth(true); }                        // a real AI turn failed → re-verify

  // Boot the pill on every page (ui.js loads at end of body, so the topbar already exists).
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => checkAiHealth(false));
  else checkAiHealth(false);

  // ---- campaign-name rules (mirror of campaign_name_reason() in web/app.py) ----
  // The name becomes a real folder, so it must be legal on Windows too — a campaign made here can
  // be zipped and opened on a Windows machine. This copy exists only so the player is told while
  // they type instead of after a round-trip; the SERVER is the authority and re-checks every time.
  const NAME_FORBIDDEN = '<>:"|?*/\\';
  const NAME_RESERVED = ['CON', 'PRN', 'AUX', 'NUL']
    .concat(['COM', 'LPT'].flatMap(p => Array.from({ length: 10 }, (_, i) => p + i)));
  const NAME_MAX = 80;

  // "" when the name is usable, else the same short code the backend returns.
  function nameReason(raw) {
    const name = (raw || '').trim();
    if (!name) return 'empty';
    if (name === '.' || name === '..') return 'bad-chars';
    for (const ch of name) {
      if (NAME_FORBIDDEN.includes(ch) || ch.charCodeAt(0) < 32) return 'bad-chars';
    }
    if (NAME_RESERVED.includes(name.split('.')[0].toUpperCase())) return 'reserved';
    if (name.endsWith('.')) return 'trailing-dot';   // Windows strips it silently → folder ≠ name
    if (name.length > NAME_MAX) return 'too-long';
    return '';
  }

  // A reason code (from nameReason or a backend `code`) → a translated sentence, or '' when the
  // code isn't a name reason at all. Endpoints return other codes too (import failures), and
  // I18N.t() echoes the key back when it's missing — so an unknown code must not reach it.
  const NAME_CODES = ['empty', 'bad-chars', 'reserved', 'trailing-dot', 'too-long'];
  function nameReasonText(code) {
    return NAME_CODES.includes(code) ? I18N.t('name.err_' + code.replace(/-/g, '_')) : '';
  }

  // ⏱️ "อีกนานแค่ไหน" — **ตัวเรนเดอร์ใบเดียว** ของทั้งแอป (2026-09-05-deadline).
  // เดิมกฎข้อนี้ถูกก๊อปไว้สองที่ (`play.js:upWhen` กับ `npcpanel.js:clocksWorld`) ซึ่งเป็นรูป
  // เดียวกับที่ `tests/when_bar_test.py` บังคับไว้แล้วว่า **หนึ่งความจริง หนึ่งตัวเรนเดอร์** —
  // สองใบที่ตกลงกันเองไม่ได้คือวิธีที่จอเคยโชว์ "4 ก.พ." คู่กับ "อีก 2 วัน" ที่ห่างกันเป็นเดือน.
  //
  // เกณฑ์เลือกหน่วย (เจ้านายเคาะ "เลือกหน่วยอัตโนมัติ"): 0 → "ถึงกำหนดแล้ว" · <60 นาที → นาที ·
  // <1 วัน → ชั่วโมง · ที่เหลือ → วัน
  // 🩸 `left_min` มาก่อน `days_left` เสมอ — เซิร์ฟเวอร์ส่งทั้งคู่เพื่อความเข้ากันได้ และถ้าอ่าน
  //    ตัวหยาบก่อน เคาน์ดาวน์ 4 ชั่วโมงจะอ่านออกมาเป็น "ถึงกำหนดแล้ว" = อาการเดิมเป๊ะบนจอ
  function dueText(e) {
    if (!e) return '';
    const m = (typeof e.left_min === 'number') ? e.left_min
            : (typeof e.days_left === 'number') ? e.days_left * 1440 : null;
    if (m === null) return '';
    // 🩸 เกณฑ์ต้องตัดที่ค่า **หลังปัด** ไม่ใช่ก่อนปัด: 1,432 นาที < 1,440 จึงเข้าสาขาชั่วโมง
    //    แล้วปัดออกมาเป็น "อีก 24 ชั่วโมง" ซึ่งไม่มีใครพูด — เจอบนจอจริงตอน P6 ไม่ใช่ในเทส
    //    (เทสป้อนเลขกลม ๆ 240/5760 จึงไม่มีทางเจอ) ⇒ ปัดก่อน แล้วค่อยเลื่อนขั้นถ้าเต็มหน่วย
    if (m <= 0) return I18N.t('play.up_now');
    if (m < 60) return I18N.t('play.up_mins').replace('{n}', String(Math.round(m)));
    const hrs = Math.round(m / 60);
    if (hrs < 24) return I18N.t('play.up_hours').replace('{n}', String(hrs));
    return I18N.t('play.up_days').replace('{n}', String(Math.round(m / 1440)));
  }

  // a picture file → a JPEG data-URL, at most 1024 a side ('' = unreadable) · the Wingman's attach and the menu's card import
  function shrinkPic(file) {
    return new Promise((ok) => {
      const url = URL.createObjectURL(file);
      const img = new Image();
      img.onload = () => {
        const k = Math.min(1, 1024 / Math.max(img.naturalWidth, img.naturalHeight));
        const c = document.createElement('canvas');
        c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k));
        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url); ok(c.toDataURL('image/jpeg', 0.88));
      };
      img.onerror = () => { URL.revokeObjectURL(url); ok(''); };
      img.src = url;
    });
  }

  window.PPUI = { shrinkPic, btnBusy, hideBoot, setAiStatus, checkAiHealth, aiOnline, aiTrouble,
                  nameReason, nameReasonText, dueText };
})();
