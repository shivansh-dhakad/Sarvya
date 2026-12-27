"""Inference and worker health snapshots for /health and /health/inference."""
from __future__ import annotations

from pathlib import Path

from sqlalchemy import func, select

from app.extensions import db
from app.models import InferenceJob, InferenceJobStatus, InferenceWorker, WorkerStatus, utcnow
from app.services.inference.config import get_inference_settings
from app.services.inference.engine import engine_loaded
from app.utils.serializers import iso


def _job_counts() -> dict:
    rows = db.session.execute(
        select(InferenceJob.status, func.count(InferenceJob.id)).group_by(InferenceJob.status)
    ).all()
    present = {getattr(status, "value", str(status)): int(count) for status, count in rows}
    return {status.value: present.get(status.value, 0) for status in InferenceJobStatus}


def _queue_health() -> dict:
    from flask import current_app

    from app.services.inference.queue import get_queue, resolve_queue_backend

    try:
        return get_queue().health()
    except Exception as exc:  # noqa: BLE001
        try:
            backend = resolve_queue_backend(current_app.config)
        except Exception:  # noqa: BLE001
            backend = "unknown"
        return {"backend": backend, "reachable": False, "error": str(exc)[:200]}


def _workers_snapshot(now=None) -> dict:
    from flask import current_app

    stale_after = int(current_app.config.get("WORKER_STALE_AFTER_SECONDS", 60))
    reference = now or utcnow()
    workers = list(db.session.scalars(select(InferenceWorker).order_by(InferenceWorker.started_at.desc())).all())
    items = [worker.to_dict(stale_after_seconds=stale_after, now=reference) for worker in workers]
    active = [worker for worker in workers if worker.is_healthy(stale_after_seconds=stale_after, now=reference)]
    return {
        "total": len(workers),
        "active": len(active),
        "stale": len(workers) - len(active),
        "stale_after_seconds": stale_after,
        "items": items,
    }


def inference_health_summary() -> dict:
    """Compact inference section added to `GET /health`."""
    counts = _job_counts()
    queue_health = _queue_health()
    workers = _workers_snapshot()
    pending_like = counts["pending"] + counts["queued"]
    degraded = []
    if not queue_health.get("reachable") and queue_health.get("backend") == "rq":
        degraded.append("queue_unreachable")
    if workers["active"] == 0 and (pending_like > 0 or counts["running"] > 0):
        degraded.append("no_active_worker")
    return {
        "status": "degraded" if degraded else "ok",
        "degraded_reasons": degraded,
        "queue_backend": queue_health.get("backend"),
        "queue_reachable": bool(queue_health.get("reachable")),
        "workers_active": workers["active"],
        "jobs_pending": counts["pending"],
        "jobs_queued": counts["queued"],
        "jobs_running": counts["running"],
        "jobs_failed": counts["failed"],
        "engine_loaded_in_this_process": engine_loaded(),
    }


def inference_health_detail() -> dict:
    """Full inference health for `GET /health/inference` and `flask inference-health`."""
    from flask import current_app

    settings = get_inference_settings()
    counts = _job_counts()
    queue_health = _queue_health()
    workers = _workers_snapshot()
    backend = queue_health.get("backend")
    degraded: list[str] = []
    if backend == "rq" and not queue_health.get("reachable"):
        degraded.append("queue_unreachable")
    if workers["active"] == 0 and (counts["pending"] + counts["queued"] + counts["running"]) > 0:
        degraded.append("no_active_worker")
    return {
        "status": "degraded" if degraded else "ok",
        "degraded_reasons": degraded,
        "queue": queue_health,
        "workers": workers,
        "jobs": {**counts, "total": int(sum(counts.values()))},
        "engine": {
            "engine_loaded_in_this_process": engine_loaded(),
            "configured_device": settings.device,
            "main_weights": Path(settings.main_weights).name,
            "secondary_weights": Path(settings.secondary_weights).name,
            "queue_backend": backend,
        },
        "settings": {
            "main_imgsz": settings.main_imgsz,
            "secondary_imgsz": settings.secondary_imgsz,
            "main_tta": settings.main_tta,
            "nms_iou": settings.nms_iou,
            "wbf_iou": settings.wbf_iou,
            "wbf_weights": list(settings.wbf_weights),
            "raw_conf": settings.raw_conf,
            "confidence_threshold": settings.confidence_threshold,
            "low_confidence_floor": settings.low_confidence_floor,
            "max_attempts": settings.max_attempts,
            "retry_intervals_seconds": list(settings.retry_intervals),
            "stale_job_seconds": settings.stale_job_seconds,
        },
        "checked_at": iso(utcnow()),
        "process": {"pid": __import__("os").getpid(), "app_env": current_app.config.get("ENVIRONMENT")},
    }
