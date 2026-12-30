"""Questions about boxes that the doctor points to on the picture. Plain code, no model.

The boxes are those on the screen, so they may be the AI's, changed by the doctor, or drawn by the
doctor. What a box is, where it is and what it is worth is written here. MedGemma only adds to it.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import Field

from cxr import geometry
from cxr.contracts import DetectorOutput, Finding, _Strict
from cxr.decision import Hits, _join, _missed, _place, rules_out
from cxr.labels import FINDINGS, mentioned_findings, starts_with_finding

MOST = 10  # boxes in one question
SAME = 0.5  # overlap from which a box counts as the AI's own; its score was tested like this

_YES_OR_NO = re.compile(r"^\s*(?:apakah|apa\s+benar|is|are|does|do)\b|\b\w+kah\b", re.IGNORECASE)
_RIGHT = re.compile(
    r"\b(?:benar|betul|yakin|pasti|salah|tepat)(?:kah)?\b|\b(?:correct|sure|really|wrong|certain)\b",
    re.IGNORECASE,
)
_THERE = re.compile(r"\b(?:ada|adakah|terdapat|tampak|terlihat|there|show)\b", re.IGNORECASE)
_THIS_IS = re.compile(
    r"\b(?:ini|itu|(?:kotak|box)\s*\d+|this|that|it)\s+"
    r"(?:(?:adalah|merupakan|memang|sebuah|suatu|seperti|a|an|the)\s+)*",
    re.IGNORECASE,
)


def asks_if_right(question: str) -> bool:
    """ "Apakah ini benar nodul?", "Apakah kotak 2 kardiomegali?", "Apakah ada efusi di sini?"

    MedGemma says yes to these whatever the box shows: 30 of 30 times, half of them for boxes that
    no radiologist had marked (docs/models.md). So it is not asked.
    """
    if not _YES_OR_NO.search(question):
        return False
    if _RIGHT.search(question):
        return True
    called = any(starts_with_finding(question[m.end() :]) for m in _THIS_IS.finditer(question))
    return called or bool(_THERE.search(question) and mentioned_findings(question))


class Pointed(_Strict):
    """A box as the doctor sees it: ``number`` is what stands on it."""

    number: int = Field(ge=1, le=9999)
    label: Literal[FINDINGS]  # type: ignore[valid-type]
    box_xyxy_px: tuple[float, float, float, float]


def placed(pointed: Sequence[Pointed], detector: DetectorOutput) -> list[Finding]:
    """With side and zone, and the AI's score where the AI drew the same. Else the score is 0.

    Raises ``ValueError`` for a box outside the picture or two boxes with one number.
    """
    if len({p.number for p in pointed}) != len(pointed):
        raise ValueError("two boxes have the same number")
    result = []
    for p in pointed:
        geometry.check_box(p.box_xyxy_px, detector.width, detector.height)
        own = [f for f in detector.findings if f.label == p.label]
        overlap = geometry.iou_matrix([p.box_xyxy_px], [f.box_xyxy_px for f in own])[0]
        same = [f.score for f, share in zip(own, overlap, strict=True) if share >= SAME]
        result.append(
            Finding(
                id=f"F{p.number}",
                label=p.label,
                score=max(same, default=0),
                box_xyxy_px=p.box_xyxy_px,
                side=geometry.patient_side(p.box_xyxy_px, detector.width, detector.midline_px),
                zone=geometry.zone(p.box_xyxy_px, detector.height),
            )
        )
    return result


def _touches(a: Sequence[float], b: Sequence[float]) -> bool:
    """Do they share at least half of the smaller one?"""
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((x[2] - x[0]) * (x[3] - x[1]) for x in (a, b))
    return width > 0 and height > 0 and width * height >= 0.5 * smaller


def describe(
    about: Sequence[Finding], detector: DetectorOutput, asked: frozenset[str], hits: Hits
) -> tuple[list[str], str]:
    """What the boxes are, what else was asked about them, and what that is worth."""
    says = [
        f"Kotak {f.id[1:]}{'' if f.score else ' (ditandai dokter)'}: {f.label} ({_place(f)})."
        for f in about
    ]
    others = [label for label in FINDINGS if label in asked - {f.label for f in about}]
    near = [
        label
        for label in others
        if any(
            f.label == label and _touches(f.box_xyxy_px, a.box_xyxy_px)
            for f in detector.findings
            for a in about
        )
    ]
    if near:
        says.append(f"AI juga menandai {_join(near)} di area ini.")
    # Of the whole picture, because that is what was tested.
    absent = [label for label in others if rules_out(label, detector, hits)]
    elsewhere = [label for label in others if label not in {*near, *absent}]
    known = {f.label for f in detector.findings}
    if marked := [label for label in elsewhere if label in known]:
        says.append(f"AI menandai {_join(marked)} di tempat lain, bukan di area ini.")
    if absent:
        says.append(f"AI tidak menemukan {_join(absent, 'atau')} pada foto ini.")
    if blind := [label for label in elsewhere if label not in known]:
        says.append(f"AI ini belum bisa menilai ada tidaknya {_join(blind, 'atau')}.")

    trained = "untrained" not in (detector.detector or "")  # else a score means nothing
    tested = [f for f in about if f.score and trained]
    shares = [f"sekitar {min(99, max(1, round(100 * f.score)))} dari 100 kasus" for f in tested]
    if len(tested) > 1:
        shares = [f"{s} untuk kotak {f.id[1:]}" for s, f in zip(shares, tested, strict=True)]
    worth = f"Saat diuji, kotak seperti ini tepat pada {_join(shares)}." if tested else ""
    return says, " ".join(filter(None, [worth, _missed(hits, [*absent, *blind])]))
