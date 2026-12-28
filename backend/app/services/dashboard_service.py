"""Aggregated dashboard data for each role, scoped to what the user may see."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    AssignmentStatus,
    AuditLog,
    DamageTicket,
    Hotspot,
    HotspotStatus,
    Jurisdiction,
    Report,
    RoadSegment,
    TicketAssignment,
    TicketReport,
    TicketStatus,
    User,
    UserRole,
)
from app.services import notification_service
from app.services.report_service import serialize_report
from app.services.ticket_service import serialize_ticket
from app.utils.security import role_value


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


def authority_dashboard(user) -> dict:
    if user.jurisdiction_id is None:
        return {
            "summary": {
                "total_tickets": 0, "open_tickets": 0, "critical_tickets": 0, "resolved_tickets": 0,
                "pending_reports": 0, "active_hotspots": 0, "team_members": 0, "unread_notifications": 0,
            },
            "tickets_by_status": {},
            "tickets_by_priority": {},
            "recent_tickets": [],
            "map_points": [],
        }

    base = [DamageTicket.jurisdiction_id == user.jurisdiction_id, DamageTicket.deleted_at.is_(None)]
    status_counts = dict(
        db.session.execute(select(DamageTicket.status, func.count(DamageTicket.id)).where(*base).group_by(DamageTicket.status)).all()
    )
    priority_counts = dict(
        db.session.execute(select(DamageTicket.priority, func.count(DamageTicket.id)).where(*base).group_by(DamageTicket.priority)).all()
    )
    total_tickets = sum(int(value) for value in status_counts.values())
    open_statuses = (TicketStatus.OPEN, TicketStatus.TRIAGED, TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS)
    open_tickets = sum(int(status_counts.get(status, 0)) for status in open_statuses)

    recent = db.session.scalars(
        select(DamageTicket)
        .options(
            selectinload(DamageTicket.jurisdiction),
            selectinload(DamageTicket.road_segment),
            selectinload(DamageTicket.assignments).selectinload(TicketAssignment.assignee),
        )
        .where(*base)
        .order_by(DamageTicket.created_at.desc())
        .limit(8)
    ).all()

    map_rows = db.session.scalars(
        select(DamageTicket)
        .options(
            selectinload(DamageTicket.jurisdiction),
            selectinload(DamageTicket.road_segment),
            selectinload(DamageTicket.assignments).selectinload(TicketAssignment.assignee),
        )
        .where(*base, DamageTicket.location.is_not(None))
        .order_by(
            DamageTicket.priority_score.desc().nullslast(),
            DamageTicket.created_at.desc(),
            DamageTicket.id.asc(),
        )
        .limit(250)
    ).all()

    map_points = []
    for ticket in map_rows:
        summary = ticket.to_summary()
        if summary["location"]:
            map_points.append(
                {
                    "id": summary["id"],
                    "ticket_number": summary["ticket_number"],
                    "title": summary["title"],
                    "status": summary["status"],
                    "priority": summary["priority"],
                    "priority_score": summary["priority_score"],
                    "location": summary["location"],
                }
            )

    summary = {
        "total_tickets": total_tickets,
        "open_tickets": open_tickets,
        "critical_tickets": int(
            next(
                (count for priority, count in priority_counts.items() if getattr(priority, "value", priority) == "critical"),
                0,
            )
        ),
        "resolved_tickets": int(status_counts.get(TicketStatus.RESOLVED, 0)) + int(status_counts.get(TicketStatus.CLOSED, 0)),
        "pending_reports": _count(
            select(func.count(Report.id)).where(
                Report.jurisdiction_id == user.jurisdiction_id,
                Report.deleted_at.is_(None),
                Report.status.in_(("submitted", "under_review")),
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
    }
    return {
        "summary": summary,
        "tickets_by_status": {getattr(status, "value", str(status)): int(count) for status, count in status_counts.items()},
        "tickets_by_priority": {getattr(priority, "value", str(priority)): int(count) for priority, count in priority_counts.items()},
        "recent_tickets": [ticket.to_summary() for ticket in recent],
        "map_points": map_points,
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

    return {
        "summary": {
            "total_users": sum(users_by_role.values()),
            "total_reports": sum(reports_by_status.values()),
            "total_tickets": sum(tickets_by_status.values()),
            "total_jurisdictions": _count(
                select(func.count(Jurisdiction.id)).where(Jurisdiction.deleted_at.is_(None))
            ),
            "total_road_segments": _count(
                select(func.count(RoadSegment.id)).where(RoadSegment.deleted_at.is_(None))
            ),
            "active_hotspots": _count(
                select(func.count(Hotspot.id)).where(Hotspot.deleted_at.is_(None), Hotspot.status == HotspotStatus.ACTIVE)
            ),
        },
        "users_by_role": users_by_role,
        "tickets_by_status": tickets_by_status,
        "reports_by_status": reports_by_status,
        "recent_audit": [entry.to_dict() for entry in recent_audit],
    }
