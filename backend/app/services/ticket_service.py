"""Maintenance ticket workflow: creation, linking reports, assignment and status history."""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    AssignmentStatus,
    AuditLog,
    CitizenTicketFeedback,
    DamageTicket,
    DamageType,
    EvidenceType,
    Hotspot,
    InferencePrediction,
    Jurisdiction,
    NotificationType,
    PredictionStatus,
    RepairEvidence,
    RepairTeam,
    Report,
    ReportStatus,
    RoadSegment,
    ScoringConfiguration,
    SeverityLevel,
    TicketAssignment,
    TicketInvestigationNote,
    TicketPriority,
    TicketReport,
    TicketStatus,
    TicketStatusHistory,
    User,
    UserRole,
    utcnow,
)
from app.models.enums import TICKET_STATUS_TRANSITIONS
from app.services import audit_service, notification_service, realtime_service, scoring_service, storage_service
from app.utils.errors import AuthorizationError, ConflictError, NotFoundError, ValidationError
from app.utils.geo import haversine_m, make_point
from app.utils.security import role_value
from app.utils.serializers import iso
from app.utils.validators import Validator, coerce_uuid

TERMINAL_STATUSES = (TicketStatus.RESOLVED, TicketStatus.CLOSED, TicketStatus.REJECTED)


def _generate_ticket_number() -> str:
    year = datetime.now().year
    for _ in range(10):
        number = f"TKT-{year}-{secrets.randbelow(900000) + 100000}"
        if db.session.scalar(select(DamageTicket.id).where(DamageTicket.ticket_number == number)) is None:
            return number
    raise RuntimeError("Could not generate a unique ticket number.")


def _ticket_loaders():
    return (
        selectinload(DamageTicket.jurisdiction),
        selectinload(DamageTicket.road_segment),
        selectinload(DamageTicket.creator),
        selectinload(DamageTicket.report_links).selectinload(TicketReport.report).selectinload(Report.reporter),
        selectinload(DamageTicket.report_links).selectinload(TicketReport.report).selectinload(Report.images),
        selectinload(DamageTicket.report_links).selectinload(TicketReport.report).selectinload(Report.predictions),
        selectinload(DamageTicket.report_links).selectinload(TicketReport.report).selectinload(Report.jurisdiction),
        selectinload(DamageTicket.report_links).selectinload(TicketReport.report).selectinload(Report.road_segment),
        selectinload(DamageTicket.assignments).selectinload(TicketAssignment.assignee),
        selectinload(DamageTicket.assignments).selectinload(TicketAssignment.assigner),
        selectinload(DamageTicket.assignments).selectinload(TicketAssignment.team),
        selectinload(DamageTicket.status_history).selectinload(TicketStatusHistory.changed_by_user),
        selectinload(DamageTicket.evidence),
        selectinload(DamageTicket.feedback).selectinload(CitizenTicketFeedback.user),
    )


def _assert_ticket_access(actor, ticket: DamageTicket) -> None:
    role = role_value(actor.role)
    if role == "admin":
        return
    if role == "authority":
        if actor.jurisdiction_id is None or ticket.jurisdiction_id != actor.jurisdiction_id:
            raise AuthorizationError("This ticket belongs to another jurisdiction.")
        return
    raise AuthorizationError("This action is not allowed for your role.")


def _serialize_ticket(ticket: DamageTicket) -> dict:
    data = ticket.to_dict()
    reports_by_id = {}
    for link in ticket.report_links:
        if link.report is not None:
            reports_by_id[str(link.report.id)] = link.report
    for report in data.get("reports", []):
        for image in report.get("images", []):
            image["url"] = storage_service.get_image_url(image["storage_provider"], image.get("storage_path", ""))
        source = reports_by_id.get(report["id"])
        prediction = None
        if source is not None:
            predictions = list(source.predictions or [])
            completed = [item for item in predictions if item.status == PredictionStatus.COMPLETED]
            chosen = completed[0] if completed else (predictions[0] if predictions else None)
            if chosen is not None:
                payload = chosen.to_dict()
                payload["annotated_preview_url"] = (
                    storage_service.get_image_url(
                        chosen.annotated_preview_provider or "local", chosen.annotated_preview_path
                    )
                    if chosen.annotated_preview_path
                    else None
                )
                prediction = payload
        report["prediction"] = prediction
        if report.get("location") and data.get("location"):
            try:
                from app.utils.geo import GeoPoint

                point = GeoPoint(lat=float(data["location"]["latitude"]), lng=float(data["location"]["longitude"]))
                target = GeoPoint(lat=float(report["location"]["latitude"]), lng=float(report["location"]["longitude"]))
                report["distance_from_ticket_m"] = round(haversine_m(point, target), 2)
            except (KeyError, TypeError, ValueError):
                report["distance_from_ticket_m"] = None
    for evidence in data.get("evidence", []):
        evidence["url"] = storage_service.get_image_url(evidence["storage_provider"], evidence["storage_path"])
    data["feedback"] = [item.to_dict() for item in (ticket.feedback or [])]

    # Hotspots associated with this ticket (inside a hotspot zone or on its road segment).
    hotspots = []
    if ticket.jurisdiction_id is not None:
        rows = db.session.scalars(
            select(Hotspot).where(
                Hotspot.jurisdiction_id == ticket.jurisdiction_id,
                Hotspot.deleted_at.is_(None),
            )
        ).all()
        for hotspot in rows:
            distance = None
            inside = False
            if hasattr(ticket.location, "lat") and hasattr(hotspot.center, "lat"):
                distance = round(haversine_m(ticket.location, hotspot.center), 2)
                inside = distance <= float(hotspot.radius_m or 0)
            elif ticket.road_segment_id and hotspot.road_segment_id == ticket.road_segment_id:
                inside = True
            if inside:
                item = hotspot.to_summary()
                item.update(
                    {
                        "name": hotspot.name,
                        "severity": hotspot.severity,
                        "distance_m": distance,
                        "radius_m": hotspot.radius_m,
                        "risk_score": float(hotspot.risk_score) if hotspot.risk_score is not None else None,
                    }
                )
                hotspots.append(item)
    data["hotspots"] = hotspots

    notes = db.session.scalars(
        select(TicketInvestigationNote)
        .options(selectinload(TicketInvestigationNote.author))
        .where(TicketInvestigationNote.ticket_id == ticket.id)
        .order_by(TicketInvestigationNote.created_at.asc(), TicketInvestigationNote.id.asc())
    ).all()
    data["investigation_notes"] = [note.to_dict() for note in notes]

    audits = db.session.scalars(
        select(AuditLog)
        .options(selectinload(AuditLog.actor))
        .where(AuditLog.entity_type == "ticket", AuditLog.entity_id == str(ticket.id))
        .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
    ).all()
    data["audit_history"] = [entry.to_dict() for entry in audits]
    return data


def get_ticket(actor, ticket_id, *, for_update: bool = False) -> DamageTicket:
    query = select(DamageTicket).options(*_ticket_loaders()).where(
        DamageTicket.id == coerce_uuid(ticket_id, "ticket_id"), DamageTicket.deleted_at.is_(None)
    )
    if for_update:
        # Serialize concurrent authority mutations on PostgreSQL; SQLite ignores FOR UPDATE.
        query = query.with_for_update()
    ticket = db.session.scalar(query)
    if ticket is None:
        raise NotFoundError("Ticket not found.")
    _assert_ticket_access(actor, ticket)
    return ticket


def serialize_ticket(ticket: DamageTicket) -> dict:
    return _serialize_ticket(ticket)


def _validate_report_ids(report_ids: list[str], jurisdiction_id) -> list[Report]:
    if not report_ids:
        return []
    unique_ids = list(dict.fromkeys(report_ids))
    try:
        parsed = [uuid.UUID(report_id) for report_id in unique_ids]
    except (ValueError, TypeError):
        raise ValidationError("report_ids contains an invalid id.", details=[{"field": "report_ids", "message": "Invalid UUID."}])

    reports = list(
        db.session.scalars(
            select(Report)
            .options(selectinload(Report.reporter), selectinload(Report.images), selectinload(Report.ticket_link))
            .where(Report.id.in_(parsed), Report.deleted_at.is_(None))
        ).all()
    )
    if len(reports) != len(parsed):
        raise ValidationError("One or more reports were not found.")
    for report in reports:
        if report.jurisdiction_id != jurisdiction_id:
            raise ValidationError("All linked reports must belong to the ticket's jurisdiction.")
        if report.ticket_link is not None:
            raise ConflictError(f"Report {report.reference_code} is already linked to another ticket.")
        if report.status == ReportStatus.WITHDRAWN:
            raise ValidationError(f"Report {report.reference_code} was withdrawn and cannot be linked.")
    # preserve the request order; first report becomes the primary report
    by_id = {report.id: report for report in reports}
    return [by_id[report_id] for report_id in parsed]


