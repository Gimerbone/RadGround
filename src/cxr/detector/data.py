"""Images, texts and boxes to train on. Never flips: that would swap the patient's sides."""

from __future__ import annotations

import json
import zlib
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import NamedTuple

import numpy as np
from PIL import Image

from cxr.detector.phrases import ALL, fits, phrase, places
from cxr.geometry import Box, Side, Zone, patient_side, zone
from cxr.labels import FINDINGS

MIN_READERS = 2


@dataclass(frozen=True)
class Item:
    image_id: str
    png: Path
    width: int  # original pixels, like the boxes
    height: int
    labels: tuple[int, ...]
    boxes: tuple[tuple[float, float, float, float], ...]
    is_normal: bool
    where: tuple[tuple[Side, Zone], ...] = ()  # one per box
    # Every box of any radiologist: finding, side, zone. A finding without a mark is absent.
    marks: tuple[tuple[int, Side, Zone], ...] = ()


class Sample(NamedTuple):
    item: Item
    pixels: np.ndarray  # uint8, square
    phrases: tuple[str, ...]  # what to look for
    labels: np.ndarray  # number of the phrase, one per box
    boxes: np.ndarray  # cx, cy, w, h from 0 to 1


def load_items(data: Path, image_ids: Sequence[str]) -> list[Item]:
    truth = json.loads((data / "truth.json").read_text())
    sizes = json.loads((data / "sizes.json").read_text())
    middles = json.loads((data / "midlines.json").read_text())
    items = []
    for i in image_ids:
        width, height = sizes[i]

        def where(box: Sequence[float], i=i, width=width, height=height) -> tuple[Side, Zone]:
            return patient_side(box, width, middles[i] * width), zone(box, height)

        known = [b for b in truth[i]["boxes"] if b["label"] in FINDINGS]
        boxes = [b for b in known if b["n_readers"] >= MIN_READERS]
        items.append(
            Item(
                i,
                data / "png" / f"{i}.png",
                width,
                height,
                tuple(FINDINGS.index(b["label"]) for b in boxes),
                tuple(tuple(b["box"]) for b in boxes),
                not truth[i]["readers_by_label"],
                tuple(where(b["box"]) for b in boxes),
                tuple((FINDINGS.index(b["label"]), *where(b["box"])) for b in known),
            )
        )
    return items


def place(
    image: Image.Image, width: int, scale: float, dx: float, dy: float, side: int
) -> np.ndarray:
    """The picture on a black square. ``scale`` is output pixels per original pixel."""
    k = image.width / width / scale  # pixels of `image` per output pixel
    picture = image.convert("L").transform(
        (side, side),
        Image.Transform.AFFINE,
        (k, 0, -dx * k, 0, k, -dy * k),
        resample=Image.Resampling.BILINEAR,
    )
    return np.asarray(picture)


