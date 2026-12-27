"""YOLO26s ensemble detector.

Adapted from the original repository (shivansh-dhakad/DataSprint-2.0-Road-Damage-Detection,
`inference.py`). Model weights, input sizes, TTA setting, NMS thresholds and the WBF
fusion parameters are kept exactly as delivered:

* main model   : ``yolo26s(1024).pt`` at 1088 px with TTA (``augment=True``), NMS IoU 0.45
* second model : ``yolo26s(640).pt``  at 640 px, no TTA, NMS IoU 0.45
* fusion       : Weighted Box Fusion (IoU 0.55, model weights 1 : 1), top 100 boxes
* classes      : taken from the loaded model's own ``names`` mapping (D00, D10, D20, D40)

Everything here is loaded once per process and guarded by a lock, so one worker process
never runs two inferences on the same model instance at the same time.
"""
from __future__ import annotations

import hashlib
import logging
import threading
import time
from pathlib import Path

from app.services.inference.config import InferenceSettings, damage_label
from app.services.inference.wbf import wbf_image

logger = logging.getLogger("pavexa.inference.detector")

EXPECTED_CLASS_CODES = ("D00", "D10", "D20", "D40")


class ModelLoadError(RuntimeError):
    """The detector could not be loaded or the weights do not match the expected classes."""


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_device(requested: str = "auto") -> str:
    """Resolve the configured device without assuming a GPU exists.

    Returns the value passed to Ultralytics: ``"cpu"`` or the CUDA device index as text.
    """
    import torch

    value = (requested or "auto").strip().lower()
    if value in ("auto", ""):
        return "0" if torch.cuda.is_available() else "cpu"
    if value.startswith("cuda"):
        if not torch.cuda.is_available():
            raise ModelLoadError("CUDA was requested (INFERENCE_DEVICE) but no CUDA device is available.")
        if value in ("cuda", "cuda:0"):
            return "0"
        return value.split(":", 1)[1]
    return "cpu"


def _extract_names(yolo_model, path: str) -> dict[int, str]:
    names = getattr(yolo_model, "names", None)
    if isinstance(names, dict):
        mapping = {int(key): str(value) for key, value in names.items()}
    elif isinstance(names, (list, tuple)):
        mapping = {index: str(value) for index, value in enumerate(names)}
    else:
        mapping = {}
    if not mapping:
        raise ModelLoadError(f"The model at {path} does not expose a class name mapping.")
    return mapping


