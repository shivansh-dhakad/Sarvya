"""Citizen reports and their original image evidence."""
from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDMixin, utcnow
from app.models.enums import DamageType, ReportProcessingStatus, ReportStatus, SeverityLevel, enum_column
from app.models.types import Geography
from app.utils.serializers import iso, uuid_str


class Report(UUIDMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    """A citizen-submitted road damage observation.

    A report is independent from a `DamageTicket`: many reports can be linked
    to one ticket, and each report keeps its own reporter and evidence.
    """

    __tablename__ = "reports"

    reference_code: Mapped[str] = mapped_column(String(24), nullable=False, unique=True, index=True)
    reporter_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    jurisdiction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jurisdictions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    road_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("road_segments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    damage_type: Mapped[DamageType] = mapped_column(
        enum_column(DamageType), nullable=False, default=DamageType.UNKNOWN, server_default="unknown"
    )
    severity_claim: Mapped[SeverityLevel | None] = mapped_column(enum_column(SeverityLevel), nullable=True)
    location: Mapped[object] = mapped_column(Geography("POINT"), nullable=False)
    address_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    gps_accuracy_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    location_source: Mapped[str] = mapped_column(String(16), nullable=False, default="manual", server_default="manual")
    location_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    status: Mapped[ReportStatus] = mapped_column(
        enum_column(ReportStatus), nullable=False, default=ReportStatus.SUBMITTED, server_default="submitted"
    )
    client_uuid: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    # Phase 4: road-segment association and duplicate-matching audit trail.
    road_assignment_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="unassigned", server_default="unassigned"
    )
    match_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # Phase 2: asynchronous image-analysis state. Never used to set severity or priority.
    processing_status: Mapped[ReportProcessingStatus] = mapped_column(
        enum_column(ReportProcessingStatus), nullable=False,
        default=ReportProcessingStatus.NO_IMAGES, server_default="no_images", index=True,
    )
    requires_manual_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.false()
    )
    manual_review_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    manual_review_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    manual_review_requested_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    reporter = relationship("User", foreign_keys=[reporter_id])
    manual_review_requester = relationship("User", foreign_keys=[manual_review_requested_by])
    jurisdiction = relationship("Jurisdiction")
    road_segment = relationship("RoadSegment")
    images = relationship(
        "ReportImage", back_populates="report", cascade="all, delete-orphan", order_by="ReportImage.created_at"
    )
    ticket_link = relationship("TicketReport", back_populates="report", uselist=False)
    predictions = relationship(
        "InferencePrediction", back_populates="report", cascade="all, delete-orphan",
        order_by="InferencePrediction.created_at",
    )
    inference_jobs = relationship(
        "InferenceJob", back_populates="report", cascade="all, delete-orphan",
        order_by="InferenceJob.created_at",
    )

    __table_args__ = (
        Index("ix_reports_jurisdiction_status", "jurisdiction_id", "status"),
        Index("ix_reports_reporter_created", "reporter_id", "created_at"),
    )

    def to_dict(self, *, include_images: bool = True, include_ticket: bool = True) -> dict:
        data = {
            "id": str(self.id),
            "reference_code": self.reference_code,
            "reporter_id": uuid_str(self.reporter_id),
            "reporter": self.reporter.to_summary() if self.reporter else None,
            "jurisdiction_id": uuid_str(self.jurisdiction_id),
            "jurisdiction": self.jurisdiction.to_summary() if self.jurisdiction else None,
            "road_segment_id": uuid_str(self.road_segment_id),
            "road_segment": self.road_segment.to_summary() if self.road_segment else None,
            "description": self.description,
            "damage_type": self.damage_type.value if self.damage_type else None,
            "severity_claim": self.severity_claim.value if self.severity_claim else None,
            "location": self.location.to_dict() if hasattr(self.location, "to_dict") else None,
            "address_text": self.address_text,
            "gps_accuracy_m": self.gps_accuracy_m,
            "captured_at": iso(self.captured_at),
            "location_source": self.location_source,
            "location_verified": bool(self.location_verified),
            "status": self.status.value if self.status else None,
            "processing_status": self.processing_status.value if self.processing_status else None,
            "requires_manual_review": bool(self.requires_manual_review),
            "manual_review": {
                "requested": self.manual_review_requested_at is not None,
                "requested_at": iso(self.manual_review_requested_at),
                "reason": self.manual_review_reason,
                "requested_by": uuid_str(self.manual_review_requested_by),
            },
            "road_assignment_status": self.road_assignment_status or ("assigned" if self.road_segment_id else "unassigned"),
            "match_metadata": self.match_metadata,
            "submitted_at": iso(self.submitted_at),
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }
        if include_images:
            data["images"] = [image.to_dict() for image in self.images]
        if include_ticket:
            link = self.ticket_link
            data["ticket"] = (
                {
                    "id": str(link.ticket.id),
                    "ticket_number": link.ticket.ticket_number,
                    "status": link.ticket.status.value if link.ticket.status else None,
                    "priority": link.ticket.priority.value if link.ticket.priority else None,
                    "is_merged": bool(not link.is_primary and (link.ticket.report_count or 0) > 1),
                    "report_count": link.ticket.report_count or 1,
                }
                if link and link.ticket
                else None
            )
        return data


class ReportImage(UUIDMixin, TimestampMixin, db.Model):
    """Original evidence image for a report. The file lives in Supabase Storage (or local disk in dev)."""

    __tablename__ = "report_images"

    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    storage_provider: Mapped[str] = mapped_column(String(20), nullable=False, default="supabase", server_default="supabase")
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    image_role: Mapped[str] = mapped_column(String(16), nullable=False, default="context", server_default="context")
    captured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    redacted_storage_provider: Mapped[str | None] = mapped_column(String(20), nullable=True)
    redacted_storage_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    redaction_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", server_default="pending")
    redaction_summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    report = relationship("Report", back_populates="images")
    inference_job = relationship("InferenceJob", back_populates="image", uselist=False)
    prediction = relationship("InferencePrediction", back_populates="image", uselist=False)

    def to_dict(self, *, hide_private_paths: bool = False) -> dict:
        data = {
            "id": str(self.id),
            "report_id": uuid_str(self.report_id),
            "storage_provider": self.storage_provider,
            "original_filename": self.original_filename,
            "mime_type": self.mime_type,
            "size_bytes": self.size_bytes,
            "width": self.width,
            "height": self.height,
            "checksum_sha256": self.checksum_sha256,
            "is_primary": self.is_primary,
            "image_role": self.image_role or "context",
            "captured_at": iso(self.captured_at),
            "redaction_status": self.redaction_status or "pending",
            "redaction_summary": self.redaction_summary,
            "created_at": iso(self.created_at),
        }
        if not hide_private_paths:
            data["storage_path"] = self.storage_path
        return data
