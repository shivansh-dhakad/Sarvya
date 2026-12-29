"""Serve locally stored uploads behind expiring signed URLs or authenticated access.

In production Supabase Storage serves private objects via signed URLs. In local
development this endpoint enforces the same contract: unauthenticated callers
without a valid, unexpired HMAC signature are rejected, and bearer-token access
checks file ownership and jurisdiction before returning private evidence.
"""
from __future__ import annotations

import uuid
from pathlib import Path

from flask import Blueprint, current_app, g, request, send_from_directory

from app.extensions import db
from app.models import User
from app.services import storage_service
from app.utils.errors import AuthenticationError, AuthorizationError, NotFoundError
from app.utils.security import role_value

bp = Blueprint("files", __name__)


def _verify_bearer_access(file_path: str) -> None:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise AuthenticationError("Authentication or a valid signed URL is required to access this file.")
    token = auth_header.split(" ", 1)[1].strip()
    if not token:
        raise AuthenticationError("Authentication or a valid signed URL is required to access this file.")
    provider = current_app.extensions["auth_provider"]
    try:
        claims = provider.verify_access_token(token)
    except Exception:  # noqa: BLE001 - provider raises AuthenticationError for bad tokens
        raise AuthenticationError("Invalid or expired access token.")
    try:
        user_id = uuid.UUID(str(claims.get("sub")))
    except (ValueError, TypeError):
        raise AuthenticationError("Invalid session token.")
    user = db.session.get(User, user_id)
    if user is None or user.is_deleted or not user.is_active:
        raise AuthenticationError("Invalid or expired access token.")
    g.current_user = user
    if not storage_service.can_user_access_file(user, file_path):
        # Do not reveal whether an inaccessible file exists.
        raise AuthorizationError("You do not have permission to access this file.", code="file_access_denied")


@bp.get("/files/<path:file_path>")
def serve_file(file_path: str):
    base = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    target = (base / file_path).resolve()
    if base not in target.parents:
        raise NotFoundError("File not found.")

    exp = request.args.get("exp")
    sig = request.args.get("sig")
    if exp is not None or sig is not None:
        if not storage_service.verify_local_signature(file_path, exp, sig):
            raise AuthorizationError("This media link is invalid or has expired.", code="invalid_media_signature")
    else:
        _verify_bearer_access(file_path)

    response = send_from_directory(current_app.config["UPLOAD_FOLDER"], file_path)
    response.headers["Cache-Control"] = "private, max-age=300"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
