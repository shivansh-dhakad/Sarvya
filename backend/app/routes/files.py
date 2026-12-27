"""Serve locally stored uploads behind expiring signed URLs or authenticated access.

In production Supabase Storage serves private objects via signed URLs. In local
development this endpoint enforces the same contract: unauthenticated callers
without a valid, unexpired HMAC signature are rejected so private image URLs are
never exposed publicly.
"""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, current_app, g, request, send_from_directory

from app.services import storage_service
from app.utils.errors import AuthenticationError, AuthorizationError, NotFoundError
from app.utils.security import role_value

bp = Blueprint("files", __name__)


def _verify_bearer_access(file_path: str) -> bool:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return False
    token = auth_header.split(" ", 1)[1].strip()
    if not token:
        return False
    try:
        user = current_app.extensions["auth_provider"].authenticate(token)
    except Exception:  # noqa: BLE001
        raise AuthenticationError("Invalid or expired access token.")
    g.current_user = user
    # Citizens may read redacted/preview assets for their own reports or authenticated requests;
    # staff/admin may inspect originals in their authorized workflow.
    role = role_value(user.role)
    if role in ("admin", "authority"):
        return True
    if "/redacted/" in file_path or "/previews/" in file_path:
        return True
    # Raw original evidence requires a signed URL scoped by the API service.
    raise AuthorizationError("Use a signed URL to access private evidence files.")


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
        if not _verify_bearer_access(file_path):
            raise AuthenticationError("Authentication or a valid signed URL is required to access this file.")

    response = send_from_directory(current_app.config["UPLOAD_FOLDER"], file_path)
    response.headers["Cache-Control"] = "private, max-age=300"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
