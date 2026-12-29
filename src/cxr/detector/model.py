"""MM Grounding DINO: a picture and phrases in, a box and a score for each phrase out."""

from __future__ import annotations

import functools
from collections.abc import Sequence

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from torch import nn
from torch.utils.checkpoint import checkpoint
from transformers import AutoTokenizer, MMGroundingDinoForObjectDetection
from transformers.loss.loss_grounding_dino import GroundingDinoImageLoss

from cxr.detector.data import Sample
from cxr.detector.phrases import encode
from cxr.geometry import Box
from cxr.labels import FINDINGS

CHECKPOINT = "openmmlab-community/mm_grounding_dino_tiny_o365v1_goldg_v3det"
# How the pictures were normalised when the model was first trained.
MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)


def _phrase_of_each_match(self, outputs, targets, indices) -> torch.Tensor:
    """Replaces a faulty method of transformers 5.27: with more than two pictures that are asked
    for different things, it took the phrases of the wrong picture."""
    wanted = torch.zeros_like(outputs["logits"], dtype=torch.long)
    maps = outputs["label_maps"]
    for i, (target, (query, box)) in enumerate(zip(targets, indices, strict=True)):
        wanted[i, query] = maps[i][target["class_labels"][box]].long()
    return wanted


GroundingDinoImageLoss._get_target_classes_one_hot = _phrase_of_each_match

# transformers looks for compiled add-ons on huggingface.co by default, when a model is loaded and
# at every change between training and answering. The app must not use the internet at all.
_QUIET = {"use_kernels": False}


def prepare_model(model: nn.Module, tokenizer) -> nn.Module:
    """The text part stays as it is: 14 fixed names are too little to train it on."""
    model.tokenizer = tokenizer
    model.model.text_backbone.requires_grad_(False)
    return model


def build() -> nn.Module:
    # auxiliary_loss: every decoder layer learns, as in the original training
    model = MMGroundingDinoForObjectDetection.from_pretrained(
        CHECKPOINT, auxiliary_loss=True, token=False, **_QUIET
    )
    return prepare_model(model, AutoTokenizer.from_pretrained(CHECKPOINT, token=False))


def load_folder(folder) -> nn.Module:
    """A released model, from disk only."""
    model = MMGroundingDinoForObjectDetection.from_pretrained(
        folder, local_files_only=True, **_QUIET
    )
    return prepare_model(model, AutoTokenizer.from_pretrained(folder, local_files_only=True))


def recompute(model: nn.Module) -> None:
    """Calculates layers again in the backward pass instead of storing them. Slower, but
    training then fits on a 6 GB card."""
    for part in model.modules():
        if type(part).__name__ in {
            "SwinLayer",
            "MMGroundingDinoEncoderLayer",
            "MMGroundingDinoDecoderLayer",
        }:
            part.forward = functools.partial(checkpoint, part.forward, use_reentrant=False)


def train_mode(model: nn.Module) -> None:
    model.train()
    model.model.text_backbone.eval()


def inputs(model: nn.Module, batch: Sequence[Sample], device: torch.device) -> tuple[dict, list]:
    pixels = torch.from_numpy(np.stack([s.pixels for s in batch])).to(device)[:, None]
    mean, std = (torch.tensor(v, device=device)[None, :, None, None] for v in (MEAN, STD))
    coded = [encode(model.tokenizer, s.phrases) for s in batch]
    longest = max(len(ids) for ids, _ in coded)
    ids = torch.zeros(len(batch), longest, dtype=torch.long)
    mask = torch.zeros_like(ids)
    for row, (tokens, _) in enumerate(coded):
        ids[row, : len(tokens)] = torch.tensor(tokens)
        mask[row, : len(tokens)] = 1
    values = {
        "pixel_values": (pixels.float() / 255 - mean) / std,
        "input_ids": ids.to(device),
        "attention_mask": mask.to(device),
        "token_type_ids": torch.zeros_like(ids).to(device),
    }
    return values, [spans for _, spans in coded]


def loss_of(
    model: nn.Module, batch: Sequence[Sample], device: torch.device, rounded: bool = False
) -> torch.Tensor:
    """``rounded``: bfloat16. A little faster and smaller, but a less exact direction to learn in
    (docs/grounding.md)."""
    targets = [
        {
            "class_labels": torch.from_numpy(s.labels).to(device),
            "boxes": torch.from_numpy(s.boxes).to(device),
        }
        for s in batch
    ]
    values, _ = inputs(model, batch, device)
    with torch.autocast(device.type, torch.bfloat16, enabled=rounded and device.type == "cuda"):
        return model(**values, labels=targets).loss


@torch.no_grad()
def locate(
    model: nn.Module,
    batch: Sequence[Sample],
    device: torch.device,
    min_score: float = 0.01,
    keep: int = 100,
) -> list[list[tuple[int, float, Box]]]:
    """Per image ``(number of the phrase, score, xyxy in original pixels)``, best first.
    For pictures without variation."""
    model.eval()
    side = batch[0].pixels.shape[0]
    values, spans = inputs(model, batch, device)
    with torch.autocast(device.type, torch.bfloat16, enabled=device.type == "cuda"):
        out = model(**values)
    words = out.logits.float().sigmoid().cpu().numpy()
    centred = out.pred_boxes.float().cpu().numpy() * side
    result = []
    for sample, word, box, where in zip(batch, words, centred, spans, strict=True):
        score = np.stack([word[:, s].mean(axis=1) for s in where], axis=1)
        flat = score.ravel()
        best = np.argsort(-flat, kind="stable")[:keep]
        best = best[flat[best] >= min_score]
        item = sample.item
        scale = side / max(item.width, item.height)
        found = []
        for k in best:
            query, number = divmod(int(k), score.shape[1])
            cx, cy, w, h = box[query]
            xyxy = np.array([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]) / scale
            x0, x1 = xyxy[[0, 2]].clip(0, item.width)
            y0, y1 = xyxy[[1, 3]].clip(0, item.height)
            if x1 > x0 and y1 > y0:
                place = (float(x0), float(y0), float(x1), float(y1))
                found.append((number, float(flat[k]), place))
        result.append(found)
    return result


def predict(
    model: nn.Module, batch: Sequence[Sample], device: torch.device
) -> list[list[tuple[str, float, Box]]]:
    """The same with the names of the findings, for samples that ask for all of them."""
    return [[(FINDINGS[k], s, b) for k, s, b in one] for one in locate(model, batch, device)]
