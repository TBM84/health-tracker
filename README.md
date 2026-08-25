# Health Tracker

Multi-user health platform with AI-powered lab report parsing, training logs, blood pressure tracking, and an admin back office. Built as a PWA so it installs on any phone.

This is a real application with real users, not a demo. It was built for personal use and grew into a multi-tenant platform when other people asked to use it.

## The Interesting Engineering

### Lab Report Parsing (the headline feature)

Upload a lab report as a PDF, photo, or pasted text. The app sends it to the Anthropic API with a structured system prompt and gets back JSON with every marker parsed into its own row:

```
PDF upload → text extraction (pypdf) or vision (base64 image) → Claude API
  → structured JSON → canonical marker resolution → per-marker INSERT
```

A five-page lab report typically contains 60+ markers. Each one gets its own database row with the marker name, value, unit, reference range, and flag. This means "show me my ApoB over eighteen months" is a real SQL query, not a text search through prose blobs.

**The canonical vocabulary problem.** Lab reports call the same test different things ("Apolipoprotein B", "ApoB", "Apo B", "APOB"). If you store whatever the model returns, your trend charts break. `marker_vocab.py` defines 80+ canonical marker names with an alias map. Every marker is resolved to its canonical form at insert time, so trends work even when the model drifts or different labs use different naming.

This is the same design problem as exercise naming -- and the same solution. The schema comment says so explicitly.

### Multi-Tenant Isolation

The original version was a single-user app with no `user_id` anywhere. When it became multi-user, every query had to be rewritten. The rule is hard: **every query touching user data filters on `user_id`. No exceptions.** `core.py` enforces this through `current_user()` -- the only way to learn who is asking.

A guessed `panel_id` or `workout_id` returns 404, not someone else's data. The admin can view any user's data for coaching, but every access is logged to `admin_audit_log`.

### Equipment-Aware Training Routines

The routine system knows what equipment each user owns. The exercise catalogue tags every movement with its equipment requirement (`db`, `x3`, `pullup`, `barbell`, `kb`, `machine`, `bodyweight`). When the admin builds a routine for a user, only exercises matching their equipment appear. When a user changes their equipment profile, the routine editor reflects it immediately.

## Architecture

```
Flask (Python 3) — application factory pattern
  +-- SQLite with foreign keys and cascading deletes
  +-- 5 Blueprints:
  |     auth.py      — login, register, logout, password reset
  |     training.py  — workouts, routine, progress, blood pressure
  |     labs.py      — lab upload, AI parsing, trends
  |     admin.py     — back office with audit logging
  |     pwa.py       — manifest, service worker, offline fallback
  +-- core.py        — DB, auth helpers, usage tracking
  +-- marker_vocab.py — 80+ canonical lab markers with alias resolution
  +-- routines.py    — exercise catalogue, equipment codes, seed data
  +-- schema.sql     — full schema (the real documentation)
```

### Why This Shape

**Application factory (`create_app`).** Blueprints are registered defensively -- a broken module does not prevent the rest of the app from booting. During development this means you can work on labs.py without worrying about a syntax error in admin.py taking down the login page.

**SQLite, not Postgres.** The user count is in the single digits. SQLite means zero ops dependencies, trivial backups (copy one file), and the database is human-readable with any SQLite browser. The schema uses foreign keys with `ON DELETE CASCADE`, WAL mode for concurrent reads, and indexes on every query path.

**Server-rendered, not SPA.** Every page is a Jinja2 template. No build step, no JavaScript framework, no node_modules. Interactive elements (chart rendering, form validation, drag-and-drop routine editing) use targeted vanilla JS. The app loads fast on any device and works on any browser.

**PWA for installability, not offline.** The service worker caches the shell and static assets. The app needs a network connection for lab parsing (it calls an API), but the PWA manifest means users install it from the browser and it appears as a standalone app on their home screen.

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env: at minimum set ANTHROPIC_API_KEY

python3 -m app.app
```

The database is created automatically on first boot from `schema.sql`. The first user to register becomes the admin.

## Stack

- **Backend**: Python 3.12, Flask 3, SQLite
- **AI**: Anthropic API (Claude) for lab report parsing
- **PDF**: pypdf for text extraction, with vision fallback for scanned reports
- **Auth**: Werkzeug password hashing, rate-limited password reset with email tokens
- **Frontend**: Jinja2, vanilla JS, responsive CSS, PWA (manifest + service worker)
- **Infrastructure**: Designed for self-hosted VPS behind reverse proxy (Cloudflare Tunnel + nginx)

## What It Is Not

This is not a medical device. It does not diagnose anything. The AI summary on every lab report includes a disclaimer. It is a personal tool for tracking your own data and understanding trends over time.
