"""Metrics from section 7 of the handoff. Every interval resamples IMAGES, not rows."""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass, field

import numpy as np

from cxr.geometry import Box, iou_matrix

MIN_IMAGES_FOR_CLAIM = 30


# --- detector -------------------------------------------------------------------------


@dataclass(frozen=True)
class DetectionImage:
    """One image. A list may hold the same image twice (bootstrap); each counts separately."""

    truth: list[tuple[str, Box]] = field(default_factory=list)
    predicted: list[tuple[str, float, Box]] = field(default_factory=list)
    is_normal: bool = False


def _in_image(image: DetectionImage, label: str, iou: float) -> tuple[list[float], list[bool], int]:
    """Scores and hit flags of one image, best score first, and the number of true boxes."""
    true = [b for lab, b in image.truth if lab == label]
    used = np.zeros(len(true), bool)
    scores, hits = [], []
    for _, score, box in sorted((p for p in image.predicted if p[0] == label), key=lambda p: -p[1]):
        hit = False
        if true:
            overlaps = iou_matrix([box], true)[0]
            best = int(np.argmax(overlaps))
            if overlaps[best] >= iou and not used[best]:
                used[best] = hit = True
        scores.append(score)
        hits.append(hit)
    return scores, hits, len(true)


def _joined(
    found: Sequence[tuple[Sequence[float], Sequence[bool], int]],
) -> tuple[np.ndarray, np.ndarray, int]:
    scores = np.concatenate([np.asarray(f[0], dtype=float) for f in found] or [np.zeros(0)])
    hits = np.concatenate([np.asarray(f[1], dtype=bool) for f in found] or [np.zeros(0, bool)])
    order = np.argsort(-scores, kind="stable")
    return scores[order], hits[order], sum(f[2] for f in found)


def matches(
    images: Sequence[DetectionImage], label: str, iou: float
) -> tuple[np.ndarray, np.ndarray, int]:
    """Scores and hit flags over all images, best score first, and the number of true boxes.

    Pascal VOC rule: a prediction is compared with the true box it overlaps most, and a
    second hit on the same box is a false positive.
    """
    return _joined([_in_image(image, label, iou) for image in images])


def _area(scores: np.ndarray, hits: np.ndarray, total: int) -> float:
    if total == 0:
        return float("nan")
    if len(hits) == 0:
        return 0.0
    tp = np.cumsum(hits)
    # Tied scores form one operating point, so their order cannot change the result.
    last = np.append(np.diff(scores) != 0, True)
    recall = tp[last] / total
    precision = (tp / np.arange(1, len(hits) + 1))[last]
    envelope = np.maximum.accumulate(precision[::-1])[::-1]
    return float(np.sum(np.diff(np.concatenate([[0.0], recall])) * envelope))


def average_precision(images: Sequence[DetectionImage], label: str, iou: float = 0.5) -> float:
    """Area under the interpolated precision-recall curve. NaN when the class has no box."""
    return _area(*matches(images, label, iou))


def _mean(values: Sequence[float]) -> float:
    return float(np.nanmean(values)) if not np.all(np.isnan(values)) else float("nan")


def mean_ap_of_draws(
    images: Sequence[DetectionImage],
    labels: Sequence[str],
    draws: Sequence[Sequence[int]],
    iou: float = 0.5,
) -> list[float]:
    """``mean_ap`` of each draw of images. Boxes are matched once, so many draws stay fast."""
    parts = {lab: [_in_image(image, lab, iou) for image in images] for lab in labels}
    parts = {
        lab: [(np.asarray(s, dtype=float), np.asarray(h, dtype=bool), n) for s, h, n in found]
        for lab, found in parts.items()
    }
    return [
        _mean([_area(*_joined([found[k] for k in drawn])) for found in parts.values()])
        for drawn in draws
    ]


def mean_ap(images: Sequence[DetectionImage], labels: Sequence[str], iou: float = 0.5) -> float:
    """Mean over classes that have at least one true box."""
    return _mean([average_precision(images, lab, iou) for lab in labels])


