"""The second opinion on the whole picture, inside the service. PyTorch is only imported when
needed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from cxr import releases
from cxr.api.detector import BLACK
from cxr.api.study import Study
from cxr.contracts import Classification, DetectorOutput, build_classification


@dataclass(frozen=True)
class Classifier:
    version: str
    classify: Callable[[Study, DetectorOutput], Classification]  # the boxes on the screen
    make_room: Callable[[], None] = lambda: None  # leave the graphics card to another model
    prepare: Callable[[], None] = lambda: None  # load it before the first picture comes


def load_classifier(folder: Path) -> Classifier | None:
    """``None`` while no version is stored. Written by ``cxr.classifier.release``."""
    release = releases.current(folder)
    if release is None:
        return None
    loaded: list = []

    def scores_of(pixels: np.ndarray) -> dict[str, float]:
        from cxr.classifier.infer import load_release, scores

        if not loaded:
            loaded.append(load_release(folder.parent, release))
        return scores(loaded[0], pixels, release)

    def classify(study: Study, found: DetectorOutput) -> Classification:
        own = scores_of(study.pixels)
        return build_classification(
            release["version"], own, release["limits"], release["tested"], found
        )

    def make_room() -> None:
        if loaded and next(loaded[0].encoder.model.parameters()).is_cuda:
            import torch

            loaded[0].to_processor()
            torch.cuda.empty_cache()

    return Classifier(release["version"], classify, make_room, lambda: scores_of(BLACK) and None)
