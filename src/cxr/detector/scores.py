"""From raw detector scores to what a doctor sees: merged boxes and honest confidence.

No PyTorch and no SciPy at import time, so the service can use this module cheaply.
"""

from __future__ import annotations

from collections.abc import Sequence, Set
from dataclasses import dataclass, field, replace

import numpy as np

from cxr.decision import ANY
from cxr.eval.metrics import DetectionImage, matches
from cxr.geometry import Box, iou_matrix
from cxr.labels import FINDINGS
from cxr.question import REGIONS

Detection = tuple[str, float, Box]
MERGE_IOU = 0.55


def merge(models: Sequence[Sequence[Detection]], iou: float = MERGE_IOU) -> list[Detection]:
    """Average the boxes that several models drew around the same finding.

    A box that only one of two models found keeps half its score. With one model this only
    joins its own duplicates.
    """
    result: list[Detection] = []
    for label in dict.fromkeys(d[0] for found in models for d in found):
        pool = [
            (score, m, box)
            for m, found in enumerate(models)
            for name, score, box in found
            if name == label
        ]
        pool.sort(key=lambda d: -d[0])
        groups: list[list[tuple[float, int, Box]]] = []
        fused: list[Box] = []
        for detection in pool:
            overlap = iou_matrix([detection[2]], fused)[0] if fused else np.zeros(0)
            if len(overlap) and overlap.max() >= iou:
                k = int(overlap.argmax())
                groups[k].append(detection)
                weights = [d[0] for d in groups[k]]
                average = np.average([d[2] for d in groups[k]], axis=0, weights=weights)
                fused[k] = tuple(float(v) for v in average)
            else:
                groups.append([detection])
                fused.append(detection[2])
        for group, box in zip(groups, fused, strict=True):
            best: dict[int, float] = {}
            for score, m, _ in group:
                best[m] = max(score, best.get(m, 0.0))
            result.append((label, sum(best.values()) / len(models), box))
    return sorted(result, key=lambda d: -d[1])


def _logit(score: np.ndarray) -> np.ndarray:
    s = np.clip(score, 1e-4, 1 - 1e-4)
    return np.log(s / (1 - s))


@dataclass(frozen=True)
class Calibration:
    """Turns a raw score into the share of such boxes that are right (IoU 0.5) on validation data.

    One curve for all findings and one shift per finding. The shifts are held back, so that a
    finding with a handful of examples stays close to the common curve.
    """

    slope: float = 1.0
    shift: float = 0.0
    by_label: dict[str, float] = field(default_factory=dict)

    def __call__(self, label: str, score: float) -> float:
        x = self.slope * _logit(np.array(score)) + self.shift + self.by_label.get(label, 0.0)
        return float(1 / (1 + np.exp(-x)))

    def apply(self, found: Sequence[Detection]) -> list[Detection]:
        return [(label, self(label, score), box) for label, score, box in found]


def calibrate(images: Sequence[DetectionImage], hold_back: float = 1.0) -> Calibration:
    from scipy.optimize import minimize

    xs, ys, ks = [], [], []
    for k, label in enumerate(FINDINGS):
        scores, hits, _ = matches(images, label, 0.5)
        xs.append(_logit(scores))
        ys.append(hits.astype(float))
        ks.append(np.full(len(scores), k))
    x, y, k = np.concatenate(xs), np.concatenate(ys), np.concatenate(ks)
    if not 0 < y.sum() < len(y):
        raise ValueError("calibration needs right and wrong boxes")

    def loss(p: np.ndarray) -> tuple[float, np.ndarray]:
        slope, shifts = np.exp(p[0]), p[2:]
        z = slope * x + p[1] + shifts[k]
        error = 1 / (1 + np.exp(-z)) - y
        gradient = np.concatenate(
            [
                [np.sum(error * x) * slope, error.sum()],
                np.bincount(k, error, len(FINDINGS)) + hold_back * shifts,
            ]
        )
        value = np.sum(np.logaddexp(0, z) - y * z) + hold_back / 2 * np.sum(shifts**2)
        return float(value), gradient

    best = minimize(loss, np.zeros(2 + len(FINDINGS)), jac=True, method="L-BFGS-B").x
    shifts = dict(zip(FINDINGS, map(float, best[2:]), strict=True))
    return Calibration(float(np.exp(best[0])), float(best[1]), shifts)