def sensitivity_at_fp(
    images: Sequence[DetectionImage],
    labels: Sequence[str],
    fp_per_image: float = 1.0,
    iou: float = 0.5,
) -> float:
    """Share of true boxes found at the loosest cut with at most that many false boxes per image."""
    parts = [matches(images, lab, iou) for lab in labels]
    total = sum(p[2] for p in parts)
    if total == 0 or not images:
        return float("nan")
    scores = np.concatenate([p[0] for p in parts])
    hits = np.concatenate([p[1] for p in parts])
    order = np.argsort(-scores, kind="stable")
    scores, hits = scores[order], hits[order]
    if len(hits) == 0:
        return 0.0
    last = np.append(np.diff(scores) != 0, True)
    allowed = last & (np.cumsum(~hits) <= fp_per_image * len(images))
    return float(np.cumsum(hits)[allowed].max(initial=0) / total)


def normal_images_with_any_box(images: Sequence[DetectionImage], threshold: float) -> float:
    normal = [i for i in images if i.is_normal]
    if not normal:
        return float("nan")
    return float(np.mean([any(p[1] >= threshold for p in i.predicted) for i in normal]))


# --- question answering ---------------------------------------------------------------


def _rate(hits: Sequence[bool]) -> float:
    return float(np.mean(hits)) if len(hits) else float("nan")


def yes_no_metrics(rows: Sequence[tuple[str, str | None]]) -> dict[str, float]:
    """Rows are ``(stratum, predicted status)``. ``tidak_yakin`` and invalid output are wrong.

    Specificity is reported apart for normal images and for abnormal images that lack the
    asked finding, because the first is easy and hides failures on the second.
    """
    by = {
        s: [p == ("ada" if s == "present" else "tidak_ada") for t, p in rows if t == s]
        for s in ("present", "absent_abnormal", "normal")
    }
    sensitivity = _rate(by["present"])
    specificity = _rate(by["absent_abnormal"] + by["normal"])
    return {
        "balanced_accuracy": (sensitivity + specificity) / 2,
        "sensitivity": sensitivity,
        "specificity": specificity,
        "specificity_normal": _rate(by["normal"]),
        "specificity_abnormal": _rate(by["absent_abnormal"]),
        "valid_rate": _rate([p is not None for _, p in rows]),
    }


def finding_f1(
    rows: Sequence[tuple[set[str], set[str]]], labels: Sequence[str]
) -> dict[str, float]:
    """Rows are ``(true findings, named findings)``."""
    per_label, tps, fps, fns = [], 0, 0, 0
    for lab in labels:
        tp = sum(lab in t and lab in p for t, p in rows)
        fp = sum(lab not in t and lab in p for t, p in rows)
        fn = sum(lab in t and lab not in p for t, p in rows)
        tps, fps, fns = tps + tp, fps + fp, fns + fn
        if tp + fn:
            per_label.append(2 * tp / (2 * tp + fp + fn))
    named = tps + fps
    return {
        "micro_f1": 2 * tps / (2 * tps + fps + fns) if tps + fps + fns else float("nan"),
        "macro_f1": float(np.mean(per_label)) if per_label else float("nan"),
        "hallucinated_share": fps / named if named else float("nan"),
    }


# --- intervals ------------------------------------------------------------------------


@dataclass(frozen=True)
class Interval:
    value: float
    low: float
    high: float
    n_images: int

    @property
    def can_claim(self) -> bool:
        return self.n_images >= MIN_IMAGES_FOR_CLAIM


def bootstrap_by_image[T](
    rows: Sequence[T],
    image_of: Callable[[T], Hashable],
    metric: Callable[[list[T]], float],
    n_resamples: int = 1000,
    seed: int = 2026,
) -> Interval:
    """95% percentile interval. All rows of a drawn image come along."""
    groups: dict[Hashable, list[T]] = {}
    for row in rows:
        groups.setdefault(image_of(row), []).append(row)
    units = list(groups.values())
    if not units:
        return Interval(float("nan"), float("nan"), float("nan"), 0)
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(n_resamples):
        drawn = rng.integers(0, len(units), len(units))
        values.append(metric([row for k in drawn for row in units[k]]))
    finite = np.array(values, dtype=float)
    finite = finite[~np.isnan(finite)]
    low, high = np.percentile(finite, [2.5, 97.5]) if len(finite) else (float("nan"),) * 2
    return Interval(float(metric(list(rows))), float(low), float(high), len(units))
