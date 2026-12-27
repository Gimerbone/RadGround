"""All coordinate transforms. Nothing else in the project may convert coordinates.

Conventions
-----------
* ``xyxy`` boxes are ``(x0, y0, x1, y1)`` floats in ORIGINAL image pixels, origin top left.
* MedGemma prompt boxes are ``[y0, x0, y1, x1]`` integers from 0 to 1000 on the image after
  centred zero-padding to a square, as in Google's MedGemma localisation notebook.
* ``side`` is the PATIENT's side. On a standard frontal X-ray the patient's right is on the
  left of the picture.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

Side = Literal["kanan", "kiri", "tengah"]
Zone = Literal["atas", "tengah", "bawah"]
Box = tuple[float, float, float, float]

# A box counts as spanning the midline when at least this share of its width lies on each
# side. The midline is an estimate, so a sliver is ignored.
MIDLINE_MIN_SHARE = 0.10


@dataclass(frozen=True)
class SquareTransform:
    """Original pixels <-> square-padded image resized to ``size``."""

    width: int
    height: int
    size: float

    def __post_init__(self) -> None:
        if min(self.width, self.height) <= 0 or self.size <= 0:
            raise ValueError("width, height and size must be positive")

    @property
    def max_dim(self) -> int:
        return max(self.width, self.height)

    @property
    def pad_x(self) -> int:
        """Pixels added on the left. The right side gets the odd pixel, if any."""
        return (self.max_dim - self.width) // 2

    @property
    def pad_y(self) -> int:
        return (self.max_dim - self.height) // 2

    @property
    def scale(self) -> float:
        return self.size / self.max_dim

    def to_square(self, box: Sequence[float]) -> Box:
        x0, y0, x1, y1 = box
        s = self.scale
        return (
            (x0 + self.pad_x) * s,
            (y0 + self.pad_y) * s,
            (x1 + self.pad_x) * s,
            (y1 + self.pad_y) * s,
        )

    def to_original(self, box: Sequence[float]) -> Box:
        """Inverse of :meth:`to_square`, clipped to the original image."""
        x0, y0, x1, y1 = box
        s = self.scale
        return clip_box(
            (x0 / s - self.pad_x, y0 / s - self.pad_y, x1 / s - self.pad_x, y1 / s - self.pad_y),
            self.width,
            self.height,
        )


def pad_to_square(image: np.ndarray) -> np.ndarray:
    """Centred zero padding that matches :class:`SquareTransform`."""
    height, width = image.shape[:2]
    t = SquareTransform(width, height, max(width, height))
    pads = [(t.pad_y, t.max_dim - height - t.pad_y), (t.pad_x, t.max_dim - width - t.pad_x)]
    pads += [(0, 0)] * (image.ndim - 2)
    return np.pad(image, pads)


def px_to_prompt(box: Sequence[float], width: int, height: int) -> list[int]:
    """Original pixels -> MedGemma ``[y0, x0, y1, x1]``, 0 to 1000, square-padded."""
    x0, y0, x1, y1 = SquareTransform(width, height, 1000).to_square(box)
    return [int(min(1000, max(0, round(v)))) for v in (y0, x0, y1, x1)]


def prompt_to_px(box: Sequence[float], width: int, height: int) -> Box:
    """MedGemma ``[y0, x0, y1, x1]`` -> original pixels."""
    y0, x0, y1, x1 = box
    return SquareTransform(width, height, 1000).to_original((x0, y0, x1, y1))


def clip_box(box: Sequence[float], width: int, height: int) -> Box:
    x0, y0, x1, y1 = box
    return (
        float(min(max(x0, 0), width)),
        float(min(max(y0, 0), height)),
        float(min(max(x1, 0), width)),
        float(min(max(y1, 0), height)),
    )


def check_box(box: Sequence[float], width: int, height: int) -> None:
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        raise ValueError("box is empty, inverted or outside the image")


def patient_side(box: Sequence[float], width: int, midline: float | None = None) -> Side:
    """Patient side of a box on a standard frontal image (patient's right = image left).

    ``midline`` is the patient's midline in original pixels, from ``cxr.data.midline``.
    Without it the centre of the picture is used.
    """
    x0, _, x1, _ = box
    if x1 <= x0:
        raise ValueError("box has no width")
    middle = width / 2 if midline is None else midline
    left_of_picture = (min(x1, middle) - min(x0, middle)) / (x1 - x0)
    if MIDLINE_MIN_SHARE <= left_of_picture <= 1 - MIDLINE_MIN_SHARE:
        return "tengah"
    return "kanan" if left_of_picture > 0.5 else "kiri"


def zone(box: Sequence[float], height: int) -> Zone:
    """Third of the IMAGE height that holds the box centre. Approximate: not lung zones."""
    centre = (box[1] + box[3]) / 2 / height
    if centre < 1 / 3:
        return "atas"
    return "tengah" if centre < 2 / 3 else "bawah"


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    a = np.asarray(a, dtype=float).reshape(-1, 4)
    b = np.asarray(b, dtype=float).reshape(-1, 4)
    top_left = np.maximum(a[:, None, :2], b[None, :, :2])
    bottom_right = np.minimum(a[:, None, 2:], b[None, :, 2:])
    inter = np.prod(np.clip(bottom_right - top_left, 0, None), axis=2)
    area_a = np.prod(np.clip(a[:, 2:] - a[:, :2], 0, None), axis=1)
    area_b = np.prod(np.clip(b[:, 2:] - b[:, :2], 0, None), axis=1)
    union = area_a[:, None] + area_b[None, :] - inter
    return np.divide(inter, union, out=np.zeros_like(inter), where=union > 0)
