-- Health App — multi-tenant schema
--
-- Every table carrying user data has a user_id and is always queried with it.
-- The old single-user app had no user_id at all; that is the whole reason this
-- is a fresh database rather than a migration.
--
-- Bloodwork is the important change. The old app stored a whole panel as one
-- prose blob (a CMP was 1,294 characters of text), which cannot be charted.
-- Here a panel is a header row and each marker is its own row, so "ApoB over
-- eighteen months" is a real query.

PRAGMA foreign_keys = ON;

-- ── People ────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    email           TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT    NOT NULL,          -- werkzeug pbkdf2, never plaintext
    display_name    TEXT,
    is_admin        INTEGER NOT NULL DEFAULT 0,
    is_active       INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    last_seen_at    TEXT
);

-- ── Training ──────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS workouts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    date            TEXT    NOT NULL,
    workout_type    TEXT,
    body_weight     REAL,
    fatigue_rating  INTEGER,
    notes           TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_workouts_user_date ON workouts(user_id, date DESC);

CREATE TABLE IF NOT EXISTS exercise_logs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    workout_id          INTEGER NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
    exercise            TEXT    NOT NULL,
    set_number          INTEGER,
    band_color          TEXT,
    band_doubled        INTEGER DEFAULT 0,
    weight_lbs          REAL,
    full_reps           INTEGER,
    partial_reps        INTEGER,
    set_duration_seconds INTEGER,
    notes               TEXT
);
CREATE INDEX IF NOT EXISTS idx_logs_user_ex ON exercise_logs(user_id, exercise);
CREATE INDEX IF NOT EXISTS idx_logs_workout ON exercise_logs(workout_id);

CREATE TABLE IF NOT EXISTS personal_records (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    exercise        TEXT    NOT NULL,
    band_color      TEXT,
    max_full_reps   INTEGER,
    weight_lbs      REAL,
    achieved_date   TEXT,
    UNIQUE(user_id, exercise, band_color)
);