def _severity_for_scoring(ticket: DamageTicket, reports: list[Report]) -> str | None:
    if ticket.verified_severity is not None:
        return ticket.verified_severity.value
    return scoring_service.highest_severity(
        [report.severity_claim.value if report.severity_claim else None for report in reports]
    )


def create_ticket(actor, payload: dict) -> DamageTicket:
    validator = Validator(payload)
    title = validator.string("title", required=True, min_len=3, max_len=200)
    description = validator.string("description", max_len=5000)
    damage_type = validator.enum("damage_type", DamageType, default=DamageType.UNKNOWN.value)
    priority = validator.enum("priority", TicketPriority)
    verified_severity = validator.enum("verified_severity", SeverityLevel)
    jurisdiction_id = validator.uuid("jurisdiction_id")
    road_segment_id = validator.uuid("road_segment_id")
    latitude = validator.latitude(required=False)
    longitude = validator.longitude(required=False)
    report_ids = validator.list_of("report_ids", item_type=str, default=[])
    validator.validate()

    if (latitude is None) != (longitude is None):
        raise ValidationError("latitude and longitude must be provided together.")

    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            raise AuthorizationError("Your account is not assigned to a jurisdiction.")
        if jurisdiction_id is None:
            jurisdiction_id = actor.jurisdiction_id
        elif jurisdiction_id != actor.jurisdiction_id:
            raise AuthorizationError("You can only create tickets in your own jurisdiction.")
    elif role == "admin":
        if jurisdiction_id is None:
            raise ValidationError(
                "jurisdiction_id is required.",
                details=[{"field": "jurisdiction_id", "message": "This field is required."}],
            )
    else:
        raise AuthorizationError("This action is not allowed for your role.")

    jurisdiction = db.session.scalar(
        select(Jurisdiction).where(Jurisdiction.id == jurisdiction_id, Jurisdiction.deleted_at.is_(None))
    )
    if jurisdiction is None:
        raise ValidationError("The selected jurisdiction does not exist.")

    segment = None
    if road_segment_id:
        segment = db.session.scalar(
            select(RoadSegment).where(RoadSegment.id == road_segment_id, RoadSegment.deleted_at.is_(None))
        )
        if segment is None:
            raise ValidationError("The selected road segment does not exist.")
        if segment.jurisdiction_id != jurisdiction.id:
            raise ValidationError("The road segment does not belong to the selected jurisdiction.")

    reports = _validate_report_ids(report_ids or [], jurisdiction.id)

    if latitude is not None:
        location = make_point(latitude, longitude)
    elif reports:
        location = next((report.location for report in reports if report.location is not None), None)
    else:
        location = None
    if location is None:
        raise ValidationError(
            "Provide a ticket location or link at least one report that has a location.",
            details=[{"field": "report_ids", "message": "No location available."}],
        )

    resolved_damage_type = damage_type
    if resolved_damage_type == DamageType.UNKNOWN.value and reports:
        for report in reports:
            if report.damage_type and report.damage_type != DamageType.UNKNOWN:
                resolved_damage_type = report.damage_type.value
                break

    submitted = [report.submitted_at for report in reports if report.submitted_at is not None]
    first_reported = min(submitted) if submitted else None
    last_reported = max(submitted) if submitted else None

    score = scoring_service.calculate_priority(
        damage_type=resolved_damage_type,
        severity_claim=verified_severity
        or scoring_service.highest_severity(
            [report.severity_claim.value if report.severity_claim else None for report in reports]
        ),
        unique_reports=len({report.reporter_id for report in reports}) or 1,
        pending_since=first_reported,
        road_class=segment.road_class if segment else None,
        near_school_hospital=segment.near_school_hospital if segment else None,
        traffic_exposure=float(segment.traffic_exposure) if (segment and segment.traffic_exposure is not None) else None,
    )

    ticket = DamageTicket(
        ticket_number=_generate_ticket_number(),
        jurisdiction_id=jurisdiction.id,
        road_segment_id=segment.id if segment else None,
        title=title,
        description=description,
        location=location,
        damage_type=DamageType(resolved_damage_type),
        status=TicketStatus.OPEN,
        priority=TicketPriority(priority) if priority else score["priority"],
        priority_score=Decimal(str(score["score"])),
        severity_score=Decimal(str(score["score"])),
        verified_severity=SeverityLevel(verified_severity) if verified_severity else None,
        report_count=len(reports),
        unique_reporter_count=len({report.reporter_id for report in reports}),
        first_reported_at=first_reported,
        last_reported_at=last_reported,
        created_by=actor.id,
    )
    db.session.add(ticket)
    db.session.flush()

    for index, report in enumerate(reports):
        db.session.add(
            TicketReport(
                ticket_id=ticket.id,
                report_id=report.id,
                linked_by=actor.id,
                is_primary=index == 0,
            )
        )
        report.status = ReportStatus.LINKED_TO_TICKET
        notification_service.notify(
            report.reporter_id,
            title=(
                f"Report {report.reference_code} merged into ticket {ticket.ticket_number}"
                if index > 0
                else "Your report was linked to a maintenance ticket"
            ),
            body=(
                f"Your report {report.reference_code} was merged with other observations under ticket {ticket.ticket_number}."
                if index > 0
                else f"Report {report.reference_code} is now tracked under ticket {ticket.ticket_number}."
            ),
            type=NotificationType.REPORT_UPDATE,
            event_type="report_merged" if index > 0 else "ticket_created",
            metadata={"ticket_number": ticket.ticket_number, "reference_code": report.reference_code, "merged": index > 0},
            entity_type="ticket",
            entity_id=str(ticket.id),
        )

    # Persist the explainable scoring record (factor values, weights, version, timestamp).
    saved_score = scoring_service.apply_score_to_ticket(ticket, trigger="manual_ticket_created")
    if priority is not None:
        ticket.priority = TicketPriority(priority)
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)

    db.session.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=None,
            to_status=TicketStatus.OPEN,
            changed_by=actor.id,
            reason="Ticket created",
            details={
                "priority_score": saved_score["score"],
                "priority": ticket.priority.value,
                "scoring_configuration_version": saved_score["configuration_version"],
                "factor_scores": {entry["factor_key"]: entry["normalized"] for entry in saved_score["factors"]},
            },
        )
    )
    audit_service.log(
        "ticket.create", entity_type="ticket", entity_id=str(ticket.id),
        details={
            "ticket_number": ticket.ticket_number,
            "priority": ticket.priority.value,
            "priority_score": saved_score["score"],
            "linked_reports": len(reports),
        },
    )
    db.session.commit()
    return get_ticket(actor, ticket.id)


def _parse_datetime(value: str | None) -> datetime | None:
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise ValidationError("Use an ISO date or date-time value.", details=[{"field": "date", "message": "Invalid date."}])
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _date_bound(value: str | None, *, end: bool = False) -> datetime | None:
    parsed = _parse_datetime(value)
    if parsed is not None and len(str(value).strip()) <= 10 and end:
        parsed = parsed.replace(hour=23, minute=59, second=59, microsecond=999999)
    return parsed


