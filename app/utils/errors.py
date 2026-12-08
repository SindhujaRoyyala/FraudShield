"""Error responses: JSON for the API, designed pages for everything else."""
import logging

from flask import jsonify, render_template, request
from flask_wtf.csrf import CSRFError
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException

from ..extensions import db

log = logging.getLogger(__name__)

PAGES = {
    403: ("Access denied", "You don't have permission to open this page."),
    404: ("Page not found", "The page you're looking for doesn't exist or has moved."),
    405: ("Method not allowed", "That action isn't available here."),
    413: ("File too large", "The uploaded file exceeds the size limit."),
    500: ("Something went wrong", "An unexpected error occurred. Nothing was lost — please try again."),
}


class ApiError(Exception):
    """Raise inside API routes to return a structured JSON error."""

    def __init__(self, message: str, status: int = 400, fields: dict | None = None):
        super().__init__(message)
        self.message, self.status, self.fields = message, status, fields or {}


def api_error(message: str, status: int = 400, fields: dict | None = None):
    return jsonify({"error": {"message": message, "fields": fields or {}}}), status


def _wants_json() -> bool:
    return request.path.startswith("/api/")


def _respond(status: int, message: str | None = None):
    title, default = PAGES.get(status, PAGES[500])
    if _wants_json():
        return api_error(message or default, status)
    return render_template("pages/errors/error.html", code=status, title=title,
                           message=message or default), status


def register_error_handlers(app) -> None:
    @app.errorhandler(ApiError)
    def handle_api_error(error):
        return api_error(error.message, error.status, error.fields)

    @app.errorhandler(CSRFError)
    def handle_csrf(error):
        return _respond(400, "Your session expired or the request could not be verified. "
                             "Refresh the page and try again.")

    @app.errorhandler(HTTPException)
    def handle_http(error):
        if error.code == 413:
            limit = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
            return _respond(413, f"The file is larger than the {limit} MB limit.")
        return _respond(error.code or 500, error.description if _wants_json() else None)

    @app.errorhandler(SQLAlchemyError)
    def handle_database(error):
        db.session.rollback()
        log.exception("Database error")
        return _respond(500, "A database error occurred. Your change was not saved.")

    @app.errorhandler(Exception)
    def handle_unexpected(error):
        db.session.rollback()
        log.exception("Unhandled error")
        return _respond(500)
