"""What the grounding model is asked to find, as text.

The model reads English, so every finding has one fixed English phrase. A place can stand in
front of it: "right lower pleural effusion". Right and left are the PATIENT's.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from cxr.geometry import Side, Zone
from cxr.labels import FINDINGS

_TEXT = {
    "ILD": "interstitial lung disease",
    "Nodule/Mass": "nodule or mass",
}
_SIDE = {"kanan": "right", "kiri": "left"}
_ZONE = {"atas": "upper", "tengah": "middle", "bawah": "lower"}

Place = tuple[Side | None, Zone | None]


def phrase(finding: str, side: Side | None = None, zone: Zone | None = None) -> str:
    words = [_SIDE[side]] if side else []
    words += [_ZONE[zone]] if zone else []
    return " ".join([*words, _TEXT.get(finding, finding.lower())])


ALL = tuple(phrase(f) for f in FINDINGS)  # in the order of FINDINGS


def fits(place: Place, side: Side, zone: Zone) -> bool:
    """Does a box at ``side`` and ``zone`` belong to a phrase with this place?"""
    return place[0] in (None, side) and place[1] in (None, zone)


def places(sides: Iterable[Side]) -> list[Place]:
    """Places that can be asked for. No sides when a box lies on the midline: that is
    borderline even between radiologists (docs/decisions.md, 18)."""
    zones: list[Place] = [(None, z) for z in _ZONE]
    if "tengah" in sides:
        return zones
    return zones + [(s, z) for s in _SIDE for z in (None, *_ZONE)]


def encode(tokenizer, phrases: Sequence[str]) -> tuple[list[int], list[slice]]:
    """Token numbers of "[CLS] one. two. [SEP]" and where each phrase stands in them."""
    ids, spans = [101], []
    for text in phrases:
        words = tokenizer.encode(text, add_special_tokens=False)
        spans.append(slice(len(ids), len(ids) + len(words)))
        ids += [*words, 1012]  # the model only accepts these numbers of BERT as separators
    return [*ids, 102], spans
