"""Training blueprint — workouts, routine, progress, profile, and BP logging.

Every query filters on user_id from core.current_user().  A user never sees
or touches another user's data.  The old single-user app had no user_id at all;
that isolation gap is the whole reason for this rewrite.
"""
from __future__ import annotations

from datetime import datetime, date, timedelta

from flask import Blueprint, jsonify, render_template, request, redirect, url_for

import core
from routines import (
    EQUIPMENT_CODES, EQUIPMENT_LABELS, EXERCISE_CATALOGUE,
    get_user_routine, get_user_equipment,
)

bp = Blueprint("training", __name__, url_prefix="")


# ── Helpers ───────────────────────────────────────────────────────────────

def _streak(db, uid: int) -> int:
    """Consecutive calendar days with a workout, counting back from today."""
    rows = db.execute(
        "SELECT DISTINCT date FROM workouts WHERE user_id = ? ORDER BY date DESC",
        (uid,),
    ).fetchall()
    if not rows:
        return 0
    date_set = {r["date"] for r in rows}
    check = date.today()
    # Allow today or yesterday as the streak anchor so a morning check
    # doesn't break a streak from a late-evening workout yesterday.
    if str(check) not in date_set:
        check -= timedelta(days=1)
    count = 0
    while str(check) in date_set:
        count += 1
        check -= timedelta(days=1)
    return count


def _day_exercises(db, uid: int, day_key: str):
    """Return exercises for a routine day, with last-performance data."""
    day = db.execute(
        "SELECT id, label FROM routine_days WHERE user_id = ? AND day_key = ?",
        (uid, day_key),
    ).fetchone()
    if not day:
        return None, None, []

    ex_rows = db.execute(
        "SELECT e.name, e.muscles, e.equipment, e.default_sets, e.default_rest, "
        "re.target_sets, re.target_rest "
        "FROM routine_exercises re "
        "JOIN exercises e ON re.exercise_id = e.id "
        "WHERE re.routine_day_id = ? ORDER BY re.sort_order",
        (day["id"],),
    ).fetchall()

    exercises = []
    for row in ex_rows:
        name = row["name"]
        prev = db.execute(
            "SELECT el.band_color, el.band_doubled, el.full_reps, el.weight_lbs "
            "FROM exercise_logs el JOIN workouts w ON el.workout_id = w.id "
            "WHERE el.user_id = ? AND el.exercise = ? "
            "ORDER BY w.date DESC, el.id DESC LIMIT 1",
            (uid, name),
        ).fetchone()
        rec = {
            "exercise": name,
            "band_color": "n/a",
            "band_doubled": 0,
            "upgrade_hint": False,
            "eq": row["equipment"],
            "muscles": row["muscles"] or "",
            "sets": row["target_sets"] or row["default_sets"] or "",
            "rest": row["target_rest"] or row["default_rest"] or "",
        }
        if prev:
            rec["band_color"] = prev["band_color"]
            rec["band_doubled"] = prev["band_doubled"]
            rec["last_reps"] = prev["full_reps"]
            rec["weight_lbs"] = prev["weight_lbs"]
            if prev["full_reps"] and prev["full_reps"] >= 40 and "X3" in name:
                rec["upgrade_hint"] = True
        exercises.append(rec)

    return day["id"], day["label"], exercises


# ── Pages ─────────────────────────────────────────────────────────────────

@bp.route("/training")
@core.login_required
def index():
    core.track("view_training")
    return render_template("training.html", user=core.current_user())


@bp.route("/profile")
@core.login_required
def profile():
    user = core.current_user()
    uid = user["id"]
    db = core.get_db()
    supps = db.execute(
        "SELECT * FROM supplements WHERE user_id = ? AND active = 1 ORDER BY name",
        (uid,),
    ).fetchall()
    weights = db.execute(
        "SELECT date, body_weight FROM workouts "
        "WHERE user_id = ? AND body_weight IS NOT NULL "
        "ORDER BY date DESC LIMIT 20",
        (uid,),
    ).fetchall()
    return render_template("profile.html", user=user, supplements=supps, weights=weights)


