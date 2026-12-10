"""Дерекқор миграциялары: бұрын іске қосылған базаға жаңа кестелерді автоматты қосу.

app/migrations/NNN_*.sql файлдары реті бойынша бір рет орындалады, орындалғаны schema_migrations
кестесіне жазылады. Бірнеше контейнер бір уақытта іске қосылса, advisory lock біреуін ғана жібереді.
Жаңа орнатуда 02-schema.sql барлық миграцияны орындалған деп белгілейді.
"""
import logging
import os
import pathlib

import psycopg2

log = logging.getLogger("iqup.migrate")
LOCK_ID = 7_340_101
DEFAULT_DIR = pathlib.Path(__file__).resolve().parent.parent / "migrations"


def migrations_dir():
    return pathlib.Path(os.getenv("MIGRATIONS_DIR", str(DEFAULT_DIR)))


def run(dsn):
    files = sorted(p for p in migrations_dir().glob("*.sql"))
    if not dsn or not files:
        return []
    applied_now = []
    try:
        conn = psycopg2.connect(dsn, connect_timeout=5, application_name="iqup-migrate")
    except psycopg2.OperationalError as exc:
        log.warning("Миграция кейінге қалдырылды (дерекқор дайын емес): %s", exc)
        return []
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
            try:
                cur.execute("SELECT to_regclass('public.schema_migrations') IS NOT NULL")
                if not cur.fetchone()[0]:
                    cur.execute("""CREATE TABLE schema_migrations (
                                       id VARCHAR(80) PRIMARY KEY,
                                       applied_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
                cur.execute("SELECT id FROM schema_migrations")
                done = {r[0] for r in cur.fetchall()}
                for path in files:
                    if path.stem in done:
                        continue
                    cur.execute("BEGIN")
                    try:
                        cur.execute(path.read_text(encoding="utf-8"))
                        cur.execute("INSERT INTO schema_migrations (id) VALUES (%s)", (path.stem,))
                        cur.execute("COMMIT")
                        applied_now.append(path.stem)
                        log.warning("Миграция орындалды: %s", path.name)
                    except psycopg2.Error as exc:
                        cur.execute("ROLLBACK")
                        log.error("Миграция қатесі %s: %s", path.name, exc)
                        break
            finally:
                cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
    except psycopg2.Error as exc:
        log.error("Миграция жүйесі қатесі: %s", exc)
    finally:
        conn.close()
    return applied_now
