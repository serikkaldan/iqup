/* IQUP онлайн ойыны: кезең кіріспесі -> сұрақтар (таймер) -> кезең қорытындысы -> нәтиже.
   Ойын күйі серверде сақталады; бұл скрипт тек көрсетеді және жауапты жібереді. */
(function () {
  "use strict";
  var root = document.getElementById("game");
  if (!root) return;
  var view = document.getElementById("view");
  var csrf = document.querySelector('meta[name="csrf-token"]').content;
  var URLS = { state: root.dataset.stateUrl, answer: root.dataset.answerUrl, ack: root.dataset.ackUrl };
  var KEYS = ["A", "B", "C", "D", "E", "F"];
  var CIRC = 2 * Math.PI * 37;
  var timerHandle = null;
  var busy = false;

  /* ---------- фондық музыка: «шоу» (кіріспе/қорытынды) және «ойлану» (сұрақ) плейлистері ---------- */
  var bgm = document.getElementById("bgm");
  var musicBtn = document.getElementById("musicBtn");
  var BASE_VOL = 0.35;
  var musicWanted = true;
  try { musicWanted = localStorage.getItem("iqup_music") !== "off"; } catch (e) { /* storage жоқ */ }
  function list(attr) { return bgm && bgm.dataset[attr] ? bgm.dataset[attr].split(",").filter(Boolean) : []; }
  var custom = bgm ? (bgm.dataset.custom || "") : "";
  var pools = { show: list("show"), think: list("think") };
  var idx = { show: Math.floor(Math.random() * 5), think: Math.floor(Math.random() * 3) };
  var mood = "show", targetVol = BASE_VOL, fadeHandle = null, started = false;

  function nextSrc(m) {
    if (custom) return custom;
    var p = pools[m]; if (!p.length) return "";
    idx[m] = (idx[m] + 1) % p.length;
    return p[idx[m]];
  }
  function fadeTo(vol, ms, done) {
    if (!bgm) return;
    if (fadeHandle) clearInterval(fadeHandle);
    var from = bgm.volume, t0 = Date.now();
    fadeHandle = setInterval(function () {
      var k = Math.min(1, (Date.now() - t0) / ms);
      bgm.volume = Math.max(0, Math.min(1, from + (vol - from) * k));
      if (k >= 1) { clearInterval(fadeHandle); fadeHandle = null; if (done) done(); }
    }, 40);
  }
  function startSrc(src) {
    if (!src) return;
    bgm.src = src; bgm.loop = !!custom; bgm.volume = 0;
    var p = bgm.play();
    if (p && p.catch) p.catch(function () { started = false; });
    started = true;
    fadeTo(targetVol, 700);
  }
  function setUi() {
    if (!musicBtn) return;
    musicBtn.setAttribute("aria-pressed", musicWanted ? "true" : "false");
    musicBtn.classList.toggle("off", !musicWanted);
    musicBtn.title = musicWanted ? "Музыканы өшіру" : "Музыканы қосу";
  }
  function musicPlay() {
    if (!bgm || !musicWanted) return;
    if (!started || !bgm.src) { startSrc(nextSrc(mood)); return; }
    var p = bgm.play(); if (p && p.catch) p.catch(function () {});
    fadeTo(targetVol, 400);
  }
  function musicPause() { if (bgm) { if (fadeHandle) clearInterval(fadeHandle); bgm.pause(); } }
  var switching = false;
  function musicVolume(v) { targetVol = v; if (bgm && !bgm.paused && !switching) fadeTo(v, 400); }
  // кезең ауысқанда әуен түрін ауыстыру (бір түр ішінде трек жалғаса береді)
  function musicMood(m) {
    if (!bgm || m === mood) return;
    mood = m;
    if (custom || !musicWanted || bgm.paused) { started = started && !!custom; return; }
    switching = true;
    fadeTo(0, 450, function () { switching = false; startSrc(nextSrc(m)); });
  }
  if (bgm) bgm.addEventListener("ended", function () { if (musicWanted) startSrc(nextSrc(mood)); });
  if (musicBtn) {
    musicBtn.addEventListener("click", function () {
      musicWanted = !musicWanted;
      try { localStorage.setItem("iqup_music", musicWanted ? "on" : "off"); } catch (e) { /* elide */ }
      setUi();
      if (musicWanted) musicPlay(); else musicPause();
    });
    setUi();
  }
  document.addEventListener("pointerdown", function first() { musicPlay(); document.removeEventListener("pointerdown", first); });
  document.addEventListener("visibilitychange", function () { if (document.hidden) musicPause(); else if (musicWanted && started) musicPlay(); });

  function api(url, body) {
    var opts = { method: body ? "POST" : "GET", headers: { "Accept": "application/json" }, credentials: "same-origin" };
    if (body) {
      opts.headers["Content-Type"] = "application/json";
      opts.headers["X-CSRF-Token"] = csrf;
      opts.body = JSON.stringify(body);
    }
    return fetch(url, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (data) {
        if (!r.ok) { var e = new Error(data.error || ("HTTP " + r.status)); e.status = r.status; throw e; }
        return data;
      });
    });
  }

  function tpl(id) { return document.getElementById(id).content.cloneNode(true); }
  function f(node, name) { return node.querySelector('[data-f="' + name + '"]'); }
  function stopTimer() { if (timerHandle) { clearInterval(timerHandle); timerHandle = null; } }

  function setTrack(stage) {
    var spans = document.querySelectorAll("#stageTrack span");
    var passed = true;
    spans.forEach(function (s) {
      var n = parseInt(s.dataset.stage, 10);
      s.classList.remove("done", "current");
      if (n === stage) { s.classList.add("current"); passed = false; }
      else if (passed) s.classList.add("done");
    });
  }

  function showError(msg) {
    stopTimer();
    view.innerHTML = "";
    var box = document.createElement("div");
    box.className = "intro-card";
    var p = document.createElement("p"); p.textContent = msg;
    var b = document.createElement("button"); b.className = "btn btn-yellow"; b.textContent = "Қайталау";
    b.addEventListener("click", load);
    box.appendChild(p); box.appendChild(b); view.appendChild(box);
  }

  /* ---------- анимациялар ---------- */
  var REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function wait(ms) { return new Promise(function (res) { setTimeout(res, ms); }); }
  // ағымдағы карточка шығып кетеді, содан кейін келесісі кіреді
  function leave() {
    var cur = view.firstElementChild;
    if (!cur || REDUCED) return Promise.resolve();
    cur.classList.add("leaving");
    return wait(320);
  }
  function stagger(list, step) {
    Array.prototype.forEach.call(list, function (el, i) { el.style.animationDelay = (120 + i * step) + "ms"; });
  }
  // кезең басталар алдында 3-2-1 кері санақ
  function countdown(stageName) {
    if (REDUCED) return Promise.resolve();
    var o = document.createElement("div"); o.className = "countdown";
    var cap = document.createElement("div"); cap.className = "cd-cap"; cap.textContent = stageName;
    var num = document.createElement("div"); num.className = "cd-num";
    o.appendChild(cap); o.appendChild(num); document.body.appendChild(o);
    var steps = ["3", "2", "1", "Бастадық!"];
    var p = Promise.resolve();
    steps.forEach(function (t, i) {
      p = p.then(function () {
        num.textContent = t;
        num.classList.toggle("go", i === steps.length - 1);
        num.classList.remove("tick"); void num.offsetWidth; num.classList.add("tick");
        return wait(i === steps.length - 1 ? 650 : 720);
      });
    });
    return p.then(function () { o.classList.add("out"); return wait(250); }).then(function () { o.remove(); });
  }

  function flash(text, kind) {
    var o = document.createElement("div"); o.className = "feedback" + (kind ? " " + kind : "");
    var d = document.createElement("div"); d.textContent = text; o.appendChild(d);
    document.body.appendChild(o);
    return new Promise(function (res) { setTimeout(function () { o.remove(); res(); }, 650); });
  }

  function load() {
    busy = false;
    return api(URLS.state).then(render).catch(function (e) {
      if (e.status === 401) { location.href = "/login"; return; }
      showError(e.message || "Байланыс қатесі");
    });
  }

  function render(st) {
    stopTimer();
    if (st.phase === "finished") { musicPause(); location.href = st.redirect; return; }
    setTrack(st.stage);
    view.innerHTML = "";
    if (st.phase === "intro") return renderIntro(st);
    if (st.phase === "question") return renderQuestion(st);
    if (st.phase === "summary") return renderSummary(st);
  }

  function renderIntro(st) {
    musicMood("show"); musicVolume(BASE_VOL);
    var n = tpl("tplIntro");
    f(n, "eyebrow").textContent = st.stage_index + "-кезең / " + st.stage_total;
    f(n, "name").textContent = st.stage_name;
    f(n, "rules").textContent = st.rules;
    f(n, "count").textContent = st.count;
    f(n, "time").textContent = st.time_limit;
    n.querySelector('[data-action="start"]').addEventListener("click", function (ev) {
      ev.currentTarget.disabled = true;
      // кері санақ аяқталғанда ғана сервер таймерді іске қосады — уақыт жоғалмайды
      leave().then(function () { return countdown(st.stage_index + "-кезең · " + st.stage_name); })
        .then(function () { return api(URLS.ack, { kind: "intro", stage: st.stage }); })
        .then(load).catch(function (e) { showError(e.message); });
    });
    view.appendChild(n);
    view.querySelector('[data-action="start"]').focus();
  }

  function renderQuestion(st) {
    var n = tpl("tplQuestion");
    f(n, "stage").textContent = st.stage_index + "-кезең · " + st.stage_name;
    f(n, "pos").textContent = st.position + " / " + st.count;
    f(n, "text").textContent = st.text;
    if (st.image_url) { var img = f(n, "image"); img.src = st.image_url; img.classList.remove("hidden"); }
    if (st.audio_url) {
      var au = f(n, "audio"); au.src = st.audio_url; au.classList.remove("hidden");
      au.addEventListener("play", musicPause);
      au.addEventListener("pause", musicPlay);
      au.addEventListener("ended", musicPlay);
    }
    musicMood("think");
    musicVolume(BASE_VOL * 0.75);
    var betBox = f(n, "bet");
    if (st.can_bet) betBox.classList.remove("hidden");
    var selected = null;

    function payload() {
      var body = { answer_id: st.answer_id, bet: st.can_bet && betBox.querySelector("input").checked };
      if (st.qtype === "test") body.option = selected; else body.answer = input.value;
      return body;
    }
    function submit(auto) {
      if (busy) return; busy = true; stopTimer();
      view.querySelectorAll("button, input").forEach(function (el) { el.disabled = true; });
      api(URLS.answer, payload())
        .then(function (res) {
          var late = auto || res.timed_out;
          return Promise.all([flash(late ? "Уақыт бітті" : "Жауап қабылданды ✓", late ? "late" : "ok"), leave()]);
        })
        .then(load)
        .catch(function (e) { busy = false; showError(e.message); });
    }

    var input = n.querySelector("#answerInput");
    if (st.qtype === "test" && st.options) {
      var box = f(n, "options");
      st.options.forEach(function (opt, i) {
        var b = document.createElement("button");
        b.type = "button"; b.className = "option";
        var k = document.createElement("span"); k.className = "key"; k.textContent = KEYS[i] || (i + 1);
        var t = document.createElement("span"); t.textContent = opt;
        b.appendChild(k); b.appendChild(t);
        b.addEventListener("click", function () {
          selected = i;
          box.querySelectorAll(".option").forEach(function (o) { o.classList.remove("selected"); });
          b.classList.add("selected");
          setTimeout(function () { submit(false); }, 250);
        });
        box.appendChild(b);
      });
    } else {
      var form = f(n, "openForm");
      form.classList.remove("hidden");
      form.addEventListener("submit", function (ev) { ev.preventDefault(); submit(false); });
    }

    view.appendChild(n);
    stagger(view.querySelectorAll(".option"), 70);
    if (input && st.qtype !== "test") input.focus();

    // таймер: сервер берген қалған уақыт бойынша
    var timer = view.querySelector('[data-f="timer"]');
    var ring = timer.querySelector(".prog");
    var secEl = timer.querySelector(".t");
    ring.style.strokeDasharray = CIRC;
    var deadline = Date.now() + st.remaining * 1000;
    function tick() {
      var left = Math.max(0, (deadline - Date.now()) / 1000);
      secEl.textContent = Math.ceil(left);
      ring.style.strokeDashoffset = CIRC * (1 - left / st.time_limit);
      timer.classList.toggle("warn", left <= st.time_limit * 0.34 && left > 5);
      timer.classList.toggle("danger", left <= 5);
      if (left <= 0) submit(true);
    }
    tick();
    timerHandle = setInterval(tick, 200);
  }

  function renderSummary(st) {
    musicMood("show");
    musicVolume(BASE_VOL);
    var n = tpl("tplSummary");
    f(n, "eyebrow").textContent = "Кезең қорытындысы";
    f(n, "title").textContent = st.stage_name + ": " + st.correct + " / " + st.count + " дұрыс";
    f(n, "sub").textContent = "Кезеңде жиналған ұпай: " + st.points + ". Жауапқа келіспесеңіз, ойыннан кейін апелляция бере аласыз.";
    var list = f(n, "list");
    st.items.forEach(function (it) {
      var row = document.createElement("div");
      row.className = "summary-item " + (it.is_correct ? "ok" : "bad");
      var num = document.createElement("div"); num.className = "n"; num.textContent = it.position;
      var mid = document.createElement("div");
      var q = document.createElement("div"); q.className = "q"; q.textContent = it.text;
      var a = document.createElement("div"); a.className = "a";
      a.append("Дұрыс жауап: ");
      var b = document.createElement("b"); b.textContent = it.correct_answer; a.appendChild(b);
      a.append(" · Сіздің жауап: " + (it.timed_out && !it.your_answer ? "уақыт бітті" : (it.your_answer || "—")) + (it.bet ? " (+бәс)" : ""));
      mid.appendChild(q); mid.appendChild(a);
      var p = document.createElement("div"); p.className = "pts" + (it.points < 0 ? " neg" : "");
      p.textContent = (it.points > 0 ? "+" : "") + it.points;
      row.appendChild(num); row.appendChild(mid); row.appendChild(p);
      list.appendChild(row);
    });
    var btn = n.querySelector('[data-action="next"]');
    btn.textContent = st.final ? "Қорытынды нәтижені көру →" : "Келесі кезеңге өту →";
    btn.addEventListener("click", function () {
      btn.disabled = true;
      leave().then(function () { return api(URLS.ack, { kind: "summary", stage: st.stage }); })
        .then(load).catch(function (e) { showError(e.message); });
    });
    view.appendChild(n);
    stagger(view.querySelectorAll(".summary-item"), 80);
  }

  document.addEventListener("keydown", function (ev) {
    if (busy || ev.target.tagName === "INPUT") return;
    var idx = KEYS.indexOf(ev.key.toUpperCase());
    if (idx < 0 && /^[1-6]$/.test(ev.key)) idx = parseInt(ev.key, 10) - 1;
    var opts = view.querySelectorAll(".option");
    if (idx >= 0 && opts[idx]) opts[idx].click();
  });

  document.getElementById("finishForm").addEventListener("submit", function (ev) {
    if (!window.confirm("Ойынды қазір аяқтайсыз ба? Жауап берілмеген сұрақтарға ұпай берілмейді.")) ev.preventDefault();
  });

  load();
})();
