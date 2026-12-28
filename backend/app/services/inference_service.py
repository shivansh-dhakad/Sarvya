"""API-facing operations for Phase 2: report status, predictions and manual review.

Access control reuses `report_service.get_report`, so citizens see only their own
reports, authority users only their jurisdiction and administrators everything.
Model output is informational only: it never changes the citizen's severity claim, the
report status or ticket priority/severity.
"""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from app.extensions import db
from app.models import (
    InferenceJob,
    InferencePrediction,
    NotificationType,
    PredictionDecision,
    PredictionStatus,
    Report,
    ReportStatus,
    User,
    UserRole,
    utcnow,
)
from app.services import audit_service, notification_service, storage_service
from app.services import report_service
from app.services.inference.config import damage_label, get_inference_settings
from app.services.inference.predictions import (
    DAMAGE_MESSAGE,
    FAILED_MESSAGE,
    MANUAL_REVIEW_MESSAGE,
    NO_DAMAGE_MESSAGE,
)
from app.utils.errors import AuthorizationError, ConflictError
from app.utils.serializers import iso
from app.utils.validators import Validator


def _manual_review_payload(report: Report) -> dict:
    return {
        "requested": report.manual_review_requested_at is not None,
        "requested_at": iso(report.manual_review_requested_at),
        "reason": report.manual_review_reason,
        "requested_by": str(report.manual_review_requested_by) if report.manual_review_requested_by else None,
    }


def _default_ensemble_metadata() -> dict:
    """Static ensemble description used before any prediction exists (from settings only)."""
    settings = get_inference_settings()
    return {
        "preset": "final",
        "strategy": "two-model YOLO26s ensemble with Weighted Box Fusion",
        "main": {
            "role": "main",
            "weights_file": Path(settings.main_weights).name,
            "imgsz": settings.main_imgsz,
            "tta": settings.main_tta,
            "nms_iou": settings.nms_iou,
            "raw_conf": settings.raw_conf,
            "max_det": settings.max_detections,
        },
        "secondary": {
            "role": "secondary",
            "weights_file": Path(settings.secondary_weights).name,
            "imgsz": settings.secondary_imgsz,
            "tta": False,
            "nms_iou": settings.nms_iou,
            "raw_conf": settings.raw_conf,
            "max_det": settings.max_detections,
        },
        "fusion": {
            "method": "weighted_box_fusion",
            "iou_threshold": settings.wbf_iou,
            "model_weights": list(settings.wbf_weights),
            "max_detections": settings.max_detections,
            "score_rule": "mean(member scores) x (members / models)",
        },
        "class_mapping": {str(index): code for index, code in enumerate(settings.class_codes)},
        "class_labels": {code: damage_label(code) for code in settings.class_codes},
        "confidence_threshold": settings.confidence_threshold,
        "raw_confidence_floor": settings.raw_conf,
    }


def _default_model_versions() -> dict:
    settings = get_inference_settings()
    return {
        "main": f"{Path(settings.main_weights).name}@imgsz{settings.main_imgsz}{'+tta' if settings.main_tta else ''}",
        "secondary": f"{Path(settings.secondary_weights).name}@imgsz{settings.secondary_imgsz}",
    }


def _ordered(report: Report):
    images = sorted(report.images, key=lambda item: (not item.is_primary, item.created_at))
    order = {image.id: index for index, image in enumerate(images)}
    predictions = list(db.session.scalars(select(InferencePrediction).where(InferencePrediction.report_id == report.id)).all())
    predictions.sort(key=lambda item: (order.get(item.report_image_id, 10_000), item.created_at))
    jobs = list(db.session.scalars(select(InferenceJob).where(InferenceJob.report_id == report.id)).all())
    jobs.sort(key=lambda item: (order.get(item.report_image_id, 10_000), item.created_at))
    return images, jobs, predictions