@bp.route("/profile", methods=["POST"])
@core.login_required
def update_profile():
    user = core.current_user()
    uid = user["id"]
    db = core.get_db()
    action = request.form.get("action", "update_name")

    if action == "update_name":
        name = (request.form.get("display_name") or "").strip()
        if name:
            db.execute("UPDATE users SET display_name = ? WHERE id = ?", (name, uid))
            db.commit()

    elif action == "add_supplement":
        name = (request.form.get("name") or "").strip()
        if name:
            db.execute(
                "INSERT INTO supplements (user_id, name, dosage, frequency, time_of_day) "
                "VALUES (?, ?, ?, ?, ?)",
                (uid, name,
                 request.form.get("dosage", "").strip() or None,
                 request.form.get("frequency", "").strip() or None,
                 request.form.get("time_of_day", "").strip() or None),
            )
            db.commit()

    elif action == "remove_supplement":
        sid = request.form.get("supplement_id", type=int)
        if sid:
            owns = db.execute(
                "SELECT id FROM supplements WHERE id = ? AND user_id = ?", (sid, uid)
            ).fetchone()
            if owns:
                db.execute(
                    "UPDATE supplements SET active = 0, end_date = ? WHERE id = ?",
                    (date.today().isoformat(), sid),
                )
                db.commit()

    core.track("update_profile", action)
    return redirect(url_for("training.profile"))


# ── Routine Editor Page ──────────────────────────────────────────────────

@bp.route("/routine/edit")
@core.login_required
def routine_edit():
    core.track("view_routine_editor")
    return render_template("routine_editor.html", user=core.current_user(),
                           admin_mode=False, target_user=None)


# ── Workout API ───────────────────────────────────────────────────────────

@bp.route("/api/workouts", methods=["POST"])
@core.login_required
def create_workout():
    uid = core.current_user()["id"]
    data = request.get_json(silent=True)
    if not data or "workout_type" not in data or "exercises" not in data:
        return jsonify({"error": "workout_type and exercises required"}), 400

    db = core.get_db()
    try:
        wo_date = data.get("date") or datetime.now().strftime("%Y-%m-%d")
        cur = db.execute(
            "INSERT INTO workouts (user_id, date, workout_type, body_weight, "
            "fatigue_rating, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (uid, wo_date, data["workout_type"],
             data.get("body_weight"), data.get("fatigue_rating"), data.get("notes")),
        )
        wid = cur.lastrowid

        for ex in data["exercises"]:
            band = ex.get("band_color", "none")
            reps = int(ex.get("full_reps", 0) or 0)
            db.execute(
                "INSERT INTO exercise_logs "
                "(user_id, workout_id, exercise, set_number, band_color, band_doubled, "
                "weight_lbs, full_reps, partial_reps, set_duration_seconds, notes) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (uid, wid, ex["exercise"], ex.get("set_number", 1),
                 band, ex.get("band_doubled", 0),
                 ex.get("weight_lbs"), reps,
                 int(ex.get("partial_reps", 0) or 0),
                 ex.get("set_duration_seconds"), ex.get("notes")),
            )

            # Auto-update personal records when a new max is hit
            if reps > 0:
                pr = db.execute(
                    "SELECT max_full_reps FROM personal_records "
                    "WHERE user_id = ? AND exercise = ? AND band_color = ?",
                    (uid, ex["exercise"], band),
                ).fetchone()
                if pr is None:
                    db.execute(
                        "INSERT INTO personal_records "
                        "(user_id, exercise, band_color, max_full_reps, weight_lbs, "
                        "achieved_date) VALUES (?, ?, ?, ?, ?, ?)",
                        (uid, ex["exercise"], band, reps,
                         ex.get("weight_lbs"), wo_date),
                    )
                elif reps > pr["max_full_reps"]:
                    db.execute(
                        "UPDATE personal_records SET max_full_reps = ?, weight_lbs = ?, "
                        "achieved_date = ? "
                        "WHERE user_id = ? AND exercise = ? AND band_color = ?",
                        (reps, ex.get("weight_lbs"), wo_date,
                         uid, ex["exercise"], band),
                    )

        db.commit()
        core.track("log_workout", data["workout_type"])
        return jsonify({"id": wid, "message": "Workout logged"}), 201
    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 500


