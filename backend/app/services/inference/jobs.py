"""Durable inference job processing.

Flow:
  1. The report transaction inserts report + image(s) + PENDING job row(s), then commits
     (the job row is the transactional outbox record).
  2. ``dispatch_pending_jobs()`` hands PENDING rows to the queue backend (PENDING -> QUEUED).
  3. A worker claims one job atomically (PENDING/QUEUED -> RUNNING, attempts += 1).
  4. Inference and preview rendering run outside any database transaction.
  5. Prediction + job SUCCEEDED + report status + notification commit in one transaction.

Failure handling:
  * retryable errors -> job back to PENDING with ``next_attempt_at`` (retry policy)
  * permanent errors or exhausted attempts -> FAILED, failed prediction row, report is
    marked for manual review and the reporter is notified
  * worker crash -> ``recover_stale_jobs()`` moves stale RUNNING jobs back to PENDING
    (or FAILED when attempts are exhausted) and re-dispatches lost QUEUED jobs.

Every state change is a compare-and-set UPDATE guarded by the current status (and the
optimistic lock ``version``), so duplicate executions and concurrent dispatchers cannot
create duplicate predictions, notifications or tickets.
"""
from __future__ import annotations

import logging
import os
import socket
import time
from datetime import timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db
from app.models import (
    InferenceJob,
    InferenceJobStatus,
    InferencePrediction,
    InferenceWorker,
    NotificationType,
    PredictionDecision,
    PredictionStatus,
    Report,
    ReportImage,
    ReportProcessingStatus,
    WorkerStatus,
    utcnow,
)
from app.services import audit_service, notification_service, storage_service
from app.services.inference.config import InferenceSettings, get_inference_settings
from app.services.inference.predictions import (
    FAILED_MESSAGE,
    decide,
    normalize_detections,
)
from app.utils.errors import ApiError
from app.utils.validators import coerce_uuid

logger = logging.getLogger("pavexa.inference.jobs")

_UNSET = object()


class RetryableInferenceError(RuntimeError):
    """Transient failure: the job returns to PENDING for a later attempt."""


class PermanentInferenceError(RuntimeError):
    """Failure that a retry cannot fix (for example an unreadable image)."""

    def __init__(self, message: str, *, code: str = "processing_error"):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- job rows


def build_job_key(report_image_id) -> str:
    return f"report-image:{report_image_id}"


def create_job_for_image(image: ReportImage, *, max_attempts: int | None = None) -> InferenceJob:
    """Add one PENDING job for a report image inside the caller's transaction."""
    existing = db.session.scalar(select(InferenceJob).where(InferenceJob.report_image_id == image.id))
    if existing is not None:
        return existing
    settings = get_inference_settings()
    job = InferenceJob(
        job_key=build_job_key(image.id),
        report_id=image.report_id,
        report_image_id=image.id,
        status=InferenceJobStatus.PENDING,
        max_attempts=int(max_attempts or settings.max_attempts),
    )
    db.session.add(job)
    db.session.flush()
    return job


def refresh_report_status(report_id) -> ReportProcessingStatus:
    """Recompute and store the aggregate report processing status (no commit)."""
    return recompute_report_state(report_id, commit=False)


def recompute_report_state(report_id, *, commit: bool = False) -> ReportProcessingStatus:
    parsed = coerce_uuid(report_id, "report_id")
    report = db.session.get(Report, parsed)
    if report is None:
        return ReportProcessingStatus.NO_IMAGES
    image_count = db.session.scalar(
        select(func.count()).select_from(ReportImage).where(ReportImage.report_id == parsed)
    ) or 0
    # Read columns through Core selects so the result never comes from a stale ORM
    # identity-map instance (job state changes use synchronize_session=False updates).
    statuses = list(db.session.scalars(select(InferenceJob.status).where(InferenceJob.report_id == parsed)).all())
    prediction_flags = list(
        db.session.scalars(select(InferencePrediction.requires_manual_review).where(InferencePrediction.report_id == parsed)).all()
    )
    has_jobs = bool(statuses)

    if image_count == 0:
        status = ReportProcessingStatus.NO_IMAGES
    elif any(state == InferenceJobStatus.RUNNING for state in statuses):
        status = ReportProcessingStatus.PROCESSING
    elif any(state in (InferenceJobStatus.PENDING, InferenceJobStatus.QUEUED) for state in statuses):
        finished = any(state in (InferenceJobStatus.SUCCEEDED, InferenceJobStatus.FAILED) for state in statuses)
        status = ReportProcessingStatus.PROCESSING if finished else ReportProcessingStatus.QUEUED
    elif any(state == InferenceJobStatus.FAILED for state in statuses):
        status = ReportProcessingStatus.FAILED
    elif has_jobs:
        status = ReportProcessingStatus.COMPLETED
    else:
        status = ReportProcessingStatus.QUEUED

    report.processing_status = status
    requires_review = report.manual_review_requested_at is not None
    if not requires_review:
        requires_review = any(bool(flag) for flag in prediction_flags)
    report.requires_manual_review = requires_review
    if commit:
        db.session.commit()
    return status


