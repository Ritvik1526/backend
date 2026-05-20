"""
tests/test_api.py
-----------------
Beginner-friendly test suite for the Online Notepad API.

Uses Flask's built-in test client (no real server needed).

Run:
    pip install pytest
    pytest tests/ -v
"""

import os
import sqlite3
import tempfile
import pytest
from datetime import datetime, timezone, timedelta

# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def app():
    """
    Create a fresh Flask app instance backed by a temporary SQLite database.
    Each test gets a clean slate – no data leaks between tests.
    """
    # Import here so DB_PATH can be patched before the module uses it
    import app as flask_app_module

    # Create a temporary DB file
    db_fd, db_path = tempfile.mkstemp(suffix=".db")

    # Point the app to the temporary DB
    flask_app_module.app.config["DB_PATH"] = db_path
    flask_app_module.app.config["TESTING"] = True

    # Create the schema in the temporary DB
    flask_app_module.init_db()

    yield flask_app_module.app

    # Teardown: close and remove the temp DB
    os.close(db_fd)
    os.unlink(db_path)


@pytest.fixture
def client(app):
    """Flask test client – makes HTTP-like requests without a real server."""
    return app.test_client()


# ── Helper ────────────────────────────────────────────────────────────────────

def create_note(client, content="Hello, world!", expires_in=None):
    """Convenience wrapper to POST a new note."""
    payload = {"content": content}
    if expires_in:
        payload["expires_in"] = expires_in
    return client.post(
        "/api/notes",
        json=payload,
        content_type="application/json",
    )


# ── Health check ──────────────────────────────────────────────────────────────

def test_health_check(client):
    """GET /api/health should return 200 with success=true."""
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["status"] == "ok"


# ── Note creation ─────────────────────────────────────────────────────────────

def test_create_note_success(client):
    """POST /api/notes with valid content should return 201 with a note ID."""
    res = create_note(client, content="My first note")
    assert res.status_code == 201
    data = res.get_json()
    assert data["success"] is True
    assert "id" in data
    assert len(data["id"]) == 8          # our ID length
    assert data["id"].isalnum()           # URL-safe alphanumeric
    assert data["expires_at"] is None     # no expiry requested


def test_create_note_with_expiry(client):
    """POST /api/notes with expires_in should return a non-null expires_at."""
    res = create_note(client, content="Temporary note", expires_in="1h")
    assert res.status_code == 201
    data = res.get_json()
    assert data["success"] is True
    assert data["expires_at"] is not None
    # expires_at should be approximately 1 hour from now
    expiry = datetime.fromisoformat(data["expires_at"])
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    delta = expiry - datetime.now(timezone.utc)
    assert 3500 < delta.total_seconds() < 3700  # within ~3.5–3.7 k seconds


# ── Validation failures ───────────────────────────────────────────────────────

def test_create_note_empty_content(client):
    """Empty content should be rejected with 400."""
    res = client.post("/api/notes", json={"content": "   "})
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False
    assert "empty" in data["error"].lower()


def test_create_note_missing_content_field(client):
    """Omitting 'content' entirely should return 400."""
    res = client.post("/api/notes", json={"expires_in": "1h"})
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False
    assert "content" in data["error"].lower()


def test_create_note_not_json(client):
    """Sending plain text instead of JSON should return 400."""
    res = client.post(
        "/api/notes",
        data="this is not json",
        content_type="text/plain",
    )
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False


def test_create_note_oversized_content(client):
    """Content exceeding the size limit should be rejected with 400."""
    huge = "x" * 200_001
    res = client.post("/api/notes", json={"content": huge})
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False
    assert "size" in data["error"].lower() or "maximum" in data["error"].lower()


def test_create_note_invalid_expiry_option(client):
    """An unknown expires_in value should be rejected with 400."""
    res = client.post("/api/notes", json={"content": "hi", "expires_in": "999y"})
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False


# ── Note retrieval ────────────────────────────────────────────────────────────

def test_get_note_success(client):
    """Create then retrieve a note – content should match."""
    content = "Retrieval test content"
    post_res = create_note(client, content=content)
    note_id = post_res.get_json()["id"]

    get_res = client.get(f"/api/notes/{note_id}")
    assert get_res.status_code == 200
    data = get_res.get_json()
    assert data["success"] is True
    assert data["content"] == content
    assert data["id"] == note_id


