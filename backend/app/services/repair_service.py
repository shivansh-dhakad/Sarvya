"""Repair verification workflow: after-repair evidence, image checks, approval, closure and reopening.

This service reuses the existing tickets, evidence storage, notification service,
audit log, inference quality gates and YOLO ensemble. It never treats a missing YOLO
detection as proof that a repair is complete: authority approval is always required.
"""
from __future__ import annotations

import hashlib
import io
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    AssignmentStatus,
    CitizenTicketFeedback,
    DamageTicket,
    EvidenceType,
    NotificationType,
    ReportImage,
    ReportStatus,
    RepairEvidence,
    TicketAssignment,
    TicketReport,
    TicketStatus,
    TicketStatusHistory,
    User,
    UserRole,
    utcnow,
)
from app.services import audit_service, notification_service, realtime_service, scoring_service, storage_service
from app.services import ticket_service
from app.services.inference.config import get_inference_settings
from app.services.inference.predictions import decide, normalize_detections
from app.services.inference.quality import assess_image_quality
from app.services.inference.preprocess import ImageDecodeError, decode_rgb
from app.utils.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError
from app.utils.geo import GeoPoint, haversine_m, make_point
from app.utils.security import role_value
from app.utils.serializers import iso
from app.utils.validators import Validator, coerce_uuid

AFTER_REPAIR_STATUSES = (
    TicketStatus.IN_PROGRESS,
    TicketStatus.REOPENED,
    TicketStatus.ASSIGNED,
    TicketStatus.REPAIR_SUBMITTED,
    TicketStatus.UNDER_VERIFICATION,
)
FEEDBACK_STATUSES = (
    TicketStatus.REPAIR_SUBMITTED,
    TicketStatus.UNDER_VERIFICATION,
    TicketStatus.APPROVED,
    TicketStatus.RESOLVED,
)
REOPENABLE_STATUSES = (
    TicketStatus.CLOSED,
    TicketStatus.APPROVED,
    TicketStatus.RESOLVED,
    TicketStatus.REJECTED,
)


# --------------------------------------------------------------------------- image helpers


def _rgb_to_dhash(rgb) -> str:
    """Compute a 64-bit difference hash (dHash) as 16 hex characters."""
    from PIL import Image
    import numpy as np

    image = Image.fromarray(rgb).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = np.asarray(image, dtype=np.int16)
    bits = (pixels[:, 1:] > pixels[:, :-1]).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bool(bit))
    return f"{value:016x}"


def perceptual_similarity(hash_a: str | None, hash_b: str | None) -> float | None:
    """Return similarity in [0, 1] from two hex dHash strings (1 = identical perception)."""
    if not hash_a or not hash_b:
        return None
    try:
        a = int(hash_a, 16)
        b = int(hash_b, 16)
    except ValueError:
        return None
    distance = bin(a ^ b).count("1")
    return round(1.0 - (distance / 64.0), 4)


def _decode_and_hash(raw_bytes: bytes) -> tuple[object | None, dict | None, str | None]:
    try:
        rgb, info = decode_rgb(raw_bytes)
    except (ImageDecodeError, Exception):  # noqa: BLE001 - invalid image is handled as a failed check
        return None, None, None
    return rgb, info, _rgb_to_dhash(rgb)


def _ticket_original_images(ticket: DamageTicket) -> list[dict]:
    """Original citizen damage evidence attached to the ticket (never modified)."""
    originals: list[dict] = []
    for link in ticket.report_links:
        report = link.report
        if report is None or report.deleted_at is not None:
            continue
        for image in report.images:
            entry = {
                "report_id": str(report.id),
                "reference_code": report.reference_code,
                "image_id": str(image.id),
                "checksum_sha256": image.checksum_sha256,
                "perceptual_hash": None,
            }
            try:
                raw = storage_service.read_image_bytes(image.storage_provider, image.storage_path)
                _, _, phash = _decode_and_hash(raw)
                entry["perceptual_hash"] = phash
            except Exception:  # noqa: BLE001 - missing file only weakens similarity check
                pass
            originals.append(entry)
    return originals


# --------------------------------------------------------------------------- location


