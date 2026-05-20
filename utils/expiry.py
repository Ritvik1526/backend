"""
utils/expiry.py
---------------
Handles auto-expiry logic for notes.

Notes store an optional `expires_at` column as an ISO-8601 UTC timestamp
string (e.g. "2025-12-31T23:59:59"). NULL means the note never expires.
"""

from datetime import datetime, timezone, timedelta


# ── Helpers ──────────────────────────────────────────────────────────────────

def utcnow() -> datetime:
    """Return the current UTC time as a timezone-aware datetime."""
    return datetime.now(timezone.utc)


def parse_utc(timestamp_str: str) -> datetime:
    """
    Parse an ISO-8601 UTC string into a timezone-aware datetime.

    Accepts both:
      - "2025-12-31T23:59:59"        (no timezone suffix → assumed UTC)
      - "2025-12-31T23:59:59+00:00"  (explicit UTC)
    """
    dt = datetime.fromisoformat(timestamp_str)
    if dt.tzinfo is None:
        # Treat naive timestamps stored in DB as UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def make_expiry_timestamp(seconds: int) -> str:
    """
    Return a UTC ISO-8601 string that is `seconds` from now.

    Example:
        make_expiry_timestamp(3600)  → note expires in 1 hour
    """
    expiry_dt = utcnow() + timedelta(seconds=seconds)
    return expiry_dt.isoformat()


# ── Core public function ──────────────────────────────────────────────────────

def is_note_expired(expires_at: str | None) -> bool:
    """
    Check whether a note has passed its expiry time.

    Args:
        expires_at: ISO-8601 UTC string from the DB, or None if note never expires.

    Returns:
        True  → note IS expired (should be treated as not found).
        False → note is still valid (or has no expiry set).

    Usage:
        row = cursor.fetchone()          # DB row dict
        if is_note_expired(row["expires_at"]):
            return error_response("Note has expired", 410)
    """
    if expires_at is None:
        return False  # No expiry set → always valid

    expiry_dt = parse_utc(expires_at)
    return utcnow() > expiry_dt


# ── Optional cleanup helper ───────────────────────────────────────────────────

def delete_expired_notes(conn) -> int:
    """
    Delete all expired notes from the database.

    Args:
        conn: An open sqlite3 connection.

    Returns:
        Number of rows deleted.

    Usage (e.g. run once daily or on app startup):
        import sqlite3
        conn = sqlite3.connect("database.db")
        count = delete_expired_notes(conn)
        print(f"Cleaned up {count} expired notes.")
    """
    now_str = utcnow().isoformat()
    cursor = conn.execute(
        "DELETE FROM notes WHERE expires_at IS NOT NULL AND expires_at < ?",
        (now_str,),
    )
    conn.commit()
    return cursor.rowcount
