"""Image quality assessment for the manual-review gate.

Poor-quality images (too small, blurry, too dark, overexposed) are never silently
reported as "no damage". They get an explanation and go to manual review.
"""
from __future__ import annotations

import cv2
import numpy as np

from app.services.inference.config import InferenceSettings


def compute_image_stats(rgb: np.ndarray) -> dict:
    """Brightness, contrast, sharpness (variance of Laplacian) and size."""
    height, width = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    return {
        "width": int(width),
        "height": int(height),
        "short_side": int(min(width, height)),
        "brightness": round(float(gray.mean()), 2),
        "contrast": round(float(gray.std()), 2),
        "blur_laplacian": round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 2),
    }


def assess_image_quality(rgb: np.ndarray, settings: InferenceSettings) -> tuple[list[dict], dict]:
    """Return `(warnings, stats)`. Each warning is `{code, severity, message, metric?}`.

    `severity` is `"severe"` when the image is too poor for an automatic check
    (forces manual review) or `"warning"` when it only lowers confidence.
    """
    stats = compute_image_stats(rgb)
    warnings: list[dict] = []

    def add(code: str, severity: str, message: str, metric) -> None:
        warnings.append({"code": code, "severity": severity, "message": message, "metric": metric})

    if stats["short_side"] < settings.quality_min_short_side:
        add(
            "low_resolution",
            "severe",
            f"The image is too small for a reliable check ({stats['width']}×{stats['height']} px). "
            "Move closer or upload a larger photo.",
            stats["short_side"],
        )
    if stats["blur_laplacian"] < settings.quality_blur_laplacian_min:
        add(
            "blurry_image",
            "severe",
            "The image is blurry or out of focus. Hold the camera steady and take a sharper photo.",
            stats["blur_laplacian"],
        )
    if stats["brightness"] < settings.quality_min_brightness:
        add(
            "too_dark",
            "severe",
            "The image is too dark to inspect the road. Take the photo in better light.",
            stats["brightness"],
        )
    elif stats["brightness"] > settings.quality_max_brightness:
        add(
            "too_bright",
            "severe",
            "The image is overexposed. Avoid direct glare on the road surface.",
            stats["brightness"],
        )
    if stats["contrast"] < settings.quality_min_contrast:
        add(
            "low_contrast",
            "warning",
            "The image has very little contrast. Details of the road surface may be hard to see.",
            stats["contrast"],
        )
    return warnings, stats
