"""One picture through the released classifier, prepared exactly as in training."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from PIL import Image
from transformers.utils.logging import disable_progress_bar

from cxr.classifier.encoders import ENCODERS, Encoder, features
from cxr.classifier.trained import Head, load, scaled
from cxr.data.dicom import LONGEST, resize_longest
from cxr.labels import FINDINGS

GPU_BYTES = 2**30  # with less room it runs on the processor. Measured: 0.2 GiB


@dataclass
class Loaded:
    encoder: Encoder
    heads: list[tuple[Head, torch.Tensor, torch.Tensor]]

    def to_processor(self) -> None:
        self.encoder.model.to("cpu", torch.float32)
        self.heads = [(h.to("cpu"), mean.cpu(), sd.cpu()) for h, mean, sd in self.heads]


def load_release(data: Path, release: dict) -> Loaded:
    disable_progress_bar()  # it would fill the service's log
    gpu = torch.cuda.is_available() and torch.cuda.mem_get_info()[0] >= GPU_BYTES
    device = "cuda" if gpu else "cpu"
    encoder = ENCODERS[release["encoder"]](data, device)
    return Loaded(encoder, load(data / "classifier" / release["heads"], device))


@torch.inference_mode()
def raw_scores(loaded: Loaded, pixels: np.ndarray) -> np.ndarray:
    """The heads' mean answer per finding, on the same picture that training got as a PNG."""
    picture = Image.fromarray(resize_longest(pixels, LONGEST))
    x = features(loaded.encoder, loaded.encoder.prepare(picture)[None])
    votes = [head(scaled(x.to(mean.device), mean, sd)) for head, mean, sd in loaded.heads]
    return torch.stack(votes).mean(0)[0].cpu().numpy()


def calibrated(raw: float, line: tuple[float, float]) -> float:
    return 1 / (1 + math.exp(-min(50.0, max(-50.0, line[0] * raw + line[1]))))


def scores(loaded: Loaded, pixels: np.ndarray, release: dict) -> dict[str, float]:
    raw = raw_scores(loaded, pixels)
    return {f: calibrated(float(raw[k]), release["lines"][f]) for k, f in enumerate(FINDINGS)}
