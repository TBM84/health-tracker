"""Admin back-office blueprint.

Shows the owner what people are actually doing: headline numbers, feature
usage, per-user detail, and the engagement gap (registered but inactive).

The owner can also view a user's lab results for coaching purposes and
edit a user's training routine.
Every access to health data is logged to admin_audit_log.
"""
from __future__ import annotations

import json

from flask import Blueprint, jsonify, render_template, request, redirect, url_for

import core
from routines import (
    EQUIPMENT_CODES, EQUIPMENT_LABELS,
    get_user_routine, get_user_equipment,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")


# ── Helpers ───────────────────────────────────────────────────────────────

def _headline_numbers(db):
    """Single pass through a few COUNT queries -- each touches an index."""
    row = db.execute("""
        SELECT
            (SELECT COUNT(*) FROM users)                                        AS total_users,
            (SELECT COUNT(*) FROM users
             WHERE last_seen_at >= datetime('now', '-7 days'))                   AS active_7d,
            (SELECT COUNT(*) FROM users
             WHERE last_seen_at >= datetime('now', '-30 days'))                  AS active_30d,
            (SELECT COUNT(*) FROM users
             WHERE created_at   >= datetime('now', '-7 days'))                   AS new_this_week,
            (SELECT COUNT(*) FROM lab_panels)                                    AS total_panels,
            (SELECT COUNT(*) FROM workouts)                                      AS total_workouts
    """).fetchone()
    return dict(row)


def _engagement_gap(db):
    """Users who registered but never logged a workout or uploaded a panel.
    This is the churn signal most dashboards leave out."""
    row = db.execute("""
        SELECT COUNT(*) AS dormant
        FROM users u
        WHERE NOT EXISTS (SELECT 1 FROM workouts   w WHERE w.user_id = u.id)
          AND NOT EXISTS (SELECT 1 FROM lab_panels lp WHERE lp.user_id = u.id)
    """).fetchone()
    return row["dormant"]


def _feature_usage(db):
    """Event counts grouped by event name for 7-day and 30-day windows."""
    rows = db.execute("""
        SELECT
            event,
            SUM(CASE WHEN created_at >= datetime('now', '-7 days')  THEN 1 ELSE 0 END) AS cnt_7d,
            SUM(CASE WHEN created_at >= datetime('now', '-30 days') THEN 1 ELSE 0 END) AS cnt_30d,
            COUNT(*) AS cnt_all
        FROM usage_events
        GROUP BY event
        ORDER BY cnt_30d DESC
    """).fetchall()
    return [dict(r) for r in rows]


def _user_list(db):
    """One row per user with aggregated workout/panel counts.
    LEFT JOINs keep users who never logged anything."""
    rows = db.execute("""
        SELECT
            u.id, u.email, u.display_name, u.is_admin, u.is_active,
            u.created_at, u.last_seen_at,
            COALESCE(w.cnt, 0)  AS workout_count,
            COALESCE(lp.cnt, 0) AS panel_count
        FROM users u
        LEFT JOIN (SELECT user_id, COUNT(*) AS cnt FROM workouts   GROUP BY user_id) w  ON w.user_id  = u.id
        LEFT JOIN (SELECT user_id, COUNT(*) AS cnt FROM lab_panels GROUP BY user_id) lp ON lp.user_id = u.id
        ORDER BY u.last_seen_at DESC NULLS LAST
    """).fetchall()
    return [dict(r) for r in rows]


def _recent_activity(db, limit=50):
    rows = db.execute("""
        SELECT ue.event, ue.detail, ue.created_at, u.email
        FROM usage_events ue
        LEFT JOIN users u ON u.id = ue.user_id
        ORDER BY ue.created_at DESC
        LIMIT ?
    """, (limit,)).fetchall()
    return [dict(r) for r in rows]


def _user_detail(db, user_id):
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        return None, {}, []

    counts = db.execute("""
        SELECT
            (SELECT COUNT(*) FROM workouts   WHERE user_id = ?) AS workout_count,
            (SELECT COUNT(*) FROM lab_panels WHERE user_id = ?) AS panel_count,
            (SELECT COUNT(*) FROM bp_logs    WHERE user_id = ?) AS bp_count,
            (SELECT COUNT(*) FROM supplements WHERE user_id = ? AND active = 1) AS supplement_count
    """, (user_id, user_id, user_id, user_id)).fetchone()

    events = db.execute("""
        SELECT event, detail, created_at
        FROM usage_events
        WHERE user_id = ?
        ORDER BY created_at DESC
        LIMIT 100
    """, (user_id,)).fetchall()

    return dict(user), dict(counts), [dict(e) for e in events]


# ── Routes ────────────────────────────────────────────────────────────────

@bp.route("/")
@core.admin_required
def index():
    db = core.get_db()
    core.track("admin_view_dashboard")
    return render_template(
        "admin.html",
        page="index",
        headlines=_headline_numbers(db),
        dormant=_engagement_gap(db),
        features=_feature_usage(db),
        users=_user_list(db),
        activity=_recent_activity(db),
    )


@bp.route("/user/<int:user_id>")
@core.admin_required
def user_detail(user_id):
    db = core.get_db()
    user, counts, events = _user_detail(db, user_id)
    if user is None:
        return ("Not found", 404)
    core.track("admin_view_user", str(user_id))
    return render_template(
        "admin.html",
        page="detail",
        target_user=user,
        counts=counts,
        events=events,
    )


@bp.route("/user/<int:user_id>/toggle", methods=["POST"])
@core.admin_required
def toggle_active(user_id):
    db = core.get_db()
    user = db.execute("SELECT id, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        return ("Not found", 404)
    new_state = 0 if user["is_active"] else 1
    db.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_state, user_id))
    db.commit()
    label = "activated" if new_state else "deactivated"
    core.track(f"admin_{label}_user", str(user_id))
    return redirect(url_for("admin.user_detail", user_id=user_id))