def validate_after_location(ticket: DamageTicket, latitude: float, longitude: float,
                            gps_accuracy_m: float, settings: dict | None = None) -> dict:
    """Check the after-repair photo is close enough to the original reported location.

    Allowed distance = base tolerance + after-photo GPS accuracy + original report GPS accuracy.
    """
    active_settings = settings or scoring_service.get_active_settings()
    base = float(active_settings.get("evidence_max_distance_m", 30))
    after_accuracy = max(float(gps_accuracy_m or 0.0), 0.0)
    original_accuracy = 0.0
    for link in ticket.report_links:
        report = link.report
        if report is not None and report.gps_accuracy_m is not None:
            original_accuracy = max(original_accuracy, float(report.gps_accuracy_m))

    ticket_point = ticket.location if hasattr(ticket.location, "lat") else None
    if ticket_point is None:
        for link in ticket.report_links:
            report = link.report
            if report is not None and hasattr(report.location, "lat"):
                ticket_point = report.location
                break
    if ticket_point is None:
        return {
            "valid": False,
            "distance_m": None,
            "allowed_m": None,
            "base_tolerance_m": base,
            "after_accuracy_m": after_accuracy,
            "original_accuracy_m": original_accuracy,
            "message": "The ticket has no original report location to compare against.",
        }

    distance = haversine_m(GeoPoint(lat=float(latitude), lng=float(longitude)), ticket_point)
    allowed = base + after_accuracy + original_accuracy
    valid = distance <= allowed
    return {
        "valid": valid,
        "distance_m": round(distance, 2),
        "allowed_m": round(allowed, 2),
        "base_tolerance_m": base,
        "after_accuracy_m": after_accuracy,
        "original_accuracy_m": original_accuracy,
        "message": (
            f"After-repair photo is {distance:.1f} m from the reported location "
            f"(allowed {allowed:.1f} m with GPS accuracy)."
        ),
    }


# --------------------------------------------------------------------------- image checks


def _run_yolo(rgb, quality_warnings: list[dict]) -> dict:
    """Run YOLO re-analysis. A failed/unavailable model always requires manual inspection."""
    settings = get_inference_settings()
    try:
        from app.services.inference.engine import get_engine

        engine = get_engine()
        if engine is None:
            raise RuntimeError("Inference engine is not available.")
        raw = engine.predict(rgb)
        boxes = normalize_detections(
            raw.get("detections") or [],
            settings=settings,
            image_width=int(rgb.shape[1]),
            image_height=int(rgb.shape[0]),
        )
        result = decide(boxes, quality_warnings, settings=settings)
        return {
            "status": "completed",
            "decision": result["decision"].value,
            "detected_damage": bool(result["detected_damage"]),
            "detected_damage_type": result["detected_damage_type"],
            "damage_categories": result["damage_categories"],
            "bounding_boxes": result["bounding_boxes"],
            "requires_manual_review": bool(result["requires_manual_review"]),
            "decision_reasons": result["decision_reasons"],
            "decision_message": result["decision_message"],
            "model_versions": raw.get("model_versions") or {},
            "thresholds": result["thresholds"],
        }
    except Exception as exc:  # noqa: BLE001 - model failure is a manual-inspection signal
        return {
            "status": "unavailable",
            "decision": "unavailable",
            "detected_damage": None,
            "requires_manual_review": True,
            "decision_reasons": [{"code": "model_unavailable", "message": str(exc)[:300]}],
            "decision_message": (
                "The model could not re-analyse this photo. Manual inspection is required; "
                "a missing prediction is not proof of a successful repair."
            ),
        }


