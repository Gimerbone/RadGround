"""RT-DETRv2: a picture in, boxes for the 14 fixed findings out. It reads no text.

The same functions as ``cxr.detector.model``, so both models train and score with the same code.
"""

from __future__ import annotations

import functools
from collections.abc import Sequence

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from torch import nn
from torch.utils.checkpoint import checkpoint
from transformers import RTDetrV2ForObjectDetection

from cxr.detector.data import Sample, in_original_pixels
from cxr.geometry import Box
from cxr.labels import FINDINGS

CHECKPOINT = "PekingU/rtdetr_v2_r50vd"
_QUIET = {"use_kernels": False}  # no compiled add-ons from the internet, see model.py


def build() -> nn.Module:
    names = dict(enumerate(FINDINGS))
    return RTDetrV2ForObjectDetection.from_pretrained(
        CHECKPOINT,
        id2label=names,
        label2id={v: k for k, v in names.items()},
        ignore_mismatched_sizes=True,
        token=False,
        **_QUIET,
    )


def load_folder(folder) -> nn.Module:
    """A released model, from disk only."""
    return RTDetrV2ForObjectDetection.from_pretrained(folder, local_files_only=True, **_QUIET)


def recompute(model: nn.Module) -> None:
    """Calculates layers again in the backward pass instead of storing them: less memory."""
    for part in model.modules():
        if type(part).__name__ == "RTDetrResNetStage":
            part.forward = functools.partial(checkpoint, part.forward, use_reentrant=False)


def train_mode(model: nn.Module) -> None:
    """Training mode with batch norm frozen: 2 images are too few to estimate statistics."""
    model.train()
    for module in model.modules():
        if isinstance(module, nn.BatchNorm2d):
            module.eval()


def inputs(batch: Sequence[Sample], device: torch.device) -> torch.Tensor:
    stacked = torch.from_numpy(np.stack([s.pixels for s in batch])).to(device)
    return stacked[:, None].float().div(255).expand(-1, 3, -1, -1)


def loss_of(
    model: nn.Module, batch: Sequence[Sample], device: torch.device, rounded: bool = False
) -> torch.Tensor:
    """For samples that ask for all findings in the usual order. ``rounded``: bfloat16."""
    targets = [
        {
            "class_labels": torch.from_numpy(s.labels).to(device),
            "boxes": torch.from_numpy(s.boxes).to(device),
        }
        for s in batch
    ]
    with torch.autocast(device.type, torch.bfloat16, enabled=rounded and device.type == "cuda"):
        return model(pixel_values=inputs(batch, device), labels=targets).loss


@torch.no_grad()
def predict(
    model: nn.Module,
    batch: Sequence[Sample],
    device: torch.device,
    min_score: float = 0.01,
    keep: int = 100,
) -> list[list[tuple[str, float, Box]]]:
    """Per image ``(finding, score, xyxy in original pixels)``, best first."""
    model.eval()
    with torch.autocast(device.type, torch.bfloat16, enabled=device.type == "cuda"):
        out = model(pixel_values=inputs(batch, device))
    scores = out.logits.float().sigmoid().cpu().numpy()
    boxes = out.pred_boxes.float().cpu().numpy()
    return [
        [
            (FINDINGS[k], s, b)
            for k, s, b in in_original_pixels(
                sample.item, score, box, sample.pixels.shape[0], min_score, keep
            )
        ]
        for sample, score, box in zip(batch, scores, boxes, strict=True)
    ]
