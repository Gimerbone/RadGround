"""Where the patient's midline lies, estimated from the picture alone.

People are rarely centred on the plate. The upper chest is close to mirror-symmetric, so the
midline is the vertical line around which it mirrors best. Needs no labels, so the same code
runs on training images and on a new X-ray. Evidence: docs/decisions.md, item 19.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

SIDE = 256
ROWS = (0.08, 0.50)  # share of the height: below this the heart and liver break the symmetry
MAX_SHIFT = 0.12  # share of the width, either way
TRUSTED_SHIFT = 0.115  # a best line at the edge of the search is a failed search


def midline_share(image: Image.Image) -> float:
    """Patient midline as a share of the image width. 0.5 is the picture's centre."""
    small = np.asarray(
        image.convert("L").resize((SIDE, SIDE), Image.Resampling.BOX), dtype=np.float32
    )
    rows = small[int(ROWS[0] * SIDE) : int(ROWS[1] * SIDE)]
    rows = rows[: len(rows) // 4 * 4].reshape(-1, 4, SIDE).mean(axis=1)
    if rows.std() < 1e-3:
        return 0.5
    best_score, best_axis = -np.inf, SIDE
    # ``axis`` is twice the column, so the line may fall between two columns. Centre first,
    # which settles ties in its favour.
    reach = int(2 * MAX_SHIFT * SIDE)
    for axis in sorted(range(SIDE - reach, SIDE + reach + 1), key=lambda a: abs(a - SIDE)):
        half = min(axis, 2 * SIDE - axis) // 2
        start = (axis - 2 * half) // 2
        part = rows[:, start : start + 2 * half]
        part = part - part.mean()
        score = float((part * part[:, ::-1]).mean() / (part.var() + 1e-9))
        if score > best_score:
            best_score, best_axis = score, axis
    share = best_axis / 2 / SIDE
    return share if abs(share - 0.5) <= TRUSTED_SHIFT else 0.5


def midline_of_file(path: Path) -> float:
    with Image.open(path) as image:
        return midline_share(image)
