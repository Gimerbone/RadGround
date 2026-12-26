"""Splits by image, never by row."""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Iterable, Mapping, Sequence

import numpy as np


def stratified_split(
    labels_by_image: Mapping[str, Collection[str]],
    fractions: Mapping[str, float],
    seed: int,
) -> dict[str, list[str]]:
    """Iterative multi-label stratification (Sechidis et al., 2011), rarest label first.

    An image with several findings counts for each of them, which plain stratification on
    one label per image cannot do. Images without labels are spread at the end.
    """
    if abs(sum(fractions.values()) - 1) > 1e-9:
        raise ValueError("fractions must sum to 1")
    rng = np.random.default_rng(seed)
    names = list(fractions)
    remaining = sorted(labels_by_image)
    rng.shuffle(remaining)
    remaining_set = dict.fromkeys(remaining)
    labels = sorted({lab for labs in labels_by_image.values() for lab in labs})
    want_total = {n: fractions[n] * len(remaining) for n in names}
    counts = {lab: sum(lab in labels_by_image[i] for i in remaining) for lab in labels}
    want = {lab: {n: fractions[n] * counts[lab] for n in names} for lab in labels}
    out: dict[str, list[str]] = {n: [] for n in names}

    def place(image: str, lab: str | None) -> None:
        def need(n: str) -> tuple:
            return (want[lab][n] if lab else 0.0, want_total[n], rng.random())

        chosen = max(names, key=need)
        out[chosen].append(image)
        want_total[chosen] -= 1
        for other in set(labels_by_image[image]):
            want[other][chosen] -= 1
            counts[other] -= 1
        del remaining_set[image]

    while any(c > 0 for c in counts.values()):
        rarest = min((lab for lab in labels if counts[lab] > 0), key=lambda x: (counts[x], x))
        for image in [i for i in remaining_set if rarest in labels_by_image[i]]:
            place(image, rarest)
    for image in list(remaining_set):
        place(image, None)
    return {n: sorted(v) for n, v in out.items()}


def assert_disjoint(splits: Mapping[str, Iterable[str]]) -> None:
    seen: dict[str, str] = {}
    for name, images in splits.items():
        for image in images:
            if image in seen:
                raise ValueError(f"an image is in both {seen[image]} and {name}")
            seen[image] = name


def split_hash(images: Iterable[str]) -> str:
    """Fingerprint of a split. This goes in Git instead of the image IDs."""
    return hashlib.sha256("\n".join(sorted(set(images))).encode()).hexdigest()


def move_duplicate_groups(
    splits: Mapping[str, Sequence[str]], groups: Iterable[Collection[str]], priority: Sequence[str]
) -> dict[str, list[str]]:
    """Put every near-duplicate group into one split.

    ``priority`` lists splits from most to least protected. A group goes to its LEAST
    protected split, so a duplicate leaves the test set rather than leaking into it.
    """
    where = {image: name for name, images in splits.items() for image in images}
    rank = {name: i for i, name in enumerate(priority)}
    for group in groups:
        members = [i for i in group if i in where]
        if len({where[i] for i in members}) > 1:
            target = max((where[i] for i in members), key=rank.__getitem__)
            for i in members:
                where[i] = target
    out: dict[str, list[str]] = {name: [] for name in splits}
    for image in sorted(where):
        out[where[image]].append(image)
    return out