def evaluate_after_evidence(ticket: DamageTicket, evidence: RepairEvidence, raw_bytes: bytes,
                            settings: dict | None = None) -> dict:
    """Run duplicate, similarity, quality and YOLO checks and store the result on the evidence."""
    active_settings = settings or scoring_service.get_active_settings()
    duplicate_threshold = float(active_settings.get("photo_duplicate_similarity_threshold", 0.92))
    review_threshold = float(active_settings.get("photo_similarity_review_threshold", 0.82))

    rgb, info, phash = _decode_and_hash(raw_bytes)
    evidence.perceptual_hash = phash
    if info is not None:
        evidence.image_width = info.get("width")
        evidence.image_height = info.get("height")

    checks: list[dict] = []
    duplicate_detected = evidence.duplicate_detected
    duplicate_matches: list[dict] = []
    max_similarity = evidence.similarity_score or 0.0
    similarity_sources: list[dict] = []

    # 1. Exact duplicate checksum detection across original and other after-repair evidence.
    same_ticket_evidence = [
        item for item in ticket.evidence
        if item.id != evidence.id and not item.is_deleted and item.checksum_sha256
    ]
    original_images = _ticket_original_images(ticket)
    all_checksums = {item["checksum_sha256"]: item for item in original_images if item["checksum_sha256"]}
    for item in same_ticket_evidence:
        all_checksums.setdefault(item.checksum_sha256, {"evidence_id": str(item.id)})
    if evidence.checksum_sha256 and evidence.checksum_sha256 in all_checksums:
        duplicate_detected = True
        duplicate_matches.append({
            "type": "exact_checksum",
            "matched": all_checksums[evidence.checksum_sha256],
            "message": "This exact image file already exists in the ticket evidence.",
        })

    # 2. Perceptual similarity against the original damage evidence and other after photos.
    if phash:
        for original in original_images:
            similarity = perceptual_similarity(phash, original.get("perceptual_hash"))
            if similarity is None:
                continue
            if similarity > max_similarity:
                max_similarity = similarity
            similarity_sources.append({
                "type": "original_damage_image",
                "similarity": similarity,
                "image_id": original["image_id"],
                "reference_code": original["reference_code"],
            })
            if similarity >= duplicate_threshold:
                duplicate_detected = True
                duplicate_matches.append({
                    "type": "perceptual_duplicate_of_original",
                    "similarity": similarity,
                    "image_id": original["image_id"],
                    "reference_code": original["reference_code"],
                    "message": "The after-repair photo looks nearly identical to the original damage photo.",
                })
        for item in same_ticket_evidence:
            similarity = perceptual_similarity(phash, item.perceptual_hash or _hash_stored_evidence(item))
            if similarity is None:
                continue
            if similarity > max_similarity:
                max_similarity = similarity
            similarity_sources.append({
                "type": "other_repair_evidence",
                "similarity": similarity,
                "evidence_id": str(item.id),
            })
            if similarity >= duplicate_threshold:
                duplicate_detected = True
                duplicate_matches.append({
                    "type": "perceptual_duplicate_of_evidence",
                    "similarity": similarity,
                    "evidence_id": str(item.id),
                    "message": "The after-repair photo is nearly identical to another uploaded photo.",
                })

    max_similarity = round(float(max_similarity or 0.0), 4) if phash else None
    evidence.similarity_score = max_similarity
    evidence.duplicate_detected = bool(duplicate_detected)

    checks.append({
        "code": "duplicate_image",
        "passed": not duplicate_detected,
        "exact_match": any(item["type"] == "exact_checksum" for item in duplicate_matches),
        "perceptual_match": any(item["type"].startswith("perceptual_") for item in duplicate_matches),
        "threshold": duplicate_threshold,
        "similarity_score": max_similarity,
        "matches": duplicate_matches,
        "message": (
            "Duplicate image detected; the after-repair photo cannot be accepted."
            if duplicate_detected
            else "No duplicate image found."
        ),
    })

    # 3. Image quality validation (same gates as citizen report analysis).
    quality_warnings: list[dict] = []
    quality_stats: dict | None = None
    if rgb is None:
        quality = {
            "passed": False,
            "severe": True,
            "warnings": [{
                "code": "unreadable_image",
                "severity": "severe",
                "message": "The uploaded file could not be decoded as an image.",
            }],
            "stats": None,
        }
    else:
        inf_settings = get_inference_settings()
        quality_warnings, quality_stats = assess_image_quality(rgb, inf_settings)
        severe = any(warning.get("severity") == "severe" for warning in quality_warnings)
        quality = {"passed": not severe, "severe": severe, "warnings": quality_warnings, "stats": quality_stats}
    evidence.quality_result = quality
    checks.append({
        "code": "image_quality",
        "passed": quality["passed"],
        "warnings": quality["warnings"],
        "stats": quality["stats"],
        "message": (
            "Image quality is too poor for an automatic check; another photo or manual inspection is required."
            if not quality["passed"]
            else "Image quality passed the configured gates."
        ),
    })

    # 4. YOLO re-analysis on the after-repair photo.
    yolo = _run_yolo(rgb, quality_warnings) if rgb is not None else {
        "status": "unavailable",
        "decision": "unavailable",
        "detected_damage": None,
        "requires_manual_review": True,
        "decision_reasons": [{"code": "unreadable_image", "message": "Image could not be decoded."}],
        "decision_message": "The image could not be analysed. Manual inspection is required.",
    }
    evidence.yolo_result = yolo
    yolo_failed = yolo.get("decision") == "damage_detected"
    yolo_needs_review = yolo.get("decision") in ("manual_review", "unavailable")
    checks.append({
        "code": "yolo_reanalysis",
        "passed": not yolo_failed and not yolo_needs_review,
        "decision": yolo.get("decision"),
        "detected_damage": yolo.get("detected_damage"),
        "damage_categories": yolo.get("damage_categories") or [],
        "requires_manual_review": bool(yolo.get("requires_manual_review")),
        "message": (
            "The model still detects damage in the after-repair photo; further review is required."
            if yolo_failed
            else (
                "The image analysis is inconclusive. Manual inspection is required; "
                "no prediction does not prove a successful repair."
                if yolo_needs_review
                else "No damage detected by the model. This is not proof of repair; authority approval is still required."
            )
        ),
    })

    # 5. Comparison of original and repaired evidence.
    original_damage = [
        {
            "report_id": link.report.id,
            "reference_code": link.report.reference_code,
            "damage_type": link.report.damage_type.value if link.report.damage_type else None,
        }
        for link in ticket.report_links
        if link.report is not None and link.report.deleted_at is None
    ]
    checks.append({
        "code": "original_vs_repaired_comparison",
        "original_damage_reports": len(original_damage),
        "expected_damage_type": ticket.damage_type.value if ticket.damage_type else None,
        "repaired_detected_damage": yolo.get("detected_damage"),
        "repaired_damage_categories": yolo.get("damage_categories") or [],
        "passed": not yolo_failed,
        "message": (
            "Remaining damage was detected in the repaired evidence."
            if yolo_failed
            else "No remaining damage was detected in the repaired evidence."
        ),
    })

    # Decide the automatic verification outcome. Never auto-approve.
    if duplicate_detected:
        verification_status = "failed"
        reason = "Duplicate image detected."
    elif yolo_failed:
        verification_status = "failed"
        reason = "The model detected remaining damage in the after-repair photo."
    elif not quality["passed"]:
        verification_status = "needs_review"
        reason = "Image quality is insufficient. Upload another photo or request manual inspection."
    elif max_similarity is not None and max_similarity >= review_threshold and not duplicate_detected:
        verification_status = "needs_review"
        reason = "The photo is very similar to existing evidence. Manual inspection is required."
    elif yolo_needs_review:
        verification_status = "needs_review"
        reason = "Image analysis is inconclusive. Manual inspection is required."
    else:
        verification_status = "passed"
        reason = "Automatic checks passed. Authority approval is required to approve the repair."

    evidence.verification_status = verification_status
    evidence.verification_checks = {
        "status": verification_status,
        "reason": reason,
        "checks": checks,
        "similarity_sources": similarity_sources,
        "similarity_threshold": review_threshold,
        "duplicate_threshold": duplicate_threshold,
        "checked_at": iso(utcnow()),
        "model_absence_is_not_proof": True,
    }
    return evidence.verification_checks


