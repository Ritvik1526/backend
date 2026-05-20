"""
utils/id_generator.py
---------------------
Generates short, URL-safe, unique note IDs.
Uses only Python built-in modules (secrets + string).
"""

import secrets
import string
import sqlite3
import os

# Characters allowed in a note ID (URL-safe: letters + digits)
_ID_ALPHABET = string.ascii_letters + string.digits  # a-z A-Z 0-9
_ID_LENGTH = 8  # 8 chars → 62^8 ≈ 218 trillion combinations


def _generate_candidate(length: int = _ID_LENGTH) -> str:
    """Return a single random ID candidate (not yet checked for collisions)."""
    return "".join(secrets.choice(_ID_ALPHABET) for _ in range(length))


def _id_exists(note_id: str, db_path: str) -> bool:
    """Return True if the given note_id already exists in the database."""
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.execute(
            "SELECT 1 FROM notes WHERE id = ? LIMIT 1", (note_id,)
        )
        return cursor.fetchone() is not None
    finally:
        conn.close()


def generate_unique_note_id(db_path: str, max_attempts: int = 10) -> str:
    """
    Generate a unique, URL-safe note ID that does not collide with
    any existing record in the database.

    Args:
        db_path:      Absolute or relative path to the SQLite database file.
        max_attempts: Safety cap on retries before raising an error.

    Returns:
        A unique 8-character alphanumeric string.

    Raises:
        RuntimeError: If a unique ID cannot be generated within max_attempts.
    """
    for attempt in range(1, max_attempts + 1):
        candidate = _generate_candidate()
        if not _id_exists(candidate, db_path):
            return candidate
        # Collision (extremely rare) – try again
        print(f"[id_generator] Collision on attempt {attempt}, retrying…")

    raise RuntimeError(
        f"Could not generate a unique note ID after {max_attempts} attempts. "
        "This is astronomically unlikely – check DB integrity."
    )
