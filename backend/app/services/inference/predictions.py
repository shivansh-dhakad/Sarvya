"""Prediction normalization and the detected / no-damage / manual-review decision logic.

Confidence only decides whether the automatic check can confirm damage. It never sets
physical damage severity or ticket priority: severity stays in the rule-based scoring
model of Phase 1.
"""
from __future__ import annotations

import math

from app.models.enums import PredictionDecision
from app.services.inference.config import InferenceSettings, damage_label

NO_DAMAGE_MESSAGE = "No damage detected in this image."
DAMAGE_MESSAGE = "Damage detected in this image."
MANUAL_REVIEW_MESSAGE = "This image needs a manual review."
FAILED_MESSAGE = "The image could not be analyzed. It needs a manual review."


def normalize_detections(
    rows,
    *,
    settings: InferenceSettings,
    image_width: int,
    image_height: int,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
) -> list[dict]:
    """Convert fused rows `(class_id, score, x1, y1, x2, y2)` to clamped, labelled boxes.

    Coordinates are mapped back to the original image pixel space and clamped to the
    image bounds. Boxes with a non-finite value, unknown class or zero area are dropped.
    """
    boxes: list[dict] = []
    for row in rows or []:
        try:
            cls_id, score, x1, y1, x2, y2 = row
        except (TypeError, ValueError):
            continue
        cls_id = int(cls_id)
        if cls_id < 0 or cls_id >= len(settings.class_codes):
            continue
        values = (score, x1, y1, x2, y2)
        if not all(math.isfinite(float(value)) for value in values):
            continue
        x1, x2 = float(x1) / scale_x, float(x2) / scale_x
        y1, y2 = float(y1) / scale_y, float(y2) / scale_y
        x1 = min(max(x1, 0.0), float(image_width))
        x2 = min(max(x2, 0.0), float(image_width))
        y1 = min(max(y1, 0.0), float(image_height))
        y2 = min(max(y2, 0.0), float(image_height))
        width, height = x2 - x1, y2 - y1
        if width <= 0.0 or height <= 0.0:
            continue
        code = settings.class_codes[cls_id]
        boxes.append(
            {
                "class_id": cls_id,
                "class_code": code,
                "class_label": damage_label(code),
                "confidence": round(float(score), 4),
                "x_min": round(x1, 2),
                "y_min": round(y1, 2),
                "x_max": round(x2, 2),
                "y_max": round(y2, 2),
                "width": round(width, 2),
                "height": round(height, 2),
            }
        )
    boxes.sort(key=lambda box: -box["confidence"])
    return boxes


def decide(boxes: list[dict], quality_warnings: list[dict], *, settings: InferenceSettings) -> dict:
    """Apply the confidence threshold and image quality gates.

    Outcomes:
      * ``damage_detected``      - at least one accepted box and acceptable image quality.
      * ``no_damage_detected``   - acceptable quality, no accepted and no uncertain box.
      * ``manual_review``        - severe quality warning, or only low-confidence boxes.
    """
    threshold = float(settings.confidence_threshold)
    floor = min(float(settings.low_confidence_floor), threshold)
    accepted = [box for box in boxes if box["confidence"] >= threshold]
    uncertain = [box for box in boxes if floor <= box["confidence"] < threshold]
    severe_quality = [warning for warning in quality_warnings if warning.get("severity") == "severe"]

    reasons: list[dict] = []
    if severe_quality:
        decision = PredictionDecision.MANUAL_REVIEW
        requires_manual_review = True
        reasons = [{"code": w["code"], "message": w["message"]} for w in severe_quality]
        message = f"{MANUAL_REVIEW_MESSAGE} " + " ".join(w["message"] for w in severe_quality)
    elif accepted:
        decision = PredictionDecision.DAMAGE_DETECTED
        requires_manual_review = False
        message = DAMAGE_MESSAGE
    elif uncertain:
        decision = PredictionDecision.MANUAL_REVIEW
        requires_manual_review = True
        reason = {
            "code": "low_confidence_detections",
            "message": "Possible damage was found, but the confidence is too low to confirm it automatically.",
        }
        reasons = [reason]
        message = f"{MANUAL_REVIEW_MESSAGE} {reason['message']}"
    else:
        decision = PredictionDecision.NO_DAMAGE_DETECTED
        requires_manual_review = False
        message = NO_DAMAGE_MESSAGE

    categories = sorted({box["class_code"] for box in accepted})
    top_box = accepted[0] if accepted else None
    return {
        "decision": decision,
        "detected_damage": bool(accepted),
        "detected_damage_type": top_box["class_code"] if top_box else None,
        "damage_categories": categories,
        "bounding_boxes": accepted,
        "class_labels": [box["class_label"] for box in accepted],
        "confidence_scores": [box["confidence"] for box in accepted],
        "requires_manual_review": requires_manual_review,
        "decision_reasons": reasons,
        "decision_message": message[:500],
        "uncertain_detections": len(uncertain),
        "thresholds": {"confidence_threshold": threshold, "low_confidence_floor": floor},
    }
