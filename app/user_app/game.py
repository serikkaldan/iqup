"""Онлайн ойын қозғалтқышы: сұрақ таңдау, таймер, ұпай, рейтинг.

Ойын күйі толығымен серверде сақталады: әр сұрақтың көрсетілген уақыты (shown_at)
жазылады, жауап уақыт шегінен (+GRACE_SECONDS) кейін келсе — уақыт бітті деп есептеледі.
"""
import json
import random

from iqup_common import db
from iqup_common.scoring import (GRACE_SECONDS, check_open, max_points_for,
                                 points_for, rating_delta)


def load_stages():
    return db.query("SELECT * FROM stages ORDER BY stage")


def _pick_questions(cur, user_id, stage, difficulty):
    kind_qtype = "test" if stage["kind"] == "test" else "open"
    cur.execute(
        """
        SELECT q.id, q.difficulty, q.theme,
               EXISTS (SELECT 1 FROM game_answers ga JOIN games g ON g.id = ga.game_id
                       WHERE g.user_id = %s AND ga.question_id = q.id) AS seen
        FROM questions q
        WHERE q.stage = %s AND q.is_active AND q.mode IN ('both','online') AND q.qtype = %s
        """,
        (user_id, stage["stage"], kind_qtype),
    )
    rows = cur.fetchall()
    need = stage["question_count"]
    if not rows:
        return []

    def rank(r):  # жаңа сұрақтар бірінші, кейін деңгейге жақыны, кейін кездейсоқ
        return (r["seen"], abs(r["difficulty"] - difficulty), random.random())

    # «Аралас» сияқты тақырыптық кезеңдер: жауаптар бір тақырып аясында болсын
    themed = [r for r in rows if r["theme"]]
    if themed and len(themed) >= len(rows) / 2:
        groups = {}
        for r in themed:
            groups.setdefault(r["theme"], []).append(r)
        candidates = [t for t, items in groups.items() if len(items) >= need] or list(groups)
        candidates.sort(key=lambda t: (-sum(not r["seen"] for r in groups[t]), random.random()))
        chosen = sorted(groups[candidates[0]], key=rank)[:need]
        if len(chosen) < need:
            rest = sorted([r for r in rows if r not in chosen], key=rank)
            chosen += rest[: need - len(chosen)]
        return [r["id"] for r in chosen]

    return [r["id"] for r in sorted(rows, key=rank)[:need]]


