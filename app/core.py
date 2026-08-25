"""Health App — shared core.

Deliberately small. Everything else lives in blueprints (auth, labs, training,
admin) so separate pieces of the app can be built and changed without stepping
on each other.

Design rules that the rest of the app depends on:
  * Every query touching user data filters on user_id. No exceptions.
  * current_user() is the only way to learn who is asking.
  * track() writes to usage_events — that table is the entire back office.
"""
from __future__ import annotations

import os
import sqlite3
from functools import wraps
from pathlib import Path

from flask import g, redirect, session, url_for

APP_DIR = Path(__file__).parent
DB_PATH = APP_DIR / "health.db"
SCHEMA_PATH = APP_DIR / "schema.sql"
UPLOAD_DIR = APP_DIR / "uploads"


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    """Create tables if absent and seed default data. Safe to call on every boot."""
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA_PATH.read_text())
    con.commit()
    # Seed the exercise catalogue and default routines for any user who
    # does not yet have one.  Idempotent — safe on every boot.
    from routines import seed_routines
    seed_routines(con)
    con.close()


def current_user():
    """The logged-in user row, or None. Cached per request."""
    if "user" not in g:
        uid = session.get("user_id")
        g.user = None
        if uid:
            g.user = get_db().execute(
                "SELECT * FROM users WHERE id = ? AND is_active = 1", (uid,)
            ).fetchone()
    return g.user


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if current_user() is None:
            return redirect(url_for("auth.login"))
        return view(*a, **kw)
    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        u = current_user()
        if u is None:
            return redirect(url_for("auth.login"))
        if not u["is_admin"]:
            return ("Not found", 404)      # 404, not 403 — don't advertise the door
        return view(*a, **kw)
    return wrapped


def track(event: str, detail: str | None = None) -> None:
    """Record a usage event. Never let analytics break a request."""
    try:
        u = current_user()
        db = get_db()
        db.execute(
            "INSERT INTO usage_events (user_id, event, detail) VALUES (?,?,?)",
            (u["id"] if u else None, event, detail),
        )
        db.commit()
    except Exception:
        pass


def anthropic_key() -> str:
    """Read the API key from the environment. Never hardcode it."""
    return os.environ.get("ANTHROPIC_API_KEY", "").strip()


def check_csrf():
    """Reject cross-site state-changing requests.

    Implemented as an origin check rather than per-form tokens because the
    blueprints were written independently and a shared token would have meant
    editing every template. Combined with SESSION_COOKIE_SAMESITE="Lax" — which
    already stops browsers sending the session cookie on cross-site POSTs — this
    closes the gap without touching a single form.

    Registered as a before_request hook in app.py, so it covers every blueprint
    at once. Any new POST route is protected by default rather than by memory.
    """
    from flask import request

    if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
        return None

    origin = request.headers.get("Origin") or request.headers.get("Referer")
    if not origin:
        # Same-origin fetch/XHR often omits both. SameSite=Lax is the guard here.
        return None

    from urllib.parse import urlparse
    if urlparse(origin).netloc != urlparse(request.host_url).netloc:
        return ("Cross-site request refused", 403)
    return None
