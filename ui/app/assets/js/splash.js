(() => {
  'use strict';

  const idleMs = 600000;
  const splash = document.createElement('div');
  if (!splash.showPopover) return;
  splash.className = 'pp-splash';
  splash.setAttribute('popover', 'manual');

  let active = false;
  let timer;

  function show() {
    const dialogs = document.querySelectorAll('dialog:modal');
    const host = dialogs[dialogs.length - 1] || document.body;
    const frame = document.createElement('iframe');
    frame.title = I18N.t('splash.resume');
    frame.tabIndex = -1;
    frame.inert = true;
    frame.setAttribute('aria-hidden', 'true');
    frame.addEventListener('load', () => {
      const prompt = frame.contentDocument?.querySelector('.prompt');
      if (prompt) prompt.textContent = frame.title;
    }, {once: true});
    frame.src = 'index.html';
    splash.append(frame);
    host.append(splash);

    // A manual popover covers the current page without moving its focus.
    splash.showPopover();
    active = true;
  }

  function markActivity() {
    clearTimeout(timer);
    timer = setTimeout(show, idleMs);
  }

  function handleActivity(event) {
    if (!active) {
      markActivity();
      return;
    }

    // Touch events must keep their default to generate the wake click.
    if (!event.type.startsWith('touch')) event.preventDefault();
    event.stopImmediatePropagation();
    if (event.type !== 'click' || !event.composedPath().includes(splash)) return;

    splash.hidePopover();
    splash.replaceChildren();
    splash.remove();
    active = false;
    markActivity();
  }

  for (const type of ['keydown', 'keypress', 'keyup', 'beforeinput', 'pointerdown', 'pointerup',
                      'mousedown', 'mouseup', 'mousemove', 'touchstart', 'touchmove', 'touchend',
                      'wheel', 'contextmenu', 'click', 'auxclick', 'dblclick']) {
    window.addEventListener(type, handleActivity, {capture: true, passive: false});
  }

  document.addEventListener('DOMContentLoaded', markActivity);
})();