def _hash_stored_evidence(item: RepairEvidence) -> str | None:
    if item.perceptual_hash:
        return item.perceptual_hash
    try:
        raw = storage_service.read_image_bytes(item.storage_provider, item.storage_path)
        _, _, phash = _decode_and_hash(raw)
        item.perceptual_hash = phash
        return phash
    except Exception:  # noqa: BLE001
        return None


# --------------------------------------------------------------------------- workflow helpers


def _record_history(ticket: DamageTicket, actor_id, from_status, to_status, reason: str, details: dict | None = None) -> None:
    db.session.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=from_status,
            to_status=to_status,
            changed_by=actor_id,
            reason=(reason or "Status updated")[:255],
            details=details,
        )
    )


def _notify_reporters(ticket: DamageTicket, *, title: str, body: str, event_type: str,
                      metadata: dict | None = None) -> None:
    seen: set = set()
    for link in ticket.report_links:
        report = link.report
        if report is None or report.deleted_at is not None or report.reporter_id in seen:
            continue
        seen.add(report.reporter_id)
        notification_service.notify(
            report.reporter_id,
            title=title,
            body=body,
            type=NotificationType.TICKET_UPDATE,
            event_type=event_type,
            metadata={"ticket_number": ticket.ticket_number, **(metadata or {})},
            entity_type="ticket",
            entity_id=str(ticket.id),
        )


def latest_after_evidence(ticket: DamageTicket) -> RepairEvidence | None:
    items = [
        item for item in (ticket.evidence or [])
        if not item.is_deleted and item.evidence_type in (EvidenceType.COMPLETION, EvidenceType.VERIFICATION)
    ]
    if not items:
        return None
    items.sort(key=lambda item: item.created_at or utcnow())
    return items[-1]


def _require_after_evidence(ticket: DamageTicket) -> RepairEvidence:
    evidence = latest_after_evidence(ticket)
    if evidence is None:
        raise ConflictError("Upload after-repair photographic evidence before verification.")
    return evidence