def list_tickets(actor, *, status: str | None = None, priority: str | None = None,
                 jurisdiction_id: str | None = None, search: str | None = None,
                 damage_type: str | None = None, date_from: str | None = None,
                 date_to: str | None = None, sort: str | None = None, order: str | None = None,
                 page: int = 1, per_page: int = 20) -> tuple[list[DamageTicket], int]:
    conditions = [DamageTicket.deleted_at.is_(None)]
    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            return [], 0
        if jurisdiction_id and coerce_uuid(jurisdiction_id, "jurisdiction_id") != actor.jurisdiction_id:
            raise AuthorizationError("This ticket belongs to another jurisdiction.")
        conditions.append(DamageTicket.jurisdiction_id == actor.jurisdiction_id)
    elif role == "admin":
        if jurisdiction_id:
            conditions.append(DamageTicket.jurisdiction_id == coerce_uuid(jurisdiction_id, "jurisdiction_id"))
    else:
        raise AuthorizationError("This action is not allowed for your role.")

    if status:
        try:
            conditions.append(DamageTicket.status == TicketStatus(status))
        except ValueError:
            raise ValidationError("Invalid status filter.")
    if priority:
        try:
            conditions.append(DamageTicket.priority == TicketPriority(priority))
        except ValueError:
            raise ValidationError("Invalid priority filter.")
    if damage_type:
        try:
            conditions.append(DamageTicket.damage_type == DamageType(damage_type))
        except ValueError:
            raise ValidationError("Invalid damage_type filter.")
    if date_from:
        conditions.append(DamageTicket.created_at >= _date_bound(date_from))
    if date_to:
        conditions.append(DamageTicket.created_at <= _date_bound(date_to, end=True))
    if search:
        pattern = f"%{search.strip()}%"
        conditions.append(or_(DamageTicket.ticket_number.ilike(pattern), DamageTicket.title.ilike(pattern)))

    sort_key = (sort or "priority").strip().lower()
    descending = (order or "").strip().lower() != "asc"
    if sort_key in ("priority", "priority_score"):
        rank = case(
            (DamageTicket.priority == TicketPriority.CRITICAL, 4),
            (DamageTicket.priority == TicketPriority.HIGH, 3),
            (DamageTicket.priority == TicketPriority.MEDIUM, 2),
            (DamageTicket.priority == TicketPriority.LOW, 1),
            else_=0,
        )
        ordering = [rank.desc() if descending else rank.asc()]
        ordering.append(DamageTicket.priority_score.desc().nullslast() if descending else DamageTicket.priority_score.asc().nullsfirst())
        ordering.extend([DamageTicket.created_at.asc(), DamageTicket.id.asc()])
    elif sort_key == "pending":
        pending_since = func.coalesce(DamageTicket.first_reported_at, DamageTicket.created_at)
        ordering = [pending_since.asc() if descending else pending_since.desc(), DamageTicket.priority_score.desc().nullslast()]
    elif sort_key == "created":
        ordering = [DamageTicket.created_at.desc() if descending else DamageTicket.created_at.asc(), DamageTicket.id.asc()]
    elif sort_key == "updated":
        ordering = [DamageTicket.updated_at.desc() if descending else DamageTicket.updated_at.asc(), DamageTicket.id.asc()]
    elif sort_key == "reports":
        ordering = [DamageTicket.unique_reporter_count.desc() if descending else DamageTicket.unique_reporter_count.asc(), DamageTicket.id.asc()]
    elif sort_key == "status":
        ordering = [DamageTicket.status.asc() if descending else DamageTicket.status.desc(), DamageTicket.created_at.desc()]
    elif sort_key == "severity":
        ordering = [DamageTicket.verified_severity.desc().nullslast() if descending else DamageTicket.verified_severity.asc().nullsfirst(), DamageTicket.id.asc()]
    else:
        raise ValidationError("Invalid sort field.")

    total = db.session.scalar(select(func.count()).select_from(DamageTicket).where(*conditions)) or 0
    items = db.session.scalars(
        select(DamageTicket)
        .options(
            selectinload(DamageTicket.jurisdiction),
            selectinload(DamageTicket.road_segment),
            selectinload(DamageTicket.assignments).selectinload(TicketAssignment.assignee),
            selectinload(DamageTicket.assignments).selectinload(TicketAssignment.team),
        )
        .where(*conditions)
        .order_by(*ordering)
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()
    return list(items), total


def update_ticket(actor, ticket_id, payload: dict) -> DamageTicket:
    ticket = get_ticket(actor, ticket_id, for_update=True)
    role = role_value(actor.role)
    before = {
        "title": ticket.title,
        "damage_type": ticket.damage_type.value if ticket.damage_type else None,
        "priority": ticket.priority.value if ticket.priority else None,
        "verified_severity": ticket.verified_severity.value if ticket.verified_severity else None,
        "road_segment_id": str(ticket.road_segment_id) if ticket.road_segment_id else None,
    }
    validator = Validator(payload)
    title = validator.string("title", min_len=3, max_len=200) if "title" in payload else None
    description = validator.string("description", max_len=5000) if "description" in payload else None
    damage_type = validator.enum("damage_type", DamageType) if "damage_type" in payload else None
    priority = validator.enum("priority", TicketPriority) if "priority" in payload else None
    verified_severity = validator.enum("verified_severity", SeverityLevel) if "verified_severity" in payload else None
    road_segment_id = validator.uuid("road_segment_id") if "road_segment_id" in payload else None
    jurisdiction_id = validator.uuid("jurisdiction_id") if ("jurisdiction_id" in payload and role == "admin") else None
    recalculate = bool(validator.boolean("recalculate_priority", default=False))
    has_coordinates = "latitude" in payload or "longitude" in payload
    latitude = validator.latitude(required=False) if has_coordinates else None
    longitude = validator.longitude(required=False) if has_coordinates else None
    validator.validate()

    if has_coordinates and (latitude is None or longitude is None):
        raise ValidationError("latitude and longitude must be provided together.")

    if jurisdiction_id and jurisdiction_id != ticket.jurisdiction_id:
        new_jurisdiction = db.session.scalar(
            select(Jurisdiction).where(Jurisdiction.id == jurisdiction_id, Jurisdiction.deleted_at.is_(None))
        )
        if new_jurisdiction is None:
            raise ValidationError("The selected jurisdiction does not exist.")
        ticket.jurisdiction_id = new_jurisdiction.id
        if ticket.road_segment_id:
            segment = db.session.get(RoadSegment, ticket.road_segment_id)
            if segment is None or segment.jurisdiction_id != new_jurisdiction.id:
                ticket.road_segment_id = None

    if "road_segment_id" in payload:
        if road_segment_id is None:
            ticket.road_segment_id = None
        else:
            segment = db.session.scalar(
                select(RoadSegment).where(RoadSegment.id == road_segment_id, RoadSegment.deleted_at.is_(None))
            )
            if segment is None:
                raise ValidationError("The selected road segment does not exist.")
            if segment.jurisdiction_id != ticket.jurisdiction_id:
                raise ValidationError("The road segment does not belong to the ticket's jurisdiction.")
            ticket.road_segment_id = segment.id

    if title is not None:
        ticket.title = title
    if description is not None:
        ticket.description = description
    if damage_type is not None:
        ticket.damage_type = DamageType(damage_type)
    if "verified_severity" in payload:
        ticket.verified_severity = SeverityLevel(verified_severity) if verified_severity else None
    if has_coordinates:
        ticket.location = make_point(latitude, longitude)

    score_inputs_touched = (
        any(key in payload for key in ("damage_type", "verified_severity", "road_segment_id", "recalculate_priority"))
        or recalculate
    )
    if score_inputs_touched:
        score = scoring_service.apply_score_to_ticket(ticket, trigger="ticket_updated")
        if priority is None:
            ticket.priority = score["priority"]
        scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)

    if priority is not None:
        ticket.priority = TicketPriority(priority)
        scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)

    after = {
        "title": ticket.title,
        "damage_type": ticket.damage_type.value if ticket.damage_type else None,
        "priority": ticket.priority.value if ticket.priority else None,
        "verified_severity": ticket.verified_severity.value if ticket.verified_severity else None,
        "road_segment_id": str(ticket.road_segment_id) if ticket.road_segment_id else None,
    }
    changes = {
        key: {"from": before[key], "to": after[key]}
        for key in before
        if before[key] != after[key]
    }
    audit_service.log(
        "ticket.update", entity_type="ticket", entity_id=str(ticket.id),
        details={"changed_fields": sorted(payload.keys()), "changes": changes},
    )
    db.session.commit()
    return get_ticket(actor, ticket.id)


