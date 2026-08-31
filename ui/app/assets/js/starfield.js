/* Shared drifting, twinkling starfield.
   Requires a <canvas id="stars"> in the page. */
(function () {
  const cv = document.getElementById('stars');
  if (!cv) return;
  const ctx = cv.getContext('2d');
  let w, h, stars, dpr;

  function init() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    w = cv.width = innerWidth * dpr;
    h = cv.height = innerHeight * dpr;
    cv.style.width = innerWidth + 'px';
    cv.style.height = innerHeight + 'px';
    const count = Math.round((innerWidth * innerHeight) / 6500);
    stars = Array.from({ length: count }, () => ({
      x: Math.random() * w, y: Math.random() * h,
      r: (Math.random() * 1.3 + 0.2) * dpr,
      a: Math.random(), da: (Math.random() * 0.02 + 0.004),
      vx: (Math.random() - 0.5) * 0.04 * dpr, vy: (Math.random() - 0.5) * 0.04 * dpr,
      hue: Math.random() < 0.25 ? '200,225,255' : '255,255,255'
    }));
  }

  function tick() {
    ctx.clearRect(0, 0, w, h);
    for (const s of stars) {
      s.a += s.da; if (s.a > 1 || s.a < 0.1) s.da *= -1;
      s.x += s.vx; s.y += s.vy;
      if (s.x < 0) s.x = w; if (s.x > w) s.x = 0;
      if (s.y < 0) s.y = h; if (s.y > h) s.y = 0;
      ctx.beginPath();
      ctx.arc(s.x, s.y, s.r, 0, 7);
      ctx.fillStyle = 'rgba(' + s.hue + ',' + (s.a * 0.85).toFixed(2) + ')';
      ctx.fill();
    }
    requestAnimationFrame(tick);
  }

  init();
  tick();
  addEventListener('resize', init);
})();
