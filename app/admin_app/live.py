"""Оффлайн сайыс режимі: әкімші 5 кезеңдік ойынды жинап, экранға (проекторға) шығарады.

* /live                — сайыстар тізімі
* /live/<id>           — дайындау: сұрақтар, командалар
* /live/<id>/control   — пульт: слайд ауыстыру, таймер, ұпай енгізу (телефоннан да болады)
* /live/<id>/screen    — проекторға арналған толық экран (пернетақтамен де басқарылады)
Экран мен пульт сервер күйі арқылы синхрондалады (polling).
"""
import json
import random

from flask import abort, flash, jsonify, redirect, render_template, request, url_for

from iqup_common import db

STAGE_ICONS = {"test": "test", "open": "open", "final": "final"}


def _event(eid):
    ev = db.query("SELECT * FROM live_events WHERE id = %s", (eid,), one=True)
    if not ev:
        abort(404, description="Сайыс табылмады.")
    return ev


def build_slides(ev):
    stages = {s["stage"]: s for s in db.query("SELECT * FROM stages ORDER BY stage")}
    rows = db.query(
        """SELECT lq.stage, lq.position, q.* FROM live_questions lq JOIN questions q ON q.id = lq.question_id
           WHERE lq.event_id = %s ORDER BY lq.stage, lq.position, q.id""", (ev["id"],))
    teams = db.query("SELECT name FROM live_teams WHERE event_id = %s ORDER BY id", (ev["id"],))
    by_stage = {}
    for r in rows:
        by_stage.setdefault(r["stage"], []).append(r)
    order = sorted(by_stage)

    def stage_info(n):
        st = stages.get(n, {"name": f"{n}-кезең", "tagline": "", "rules": "", "kind": "open", "time_limit": 60})
        return st

    slides = [{"type": "cover", "title": ev["title"], "subtitle": ev["subtitle"]}]
    slides.append({"type": "about", "stages": [{"n": i + 1, "name": stage_info(s)["name"]} for i, s in enumerate(order)],
                   "questions": max((len(v) for v in by_stage.values()), default=0), "stage_count": len(order),
                   "time": max((stage_info(s)["time_limit"] for s in order), default=60)})
    if teams:
        slides.append({"type": "teams", "teams": [t["name"] for t in teams]})

    def q_payload(r, n):
        opts = r["options"] if not isinstance(r["options"], str) else json.loads(r["options"])
        return {"stage": r["stage"], "stage_name": stage_info(r["stage"])["name"], "number": n, "text": r["text"],
                "qtype": r["qtype"], "options": opts if r["qtype"] == "test" else None,
                "correct_index": r["correct_index"], "answer": (r["answer"] or "").split("|")[0],
                "explanation": r["explanation"], "image_url": r["image_url"], "audio_url": r["audio_url"]}

    def answers_block(stage_list, title):
        out = [{"type": "section", "title": title}]
        for s in stage_list:
            out.append({"type": "stage_mini", "stage_name": stage_info(s)["name"], "index": order.index(s) + 1})
            for n, r in enumerate(by_stage[s], start=1):
                out.append({"type": "answer", **q_payload(r, n)})
        out.append({"type": "scoreboard", "title": "Кезеңдер нәтижесі"})
        return out

    split = 3 if len(order) > 3 else len(order)
    for idx, s in enumerate(order):
        st = stage_info(s)
        slides.append({"type": "stage", "index": idx + 1, "name": st["name"], "tagline": st["tagline"],
                       "rules": st["rules"], "kind": st["kind"], "count": len(by_stage[s]), "time": st["time_limit"]})
        for n, r in enumerate(by_stage[s], start=1):
            slides.append({"type": "question", "time": st["time_limit"], "can_bet": st["kind"] == "final",
                           **q_payload(r, n)})
        if ev["reveal_mode"] == "after_stage":
            slides += answers_block([s], f"{st['name']}: жауаптар")
        elif idx + 1 == split and split < len(order):
            slides.append({"type": "break", "text": ev["break_text"]})
            slides += answers_block(order[:split], "Алғашқы кезеңдердегі сұрақтардың жауаптары")
    if ev["reveal_mode"] == "grouped":
        rest = order[split:] if split < len(order) else order
        slides += answers_block(rest, "Соңғы кезеңдердегі сұрақтардың жауаптары")
    slides.append({"type": "final", "title": "Қорытынды"})
    slides.append({"type": "thanks", "title": ev["title"]})
    for i, sl in enumerate(slides):
        sl["i"] = i
    return slides