def prepare(
    item: Item, side: int, rng: np.random.Generator | None = None
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """uint8 square picture, which boxes are left, and those as cx, cy, w, h from 0 to 1.

    Without ``rng`` the picture is only scaled and padded, bottom right.
    """
    scale = side / max(item.width, item.height)
    dx = dy = 0.0
    if rng is not None:
        scale *= rng.uniform(0.85, 1.15)
        dx = rng.uniform(-0.05, 0.05) * side + (side - item.width * scale) / 2
        dy = rng.uniform(-0.05, 0.05) * side + (side - item.height * scale) / 2
    with Image.open(item.png) as image:
        pixels = place(image, item.width, scale, dx, dy, side)
    if rng is not None:
        table = np.linspace(0, 1, 256) ** rng.uniform(0.8, 1.25)
        table = (table - 0.5) * rng.uniform(0.85, 1.15) + 0.5 + rng.uniform(-0.08, 0.08)
        table[0] = 0  # padding stays black
        pixels = np.rint(np.clip(table, 0, 1) * 255).astype(np.uint8)[pixels]

    raw = np.array(item.boxes, np.float64).reshape(-1, 4) * scale + [dx, dy, dx, dy]
    box = raw.clip(0, side)
    area = np.prod(raw[:, 2:] - raw[:, :2], axis=1)
    left = np.prod(box[:, 2:] - box[:, :2], axis=1)
    keep = left > 0.4 * area  # mostly pushed out of the picture: drop
    box = box[keep] / side
    centred = np.concatenate([(box[:, :2] + box[:, 2:]) / 2, box[:, 2:] - box[:, :2]], axis=1)
    return pixels, np.flatnonzero(keep), centred.astype(np.float32)


def in_original_pixels(
    item: Item, score: np.ndarray, centred: np.ndarray, side: int, min_score: float, keep: int
) -> list[tuple[int, float, Box]]:
    """The way back: ``(column, score, xyxy in original pixels)`` of the best scores, best first.

    ``score`` has a row per box and a column per thing looked for, ``centred`` holds cx, cy, w, h
    from 0 to 1. For pictures without variation.
    """
    flat = score.ravel()
    best = np.argsort(-flat, kind="stable")[:keep]
    best = best[flat[best] >= min_score]
    scale = side / max(item.width, item.height)
    found = []
    for k in best:
        row, column = divmod(int(k), score.shape[1])
        cx, cy, w, h = centred[row] * side
        xyxy = np.array([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]) / scale
        x0, x1 = xyxy[[0, 2]].clip(0, item.width)
        y0, y1 = xyxy[[1, 3]].clip(0, item.height)
        if x1 > x0 and y1 > y0:
            found.append((column, float(flat[k]), (float(x0), float(y0), float(x1), float(y1))))
    return found


def ask(item: Item, kept: np.ndarray, rng: np.random.Generator) -> tuple[tuple[str, ...], list]:
    """Phrases for one training picture, and for each kept box its phrase or ``None``.

    Half of the time all findings in a new order, as in screening. Otherwise one finding, with
    or without a place, and half of those are not in the picture: a grounding model that never
    sees such questions draws a box for anything it is asked.
    """
    labels = [item.labels[k] for k in kept]
    kind = rng.random()
    if kind < 0.5:
        order = [int(k) for k in rng.permutation(len(FINDINGS))]
        return tuple(ALL[k] for k in order), [order.index(label) for label in labels]

    found = sorted(set(labels))
    with_place, there = kind >= 0.75, bool(found) and rng.random() < 0.5
    if found and (there or with_place):
        finding = int(rng.choice(found))
        marks = [(s, z) for label, s, z in item.marks if label == finding]
        spots = [w for w, label in zip((item.where[k] for k in kept), labels, strict=True)
                 if label == finding]  # fmt: skip
        options = places(s for s, _ in marks) if with_place else [(None, None)]
        # There: a box fits. Not there: no radiologist marked anything at that place.
        options = [
            p for p in options
            if (any(fits(p, *w) for w in spots) if there else not any(fits(p, *m) for m in marks))
        ]  # fmt: skip
        if options:
            place = options[int(rng.integers(len(options)))]
            hit = [
                0 if label == finding and fits(place, *item.where[k]) else None
                for k, label in zip(kept, labels, strict=True)
            ]
            return (phrase(FINDINGS[finding], *place),), hit
    absent = sorted(set(range(len(FINDINGS))) - {label for label, *_ in item.marks})
    options = places(()) if with_place else [(None, None)]
    place = options[int(rng.integers(len(options)))]
    return (phrase(FINDINGS[int(rng.choice(absent))], *place),), [None] * len(labels)


def epoch_order(n: int, seed: int, epoch: int) -> np.ndarray:
    return np.random.default_rng([seed, epoch]).permutation(n)


def batches(
    items: Sequence[Item],
    order: Sequence[int],
    side: int,
    batch: int,
    augment: tuple[int, int] | None = None,
    workers: int = 4,
    texts: bool = True,
) -> Iterator[list[Sample]]:
    """Batches in the given order, prepared a little ahead by threads.

    ``augment`` is ``(seed, epoch)``. The variation of an image and the question about it depend
    only on that and on the image, so a resumed run sees exactly what it would have seen.
    Without it, every picture is asked for all findings. Without ``texts`` too: for a model that
    reads none. It sees the same pictures.
    """

    def one(k: int) -> Sample:
        item = items[k]
        rng = None
        if augment is not None:
            rng = np.random.default_rng([*augment, zlib.crc32(item.image_id.encode())])
        pixels, kept, boxes = prepare(item, side, rng)
        if rng is None or not texts:
            return Sample(item, pixels, ALL, np.array(item.labels, np.int64)[kept], boxes)
        phrases, labels = ask(item, kept, rng)
        asked = [n for n, label in enumerate(labels) if label is not None]
        chosen = np.array([labels[n] for n in asked], np.int64)
        return Sample(item, pixels, phrases, chosen, boxes[asked])

    todo = iter(order)
    with ThreadPoolExecutor(workers) as pool:
        waiting = [pool.submit(one, int(k)) for k in islice(todo, batch * 4)]
        while waiting:
            ready, waiting = waiting[:batch], waiting[batch:]
            waiting += [pool.submit(one, int(k)) for k in islice(todo, batch)]
            yield [f.result() for f in ready]