def get_report_status(user, report_id) -> dict:
    """Lightweight polling payload for `GET /reports/{id}/status`."""
    report = report_service.get_report(user, report_id)
    images, jobs, predictions = _ordered(report)
    return {
        "report_id": str(report.id),
        "reference_code": report.reference_code,
        "processing_status": report.processing_status.value if report.processing_status else None,
        "requires_manual_review": bool(report.requires_manual_review),
        "manual_review": _manual_review_payload(report),
        "images_total": len(images),
        "images_processed": len([job for job in jobs if job.status.value in ("succeeded", "failed")]),
        "jobs": [job.to_dict() for job in jobs],
        "predictions_count": len(predictions),
        "updated_at": iso(report.updated_at),
    }


def get_report_predictions(user, report_id) -> dict:
    """Structured prediction payload for `GET /reports/{id}/predictions`."""
    report = report_service.get_report(user, report_id)
    images, jobs, predictions = _ordered(report)

    completed = [item for item in predictions if item.status == PredictionStatus.COMPLETED]
    failed = [item for item in predictions if item.status == PredictionStatus.FAILED]

    boxes: list[dict] = []
    class_labels: list[str] = []
    confidence_scores: list[float] = []
    categories: set[str] = set()
    quality_warnings: list[dict] = []
    previews: list[dict] = []
    for prediction in completed:
        boxes.extend(prediction.bounding_boxes or [])
        class_labels.extend(prediction.class_labels or [])
        confidence_scores.extend(prediction.confidence_scores or [])
        categories.update(prediction.damage_categories or [])
        for warning in prediction.image_quality_warnings or []:
            quality_warnings.append({**warning, "image_id": str(prediction.report_image_id)})
        if prediction.annotated_preview_path:
            previews.append(
                {
                    "image_id": str(prediction.report_image_id),
                    "url": storage_service.get_image_url(
                        prediction.annotated_preview_provider or "local", prediction.annotated_preview_path
                    ),
                }
            )

    decision = None
    decision_message = None
    detected_damage = None
    if completed:
        detected_damage = any(bool(item.detected_damage) for item in completed)
        manual = next((item for item in completed if item.decision == PredictionDecision.MANUAL_REVIEW), None)
        if manual is not None:
            decision = PredictionDecision.MANUAL_REVIEW
            decision_message = manual.decision_message or MANUAL_REVIEW_MESSAGE
        elif detected_damage:
            decision = PredictionDecision.DAMAGE_DETECTED
            decision_message = DAMAGE_MESSAGE
        else:
            decision = PredictionDecision.NO_DAMAGE_DETECTED
            decision_message = NO_DAMAGE_MESSAGE
    elif failed:
        decision = PredictionDecision.FAILED
        decision_message = FAILED_MESSAGE
    elif images:
        decision_message = "Your image is waiting for analysis."
    else:
        decision_message = "Add a photo to run the image analysis."

    detected_type = None
    if boxes:
        detected_type = max(boxes, key=lambda box: box.get("confidence", 0.0)).get("class_code")

    durations = [float(item.inference_duration_ms) for item in completed if item.inference_duration_ms is not None]
    if durations:
        inference_duration = {
            "milliseconds": round(sum(durations), 2),
            "seconds": round(sum(durations) / 1000.0, 3),
            "per_image": [
                {"image_id": str(item.report_image_id), "milliseconds": item.inference_duration_ms}
                for item in completed
            ],
        }
    else:
        inference_duration = None

    images_payload: list[dict] = []
    for image in images:
        prediction = next((item for item in predictions if item.report_image_id == image.id), None)
        job = next((item for item in jobs if item.report_image_id == image.id), None)
        item = {
            "image_id": str(image.id),
            "image_role": image.image_role or "context",
            "redaction_status": image.redaction_status or "pending",
            "url": (
                storage_service.get_image_url(image.redacted_storage_provider, image.redacted_storage_path)
                if image.redacted_storage_provider and image.redacted_storage_path
                else storage_service.get_image_url(image.storage_provider, image.storage_path)
            ),
            "is_primary": bool(image.is_primary),
            "job_status": job.status.value if job else None,
            "job_attempts": job.attempts if job else 0,
            "prediction": None,
        }
        if prediction is not None:
            payload = prediction.to_dict()
            payload["annotated_preview_url"] = (
                storage_service.get_image_url(
                    prediction.annotated_preview_provider or "local", prediction.annotated_preview_path
                )
                if prediction.annotated_preview_path
                else None
            )
            item["prediction"] = payload
        images_payload.append(item)

    ensemble_metadata = completed[0].ensemble_metadata if completed and completed[0].ensemble_metadata else _default_ensemble_metadata()
    model_versions = completed[0].model_versions if completed and completed[0].model_versions else _default_model_versions()
    requires_manual_review = bool(report.requires_manual_review) or any(bool(item.requires_manual_review) for item in predictions)

    return {
        "report_id": str(report.id),
        "reference_code": report.reference_code,
        "processing_status": report.processing_status.value if report.processing_status else None,
        "decision": decision.value if decision else None,
        "decision_message": decision_message,
        "detected_damage": detected_damage,
        "detected_damage_type": detected_type,
        "damage_categories": sorted(categories),
        "bounding_boxes": boxes,
        "class_labels": class_labels,
        "confidence_scores": confidence_scores,
        "ensemble_metadata": ensemble_metadata,
        "model_versions": model_versions,
        "inference_duration": inference_duration,
        "image_quality_warnings": quality_warnings,
        "requires_manual_review": requires_manual_review,
        "manual_review": _manual_review_payload(report),
        "annotated_preview_url": previews[0]["url"] if previews else None,
        "annotated_previews": previews,
        "images": images_payload,
        "jobs": [job.to_dict() for job in jobs],
        "updated_at": iso(report.updated_at),
    }


