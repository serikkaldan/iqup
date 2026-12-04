/* Ортақ шағын скрипттер (CSP: тек сыртқы файл). */
(function () {
  "use strict";
  // flash хабарламаларын жасыру
  document.querySelectorAll(".flash").forEach(function (el, i) {
    setTimeout(function () { el.style.transition = "opacity .4s"; el.style.opacity = "0"; setTimeout(function () { el.remove(); }, 450); }, 5000 + i * 400);
  });
  // data-confirm бар формалар әрекет алдында растау сұрайды
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (ev) { if (!window.confirm(form.dataset.confirm)) ev.preventDefault(); });
  });
  // data-p (пайыз) -> CSS айнымалысы (сақиналы диаграмма)
  document.querySelectorAll("[data-p]").forEach(function (el) { el.style.setProperty("--p", el.dataset.p + "%"); });
  // мобильді мәзір: сілтеме басылса жабылады
  var menu = document.querySelector(".menu-toggle");
  if (menu) document.querySelectorAll(".nav a").forEach(function (a) { a.addEventListener("click", function () { menu.open = false; }); });
  // видео: қозғалысты азайту баптауы
  var v = document.querySelector(".hero-video");
  if (v && window.matchMedia("(prefers-reduced-motion: reduce)").matches) v.pause();
})();