def upload_after_repair_evidence(actor, ticket_id, file_storage, payload: dict) -> dict:
    """Upload an after-repair photo with GPS metadata, run checks and notify reporters."""
    ticket = ticket_service.get_ticket(actor, ticket_id, for_update=True)
    if ticket.status not in AFTER_REPAIR_STATUSES:
        raise ConflictError(
            f"After-repair evidence cannot be submitted while the ticket is '{ticket.status.value}'."
        )

    validator = Validator(payload)
    latitude = validator.latitude(required=True)
    longitude = validator.longitude(required=True)
    gps_accuracy_m = validator.number("gps_accuracy_m", required=True, min_value=0.0, max_value=100000.0)
    captured_at_raw = validator.string("captured_at", max_len=64)
    note = validator.string("note", max_len=1000)
    reason = validator.string("reason", max_len=255)
    validator.validate()

    if file_storage is None or not getattr(file_storage, "filename", None):
        raise ValidationError("An after-repair photo is required.", details=[{"field": "file", "message": "No file provided."}])

    settings = scoring_service.get_active_settings()
    location_check = validate_after_location(ticket, latitude, longitude, gps_accuracy_m, settings)
    if not location_check["valid"]:
        raise ValidationError(
            location_check["message"],
            details=[{
                "field": "location",
                "message": location_check["message"],
                "distance_m": location_check["distance_m"],
                "allowed_m": location_check["allowed_m"],
            }],
        )

    metadata = storage_service.upload_image(file_storage, folder=f"tickets/{ticket.id}/evidence")
    raw_bytes = storage_service.read_image_bytes(metadata["storage_provider"], metadata["storage_path"])
    active = ticket.active_assignment()
    evidence = RepairEvidence(
        ticket_id=ticket.id,
        assignment_id=active.id if active else None,
        uploaded_by=actor.id,
        evidence_type=EvidenceType.COMPLETION,
        note=note or reason or "After-repair evidence submitted.",
        location=make_point(latitude, longitude),
        gps_accuracy_m=gps_accuracy_m,
        captured_at=ticket_service._parse_datetime(captured_at_raw) if captured_at_raw else utcnow(),
        location_distance_m=location_check["distance_m"],
        location_verified=True,
        verification_status="pending",
        storage_provider=metadata["storage_provider"],
        storage_path=metadata["storage_path"],
        original_filename=metadata["original_filename"],
        mime_type=metadata["mime_type"],
        size_bytes=metadata["size_bytes"],
        checksum_sha256=metadata["checksum_sha256"],
    )
    db.session.add(evidence)
    db.session.flush()

    try:
        evaluate_after_evidence(ticket, evidence, raw_bytes, settings)
    except Exception:  # noqa: BLE001 - never lose the uploaded evidence
        evidence.verification_status = "needs_review"
        evidence.verification_checks = {
            "status": "needs_review",
            "reason": "Verification checks could not complete. Manual inspection is required.",
        }

    now = utcnow()
    previous = ticket.status
    if previous in (TicketStatus.IN_PROGRESS, TicketStatus.REOPENED, TicketStatus.ASSIGNED):
        ticket.status = TicketStatus.REPAIR_SUBMITTED
        _record_history(
            ticket,
            actor.id,
            previous,
            TicketStatus.REPAIR_SUBMITTED,
            reason or "After-repair evidence submitted for verification",
            details={
                "evidence_id": str(evidence.id),
                "verification_status": evidence.verification_status,
                "location_distance_m": evidence.location_distance_m,
            },
        )
        if previous in (TicketStatus.IN_PROGRESS, TicketStatus.REOPENED):
            active_assignment = ticket.active_assignment()
            if active_assignment is not None and active_assignment.status == AssignmentStatus.ACCEPTED:
                active_assignment.status = AssignmentStatus.COMPLETED
                active_assignment.completed_at = now
    else:
        # Replacement evidence while already submitted/under verification: record the event.
        _record_history(
            ticket,
            actor.id,
            previous,
            previous,
            reason or "Replacement after-repair evidence submitted",
            details={"evidence_id": str(evidence.id), "verification_status": evidence.verification_status},
        )
        if previous == TicketStatus.UNDER_VERIFICATION:
            ticket.status = TicketStatus.REPAIR_SUBMITTED
            ticket.verification_started_at = None

    ticket.repair_submitted_at = now
    ticket.reporter_notified_at = now

    _notify_reporters(
        ticket,
        title=f"Repair evidence submitted for ticket {ticket.ticket_number}",
        body=(
            "The authority submitted after-repair photos. Please review them and confirm or dispute the repair. "
            "Your confirmation does not close the ticket by itself."
        ),
        event_type="repair_evidence_submitted",
        metadata={"ticket_id": str(ticket.id)},
    )
    notification_service.notify_authorities(
        ticket.jurisdiction_id,
        title=f"Repair verification pending for {ticket.ticket_number}",
        body=f"After-repair evidence is {evidence.verification_status.replace('_', ' ')}. Review and decide.",
        event_type="repair_verification_pending",
        entity_type="ticket",
        entity_id=str(ticket.id),
        metadata={"ticket_number": ticket.ticket_number, "ticket_id": str(ticket.id)},
        exclude_user_id=actor.id,
    )
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)
    audit_service.log(
        "ticket.repair_evidence_submitted",
        entity_type="ticket",
        entity_id=str(ticket.id),
        details={
            "evidence_id": str(evidence.id),
            "verification_status": evidence.verification_status,
            "location_distance_m": evidence.location_distance_m,
            "gps_accuracy_m": gps_accuracy_m,
            "duplicate_detected": evidence.duplicate_detected,
            "similarity_score": evidence.similarity_score,
        },
    )
    db.session.commit()

    data = evidence.to_dict()
    data["url"] = storage_service.get_image_url(evidence.storage_provider, evidence.storage_path)
    data["ticket_status"] = ticket.status.value
    data["uploader"] = actor.to_summary()
    data["automatic_checks_passed"] = evidence.verification_status == "passed"
    return data


