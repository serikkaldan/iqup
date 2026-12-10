"""PostgreSQL primary/standby қосылымдары.

* Барлық INSERT / UPDATE / DELETE және маңызды оқулар -> PRIMARY_DB_URL
* Ашық каталог, рейтинг, есептер -> STANDBY_DB_URL (read only)
* Standby қолжетімсіз болса, оқу уақытша primary-ден жүреді және бұл бетте көрсетіледі.
"""
import os
from contextlib import contextmanager

import psycopg2
import psycopg2.extras
from flask import g

PRIMARY_DB_URL = os.getenv("PRIMARY_DB_URL") or os.getenv("WRITE_DB_URL")
STANDBY_DB_URL = os.getenv("STANDBY_DB_URL") or os.getenv("READ_DB_URL")
APP_NAME = os.getenv("HOSTNAME", "iqup")


class DatabaseUnavailable(Exception):
    """Primary сервер қолжетімсіз."""


def _connect(dsn):
    conn = psycopg2.connect(
        dsn,
        connect_timeout=3,
        cursor_factory=psycopg2.extras.RealDictCursor,
        application_name=f"iqup-{APP_NAME}"[:60],
    )
    conn.autocommit = True
    return conn


def primary():
    conn = g.get("_db_primary")
    if conn is None or conn.closed:
        try:
            conn = _connect(PRIMARY_DB_URL)
        except psycopg2.OperationalError as exc:
            raise DatabaseUnavailable(str(exc)) from exc
        g._db_primary = conn
    return conn


def standby():
    """Оқуға арналған қосылым. Standby істемесе — primary."""
    if g.get("_db_standby_failed"):
        return primary()
    conn = g.get("_db_standby")
    if conn is None or conn.closed:
        if not STANDBY_DB_URL:
            g.read_source = "primary"
            return primary()
        try:
            conn = _connect(STANDBY_DB_URL)
            g.read_source = "standby"
        except psycopg2.OperationalError:
            g._db_standby_failed = True
            g.read_source = "primary (standby қолжетімсіз)"
            return primary()
        g._db_standby = conn
    return conn


def query(sql, params=(), *, read=False, one=False):
    """Бір SQL сұрауы. read=True болса standby-дан оқиды. Барлық параметрлер %s арқылы беріледі."""
    conn = standby() if read else primary()
    with conn.cursor() as cur:
        cur.execute(sql, params)
        if cur.description is None:
            return cur.rowcount
        return cur.fetchone() if one else cur.fetchall()


@contextmanager
def transaction():
    """Primary-де бірнеше операцияны бір транзакцияда орындау."""
    conn = primary()
    cur = conn.cursor()
    cur.execute("BEGIN")
    try:
        yield cur
        cur.execute("COMMIT")
    except Exception:
        cur.execute("ROLLBACK")
        raise
    finally:
        cur.close()


def close_connections(_exc=None):
    for key in ("_db_primary", "_db_standby"):
        conn = g.pop(key, None)
        if conn is not None and not conn.closed:
            conn.close()


def health_payload():
    """Health endpoint үшін primary/standby күйі (құпия мәндерсіз)."""
    out = {"status": "ok", "instance": APP_NAME}
    try:
        conn = _connect(PRIMARY_DB_URL)
        with conn.cursor() as cur:
            cur.execute("SELECT pg_is_in_recovery() AS r")
            out["primary_recovery"] = cur.fetchone()["r"]
        conn.close()
    except psycopg2.OperationalError:
        out["status"] = "degraded"
        out["primary_recovery"] = None
        out["primary_error"] = "unavailable"
    try:
        conn = _connect(STANDBY_DB_URL)
        with conn.cursor() as cur:
            cur.execute("SELECT pg_is_in_recovery() AS r, "
                        "COALESCE(EXTRACT(EPOCH FROM now() - pg_last_xact_replay_timestamp()), 0)::float AS lag")
            row = cur.fetchone()
            out["standby_recovery"] = row["r"]
            out["standby_replay_lag_s"] = round(row["lag"], 2)
        conn.close()
    except psycopg2.OperationalError:
        out["status"] = "degraded"
        out["standby_recovery"] = None
        out["standby_error"] = "unavailable"
    return out


def get_settings():
    """site_settings кестесінен баптаулар (кесте әлі жоқ болса — бос сөздік)."""
    try:
        return {r["key"]: r["value"] for r in query("SELECT key, value FROM site_settings")}
    except psycopg2.Error:
        return {}
