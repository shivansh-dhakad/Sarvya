"""Annotated preview rendering: draws accepted boxes and labels on a copy of the image.

The preview is encoded as JPEG (configurable quality) to keep storage small. The original
evidence image is never modified.
"""
from __future__ import annotations

import cv2
import numpy as np

# BGR colours per class id: D00, D10, D20, D40.
_CLASS_COLORS_BGR = {
    0: (235, 99, 37),
    1: (11, 158, 193),
    2: (200, 60, 160),
    3: (40, 40, 220),
}


def render_annotated_preview(rgb: np.ndarray, boxes: list[dict], *, jpeg_quality: int = 85) -> bytes:
    """Draw boxes on a BGR copy of `rgb` and return JPEG bytes."""
    image = np.ascontiguousarray(rgb[:, :, ::-1])  # RGB -> BGR for OpenCV
    short_side = min(image.shape[:2])
    thickness = max(2, int(round(short_side / 400)))
    font_scale = max(0.45, min(1.2, short_side / 1400.0))
    for box in boxes:
        color = _CLASS_COLORS_BGR.get(int(box.get("class_id", 0)), (40, 40, 220))
        x1, y1 = int(round(float(box["x_min"]))), int(round(float(box["y_min"])))
        x2, y2 = int(round(float(box["x_max"]))), int(round(float(box["y_max"])))
        cv2.rectangle(image, (x1, y1), (x2, y2), color, thickness)
        label = f"{box.get('class_code', '?')} {float(box.get('confidence', 0.0)):.2f}"
        (text_width, text_height), baseline = cv2.getTextSize(
            label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, max(1, thickness - 1)
        )
        top = max(0, y1 - text_height - baseline - 4)
        right = min(image.shape[1] - 1, x1 + text_width + 6)
        cv2.rectangle(image, (x1, top), (right, top + text_height + baseline + 4), color, -1)
        cv2.putText(
            image,
            label,
            (x1 + 3, top + text_height + 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            (255, 255, 255),
            max(1, thickness - 1),
            cv2.LINE_AA,
        )
    ok, buffer = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), int(jpeg_quality)])
    if not ok:
        raise RuntimeError("Could not encode the annotated preview image.")
    return buffer.tobytes()
