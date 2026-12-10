"""IQUP — қатысушыларға арналған сайт (https://lab.local)."""
import os
import pathlib
from functools import wraps

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template,
                   request, send_from_directory, session, url_for)
from psycopg2 import errors as pg_errors
from werkzeug.security import generate_password_hash

from iqup_common import db, migrate, throttle, web
from iqup_common.scoring import DIFFICULTIES, level_info
from iqup_common.security import (EMAIL_RE, configure_app, safe_next,
                                  validate_password)
from iqup_common.web import register_common

from . import game as engine

BASE = pathlib.Path(__file__).resolve().parent
STATIC_DIR = os.getenv("STATIC_DIR", str(BASE.parent.parent / "static"))
MEDIA_DIR = os.getenv("MEDIA_DIR", str(BASE.parent.parent / "media"))
APPEAL_WINDOW_DAYS = 7
SURVEY_INTENTS = ["Келесі сайысқа міндетті түрде қатысамын", "Досыма ұсынамын",
                  "Әзірге білмеймін", "Қайта қатыспаймын"]


def create_app():
    app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static",
                template_folder=str(BASE / "templates"))
    configure_app(app, cookie_name="iqup_session", secret_env="SECRET_KEY")
    register_common(app)
    migrate.run(db.PRIMARY_DB_URL)

    # ------------------------------------------------------------ көмекшілер
    def current_user():
        if "user" in g:
            return g.user
        uid = session.get("user_id")
        g.user = None
        if uid:
            g.user = db.query(
                """SELECT u.id, u.email, u.full_name, u.role, u.rating, u.university_id, u.is_blocked,
                          u.password_hash, un.short_name AS university, un.code AS university_code
                   FROM users u LEFT JOIN universities un ON un.id = u.university_id
                   WHERE u.id = %s""", (uid,), one=True)
            if (g.user is None or g.user["is_blocked"]
                    or session.get("fp") != throttle.session_fingerprint(g.user["password_hash"])):
                session.clear()
                g.user = None
        return g.user

    def start_session(uid, password_hash):
        session.clear()
        session["user_id"] = uid
        session["fp"] = throttle.session_fingerprint(password_hash)
        session.permanent = True

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if current_user() is None:
                if request.path.startswith("/api/"):
                    return jsonify(error="Жүйеге кіріңіз"), 401
                flash("Алдымен жүйеге кіріңіз.", "info")
                return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)
        return wrapped

    @app.context_processor
    def _inject_user():
        try:
            user = current_user()
        except db.DatabaseUnavailable:
            user = None
        return {"current_user": user}

    @app.get("/media/<path:filename>")
    def media(filename):  # әзірлеу режимі үшін; Docker-де nginx тікелей береді
        return send_from_directory(MEDIA_DIR, filename, max_age=3600)

    # ------------------------------------------------------------ ашық беттер
    @app.get("/")
    def index():
        stats = db.query(
            """SELECT (SELECT count(*) FROM users WHERE role = 'user')::int AS users,
                      (SELECT count(*) FROM games WHERE status = 'finished')::int AS games,
                      (SELECT count(*) FROM questions WHERE is_active)::int AS questions,
                      (SELECT count(*) FROM universities WHERE is_active)::int AS universities""",
            read=True, one=True)
        top = db.query("""SELECT r.*, un.logo_url FROM university_ranking r JOIN universities un ON un.id = r.id
                          ORDER BY r.rating_points DESC, r.avg_rating DESC, r.sort_order LIMIT 3""", read=True)
        stages = db.query("SELECT * FROM stages ORDER BY stage", read=True)
        unis = db.query("SELECT id, code, short_name, logo_url FROM universities WHERE is_active ORDER BY sort_order", read=True)
        news = db.query("""SELECT slug, title, summary, cover_url, happened_on, created_at FROM news
                           WHERE is_published ORDER BY happened_on DESC NULLS LAST, id DESC LIMIT 3""", read=True)
        return render_template("index.html", stats=stats, top=top, stages=stages, unis=unis, news=news)

    @app.get("/rules")
    def rules():
        stages = db.query("SELECT * FROM stages ORDER BY stage", read=True)
        from iqup_common.scoring import LEVELS
        return render_template("rules.html", stages=stages, levels=LEVELS)

    @app.get("/rating")
    def rating():
        tab = request.args.get("tab", "universities")
        unis = db.query(
            """SELECT r.*, un.logo_url FROM university_ranking r JOIN universities un ON un.id = r.id
               ORDER BY r.rating_points DESC, r.avg_rating DESC, r.sort_order""", read=True)
        players = db.query(
            """SELECT u.id, u.full_name, u.rating, un.short_name AS university, un.code AS uni_code,
                      un.id AS uni_id, un.logo_url,
                      (SELECT count(*) FROM games g WHERE g.user_id = u.id AND g.status = 'finished')::int AS games
               FROM users u LEFT JOIN universities un ON un.id = u.university_id
               WHERE u.role = 'user' AND NOT u.is_blocked
               ORDER BY u.rating DESC, u.created_at LIMIT 100""", read=True)
        uni_code = request.args.get("uni")
        if uni_code:  # ескі сілтемелер университет бетіне бағытталады
            return redirect(url_for("university_page", code=uni_code), code=301)
        uni_players = None
        if uni_code:
            uni_players = db.query(
                """SELECT u.full_name, u.rating,
                          (SELECT count(*) FROM games g WHERE g.user_id = u.id AND g.status = 'finished')::int AS games
                   FROM users u JOIN universities un ON un.id = u.university_id
                   WHERE un.code = %s AND u.role = 'user' AND NOT u.is_blocked
                   ORDER BY u.rating DESC LIMIT 100""", (uni_code,), read=True)
        return render_template("rating.html", tab=tab, unis=unis, players=players,
                               uni_code=uni_code, uni_players=uni_players)

    @app.get("/university/<code>")
    def university_page(code):
        ranking = db.query(
            """SELECT r.*, un.logo_url, un.logo_wide_url, un.description, un.founded, un.website, un.city, un.is_active
               FROM university_ranking r JOIN universities un ON un.id = r.id
               ORDER BY r.rating_points DESC, r.avg_rating DESC, r.sort_order""", read=True)
        uni = next((u for u in ranking if u["code"] == code), None)
        if not uni or not uni["is_active"]:
            abort(404)
        position = ranking.index(uni) + 1
        players = db.query(
            """SELECT u.full_name, u.rating,
                      (SELECT count(*) FROM games g WHERE g.user_id = u.id AND g.status = 'finished')::int AS games
               FROM users u WHERE u.university_id = %s AND u.role = 'user' AND NOT u.is_blocked
               ORDER BY u.rating DESC LIMIT 20""", (uni["id"],), read=True)
        user = current_user()
        join_state, pending_uni = "guest", None
        if user:
            if user["university_id"] == uni["id"]:
                join_state = "member"
            else:
                pend = db.query(
                    """SELECT r.university_id, un.short_name FROM university_requests r
                       JOIN universities un ON un.id = r.university_id
                       WHERE r.user_id = %s AND r.status = 'pending'""", (user["id"],), one=True)
                if pend and pend["university_id"] == uni["id"]:
                    join_state = "pending"
                elif pend:
                    join_state, pending_uni = "pending_other", pend["short_name"]
                else:
                    join_state = "can_join"
        return render_template("university.html", uni=uni, position=position, total=len(ranking),
                               players=players, join_state=join_state, pending_uni=pending_uni)

    @app.get("/events")
    def events():
        items = db.query("SELECT * FROM events WHERE is_published ORDER BY event_date DESC NULLS LAST, id DESC",
                         read=True)
        news = db.query("""SELECT slug, title, summary, cover_url, happened_on, created_at FROM news
                           WHERE is_published ORDER BY happened_on DESC NULLS LAST, id DESC LIMIT 60""", read=True)
        return render_template("events.html", events=items, news=news)

    @app.get("/news/<slug>")
    def news_detail(slug):
        item = db.query("""SELECT n.*, e.title AS event_title, e.slug AS event_slug FROM news n
                           LEFT JOIN events e ON e.id = n.event_id WHERE n.slug = %s AND n.is_published""",
                        (slug,), read=True, one=True)
        if not item:
            abort(404)
        more = db.query("""SELECT slug, title, summary, cover_url, happened_on, created_at FROM news
                           WHERE is_published AND id <> %s ORDER BY happened_on DESC NULLS LAST, id DESC LIMIT 3""",
                        (item["id"],), read=True)
        return render_template("news_detail.html", item=item, more=more)

    @app.get("/events/<slug>")
    def event_detail(slug):
        ev = db.query("SELECT * FROM events WHERE slug = %s AND is_published", (slug,), read=True, one=True)
        if not ev:
            abort(404, description="Мұндай сайыс табылмады.")
        venue = db.query("SELECT * FROM venues ORDER BY id LIMIT 1", read=True, one=True)
        return render_template("event_detail.html", ev=ev, venue=venue)

    @app.get("/contacts")
    def contacts():
        venues = db.query("SELECT * FROM venues ORDER BY id", read=True)
        return render_template("contacts.html", venues=venues)

    # ------------------------------------------------------------ тіркелу / кіру
    @app.route("/register", methods=["GET", "POST"])
    def register():
        if current_user():
            return redirect(url_for("profile"))
        universities = db.query("SELECT id, code, short_name, full_name FROM universities WHERE is_active ORDER BY sort_order",
                                read=True)
        form = request.form
        if request.method == "POST":
            if form.get("website"):  # бот-тұзақ: адам бұл жасырын өрісті толтырмайды
                abort(400, description="Сұраныс қабылданбады.")
            if throttle.is_blocked("register"):
                abort(429, description="Бұл желіден тіркелу әрекеттері тым көп. Біраздан соң қайталаңыз.")
            full_name = form.get("full_name", "").strip()
            email = form.get("email", "").strip().lower()
            password = form.get("password", "")
            uni_id = form.get("university_id", type=int)
            note = form.get("student_note", "").strip()[:200]
            errors = []
            if not (3 <= len(full_name) <= 120):
                errors.append("Аты-жөніңізді толық жазыңыз (3–120 таңба).")
            if not EMAIL_RE.match(email):
                errors.append("Email дұрыс емес.")
            pw_err = validate_password(password)
            if pw_err:
                errors.append(pw_err)
            if password != form.get("password2", ""):
                errors.append("Құпиясөздер сәйкес келмейді.")
            if uni_id and uni_id not in {u["id"] for u in universities}:
                errors.append("Университет табылмады.")
            if not errors:
                try:
                    with db.transaction() as cur:
                        cur.execute(
                            """INSERT INTO users (email, password_hash, full_name) VALUES (%s, %s, %s)
                               RETURNING id""",
                            (email, generate_password_hash(password), full_name))
                        uid = cur.fetchone()["id"]
                        if uni_id:
                            cur.execute(
                                "INSERT INTO university_requests (user_id, university_id, student_note) VALUES (%s, %s, %s)",
                                (uid, uni_id, note or None))
                except pg_errors.UniqueViolation:
                    errors.append("Бұл email бұрын тіркелген. «Кіру» бетін қолданыңыз.")
                    throttle.record("register", email, False)
                else:
                    throttle.record("register", email, True)
                    pw_hash = db.query("SELECT password_hash FROM users WHERE id = %s", (uid,), one=True)["password_hash"]
                    start_session(uid, pw_hash)
                    msg = "Тіркелу сәтті аяқталды! IQUP-қа қош келдіңіз."
                    if uni_id:
                        msg += " Университетке қосылу өтініміңіз әкімшіге жіберілді."
                    flash(msg, "success")
                    return redirect(url_for("play"))
            for e in errors:
                flash(e, "danger")
        return render_template("register.html", universities=universities, form=form)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_user():
            return redirect(url_for("profile"))
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()[:160]
            password = request.form.get("password", "")
            if throttle.is_blocked("login", email):
                flash("Қате әрекеттер тым көп. 15 минуттан кейін қайталаңыз.", "danger")
                return render_template("login.html"), 429
            # кіру және рөлді тексеру — primary серверде (репликация кідірісіне тәуелсіз)
            user = db.query("SELECT id, password_hash, full_name, is_blocked FROM users WHERE email = %s",
                            (email,), one=True)
            if throttle.verify_password(user["password_hash"] if user else None, password):
                if user["is_blocked"]:
                    flash("Аккаунтыңыз бұғатталған. Әкімшіге хабарласыңыз.", "danger")
                else:
                    throttle.record("login", email, True)
                    start_session(user["id"], user["password_hash"])
                    db.query("UPDATE users SET last_login_at = now() WHERE id = %s", (user["id"],))
                    flash(f"Қош келдіңіз, {user['full_name']}!", "success")
                    return redirect(safe_next(request.args.get("next"), url_for("play")))
            else:
                throttle.record("login", email, False)
                flash("Email немесе құпиясөз қате.", "danger")
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        session.clear()
        flash("Сіз жүйеден шықтыңыз.", "info")
        return redirect(url_for("index"))

    # ------------------------------------------------------------ профиль
    @app.get("/profile")
    @login_required
    def profile():
        user = current_user()
        games = db.query(
            """SELECT * FROM games WHERE user_id = %s AND status <> 'active'
               ORDER BY started_at DESC LIMIT 30""", (user["id"],))
        requests_ = db.query(
            """SELECT r.*, u.short_name FROM university_requests r JOIN universities u ON u.id = r.university_id
               WHERE r.user_id = %s ORDER BY r.created_at DESC""", (user["id"],))
        appeals = db.query(
            """SELECT a.*, ga.q_text, ga.game_id FROM appeals a JOIN game_answers ga ON ga.id = a.game_answer_id
               WHERE a.user_id = %s ORDER BY a.created_at DESC""", (user["id"],))
        universities = db.query("SELECT id, short_name, full_name FROM universities WHERE is_active ORDER BY sort_order")
        best = db.query("SELECT max(score) AS best, count(*)::int AS n FROM games WHERE user_id = %s AND status = 'finished'",
                        (user["id"],), one=True)
        return render_template("profile.html", user=user, games=games, requests=requests_, appeals=appeals,
                               universities=universities, level=level_info(user["rating"]), best=best)

    @app.post("/profile/university")
    @login_required
    def request_university():
        user = current_user()
        uni_id = request.form.get("university_id", type=int)
        note = request.form.get("student_note", "").strip()[:200]
        uni = db.query("SELECT id, short_name FROM universities WHERE id = %s AND is_active", (uni_id,), one=True)
        if not uni:
            flash("Университетті таңдаңыз.", "warning")
        elif uni_id == user["university_id"]:
            flash("Сіз бұл университетке бұрыннан тіркелгенсіз.", "info")
        else:
            try:
                db.query("INSERT INTO university_requests (user_id, university_id, student_note) VALUES (%s, %s, %s)",
                         (user["id"], uni_id, note or None))
                flash(f"{uni['short_name']} командасына қосылу өтінімі жіберілді. Әкімші растағаннан кейін "
                      "ұпайларыңыз университет рейтингіне қосылады.", "success")
            except pg_errors.UniqueViolation:
                flash("Сізде қаралмаған өтінім бар. Әкімшінің шешімін күтіңіз немесе өтінімді қайтарып алыңыз.", "warning")
        back = request.form.get("back")
        if back and uni and back == uni_code_of(uni_id):
            return redirect(url_for("university_page", code=back))
        return redirect(url_for("profile"))

    def uni_code_of(uni_id):
        row = db.query("SELECT code FROM universities WHERE id = %s", (uni_id,), one=True)
        return row["code"] if row else None

    @app.post("/profile/university/cancel")
    @login_required
    def cancel_university_request():
        db.query("DELETE FROM university_requests WHERE user_id = %s AND status = 'pending'", (current_user()["id"],))
        flash("Өтінім қайтарылды.", "info")
        return redirect(url_for("profile"))

    @app.post("/profile/password")
    @login_required
    def change_password():
        user = current_user()
        current = request.form.get("current_password", "")
        new = request.form.get("new_password", "")
        if not throttle.verify_password(user["password_hash"], current):
            throttle.record("login", user["email"], False)
            flash("Қазіргі құпиясөз қате.", "danger")
        elif new != request.form.get("new_password2", ""):
            flash("Жаңа құпиясөздер сәйкес келмейді.", "danger")
        elif validate_password(new):
            flash(validate_password(new), "danger")
        elif new == current:
            flash("Жаңа құпиясөз бұрынғысынан өзгеше болуы керек.", "warning")
        else:
            new_hash = generate_password_hash(new)
            db.query("UPDATE users SET password_hash = %s WHERE id = %s", (new_hash, user["id"]))
            start_session(user["id"], new_hash)  # басқа құрылғылардағы сессиялар жабылады
            flash("Құпиясөз өзгертілді. Басқа құрылғылардағы сессиялар жабылды.", "success")
        return redirect(url_for("profile") + "#security")

    # ------------------------------------------------------------ ойын
    @app.get("/play")
    @login_required
    def play():
        user = current_user()
        active = db.query("SELECT id, started_at FROM games WHERE user_id = %s AND status = 'active'",
                          (user["id"],), one=True)
        stages = db.query("SELECT * FROM stages ORDER BY stage")
        return render_template("play.html", active=active, stages=stages, level=level_info(user["rating"]),
                               difficulties=DIFFICULTIES)

    @app.post("/play/start")
    @login_required
    def play_start():
        difficulty = request.form.get("difficulty", type=int) or 2
        if difficulty not in DIFFICULTIES:
            difficulty = 2
        try:
            game_id = engine.create_game(current_user(), difficulty)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("play"))
        return redirect(url_for("game_page", game_id=game_id))

    def _own_game(game_id):
        game = db.query("SELECT * FROM games WHERE id = %s AND user_id = %s", (game_id, current_user()["id"]), one=True)
        if not game:
            abort(404, description="Ойын табылмады.")
        return game

    @app.get("/play/<int:game_id>")
    @login_required
    def game_page(game_id):
        game = _own_game(game_id)
        if game["status"] != "active":
            return redirect(url_for("game_result", game_id=game_id))
        track = db.query(
            """SELECT DISTINCT s.stage, s.name FROM game_answers ga JOIN stages s ON s.stage = ga.stage
               WHERE ga.game_id = %s ORDER BY s.stage""", (game_id,))
        settings = db.get_settings()
        def urls(names):
            return ",".join(url_for("static", filename=f"media/music/{n}.mp3") for n in names)
        music = {"custom": settings.get("game_music_url") or "", "show": urls(web.MUSIC_SHOW),
                 "think": urls(web.MUSIC_THINK)}
        return render_template("game.html", game=game, track=track, music=music,
                               music_enabled=settings.get("game_music_enabled", "1") == "1")

    @app.post("/play/<int:game_id>/finish")
    @login_required
    def game_finish(game_id):
        engine.finish_now(game_id, current_user()["id"])
        flash("Ойын аяқталды. Жауап берілмеген сұрақтарға ұпай берілмеді.", "info")
        return redirect(url_for("game_result", game_id=game_id, fresh=1))

    @app.get("/play/<int:game_id>/result")
    @login_required
    def game_result(game_id):
        game = _own_game(game_id)
        if game["status"] == "active":
            return redirect(url_for("game_page", game_id=game_id))
        answers = db.query(
            """SELECT ga.*, a.status AS appeal_status, a.admin_comment
               FROM game_answers ga LEFT JOIN appeals a ON a.game_answer_id = ga.id
               WHERE ga.game_id = %s ORDER BY ga.stage, ga.position""", (game_id,))
        stages = {s["stage"]: s for s in db.query("SELECT * FROM stages")}
        grouped = {}
        for a in answers:
            grouped.setdefault(a["stage"], []).append(a)
        can_appeal = db.query("SELECT now() - %s < make_interval(days => %s) AS ok",
                              (game["finished_at"] or game["started_at"], APPEAL_WINDOW_DAYS), one=True)["ok"]
        user = current_user()
        return render_template("result.html", game=game, grouped=grouped, stages=stages, can_appeal=can_appeal,
                               fresh=request.args.get("fresh") == "1",
                               level=level_info(user["rating"]), before=level_info(game["rating_before"] or 0))

    # JSON API — game.js қолданады
    @app.get("/api/game/<int:game_id>/state")
    @login_required
    def api_state(game_id):
        state = engine.get_state(game_id, current_user()["id"])
        if state is None:
            return jsonify(error="Ойын табылмады"), 404
        if state["phase"] == "finished":
            state["redirect"] = url_for("game_result", game_id=game_id, fresh=1)
        return jsonify(state)

    @app.post("/api/game/<int:game_id>/ack")
    @login_required
    def api_ack(game_id):
        data = request.get_json(silent=True) or {}
        engine.acknowledge(game_id, current_user()["id"], data.get("kind"), data.get("stage", 0))
        return jsonify(ok=True)

    @app.post("/api/game/<int:game_id>/answer")
    @login_required
    def api_answer(game_id):
        data = request.get_json(silent=True) or {}
        res = engine.submit_answer(game_id, current_user()["id"], data.get("answer_id"),
                                   answer_text=data.get("answer"), option_index=data.get("option"),
                                   bet=data.get("bet", False))
        return jsonify(res), (200 if res.get("ok") else 400)

    # ------------------------------------------------------------ апелляция
    @app.route("/appeals", methods=["GET"])
    @login_required
    def appeals():
        user = current_user()
        items = db.query(
            """SELECT a.*, ga.q_text, ga.q_answer, ga.answer_text, ga.game_id, ga.stage
               FROM appeals a JOIN game_answers ga ON ga.id = a.game_answer_id
               WHERE a.user_id = %s ORDER BY a.created_at DESC""", (user["id"],))
        recent = db.query(
            """SELECT g.id, g.finished_at, g.score, g.max_score FROM games g
               WHERE g.user_id = %s AND g.status = 'finished'
                 AND g.finished_at > now() - make_interval(days => %s)
               ORDER BY g.finished_at DESC LIMIT 5""", (user["id"], APPEAL_WINDOW_DAYS))
        return render_template("appeals.html", items=items, recent=recent, window=APPEAL_WINDOW_DAYS)

    @app.post("/appeals/new")
    @login_required
    def appeal_new():
        user = current_user()
        answer_id = request.form.get("answer_id", type=int)
        reason = request.form.get("reason", "").strip()
        row = db.query(
            """SELECT ga.id, ga.game_id, g.finished_at FROM game_answers ga JOIN games g ON g.id = ga.game_id
               WHERE ga.id = %s AND g.user_id = %s AND g.status = 'finished'
                 AND g.finished_at > now() - make_interval(days => %s)""",
            (answer_id, user["id"], APPEAL_WINDOW_DAYS), one=True)
        if not row:
            abort(404, description="Сұрақ табылмады немесе апелляция мерзімі өтті.")
        pending = db.query("SELECT count(*)::int AS n FROM appeals WHERE user_id = %s AND status = 'pending'",
                           (user["id"],), one=True)["n"]
        if pending >= 10:
            flash("Сізде қаралмаған 10 апелляция бар. Әкімшінің шешімін күтіңіз.", "warning")
        elif not (10 <= len(reason) <= 1000):
            flash("Апелляция себебін толық жазыңыз (10–1000 таңба).", "warning")
        else:
            try:
                db.query("INSERT INTO appeals (user_id, game_answer_id, reason) VALUES (%s, %s, %s)",
                         (user["id"], answer_id, reason))
                flash("Апелляция қабылданды. Әкімші қарағаннан кейін нәтиже осы бетте көрінеді.", "success")
            except pg_errors.UniqueViolation:
                flash("Бұл сұраққа апелляция бұрын берілген.", "info")
        return redirect(url_for("game_result", game_id=row["game_id"]) + f"#a{answer_id}")

    # ------------------------------------------------------------ сауалнама
    @app.route("/survey", methods=["GET", "POST"])
    @login_required
    def survey():
        events_ = db.query("SELECT id, title FROM events WHERE is_published ORDER BY id DESC")
        if request.method == "POST":
            event_id = request.form.get("event_id", type=int)
            rating_ = request.form.get("rating", type=int)
            intent = request.form.get("intent", "")
            comment = request.form.get("comment", "").strip()[:2000]
            recent = db.query("""SELECT 1 FROM survey_responses WHERE user_id = %s AND event_id = %s
                                 AND created_at > now() - interval '1 day'""", (current_user()["id"], event_id), one=True)
            if event_id not in {e["id"] for e in events_} or rating_ not in range(1, 6) or intent not in SURVEY_INTENTS:
                flash("Сайысты, бағаны және ниетіңізді таңдаңыз.", "warning")
            elif recent:
                flash("Бұл сайысқа бүгін пікір қалдырдыңыз. Рақмет!", "info")
            else:
                db.query("""INSERT INTO survey_responses (user_id, event_id, rating, intent, comment)
                            VALUES (%s, %s, %s, %s, %s)""",
                         (current_user()["id"], event_id, rating_, intent, comment or None))
                flash("Рақмет! Пікіріңіз сақталды.", "success")
                return redirect(url_for("survey"))
        return render_template("survey.html", events=events_, intents=SURVEY_INTENTS,
                               selected=request.args.get("event", type=int))

    return app
