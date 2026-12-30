"""MedGemma inside the service. PyTorch is only imported when it is needed."""

from __future__ import annotations

import threading
from collections.abc import Callable, Collection, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from cxr import releases
from cxr.api.study import Study
from cxr.contracts import DetectorOutput, Finding, VlmAnswer

NEEDED_GPU_BYTES = 7 * 2**29  # 3.5 GiB. Measured: 3.3 GiB at the highest point


class NoRoom(Exception):
    """Other programs use too much of the graphics card. On the processor it would take minutes."""


class Interrupted(Exception):
    """Something more urgent needs the graphics card."""


@dataclass(frozen=True)
class Answerer:
    version: str
    # The text of one attempt at an answer. Called again with 1 when attempt 0 was invalid. The
    # fifth argument is what the boxes decided: then the text is contract B with a reason. With
    # None the model answers freely, in plain sentences, and perhaps ``about`` some boxes. The last
    # argument is what the classifier suspects.
    generate: Callable[..., str]
    prepare: Callable[[], None] = lambda: None  # load it before the first question comes
    # The text of one attempt to describe the photo. The last argument says when to give up.
    describe: Callable[..., str] | None = None


def graphics_card() -> str:
    import torch

    if not torch.cuda.is_available() or torch.cuda.mem_get_info()[0] < NEEDED_GPU_BYTES:
        raise NoRoom
    return "cuda"


@contextmanager
def _full_means_no_room() -> Iterator[None]:
    import pandas  # noqa: F401  (must be imported before torch on Windows)
    import torch

    try:
        yield
    except torch.OutOfMemoryError:
        torch.cuda.empty_cache()
        raise NoRoom from None


def load_answerer(folder: Path) -> Answerer | None:
    """``None`` while no version is stored. Written by ``cxr.vlm.release``."""
    release = releases.current(folder)
    if release is None:
        return None
    loaded: list = []
    loading = threading.Lock()  # a question can come while it is being prepared

    def ready():
        from cxr.vlm.infer import load

        with loading:
            if not loaded:
                adapter = release["adapter"] and folder / release["adapter"]
                loaded.append(load(folder / release["model"], adapter, graphics_card()))
            return loaded[0]

    def prepare() -> None:
        with _full_means_no_room():
            ready()

    def generate(
        study: Study,
        found: DetectorOutput,
        question: str,
        attempt: int,
        decided: VlmAnswer | None = None,
        about: Sequence[Finding] = (),
        suspected: Collection[str] = (),
    ) -> str:
        with _full_means_no_room():
            from cxr.vlm.infer import answer, talk

            if decided is None:
                return talk(ready(), study.pixels, question, found, attempt, about, suspected)
            return answer(ready(), study.pixels, question, found, attempt, decided)

    def describe(
        study: Study,
        found: DetectorOutput,
        suspected: Collection[str],
        attempt: int,
        give_up: Callable[[], bool],
    ) -> str:
        with _full_means_no_room():
            from cxr.vlm.infer import describe

            text = describe(ready(), study.pixels, found, suspected, attempt, give_up)
        if give_up():
            raise Interrupted
        return text

    return Answerer(release["version"], generate, prepare, describe)
