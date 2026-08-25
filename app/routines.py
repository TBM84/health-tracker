"""Routine data — exercise catalogue, seed logic, equipment definitions.

Separated from training.py so the catalogue and seed function can be
imported without pulling in Flask route handlers.  training.py and admin.py
both import from here.
"""
from __future__ import annotations


# ── Equipment codes & labels ─────────────────────────────────────────────

EQUIPMENT_CODES = ("bodyweight", "db", "x3", "pullup", "barbell", "kb", "machine")

EQUIPMENT_LABELS = {
    "bodyweight": "Bodyweight",
    "db":         "Dumbbells",
    "x3":         "X3 / Bands",
    "pullup":     "Pull-up Bar",
    "barbell":    "Barbell",
    "kb":         "Kettlebell",
    "machine":    "Machine / Cable",
}


# ── Exercise catalogue ───────────────────────────────────────────────────
# Every name here must EXACTLY match the strings already stored in
# exercise_logs.exercise and personal_records.exercise.  Changing a name
# orphans existing history — see the marker_vocab.py lesson.

EXERCISE_CATALOGUE = [
    # Upper body — dumbbells
    {"name": "DB Bench Press",          "muscles": "Chest, Front Delts, Triceps",   "equipment": "db",     "default_sets": "3x8-12",    "default_rest": "90s"},
    {"name": "DB Row (single arm)",     "muscles": "Lats, Biceps, Rear Delts",     "equipment": "db",     "default_sets": "3x8-12",    "default_rest": "90s"},
    {"name": "DB Overhead Press",       "muscles": "Shoulders, Triceps",           "equipment": "db",     "default_sets": "3x8-12",    "default_rest": "90s"},
    {"name": "DB Lateral Raise",        "muscles": "Side Delts",                   "equipment": "db",     "default_sets": "3x12-20",   "default_rest": "60s"},
    {"name": "DB Chest-Supported Row",  "muscles": "Lats, Upper Back",            "equipment": "db",     "default_sets": "3x8-12",    "default_rest": "90s"},
    {"name": "DB Incline Press",        "muscles": "Upper Chest, Delts",           "equipment": "db",     "default_sets": "3x8-12",    "default_rest": "90s"},
    {"name": "DB Bicep Curl",           "muscles": "Biceps, Forearms",             "equipment": "db",     "default_sets": "3x10-15",   "default_rest": "60s"},
    {"name": "DB Reverse Grip Curl",    "muscles": "Forearms, Brachialis",         "equipment": "db",     "default_sets": "3x10-15",   "default_rest": "60s"},
    {"name": "DB Face Pull",            "muscles": "Rear Delts, Rotator Cuff",     "equipment": "db",     "default_sets": "3x15-20",   "default_rest": "60s"},
    # Lower body — dumbbells
    {"name": "DB Goblet Squat",         "muscles": "Quads, Glutes, Core",          "equipment": "db",     "default_sets": "3x10-15",   "default_rest": "90s"},
    {"name": "DB Romanian Deadlift",    "muscles": "Hamstrings, Glutes",           "equipment": "db",     "default_sets": "3x8-12",    "default_rest": "90s"},
    {"name": "DB Bulgarian Split Squat","muscles": "Quads, Glutes",                "equipment": "db",     "default_sets": "3x10-12",   "default_rest": "90s"},
    {"name": "DB Calf Raise",           "muscles": "Calves",                       "equipment": "db",     "default_sets": "3x15-20",   "default_rest": "60s"},
    # Pull-up bar
    {"name": "Pull-up Progression",     "muscles": "Lats, Biceps, Core",           "equipment": "pullup", "default_sets": "3xMax",     "default_rest": "90s"},
    # X3 / bands — used in mixed DB+X3 workouts
    {"name": "Overhead Tricep Press (X3)","muscles": "Triceps (long head)",        "equipment": "x3",     "default_sets": "1x failure", "default_rest": "90s"},
    {"name": "Front Squat (X3)",        "muscles": "Quads, Glutes, Core",          "equipment": "x3",     "default_sets": "1x failure", "default_rest": "90s"},
    {"name": "Skull Crushers (X3)",     "muscles": "Triceps",                      "equipment": "x3",     "default_sets": "1x failure", "default_rest": "90s"},
    # X3 / bands — full body
    {"name": "Chest Press",             "muscles": "Chest, Front Delts, Triceps",  "equipment": "x3",     "default_sets": "1x failure", "default_rest": "90s"},
    {"name": "Bent Over Row",           "muscles": "Lats, Biceps, Rear Delts",     "equipment": "x3",     "default_sets": "1x failure", "default_rest": "90s"},
    {"name": "Overhead Press",          "muscles": "Shoulders, Triceps",           "equipment": "x3",     "default_sets": "1x failure", "default_rest": "90s"},
    {"name": "Overhead Tricep Press",   "muscles": "Triceps (long head)",          "equipment": "x3",     "default_sets": "1x failure", "default_rest": "90s"},
    {"name": "Bicep Curl",              "muscles": "Biceps, Forearms",             "equipment": "x3",     "default_sets": "1x failure", "default_rest": "90s"},
    {"name": "Front Squat",             "muscles": "Quads, Glutes, Core",          "equipment": "x3",     "default_sets": "1x failure", "default_rest": "90s"},
    {"name": "Calf Raise",              "muscles": "Calves",                       "equipment": "x3",     "default_sets": "1x failure", "default_rest": "60s"},
    # Historical — appeared in exercise_logs but not in the original routine
    {"name": "Band Rotation",           "muscles": "Rotator Cuff",                 "equipment": "x3",     "default_sets": "3x15",      "default_rest": "60s"},
]