def start_verification(actor, ticket_id, payload: dict | None = None) -> DamageTicket:
    validator = Validator(payload or {})
    reason = validator.string("reason", max_len=255)
    validator.validate()
    ticket = ticket_service.get_ticket(actor, ticket_id, for_update=True)
    if ticket.status == TicketStatus.UNDER_VERIFICATION:
        return ticket
    if ticket.status != TicketStatus.REPAIR_SUBMITTED:
        raise ConflictError("Verification can only start after repair evidence is submitted.")
    evidence = _require_after_evidence(ticket)
    previous = ticket.status
    ticket.status = TicketStatus.UNDER_VERIFICATION
    ticket.verification_started_at = utcnow()
    _record_history(
        ticket,
        actor.id,
        previous,
        TicketStatus.UNDER_VERIFICATION,
        reason or "Verification started",
        details={"evidence_id": str(evidence.id)},
    )
    audit_service.log(
        "ticket.verification_started",
        entity_type="ticket",
        entity_id=str(ticket.id),
        details={"evidence_id": str(evidence.id), "reason": reason},
    )
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)
    db.session.commit()
    return ticket_service.get_ticket(actor, ticket.id)


def _validate_evidence_for_approval(evidence: RepairEvidence) -> list[str]:
    failures: list[str] = []
    if not evidence.location_verified:
        failures.append("After-repair photo location was not verified.")
    if evidence.duplicate_detected:
        failures.append("Duplicate image detected.")
    quality = evidence.quality_result or {}
    if quality.get("passed") is False:
        failures.append("Image quality is insufficient.")
    yolo = evidence.yolo_result or {}
    if yolo.get("decision") == "damage_detected":
        failures.append("The model detected remaining damage.")
    if yolo.get("decision") in ("manual_review", "unavailable"):
        failures.append("Image analysis requires manual inspection.")
    if evidence.verification_status not in ("passed", "verified"):
        failures.append(f"Evidence verification status is '{evidence.verification_status}'.")
    return failures


def decide_verification(actor, ticket_id, payload: dict) -> DamageTicket:
    """Authority decision on submitted repair evidence: approve or reject.

    A failed verification returns the ticket to in_progress (or rejected when the
    authority explicitly rejects the repair). Every decision records user, time and reason.
    """
    validator = Validator(payload)
    decision = validator.string("decision", required=True, choices=["approve", "reject"])
    reason = validator.string("reason", required=True, min_len=3, max_len=1000)
    validator.validate()

    ticket = ticket_service.get_ticket(actor, ticket_id, for_update=True)
    if ticket.status not in (TicketStatus.REPAIR_SUBMITTED, TicketStatus.UNDER_VERIFICATION):
        raise ConflictError("Repair verification decisions need a ticket with submitted evidence.")
    evidence = _require_after_evidence(ticket)
    now = utcnow()
    previous = ticket.status

    if decision == "approve":
        failures = _validate_evidence_for_approval(evidence)
        if failures:
            # Verification failed: return the ticket to the appropriate working state.
            ticket.status = TicketStatus.IN_PROGRESS
            evidence.verification_status = "failed" if evidence.verification_status != "needs_review" else "needs_review"
            evidence.review_reason = "; ".join(failures)[:1000]
            evidence.reviewed_by = actor.id
            evidence.reviewed_at = now
            _record_history(
                ticket,
                actor.id,
                previous,
                TicketStatus.IN_PROGRESS,
                f"Verification failed: {'; '.join(failures)}"[:255],
                details={"evidence_id": str(evidence.id), "failures": failures, "reason": reason},
            )
            audit_service.log(
                "ticket.verification_failed",
                entity_type="ticket",
                entity_id=str(ticket.id),
                details={"evidence_id": str(evidence.id), "failures": failures, "reason": reason},
            )
            scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)
            db.session.commit()
            raise ConflictError(
                "Repair verification failed: " + "; ".join(failures),
                details={"failures": failures, "ticket_status": ticket.status.value},
            )
        evidence.verification_status = "verified"
        evidence.reviewed_by = actor.id
        evidence.reviewed_at = now
        evidence.review_reason = reason
        ticket.status = TicketStatus.APPROVED
        ticket.approved_at = now
        _record_history(
            ticket,
            actor.id,
            previous,
            TicketStatus.APPROVED,
            reason or "Repair evidence approved",
            details={"evidence_id": str(evidence.id), "decision": "approved"},
        )
        _notify_reporters(
            ticket,
            title=f"Repair approved for ticket {ticket.ticket_number}",
            body="An authority approved the repair evidence. The ticket will be closed after final review.",
            event_type="repair_approved",
            metadata={"ticket_id": str(ticket.id)},
        )
        audit_service.log(
            "ticket.approved",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details={"evidence_id": str(evidence.id), "reason": reason},
        )
    else:
        evidence.verification_status = "rejected"
        evidence.reviewed_by = actor.id
        evidence.reviewed_at = now
        evidence.review_reason = reason
        ticket.status = TicketStatus.IN_PROGRESS
        _record_history(
            ticket,
            actor.id,
            previous,
            TicketStatus.IN_PROGRESS,
            f"Repair evidence rejected: {reason}"[:255],
            details={"evidence_id": str(evidence.id), "decision": "rejected", "reason": reason},
        )
        _notify_reporters(
            ticket,
            title=f"Repair evidence rejected for ticket {ticket.ticket_number}",
            body="The submitted repair evidence was rejected. The ticket returned to in progress.",
            event_type="repair_verification_failed",
            metadata={"ticket_id": str(ticket.id)},
        )
        audit_service.log(
            "ticket.verification_rejected",
            entity_type="ticket",
            entity_id=str(ticket.id),
            details={"evidence_id": str(evidence.id), "reason": reason},
        )

    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)
    db.session.commit()
    return ticket_service.get_ticket(actor, ticket.id)


