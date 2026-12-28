"""Citizen report service: submission, evidence, tracking and review."""
from __future__ import annotations

import json
import secrets
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    DamageType,
    Jurisdiction,
    NotificationType,
    PredictionStatus,
    Report,
    ReportImage,
    ReportProcessingStatus,
    ReportStatus,
    RoadSegment,
    SeverityLevel,
    TicketReport,
    utcnow,
)
from app.services import audit_service, notification_service, storage_service
from app.services.inference import jobs as inference_jobs
from app.utils.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError
from app.utils.geo import make_point
from app.utils.security import role_value
from app.utils.validators import Validator, coerce_uuid

MAX_IMAGES_PER_REPORT = 5
REVIEWABLE_STATUSES = (ReportStatus.SUBMITTED, ReportStatus.UNDER_REVIEW)
AUTHORITY_STATUS_CHOICES = (ReportStatus.UNDER_REVIEW, ReportStatus.REJECTED, ReportStatus.RESOLVED)


def _generate_reference_code() -> str:
    for _ in range(10):
        code = f"RPT-{secrets.token_hex(3).upper()}"
        if db.session.scalar(select(Report.id).where(Report.reference_code == code)) is None:
            return code
    raise RuntimeError("Could not generate a unique report reference code.")


def _base_query():
    return (
        select(Report)
        .options(
            selectinload(Report.images),
            selectinload(Report.predictions),
            selectinload(Report.reporter),
            selectinload(Report.jurisdiction),
            selectinload(Report.road_segment),
            selectinload(Report.ticket_link).selectinload(TicketReport.ticket),
        )
        .where(Report.deleted_at.is_(None))
    )


def _parse_iso_datetime(raw: str | None) -> datetime | None:
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed
    except ValueError:
        return None


def _parse_image_roles(raw) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        items = raw
    elif isinstance(raw, str):
        try:
            loaded = json.loads(raw)
            items = loaded if isinstance(loaded, list) else [raw]
        except ValueError:
            items = [part.strip() for part in raw.split(",") if part.strip()]
    else:
        return []
    return [role if role in ("context", "detail") else "context" for role in items]


def _serialize_report_image(image: ReportImage, *, hide_private_paths: bool = False) -> dict:
    item = image.to_dict(hide_private_paths=hide_private_paths)
    redacted_url = (
        storage_service.get_image_url(image.redacted_storage_provider, image.redacted_storage_path)
        if image.redacted_storage_provider and image.redacted_storage_path
        else None
    )
    original_url = storage_service.get_image_url(image.storage_provider, image.storage_path)
    item["redacted_url"] = redacted_url or original_url
    item["thumbnail_url"] = redacted_url or original_url
    item["url"] = redacted_url if (hide_private_paths and redacted_url) else original_url
    return item


def serialize_report(report: Report, *, hide_private_paths: bool = False) -> dict:
    data = report.to_dict()
    images = [
        _serialize_report_image(image, hide_private_paths=hide_private_paths)
        for image in sorted(report.images, key=lambda item: (not item.is_primary, item.created_at))
    ]
    data["images"] = images
    data["thumbnail_url"] = images[0]["thumbnail_url"] if images else None
    data["prediction"] = _prediction_summary(report)
    return data


def _prediction_summary(report: Report) -> dict | None:
    predictions = list(getattr(report, "predictions", []) or [])
    if not predictions:
        return None
    completed = [item for item in predictions if item.status == PredictionStatus.COMPLETED]
    primary = completed[0] if completed else predictions[0]
    preview_url = None
    if primary.annotated_preview_path:
        preview_url = storage_service.get_image_url(
            primary.annotated_preview_provider or "local", primary.annotated_preview_path
        )
    return {
        "status": primary.status.value if primary.status else None,
        "decision": primary.decision.value if primary.decision else None,
        "decision_message": primary.decision_message,
        "detected_damage": primary.detected_damage,
        "detected_damage_type": primary.detected_damage_type,
        "damage_categories": primary.damage_categories or [],
        "requires_manual_review": bool(primary.requires_manual_review),
        "annotated_preview_url": preview_url,
        "inference_duration_ms": primary.inference_duration_ms,
    }


