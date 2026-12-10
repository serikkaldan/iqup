"""Әкімші: сұрақтар базасы, импорт/экспорт, кезеңдер, сайыстар, өткізу орындары, сауалнама, жоба паспорты."""
import csv
import io
import json
import re
import uuid
from pathlib import Path

from flask import Response, abort, flash, redirect, render_template, request, url_for
from psycopg2 import errors as pg_errors

from iqup_common import db, web

IMAGE_EXT = {"jpg", "jpeg", "png", "webp", "gif"}
AUDIO_EXT = {"mp3", "ogg", "wav", "m4a", "mp4", "webm"}


SIGNATURES = {
    "jpg": [b"\xff\xd8\xff"], "jpeg": [b"\xff\xd8\xff"], "png": [b"\x89PNG\r\n\x1a\n"],
    "gif": [b"GIF87a", b"GIF89a"], "webp": [b"RIFF"], "mp3": [b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"],
    "ogg": [b"OggS"], "wav": [b"RIFF"], "webm": [b"\x1a\x45\xdf\xa3"],
}


def _content_ok(ext, head):
    """Файлдың нақты мазмұнын тексеру: кеңейтімі өзгертілген зиянды файлды өткізбеу."""
    if ext in ("m4a", "mp4"):
        return head[4:8] == b"ftyp"
    if ext == "webp":
        return head.startswith(b"RIFF") and head[8:12] == b"WEBP"
    if ext == "wav":
        return head.startswith(b"RIFF") and head[8:12] == b"WAVE"
    return any(head.startswith(sig) for sig in SIGNATURES.get(ext, []))


def _save_upload(file, allowed, media_dir):
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in allowed:
        raise ValueError(f"Файл түрі рұқсат етілмеген: .{ext}")
    head = file.stream.read(16)
    file.stream.seek(0)
    if not _content_ok(ext, head):
        raise ValueError("Файлдың мазмұны оның түріне сәйкес емес.")
    name = f"{uuid.uuid4().hex}.{ext}"
    file.save(Path(media_dir) / name)
    return f"/media/{name}"


_TRANSLIT = dict(zip("абвгғдеёжзийкқлмнңоөпрстуұүфхһцчшщъыіьэюя",
                     ["a","b","v","g","g","d","e","e","zh","z","i","i","k","q","l","m","n","n","o","o","p","r","s","t",
                      "u","u","u","f","h","h","ts","ch","sh","sh","","y","i","","e","iu","ia"]))


def slugify(text):
    """Кириллица тақырыпты URL-ге жарамды латын slug-қа айналдыру."""
    out = "".join(_TRANSLIT.get(ch, ch) for ch in (text or "").lower())
    out = re.sub(r"[^a-z0-9]+", "-", out).strip("-")
    return out[:120] or f"news-{uuid.uuid4().hex[:8]}"


def _question_from_form(f):
    qtype = f.get("qtype", "open")
    options = [o.strip() for o in f.getlist("options") if o.strip()]
    data = {
        "stage": f.get("stage", type=int), "qtype": qtype, "text": f.get("text", "").strip(),
        "explanation": f.get("explanation", "").strip() or None,
        "difficulty": f.get("difficulty", 2, type=int), "theme": f.get("theme", "").strip() or None,
        "mode": f.get("mode", "both"), "is_active": f.get("is_active") == "1",
        "source": f.get("source", "").strip() or None, "note": f.get("note", "").strip() or None,
        "image_url": f.get("image_url", "").strip() or None, "audio_url": f.get("audio_url", "").strip() or None,
    }
    errors = []
    if not data["text"]:
        errors.append("Сұрақ мәтінін жазыңыз.")
    if data["mode"] not in ("both", "online", "offline"):
        data["mode"] = "both"
    if data["difficulty"] not in (1, 2, 3):
        data["difficulty"] = 2
    if qtype == "test":
        ci = f.get("correct_index", type=int)
        if len(options) < 2:
            errors.append("Тест сұрағына кемінде 2 нұсқа керек.")
        if ci is None or not (0 <= ci < len(options)):
            errors.append("Дұрыс нұсқаны белгілеңіз.")
        data.update(options=json.dumps(options, ensure_ascii=False), correct_index=ci,
                    answer=options[ci] if ci is not None and 0 <= (ci or 0) < len(options) else None)
    else:
        answer = "|".join(a.strip() for a in f.get("answer", "").split("|") if a.strip())
        if not answer:
            errors.append("Дұрыс жауапты жазыңыз (баламаларды | арқылы бөліңіз).")
        data.update(options=None, correct_index=None, answer=answer)
    return data, errors


def _import_rows(items):
    """JSON/CSV импорты: бірдей мәтінді сұрақтар қайталанбайды."""
    added = skipped = 0
    errors = []
    with db.transaction() as cur:
        for n, it in enumerate(items, start=1):
            try:
                stage = int(it.get("stage"))
                qtype = (it.get("qtype") or ("test" if it.get("options") else "open")).strip()
                text = (it.get("text") or "").strip()
                options = it.get("options")
                if isinstance(options, str):
                    options = [o.strip() for o in options.split(";") if o.strip()]
                ci = it.get("correct_index")
                ci = int(ci) if ci not in (None, "") else None
                answer = (it.get("answer") or "").strip() or None
                if qtype == "test":
                    if not options or ci is None or not (0 <= ci < len(options)):
                        raise ValueError("тест нұсқалары/correct_index дұрыс емес")
                    answer = options[ci]
                elif not answer:
                    raise ValueError("answer бос")
                if not text:
                    raise ValueError("text бос")
                cur.execute("SELECT 1 FROM questions WHERE text = %s AND stage = %s", (text, stage))
                if cur.fetchone():
                    skipped += 1
                    continue
                cur.execute(
                    """INSERT INTO questions (stage, qtype, text, options, correct_index, answer, explanation, difficulty,
                                              theme, image_url, audio_url, mode, source, note)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (stage, qtype, text, json.dumps(options, ensure_ascii=False) if qtype == "test" else None,
                     ci if qtype == "test" else None, answer, it.get("explanation") or None,
                     int(it.get("difficulty") or 2), it.get("theme") or None, it.get("image_url") or None,
                     it.get("audio_url") or None, it.get("mode") or "both", it.get("source") or "импорт",
                     it.get("note") or None))
                added += 1
            except (ValueError, TypeError, KeyError) as exc:
                errors.append(f"{n}-жол: {exc}")
    return added, skipped, errors


def register(app, admin_required, current_admin, csv_response, media_dir):
    @app.template_filter("as_list")
    def as_list(value):
        if value is None:
            return []
        if isinstance(value, str):
            try:
                return json.loads(value)
            except json.JSONDecodeError:
                return []
        return list(value)

    # ---------------------------------------------------------------- сұрақтар
    @app.get("/questions")
    @admin_required
    def questions():
        stage = request.args.get("stage", type=int)
        mode = request.args.get("mode", "")
        q = request.args.get("q", "").strip()
        rows = db.query(
            """SELECT q.*, (SELECT count(*) FROM game_answers ga WHERE ga.question_id = q.id)::int AS used,
                      (SELECT round(100.0 * avg(ga.is_correct::int)) FROM game_answers ga
                        WHERE ga.question_id = q.id AND ga.answered_at IS NOT NULL) AS success
               FROM questions q
               WHERE (%s::int IS NULL OR q.stage = %s) AND (%s = '' OR q.mode = %s)
                 AND (%s = '' OR q.text ILIKE %s OR q.answer ILIKE %s)
               ORDER BY q.stage, q.id""", (stage, stage, mode, mode, q, f"%{q}%", f"%{q}%"))
        stages = db.query("SELECT * FROM stages ORDER BY stage")
        counts = db.query("""SELECT stage, count(*) FILTER (WHERE is_active AND mode <> 'offline')::int AS online,
                                    count(*) FILTER (WHERE is_active)::int AS total
                             FROM questions GROUP BY stage""")
        return render_template("questions.html", rows=rows, stages=stages, stage=stage, mode=mode, q=q,
                               counts={c["stage"]: c for c in counts})

    def _form_page(question, stages, errors=None):
        for e in errors or []:
            flash(e, "danger")
        return render_template("question_form.html", qn=question, stages=stages)

    @app.route("/questions/new", methods=["GET", "POST"])
    @app.route("/questions/<int:qid>/edit", methods=["GET", "POST"])
    @admin_required
    def question_edit(qid=None):
        stages = db.query("SELECT * FROM stages ORDER BY stage")
        question = db.query("SELECT * FROM questions WHERE id = %s", (qid,), one=True) if qid else None
        if qid and not question:
            abort(404)
        if request.method == "POST":
            data, errors = _question_from_form(request.form)
            try:
                img = _save_upload(request.files.get("image_file"), IMAGE_EXT, media_dir)
                aud = _save_upload(request.files.get("audio_file"), AUDIO_EXT, media_dir)
            except ValueError as exc:
                errors.append(str(exc))
                img = aud = None
            if img:
                data["image_url"] = img
            if aud:
                data["audio_url"] = aud
            if request.form.get("remove_image"):
                data["image_url"] = None
            if request.form.get("remove_audio"):
                data["audio_url"] = None
            if errors:
                return _form_page({**(question or {}), **data}, stages, errors)
            cols = list(data)
            if qid:
                db.query("UPDATE questions SET " + ", ".join(f"{c} = %s" for c in cols) + ", updated_at = now() WHERE id = %s",
                         [data[c] for c in cols] + [qid])
                flash(f"#{qid} сұрақ сақталды.", "success")
            else:
                row = db.query("INSERT INTO questions (" + ", ".join(cols) + ") VALUES (" + ", ".join(["%s"] * len(cols)) +
                               ") RETURNING id", [data[c] for c in cols], one=True)
                flash(f"Жаңа сұрақ #{row['id']} қосылды.", "success")
            return redirect(url_for("questions", stage=data["stage"]))
        if question is None:
            question = {"stage": request.args.get("stage", 1, type=int), "qtype": "test", "difficulty": 2,
                        "mode": "both", "is_active": True, "options": ["", "", ""]}
        return _form_page(question, stages)

    @app.post("/questions/<int:qid>/toggle")
    @admin_required
    def question_toggle(qid):
        db.query("UPDATE questions SET is_active = NOT is_active, updated_at = now() WHERE id = %s", (qid,))
        return redirect(request.referrer or url_for("questions"))

    @app.post("/questions/<int:qid>/delete")
    @admin_required
    def question_delete(qid):
        db.query("DELETE FROM questions WHERE id = %s", (qid,))
        flash(f"#{qid} сұрақ өшірілді. Бұрынғы ойын нәтижелері сақталды.", "info")
        return redirect(request.referrer or url_for("questions"))

    @app.route("/questions/import", methods=["GET", "POST"])
    @admin_required
    def questions_import():
        if request.method == "POST":
            file = request.files.get("file")
            raw = file.read().decode("utf-8-sig") if file and file.filename else request.form.get("raw", "")
            if not raw.strip():
                flash("Файл таңдаңыз немесе мәтін қойыңыз.", "warning")
                return redirect(url_for("questions_import"))
            try:
                if raw.lstrip().startswith(("{", "[")):
                    data = json.loads(raw)
                    items = data.get("questions", []) if isinstance(data, dict) else data
                else:
                    items = list(csv.DictReader(io.StringIO(raw)))
            except (json.JSONDecodeError, csv.Error) as exc:
                flash(f"Файлды оқу мүмкін болмады: {exc}", "danger")
                return redirect(url_for("questions_import"))
            added, skipped, errors = _import_rows(items)
            flash(f"Импорт: {added} сұрақ қосылды, {skipped} қайталанған өткізілді.", "success" if added else "info")
            for e in errors[:10]:
                flash(e, "warning")
            return redirect(url_for("questions"))
        return render_template("questions_import.html")

    @app.get("/questions/export.json")
    @admin_required
    def questions_export():
        rows = db.query("SELECT * FROM questions ORDER BY stage, id")
        keys = ["stage", "qtype", "text", "options", "correct_index", "answer", "explanation", "difficulty",
                "theme", "image_url", "audio_url", "mode", "source", "note", "is_active"]
        payload = {"questions": [{k: r[k] for k in keys if r[k] is not None} for r in rows]}
        return Response(json.dumps(payload, ensure_ascii=False, indent=2), mimetype="application/json",
                        headers={"Content-Disposition": "attachment; filename=iqup_questions.json"})

    # ---------------------------------------------------------------- кезеңдер
    @app.route("/stages", methods=["GET", "POST"])
    @admin_required
    def stages():
        if request.method == "POST":
            with db.transaction() as cur:
                cur.execute("SELECT stage FROM stages")
                for (st,) in [(r["stage"],) for r in cur.fetchall()]:
                    p = f"s{st}_"
                    cnt = request.form.get(p + "count", type=int)
                    tl = request.form.get(p + "time", type=int)
                    if not cnt or not tl or not (1 <= cnt <= 20) or not (10 <= tl <= 600):
                        continue
                    cur.execute("""UPDATE stages SET name=%s, tagline=%s, rules=%s, question_count=%s, time_limit=%s
                                   WHERE stage=%s""",
                                (request.form.get(p + "name", "").strip() or f"{st}-кезең",
                                 request.form.get(p + "tagline", "").strip(), request.form.get(p + "rules", "").strip(),
                                 cnt, tl, st))
            flash("Кезең баптаулары сақталды. Жаңа ойындарға қолданылады.", "success")
            return redirect(url_for("stages"))
        return render_template("stages.html", stages=db.query("SELECT * FROM stages ORDER BY stage"))

    # ---------------------------------------------------------------- сайыстар (каталог)
    @app.get("/events")
    @admin_required
    def events_admin():
        rows = db.query("""SELECT e.*, (SELECT count(*) FROM survey_responses s WHERE s.event_id = e.id)::int AS responses
                           FROM events e ORDER BY e.id DESC""")
        return render_template("events.html", rows=rows)

    @app.route("/events/new", methods=["GET", "POST"])
    @app.route("/events/<int:eid>/edit", methods=["GET", "POST"])
    @admin_required
    def event_edit(eid=None):
        ev = db.query("SELECT * FROM events WHERE id = %s", (eid,), one=True) if eid else None
        if eid and not ev:
            abort(404)
        if request.method == "POST":
            f = request.form
            data = {k: f.get(k, "").strip() or None for k in
                    ("slug", "title", "summary", "description", "audience", "format", "prize", "event_date", "location", "image_url")}
            data["is_published"] = f.get("is_published") == "1"
            try:
                img = _save_upload(request.files.get("image_file"), IMAGE_EXT, media_dir)
            except ValueError as exc:
                flash(str(exc), "danger")
                img = None
            if img:
                data["image_url"] = img
            errs = [m for k, m in (("slug", "Slug"), ("title", "Атауы"), ("summary", "Қысқаша сипаттама"),
                                   ("description", "Толық сипаттама"), ("audience", "Аудитория"), ("format", "Формат"))
                    if not data[k]]
            if data["slug"] and not re.match(r"^[a-z0-9-]+$", data["slug"]):
                errs.append("Slug тек латын кіші әріптері, сан және «-»")
            if errs:
                flash("Толтырыңыз: " + ", ".join(errs), "danger")
                return render_template("event_form.html", ev={**(ev or {}), **data})
            cols = list(data)
            try:
                if eid:
                    db.query("UPDATE events SET " + ", ".join(f"{c}=%s" for c in cols) + " WHERE id=%s",
                             [data[c] for c in cols] + [eid])
                else:
                    db.query("INSERT INTO events (" + ", ".join(cols) + ") VALUES (" + ", ".join(["%s"] * len(cols)) + ")",
                             [data[c] for c in cols])
            except pg_errors.UniqueViolation:
                flash("Мұндай slug бар.", "danger")
                return render_template("event_form.html", ev={**(ev or {}), **data})
            flash("Сайыс сақталды. Ашық бетте standby арқылы бірнеше секундта көрінеді.", "success")
            return redirect(url_for("events_admin"))
        return render_template("event_form.html", ev=ev or {"is_published": True})

    # ---------------------------------------------------------------- жаңалықтар (өткен оффлайн сайыстар)
    @app.get("/news")
    @admin_required
    def news_admin():
        rows = db.query("""SELECT n.*, e.title AS event_title, cardinality(n.gallery) AS photos
                           FROM news n LEFT JOIN events e ON e.id = n.event_id
                           ORDER BY n.happened_on DESC NULLS LAST, n.id DESC""")
        return render_template("news.html", rows=rows)

    @app.route("/news/new", methods=["GET", "POST"])
    @app.route("/news/<int:nid>/edit", methods=["GET", "POST"])
    @admin_required
    def news_edit(nid=None):
        item = db.query("SELECT * FROM news WHERE id = %s", (nid,), one=True) if nid else None
        if nid and not item:
            abort(404)
        events = db.query("SELECT id, title FROM events ORDER BY event_date DESC NULLS LAST, id DESC")
        if request.method == "POST":
            f = request.form
            data = {
                "title": f.get("title", "").strip()[:160], "summary": f.get("summary", "").strip()[:300],
                "body": f.get("body", "").strip(), "slug": (f.get("slug", "").strip().lower() or slugify(f.get("title", "")))[:140],
                "happened_on": f.get("happened_on") or None, "event_id": f.get("event_id", type=int),
                "is_published": f.get("is_published") == "1",
            }
            gallery = [g for g in (item["gallery"] if item else []) if g not in f.getlist("remove_gallery")]
            cover = item["cover_url"] if item else None
            try:
                new_cover = _save_upload(request.files.get("cover_file"), IMAGE_EXT, media_dir)
                files = [x for x in request.files.getlist("gallery_files") if x and x.filename][:30]
                gallery += [u for u in (_save_upload(x, IMAGE_EXT, media_dir) for x in files) if u]
            except ValueError as exc:
                flash(str(exc), "danger")
                return render_template("news_form.html", item={**(item or {}), **data, "gallery": gallery}, events=events)
            if new_cover:
                cover = new_cover
            if f.get("remove_cover") == "1":
                cover = None
            if not cover and gallery:  # мұқаба таңдалмаса, галереяның алғашқы суреті
                cover = gallery[0]
            errs = [m for k, m in (("title", "Тақырып"), ("summary", "Қысқаша мазмұны")) if not data[k]]
            if not re.match(r"^[a-z0-9-]+$", data["slug"] or ""):
                errs.append("Slug (латынша)")
            if errs:
                flash("Толтырыңыз: " + ", ".join(errs), "danger")
                return render_template("news_form.html", item={**(item or {}), **data, "gallery": gallery,
                                                               "cover_url": cover}, events=events)
            data.update(cover_url=cover, gallery=gallery)
            cols = list(data)
            try:
                if nid:
                    db.query("UPDATE news SET " + ", ".join(f"{c}=%s" for c in cols) + " WHERE id=%s",
                             [data[c] for c in cols] + [nid])
                else:
                    db.query("INSERT INTO news (" + ", ".join(cols) + ") VALUES (" + ", ".join(["%s"] * len(cols)) + ")",
                             [data[c] for c in cols])
            except pg_errors.UniqueViolation:
                flash("Мұндай slug бар, басқасын жазыңыз.", "danger")
                return render_template("news_form.html", item={**(item or {}), **data}, events=events)
            flash("Жаңалық сақталды.", "success")
            return redirect(url_for("news_admin"))
        return render_template("news_form.html", item=item or {"is_published": True, "gallery": []}, events=events)

    @app.post("/news/<int:nid>/delete")
    @admin_required
    def news_delete(nid):
        db.query("DELETE FROM news WHERE id = %s", (nid,))
        flash("Жаңалық өшірілді.", "info")
        return redirect(url_for("news_admin"))

    @app.post("/events/<int:eid>/delete")
    @admin_required
    def event_delete(eid):
        db.query("DELETE FROM events WHERE id = %s", (eid,))
        flash("Сайыс өшірілді.", "info")
        return redirect(url_for("events_admin"))

    # ---------------------------------------------------------------- өткізу орындары
    @app.route("/venues", methods=["GET", "POST"])
    @admin_required
    def venues():
        if request.method == "POST":
            f = request.form
            vid = f.get("id", type=int)
            try:
                vals = (f.get("name", "").strip(), f.get("address", "").strip(), float(f.get("latitude")),
                        float(f.get("longitude")), f.get("phone", "").strip() or None, f.get("email", "").strip() or None)
                if not vals[0] or not vals[1]:
                    raise ValueError
            except (TypeError, ValueError):
                flash("Атауы, мекенжайы және координаттары міндетті.", "danger")
                return redirect(url_for("venues"))
            if vid:
                db.query("UPDATE venues SET name=%s, address=%s, latitude=%s, longitude=%s, phone=%s, email=%s WHERE id=%s",
                         vals + (vid,))
            else:
                db.query("INSERT INTO venues (name, address, latitude, longitude, phone, email) VALUES (%s,%s,%s,%s,%s,%s)", vals)
            flash("Сақталды.", "success")
            return redirect(url_for("venues"))
        return render_template("venues.html", rows=db.query("SELECT * FROM venues ORDER BY id"))

    @app.post("/venues/<int:vid>/delete")
    @admin_required
    def venue_delete(vid):
        db.query("DELETE FROM venues WHERE id = %s", (vid,))
        flash("Өшірілді.", "info")
        return redirect(url_for("venues"))

    # ---------------------------------------------------------------- сауалнама (standby-дан оқылады)
    def _survey_rows():
        ev = request.args.get("event", type=int)
        rating = request.args.get("rating", type=int)
        return db.query(
            """SELECT s.*, e.title, u.full_name, u.email FROM survey_responses s JOIN events e ON e.id = s.event_id
               LEFT JOIN users u ON u.id = s.user_id
               WHERE (%s::int IS NULL OR s.event_id = %s) AND (%s::int IS NULL OR s.rating = %s)
               ORDER BY s.created_at DESC""", (ev, ev, rating, rating), read=True), ev, rating

    @app.get("/survey")
    @admin_required
    def survey():
        rows, ev, rating = _survey_rows()
        events = db.query("SELECT id, title FROM events ORDER BY id DESC", read=True)
        summary = db.query("""SELECT e.title, count(s.id)::int AS n, round(avg(s.rating),2) AS avg
                              FROM events e LEFT JOIN survey_responses s ON s.event_id = e.id
                              GROUP BY e.id ORDER BY n DESC""", read=True)
        return render_template("survey.html", rows=rows, events=events, ev=ev, rating=rating, summary=summary)

    @app.get("/survey/export.csv")
    @admin_required
    def survey_export():
        rows, _, _ = _survey_rows()
        return csv_response("iqup_survey.csv", ["id", "event", "user", "email", "rating", "intent", "comment", "created_at"],
                            [[r["id"], r["title"], r["full_name"], r["email"], r["rating"], r["intent"], r["comment"],
                              r["created_at"]] for r in rows])

    @app.post("/survey/<int:sid>/delete")
    @admin_required
    def survey_delete(sid):
        db.query("DELETE FROM survey_responses WHERE id = %s", (sid,))
        flash("Жауап өшірілді.", "info")
        return redirect(request.referrer or url_for("survey"))

    # ---------------------------------------------------------------- сайт баптаулары (ойын музыкасы)
    MUSIC_EXT = {"mp3", "ogg", "m4a", "wav"}

    def _set_setting(key, value):
        db.query("""INSERT INTO site_settings (key, value, updated_at) VALUES (%s, %s, now())
                    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()""", (key, value))

    @app.route("/settings", methods=["GET", "POST"])
    @admin_required
    def settings():
        if request.method == "POST":
            action = request.form.get("action")
            if action == "music_upload":
                try:
                    url = _save_upload(request.files.get("music_file"), MUSIC_EXT, media_dir)
                except ValueError as exc:
                    flash(str(exc), "danger")
                    url = None
                if url:
                    _set_setting("game_music_url", url)
                    flash("Жаңа музыка орнатылды. Келесі ойыннан бастап ойнайды.", "success")
                elif url is None and not request.files.get("music_file"):
                    flash("Файл таңдаңыз.", "warning")
            elif action == "music_reset":
                _set_setting("game_music_url", None)
                flash("IQUP плейлисті қайтарылды.", "success")
            elif action == "music_toggle":
                _set_setting("game_music_enabled", "1" if request.form.get("enabled") == "1" else "0")
                flash("Сақталды.", "success")
            return redirect(url_for("settings"))
        cfg = db.get_settings()
        return render_template("settings.html", cfg=cfg,
                               tracks=[(n, url_for("static", filename=f"media/music/{n}.mp3"))
                                       for n in web.MUSIC_SHOW + web.MUSIC_THINK])

    # ---------------------------------------------------------------- университет беті (сипаттама, логотип)
    LOGO_EXT = {"png", "jpg", "jpeg", "webp"}  # SVG әдейі рұқсат етілмейді: ішінде скрипт болуы мүмкін

    @app.post("/universities/<code>/profile")
    @admin_required
    def university_profile(code):
        uni = db.query("SELECT id FROM universities WHERE code = %s", (code,), one=True)
        if not uni:
            abort(404)
        f = request.form
        website = f.get("website", "").strip() or None
        if website and not re.match(r"^https?://[\w.-]+(/\S*)?$", website):
            flash("Сайт мекенжайы https:// деп басталуы керек.", "warning")
            return redirect(url_for("university_detail", code=code))
        founded = f.get("founded", type=int)
        if founded is not None and not 1800 <= founded <= 2100:
            founded = None
        logo = None
        try:
            logo = _save_upload(request.files.get("logo_file"), LOGO_EXT, media_dir)
        except ValueError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("university_detail", code=code))
        if f.get("logo_remove") == "1":
            db.query("UPDATE universities SET logo_url = NULL, logo_wide_url = NULL WHERE id = %s", (uni["id"],))
        elif logo:  # жаңа логотип барлық жерде қолданылады
            db.query("UPDATE universities SET logo_url = %s, logo_wide_url = NULL WHERE id = %s", (logo, uni["id"]))
        db.query("UPDATE universities SET description = %s, founded = %s, website = %s WHERE id = %s",
                 (f.get("description", "").strip()[:2000] or None, founded, website, uni["id"]))
        flash("Университет беті жаңартылды.", "success")
        return redirect(url_for("university_detail", code=code))

    # ---------------------------------------------------------------- жоба паспорты (Lab 13)
    @app.route("/project", methods=["GET", "POST"])
    @admin_required
    def project():
        fields = ["project_name", "tagline", "problem_solution", "target_audience", "market_analysis",
                  "competitors", "tam_sam_som", "mvp_conclusion", "decision", "next_metric"]
        if request.method == "POST":
            data = {k: request.form.get(k, "").strip() for k in fields}
            if data["decision"] not in ("build", "pivot", "stop"):
                data["decision"] = "build"
            if not data["project_name"] or not data["tagline"]:
                flash("Жоба атауы мен ұранын толтырыңыз.", "danger")
            else:
                db.query("UPDATE project_profile SET " + ", ".join(f"{k}=%s" for k in fields) + ", updated_at=now() WHERE id=1",
                         [data[k] for k in fields])
                flash("Жоба паспорты primary серверде сақталды.", "success")
            return redirect(url_for("project"))
        prof = db.query("SELECT * FROM project_profile WHERE id = 1", one=True)
        return render_template("project.html", p=prof)
