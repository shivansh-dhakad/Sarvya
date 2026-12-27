"""Input validation helpers.

A `Validator` collects field-level errors and raises a single
`ValidationError` with all of them, which keeps route handlers short.
"""
from __future__ import annotations

import re
import uuid
from typing import Any, Type

from app.utils.errors import ValidationError

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^[0-9+\-\s()]{6,20}$")


class Validator:
    def __init__(self, data: Any):
        self.data = data if isinstance(data, dict) else {}
        self.errors: list[dict[str, str]] = []

    # -- primitives ---------------------------------------------------------
    def _raw(self, key: str):
        return self.data.get(key)

    def _error(self, field: str, message: str) -> None:
        self.errors.append({"field": field, "message": message})

    def string(self, key: str, *, required: bool = False, default: str | None = None,
               min_len: int = 1, max_len: int = 255, pattern: re.Pattern | None = None,
               choices: list[str] | None = None, lowercase: bool = False) -> str | None:
        value = self._raw(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            if required:
                self._error(key, "This field is required.")
            return default
        if not isinstance(value, str):
            self._error(key, "Must be a string.")
            return default
        value = value.strip()
        if lowercase:
            value = value.lower()
        if len(value) < min_len:
            self._error(key, f"Must be at least {min_len} characters.")
        if len(value) > max_len:
            self._error(key, f"Must be at most {max_len} characters.")
        if pattern is not None and not pattern.match(value):
            self._error(key, "Has an invalid format.")
        if choices is not None and value not in choices:
            self._error(key, f"Must be one of: {', '.join(choices)}.")
        return value

    def email(self, key: str = "email", *, required: bool = True) -> str | None:
        return self.string(key, required=required, max_len=255, pattern=_EMAIL_RE, lowercase=True)

    def phone(self, key: str = "phone", *, required: bool = False) -> str | None:
        return self.string(key, required=required, max_len=20, pattern=_PHONE_RE)

    def password(self, key: str = "password", *, required: bool = True) -> str | None:
        value = self._raw(key)
        if value is None or value == "":
            if required:
                self._error(key, "This field is required.")
            return None
        if not isinstance(value, str):
            self._error(key, "Must be a string.")
            return None
        if len(value) < 8:
            self._error(key, "Must be at least 8 characters.")
        if len(value) > 128:
            self._error(key, "Must be at most 128 characters.")
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            self._error(key, "Must contain at least one letter and one number.")
        return value

    def boolean(self, key: str, *, default: bool | None = None) -> bool | None:
        value = self._raw(key)
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in {"true", "false"}:
            return value.lower() == "true"
        self._error(key, "Must be a boolean.")
        return default

    def integer(self, key: str, *, required: bool = False, default: int | None = None,
                min_value: int | None = None, max_value: int | None = None) -> int | None:
        value = self._raw(key)
        if value is None or value == "":
            if required:
                self._error(key, "This field is required.")
            return default
        if isinstance(value, bool):
            self._error(key, "Must be an integer.")
            return default
        try:
            number = int(value)
        except (TypeError, ValueError):
            self._error(key, "Must be an integer.")
            return default
        if min_value is not None and number < min_value:
            self._error(key, f"Must be at least {min_value}.")
        if max_value is not None and number > max_value:
            self._error(key, f"Must be at most {max_value}.")
        return number

    def number(self, key: str, *, required: bool = False, default: float | None = None,
               min_value: float | None = None, max_value: float | None = None) -> float | None:
        value = self._raw(key)
        if value is None or value == "":
            if required:
                self._error(key, "This field is required.")
            return default
        if isinstance(value, bool):
            self._error(key, "Must be a number.")
            return default
        try:
            number = float(value)
        except (TypeError, ValueError):
            self._error(key, "Must be a number.")
            return default
        if min_value is not None and number < min_value:
            self._error(key, f"Must be at least {min_value}.")
        if max_value is not None and number > max_value:
            self._error(key, f"Must be at most {max_value}.")
        return number

    def latitude(self, key: str = "latitude", *, required: bool = True) -> float | None:
        return self.number(key, required=required, min_value=-90.0, max_value=90.0)

    def longitude(self, key: str = "longitude", *, required: bool = True) -> float | None:
        return self.number(key, required=required, min_value=-180.0, max_value=180.0)

    def uuid(self, key: str, *, required: bool = False, default: uuid.UUID | None = None) -> uuid.UUID | None:
        value = self._raw(key)
        if value is None or value == "":
            if required:
                self._error(key, "This field is required.")
            return default
        try:
            return uuid.UUID(str(value))
        except (ValueError, AttributeError, TypeError):
            self._error(key, "Must be a valid UUID.")
            return default

    def enum(self, key: str, enum_cls: Type, *, required: bool = False, default: str | None = None) -> str | None:
        choices = [member.value for member in enum_cls]
        value = self._raw(key)
        if value is None or value == "":
            if required:
                self._error(key, "This field is required.")
            return default
        if value not in choices:
            self._error(key, f"Must be one of: {', '.join(choices)}.")
            return default
        return value

    def list_of(self, key: str, *, item_type: Type = str, required: bool = False,
                default: list | None = None, max_items: int = 100) -> list | None:
        value = self._raw(key)
        if value is None:
            if required:
                self._error(key, "This field is required.")
            return default
        if not isinstance(value, list):
            self._error(key, "Must be a list.")
            return default
        if len(value) > max_items:
            self._error(key, f"Must contain at most {max_items} items.")
        try:
            return [item_type(item) for item in value]
        except (TypeError, ValueError):
            self._error(key, "Contains an invalid item.")
            return default

    def dict_field(self, key: str, *, required: bool = False, default: dict | None = None) -> dict | None:
        value = self._raw(key)
        if value is None:
            if required:
                self._error(key, "This field is required.")
            return default
        if not isinstance(value, dict):
            self._error(key, "Must be an object.")
            return default
        return value

    # -- final check --------------------------------------------------------
    def validate(self) -> None:
        if self.errors:
            raise ValidationError("One or more fields are invalid.", details=self.errors)


def coerce_uuid(value, field: str = "id") -> uuid.UUID:
    """Convert a UUID or UUID string to `uuid.UUID`; raise ValidationError otherwise."""
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        raise ValidationError(
            f"{field} must be a valid UUID.", details=[{"field": field, "message": "Must be a valid UUID."}]
        )


def parse_pagination(args, default_size: int = 20, max_size: int = 100) -> tuple[int, int]:
    """Read `page` and `per_page` from request args with safe bounds."""
    try:
        page = int(args.get("page", 1))
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = int(args.get("per_page", default_size))
    except (TypeError, ValueError):
        per_page = default_size
    page = max(1, page)
    per_page = max(1, min(per_page, max_size))
    return page, per_page
