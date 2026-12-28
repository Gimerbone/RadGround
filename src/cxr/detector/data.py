"""Images and boxes for the detector. Never flips: that would swap the patient's sides."""

from __future__ import annotations

import json
import zlib
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

import numpy as np
from PIL import Image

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


def load_items(data: Path, image_ids: Sequence[str]) -> list[Item]:
    truth = json.loads((data / "truth.json").read_text())
    sizes = json.loads((data / "sizes.json").read_text())
    items = []
    for i in image_ids:
        boxes = [b for b in truth[i]["boxes"] if b["n_readers"] >= MIN_READERS]
        items.append(
            Item(
                i,
                data / "png" / f"{i}.png",
                *sizes[i],
                tuple(FINDINGS.index(b["label"]) for b in boxes),
                tuple(tuple(b["box"]) for b in boxes),
                not truth[i]["readers_by_label"],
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
    """uint8 square picture, class numbers, boxes as cx, cy, w, h from 0 to 1.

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
    return pixels, np.array(item.labels, np.int64)[keep], centred.astype(np.float32)


def epoch_order(n: int, seed: int, epoch: int) -> np.ndarray:
    return np.random.default_rng([seed, epoch]).permutation(n)


def batches(
    items: Sequence[Item],
    order: Sequence[int],
    side: int,
    batch: int,
    augment: tuple[int, int] | None = None,
    workers: int = 4,
) -> Iterator[list[tuple[Item, np.ndarray, np.ndarray, np.ndarray]]]:
    """Batches in the given order, prepared a little ahead by threads.

    ``augment`` is ``(seed, epoch)``. The variation of an image depends only on that and on the
    image, so a resumed run sees exactly the pictures it would have seen.
    """

    def one(k: int):
        item = items[k]
        rng = (
            np.random.default_rng([*augment, zlib.crc32(item.image_id.encode())])
            if augment
            else None
        )
        return item, *prepare(item, side, rng)

    todo = iter(order)
    with ThreadPoolExecutor(workers) as pool:
        waiting = [pool.submit(one, int(k)) for k in islice(todo, batch * 4)]
        while waiting:
            ready, waiting = waiting[:batch], waiting[batch:]
            waiting += [pool.submit(one, int(k)) for k in islice(todo, batch)]
            yield [f.result() for f in ready]