# ── Admin Lab Viewing (Coaching) ──────────────────────────────────────

def _audit_log(db, admin_id: int, target_id: int, action: str,
               detail: str | None = None) -> None:
    """Record every admin access to health data."""
    db.execute(
        "INSERT INTO admin_audit_log "
        "(admin_user_id, target_user_id, action, detail) VALUES (?,?,?,?)",
        (admin_id, target_id, action, detail),
    )
    db.commit()


@bp.route("/user/<int:user_id>/labs")
@core.admin_required
def user_labs(user_id):
    """Read-only view of a user's lab panels and trend charts."""
    db = core.get_db()
    admin = core.current_user()

    target = db.execute(
        "SELECT id, email, display_name FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if target is None:
        return ("Not found", 404)

    panels = db.execute(
        "SELECT * FROM lab_panels WHERE user_id = ? ORDER BY panel_date DESC",
        (user_id,),
    ).fetchall()

    # Collect every marker with a numeric value, grouped by name.
    rows = db.execute(
        "SELECT marker, panel_date, value, ref_low, ref_high, flag "
        "FROM lab_markers WHERE user_id = ? AND value IS NOT NULL "
        "ORDER BY marker, panel_date",
        (user_id,),
    ).fetchall()

    trend_data: dict[str, list[dict]] = {}
    for r in rows:
        trend_data.setdefault(r["marker"], []).append(
            {
                "date": r["panel_date"],
                "value": r["value"],
                "ref_low": r["ref_low"],
                "ref_high": r["ref_high"],
                "flag": r["flag"],
            }
        )
    trend_data = {k: v for k, v in trend_data.items() if len(v) >= 2}

    _audit_log(db, admin["id"], user_id, "view_labs",
               f"panels={len(panels)}, trends={len(trend_data)}")
    core.track("admin_view_user_labs", str(user_id))

    return render_template(
        "admin.html",
        page="user_labs",
        target_user=dict(target),
        panels=panels,
        trend_data=json.dumps(trend_data),
        trend_names=sorted(trend_data.keys()),
    )


@bp.route("/user/<int:user_id>/labs/<int:panel_id>")
@core.admin_required
def user_panel(user_id, panel_id):
    """Read-only view of a single lab panel for a user."""
    db = core.get_db()
    admin = core.current_user()

    target = db.execute(
        "SELECT id, email, display_name FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if target is None:
        return ("Not found", 404)

    panel = db.execute(
        "SELECT * FROM lab_panels WHERE id = ? AND user_id = ?",
        (panel_id, user_id),
    ).fetchone()
    if panel is None:
        return ("Not found", 404)

    markers = db.execute(
        "SELECT * FROM lab_markers WHERE panel_id = ? AND user_id = ? "
        "ORDER BY marker",
        (panel_id, user_id),
    ).fetchall()

    _audit_log(db, admin["id"], user_id, "view_panel",
               f"panel_id={panel_id}")
    core.track("admin_view_user_panel", f"user={user_id},panel={panel_id}")

    return render_template(
        "admin.html",
        page="user_panel",
        target_user=dict(target),
        detail_panel=panel,
        detail_markers=markers,
    )


# ── Admin Routine Editing ────────────────────────────────────────────

@bp.route("/user/<int:user_id>/routine")
@core.admin_required
def user_routine(user_id):
    """Routine editor for a specific user (admin view)."""
    db = core.get_db()
    admin = core.current_user()

    target = db.execute(
        "SELECT id, email, display_name FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    if target is None:
        return ("Not found", 404)

    _audit_log(db, admin["id"], user_id, "view_routine")
    core.track("admin_view_user_routine", str(user_id))

    return render_template(
        "routine_editor.html",
        user=admin,
        admin_mode=True,
        target_user=dict(target),
    )


@bp.route("/api/user/<int:user_id>/routine")
@core.admin_required
def api_user_routine(user_id):
    """API: get a user's routine config (admin)."""
    db = core.get_db()
    return jsonify({
        "days": get_user_routine(db, user_id),
        "equipment": get_user_equipment(db, user_id),
        "equipment_labels": EQUIPMENT_LABELS,
    })


@bp.route("/api/user/<int:user_id>/routine", methods=["PUT"])
@core.admin_required
def api_save_user_routine(user_id):
    """API: replace a user's routine (admin, with audit)."""
    admin = core.current_user()
    data = request.get_json(silent=True)
    if not data or "days" not in data:
        return jsonify({"error": "days required"}), 400

    db = core.get_db()
    try:
        # Delete existing routine
        old_days = db.execute(
            "SELECT id FROM routine_days WHERE user_id = ?", (user_id,)
        ).fetchall()
        for od in old_days:
            db.execute("DELETE FROM routine_exercises WHERE routine_day_id = ?",
                       (od["id"],))
        db.execute("DELETE FROM routine_days WHERE user_id = ?", (user_id,))

        # Insert new routine
        day_summaries = []
        for order, day in enumerate(data["days"]):
            day_key = day.get("day_key", "").strip()
            label = day.get("label", "").strip()
            if not day_key or not label:
                continue
            cur = db.execute(
                "INSERT INTO routine_days (user_id, day_key, label, sort_order) "
                "VALUES (?, ?, ?, ?)",
                (user_id, day_key, label, order),
            )
            day_id = cur.lastrowid
            ex_names = []
            for ex_order, ex in enumerate(day.get("exercises", [])):
                ex_id = ex.get("exercise_id")
                if not ex_id:
                    continue
                db.execute(
                    "INSERT INTO routine_exercises "
                    "(routine_day_id, exercise_id, sort_order, target_sets, "
                    "target_rest, notes) VALUES (?, ?, ?, ?, ?, ?)",
                    (day_id, ex_id, ex_order,
                     ex.get("target_sets") or None,
                     ex.get("target_rest") or None,
                     ex.get("notes") or None),
                )
                # Look up exercise name for audit
                erow = db.execute(
                    "SELECT name FROM exercises WHERE id = ?", (ex_id,)
                ).fetchone()
                if erow:
                    ex_names.append(erow["name"])
            day_summaries.append(f"{label}: {len(ex_names)} exercises")

        # Audit log — required for every admin edit to someone else's routine
        _audit_log(db, admin["id"], user_id, "edit_routine",
                   "; ".join(day_summaries))

        db.commit()
        core.track("admin_edit_user_routine", str(user_id))
        return jsonify({"message": "Routine saved"})
    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 500


@bp.route("/api/user/<int:user_id>/equipment", methods=["PUT"])
@core.admin_required
def api_save_user_equipment(user_id):
    """API: replace a user's equipment profile (admin, with audit)."""
    admin = core.current_user()
    data = request.get_json(silent=True)
    if not data or "equipment" not in data:
        return jsonify({"error": "equipment required"}), 400

    db = core.get_db()
    db.execute("DELETE FROM user_equipment WHERE user_id = ?", (user_id,))
    for eq in data["equipment"]:
        if eq in EQUIPMENT_CODES:
            db.execute(
                "INSERT OR IGNORE INTO user_equipment (user_id, equipment) "
                "VALUES (?, ?)",
                (user_id, eq),
            )

    _audit_log(db, admin["id"], user_id, "edit_equipment",
               ", ".join(data["equipment"]))
    db.commit()
    core.track("admin_edit_user_equipment", str(user_id))
    return jsonify({"message": "Equipment updated"})