@bp.route("/api/workouts")
@core.login_required
def list_workouts():
    uid = core.current_user()["id"]
    limit = request.args.get("limit", 30, type=int)
    wtype = request.args.get("type")          # optional filter for pre-populating forms
    db = core.get_db()

    if wtype:
        rows = db.execute(
            "SELECT * FROM workouts WHERE user_id = ? AND workout_type = ? "
            "ORDER BY date DESC, id DESC LIMIT ?",
            (uid, wtype, limit),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM workouts WHERE user_id = ? "
            "ORDER BY date DESC, id DESC LIMIT ?",
            (uid, limit),
        ).fetchall()

    result = []
    for w in rows:
        exs = db.execute(
            "SELECT * FROM exercise_logs "
            "WHERE workout_id = ? AND user_id = ? ORDER BY set_number",
            (w["id"], uid),
        ).fetchall()
        result.append({
            "id": w["id"], "date": w["date"],
            "workout_type": w["workout_type"],
            "body_weight": w["body_weight"],
            "fatigue_rating": w["fatigue_rating"],
            "notes": w["notes"], "created_at": w["created_at"],
            "exercises": [dict(e) for e in exs],
        })
    return jsonify(result)


@bp.route("/api/workouts/<int:workout_id>", methods=["DELETE"])
@core.login_required
def delete_workout(workout_id):
    uid = core.current_user()["id"]
    db = core.get_db()
    row = db.execute(
        "SELECT id FROM workouts WHERE id = ? AND user_id = ?",
        (workout_id, uid),
    ).fetchone()
    if row is None:
        return jsonify({"error": "Not found"}), 404
    db.execute("DELETE FROM workouts WHERE id = ? AND user_id = ?", (workout_id, uid))
    db.commit()
    return jsonify({"message": "Deleted"})


# ── Progress & Routine ────────────────────────────────────────────────────

@bp.route("/api/progress/<exercise>")
@core.login_required
def progress(exercise):
    uid = core.current_user()["id"]
    db = core.get_db()
    rows = db.execute(
        "SELECT el.*, w.date FROM exercise_logs el "
        "JOIN workouts w ON el.workout_id = w.id "
        "WHERE el.user_id = ? AND el.exercise = ? "
        "ORDER BY w.date ASC, el.set_number ASC",
        (uid, exercise),
    ).fetchall()
    core.track("view_progress", exercise)
    return jsonify([dict(r) for r in rows])


