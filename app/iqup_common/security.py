"""CSRF қорғанысы, сессия баптаулары, құпиясөз ережелері."""
import hmac
import os
import re
import secrets
from datetime import timedelta
from urllib.parse import urlparse

from flask import abort, request, session

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,120}\.[^@\s]{2,24}$")


def configure_app(app, *, cookie_name, secret_env, samesite="Lax", lifetime=timedelta(days=14)):
    secret = os.getenv(secret_env) or os.getenv("SECRET_KEY")
    if not secret:
        secret = secrets.token_hex(32)
        app.logger.warning("%s берілмеген — уақытша кілт жасалды (сессиялар қайта іске қосқанда өшеді)", secret_env)
    app.config.update(
        SECRET_KEY=secret,
        SESSION_COOKIE_NAME=cookie_name,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE=samesite,
        SESSION_COOKIE_SECURE=os.getenv("COOKIE_SECURE", "1") == "1",
        PERMANENT_SESSION_LIFETIME=lifetime,
        MAX_CONTENT_LENGTH=16 * 1024 * 1024,
        JSON_AS_ASCII=False,
    )
    app.jinja_env.globals["csrf_token"] = csrf_token
    app.before_request(csrf_protect)


def csrf_token():
    token = session.get("_csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf"] = token
    return token


def csrf_protect():
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    if request.endpoint in ("health", "static"):
        return
    sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token", "")
    expected = session.get("_csrf", "")
    if not expected or not hmac.compare_digest(sent, expected):
        abort(400, description="Қауіпсіздік токені жарамсыз. Бетті жаңартып, қайталап көріңіз.")


def validate_password(pw):
    if len(pw) < 8:
        return "Құпиясөз кемінде 8 таңбадан тұруы керек."
    if not re.search(r"[A-Za-zА-Яа-яӘәҒғҚқҢңӨөҰұҮүҺһІі]", pw) or not re.search(r"\d", pw):
        return "Құпиясөзде кемінде бір әріп және бір сан болуы керек."
    return None


def safe_next(target, default):
    """Ашық редирект шабуылын болдырмау: тек ішкі жолдар."""
    if not target:
        return default
    parts = urlparse(target)
    if parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//"):
        return default
    return target
