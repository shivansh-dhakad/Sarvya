"""Inference settings (read from app config / environment, with safe defaults).

The default values reproduce the reference pipeline of the DataSprint 2.0 repo:
main YOLO26s @1088 with TTA, second YOLO26s @640, NMS IoU 0.45, raw conf 0.001,
Weighted Box Fusion with IoU 0.55 and equal model weights (1 : 1), top 100 boxes.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.models.enums import DAMAGE_TYPE_LABELS

DEFAULT_CLASS_CODES: tuple[str, ...] = ("D00", "D10", "D20", "D40")


def damage_label(code: str) -> str:
    """Human label for a model class code, taken from the shared class mapping."""
    return DAMAGE_TYPE_LABELS.get(code, code)


@dataclass(frozen=True)
class InferenceSettings:
    enabled: bool = True
    device: str = "auto"
    main_weights: str = ""
    secondary_weights: str = ""
    main_imgsz: int = 1088
    secondary_imgsz: int = 640
    main_tta: bool = True
    nms_iou: float = 0.45
    raw_conf: float = 0.001
    confidence_threshold: float = 0.25
    low_confidence_floor: float = 0.10
    wbf_iou: float = 0.55
    wbf_weights: tuple[float, ...] = (1.0, 1.0)
    max_detections: int = 100
    class_codes: tuple[str, ...] = DEFAULT_CLASS_CODES
    warmup_enabled: bool = True
    max_working_dimension: int = 2048
    preview_enabled: bool = True
    preview_jpeg_quality: int = 85
    # Image quality gates
    quality_min_short_side: int = 320
    quality_blur_laplacian_min: float = 60.0
    quality_min_brightness: float = 40.0
    quality_max_brightness: float = 225.0
    quality_min_contrast: float = 15.0
    # Queue / worker
    job_timeout_seconds: int = 300
    max_attempts: int = 3
    retry_intervals: tuple[int, ...] = (10, 30, 60)
    stale_job_seconds: int = 900
    heartbeat_seconds: int = 15

    def retry_delay(self, attempt: int) -> int:
        """Delay before the next attempt, after `attempt` attempts have started."""
        intervals = self.retry_intervals or (10,)
        index = max(0, min(attempt - 1, len(intervals) - 1))
        return int(intervals[index])

    @property
    def class_label_map(self) -> dict[int, str]:
        return {index: damage_label(code) for index, code in enumerate(self.class_codes)}


def settings_from_config(config) -> InferenceSettings:
    """Build immutable settings from a Flask config mapping."""
    weights = tuple(float(value) for value in (config.get("INFERENCE_WBF_WEIGHTS") or [1.0, 1.0]))
    if len(weights) != 2:
        weights = (1.0, 1.0)
    codes = tuple(config.get("INFERENCE_CLASS_CODES") or DEFAULT_CLASS_CODES)
    if len(codes) != 4:
        codes = DEFAULT_CLASS_CODES
    intervals = tuple(int(value) for value in (config.get("INFERENCE_RETRY_INTERVALS") or [10, 30, 60])) or (10,)
    return InferenceSettings(
        enabled=bool(config.get("INFERENCE_ENABLED", True)),
        device=str(config.get("INFERENCE_DEVICE", "auto")),
        main_weights=str(config.get("INFERENCE_MAIN_WEIGHTS", "")),
        secondary_weights=str(config.get("INFERENCE_SECONDARY_WEIGHTS", "")),
        main_imgsz=int(config.get("INFERENCE_MAIN_IMGSZ", 1088)),
        secondary_imgsz=int(config.get("INFERENCE_SECONDARY_IMGSZ", 640)),
        main_tta=bool(config.get("INFERENCE_MAIN_TTA", True)),
        nms_iou=float(config.get("INFERENCE_NMS_IOU", 0.45)),
        raw_conf=float(config.get("INFERENCE_RAW_CONF", 0.001)),
        confidence_threshold=float(config.get("INFERENCE_CONFIDENCE_THRESHOLD", 0.25)),
        low_confidence_floor=float(config.get("INFERENCE_LOW_CONFIDENCE_FLOOR", 0.10)),
        wbf_iou=float(config.get("INFERENCE_WBF_IOU", 0.55)),
        wbf_weights=weights,
        max_detections=int(config.get("INFERENCE_MAX_DETECTIONS", 100)),
        class_codes=codes,
        warmup_enabled=bool(config.get("INFERENCE_WARMUP_ENABLED", True)),
        max_working_dimension=int(config.get("INFERENCE_MAX_WORKING_DIMENSION", 2048)),
        preview_enabled=bool(config.get("INFERENCE_PREVIEW_ENABLED", True)),
        preview_jpeg_quality=int(config.get("INFERENCE_PREVIEW_JPEG_QUALITY", 85)),
        quality_min_short_side=int(config.get("QUALITY_MIN_SHORT_SIDE", 320)),
        quality_blur_laplacian_min=float(config.get("QUALITY_BLUR_LAPLACIAN_MIN", 60.0)),
        quality_min_brightness=float(config.get("QUALITY_MIN_BRIGHTNESS", 40.0)),
        quality_max_brightness=float(config.get("QUALITY_MAX_BRIGHTNESS", 225.0)),
        quality_min_contrast=float(config.get("QUALITY_MIN_CONTRAST", 15.0)),
        job_timeout_seconds=int(config.get("INFERENCE_JOB_TIMEOUT_SECONDS", 300)),
        max_attempts=int(config.get("INFERENCE_MAX_ATTEMPTS", 3)),
        retry_intervals=intervals,
        stale_job_seconds=int(config.get("INFERENCE_STALE_JOB_SECONDS", 900)),
        heartbeat_seconds=int(config.get("WORKER_HEARTBEAT_SECONDS", 15)),
    )


def get_inference_settings(config=None) -> InferenceSettings:
    """Return settings from the active Flask app (or the provided config mapping)."""
    if config is None:
        from flask import current_app, has_app_context

        if not has_app_context():
            from app.config.settings import BaseConfig

            config = BaseConfig
        else:
            config = current_app.config
    return settings_from_config(config)
