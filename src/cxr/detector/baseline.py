"""What the grounding model can do before any training, on ``vqa_val`` only.

    uv run --group train python -m cxr.detector.baseline

Uses the same measures as the trained folds. The blind guess never looks at the picture: for each
finding it always draws the one box that fits the training pictures best. A model has to beat it.
Writes ``data/detector/baseline/report.json``. Prints totals only.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch

from cxr.detector.asked import best_boxes, questions, summarise
from cxr.detector.data import Item, load_items
from cxr.detector.model import build
from cxr.detector.train import Settings, evaluate, scores_of
from cxr.eval.metrics import DetectionImage
from cxr.gates import ROOT, require
from cxr.geometry import iou_matrix
from cxr.labels import FINDINGS


def shares(item: Item) -> np.ndarray:
    """Boxes as shares of the picture's width and height."""
    size = [item.width, item.height, item.width, item.height]
    return np.array(item.boxes, np.float64).reshape(-1, 4) / size


def usual_places(train: Sequence[Item], tries: int = 300) -> dict[int, tuple[float, np.ndarray]]:
    """For each finding how often it occurs, and the training box that is right most often."""
    rng = np.random.default_rng(0)
    result = {}
    for finding in range(len(FINDINGS)):
        found = [shares(i)[[k == finding for k in i.labels]] for i in train if finding in i.labels]
        if not found:
            continue
        every = np.concatenate(found)
        tried = every[rng.permutation(len(every))[:tries]]
        right = np.mean([(iou_matrix(tried, boxes) >= 0.5).any(axis=1) for boxes in found], axis=0)
        result[finding] = (len(found) / len(train), tried[int(right.argmax())])
    return result


def blind(train: Sequence[Item], val: Sequence[Item], asked: Sequence) -> dict:
    places = usual_places(train)

    def box(item: Item, finding: int) -> tuple[float, ...]:
        size = [item.width, item.height, item.width, item.height]
        return tuple(float(v) for v in places[finding][1] * size)

    images = [
        DetectionImage(
            [(FINDINGS[k], b) for k, b in zip(i.labels, i.boxes, strict=True)],
            [(FINDINGS[k], often, box(i, k)) for k, (often, _) in places.items()],
            i.is_normal,
        )
        for i in val
    ]
    answers = [(places[k][0], box(val[n], k)) if k in places else (0.0, None) for n, k, *_ in asked]
    return scores_of(images) | {"asked": summarise(val, asked, answers)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sides", type=int, nargs="+", default=[800, 1024])
    p.add_argument("--limit", type=int, help="trial run: only this many validation images")
    a = p.parse_args()
    require("dua_signed")
    data, device = ROOT / "data", torch.device("cuda")

    def split(name: str) -> list[str]:
        return json.loads((data / f"splits/{name}.json").read_text())

    val = load_items(data, split("vqa_val")[: a.limit])
    train = load_items(data, split("det_fold_0") + split("det_fold_1"))
    asked = questions(val)
    folder = data / "detector/baseline"
    folder.mkdir(parents=True, exist_ok=True)
    report = {"images": len(val), "questions": len(asked), "blind": blind(train, val, asked)}

    def show(name: str) -> None:
        (folder / "report.json").write_text(json.dumps(report, indent=1))
        print(name, json.dumps(report[name]), flush=True)

    show("blind")
    free, total = torch.cuda.mem_get_info()
    # Fail instead of spilling into slow system memory.
    torch.cuda.set_per_process_memory_fraction(min(1.0, (free - 200 * 2**20) / total))
    model = build().to(device)
    for side in a.sides:
        name = f"untrained_{side}"
        report[name] = evaluate(model, val, Settings(side=side, batch=1), device)
        show(name)
        report[name]["asked"] = summarise(
            val, asked, best_boxes(model, val, asked, side, device, 1)
        )
        show(name)


if __name__ == "__main__":
    main()
