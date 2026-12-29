"""One picture through the released model or models, prepared exactly as in training."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from PIL import Image
from torch import nn
from transformers.utils.logging import disable_progress_bar

from cxr.data.dicom import LONGEST, resize_longest
from cxr.detector import kinds
from cxr.detector.data import Item, Sample, place
from cxr.detector.phrases import ALL
from cxr.detector.scores import Calibration, Detection, merge


def load(members: Sequence[Path]) -> list[nn.Module]:
    """On the graphics card if there is room, for example not during training."""
    disable_progress_bar()  # it would fill the service's log
    needed = max(kinds.GPU_BYTES[kinds.of_folder(m)] for m in members)
    gpu = torch.cuda.is_available() and torch.cuda.mem_get_info()[0] >= needed
    device = torch.device("cuda" if gpu else "cpu")
    return [kinds.load_folder(m).to(device).eval() for m in members]


def prepared(pixels: np.ndarray, side: int) -> np.ndarray:
    """The same picture that training gets from the stored PNG."""
    height, width = pixels.shape
    small = Image.fromarray(resize_longest(pixels, LONGEST))
    return place(small, width, side / max(width, height), 0, 0, side)


def find(models: Sequence[nn.Module], original: np.ndarray, release: dict) -> list[Detection]:
    """Calibrated detections at or above the threshold, in pixels of ``original``."""
    height, width = original.shape
    pixels = prepared(original, release["side"])
    item = Item("", Path(), width, height, (), (), False)
    sample = Sample(item, pixels, ALL, None, None)
    found = [kinds.of(m).predict(m, [sample], next(m.parameters()).device)[0] for m in models]
    calibrated = Calibration(**release["calibration"]).apply(merge(found, release["merge_iou"]))
    return [d for d in calibrated if d[1] >= release["threshold"]]
