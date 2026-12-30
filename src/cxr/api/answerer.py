"""MedGemma inside the service. PyTorch is only imported when the first question comes."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cxr import releases
from cxr.api.study import Study
from cxr.contracts import DetectorOutput, VlmAnswer

NEEDED_GPU_BYTES = 7 * 2**29  # 3.5 GiB. Measured: 3.3 GiB at the highest point


class NoRoom(Exception):
    """Other programs use too much of the graphics card. On the processor it would take minutes."""


@dataclass(frozen=True)
class Answerer:
    version: str
    # The text of one attempt at an answer. Called again with 1 when attempt 0 was invalid. The
    # last argument is what the boxes decided, or None when the model has to answer by itself.
    generate: Callable[[Study, DetectorOutput, str, int, VlmAnswer | None], str]


def graphics_card() -> str:
    import torch

    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0] < NEEDED_GPU_BYTES:
        raise NoRoom
    return "cuda"


def load_answerer(folder: Path) -> Answerer | None:
    """``None`` while no version is stored. Written by ``cxr.vlm.release``."""
    release = releases.current(folder)
    if release is None:
        return None
    loaded: list = []

    def generate(
        study: Study,
        found: DetectorOutput,
        question: str,
        attempt: int,
        decided: VlmAnswer | None = None,
    ) -> str:
        import pandas  # noqa: F401  (must be imported before torch on Windows)
        import torch

        from cxr.vlm.infer import answer, load

        try:
            if not loaded:
                adapter = release["adapter"] and folder / release["adapter"]
                loaded.append(load(folder / release["model"], adapter, graphics_card()))
            return answer(loaded[0], study.pixels, question, found, attempt, decided)
        except torch.OutOfMemoryError:
            torch.cuda.empty_cache()
            raise NoRoom from None

    return Answerer(release["version"], generate)