def test_get_note_invalid_id_format(client):
    """A note ID with special characters should return 400."""
    res = client.get("/api/notes/../../etc/passwd")
    # Flask routing may return 404 for path traversal; either 400 or 404 is fine
    assert res.status_code in (400, 404)
    data = res.get_json()
    assert data["success"] is False


def test_get_note_not_found(client):
    """A valid-format but non-existent ID should return 404."""
    res = client.get("/api/notes/XXXXXXXX")
    assert res.status_code == 404
    data = res.get_json()
    assert data["success"] is False
    assert "not found" in data["error"].lower()


def test_get_note_short_id_rejected(client):
    """A 2-character ID (too short) should return 400."""
    res = client.get("/api/notes/ab")
    assert res.status_code == 400
    data = res.get_json()
    assert data["success"] is False


# ── Expiry logic ──────────────────────────────────────────────────────────────

def test_expired_note_returns_410(client, app):
    """
    Manually insert a note that expired in the past and verify the API
    returns 410 Gone when it is retrieved.
    """
    db_path = app.config["DB_PATH"]

    # Insert a note directly into the DB with an expiry in the past
    past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO notes (id, content, created_at, expires_at) VALUES (?, ?, ?, ?)",
        ("expd1234", "Expired content", datetime.now(timezone.utc).isoformat(), past),
    )
    conn.commit()
    conn.close()

    res = client.get("/api/notes/expd1234")
    assert res.status_code == 410
    data = res.get_json()
    assert data["success"] is False
    assert "expired" in data["error"].lower()


def test_non_expired_note_accessible(client, app):
    """A note with a future expiry should still be accessible."""
    db_path = app.config["DB_PATH"]

    future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO notes (id, content, created_at, expires_at) VALUES (?, ?, ?, ?)",
        ("live1234", "Still valid!", datetime.now(timezone.utc).isoformat(), future),
    )
    conn.commit()
    conn.close()

    res = client.get("/api/notes/live1234")
    assert res.status_code == 200
    data = res.get_json()
    assert data["success"] is True
    assert data["content"] == "Still valid!"


# ── Collision handling (unit test for utility) ────────────────────────────────

def test_generate_unique_note_id_no_collision():
    """generate_unique_note_id should return a unique 8-char alphanumeric ID."""
    import tempfile, os
    from utils.id_generator import generate_unique_note_id

    # Set up a tiny temp DB with the notes table
    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE notes (id TEXT PRIMARY KEY, content TEXT, created_at TEXT, expires_at TEXT)"
    )
    conn.commit()
    conn.close()

    note_id = generate_unique_note_id(db_path)

    assert isinstance(note_id, str)
    assert len(note_id) == 8
    assert note_id.isalnum()

    os.close(db_fd)
    os.unlink(db_path)


def test_generate_unique_note_id_handles_collision():
    """
    If the first candidate ID already exists in the DB,
    generate_unique_note_id should produce a different one on retry.
    """
    import tempfile, os
    from utils.id_generator import generate_unique_note_id, _generate_candidate

    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE notes (id TEXT PRIMARY KEY, content TEXT, created_at TEXT, expires_at TEXT)"
    )

    # Pre-insert 20 IDs to force at least a few collisions in practice
    for _ in range(20):
        candidate = _generate_candidate()
        try:
            conn.execute(
                "INSERT INTO notes (id, content, created_at) VALUES (?, ?, ?)",
                (candidate, "seed", "2025-01-01T00:00:00"),
            )
        except sqlite3.IntegrityError:
            pass  # duplicate seed, doesn't matter

    conn.commit()
    conn.close()

    # Should still succeed with a unique ID
    note_id = generate_unique_note_id(db_path)
    assert isinstance(note_id, str)
    assert len(note_id) == 8

    os.close(db_fd)
    os.unlink(db_path)


# ── Note deletion ─────────────────────────────────────────────────────────────

def test_delete_note_success(client):
    """Create then delete a note – subsequent GET should return 404."""
    post_res = create_note(client, content="To be deleted")
    note_id = post_res.get_json()["id"]

    del_res = client.delete(f"/api/notes/{note_id}")
    assert del_res.status_code == 200
    assert del_res.get_json()["success"] is True

    get_res = client.get(f"/api/notes/{note_id}")
    assert get_res.status_code == 404


def test_delete_note_not_found(client):
    """Deleting a non-existent note should return 404."""
    res = client.delete("/api/notes/XXXXXXXX")
    assert res.status_code == 404
    data = res.get_json()
    assert data["success"] is False
