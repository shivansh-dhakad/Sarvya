"""Authentication middleware: verify the bearer token and load the current user."""
from __future__ import annotations

import uuid
from functools import wraps

from flask import current_app, g, request

from app.extensions import db
from app.models import User
from app.utils.errors import AuthenticationError


def get_bearer_token() -> str | None:
    header = request.headers.get("Authorization", "")
    if not header:
        return None
    parts = header.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def authenticate(fn):
    """Require a valid access token. Sets `g.current_user`, `g.auth_claims`, `g.access_token`."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = get_bearer_token()
        if not token:
            raise AuthenticationError("Authentication is required. Provide a valid Bearer token.")
        provider = current_app.extensions["auth_provider"]
        claims = provider.verify_access_token(token)
        try:
            user_id = uuid.UUID(str(claims.get("sub")))
        except (ValueError, TypeError):
            raise AuthenticationError("Invalid session token.")
        user = db.session.get(User, user_id)
        if user is None or user.is_deleted:
            raise AuthenticationError("The account for this session no longer exists.")
        if not user.is_active:
            raise AuthenticationError(
                "Your account has been deactivated. Contact an administrator.",
                code="account_disabled", status_code=403,
            )
        g.current_user = user
        g.auth_claims = claims
        g.access_token = token
        return fn(*args, **kwargs)

    return wrapper
