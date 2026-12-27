"""Privacy protection pipeline for uploaded citizen and repair evidence images.

Protects faces, vehicle number plates and embedded EXIF metadata (such as GPS tags)
before images are shown in dashboards, citizen previews or public-facing views.

The original evidence image is NEVER modified and remains in private storage.
This service produces a separate redacted copy and returns structured metadata.

Detection strategy (layered, offline-safe):
  1. Optional `cv2.FaceDetectorYN` (YuNet ONNX) when `PRIVACY_FACE_MODEL_PATH` exists.
  2. Optional Haar cascades when `PRIVACY_FACE_CASCADE_PATH` / `PRIVACY_PLATE_CASCADE_PATH`
     exist (OpenCV 5 headless omits bundled XML files).
  3. Zero-dependency OpenCV fallback:
     - Number plate candidates via horizontal edge density (Sobel-X + morphological close)
       and rectangular aspect-ratio + internal contrast checks.
     - Face candidates in the upper/mid frame via YCrCb skin-chroma segmentation and
       oval-geometry + edge-variance checks.
  4. Always re-encodes the derived copy from raw pixels so EXIF metadata is stripped.
"""
from __future__ import annotations

import io
import logging
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

logger = logging.getLogger("pavexa.privacy")

_MIN_DIM_FOR_DETECTION = 48


