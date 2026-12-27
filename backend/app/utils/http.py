"""HTTP request helpers."""
from __future__ import annotations

from flask import request

from app.utils.errors import ValidationError


def json_body() -> dict:
    """Return the parsed JSON body as a dict or raise a ValidationError."""
    data = request.get_json(silent=True)
    if data is None:
        raise ValidationError("Request body must be valid JSON.")
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object.")
    return data
