"""Queue backend abstraction.

* Production: Redis + RQ (`RQQueue`), consumed by the dedicated worker process
  (`python -m app.services.inference.worker`).
* Development without Redis: `LocalQueue` runs one in-process background thread that keeps a
  single engine instance, so the asynchronous flow still works end to end.
* Tests: `MemoryQueue` records enqueued jobs; tests call the job functions directly.
"""
from __future__ import annotations

import logging
import os
import queue as queue_module
import threading

logger = logging.getLogger("pavexa.inference.queue")


def resolve_queue_backend(config) -> str:
    requested = (config.get("QUEUE_BACKEND") or "auto").strip().lower()
    if requested == "auto":
        return "rq" if config.get("REDIS_URL") else "local"
    if requested not in ("rq", "local", "memory"):
        raise RuntimeError(f"Unknown QUEUE_BACKEND '{requested}'. Use auto, rq, local or memory.")
    return requested


class MemoryQueue:
    """In-memory queue used by tests. Nothing runs automatically."""

    name = "memory"

    def __init__(self):
        self.enqueued: list[dict] = []
        self._lock = threading.Lock()

    def enqueue(self, job_id: str, attempt: int) -> str:
        rq_job_id = f"memory-{job_id}-a{attempt}"
        with self._lock:
            self.enqueued.append({"job_id": job_id, "attempt": attempt, "rq_job_id": rq_job_id})
        return rq_job_id

    def is_active(self, rq_job_id: str | None) -> bool:
        with self._lock:
            return any(item["rq_job_id"] == rq_job_id for item in self.enqueued)

    def health(self) -> dict:
        with self._lock:
            count = len(self.enqueued)
        return {"backend": self.name, "reachable": True, "queued_messages": count, "detail": "In-memory queue (tests only)."}

    def reset(self) -> None:
        with self._lock:
            self.enqueued.clear()


class RQQueue:
    """Redis + RQ backend. Enqueue is idempotent per (job, attempt)."""

    name = "rq"

    def __init__(self, redis_url: str, queue_name: str = "pavexa-inference", job_timeout_seconds: int = 300):
        import redis
        from rq import Queue

        if not redis_url:
            raise RuntimeError("The RQ queue backend needs REDIS_URL.")
        self.redis_url = redis_url
        self.queue_name = queue_name
        self.job_timeout_seconds = int(job_timeout_seconds)
        self.connection = redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=5)
        self.queue = Queue(queue_name, connection=self.connection)

    @staticmethod
    def job_id_for(job_id: str, attempt: int) -> str:
        return f"infer-{job_id}-a{attempt}"

    def enqueue(self, job_id: str, attempt: int) -> str:
        from app.services.inference.worker_entry import run_inference_job

        rq_job_id = self.job_id_for(job_id, attempt)
        existing = self._fetch(rq_job_id)
        if existing is not None:
            return existing.id
        job = self.queue.enqueue(
            run_inference_job,
            job_id,
            job_id=rq_job_id,
            job_timeout=self.job_timeout_seconds,
            result_ttl=3600,
            failure_ttl=86400,
            description=f"Pavexa inference job {job_id} (attempt {attempt})",
        )
        return job.id

    def _fetch(self, rq_job_id: str):
        from rq.exceptions import NoSuchJobError
        from rq.job import Job

        try:
            return Job.fetch(rq_job_id, connection=self.connection)
        except NoSuchJobError:
            return None
        except Exception:  # noqa: BLE001 - redis failures are reported by enqueue/health
            return None

    def is_active(self, rq_job_id: str | None) -> bool:
        if not rq_job_id:
            return False
        job = self._fetch(rq_job_id)
        if job is None:
            return False
        try:
            status = job.get_status(refresh=True)
        except Exception:  # noqa: BLE001
            return False
        value = getattr(status, "value", str(status)).lower()
        return value in ("queued", "started", "scheduled", "deferred")

    def health(self) -> dict:
        try:
            self.connection.ping()
            return {
                "backend": self.name,
                "reachable": True,
                "queue_name": self.queue_name,
                "queued_messages": len(self.queue),
            }
        except Exception as exc:  # noqa: BLE001
            return {"backend": self.name, "reachable": False, "queue_name": self.queue_name, "error": str(exc)[:200]}


