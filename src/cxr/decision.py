"""The boxes decide what is there. Plain code, no model.

On the validation pictures the boxes alone answer "is there X?" better than MedGemma, which says
yes too often (docs/models.md). So the status and the sentence of an answer are written here, and
MedGemma only explains them.

* A box is shown: ``found``.
* No box: ``not_found``, together with how often the box model misses this finding.
* No box, but the classifier suspects it (``Classification``): ``possible``. The classifier never
  takes a box away.
* No box of a finding that the box model hardly ever finds: ``cannot_judge``. There, "no box" says
  nothing, and "tidak ada" would be a false comfort.
* The question is about one region, such as the lungs: only findings of that region count.
* The question is not about findings (``cxr.question``): ``None``, and MedGemma answers freely.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from cxr.contracts import Classification, ClassScore, DetectorOutput, Finding, VlmAnswer
from cxr.labels import FINDINGS
from cxr.question import REGIONS, read

ANY = "any"  # key for "a picture with any finding got any box"
JUDGES = 0.2  # with a box on fewer of the pictures that have the finding, "no box" says nothing

# finding or region -> (pictures with such a box, pictures with such a finding)
Hits = Mapping[str, Sequence[int]]
Verdict = Literal["found", "possible", "not_found", "cannot_judge"]
CONFIRM = "Mohon dikonfirmasi pada foto."
_STATUS = {"found": "ada", "not_found": "tidak_ada"}


@dataclass(frozen=True)
class Decision:
    verdict: Verdict
    says: list[str]  # sentences, the verdict itself first
    note: str  # what the verdict is worth
    boxes: list[Finding]  # what the answer rests on
    asked: frozenset[str]  # empty: a question about any finding
    hints: list[ClassScore]  # suspected by the classifier, without a box

    @property
    def answer(self) -> VlmAnswer:
        """In MedGemma's own format, without a reason."""
        return VlmAnswer(
            status=_STATUS.get(self.verdict, "tidak_yakin"),
            jawaban=" ".join(self.says),
            alasan="",
            temuan_id=[f.id for f in self.boxes],
        )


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


def _judges(hits: Hits, name: str) -> bool:
    found, images = hits.get(name, (0, 0))
    return found >= JUDGES * images > 0


def rules_out(label: str, detector: DetectorOutput, hits: Hits) -> bool:
    """May the app say that this finding is not there?"""
    return _judges(hits, label) and label not in {f.label for f in detector.findings}


def _of_100(part: int, whole: int) -> str:
    """Never "all" or "none" by rounding."""
    if part in (0, whole):
        return "semua foto" if part else "tidak satu pun foto"
    return f"sekitar {min(99, max(1, round(100 * part / whole)))} dari 100 foto"


def _missed(hits: Hits, names: Sequence[str]) -> str:
    """How often the boxes miss what was asked for."""
    known = {n: _of_100(hits[n][1] - hits[n][0], hits[n][1]) for n in names if n in hits}
    if ANY in known:
        return (
            f"AI hanya mengenal {len(FINDINGS)} jenis kelainan, dan saat diuji melewatkan "
            f"{known[ANY]} yang ada kelainannya."
        )
    if not known:
        return ""
    listed = _join([f"{_called(n)} pada {share}" for n, share in known.items()])
    return f"Saat diuji, AI melewatkan {listed} yang memilikinya."


def _worth(hints: Sequence[ClassScore]) -> str:
    """How often such suspicions are right."""
    shares = [f"{_of_100(h.right, h.hints)} untuk {h.label}" for h in hints]
    if len(hints) == 1:
        shares = [_of_100(hints[0].right, hints[0].hints)]
    return f"Saat diuji, dugaan serupa benar pada {_join(shares)}."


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
    absent = [m for m in missing if _judges(hits, m)]
    blind = [m for m in missing if m not in absent]

    says = []
    if boxes:
        count = "" if q.findings else f"{len(boxes)} temuan: "
        says.append(f"Tampak {count}{_listed(boxes)}.")
    if hints:
        names = _join([c.label for c in hints])
        says.append(
            f"Ada kemungkinan {names}{' juga' if boxes else ''}, "
            "tetapi lokasinya belum dapat ditandai dengan kotak."
        )
    if ANY in absent:
        says.append(f"AI tidak menemukan kelainan{where or ' pada foto ini'}.")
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
        says.append(f"Belum termasuk dalam jawaban ini: {names}. Tanyakan secara terpisah.")

    verdict: Verdict = (
        "found" if boxes else "possible" if hints else "cannot_judge" if blind else "not_found"
    )
    notes = [_worth(hints) if hints else "", _missed(hits, missing)]
    if verdict in ("possible", "cannot_judge"):
        notes.append(CONFIRM)
    return Decision(verdict, says, " ".join(filter(None, notes)), boxes, asked, hints)