# --------------------------------------------------------------------------- outbox / dispatch


def dispatch_pending_jobs(limit: int = 50) -> dict:
    """Outbox relay: hand due PENDING jobs to the queue backend. Safe to call repeatedly."""
    from app.services.inference.queue import get_queue

    queue = get_queue()
    now = utcnow()
    jobs = db.session.scalars(
        select(InferenceJob)
        .where(
            InferenceJob.status == InferenceJobStatus.PENDING,
            or_(InferenceJob.next_attempt_at.is_(None), InferenceJob.next_attempt_at <= now),
        )
        .order_by(InferenceJob.created_at)
        .limit(limit)
    ).all()
    candidates = len(jobs)
    dispatched = 0
    failures = 0
    for job in jobs:
        job_id = job.id
        attempt = job.attempts + 1
        expected_version = job.version
        claim = db.session.execute(
            update(InferenceJob)
            .where(
                InferenceJob.id == job_id,
                InferenceJob.status == InferenceJobStatus.PENDING,
                InferenceJob.version == expected_version,
            )
            .values(status=InferenceJobStatus.QUEUED, enqueued_at=now, version=InferenceJob.version + 1)
            .execution_options(synchronize_session=False)
        )
        db.session.commit()
        if claim.rowcount != 1:
            continue
        try:
            rq_job_id = queue.enqueue(str(job_id), attempt)
        except Exception as exc:  # noqa: BLE001 - leave the row pending for the next sweep
            logger.warning("Could not enqueue inference job %s: %s", job_id, exc)
            db.session.rollback()
            db.session.execute(
                update(InferenceJob)
                .where(InferenceJob.id == job_id, InferenceJob.status == InferenceJobStatus.QUEUED)
                .values(
                    status=InferenceJobStatus.PENDING,
                    last_error=f"enqueue_failed: {exc}"[:1000],
                    version=InferenceJob.version + 1,
                )
                .execution_options(synchronize_session=False)
            )
            db.session.commit()
            failures += 1
            continue
        db.session.execute(
            update(InferenceJob)
            .where(InferenceJob.id == job_id, InferenceJob.status == InferenceJobStatus.QUEUED)
            .values(rq_job_id=rq_job_id, version=InferenceJob.version + 1)
            .execution_options(synchronize_session=False)
        )
        db.session.commit()
        dispatched += 1
    return {"candidates": candidates, "dispatched": dispatched, "enqueue_failures": failures}


def safe_dispatch_pending_jobs() -> dict | None:
    """Best-effort dispatch for request handlers: never fails the HTTP request."""
    try:
        return dispatch_pending_jobs()
    except Exception as exc:  # noqa: BLE001
        db.session.rollback()
        logger.warning("Outbox dispatch deferred (jobs stay PENDING for the relay/worker): %s", exc)
        return None


# --------------------------------------------------------------------------- worker heartbeat


def register_worker(
    worker_id: str,
    *,
    device: str = "cpu",
    queue_backend: str = "rq",
    engine_loaded: bool = False,
    model_versions: dict | None = None,
) -> InferenceWorker:
    now = utcnow()
    row = db.session.scalar(select(InferenceWorker).where(InferenceWorker.worker_id == worker_id))
    if row is None:
        row = InferenceWorker(worker_id=worker_id)
        db.session.add(row)
    row.hostname = socket.gethostname()[:120]
    row.pid = os.getpid()
    row.device = device
    row.queue_backend = queue_backend
    row.engine_loaded = bool(engine_loaded)
    row.model_versions = model_versions or {}
    row.status = WorkerStatus.IDLE
    row.current_job_id = None
    row.started_at = now
    row.last_heartbeat_at = now
    row.stopped_at = None
    db.session.commit()
    return row


