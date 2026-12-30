"""Does a classifier notice what the box model misses? (docs/second_opinion.md)

    uv run --group train python -m cxr.detector.other_half rtdetr-fold0 rtdetr-fold1
    uv run --group train python -m cxr.classifier.second_opinion rtdetr-fold0 rtdetr-fold1 \\
        --classifier ready|rad-dino|medgemma|medsiglip|xrv [another ...]

``ready`` is TorchXRayVision with its own 18 answers. The others are small classifiers that
learned our findings (``cxr.classifier.trained``). Several are used together, one weight each.

Looks only at pictures where the app would show no box of a finding, and compares three ways to
say "possible" there: the box model's own best box below the threshold, the classifier, and both
together. Every cut and weight is chosen on the pictures of one half and tested on the other.
The last column is the 95% range of what the classifier adds to the AUC of the weak box.

``--validation`` tests what the app would do on ``vqa_val``: both halves of the box model and of
the classifiers together, with weights and cuts from the pictures above. ``vqa_val`` chose the
epochs and the threshold of the box model, but nothing of the classifiers.
Prints totals only and never loads the test pictures.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from PIL import Image

from cxr.classifier import xrv
from cxr.classifier.metrics import auc
from cxr.data.annotations import ImageTruth, truth_from_json
from cxr.detector import kinds
from cxr.detector.data import MIN_READERS, load_items
from cxr.detector.other_half import images_of
from cxr.detector.release import as_images, on_val
from cxr.detector.scores import cross_calibrated
from cxr.eval.metrics import DetectionImage
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS

# No output of its own; the nearest one was tried. The app would not use these.
NEAREST = {"Aortic enlargement": ("Enlarged Cardiomediastinum",), "ILD": ("Fibrosis",)}


def log_odds(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def logistic(z: np.ndarray, sick: np.ndarray, w: np.ndarray, pull: float) -> np.ndarray:
    """Weights of a logistic regression. ``w`` is what each row counts, ``pull`` draws to zero."""

    def loss(b: np.ndarray) -> float:
        return float(w @ np.logaddexp(0, np.where(sick, -1, 1) * (z @ b)) + pull / 2 * b @ b)

    b = np.zeros(z.shape[1])
    for _ in range(30):  # Newton steps
        p = 1 / (1 + np.exp(-z @ b))
        slope = z.T @ (w * (p - sick)) + pull * b
        curve = (z * (w * p * (1 - p))[:, None]).T @ z + pull * np.eye(len(b))
        step = np.linalg.solve(curve, slope)
        while loss(b - step) > loss(b) + 1e-12:  # too far
            step /= 2
        b -= step
    return b


def fitted(x: np.ndarray, sick: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    """Logistic regression in which both groups weigh the same.

    The outermost thousandth on either side is pulled in: a single odd picture, 30 standard
    deviations away, once turned a good sign into none.
    """
    low, high = np.quantile(x, (0.001, 0.999), 0)
    inside = np.clip(x, low, high)
    mean, sd = inside.mean(0), inside.std(0) + 1e-9

    def scaled(new: np.ndarray) -> np.ndarray:
        return np.c_[(np.clip(new, low, high) - mean) / sd, np.ones(len(new))]

    b = logistic(scaled(x), sick, np.where(sick, 0.5 / sick.sum(), 0.5 / (~sick).sum()), 1e-3)
    return lambda new: scaled(new) @ b


@dataclass(frozen=True)
class Tested:
    auc: float
    caught: int  # sick pictures above the cut
    false: int  # healthy ones
    scores: np.ndarray


def on_the_other_half(x: np.ndarray, sick: np.ndarray, half: np.ndarray, alarms: float) -> Tested:
    """``alarms``: share of the healthy that may be above the cut in the half that chose it."""
    areas, right, wrong, scores = [], 0, 0, np.zeros(len(x))
    for h in (0, 1):
        learn, test = half != h, half == h
        score = fitted(x[learn], sick[learn])
        cut = np.quantile(score(x[learn & ~sick]), 1 - alarms)
        s, there = score(x[test]), sick[test]
        scores[test] = s
        areas.append(auc(s[there], s[~there]))
        right += int((s[there] > cut).sum())
        wrong += int((s[~there] > cut).sum())
    return Tested(float(np.mean(areas)), right, wrong, scores)


def gain(
    old: np.ndarray, new: np.ndarray, sick: np.ndarray, half: np.ndarray, draws: int = 300
) -> tuple[float, float]:
    """95% range of the AUC of ``new`` minus that of ``old``, over other draws of pictures."""
    rng, groups = np.random.default_rng(0), []
    for h in (0, 1):
        groups.append([np.flatnonzero((half == h) & (sick == there)) for there in (True, False)])
    found = []
    for _ in range(draws):
        each = []
        for there, absent in groups:
            p, n = rng.choice(there, len(there)), rng.choice(absent, len(absent))
            each.append(auc(new[p], new[n]) - auc(old[p], old[n]))
        found.append(np.mean(each))
    low, high = np.quantile(found, (0.025, 0.975))
    return float(low), float(high)


def ready_made(data: Path, ids: list[str]) -> dict[str, np.ndarray]:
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


def second(data: Path, name: str, ids: list[str], split: str = "") -> dict[str, np.ndarray]:
    """Per finding the log-odds of one classifier for these pictures. ``split``: "" or "val_"."""
    if name == "ready":
        rows = ready_made(data, ids)
        out = {}
        for finding in FINDINGS:
            if outputs := xrv.MEANS.get(finding) or NEAREST.get(finding):
                columns = [xrv.OUTPUTS.index(o) for o in outputs]
                out[finding] = log_odds(np.array([rows[i][columns].max() for i in ids]))
        return out
    saved = np.load(data / "classifier" / f"trained-{name}.npz")
    kept = saved[f"{split}ids"].tolist(), saved[f"{split}scores"]
    rows = dict(zip(*kept, strict=True))
    return {f: np.array([rows[i][k] for i in ids], float) for k, f in enumerate(FINDINGS)}


def best_scores(images: list[DetectionImage]) -> dict[str, np.ndarray]:
    """Per finding the score of the best box in every picture, 0 without one."""
    best = {f: np.zeros(len(images)) for f in FINDINGS}
    for n, image in enumerate(images):
        for label, score, _ in image.predicted:
            best[label][n] = max(best[label][n], score)
    return best


@dataclass(frozen=True)
class Pictures:
    ids: list[str]
    boxes: dict[str, np.ndarray]  # finding -> best score
    others: list[dict[str, np.ndarray]]  # classifiers, finding -> log-odds
    truth: dict[str, ImageTruth]

    def of(self, finding: str, threshold: float) -> tuple[np.ndarray, np.ndarray, list]:
        """Without a box of the finding: which pictures, which are sick, and the signs.

        A threshold above 1 takes all pictures.
        """
        sick = np.array([finding in self.truth[i].present(MIN_READERS) for i in self.ids])
        healthy = np.array([finding in self.truth[i].absent() for i in self.ids])
        k = (self.boxes[finding] < threshold) & (sick | healthy)
        signs = [log_odds(self.boxes[finding])] + [o[finding] for o in self.others if finding in o]
        return k, sick[k], [x[k] for x in signs]


def tested_pictures(data: Path, folds: list[str], names: list[str]) -> tuple[Pictures, np.ndarray]:
    """Every training picture, seen only by models that trained on the other half. And its half."""
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    ids, images, half = [], [], []
    for h, fold in enumerate(folds):
        own, found = images_of(data, data / "detector" / fold)
        ids, images, half = ids + own, images + found, half + [h] * len(own)
    others = [second(data, n, ids) for n in names]
    return Pictures(ids, best_scores(images), others, truth), np.array(half)


def validation_pictures(data: Path, folds: list[str], names: list[str]) -> Pictures:
    """``vqa_val``, seen by both halves together as in the app."""
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    ids = json.loads((data / "splits/vqa_val.json").read_text())
    items = load_items(data, ids)
    folders = [data / "detector" / fold for fold in folds]
    side, device = kinds.settings_of(folders[0])["side"], torch.device("cuda")
    found = [on_val(folder, items, side, device)[1] for folder in folders]
    boxes = best_scores(cross_calibrated(as_images(items, found)))
    return Pictures(ids, boxes, [second(data, n, ids, "val_") for n in names], truth)


def validate(old: Pictures, new: Pictures, threshold: float, alarms: float) -> None:
    print(f"{len(new.ids)} validation pictures; cuts for {alarms:.0%} false alarms from the others")
    print(f"{'':20} missed  noticed  false of healthy")
    total = [0, 0, 0, 0]
    for finding in FINDINGS:
        _, sick, x = old.of(finding, threshold)
        score = fitted(np.stack(x, 1), sick)
        cut = np.quantile(score(np.stack(x, 1)[~sick]), 1 - alarms)
        _, there, y = new.of(finding, threshold)
        hint = score(np.stack(y, 1)) > cut
        row = there.sum(), (hint & there).sum(), (hint & ~there).sum(), (~there).sum()
        total = [a + int(b) for a, b in zip(total, row, strict=True)]
        print(f"{finding:20} {row[0]:6} {row[1]:8} {row[2]:6} of {row[3]} ({row[2] / row[3]:.1%})")
    print(f"{'all':20} {total[0]:6} {total[1]:8} {total[2]:6} of {total[3]}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folds", nargs=2, help="both halves of one box model")
    p.add_argument("--classifier", nargs="+", default=["ready"])
    p.add_argument("--threshold", type=float, default=0.19, help="from here the app shows a box")
    p.add_argument("--alarms", type=float, default=0.05, help="healthy pictures that may be hit")
    p.add_argument("--validation", action="store_true")
    a = p.parse_args()
    require("dua_signed")
    data = ROOT / "data"
    old, half = tested_pictures(data, a.folds, a.classifier)
    if a.validation:
        validate(old, validation_pictures(data, a.folds, a.classifier), a.threshold, a.alarms)
        return
    print(
        f"{len(old.ids)} pictures; caught at {a.alarms:.0%} false alarms (right among all alarms)"
    )
    print(f"{'':20} missed  {'weak box':>16} {' + '.join(a.classifier):>20} {'with the box':>18}")
    for finding in FINDINGS:
        k, sick, (box, *more) = old.of(finding, a.threshold)
        ways = {"box": [box]}
        if more:
            ways |= {"classifier": more, "both": [box, *more]}
        got = {
            way: on_the_other_half(np.stack(x, 1), sick, half[k], a.alarms)
            for way, x in ways.items()
        }
        line = f"{finding:20} {int(sick.sum()):6}  "
        for t in got.values():
            line += f" {t.auc:5.2f} {t.caught:4} ({t.caught / max(1, t.caught + t.false):4.0%})  "
        if "both" in got:
            low, high = gain(got["box"].scores, got["both"].scores, sick, half[k])
            line += f" {low:+.2f} to {high:+.2f}"
        print(line)


if __name__ == "__main__":
    main()