@bp.route("/api/routine/today")
@core.login_required
def routine_today():
    uid = core.current_user()["id"]
    db = core.get_db()

    # Get user's routine days in sort order
    days = db.execute(
        "SELECT id, day_key, label, sort_order FROM routine_days "
        "WHERE user_id = ? ORDER BY sort_order",
        (uid,),
    ).fetchall()

    rotation = [d["day_key"] for d in days] if days else []

    last = db.execute(
        "SELECT workout_type FROM workouts WHERE user_id = ? "
        "ORDER BY date DESC, id DESC LIMIT 1",
        (uid,),
    ).fetchone()

    if not rotation:
        suggested = "upper_a"
    elif not last:
        suggested = rotation[0]
    else:
        try:
            idx = rotation.index(last["workout_type"])
            suggested = rotation[(idx + 1) % len(rotation)]
        except ValueError:
            suggested = rotation[0]

    # Get exercises for today's suggested day
    _day_id, suggested_label, exercises = _day_exercises(db, uid, suggested)
    if not exercises:
        suggested_label = suggested
        exercises = []

    # Rotation labels for the type toggle
    rotation_info = [{"day_key": d["day_key"], "label": d["label"]} for d in days]

    # Summary stats piggy-backed here so the dashboard makes one call
    total = db.execute(
        "SELECT COUNT(*) AS c FROM workouts WHERE user_id = ?", (uid,),
    ).fetchone()["c"]

    bw = db.execute(
        "SELECT body_weight, date FROM workouts "
        "WHERE user_id = ? AND body_weight IS NOT NULL "
        "ORDER BY date DESC LIMIT 1",
        (uid,),
    ).fetchone()

    lab_count = db.execute(
        "SELECT COUNT(*) AS c FROM lab_panels WHERE user_id = ?", (uid,),
    ).fetchone()["c"]

    pr_count = db.execute(
        "SELECT COUNT(*) AS c FROM personal_records WHERE user_id = ?", (uid,),
    ).fetchone()["c"]

    return jsonify({
        "suggested_type": suggested,
        "suggested_label": suggested_label,
        "last_type": last["workout_type"] if last else None,
        "exercises": exercises,
        "rotation": rotation_info,
        "streak": _streak(db, uid),
        "total_workouts": total,
        "pr_count": pr_count,
        "latest_body_weight": bw["body_weight"] if bw else None,
        "latest_body_weight_date": bw["date"] if bw else None,
        "lab_panel_count": lab_count,
    })


@bp.route("/api/routine/day/<day_key>/exercises")
@core.login_required
def routine_day_exercises(day_key):
    """Return exercise list for a specific routine day (used by type toggle)."""
    uid = core.current_user()["id"]
    db = core.get_db()
    _day_id, _label, exercises = _day_exercises(db, uid, day_key)
    if _day_id is None:
        return jsonify({"error": "Day not found"}), 404
    return jsonify(exercises)


# ── Routine Management API ───────────────────────────────────────────────

@bp.route("/api/routine/config")
@core.login_required
def routine_config():
    """Full routine configuration for the editor."""
    uid = core.current_user()["id"]
    db = core.get_db()
    return jsonify({
        "days": get_user_routine(db, uid),
        "equipment": get_user_equipment(db, uid),
        "equipment_labels": EQUIPMENT_LABELS,
    })


@bp.route("/api/routine/config", methods=["PUT"])
@core.login_required
def save_routine_config():
    """Replace user's routine atomically."""
    uid = core.current_user()["id"]
    data = request.get_json(silent=True)
    if not data or "days" not in data:
        return jsonify({"error": "days required"}), 400

    db = core.get_db()
    try:
        # Delete existing routine for this user
        old_days = db.execute(
            "SELECT id FROM routine_days WHERE user_id = ?", (uid,)
        ).fetchall()
        for od in old_days:
            db.execute("DELETE FROM routine_exercises WHERE routine_day_id = ?", (od["id"],))
        db.execute("DELETE FROM routine_days WHERE user_id = ?", (uid,))

        # Insert new routine
        for order, day in enumerate(data["days"]):
            day_key = day.get("day_key", "").strip()
            label = day.get("label", "").strip()
            if not day_key or not label:
                continue
            cur = db.execute(
                "INSERT INTO routine_days (user_id, day_key, label, sort_order) "
                "VALUES (?, ?, ?, ?)",
                (uid, day_key, label, order),
            )
            day_id = cur.lastrowid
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

        db.commit()
        core.track("save_routine")
        return jsonify({"message": "Routine saved"})
    except Exception as e:
        db.rollback()
        return jsonify({"error": str(e)}), 500


