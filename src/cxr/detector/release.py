"""Make trained folds available to the desktop app.

    uv run --group train python -m cxr.detector.release fold0 [fold1]
    uv run --group train python -m cxr.detector.release rtdetr-fold0 [rtdetr-fold1]
    uv run --group train python -m cxr.detector.release --untrained

Runs the folds on ``vqa_val``, merges their boxes, calibrates the scores, picks the threshold
and writes ``data/detector/release.json`` with the models next to it. Prints totals only. The
test images are never loaded. Older versions stay on disk, see ``cxr.releases``.

What a missing box is worth (``hits``) comes from ``cxr.detector.other_half`` if that was run for
every fold, else from ``vqa_val``, which has only a few pictures of the rare findings.

``--untrained`` stores the grounding model as published, to try the app with. Its scores are not
calibrated: they mean nothing (docs/grounding.md), and the app says so.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Sequence, Set
from dataclasses import asdict
from pathlib import Path

import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from torch import nn

from cxr import releases
from cxr.data.annotations import truth_from_json
from cxr.detector import kinds
from cxr.detector.data import MIN_READERS, Item, batches, load_items
from cxr.detector.scores import (
    MERGE_IOU,
    Calibration,
    Detection,
    Point,
    calibrate,
    choose,
    cross_calibrated,
    hit_counts,
    merge,
    operating_points,
    reliability,
)
from cxr.eval.metrics import DetectionImage, mean_ap, sensitivity_at_fp
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS


def run(model: nn.Module, items: list[Item], side: int, device: torch.device) -> list:
    found: list[list[Detection]] = []
    predict = kinds.of(model).predict
    for batch in batches(items, range(len(items)), side, 2):
        found += predict(model, batch, device)
    return found


def on_val(folder: Path, items: list[Item], side: int, device: torch.device) -> tuple:
    """The model of a fold and its raw boxes, which are kept next to it: they take minutes."""
    model, best, kept = kinds.trained(folder), folder / "best.pt", folder / "vqa_val_boxes.json"
    ids = [i.image_id for i in items]
    if kept.exists() and kept.stat().st_mtime > best.stat().st_mtime:
        saved = json.loads(kept.read_text())
        if saved["images"] == ids:
            return model, [[(n, s, tuple(b)) for n, s, b in one] for one in saved["found"]]
    found = run(model.to(device), items, side, device)
    kept.write_text(json.dumps({"images": ids, "found": found}))
    return model.cpu(), found


def as_images(items: list[Item], per_model: Sequence[list]) -> list[DetectionImage]:
    images = []
    for item, *found in zip(items, *per_model, strict=True):
        truth = [(FINDINGS[k], b) for k, b in zip(item.labels, item.boxes, strict=True)]
        images.append(DetectionImage(truth, merge(found), item.is_normal))
    return images


def store(folder: Path, name: str, models: dict[str, nn.Module], **more) -> dict:
    version, target = releases.new_version(folder, name)
    for member, model in models.items():
        model.save_pretrained(target / member)
        if hasattr(model, "tokenizer"):
            model.tokenizer.save_pretrained(target / member)
    members = [f"releases/{version}/{member}" for member in models]
    release = {"version": version, "members": members, "merge_iou": MERGE_IOU, **more}
    releases.publish(folder, release)
    return release


def store_untrained(folder: Path, model: nn.Module, side: int = 1024) -> dict:
    """At this threshold about half of the pictures get a box, and none more than a few."""
    return store(
        folder,
        "mm-gdino-t-untrained",
        {"model": model},
        trained=False,
        side=side,
        calibration=asdict(Calibration()),
        threshold=0.3,
        validation=None,
    )


def write(
    folder: Path,
    models: dict[str, nn.Module],
    side: int,
    images: list[DetectionImage],
    present: list[Set[str]],
    name: str,
    max_false: float,
    max_normal: float,
    more_hits: Callable[[float], dict | None] = lambda threshold: None,
) -> tuple[dict, list[Point]]:
    honest = cross_calibrated(images)
    points = operating_points(honest)
    point = choose(points, max_false, max_normal)
    validation = {
        "images": len(images),
        "map50": mean_ap(images, FINDINGS),
        "sensitivity_at_1_fp": sensitivity_at_fp(images, FINDINGS),
        "at_threshold": asdict(point),
        "limits": {"false_per_image": max_false, "normal_with_box": max_normal},
    }
    release = store(
        folder,
        name,
        models,
        trained=True,
        side=side,
        calibration=asdict(calibrate(images)),
        threshold=point.threshold,
        hits=more_hits(point.threshold) or hit_counts(honest, present, point.threshold),
        validation=validation,
    )
    print("score  right  boxes (each image calibrated without itself)")
    for mean, right, count in reliability(honest):
        print(f"{mean:5.2f}  {right:5.2f}  {count}")
    return release, points


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folds", nargs="*", help="folders under data/detector with a best.pt")
    p.add_argument("--untrained", action="store_true", help="the model as published")
    p.add_argument("--max-false", type=float, default=0.5, help="false boxes per image")
    p.add_argument(
        "--max-normal", type=float, default=0.2, help="share of normal images with a box"
    )
    a = p.parse_args()
    if a.untrained == bool(a.folds):
        p.error("give either the folds or --untrained")
    if a.untrained:
        model = kinds.functions("grounding").build()
        print("The app now uses", store_untrained(ROOT / "data/detector", model)["version"])
        return
    require("dua_signed")
    from cxr.detector import other_half  # it uses this file too

    data, device = ROOT / "data", torch.device("cuda")
    items = load_items(data, json.loads((data / "splits/vqa_val.json").read_text()))
    models, per_model, side, used_kinds = {}, [], None, []
    for fold in a.folds:
        used = kinds.settings_of(data / "detector" / fold)
        if side not in (None, used["side"]):
            raise SystemExit("the folds were trained at different sizes")
        side = used["side"]
        used_kinds.append(used["kind"])
        models[fold], found = on_val(data / "detector" / fold, items, side, device)
        per_model.append(found)
    images = as_images(items, per_model)
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    present = [truth[i.image_id].present(MIN_READERS) for i in items]
    name = kinds.version_name(dict(zip(a.folds, used_kinds, strict=True)))
    folder = data / "detector"
    folds = [folder / fold for fold in a.folds]
    release, points = write(
        folder,
        models,
        side,
        images,
        present,
        name,
        a.max_false,
        a.max_normal,
        more_hits=lambda threshold: other_half.hits(data, folds, threshold),
    )
    print("threshold  sensitivity  precision  false/image  normal with box")
    for q in points[::5]:
        print(
            f"{q.threshold:9.2f}  {q.sensitivity:11.3f}  {q.precision:9.3f}  "
            f"{q.false_per_image:11.2f}  {q.normal_with_box:15.3f}"
        )
    print(
        json.dumps(
            {k: release[k] for k in ("version", "threshold", "hits", "validation")}, indent=1
        )
    )


if __name__ == "__main__":
    main()