def scoreboard(eid):
    rows = db.query(
        """SELECT t.id, t.name, un.short_name AS university, COALESCE(sum(s.points), 0)::float AS total,
                  COALESCE(json_object_agg(s.stage, s.points) FILTER (WHERE s.stage IS NOT NULL), '{}') AS by_stage
           FROM live_teams t LEFT JOIN live_scores s ON s.team_id = t.id
           LEFT JOIN universities un ON un.id = t.university_id
           WHERE t.event_id = %s GROUP BY t.id, un.short_name ORDER BY total DESC, t.id""", (eid,))
    return rows


def state_payload(ev):
    rem = None
    if ev["timer_running"] and ev["timer_ends_at"]:
        rem = db.query("SELECT GREATEST(0, EXTRACT(EPOCH FROM %s::timestamptz - now()))::float AS r",
                       (ev["timer_ends_at"],), one=True)["r"]
    elif ev["timer_remaining"] is not None:
        rem = ev["timer_remaining"]
    return {"slide": ev["current_slide"], "version": ev["version"], "blackout": ev["blackout"],
            "timer": {"running": ev["timer_running"], "remaining": rem}, "status": ev["status"],
            "scores": [{"name": r["name"], "university": r["university"], "total": r["total"],
                        "by_stage": r["by_stage"]} for r in scoreboard(ev["id"])]}


