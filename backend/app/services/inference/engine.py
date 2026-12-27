"""Process-level inference engine singleton.

Models load once when a worker process starts (or lazily on the first job in the local
development runner). Each worker process owns its own engine instance, so two workers
never share mutable model state.
"""
from __future__ import annotations

import threading

from app.services.inference.config import InferenceSettings, get_inference_settings

_lock = threading.Lock()
_engine = None


def get_engine(settings: InferenceSettings | None = None):
    """Return the process-wide engine, loading and warming up the models on first use."""
    global _engine
    if _engine is not None:
        return _engine
    with _lock:
        if _engine is None:
            from app.services.inference.detector import EnsembleDetector

            resolved = settings or get_inference_settings()
            detector = EnsembleDetector(resolved).load()
            if resolved.warmup_enabled:
                detector.warmup()
            _engine = detector
    return _engine


def set_engine(engine) -> None:
    """Inject an engine instance (used by tests with a lightweight stub)."""
    global _engine
    with _lock:
        _engine = engine


def reset_engine() -> None:
    """Forget the process-wide engine (tests and workers on shutdown)."""
    global _engine
    with _lock:
        _engine = None


def engine_loaded() -> bool:
    return _engine is not None and bool(getattr(_engine, "loaded", True))