def create_game(user, difficulty):
    stages = load_stages()
    with db.transaction() as cur:
        cur.execute("SELECT id FROM games WHERE user_id = %s AND status = 'active' FOR UPDATE", (user["id"],))
        existing = cur.fetchone()
        if existing:
            return existing["id"]
        cur.execute(
            """INSERT INTO games (user_id, difficulty, rating_before, university_id)
               VALUES (%s, %s, %s, %s) RETURNING id""",
            (user["id"], difficulty, user["rating"], user["university_id"]),
        )
        game_id = cur.fetchone()["id"]
        total = max_score = 0
        for st in stages:
            ids = _pick_questions(cur, user["id"], st, difficulty)
            if not ids:
                continue
            cur.execute("SELECT * FROM questions WHERE id = ANY(%s)", (ids,))
            by_id = {r["id"]: r for r in cur.fetchall()}
            for pos, qid in enumerate(ids, start=1):
                q = by_id[qid]
                answer = q["options"][q["correct_index"]] if q["qtype"] == "test" else q["answer"]
                cur.execute(
                    """INSERT INTO game_answers (game_id, question_id, stage, position, time_limit, q_text, q_answer)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (game_id, qid, st["stage"], pos, st["time_limit"], q["text"], answer),
                )
                total += 1
                max_score += max_points_for(st["kind"])
        if total == 0:
            raise ValueError("Сұрақтар базасы бос — әкімші сұрақ қосуы керек.")
        cur.execute("UPDATE games SET total_count = %s, max_score = %s WHERE id = %s", (total, max_score, game_id))
    return game_id


def _expire_overdue(cur, game_id):
    cur.execute(
        """UPDATE game_answers
           SET answered_at = now(), timed_out = true, is_correct = false, points = 0
           WHERE game_id = %s AND answered_at IS NULL AND shown_at IS NOT NULL
             AND now() > shown_at + make_interval(secs => time_limit + %s)""",
        (game_id, GRACE_SECONDS),
    )


def _finalize(cur, game):
    cur.execute(
        """SELECT COALESCE(sum(points),0)::int AS score, count(*) FILTER (WHERE is_correct)::int AS correct
           FROM game_answers WHERE game_id = %s""", (game["id"],))
    agg = cur.fetchone()
    delta = rating_delta(agg["score"], game["max_score"], game["difficulty"])
    cur.execute("SELECT rating FROM users WHERE id = %s FOR UPDATE", (game["user_id"],))
    old = cur.fetchone()["rating"]
    new = max(0, old + delta)
    cur.execute("UPDATE users SET rating = %s WHERE id = %s", (new, game["user_id"]))
    cur.execute(
        """UPDATE games SET status = 'finished', finished_at = now(), score = %s, correct_count = %s,
                  rating_before = %s, rating_delta = %s WHERE id = %s""",
        (agg["score"], agg["correct"], old, new - old, game["id"]),
    )


def _stage_map():
    return {s["stage"]: s for s in load_stages()}


def _summary(cur, game_id, stage):
    cur.execute(
        """SELECT position, q_text, q_answer, answer_text, is_correct, points, timed_out, bet
           FROM game_answers WHERE game_id = %s AND stage = %s ORDER BY position""", (game_id, stage))
    return cur.fetchall()


def finish_now(game_id, user_id):
    """Ойынды мерзімінен бұрын аяқтау: жауап берілмеген сұрақтар 0 ұпай."""
    with db.transaction() as cur:
        cur.execute("SELECT * FROM games WHERE id = %s AND user_id = %s FOR UPDATE", (game_id, user_id))
        game = cur.fetchone()
        if not game or game["status"] != "active":
            return
        cur.execute(
            """UPDATE game_answers SET answered_at = now(), timed_out = true, is_correct = false, points = 0
               WHERE game_id = %s AND answered_at IS NULL""", (game_id,))
        _finalize(cur, game)


def get_state(game_id, user_id):
    stages = _stage_map()
    with db.transaction() as cur:
        cur.execute("SELECT * FROM games WHERE id = %s AND user_id = %s FOR UPDATE", (game_id, user_id))
        game = cur.fetchone()
        if not game:
            return None
        if game["status"] != "active":
            return {"phase": "finished"}
        _expire_overdue(cur, game_id)
        cur.execute(
            """SELECT ga.*, q.qtype, q.options, q.image_url, q.audio_url
               FROM game_answers ga LEFT JOIN questions q ON q.id = ga.question_id
               WHERE ga.game_id = %s ORDER BY ga.stage, ga.position""", (game_id,))
        rows = cur.fetchall()
        stage_order = sorted({r["stage"] for r in rows})
        pending = next((r for r in rows if r["answered_at"] is None), None)

        if pending is None:
            last = stage_order[-1]
            if game["summary_ack"] < last:
                return _summary_payload(cur, game, stages, last, rows, final=True)
            _finalize(cur, game)
            return {"phase": "finished"}

        stage_no = pending["stage"]
        idx = stage_order.index(stage_no)
        if idx > 0 and game["summary_ack"] < stage_order[idx - 1]:
            return _summary_payload(cur, game, stages, stage_order[idx - 1], rows)

        st = stages.get(stage_no, {"name": f"{stage_no}-кезең", "tagline": "", "rules": "", "kind": "open"})
        stage_rows = [r for r in rows if r["stage"] == stage_no]
        common = {
            "stage": stage_no, "stage_index": idx + 1, "stage_total": len(stage_order),
            "stage_name": st["name"], "kind": st["kind"],
            "answered_total": sum(1 for r in rows if r["answered_at"] is not None), "total": len(rows),
        }
        if game["intro_ack"] < stage_no:
            return {**common, "phase": "intro", "tagline": st["tagline"], "rules": st["rules"],
                    "count": len(stage_rows), "time_limit": pending["time_limit"]}

        if pending["shown_at"] is None:
            cur.execute("UPDATE game_answers SET shown_at = now() WHERE id = %s RETURNING shown_at", (pending["id"],))
            pending["shown_at"] = cur.fetchone()["shown_at"]
        cur.execute("SELECT EXTRACT(EPOCH FROM (%s::timestamptz + make_interval(secs => %s)) - now())::float AS rem",
                    (pending["shown_at"], pending["time_limit"]))
        remaining = max(0.0, cur.fetchone()["rem"])
        options = pending["options"]
        if isinstance(options, str):
            options = json.loads(options)
        return {
            **common, "phase": "question", "answer_id": pending["id"],
            "position": pending["position"], "count": len(stage_rows),
            "text": pending["q_text"], "qtype": pending["qtype"] or "open",
            "options": options if pending["qtype"] == "test" else None,
            "image_url": pending["image_url"], "audio_url": pending["audio_url"],
            "time_limit": pending["time_limit"], "remaining": round(remaining, 2),
            "can_bet": st["kind"] == "final",
        }


def _summary_payload(cur, game, stages, stage_no, rows, final=False):
    items = _summary(cur, game["id"], stage_no)
    st = stages.get(stage_no, {"name": f"{stage_no}-кезең"})
    return {
        "phase": "summary", "stage": stage_no, "stage_name": st["name"], "final": final,
        "points": sum(i["points"] for i in items),
        "correct": sum(1 for i in items if i["is_correct"]), "count": len(items),
        "items": [{"position": i["position"], "text": i["q_text"], "correct_answer": i["q_answer"].split("|")[0],
                   "your_answer": i["answer_text"] or "", "is_correct": bool(i["is_correct"]),
                   "points": i["points"], "timed_out": i["timed_out"], "bet": i["bet"]} for i in items],
    }


def acknowledge(game_id, user_id, kind, stage):
    column = {"intro": "intro_ack", "summary": "summary_ack"}.get(kind)
    if not column:
        return False
    db.query(f"UPDATE games SET {column} = GREATEST({column}, %s) WHERE id = %s AND user_id = %s AND status = 'active'",
             (int(stage), game_id, user_id))
    return True


def submit_answer(game_id, user_id, answer_id, answer_text=None, option_index=None, bet=False):
    stages = _stage_map()
    with db.transaction() as cur:
        cur.execute("SELECT * FROM games WHERE id = %s AND user_id = %s FOR UPDATE", (game_id, user_id))
        game = cur.fetchone()
        if not game or game["status"] != "active":
            return {"ok": False, "error": "Ойын белсенді емес"}
        cur.execute(
            """SELECT ga.*, q.qtype, q.options, q.correct_index, q.answer AS live_answer,
                      now() > ga.shown_at + make_interval(secs => ga.time_limit + %s) AS late
               FROM game_answers ga LEFT JOIN questions q ON q.id = ga.question_id
               WHERE ga.id = %s AND ga.game_id = %s FOR UPDATE OF ga""", (GRACE_SECONDS, answer_id, game_id))
        row = cur.fetchone()
        if not row or row["shown_at"] is None:
            return {"ok": False, "error": "Сұрақ табылмады"}
        if row["answered_at"] is not None:
            return {"ok": True, "already": True}

        kind = stages.get(row["stage"], {}).get("kind", "open")
        bet = bool(bet) and kind == "final"
        timed_out = bool(row["late"])
        text_value = (answer_text or "").strip()[:300]
        idx_value = None
        correct = False
        if not timed_out:
            if row["qtype"] == "test":
                options = row["options"] if not isinstance(row["options"], str) else json.loads(row["options"])
                try:
                    idx_value = int(option_index)
                except (TypeError, ValueError):
                    idx_value = None
                if idx_value is not None and 0 <= idx_value < len(options or []):
                    text_value = options[idx_value]
                    correct = idx_value == row["correct_index"]
            else:
                correct = check_open(text_value, row["q_answer"])
        if timed_out or (not text_value and idx_value is None):
            bet = False  # бос жауапқа бәс тігілмейді
        pts = points_for(kind, correct, bet) if not timed_out else 0
        cur.execute(
            """UPDATE game_answers SET answered_at = now(), answer_text = %s, answer_index = %s, bet = %s,
                      is_correct = %s, points = %s, timed_out = %s WHERE id = %s""",
            (text_value or None, idx_value, bet, correct and not timed_out, pts, timed_out, row["id"]),
        )
    return {"ok": True, "timed_out": timed_out}


def recalc_after_appeal(cur, game_id):
    """Апелляция қабылданғанда ойын ұпайы мен рейтингті қайта есептеу (әкімші серверінде шақырылады)."""
    cur.execute("SELECT * FROM games WHERE id = %s FOR UPDATE", (game_id,))
    game = cur.fetchone()
    cur.execute("""SELECT COALESCE(sum(points),0)::int AS score, count(*) FILTER (WHERE is_correct)::int AS correct
                   FROM game_answers WHERE game_id = %s""", (game_id,))
    agg = cur.fetchone()
    raw = rating_delta(agg["score"], game["max_score"], game["difficulty"])
    before = game["rating_before"] or 0
    new_delta = max(0, before + raw) - before  # рейтинг 0-ден төмен түспейді (_finalize-пен бірдей)
    diff = new_delta - game["rating_delta"]
    cur.execute("UPDATE users SET rating = GREATEST(0, rating + %s) WHERE id = %s", (diff, game["user_id"]))
    cur.execute("UPDATE games SET score = %s, correct_count = %s, rating_delta = %s WHERE id = %s",
                (agg["score"], agg["correct"], new_delta, game_id))
    return diff
