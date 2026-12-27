"""Application error types and centralized HTTP error handling."""
from __future__ import annotations

import logging

from flask import jsonify
from werkzeug.exceptions import HTTPException
from werkzeug.exceptions import default_exceptions

logger = logging.getLogger("pavexa.errors")


class ApiError(Exception):
    """Base class for all expected API errors."""

    status_code = 400
    code = "bad_request"
    message = "The request could not be processed."

    def __init__(self, message: str | None = None, *, code: str | None = None,
                 status_code: int | None = None, details: list | dict | None = None):
        super().__init__(message or self.message)
        if message:
            self.message = message
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code
        self.details = details

    def to_dict(self) -> dict:
        error = {"code": self.code, "message": self.message}
        if self.details:
            error["details"] = self.details
        return error


class ValidationError(ApiError):
    status_code = 422
    code = "validation_error"
    message = "The submitted data is invalid."


class AuthenticationError(ApiError):
    status_code = 401
    code = "unauthenticated"
    message = "Authentication is required."


class AuthorizationError(ApiError):
    status_code = 403
    code = "forbidden"
    message = "You do not have permission to perform this action."


class NotFoundError(ApiError):
    status_code = 404
    code = "not_found"
    message = "The requested resource was not found."


class ConflictError(ApiError):
    status_code = 409
    code = "conflict"
    message = "The resource conflicts with the current state."


class ExternalServiceError(ApiError):
    status_code = 502
    code = "external_service_error"
    message = "A dependent service is unavailable."


_HTTP_TO_CODE = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
}


def register_error_handlers(app) -> None:
    """Register JSON error handlers so every error uses the API envelope."""

    @app.errorhandler(ApiError)
    def handle_api_error(error: ApiError):
        return _error_body(error.to_dict(), error.status_code)

    @app.errorhandler(HTTPException)
    def handle_http_error(error: HTTPException):
        code = _HTTP_TO_CODE.get(error.code or 500, "http_error")
        message = error.description or "Request failed."
        if error.code == 404:
            code, message = "not_found", "The requested resource was not found."
        if error.code == 405:
            code, message = "method_not_allowed", "This HTTP method is not allowed for this endpoint."
        return _error_body({"code": code, "message": message}, error.code or 500)

    @app.errorhandler(Exception)
    def handle_unexpected_error(error: Exception):
        logger.exception("Unhandled exception: %s", error)
        return _error_body(
            {"code": "internal_error", "message": "An unexpected error occurred. Please try again later."},
            500,
        )

    # Keep a programmatic map for tests and documentation.
    app.extensions["http_error_codes"] = dict(default_exceptions)


def _error_body(error: dict, status: int):
    response = jsonify({"success": False, "error": error})
    response.status_code = status
    return response
