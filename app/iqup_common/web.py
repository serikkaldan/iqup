"""Екі қосымшаға ортақ: қате беттері, фильтрлер, health endpoint."""
import os
from datetime import datetime, timedelta, timezone

from flask import g, jsonify, render_template, request
from psycopg2 import OperationalError
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from . import db
from .scoring import DIFFICULTIES, level_info

# Ойын музыкасы: кезең кіріспесі/қорытындысы — «шоу» әуендері, сұрақ кезінде — «ойлану» әуендері
MUSIC_SHOW = ["show-1-opening-theme", "show-2-game-show", "show-3-quiz-master", "show-4-game-music", "show-5-gaming-music"]
MUSIC_THINK = ["think-1-thinking-time", "think-2-thinking-time", "think-3-timer-loop"]

KZ_TZ = timezone(timedelta(hours=5))
MONTHS = ["қаңтар", "ақпан", "наурыз", "сәуір", "мамыр", "маусым", "шілде",
          "тамыз", "қыркүйек", "қазан", "қараша", "желтоқсан"]


def fmt_dt(value, with_time=True):
    if not value:
        return "—"
    if isinstance(value, datetime):
        value = value.astimezone(KZ_TZ) if value.tzinfo else value
        base = f"{value.day} {MONTHS[value.month - 1]} {value.year}"
        return f"{base}, {value:%H:%M}" if with_time else base
    return f"{value.day} {MONTHS[value.month - 1]} {value.year}"


def register_common(app):
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.teardown_appcontext(db.close_connections)
    app.jinja_env.filters["dt"] = fmt_dt
    app.jinja_env.filters["date"] = lambda v: fmt_dt(v, with_time=False)
    app.jinja_env.globals.update(
        level_info=level_info,
        DIFFICULTIES=DIFFICULTIES,
        instance_name=os.getenv("HOSTNAME", "local"),
        instagram_url=os.getenv("INSTAGRAM_URL", "https://www.instagram.com/serik_qaldan/"),
    )

    @app.context_processor
    def _read_source():
        return {"read_source": g.get("read_source", "primary")}

    @app.get("/health")
    def health():
        payload = db.health_payload()
        return jsonify(payload), (200 if payload["primary_recovery"] is not None else 503)

    def _wants_json():
        return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"

    @app.errorhandler(db.DatabaseUnavailable)
    @app.errorhandler(OperationalError)
    def _db_down(exc):
        app.logger.error("DB unavailable: %s", exc)
        if _wants_json():
            return jsonify(error="Дерекқор уақытша қолжетімсіз. Біраздан соң қайталаңыз."), 503
        return render_template("error.html", code=503, title="Дерекқор уақытша қолжетімсіз",
                               message="Сервер дерекқорға қосыла алмады. Бірнеше секундтан кейін бетті жаңартыңыз."), 503

    @app.errorhandler(HTTPException)
    def _http_error(exc):
        titles = {400: "Сұраныс қате", 403: "Рұқсат жоқ", 404: "Бет табылмады",
                  405: "Әдіс рұқсат етілмеген", 413: "Файл тым үлкен", 429: "Сұраныс тым көп"}
        if _wants_json():
            return jsonify(error=exc.description), exc.code
        return render_template("error.html", code=exc.code, title=titles.get(exc.code, "Қате"),
                               message=exc.description), exc.code

    @app.errorhandler(Exception)
    def _unexpected(exc):
        if isinstance(exc, HTTPException):
            return _http_error(exc)
        app.logger.exception("Unhandled error")
        if _wants_json():
            return jsonify(error="Ішкі қате"), 500
        return render_template("error.html", code=500, title="Ішкі қате",
                               message="Күтпеген қате орын алды. Әкімшіге хабарлаңыз."), 500

    @app.after_request
    def _no_cache_dynamic(resp):
        if request.endpoint != "static":
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp
