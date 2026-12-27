"""Dedicated inference worker for Redis + RQ.

Start with:

    python -m app.services.inference.worker        # or: flask inference-worker

The worker loads both YOLO26s models once, warms them up, registers a heartbeat row, then
consumes inference jobs from the RQ queue. A heartbeat thread also runs the outbox/recovery
sweep, so jobs left PENDING or lost by a crashed worker or a Redis restart are picked up.
"""
from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
import threading

logger = logging.getLogger("pavexa.inference.worker")


def _heartbeat_loop(app, worker_id: str, stop_event: threading.Event, state: dict) -> None:
    from app.extensions import db
    from app.models import WorkerStatus
    from app.services.inference import jobs

    with app.app_context():
        interval = max(2, int(app.config.get("WORKER_HEARTBEAT_SECONDS", 15)))
        while not stop_event.is_set():
            try:
                jobs.heartbeat_worker(
                    worker_id,
                    status=state.get("status", WorkerStatus.IDLE),
                    engine_loaded=True,
                )
            except Exception:  # noqa: BLE001
                db.session.rollback()
                logger.exception("Worker heartbeat failed")
            try:
                jobs.recover_stale_jobs()
            except Exception:  # noqa: BLE001
                db.session.rollback()
                logger.exception("Outbox recovery sweep failed")
            stop_event.wait(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pavexa inference worker (loads YOLO26s once, consumes RQ jobs)")
    parser.add_argument("--burst", action="store_true", help="Process currently queued jobs, then exit.")
    parser.add_argument("--worker-id", default=os.getenv("INFERENCE_WORKER_ID"))
    args = parser.parse_args(argv)

    from app import create_app
    from app.services.inference.queue import resolve_queue_backend

    app = create_app(os.getenv("APP_ENV", "development"))
    with app.app_context():
        from app.extensions import db
        from app.models import WorkerStatus
        from app.services.inference import jobs
        from app.services.inference.config import get_inference_settings
        from app.services.inference.engine import get_engine

        settings = get_inference_settings()
        backend = resolve_queue_backend(app.config)
        if backend != "rq":
            raise SystemExit(
                "The dedicated worker needs QUEUE_BACKEND=rq and REDIS_URL. "
                f"Current queue backend: {backend}"
            )
        worker_id = args.worker_id or f"rq-{socket.gethostname()}-{os.getpid()}"
        logger.info("Starting inference worker %s (configured device=%s)", worker_id, settings.device)
        jobs.register_worker(worker_id, device=settings.device, queue_backend="rq", engine_loaded=False)
        engine = get_engine()  # load both models once and warm up
        jobs.register_worker(
            worker_id,
            device=("cpu" if getattr(engine, "device", "cpu") == "cpu" else f"cuda:{getattr(engine, 'device', '0')}"),
            queue_backend="rq",
            engine_loaded=True,
            model_versions=getattr(engine, "model_versions", {}) or {},
        )
        logger.info(
            "Models ready (load %.2fs, warmup %.2fs). Listening on queue '%s'.",
            getattr(engine, "load_seconds", 0.0) or 0.0,
            getattr(engine, "warmup_seconds", 0.0) or 0.0,
            app.config.get("RQ_QUEUE_NAME", "pavexa-inference"),
        )
        db.session.remove()

    state = {"status": WorkerStatus.IDLE, "current_job_id": None}
    stop_event = threading.Event()
    heartbeat = threading.Thread(
        target=_heartbeat_loop, args=(app, worker_id, stop_event, state), daemon=True, name="pavexa-worker-heartbeat"
    )
    heartbeat.start()

    exit_code = 0
    try:
        from rq import SimpleWorker, Worker

        from app.services.inference.queue import rq_connection_and_queue

        connection, queue = rq_connection_and_queue(app.config)
        connection.ping()
        mode = (app.config.get("WORKER_MODE") or "auto").strip().lower()
        # SimpleWorker runs jobs in this process (works on Windows and keeps one model
        # instance); the forking Worker is the POSIX default.
        use_simple = mode == "simple" or (mode == "auto" and os.name == "nt")
        worker_cls = SimpleWorker if use_simple else Worker
        worker = worker_cls([queue], connection=connection)
        logger.info("Worker %s consuming queue '%s' with %s", worker_id, queue.name, worker_cls.__name__)
        worker.work(burst=args.burst)
    except KeyboardInterrupt:
        exit_code = 130
    except Exception:  # noqa: BLE001
        logger.exception("Inference worker stopped with an error")
        exit_code = 1
    finally:
        stop_event.set()
        heartbeat.join(timeout=5)
        with app.app_context():
            from app.extensions import db
            from app.services.inference import jobs

            try:
                jobs.stop_worker(worker_id)
            except Exception:  # noqa: BLE001
                db.session.rollback()
                logger.exception("Could not mark the worker as stopped")
    return exit_code


if __name__ == "__main__":
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    sys.exit(main())
