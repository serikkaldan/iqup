"""IQUP — әкімші сервері (https://admin.lab.local). Пайдаланушы сайтынан бөлек контейнерде жұмыс істейді."""
import csv
import io
import os
import pathlib
from functools import wraps

from flask import (Flask, Response, abort, flash, g, redirect, render_template,
                   request, send_from_directory, session, url_for)
from psycopg2 import sql
from werkzeug.security import generate_password_hash

from datetime import timedelta

from iqup_common import db, migrate, throttle
from iqup_common.security import EMAIL_RE, configure_app, safe_next
from iqup_common.web import register_common
from user_app.game import recalc_after_appeal

BASE = pathlib.Path(__file__).resolve().parent
STATIC_DIR = os.getenv("STATIC_DIR", str(BASE.parent.parent / "static"))
MEDIA_DIR = os.getenv("MEDIA_DIR", str(BASE.parent.parent / "media"))


def ensure_admin(app):
    """ADMIN_EMAIL/ADMIN_PASSWORD бойынша әкімші аккаунтын жасау (рөл тіркелу формасынан қабылданбайды)."""
    email = (os.getenv("ADMIN_EMAIL") or "").strip().lower()
    password = os.getenv("ADMIN_PASSWORD") or ""
    if not email or not password:
        app.logger.warning("ADMIN_EMAIL/ADMIN_PASSWORD берілмеген — әкімші автоматты жасалмады")
        return
    with app.app_context():
        try:
            db.query(
                """INSERT INTO users (email, password_hash, full_name, role) VALUES (%s, %s, %s, 'admin')
                   ON CONFLICT (email) DO UPDATE SET role = 'admin'""",
                (email, generate_password_hash(password), os.getenv("ADMIN_NAME", "IQUP әкімші")))
        except Exception as exc:  # дерекқор әлі дайын болмаса, келесі іске қосуда жасалады
            app.logger.warning("Әкімшіні жасау кейінге қалдырылды: %s", exc)
        finally:
            db.close_connections()


