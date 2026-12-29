"""How well a trained fold answers "where is this?", on ``vqa_val`` only.

    uv run --group train python -m cxr.detector.asked fold0

mAP asks for all 14 findings at once. This asks for one at a time, also for findings that are not
there and for a place, and writes ``asked.json`` next to the fold. Prints totals only.

A model that reads no text (RT-DETRv2) answers with its best box of that finding. It cannot be
asked for a place.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from sklearn.metrics import roc_auc_score
from torch import nn

from cxr.detector import kinds
from cxr.detector.data import Item, Sample, batches, prepare
from cxr.detector.phrases import phrase
from cxr.gates import ROOT, require
from cxr.geometry import iou_matrix
from cxr.labels import FINDINGS

OPPOSITE = {"kanan": "kiri", "kiri": "kanan"}


def questions(items: Sequence[Item], seed: int = 0) -> list[tuple[int, int, str | None, bool]]:
    """``(number of the image, finding, side asked for, is it there)``."""
    rng = random.Random(seed)
    out: list[tuple[int, int, str | None, bool]] = []
    for finding in range(len(FINDINGS)):
        there = [n for n, i in enumerate(items) if finding in i.labels]
        free = [n for n, i in enumerate(items) if finding not in {m[0] for m in i.marks}]
        out += [(n, finding, None, True) for n in there]
        out += [(n, finding, None, False) for n in rng.sample(free, min(len(there), len(free)))]
        for n in there:
            sides = {side for label, side, _ in items[n].marks if label == finding}
            if len(sides) == 1 and (side := sides.pop()) in OPPOSITE:
                out += [(n, finding, side, True), (n, finding, OPPOSITE[side], False)]
    return out


def best_boxes(
    model: nn.Module,
    items: Sequence[Item],
    asked: Sequence,
    side: int,
    device: torch.device,
    size: int = 4,
) -> list[tuple[float, tuple | None]]:
    """Score and box of the best answer to every question."""
    from cxr.detector.model import locate

    pictures: dict[int, np.ndarray] = {}
    result: list = [(0.0, None)] * len(asked)
    order = sorted(range(len(asked)), key=lambda q: asked[q][0])
    for start in range(0, len(order), size):
        part = order[start : start + size]
        need = {asked[q][0] for q in part}
        pictures = {n: pictures.get(n, None) for n in need}
        for n in need:
            if pictures[n] is None:
                pictures[n] = prepare(items[n], side)[0]
        batch = []
        for q in part:
            n, finding, where, _ = asked[q]
            batch.append(
                Sample(items[n], pictures[n], (phrase(FINDINGS[finding], where),), None, None)
            )
        # Ten, because a box without any area is left out.
        for q, found in zip(part, locate(model, batch, device, 0.0, 10), strict=True):
            if found:
                result[q] = found[0][1:]
    return result


def best_without_text(
    model: nn.Module, items: Sequence[Item], asked: Sequence, side: int, device: torch.device
) -> list[tuple[float, tuple | None]]:
    """The same for a model with fixed findings: its best box of the finding, however weak."""
    predict, best = kinds.of(model).predict, []
    for batch in batches(items, range(len(items)), side, 2):
        for found in predict(model, batch, device, 0.0, 10**6):
            first: dict[str, tuple] = {}
            for label, score, box in found:
                first.setdefault(label, (score, box))
            best.append(first)
    return [best[n].get(FINDINGS[finding], (0.0, None)) for n, finding, *_ in asked]


def summarise(items: Sequence[Item], asked: Sequence, answers: Sequence) -> dict:
    overlap: list[float] = []
    scores: dict[tuple[int, bool, bool], list[float]] = {}
    for (n, finding, where, there), (score, box) in zip(asked, answers, strict=True):
        scores.setdefault((finding, where is not None, there), []).append(score)
        if there and where is None:
            drawn = zip(items[n].labels, items[n].boxes, strict=True)
            truth = [b for k, b in drawn if k == finding]
            overlap.append(0.0 if box is None else float(iou_matrix([box], truth).max()))

    def told_apart(with_side: bool) -> float | None:
        """0.5 is guessing, 1 is perfect. The mean over the findings."""
        values = []
        for finding in range(len(FINDINGS)):
            yes = scores.get((finding, with_side, True), [])
            no = scores.get((finding, with_side, False), [])
            if yes and no:
                values.append(roc_auc_score([1] * len(yes) + [0] * len(no), yes + no))
        return round(float(np.mean(values)), 4) if values else None

    return {
        "asked_for_a_finding_that_is_there": len(overlap),
        "best_box_right_at_iou_0.5": round(float(np.mean(np.array(overlap) >= 0.5)), 4),
        "mean_iou_of_best_box": round(float(np.mean(overlap)), 4),
        "there_or_not_auc": told_apart(False),
        "right_or_left_auc": told_apart(True),
    }


def main() -> None:
    from cxr.detector.data import load_items

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fold", help="folder under data/detector with a best.pt")
    p.add_argument("--limit", type=int, help="trial run: only this many validation images")
    a = p.parse_args()
    require("dua_signed")
    data, device = ROOT / "data", torch.device("cuda")
    folder: Path = data / "detector" / a.fold
    ids = json.loads((data / "splits/vqa_val.json").read_text())
    items = load_items(data, ids[: a.limit])
    used, model = kinds.settings_of(folder), kinds.trained(folder).to(device)
    asked, answer = questions(items), best_boxes
    if used["kind"] != "grounding":
        asked, answer = [q for q in asked if q[2] is None], best_without_text
    report = summarise(items, asked, answer(model, items, asked, used["side"], device))
    (folder / "asked.json").write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