def _assert_can_view(user, report: Report) -> None:
    role = role_value(user.role)
    if role == "admin":
        return
    if role == "authority":
        if user.jurisdiction_id is None or report.jurisdiction_id != user.jurisdiction_id:
            raise AuthorizationError("This report belongs to another jurisdiction.")
        return
    if report.reporter_id != user.id:
        raise AuthorizationError("You can only view your own reports.")


def create_report(user, payload: dict, *, image_files: list | None = None) -> Report:
    """Create a citizen report, optionally with original evidence images.

    Images are stored first. Report + images + PENDING inference job rows then commit in
    ONE transaction (transactional outbox); the route dispatches the outbox right after.
    A repeated idempotency key (`client_uuid` / `Idempotency-Key`) returns the existing
    report and creates nothing. A concurrent duplicate loses the unique-constraint race,
    rolls back and returns the winner's report.
    """
    validator = Validator(payload)
    description = validator.string("description", required=False, default="", max_len=2000) or ""
    damage_type = validator.enum("damage_type", DamageType, default=DamageType.UNKNOWN.value)
    severity_claim = validator.enum("severity_claim", SeverityLevel)
    latitude = validator.latitude(required=True)
    longitude = validator.longitude(required=True)
    address_text = validator.string("address_text", max_len=255)
    jurisdiction_id = validator.uuid("jurisdiction_id", required=True)
    road_segment_id = validator.uuid("road_segment_id")
    client_uuid = validator.string("client_uuid", max_len=64)
    gps_accuracy_m = validator.number("gps_accuracy_m", required=False, min_value=0.0, max_value=100000.0)
    location_source = validator.string("location_source", required=False, default="manual", choices=["gps", "manual"])
    captured_at_raw = validator.string("captured_at", required=False, max_len=64)
    validator.validate()

    captured_at = _parse_iso_datetime(captured_at_raw)
    # Never silently treat a manually entered location as verified.
    location_verified = location_source == "gps" and gps_accuracy_m is not None
    image_roles = _parse_image_roles(payload.get("image_roles"))

    if client_uuid:
        existing = db.session.scalar(_base_query().where(Report.client_uuid == client_uuid))
        if existing is not None:
            if existing.reporter_id != user.id:
                raise ConflictError("This request id was already used.")
            return existing

    jurisdiction = db.session.scalar(
        select(Jurisdiction).where(
            Jurisdiction.id == jurisdiction_id,
            Jurisdiction.deleted_at.is_(None),
            Jurisdiction.is_active.is_(True),
        )
    )
    if jurisdiction is None:
        raise ValidationError(
            "The selected jurisdiction does not exist or is inactive.",
            details=[{"field": "jurisdiction_id", "message": "Select a valid jurisdiction."}],
        )

    segment = None
    if road_segment_id:
        segment = db.session.scalar(
            select(RoadSegment).where(RoadSegment.id == road_segment_id, RoadSegment.deleted_at.is_(None))
        )
        if segment is None:
            raise ValidationError("The selected road segment does not exist.")
        if segment.jurisdiction_id != jurisdiction.id:
            raise ValidationError("The road segment does not belong to the selected jurisdiction.")

    files = list(image_files or [])
    if len(files) > MAX_IMAGES_PER_REPORT:
        raise ValidationError(f"A report can have at most {MAX_IMAGES_PER_REPORT} images.")

    # Store the original evidence (private) AND a separate privacy-redacted copy.
    report_id = uuid.uuid4()
    stored_metadata: list[dict] = []
    redacted_entries: list[tuple[dict | None, dict]] = []
    try:
        for file_storage in files:
            meta = storage_service.upload_image(file_storage, folder=f"reports/{report_id}")
            stored_metadata.append(meta)
            try:
                raw_bytes = storage_service.read_image_bytes(meta["storage_provider"], meta["storage_path"])
                redacted_meta, redaction_summary = storage_service.save_redacted_image(
                    raw_bytes, folder=f"reports/{report_id}"
                )
                redacted_entries.append((redacted_meta, redaction_summary))
            except Exception:  # noqa: BLE001 - redaction failure must never drop valid evidence
                redacted_entries.append((None, {"status": "failed", "faces_blurred": 0, "plates_blurred": 0}))
    except Exception:
        for metadata in stored_metadata:
            storage_service.delete_stored_file(metadata["storage_provider"], metadata["storage_path"])
        for redacted_meta, _ in redacted_entries:
            if redacted_meta:
                storage_service.delete_stored_file(redacted_meta["storage_provider"], redacted_meta["storage_path"])
        raise

    report = Report(
        id=report_id,
        reference_code=_generate_reference_code(),
        reporter_id=user.id,
        jurisdiction_id=jurisdiction.id,
        road_segment_id=segment.id if segment else None,
        description=description,
        damage_type=DamageType(damage_type),
        severity_claim=SeverityLevel(severity_claim) if severity_claim else None,
        location=make_point(latitude, longitude),
        address_text=address_text,
        gps_accuracy_m=gps_accuracy_m,
        captured_at=captured_at,
        location_source=location_source or "manual",
        location_verified=location_verified,
        status=ReportStatus.SUBMITTED,
        client_uuid=client_uuid,
    )
    try:
        db.session.add(report)
        db.session.flush()
        for index, metadata in enumerate(stored_metadata):
            redacted_meta, redaction_summary = redacted_entries[index]
            role = image_roles[index] if index < len(image_roles) else ("context" if index == 0 else "detail")
            image = ReportImage(
                report_id=report.id,
                is_primary=index == 0,
                image_role=role,
                captured_at=captured_at,
                storage_provider=metadata["storage_provider"],
                storage_path=metadata["storage_path"],
                original_filename=metadata["original_filename"],
                mime_type=metadata["mime_type"],
                size_bytes=metadata["size_bytes"],
                checksum_sha256=metadata["checksum_sha256"],
                width=metadata.get("width"),
                height=metadata.get("height"),
                redacted_storage_provider=redacted_meta["storage_provider"] if redacted_meta else None,
                redacted_storage_path=redacted_meta["storage_path"] if redacted_meta else None,
                redaction_status=redaction_summary.get("status", "pending"),
                redaction_summary=redaction_summary,
            )
            db.session.add(image)
            db.session.flush()
            inference_jobs.create_job_for_image(image)
        if stored_metadata:
            report.processing_status = ReportProcessingStatus.QUEUED
        notification_service.notify(
            user.id,
            title=f"Report {report.reference_code} received",
            body=(
                "Your report was submitted successfully. Photo analysis runs in the background — "
                "you do not need to keep the app open."
                if stored_metadata
                else "Your report was submitted successfully and is awaiting authority review."
            ),
            type=NotificationType.REPORT_UPDATE,
            event_type="report_received",
            metadata={"reference_code": report.reference_code, "images": len(stored_metadata)},
            entity_type="report",
            entity_id=str(report.id),
        )
        if not stored_metadata:
            # No photo means no model analysis, so send the report to the authorities at once.
            notification_service.notify_authorities(
                jurisdiction.id,
                title=f"New report {report.reference_code} awaiting review",
                body="A citizen submitted a road damage report without photos. Review it manually.",
                event_type="report_review",
                entity_type="report",
                entity_id=str(report.id),
                metadata={"reference_code": report.reference_code, "report_id": str(report.id)},
            )
        audit_service.log(
            "report.create", entity_type="report", entity_id=str(report.id), actor_id=user.id,
            details={
                "reference_code": report.reference_code,
                "jurisdiction_id": str(jurisdiction.id),
                "images": len(stored_metadata),
                "location_source": report.location_source,
                "location_verified": report.location_verified,
            },
        )
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        for metadata in stored_metadata:
            storage_service.delete_stored_file(metadata["storage_provider"], metadata["storage_path"])
        for redacted_meta, _ in redacted_entries:
            if redacted_meta:
                storage_service.delete_stored_file(redacted_meta["storage_provider"], redacted_meta["storage_path"])
        if client_uuid:
            existing = db.session.scalar(_base_query().where(Report.client_uuid == client_uuid))
            if existing is not None:
                if existing.reporter_id != user.id:
                    raise ConflictError("This request id was already used.")
                return existing
        raise ConflictError("The report could not be created because of a conflicting request. Please retry.")
    except Exception:
        db.session.rollback()
        for metadata in stored_metadata:
            storage_service.delete_stored_file(metadata["storage_provider"], metadata["storage_path"])
        for redacted_meta, _ in redacted_entries:
            if redacted_meta:
                storage_service.delete_stored_file(redacted_meta["storage_provider"], redacted_meta["storage_path"])
        raise

    # Phase 4: geospatial matching. The first valid report creates a ticket; matching
    # reports merge into it under an advisory lock (concurrency-safe, idempotent).
    from app.services import geo_matching_service

    try:
        geo_matching_service.process_report(report.id, actor_id=user.id)
    except Exception:  # noqa: BLE001 - keep the stored report even if matching needs a retry
        db.session.rollback()
    return get_report(user, report.id)