class LocalQueue:
    """Development-only in-process worker used when no Redis is configured.

    One daemon thread consumes jobs one at a time and keeps one engine instance in this
    process. In production use Redis + RQ and the dedicated worker process instead.
    """

    name = "local"

    def __init__(self, app):
        self.app = app
        self._queue: queue_module.Queue = queue_module.Queue()
        self._heartbeat_interval = int(app.config.get("WORKER_HEARTBEAT_SECONDS", 15))
        self._thread = threading.Thread(target=self._run, name="pavexa-local-inference-worker", daemon=True)
        self._thread.start()

    def enqueue(self, job_id: str, attempt: int) -> str:
        rq_job_id = f"local-{job_id}-a{attempt}"
        self._queue.put(job_id)
        return rq_job_id

    def is_active(self, rq_job_id: str | None) -> bool:
        return self._thread.is_alive()

    def health(self) -> dict:
        return {
            "backend": self.name,
            "reachable": self._thread.is_alive(),
            "queued_messages": self._queue.qsize(),
            "detail": "In-process development worker (set REDIS_URL and use the dedicated worker in production).",
        }

    # -- background loop ------------------------------------------------------
    def _run(self) -> None:
        import time

        from app.extensions import db
        from app.models import WorkerStatus
        from app.services.inference import engine as engine_module
        from app.services.inference import jobs

        worker_id = f"local-{os.getpid()}"
        registered = False
        last_heartbeat = 0.0
        with self.app.app_context():
            while True:
                try:
                    job_id = self._queue.get(timeout=1.0)
                except queue_module.Empty:
                    now = time.monotonic()
                    if registered and now - last_heartbeat >= self._heartbeat_interval:
                        try:
                            jobs.heartbeat_worker(
                                worker_id, status=WorkerStatus.IDLE, engine_loaded=engine_module.engine_loaded()
                            )
                        except Exception:  # noqa: BLE001
                            db.session.rollback()
                            logger.debug("Local worker heartbeat failed", exc_info=True)
                        last_heartbeat = now
                    continue

                try:
                    engine = engine_module.get_engine()
                    if not registered:
                        jobs.register_worker(
                            worker_id,
                            device=str(getattr(engine, "device", "cpu") or "cpu"),
                            queue_backend="local",
                            engine_loaded=True,
                            model_versions=getattr(engine, "model_versions", {}) or {},
                        )
                        registered = True
                    jobs.heartbeat_worker(
                        worker_id, status=WorkerStatus.BUSY, current_job_id=job_id, engine_loaded=True
                    )
                    last_heartbeat = time.monotonic()
                except Exception:  # noqa: BLE001
                    db.session.rollback()
                    logger.exception("Local worker could not prepare for job %s", job_id)
                    continue

                try:
                    jobs.process_inference_job(job_id, worker_id=worker_id)
                except jobs.RetryableInferenceError as exc:
                    logger.info("Local worker scheduled a retry for job %s: %s", job_id, exc)
                except Exception:  # noqa: BLE001
                    db.session.rollback()
                    logger.exception("Local worker failed on job %s", job_id)
                finally:
                    try:
                        jobs.heartbeat_worker(
                            worker_id, status=WorkerStatus.IDLE, current_job_id=None, engine_loaded=True
                        )
                    except Exception:  # noqa: BLE001
                        db.session.rollback()
                        logger.debug("Local worker heartbeat failed", exc_info=True)


def get_queue():
    """Return the queue backend for the active app (cached on the app extensions)."""
    from flask import current_app

    existing = current_app.extensions.get("inference_queue")
    if existing is not None:
        return existing
    config = current_app.config
    backend = resolve_queue_backend(config)
    if backend == "memory":
        queue = MemoryQueue()
    elif backend == "rq":
        queue = RQQueue(
            config.get("REDIS_URL", ""),
            config.get("RQ_QUEUE_NAME", "pavexa-inference"),
            int(config.get("INFERENCE_JOB_TIMEOUT_SECONDS", 300)),
        )
    else:
        queue = LocalQueue(current_app._get_current_object())
    current_app.extensions["inference_queue"] = queue
    return queue


def rq_connection_and_queue(config):
    """Build a Redis connection and RQ Queue for the dedicated worker process."""
    import redis
    from rq import Queue

    uri = config.get("REDIS_URL", "")
    if not uri:
        raise RuntimeError("REDIS_URL is required to run the RQ inference worker.")
    connection = redis.from_url(uri, socket_connect_timeout=5, socket_timeout=10)
    queue = Queue(config.get("RQ_QUEUE_NAME", "pavexa-inference"), connection=connection)
    return connection, queue