-- ── Exercise Catalogue ────────────────────────────────────────────────────
-- Canonical list of exercises.  exercise_logs.exercise and
-- personal_records.exercise store the canonical name string — the join key
-- for every progress chart and PR.  Renaming an exercise for display must
-- never orphan its history.  (See marker_vocab.py for the lab-marker
-- equivalent of this lesson.)
CREATE TABLE IF NOT EXISTS exercises (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL UNIQUE,         -- canonical name, matches exercise_logs.exercise
    muscles         TEXT,                            -- e.g. 'Chest, Front Delts, Triceps'
    equipment       TEXT    NOT NULL DEFAULT 'bodyweight',  -- 'db','x3','pullup','barbell','kb','machine','bodyweight'
    default_sets    TEXT,                            -- display hint, e.g. '3x8-12'
    default_rest    TEXT,                            -- display hint, e.g. '90s'
    created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- ── User Equipment Profile ───────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS user_equipment (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    equipment       TEXT    NOT NULL,                -- same codes as exercises.equipment
    UNIQUE(user_id, equipment)
);
CREATE INDEX IF NOT EXISTS idx_ueq_user ON user_equipment(user_id);

-- ── Per-User Routine Days ────────────────────────────────────────────────
-- Each user has their own rotation of training days.  A 3-day split
-- rotates over 3 days; the hardcoded 4-day rotation is just the seed.
CREATE TABLE IF NOT EXISTS routine_days (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day_key         TEXT    NOT NULL,                -- 'upper_a', 'legs', etc.
    label           TEXT    NOT NULL,                -- 'Upper A (Push Focus)'
    sort_order      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE(user_id, day_key)
);
CREATE INDEX IF NOT EXISTS idx_rdays_user ON routine_days(user_id, sort_order);

-- ── Per-Day Exercise List ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS routine_exercises (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    routine_day_id  INTEGER NOT NULL REFERENCES routine_days(id) ON DELETE CASCADE,
    exercise_id     INTEGER NOT NULL REFERENCES exercises(id),
    sort_order      INTEGER NOT NULL DEFAULT 0,
    target_sets     TEXT,                            -- override of exercises.default_sets
    target_rest     TEXT,                            -- override of exercises.default_rest
    notes           TEXT
);
CREATE INDEX IF NOT EXISTS idx_rex_day ON routine_exercises(routine_day_id, sort_order);

-- ── Bloodwork ─────────────────────────────────────────────────────────────
-- One row per uploaded panel.
CREATE TABLE IF NOT EXISTS lab_panels (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    panel_date      TEXT    NOT NULL,          -- date of the draw, not the upload
    panel_type      TEXT,                      -- 'Lipid Panel', 'CMP', 'Testosterone'…
    lab_name        TEXT,
    ordering_doctor TEXT,
    source_filename TEXT,                      -- original upload, kept for audit
    raw_text        TEXT,                      -- what was extracted, kept verbatim
    ai_summary      TEXT,                      -- plain-language interpretation
    ai_model        TEXT,                      -- which model produced it
    ai_status       TEXT NOT NULL DEFAULT 'pending',   -- pending|processing|done|failed
    ai_error        TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_panels_user_date ON lab_panels(user_id, panel_date DESC);
CREATE INDEX IF NOT EXISTS idx_panels_status ON lab_panels(ai_status);

-- One row per marker. This is what makes trends possible.
CREATE TABLE IF NOT EXISTS lab_markers (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    panel_id        INTEGER NOT NULL REFERENCES lab_panels(id) ON DELETE CASCADE,
    panel_date      TEXT    NOT NULL,          -- denormalised so charts need one table
    marker          TEXT    NOT NULL,          -- canonical name, e.g. 'ApoB'
    marker_raw      TEXT,                      -- exactly as printed on the report
    value           REAL,
    value_text      TEXT,                      -- for non-numeric results
    unit            TEXT,
    ref_low         REAL,
    ref_high        REAL,
    flag            TEXT                       -- normal|low|high|critical
);
CREATE INDEX IF NOT EXISTS idx_markers_user_marker ON lab_markers(user_id, marker, panel_date);

-- ── Other tracking ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS bp_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    measured_at     TEXT    NOT NULL,
    systolic        INTEGER,
    diastolic       INTEGER,
    pulse           INTEGER,
    notes           TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_bp_user ON bp_logs(user_id, measured_at DESC);

CREATE TABLE IF NOT EXISTS supplements (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name            TEXT    NOT NULL,
    dosage          TEXT,
    frequency       TEXT,
    time_of_day     TEXT,
    start_date      TEXT,
    end_date        TEXT,
    notes           TEXT,
    active          INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_supp_user ON supplements(user_id, active);

-- ── Password Reset ────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash  TEXT    NOT NULL,                  -- SHA-256 of the token
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    expires_at  TEXT    NOT NULL,
    used_at     TEXT                               -- NULL until consumed
);
CREATE INDEX IF NOT EXISTS idx_reset_token ON password_reset_tokens(token_hash);
CREATE INDEX IF NOT EXISTS idx_reset_user  ON password_reset_tokens(user_id);

-- Rate-limit reset requests to prevent email spam.
CREATE TABLE IF NOT EXISTS reset_rate_limits (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    key         TEXT    NOT NULL,                  -- 'email:<addr>' or 'ip:<addr>'
    requested_at TEXT   NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_rate_key_time ON reset_rate_limits(key, requested_at);

-- ── Audit log for admin health-data access ───────────────────────────
CREATE TABLE IF NOT EXISTS admin_audit_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_user_id   INTEGER NOT NULL REFERENCES users(id),
    target_user_id  INTEGER NOT NULL REFERENCES users(id),
    action          TEXT    NOT NULL,              -- 'view_labs', 'view_panel', 'view_trends'
    detail          TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_audit_admin  ON admin_audit_log(admin_user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_target ON admin_audit_log(target_user_id, created_at DESC);

-- ── Back office ───────────────────────────────────────────────────────────
-- The admin asked to see what people are doing and using. One append-only table
-- answers that without any per-feature bookkeeping elsewhere.
CREATE TABLE IF NOT EXISTS usage_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    event       TEXT NOT NULL,        -- 'login','log_workout','upload_labs','view_trends'…
    detail      TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_usage_event_time ON usage_events(event, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_usage_user ON usage_events(user_id, created_at DESC);