def add_image(user, report_id, file_storage, *, image_role: str | None = None, captured_at: str | None = None) -> Report:
    report = db.session.scalar(_base_query().where(Report.id == report_id))
    if report is None:
        raise NotFoundError("Report not found.")
    if report.reporter_id != user.id:
        raise AuthorizationError("You can only add images to your own reports.")
    if report.status not in (*REVIEWABLE_STATUSES, ReportStatus.LINKED_TO_TICKET):
        raise ConflictError("Images can only be added while the report is submitted, under review or linked to a ticket.")
    if len(report.images) >= MAX_IMAGES_PER_REPORT:
        raise ConflictError(f"A report can have at most {MAX_IMAGES_PER_REPORT} images.")

    metadata = storage_service.upload_image(file_storage, folder=f"reports/{report.id}")
    redacted_meta = None
    redaction_summary = {"status": "failed", "faces_blurred": 0, "plates_blurred": 0}
    try:
        raw_bytes = storage_service.read_image_bytes(metadata["storage_provider"], metadata["storage_path"])
        redacted_meta, redaction_summary = storage_service.save_redacted_image(
            raw_bytes, folder=f"reports/{report.id}"
        )
    except Exception:  # noqa: BLE001
        pass

    resolved_role = image_role if image_role in ("context", "detail") else ("context" if len(report.images) == 0 else "detail")
    image = ReportImage(
        report_id=report.id,
        is_primary=len(report.images) == 0,
        image_role=resolved_role,
        captured_at=_parse_iso_datetime(captured_at),
        redacted_storage_provider=redacted_meta["storage_provider"] if redacted_meta else None,
        redacted_storage_path=redacted_meta["storage_path"] if redacted_meta else None,
        redaction_status=redaction_summary.get("status", "pending"),
        redaction_summary=redaction_summary,
        **metadata,
    )
    db.session.add(image)
    db.session.flush()
    # One inference job per image, committed with the image row (outbox pattern).
    job = inference_jobs.create_job_for_image(image)
    inference_jobs.refresh_report_status(report.id)
    audit_service.log(
        "report.image_added", entity_type="report", entity_id=str(report.id),
        details={
            "storage_provider": metadata["storage_provider"],
            "size_bytes": metadata["size_bytes"],
            "inference_job_id": str(job.id),
        },
    )
    db.session.commit()
    return get_report(user, report.id)


