"""Citizen report endpoints, including Phase 2 inspection endpoints."""
from __future__ import annotations

from flask import Blueprint, current_app, g, request

from app.middleware.auth import authenticate
from app.middleware.rate_limit import rate_limit
from app.middleware.rbac import require_roles, require_roles_or_permission
from app.services import inference_service, report_service
from app.services.inference import jobs as inference_jobs
from app.utils.errors import ValidationError
from app.utils.http import json_body
from app.utils.responses import created_response, paginated_response, success_response
from app.utils.validators import parse_pagination

bp = Blueprint("reports", __name__)

_IMAGE_FIELDS = ("images", "image", "files", "file")


def _idempotency_header() -> str | None:
    key = request.headers.get("Idempotency-Key") or request.headers.get("X-Idempotency-Key")
    if key is None:
        return None
    key = key.strip()
    if not key:
        return None
    if len(key) > 64:
        raise ValidationError(
            "Idempotency-Key must be at most 64 characters.",
            details=[{"field": "Idempotency-Key", "message": "Must be at most 64 characters."}],
        )
    return key


@bp.post("")
@authenticate
@require_roles("citizen")
@rate_limit("report_submit", max_requests=30)
def create_report():
    """Submit a report. Accepts JSON or multipart/form-data (with `images` files).

    Images are stored and analysed asynchronously: the response returns immediately with
    `processing_status = "queued"` and the report id. Support both `Idempotency-Key`
    header and `client_uuid` field; a repeated key returns the existing report.
    """
    header_key = _idempotency_header()
    image_files = []
    if (request.mimetype or "").startswith("multipart/form-data"):
        payload = request.form.to_dict(flat=True)
        for field_name in _IMAGE_FIELDS:
            image_files.extend(request.files.getlist(field_name))
    else:
        payload = json_body()

    body_key = payload.get("client_uuid")
    if isinstance(body_key, str):
        body_key = body_key.strip() or None
    if header_key and body_key and header_key != body_key:
        raise ValidationError(
            "The Idempotency-Key header and client_uuid field must match.",
            details=[{"field": "Idempotency-Key", "message": "Does not match client_uuid."}],
        )
    key = header_key or body_key
    if key is not None:
        if len(str(key)) > 64:
            raise ValidationError(
                "The idempotency key must be at most 64 characters.",
                details=[{"field": "client_uuid", "message": "Must be at most 64 characters."}],
            )
        payload["client_uuid"] = key

    report = report_service.create_report(g.current_user, payload, image_files=image_files)
    if report.images:
        # Before this point the job rows are durable PENDING outbox records. Dispatch is
        # best-effort: when Redis is down the relay/worker picks the jobs up later.
        inference_jobs.safe_dispatch_pending_jobs()
    return created_response(report_service.serialize_report(report), message="Report submitted.")


@bp.get("")
@authenticate
@require_roles_or_permission("reports.read", "citizen", "authority")
def list_reports():
    page, per_page = parse_pagination(
        request.args, current_app.config["DEFAULT_PAGE_SIZE"], current_app.config["MAX_PAGE_SIZE"]
    )
    items, total = report_service.list_reports(
        g.current_user,
        status=request.args.get("status") or None,
        damage_type=request.args.get("damage_type") or None,
        jurisdiction_id=request.args.get("jurisdiction_id") or None,
        search=request.args.get("search") or None,
        page=page,
        per_page=per_page,
    )
    return paginated_response(
        [report_service.serialize_report(report, hide_private_paths=g.current_user.role.value == "citizen") for report in items],
        page=page, per_page=per_page, total=total,
    )


@bp.get("/<uuid:report_id>")
@authenticate
@require_roles_or_permission("reports.read", "citizen", "authority")
def get_report(report_id):
    report = report_service.get_report(g.current_user, report_id)
    return success_response(report_service.serialize_report(report))


@bp.get("/<uuid:report_id>/status")
@authenticate
@require_roles_or_permission("reports.read", "citizen", "authority")
def report_status(report_id):
    """Processing status for polling: report state, job states and manual-review flag."""
    return success_response(inference_service.get_report_status(g.current_user, report_id))


@bp.get("/<uuid:report_id>/predictions")
@authenticate
@require_roles_or_permission("reports.read", "citizen", "authority")
def report_predictions(report_id):
    """Structured prediction result for a report (empty boxes until analysis completes)."""
    return success_response(inference_service.get_report_predictions(g.current_user, report_id))


@bp.post("/<uuid:report_id>/manual-review")
@authenticate
@require_roles("citizen")
def report_manual_review(report_id):
    """Citizen asks for a manual review of their own report."""
    data = inference_service.request_manual_review(g.current_user, report_id, request.get_json(silent=True) or {})
    return success_response(data, message=data.get("message", "Manual review requested."))


@bp.post("/<uuid:report_id>/images")
@authenticate
@require_roles("citizen")
def add_report_image(report_id):
    file_storage = request.files.get("file")
    report = report_service.add_image(
        g.current_user,
        report_id,
        file_storage,
        image_role=request.form.get("image_role"),
        captured_at=request.form.get("captured_at"),
    )
    inference_jobs.safe_dispatch_pending_jobs()
    return created_response(report_service.serialize_report(report), message="Image added to report.")


@bp.patch("/<uuid:report_id>/status")
@authenticate
@require_roles_or_permission("reports.read", "authority")
def review_report(report_id):
    report = report_service.review_report(g.current_user, report_id, json_body())
    return success_response(report_service.serialize_report(report), message="Report status updated.")


@bp.post("/<uuid:report_id>/withdraw")
@authenticate
@require_roles("citizen")
def withdraw_report(report_id):
    report = report_service.withdraw_report(g.current_user, report_id)
    return success_response(report_service.serialize_report(report), message="Report withdrawn.")


@bp.delete("/<uuid:report_id>")
@authenticate
@require_roles("citizen")
def delete_report(report_id):
    report_service.delete_report(g.current_user, report_id)
    return success_response({"id": str(report_id), "deleted": True}, message="Report deleted.")
