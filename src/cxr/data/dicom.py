"""DICOM -> 8-bit PNG. Originals are only ever read.

The PNG carries pixels only. The original width and height are returned to the caller, and
no other header field leaves this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pydicom
from PIL import Image
from pydicom.pixels import apply_modality_lut, apply_voi_lut


@dataclass(frozen=True)
class Converted:
    image: np.ndarray  # uint8, H x W, original resolution
    width: int
    height: int


LONGEST = 1024  # longest side of the stored PNGs, which the detector learns from


def to_uint8(ds: pydicom.Dataset) -> Converted:
    pixels = ds.pixel_array
    if pixels.ndim != 2:
        raise ValueError(f"expected a single greyscale frame, got {pixels.ndim} dimensions")
    values = apply_voi_lut(apply_modality_lut(pixels, ds), ds, index=0).astype(np.float64)
    low, high = float(values.min()), float(values.max())
    if high <= low:
        raise ValueError("image is constant")
    values = (values - low) / (high - low)
    if ds.PhotometricInterpretation == "MONOCHROME1":
        values = 1.0 - values
    image = np.rint(values * 255).astype(np.uint8)
    return Converted(image=image, width=image.shape[1], height=image.shape[0])


def resize_longest(image: np.ndarray, longest: int) -> np.ndarray:
    """Shrink so the longest side equals ``longest``. Smaller images are left alone."""
    height, width = image.shape
    if max(height, width) <= longest:
        return image
    scale = longest / max(height, width)
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    return np.asarray(Image.fromarray(image).resize(size, Image.Resampling.LANCZOS))


def convert_file(source: Path, target: Path, longest: int = LONGEST) -> tuple[int, int]:
    """Write one PNG and return the ORIGINAL (width, height). Atomic, so safe to resume."""
    result = to_uint8(pydicom.dcmread(source))
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".partial")
    Image.fromarray(resize_longest(result.image, longest)).save(partial, format="PNG")
    partial.replace(target)
    return result.width, result.height


def header_problem(path: Path) -> str | None:
    """Cheap check without decoding pixels: ``None`` if fine, else a short reason code."""
    try:
        ds = pydicom.dcmread(path, stop_before_pixels=True)
        if int(ds.Rows) <= 0 or int(ds.Columns) <= 0:
            return "bad_size"
        if ds.PhotometricInterpretation not in ("MONOCHROME1", "MONOCHROME2"):
            return "not_greyscale"
        if int(getattr(ds, "NumberOfFrames", 1) or 1) != 1:
            return "multi_frame"
    except Exception as error:  # the inventory counts failures, it must not stop on one
        return type(error).__name__
    return None
