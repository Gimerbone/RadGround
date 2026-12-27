"""VinDr-CXR training annotations -> one record per image. Prints aggregates only.

Three groups per finding, because three readers often disagree:

* ``present``: at least ``min_readers`` marked it (default 2),
* ``disputed``: marked, but by fewer than that,
* absent: nobody marked it. Only these may become "tidak ada" questions.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from cxr.data.fusion import FusedBox, ReaderBox, fuse_boxes
from cxr.gates import require
from cxr.labels import EXTRA_LOCAL_LABELS, FINDINGS, NO_FINDING

COLUMNS = ["image_id", "rad_id", "class_name", "x_min", "y_min", "x_max", "y_max"]


@dataclass(frozen=True)
class ImageTruth:
    image_id: str
    n_readers: int
    readers_by_label: dict[str, int]  # includes the 8 labels the VQA set does not use
    boxes: list[FusedBox] = field(default_factory=list)  # the 14 findings only

    @property
    def is_normal(self) -> bool:
        """Every reader wrote 'No finding'. One of the 8 extra labels makes this False."""
        return not self.readers_by_label

    def present(self, min_readers: int = 2) -> set[str]:
        return {f for f in FINDINGS if self.readers_by_label.get(f, 0) >= min_readers}

    def disputed(self, min_readers: int = 2) -> set[str]:
        return {f for f in FINDINGS if 0 < self.readers_by_label.get(f, 0) < min_readers}

    def absent(self) -> set[str]:
        return {f for f in FINDINGS if self.readers_by_label.get(f, 0) == 0}

    def boxes_of(self, label: str, min_readers: int = 1) -> list[FusedBox]:
        return [b for b in self.boxes if b.label == label and b.n_readers >= min_readers]


def build_truth(rows: pd.DataFrame, iou_threshold: float = 0.5) -> dict[str, ImageTruth]:
    missing = set(COLUMNS) - set(rows.columns)
    if missing:
        raise ValueError(f"annotation file lacks columns: {sorted(missing)}")
    known = {*FINDINGS, *EXTRA_LOCAL_LABELS, NO_FINDING}
    unknown = set(rows.class_name) - known
    if unknown:
        raise ValueError(f"unknown class names: {sorted(unknown)}")
    marked = rows[rows.class_name != NO_FINDING]
    if marked[COLUMNS[3:]].isna().any(axis=None):
        raise ValueError("a finding has no box")

    out = {}
    for image_id, part in rows.groupby("image_id"):
        found = part[part.class_name != NO_FINDING]
        readers = found.groupby("class_name").rad_id.nunique()
        boxes = [
            ReaderBox(r.rad_id, r.class_name, (r.x_min, r.y_min, r.x_max, r.y_max))
            for r in found.itertuples()
            if r.class_name in FINDINGS
        ]
        out[str(image_id)] = ImageTruth(
            image_id=str(image_id),
            n_readers=int(part.rad_id.nunique()),
            readers_by_label={str(k): int(v) for k, v in readers.items()},
            boxes=fuse_boxes(boxes, iou_threshold),
        )
    return out


def load_truth(path: Path) -> dict[str, ImageTruth]:
    require("dua_signed")
    return build_truth(pd.read_csv(path))


def summarise(truth: dict[str, ImageTruth]) -> dict:
    """Aggregates that are safe to print."""
    items = list(truth.values())
    return {
        "images": len(items),
        "readers_per_image": dict(Counter(t.n_readers for t in items)),
        "normal_images": sum(t.is_normal for t in items),
        "images_with_only_extra_labels": sum(
            bool(t.readers_by_label) and not set(t.readers_by_label) & set(FINDINGS) for t in items
        ),
        "images_present": {f: sum(f in t.present() for t in items) for f in FINDINGS},
        "images_disputed": {f: sum(f in t.disputed() for t in items) for f in FINDINGS},
        "fused_boxes_by_readers": dict(Counter(b.n_readers for t in items for b in t.boxes)),
        "extra_labels": {
            lab: sum(lab in t.readers_by_label for t in items) for lab in EXTRA_LOCAL_LABELS
        },
    }


def truth_from_json(records: dict[str, dict]) -> dict[str, ImageTruth]:
    """Inverse of ``asdict`` on each record, as saved by ``phase1 labels``."""
    out = {}
    for image_id, record in records.items():
        boxes = [FusedBox(**{**b, "box": tuple(b["box"])}) for b in record["boxes"]]
        out[image_id] = ImageTruth(**{**record, "boxes": boxes})
    return out


def box_match_rate(vqa_boxes: dict[str, tuple[str, tuple]], rows: pd.DataFrame) -> dict:
    """Compare each published VQA box with the raw reader boxes of its image, within 1 pixel.

    ``rate`` ignores the finding, so it tests the coordinate system alone.
    ``rate_same_finding`` also asks whether the box belongs to the finding it is filed under.
    """
    by_image: dict[str, list[tuple[str, tuple]]] = {}
    for r in rows[rows.class_name != NO_FINDING].itertuples():
        by_image.setdefault(r.image_id, []).append(
            (r.class_name, (r.x_min, r.y_min, r.x_max, r.y_max))
        )
    hits = same = one_finding = one_finding_same = 0
    for image_id, (label, box) in vqa_boxes.items():
        readers = by_image.get(image_id, [])
        owners = {
            name for name, c in readers if max(abs(a - b) for a, b in zip(c, box, strict=True)) <= 1
        }
        hits += bool(owners)
        same += label in owners
        if len({name for name, _ in readers}) == 1:
            one_finding += 1
            one_finding_same += label in owners
    n = max(1, len(vqa_boxes))
    return {
        "boxes": len(vqa_boxes),
        "matched": hits,
        "rate": hits / n,
        "matched_same_finding": same,
        "rate_same_finding": same / n,
        "images_with_one_finding": one_finding,
        "images_with_one_finding_matched_same": one_finding_same,
    }
