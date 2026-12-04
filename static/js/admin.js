/* Әкімші панелі: сұрақ формасы, оффлайн пульт. */
(function () {
  "use strict";
  var form = document.getElementById("qform");
  if (form) {
    var qtype = form.querySelector("#qtype");
    var stage = form.querySelector("#stage");
    var sync = function () {
      var isTest = qtype.value === "test";
      form.querySelectorAll(".only-test").forEach(function (el) { el.classList.toggle("hidden", !isTest); });
      form.querySelectorAll(".only-open").forEach(function (el) { el.classList.toggle("hidden", isTest); });
    };
    qtype.addEventListener("change", sync);
    stage.addEventListener("change", function () {
      var kind = stage.options[stage.selectedIndex].dataset.kind;
      qtype.value = kind === "test" ? "test" : "open";
      sync();
    });
    sync();
    var add = document.getElementById("addOpt");
    if (add) add.addEventListener("click", function () {
      var list = document.getElementById("optList");
      var n = list.children.length;
      if (n >= 6) return;
      var row = list.children[0].cloneNode(true);
      row.querySelector("input[type=radio]").value = n;
      row.querySelector("input[type=radio]").checked = false;
      var inp = row.querySelector("input[name=options]");
      inp.value = ""; inp.placeholder = "ABCDEF"[n] + " нұсқасы";
      list.appendChild(row);
    });
  }
  // оффлайн сайыс: сұрақ таңдағанда реттік нөмір
  document.querySelectorAll(".qpick input[type=checkbox]").forEach(function (cb) {
    cb.addEventListener("change", function () { cb.closest(".qpick").classList.toggle("chosen", cb.checked); });
  });
})();