def _blur_region(bgr: np.ndarray, x: int, y: int, w: int, h: int, pad_ratio: float = 0.12) -> None:
    """Apply strong pixelation + Gaussian blur inside `(x, y, w, h)` with a safety margin."""
    img_h, img_w = bgr.shape[:2]
    px = int(w * pad_ratio)
    py = int(h * pad_ratio)
    x1 = max(0, x - px)
    y1 = max(0, y - py)
    x2 = min(img_w, x + w + px)
    y2 = min(img_h, y + h + py)
    if x2 <= x1 or y2 <= y1:
        return
    roi = bgr[y1:y2, x1:x2]
    rh, rw = roi.shape[:2]
    # Pixelate first so text/features cannot be deconvolved from a light blur alone.
    small_w = max(4, rw // 12)
    small_h = max(4, rh // 12)
    pixelated = cv2.resize(roi, (small_w, small_h), interpolation=cv2.INTER_LINEAR)
    restored = cv2.resize(pixelated, (rw, rh), interpolation=cv2.INTER_NEAREST)
    ksize = max(15, (min(rw, rh) // 3) | 1)
    ksize = min(ksize, 51)
    bgr[y1:y2, x1:x2] = cv2.GaussianBlur(restored, (ksize, ksize), 0)


def _merge_boxes(boxes: list[tuple[int, int, int, int]], iou_threshold: float = 0.35) -> list[tuple[int, int, int, int]]:
    """Simple non-maximum overlap merge so duplicate detections are blurred cleanly once."""
    if len(boxes) <= 1:
        return boxes
    merged: list[tuple[int, int, int, int]] = []
    for box in sorted(boxes, key=lambda b: b[2] * b[3], reverse=True):
        bx, by, bw, bh = box
        bx2, by2 = bx + bw, by + bh
        keep = True
        for idx, (mx, my, mw, mh) in enumerate(merged):
            mx2, my2 = mx + mw, my + mh
            ix1, iy1 = max(bx, mx), max(by, my)
            ix2, iy2 = min(bx2, mx2), min(by2, my2)
            iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
            inter = iw * ih
            union = bw * bh + mw * mh - inter
            if union > 0 and (inter / union) >= iou_threshold:
                nx1, ny1 = min(bx, mx), min(by, my)
                nx2, ny2 = max(bx2, mx2), max(by2, my2)
                merged[idx] = (nx1, ny1, nx2 - nx1, ny2 - ny1)
                keep = False
                break
        if keep:
            merged.append(box)
    return merged


def _detect_plates_heuristic(bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Detect high-contrast rectangular text bands resembling vehicle number plates."""
    h, w = bgr.shape[:2]
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blur = cv2.bilateralFilter(gray, 9, 50, 50)
    # Emphasize dark text on light plate / light text on dark plate.
    kernel_w = max(13, int(w * 0.025))
    rect_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_w, max(5, int(kernel_w * 0.3))))
    blackhat = cv2.morphologyEx(blur, cv2.MORPH_BLACKHAT, rect_kernel)
    tophat = cv2.morphologyEx(blur, cv2.MORPH_TOPHAT, rect_kernel)
    combined = cv2.max(blackhat, tophat)

    grad_x = cv2.Sobel(combined, cv2.CV_32F, 1, 0, ksize=3)
    grad_x = np.absolute(grad_x)
    max_val = float(grad_x.max()) if grad_x.size else 0.0
    if max_val <= 1.0:
        return []
    grad_x = np.uint8(255.0 * (grad_x / max_val))
    grad_x = cv2.GaussianBlur(grad_x, (5, 5), 0)

    _, thresh = cv2.threshold(grad_x, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    close_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, int(w * 0.03)), 5))
    closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, close_kernel)
    closed = cv2.erode(closed, None, iterations=1)
    closed = cv2.dilate(closed, None, iterations=1)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    img_area = float(w * h)
    candidates: list[tuple[int, int, int, int]] = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        if cw < 42 or ch < 12:
            continue
        area_ratio = (cw * ch) / img_area
        if area_ratio < 0.0008 or area_ratio > 0.08:
            continue
        aspect = cw / float(ch)
        if aspect < 2.2 or aspect > 5.8:
            continue
        # Ensure strong horizontal rectangularity and internal character-like variance.
        cnt_area = cv2.contourArea(cnt)
        extent = cnt_area / float(cw * ch)
        if extent < 0.55:
            continue
        patch = gray[y : y + ch, x : x + cw]
        if float(patch.std()) < 32.0:
            continue
        # Plate backgrounds are generally lighter/uniform with sharp dark vertical strokes.
        edges = cv2.Canny(patch, 80, 180)
        edge_density = float(np.count_nonzero(edges)) / float(edges.size)
        if edge_density < 0.14 or edge_density > 0.55:
            continue
        candidates.append((x, y, cw, ch))
    return _merge_boxes(candidates)


def _detect_faces_optional_models(
    bgr: np.ndarray,
    *,
    face_model_path: str | None = None,
    face_cascade_path: str | None = None,
) -> tuple[list[tuple[int, int, int, int]] | None, str | None]:
    """Use YuNet ONNX or Haar cascade when explicitly configured and present."""
    if face_model_path and Path(face_model_path).is_file() and hasattr(cv2, "FaceDetectorYN"):
        try:
            h, w = bgr.shape[:2]
            detector = cv2.FaceDetectorYN.create(face_model_path, "", (w, h), 0.7, 0.3, 50)
            _, faces = detector.detect(bgr)
            boxes: list[tuple[int, int, int, int]] = []
            if faces is not None:
                for face in faces:
                    x, y, fw, fh = [int(round(v)) for v in face[:4]]
                    if fw > 8 and fh > 8:
                        boxes.append((x, y, fw, fh))
            return _merge_boxes(boxes), "yunet"
        except Exception as exc:  # noqa: BLE001
            logger.warning("YuNet face detector failed, falling back: %s", exc)

    if face_cascade_path and Path(face_cascade_path).is_file() and hasattr(cv2, "CascadeClassifier"):
        try:
            cascade = cv2.CascadeClassifier(face_cascade_path)
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            raw = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(28, 28))
            return [(int(x), int(y), int(fw), int(fh)) for (x, y, fw, fh) in raw], "haar"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Haar face cascade failed, falling back: %s", exc)

    return None, None


def _detect_faces_heuristic(bgr: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Conservative upper-frame skin-chroma detector to catch bystander faces offline.

    Kept conservative so brown/tan asphalt, soil, or sunlit pavement are not blurred.
    """
    h, w = bgr.shape[:2]
    upper_limit = int(h * 0.65)
    roi = bgr[:upper_limit, :]
    ycrcb = cv2.cvtColor(roi, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(ycrcb, np.array([60, 136, 80], dtype=np.uint8), np.array([255, 173, 127], dtype=np.uint8))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    img_area = float(w * h)
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    boxes: list[tuple[int, int, int, int]] = []
    for cnt in contours:
        x, y, cw, ch = cv2.boundingRect(cnt)
        if cw < 32 or ch < 36:
            continue
        area_ratio = (cw * ch) / img_area
        if area_ratio < 0.002 or area_ratio > 0.12:
            continue
        aspect = cw / float(ch)
        if aspect < 0.58 or aspect > 1.25:
            continue
        cnt_area = cv2.contourArea(cnt)
        hull = cv2.convexHull(cnt)
        hull_area = cv2.contourArea(hull)
        solidity = (cnt_area / hull_area) if hull_area > 0 else 0.0
        extent = cnt_area / float(cw * ch)
        if solidity < 0.78 or extent < 0.55:
            continue
        patch = gray[y : y + ch, x : x + cw]
        # Require facial-feature texture (eyes/mouth contrast) to avoid flat walls.
        if float(patch.std()) < 18.0:
            continue
        boxes.append((x, y, cw, ch))
    return _merge_boxes(boxes)


def redact_image_bytes(
    raw_bytes: bytes,
    *,
    jpeg_quality: int = 86,
    face_model_path: str | None = None,
    face_cascade_path: str | None = None,
    plate_cascade_path: str | None = None,
    enabled: bool = True,
) -> tuple[bytes, dict]:
    """Return `(redacted_jpeg_bytes, summary)` with EXIF stripped and sensitive regions blurred."""
    if not enabled:
        return raw_bytes, {
            "status": "skipped",
            "faces_blurred": 0,
            "plates_blurred": 0,
            "exif_stripped": False,
            "method": "disabled",
            "regions": [],
        }

    try:
        with Image.open(io.BytesIO(raw_bytes)) as opened:
            exif_present = bool(opened.getexif())
            upright = ImageOps.exif_transpose(opened).convert("RGB")
            rgb = np.array(upright, dtype=np.uint8)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Privacy redaction could not decode image: %s", exc)
        return raw_bytes, {
            "status": "failed",
            "faces_blurred": 0,
            "plates_blurred": 0,
            "exif_stripped": False,
            "method": "error",
            "error": str(exc)[:200],
            "regions": [],
        }

    h, w = rgb.shape[:2]
    bgr = np.ascontiguousarray(rgb[:, :, ::-1])
    face_boxes: list[tuple[int, int, int, int]] = []
    plate_boxes: list[tuple[int, int, int, int]] = []
    methods: list[str] = []

    if min(h, w) >= _MIN_DIM_FOR_DETECTION:
        model_faces, face_method = _detect_faces_optional_models(
            bgr, face_model_path=face_model_path, face_cascade_path=face_cascade_path
        )
        if model_faces is not None:
            face_boxes = model_faces
            if face_method:
                methods.append(f"face:{face_method}")
        else:
            face_boxes = _detect_faces_heuristic(bgr)
            methods.append("face:heuristic_ycrcb")

        plate_method = "plate:heuristic_sobel"
        if plate_cascade_path and Path(plate_cascade_path).is_file() and hasattr(cv2, "CascadeClassifier"):
            try:
                cascade = cv2.CascadeClassifier(plate_cascade_path)
                gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
                raw = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(40, 14))
                plate_boxes = [(int(x), int(y), int(pw), int(ph)) for (x, y, pw, ph) in raw]
                plate_method = "plate:haar"
            except Exception as exc:  # noqa: BLE001
                logger.warning("Haar plate cascade failed, falling back: %s", exc)
                plate_boxes = _detect_plates_heuristic(bgr)
        else:
            plate_boxes = _detect_plates_heuristic(bgr)
        methods.append(plate_method)
    else:
        methods.append("skipped_tiny")

    regions: list[dict] = []
    for (x, y, bw, bh) in face_boxes:
        _blur_region(bgr, x, y, bw, bh, pad_ratio=0.18)
        regions.append({"kind": "face", "x": x, "y": y, "w": bw, "h": bh})
    for (x, y, bw, bh) in plate_boxes:
        _blur_region(bgr, x, y, bw, bh, pad_ratio=0.12)
        regions.append({"kind": "license_plate", "x": x, "y": y, "w": bw, "h": bh})

    # Re-encode through OpenCV so zero EXIF/GPS metadata survives in the redacted copy.
    ok, buffer = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(jpeg_quality)])
    if not ok:
        raise RuntimeError("Could not encode redacted JPEG image.")

    redacted_count = len(face_boxes) + len(plate_boxes)
    status = "redacted" if redacted_count > 0 else "clean"
    summary = {
        "status": status,
        "faces_blurred": len(face_boxes),
        "plates_blurred": len(plate_boxes),
        "exif_stripped": True,
        "exif_was_present": exif_present,
        "method": ",".join(methods) if methods else "none",
        "regions": regions,
    }
    return buffer.tobytes(), summary
