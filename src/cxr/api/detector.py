"""The trained detector inside the service. PyTorch is only imported when a picture needs it."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cxr.api.study import Study
from cxr.contracts import DetectorOutput, build_detector_output

FREE_GPU_BYTES = 2 * 2**30  # with less, for example during training, use the processor


@dataclass(frozen=True)
class Detector:
    version: str
    detect: Callable[[Study], DetectorOutput]  # calibrated, and cut at the threshold


def load_detector(folder: Path) -> Detector | None:
    """``None`` while no detector is released. Written by ``cxr.detector.release``."""
    file = folder / "release.json"
    if not file.exists():
        return None
    release = json.loads(file.read_text(encoding="utf-8"))
    models: list = []

    def detect(study: Study) -> DetectorOutput:
        from cxr.detector.infer import find, load

        if not models:
            loaded = load([folder / m for m in release["members"]], FREE_GPU_BYTES)
            models.extend(loaded)
        found = find(models, study.pixels, release)
        return build_detector_output(
            study.study_id, study.width, study.height, found, study.midline_px
        )

    return Detector(release["version"], detect)
