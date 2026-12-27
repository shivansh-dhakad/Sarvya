"""Serve locally stored uploads (development fallback when Supabase Storage is not configured)."""
from __future__ import annotations

from flask import Blueprint, current_app, send_from_directory

bp = Blueprint("files", __name__)


@bp.get("/files/<path:file_path>")
def serve_file(file_path: str):
    # send_from_directory rejects path traversal outside the upload folder.
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], file_path)
