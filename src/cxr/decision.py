"""The boxes decide what is there. Plain code, no model.

On the validation pictures the boxes alone answer "is there X?" better than MedGemma, which says
yes too often (docs/models.md). So the status and the sentence of an answer are written here, and
MedGemma only explains them.

* A box is shown: ``ada``.
* No box: ``tidak_ada``, together with how often the box model finds this finding at all.
* No box, but the classifier suspects it (``Classification``): ``tidak_yakin`` with ``hints``, which
  the app shows as "Mungkin ada". The classifier never takes a box away.
* No box of a finding that the box model hardly ever finds: ``tidak_yakin``. There, "no box" says
  nothing, and "tidak ada" would be a false comfort.
* The question is not about findings: ``None``, and MedGemma answers by itself.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cxr.contracts import Classification, ClassScore, DetectorOutput, Finding, VlmAnswer
from cxr.labels import FINDINGS, mentioned_findings

ANY = "any"  # key for "a picture with any finding got any box"
JUDGES = 0.2  # with a box on fewer of the pictures that have the finding, "no box" says nothing

Hits = Mapping[str, Sequence[int]]  # finding -> (pictures with a box, pictures with the finding)

_GENERAL = re.compile(
    r"\b(?:kelainan|abnormal\w*|temuan|normal|sehat|findings?|healthy)\b"
    r"|^\s*apa (?:saja )?yang (?:terlihat|tampak)\b",
    re.IGNORECASE,
)


class HitRate(BaseModel):
    """On how many validation pictures with this finding the box model showed a box of it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    label: Literal[FINDINGS] | None  # type: ignore[valid-type]  # None: any finding
    found: int = Field(ge=0)
    images: int = Field(gt=0)


@dataclass(frozen=True)
class Decision:
    answer: VlmAnswer  # without a reason
    boxes: list[Finding]  # what the answer rests on
    asked: frozenset[str]  # empty: a question about any finding
    hit_rates: list[HitRate]  # of what was asked for and not found
    hints: list[ClassScore]  # suspected by the classifier, without a box


def _join(items: Sequence[str], word: str = "dan") -> str:
    if len(items) <= 2:
        return f" {word} ".join(items)
    return ", ".join(items[:-1]) + f", {word} {items[-1]}"


def _place(f: Finding) -> str:
    return f"{'garis tengah' if f.side == 'tengah' else f'sisi {f.side}'}, zona {f.zone}"


def _listed(findings: Sequence[Finding]) -> str:
    """``Cardiomegaly (garis tengah, zona bawah) dan 2 Nodule/Mass (...; ...)``."""
    parts = []
    for label in dict.fromkeys(f.label for f in findings):
        group = [f for f in findings if f.label == label]
        places = "; ".join(dict.fromkeys(map(_place, group)))
        parts.append(f"{f'{len(group)} ' if len(group) > 1 else ''}{label} ({places})")
    return _join(parts)


def _asked_side(question: str) -> str | None:
    named = {s for s in ("kanan", "kiri") if re.search(rf"\b{s}\b", question, re.IGNORECASE)}
    return named.pop() if len(named) == 1 else None


def _rate(hits: Hits, label: str) -> HitRate | None:
    found, images = hits.get(label, (0, 0))
    known = None if label == ANY else label
    return HitRate(label=known, found=found, images=images) if images else None


def decide(
    question: str, detector: DetectorOutput, hits: Hits, classes: Classification | None = None
) -> Decision | None:
    """``detector`` must already be cut at the operating threshold."""
    asked = frozenset(mentioned_findings(question))
    if not asked and not _GENERAL.search(question):
        return None
    side = _asked_side(question)
    relevant = [f for f in detector.findings if not asked or f.label in asked]
    # "tengah" borders on both sides.
    boxes = [f for f in relevant if side is None or f.side in (side, "tengah")]
    elsewhere = [f for f in relevant if f not in boxes]
    where = f" di sisi {side}" if side else ""

    hints = [c for c in classes.findings if c.possible] if classes else []
    hints = [c for c in hints if not asked or c.label in asked]
    seen = {f.label for f in boxes} | {c.label for c in hints}
    missing = [f for f in FINDINGS if f in asked - seen] if asked else [] if seen else [ANY]
    rates = {m: _rate(hits, m) for m in missing}
    blind = [m for m, r in rates.items() if r is None or r.found < JUDGES * r.images]
    absent = [m for m in missing if m not in blind]

    says = []
    if boxes:
        count = "" if asked else f"{len(boxes)} temuan: "
        says.append(f"Tampak {count}{_listed(boxes)}.")
    if hints:
        names = _join([c.label for c in hints])
        says.append(
            f"Mungkin {'juga ' if boxes else ''}ada {names}: klasifikasi seluruh foto "
            "mencurigainya, tetapi AI tidak menemukan lokasinya."
        )
    if ANY in absent:
        known = f"satu pun dari {len(FINDINGS)} jenis temuan yang dikenalnya"
        says.append(f"AI tidak menemukan {known}{where}.")
    elif absent:
        says.append(f"AI tidak menemukan {_join(absent, 'atau')}{where}.")
    if ANY in blind:
        says.append("AI ini belum bisa menilai ada tidaknya kelainan.")
    elif blind:
        says.append(f"AI ini belum bisa menilai ada tidaknya {_join(blind, 'atau')}.")
    if elsewhere:
        says.append(f"Di luar sisi {side} tampak {_listed(elsewhere)}.")

    answer = VlmAnswer(
        status="ada" if boxes else "tidak_yakin" if hints or blind else "tidak_ada",
        jawaban=" ".join(says),
        alasan="",
        temuan_id=[f.id for f in boxes],
    )
    return Decision(answer, boxes, asked, [r for r in rates.values() if r], hints)
