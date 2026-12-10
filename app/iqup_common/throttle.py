"""Brute-force қорғанысы: кіру/тіркелу әрекеттерін санау және уақытша бұғаттау.

Есептеу дерекқорда жүргізіледі, сондықтан бірнеше контейнер мен worker арасында ортақ.
"""
import random

from flask import request
from werkzeug.security import check_password_hash, generate_password_hash

from . import db

WINDOW_MINUTES = 15
LIMITS = {
    # kind: (бір email-ға қате әрекеттер, бір IP-ге қате әрекеттер)
    # IP шегі жоғары: бір аудитория бір ортақ IP-ден кіреді; негізгі қорғаныс — email бойынша
    "login": (5, 50),
    "admin": (5, 10),
    "register": (None, 20),
}
# Жоқ пайдаланушы үшін де хеш тексеріледі — жауап уақыты бойынша email бар-жоғын білу қиындайды
_DUMMY_HASH = generate_password_hash("iqup-timing-equalizer")


def client_ip():
    return (request.remote_addr or "0.0.0.0")[:45]


def is_blocked(kind, email=None):
    per_email, per_ip = LIMITS[kind]
    row = db.query(
        """SELECT count(*) FILTER (WHERE email = %s)::int AS by_email,
                  count(*) FILTER (WHERE ip = %s)::int AS by_ip
           FROM auth_attempts
           WHERE kind = %s AND NOT success AND created_at > now() - make_interval(mins => %s)""",
        (email or "", client_ip(), kind, WINDOW_MINUTES), one=True)
    if per_email and email and row["by_email"] >= per_email:
        return True
    return bool(per_ip and row["by_ip"] >= per_ip)


def record(kind, email, success):
    db.query("INSERT INTO auth_attempts (kind, email, ip, success) VALUES (%s, %s, %s, %s)",
             (kind, (email or "")[:160], client_ip(), success))
    if success and email:
        db.query("DELETE FROM auth_attempts WHERE kind = %s AND email = %s AND NOT success", (kind, email))
    if random.random() < 0.02:  # ескі жазбаларды анда-санда тазалау
        db.query("DELETE FROM auth_attempts WHERE created_at < now() - interval '1 day'")


def verify_password(stored_hash, password):
    """Пайдаланушы табылмаса да хеш тексеру уақыты бірдей болсын."""
    if not stored_hash:
        check_password_hash(_DUMMY_HASH, password or "")
        return False
    return check_password_hash(stored_hash, password or "")


def session_fingerprint(password_hash):
    """Құпиясөз өзгерсе, басқа құрылғылардағы сессиялар жарамсыз болады."""
    import hashlib
    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:20]
