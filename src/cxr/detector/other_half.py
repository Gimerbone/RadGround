"""How often a trained half finds each finding, on the pictures that only the other half saw.

    uv run --group train python -m cxr.detector.other_half rtdetr-fold0 rtdetr-fold1

These are about ten times as many pictures as ``vqa_val``, and they chose nothing: no epoch, no
threshold. ``cxr.detector.release`` stores the counts with a version, because the app tells the
doctor what a missing box is worth. In the app both halves work together and find slightly more.

The boxes are kept next to each half. Making them takes about 12 minutes per half on the laptop.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Sequence
from pathlib import Path

import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch

from cxr.data.annotations import truth_from_json
from cxr.detector import kinds
from cxr.detector.data import MIN_READERS, load_items
from cxr.detector.release import as_images, run
from cxr.detector.scores import cross_calibrated, hit_counts
from cxr.eval.metrics import DetectionImage
from cxr.gates import ROOT, require

KEPT = "other_half_boxes.json"


def unseen_by(data: Path, fold: Path) -> list[str]:
    """The pictures of the other half. Only the folder's name says which one a model saw."""
    if not (number := re.search(r"fold([01])$", fold.name)):
        raise SystemExit(f"{fold.name}: the name does not say which half it trained on")
    halves = {n: json.loads((data / f"splits/det_fold_{n}.json").read_text()) for n in (0, 1)}
    if set(halves[0]) & set(halves[1]):
        raise SystemExit("the two halves share pictures")
    return halves[1 - int(number[1])]


def boxes(data: Path, fold: Path) -> None:
    ids, kept, best = unseen_by(data, fold), fold / KEPT, fold / "best.pt"
    if kept.exists() and kept.stat().st_mtime > best.stat().st_mtime:
        if json.loads(kept.read_text())["images"] == ids:
            return
    model = kinds.trained(fold).to("cuda")
    side = kinds.settings_of(fold)["side"]
    found = run(model, load_items(data, ids), side, torch.device("cuda"))
    kept.write_text(json.dumps({"images": ids, "found": found}))


def images_of(data: Path, fold: Path) -> tuple[list[str], list[DetectionImage]]:
    """Its boxes on the other half. Each picture's scores are calibrated without itself."""
    kept = json.loads((fold / KEPT).read_text())
    found = [[(name, score, tuple(box)) for name, score, box in one] for one in kept["found"]]
    return kept["images"], cross_calibrated(as_images(load_items(data, kept["images"]), [found]))


def hits(data: Path, folds: Sequence[Path], threshold: float) -> dict[str, list[int]] | None:
    """Counts of all halves together, or ``None`` if the boxes of one are missing or too old."""
    for fold in folds:
        kept, best = fold / KEPT, fold / "best.pt"
        if not kept.exists() or kept.stat().st_mtime < best.stat().st_mtime:
            return None
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    total: dict[str, list[int]] = {}
    for fold in folds:
        ids, images = images_of(data, fold)
        present = [truth[i].present(MIN_READERS) for i in ids]
        for label, (found, there) in hit_counts(images, present, threshold).items():
            before = total.get(label, [0, 0])
            total[label] = [before[0] + found, before[1] + there]
    return total


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folds", nargs="+", help="folders under data/detector with a best.pt")
    p.add_argument("--threshold", type=float, default=0.19)
    a = p.parse_args()
    require("dua_signed")
    data = ROOT / "data"
    folds = [data / "detector" / fold for fold in a.folds]
    for fold in folds:
        boxes(data, fold)
    for label, (found, there) in hits(data, folds, a.threshold).items():
        print(f"{label:20} {found:5} of {there:5}  {found / max(1, there):.2f}")


if __name__ == "__main__":
    main()
