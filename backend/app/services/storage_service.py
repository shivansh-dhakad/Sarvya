"""Image evidence storage.

Production uses Supabase Storage (`report-images` bucket). During local
development the file is written under `backend/uploads` and served by the
backend. The returned metadata is stored in `report_images` / `repair_evidence`.
"""
from __future__ import annotations

import hashlib
import hmac
import io
import logging
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

import requests
from flask import current_app
from werkzeug.utils import secure_filename

from app.utils.errors import ExternalServiceError, ValidationError
from app.utils.supabase_compat import supabase_headers

logger = logging.getLogger("pavexa.storage")

_SIGNATURES = (
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
)


def _sniff(data: bytes) -> tuple[str, str] | None:
    for signature, mime, ext in _SIGNATURES:
        if data.startswith(signature):
            return mime, ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


def _supabase_secret_key(config) -> str:
    """Resolve the server-side Supabase key (new secret key or legacy service_role)."""
    return (
        config.get("SUPABASE_SECRET_KEY")
        or config.get("SUPABASE_SERVICE_ROLE_KEY")
        or ""
    ).strip()


def _uses_supabase() -> bool:
    config = current_app.config
    return bool(config.get("SUPABASE_URL") and _supabase_secret_key(config))


def upload_image(file_storage, *, folder: str) -> dict:
    """Validate and store one uploaded image. Returns metadata for the DB row."""
    config = current_app.config
    if file_storage is None or not getattr(file_storage, "filename", None):
        raise ValidationError("An image file is required.", details=[{"field": "file", "message": "No file provided."}])

    filename = secure_filename(file_storage.filename) or "image"
    data = file_storage.read()
    if not data:
        raise ValidationError("The uploaded file is empty.")
    if len(data) > config["MAX_CONTENT_LENGTH"]:
        limit_mb = config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
        raise ValidationError(f"The image must be smaller than {limit_mb} MB.")

    sniffed = _sniff(data)
    if sniffed is None:
        raise ValidationError("Only JPEG, PNG and WebP images are accepted.")
    mime, ext = sniffed
    if mime not in config["ALLOWED_IMAGE_MIMES"]:
        raise ValidationError("Only JPEG, PNG and WebP images are accepted.")

    storage_path = f"{folder}/{uuid.uuid4().hex}{ext}"
    metadata = {
        "storage_path": storage_path,
        "original_filename": filename[:255],
        "mime_type": mime,
        "size_bytes": len(data),
        "checksum_sha256": hashlib.sha256(data).hexdigest(),
        "width": None,
        "height": None,
    }
    try:  # best-effort pixel size for the DB row; never blocks an upload
        from PIL import Image

        with Image.open(io.BytesIO(data)) as image:
            metadata["width"], metadata["height"] = image.size
    except Exception:  # noqa: BLE001 - optional metadata only
        pass

    if _uses_supabase():
        _upload_supabase(storage_path, data, mime, config)
        metadata["storage_provider"] = "supabase"
        return metadata

    base = Path(config["UPLOAD_FOLDER"])
    target = base / storage_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    metadata["storage_provider"] = "local"
    return metadata


def _upload_supabase(storage_path: str, data: bytes, mime: str, config) -> None:
    url = f"{config['SUPABASE_URL']}/storage/v1/object/{config['SUPABASE_STORAGE_BUCKET']}/{storage_path}"
    headers = supabase_headers(
        _supabase_secret_key(config),
        content_type=mime,
        extra={"x-upsert": "false"},
    )
    try:
        response = requests.post(url, headers=headers, data=data, timeout=30)
    except requests.RequestException as exc:
        logger.error("Supabase Storage upload failed: %s", exc)
        raise ExternalServiceError("Image storage is unavailable. Please try again.", status_code=503)
    if response.status_code not in (200, 201):
        logger.error("Supabase Storage upload rejected (%s): %s", response.status_code, response.text[:300])
        raise ExternalServiceError("The image could not be stored. Please try again.", status_code=502)