# ── Default routine (starter split) ───────────────────────────────────────

DEFAULT_ROUTINE = [
    {
        "day_key": "upper_a",
        "label": "Upper A (Push Focus)",
        "exercises": [
            "DB Bench Press", "DB Row (single arm)", "DB Overhead Press",
            "Pull-up Progression", "Overhead Tricep Press (X3)", "DB Lateral Raise",
        ],
    },
    {
        "day_key": "lower_a",
        "label": "Lower A (Quad Focus)",
        "exercises": [
            "DB Goblet Squat", "DB Romanian Deadlift", "DB Bulgarian Split Squat",
            "DB Calf Raise", "Front Squat (X3)",
        ],
    },
    {
        "day_key": "upper_b",
        "label": "Upper B (Pull Focus)",
        "exercises": [
            "DB Chest-Supported Row", "DB Incline Press", "Pull-up Progression",
            "DB Bicep Curl", "DB Reverse Grip Curl", "Skull Crushers (X3)", "DB Face Pull",
        ],
    },
    {
        "day_key": "x3_full",
        "label": "X3 Full Body",
        "exercises": [
            "Chest Press", "Bent Over Row", "Overhead Press",
            "Overhead Tricep Press", "Bicep Curl", "Front Squat", "Calf Raise",
        ],
    },
]

# Default equipment (the starter split assumes these)
DEFAULT_EQUIPMENT = ["db", "x3", "pullup"]


# ── Seed function ────────────────────────────────────────────────────────

def seed_routines(db) -> None:
    """Populate the exercises catalogue and create default routines.

    Safe to call on every boot — skips work already done.
    """
    # 1. Seed the exercise catalogue (idempotent via INSERT OR IGNORE)
    for ex in EXERCISE_CATALOGUE:
        db.execute(
            "INSERT OR IGNORE INTO exercises (name, muscles, equipment, "
            "default_sets, default_rest) VALUES (?, ?, ?, ?, ?)",
            (ex["name"], ex["muscles"], ex["equipment"],
             ex["default_sets"], ex["default_rest"]),
        )

    # 2. For every user who has NO routine_days, seed the default routine
    users = db.execute("SELECT id FROM users").fetchall()
    for user in users:
        uid = user["id"]
        has_days = db.execute(
            "SELECT 1 FROM routine_days WHERE user_id = ? LIMIT 1", (uid,)
        ).fetchone()
        if has_days:
            continue

        # Build exercise name -> id lookup
        ex_rows = db.execute("SELECT id, name FROM exercises").fetchall()
        ex_map = {r["name"]: r["id"] for r in ex_rows}

        for order, day in enumerate(DEFAULT_ROUTINE):
            cur = db.execute(
                "INSERT INTO routine_days (user_id, day_key, label, sort_order) "
                "VALUES (?, ?, ?, ?)",
                (uid, day["day_key"], day["label"], order),
            )
            day_id = cur.lastrowid
            for ex_order, ex_name in enumerate(day["exercises"]):
                ex_id = ex_map.get(ex_name)
                if ex_id is None:
                    continue
                db.execute(
                    "INSERT INTO routine_exercises "
                    "(routine_day_id, exercise_id, sort_order) VALUES (?, ?, ?)",
                    (day_id, ex_id, ex_order),
                )

        # Seed equipment for this user
        for eq in DEFAULT_EQUIPMENT:
            db.execute(
                "INSERT OR IGNORE INTO user_equipment (user_id, equipment) "
                "VALUES (?, ?)",
                (uid, eq),
            )

    db.commit()


# ── Helpers for route handlers ───────────────────────────────────────────

def get_user_routine(db, uid: int) -> list[dict]:
    """Return a user's full routine as a list of day dicts with exercises."""
    days = db.execute(
        "SELECT id, day_key, label, sort_order FROM routine_days "
        "WHERE user_id = ? ORDER BY sort_order",
        (uid,),
    ).fetchall()

    result = []
    for d in days:
        exs = db.execute(
            "SELECT re.id AS re_id, re.sort_order, re.target_sets, re.target_rest, "
            "re.notes, e.id AS exercise_id, e.name, e.muscles, e.equipment, "
            "e.default_sets, e.default_rest "
            "FROM routine_exercises re "
            "JOIN exercises e ON re.exercise_id = e.id "
            "WHERE re.routine_day_id = ? ORDER BY re.sort_order",
            (d["id"],),
        ).fetchall()

        result.append({
            "id": d["id"],
            "day_key": d["day_key"],
            "label": d["label"],
            "sort_order": d["sort_order"],
            "exercises": [
                {
                    "exercise_id": e["exercise_id"],
                    "name": e["name"],
                    "muscles": e["muscles"] or "",
                    "eq": e["equipment"],
                    "sets": e["target_sets"] or e["default_sets"] or "",
                    "rest": e["target_rest"] or e["default_rest"] or "",
                    "notes": e["notes"] or "",
                }
                for e in exs
            ],
        })
    return result


def get_user_equipment(db, uid: int) -> list[str]:
    """Return equipment codes the user has."""
    rows = db.execute(
        "SELECT equipment FROM user_equipment WHERE user_id = ? ORDER BY equipment",
        (uid,),
    ).fetchall()
    return [r["equipment"] for r in rows]
