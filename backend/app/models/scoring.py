"""Hotspots, scoring configurations and scoring factors."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

import sqlalchemy as sa
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDMixin, utcnow
from app.models.enums import HotspotStatus, enum_column
from sqlalchemy import JSON
from app.models.types import Geography
from app.utils.geo import wkt_to_geojson
from app.utils.serializers import iso, uuid_str

# Canonical display/processing order of scoring factors (weights first, thresholds last).
FACTOR_KEY_ORDER = (
    "damage_severity",
    "road_importance",
    "unique_reports",
    "pending_duration",
    "traffic_exposure",
    "priority_thresholds",
)


def factor_sort_key(factor_key: str) -> tuple[int, str]:
    try:
        return (FACTOR_KEY_ORDER.index(factor_key), factor_key)
    except ValueError:
        return (len(FACTOR_KEY_ORDER), factor_key)


class Hotspot(UUIDMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    """A cluster of reports/tickets in a small area with an aggregated risk score."""

    __tablename__ = "hotspots"

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    jurisdiction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jurisdictions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    road_segment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("road_segments.id", ondelete="SET NULL"), nullable=True, index=True
    )
    center: Mapped[object | None] = mapped_column(Geography("POINT"), nullable=True)
    boundary: Mapped[object | None] = mapped_column(Geography("POLYGON"), nullable=True)
    radius_m: Mapped[int | None] = mapped_column(Integer, nullable=True)
    risk_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    report_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    ticket_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Phase 4 hotspot intelligence fields.
    unique_reporter_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    distinct_ticket_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    critical_ticket_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    active_report_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    avg_priority_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    max_priority_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="normal", server_default="normal")
    window_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    config_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[HotspotStatus] = mapped_column(
        enum_column(HotspotStatus), nullable=False, default=HotspotStatus.ACTIVE, server_default="active"
    )
    first_detected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_detected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    jurisdiction = relationship("Jurisdiction")
    road_segment = relationship("RoadSegment")

    def to_summary(self) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "status": self.status.value if self.status else None,
            "risk_score": float(self.risk_score) if self.risk_score is not None else None,
            "jurisdiction_id": uuid_str(self.jurisdiction_id),
        }

    def to_dict(self) -> dict:
        data = self.to_summary()
        data.update(
            {
                "road_segment_id": uuid_str(self.road_segment_id),
                "center": self.center.to_dict() if hasattr(self.center, "to_dict") else None,
                "boundary": wkt_to_geojson(self.boundary),
                "radius_m": self.radius_m,
                "report_count": self.report_count,
                "ticket_count": self.ticket_count,
                "unique_reporter_count": self.unique_reporter_count or 0,
                "distinct_ticket_count": self.distinct_ticket_count or 0,
                "critical_ticket_count": self.critical_ticket_count or 0,
                "active_report_count": self.active_report_count or 0,
                "avg_priority_score": float(self.avg_priority_score) if self.avg_priority_score is not None else None,
                "max_priority_score": float(self.max_priority_score) if self.max_priority_score is not None else None,
                "severity": self.severity or "normal",
                "window_days": self.window_days,
                "config_version": self.config_version,
                "created_date": iso(self.first_detected_at or self.created_at),
                "jurisdiction": self.jurisdiction.to_summary() if self.jurisdiction else None,
                "first_detected_at": iso(self.first_detected_at),
                "last_detected_at": iso(self.last_detected_at),
                "created_at": iso(self.created_at),
                "updated_at": iso(self.updated_at),
            }
        )
        return data


class ScoringConfiguration(UUIDMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    """Versioned set of scoring factors. Exactly one configuration is active at a time."""

    __tablename__ = "scoring_configurations"

    name: Mapped[str] = mapped_column(String(100), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    # Phase 4: geospatial/congiguration settings (matching radius, hotspot thresholds, windows).
    settings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    factors = relationship(
        "ScoringFactor", back_populates="configuration", cascade="all, delete-orphan", order_by="ScoringFactor.factor_key"
    )
    creator = relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        UniqueConstraint("name", "version", name="uq_scoring_configurations_name_version"),
        # A single active configuration (partial unique index supported by PostgreSQL and SQLite).
        Index(
            "uq_scoring_single_active",
            "is_active",
            unique=True,
            sqlite_where=text("is_active = 1"),
            postgresql_where=text("is_active = true"),
        ),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "is_active": self.is_active,
            "settings": self.settings or {},
            "effective_from": iso(self.effective_from),
            "effective_to": iso(self.effective_to),
            "factors": [
                factor.to_dict()
                for factor in sorted(self.factors, key=lambda item: factor_sort_key(item.factor_key))
            ],
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }


class TicketScoreSnapshot(UUIDMixin, db.Model):
    """Append-only record of one ticket scoring calculation (explainable scoring history)."""

    __tablename__ = "ticket_score_snapshots"

    ticket_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("damage_tickets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    configuration_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("scoring_configurations.id", ondelete="SET NULL"), nullable=True
    )
    configuration_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    priority: Mapped[str | None] = mapped_column(String(16), nullable=True)
    damage_severity_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    factors: Mapped[list | None] = mapped_column(JSON, nullable=True)
    explanation: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    trigger: Mapped[str] = mapped_column(String(32), nullable=False, default="calculation", server_default="calculation")
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (Index("ix_ticket_score_snapshots_ticket_time", "ticket_id", "calculated_at"),)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "ticket_id": uuid_str(self.ticket_id),
            "configuration_id": uuid_str(self.configuration_id),
            "configuration_version": self.configuration_version,
            "score": float(self.score) if self.score is not None else None,
            "priority": self.priority,
            "damage_severity_score": float(self.damage_severity_score) if self.damage_severity_score is not None else None,
            "factors": self.factors or [],
            "explanation": self.explanation or {},
            "trigger": self.trigger,
            "calculated_at": iso(self.calculated_at),
        }


class ScoringFactor(UUIDMixin, TimestampMixin, db.Model):
    """One weighted factor of a scoring configuration (e.g. damage type, report count)."""

    __tablename__ = "scoring_factors"

    configuration_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("scoring_configurations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    factor_key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str | None] = mapped_column(String(120), nullable=True)
    weight: Mapped[Decimal] = mapped_column(Numeric(6, 4), nullable=False, default=Decimal("0"))
    parameters: Mapped[dict] = mapped_column(sa.JSON, nullable=False, default=dict)
    description: Mapped[str | None] = mapped_column(String(255), nullable=True)

    configuration = relationship("ScoringConfiguration", back_populates="factors")

    __table_args__ = (
        UniqueConstraint("configuration_id", "factor_key", name="uq_scoring_factors_config_key"),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "configuration_id": uuid_str(self.configuration_id),
            "factor_key": self.factor_key,
            "label": self.label,
            "weight": float(self.weight) if self.weight is not None else None,
            "parameters": self.parameters or {},
            "description": self.description,
        }