def close_ticket(actor, ticket_id, payload: dict | None = None) -> DamageTicket:
    """Final closure: requires approved evidence, verified location and authority approval."""
    validator = Validator(payload or {})
    reason = validator.string("reason", max_len=500)
    validator.validate()

    ticket = ticket_service.get_ticket(actor, ticket_id, for_update=True)
    if ticket.status not in (TicketStatus.APPROVED, TicketStatus.RESOLVED):
        raise ConflictError("Only an approved repair can be closed.")
    evidence = None
    if ticket.status == TicketStatus.APPROVED:
        evidence = _require_after_evidence(ticket)
        failures = _validate_evidence_for_approval(evidence)
        if failures:
            raise ConflictError("Repair verification is incomplete: " + "; ".join(failures))
    elif ticket.status == TicketStatus.RESOLVED:
        # Legacy resolved flow: only allow closure when a legacy evidence record exists or
        # it was resolved through the old workflow without after-repair evidence.
        evidence = latest_after_evidence(ticket)

    now = utcnow()
    previous = ticket.status
    ticket.status = TicketStatus.CLOSED
    ticket.closed_at = now
    if ticket.resolved_at is None:
        ticket.resolved_at = now
    for link in ticket.report_links:
        if link.report is not None:
            link.report.status = ReportStatus.RESOLVED
    active = ticket.active_assignment()
    if active is not None and active.is_active:
        active.status = AssignmentStatus.COMPLETED
        active.completed_at = now
    _record_history(
        ticket,
        actor.id,
        previous,
        TicketStatus.CLOSED,
        reason or "Ticket closed after verified repair",
        details={"evidence_id": str(evidence.id) if evidence else None},
    )
    _notify_reporters(
        ticket,
        title=f"Ticket {ticket.ticket_number} is closed",
        body=reason or "The repair was verified and the ticket is now closed.",
        event_type="ticket_closed",
        metadata={"ticket_id": str(ticket.id)},
    )
    audit_service.log(
        "ticket.closed",
        entity_type="ticket",
        entity_id=str(ticket.id),
        details={"evidence_id": str(evidence.id) if evidence else None, "reason": reason},
    )
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)
    db.session.commit()
    return ticket_service.get_ticket(actor, ticket.id)


