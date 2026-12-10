/* Басты беттегі сынап көру сұрағы: жауапты таңдағанда дұрысы көрсетіледі. */
(function () {
  "use strict";
  var box = document.getElementById("demoQ");
  if (!box) return;
  var foot = document.getElementById("dqFoot");
  var opts = box.querySelectorAll(".dq-opt");
  var done = false;
  opts.forEach(function (b) {
    b.addEventListener("click", function () {
      if (done) return;
      done = true;
      var right = b.hasAttribute("data-right");
      opts.forEach(function (o) {
        if (o.hasAttribute("data-right")) o.classList.add("right");
      });
      if (!right) b.classList.add("wrong");
      foot.textContent = right ? "Дұрыс! Ойында осындай сұрақтар көп." : "Дұрыс жауап: Хан Тәңірі. Ойында тағы көп сұрақ бар.";
      setTimeout(function () {
        done = false;
        opts.forEach(function (o) { o.classList.remove("right", "wrong"); });
        foot.textContent = "Жауапты таңда";
      }, 4500);
    });
  });
})();
