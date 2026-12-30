"""The model that finds the boxes, inside the service. PyTorch is only imported when needed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from cxr import releases
from cxr.api.study import Study
from cxr.contracts import DetectorOutput, build_detector_output
from cxr.decision import Hits


@dataclass(frozen=True)
class Detector:
    version: str
    detect: Callable[[Study], DetectorOutput]  # calibrated, and cut at the threshold
    make_room: Callable[[], None] = lambda: None  # leave the graphics card to another model
    hits: Hits = field(default_factory=dict)  # how often it finds each finding


def load_detector(folder: Path) -> Detector | None:
    """``None`` while no version is stored. Written by ``cxr.detector.release``."""
    release = releases.current(folder)
    if release is None:
        return None
    models: list = []

    def detect(study: Study) -> DetectorOutput:
        from cxr.detector.infer import find, load

        if not models:
            models.extend(load([folder / m for m in release["members"]]))
        found = find(models, study.pixels, release)
        return build_detector_output(
            study.study_id, study.width, study.height, found, study.midline_px
        )

    def make_room() -> None:
        if models and next(models[0].parameters()).is_cuda:
            import torch

            for model in models:
                model.to("cpu")
            torch.cuda.empty_cache()

    return Detector(release["version"], detect, make_room, release.get("hits") or {})
