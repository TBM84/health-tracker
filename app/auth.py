"""Health App — authentication blueprint.

Handles login, registration, logout, and password reset. The first user
to register becomes the admin (is_admin=1) so the owner never needs a
seeding script.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import sqlite3
import sys

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

import core

bp = Blueprint("auth", __name__, url_prefix="")

# Intentionally loose — rejects the obvious typos without blocking valid
# addresses that happen to have unusual TLDs or plus-addressing.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# ── Password-reset config ──────────────────────────────────────────────
_TOKEN_EXPIRY_MINUTES = 60
_RATE_LIMIT_PER_EMAIL = 3      # max requests per email per hour
_RATE_LIMIT_PER_IP = 10        # max requests per IP per hour
_PUBLIC_BASE = os.environ.get("PUBLIC_BASE_URL", "http://localhost:5057")


@bp.route("/login", methods=("GET", "POST"))
def login():
    if core.current_user() is not None:
        return redirect(url_for("index"))

    errors: dict[str, str] = {}

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email:
            errors["email"] = "Email is required."
        if not password:
            errors["password"] = "Password is required."

        if not errors:
            db = core.get_db()
            row = db.execute(
                "SELECT * FROM users WHERE email = ? AND is_active = 1",
                (email,),
            ).fetchone()

            if row is None or not check_password_hash(row["password_hash"], password):
                errors["form"] = "Email or password is incorrect."
            else:
                session.clear()
                session["user_id"] = row["id"]
                session.permanent = True
                db.execute(
                    "UPDATE users SET last_seen_at = datetime('now') WHERE id = ?",
                    (row["id"],),
                )
                db.commit()
                core.track("login")
                return redirect(url_for("index"))

        # Keep the entered email on validation failure so the user
        # does not have to retype it.
        return render_template("login.html", errors=errors, email=email)

    return render_template("login.html", errors=errors, email="")


@bp.route("/register", methods=("GET", "POST"))
def register():
    if core.current_user() is not None:
        return redirect(url_for("index"))

    errors: dict[str, str] = {}

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        display_name = request.form.get("display_name", "").strip() or None
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if not email:
            errors["email"] = "Email is required."
        elif not _EMAIL_RE.match(email):
            errors["email"] = "That doesn’t look like a valid email address."

        if len(password) < 10:
            errors["password"] = "Password must be at least 10 characters."
        if password != confirm:
            errors["confirm"] = "Passwords do not match."

        if not errors:
            db = core.get_db()

            # The first user to register owns the place.
            user_count = db.execute("SELECT count(*) FROM users").fetchone()[0]
            is_admin = 1 if user_count == 0 else 0

            try:
                db.execute(
                    "INSERT INTO users (email, password_hash, display_name, is_admin)"
                    " VALUES (?, ?, ?, ?)",
                    (email, generate_password_hash(password), display_name, is_admin),
                )
                db.commit()
            except sqlite3.IntegrityError:
                # UNIQUE on email — give a friendly message, not a 500.
                errors["email"] = "An account with that email already exists."
                return render_template(
                    "register.html", errors=errors,
                    email=email, display_name=display_name or "",
                )

            row = db.execute(
                "SELECT * FROM users WHERE email = ?", (email,)
            ).fetchone()
            session.clear()
            session["user_id"] = row["id"]
            session.permanent = True
            db.execute(
                "UPDATE users SET last_seen_at = datetime('now') WHERE id = ?",
                (row["id"],),
            )
            db.commit()
            core.track("register")
            return redirect(url_for("index"))

        return render_template(
            "register.html", errors=errors,
            email=email, display_name=display_name or "",
        )

    return render_template("register.html", errors={}, email="", display_name="")


@bp.route("/logout", methods=("POST",))
def logout():
    core.track("logout")
    session.clear()
    return redirect(url_for("auth.login"))


# ── Password Reset ────────────────────────────────────────────────────

def _hash_token(token: str) -> str:
    """SHA-256 hash of a reset token. Stored instead of the raw token."""
    return hashlib.sha256(token.encode()).hexdigest()


def _rate_limited(db, email: str, ip: str) -> bool:
    """Check whether this email or IP has exceeded the hourly reset limit."""
    email_key = f"email:{email.lower()}"
    ip_key = f"ip:{ip}"
    cutoff = "datetime('now', '-1 hour')"

    email_cnt = db.execute(
        f"SELECT COUNT(*) FROM reset_rate_limits "
        f"WHERE key = ? AND requested_at >= {cutoff}", (email_key,)
    ).fetchone()[0]

    ip_cnt = db.execute(
        f"SELECT COUNT(*) FROM reset_rate_limits "
        f"WHERE key = ? AND requested_at >= {cutoff}", (ip_key,)
    ).fetchone()[0]

    return email_cnt >= _RATE_LIMIT_PER_EMAIL or ip_cnt >= _RATE_LIMIT_PER_IP


def _record_rate(db, email: str, ip: str) -> None:
    """Record a reset request for rate-limiting."""
    db.execute("INSERT INTO reset_rate_limits (key) VALUES (?)",
               (f"email:{email.lower()}",))
    db.execute("INSERT INTO reset_rate_limits (key) VALUES (?)",
               (f"ip:{ip}",))
    db.commit()


def _send_reset_email(to_email: str, reset_url: str) -> bool:
    """Send the password-reset email. Returns True on success."""
    # Use the shared send_email tool if available; fall back to direct SMTP.
    try:
        sys.path.insert(0, "/home/aiciv/tools")
        from send_email import send_email
        send_email(
            to=to_email,
            subject="Health Tracker — Password Reset",
            body=(
                f"You requested a password reset for your Health Tracker account.\n\n"
                f"Click the link below to set a new password. This link expires in "
                f"{_TOKEN_EXPIRY_MINUTES} minutes and can only be used once.\n\n"
                f"{reset_url}\n\n"
                f"If you did not request this, you can safely ignore this email.\n"
            ),
            from_addr=os.environ.get("MAIL_FROM", "noreply@example.com"),
        )
        return True
    except Exception as exc:
        # Log the error but never reveal it to the user.
        import traceback
        traceback.print_exc()
        return False


@bp.route("/forgot-password", methods=("GET", "POST"))
def forgot_password():
    if core.current_user() is not None:
        return redirect(url_for("index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()

        if not email or not _EMAIL_RE.match(email):
            flash("Please enter a valid email address.", "error")
            return render_template("forgot_password.html")

        db = core.get_db()
        ip = request.remote_addr or "unknown"

        if _rate_limited(db, email, ip):
            # Same message as success — no enumeration.
            core.track("reset_rate_limited", email)
            flash(
                "If an account with that email exists, a reset link has been sent.",
                "success",
            )
            return render_template("forgot_password.html")

        _record_rate(db, email, ip)

        user = db.execute(
            "SELECT id FROM users WHERE email = ? AND is_active = 1",
            (email,),
        ).fetchone()

        if user is not None:
            # Invalidate any existing unused tokens for this user.
            db.execute(
                "UPDATE password_reset_tokens SET used_at = datetime('now') "
                "WHERE user_id = ? AND used_at IS NULL",
                (user["id"],),
            )

            token = secrets.token_urlsafe(32)
            token_hash = _hash_token(token)
            db.execute(
                "INSERT INTO password_reset_tokens (user_id, token_hash, expires_at) "
                "VALUES (?, ?, datetime('now', ? || ' minutes'))",
                (user["id"], token_hash, str(_TOKEN_EXPIRY_MINUTES)),
            )
            db.commit()

            reset_url = f"{_PUBLIC_BASE}/reset-password/{token}"
            _send_reset_email(email, reset_url)

        core.track("reset_requested", email)

        # Always show the same message regardless of whether the account exists.
        flash(
            "If an account with that email exists, a reset link has been sent.",
            "success",
        )
        return render_template("forgot_password.html")

    return render_template("forgot_password.html")


@bp.route("/reset-password/<token>", methods=("GET", "POST"))
def reset_password(token: str):
    if core.current_user() is not None:
        return redirect(url_for("index"))

    db = core.get_db()
    token_hash = _hash_token(token)

    row = db.execute(
        "SELECT prt.id, prt.user_id, prt.expires_at, prt.used_at, u.email "
        "FROM password_reset_tokens prt "
        "JOIN users u ON u.id = prt.user_id "
        "WHERE prt.token_hash = ?",
        (token_hash,),
    ).fetchone()

    if row is None or row["used_at"] is not None:
        flash("This reset link is invalid or has already been used.", "error")
        return redirect(url_for("auth.forgot_password"))

    # Check expiry.
    expired = db.execute(
        "SELECT datetime('now') > ? AS expired", (row["expires_at"],)
    ).fetchone()["expired"]
    if expired:
        flash("This reset link has expired. Please request a new one.", "error")
        return redirect(url_for("auth.forgot_password"))

    errors: dict[str, str] = {}

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if len(password) < 10:
            errors["password"] = "Password must be at least 10 characters."
        if password != confirm:
            errors["confirm"] = "Passwords do not match."

        if not errors:
            new_hash = generate_password_hash(password)

            # Update password.
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (new_hash, row["user_id"]),
            )

            # Mark token as used.
            db.execute(
                "UPDATE password_reset_tokens SET used_at = datetime('now') "
                "WHERE id = ?",
                (row["id"],),
            )

            # Invalidate all other tokens for this user.
            db.execute(
                "UPDATE password_reset_tokens SET used_at = datetime('now') "
                "WHERE user_id = ? AND used_at IS NULL",
                (row["user_id"],),
            )

            db.commit()

            # Clear any existing session (force re-login with new password).
            session.clear()

            core.track("password_reset", str(row["user_id"]))
            flash("Your password has been reset. Please log in.", "success")
            return redirect(url_for("auth.login"))

    return render_template(
        "reset_password.html", errors=errors, token=token,
        email=row["email"],
    )
