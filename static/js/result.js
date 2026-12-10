/* Ойын соңындағы анимация: жалпы ұпай санауы, сақина, конфетти. */
(function () {
  "use strict";
  var box = document.getElementById("finale");
  if (!box) return;
  var score = parseInt(box.dataset.score, 10) || 0;
  var max = parseInt(box.dataset.max, 10) || 1;
  var pct = parseInt(box.dataset.pct, 10) || 0;
  var reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var out = document.getElementById("fScore");
  var ring = box.querySelector(".prog");
  var C = 2 * Math.PI * 88;
  ring.style.strokeDasharray = C;
  ring.style.strokeDashoffset = C;
  document.body.classList.add("no-scroll");
  // URL-ден fresh белгісін алып тастау: бетті жаңартқанда анимация қайталанбайды
  try { history.replaceState(null, "", location.pathname + location.hash); } catch (e) { /* elide */ }

  function close() {
    box.classList.add("out");
    document.body.classList.remove("no-scroll");
    setTimeout(function () { box.remove(); }, 400);
  }
  document.getElementById("finaleClose").addEventListener("click", close);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") close(); });

  var dur = reduced ? 0 : Math.min(2600, 900 + Math.abs(score) * 90);
  var t0 = null;
  function ease(t) { return 1 - Math.pow(1 - t, 3); }
  function frame(ts) {
    if (t0 === null) t0 = ts;
    var k = dur ? Math.min(1, (ts - t0) / dur) : 1;
    var e = ease(k);
    out.textContent = Math.round(score * e);
    ring.style.strokeDashoffset = C * (1 - (pct / 100) * e);
    if (k < 1) requestAnimationFrame(frame);
    else { box.classList.add("done"); if (pct >= 40 && !reduced) confetti(); }
  }
  setTimeout(function () { requestAnimationFrame(frame); }, reduced ? 0 : 500);

  function confetti() {
    var cv = document.getElementById("confetti");
    var ctx = cv.getContext("2d");
    var W = cv.width = window.innerWidth, H = cv.height = window.innerHeight;
    var colors = ["#FFD21F", "#FFFFFF", "#5FB4FF", "#2B63F0", "#FFE680"];
    var parts = [];
    for (var i = 0; i < 160; i++) {
      parts.push({ x: W / 2, y: H * 0.42, vx: (Math.random() - 0.5) * 16, vy: -Math.random() * 15 - 4,
        w: 6 + Math.random() * 8, h: 4 + Math.random() * 6, r: Math.random() * 6, vr: (Math.random() - 0.5) * 0.3,
        c: colors[i % colors.length] });
    }
    var start = performance.now();
    (function tick(now) {
      ctx.clearRect(0, 0, W, H);
      parts.forEach(function (p) {
        p.vy += 0.38; p.vx *= 0.99; p.x += p.vx; p.y += p.vy; p.r += p.vr;
        ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.r); ctx.fillStyle = p.c;
        ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h); ctx.restore();
      });
      if (now - start < 3500) requestAnimationFrame(tick); else ctx.clearRect(0, 0, W, H);
    })(start);
  }
})();
