"""Reusable road-damage inference service (Phase 2).

Heavy dependencies (torch, ultralytics, OpenCV) are imported lazily inside the modules
that need them, so the Flask API process stays lightweight. The dedicated worker loads the
YOLO26s models once and reuses them for every job.
"""
from app.services.inference.config import InferenceSettings, get_inference_settings

__all__ = ["InferenceSettings", "get_inference_settings"]
