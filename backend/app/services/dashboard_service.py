"""Aggregated dashboard data for each role, scoped to what the user may see."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    utcnow,
    AssignmentStatus,
    AuditLog,
    DamageTicket,
    DamageType,
    Hotspot,
    HotspotStatus,
    InferenceJob,
    InferenceJobStatus,
    InferencePrediction,
    Jurisdiction,
    Report,
    ReportStatus,
    RoadSegment,
    TicketAssignment,
    TicketPriority,
    TicketReport,
    TicketStatus,
    User,
    UserRole,
)
from app.services import notification_service, road_segment_service, scoring_service
from app.services.inference.health import inference_health_detail, inference_health_summary
from app.services.report_service import serialize_report
from app.services.ticket_rules import is_overdue_ticket
from app.services.ticket_service import _date_bound, serialize_ticket
from app.utils.errors import AuthorizationError, ValidationError
from app.utils.security import role_value
from app.utils.validators import coerce_uuid


def _count(query) -> int:
    return int(db.session.scalar(query) or 0)


def citizen_dashboard(user) -> dict:
    report_counts = dict(
        db.session.execute(
            select(Report.status, func.count(Report.id))
            .where(Report.reporter_id == user.id, Report.deleted_at.is_(None))
            .group_by(Report.status)
        ).all()
    )
    total_reports = sum(int(value) for value in report_counts.values())
    under_review_reports = _count(
        select(func.count(Report.id)).where(
            Report.reporter_id == user.id,
            Report.deleted_at.is_(None),
            Report.status.in_(("submitted", "under_review")),
        )
    )
    linked_tickets = _count(
        select(func.count(func.distinct(DamageTicket.id)))
        .select_from(DamageTicket)
        .join(TicketReport, TicketReport.ticket_id == DamageTicket.id)
        .join(Report, Report.id == TicketReport.report_id)
        .where(Report.reporter_id == user.id, DamageTicket.deleted_at.is_(None))
    )
    active_tickets = _count(
        select(func.count(func.distinct(DamageTicket.id)))
        .select_from(DamageTicket)
        .join(TicketReport, TicketReport.ticket_id == DamageTicket.id)
        .join(Report, Report.id == TicketReport.report_id)
        .where(
            Report.reporter_id == user.id,
            DamageTicket.deleted_at.is_(None),
            DamageTicket.status.in_(
                (TicketStatus.OPEN, TicketStatus.TRIAGED, TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS)
            ),
        )
    )
    recent = db.session.scalars(
        select(Report)
        .options(
            selectinload(Report.images),
            selectinload(Report.predictions),
            selectinload(Report.jurisdiction),
            selectinload(Report.road_segment),
            selectinload(Report.reporter),
            selectinload(Report.ticket_link).selectinload(TicketReport.ticket),
        )
        .where(Report.reporter_id == user.id, Report.deleted_at.is_(None))
        .order_by(Report.submitted_at.desc())
        .limit(5)
    ).all()
    map_rows = db.session.scalars(
        select(Report)
        .options(selectinload(Report.ticket_link).selectinload(TicketReport.ticket))
        .where(Report.reporter_id == user.id, Report.deleted_at.is_(None), Report.location.is_not(None))
        .order_by(Report.submitted_at.desc())
        .limit(50)
    ).all()
    map_reports = []
    for report in map_rows:
        loc = report.location.to_dict() if hasattr(report.location, "to_dict") else None
        if loc:
            map_reports.append(
                {
                    "id": str(report.id),
                    "reference_code": report.reference_code,
                    "status": report.status.value if report.status else None,
                    "damage_type": report.damage_type.value if report.damage_type else None,
                    "location": loc,
                    "location_verified": bool(report.location_verified),
                    "ticket_id": str(report.ticket_link.ticket.id) if (report.ticket_link and report.ticket_link.ticket) else None,
                    "ticket_number": report.ticket_link.ticket.ticket_number if (report.ticket_link and report.ticket_link.ticket) else None,
                }
            )
    resolved_count = int(
        sum(
            count
            for status, count in report_counts.items()
            if getattr(status, "value", status) == "resolved"
        )
    )
    return {
        "summary": {
            "total_reports": total_reports,
            "under_review_reports": under_review_reports,
            "active_tickets": active_tickets,
            "resolved_reports": resolved_count,
            "by_status": {status.value: int(count) for status, count in report_counts.items()},
            "linked_tickets": linked_tickets,
            "unread_notifications": notification_service.unread_count(user.id),
        },
        "recent_reports": [serialize_report(report, hide_private_paths=True) for report in recent],
        "map_reports": map_reports,
    }


def _authority_ticket_base(user):
    return [DamageTicket.jurisdiction_id == user.jurisdiction_id, DamageTicket.deleted_at.is_(None)]


def _empty_authority_dashboard(unread_notifications: int = 0) -> dict:
    now = utcnow()
    months = []
    year, month = now.year, now.month
    for _ in range(6):
        months.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    months.reverse()
    return {
        "summary": {
            "total_tickets": 0, "open_tickets": 0, "critical_tickets": 0, "high_priority_tickets": 0,
            "resolved_tickets": 0, "pending_reports": 0, "active_hotspots": 0, "team_members": 0,
            "unread_notifications": unread_notifications, "total_active_tickets": 0,
            "pending_verification": 0, "awaiting_assignment": 0, "repairs_in_progress": 0,
            "completed_repairs": 0, "overdue_tickets": 0,
        },
        "tickets_by_status": {},
        "tickets_by_priority": {},
        "tickets_by_damage_category": {},
        "ward_wise_damage": [],
        "repair_completion_trends": [{"period": period, "completed": 0} for period in months],
        "resolution_duration": {"average_days": None, "sample_size": 0, "by_damage_type": []},
        "recent_tickets": [],
        "map_points": [],
    }


def _month_key(value: datetime | None) -> str | None:
    if value is None:
        return None
    return f"{value.year:04d}-{value.month:02d}"


def _as_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def authority_dashboard(user) -> dict:
    if user.jurisdiction_id is None:
        return _empty_authority_dashboard(notification_service.unread_count(user.id))

    base = _authority_ticket_base(user)
    tickets = list(
        db.session.scalars(
            select(DamageTicket)
            .options(
                selectinload(DamageTicket.jurisdiction),
                selectinload(DamageTicket.road_segment),
                selectinload(DamageTicket.assignments).selectinload(TicketAssignment.assignee),
                selectinload(DamageTicket.assignments).selectinload(TicketAssignment.team),
            )
            .where(*base)
            .order_by(
                DamageTicket.priority_score.desc().nullslast(),
                DamageTicket.created_at.desc(),
                DamageTicket.id.asc(),
            )
        ).all()
    )
    now = utcnow()
    active_statuses = (TicketStatus.OPEN, TicketStatus.TRIAGED, TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS)
    active_tickets = [ticket for ticket in tickets if ticket.status in active_statuses]

    status_counts: dict[TicketStatus, int] = {}
    priority_counts: dict[TicketPriority, int] = {}
    damage_counts: dict[DamageType, int] = {}
    for ticket in tickets:
        status_counts[ticket.status] = status_counts.get(ticket.status, 0) + 1
        priority_counts[ticket.priority] = priority_counts.get(ticket.priority, 0) + 1
        damage_counts[ticket.damage_type] = damage_counts.get(ticket.damage_type, 0) + 1

    critical_tickets = sum(1 for t in active_tickets if t.priority == TicketPriority.CRITICAL)
    high_priority_tickets = sum(1 for t in active_tickets if t.priority == TicketPriority.HIGH)
    pending_verification = sum(1 for t in active_tickets if t.status == TicketStatus.OPEN)
    awaiting_assignment = sum(1 for t in active_tickets if t.active_assignment() is None)
    repairs_in_progress = sum(1 for t in tickets if t.status == TicketStatus.IN_PROGRESS)
    completed_repairs = sum(1 for t in tickets if t.status in (TicketStatus.RESOLVED, TicketStatus.CLOSED))
    overdue_tickets = sum(1 for t in tickets if is_overdue_ticket(t, now=now))

    # Last 6 calendar months of repair completions.
    months: list[str] = []
    year, month = now.year, now.month
    for _ in range(6):
        months.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    months.reverse()
    completion_counts = {period: 0 for period in months}
    for ticket in tickets:
        if ticket.status not in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
            continue
        finished = _as_aware(ticket.resolved_at or ticket.updated_at or ticket.created_at)
        key = _month_key(finished)
        if key in completion_counts:
            completion_counts[key] += 1
    repair_completion_trends = [{"period": period, "completed": completion_counts[period]} for period in months]

    # Average resolution duration, overall and per damage category.
    durations: list[float] = []
    by_category: dict[str, list[float]] = {}
    for ticket in tickets:
        if ticket.status not in (TicketStatus.RESOLVED, TicketStatus.CLOSED):
            continue
        started = _as_aware(ticket.created_at)
        finished = _as_aware(ticket.resolved_at or ticket.updated_at)
        if started is None or finished is None:
            continue
        days = max(0.0, (finished - started).total_seconds() / 86400.0)
        durations.append(days)
        by_category.setdefault(ticket.damage_type.value if ticket.damage_type else "unknown", []).append(days)
    resolution_duration = {
        "average_days": round(sum(durations) / len(durations), 2) if durations else None,
        "sample_size": len(durations),
        "by_damage_type": [
            {
                "damage_type": key,
                "average_days": round(sum(values) / len(values), 2),
                "count": len(values),
            }
            for key, values in sorted(by_category.items())
        ],
    }

    jurisdiction = db.session.get(Jurisdiction, user.jurisdiction_id)
    ward_wise_damage = []
    if jurisdiction is not None:
        ward_wise_damage.append(
            {
                "ward_id": str(jurisdiction.id),
                "ward_name": jurisdiction.name,
                "code": jurisdiction.code,
                "total": len(tickets),
                "active": len(active_tickets),
                "critical": critical_tickets,
                "completed": completed_repairs,
            }
        )

    recent = tickets[:8]
    map_points = []
    for ticket in tickets:
        if not hasattr(ticket.location, "to_dict"):
            continue
        summary = ticket.to_summary()
        location = summary.get("location")
        if not location:
            continue
        map_points.append(
            {
                "id": summary["id"],
                "ticket_number": summary["ticket_number"],
                "title": summary["title"],
                "status": summary["status"],
                "priority": summary["priority"],
                "priority_score": summary["priority_score"],
                "damage_type": summary["damage_type"],
                "report_count": summary["report_count"],
                "unique_reporter_count": summary["unique_reporter_count"],
                "created_at": summary["created_at"],
                "location": location,
                "jurisdiction": summary.get("jurisdiction"),
                "road_segment": summary.get("road_segment"),
            }
        )

    summary = {
        "total_tickets": len(tickets),
        "open_tickets": len(active_tickets),
        "critical_tickets": critical_tickets,
        "high_priority_tickets": high_priority_tickets,
        "resolved_tickets": completed_repairs,
        "pending_reports": _count(
            select(func.count(Report.id)).where(
                Report.jurisdiction_id == user.jurisdiction_id,
                Report.deleted_at.is_(None),
                Report.status.in_((ReportStatus.SUBMITTED, ReportStatus.UNDER_REVIEW)),
            )
        ),
        "active_hotspots": _count(
            select(func.count(Hotspot.id)).where(
                Hotspot.jurisdiction_id == user.jurisdiction_id,
                Hotspot.deleted_at.is_(None),
                Hotspot.status == HotspotStatus.ACTIVE,
            )
        ),
        "team_members": _count(
            select(func.count(User.id)).where(
                User.jurisdiction_id == user.jurisdiction_id,
                User.deleted_at.is_(None),
                User.is_active.is_(True),
                User.role.in_((UserRole.AUTHORITY, UserRole.ADMIN)),
            )
        ),
        "unread_notifications": notification_service.unread_count(user.id),
        "total_active_tickets": len(active_tickets),
        "pending_verification": pending_verification,
        "awaiting_assignment": awaiting_assignment,
        "repairs_in_progress": repairs_in_progress,
        "completed_repairs": completed_repairs,
        "overdue_tickets": overdue_tickets,
    }
    return {
        "summary": summary,
        "tickets_by_status": {status.value: int(count) for status, count in status_counts.items()},
        "tickets_by_priority": {priority.value: int(count) for priority, count in priority_counts.items()},
        "tickets_by_damage_category": {damage.value: int(count) for damage, count in damage_counts.items()},
        "ward_wise_damage": ward_wise_damage,
        "repair_completion_trends": repair_completion_trends,
        "resolution_duration": resolution_duration,
        "recent_tickets": [ticket.to_summary() for ticket in recent],
        "map_points": map_points,
    }


def authority_map(user, filters: dict) -> dict:
    """Authority GIS map data with filters. All layers are scoped to the user's jurisdiction."""
    role = role_value(user.role)
    ward_raw = filters.get("ward") or filters.get("jurisdiction_id")
    if role == "authority":
        if user.jurisdiction_id is None:
            return {"tickets": [], "hotspots": [], "road_segments": [], "jurisdictions": []}
        if ward_raw and coerce_uuid(ward_raw, "ward") != user.jurisdiction_id:
            raise AuthorizationError("This map belongs to another jurisdiction.")
        jurisdiction_id = user.jurisdiction_id
    elif role == "admin":
        if not ward_raw:
            raise ValidationError("ward or jurisdiction_id is required for administrators.")
        jurisdiction_id = coerce_uuid(ward_raw, "ward")
    else:
        raise AuthorizationError("This action is not allowed for your role.")

    priority = filters.get("priority") or None
    damage_type = filters.get("damage_type") or None
    status = filters.get("status") or None
    hotspot_status = filters.get("hotspot_status") or None
    date_from = filters.get("date_from") or None
    date_to = filters.get("date_to") or None

    ticket_conditions = [
        DamageTicket.jurisdiction_id == jurisdiction_id,
        DamageTicket.deleted_at.is_(None),
        DamageTicket.location.is_not(None),
    ]
    if priority:
        try:
            ticket_conditions.append(DamageTicket.priority == TicketPriority(priority))
        except ValueError:
            raise ValidationError("Invalid priority filter.")
    if damage_type:
        try:
            ticket_conditions.append(DamageTicket.damage_type == DamageType(damage_type))
        except ValueError:
            raise ValidationError("Invalid damage_type filter.")
    if status:
        try:
            ticket_conditions.append(DamageTicket.status == TicketStatus(status))
        except ValueError:
            raise ValidationError("Invalid status filter.")
    if date_from:
        ticket_conditions.append(DamageTicket.created_at >= _date_bound(date_from))
    if date_to:
        ticket_conditions.append(DamageTicket.created_at <= _date_bound(date_to, end=True))

    ticket_rows = db.session.scalars(
        select(DamageTicket)
        .options(
            selectinload(DamageTicket.jurisdiction),
            selectinload(DamageTicket.road_segment),
            selectinload(DamageTicket.assignments).selectinload(TicketAssignment.assignee),
            selectinload(DamageTicket.assignments).selectinload(TicketAssignment.team),
        )
        .where(*ticket_conditions)
        .order_by(DamageTicket.priority_score.desc().nullslast(), DamageTicket.created_at.desc(), DamageTicket.id.asc())
    ).all()
    tickets = []
    for ticket in ticket_rows:
        summary = ticket.to_summary()
        if not summary.get("location"):
            continue
        tickets.append(
            {
                "id": summary["id"],
                "ticket_number": summary["ticket_number"],
                "title": summary["title"],
                "status": summary["status"],
                "priority": summary["priority"],
                "priority_score": summary["priority_score"],
                "damage_type": summary["damage_type"],
                "verified_severity": summary["verified_severity"],
                "report_count": summary["report_count"],
                "unique_reporter_count": summary["unique_reporter_count"],
                "created_at": summary["created_at"],
                "location": summary["location"],
                "jurisdiction": summary.get("jurisdiction"),
                "road_segment": summary.get("road_segment"),
                "assignee": summary.get("assignee"),
                "team": summary.get("team"),
            }
        )

    hotspot_conditions = [Hotspot.jurisdiction_id == jurisdiction_id, Hotspot.deleted_at.is_(None)]
    if hotspot_status:
        try:
            hotspot_conditions.append(Hotspot.status == HotspotStatus(hotspot_status))
        except ValueError:
            raise ValidationError("Invalid hotspot_status filter.")
    hotspots = db.session.scalars(
        select(Hotspot)
        .options(selectinload(Hotspot.jurisdiction), selectinload(Hotspot.road_segment))
        .where(*hotspot_conditions)
    ).all()

    segments = db.session.scalars(
        select(RoadSegment).where(
            RoadSegment.jurisdiction_id == jurisdiction_id,
            RoadSegment.deleted_at.is_(None),
            RoadSegment.is_active.is_(True),
        )
    ).all()
    jurisdictions = db.session.scalars(
        select(Jurisdiction).where(Jurisdiction.id == jurisdiction_id, Jurisdiction.deleted_at.is_(None))
    ).all()

    return {
        "tickets": tickets,
        "hotspots": [hotspot.to_dict() for hotspot in hotspots],
        "road_segments": [road_segment_service.serialize_road_segment(segment) for segment in segments],
        "jurisdictions": [jurisdiction.to_dict() for jurisdiction in jurisdictions],
    }

