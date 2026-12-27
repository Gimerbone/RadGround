"""RT-DETRv2: building it, one loss call, and boxes back in original pixels."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from torch import nn
from transformers import RTDetrV2ForObjectDetection

from cxr.detector.data import Item
from cxr.geometry import Box
from cxr.labels import FINDINGS

CHECKPOINT = "PekingU/rtdetr_v2_r50vd"


def build() -> nn.Module:
    names = dict(enumerate(FINDINGS))
    return RTDetrV2ForObjectDetection.from_pretrained(
        CHECKPOINT,
        id2label=names,
        label2id={v: k for k, v in names.items()},
        ignore_mismatched_sizes=True,
        token=False,
    )


def train_mode(model: nn.Module) -> None:
    """Training mode with batch norm frozen: 2 images are too few to estimate statistics."""
    model.train()
    for module in model.modules():
        if isinstance(module, nn.BatchNorm2d):
            module.eval()


def to_input(pictures: Sequence[np.ndarray], device: torch.device) -> torch.Tensor:
    stacked = torch.from_numpy(np.stack(pictures)).to(device)
    return stacked[:, None].float().div(255).expand(-1, 3, -1, -1)


def loss_of(model: nn.Module, batch: list, device: torch.device) -> torch.Tensor:
    targets = [
        {
            "class_labels": torch.from_numpy(labels).to(device),
            "boxes": torch.from_numpy(boxes).to(device),
        }
        for _, _, labels, boxes in batch
    ]
    with torch.autocast(device.type, torch.bfloat16, enabled=device.type == "cuda"):
        return model(pixel_values=to_input([b[1] for b in batch], device), labels=targets).loss


@torch.no_grad()
def predict(
    model: nn.Module,
    batch: list[tuple[Item, np.ndarray, np.ndarray, np.ndarray]],
    device: torch.device,
    min_score: float = 0.01,
    keep: int = 100,
) -> list[list[tuple[str, float, Box]]]:
    """Per image ``(label, score, xyxy in original pixels)``. For pictures without variation."""
    model.eval()
    side = batch[0][1].shape[0]
    with torch.autocast(device.type, torch.bfloat16, enabled=device.type == "cuda"):
        out = model(pixel_values=to_input([b[1] for b in batch], device))
    scores = out.logits.float().sigmoid().cpu().numpy()
    centred = out.pred_boxes.float().cpu().numpy() * side
    result = []
    for (item, *_), score, box in zip(batch, scores, centred, strict=True):
        flat = score.ravel()
        best = np.argsort(-flat, kind="stable")[:keep]
        best = best[flat[best] >= min_score]
        scale = side / max(item.width, item.height)
        found = []
        for k in best:
            query, label = divmod(int(k), score.shape[1])
            cx, cy, w, h = box[query]
            xyxy = np.array([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]) / scale
            x0, x1 = xyxy[[0, 2]].clip(0, item.width)
            y0, y1 = xyxy[[1, 3]].clip(0, item.height)
            if x1 > x0 and y1 > y0:
                place = (float(x0), float(y0), float(x1), float(y1))
                found.append((FINDINGS[label], float(flat[k]), place))
        result.append(found)
    return result