def reopen_ticket(actor, ticket_id, payload: dict) -> DamageTicket:
    """Reopen a closed/approved/rejected ticket when damage is still unresolved."""
    validator = Validator(payload)
    reason = validator.string("reason", required=True, min_len=3, max_len=500)
    validator.validate()
    ticket = ticket_service.get_ticket(actor, ticket_id, for_update=True)
    if ticket.status not in REOPENABLE_STATUSES:
        raise ConflictError("Only a closed, approved, resolved or rejected ticket can be reopened.")
    now = utcnow()
    previous = ticket.status
    ticket.status = TicketStatus.REOPENED
    ticket.reopened_at = now
    ticket.reopen_count = (ticket.reopen_count or 0) + 1
    ticket.approved_at = None
    ticket.resolved_at = None
    ticket.closed_at = None
    for link in ticket.report_links:
        if link.report is not None and link.report.status == ReportStatus.RESOLVED:
            link.report.status = ReportStatus.LINKED_TO_TICKET
    _record_history(
        ticket,
        actor.id,
        previous,
        TicketStatus.REOPENED,
        f"Ticket reopened: {reason}"[:255],
        details={"reason": reason, "reopen_count": ticket.reopen_count},
    )
    _notify_reporters(
        ticket,
        title=f"Ticket {ticket.ticket_number} was reopened",
        body=reason,
        event_type="ticket_reopened",
        metadata={"ticket_id": str(ticket.id)},
    )
    notification_service.notify_authorities(
        ticket.jurisdiction_id,
        title=f"Ticket {ticket.ticket_number} was reopened",
        body=reason,
        event_type="ticket_reopened",
        entity_type="ticket",
        entity_id=str(ticket.id),
        metadata={"ticket_number": ticket.ticket_number, "ticket_id": str(ticket.id)},
        exclude_user_id=actor.id,
    )
    realtime_service.broker.publish(
        ticket.jurisdiction_id,
        "ticket_reopened",
        {
            "title": f"Ticket {ticket.ticket_number} was reopened",
            "body": reason,
            "entity_type": "ticket",
            "entity_id": str(ticket.id),
            "ticket_id": str(ticket.id),
            "ticket_number": ticket.ticket_number,
        },
    )
    audit_service.log(
        "ticket.reopened",
        entity_type="ticket",
        entity_id=str(ticket.id),
        details={"reason": reason, "previous_status": previous.value, "reopen_count": ticket.reopen_count},
    )
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)
    db.session.commit()
    return ticket_service.get_ticket(actor, ticket.id)


def reporter_feedback_deadline(ticket: DamageTicket, settings: dict | None = None):
    active_settings = settings or scoring_service.get_active_settings()
    hours = float(active_settings.get("reporter_feedback_window_hours", 72))
    base = ticket.reporter_notified_at or ticket.repair_submitted_at
    if base is None:
        return None
    if base.tzinfo is None:
        base = base.replace(tzinfo=utcnow().tzinfo)
    return base + timedelta(hours=hours)


def reviewer_timeout_decision(actor, ticket_id, payload: dict) -> DamageTicket:
    """Documented reviewer decision when reporters do not respond within the configured period."""
    validator = Validator(payload)
    decision = validator.string("decision", required=True, choices=["approve", "reject", "close"])
    reason = validator.string("reason", required=True, min_len=3, max_len=1000)
    validator.validate()

    ticket = ticket_service.get_ticket(actor, ticket_id, for_update=True)
    if ticket.status not in (TicketStatus.REPAIR_SUBMITTED, TicketStatus.UNDER_VERIFICATION, TicketStatus.APPROVED):
        raise ConflictError("A reviewer decision is only available during repair verification.")
    settings = scoring_service.get_active_settings()
    deadline = reporter_feedback_deadline(ticket, settings)
    now = utcnow()
    if deadline is not None and now < deadline:
        raise ConflictError(
            "The reporter feedback period has not ended yet.",
            details={"feedback_deadline": iso(deadline)},
        )
    _record_history(
        ticket,
        actor.id,
        ticket.status,
        ticket.status,
        f"Reviewer decision without reporter response: {reason}"[:255],
        details={
            "manual_decision": decision,
            "reason": reason,
            "reporter_response_timeout": True,
            "feedback_deadline": iso(deadline),
        },
    )
    audit_service.log(
        "ticket.reporter_response_timeout_decision",
        entity_type="ticket",
        entity_id=str(ticket.id),
        details={"decision": decision, "reason": reason, "feedback_deadline": iso(deadline)},
    )
    db.session.flush()

    if decision == "approve":
        if ticket.status == TicketStatus.APPROVED:
            db.session.commit()
            return ticket_service.get_ticket(actor, ticket.id)
        return decide_verification(actor, ticket.id, {"decision": "approve", "reason": f"{reason} (no reporter response)"})
    if decision == "reject":
        return decide_verification(actor, ticket.id, {"decision": "reject", "reason": f"{reason} (no reporter response)"})
    # close: approve first if needed, then close.
    if ticket.status != TicketStatus.APPROVED:
        ticket = decide_verification(actor, ticket.id, {"decision": "approve", "reason": f"{reason} (no reporter response)"})
    return close_ticket(actor, ticket.id, {"reason": f"{reason} (no reporter response)"})


def serialize_evidence_with_url(evidence: RepairEvidence) -> dict:
    data = evidence.to_dict()
    data["url"] = storage_service.get_image_url(evidence.storage_provider, evidence.storage_path)
    return data
