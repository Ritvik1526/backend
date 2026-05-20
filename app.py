"""
app.py
------
Online Notepad – Flask backend entry point.

Integrates all utility modules:
  - UUID generation with collision handling  (utils/id_generator.py)
  - Auto-expiry logic                        (utils/expiry.py)
  - Request validation                       (utils/validators.py)
  - JSON error handling                      (utils/error_handlers.py)

Routes
------
POST   /api/notes           → create a new note
GET    /api/notes/<note_id> → retrieve a note by ID
DELETE /api/notes/<note_id> → delete a note by ID
GET    /api/health          → health check
"""

import os
import sqlite3
from flask import Flask, request, g
from flask_cors import CORS

from utils.id_generator import generate_unique_note_id
from utils.expiry import is_note_expired, make_expiry_timestamp, delete_expired_notes
from utils.validators import (
    validate_create_note_request,
    validate_note_id,
    get_expiry_seconds,
    ALLOWED_EXPIRY_OPTIONS,
)
from utils.error_handlers import register_error_handlers, error_response, success_response

# ── App configuration ─────────────────────────────────────────────────────────

app = Flask(__name__)

# Absolute path to the SQLite database (sits next to app.py)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "database.db")

# Expose DB_PATH on the app config so tests can override it easily
app.config["DB_PATH"] = DB_PATH

# Max upload size: 200 KB (Flask-level guard; validator also checks)
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024

# ── CORS ──────────────────────────────────────────────────────────────────────
# Allow requests from the local frontend dev server.
# In production, replace the origin with your actual domain.
CORS(
    app,
    resources={r"/api/*": {"origins": ["http://localhost:3000", "http://127.0.0.1:3000"]}},
    methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)

# ── Register global JSON error handlers ──────────────────────────────────────
register_error_handlers(app)


# ── Database helpers ──────────────────────────────────────────────────────────

def get_db():
    """
    Return a SQLite connection for the current request context.
    Rows are returned as dict-like objects (sqlite3.Row).
    """
    db_path = app.config.get("DB_PATH", DB_PATH)
    if "db" not in g:
        g.db = sqlite3.connect(db_path)
        g.db.row_factory = sqlite3.Row  # access columns by name
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    """Close the DB connection at the end of each request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """
    Create the notes table if it doesn't already exist.
    Call this once at startup.
    """
    db_path = app.config.get("DB_PATH", DB_PATH)
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS notes (
            id          TEXT PRIMARY KEY,
            content     TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            expires_at  TEXT          -- NULL = never expires
        )
        """
    )
    conn.commit()
    conn.close()


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/api/health")
def health_check():
    """Simple liveness probe."""
    return success_response({"status": "ok", "message": "Online Notepad API is running"})


@app.post("/api/notes")
def create_note():
    """
    Create a new note.

    Request body (JSON):
    {
        "content":    "<string, required>",
        "expires_in": "<'1h'|'6h'|'24h'|'7d'|'30d', optional>"
    }

    Response (201):
    {
        "success":    true,
        "id":         "aB3xY7kZ",
        "url":        "/api/notes/aB3xY7kZ",
        "expires_at": "2025-12-31T23:59:59+00:00"  (or null)
    }
    """
    # 1. Validate incoming request
    is_valid, err_msg = validate_create_note_request()
    if not is_valid:
        return error_response(err_msg, 400)

    data = request.get_json()
    content = data["content"].strip()
    expires_in = data.get("expires_in")  # optional key

    # 2. Resolve expiry timestamp (or None)
    expiry_seconds = get_expiry_seconds(expires_in)
    expires_at = make_expiry_timestamp(expiry_seconds) if expiry_seconds else None

    # 3. Generate a collision-free ID
    db_path = app.config.get("DB_PATH", DB_PATH)
    try:
        note_id = generate_unique_note_id(db_path)
    except RuntimeError as exc:
        app.logger.error(str(exc))
        return error_response("Could not generate a unique note ID. Please try again.", 500)

    # 4. Persist to database
    from datetime import datetime, timezone
    created_at = datetime.now(timezone.utc).isoformat()

    db = get_db()
    db.execute(
        "INSERT INTO notes (id, content, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (note_id, content, created_at, expires_at),
    )
    db.commit()

    return success_response(
        {
            "id": note_id,
            "url": f"/api/notes/{note_id}",
            "expires_at": expires_at,
        },
        201,
    )


@app.get("/api/notes/<string:note_id>")
def get_note(note_id: str):
    """
    Retrieve a note by its ID.

    Response (200):
    {
        "success":    true,
        "id":         "aB3xY7kZ",
        "content":    "Hello, world!",
        "created_at": "2025-01-01T00:00:00+00:00",
        "expires_at": null
    }
    """
    # 1. Validate ID format before hitting the DB
    is_valid, err_msg = validate_note_id(note_id)
    if not is_valid:
        return error_response(err_msg, 400)

    # 2. Query database
    db = get_db()
    row = db.execute(
        "SELECT id, content, created_at, expires_at FROM notes WHERE id = ?",
        (note_id,),
    ).fetchone()

    # 3. Not found
    if row is None:
        return error_response("Note not found", 404)

    # 4. Check expiry
    if is_note_expired(row["expires_at"]):
        # Clean up the expired note automatically
        db.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        db.commit()
        return error_response("This note has expired and is no longer available", 410)

    return success_response(
        {
            "id": row["id"],
            "content": row["content"],
            "created_at": row["created_at"],
            "expires_at": row["expires_at"],
        }
    )


@app.delete("/api/notes/<string:note_id>")
def delete_note(note_id: str):
    """
    Delete a note by its ID.

    Response (200):
    { "success": true, "message": "Note deleted successfully" }
    """
    is_valid, err_msg = validate_note_id(note_id)
    if not is_valid:
        return error_response(err_msg, 400)

    db = get_db()
    cursor = db.execute("DELETE FROM notes WHERE id = ?", (note_id,))
    db.commit()

    if cursor.rowcount == 0:
        return error_response("Note not found", 404)

    return success_response({"message": "Note deleted successfully"})


# ── Startup ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    init_db()
    # Optional: clean up any already-expired notes on startup
    conn = sqlite3.connect(DB_PATH)
    cleaned = delete_expired_notes(conn)
    conn.close()
    if cleaned:
        print(f"[startup] Removed {cleaned} expired note(s).")

    app.run(debug=True, port=5000)