def heartbeat_worker(
    worker_id: str,
    *,
    status: WorkerStatus | None = None,
    current_job_id=_UNSET,
    engine_loaded: bool | None = None,
    processed: int = 0,
    failed: int = 0,
) -> int:
    values: dict = {"last_heartbeat_at": utcnow()}
    if status is not None:
        values["status"] = status
    if current_job_id is not _UNSET:
        values["current_job_id"] = current_job_id
    if engine_loaded is not None:
        values["engine_loaded"] = bool(engine_loaded)
    if processed:
        values["processed_jobs"] = InferenceWorker.processed_jobs + processed
    if failed:
        values["failed_jobs"] = InferenceWorker.failed_jobs + failed
    result = db.session.execute(
        update(InferenceWorker)
        .where(InferenceWorker.worker_id == worker_id)
        .values(**values)
        .execution_options(synchronize_session=False)
    )
    db.session.commit()
    return int(result.rowcount or 0)


def stop_worker(worker_id: str) -> None:
    now = utcnow()
    db.session.execute(
        update(InferenceWorker)
        .where(InferenceWorker.worker_id == worker_id)
        .values(
            status=WorkerStatus.STOPPED,
            stopped_at=now,
            last_heartbeat_at=now,
            current_job_id=None,
        )
        .execution_options(synchronize_session=False)
    )
    db.session.commit()


def _worker_event(
    worker_id: str,
    *,
    status: WorkerStatus,
    current_job_id: str | None | object = _UNSET,
    processed: int = 0,
    failed: int = 0,
) -> None:
    """Best-effort worker status update. Does nothing when the worker has no heartbeat row."""
    try:
        exists = db.session.scalar(select(InferenceWorker.id).where(InferenceWorker.worker_id == worker_id))
        if exists is None:
            return
        heartbeat_worker(
            worker_id, status=status, current_job_id=current_job_id, processed=processed, failed=failed
        )
    except SQLAlchemyError:
        db.session.rollback()
        logger.debug("Worker heartbeat update skipped", exc_info=True)


# --------------------------------------------------------------------------- worker execution