def request_manual_review(user, report_id, payload: dict | None = None) -> dict:
    """Citizen asks for a human review of their own report (for example after 'no damage')."""
    validator = Validator(payload or {})
    reason = validator.string("reason", max_len=500)
    validator.validate()

    report = report_service.get_report(user, report_id)
    if report.reporter_id != user.id:
        raise AuthorizationError("Only the reporter can request a manual review for this report.")
    if report.status not in (ReportStatus.SUBMITTED, ReportStatus.UNDER_REVIEW, ReportStatus.LINKED_TO_TICKET):
        raise ConflictError("A manual review can only be requested while the report is open for review.")

    already = report.manual_review_requested_at is not None
    if not already:
        report.manual_review_requested_at = utcnow()
        report.manual_review_reason = reason
        report.manual_review_requested_by = user.id
        report.requires_manual_review = True
        audit_service.log(
            "report.manual_review_requested",
            entity_type="report",
            entity_id=str(report.id),
            details={"reason": reason},
        )
        if report.jurisdiction_id is not None:
            officers = db.session.scalars(
                select(User).where(
                    User.jurisdiction_id == report.jurisdiction_id,
                    User.role == UserRole.AUTHORITY,
                    User.is_active.is_(True),
                    User.deleted_at.is_(None),
                )
            ).all()
            for officer in officers:
                notification_service.notify(
                    officer.id,
                    title=f"Manual review requested for report {report.reference_code}",
                    body=reason or "The citizen asked for a manual review of this report.",
                    type=NotificationType.REPORT_UPDATE,
                    event_type="manual_review_requested",
                    entity_type="report",
                    entity_id=str(report.id),
                )
        notification_service.notify(
            user.id,
            title=f"Manual review requested for {report.reference_code}",
            body="An authority will review your report.",
            type=NotificationType.REPORT_UPDATE,
            event_type="manual_review_requested",
            entity_type="report",
            entity_id=str(report.id),
        )
        db.session.commit()

    return {
        "report_id": str(report.id),
        "reference_code": report.reference_code,
        "processing_status": report.processing_status.value if report.processing_status else None,
        "requires_manual_review": True,
        "manual_review": _manual_review_payload(report),
        "already_requested": already,
        "message": "Manual review requested." if not already else "Manual review was already requested.",
    }
