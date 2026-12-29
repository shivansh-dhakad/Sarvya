"""Maintenance tickets and everything attached to them."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDMixin, utcnow
from app.models.enums import (
    AssignmentStatus,
    DamageType,
    EvidenceType,
    SeverityLevel,
    TicketPriority,
    TicketStatus,
    enum_column,
)
from app.models.types import Geography
from app.utils.serializers import iso, uuid_str


class DamageTicket(UUIDMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    """A verified maintenance job. Aggregates one or more citizen reports."""

    __tablename__ = "damage_tickets"

    ticket_number: Mapped[str] = mapped_column(String(24), nullable=False, unique=True, index=True)
    jurisdiction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jurisdictions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    road_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("road_segments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[object | None] = mapped_column(Geography("POINT"), nullable=True)
    damage_type: Mapped[DamageType] = mapped_column(
        enum_column(DamageType), nullable=False, default=DamageType.UNKNOWN, server_default="unknown"
    )
    status: Mapped[TicketStatus] = mapped_column(
        enum_column(TicketStatus), nullable=False, default=TicketStatus.OPEN, server_default="open"
    )
    priority: Mapped[TicketPriority] = mapped_column(
        enum_column(TicketPriority), nullable=False, default=TicketPriority.MEDIUM, server_default="medium"
    )
    # Rule-based score computed from the active scoring configuration.
    priority_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    # Configurable severity factors, never a model prediction alone (see scoring_service).
    severity_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    # Phase 4: explainable scoring record (factor values, weights, config version, timestamp).
    priority_factors: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    scoring_configuration_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("scoring_configurations.id", ondelete="SET NULL"), nullable=True
    )
    scoring_config_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    unique_reporter_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Human (authority) verified severity overrides the calculated value.
    verified_severity: Mapped[SeverityLevel | None] = mapped_column(enum_column(SeverityLevel), nullable=True)
    report_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    first_reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sla_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Repair verification workflow fields.
    repair_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    verification_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reopen_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    reporter_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    jurisdiction = relationship("Jurisdiction")
    road_segment = relationship("RoadSegment")
    creator = relationship("User", foreign_keys=[created_by])
    report_links = relationship(
        "TicketReport", back_populates="ticket", cascade="all, delete-orphan", order_by="TicketReport.linked_at"
    )
    assignments = relationship(
        "TicketAssignment", back_populates="ticket", cascade="all, delete-orphan", order_by="TicketAssignment.assigned_at"
    )
    status_history = relationship(
        "TicketStatusHistory", back_populates="ticket", cascade="all, delete-orphan",
        order_by="TicketStatusHistory.changed_at",
    )
    evidence = relationship("RepairEvidence", back_populates="ticket", cascade="all, delete-orphan")
    feedback = relationship(
        "CitizenTicketFeedback", back_populates="ticket", cascade="all, delete-orphan",
        order_by="CitizenTicketFeedback.created_at",
    )

    __table_args__ = (
        Index("ix_tickets_jurisdiction_status", "jurisdiction_id", "status"),
        Index("ix_tickets_jurisdiction_priority", "jurisdiction_id", "priority"),
        Index("ix_tickets_status_created", "status", "created_at"),
    )

    def to_summary(self) -> dict:
        active = self.active_assignment()
        start = self.first_reported_at or self.created_at
        end = self.resolved_at or utcnow()
        pending_hours = None
        if start is not None:
            try:
                if start.tzinfo is None:
                    start = start.replace(tzinfo=end.tzinfo)
                pending_hours = round(max(0.0, (end - start).total_seconds() / 3600.0), 2)
            except TypeError:
                pending_hours = None
        active_statuses = {TicketStatus.OPEN, TicketStatus.TRIAGED, TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS}
        is_active = self.status in active_statuses
        now = utcnow()
        overdue = False
        if is_active:
            if self.sla_due_at is not None:
                due = self.sla_due_at
                if due.tzinfo is None:
                    due = due.replace(tzinfo=now.tzinfo)
                overdue = due < now
            elif pending_hours is not None:
                overdue = pending_hours > 7 * 24
        return {
            "id": str(self.id),
            "ticket_number": self.ticket_number,
            "title": self.title,
            "status": self.status.value if self.status else None,
            "priority": self.priority.value if self.priority else None,
            "priority_score": float(self.priority_score) if self.priority_score is not None else None,
            "severity_score": float(self.severity_score) if self.severity_score is not None else None,
            "verified_severity": self.verified_severity.value if self.verified_severity else None,
            "damage_type": self.damage_type.value if self.damage_type else None,
            "jurisdiction_id": uuid_str(self.jurisdiction_id),
            "jurisdiction": self.jurisdiction.to_summary() if self.jurisdiction else None,
            "road_segment": self.road_segment.to_summary() if self.road_segment else None,
            "report_count": self.report_count,
            "unique_reporter_count": self.unique_reporter_count or 0,
            "scoring_config_version": self.scoring_config_version,
            "scored_at": iso(self.scored_at),
            "priority_explanation": self.priority_factors,
            "location": self.location.to_dict() if hasattr(self.location, "to_dict") else None,
            "sla_due_at": iso(self.sla_due_at),
            "resolved_at": iso(self.resolved_at),
            "repair_submitted_at": iso(self.repair_submitted_at),
            "verification_started_at": iso(self.verification_started_at),
            "approved_at": iso(self.approved_at),
            "closed_at": iso(self.closed_at),
            "reopened_at": iso(self.reopened_at),
            "reopen_count": self.reopen_count or 0,
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
            "assignee": active.assignee.to_summary() if active and active.assignee else None,
            "team": active.team.to_summary() if active and active.team else None,
            "expected_completion_at": iso(active.expected_completion_at) if active else None,
            "pending_duration_hours": pending_hours,
            "pending_duration_days": round(pending_hours / 24.0, 2) if pending_hours is not None else None,
            "is_overdue": overdue,
        }

    def active_assignment(self) -> "TicketAssignment | None":
        for assignment in self.assignments:
            if assignment.status in (AssignmentStatus.ASSIGNED, AssignmentStatus.ACCEPTED) and not assignment.is_cancelled:
                return assignment
        return None

    def to_dict(self) -> dict:
        data = self.to_summary()
        data.update(
            {
                "description": self.description,
                "severity_score": float(self.severity_score) if self.severity_score is not None else None,
                "first_reported_at": iso(self.first_reported_at),
                "last_reported_at": iso(self.last_reported_at),
                "creator": self.creator.to_summary() if self.creator else None,
                "reports": [
                    {
                        "id": str(link.report.id),
                        "reference_code": link.report.reference_code,
                        "status": link.report.status.value if link.report.status else None,
                        "damage_type": link.report.damage_type.value if link.report.damage_type else None,
                        "severity_claim": link.report.severity_claim.value if link.report.severity_claim else None,
                        "description": link.report.description,
                        "address_text": link.report.address_text,
                        "gps_accuracy_m": link.report.gps_accuracy_m,
                        "captured_at": iso(link.report.captured_at),
                        "location_source": link.report.location_source,
                        "location_verified": bool(link.report.location_verified),
                        "processing_status": link.report.processing_status.value if link.report.processing_status else None,
                        "requires_manual_review": bool(link.report.requires_manual_review),
                        "location": link.report.location.to_dict() if hasattr(link.report.location, "to_dict") else None,
                        "submitted_at": iso(link.report.submitted_at),
                        "reporter": link.report.reporter.to_summary() if link.report.reporter else None,
                        "images": [image.to_dict() for image in link.report.images],
                        "is_primary": link.is_primary,
                        "linked_at": iso(link.linked_at),
                    }
                    for link in self.report_links
                    if link.report is not None
                ],
                "assignments": [assignment.to_dict() for assignment in self.assignments],
                "status_history": [entry.to_dict() for entry in self.status_history],
                "evidence": [item.to_dict() for item in self.evidence if not item.is_deleted],
            }
        )
        return data


class TicketReport(UUIDMixin, db.Model):
    """Links a citizen report to a maintenance ticket (many reports -> one ticket)."""

    __tablename__ = "ticket_reports"

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("damage_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    linked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)

    ticket = relationship("DamageTicket", back_populates="report_links")
    report = relationship("Report", back_populates="ticket_link")
    linked_by_user = relationship("User", foreign_keys=[linked_by])

    __table_args__ = (
        sa.UniqueConstraint("ticket_id", "report_id", name="uq_ticket_reports_ticket_report"),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "ticket_id": uuid_str(self.ticket_id),
            "report_id": uuid_str(self.report_id),
            "linked_by": uuid_str(self.linked_by),
            "linked_at": iso(self.linked_at),
            "is_primary": self.is_primary,
            "note": self.note,
        }


class TicketAssignment(UUIDMixin, TimestampMixin, db.Model):
    """Assigns a ticket to an authority user (field crew / engineer)."""

    __tablename__ = "ticket_assignments"

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("damage_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assignee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[AssignmentStatus] = mapped_column(
        enum_column(AssignmentStatus), nullable=False, default=AssignmentStatus.ASSIGNED, server_default="assigned"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("repair_teams.id", ondelete="SET NULL"), nullable=True, index=True
    )
    expected_completion_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    ticket = relationship("DamageTicket", back_populates="assignments")
    assignee = relationship("User", foreign_keys=[assignee_id])
    assigner = relationship("User", foreign_keys=[assigned_by])
    team = relationship("RepairTeam")

    __table_args__ = (
        # Only one active (assigned/accepted) assignment per ticket.
        Index(
            "uq_active_assignment_per_ticket",
            "ticket_id",
            unique=True,
            sqlite_where=text("status IN ('assigned', 'accepted')"),
            postgresql_where=text("status IN ('assigned', 'accepted')"),
        ),
        Index("ix_ticket_assignments_assignee_status", "assignee_id", "status"),
    )

    @property
    def is_active(self) -> bool:
        return self.status in (AssignmentStatus.ASSIGNED, AssignmentStatus.ACCEPTED)

    @property
    def is_cancelled(self) -> bool:
        return self.status == AssignmentStatus.CANCELLED

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "ticket_id": uuid_str(self.ticket_id),
            "assignee_id": uuid_str(self.assignee_id),
            "assignee": self.assignee.to_summary() if self.assignee else None,
            "assigned_by": uuid_str(self.assigned_by),
            "assigner": self.assigner.to_summary() if self.assigner else None,
            "team_id": uuid_str(self.team_id),
            "team": self.team.to_dict(respect_visibility=False) if self.team else None,
            "expected_completion_at": iso(self.expected_completion_at),
            "reason": self.reason,
            "status": self.status.value if self.status else None,
            "notes": self.notes,
            "assigned_at": iso(self.assigned_at),
            "accepted_at": iso(self.accepted_at),
            "completed_at": iso(self.completed_at),
        }


class TicketStatusHistory(UUIDMixin, db.Model):
    """Append-only status change log for a ticket."""

    __tablename__ = "ticket_status_history"

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("damage_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    from_status: Mapped[TicketStatus | None] = mapped_column(enum_column(TicketStatus), nullable=True)
    to_status: Mapped[TicketStatus] = mapped_column(enum_column(TicketStatus), nullable=False)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    details: Mapped[dict | None] = mapped_column("details", JSON, nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    ticket = relationship("DamageTicket", back_populates="status_history")
    changed_by_user = relationship("User", foreign_keys=[changed_by])

    __table_args__ = (Index("ix_ticket_status_history_ticket_changed", "ticket_id", "changed_at"),)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "ticket_id": uuid_str(self.ticket_id),
            "from_status": self.from_status.value if self.from_status else None,
            "to_status": self.to_status.value if self.to_status else None,
            "changed_by": uuid_str(self.changed_by),
            "changed_by_user": self.changed_by_user.to_summary() if self.changed_by_user else None,
            "reason": self.reason,
            "details": self.details,
            "changed_at": iso(self.changed_at),
        }


class RepairEvidence(UUIDMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    """Photo evidence attached to a ticket or assignment (before/after/verification)."""

    __tablename__ = "repair_evidence"

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("damage_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    assignment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ticket_assignments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    evidence_type: Mapped[EvidenceType] = mapped_column(
        enum_column(EvidenceType), nullable=False, default=EvidenceType.COMPLETION, server_default="completion"
    )
    storage_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="supabase", server_default="supabase")
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    location: Mapped[object | None] = mapped_column(Geography("POINT"), nullable=True)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # After-repair evidence verification fields.
    gps_accuracy_m: Mapped[float | None] = mapped_column(sa.Float, nullable=True)
    perceptual_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    image_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    image_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", server_default="pending"
    )
    verification_checks: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    yolo_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    quality_result: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    location_distance_m: Mapped[float | None] = mapped_column(sa.Float, nullable=True)
    location_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    similarity_score: Mapped[float | None] = mapped_column(sa.Float, nullable=True)
    duplicate_detected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    ticket = relationship("DamageTicket", back_populates="evidence")
    uploader = relationship("User", foreign_keys=[uploaded_by])
    reviewer = relationship("User", foreign_keys=[reviewed_by])

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "ticket_id": uuid_str(self.ticket_id),
            "assignment_id": uuid_str(self.assignment_id),
            "uploaded_by": uuid_str(self.uploaded_by),
            "uploader": self.uploader.to_summary() if self.uploader else None,
            "evidence_type": self.evidence_type.value if self.evidence_type else None,
            "storage_provider": self.storage_provider,
            "storage_path": self.storage_path,
            "original_filename": self.original_filename,
            "mime_type": self.mime_type,
            "size_bytes": self.size_bytes,
            "checksum_sha256": self.checksum_sha256,
            "perceptual_hash": self.perceptual_hash,
            "image_width": self.image_width,
            "image_height": self.image_height,
            "verification_status": self.verification_status,
            "verification_checks": self.verification_checks,
            "yolo_result": self.yolo_result,
            "quality_result": self.quality_result,
            "location_distance_m": self.location_distance_m,
            "location_verified": bool(self.location_verified),
            "similarity_score": self.similarity_score,
            "duplicate_detected": bool(self.duplicate_detected),
            "review_reason": self.review_reason,
            "reviewed_by": uuid_str(self.reviewed_by),
            "reviewed_at": iso(self.reviewed_at),
            "note": self.note,
            "location": self.location.to_dict() if hasattr(self.location, "to_dict") else None,
            "gps_accuracy_m": self.gps_accuracy_m,
            "captured_at": iso(self.captured_at),
            "created_at": iso(self.created_at),
        }


class CitizenTicketFeedback(UUIDMixin, TimestampMixin, db.Model):
    """Citizen repair confirmation or dispute linked to a maintenance ticket.

    A citizen confirmation never closes a ticket on its own; an authority must
    still review and close the ticket.
    """

    __tablename__ = "citizen_ticket_feedback"

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("damage_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("reports.id", ondelete="SET NULL"), nullable=True, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    feedback_type: Mapped[str] = mapped_column(String(24), nullable=False)  # confirm_repair | dispute_repair | comment
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    ticket = relationship("DamageTicket", back_populates="feedback")
    report = relationship("Report")
    user = relationship("User")

    __table_args__ = (
        sa.CheckConstraint(
            "feedback_type IN ('confirm_repair', 'dispute_repair', 'comment')",
            name="ck_citizen_ticket_feedback_type",
        ),
        Index("ix_citizen_ticket_feedback_ticket_created", "ticket_id", "created_at"),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "ticket_id": uuid_str(self.ticket_id),
            "report_id": uuid_str(self.report_id),
            "user_id": uuid_str(self.user_id),
            "user_name": self.user.full_name if self.user else None,
            "feedback_type": self.feedback_type,
            "comment": self.comment,
            "created_at": iso(self.created_at),
        }


class RepairTeam(UUIDMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    """A repair crew that can be assigned to tickets in one jurisdiction."""

    __tablename__ = "repair_teams"

    jurisdiction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jurisdictions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    contact_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    specializations: Mapped[list | None] = mapped_column(JSON, nullable=True)
    lead_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=sa.true())
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    jurisdiction = relationship("Jurisdiction")
    lead_user = relationship("User", foreign_keys=[lead_user_id])

    __table_args__ = (Index("ix_repair_teams_jurisdiction_active", "jurisdiction_id", "is_active"),)

    def to_summary(self) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "jurisdiction_id": uuid_str(self.jurisdiction_id),
            "lead_user_id": uuid_str(self.lead_user_id),
        }

    def to_dict(self, *, respect_visibility: bool = False) -> dict:
        data = self.to_summary()
        data.update(
            {
                "jurisdiction": self.jurisdiction.to_summary() if self.jurisdiction else None,
                "contact_name": self.contact_name,
                "contact_phone": self.contact_phone,
                "contact_email": self.contact_email,
                "specializations": self.specializations or [],
                "lead_user": self.lead_user.to_summary() if self.lead_user else None,
                "is_active": bool(self.is_active),
                "created_at": iso(self.created_at),
                "updated_at": iso(self.updated_at),
            }
        )
        return data


class TicketInvestigationNote(UUIDMixin, db.Model):
    """Authority investigation finding, note or further-inspection request on a ticket."""

    __tablename__ = "ticket_investigation_notes"

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("damage_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("reports.id", ondelete="SET NULL"), nullable=True, index=True
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    note_type: Mapped[str] = mapped_column(String(24), nullable=False, default="finding", server_default="finding")
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    ticket = relationship("DamageTicket")
    report = relationship("Report")
    author = relationship("User")

    __table_args__ = (Index("ix_ticket_investigation_ticket_created", "ticket_id", "created_at"),)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "ticket_id": uuid_str(self.ticket_id),
            "report_id": uuid_str(self.report_id),
            "author_id": uuid_str(self.author_id),
            "author": self.author.to_summary() if self.author else None,
            "note_type": self.note_type,
            "body": self.body,
            "created_at": iso(self.created_at),
        }
