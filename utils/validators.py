"""
utils/validators.py
-------------------
Request validation helpers for incoming API payloads.
All functions return (is_valid: bool, error_message: str | None).
"""

from flask import request

# Maximum allowed note content size (bytes / characters).
# 100 KB is generous for a plain-text notepad.
MAX_CONTENT_LENGTH = 100_000  # characters

# Minimum content length to avoid storing blank notes
MIN_CONTENT_LENGTH = 1

# Allowed expiry durations in seconds (keys accepted from the client)
ALLOWED_EXPIRY_OPTIONS = {
    "1h":  3_600,
    "6h":  21_600,
    "24h": 86_400,
    "7d":  604_800,
    "30d": 2_592_000,
}


def validate_create_note_request():
    """
    Validate the JSON body for POST /notes (create note).

    Expected JSON:
    {
        "content":   "<string, required>",
        "expires_in": "<one of '1h','6h','24h','7d','30d', optional>"
    }

    Returns:
        (True, None)              → valid request
        (False, "error message")  → invalid; caller should return 400
    """
    # 1. Must be JSON
    if not request.is_json:
        return False, "Request body must be JSON (Content-Type: application/json)"

    data = request.get_json(silent=True)

    # 2. Body must parse correctly
    if data is None:
        return False, "Malformed JSON in request body"

    # 3. 'content' field is required
    if "content" not in data:
        return False, "Missing required field: 'content'"

    content = data.get("content")

    # 4. Content must be a string
    if not isinstance(content, str):
        return False, "'content' must be a string"

    # 5. Content must not be empty/whitespace-only
    if len(content.strip()) < MIN_CONTENT_LENGTH:
        return False, "Note content cannot be empty"

    # 6. Content must not exceed maximum size
    if len(content) > MAX_CONTENT_LENGTH:
        return (
            False,
            f"Note content exceeds maximum allowed size of {MAX_CONTENT_LENGTH} characters",
        )

    # 7. Optional: validate expires_in if provided
    expires_in = data.get("expires_in")
    if expires_in is not None:
        if expires_in not in ALLOWED_EXPIRY_OPTIONS:
            allowed = ", ".join(f"'{k}'" for k in ALLOWED_EXPIRY_OPTIONS)
            return False, f"Invalid 'expires_in' value. Allowed: {allowed}"

    return True, None


def validate_note_id(note_id: str):
    """
    Validate the format of a note ID from the URL path.

    Args:
        note_id: The raw string extracted from the route parameter.

    Returns:
        (True, None)              → looks valid
        (False, "error message")  → reject with 400
    """
    if not note_id:
        return False, "Note ID cannot be empty"

    # Must be alphanumeric only (matches our ID generation alphabet)
    if not note_id.isalnum():
        return False, "Note ID contains invalid characters (alphanumeric only)"

    # Sanity-check length (our IDs are 8 chars; allow a small range)
    if not (4 <= len(note_id) <= 16):
        return False, "Note ID has an invalid length"

    return True, None


def get_expiry_seconds(expires_in: str | None) -> int | None:
    """
    Convert an expiry string key (e.g. '24h') to seconds.

    Returns None if expires_in is None (no expiry).
    """
    if expires_in is None:
        return None
    return ALLOWED_EXPIRY_OPTIONS.get(expires_in)
