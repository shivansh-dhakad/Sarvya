"""Image decoding and inference working-copy preparation.

The stored original image is never changed. The working copy differs from the reference
pipeline in two justified ways only:
  1. EXIF orientation is applied, so portrait phone photos are not analysed sideways
     (the browser also shows them upright).
  2. Very large images (longest side above `max_working_dimension`) are downscaled for
     inference only; the boxes are mapped back to original pixel coordinates. Ultralytics
     already letterboxes to 1088/640 px, so typical street photos are unchanged.
Colour handling stays identical to the reference: RGB input, reversed to BGR for Ultralytics.
"""
from __future__ import annotations

import io

import numpy as np


class ImageDecodeError(ValueError):
    """The stored bytes are not a decodable image."""


def decode_rgb(data: bytes) -> tuple[np.ndarray, dict]:
    """Decode image bytes into an upright RGB uint8 array. Returns (rgb, info)."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            source_width, source_height = img.size
            orientation = None
            try:
                orientation = img.getexif().get(274)
            except Exception:  # noqa: BLE001 - EXIF is optional
                orientation = None
            working = img
            exif_applied = False
            if orientation and orientation != 1:
                working = ImageOps.exif_transpose(img)
                exif_applied = True
            rgb_image = working.convert("RGB")
            rgb = np.ascontiguousarray(np.asarray(rgb_image, dtype=np.uint8))
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError) as exc:
        raise ImageDecodeError(f"The image could not be decoded: {exc}") from exc

    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.shape[0] < 1 or rgb.shape[1] < 1:
        raise ImageDecodeError("The image has an unsupported pixel layout.")
    height, width = rgb.shape[:2]
    info = {
        "source_width": source_width,
        "source_height": source_height,
        "width": width,
        "height": height,
        "exif_orientation_applied": exif_applied,
    }
    return rgb, info


def prepare_working_copy(rgb: np.ndarray, max_dimension: int) -> tuple[np.ndarray, dict]:
    """Return the array sent to the detector plus coordinate-scale metadata."""
    height, width = rgb.shape[:2]
    longest = max(height, width)
    if not max_dimension or max_dimension <= 0 or longest <= max_dimension:
        return rgb, {
            "resized": False,
            "working_width": width,
            "working_height": height,
            "scale_x": 1.0,
            "scale_y": 1.0,
        }

    from PIL import Image

    ratio = max_dimension / float(longest)
    new_width = max(1, int(round(width * ratio)))
    new_height = max(1, int(round(height * ratio)))
    resized = Image.fromarray(rgb).resize((new_width, new_height), Image.Resampling.LANCZOS)
    working = np.ascontiguousarray(np.asarray(resized, dtype=np.uint8))
    return working, {
        "resized": True,
        "working_width": new_width,
        "working_height": new_height,
        "scale_x": new_width / float(width),
        "scale_y": new_height / float(height),
    }
