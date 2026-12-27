"""Background outbox relay for the API process.

The relay thread periodically hands PENDING inference jobs to the queue backend and
recovers jobs lost to crashes or a queue restart. It makes the transactional outbox
durable even when the API process dies between the DB commit and the enqueue call. The
worker process runs the same sweep as a second line of defence.
"""
from __future__ import annotations

import logging
import threading

logger = logging.getLogger("pavexa.inference.relay")


def start_outbox_relay(app):
    """Start the relay thread once per app instance and return it."""
    existing = getattr(app, "_outbox_relay_thread", None)
    if existing is not None and existing.is_alive():
        return existing
    interval = max(2, int(app.config.get("OUTBOX_SWEEP_INTERVAL_SECONDS", 15)))

    def _run() -> None:
        stop_event = threading.Event()
        from app.extensions import db

        with app.app_context():
            while not stop_event.is_set():
                try:
                    from app.services.inference import jobs

                    jobs.recover_stale_jobs()
                except Exception:  # noqa: BLE001
                    db.session.rollback()
                    logger.debug("Outbox relay sweep failed", exc_info=True)
                stop_event.wait(interval)

    thread = threading.Thread(target=_run, name="pavexa-outbox-relay", daemon=True)
    thread.start()
    app._outbox_relay_thread = thread
    logger.info("Inference outbox relay started (every %ss)", interval)
    return thread