def csv_response(filename, header, rows):
    buf = io.StringIO()
    buf.write("﻿")  # Excel үшін UTF-8 BOM
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return Response(buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename={filename}"})


def create_app():
    app = Flask(__name__, static_folder=STATIC_DIR, static_url_path="/static",
                template_folder=str(BASE / "templates"))
    # әкімші cookie: SameSite=Strict және 8 сағаттық сессия
    configure_app(app, cookie_name="iqup_admin_session", secret_env="ADMIN_SECRET_KEY",
                  samesite="Strict", lifetime=timedelta(hours=8))
    register_common(app)
    migrate.run(db.PRIMARY_DB_URL)
    pathlib.Path(MEDIA_DIR).mkdir(parents=True, exist_ok=True)

    def current_admin():
        if "admin" not in g:
            g.admin = None
            uid = session.get("admin_id")
            if uid:
                # рөл әр сұраныста primary серверде қайта тексеріледі
                g.admin = db.query("SELECT id, email, full_name, password_hash FROM users "
                                   "WHERE id = %s AND role = 'admin' AND NOT is_blocked", (uid,), one=True)
                if g.admin is None or session.get("fp") != throttle.session_fingerprint(g.admin["password_hash"]):
                    session.clear()
                    g.admin = None
        return g.admin

    def admin_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if current_admin() is None:
                if request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json":
                    abort(403)
                return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)
        return wrapped

    @app.context_processor
    def _inject():
        try:
            admin = current_admin()
            counts = db.query(
                """SELECT (SELECT count(*) FROM university_requests WHERE status='pending')::int AS requests,
                          (SELECT count(*) FROM appeals WHERE status='pending')::int AS appeals""",
                one=True) if admin else None
        except db.DatabaseUnavailable:
            admin, counts = None, None
        return {"current_admin": admin, "badge": counts}

    @app.get("/media/<path:filename>")
    def media(filename):
        return send_from_directory(MEDIA_DIR, filename, max_age=3600)

    # ------------------------------------------------------------ кіру
    @app.route("/login", methods=["GET", "POST"])
    def login():
        if current_admin():
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()[:160]
            if throttle.is_blocked("admin", email):
                flash("Қате әрекеттер тым көп. 15 минуттан кейін қайталаңыз.", "danger")
                return render_template("login.html"), 429
            user = db.query("SELECT id, password_hash, role, is_blocked FROM users WHERE email = %s", (email,), one=True)
            ok = throttle.verify_password(user["password_hash"] if user else None, request.form.get("password", ""))
            if ok and user["role"] == "admin" and not user["is_blocked"]:
                throttle.record("admin", email, True)
                session.clear()
                session["admin_id"] = user["id"]
                session["fp"] = throttle.session_fingerprint(user["password_hash"])
                session.permanent = True
                db.query("UPDATE users SET last_login_at = now() WHERE id = %s", (user["id"],))
                app.logger.warning("Әкімші кірді: %s, IP %s", email, throttle.client_ip())
                return redirect(safe_next(request.args.get("next"), url_for("dashboard")))
            throttle.record("admin", email, False)
            app.logger.warning("Әкімші кіруі сәтсіз: %s, IP %s", email, throttle.client_ip())
            flash("Email немесе құпиясөз қате, не әкімші құқығы жоқ.", "danger")
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ------------------------------------------------------------ басқару тақтасы
    @app.get("/")
    @admin_required
    def dashboard():
        stats = db.query(
            """SELECT (SELECT count(*) FROM users WHERE role='user')::int AS users,
                      (SELECT count(*) FROM users WHERE role='user' AND created_at > now() - interval '7 days')::int AS users_week,
                      (SELECT count(*) FROM games WHERE status='finished')::int AS games,
                      (SELECT count(*) FROM games WHERE status='finished' AND finished_at::date = current_date)::int AS games_today,
                      (SELECT count(*) FROM questions WHERE is_active)::int AS questions,
                      (SELECT count(*) FROM survey_responses)::int AS survey,
                      (SELECT round(avg(rating),1) FROM survey_responses) AS survey_avg""", read=True, one=True)
        ranking = db.query("SELECT * FROM university_ranking ORDER BY rating_points DESC, sort_order", read=True)
        recent = db.query(
            """SELECT g.id, g.score, g.max_score, g.rating_delta, g.finished_at, u.full_name, un.short_name
               FROM games g JOIN users u ON u.id = g.user_id LEFT JOIN universities un ON un.id = u.university_id
               WHERE g.status = 'finished' ORDER BY g.finished_at DESC LIMIT 8""", read=True)
        return render_template("dashboard.html", stats=stats, ranking=ranking, recent=recent)

    @app.get("/replication")
    @admin_required
    def replication():
        primary = db.query("SELECT pg_is_in_recovery() AS recovery, current_setting('server_version') AS version, "
                           "pg_current_wal_lsn()::text AS lsn", one=True)
        senders = db.query("SELECT application_name, client_addr::text, state, sync_state, sent_lsn::text, replay_lsn::text, "
                           "COALESCE(EXTRACT(EPOCH FROM replay_lag), 0)::float AS lag FROM pg_stat_replication")
        try:
            standby = db.query("SELECT pg_is_in_recovery() AS recovery, pg_last_wal_replay_lsn()::text AS lsn, "
                               "pg_last_xact_replay_timestamp() AS replayed_at", read=True, one=True)
        except Exception:
            standby = None
        return render_template("replication.html", primary=primary, senders=senders, standby=standby,
                               health=db.health_payload())

    # ------------------------------------------------------------ университет өтінімдері
    @app.get("/requests")
    @admin_required
    def requests_list():
        status = request.args.get("status", "pending")
        rows = db.query(
            """SELECT r.*, u.full_name, u.email, u.rating, un.short_name, cur.short_name AS current_uni
               FROM university_requests r JOIN users u ON u.id = r.user_id
               JOIN universities un ON un.id = r.university_id
               LEFT JOIN universities cur ON cur.id = u.university_id
               WHERE (%s = 'all' OR r.status = %s) ORDER BY r.created_at DESC LIMIT 300""", (status, status))
        return render_template("requests.html", rows=rows, status=status)

    @app.post("/requests/<int:rid>/<decision>")
    @admin_required
    def request_decide(rid, decision):
        if decision not in ("approve", "reject"):
            abort(404)
        note = request.form.get("admin_note", "").strip()[:300] or None
        with db.transaction() as cur:
            cur.execute("SELECT * FROM university_requests WHERE id = %s AND status = 'pending' FOR UPDATE", (rid,))
            req = cur.fetchone()
            if not req:
                flash("Өтінім табылмады немесе бұрын қаралған.", "warning")
                return redirect(url_for("requests_list"))
            new_status = "approved" if decision == "approve" else "rejected"
            cur.execute("""UPDATE university_requests SET status = %s, admin_note = %s, decided_at = now(), decided_by = %s
                           WHERE id = %s""", (new_status, note, current_admin()["id"], rid))
            if new_status == "approved":
                cur.execute("UPDATE users SET university_id = %s WHERE id = %s", (req["university_id"], req["user_id"]))
        flash("Өтінім расталды — студент университет рейтингіне қосылды." if decision == "approve"
              else "Өтінім қабылданбады.", "success")
        return redirect(url_for("requests_list"))

    # ------------------------------------------------------------ апелляциялар
    @app.get("/appeals")
    @admin_required
    def appeals_list():
        status = request.args.get("status", "pending")
        rows = db.query(
            """SELECT a.*, u.full_name, u.email, ga.q_text, ga.q_answer, ga.answer_text, ga.bet, ga.points,
                      ga.stage, ga.game_id, ga.timed_out, s.name AS stage_name
               FROM appeals a JOIN users u ON u.id = a.user_id JOIN game_answers ga ON ga.id = a.game_answer_id
               LEFT JOIN stages s ON s.stage = ga.stage
               WHERE (%s = 'all' OR a.status = %s) ORDER BY a.created_at DESC LIMIT 300""", (status, status))
        return render_template("appeals.html", rows=rows, status=status)

    @app.post("/appeals/<int:aid>/<decision>")
    @admin_required
    def appeal_decide(aid, decision):
        if decision not in ("accept", "reject"):
            abort(404)
        comment = request.form.get("admin_comment", "").strip()[:500] or None
        add_alt = request.form.get("add_alternative") == "1"
        with db.transaction() as cur:
            cur.execute("SELECT * FROM appeals WHERE id = %s AND status = 'pending' FOR UPDATE", (aid,))
            ap = cur.fetchone()
            if not ap:
                flash("Апелляция табылмады немесе бұрын қаралған.", "warning")
                return redirect(url_for("appeals_list"))
            cur.execute("SELECT * FROM game_answers WHERE id = %s FOR UPDATE", (ap["game_answer_id"],))
            ga = cur.fetchone()
            diff = 0
            if decision == "accept":
                cur.execute("UPDATE game_answers SET is_correct = true, points = %s WHERE id = %s",
                            (2 if ga["bet"] else 1, ga["id"]))
                diff = recalc_after_appeal(cur, ga["game_id"])
                if add_alt and ga["answer_text"] and ga["question_id"]:
                    # дұрыс деп танылған жауапты сұраққа балама ретінде қосу (тек ашық сұрақтар)
                    cur.execute("""UPDATE questions SET answer = answer || '|' || %s, updated_at = now()
                                   WHERE id = %s AND qtype = 'open'""", (ga["answer_text"][:120], ga["question_id"]))
            cur.execute("""UPDATE appeals SET status = %s, admin_comment = %s, resolved_at = now(), resolved_by = %s
                           WHERE id = %s""",
                        ("accepted" if decision == "accept" else "rejected", comment, current_admin()["id"], aid))
        flash(f"Апелляция қабылданды. Рейтинг өзгерісі: {diff:+d}." if decision == "accept"
              else "Апелляция қабылданбады.", "success")
        return redirect(url_for("appeals_list"))

    # ------------------------------------------------------------ қатысушылар
    @app.get("/users")
    @admin_required
    def users_list():
        q = request.args.get("q", "").strip()
        uni = request.args.get("uni", type=int)
        rows = db.query(
            """SELECT u.id, u.full_name, u.email, u.role, u.rating, u.is_blocked, u.created_at, u.last_login_at,
                      un.short_name AS university,
                      (SELECT count(*) FROM games g WHERE g.user_id = u.id AND g.status='finished')::int AS games
               FROM users u LEFT JOIN universities un ON un.id = u.university_id
               WHERE (%s = '' OR u.full_name ILIKE %s OR u.email ILIKE %s) AND (%s::int IS NULL OR u.university_id = %s)
               ORDER BY u.created_at DESC LIMIT 500""", (q, f"%{q}%", f"%{q}%", uni, uni))
        universities = db.query("SELECT id, short_name FROM universities ORDER BY sort_order")
        return render_template("users.html", rows=rows, q=q, uni=uni, universities=universities)

    @app.post("/users/<int:uid>/<action>")
    @admin_required
    def user_action(uid, action):
        me = current_admin()["id"]
        if uid == me and action in ("block", "demote"):
            flash("Өз аккаунтыңызға бұл әрекетті жасай алмайсыз.", "warning")
            return redirect(url_for("users_list"))
        stmts = {
            "block": "UPDATE users SET is_blocked = true WHERE id = %s",
            "unblock": "UPDATE users SET is_blocked = false WHERE id = %s",
            "promote": "UPDATE users SET role = 'admin' WHERE id = %s",
            "demote": "UPDATE users SET role = 'user' WHERE id = %s",
            "detach": "UPDATE users SET university_id = NULL WHERE id = %s",
        }
        if action not in stmts:
            abort(404)
        db.query(stmts[action], (uid,))
        flash("Сақталды.", "success")
        return redirect(request.referrer or url_for("users_list"))

    # ------------------------------------------------------------ университеттер
    @app.get("/universities")
    @admin_required
    def universities():
        rows = db.query(
            """SELECT u.*, COALESCE(r.students,0) AS students, COALESCE(r.rating_points,0) AS rating_points,
                      COALESCE(r.games,0) AS games,
                      (SELECT count(*) FROM university_requests q WHERE q.university_id = u.id AND q.status='pending')::int AS pending
               FROM universities u LEFT JOIN university_ranking r ON r.id = u.id ORDER BY u.sort_order, u.id""")
        return render_template("universities.html", rows=rows)

    @app.post("/universities/save")
    @admin_required
    def university_save():
        f = request.form
        uid = f.get("id", type=int)
        code = f.get("code", "").strip().lower()
        short, full = f.get("short_name", "").strip(), f.get("full_name", "").strip()
        if not short or not full:
            flash("Қысқа және толық атауын толтырыңыз.", "warning")
            return redirect(url_for("universities"))
        if uid:
            db.query("""UPDATE universities SET short_name=%s, full_name=%s, city=%s, sort_order=%s, is_active=%s
                        WHERE id=%s""",
                     (short, full, f.get("city", "Астана"), f.get("sort_order", 0, type=int), f.get("is_active") == "1", uid))
        else:
            import re
            if not re.match(r"^[a-z][a-z0-9_]{1,19}$", code):
                flash("Код латын әріптерімен жазылуы керек (мысалы: kbtu).", "warning")
                return redirect(url_for("universities"))
            db.query("INSERT INTO universities (code, short_name, full_name, city, sort_order) VALUES (%s,%s,%s,%s,%s)",
                     (code, short, full, f.get("city", "Астана"), f.get("sort_order", 0, type=int)))
            flash(f"Университет қосылды және uni_{code} дербес схемасы жасалды.", "success")
            return redirect(url_for("universities"))
        flash("Сақталды.", "success")
        return redirect(url_for("universities"))

    def _uni_or_404(code):
        uni = db.query("SELECT * FROM universities WHERE code = %s", (code,), one=True)
        if not uni:
            abort(404)
        return uni

    @app.get("/universities/<code>")
    @admin_required
    def university_detail(code):
        uni = _uni_or_404(code)
        schema = sql.Identifier(f"uni_{code}")
        # университеттің дербес схемасындағы көріністерден оқу (standby)
        students = db.query(sql.SQL("SELECT * FROM {}.students ORDER BY rating DESC").format(schema), read=True)
        results = db.query(sql.SQL("SELECT * FROM {}.results ORDER BY finished_at DESC LIMIT 100").format(schema), read=True)
        reqs = db.query(sql.SQL("SELECT * FROM {}.requests ORDER BY created_at DESC LIMIT 100").format(schema), read=True)
        rank = db.query("SELECT * FROM university_ranking WHERE code = %s", (code,), read=True, one=True)
        return render_template("university_detail.html", uni=uni, students=students, results=results,
                               reqs=reqs, rank=rank, schema=f"uni_{code}")

    @app.get("/universities/<code>/export.csv")
    @admin_required
    def university_export(code):
        _uni_or_404(code)
        rows = db.query(sql.SQL("SELECT id, full_name, email, rating, created_at FROM {}.students ORDER BY rating DESC")
                        .format(sql.Identifier(f"uni_{code}")), read=True)
        return csv_response(f"iqup_{code}_students.csv", ["id", "full_name", "email", "rating", "created_at"],
                            [[r["id"], r["full_name"], r["email"], r["rating"], r["created_at"]] for r in rows])

    from . import content, live  # noqa: E402
    content.register(app, admin_required, current_admin, csv_response, MEDIA_DIR)
    live.register(app, admin_required)

    ensure_admin(app)
    return app
