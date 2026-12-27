"""Phase 2 inference tracking: durable jobs (transactional outbox), predictions and worker heartbeats."""
from __future__ import annotations

import uuid
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import TimestampMixin, UUIDMixin, utcnow
from app.models.enums import (
    InferenceJobStatus,
    PredictionDecision,
    PredictionStatus,
    ReportProcessingStatus,
    WorkerStatus,
    enum_column,
)
from app.utils.serializers import iso, uuid_str


class InferenceJob(UUIDMixin, TimestampMixin, db.Model):
    """One inference job per report image.

    The row is both the job tracker and the transactional outbox record: it is
    inserted in the same transaction as the report/image, then handed to the
    queue by the outbox relay (`dispatch_pending_jobs`). State changes use
    compare-and-set updates guarded by `status` and the optimistic lock `version`.
    """

    __tablename__ = "inference_jobs"

    job_key: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_image_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("report_images.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    status: Mapped[InferenceJobStatus] = mapped_column(
        enum_column(InferenceJobStatus), nullable=False, default=InferenceJobStatus.PENDING,
        server_default="pending", index=True,
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3, server_default="3")
    # Optimistic lock column (SQLAlchemy bumps it on ORM updates; CAS updates set it explicitly).
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    worker_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    rq_job_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    enqueued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    report = relationship("Report", back_populates="inference_jobs")
    image = relationship("ReportImage", back_populates="inference_job")
    prediction = relationship(
        "InferencePrediction", back_populates="job", uselist=False, cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_inference_jobs_status_created", "status", "created_at"),
        Index("ix_inference_jobs_report_status", "report_id", "status"),
    )

    @property
    def report_image(self):
        return self.image

    @property
    def report_image_id_value(self) -> str | None:
        return uuid_str(self.report_image_id)

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "job_key": self.job_key,
            "report_id": uuid_str(self.report_id),
            "report_image_id": uuid_str(self.report_image_id),
            "status": self.status.value if self.status else None,
            "attempts": self.attempts,
            "max_attempts": self.max_attempts,
            "worker_id": self.worker_id,
            "rq_job_id": self.rq_job_id,
            "enqueued_at": iso(self.enqueued_at),
            "started_at": iso(self.started_at),
            "finished_at": iso(self.finished_at),
            "next_attempt_at": iso(self.next_attempt_at),
            "last_error": self.last_error,
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }


class InferencePrediction(UUIDMixin, TimestampMixin, db.Model):
    """Stored inference result for one report image.

    Unique on `job_id`, `report_image_id` and `(report_id, report_image_id)` so a
    job retry or duplicate execution can never create a second prediction row.
    """

    __tablename__ = "inference_predictions"

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inference_jobs.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    report_image_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("report_images.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    status: Mapped[PredictionStatus] = mapped_column(
        enum_column(PredictionStatus), nullable=False, default=PredictionStatus.COMPLETED,
        server_default="completed",
    )
    decision: Mapped[PredictionDecision] = mapped_column(
        enum_column(PredictionDecision), nullable=False, default=PredictionDecision.NO_DAMAGE_DETECTED,
        server_default="no_damage_detected",
    )
    detected_damage: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    detected_damage_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    damage_categories: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    class_labels: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    bounding_boxes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    confidence_scores: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    ensemble_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    model_versions: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    inference_duration_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    image_quality_warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    decision_reasons: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    requires_manual_review: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.false()
    )
    decision_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    image_width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    image_height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    annotated_preview_provider: Mapped[str | None] = mapped_column(String(20), nullable=True)
    annotated_preview_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    worker_id: Mapped[str | None] = mapped_column(String(120), nullable=True)

    job = relationship("InferenceJob", back_populates="prediction")
    report = relationship("Report", back_populates="predictions")
    image = relationship("ReportImage", back_populates="prediction")

    __table_args__ = (
        sa.UniqueConstraint("report_id", "report_image_id", name="uq_inference_predictions_report_image"),
    )

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "job_id": uuid_str(self.job_id),
            "report_id": uuid_str(self.report_id),
            "report_image_id": uuid_str(self.report_image_id),
            "status": self.status.value if self.status else None,
            "decision": self.decision.value if self.decision else None,
            "decision_message": self.decision_message,
            "detected_damage": self.detected_damage,
            "detected_damage_type": self.detected_damage_type,
            "damage_categories": self.damage_categories or [],
            "class_labels": self.class_labels or [],
            "bounding_boxes": self.bounding_boxes or [],
            "confidence_scores": self.confidence_scores or [],
            "ensemble_metadata": self.ensemble_metadata or {},
            "model_versions": self.model_versions or {},
            "inference_duration_ms": self.inference_duration_ms,
            "image_quality_warnings": self.image_quality_warnings or [],
            "decision_reasons": self.decision_reasons or [],
            "requires_manual_review": bool(self.requires_manual_review),
            "image_width": self.image_width,
            "image_height": self.image_height,
            "annotated_preview_path": self.annotated_preview_path,
            "annotated_preview_provider": self.annotated_preview_provider,
            "error_message": self.error_message,
            "attempt": self.attempt,
            "worker_id": self.worker_id,
            "created_at": iso(self.created_at),
            "updated_at": iso(self.updated_at),
        }


class InferenceWorker(UUIDMixin, TimestampMixin, db.Model):
    """Heartbeat of one inference worker process, for health monitoring."""

    __tablename__ = "inference_workers"

    worker_id: Mapped[str] = mapped_column(String(120), nullable=False, unique=True, index=True)
    hostname: Mapped[str | None] = mapped_column(String(120), nullable=True)
    pid: Mapped[int | None] = mapped_column(Integer, nullable=True)
    device: Mapped[str | None] = mapped_column(String(40), nullable=True)
    queue_backend: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[WorkerStatus] = mapped_column(
        enum_column(WorkerStatus), nullable=False, default=WorkerStatus.STARTING, server_default="starting"
    )
    engine_loaded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=sa.false())
    model_versions: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    current_job_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    processed_jobs: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    failed_jobs: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def is_healthy(self, *, stale_after_seconds: int, now: datetime | None = None) -> bool:
        if self.status == WorkerStatus.STOPPED:
            return False
        if self.last_heartbeat_at is None:
            return False
        reference = now or utcnow()
        heartbeat = self.last_heartbeat_at
        if heartbeat.tzinfo is None:
            heartbeat = heartbeat.replace(tzinfo=reference.tzinfo)
        return (reference - heartbeat).total_seconds() <= stale_after_seconds

    def to_dict(self, *, stale_after_seconds: int = 60, now: datetime | None = None) -> dict:
        return {
            "worker_id": self.worker_id,
            "hostname": self.hostname,
            "pid": self.pid,
            "device": self.device,
            "queue_backend": self.queue_backend,
            "status": self.status.value if self.status else None,
            "engine_loaded": bool(self.engine_loaded),
            "model_versions": self.model_versions or {},
            "current_job_id": self.current_job_id,
            "processed_jobs": self.processed_jobs,
            "failed_jobs": self.failed_jobs,
            "started_at": iso(self.started_at),
            "last_heartbeat_at": iso(self.last_heartbeat_at),
            "stopped_at": iso(self.stopped_at),
            "healthy": self.is_healthy(stale_after_seconds=stale_after_seconds, now=now),
        }


# Re-exported for convenience in services that only import models.
__all__ = [
    "InferenceJob",
    "InferencePrediction",
    "InferenceWorker",
    "InferenceJobStatus",
    "PredictionDecision",
    "PredictionStatus",
    "ReportProcessingStatus",
    "WorkerStatus",
]