def read_image_bytes(storage_provider: str, storage_path: str) -> bytes:
    """Read a stored image back (used by the inference worker)."""
    config = current_app.config
    if storage_provider == "supabase" and _uses_supabase():
        url = f"{config['SUPABASE_URL']}/storage/v1/object/{config['SUPABASE_STORAGE_BUCKET']}/{storage_path}"
        headers = supabase_headers(_supabase_secret_key(config))
        try:
            response = requests.get(url, headers=headers, timeout=30)
        except requests.RequestException as exc:
            logger.error("Supabase Storage download failed: %s", exc)
            raise ExternalServiceError("Image storage is unavailable. Please try again.", status_code=503) from exc
        if response.status_code != 200:
            logger.error("Supabase Storage download rejected (%s) for %s", response.status_code, storage_path)
            raise ExternalServiceError("The stored image could not be read.", status_code=502)
        return response.content

    base = Path(config["UPLOAD_FOLDER"]).resolve()
    target = (base / storage_path).resolve()
    if base not in target.parents:
        raise ValidationError("Invalid storage path.")
    try:
        return target.read_bytes()
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"Stored image not found: {storage_path}") from exc


def save_derived_image(data: bytes, *, folder: str, ext: str = ".jpg", mime_type: str = "image/jpeg") -> dict:
    """Store a generated image (annotated preview) next to the user uploads."""
    config = current_app.config
    storage_path = f"{folder}/{uuid.uuid4().hex}{ext}"
    if _uses_supabase():
        _upload_supabase(storage_path, data, mime_type, config)
        provider = "supabase"
    else:
        target = Path(config["UPLOAD_FOLDER"]) / storage_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        provider = "local"
    return {"storage_provider": provider, "storage_path": storage_path, "size_bytes": len(data), "mime_type": mime_type}


def delete_stored_file(storage_provider: str, storage_path: str) -> None:
    """Best-effort cleanup of a local file after a rolled-back transaction."""
    if storage_provider != "local":
        return
    try:
        base = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
        target = (base / storage_path).resolve()
        if base in target.parents and target.is_file():
            target.unlink()
    except OSError:
        logger.warning("Could not remove stored file %s", storage_path)


def save_redacted_image(raw_bytes: bytes, *, folder: str, mime_type: str = "image/jpeg") -> tuple[dict, dict]:
    """Run privacy redaction on `raw_bytes` and store the redacted copy (never modifies original)."""
    from app.services import privacy_service

    config = current_app.config
    redacted_bytes, summary = privacy_service.redact_image_bytes(
        raw_bytes,
        jpeg_quality=config.get("PRIVACY_REDACTION_JPEG_QUALITY", 86),
        face_model_path=config.get("PRIVACY_FACE_MODEL_PATH") or None,
        face_cascade_path=config.get("PRIVACY_FACE_CASCADE_PATH") or None,
        plate_cascade_path=config.get("PRIVACY_PLATE_CASCADE_PATH") or None,
        enabled=bool(config.get("PRIVACY_REDACTION_ENABLED", True)),
    )
    stored = save_derived_image(redacted_bytes, folder=f"{folder}/redacted", ext=".jpg", mime_type=mime_type)
    return stored, summary


