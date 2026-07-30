"""
db.py — MongoDB connection + helpers.

IMPORTANT (serverless note):
Vercel's Python runtime may reuse the same process/container across
invocations ("warm starts"), but it can also spin up fresh ones at any time.
We cache the Mongo client in a module-level variable so that on a warm start
we reuse the existing connection pool instead of opening a brand new one on
every single request. On a cold start, a new client is created once and then
cached for the lifetime of that container.
"""

import os
from datetime import datetime, timezone

from pymongo import MongoClient
from pymongo.server_api import ServerApi
from dotenv import load_dotenv

# Load variables from a local .env file (no-op on Vercel, where env vars are
# already injected directly — this only matters for local development).
load_dotenv()

_client = None
_db = None

DB_NAME = "thelight"


def get_db():
    """Return a cached MongoDB database handle, creating the client once."""
    global _client, _db

    if _db is not None:
        return _db

    uri = os.environ.get("MONGODB_URI")
    if not uri:
        # No DB configured — return None and let callers degrade gracefully.
        return None

    try:
        _client = MongoClient(uri, server_api=ServerApi("1"), serverSelectionTimeoutMS=8000)
        _db = _client[DB_NAME]
        return _db
    except Exception as e:
        print(f"[db.py] Failed to connect to MongoDB: {e}")
        return None


def now():
    return datetime.now(timezone.utc)


def is_db_available():
    return get_db() is not None


# ---------------------------------------------------------------------------
# In-memory fallback store (used only if MONGODB_URI is missing, so the app
# still runs end-to-end for local testing / demo purposes without a DB).
# NOTE: this resets on every cold start on Vercel — it's a convenience for
# local dev only, not a substitute for MongoDB in production.
# ---------------------------------------------------------------------------
_memory_store = {
    "books": [],
    "sessions": [],
    "feedback": [],
    "vocabGoals": [],
    "_id_counter": 1,
}


def next_memory_id():
    _memory_store["_id_counter"] += 1
    return str(_memory_store["_id_counter"])


def memory_store():
    return _memory_store