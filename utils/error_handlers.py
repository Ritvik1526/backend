"""
utils/error_handlers.py
------------------------
Centralised JSON error response helpers and Flask error handler registration.

All API errors return a consistent shape:
{
    "success": false,
    "error":   "<human-readable message>"
}
"""

from flask import jsonify


# ── Response factory ─────────────────────────────────────────────────────────

def error_response(message: str, status_code: int):
    """
    Build a JSON error response with a consistent schema.

    Args:
        message:     Human-readable error description.
        status_code: HTTP status code (400, 404, 410, 500, …).

    Returns:
        A Flask Response object with the appropriate status code.

    Usage:
        return error_response("Note not found", 404)
    """
    response = jsonify({"success": False, "error": message})
    response.status_code = status_code
    return response


def success_response(data: dict, status_code: int = 200):
    """
    Build a JSON success response.

    Args:
        data:        Dict payload to include in the response.
        status_code: HTTP status code (default 200, use 201 for creation).

    Returns:
        A Flask Response object.

    Usage:
        return success_response({"id": note_id, "url": share_url}, 201)
    """
    response = jsonify({"success": True, **data})
    response.status_code = status_code
    return response


# ── Flask error handler registration ─────────────────────────────────────────

def register_error_handlers(app):
    """
    Attach global JSON error handlers to the Flask app instance.

    Call this once during app setup:
        from utils.error_handlers import register_error_handlers
        register_error_handlers(app)
    """

    @app.errorhandler(400)
    def bad_request(e):
        return error_response("Bad request: " + str(e.description), 400)

    @app.errorhandler(404)
    def not_found(e):
        return error_response("The requested resource was not found", 404)

    @app.errorhandler(405)
    def method_not_allowed(e):
        return error_response("HTTP method not allowed on this endpoint", 405)

    @app.errorhandler(413)
    def request_entity_too_large(e):
        return error_response("Request body is too large", 413)

    @app.errorhandler(500)
    def internal_server_error(e):
        # Log the real error server-side but don't expose internals to clients
        app.logger.error(f"Internal server error: {e}")
        return error_response("An internal server error occurred", 500)