def admin_dashboard() -> dict:
    user_rows = db.session.execute(
        select(User.role, func.count(User.id)).where(User.deleted_at.is_(None)).group_by(User.role)
    ).all()
    users_by_role = {getattr(role, "value", str(role)): int(count) for role, count in user_rows}
    ticket_status_rows = db.session.execute(
        select(DamageTicket.status, func.count(DamageTicket.id)).where(DamageTicket.deleted_at.is_(None)).group_by(DamageTicket.status)
    ).all()
    tickets_by_status = {getattr(status, "value", str(status)): int(count) for status, count in ticket_status_rows}
    report_status_rows = db.session.execute(
        select(Report.status, func.count(Report.id)).where(Report.deleted_at.is_(None)).group_by(Report.status)
    ).all()
    reports_by_status = {getattr(status, "value", str(status)): int(count) for status, count in report_status_rows}

    recent_audit = db.session.scalars(
        select(AuditLog).options(selectinload(AuditLog.actor)).order_by(AuditLog.created_at.desc()).limit(8)
    ).all()

    active_jurisdictions = _count(
        select(func.count(Jurisdiction.id)).where(Jurisdiction.deleted_at.is_(None), Jurisdiction.is_active.is_(True))
    )
    failed_inference_jobs = _count(
        select(func.count(InferenceJob.id)).where(InferenceJob.status == InferenceJobStatus.FAILED)
    )
    health_summary = inference_health_summary()
    active_config = scoring_service.get_active_configuration()

    return {
        "summary": {
            "total_users": sum(users_by_role.values()),
            "total_citizens": users_by_role.get("citizen", 0),
            "total_authority_users": users_by_role.get("authority", 0),
            "total_admins": users_by_role.get("admin", 0),
            "total_reports": sum(reports_by_status.values()),
            "total_tickets": sum(tickets_by_status.values()),
            "total_jurisdictions": _count(
                select(func.count(Jurisdiction.id)).where(Jurisdiction.deleted_at.is_(None))
            ),
            "active_jurisdictions": active_jurisdictions,
            "total_road_segments": _count(
                select(func.count(RoadSegment.id)).where(RoadSegment.deleted_at.is_(None))
            ),
            "active_hotspots": _count(
                select(func.count(Hotspot.id)).where(Hotspot.deleted_at.is_(None), Hotspot.status == HotspotStatus.ACTIVE)
            ),
            "failed_inference_jobs": failed_inference_jobs,
            "system_health_status": health_summary["status"],
            "current_scoring_version": active_config.version if active_config else None,
            "current_scoring_name": active_config.name if active_config else None,
        },
        "system_health": health_summary,
        "users_by_role": users_by_role,
        "tickets_by_status": tickets_by_status,
        "reports_by_status": reports_by_status,
        "recent_audit": [entry.to_dict() for entry in recent_audit],
    }


