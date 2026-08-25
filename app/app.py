"""Health App — application factory and wiring.

This file does almost nothing on purpose. It creates the app, registers the
blueprints, and owns the two routes that do not belong to any of them (the
dashboard and the health check). All real behaviour lives in:

    auth.py      login / register / logout
    training.py  profile, workouts, routine, progress
    labs.py      bloodwork upload, AI parsing, trends
    admin.py     back office

Keeping the seams here means any one of those can be rewritten without
touching the others.
"""
from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path

from flask import Flask, redirect, render_template, url_for

import core

APP_DIR = Path(__file__).parent
SECRET_FILE = APP_DIR / ".secret_key"


def _secret_key() -> str:
    """Persist a random secret so sessions survive restarts.

    Generated on first boot rather than hardcoded, so the key never reaches
    the repository. .secret_key is gitignored.
    """
    env = os.environ.get("FLASK_SECRET_KEY", "").strip()
    if env:
        return env
    if SECRET_FILE.exists():
        existing = SECRET_FILE.read_text().strip()
        # An empty or truncated file must not become the secret. Flask accepts
        # "" silently and then every session write fails at request time with a
        # confusing error, so regenerate instead of trusting the file's presence.
        if len(existing) >= 32:
            return existing
    key = secrets.token_hex(32)
    SECRET_FILE.write_text(key)
    SECRET_FILE.chmod(0o600)
    return key


class ReverseProxied:
    """Make url_for() aware that the app is mounted under a sub-path.

    The reverse proxy strips the public prefix before forwarding and passes it
    back in a Script-Name header. Without this, Flask builds every link from
    "/" — so a redirect to the login page lands on /login instead of
    /health2/login and the visitor gets a 404. Same middleware the other
    sub-path apps on this proxy use.

    The prefix is not hardcoded: whatever the proxy declares is honoured, so
    remounting the app somewhere else needs no code change.
    """

    def __init__(self, wsgi_app, prefix: str = ""):
        self.wsgi_app = wsgi_app
        self.prefix = prefix

    def __call__(self, environ, start_response):
        script_name = environ.get("HTTP_SCRIPT_NAME", "") or self.prefix
        if script_name:
            environ["SCRIPT_NAME"] = script_name
            path = environ.get("PATH_INFO", "")
            if path.startswith(script_name):
                environ["PATH_INFO"] = path[len(script_name):] or "/"
        return self.wsgi_app(environ, start_response)


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=_secret_key(),
        MAX_CONTENT_LENGTH=20 * 1024 * 1024,        # 20MB — lab PDFs are small
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        UPLOAD_FOLDER=str(core.UPLOAD_DIR),
    )

    core.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    core.init_db()
    app.teardown_appcontext(core.close_db)

    # One hook covers every blueprint, including any added later.
    app.before_request(core.check_csrf)

    # Honour the proxy's Script-Name so url_for() emits /health2/... links.
    app.wsgi_app = ReverseProxied(app.wsgi_app, os.environ.get("URL_PREFIX", ""))

    # Blueprints are registered defensively: a half-built module should not
    # stop the rest of the app from booting during development.
    for name in ("auth", "training", "labs", "admin", "pwa"):
        try:
            mod = __import__(name)
            app.register_blueprint(mod.bp)
        except Exception as e:                      # pragma: no cover
            app.logger.warning("blueprint %s not registered: %s", name, e)

    @app.route("/")
    def index():
        user = core.current_user()
        if user is None:
            return redirect(url_for("auth.login"))
        core.track("view_dashboard")
        return render_template("dashboard.html", user=user)

    @app.route("/healthz")
    def healthz():
        """Liveness probe for the watchdog. No auth, no data."""
        return {"ok": True}, 200

    @app.context_processor
    def inject_user():
        # `base` is the public mount point ("" locally, "/health2" behind the
        # proxy). Templates must prefix every link and fetch() with it, or the
        # app works on localhost and 404s in production — which is exactly what
        # happened the first time this was deployed.
        from flask import request
        return {"current_user": core.current_user(), "base": request.script_root}

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5057)))
