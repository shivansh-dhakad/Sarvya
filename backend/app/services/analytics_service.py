"""Repair and road-health analytics from real recorded data only."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    DamageTicket,
    EvidenceType,
    Jurisdiction,
    RepairEvidence,
    Report,
    RoadSegment,
    TicketPriority,
    TicketStatus,
    TicketStatusHistory,
    utcnow,
)
from app.services import scoring_service
from app.services.ticket_rules import as_utc
from app.utils.errors import AuthorizationError
from app.utils.security import role_value
from app.utils.serializers import iso

COMPLETED_STATUSES = (TicketStatus.APPROVED, TicketStatus.RESOLVED, TicketStatus.CLOSED)


def _scope_jurisdiction(actor, jurisdiction_id=None):
    role = role_value(actor.role)
    if role == "authority":
        if actor.jurisdiction_id is None:
            raise AuthorizationError("Your account is not assigned to a jurisdiction.")
        return actor.jurisdiction_id
    if role == "admin":
        return jurisdiction_id
    raise AuthorizationError("This action is not allowed for your role.")


def _month_key(value: datetime | None) -> str | None:
    if value is None:
        return None
    value = as_utc(value)
    return f"{value.year:04d}-{value.month:02d}"


def _last_months(count: int = 6, now: datetime | None = None) -> list[str]:
    now = now or utcnow()
    months = []
    year, month = now.year, now.month
    for _ in range(count):
        months.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    months.reverse()
    return months


def _repair_finished_at(ticket: DamageTicket) -> datetime | None:
    finished = ticket.approved_at or ticket.resolved_at or ticket.closed_at
    if finished is not None:
        return finished
    for entry in sorted(
        (ticket.status_history or []), key=lambda item: item.changed_at or utcnow()
    ):
        if entry.to_status in COMPLETED_STATUSES and entry.changed_at is not None:
            finished = entry.changed_at
    return finished


def repair_analytics(actor, jurisdiction_id=None) -> dict:
    """Average repair duration, completion rate, reopen rate, recurring areas, ward health, critical trends."""
    scoped_id = _scope_jurisdiction(actor, jurisdiction_id)
    conditions = [DamageTicket.deleted_at.is_(None)]
    if scoped_id is not None:
        conditions.append(DamageTicket.jurisdiction_id == scoped_id)

    tickets = list(
        db.session.scalars(
            select(DamageTicket)
            .options(
                selectinload(DamageTicket.evidence),
                selectinload(DamageTicket.road_segment),
                selectinload(DamageTicket.status_history),
            )
            .where(*conditions)
            .order_by(DamageTicket.created_at.asc())
        ).all()
    )
    now = utcnow()
    non_rejected = [ticket for ticket in tickets if ticket.status != TicketStatus.REJECTED]
    repair_finished = {id(ticket): _repair_finished_at(ticket) for ticket in tickets}
    completed = [
        ticket for ticket in tickets
        if ticket.status in COMPLETED_STATUSES or repair_finished.get(id(ticket)) is not None
    ]

    # 1. Average repair duration (creation -> first approved/resolved/closed event).
    durations_days: list[float] = []
    for ticket in completed:
        finished = repair_finished.get(id(ticket))
        started = ticket.created_at
        if finished is None or started is None:
            continue
        days = max(0.0, (as_utc(finished) - as_utc(started)).total_seconds() / 86400.0)
        durations_days.append(days)
    average_days = round(sum(durations_days) / len(durations_days), 2) if durations_days else None

    # 2. Repair completion rate.
    completion_rate = (
        round(len(completed) / len(non_rejected) * 100.0, 2) if non_rejected else None
    )

    # 3. Reopened ticket rate.
    reopened = [ticket for ticket in tickets if (ticket.reopen_count or 0) > 0]
    reopened_rate = round(len(reopened) / len(tickets) * 100.0, 2) if tickets else None

    # 4. Recurring damage areas: same road segment with repeat tickets, or repeat clusters.
    area_groups: dict[str, dict] = {}
    for ticket in tickets:
        if ticket.road_segment_id:
            key = f"segment:{ticket.road_segment_id}"
            segment = ticket.road_segment
            location = ticket.location.to_dict() if hasattr(ticket.location, "to_dict") else None
            group = area_groups.setdefault(
                key,
                {
                    "key": key,
                    "road_segment_id": str(ticket.road_segment_id),
                    "road_segment_name": segment.name if segment else None,
                    "road_segment_code": segment.road_code if segment else None,
                    "latitude": location["latitude"] if location else None,
                    "longitude": location["longitude"] if location else None,
                    "ticket_count": 0,
                    "report_count": 0,
                    "reopened_tickets": 0,
                    "active_tickets": 0,
                    "damage_types": set(),
                    "ticket_numbers": [],
                },
            )
        elif hasattr(ticket.location, "lat"):
            lat = round(ticket.location.lat, 4)
            lng = round(ticket.location.lng, 4)
            key = f"point:{lat}:{lng}"
            group = area_groups.setdefault(
                key,
                {
                    "key": key,
                    "road_segment_id": None,
                    "road_segment_name": None,
                    "road_segment_code": None,
                    "latitude": lat,
                    "longitude": lng,
                    "ticket_count": 0,
                    "report_count": 0,
                    "reopened_tickets": 0,
                    "active_tickets": 0,
                    "damage_types": set(),
                    "ticket_numbers": [],
                },
            )
        else:
            continue
        group["ticket_count"] += 1
        group["report_count"] += ticket.report_count or 0
        group["reopened_tickets"] += 1 if (ticket.reopen_count or 0) > 0 else 0
        group["active_tickets"] += 1 if ticket.status in scoring_service.ACTIVE_TICKET_STATUSES else 0
        group["ticket_numbers"].append(ticket.ticket_number)
        if ticket.damage_type:
            group["damage_types"].add(ticket.damage_type.value)

    recurring_areas = []
    for group in area_groups.values():
        if group["ticket_count"] >= 2 or group["reopened_tickets"] > 0 or group["report_count"] >= 3:
            item = dict(group)
            item["damage_types"] = sorted(item["damage_types"])
            recurring_areas.append(item)
    recurring_areas.sort(
        key=lambda item: (-item["reopened_tickets"], -item["ticket_count"], -item["report_count"])
    )

    # 5. Ward-wise road health from real road segments (current formula).
    ward_conditions = [Jurisdiction.deleted_at.is_(None)]
    if scoped_id is not None:
        ward_conditions.append(Jurisdiction.id == scoped_id)
    wards = list(db.session.scalars(select(Jurisdiction).where(*ward_conditions).order_by(Jurisdiction.name)).all())
    ward_health = []
    for ward in wards:
        segments = list(
            db.session.scalars(
                select(RoadSegment).where(
                    RoadSegment.jurisdiction_id == ward.id,
                    RoadSegment.deleted_at.is_(None),
                    RoadSegment.is_active.is_(True),
                )
            ).all()
        )
        grade_counts = {grade: 0 for grade in scoring_service.HEALTH_GRADES}
        scores: list[float] = []
        for segment in segments:
            health = scoring_service.calculate_road_health(segment, save=False)
            grade_counts[health["health_grade"]] = grade_counts.get(health["health_grade"], 0) + 1
            if health["condition_score"] is not None:
                scores.append(float(health["condition_score"]))
        assessed = len(scores)
        ward_health.append(
            {
                "ward_id": str(ward.id),
                "ward_name": ward.name,
                "code": ward.code,
                "total_segments": len(segments),
                "assessed_segments": assessed,
                "not_assessed_segments": len(segments) - assessed,
                "average_health_score": round(sum(scores) / assessed, 2) if assessed else None,
                "grade_counts": grade_counts,
            }
        )

    # 6. Critical ticket resolution trends for the last 6 months.
    months = _last_months(6, now)
    critical_created = {month: 0 for month in months}
    critical_resolved = {month: 0 for month in months}
    critical_duration: dict[str, list[float]] = {}
    for ticket in tickets:
        if ticket.priority != TicketPriority.CRITICAL:
            continue
        created_key = _month_key(ticket.created_at)
        if created_key in critical_created:
            critical_created[created_key] += 1
        finished = repair_finished.get(id(ticket))
        if finished is not None:
            resolved_key = _month_key(finished)
            if resolved_key in critical_resolved:
                critical_resolved[resolved_key] += 1
            if ticket.created_at is not None:
                days = max(0.0, (as_utc(finished) - as_utc(ticket.created_at)).total_seconds() / 86400.0)
                critical_duration.setdefault(resolved_key, []).append(days)
    critical_trends = [
        {
            "period": month,
            "created": critical_created[month],
            "resolved": critical_resolved[month],
            "average_resolution_days": (
                round(sum(critical_duration[month]) / len(critical_duration[month]), 2)
                if critical_duration.get(month)
                else None
            ),
        }
        for month in months
    ]

    return {
        "generated_at": iso(now),
        "jurisdiction_id": str(scoped_id) if scoped_id is not None else None,
        "average_repair_duration": {
            "average_days": average_days,
            "average_hours": round(average_days * 24.0, 2) if average_days is not None else None,
            "sample_size": len(durations_days),
        },
        "repair_completion_rate": {
            "rate_percent": completion_rate,
            "completed_tickets": len(completed),
            "total_tickets": len(non_rejected),
        },
        "reopened_ticket_rate": {
            "rate_percent": reopened_rate,
            "reopened_tickets": len(reopened),
            "total_tickets": len(tickets),
        },
        "recurring_damage_areas": recurring_areas,
        "ward_wise_road_health": ward_health,
        "critical_ticket_resolution_trends": critical_trends,
    }
