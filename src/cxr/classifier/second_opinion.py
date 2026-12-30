"""Does TorchXRayVision notice what the box model misses? (docs/second_opinion.md)

    uv run --group train python -m cxr.detector.other_half rtdetr-fold0 rtdetr-fold1
    uv run --group train python -m cxr.classifier.second_opinion rtdetr-fold0 rtdetr-fold1

Looks only at pictures where the app would show no box of a finding, and compares three ways to
say "possible" there: the box model's own best box below the threshold, the classifier, and both
together. Every cut and weight is chosen on the pictures of one half and tested on the other.
Prints totals only and never loads the test pictures.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from PIL import Image

from cxr.classifier import xrv
from cxr.data.annotations import truth_from_json
from cxr.detector.data import MIN_READERS
from cxr.detector.other_half import images_of
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS

# No output of its own; the nearest one was tried. The app would not use these.
NEAREST = {"Aortic enlargement": ("Enlarged Cardiomediastinum",), "ILD": ("Fibrosis",)}


def auc(sick: np.ndarray, healthy: np.ndarray) -> float:
    """Chance that a picture with the finding scores higher than one without. Ties count half."""
    order = np.sort(healthy)
    below = np.searchsorted(order, sick, "left") + np.searchsorted(order, sick, "right")
    return float(below.mean() / 2 / len(healthy))


def log_odds(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def fitted(x: np.ndarray, sick: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    """Logistic regression in which both groups weigh the same."""
    mean, sd = x.mean(0), x.std(0) + 1e-9
    z, w = np.c_[(x - mean) / sd, np.ones(len(x))], np.where(sick, 0.5 / sick.sum(), 0)
    w = np.where(sick, w, 0.5 / (~sick).sum())
    b = np.zeros(z.shape[1])
    for _ in range(30):  # Newton steps, with a light pull to zero
        p = 1 / (1 + np.exp(-z @ b))
        slope = z.T @ (w * (p - sick)) + 1e-3 * b
        curve = (z * (w * p * (1 - p))[:, None]).T @ z + 1e-3 * np.eye(len(b))
        b -= np.linalg.solve(curve, slope)
    return lambda new: np.c_[(new - mean) / sd, np.ones(len(new))] @ b


def on_the_other_half(
    x: np.ndarray, sick: np.ndarray, half: np.ndarray, alarms: float
) -> tuple[float, int, int]:
    """AUC, sick pictures caught and healthy ones caught, when ``alarms`` of the healthy may be."""
    areas, right, wrong = [], 0, 0
    for h in (0, 1):
        learn, test = half != h, half == h
        score = fitted(x[learn], sick[learn])
        cut = np.quantile(score(x[learn & ~sick]), 1 - alarms)
        s, there = score(x[test]), sick[test]
        areas.append(auc(s[there], s[~there]))
        right += int((s[there] > cut).sum())
        wrong += int((s[~there] > cut).sum())
    return float(np.mean(areas)), right, wrong


def classified(data: Path, ids: list[str]) -> dict[str, np.ndarray]:
    """The classifier's outputs per picture, kept because they take a minute and a half."""
    folder, kept = data / "classifier", data / "classifier/scores.npz"
    if kept.exists():
        saved = np.load(kept)
        rows = dict(zip(saved["ids"].tolist(), saved["scores"], strict=True))
        if set(ids) <= set(rows):
            return rows
    weights = folder / "densenet121-res224-all.safetensors"
    if not weights.exists():
        xrv.convert(folder / "download/model.pt", weights)
    model = xrv.load(weights).to("cuda" if torch.cuda.is_available() else "cpu")

    def read(image_id: str) -> torch.Tensor:
        return xrv.prepared(np.asarray(Image.open(data / "png" / f"{image_id}.png")))

    parts = []
    with ThreadPoolExecutor(6) as pool:
        for k in range(0, len(ids), 64):
            batch = torch.stack(list(pool.map(read, ids[k : k + 64])))
            parts.append(xrv.scores(model, batch))
    scores = torch.cat(parts).numpy()
    np.savez(kept, ids=np.array(ids), scores=scores)
    return dict(zip(ids, scores, strict=True))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folds", nargs=2, help="both halves of one box model")
    p.add_argument("--threshold", type=float, default=0.19, help="from here the app shows a box")
    p.add_argument("--alarms", type=float, default=0.05, help="healthy pictures that may be hit")
    a = p.parse_args()
    require("dua_signed")
    data = ROOT / "data"
    ids, best, half = [], [], []
    for h, fold in enumerate(a.folds):
        names, images = images_of(data, data / "detector" / fold)
        ids += names
        half += [h] * len(names)
        for image in images:
            top: dict[str, float] = {}
            for label, score, _ in image.predicted:
                top[label] = max(top.get(label, 0.0), score)
            best.append(top)
    rows, half = classified(data, ids), np.array(half)
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    print(f"{len(ids)} pictures; caught at {a.alarms:.0%} false alarms (right among all alarms)")
    print(f"{'':20} missed  {'weak box':>20} {'classifier':>20} {'both':>20}")
    for finding in FINDINGS:
        sick = np.array([finding in truth[i].present(MIN_READERS) for i in ids])
        healthy = np.array([finding in truth[i].absent() for i in ids])
        box = np.array([top.get(finding, 0.0) for top in best])
        k = (box < a.threshold) & (sick | healthy)
        ways = {"weak box": [log_odds(box)]}
        if outputs := xrv.MEANS.get(finding) or NEAREST.get(finding):
            columns = [xrv.OUTPUTS.index(o) for o in outputs]
            second = log_odds(np.array([rows[i][columns].max() for i in ids]))
            ways |= {"classifier": [second], "both": [log_odds(box), second]}
        line = f"{finding:20} {int((sick & k).sum()):6}  "
        for x in ways.values():
            area, right, wrong = on_the_other_half(np.stack(x, 1)[k], sick[k], half[k], a.alarms)
            line += f" {area:5.2f} {right:4} ({right / max(1, right + wrong):4.0%})   "
        print(line)


if __name__ == "__main__":
    main()