@bp.route("/api/exercises/catalogue")
@core.login_required
def exercises_catalogue():
    """Return all exercises in the catalogue."""
    uid = core.current_user()["id"]
    db = core.get_db()
    eq_filter = request.args.get("equipment")  # optional filter

    if eq_filter:
        rows = db.execute(
            "SELECT * FROM exercises WHERE equipment = ? ORDER BY name", (eq_filter,)
        ).fetchall()
    else:
        rows = db.execute("SELECT * FROM exercises ORDER BY name").fetchall()

    # Also include any exercises from exercise_logs that aren't in the catalogue
    # (custom exercises the user may have logged)
    extra = db.execute(
        "SELECT DISTINCT exercise FROM exercise_logs "
        "WHERE user_id = ? AND exercise NOT IN (SELECT name FROM exercises)",
        (uid,),
    ).fetchall()

    result = [
        {
            "id": r["id"], "name": r["name"], "muscles": r["muscles"],
            "eq": r["equipment"], "sets": r["default_sets"], "rest": r["default_rest"],
        }
        for r in rows
    ]
    for e in extra:
        result.append({
            "id": None, "name": e["exercise"], "muscles": "",
            "eq": "bodyweight", "sets": "", "rest": "",
        })

    return jsonify(result)


@bp.route("/api/equipment/profile")
@core.login_required
def equipment_profile():
    """Return user's equipment list."""
    uid = core.current_user()["id"]
    db = core.get_db()
    return jsonify({
        "equipment": get_user_equipment(db, uid),
        "all_equipment": EQUIPMENT_LABELS,
    })


@bp.route("/api/equipment/profile", methods=["PUT"])
@core.login_required
def save_equipment_profile():
    """Replace user's equipment list."""
    uid = core.current_user()["id"]
    data = request.get_json(silent=True)
    if not data or "equipment" not in data:
        return jsonify({"error": "equipment required"}), 400

    db = core.get_db()
    db.execute("DELETE FROM user_equipment WHERE user_id = ?", (uid,))
    for eq in data["equipment"]:
        if eq in EQUIPMENT_CODES:
            db.execute(
                "INSERT OR IGNORE INTO user_equipment (user_id, equipment) "
                "VALUES (?, ?)",
                (uid, eq),
            )
    db.commit()
    core.track("save_equipment")
    return jsonify({"message": "Equipment updated"})


# ── Blood Pressure ───────────────────────────────────────────────────────

@bp.route("/api/bp", methods=["POST"])
@core.login_required
def log_bp():
    uid = core.current_user()["id"]
    data = request.get_json(silent=True)
    if not data or "systolic" not in data or "diastolic" not in data:
        return jsonify({"error": "systolic and diastolic required"}), 400

    try:
        sys_val = int(data["systolic"])
        dia_val = int(data["diastolic"])
    except (TypeError, ValueError):
        return jsonify({"error": "systolic and diastolic must be integers"}), 400

    if not (50 <= sys_val <= 260) or not (30 <= dia_val <= 200):
        return jsonify({"error": "BP values out of plausible range"}), 400

    pulse = data.get("pulse")
    if pulse is not None:
        try:
            pulse = int(pulse)
        except (TypeError, ValueError):
            pulse = None

    measured = data.get("measured_at") or datetime.now().strftime("%Y-%m-%d %H:%M")

    db = core.get_db()
    cur = db.execute(
        "INSERT INTO bp_logs (user_id, measured_at, systolic, diastolic, pulse, notes) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (uid, measured, sys_val, dia_val, pulse, data.get("notes")),
    )
    db.commit()
    core.track("log_bp")
    return jsonify({"id": cur.lastrowid, "measured_at": measured}), 201


@bp.route("/api/bp")
@core.login_required
def list_bp():
    uid = core.current_user()["id"]
    limit = request.args.get("limit", 60, type=int)
    db = core.get_db()
    rows = db.execute(
        "SELECT * FROM bp_logs WHERE user_id = ? "
        "ORDER BY measured_at DESC, id DESC LIMIT ?",
        (uid, limit),
    ).fetchall()
    return jsonify([dict(r) for r in rows])
