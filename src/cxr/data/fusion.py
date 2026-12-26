"""Weighted box fusion of the three radiologists' boxes, per class."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from cxr.geometry import Box, iou_matrix


@dataclass(frozen=True)
class ReaderBox:
    reader: str
    label: str
    box: Box


@dataclass(frozen=True)
class FusedBox:
    label: str
    box: Box
    n_readers: int  # distinct radiologists behind this box
    n_boxes: int


def fuse_boxes(boxes: Iterable[ReaderBox], iou_threshold: float = 0.5) -> list[FusedBox]:
    """Merge boxes of one image. Result does not depend on input order.

    Every reader has equal weight, so a fused box is the mean of its members. A box joins
    the fused box it overlaps most, if IoU is above the threshold. A box that no other
    reader confirms is KEPT with ``n_readers=1``; dropping it is a later, separate choice.
    """
    by_label: dict[str, list[ReaderBox]] = {}
    for b in boxes:
        by_label.setdefault(b.label, []).append(b)

    fused: list[FusedBox] = []
    for label in sorted(by_label):
        clusters: list[list[ReaderBox]] = []
        means: list[np.ndarray] = []
        for item in sorted(by_label[label], key=_order):
            best = -1
            if means:
                overlaps = iou_matrix(np.array([item.box]), np.array(means))[0]
                candidate = int(np.argmax(overlaps))
                if overlaps[candidate] > iou_threshold:
                    best = candidate
            if best < 0:
                clusters.append([item])
                means.append(np.array(item.box, dtype=float))
            else:
                clusters[best].append(item)
                means[best] = np.mean([m.box for m in clusters[best]], axis=0)
        for members, mean in zip(clusters, means, strict=True):
            fused.append(
                FusedBox(
                    label=label,
                    box=tuple(float(v) for v in mean),
                    n_readers=len({m.reader for m in members}),
                    n_boxes=len(members),
                )
            )
    return fused


def _order(item: ReaderBox) -> tuple:
    x0, y0, x1, y1 = item.box
    return (-(x1 - x0) * (y1 - y0), item.box, item.reader)


def average_models(
    predictions: Sequence[Sequence[tuple[str, float, Box]]], iou_threshold: float = 0.55
) -> list[tuple[str, float, Box]]:
    """Score-weighted fusion of several detectors' boxes for one image (fold averaging).

    A box found by only some of the models keeps a proportionally lower score.
    """
    n_models = len(predictions)
    items = [(lab, s, b, m) for m, preds in enumerate(predictions) for lab, s, b in preds]
    out: list[tuple[str, float, Box]] = []
    for label in sorted({i[0] for i in items}):
        clusters: list[list[tuple[str, float, Box, int]]] = []
        means: list[np.ndarray] = []
        for item in sorted((i for i in items if i[0] == label), key=lambda i: (-i[1], i[2], i[3])):
            best = -1
            if means:
                overlaps = iou_matrix(np.array([item[2]]), np.array(means))[0]
                candidate = int(np.argmax(overlaps))
                if overlaps[candidate] > iou_threshold:
                    best = candidate
            if best < 0:
                clusters.append([item])
                means.append(np.array(item[2], dtype=float))
            else:
                clusters[best].append(item)
                weights = [max(c[1], 1e-9) for c in clusters[best]]
                means[best] = np.average([c[2] for c in clusters[best]], axis=0, weights=weights)
        for members, mean in zip(clusters, means, strict=True):
            share = min(len({m[3] for m in members}), n_models) / n_models
            score = float(np.mean([m[1] for m in members]) * share)
            out.append((label, score, tuple(float(v) for v in mean)))
    return sorted(out, key=lambda d: (-d[1], d[0], d[2]))
