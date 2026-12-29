"""Jurisdictions and road segments."""
from __future__ import annotations

import uuid
from decimal import Decimal

import sqlalchemy as sa
from datetime import datetime
from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import SoftDeleteMixin, TimestampMixin, UUIDMixin
from app.models.types import Geography
from app.utils.geo import wkt_to_geojson
from app.utils.serializers import iso, uuid_str


class Jurisdiction(UUIDMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    """An administrative area (city zone, ward, district)."""

    __tablename__ = "jurisdictions"

    name: Mapped[str] = mapped_column(String(150), nullable=False, unique=True)
    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    boundary: Mapped[object | None] = mapped_column(Geography("POLYGON"), nullable=True)
    center: Mapped[object | None] = mapped_column(Geography("POINT"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=sa.true())

    users = relationship("User", back_populates="jurisdiction", foreign_keys="User.jurisdiction_id")
    road_segments = relationship("RoadSegment", back_populates="jurisdiction")

    def to_summary(self) -> dict:
        return {"id": str(self.id), "name": self.name, "code": self.code}

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "code": self.code,
            "description": self.description,
            "center": self.center.to_dict() if hasattr(self.center, "to_dict") else None,
            "boundary": wkt_to_geojson(self.boundary),
            "is_active": self.is_active,
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }


class RoadSegment(UUIDMixin, TimestampMixin, SoftDeleteMixin, db.Model):
    """A named stretch of road inside a jurisdiction."""

    __tablename__ = "road_segments"

    jurisdiction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("jurisdictions.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    road_code: Mapped[str | None] = mapped_column(String(60), nullable=True)
    road_class: Mapped[str | None] = mapped_column(String(30), nullable=True)
    geometry: Mapped[object | None] = mapped_column(Geography("LINESTRING"), nullable=True)
    length_m: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=sa.true())
    # Phase 4 road-health and factor inputs. Null means unavailable (never fabricated).
    condition_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    active_ticket_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_inspection_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_condition_calculated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    traffic_exposure: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    near_school_hospital: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    jurisdiction = relationship("Jurisdiction", back_populates="road_segments")
    health_snapshots = relationship(
        "RoadHealthSnapshot", back_populates="road_segment", cascade="all, delete-orphan",
        order_by="RoadHealthSnapshot.calculated_at",
    )

    __table_args__ = (
        UniqueConstraint("jurisdiction_id", "road_code", name="uq_road_segments_jurisdiction_code"),
        Index("ix_road_segments_jurisdiction_active", "jurisdiction_id", "is_active"),
    )

    def to_summary(self) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "road_code": self.road_code,
            "jurisdiction_id": uuid_str(self.jurisdiction_id),
        }

    def to_dict(self) -> dict:
        data = self.to_summary()
        data.update(
            {
                "road_class": self.road_class,
                "geometry": wkt_to_geojson(self.geometry),
                "length_m": float(self.length_m) if self.length_m is not None else None,
                "condition_score": float(self.condition_score) if self.condition_score is not None else None,
                "active_ticket_count": self.active_ticket_count or 0,
                "last_inspection_at": iso(self.last_inspection_at),
                "last_condition_calculated_at": iso(self.last_condition_calculated_at),
                "traffic_exposure": float(self.traffic_exposure) if self.traffic_exposure is not None else None,
                "near_school_hospital": self.near_school_hospital,
                "is_active": self.is_active,
                "jurisdiction": self.jurisdiction.to_summary() if self.jurisdiction else None,
                "created_at": iso(self.created_at),
                "updated_at": iso(self.updated_at),
            }
        )
        return data


class RoadHealthSnapshot(UUIDMixin, db.Model):
    """Append-only record of one road health calculation (score trends and audit trail)."""

    __tablename__ = "road_health_snapshots"

    road_segment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    condition_score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    health_grade: Mapped[str] = mapped_column(String(24), nullable=False, default="not_assessed")
    active_ticket_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    factors: Mapped[dict | None] = mapped_column(sa.JSON, nullable=True)
    trigger: Mapped[str] = mapped_column(String(48), nullable=False, default="calculation", server_default="calculation")
    calculated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=datetime.utcnow)

    road_segment = relationship("RoadSegment", back_populates="health_snapshots")

    __table_args__ = (Index("ix_road_health_snapshots_segment_time", "road_segment_id", "calculated_at"),)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "road_segment_id": uuid_str(self.road_segment_id),
            "condition_score": float(self.condition_score) if self.condition_score is not None else None,
            "health_grade": self.health_grade,
            "active_ticket_count": self.active_ticket_count or 0,
            "factors": self.factors or {},
            "trigger": self.trigger,
            "calculated_at": iso(self.calculated_at),
        }