def register(app, admin_required):
    @app.get("/live")
    @admin_required
    def live_list():
        rows = db.query("""SELECT e.*, (SELECT count(*) FROM live_questions q WHERE q.event_id = e.id)::int AS questions,
                                  (SELECT count(*) FROM live_teams t WHERE t.event_id = e.id)::int AS teams
                           FROM live_events e ORDER BY e.id DESC""")
        return render_template("live_list.html", rows=rows)

    @app.post("/live/new")
    @admin_required
    def live_new():
        title = request.form.get("title", "").strip() or "IQUP интеллектуалды сайысы"
        ev = db.query("INSERT INTO live_events (title, subtitle) VALUES (%s, %s) RETURNING id",
                      (title, request.form.get("subtitle", "").strip() or "Интеллектуалды сайысы"), one=True)
        if request.form.get("autofill") == "1":
            _autofill(ev["id"], request.form.get("per_stage", 6, type=int))
        flash("Сайыс жасалды. Сұрақтар мен командаларды тексеріңіз.", "success")
        return redirect(url_for("live_setup", eid=ev["id"]))

    def _autofill(eid, per_stage):
        per_stage = max(1, min(per_stage or 6, 12))
        with db.transaction() as cur:
            cur.execute("DELETE FROM live_questions WHERE event_id = %s", (eid,))
            cur.execute("SELECT stage, kind FROM stages ORDER BY stage")
            for st in cur.fetchall():
                qtype = "test" if st["kind"] == "test" else "open"
                cur.execute("""SELECT id, theme FROM questions WHERE stage = %s AND qtype = %s AND is_active
                               AND mode IN ('both','offline')""", (st["stage"], qtype))
                rows = cur.fetchall()
                random.shuffle(rows)
                themes = {}
                for r in rows:
                    if r["theme"]:
                        themes.setdefault(r["theme"], []).append(r)
                if themes and len(sum(themes.values(), [])) >= len(rows) / 2:
                    best = max(themes.values(), key=len)
                    rows = best + [r for r in rows if r not in best]
                for pos, r in enumerate(rows[:per_stage], start=1):
                    cur.execute("INSERT INTO live_questions (event_id, question_id, stage, position) VALUES (%s,%s,%s,%s)",
                                (eid, r["id"], st["stage"], pos))

    @app.route("/live/<int:eid>", methods=["GET", "POST"])
    @admin_required
    def live_setup(eid):
        ev = _event(eid)
        if request.method == "POST":
            action = request.form.get("action")
            if action == "settings":
                db.query("""UPDATE live_events SET title=%s, subtitle=%s, reveal_mode=%s, break_text=%s,
                            version = version + 1 WHERE id=%s""",
                         (request.form.get("title", ev["title"]).strip() or ev["title"],
                          request.form.get("subtitle", "").strip() or ev["subtitle"],
                          request.form.get("reveal_mode") if request.form.get("reveal_mode") in ("grouped", "after_stage") else "grouped",
                          request.form.get("break_text", "").strip() or ev["break_text"], eid))
                flash("Баптаулар сақталды.", "success")
            elif action == "questions":
                chosen = []
                for qid in request.form.getlist("q"):
                    pos = request.form.get(f"pos_{qid}", type=int) or 99
                    chosen.append((int(qid), pos))
                with db.transaction() as cur:
                    cur.execute("DELETE FROM live_questions WHERE event_id = %s", (eid,))
                    if chosen:
                        cur.execute("SELECT id, stage FROM questions WHERE id = ANY(%s)", ([c[0] for c in chosen],))
                        stage_of = {r["id"]: r["stage"] for r in cur.fetchall()}
                        for qid, pos in sorted(chosen, key=lambda c: (stage_of.get(c[0], 0), c[1], c[0])):
                            if qid in stage_of:
                                cur.execute("INSERT INTO live_questions VALUES (%s, %s, %s, %s)", (eid, qid, stage_of[qid], pos))
                    cur.execute("UPDATE live_events SET version = version + 1 WHERE id = %s", (eid,))
                flash(f"{len(chosen)} сұрақ таңдалды.", "success")
            elif action == "autofill":
                _autofill(eid, request.form.get("per_stage", 6, type=int))
                db.query("UPDATE live_events SET version = version + 1 WHERE id = %s", (eid,))
                flash("Сұрақтар автоматты таңдалды.", "success")
            elif action == "add_team":
                name = request.form.get("name", "").strip()[:80]
                uni = request.form.get("university_id", type=int)
                if name:
                    db.query("INSERT INTO live_teams (event_id, name, university_id) VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                             (eid, name, uni))
                    db.query("UPDATE live_events SET version = version + 1 WHERE id = %s", (eid,))
            elif action == "del_team":
                db.query("DELETE FROM live_teams WHERE id = %s AND event_id = %s", (request.form.get("team_id", type=int), eid))
                db.query("UPDATE live_events SET version = version + 1 WHERE id = %s", (eid,))
            return redirect(url_for("live_setup", eid=eid) + "#" + (action or ""))
        stages = db.query("SELECT * FROM stages ORDER BY stage")
        questions = db.query(
            """SELECT q.id, q.stage, q.qtype, q.text, q.answer, q.theme, q.mode, q.image_url, q.audio_url, q.difficulty,
                      lq.position, (lq.question_id IS NOT NULL) AS chosen
               FROM questions q LEFT JOIN live_questions lq ON lq.question_id = q.id AND lq.event_id = %s
               WHERE q.is_active AND q.mode IN ('both','offline')
               ORDER BY q.stage, (lq.question_id IS NULL), lq.position, q.id""", (eid,))
        teams = db.query("""SELECT t.*, un.short_name FROM live_teams t LEFT JOIN universities un ON un.id = t.university_id
                            WHERE t.event_id = %s ORDER BY t.id""", (eid,))
        universities = db.query("SELECT id, short_name FROM universities WHERE is_active ORDER BY sort_order")
        return render_template("live_setup.html", ev=ev, stages=stages, questions=questions, teams=teams,
                               universities=universities, slides=build_slides(ev))

    @app.post("/live/<int:eid>/delete")
    @admin_required
    def live_delete(eid):
        db.query("DELETE FROM live_events WHERE id = %s", (eid,))
        flash("Сайыс өшірілді.", "info")
        return redirect(url_for("live_list"))

    @app.route("/live/<int:eid>/control", methods=["GET", "POST"])
    @admin_required
    def live_control(eid):
        ev = _event(eid)
        teams = db.query("SELECT * FROM live_teams WHERE event_id = %s ORDER BY id", (eid,))
        slides = build_slides(ev)
        stage_nos = sorted({s["stage"] for s in slides if s["type"] == "question"})
        if request.method == "POST":
            with db.transaction() as cur:
                for t in teams:
                    for st in stage_nos:
                        raw = request.form.get(f"s_{t['id']}_{st}", "").replace(",", ".").strip()
                        if raw == "":
                            cur.execute("DELETE FROM live_scores WHERE event_id=%s AND team_id=%s AND stage=%s", (eid, t["id"], st))
                            continue
                        try:
                            pts = round(float(raw), 1)
                        except ValueError:
                            continue
                        cur.execute("""INSERT INTO live_scores (event_id, team_id, stage, points) VALUES (%s,%s,%s,%s)
                                       ON CONFLICT (event_id, team_id, stage) DO UPDATE SET points = EXCLUDED.points""",
                                    (eid, t["id"], st, pts))
                cur.execute("UPDATE live_events SET version = version + 1 WHERE id = %s", (eid,))
            flash("Ұпайлар сақталды — экрандағы кесте жаңарды.", "success")
            return redirect(url_for("live_control", eid=eid))
        scores = {(r["team_id"], r["stage"]): r["points"] for r in
                  db.query("SELECT * FROM live_scores WHERE event_id = %s", (eid,))}
        stages = {s["stage"]: s for s in db.query("SELECT * FROM stages")}
        return render_template("live_control.html", ev=ev, teams=teams, slides=slides, stage_nos=stage_nos,
                               scores=scores, stages=stages)

    @app.get("/live/<int:eid>/screen")
    @admin_required
    def live_screen(eid):
        ev = _event(eid)
        return render_template("live_screen.html", ev=ev)

    @app.get("/live/<int:eid>/slides.json")
    @admin_required
    def live_slides(eid):
        ev = _event(eid)
        return jsonify(slides=build_slides(ev), version=ev["version"])

    @app.get("/live/<int:eid>/state")
    @admin_required
    def live_state(eid):
        return jsonify(state_payload(_event(eid)))

    @app.post("/live/<int:eid>/action")
    @admin_required
    def live_action(eid):
        data = request.get_json(silent=True) or {}
        action = data.get("action")
        with db.transaction() as cur:
            cur.execute("SELECT * FROM live_events WHERE id = %s FOR UPDATE", (eid,))
            ev = cur.fetchone()
            if not ev:
                abort(404)
            total = len(build_slides(ev))
            slide = ev["current_slide"]
            reset_timer = False
            if action in ("next", "prev", "goto"):
                if action == "next":
                    slide = min(total - 1, slide + 1)
                elif action == "prev":
                    slide = max(0, slide - 1)
                else:
                    slide = max(0, min(total - 1, int(data.get("slide", 0))))
                reset_timer = slide != ev["current_slide"]
                cur.execute("UPDATE live_events SET current_slide=%s, status='live', blackout=false WHERE id=%s", (slide, eid))
            if action == "timer_start":
                dur = data.get("duration")
                remaining = ev["timer_remaining"] if ev["timer_remaining"] is not None else dur
                if remaining:
                    cur.execute("""UPDATE live_events SET timer_running = true,
                                   timer_ends_at = now() + make_interval(secs => %s), timer_remaining = NULL WHERE id = %s""",
                                (float(remaining), eid))
            elif action == "timer_pause" and ev["timer_running"]:
                cur.execute("""UPDATE live_events SET timer_running = false,
                               timer_remaining = GREATEST(0, EXTRACT(EPOCH FROM timer_ends_at - now())) WHERE id = %s""", (eid,))
            elif action == "timer_reset" or reset_timer:
                cur.execute("UPDATE live_events SET timer_running=false, timer_ends_at=NULL, timer_remaining=NULL WHERE id=%s",
                            (eid,))
            elif action == "blackout":
                cur.execute("UPDATE live_events SET blackout = NOT blackout WHERE id = %s", (eid,))
            elif action == "finish":
                cur.execute("UPDATE live_events SET status = 'done' WHERE id = %s", (eid,))
            cur.execute("SELECT * FROM live_events WHERE id = %s", (eid,))
            ev = cur.fetchone()
        return jsonify(state_payload(ev))