def change_status(actor, ticket_id, payload: dict) -> DamageTicket:
    validator = Validator(payload)
    status_raw = validator.enum("status", TicketStatus, required=True)
    reason = validator.string("reason", max_len=255)
    validator.validate()

    ticket = get_ticket(actor, ticket_id, for_update=True)
    new_status = TicketStatus(status_raw)
    current = ticket.status
    if new_status == current:
        raise ValidationError(f"The ticket is already in status '{current.value}'.")
    if new_status not in TICKET_STATUS_TRANSITIONS.get(current, ()):
        raise ValidationError(f"A ticket cannot move from '{current.value}' to '{new_status.value}'.")

    # Every transition records a responsible user, a timestamp and a reason.
    recorded_reason = (reason or f"Status changed from {current.value} to {new_status.value}").strip()
    now = utcnow()

    # Verification workflow guards.
    if new_status == TicketStatus.REPAIR_SUBMITTED:
        if ticket.status == TicketStatus.REPAIR_SUBMITTED:
            pass
        elif not any(not item.is_deleted for item in (ticket.evidence or [])):
            raise ConflictError("Upload after-repair photographic evidence before submitting a repair.")
    if new_status == TicketStatus.UNDER_VERIFICATION:
        if not any(not item.is_deleted for item in (ticket.evidence or [])):
            raise ConflictError("Upload after-repair photographic evidence before verification.")
    if new_status == TicketStatus.APPROVED:
        from app.services import repair_service

        latest = repair_service.latest_after_evidence(ticket)
        if latest is None:
            raise ConflictError("After-repair evidence is required before approval.")
        failures = repair_service._validate_evidence_for_approval(latest)
        if failures:
            raise ConflictError("Repair verification fails: " + "; ".join(failures))
        latest.verification_status = "verified"
        latest.reviewed_by = actor.id
        latest.reviewed_at = now
        latest.review_reason = recorded_reason
        ticket.approved_at = now
    if new_status == TicketStatus.CLOSED and current == TicketStatus.APPROVED:
        from app.services import repair_service

        latest = repair_service.latest_after_evidence(ticket)
        failures = repair_service._validate_evidence_for_approval(latest) if latest is not None else ["No approved evidence found."]
        if failures:
            raise ConflictError("Repair verification is incomplete: " + "; ".join(failures))
        ticket.closed_at = now

    reopened_transition = new_status == TicketStatus.REOPENED or (
        current in (TicketStatus.RESOLVED, TicketStatus.CLOSED, TicketStatus.REJECTED)
        and new_status in (TicketStatus.IN_PROGRESS, TicketStatus.REOPENED)
    )
    ticket.status = new_status
    if new_status == TicketStatus.RESOLVED:
        ticket.resolved_at = now
    if new_status == TicketStatus.REPAIR_SUBMITTED:
        ticket.repair_submitted_at = ticket.repair_submitted_at or now
    if new_status == TicketStatus.UNDER_VERIFICATION:
        ticket.verification_started_at = ticket.verification_started_at or now
    if new_status == TicketStatus.CLOSED:
        ticket.closed_at = ticket.closed_at or now
        if ticket.resolved_at is None:
            ticket.resolved_at = now
    if reopened_transition:
        ticket.reopened_at = now
        ticket.reopen_count = (ticket.reopen_count or 0) + 1
        ticket.approved_at = None
        ticket.closed_at = None

    for link in ticket.report_links:
        report = link.report
        if report is None:
            continue
        if new_status in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
            report.status = ReportStatus.RESOLVED
        elif new_status == TicketStatus.REJECTED:
            report.status = ReportStatus.REJECTED
        elif new_status == TicketStatus.REOPENED:
            report.status = ReportStatus.LINKED_TO_TICKET

    active = ticket.active_assignment()
    if active is not None:
        if new_status == TicketStatus.IN_PROGRESS and active.status == AssignmentStatus.ASSIGNED:
            active.status = AssignmentStatus.ACCEPTED
            active.accepted_at = active.accepted_at or now
        elif new_status in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
            active.status = AssignmentStatus.COMPLETED
            active.completed_at = now
        elif new_status in (TicketStatus.TRIAGED, TicketStatus.REJECTED) and active.is_active:
            active.status = AssignmentStatus.CANCELLED

    db.session.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=current,
            to_status=new_status,
            changed_by=actor.id,
            reason=recorded_reason[:255],
            details={"recorded_reason": recorded_reason},
        )
    )
    for link in ticket.report_links:
        if link.report is None:
            continue
        if new_status == TicketStatus.REOPENED or (
            new_status == TicketStatus.IN_PROGRESS and current in (TicketStatus.RESOLVED, TicketStatus.CLOSED)
        ):
            event_type = "ticket_reopened"
        elif new_status == TicketStatus.IN_PROGRESS:
            event_type = "repair_started"
        elif new_status == TicketStatus.REPAIR_SUBMITTED:
            event_type = "repair_completed"
        elif new_status == TicketStatus.APPROVED:
            event_type = "repair_approved"
        elif new_status == TicketStatus.RESOLVED:
            event_type = "repair_completed"
        elif new_status == TicketStatus.CLOSED:
            event_type = "ticket_closed"
        else:
            event_type = "ticket_update"
        notification_service.notify(
            link.report.reporter_id,
            title=f"Ticket {ticket.ticket_number} is now {new_status.value.replace('_', ' ')}",
            body=recorded_reason,
            type=NotificationType.TICKET_UPDATE,
            event_type=event_type,
            metadata={"ticket_number": ticket.ticket_number, "from_status": current.value, "to_status": new_status.value},
            entity_type="ticket",
            entity_id=str(ticket.id),
        )
    if reopened_transition:
        notification_service.notify_authorities(
            ticket.jurisdiction_id,
            title=f"Ticket {ticket.ticket_number} was reopened",
            body=recorded_reason,
            event_type="ticket_reopened",
            entity_type="ticket",
            entity_id=str(ticket.id),
            metadata={"ticket_number": ticket.ticket_number, "ticket_id": str(ticket.id)},
        )
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)
    audit_service.log(
        "ticket.status_change", entity_type="ticket", entity_id=str(ticket.id),
        details={
            "from": current.value,
            "to": new_status.value,
            "reason": recorded_reason,
            "responsible_user_id": str(actor.id),
            "occurred_at": iso(now),
        },
    )
    db.session.commit()
    return get_ticket(actor, ticket.id)


def assign_ticket(actor, ticket_id, payload: dict) -> DamageTicket:
    validator = Validator(payload)
    assignee_id = validator.uuid("assignee_id")
    team_id = validator.uuid("team_id")
    notes = validator.string("notes", max_len=1000)
    reason = validator.string("reassign_reason", max_len=255) or validator.string("reason", max_len=255)
    expected_raw = validator.string("expected_completion_date", max_len=64) or validator.string("expected_completion_at", max_len=64)
    validator.validate()

    ticket = get_ticket(actor, ticket_id, for_update=True)
    if ticket.status in TERMINAL_STATUSES:
        raise ValidationError(f"A ticket in status '{ticket.status.value}' cannot be assigned.")
    if not assignee_id and not team_id:
        raise ValidationError("Provide assignee_id or team_id.")

    team = None
    if team_id:
        team = db.session.scalar(
            select(RepairTeam)
            .options(selectinload(RepairTeam.lead_user))
            .where(RepairTeam.id == team_id, RepairTeam.deleted_at.is_(None))
        )
        if team is None or not team.is_active:
            raise ValidationError("The selected repair team does not exist or is inactive.")
        if team.jurisdiction_id != ticket.jurisdiction_id:
            raise ValidationError("The repair team belongs to a different jurisdiction.")
        assignee = team.lead_user
        if assignee is None or assignee.is_deleted or not assignee.is_active or role_value(assignee.role) != "authority":
            raise ValidationError("The repair team has no active authority lead user.")
    else:
        assignee = db.session.get(User, assignee_id)
        if assignee is None or assignee.is_deleted or not assignee.is_active or role_value(assignee.role) != "authority":
            raise ValidationError("The assignee must be an active authority user.")
    if assignee.jurisdiction_id != ticket.jurisdiction_id:
        raise ValidationError("The assignee belongs to a different jurisdiction.")

    expected_completion_at = _parse_datetime(expected_raw) if expected_raw else None
    active = ticket.active_assignment()
    reassigned = active is not None
    previous_assignment_id = str(active.id) if active else None
    if reassigned:
        if not reason:
            raise ConflictError(
                "This ticket already has an active assignment. Provide a reason to reassign it."
            )
        active.status = AssignmentStatus.CANCELLED
        active.reason = reason[:255]
        active.notes = active.notes or notes

    assignment = TicketAssignment(
        ticket_id=ticket.id,
        assignee_id=assignee.id,
        team_id=team.id if team else None,
        assigned_by=actor.id,
        status=AssignmentStatus.ASSIGNED,
        notes=notes,
        reason=reason,
        expected_completion_at=expected_completion_at,
    )
    db.session.add(assignment)
    if reassigned:
        db.session.add(
            TicketStatusHistory(
                ticket_id=ticket.id,
                from_status=ticket.status,
                to_status=ticket.status,
                changed_by=actor.id,
                reason=f"Ticket reassigned: {reason}"[:255],
                details={
                    "previous_assignment_id": previous_assignment_id,
                    "assignee_id": str(assignee.id),
                    "team_id": str(team.id) if team else None,
                    "reason": reason,
                },
            )
        )
    elif ticket.status in (TicketStatus.OPEN, TicketStatus.TRIAGED):
        previous = ticket.status
        ticket.status = TicketStatus.ASSIGNED
        db.session.add(
            TicketStatusHistory(
                ticket_id=ticket.id,
                from_status=previous,
                to_status=TicketStatus.ASSIGNED,
                changed_by=actor.id,
                reason="Ticket assigned",
            )
        )
    notification_service.notify(
        assignee.id,
        title="A maintenance ticket was assigned to you",
        body=f"Ticket {ticket.ticket_number}: {ticket.title}",
        type=NotificationType.ASSIGNMENT,
        event_type="repair_assigned",
        entity_type="ticket",
        entity_id=str(ticket.id),
    )
    if reassigned and active is not None and active.assignee_id != assignee.id:
        notification_service.notify(
            active.assignee_id,
            title=f"Assignment for ticket {ticket.ticket_number} was reassigned",
            body=reason,
            type=NotificationType.ASSIGNMENT,
            event_type="repair_reassigned",
            entity_type="ticket",
            entity_id=str(ticket.id),
        )
    for link in ticket.report_links:
        if link.report is None:
            continue
        notification_service.notify(
            link.report.reporter_id,
            title=f"Repair assigned for ticket {ticket.ticket_number}",
            body="A maintenance crew has been assigned to inspect and repair the reported road damage.",
            type=NotificationType.TICKET_UPDATE,
            event_type="repair_assigned",
            metadata={"ticket_number": ticket.ticket_number},
            entity_type="ticket",
            entity_id=str(ticket.id),
        )
    audit_service.log(
        "ticket.reassign" if reassigned else "ticket.assign",
        entity_type="ticket",
        entity_id=str(ticket.id),
        details={
            "assignee_id": str(assignee.id),
            "team_id": str(team.id) if team else None,
            "assignment_id": str(assignment.id),
            "expected_completion_at": iso(expected_completion_at),
            "reason": reason,
            "previous_assignment_id": previous_assignment_id,
        },
    )
    db.session.commit()
    return get_ticket(actor, ticket.id)


