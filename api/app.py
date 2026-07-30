"""
app.py — all Flask routes for The Light.

This module defines the `app` Flask instance and every /api/* route.
It is imported by api/index.py, which is the actual entry point Vercel's
Python runtime looks for.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

from flask import Flask, request, jsonify, send_from_directory
from bson import ObjectId
from bson.errors import InvalidId

sys.path.append(os.path.dirname(__file__))
from services.db import get_db, now, is_db_available, memory_store, next_memory_id  # noqa: E402
from services import ai  # noqa: E402

# Project root is one level up from this file (api/app.py -> project root).
# On Vercel, static files are served by vercel.json's routing instead, but we
# still wire this up so `python api/index.py` works for local development.
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

app = Flask(
    __name__,
    static_folder=os.path.join(PROJECT_ROOT, "static"),
    static_url_path="/static",
)


@app.route("/")
def serve_index():
    """Serve the frontend entry point for local development."""
    return send_from_directory(PROJECT_ROOT, "index.html")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def oid(id_str):
    try:
        return ObjectId(id_str)
    except (InvalidId, TypeError):
        return None


def serialize(doc):
    """Convert Mongo document(s) to JSON-safe dicts (stringify _id, dates)."""
    if doc is None:
        return None
    if isinstance(doc, list):
        return [serialize(d) for d in doc]
    out = dict(doc)
    if "_id" in out:
        out["_id"] = str(out["_id"])
    for k, v in out.items():
        if isinstance(v, datetime):
            out[k] = v.isoformat()
    return out


def week_start(dt=None):
    """Return the Monday 00:00 UTC of the week containing dt (default: now)."""
    dt = dt or now()
    monday = dt - timedelta(days=dt.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "ok": True,
        "db": is_db_available(),
        "aiKeyConfigured": ai.has_key(),
    })


# ---------------------------------------------------------------------------
# Books
# ---------------------------------------------------------------------------

@app.route("/api/books", methods=["GET", "POST", "DELETE"])
def books():
    db = get_db()

    if request.method == "GET":
        if db is not None:
            try:
                docs = list(db.books.find().sort("createdAt", -1))
                return jsonify(serialize(docs))
            except Exception as e:
                print(f"[app.py] Mongo GET /api/books failed, falling back to memory: {e}")
        return jsonify(memory_store()["books"])

    if request.method == "POST":
        data = request.get_json(force=True, silent=True) or {}
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify({"error": "title is required"}), 400
        book = {
            "title": title,
            "author": (data.get("author") or "").strip(),
            "notes": (data.get("notes") or "").strip(),
            "createdAt": now(),
        }
        if db is not None:
            try:
                result = db.books.insert_one(book)
                book["_id"] = result.inserted_id
                return jsonify(serialize(book)), 201
            except Exception as e:
                print(f"[app.py] Mongo POST /api/books failed, falling back to memory: {e}")
        book["_id"] = next_memory_id()
        memory_store()["books"].insert(0, book)
        return jsonify(serialize(book)), 201

    if request.method == "DELETE":
        book_id = request.args.get("id")
        if not book_id:
            return jsonify({"error": "id query param required"}), 400
        if db is not None:
            _id = oid(book_id)
            if not _id:
                return jsonify({"error": "invalid id"}), 400
            db.books.delete_one({"_id": _id})
            return jsonify({"ok": True})
        store = memory_store()
        store["books"] = [b for b in store["books"] if str(b["_id"]) != book_id]
        return jsonify({"ok": True})


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

@app.route("/api/sessions/start", methods=["POST"])
def start_session():
    db = get_db()
    data = request.get_json(force=True, silent=True) or {}

    session_doc = {
        "bookId": data.get("bookId"),
        "scenario": data.get("scenario"),
        "plannedMinutes": data.get("plannedMinutes", 10),
        "actualSpeakingSeconds": 0,
        "transcript": "",
        "createdAt": now(),
    }

    if db is not None:
        result = db.sessions.insert_one(session_doc)
        session_doc["_id"] = result.inserted_id
        return jsonify(serialize(session_doc)), 201

    session_doc["_id"] = next_memory_id()
    memory_store()["sessions"].insert(0, session_doc)
    return jsonify(serialize(session_doc)), 201


@app.route("/api/sessions/<session_id>/analyze", methods=["POST"])
def analyze_session(session_id):
    """
    Receives the auto-captured audio (multipart form field 'audio'),
    transcribes it, analyzes it, DISCARDS the audio bytes immediately
    after use, and stores only transcript + metrics + feedback.
    """
    db = get_db()

    audio_file = request.files.get("audio")
    actual_seconds = int(request.form.get("actualSpeakingSeconds", 0) or 0)
    context_meta = {
        "bookId": request.form.get("bookId"),
        "scenario": request.form.get("scenario"),
        "actualSpeakingSeconds": actual_seconds,
    }

    audio_bytes = None
    mimetype = "audio/webm"
    if audio_file:
        mimetype = audio_file.mimetype or mimetype
        audio_bytes = audio_file.read()  # held in memory only, never written to disk/storage

    transcript = ai.transcribe_audio(audio_bytes, mimetype) if audio_bytes else ""
    # Audio bytes go out of scope right after this line — never persisted, never stored.
    audio_bytes = None

    feedback = ai.analyze_transcript(transcript, context_meta)

    update_fields = {
        "transcript": transcript,
        "actualSpeakingSeconds": actual_seconds,
    }

    if db is not None:
        _id = oid(session_id)
        if _id:
            db.sessions.update_one({"_id": _id}, {"$set": update_fields})
        feedback_doc = {"sessionId": session_id, **feedback, "createdAt": now()}
        db.feedback.insert_one(feedback_doc)
        _mark_vocab_goal_usage(db, transcript)
    else:
        store = memory_store()
        for s in store["sessions"]:
            if str(s["_id"]) == session_id:
                s.update(update_fields)
        feedback_doc = {"sessionId": session_id, **feedback, "createdAt": now()}
        store["feedback"].insert(0, feedback_doc)

    return jsonify(serialize(feedback_doc))


@app.route("/api/sessions/<session_id>", methods=["GET"])
def get_session(session_id):
    db = get_db()
    if db is not None:
        _id = oid(session_id)
        sess = db.sessions.find_one({"_id": _id}) if _id else None
        fb = db.feedback.find_one({"sessionId": session_id}, sort=[("createdAt", -1)])
        if not sess:
            return jsonify({"error": "not found"}), 404
        return jsonify({"session": serialize(sess), "feedback": serialize(fb)})

    store = memory_store()
    sess = next((s for s in store["sessions"] if str(s["_id"]) == session_id), None)
    fb = next((f for f in store["feedback"] if f["sessionId"] == session_id), None)
    if not sess:
        return jsonify({"error": "not found"}), 404
    return jsonify({"session": serialize(sess), "feedback": serialize(fb)})


# ---------------------------------------------------------------------------
# Vocabulary goals
# ---------------------------------------------------------------------------

DEFAULT_VOCAB_POOL = [
    "articulate", "compelling", "nuanced", "candid", "resilient",
    "meticulous", "insightful", "pragmatic", "eloquent", "versatile",
]


@app.route("/api/vocab-goal", methods=["GET", "POST"])
def vocab_goal():
    db = get_db()
    ws = week_start()

    if request.method == "GET":
        if db is not None:
            doc = db.vocabGoals.find_one({"weekStart": ws})
            if not doc:
                doc = _create_default_vocab_goal(db, ws)
            return jsonify(serialize(doc))
        store = memory_store()
        doc = next((v for v in store["vocabGoals"] if v["weekStart"] == ws), None)
        if not doc:
            import random
            doc = {"_id": next_memory_id(), "weekStart": ws,
                   "words": [{"word": w, "used": False} for w in random.sample(DEFAULT_VOCAB_POOL, 4)]}
            store["vocabGoals"].insert(0, doc)
        return jsonify(serialize(doc))

    data = request.get_json(force=True, silent=True) or {}
    words = data.get("words") or []
    doc = {"weekStart": ws, "words": [{"word": w, "used": False} for w in words]}
    if db is not None:
        db.vocabGoals.update_one({"weekStart": ws}, {"$set": doc}, upsert=True)
        return jsonify(serialize(db.vocabGoals.find_one({"weekStart": ws})))
    store = memory_store()
    store["vocabGoals"] = [v for v in store["vocabGoals"] if v["weekStart"] != ws]
    doc["_id"] = next_memory_id()
    store["vocabGoals"].insert(0, doc)
    return jsonify(serialize(doc))


def _create_default_vocab_goal(db, ws):
    import random
    doc = {"weekStart": ws, "words": [{"word": w, "used": False} for w in random.sample(DEFAULT_VOCAB_POOL, 4)]}
    result = db.vocabGoals.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


def _mark_vocab_goal_usage(db, transcript):
    if not transcript:
        return
    ws = week_start()
    doc = db.vocabGoals.find_one({"weekStart": ws})
    if not doc:
        return
    lower = transcript.lower()
    changed = False
    for w in doc["words"]:
        if not w["used"] and w["word"].lower() in lower:
            w["used"] = True
            changed = True
    if changed:
        db.vocabGoals.update_one({"_id": doc["_id"]}, {"$set": {"words": doc["words"]}})


# ---------------------------------------------------------------------------
# Progress
# ---------------------------------------------------------------------------

@app.route("/api/progress", methods=["GET"])
def progress():
    db = get_db()
    if db is not None:
        sessions = list(db.sessions.find().sort("createdAt", 1))
        feedbacks = list(db.feedback.find().sort("createdAt", 1))
    else:
        store = memory_store()
        sessions = sorted(store["sessions"], key=lambda s: s["createdAt"])
        feedbacks = sorted(store["feedback"], key=lambda f: f["createdAt"])

    fb_by_session = {f["sessionId"]: f for f in feedbacks}

    combined = []
    for s in sessions:
        fb = fb_by_session.get(str(s["_id"]))
        if fb:
            combined.append({"session": s, "feedback": fb})

    this_week_start = week_start()
    last_week_start = this_week_start - timedelta(days=7)

    def in_range(entry, start, end):
        d = entry["session"]["createdAt"]
        return start <= d < end

    this_week = [c for c in combined if in_range(c, this_week_start, this_week_start + timedelta(days=7))]
    last_week = [c for c in combined if in_range(c, last_week_start, this_week_start)]

    def avg(items, path):
        vals = [_get_path(c["feedback"], path) for c in items]
        vals = [v for v in vals if isinstance(v, (int, float))]
        return round(sum(vals) / len(vals), 1) if vals else 0

    this_avg_score = avg(this_week, "score")
    last_avg_score = avg(last_week, "score")

    def fillers_per_min(items):
        total_fillers, total_minutes = 0, 0
        for c in items:
            total_fillers += sum(f.get("count", 0) for f in c["feedback"].get("fillerWords", []))
            secs = c["session"].get("actualSpeakingSeconds", 0) or 1
            total_minutes += secs / 60
        return round(total_fillers / total_minutes, 2) if total_minutes else 0

    this_fpm = fillers_per_min(this_week)
    last_fpm = fillers_per_min(last_week)

    streak = _compute_streak(sessions)

    trend = []
    for c in combined[-14:]:
        trend.append({
            "date": c["session"]["createdAt"].isoformat() if isinstance(c["session"]["createdAt"], datetime) else c["session"]["createdAt"],
            "score": c["feedback"].get("score", 0),
            "pronunciation": c["feedback"].get("pronunciation", {}).get("score", 0),
            "fillers": sum(f.get("count", 0) for f in c["feedback"].get("fillerWords", [])),
        })

    def verdict():
        if not last_week:
            return "Keep practicing daily to start seeing week-over-week trends!"
        if this_fpm < last_fpm:
            pct = round((1 - (this_fpm / last_fpm if last_fpm else 1)) * 100)
            return f"Fillers down {pct}% this week — you're improving!"
        if this_avg_score > last_avg_score:
            return "Your overall score is trending up this week. Nice work!"
        return "Keep practicing consistently — improvement often shows up after a few more sessions."

    return jsonify({
        "totalSessions": len(sessions),
        "streak": streak,
        "thisWeek": {"avgScore": this_avg_score, "fillersPerMinute": this_fpm, "sessionCount": len(this_week)},
        "lastWeek": {"avgScore": last_avg_score, "fillersPerMinute": last_fpm, "sessionCount": len(last_week)},
        "verdict": verdict(),
        "trend": trend,
    })


def _get_path(d, path):
    cur = d
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _compute_streak(sessions):
    if not sessions:
        return 0
    dates = set()
    for s in sessions:
        d = s["createdAt"]
        if isinstance(d, datetime):
            dates.add(d.date())
    if not dates:
        return 0
    streak = 0
    cursor = datetime.now(timezone.utc).date()
    while cursor in dates:
        streak += 1
        cursor -= timedelta(days=1)
    return streak