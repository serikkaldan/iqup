/* IQUP оффлайн сайыс: экран (проектор) және пульт. Күй серверде, екеуі де polling арқылы синхрондалады. */
(function () {
  "use strict";
  var root = document.getElementById("live");
  if (!root) return;
  var MODE = root.dataset.mode;
  var csrf = document.querySelector('meta[name="csrf-token"]').content;
  var slides = [], slidesVersion = -1, state = null, shown = -1, shownKey = "";
  var deadline = null, beeped = false;
  var RING = 2 * Math.PI * 84;

  function api(url, body) {
    var o = { method: body ? "POST" : "GET", credentials: "same-origin", headers: { "Accept": "application/json" } };
    if (body) { o.headers["Content-Type"] = "application/json"; o.headers["X-CSRF-Token"] = csrf; o.body = JSON.stringify(body); }
    return fetch(url, o).then(function (r) { if (r.status === 401 || r.status === 403) { location.reload(); } return r.json(); });
  }
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = text;
    return e;
  }
  function loadSlides() {
    return api(root.dataset.slidesUrl).then(function (d) { slides = d.slides; slidesVersion = d.version; shown = -1; });
  }
  function act(action, extra) {
    var body = Object.assign({ action: action }, extra || {});
    return api(root.dataset.actionUrl, body).then(applyState);
  }
  function current() { return state ? slides[state.slide] : null; }
  function toggleTimer() {
    var s = current();
    if (!state || !s) return;
    if (state.timer.running) return act("timer_pause");
    return act("timer_start", { duration: s.time || 60 });
  }

  function applyState(st) {
    if (!st || st.error) return;
    var versionChanged = st.version !== slidesVersion;
    state = st;
    if (st.timer.running && st.timer.remaining !== null) { deadline = Date.now() + st.timer.remaining * 1000; }
    else { deadline = null; }
    if (versionChanged) return loadSlides().then(render);
    render();
  }
  function poll() {
    api(root.dataset.stateUrl).then(applyState).catch(function () {}).then(function () { setTimeout(poll, MODE === "screen" ? 700 : 1000); });
  }

  function timeLeft() {
    if (!state) return null;
    if (deadline) return Math.max(0, (deadline - Date.now()) / 1000);
    return state.timer.remaining;
  }

  /* ------------------------------------------------------------------ ЭКРАН */
  var ICONS = {
    q: '<svg viewBox="0 0 64 64" fill="none" stroke="#041E45" stroke-width="4" stroke-linecap="round"><circle cx="32" cy="22" r="10"/><path d="M14 58c2-12 9-18 18-18s16 6 18 18"/><path d="M8 14c0-5 3-8 7-8s7 3 7 7-6 5-6 9M16 26v1M48 10c0-4 3-6 6-6s6 2 6 6-5 4-5 7M55 21v1"/></svg>',
    s: '<svg viewBox="0 0 64 64" fill="#041E45"><rect x="6" y="40" width="9" height="18" rx="1"/><rect x="20" y="34" width="9" height="24" rx="1"/><rect x="34" y="28" width="9" height="30" rx="1"/><rect x="48" y="20" width="9" height="38" rx="1"/><path d="M6 30C22 28 38 20 52 8l-6-1 10-4-1 11-3-5C38 22 22 31 6 34z"/></svg>',
    t: '<svg viewBox="0 0 64 64" fill="none" stroke="#041E45" stroke-width="4" stroke-linejoin="round"><path d="M14 4h36M14 60h36M18 4c0 16 14 18 14 28S18 44 18 60M46 4c0 16-14 18-14 28s14 12 14 28"/><path d="M24 54c3-5 13-5 16 0z" fill="#041E45"/></svg>'
  };
  function strip(a, b, c) {
    var d = el("div", "s-strip");
    [[ICONS.q, a, "сұрақ"], [ICONS.s, b, "кезең"], [ICONS.t, c, "секунд"]].forEach(function (x) {
      var cell = el("div"); var ic = el("span"); ic.innerHTML = x[0];
      var txt = el("div"); var bb = el("b", null, x[1]); txt.appendChild(bb); txt.appendChild(el("span", null, x[2]));
      txt.className = ""; cell.appendChild(ic); cell.appendChild(txt); d.appendChild(cell);
    });
    return d;
  }
  function framed(slide) {
    var f = el("div", "s-frame"); var inner = el("div", "s-frame-inner");
    inner.appendChild(el("div", "s-rosette")); slide.appendChild(f); slide.appendChild(inner); return inner;
  }
  function logoImg() { var i = el("img"); i.src = root.dataset.logo; i.alt = "IQUP"; return i; }

  function questionSlide(box, s, reveal) {
    var q = el("div", "s-q" + (s.image_url ? " has-img" : "") + (s.text.length > 320 ? " xlong" : s.text.length > 150 ? " long" : ""));
    q.appendChild(el("div", "panel"));
    q.appendChild(el("div", "tag", s.stage_name + " · " + s.number + "-сұрақ"));
    var content = el("div", "content"); var left = el("div");
    left.appendChild(el("p", "qtext", s.number + ". " + s.text));
    if (s.options) {
      var ul = el("ul", "opts");
      s.options.forEach(function (o, i) {
        var li = el("li", reveal && i === s.correct_index ? "ok" : "", "ABCDEF"[i] + ". " + o); ul.appendChild(li);
      });
      left.appendChild(ul);
    } else if (reveal) {
      left.appendChild(el("div", "answer", s.answer));
    }
    if (reveal && s.explanation) left.appendChild(el("div", "expl", s.explanation));
    if (s.audio_url && !reveal) { var au = el("audio"); au.controls = true; au.src = s.audio_url; left.appendChild(au); }
    content.appendChild(left);
    if (s.image_url) { var img = el("img", "img"); img.src = s.image_url; img.alt = ""; content.appendChild(img); }
    q.appendChild(content);
    if (!reveal && s.can_bet) q.appendChild(el("div", "bet", "«+» — бәс: дұрыс болса +2, қате болса −1"));
    if (!reveal) {
      var t = el("div", "s-timer idle"); t.id = "screenTimer";
      t.innerHTML = '<svg viewBox="0 0 200 200"><circle class="track" cx="100" cy="100" r="84"/><circle class="prog" cx="100" cy="100" r="84"/></svg>';
      t.appendChild(el("div", "num", "T")); q.appendChild(t);
    }
    box.appendChild(q);
  }

  function scores() { return (state && state.scores) || []; }
  function boardSlide(box, title) {
    var inner = framed(box);
    inner.appendChild(el("h2", "s-head", title));
    var list = scores();
    if (!list.length) { var c = el("div", "s-center"); c.appendChild(el("p", "s-empty", "Командалар қосылмаған")); inner.appendChild(c); return; }
    var max = Math.max.apply(null, list.map(function (r) { return r.total; }).concat([1]));
    var b = el("div", "s-board");
    list.slice(0, 8).forEach(function (r, i) {
      var row = el("div", "row"); row.appendChild(el("div", "n", i + 1));
      var nm = el("div", null, r.name); if (r.university) { nm.appendChild(document.createElement("br")); nm.appendChild(el("span", "uni", r.university)); }
      row.appendChild(nm);
      var bar = el("div", "bar"); var fill = el("i"); fill.style.width = Math.max(2, 100 * r.total / max) + "%"; bar.appendChild(fill);
      row.appendChild(bar); row.appendChild(el("div", "s-pts", (Math.round(r.total * 10) / 10).toString()));
      b.appendChild(row);
    });
    inner.appendChild(b);
  }

  function renderScreen() {
    var box = document.getElementById("slide");
    var s = current();
    document.getElementById("blackout").classList.toggle("hidden", !state.blackout);
    var key = state.slide + "|" + slidesVersion + "|" + (s && (s.type === "scoreboard" || s.type === "final") ? JSON.stringify(state.scores) : "");
    if (key !== shownKey) {
      shownKey = key; shown = state.slide; beeped = false;
      box.innerHTML = "";
      if (!s) { box.appendChild(el("div", "s-center", "Слайд жоқ")); return; }
      var inner, c;
      switch (s.type) {
        case "cover":
          inner = framed(box); c = el("div", "s-center s-cover");
          var row = el("div", "logo-row"); row.appendChild(logoImg()); row.appendChild(el("div", "divider"));
          row.appendChild(el("div", "t", s.subtitle)); c.appendChild(row);
          c.appendChild(el("p", "s-title s-yellow", s.title)).classList.add("mt-4");
          c.lastChild.style.fontSize = "56px"; c.lastChild.style.marginTop = "70px";
          inner.appendChild(c); break;
        case "about":
          box.appendChild(el("h2", "s-head", "QUIZ ТУРАЛЫ"));
          box.appendChild(strip(s.questions, s.stage_count, s.time));
          var b = el("div", "s-body"); var ol = el("ul", "s-list");
          s.stages.forEach(function (x) { var li = el("li"); li.appendChild(el("span", null, x.n + ".")); li.append(x.name); ol.appendChild(li); });
          b.appendChild(ol); box.appendChild(b); box.appendChild(el("div", "s-band")); break;
        case "teams":
          inner = framed(box); c = el("div", "s-center");
          c.appendChild(el("h1", "s-title s-yellow", "Командалармен танысу кезеңі")).style.fontSize = "100px";
          var tw = el("div", "s-teams"); s.teams.forEach(function (t) { tw.appendChild(el("span", null, t)); });
          c.appendChild(tw); inner.appendChild(c); break;
        case "stage":
          box.appendChild(el("h2", "s-head", s.name));
          box.appendChild(strip(s.count, s.index, s.time));
          var body = el("div", "s-body", s.tagline);
          if (s.kind === "final") { body.textContent = s.rules; body.style.fontSize = "46px"; }
          box.appendChild(body); box.appendChild(el("div", "s-band")); break;
        case "question": questionSlide(box, s, false); break;
        case "answer": questionSlide(box, s, true); break;
        case "section":
          inner = framed(box); c = el("div", "s-center");
          c.appendChild(el("h1", "s-title s-yellow", s.title)).style.fontSize = "110px"; inner.appendChild(c); break;
        case "stage_mini":
          box.appendChild(el("h2", "s-head", s.stage_name));
          c = el("div", "s-center"); c.appendChild(el("p", "s-title", s.index + "-кезеңнің жауаптары")).style.fontSize = "80px";
          box.appendChild(c); box.appendChild(el("div", "s-band")); break;
        case "break":
          inner = framed(box); c = el("div", "s-center");
          c.appendChild(el("h1", "s-title s-yellow", s.text)).style.fontSize = "120px";
          c.appendChild(el("p", "s-title", "Үздік сторис байқауы — бізді белгілеп, сторис салыңыз!")).style.fontSize = "44px";
          c.lastChild.style.marginTop = "60px"; inner.appendChild(c); break;
        case "scoreboard": boardSlide(box, s.title); break;
        case "final":
          inner = framed(box); inner.appendChild(el("h2", "s-head", "Қорытынды"));
          var top = scores().slice(0, 3); var pod = el("div", "s-podium");
          [1, 0, 2].forEach(function (idx) {
            var r = top[idx]; var p = el("div", "p p" + (idx + 1));
            p.appendChild(el("b", null, (idx + 1) + ""));
            p.appendChild(el("div", "name", r ? r.name : "—"));
            p.appendChild(el("div", "s-pts", r ? (Math.round(r.total * 10) / 10) + " ұпай" : ""));
            pod.appendChild(p);
          });
          inner.appendChild(pod); break;
        case "thanks":
          inner = framed(box); c = el("div", "s-center s-cover");
          var r2 = el("div", "logo-row"); r2.appendChild(logoImg()); r2.appendChild(el("div", "divider"));
          r2.appendChild(el("div", "t", "Рахмет!")); c.appendChild(r2); inner.appendChild(c); break;
      }
    }
  }

  function tickScreen() {
    var t = document.getElementById("screenTimer"); var s = current();
    if (!t || !s || !state) return;
    var left = timeLeft();
    var num = t.querySelector(".num"); var ring = t.querySelector(".prog");
    ring.style.strokeDasharray = RING;
    if (left === null) { t.classList.add("idle"); num.textContent = s.time; ring.style.strokeDashoffset = 0; return; }
    t.classList.remove("idle");
    num.textContent = Math.ceil(left);
    ring.style.strokeDashoffset = RING * (1 - left / (s.time || 60));
    t.classList.toggle("danger", left <= 10);
    if (left <= 0 && !beeped && state.timer.running) { beeped = true; beep(); }
  }
  function beep() {
    try {
      var ctx = new (window.AudioContext || window.webkitAudioContext)();
      [0, 0.35, 0.7].forEach(function (d) {
        var o = ctx.createOscillator(); var g = ctx.createGain();
        o.frequency.value = 880; o.connect(g); g.connect(ctx.destination);
        g.gain.setValueAtTime(0.25, ctx.currentTime + d); g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + d + 0.3);
        o.start(ctx.currentTime + d); o.stop(ctx.currentTime + d + 0.3);
      });
    } catch (e) { /* дыбыс міндетті емес */ }
  }
  function fit() {
    var sl = document.getElementById("slide");
    var k = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
    sl.style.transform = "translate(-50%, -50%) scale(" + k + ")";
  }

  /* ------------------------------------------------------------------ ПУЛЬТ */
  function renderControl() {
    var s = current();
    document.querySelectorAll(".slide-btn").forEach(function (b) {
      var on = parseInt(b.dataset.goto, 10) === state.slide;
      if (on && !b.classList.contains("current")) b.scrollIntoView({ block: "nearest" });
      b.classList.toggle("current", on);
    });
    var title = document.getElementById("curTitle");
    if (title && s) title.textContent = (state.slide + 1) + ". " + (s.text || s.name || s.title || s.type);
  }
  function tickControl() {
    var d = document.getElementById("timerDisplay"); var st = document.getElementById("timerState");
    if (!d || !state) return;
    var left = timeLeft(); var s = current();
    d.textContent = left === null ? (s && s.time ? s.time : "--") : Math.ceil(left);
    st.textContent = state.timer.running ? "жүріп жатыр" : (left === null ? "дайын" : "кідіртілді");
  }

  function render() {
    if (!state) return;
    if (MODE === "screen") renderScreen(); else renderControl();
  }

  if (MODE === "screen") {
    window.addEventListener("resize", fit); fit();
    document.addEventListener("keydown", function (e) {
      var k = e.key;
      if (k === "ArrowRight" || k === " " || k === "PageDown" || k === "Enter") { e.preventDefault(); act("next"); }
      else if (k === "ArrowLeft" || k === "PageUp" || k === "Backspace") { e.preventDefault(); act("prev"); }
      else if (k === "t" || k === "T" || k === "е" || k === "Е") toggleTimer();
      else if (k === "r" || k === "R" || k === "к" || k === "К") act("timer_reset");
      else if (k === "b" || k === "B" || k === "и" || k === "И") act("blackout");
      else if (k === "f" || k === "F" || k === "а" || k === "А") {
        if (!document.fullscreenElement) document.documentElement.requestFullscreen().catch(function () {});
        else document.exitFullscreen();
      }
    });
    document.getElementById("slide").addEventListener("click", function () { act("next"); });
    setTimeout(function () { document.getElementById("hintBar").classList.add("fade"); }, 6000);
    setInterval(tickScreen, 200);
  } else {
    root.addEventListener("click", function (e) {
      var b = e.target.closest("[data-act],[data-goto]");
      if (!b) return;
      if (b.dataset.goto !== undefined) return act("goto", { slide: parseInt(b.dataset.goto, 10) });
      var a = b.dataset.act;
      if (a === "timer_toggle") return toggleTimer();
      if (a === "finish" && !window.confirm("Сайысты аяқталды деп белгілейсіз бе?")) return;
      act(a);
    });
    setInterval(tickControl, 250);
  }
  loadSlides().then(poll);
})();