def update_assignment(actor, ticket_id, assignment_id, payload: dict) -> DamageTicket:
    validator = Validator(payload)
    status_raw = validator.enum("status", AssignmentStatus, required=True)
    notes = validator.string("notes", max_len=1000) if "notes" in payload else None
    reason = validator.string("reason", max_len=255) if "reason" in payload else None
    validator.validate()

    target = AssignmentStatus(status_raw)
    if target not in (AssignmentStatus.ACCEPTED, AssignmentStatus.COMPLETED, AssignmentStatus.CANCELLED):
        raise ValidationError("An assignment can only be set to accepted, completed or cancelled.")

    ticket = get_ticket(actor, ticket_id, for_update=True)
    assignment = next((item for item in ticket.assignments if str(item.id) == str(assignment_id)), None)
    if assignment is None:
        raise NotFoundError("Assignment not found.")

    role = role_value(actor.role)
    now = utcnow()
    if target == AssignmentStatus.ACCEPTED:
        if assignment.status != AssignmentStatus.ASSIGNED:
            raise ValidationError("Only a newly assigned ticket can be accepted.")
        if assignment.assignee_id != actor.id and role != "admin":
            raise AuthorizationError("Only the assignee can accept this assignment.")
        assignment.status = AssignmentStatus.ACCEPTED
        assignment.accepted_at = now
        if ticket.status == TicketStatus.ASSIGNED:
            db.session.add(
                TicketStatusHistory(
                    ticket_id=ticket.id,
                    from_status=TicketStatus.ASSIGNED,
                    to_status=TicketStatus.IN_PROGRESS,
                    changed_by=actor.id,
                    reason="Assignment accepted",
                )
            )
            ticket.status = TicketStatus.IN_PROGRESS
    elif target == AssignmentStatus.COMPLETED:
        if assignment.status not in (AssignmentStatus.ASSIGNED, AssignmentStatus.ACCEPTED):
            raise ValidationError("Only an active assignment can be completed.")
        if assignment.assignee_id != actor.id and role != "admin" and not (
            role == "authority" and actor.jurisdiction_id == ticket.jurisdiction_id
        ):
            raise AuthorizationError("You cannot complete this assignment.")
        assignment.status = AssignmentStatus.COMPLETED
        assignment.completed_at = now
    elif target == AssignmentStatus.CANCELLED:
        if assignment.status not in (AssignmentStatus.ASSIGNED, AssignmentStatus.ACCEPTED):
            raise ValidationError("Only an active assignment can be cancelled.")
        if not (
            assignment.assignee_id == actor.id
            or role == "admin"
            or (role == "authority" and actor.jurisdiction_id == ticket.jurisdiction_id)
        ):
            raise AuthorizationError("You cannot cancel this assignment.")
        assignment.status = AssignmentStatus.CANCELLED
        if reason:
            assignment.reason = reason[:255]
        if ticket.status == TicketStatus.ASSIGNED:
            db.session.add(
                TicketStatusHistory(
                    ticket_id=ticket.id,
                    from_status=TicketStatus.ASSIGNED,
                    to_status=TicketStatus.TRIAGED,
                    changed_by=actor.id,
                    reason="Assignment cancelled",
                )
            )
            ticket.status = TicketStatus.TRIAGED
        notification_service.notify(
            assignment.assignee_id,
            title=f"Assignment for ticket {ticket.ticket_number} was cancelled",
            type=NotificationType.ASSIGNMENT,
            entity_type="ticket",
            entity_id=str(ticket.id),
        )

    if notes is not None:
        assignment.notes = notes

    audit_service.log(
        "ticket.assignment_update", entity_type="ticket", entity_id=str(ticket.id),
        details={"assignment_id": str(assignment.id), "status": assignment.status.value, "reason": reason},
    )
    db.session.commit()
    return get_ticket(actor, ticket.id)


def add_evidence(actor, ticket_id, file_storage, *, evidence_type: str | None = None, note: str | None = None,
                 payload: dict | None = None) -> dict:
    # After-repair photos with GPS metadata use the full verification workflow.
    if payload and any(key in payload for key in ("latitude", "longitude", "gps_accuracy_m")):
        from app.services import repair_service

        merged = dict(payload)
        if note is not None and "note" not in merged:
            merged["note"] = note
        return repair_service.upload_after_repair_evidence(actor, ticket_id, file_storage, merged)
    ticket = get_ticket(actor, ticket_id, for_update=True)
    validator = Validator({"evidence_type": evidence_type, "note": note})
    resolved_type = validator.enum("evidence_type", EvidenceType, default=EvidenceType.COMPLETION.value)
    resolved_note = validator.string("note", max_len=1000)
    validator.validate()

    metadata = storage_service.upload_image(file_storage, folder=f"tickets/{ticket.id}/evidence")
    active = ticket.active_assignment()
    # RepairEvidence has no width/height columns; pick only the fields it stores.
    evidence_metadata = {
        key: metadata[key]
        for key in ("storage_provider", "storage_path", "original_filename", "mime_type", "size_bytes", "checksum_sha256")
    }
    evidence = RepairEvidence(
        ticket_id=ticket.id,
        assignment_id=active.id if active else None,
        uploaded_by=actor.id,
        evidence_type=EvidenceType(resolved_type),
        note=resolved_note,
        **evidence_metadata,
    )
    db.session.add(evidence)
    audit_service.log(
        "ticket.evidence_added", entity_type="ticket", entity_id=str(ticket.id),
        details={"evidence_type": resolved_type, "storage_provider": metadata["storage_provider"]},
    )
    db.session.commit()
    data = evidence.to_dict()
    data["url"] = storage_service.get_image_url(evidence.storage_provider, evidence.storage_path)
    return data


def link_reports_to_ticket(actor, ticket_id, payload: dict) -> DamageTicket:
    """Merge additional citizen reports into an existing maintenance ticket."""
    validator = Validator(payload)
    report_ids = validator.list_of("report_ids", item_type=str, required=True, max_items=50)
    note = validator.string("note", max_len=255)
    validator.validate()

    ticket = get_ticket(actor, ticket_id, for_update=True)
    if ticket.status in (TicketStatus.CLOSED, TicketStatus.REJECTED):
        raise ConflictError("Reports cannot be merged into a closed or rejected ticket.")
    reports = _validate_report_ids(report_ids or [], ticket.jurisdiction_id)
    if not reports:
        raise ValidationError("Select at least one report to link.")

    now = utcnow()
    for report in reports:
        db.session.add(
            TicketReport(
                ticket_id=ticket.id,
                report_id=report.id,
                linked_by=actor.id,
                is_primary=False,
                note=note,
            )
        )
        report.status = ReportStatus.LINKED_TO_TICKET
        ticket.report_count = (ticket.report_count or 0) + 1
        ticket.unique_reporter_count = len(
            {
                link.report.reporter_id
                for link in ticket.report_links
                if link.report is not None
            }
            | {report.reporter_id}
        )
        if report.submitted_at is not None:
            if ticket.first_reported_at is None or report.submitted_at < ticket.first_reported_at:
                ticket.first_reported_at = report.submitted_at
            if ticket.last_reported_at is None or report.submitted_at > ticket.last_reported_at:
                ticket.last_reported_at = report.submitted_at
        notification_service.notify(
            report.reporter_id,
            title=f"Report {report.reference_code} merged into ticket {ticket.ticket_number}",
            body=note or f"Your report was merged into an existing maintenance ticket ({ticket.ticket_number}) tracking the same damage.",
            type=NotificationType.REPORT_UPDATE,
            event_type="report_merged",
            metadata={"ticket_number": ticket.ticket_number, "reference_code": report.reference_code, "merged": True},
            entity_type="ticket",
            entity_id=str(ticket.id),
        )

    db.session.flush()
    scoring_service.apply_score_to_ticket(ticket, trigger="reports_merged")
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)
    db.session.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=ticket.status,
            to_status=ticket.status,
            changed_by=actor.id,
            reason=note or f"{len(reports)} report(s) merged into this ticket",
            details={"merged_report_codes": [report.reference_code for report in reports]},
        )
    )
    audit_service.log(
        "ticket.reports_merged",
        entity_type="ticket",
        entity_id=str(ticket.id),
        details={"merged_count": len(reports), "report_ids": [str(report.id) for report in reports]},
    )
    db.session.commit()
    return get_ticket(actor, ticket.id)


