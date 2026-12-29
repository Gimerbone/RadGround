"""Why does a trained fold score as it does? Totals only.

    uv run --group train python -m cxr.detector.diagnose fold0 [--images 300]

Compares pictures the fold was trained on with ``vqa_val`` pictures it never saw. Good on the first
and poor on the second means too little data. Poor on both means too little training, or that the
findings themselves are hard. Writes ``data/detector/<fold>/diagnosis.json``.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Sequence

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch

from cxr.detector.data import load_items
from cxr.detector.model import build
from cxr.detector.release import as_images, run
from cxr.eval.metrics import DetectionImage, average_precision, mean_ap, sensitivity_at_fp
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS

ANY = "any finding"


def one_name(images: Sequence[DetectionImage]) -> list[DetectionImage]:
    """The same boxes without their finding: is the place right, whatever the name?"""
    return [
        DetectionImage(
            [(ANY, b) for _, b in i.truth], [(ANY, s, b) for _, s, b in i.predicted], i.is_normal
        )
        for i in images
    ]


def present_auc(images: Sequence[DetectionImage], label: str) -> float:
    """Does the best score of a finding separate pictures with it from pictures without it?"""
    best = np.array([max((s for x, s, _ in i.predicted if x == label), default=0) for i in images])
    there = np.array([any(x == label for x, _ in i.truth) for i in images])
    if there.all() or not there.any():
        return float("nan")
    yes, no = best[there][:, None], best[~there][None, :]
    return float((yes > no).mean() + (yes == no).mean() / 2)


def summary(images: Sequence[DetectionImage]) -> dict:
    return {
        "images": len(images),
        "map": {
            str(iou): round(mean_ap(images, FINDINGS, iou), 4) for iou in (0.1, 0.25, 0.4, 0.5)
        },
        "ap50_any_name": round(average_precision(one_name(images), ANY), 4),
        "sensitivity_at_1_fp": round(sensitivity_at_fp(images, FINDINGS), 4),
        "findings": {
            f: {
                "boxes": sum(x == f for i in images for x, _ in i.truth),
                "ap50": round(average_precision(images, f), 3),
                "ap25": round(average_precision(images, f, 0.25), 3),
                "present_auc": round(present_auc(images, f), 3),
            }
            for f in FINDINGS
        },
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fold", choices=("fold0", "fold1"))
    p.add_argument("--images", type=int, default=300)
    a = p.parse_args()
    require("dua_signed")
    folder, splits = ROOT / "data/detector" / a.fold, ROOT / "data/splits"
    side = json.loads((folder / "history.json").read_text())["settings"]["side"]
    model = build()
    model.load_state_dict(torch.load(folder / "best.pt", map_location="cpu", weights_only=True))
    model.to("cuda")
    report = {}
    for name, split in (("seen", f"det_fold_{a.fold[-1]}"), ("unseen", "vqa_val")):
        ids = sorted(json.loads((splits / f"{split}.json").read_text()))
        chosen = random.Random(0).sample(ids, min(a.images, len(ids)))
        items = load_items(ROOT / "data", chosen)
        report[name] = summary(as_images(items, [run(model, items, side, torch.device("cuda"))]))
        (folder / "diagnosis.json").write_text(json.dumps(report, indent=1))
        print(name, {k: v for k, v in report[name].items() if k != "findings"}, flush=True)
    print(f"{'':22}   seen: boxes ap50 ap25  auc   unseen: boxes ap50 ap25  auc")
    for f in FINDINGS:
        rows = (report[n]["findings"][f] for n in ("seen", "unseen"))
        text = [
            f"{r['boxes']:6} {r['ap50']:5.2f} {r['ap25']:5.2f} {r['present_auc']:5.2f}"
            for r in rows
        ]
        print(f"{f:22} {'      '.join(text)}")


if __name__ == "__main__":
    main()
