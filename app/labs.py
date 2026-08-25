"""Health App -- lab-results blueprint.

Upload a lab report (PDF, image, or pasted text), send it through the
Anthropic API for structured parsing, store each marker as its own row
so trends are a real query, and surface an AI summary with appropriate
safety disclaimers.

Every query is scoped by user_id.  A guessed panel_id returns 404.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from flask import (
    Blueprint,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

import core
import marker_vocab

bp = Blueprint("labs", __name__, url_prefix="/labs")

ALLOWED_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".txt"}
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB

_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

# Safety guardrails live in the system prompt so they cannot be
# accidentally omitted from any individual request.
_SYSTEM_PROMPT = (
    "You are a clinical-lab-report parser.  You receive a lab report "
    "(as text, an image, or a PDF) and return STRICT JSON -- no prose "
    "before or after the JSON object.\n\n"
    "JSON shape:\n"
    '{"panel_date":"YYYY-MM-DD","panel_type":"...","lab_name":"...",'
    '"ordering_doctor":"...",'
    '"markers":[{"marker":"ApoB","marker_raw":"Apolipoprotein B",'
    '"value":88,"value_text":null,"unit":"mg/dL","ref_low":0,'
    '"ref_high":90,"flag":"normal"}],'
    '"summary":"plain-language interpretation"}\n\n'
    "Rules for the summary field:\n"
    "- Describe and contextualise each result.\n"
    "- Flag values outside the reference range and explain why they matter.\n"
    "- Suggest what the patient should DISCUSS with their doctor.\n"
    "- You must NOT diagnose any condition.\n"
    "- You must NOT recommend specific treatments, medications, or dosages.\n"
    "- You must NOT tell anyone to stop, start, or change medication.\n"
    "- If the report is unclear or illegible, set markers to an empty list "
    "and explain what was unreadable in the summary.\n\n"
    "Rules for markers:\n"
    "- 'marker' MUST be one of the canonical names listed below.  "
    "Pick the closest match.  If the marker does not appear in the list, "
    "use a concise Title Case name; prefix urinalysis markers with 'Urine '.\n"
    "- 'marker_raw' is the exact text printed on the report.\n"
    "- 'value' is numeric (float).  If non-numeric (e.g. 'Reactive'), set "
    "value to null and put the text in 'value_text'.\n"
    "- For calculated ratios (e.g. BUN/Creatinine Ratio), compute the value "
    "from the component markers if the report shows the components but not "
    "the ratio value.  Round to one decimal place.\n"
    "- 'flag' is one of: normal, low, high, critical.\n"
    "- 'ref_low' and 'ref_high' are floats; use null if not on the report.\n"
    "- If panel_date cannot be determined, use today's date.\n\n"
    + marker_vocab.canonical_names_for_prompt()
    + "\n"
)


# ---- helpers ---------------------------------------------------------------

def _extract_text_from_pdf(path: Path) -> str | None:
    """Best-effort text extraction via pypdf.  Returns None when the PDF
    has no usable text layer (scanned/photographed reports)."""
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        pages = [p.extract_text() or "" for p in reader.pages]
        text = "\n".join(pages).strip()
        # Scanned PDFs often yield a handful of stray OCR fragments.
        if sum(1 for c in text if not c.isspace()) < 40:
            return None
        return text
    except Exception:
        return None


def _build_content_blocks(path: Path, ext: str) -> list[dict]:
    """Build the Anthropic user-message content array.

    Plain text is cheapest.  For PDFs we try text extraction first; only
    if that fails do we send the full file as a document block.  Images
    go as base64 image blocks.
    """
    if ext == ".txt":
        text = path.read_text(errors="replace")
        return [{"type": "text", "text": f"Lab report text:\n\n{text}"}]

    raw = path.read_bytes()
    b64 = base64.standard_b64encode(raw).decode()

    if ext == ".pdf":
        text = _extract_text_from_pdf(path)
        if text:
            return [{"type": "text", "text": f"Lab report text:\n\n{text}"}]
        return [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": b64,
                },
            },
            {"type": "text", "text": "Parse this lab report."},
        ]

    # Image (.png / .jpg / .jpeg)
    return [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": _MEDIA_TYPES[ext],
                "data": b64,
            },
        },
        {"type": "text", "text": "Parse this lab report."},
    ]


def _call_anthropic(content_blocks: list[dict], api_key: str) -> dict:
    """POST to the Anthropic Messages API.  Returns the parsed JSON dict
    from the model response, or raises RuntimeError with detail."""
    body = json.dumps(
        {
            "model": "claude-sonnet-5",
            "max_tokens": 8192,
            "system": _SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": content_blocks}],
        }
    ).encode()

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read())
    except urllib.error.HTTPError as e:
        err_body = e.read().decode(errors="replace")
        raise RuntimeError(f"Anthropic API {e.code}: {err_body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network error: {e.reason}") from e

    # Do not assume content[0] is the text block. Depending on the request the
    # model may emit other block types first, and indexing blindly produced a
    # bare KeyError('text') that told us nothing about what actually came back.
    blocks = data.get("content") or []
    text = next(
        (b.get("text", "") for b in blocks if b.get("type") == "text"), ""
    ).strip()
    if not text:
        raise RuntimeError(
            "No text in model reply "
            f"(stop_reason={data.get('stop_reason')}, "
            f"blocks={[b.get('type') for b in blocks]})"
        )
    if data.get("stop_reason") == "max_tokens":
        raise RuntimeError(
            "Reply hit the token limit before the JSON closed — the report is "
            "probably longer than one call can return."
        )
    if text.startswith("```"):
        text = text.split("\n", 1)[1]
        if text.endswith("```"):
            text = text[:-3]
        text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"Model returned invalid JSON: {e}.\nRaw: {text[:300]}"
        ) from e


def _save_parsed(db, user_id: int, panel_id: int, parsed: dict) -> None:
    """Write the AI-parsed data into lab_panels and lab_markers."""
    panel_date = parsed.get("panel_date") or ""

    db.execute(
        "UPDATE lab_panels SET panel_date=?, panel_type=?, lab_name=?, "
        "ordering_doctor=?, ai_summary=?, ai_model=?, ai_status='done' "
        "WHERE id=? AND user_id=?",
        (
            panel_date,
            parsed.get("panel_type"),
            parsed.get("lab_name"),
            parsed.get("ordering_doctor"),
            parsed.get("summary"),
            "claude-sonnet-5",
            panel_id,
            user_id,
        ),
    )

    for m in parsed.get("markers", []):
        canonical = marker_vocab.resolve(m.get("marker", "Unknown"))
        db.execute(
            "INSERT INTO lab_markers "
            "(user_id, panel_id, panel_date, marker, marker_raw, value, "
            "value_text, unit, ref_low, ref_high, flag) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                user_id,
                panel_id,
                panel_date,
                canonical,
                m.get("marker_raw"),
                m.get("value"),
                m.get("value_text"),
                m.get("unit"),
                m.get("ref_low"),
                m.get("ref_high"),
                m.get("flag", "normal"),
            ),
        )

    db.commit()


# ---- routes ----------------------------------------------------------------

@bp.route("/")
@core.login_required
def index():
    db = core.get_db()
    user = core.current_user()

    panels = db.execute(
        "SELECT * FROM lab_panels WHERE user_id = ? ORDER BY panel_date DESC",
        (user["id"],),
    ).fetchall()

    # Collect every marker with a numeric value, grouped by name.
    rows = db.execute(
        "SELECT marker, panel_date, value, ref_low, ref_high, flag "
        "FROM lab_markers WHERE user_id = ? AND value IS NOT NULL "
        "ORDER BY marker, panel_date",
        (user["id"],),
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
    # Only markers with 2+ readings are chartable.
    trend_data = {k: v for k, v in trend_data.items() if len(v) >= 2}

    core.track("view_labs")
    return render_template(
        "labs.html",
        panels=panels,
        trend_data=json.dumps(trend_data),
        trend_names=sorted(trend_data.keys()),
    )


@bp.route("/upload", methods=("POST",))
@core.login_required
def upload():
    user = core.current_user()
    db = core.get_db()

    f = request.files.get("lab_file")
    if not f or not f.filename:
        flash("No file selected.", "error")
        return redirect(url_for("labs.index"))

    original = f.filename
    ext = os.path.splitext(original)[1].lower()
    if ext not in ALLOWED_EXT:
        flash(
            "Unsupported file type.  Upload a PDF, image (PNG/JPG), or TXT.",
            "error",
        )
        return redirect(url_for("labs.index"))

    # Read fully into memory to enforce size limit before touching disk.
    data = f.read()
    if len(data) > MAX_UPLOAD_BYTES:
        flash("File too large (20 MB maximum).", "error")
        return redirect(url_for("labs.index"))

    # UUID filename prevents collisions and path-traversal.
    safe_name = f"{uuid.uuid4().hex}{ext}"
    core.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    save_path = core.UPLOAD_DIR / safe_name
    save_path.write_bytes(data)

    # Create the panel row immediately so the user sees it even if
    # the API call fails.
    cur = db.execute(
        "INSERT INTO lab_panels (user_id, panel_date, source_filename, ai_status) "
        "VALUES (?, date('now'), ?, 'processing')",
        (user["id"], original),
    )
    panel_id = cur.lastrowid
    db.commit()

    api_key = core.anthropic_key()
    if not api_key:
        db.execute(
            "UPDATE lab_panels SET ai_status='failed', "
            "ai_error='No API key configured' WHERE id=? AND user_id=?",
            (panel_id, user["id"]),
        )
        db.commit()
        flash("Report saved but AI parsing unavailable (no API key).", "error")
        return redirect(url_for("labs.index"))

    try:
        content = _build_content_blocks(save_path, ext)

        # Preserve extracted text on the panel row for audit.
        for block in content:
            if block.get("type") == "text" and block.get("text", "").startswith("Lab report"):
                db.execute(
                    "UPDATE lab_panels SET raw_text=? WHERE id=? AND user_id=?",
                    (block["text"], panel_id, user["id"]),
                )
                break

        parsed = _call_anthropic(content, api_key)
        _save_parsed(db, user["id"], panel_id, parsed)
        core.track("upload_labs", f"panel_id={panel_id}")
        flash("Lab report parsed successfully.", "success")

    except Exception as exc:
        db.execute(
            "UPDATE lab_panels SET ai_status='failed', ai_error=? "
            "WHERE id=? AND user_id=?",
            (str(exc)[:500], panel_id, user["id"]),
        )
        db.commit()
        flash(f"Report saved but parsing failed: {exc}", "error")

    return redirect(url_for("labs.index"))


@bp.route("/panel/<int:panel_id>")
@core.login_required
def panel(panel_id: int):
    db = core.get_db()
    user = core.current_user()

    p = db.execute(
        "SELECT * FROM lab_panels WHERE id = ? AND user_id = ?",
        (panel_id, user["id"]),
    ).fetchone()
    if p is None:
        return ("Not found", 404)

    markers = db.execute(
        "SELECT * FROM lab_markers WHERE panel_id = ? AND user_id = ? "
        "ORDER BY marker",
        (panel_id, user["id"]),
    ).fetchall()

    core.track("view_panel", f"panel_id={panel_id}")
    return render_template("labs.html", detail_panel=p, detail_markers=markers)


@bp.route("/panel/<int:panel_id>/parse", methods=("POST",))
@core.login_required
def parse_panel(panel_id: int):
    """Parse (or re-parse) a panel that already has raw_text.

    Imported history and any upload whose first parse failed arrive with
    ai_status='pending' and no markers, which renders as an empty page. Without
    this route those panels could never become charts — the data was present and
    permanently unreachable.
    """
    db = core.get_db()
    user = core.current_user()

    p = db.execute(
        "SELECT * FROM lab_panels WHERE id = ? AND user_id = ?",
        (panel_id, user["id"]),
    ).fetchone()
    if p is None:
        return ("Not found", 404)

    api_key = core.anthropic_key()
    if not api_key:
        flash("AI parsing unavailable (no API key configured).", "error")
        return redirect(url_for("labs.panel", panel_id=panel_id))

    raw = (p["raw_text"] or "").strip()
    if not raw:
        flash("Nothing to parse — this panel has no stored text.", "error")
        return redirect(url_for("labs.panel", panel_id=panel_id))

    db.execute(
        "UPDATE lab_panels SET ai_status='processing', ai_error=NULL "
        "WHERE id=? AND user_id=?", (panel_id, user["id"]))
    db.commit()

    try:
        parsed = _call_anthropic(
            [{"type": "text", "text": f"Lab report:\n\n{raw}"}], api_key)
        # Re-parsing replaces markers rather than appending, so pressing the
        # button twice cannot double a patient's results.
        db.execute("DELETE FROM lab_markers WHERE panel_id=? AND user_id=?",
                   (panel_id, user["id"]))
        _save_parsed(db, user["id"], panel_id, parsed)
        core.track("parse_panel", f"panel_id={panel_id}")
        flash("Parsed successfully.", "success")
    except Exception as e:
        db.execute(
            "UPDATE lab_panels SET ai_status='failed', ai_error=? "
            "WHERE id=? AND user_id=?", (str(e)[:500], panel_id, user["id"]))
        db.commit()
        flash(f"Parsing failed: {e}", "error")

    return redirect(url_for("labs.panel", panel_id=panel_id))


@bp.route("/api/trend/<marker>")
@core.login_required
def trend_api(marker: str):
    db = core.get_db()
    user = core.current_user()

    rows = db.execute(
        "SELECT panel_date, value, ref_low, ref_high, flag "
        "FROM lab_markers WHERE user_id = ? AND marker = ? "
        "AND value IS NOT NULL ORDER BY panel_date",
        (user["id"], marker),
    ).fetchall()

    core.track("view_trends", f"marker={marker}")
    return jsonify(
        [
            {
                "date": r["panel_date"],
                "value": r["value"],
                "ref_low": r["ref_low"],
                "ref_high": r["ref_high"],
                "flag": r["flag"],
            }
            for r in rows
        ]
    )