def get_report(user, report_id) -> Report:
    report = db.session.scalar(_base_query().where(Report.id == coerce_uuid(report_id, "report_id")))
    if report is None:
        raise NotFoundError("Report not found.")
    _assert_can_view(user, report)
    return report


def list_reports(user, *, status: str | None = None, damage_type: str | None = None,
                 jurisdiction_id: str | None = None, search: str | None = None,
                 page: int = 1, per_page: int = 20) -> tuple[list[Report], int]:
    conditions = [Report.deleted_at.is_(None)]
    role = role_value(user.role)
    if role == "citizen":
        conditions.append(Report.reporter_id == user.id)
    elif role == "authority":
        if user.jurisdiction_id is None:
            return [], 0
        conditions.append(Report.jurisdiction_id == user.jurisdiction_id)
    elif role == "admin":
        if jurisdiction_id:
            conditions.append(Report.jurisdiction_id == coerce_uuid(jurisdiction_id, "jurisdiction_id"))
    else:
        raise AuthorizationError("This action is not allowed for your role.")

    if status:
        if status == "pending":
            conditions.append(Report.status == ReportStatus.SUBMITTED)
        elif status == "active":
            conditions.append(Report.status == ReportStatus.LINKED_TO_TICKET)
        else:
            try:
                conditions.append(Report.status == ReportStatus(status))
            except ValueError:
                raise ValidationError("Invalid status filter.")
    if damage_type:
        try:
            conditions.append(Report.damage_type == DamageType(damage_type))
        except ValueError:
            raise ValidationError("Invalid damage_type filter.")
    if search:
        pattern = f"%{search.strip()}%"
        conditions.append(or_(Report.reference_code.ilike(pattern), Report.description.ilike(pattern)))

    total = db.session.scalar(select(func.count()).select_from(Report).where(*conditions)) or 0
    items = db.session.scalars(
        _base_query().where(*conditions).order_by(Report.submitted_at.desc()).offset((page - 1) * per_page).limit(per_page)
    ).all()
    return list(items), total