def admin_monitoring() -> dict:
    """Model and inference pipeline monitoring for administrators."""
    health = inference_health_detail()
    job_counts = health.get("jobs", {})

    total_predictions = _count(select(func.count(InferencePrediction.id)))
    manual_review_count = _count(
        select(func.count(InferencePrediction.id)).where(InferencePrediction.requires_manual_review.is_(True))
    )
    avg_latency = db.session.scalar(
        select(func.avg(InferencePrediction.inference_duration_ms)).where(
            InferencePrediction.inference_duration_ms.is_not(None)
        )
    )

    predictions = list(
        db.session.scalars(
            select(InferencePrediction)
            .order_by(InferencePrediction.created_at.desc())
            .limit(500)
        ).all()
    )
    class_distribution: dict[str, int] = {}
    decision_distribution: dict[str, int] = {}
    observed_versions: set[str] = set()
    for pred in predictions:
        decision = pred.decision.value if pred.decision else "unknown"
        decision_distribution[decision] = decision_distribution.get(decision, 0) + 1
        cats = pred.damage_categories or []
        if not cats and pred.detected_damage_type:
            cats = [pred.detected_damage_type]
        for cat in cats:
            class_distribution[str(cat)] = class_distribution.get(str(cat), 0) + 1
        if isinstance(pred.model_versions, dict):
            for k, v in pred.model_versions.items():
                if v:
                    observed_versions.add(f"{k}: {v}")

    failed_jobs = list(
        db.session.scalars(
            select(InferenceJob)
            .where(InferenceJob.status == InferenceJobStatus.FAILED)
            .order_by(InferenceJob.updated_at.desc())
            .limit(15)
        ).all()
    )

    queue_depth = int(job_counts.get("pending", 0)) + int(job_counts.get("queued", 0)) + int(job_counts.get("running", 0))
    manual_review_rate = round((manual_review_count / total_predictions) * 100, 1) if total_predictions > 0 else 0.0

    return {
        "health": health,
        "metrics": {
            "inference_request_count": int(job_counts.get("total", 0)),
            "completed_jobs": int(job_counts.get("succeeded", 0)),
            "failed_jobs": int(job_counts.get("failed", 0)),
            "queue_depth": queue_depth,
            "total_predictions": total_predictions,
            "manual_review_count": manual_review_count,
            "manual_review_rate": manual_review_rate,
            "avg_latency_ms": round(float(avg_latency), 2) if avg_latency is not None else None,
        },
        "model_versions": {
            "configured": {
                "main_weights": health.get("engine", {}).get("main_weights"),
                "secondary_weights": health.get("engine", {}).get("secondary_weights"),
                "device": health.get("engine", {}).get("configured_device"),
            },
            "observed": sorted(observed_versions),
        },
        "class_distribution": class_distribution,
        "decision_distribution": decision_distribution,
        "recent_failed_jobs": [job.to_dict() for job in failed_jobs],
        "evaluation_metrics": {
            "available": False,
            "note": (
                "No verified offline evaluation dataset (precision, recall, mAP) has been loaded yet. "
                "Model accuracy is never calculated from unverified citizen submissions."
            ),
            "runs": [],
        },
    }