def sign_local_path(storage_path: str, *, ttl_seconds: int | None = None) -> tuple[int, str]:
    """Return `(exp, sig)` HMAC-SHA256 signature for a local stored file path.

    Expiry is rounded up to a 5-minute bucket so repeated requests within the
    same window produce identical URLs (better browser caching & stability).
    """
    config = current_app.config
    ttl = int(ttl_seconds if ttl_seconds is not None else config.get("LOCAL_SIGNED_URL_TTL", 3600))
    now = int(time.time())
    bucket = 300
    exp = ((now // bucket) + 1) * bucket + max(bucket, ttl)
    secret = str(config["SECRET_KEY"]).encode("utf-8")
    message = f"{storage_path}:{exp}".encode("utf-8")
    sig = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return exp, sig


def verify_local_signature(storage_path: str, exp_raw: str | None, sig: str | None) -> bool:
    """Validate an expiring HMAC signature for a local file path."""
    if not exp_raw or not sig:
        return False
    try:
        exp = int(exp_raw)
    except (TypeError, ValueError):
        return False
    if exp < int(time.time()):
        return False
    secret = str(current_app.config["SECRET_KEY"]).encode("utf-8")
    message = f"{storage_path}:{exp}".encode("utf-8")
    expected = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)


def can_user_access_file(user, file_path: str) -> bool:
    """Check whether a signed-in user may read a stored local file by bearer token.

    Signed URLs remain capability links. Bearer access must enforce the same rules:
    citizens can read only their own redacted evidence/previews; authority users can
    read only files belonging to their own jurisdiction; raw originals require a
    signed URL for citizens. Admins can read all evidence.
    """
    from sqlalchemy import or_, select

    from app.extensions import db
    from app.models import DamageTicket, InferencePrediction, RepairEvidence, Report, ReportImage
    from app.utils.security import role_value

    role = role_value(user.role)
    if role == "admin":
        return True

    # Report images: original and redacted copies.
    image_row = db.session.execute(
        select(Report.reporter_id, Report.jurisdiction_id, ReportImage.storage_path, ReportImage.redacted_storage_path)
        .join(ReportImage, ReportImage.report_id == Report.id)
        .where(
            or_(ReportImage.storage_path == file_path, ReportImage.redacted_storage_path == file_path),
            Report.deleted_at.is_(None),
        )
    ).first()
    if image_row is not None:
        if role == "authority":
            return user.jurisdiction_id is not None and image_row.jurisdiction_id == user.jurisdiction_id
        if role == "citizen":
            is_derived = image_row.redacted_storage_path == file_path or "/redacted/" in file_path or "/previews/" in file_path
            return image_row.reporter_id == user.id and is_derived
        return False

    # Annotated previews (derived, not raw evidence).
    preview_row = db.session.execute(
        select(Report.reporter_id, Report.jurisdiction_id)
        .join(InferencePrediction, InferencePrediction.report_id == Report.id)
        .where(InferencePrediction.annotated_preview_path == file_path, Report.deleted_at.is_(None))
    ).first()
    if preview_row is not None:
        if role == "authority":
            return user.jurisdiction_id is not None and preview_row.jurisdiction_id == user.jurisdiction_id
        if role == "citizen":
            return preview_row.reporter_id == user.id
        return False

    # After-repair and inspection evidence.
    evidence_row = db.session.execute(
        select(RepairEvidence.ticket_id)
        .where(RepairEvidence.storage_path == file_path, RepairEvidence.deleted_at.is_(None))
    ).first()
    if evidence_row is not None:
        if role != "authority":
            return False
        ticket = db.session.get(DamageTicket, evidence_row.ticket_id)
        return bool(
            ticket is not None
            and ticket.deleted_at is None
            and user.jurisdiction_id is not None
            and ticket.jurisdiction_id == user.jurisdiction_id
        )

    return False


def get_image_url(storage_provider: str, storage_path: str, *, ttl_seconds: int | None = None) -> str | None:
    """Return a short-lived signed URL for a stored image (HMAC on local disk, signed URL on Supabase)."""
    config = current_app.config
    if storage_provider == "local" or not _uses_supabase():
        exp, sig = sign_local_path(storage_path, ttl_seconds=ttl_seconds)
        query = urlencode({"exp": exp, "sig": sig})
        return f"{config['API_PREFIX']}/files/{storage_path}?{query}"

    bucket = config["SUPABASE_STORAGE_BUCKET"]
    url = f"{config['SUPABASE_URL']}/storage/v1/object/sign/{bucket}/{storage_path}"
    headers = supabase_headers(_supabase_secret_key(config), content_type="application/json")
    try:
        response = requests.post(url, headers=headers, json={"expiresIn": config["SUPABASE_STORAGE_SIGNED_URL_TTL"]}, timeout=15)
        if response.status_code != 200:
            logger.warning("Supabase signed URL failed (%s) for %s", response.status_code, storage_path)
            return None
        signed = response.json().get("signedURL") or response.json().get("signedUrl")
        if not signed:
            return None
        if signed.startswith("http"):
            return signed
        return f"{config['SUPABASE_URL']}/storage/v1/{signed.lstrip('/')}"
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Supabase signed URL error for %s: %s", storage_path, exc)
        return None
