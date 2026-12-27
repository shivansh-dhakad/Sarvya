"""RQ entry point executed inside the dedicated inference worker process.

RQ imports `run_inference_job` by its dotted path in the worker process. The models are
loaded once per worker process (first call or worker start-up) and then reused for every
later job; the Flask app is created once per worker process as well.
"""
from __future__ import annotations

import os

_worker_app = None


def get_worker_app():
    global _worker_app
    if _worker_app is None:
        from app import create_app

        _worker_app = create_app(os.getenv("APP_ENV", "development"))
    return _worker_app


def run_inference_job(job_id: str) -> str:
    """Process one inference job (called by an RQ worker)."""
    app = get_worker_app()
    worker_id = os.getenv("INFERENCE_WORKER_ID") or f"rq-{os.getpid()}"
    with app.app_context():
        from app.services.inference import jobs
        from app.services.inference.engine import get_engine

        get_engine()  # loads the models once for this process; returns the same engine afterwards
        return jobs.process_inference_job(job_id, worker_id=worker_id)
