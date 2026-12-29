"""Compare trained models on the same ``vqa_val`` pictures. Prints totals only.

    uv run --group train python -m cxr.detector.compare fold0+fold1 rtdetr-fold0+rtdetr-fold1

``+`` joins folds, as the app does. Differences are against the first one, with a 95% range from
drawing the pictures again. Boxes are kept next to each fold, so only the first run takes minutes.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Sequence

import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch

from cxr.detector import kinds
from cxr.detector.data import load_items
from cxr.detector.release import as_images, on_val
from cxr.eval.metrics import (
    DetectionImage,
    average_precision,
    mean_ap,
    mean_ap_of_draws,
    sensitivity_at_fp,
)
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS


def differences(
    first: Sequence[DetectionImage], other: Sequence[DetectionImage], rounds: int = 200
) -> tuple[float, float]:
    """95% range of the difference in mAP50. Both models get the same drawn pictures."""
    rng = random.Random(0)
    draws = [[rng.randrange(len(first)) for _ in first] for _ in range(rounds)]
    a, b = (mean_ap_of_draws(images, FINDINGS, draws) for images in (first, other))
    found = sorted(y - x for x, y in zip(a, b, strict=True))
    return found[round(0.025 * rounds)], found[round(0.975 * rounds) - 1]


def summary(images: Sequence[DetectionImage]) -> dict:
    return {
        "map50": round(mean_ap(images, FINDINGS), 4),
        "map40": round(mean_ap(images, FINDINGS, 0.4), 4),
        "sensitivity_at_1_fp": round(sensitivity_at_fp(images, FINDINGS), 4),
        "ap50": {f: round(average_precision(images, f), 3) for f in FINDINGS},
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("models", nargs="+", help="folds joined by +")
    a = p.parse_args()
    require("dua_signed")
    data, device = ROOT / "data", torch.device("cuda")
    items = load_items(data, json.loads((data / "splits/vqa_val.json").read_text()))
    boxes: dict[str, list] = {}
    for fold in dict.fromkeys(f for m in a.models for f in m.split("+")):
        folder = data / "detector" / fold
        boxes[fold] = on_val(folder, items, kinds.settings_of(folder)["side"], device)[1]
    sets = {m: as_images(items, [boxes[f] for f in m.split("+")]) for m in a.models}
    report = {m: summary(images) for m, images in sets.items()}
    first = a.models[0]
    for m in a.models[1:]:
        low, high = differences(sets[first], sets[m])
        report[m]["map50_minus_first_95"] = [round(low, 4), round(high, 4)]
    for m, r in report.items():
        print(m, {k: v for k, v in r.items() if k != "ap50"})
    print(f"{'boxes':>27}", *a.models)
    for f in FINDINGS:
        count = sum(label == f for i in sets[first] for label, _ in i.truth)
        print(f"{f:22}{count:5}", *(f"{r['ap50'][f]:6.3f}" for r in report.values()))
    (data / "detector" / "comparison.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