class EnsembleDetector:
    """Loads both YOLO26s models once and runs the reference TTA + ensemble + WBF pipeline."""

    def __init__(self, settings: InferenceSettings):
        self.settings = settings
        self.device: str | None = None
        self.main = None
        self.second = None
        # YOLO26: switch the end-to-end head off so classic NMS (the tuned setting) is used.
        self.end2end_kw: dict = {"end2end": False}
        self.class_codes: tuple[str, ...] = tuple(settings.class_codes)
        self.class_names_from_model: dict[str, str] = {}
        self.loaded = False
        self.warmed_up = False
        self.load_seconds: float | None = None
        self.warmup_seconds: float | None = None
        self.model_versions: dict = {}
        self.ensemble_metadata: dict = {}
        # Re-entrant: warmup() holds the lock and calls predict(), which locks again.
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ loading
    def load(self) -> "EnsembleDetector":
        from ultralytics import YOLO
        from ultralytics.utils import LOGGER as ULTRA_LOGGER
        import torch
        import ultralytics

        ULTRA_LOGGER.setLevel(logging.ERROR)

        main_path = Path(self.settings.main_weights)
        second_path = Path(self.settings.secondary_weights)
        for path, role in ((main_path, "main"), (second_path, "secondary")):
            if not str(path) or not path.is_file():
                raise ModelLoadError(f"The {role} model weights were not found at: {path}")

        started = time.perf_counter()
        self.device = resolve_device(self.settings.device)
        self.main = YOLO(str(main_path))
        self.second = YOLO(str(second_path))

        main_names = _extract_names(self.main, str(main_path))
        second_names = _extract_names(self.second, str(second_path))
        main_codes = tuple(main_names[index] for index in sorted(main_names))
        second_codes = tuple(second_names[index] for index in sorted(second_names))
        if main_codes != second_codes:
            raise ModelLoadError(
                f"The two models use different class mappings: main={main_names}, secondary={second_names}"
            )
        if set(main_codes) != set(EXPECTED_CLASS_CODES) or tuple(main_codes) != tuple(self.settings.class_codes):
            raise ModelLoadError(
                "Unexpected class mapping in the loaded model: "
                f"{main_names}. Expected {list(self.settings.class_codes)} (D00, D10, D20, D40)."
            )
        # The actual damage classes come from the model's own class mapping.
        self.class_codes = main_codes
        self.class_names_from_model = {code: damage_label(code) for code in main_codes}

        main_sha = sha256_file(main_path)
        second_sha = sha256_file(second_path)
        self.model_versions = {
            "main": f"{main_path.name}@imgsz{self.settings.main_imgsz}{'+tta' if self.settings.main_tta else ''}",
            "secondary": f"{second_path.name}@imgsz{self.settings.secondary_imgsz}",
            "weights_sha256": {"main": main_sha, "secondary": second_sha},
            "ultralytics": ultralytics.__version__,
            "torch": torch.__version__,
        }
        self.ensemble_metadata = {
            "preset": "final",
            "strategy": "two-model YOLO26s ensemble with Weighted Box Fusion",
            "main": {
                "role": "main",
                "weights_file": main_path.name,
                "imgsz": self.settings.main_imgsz,
                "tta": self.settings.main_tta,
                "nms_iou": self.settings.nms_iou,
                "raw_conf": self.settings.raw_conf,
                "max_det": self.settings.max_detections,
            },
            "secondary": {
                "role": "secondary",
                "weights_file": second_path.name,
                "imgsz": self.settings.secondary_imgsz,
                "tta": False,
                "nms_iou": self.settings.nms_iou,
                "raw_conf": self.settings.raw_conf,
                "max_det": self.settings.max_detections,
            },
            "fusion": {
                "method": "weighted_box_fusion",
                "iou_threshold": self.settings.wbf_iou,
                "model_weights": list(self.settings.wbf_weights),
                "max_detections": self.settings.max_detections,
                "score_rule": "mean(member scores) x (members / models)",
            },
            "class_mapping": {str(index): code for index, code in enumerate(self.class_codes)},
            "class_labels": {code: self.class_names_from_model.get(code, code) for code in self.class_codes},
            "device": "cpu" if self.device == "cpu" else f"cuda:{self.device}",
            "confidence_threshold": self.settings.confidence_threshold,
            "raw_confidence_floor": self.settings.raw_conf,
            "preprocessing": {
                "color_order": "RGB input reversed to BGR for Ultralytics (same as reference inference.py)",
                "exif_orientation_applied": True,
                "max_working_dimension": self.settings.max_working_dimension,
            },
        }
        self.load_seconds = round(time.perf_counter() - started, 3)
        self.loaded = True
        logger.info(
            "Inference models loaded: main=%s secondary=%s device=%s load_seconds=%s",
            main_path.name, second_path.name, self.device, self.load_seconds,
        )
        return self

    def warmup(self) -> float:
        """Run one full ensemble pass on a neutral synthetic image. Returns seconds taken."""
        if not self.loaded:
            raise ModelLoadError("Call load() before warmup().")
        import numpy as np

        size = max(self.settings.main_imgsz, 640)
        dummy = np.full((size, size, 3), 114, dtype=np.uint8)
        started = time.perf_counter()
        with self._lock:
            self.predict(dummy)
        self.warmup_seconds = round(time.perf_counter() - started, 3)
        self.warmed_up = True
        logger.info("Inference models warmed up in %ss", self.warmup_seconds)
        return self.warmup_seconds

    # ------------------------------------------------------------------ inference
    def _run(self, yolo, bgr, imgsz: int, augment: bool) -> list[tuple]:
        """Run one detector. Mirrors `_run` of the reference inference.py."""
        kw = dict(
            imgsz=imgsz,
            conf=self.settings.raw_conf,
            iou=self.settings.nms_iou,
            max_det=self.settings.max_detections,
            device=self.device,
            verbose=False,
        )
        if augment:
            kw["augment"] = True
        try:
            result = yolo.predict(bgr, **kw, **self.end2end_kw)[0]
        except (TypeError, SyntaxError, KeyError, ValueError):
            self.end2end_kw = {}  # older ultralytics without the flag
            result = yolo.predict(bgr, **kw)[0]
        if result.boxes is None or len(result.boxes) == 0:
            return []
        xyxy = result.boxes.xyxy.cpu().numpy()
        conf = result.boxes.conf.cpu().numpy()
        cls = result.boxes.cls.cpu().numpy().astype(int)
        return [
            (int(c), float(s), float(b[0]), float(b[1]), float(b[2]), float(b[3]))
            for c, s, b in zip(cls, conf, xyxy)
        ]

    def predict(self, rgb) -> dict:
        """Run the full ensemble on an RGB uint8 array. Returns detections, timings and metadata."""
        if not self.loaded:
            raise ModelLoadError("The detector is not loaded.")
        import numpy as np

        if rgb is None or getattr(rgb, "ndim", 0) != 3 or rgb.shape[2] != 3:
            raise ValueError("predict() expects an RGB uint8 array with shape (H, W, 3).")

        settings = self.settings
        with self._lock:
            total_started = time.perf_counter()
            # Ultralytics treats numpy arrays as BGR; the reference code reverses RGB -> BGR.
            bgr = np.ascontiguousarray(rgb[:, :, ::-1])

            main_started = time.perf_counter()
            main_rows = self._run(self.main, bgr, settings.main_imgsz, settings.main_tta)
            main_ms = (time.perf_counter() - main_started) * 1000.0

            second_rows: list[tuple] = []
            second_started = time.perf_counter()
            if self.second is not None:
                second_rows = self._run(self.second, bgr, settings.secondary_imgsz, False)
            second_ms = (time.perf_counter() - second_started) * 1000.0

            fusion_started = time.perf_counter()
            if self.second is not None:
                fused = wbf_image(
                    [main_rows, second_rows],
                    list(settings.wbf_weights),
                    settings.wbf_iou,
                    settings.max_detections,
                    n_classes=len(self.class_codes),
                )
            else:
                fused = sorted(main_rows, key=lambda row: -row[1])[: settings.max_detections]
            fusion_ms = (time.perf_counter() - fusion_started) * 1000.0
            total_ms = (time.perf_counter() - total_started) * 1000.0

        return {
            "detections": fused,
            "raw_counts": {
                "main": len(main_rows),
                "secondary": len(second_rows),
                "fused": len(fused),
            },
            "timings": {
                "main_ms": round(main_ms, 2),
                "secondary_ms": round(second_ms, 2),
                "fusion_ms": round(fusion_ms, 2),
                "total_ms": round(total_ms, 2),
            },
            "ensemble_metadata": self.ensemble_metadata,
            "model_versions": self.model_versions,
        }
