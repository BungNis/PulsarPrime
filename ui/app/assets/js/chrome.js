/* ===== PulsarPrime — shared chrome =====
   Top bar is solid while the page sits at the top and turns frosted (translucent
   + blur) once content scrolls under it. Works on every page: the bar is
   `.topbar`, the scroll area is `.scroll`. Include after the DOM (end of body). */
(function () {
  'use strict';
  var bar = document.querySelector('.topbar');
  var sc  = document.querySelector('.scroll');
  if (!bar || !sc) return;
  var on = false;
  function update() {
    var s = sc.scrollTop > 4;
    if (s !== on) { on = s; bar.classList.toggle('scrolled', s); }
  }
  sc.addEventListener('scroll', update, { passive: true });
  update();
})();
