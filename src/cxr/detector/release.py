"""Make trained folds available to the desktop app.

    uv run --group train python -m cxr.detector.release fold0 [fold1]

Runs the folds on ``vqa_val``, merges their boxes, calibrates the scores, picks the threshold
and writes ``data/detector/release.json`` with the models next to it. Prints totals only. The
test images are never loaded. Older releases stay on disk.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from pathlib import Path

import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from torch import nn

from cxr.detector.data import Item, batches, load_items
from cxr.detector.model import build, predict
from cxr.detector.scores import (
    MERGE_IOU,
    Detection,
    Point,
    calibrate,
    choose,
    cross_calibrated,
    merge,
    operating_points,
    reliability,
)
from cxr.eval.metrics import DetectionImage, mean_ap, sensitivity_at_fp
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS


def run(model: nn.Module, items: list[Item], side: int, device: torch.device) -> list:
    found: list[list[Detection]] = []
    for batch in batches(items, range(len(items)), side, 2):
        found += predict(model, batch, device)
    return found


def as_images(items: list[Item], per_model: Sequence[list]) -> list[DetectionImage]:
    images = []
    for item, *found in zip(items, *per_model, strict=True):
        truth = [(FINDINGS[k], b) for k, b in zip(item.labels, item.boxes, strict=True)]
        images.append(DetectionImage(truth, merge(found), item.is_normal))
    return images


def write(
    folder: Path,
    models: dict[str, nn.Module],
    side: int,
    images: list[DetectionImage],
    max_false: float,
    max_normal: float,
) -> tuple[dict, list[Point]]:
    honest = cross_calibrated(images)
    points = operating_points(honest)
    point = choose(points, max_false, max_normal)
    name = f"mm-gdino-t-{date.today():%Y%m%d}-{'-'.join(models)}"
    version, number = name, 1
    while (folder / "releases" / version).exists():
        number += 1
        version = f"{name}-{number}"
    for member, model in models.items():
        model.save_pretrained(folder / "releases" / version / member)
        model.tokenizer.save_pretrained(folder / "releases" / version / member)
    release = {
        "version": version,
        "side": side,
        "members": [f"releases/{version}/{member}" for member in models],
        "merge_iou": MERGE_IOU,
        "calibration": asdict(calibrate(images)),
        "threshold": point.threshold,
        "validation": {
            "images": len(images),
            "map50": mean_ap(images, FINDINGS),
            "sensitivity_at_1_fp": sensitivity_at_fp(images, FINDINGS),
            "at_threshold": asdict(point),
            "limits": {"false_per_image": max_false, "normal_with_box": max_normal},
        },
    }
    partial = folder / "release.partial"
    partial.write_text(json.dumps(release, indent=1), encoding="utf-8")
    partial.replace(folder / "release.json")
    print("score  right  boxes (each image calibrated without itself)")
    for mean, right, count in reliability(honest):
        print(f"{mean:5.2f}  {right:5.2f}  {count}")
    return release, points


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folds", nargs="+", help="folders under data/detector with a best.pt")
    p.add_argument("--max-false", type=float, default=0.5, help="false boxes per image")
    p.add_argument(
        "--max-normal", type=float, default=0.2, help="share of normal images with a box"
    )
    a = p.parse_args()
    require("dua_signed")
    data, device = ROOT / "data", torch.device("cuda")
    items = load_items(data, json.loads((data / "splits/vqa_val.json").read_text()))
    models, per_model, side = {}, [], None
    for fold in a.folds:
        used = json.loads((data / "detector" / fold / "history.json").read_text())["settings"]
        if side not in (None, used["side"]):
            raise SystemExit("the folds were trained at different sizes")
        side = used["side"]
        model = build()
        best = data / "detector" / fold / "best.pt"
        model.load_state_dict(torch.load(best, map_location="cpu", weights_only=True))
        per_model.append(run(model.to(device), items, side, device))
        models[fold] = model.cpu()
    images = as_images(items, per_model)
    release, points = write(data / "detector", models, side, images, a.max_false, a.max_normal)
    print("threshold  sensitivity  precision  false/image  normal with box")
    for q in points[::5]:
        print(
            f"{q.threshold:9.2f}  {q.sensitivity:11.3f}  {q.precision:9.3f}  "
            f"{q.false_per_image:11.2f}  {q.normal_with_box:15.3f}"
        )
    print(json.dumps({k: release[k] for k in ("version", "threshold", "validation")}, indent=1))


if __name__ == "__main__":
    main()
