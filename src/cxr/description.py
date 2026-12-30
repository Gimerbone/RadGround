"""Contract E: what the photo looks like, in words. Plain code, no model.

MedGemma looks at the photo itself and writes one or two sentences for each of four parts of the
chest. It may see what no box shows, and it is often wrong, so the app shows the text as an
impression to be confirmed. Only what the reader can see to be wrong is taken out: a sentence that
argues with a box or with a suspicion of the classifier next to it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from cxr.checker import (
    _BLACK_WHITE,
    _LIST,
    _NOTHING,
    _SENTENCE,
    _URGENT,
    claimed_findings,
    denied_findings,
    in_plain_words,
    suits,
    suspicions,
    without_dark,
)
from cxr.contracts import Classification, DetectorOutput
from cxr.decision import _listed
from cxr.labels import FINDINGS
from cxr.question import MIDDLE, PLEURA

Part = Literal["lungs", "pleura", "heart", "bones"]
# How MedGemma is asked for a part, and how the app calls it.
PARTS: dict[Part, str] = {
    "lungs": "Paru",
    "pleura": "Pleura dan diafragma",
    "heart": "Jantung dan mediastinum",
    "bones": "Tulang dan jaringan lunak",
}
BELONGS: dict[Part, frozenset[str]] = {
    "lungs": frozenset(FINDINGS) - PLEURA - MIDDLE,
    "pleura": PLEURA,
    "heart": MIDDLE,
    "bones": frozenset(),
}


class Described(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    part: Part
    text: str


class Description(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    image_id: str
    vlm: str
    parts: list[Described]

    @property
    def sentences(self) -> list[str]:
        return [s for p in self.parts for s in _SENTENCE.split(p.text)]


_HEAD = re.compile(rf"^\W*({'|'.join(PARTS.values())})\W*:\W*", re.IGNORECASE | re.MULTILINE)
# No model here can rule out a pneumothorax, so the text never says that there is none.
_AIR = r"pneumoth?ora[kx]s?"
_WITHOUT_AIR = (
    re.compile(rf"\b{_AIR}\s*(?:,|atau|maupun|dan)\s+(?=\w)", re.IGNORECASE),
    re.compile(rf"(?:,\s*(?:atau\s+|maupun\s+)?|\s+(?:atau|maupun|dan)\s+){_AIR}\b", re.IGNORECASE),
)


_THIS_PHOTO = re.compile(r"^Pada (?:foto|gambar|rontgen)[^,.]{0,40}? ini,?\s+(?=\w)", re.IGNORECASE)


def _to_the_point(sentence: str) -> str:
    """The whole description is about this photo, so no sentence needs to say so."""
    short = _THIS_PHOTO.sub("", sentence)
    return short[:1].upper() + short[1:]


def in_parts(text: str) -> dict[Part, str] | None:
    """``None`` unless each of the four parts is there once."""
    _, *rest = _HEAD.split(text)
    names = {name.lower(): part for part, name in PARTS.items()}
    found = [
        (names[head.lower()], " ".join(re.sub(r"[*#`]", "", body).split()))
        for head, body in zip(rest[::2], rest[1::2], strict=True)
    ]
    parts = dict(found)
    return parts if len(found) == len(parts) == len(PARTS) and all(parts.values()) else None


def ended(text: str) -> bool:
    """The last part has its sentences, so MedGemma would only repeat itself."""
    parts = _HEAD.split(text)
    return len(parts) > 2 * len(PARTS) and "\n" in parts[-1].strip(" ")


def _without_air(sentence: str) -> str | None:
    if "Pneumothorax" not in denied_findings(sentence):
        return sentence
    for pattern in _WITHOUT_AIR:
        sentence = pattern.sub("", sentence)
    return None if "Pneumothorax" in denied_findings(sentence) else sentence


def _agrees(sentence: str, part: Part, detector: DetectorOutput, suspected: frozenset[str]) -> bool:
    here = BELONGS[part] & ({f.label for f in detector.findings} | suspected)
    if here and _NOTHING.search(sentence) and not claimed_findings(sentence):
        return False
    return suits(sentence, detector, suspected)


def describe_photo(
    generate: Callable[[int], str],
    detector: DetectorOutput,
    classes: Classification | None,
    vlm: str,
    max_tries: int = 2,
) -> Description:
    """``generate(attempt)`` is MedGemma. When it wrote nothing usable, the boxes still speak."""
    suspected = suspicions(classes)
    written = next(filter(None, (in_parts(generate(n)) for n in range(max_tries))), {})
    parts = []
    for part in PARTS:
        kept = []
        for sentence in _SENTENCE.split(written.get(part, "")):
            plain = _without_air(without_dark(sentence))
            if plain is None or not plain.endswith((".", "!")) or _LIST.search(plain):
                continue
            if _BLACK_WHITE.search(plain) or _URGENT.search(plain):
                continue
            if _agrees(plain, part, detector, suspected):
                kept.append(_to_the_point(in_plain_words(plain)))
        named = claimed_findings(" ".join(kept))
        # What has a box is said in any case, with the place of the box.
        boxes = [f for f in detector.findings if f.label in BELONGS[part] - named]
        if boxes:
            kept.insert(0, f"Tampak {_listed(boxes)}.")
        if kept:
            parts.append(Described(part=part, text=" ".join(dict.fromkeys(kept))))
    return Description(image_id=detector.image_id, vlm=vlm, parts=parts)
