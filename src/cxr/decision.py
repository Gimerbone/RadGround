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
* The question is about one region, such as the lungs: only findings of that region count.
* The question is not about findings (``cxr.question``): ``None``, and MedGemma answers freely.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from cxr.contracts import Classification, ClassScore, DetectorOutput, Finding, VlmAnswer
from cxr.labels import FINDINGS
from cxr.question import REGIONS, read

ANY = "any"  # key for "a picture with any finding got any box"
JUDGES = 0.2  # with a box on fewer of the pictures that have the finding, "no box" says nothing

# finding or region -> (pictures with such a box, pictures with such a finding)
Hits = Mapping[str, Sequence[int]]


class HitRate(BaseModel):
    """On how many validation pictures with this finding the box model showed a box of it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    label: Literal[FINDINGS] | None  # type: ignore[valid-type]  # None: any finding ...
    region: Literal[tuple(REGIONS)] | None = None  # type: ignore[valid-type]  # ... of this region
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


def _rate(hits: Hits, name: str) -> HitRate | None:
    found, images = hits.get(name, (0, 0))
    label, region = (name if name in names else None for names in (FINDINGS, REGIONS))
    return HitRate(label=label, region=region, found=found, images=images) if images else None


def _called(name: str) -> str:
    return f"kelainan di {name}" if name in REGIONS else name


def decide(
    question: str, detector: DetectorOutput, hits: Hits, classes: Classification | None = None
) -> Decision | None:
    """``detector`` must already be cut at the operating threshold."""
    q = read(question)
    if not q.for_boxes:
        return None
    asked = q.labels
    relevant = [f for f in detector.findings if not asked or f.label in asked]
    # "tengah" borders on both sides, and on above and below.
    boxes = [
        f
        for f in relevant
        if (q.side is None or f.side in (q.side, "tengah"))
        and (q.height is None or f.zone in (q.height, "tengah"))
    ]
    elsewhere = [f for f in relevant if f not in boxes]
    place = " ".join(p for p in (q.side and f"sisi {q.side}", q.height and f"zona {q.height}") if p)
    where = f" di {place}" if place else ""

    hints = [c for c in classes.findings if c.possible] if classes else []
    hints = [c for c in hints if not asked or c.label in asked]
    seen = {f.label for f in boxes} | {c.label for c in hints}
    missing = [f for f in FINDINGS if f in q.findings - seen]
    missing += [r for r in q.regions if not REGIONS[r] & seen]
    if not asked and not seen:
        missing = [ANY]
    rates = {m: _rate(hits, m) for m in missing}
    blind = [m for m, r in rates.items() if r is None or r.found < JUDGES * r.images]
    absent = [m for m in missing if m not in blind]

    says = []
    if boxes:
        count = "" if q.findings else f"{len(boxes)} temuan: "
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
        says.append(f"AI tidak menemukan {_join([*map(_called, absent)], 'atau')}{where}.")
    if ANY in blind:
        says.append("AI ini belum bisa menilai ada tidaknya kelainan.")
    elif blind:
        names = _join([*map(_called, blind)], "atau")
        says.append(f"AI ini belum bisa menilai ada tidaknya {names}.")
    if elsewhere:
        says.append(f"Di luar {place} tampak {_listed(elsewhere)}.")
    if q.regions and (others := [f for f in detector.findings if f not in relevant]):
        says.append(f"Temuan lain pada foto: {_listed(others)}.")
    if q.outside:
        names = _join(q.outside)
        says.append(f"Di luar jenis temuan yang dikenal AI, jadi belum dijawab: {names}.")

    answer = VlmAnswer(
        status="ada" if boxes else "tidak_yakin" if hints or blind else "tidak_ada",
        jawaban=" ".join(says),
        alasan="",
        temuan_id=[f.id for f in boxes],
    )
    return Decision(answer, boxes, asked, [r for r in rates.values() if r], hints)
