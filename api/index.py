"""
api/index.py — Vercel serverless entry point.

Vercel's Python runtime looks for a WSGI-compatible callable in this file.
We simply import the Flask `app` object built in app.py and expose it here
as `app`, which Vercel's @vercel/python builder auto-detects and wraps.

This also works perfectly for local development:
    python api/index.py
runs a normal Flask dev server on http://localhost:5000
"""

import os
import sys

sys.path.append(os.path.dirname(__file__))

from app import app  # noqa: E402  (Flask app instance, reused by Vercel)

# Vercel's Python runtime imports this module and looks for `app`
# (a WSGI callable) — nothing more to do here.

if __name__ == "__main__":
    # Local dev convenience: `python api/index.py`
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
