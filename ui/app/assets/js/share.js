/* ===== PulsarPrime — Share page =====
   Packs a campaign into ONE .ppcamp file a friend can import and play (menu ⋮ → Share).
   The checkboxes are the parts the backend knows how to pack (/api/campaigns/share/preview
   reports what each one weighs); ticking them only changes what goes in the file — nothing
   here ever writes to the campaign itself. The finished bundle is handed to the browser as a
   normal download, so "sharing" is just sending that file however you like. */
(function () {
  'use strict';

  const $ = (s, r = document) => r.querySelector(s);
  const T = (k, v) => (window.I18N ? I18N.t(k, v) : k);

  const params = new URLSearchParams(location.search);
  const id     = params.get('id') || '';
  const picks  = $('#picks'), totalEl = $('#share-total'), makeBtn = $('#share-make');

  let preview = null;                       // { parts:{part:{files,bytes}}, counts:{…} }

  function fmtBytes(b) {
    if (!b) return '—';
    if (b < 1024) return b + ' B';
    if (b < 1024 * 1024) return (b / 1024).toFixed(0) + ' KB';
    return (b / 1024 / 1024).toFixed(1) + ' MB';
  }
  function selected() {
    return [...picks.querySelectorAll('.pick')]
      .filter(p => p.querySelector('input').checked)
      .map(p => p.dataset.part);
  }

  // The per-part right-hand label: a count where one reads better than a size ("459 characters"),
  // otherwise just the weight. Sizes come from the backend, so they match what gets packed.
  function partLabel(part) {
    const p = (preview.parts || {})[part] || { files: 0, bytes: 0 };
    const c = preview.counts || {};
    const size = fmtBytes(p.bytes);
    if (part === 'npcs' && c.npcs)  return T('share.n_characters', { n: c.npcs }) + ' · ' + size;
    if (part === 'play' && c.turns) return T('share.n_turns',      { n: c.turns }) + ' · ' + size;
    return size;
  }
  function refresh() {
    if (!preview) return;
    const sel = selected();
    picks.querySelectorAll('.pick').forEach(p => {
      const part  = p.dataset.part;
      const empty = !((preview.parts || {})[part] || {}).files;
      p.querySelector('.pick-size').textContent = empty ? T('share.part_empty') : partLabel(part);
      p.classList.toggle('empty', empty);       // nothing to pack → dimmed, but still tickable
      p.classList.toggle('on', sel.indexOf(part) >= 0);
    });
    const bytes = sel.reduce((s, part) => s + (((preview.parts || {})[part] || {}).bytes || 0), 0);
    totalEl.textContent = sel.length ? T('share.total', { size: fmtBytes(bytes) }) : T('share.total_none');
    makeBtn.disabled = !sel.length;
  }

  // ---- SHAREKIT ② · the v2 page: kind · which world · the Wingman chat ----
  let v2 = false;
  const radio = (n) => (document.querySelector(`input[name="${n}"]:checked`) || {}).value;
  function v2Paint() {
    const kind = radio('v2kind') || 'world';
    const lock = preview.lock;
    const c = preview.counts || {};
    $('#v2-world-size').textContent = T('share.n_places', { n: c.places || 0 });
    $('#v2-camp-size').textContent = T('share.n_places', { n: c.places || 0 }) + ' · ' + T('share.n_characters', { n: (c.people || 0) + (c.pc ? 1 : 0) });
    $('#v2-wing-size').textContent = T('share.n_rounds', { n: c.rounds || 0 });
    $('#v2-from-slot').hidden = kind !== 'world';
    const lockIn = document.querySelector('input[name="v2from"][value="lock"]');
    lockIn.disabled = !lock;
    if (!lock && lockIn.checked) document.querySelector('input[name="v2from"][value="now"]').checked = true;
    if (!radio('v2from')) document.querySelector(`input[name="v2from"][value="${lock ? 'lock' : 'now'}"]`).checked = true;
    $('#v2-lock-desc').textContent = lock ? T('share.from_lock_desc', { n: lock.rounds || 0, when: new Date(lock.at).toLocaleString(I18N.lang === 'th' ? 'th-TH' : 'en-GB', { dateStyle: 'short', timeStyle: 'short' }) })
                                          : T('share.from_lock_none');
    $('#v2-lock-now').hidden = !!lock;
    document.querySelectorAll('#v2-kind .pick, #v2-from .pick').forEach((p) => p.classList.toggle('on', !!p.querySelector('input:checked')));
    $('#v2-wing-pick').classList.toggle('on', $('#v2-wing').checked);
    $('#v2-wing-slot').hidden = !(c.rounds > 0);
    totalEl.textContent = '';
    makeBtn.disabled = false;
  }
  function v2Show() {
    v2 = true;
    $('#v1-slot').hidden = true;
    ['#v2-kind-slot', '#v2-from-slot', '#v2-wing-slot'].forEach((s) => { $(s).hidden = false; });
    $('.share-lede').textContent = T('share.v2_lede');
    v2Paint();
  }
  ['#v2-kind', '#v2-from', '#v2-wing-slot'].forEach((s) => $(s).addEventListener('change', () => v2 && v2Paint()));
  $('#v2-lock-now').addEventListener('click', async (e) => {
    e.preventDefault();
    try {
      const r = await Store.worldLock(id);
      preview.lock = r.lock;
      document.querySelector('input[name="v2from"][value="lock"]').checked = true;
      toast(T('wm2.lock_done'));
    } catch (_e) { toast(T('wm2.lock_failed')); }
    v2Paint();
  });

  async function load() {
    $('#camp-name').textContent = id;
    try {
      preview = await Store.sharePreview(id);
    } catch (e) {
      toast(T('share.load_failed'));
      console.warn('[share] preview failed', e);
      makeBtn.disabled = true;
      PPUI.hideBoot();
      return;
    }
    $('#camp-name').textContent = preview.name || id;
    document.title = 'PulsarPrime · ' + T('share.page_title') + ' · ' + (preview.name || id);
    if (preview.engine === 'v2') v2Show(); else refresh();
    PPUI.hideBoot();
  }

  // Build the bundle, then hand it to the browser as a download.
  async function make() {
    const parts = v2 ? ['v2'] : selected();
    if (!parts.length) return;
    PPUI.btnBusy(makeBtn, true);
    try {
      const { blob, filename, size } = v2
        ? await Store.shareExportV2(id, { kind: radio('v2kind') || 'world', from: radio('v2from') || 'now', wing: $('#v2-wing').checked })
        : await Store.shareExport(id, parts);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url; a.download = filename;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);   // let the download start before releasing
      toast(T('share.made', { file: filename, size: fmtBytes(size) }));
    } catch (e) {
      toast(e.message || T('share.make_failed'));
      console.warn('[share] export failed', e);
    }
    PPUI.btnBusy(makeBtn, false);
  }

  picks.addEventListener('change', () => { if (!v2) refresh(); });
  makeBtn.addEventListener('click', make);

  // ---- toast ----
  let toastTimer;
  function toast(msg) {
    const t = $('#toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), 2600);
  }

  if (!id) { toast(T('share.no_campaign')); PPUI.hideBoot(); }
  else load();
})();
