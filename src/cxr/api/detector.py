"""The model that finds the boxes, inside the service. PyTorch is only imported when needed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from cxr import releases
from cxr.api.study import Study
from cxr.contracts import DetectorOutput, build_detector_output
from cxr.decision import Hits

BLACK = np.zeros((64, 64), np.uint8)  # the first picture is slower, so it is not a real one


@dataclass(frozen=True)
class Detector:
    version: str
    detect: Callable[[Study], DetectorOutput]  # calibrated, and cut at the threshold
    make_room: Callable[[], None] = lambda: None  # leave the graphics card to another model
    prepare: Callable[[], None] = lambda: None  # load it before the first picture comes
    hits: Hits = field(default_factory=dict)  # how often it finds each finding


def load_detector(folder: Path) -> Detector | None:
    """``None`` while no version is stored. Written by ``cxr.detector.release``."""
    release = releases.current(folder)
    if release is None:
        return None
    models: list = []

    def found_in(pixels: np.ndarray) -> list:
        from cxr.detector.infer import find, load

        if not models:
            models.extend(load([folder / m for m in release["members"]]))
        return find(models, pixels, release)

    def detect(study: Study) -> DetectorOutput:
        found = found_in(study.pixels)
        return build_detector_output(
            study.study_id, study.width, study.height, found, study.midline_px
        )

    def make_room() -> None:
        if models and next(models[0].parameters()).is_cuda:
            import torch

            for model in models:
                model.to("cpu")
            torch.cuda.empty_cache()

    return Detector(
        release["version"],
        detect,
        make_room,
        lambda: found_in(BLACK) and None,
        release.get("hits") or {},
    )