def _build_citizen_timeline(ticket: DamageTicket, citizen_reports: list[Report]) -> list[dict]:
    """Build the 7-stage citizen-facing ticket timeline."""
    history = list(ticket.status_history or [])
    status_times: dict[str, str | None] = {}
    for entry in history:
        key = entry.to_status.value if entry.to_status else None
        if key and key not in status_times:
            status_times[key] = entry.changed_at.isoformat() if entry.changed_at else None

    first_report = min(citizen_reports, key=lambda r: r.submitted_at) if citizen_reports else None
    submitted_at = first_report.submitted_at.isoformat() if (first_report and first_report.submitted_at) else (
        ticket.first_reported_at.isoformat() if ticket.first_reported_at else None
    )

    ai_completed = any(
        r.processing_status and r.processing_status.value in ("completed", "failed")
        for r in citizen_reports
    )
    ai_in_progress = any(
        r.processing_status and r.processing_status.value in ("queued", "processing")
        for r in citizen_reports
    )
    ai_state = "completed" if ai_completed else ("current" if ai_in_progress else "completed")

    rank = {
        TicketStatus.OPEN: 2,
        TicketStatus.TRIAGED: 2,
        TicketStatus.ASSIGNED: 3,
        TicketStatus.IN_PROGRESS: 4,
        TicketStatus.REOPENED: 4,
        TicketStatus.REPAIR_SUBMITTED: 5,
        TicketStatus.UNDER_VERIFICATION: 5,
        TicketStatus.APPROVED: 5,
        TicketStatus.RESOLVED: 5,
        TicketStatus.CLOSED: 6,
        TicketStatus.REJECTED: -1,
    }.get(ticket.status, 2)

    has_assignment = bool(ticket.assignments)
    if rank < 0:
        rank = 2

    def _step_state(step_idx: int) -> str:
        if step_idx < rank:
            return "completed"
        if step_idx == rank:
            return "current"
        return "pending"

    return [
        {"key": "submitted", "state": "completed", "timestamp": submitted_at},
        {"key": "ai_processing", "state": ai_state, "timestamp": first_report.updated_at.isoformat() if (first_report and ai_completed and first_report.updated_at) else None},
        {"key": "verified", "state": _step_state(2), "timestamp": status_times.get("triaged") or status_times.get("open") or (ticket.created_at.isoformat() if ticket.created_at else None)},
        {"key": "assigned", "state": "completed" if (has_assignment and rank >= 3) else _step_state(3), "timestamp": status_times.get("assigned")},
        {"key": "repair_in_progress", "state": _step_state(4), "timestamp": status_times.get("in_progress")},
        {
            "key": "repair_submitted",
            "state": _step_state(5),
            "timestamp": status_times.get("repair_submitted")
            or status_times.get("resolved")
            or (ticket.repair_submitted_at.isoformat() if ticket.repair_submitted_at else None)
            or (ticket.resolved_at.isoformat() if ticket.resolved_at else None),
        },
        {"key": "closed", "state": "completed" if ticket.status == TicketStatus.CLOSED else "pending", "timestamp": status_times.get("closed")},
    ]


def get_ticket_tracking(actor, ticket_id) -> dict:
    """Return a sanitized ticket tracking view for linked citizens, or authorized staff."""
    ticket = db.session.scalar(
        select(DamageTicket).options(*_ticket_loaders()).where(
            DamageTicket.id == coerce_uuid(ticket_id, "ticket_id"), DamageTicket.deleted_at.is_(None)
        )
    )
    if ticket is None:
        raise NotFoundError("Ticket not found.")

    role = role_value(actor.role)
    linked_user_reports: list[Report] = []
    if role == "citizen":
        linked_user_reports = [
            link.report for link in ticket.report_links
            if link.report is not None and link.report.reporter_id == actor.id and link.report.deleted_at is None
        ]
        if not linked_user_reports:
            raise AuthorizationError("You can only track tickets linked to your own reports.")
    else:
        _assert_ticket_access(actor, ticket)
        linked_user_reports = [
            link.report for link in ticket.report_links if link.report is not None and link.report.deleted_at is None
        ]

    active = ticket.active_assignment()
    my_report_links = [
        {
            "id": str(link.report.id),
            "reference_code": link.report.reference_code,
            "status": link.report.status.value if link.report.status else None,
            "processing_status": link.report.processing_status.value if link.report.processing_status else None,
            "is_primary": bool(link.is_primary),
            "is_merged": bool(not link.is_primary and (ticket.report_count or 0) > 1),
            "submitted_at": link.report.submitted_at.isoformat() if link.report.submitted_at else None,
        }
        for link in ticket.report_links
        if link.report is not None and link.report in linked_user_reports
    ]
    evidence_items = []
    for item in ticket.evidence or []:
        if item.is_deleted:
            continue
        evidence_items.append(
            {
                "id": str(item.id),
                "evidence_type": item.evidence_type.value if item.evidence_type else None,
                "note": item.note,
                "verification_status": item.verification_status,
                "location_verified": bool(item.location_verified),
                "location_distance_m": item.location_distance_m,
                "gps_accuracy_m": item.gps_accuracy_m,
                "duplicate_detected": bool(item.duplicate_detected),
                "captured_at": item.captured_at.isoformat() if item.captured_at else None,
                "created_at": item.created_at.isoformat() if item.created_at else None,
                "url": storage_service.get_image_url(item.storage_provider, item.storage_path),
            }
        )
    updates = [
        {
            "id": str(entry.id),
            "from_status": entry.from_status.value if entry.from_status else None,
            "to_status": entry.to_status.value if entry.to_status else None,
            "reason": entry.reason,
            "changed_at": entry.changed_at.isoformat() if entry.changed_at else None,
            "actor_role": role_value(entry.changed_by_user.role) if entry.changed_by_user else "system",
        }
        for entry in (ticket.status_history or [])
    ]
    feedback_items = [
        item.to_dict() for item in (ticket.feedback or [])
        if role != "citizen" or item.user_id == actor.id
    ]
    return {
        "id": str(ticket.id),
        "ticket_number": ticket.ticket_number,
        "title": ticket.title,
        "description": ticket.description,
        "status": ticket.status.value if ticket.status else None,
        "priority": ticket.priority.value if ticket.priority else None,
        "damage_type": ticket.damage_type.value if ticket.damage_type else None,
        "jurisdiction": ticket.jurisdiction.to_summary() if ticket.jurisdiction else None,
        "location": ticket.location.to_dict() if hasattr(ticket.location, "to_dict") else None,
        "report_count": ticket.report_count or len(ticket.report_links),
        "is_merged_ticket": (ticket.report_count or len(ticket.report_links)) > 1,
        "assigned_team": "Assigned field crew" if active else None,
        "sla_due_at": ticket.sla_due_at.isoformat() if ticket.sla_due_at else None,
        "resolved_at": ticket.resolved_at.isoformat() if ticket.resolved_at else None,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
        "timeline": _build_citizen_timeline(ticket, linked_user_reports),
        "authority_updates": updates,
        "repair_evidence": evidence_items,
        "my_reports": my_report_links,
        "feedback": feedback_items,
        "can_submit_feedback": role == "citizen" and ticket.status in (
            TicketStatus.REPAIR_SUBMITTED,
            TicketStatus.UNDER_VERIFICATION,
            TicketStatus.APPROVED,
            TicketStatus.RESOLVED,
        ),
    }