def review_report(actor, report_id, payload: dict) -> Report:
    validator = Validator(payload)
    new_status_raw = validator.enum("status", ReportStatus, required=True)
    reason = validator.string("reason", max_len=255)
    validator.validate()

    report = get_report(actor, report_id)
    new_status = ReportStatus(new_status_raw)
    if new_status not in AUTHORITY_STATUS_CHOICES:
        raise ValidationError(
            "Reports can only be moved to under_review, rejected or resolved.",
            details=[{"field": "status", "message": "Use under_review, rejected or resolved."}],
        )
    if report.ticket_link is not None:
        raise ConflictError("This report is linked to a maintenance ticket. Update the ticket status instead.")

    previous = report.status
    report.status = new_status
    if new_status in (ReportStatus.REJECTED, ReportStatus.RESOLVED):
        notification_service.notify(
            report.reporter_id,
            title=f"Report {report.reference_code} is now {new_status.value}",
            body=reason or f"An authority reviewed your report and marked it as {new_status.value}.",
            type=NotificationType.REPORT_UPDATE,
            entity_type="report",
            entity_id=str(report.id),
        )
    audit_service.log(
        "report.status_change", entity_type="report", entity_id=str(report.id),
        details={"from": previous.value, "to": new_status.value, "reason": reason},
    )
    db.session.commit()
    return get_report(actor, report_id)


def withdraw_report(user, report_id) -> Report:
    report = get_report(user, report_id)
    if report.reporter_id != user.id:
        raise AuthorizationError("You can only withdraw your own reports.")
    if report.ticket_link is not None:
        raise ConflictError("Reports linked to a ticket cannot be withdrawn. Contact the authority.")
    if report.status not in REVIEWABLE_STATUSES:
        raise ValidationError(f"A report in status '{report.status.value}' cannot be withdrawn.")
    report.status = ReportStatus.WITHDRAWN
    audit_service.log("report.withdraw", entity_type="report", entity_id=str(report.id), actor_id=user.id)
    db.session.commit()
    return get_report(user, report_id)


def delete_report(user, report_id) -> None:
    report = get_report(user, report_id)
    if report.reporter_id != user.id:
        raise AuthorizationError("You can only delete your own reports.")
    if report.ticket_link is not None:
        raise ConflictError("Reports linked to a ticket cannot be deleted.")
    if report.status != ReportStatus.SUBMITTED:
        raise ConflictError("Only a newly submitted report can be deleted.")
    report.soft_delete()
    audit_service.log("report.delete", entity_type="report", entity_id=str(report.id), actor_id=user.id)
    db.session.commit()