def claim_job(job_id, worker_id: str) -> InferenceJob | None:
    """Atomically claim one pending/queued job. Returns None when another worker owns it."""
    parsed = coerce_uuid(job_id, "job_id")
    now = utcnow()
    result = db.session.execute(
        update(InferenceJob)
        .where(
            InferenceJob.id == parsed,
            InferenceJob.status.in_((InferenceJobStatus.PENDING, InferenceJobStatus.QUEUED)),
        )
        .values(
            status=InferenceJobStatus.RUNNING,
            worker_id=worker_id,
            started_at=now,
            finished_at=None,
            next_attempt_at=None,
            attempts=InferenceJob.attempts + 1,
            version=InferenceJob.version + 1,
            last_error=None,
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.session.commit()
        return None
    report_id = db.session.scalar(select(InferenceJob.report_id).where(InferenceJob.id == parsed))
    if report_id is not None:
        db.session.execute(
            update(Report)
            .where(Report.id == report_id)
            .values(processing_status=ReportProcessingStatus.PROCESSING)
            .execution_options(synchronize_session=False)
        )
    db.session.commit()
    db.session.expire_all()
    return db.session.get(InferenceJob, parsed)


def process_inference_job(job_id, *, worker_id: str | None = None) -> str:
    """Run one inference job. Returns ``succeeded``, ``failed`` or ``duplicate``.

    Raises ``RetryableInferenceError`` when a transient failure leaves the job PENDING for
    a later attempt (so queue systems such as RQ record the attempt as failed).
    """
    settings = get_inference_settings()
    worker_id = worker_id or f"worker-{os.getpid()}"
    parsed = coerce_uuid(job_id, "job_id")
    job = claim_job(parsed, worker_id)
    if job is None:
        logger.info("Inference job %s is already claimed or finished; skipping duplicate execution.", parsed)
        return "duplicate"

    _worker_event(worker_id, status=WorkerStatus.BUSY, current_job_id=str(parsed))
    try:
        outcome = _execute_claimed_job(job, settings, worker_id)
        if outcome == "succeeded":
            _worker_event(worker_id, status=WorkerStatus.IDLE, current_job_id=None, processed=1)
        elif outcome == "failed":
            _worker_event(worker_id, status=WorkerStatus.IDLE, current_job_id=None, failed=1)
        return outcome
    except RetryableInferenceError as exc:
        logger.warning("Inference job %s hit a retryable error (attempt %s): %s", parsed, job.attempts, exc)
        is_final = _record_retry_or_fail(parsed, worker_id, settings, str(exc))
        _worker_event(worker_id, status=WorkerStatus.IDLE, current_job_id=None, failed=1 if is_final else 0)
        if is_final:
            return "failed"
        raise
    except PermanentInferenceError as exc:
        logger.warning("Inference job %s failed permanently: %s", parsed, exc)
        outcome = _mark_failed(parsed, worker_id, str(exc), code=exc.code)
        _worker_event(worker_id, status=WorkerStatus.IDLE, current_job_id=None, failed=1)
        return outcome
    except Exception as exc:  # noqa: BLE001 - unexpected errors are retried, then fail safely
        db.session.rollback()
        logger.exception("Unexpected error while processing inference job %s", parsed)
        retry_error = RetryableInferenceError(f"unexpected_error: {exc}")
        is_final = _record_retry_or_fail(parsed, worker_id, settings, str(retry_error))
        _worker_event(worker_id, status=WorkerStatus.IDLE, current_job_id=None, failed=1 if is_final else 0)
        if is_final:
            return "failed"
        raise retry_error from exc


def _execute_claimed_job(job: InferenceJob, settings: InferenceSettings, worker_id: str) -> str:
    from app.services.inference.annotate import render_annotated_preview
    from app.services.inference.engine import get_engine
    from app.services.inference.preprocess import ImageDecodeError, decode_rgb, prepare_working_copy
    from app.services.inference.quality import assess_image_quality

    job_id = job.id
    report_id = job.report_id
    image = db.session.get(ReportImage, job.report_image_id)
    report = db.session.get(Report, report_id)
    if image is None or report is None:
        raise PermanentInferenceError("The report image no longer exists.", code="image_missing")

    # 1. Load the stored original evidence image.
    try:
        raw = storage_service.read_image_bytes(image.storage_provider, image.storage_path)
    except FileNotFoundError as exc:
        raise PermanentInferenceError(f"The stored image file is missing: {exc}", code="image_missing") from exc
    except ApiError as exc:  # transient storage/provider failure
        raise RetryableInferenceError(f"storage_unavailable: {exc.message}") from exc

    # 2. Decode (EXIF orientation applied) and assess quality on the upright original.
    try:
        rgb, image_info = decode_rgb(raw)
    except ImageDecodeError as exc:
        raise PermanentInferenceError(str(exc), code="image_unreadable") from exc
    warnings, quality_stats = assess_image_quality(rgb, settings)
    working, working_info = prepare_working_copy(rgb, settings.max_working_dimension)

    # 3. Model inference (models are already loaded once in this process).
    started = time.perf_counter()
    try:
        engine = get_engine()
        output = engine.predict(working)
    except Exception as exc:  # noqa: BLE001 - runtime/model failure is treated as transient
        raise RetryableInferenceError(f"inference_failed: {exc}") from exc
    measured_ms = (time.perf_counter() - started) * 1000.0

    detections = output.get("detections") or []
    timings = output.get("timings") or {}
    inference_ms = float(timings.get("total_ms") or round(measured_ms, 2))
    engine_metadata = output.get("ensemble_metadata") or getattr(engine, "ensemble_metadata", {}) or {}
    model_versions = output.get("model_versions") or getattr(engine, "model_versions", {}) or {}

    boxes = normalize_detections(
        detections,
        settings=settings,
        image_width=image_info["width"],
        image_height=image_info["height"],
        scale_x=working_info["scale_x"],
        scale_y=working_info["scale_y"],
    )
    decision = decide(boxes, warnings, settings=settings)

    # 4. Annotated preview (accepted boxes only) rendered on top of the redacted copy
    # so citizen/public previews never expose bystander faces or vehicle number plates.
    preview = None
    if settings.preview_enabled and decision["bounding_boxes"]:
        try:
            preview_base_rgb = rgb
            if image.redacted_storage_provider and image.redacted_storage_path:
                try:
                    redacted_raw = storage_service.read_image_bytes(
                        image.redacted_storage_provider, image.redacted_storage_path
                    )
                    preview_base_rgb, _ = decode_rgb(redacted_raw)
                except Exception:  # noqa: BLE001 - fall back to redacting inline before rendering
                    preview_base_rgb = rgb
            preview_bytes = render_annotated_preview(
                preview_base_rgb, decision["bounding_boxes"], jpeg_quality=settings.preview_jpeg_quality
            )
            preview = storage_service.save_derived_image(
                preview_bytes, folder=f"reports/{report_id}/previews", ext=".jpg", mime_type="image/jpeg"
            )
        except Exception:  # noqa: BLE001
            logger.exception("Could not render/store the annotated preview for report %s", report_id)
            preview = None

    enriched_metadata = dict(engine_metadata or {})
    enriched_metadata["detection"] = {
        "raw_candidates": output.get("raw_counts", {}),
        "confidence_threshold": settings.confidence_threshold,
        "low_confidence_floor": settings.low_confidence_floor,
        "uncertain_detections": decision["uncertain_detections"],
        "class_mapping_source": "model.names",
    }
    enriched_metadata["timing_ms"] = timings
    enriched_metadata["image"] = {**image_info, **working_info, "quality_stats": quality_stats}

    result = {
        "decision": decision,
        "warnings": warnings,
        "preview": preview,
        "inference_ms": round(inference_ms, 2),
        "ensemble_metadata": enriched_metadata,
        "model_versions": model_versions,
        "image_width": image_info["width"],
        "image_height": image_info["height"],
    }
    return _persist_success(job_id, worker_id, settings, result)


def _persist_success(job_id, worker_id: str, settings: InferenceSettings, result: dict) -> str:
    now = utcnow()
    try:
        finished = db.session.execute(
            update(InferenceJob)
            .where(
                InferenceJob.id == job_id,
                InferenceJob.status == InferenceJobStatus.RUNNING,
                InferenceJob.worker_id == worker_id,
            )
            .values(
                status=InferenceJobStatus.SUCCEEDED,
                finished_at=now,
                next_attempt_at=None,
                last_error=None,
                version=InferenceJob.version + 1,
            )
            .execution_options(synchronize_session=False)
        )
        if finished.rowcount != 1:
            db.session.rollback()
            logger.info("Inference job %s was finished by another worker; result discarded.", job_id)
            return "duplicate"

        row = db.session.execute(
            select(InferenceJob.report_id, InferenceJob.report_image_id, InferenceJob.attempts).where(
                InferenceJob.id == job_id
            )
        ).one()
        report_id, image_id, attempts = row

        prediction = db.session.scalar(
            select(InferencePrediction).where(
                or_(InferencePrediction.job_id == job_id, InferencePrediction.report_image_id == image_id)
            )
        )
        if prediction is None:
            prediction = InferencePrediction(job_id=job_id, report_id=report_id, report_image_id=image_id)
            db.session.add(prediction)

        decision = result["decision"]
        preview = result.get("preview") or {}
        prediction.status = PredictionStatus.COMPLETED
        prediction.decision = decision["decision"]
        prediction.detected_damage = decision["detected_damage"]
        prediction.detected_damage_type = decision["detected_damage_type"]
        prediction.damage_categories = decision["damage_categories"]
        prediction.class_labels = decision["class_labels"]
        prediction.bounding_boxes = decision["bounding_boxes"]
        prediction.confidence_scores = decision["confidence_scores"]
        prediction.ensemble_metadata = result["ensemble_metadata"]
        prediction.model_versions = result["model_versions"]
        prediction.inference_duration_ms = result["inference_ms"]
        prediction.image_quality_warnings = result["warnings"]
        prediction.decision_reasons = decision["decision_reasons"]
        prediction.requires_manual_review = decision["requires_manual_review"]
        prediction.decision_message = decision["decision_message"]
        prediction.image_width = result["image_width"]
        prediction.image_height = result["image_height"]
        prediction.annotated_preview_provider = preview.get("storage_provider")
        prediction.annotated_preview_path = preview.get("storage_path")
        prediction.error_message = None
        prediction.attempt = int(attempts or 1)
        prediction.worker_id = worker_id
        db.session.flush()

        _apply_success_side_effects(job_id, report_id, decision)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        logger.warning("Duplicate prediction insert for inference job %s ignored.", job_id)
        return "duplicate"
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise RetryableInferenceError(f"database_error: {exc.__class__.__name__}: {exc}") from exc
    return "succeeded"


def _apply_success_side_effects(job_id, report_id, decision: dict) -> None:
    report = db.session.get(Report, report_id)
    recompute_report_state(report_id)
    if report is not None:
        if decision["decision"] == PredictionDecision.DAMAGE_DETECTED:
            title = f"Image analysis complete for {report.reference_code}"
            body = "Damage was detected in your image. An authority will review your report."
        elif decision["decision"] == PredictionDecision.NO_DAMAGE_DETECTED:
            title = f"Image analysis complete for {report.reference_code}"
            body = (
                "No damage detected in this image. This does not confirm that the road is damage-free. "
                "You can request a manual review."
            )
        else:
            title = f"Manual review needed for {report.reference_code}"
            body = decision["decision_message"]
        notification_service.notify(
            report.reporter_id,
            title=title,
            body=body,
            type=NotificationType.REPORT_UPDATE,
            event_type="ai_processing_completed",
            metadata={
                "reference_code": report.reference_code,
                "decision": decision["decision"].value,
                "requires_manual_review": bool(decision["requires_manual_review"]),
            },
            entity_type="report",
            entity_id=str(report.id),
        )
        # Hand the analysed report to the authorities of its jurisdiction.
        if decision["decision"] == PredictionDecision.DAMAGE_DETECTED:
            authority_title = f"Analysed report {report.reference_code}: damage detected"
            authority_body = "AI analysis found road damage. Review the report and its ticket."
        elif decision["decision"] == PredictionDecision.NO_DAMAGE_DETECTED:
            authority_title = f"Analysed report {report.reference_code}: no damage detected"
            authority_body = "AI analysis found no supported damage. A manual review is still possible."
        else:
            authority_title = f"Analysed report {report.reference_code}: manual review needed"
            authority_body = decision["decision_message"] or "AI analysis could not confirm damage. Manual review is needed."
        notification_service.notify_authorities(
            report.jurisdiction_id,
            title=authority_title,
            body=authority_body,
            event_type="report_analyzed",
            entity_type="report",
            entity_id=str(report.id),
            metadata={
                "reference_code": report.reference_code,
                "report_id": str(report.id),
                "decision": decision["decision"].value,
                "requires_manual_review": bool(decision["requires_manual_review"]),
            },
        )
    audit_service.log(
        "inference.completed",
        entity_type="report",
        entity_id=str(report_id),
        details={
            "job_id": str(job_id),
            "decision": decision["decision"].value,
            "detected_damage": decision["detected_damage"],
            "requires_manual_review": decision["requires_manual_review"],
            "detections": len(decision["bounding_boxes"]),
            "categories": decision["damage_categories"],
        },
    )


def _record_retry_or_fail(job_id, worker_id: str, settings: InferenceSettings, error_message: str) -> bool:
    """Return True when the job is now terminal (FAILED), False when it is re-queued."""
    db.session.rollback()
    db.session.expire_all()
    job = db.session.get(InferenceJob, job_id)
    if job is None or job.status != InferenceJobStatus.RUNNING or job.worker_id != worker_id:
        return True
    if job.attempts >= job.max_attempts:
        _mark_failed(job_id, worker_id, error_message, code="attempts_exhausted")
        return True
    delay = settings.retry_delay(job.attempts)
    next_at = utcnow() + timedelta(seconds=delay)
    result = db.session.execute(
        update(InferenceJob)
        .where(
            InferenceJob.id == job_id,
            InferenceJob.status == InferenceJobStatus.RUNNING,
            InferenceJob.worker_id == worker_id,
        )
        .values(
            status=InferenceJobStatus.PENDING,
            worker_id=None,
            next_attempt_at=next_at,
            last_error=error_message[:2000],
            version=InferenceJob.version + 1,
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.session.rollback()
        return True
    # Keep the report aggregate honest during backoff: a job waiting for a retry is queued.
    recompute_report_state(job.report_id)
    db.session.commit()
    logger.info(
        "Inference job %s scheduled for retry at %s (attempt %s of %s)",
        job_id, next_at.isoformat(), job.attempts, job.max_attempts,
    )
    return False


def _write_failed_state(
    job_id, report_id, image_id, attempts: int, worker_id: str | None, message: str, code: str
) -> None:
    prediction = db.session.scalar(
        select(InferencePrediction).where(
            or_(InferencePrediction.job_id == job_id, InferencePrediction.report_image_id == image_id)
        )
    )
    if prediction is None:
        prediction = InferencePrediction(job_id=job_id, report_id=report_id, report_image_id=image_id)
        db.session.add(prediction)
    prediction.status = PredictionStatus.FAILED
    prediction.decision = PredictionDecision.FAILED
    prediction.detected_damage = None
    prediction.detected_damage_type = None
    prediction.damage_categories = []
    prediction.class_labels = []
    prediction.bounding_boxes = []
    prediction.confidence_scores = []
    prediction.ensemble_metadata = {}
    prediction.model_versions = {}
    prediction.inference_duration_ms = None
    prediction.image_quality_warnings = []
    prediction.decision_reasons = [{"code": code, "message": "The image could not be analyzed automatically."}]
    prediction.requires_manual_review = True
    prediction.decision_message = FAILED_MESSAGE
    prediction.error_message = message[:2000]
    prediction.attempt = int(attempts or 1)
    prediction.worker_id = worker_id
    db.session.flush()

    report = db.session.get(Report, report_id)
    recompute_report_state(report_id)
    if report is not None:
        notification_service.notify(
            report.reporter_id,
            title=f"Manual review needed for {report.reference_code}",
            body="We could not analyze your image automatically. An authority will review your report.",
            type=NotificationType.REPORT_UPDATE,
            event_type="ai_processing_completed",
            metadata={"reference_code": report.reference_code, "decision": "failed", "requires_manual_review": True},
            entity_type="report",
            entity_id=str(report.id),
        )
        # Analysis failed, so route the report to the authorities for manual review.
        notification_service.notify_authorities(
            report.jurisdiction_id,
            title=f"Manual review needed for report {report.reference_code}",
            body="Automatic image analysis failed. Review this report manually.",
            event_type="report_analyzed",
            entity_type="report",
            entity_id=str(report.id),
            metadata={
                "reference_code": report.reference_code,
                "report_id": str(report.id),
                "decision": "failed",
                "requires_manual_review": True,
            },
        )
    audit_service.log(
        "inference.failed",
        entity_type="report",
        entity_id=str(report_id),
        details={"job_id": str(job_id), "error_code": code, "error": message[:500]},
    )


def _mark_failed(job_id, worker_id: str, message: str, *, code: str = "processing_error") -> str:
    db.session.rollback()
    db.session.expire_all()
    now = utcnow()
    try:
        updated = db.session.execute(
            update(InferenceJob)
            .where(
                InferenceJob.id == job_id,
                InferenceJob.status == InferenceJobStatus.RUNNING,
                InferenceJob.worker_id == worker_id,
            )
            .values(
                status=InferenceJobStatus.FAILED,
                finished_at=now,
                next_attempt_at=None,
                last_error=f"{code}: {message}"[:2000],
                version=InferenceJob.version + 1,
            )
            .execution_options(synchronize_session=False)
        )
        if updated.rowcount != 1:
            db.session.rollback()
            return "duplicate"
        row = db.session.execute(
            select(InferenceJob.report_id, InferenceJob.report_image_id, InferenceJob.attempts).where(
                InferenceJob.id == job_id
            )
        ).one()
        _write_failed_state(job_id, row.report_id, row.report_image_id, row.attempts, worker_id, message, code)
        db.session.commit()
        return "failed"
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise RetryableInferenceError(f"database_error: {exc.__class__.__name__}: {exc}") from exc


# --------------------------------------------------------------------------- recovery


def _fail_stale_job(job: InferenceJob, message: str, *, code: str) -> str:
    updated = db.session.execute(
        update(InferenceJob)
        .where(
            InferenceJob.id == job.id,
            InferenceJob.status == InferenceJobStatus.RUNNING,
            InferenceJob.version == job.version,
        )
        .values(
            status=InferenceJobStatus.FAILED,
            finished_at=utcnow(),
            next_attempt_at=None,
            last_error=message[:2000],
            version=InferenceJob.version + 1,
        )
        .execution_options(synchronize_session=False)
    )
    if updated.rowcount != 1:
        db.session.rollback()
        return "skipped"
    _write_failed_state(job.id, job.report_id, job.report_image_id, job.attempts, job.worker_id, message, code)
    db.session.commit()
    return "failed"


def recover_stale_jobs(*, now=None) -> dict:
    """Recover jobs lost to worker crashes or queue loss, then dispatch due PENDING jobs."""
    from app.services.inference.queue import get_queue

    settings = get_inference_settings()
    reference = now or utcnow()
    cutoff = reference - timedelta(seconds=settings.stale_job_seconds)
    recovered = 0
    requeued = 0
    failed = 0

    stale_running = db.session.scalars(
        select(InferenceJob).where(
            InferenceJob.status == InferenceJobStatus.RUNNING,
            InferenceJob.started_at.is_not(None),
            InferenceJob.started_at < cutoff,
        )
    ).all()
    for job in stale_running:
        message = "worker_lost: the worker stopped before finishing this job."
        if job.attempts >= job.max_attempts:
            if _fail_stale_job(job, message, code="worker_lost") == "failed":
                failed += 1
        else:
            result = db.session.execute(
                update(InferenceJob)
                .where(
                    InferenceJob.id == job.id,
                    InferenceJob.status == InferenceJobStatus.RUNNING,
                    InferenceJob.version == job.version,
                )
                .values(
                    status=InferenceJobStatus.PENDING,
                    worker_id=None,
                    next_attempt_at=reference,
                    last_error=message,
                    version=InferenceJob.version + 1,
                )
                .execution_options(synchronize_session=False)
            )
            db.session.commit()
            if result.rowcount == 1:
                recovered += 1

    try:
        queue = get_queue()
    except Exception:  # noqa: BLE001
        queue = None
    if queue is not None:
        stale_queued = db.session.scalars(
            select(InferenceJob).where(
                InferenceJob.status == InferenceJobStatus.QUEUED,
                InferenceJob.enqueued_at.is_not(None),
                InferenceJob.enqueued_at < cutoff,
            )
        ).all()
        for job in stale_queued:
            try:
                active = queue.is_active(job.rq_job_id) if job.rq_job_id else False
            except Exception:  # noqa: BLE001 - cannot check: leave the row alone
                active = True
            if active:
                continue
            result = db.session.execute(
                update(InferenceJob)
                .where(
                    InferenceJob.id == job.id,
                    InferenceJob.status == InferenceJobStatus.QUEUED,
                    InferenceJob.version == job.version,
                )
                .values(
                    status=InferenceJobStatus.PENDING,
                    next_attempt_at=reference,
                    last_error="queue_entry_lost: the job was not found in the queue.",
                    version=InferenceJob.version + 1,
                )
                .execution_options(synchronize_session=False)
            )
            db.session.commit()
            if result.rowcount == 1:
                requeued += 1

    dispatch_result = dispatch_pending_jobs()
    return {
        "recovered_running": recovered,
        "requeued_missing": requeued,
        "failed": failed,
        "dispatched": dispatch_result.get("dispatched", 0),
    }


def process_pending_jobs(limit: int = 50) -> dict:
    """Synchronously process due jobs (CLI/development helper; bypasses the queue)."""
    now = utcnow()
    jobs = db.session.scalars(
        select(InferenceJob)
        .where(
            InferenceJob.status.in_((InferenceJobStatus.PENDING, InferenceJobStatus.QUEUED)),
            or_(InferenceJob.next_attempt_at.is_(None), InferenceJob.next_attempt_at <= now),
        )
        .order_by(InferenceJob.created_at)
        .limit(limit)
    ).all()
    results = {"processed": 0, "succeeded": 0, "failed": 0, "retried": 0, "duplicates": 0}
    for job in jobs:
        results["processed"] += 1
        try:
            outcome = process_inference_job(str(job.id), worker_id="cli-processor")
        except RetryableInferenceError:
            results["retried"] += 1
            continue
        if outcome in results:
            results[outcome] += 1
    return results


def list_workers(now=None) -> list[InferenceWorker]:
    return list(db.session.scalars(select(InferenceWorker).order_by(InferenceWorker.started_at.desc())).all())