def submit_citizen_feedback(user, ticket_id, payload: dict) -> dict:
    """Allow a linked citizen to confirm or dispute a submitted repair.

    IMPORTANT: A citizen confirmation alone NEVER closes a ticket. An authority
    must review the feedback and transition the ticket to closed or reopened.
    """
    validator = Validator(payload)
    feedback_type = validator.string(
        "feedback_type", required=True, choices=["confirm_repair", "dispute_repair", "comment"]
    )
    comment = validator.string(
        "comment", required=(feedback_type in ("dispute_repair", "comment")), min_len=3, max_len=1000
    )
    validator.validate()

    ticket = db.session.scalar(
        select(DamageTicket).options(*_ticket_loaders()).where(
            DamageTicket.id == coerce_uuid(ticket_id, "ticket_id"), DamageTicket.deleted_at.is_(None)
        )
    )
    if ticket is None:
        raise NotFoundError("Ticket not found.")

    linked_report = next(
        (link.report for link in ticket.report_links if link.report is not None and link.report.reporter_id == user.id),
        None,
    )
    if linked_report is None:
        raise AuthorizationError("You can only provide feedback on tickets linked to your own reports.")
    if ticket.status not in (
        TicketStatus.REPAIR_SUBMITTED,
        TicketStatus.UNDER_VERIFICATION,
        TicketStatus.APPROVED,
        TicketStatus.RESOLVED,
    ):
        raise ConflictError("Repair feedback can only be submitted once a repair has been submitted for review.")

    feedback = CitizenTicketFeedback(
        ticket_id=ticket.id,
        report_id=linked_report.id,
        user_id=user.id,
        feedback_type=feedback_type,
        comment=comment,
    )
    db.session.add(feedback)
    db.session.flush()

    if feedback_type == "comment":
        db.session.add(
            TicketStatusHistory(
                ticket_id=ticket.id,
                from_status=ticket.status,
                to_status=ticket.status,
                changed_by=user.id,
                reason=f"Citizen comment: {comment}"[:255],
                details={"feedback_id": str(feedback.id), "feedback_type": feedback_type},
            )
        )
        officers = db.session.scalars(
            select(User).where(
                User.jurisdiction_id == ticket.jurisdiction_id,
                User.role == UserRole.AUTHORITY,
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        ).all()
        for officer in officers:
            notification_service.notify(
                officer.id,
                title=f"Citizen commented on repair for {ticket.ticket_number}",
                body=comment,
                type=NotificationType.TICKET_UPDATE,
                event_type="citizen_feedback",
                metadata={"ticket_number": ticket.ticket_number, "feedback_type": feedback_type},
                entity_type="ticket",
                entity_id=str(ticket.id),
            )
        audit_service.log(
            "ticket.citizen_comment",
            entity_type="ticket",
            entity_id=str(ticket.id),
            actor_id=user.id,
            details={"feedback_id": str(feedback.id), "feedback_type": feedback_type, "comment": comment},
        )
        db.session.commit()
        return {
            "feedback": feedback.to_dict(),
            "ticket_status": ticket.status.value,
            "closed": False,
            "message": "Comment added to the repair verification.",
        }

    action_label = "confirmed" if feedback_type == "confirm_repair" else "disputed"
    db.session.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=ticket.status,
            to_status=ticket.status,
            changed_by=user.id,
            reason=(
                f"Citizen confirmed the repair (awaiting authority closure)."
                if feedback_type == "confirm_repair"
                else f"Citizen disputed the repair: {comment or 'Needs re-inspection.'}"
            )[:255],
            details={"feedback_id": str(feedback.id), "feedback_type": feedback_type},
        )
    )

    officers = db.session.scalars(
        select(User).where(
            User.jurisdiction_id == ticket.jurisdiction_id,
            User.role == UserRole.AUTHORITY,
            User.is_active.is_(True),
            User.deleted_at.is_(None),
        )
    ).all()
    feedback_event = "repair_verification_failed" if feedback_type == "dispute_repair" else "citizen_feedback"
    for officer in officers:
        notification_service.notify(
            officer.id,
            title=f"Citizen {action_label} repair on {ticket.ticket_number}",
            body=comment or (
                "The citizen confirmed the repair looks complete. Authority review is still required to close the ticket."
                if feedback_type == "confirm_repair"
                else "The citizen disputed the submitted repair. Please inspect and reopen if needed."
            ),
            type=NotificationType.TICKET_UPDATE,
            event_type=feedback_event,
            metadata={"ticket_number": ticket.ticket_number, "feedback_type": feedback_type},
            entity_type="ticket",
            entity_id=str(ticket.id),
        )
    if feedback_type == "dispute_repair":
        realtime_service.broker.publish(
            ticket.jurisdiction_id,
            "repair_verification_failed",
            {
                "title": f"Repair verification failed for {ticket.ticket_number}",
                "body": comment or "The citizen disputed the repair. Inspect and reopen if needed.",
                "entity_type": "ticket",
                "entity_id": str(ticket.id),
                "ticket_id": str(ticket.id),
                "ticket_number": ticket.ticket_number,
                "metadata": {"ticket_number": ticket.ticket_number, "feedback_type": feedback_type},
            },
        )

    notification_service.notify(
        user.id,
        title=f"Feedback recorded for {ticket.ticket_number}",
        body=(
            "Thank you for confirming the repair. An authority must still verify and formally close the ticket."
            if feedback_type == "confirm_repair"
            else "Your dispute has been sent to the local authority for review and possible reopening."
        ),
        type=NotificationType.TICKET_UPDATE,
        event_type="citizen_feedback",
        metadata={"ticket_number": ticket.ticket_number, "feedback_type": feedback_type},
        entity_type="ticket",
        entity_id=str(ticket.id),
    )

    audit_service.log(
        f"ticket.citizen_{feedback_type}",
        entity_type="ticket",
        entity_id=str(ticket.id),
        actor_id=user.id,
        details={"feedback_id": str(feedback.id), "feedback_type": feedback_type},
    )
    db.session.commit()
    return {
        "feedback": feedback.to_dict(),
        "ticket_status": ticket.status.value,
        "closed": False,
        "message": (
            "Repair confirmation recorded. An authority will review and close the ticket."
            if feedback_type == "confirm_repair"
            else "Repair dispute submitted to the authority for review."
        ),
    }


def get_investigation(actor, ticket_id) -> dict:
    """Authority investigation workspace payload for one ticket.

    Image similarity and proximity are shown as advisory duplicate signals.
    They never reject a report automatically; an authority must decide.
    """
    ticket = get_ticket(actor, ticket_id)
    base = _serialize_ticket(ticket)
    settings = scoring_service.get_active_settings()
    matching_radius = float(settings.get("spatial_matching_radius_m", 25))
    ticket_point = ticket.location if hasattr(ticket.location, "lat") else None

    checksum_owners: dict[str, list[str]] = {}
    reporter_refs: dict[str, list[str]] = {}
    for link in ticket.report_links:
        report = link.report
        if report is None:
            continue
        reporter_refs.setdefault(str(report.reporter_id), []).append(report.reference_code)
        for image in report.images:
            if image.checksum_sha256:
                checksum_owners.setdefault(image.checksum_sha256, []).append(report.reference_code)

    reports = []
    suspicious_groups: list[dict] = []
    for item in base.get("reports", []):
        report_point = None
        loc = item.get("location")
        if isinstance(loc, dict) and "latitude" in loc and "longitude" in loc:
            from app.utils.geo import GeoPoint

            report_point = GeoPoint(lat=float(loc["latitude"]), lng=float(loc["longitude"]))
        distance = round(haversine_m(ticket_point, report_point), 2) if (ticket_point and report_point) else None
        signals: list[dict] = []
        checksums = {
            image.get("checksum_sha256")
            for image in item.get("images", [])
            if image.get("checksum_sha256")
        }
        identical_with = sorted(
            {
                ref
                for checksum in checksums
                for ref in checksum_owners.get(checksum, [])
                if ref != item["reference_code"]
            }
        )
        if identical_with:
            signals.append(
                {
                    "code": "identical_image",
                    "message": f"Image checksum matches report(s): {', '.join(identical_with)}.",
                }
            )
        same_reporter_with = [ref for ref in reporter_refs.get(str(item.get("reporter", {}).get("id") or ""), []) if ref != item["reference_code"]]
        # reporter id is not always inside the summary; check through ticket links instead.
        if not same_reporter_with:
            for link in ticket.report_links:
                report = link.report
                if report is None or report.reference_code == item["reference_code"]:
                    continue
                if item.get("reporter") and report.reporter and str(report.reporter_id) == str(item["reporter"].get("id")):
                    same_reporter_with.append(report.reference_code)
        same_reporter_with = sorted(set(same_reporter_with))
        if same_reporter_with:
            signals.append(
                {
                    "code": "same_reporter",
                    "message": f"Same reporter also submitted: {', '.join(same_reporter_with)}.",
                }
            )
        close_to_ticket = distance is not None and distance <= matching_radius
        if distance is not None and not close_to_ticket:
            signals.append(
                {
                    "code": "far_from_ticket",
                    "message": f"Report location is {distance} m from the ticket location.",
                }
            )
        if ticket.damage_type and item.get("damage_type") and item["damage_type"] != ticket.damage_type.value:
            signals.append(
                {
                    "code": "category_mismatch",
                    "message": f"Report category {item['damage_type']} differs from ticket category {ticket.damage_type.value}.",
                }
            )
        suspicion = bool(identical_with) or bool(same_reporter_with and close_to_ticket)
        item["distance_from_ticket_m"] = distance
        item["duplicate_signals"] = signals
        item["duplicate_suspicion"] = suspicion
        reports.append(item)
        if suspicion:
            suspicious_groups.append(
                {
                    "reference_code": item["reference_code"],
                    "report_id": item["id"],
                    "reasons": [signal["message"] for signal in signals],
                }
            )

    return {
        "ticket": {
            "id": base["id"],
            "ticket_number": base["ticket_number"],
            "title": base["title"],
            "description": base.get("description"),
            "status": base["status"],
            "priority": base["priority"],
            "priority_score": base["priority_score"],
            "severity_score": base.get("severity_score"),
            "verified_severity": base.get("verified_severity"),
            "damage_type": base["damage_type"],
            "jurisdiction": base.get("jurisdiction"),
            "road_segment": base.get("road_segment"),
            "location": base.get("location"),
            "report_count": base["report_count"],
            "unique_reporter_count": base["unique_reporter_count"],
            "created_at": base["created_at"],
        },
        "reports": reports,
        "hotspots": base.get("hotspots", []),
        "findings": base.get("investigation_notes", []),
        "history": base.get("status_history", []),
        "audit_history": base.get("audit_history", []),
        "suspect_duplicates": suspicious_groups,
        "duplicate_policy": (
            "Duplicate signals are advisory only. No report is rejected automatically because its image "
            "similarity or location is close to another report."
        ),
    }