def cross_calibrated(images: Sequence[DetectionImage], parts: int = 5) -> list[DetectionImage]:
    """Every image calibrated without itself, so the numbers below are not flattering."""
    result = list(images)
    for part in range(parts):
        rest = [image for i, image in enumerate(images) if i % parts != part]
        fitted = calibrate(rest)
        for i in range(part, len(images), parts):
            result[i] = replace(images[i], predicted=fitted.apply(images[i].predicted))
    return result


@dataclass(frozen=True)
class Point:
    """What a doctor would see at this threshold."""

    threshold: float
    sensitivity: float  # share of true boxes found
    precision: float  # share of shown boxes that are right
    false_per_image: float
    normal_with_box: float  # share of normal images with any box


def operating_points(
    images: Sequence[DetectionImage], thresholds: Sequence[float] | None = None
) -> list[Point]:
    if thresholds is None:
        thresholds = np.round(np.arange(0.05, 0.96, 0.01), 2)
    parts = [matches(images, label, 0.5) for label in FINDINGS]
    scores = np.concatenate([p[0] for p in parts])
    hits = np.concatenate([p[1] for p in parts])
    total = sum(p[2] for p in parts)
    normal = [max((d[1] for d in i.predicted), default=0.0) for i in images if i.is_normal]
    points = []
    for t in thresholds:
        shown = scores >= t
        right = int(hits[shown].sum())
        points.append(
            Point(
                float(t),
                right / total if total else float("nan"),
                right / shown.sum() if shown.any() else float("nan"),
                float(shown.sum() - right) / len(images),
                float(np.mean(np.array(normal) >= t)) if normal else float("nan"),
            )
        )
    return points


def hit_counts(
    images: Sequence[DetectionImage], present: Sequence[Set[str]], threshold: float
) -> dict[str, list[int]]:
    """Per finding and region: pictures where a box of it is shown, and pictures that have it.

    Says what "no box" is worth (``cxr.decision``). ``present`` is the same as for the questions:
    findings that at least two radiologists marked, wherever. Taking only those with a true box,
    where two of them agreed on the place, would flatter the model.
    """
    counts = {name: [0, 0] for name in (*FINDINGS, *REGIONS, ANY)}
    for image, there in zip(images, present, strict=True):
        shown = {d[0] for d in image.predicted if d[1] >= threshold}
        for label in there & set(FINDINGS):
            counts[label][0] += label in shown
            counts[label][1] += 1
        for region, labels in REGIONS.items():
            counts[region][0] += bool(there & labels and shown & labels)
            counts[region][1] += bool(there & labels)
        counts[ANY][0] += bool(there and shown)
        counts[ANY][1] += bool(there)
    return counts


def choose(points: Sequence[Point], max_false: float, max_normal: float) -> Point:
    """The lowest threshold that keeps both kinds of false alarm within limits."""
    for point in sorted(points, key=lambda p: p.threshold):
        if point.false_per_image <= max_false and not point.normal_with_box > max_normal:
            return point
    raise ValueError("no threshold keeps the false alarms within these limits")


def reliability(images: Sequence[DetectionImage], bins: int = 10) -> list[tuple[float, float, int]]:
    """Per bin: mean score, share of right boxes, number of boxes."""
    parts = [matches(images, label, 0.5) for label in FINDINGS]
    scores = np.concatenate([p[0] for p in parts])
    hits = np.concatenate([p[1] for p in parts])
    place = np.minimum((scores * bins).astype(int), bins - 1)
    return [
        (float(scores[place == b].mean()), float(hits[place == b].mean()), int((place == b).sum()))
        for b in range(bins)
        if (place == b).any()
    ]