def add_investigation_note(actor, ticket_id, payload: dict) -> dict:
    validator = Validator(payload)
    note_type = validator.string(
        "note_type",
        default="finding",
        choices=["finding", "note", "inspection_request"],
        max_len=24,
    )
    body = validator.string("body", required=True, min_len=2, max_len=3000)
    report_id = validator.uuid("report_id")
    validator.validate()

    ticket = get_ticket(actor, ticket_id, for_update=True)
    if report_id is not None:
        linked_ids = {str(link.report_id) for link in ticket.report_links}
        if str(report_id) not in linked_ids:
            raise ValidationError("The selected report is not linked to this ticket.")

    note = TicketInvestigationNote(
        ticket_id=ticket.id,
        report_id=report_id,
        author_id=actor.id,
        note_type=note_type or "finding",
        body=body,
    )
    db.session.add(note)
    db.session.flush()
    label = {
        "finding": "Investigation finding added",
        "note": "Investigation note added",
        "inspection_request": "Further inspection requested",
    }.get(note.note_type, "Investigation note added")
    db.session.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=ticket.status,
            to_status=ticket.status,
            changed_by=actor.id,
            reason=f"{label}: {body}"[:255],
            details={"note_id": str(note.id), "note_type": note.note_type, "report_id": str(report_id) if report_id else None},
        )
    )
    action = "ticket.inspection_requested" if note.note_type == "inspection_request" else "ticket.investigation_note"
    audit_service.log(
        action,
        entity_type="ticket",
        entity_id=str(ticket.id),
        details={"note_id": str(note.id), "note_type": note.note_type, "body": body, "report_id": str(report_id) if report_id else None},
    )
    if note.note_type == "inspection_request":
        active = ticket.active_assignment()
        if active is not None:
            notification_service.notify(
                active.assignee_id,
                title=f"Further inspection requested for {ticket.ticket_number}",
                body=body,
                type=NotificationType.ASSIGNMENT,
                event_type="inspection_requested",
                metadata={"ticket_number": ticket.ticket_number},
                entity_type="ticket",
                entity_id=str(ticket.id),
            )
        notification_service.notify_authorities(
            ticket.jurisdiction_id,
            title=f"Further inspection requested for {ticket.ticket_number}",
            body=body,
            event_type="inspection_requested",
            entity_type="ticket",
            entity_id=str(ticket.id),
            metadata={"ticket_number": ticket.ticket_number, "ticket_id": str(ticket.id)},
            exclude_user_id=actor.id,
        )
    db.session.commit()
    note_data = note.to_dict()
    note_data["author"] = actor.to_summary()
    return note_data


def review_ticket_report(actor, ticket_id, report_id, payload: dict) -> dict:
    """Approve or reject one report linked to a ticket. Every decision is audited."""
    validator = Validator(payload)
    decision = validator.string("decision", required=True, choices=["approve", "reject"])
    reason = validator.string("reason", max_len=255)
    validator.validate()
    if decision == "reject" and not reason:
        raise ValidationError(
            "A reason is required to reject a report.",
            details=[{"field": "reason", "message": "Explain why the report is rejected."}],
        )

    ticket = get_ticket(actor, ticket_id, for_update=True)
    parsed_report_id = coerce_uuid(report_id, "report_id")
    link = next((item for item in ticket.report_links if item.report_id == parsed_report_id), None)
    if link is None or link.report is None:
        raise NotFoundError("Report is not linked to this ticket.")
    report = link.report

    if decision == "approve":
        report.status = ReportStatus.LINKED_TO_TICKET
        report.match_metadata = {**(report.match_metadata or {}), "review_decision": "approved", "review_reason": reason}
        db.session.add(
            TicketStatusHistory(
                ticket_id=ticket.id,
                from_status=ticket.status,
                to_status=ticket.status,
                changed_by=actor.id,
                reason=f"Report {report.reference_code} approved" + (f": {reason}" if reason else ""),
                details={"report_id": str(report.id), "decision": "approved"},
            )
        )
        audit_service.log(
            "report.approved",
            entity_type="report",
            entity_id=str(report.id),
            details={"ticket_id": str(ticket.id), "reason": reason},
        )
        notification_service.notify(
            report.reporter_id,
            title=f"Report {report.reference_code} was approved",
            body=reason or f"An authority verified your report for ticket {ticket.ticket_number}.",
            type=NotificationType.REPORT_UPDATE,
            event_type="report_approved",
            metadata={"ticket_number": ticket.ticket_number, "reference_code": report.reference_code},
            entity_type="ticket",
            entity_id=str(ticket.id),
        )
    else:
        remaining_links = [item for item in ticket.report_links if item.report_id != parsed_report_id]
        if link.is_primary and remaining_links:
            remaining_links[0].is_primary = True
        report.status = ReportStatus.REJECTED
        report.match_metadata = {
            **(report.match_metadata or {}),
            "review_decision": "rejected",
            "review_reason": reason,
            "rejected_from_ticket_id": str(ticket.id),
        }
        db.session.delete(link)
        db.session.flush()
        ticket.report_count = len(remaining_links)
        ticket.unique_reporter_count = len(
            {
                item.report.reporter_id
                for item in remaining_links
                if item.report is not None
            }
        )
        db.session.add(
            TicketStatusHistory(
                ticket_id=ticket.id,
                from_status=ticket.status,
                to_status=ticket.status,
                changed_by=actor.id,
                reason=f"Report {report.reference_code} rejected: {reason}"[:255],
                details={"report_id": str(report.id), "decision": "rejected", "reason": reason},
            )
        )
        audit_service.log(
            "report.rejected",
            entity_type="report",
            entity_id=str(report.id),
            details={"ticket_id": str(ticket.id), "reason": reason},
        )
        notification_service.notify(
            report.reporter_id,
            title=f"Report {report.reference_code} was rejected",
            body=reason,
            type=NotificationType.REPORT_UPDATE,
            event_type="report_rejected",
            metadata={"ticket_number": ticket.ticket_number, "reference_code": report.reference_code},
            entity_type="report",
            entity_id=str(report.id),
        )
    db.session.commit()
    return get_investigation(actor, ticket.id)


def escalate_ticket(actor, ticket_id, payload: dict) -> DamageTicket:
    validator = Validator(payload)
    reason = validator.string("reason", required=True, min_len=3, max_len=255)
    validator.validate()

    ticket = get_ticket(actor, ticket_id, for_update=True)
    if ticket.status in TERMINAL_STATUSES:
        raise ValidationError(f"A ticket in status '{ticket.status.value}' cannot be escalated.")
    previous_priority = ticket.priority.value if ticket.priority else None
    previous_severity = ticket.verified_severity.value if ticket.verified_severity else None
    ticket.verified_severity = SeverityLevel.CRITICAL
    scoring_service.apply_score_to_ticket(ticket, trigger="ticket_escalated")
    ticket.priority = TicketPriority.CRITICAL
    db.session.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            from_status=ticket.status,
            to_status=ticket.status,
            changed_by=actor.id,
            reason=f"Ticket escalated: {reason}"[:255],
            details={
                "previous_priority": previous_priority,
                "previous_severity": previous_severity,
                "priority": "critical",
                "reason": reason,
            },
        )
    )
    audit_service.log(
        "ticket.escalate",
        entity_type="ticket",
        entity_id=str(ticket.id),
        details={
            "reason": reason,
            "previous_priority": previous_priority,
            "previous_severity": previous_severity,
            "priority": "critical",
        },
    )
    notification_service.notify_authorities(
        ticket.jurisdiction_id,
        title=f"Ticket {ticket.ticket_number} escalated to critical",
        body=reason,
        event_type="ticket_escalated",
        entity_type="ticket",
        entity_id=str(ticket.id),
        metadata={"ticket_number": ticket.ticket_number, "ticket_id": str(ticket.id), "reason": reason},
        exclude_user_id=actor.id,
    )
    scoring_service.refresh_road_segment_by_id(ticket.road_segment_id)
    db.session.commit()
    return get_ticket(actor, ticket.id)
