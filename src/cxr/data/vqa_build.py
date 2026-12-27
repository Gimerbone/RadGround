"""Rebuild the VQA rows from radiologist boxes, fixing what the text audit found.

What changes against the published rows, and why (numbers in docs/data_audit.md):

* Question wording is drawn from ONE bank per type, whatever the answer is.
* For each asked finding, "ada" and "tidak_ada" rows are equally many, so the finding's
  name does not give the answer away. Half of the "tidak_ada" rows, where possible, come
  from abnormal images that lack the finding.
* Side and zone words come from the boxes. The published text contradicts itself on sides.
* Lists and counts use every finding marked by at least ``min_readers`` radiologists.
* A finding marked by fewer readers is neither "ada" nor "tidak_ada".
* ``alasan`` states only what the boxes support. The published reasons are LLM text.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from cxr import geometry
from cxr.contracts import DetectorOutput, VlmAnswer
from cxr.data.annotations import ImageTruth
from cxr.data.fusion import FusedBox
from cxr.labels import FINDINGS

Lang = Literal["id", "en"]
CITE_IOU = 0.3

# Index i in Indonesian and English is the same question.
QUESTIONS: dict[Lang, dict[str, tuple[str, ...]]] = {
    "id": {
        "Is_there": (
            "Apakah hasil rontgen ini menunjukkan {f}?",
            "Apakah citra ini memperlihatkan {f}?",
            "Apakah terdapat tanda {f} pada rontgen dada ini?",
        ),
        "Yes_No": ("Apakah ada {f}?", "Apakah terlihat {f}?", "Apakah pasien menunjukkan {f}?"),
        "Where": ("Di mana letak {f}?", "Di bagian mana {f} terlihat?", "Di mana posisi {f}?"),
        "What": (
            "Kelainan apa yang terlihat?",
            "Temuan abnormal apa yang teridentifikasi?",
            "Apa kelainan yang tampak pada rontgen dada ini?",
        ),
        "Which": (
            "Sisi mana yang menunjukkan kelainan?",
            "Bagian mana yang menunjukkan temuan abnormal?",
            "Sisi mana dari dada yang terkena kelainan?",
        ),
        "How_many": (
            "Ada berapa banyak temuan?",
            "Berapa jumlah kelainan yang teridentifikasi?",
            "Ada berapa temuan abnormal pada rontgen dada ini?",
        ),
    },
    "en": {
        "Is_there": (
            "Does this X-ray show {f}?",
            "Does this image demonstrate {f}?",
            "Are there signs of {f} on this chest X-ray?",
        ),
        "Yes_No": ("Is there {f}?", "Is {f} visible?", "Does the patient show {f}?"),
        "Where": (
            "Where is the {f}?",
            "In which part is {f} seen?",
            "What is the position of {f}?",
        ),
        "What": (
            "What abnormality is visible?",
            "Which abnormal findings are identified?",
            "What abnormality is seen on this chest X-ray?",
        ),
        "Which": (
            "Which side shows the abnormality?",
            "Which part shows abnormal findings?",
            "Which side of the chest is affected?",
        ),
        "How_many": (
            "How many findings are there?",
            "What is the number of abnormalities identified?",
            "How many abnormal findings are on this chest X-ray?",
        ),
    },
}
_SIDE = {
    "id": {"kanan": "sisi kanan", "kiri": "sisi kiri", "tengah": "garis tengah"},
    "en": {"kanan": "the right side", "kiri": "the left side", "tengah": "the midline"},
}
_ZONE = {
    "id": {"atas": "zona atas", "tengah": "zona tengah", "bawah": "zona bawah"},
    "en": {"atas": "upper zone", "tengah": "middle zone", "bawah": "lower zone"},
}
Stratum = Literal["present", "absent_abnormal", "normal"]


@dataclass(frozen=True)
class ImageCase:
    truth: ImageTruth
    width: int
    height: int
    # Out-of-fold for training images. None builds rows without detector findings.
    detector: DetectorOutput | None
    midline: float | None = None  # original pixels; None means the picture's centre

    def __post_init__(self) -> None:
        if self.detector is not None and self.detector.midline_px != self.midline:
            raise ValueError("detector output and case use different midlines")


@dataclass(frozen=True)
class VqaRow:
    key: str  # the same in both languages
    image_id: str
    lang: Lang
    type: str
    asked: str | None
    question: str
    target: VlmAnswer
    stratum: Stratum


@dataclass(frozen=True)
class BuildConfig:
    seed: int = 2026
    min_readers: int = 2
    where_negative_ratio: float = 0.5  # "Where is X?" when there is no X
    langs: tuple[Lang, ...] = ("id", "en")


def cite(case: ImageCase, boxes: Iterable[FusedBox]) -> list[str]:
    """Detector findings of the same class that overlap a true box. False alarms never match."""
    if case.detector is None:
        return []
    ids = []
    for finding in case.detector.findings:
        same = [b.box for b in boxes if b.label == finding.label]
        if same and geometry.iou_matrix([finding.box_xyxy_px], same).max() >= CITE_IOU:
            ids.append(finding.id)
    return ids


def _join(items: list[str], lang: Lang) -> str:
    word = "dan" if lang == "id" else "and"
    if len(items) <= 2:
        return f" {word} ".join(items)
    return ", ".join(items[:-1]) + f", {word} {items[-1]}"


def _places(case: ImageCase, boxes: list[FusedBox], lang: Lang) -> str:
    found = []
    for b in sorted(boxes, key=lambda b: (-b.n_readers, b.box)):
        side = _SIDE[lang][geometry.patient_side(b.box, case.width, case.midline)]
        place = f"{side}, {_ZONE[lang][geometry.zone(b.box, case.height)]}"
        if place not in found:
            found.append(place)
    if len(found) == 1:
        return found[0]
    return _join([f"({p})" for p in found], lang)


def _by_label(boxes: list[FusedBox]) -> dict[str, list[FusedBox]]:
    return {
        f: [b for b in boxes if b.label == f] for f in FINDINGS if any(b.label == f for b in boxes)
    }


def _answer(
    case: ImageCase, kind: str, asked: str | None, lang: Lang, min_readers: int
) -> VlmAnswer:
    idn = lang == "id"
    present = [b for b in case.truth.boxes if b.label in case.truth.present(min_readers)]
    boxes = [b for b in present if asked is None or b.label == asked]
    if not boxes:
        if asked:
            text = f"Tidak, tidak tampak {asked}." if idn else f"No, {asked} is not seen."
            why = (
                f"Tidak ada area pada citra ini yang menunjukkan {asked}."
                if idn
                else f"No area of this image shows {asked}."
            )
        elif kind == "How_many":
            text = (
                "Tidak ada temuan; jumlahnya nol."
                if idn
                else "There are no findings; the count is zero."
            )
            why = "Tidak ada kelainan yang ditandai." if idn else "No abnormality is marked."
        else:
            text = "Tidak ada kelainan yang tampak." if idn else "No abnormality is seen."
            why = "Tidak ada kelainan yang ditandai." if idn else "No abnormality is marked."
        return VlmAnswer(status="tidak_ada", jawaban=text, alasan=why, temuan_id=[])

    groups = _by_label(boxes)
    located = [f"{label} ({_places(case, group, lang)})" for label, group in groups.items()]
    detail = f"Terlihat {_join(located, lang)}." if idn else f"Visible: {_join(located, lang)}."
    if kind in ("Is_there", "Yes_No"):
        text = f"Ya, tampak {asked}." if idn else f"Yes, {asked} is seen."
    elif kind == "Where":
        place = _places(case, boxes, lang)
        text = f"{asked} terletak di {place}." if idn else f"{asked} is located at {place}."
    elif kind == "What":
        names = _join(list(groups), lang)
        text = f"Tampak {names}." if idn else f"{names} can be seen."
    elif kind == "Which":
        order = ("kanan", "kiri", "tengah")
        seen = {geometry.patient_side(b.box, case.width, case.midline) for b in boxes}
        sides = _join([_SIDE[lang][s] for s in order if s in seen], lang)
        text = (
            f"Kelainan tampak di {sides} pasien."
            if idn
            else f"Abnormality is seen at {sides} of the patient."
        )
    elif kind == "How_many":
        parts = _join([f"{len(g)} {label}" for label, g in groups.items()], lang)
        text = (
            f"Terdapat {len(boxes)} temuan: {parts}."
            if idn
            else f"Findings counted: {len(boxes)} ({parts})."
        )
    else:
        raise ValueError(f"unknown question type {kind}")
    return VlmAnswer(status="ada", jawaban=text, alasan=detail, temuan_id=cite(case, boxes))


def build_rows(cases: Mapping[str, ImageCase], config: BuildConfig = BuildConfig()) -> list[VqaRow]:
    rng = random.Random(config.seed)
    ids = sorted(cases)
    present = {i: cases[i].truth.present(config.min_readers) for i in ids}
    normal = [i for i in ids if cases[i].truth.is_normal]
    rows: list[VqaRow] = []

    def add(image: str, kind: str, asked: str | None, stratum: Stratum) -> None:
        variant = rng.randrange(len(QUESTIONS["id"][kind]))  # drawn without looking at the answer
        for lang in config.langs:
            rows.append(
                VqaRow(
                    key=f"{image}|{kind}|{asked or '-'}",
                    image_id=image,
                    lang=lang,
                    type=kind,
                    asked=asked,
                    question=QUESTIONS[lang][kind][variant].format(f=asked),
                    target=_answer(cases[image], kind, asked, lang, config.min_readers),
                    stratum=stratum,
                )
            )

    for finding in FINDINGS:
        yes = [i for i in ids if finding in present[i]]
        # Nobody marked it, yet the image is abnormal: the hard negatives.
        hard = [
            i for i in ids if not cases[i].truth.is_normal and finding in cases[i].truth.absent()
        ]
        for kind, ratio in (
            ("Is_there", 1.0),
            ("Yes_No", 1.0),
            ("Where", config.where_negative_ratio),
        ):
            for image in yes:
                add(image, kind, finding, "present")
            n_no = min(round(len(yes) * ratio), len(hard) + len(normal))
            n_hard = min(max((n_no + 1) // 2, n_no - len(normal)), len(hard))
            for image in rng.sample(hard, n_hard):
                add(image, kind, finding, "absent_abnormal")
            for image in rng.sample(normal, n_no - n_hard):
                add(image, kind, finding, "normal")

    abnormal = [i for i in ids if present[i]]
    for kind in ("What", "Which", "How_many"):
        for image in abnormal:
            add(image, kind, None, "present")
        for image in rng.sample(normal, min(len(normal), len(abnormal))):
            add(image, kind, None, "normal")
    rng.shuffle(rows)
    return rows


def summarise(rows: list[VqaRow]) -> dict:
    """Aggregates only."""
    one = [r for r in rows if r.lang == rows[0].lang] if rows else []
    asked = [r for r in one if r.asked]
    ada = [r for r in one if r.target.status == "ada"]
    return {
        "rows": dict(Counter(r.lang for r in rows)),
        "by_type": {
            t: dict(Counter(r.stratum for r in one if r.type == t))
            for t in sorted({r.type for r in one})
        },
        "yes_share_by_finding": {
            f: round(sum(r.target.status == "ada" for r in g) / len(g), 3)
            for f in FINDINGS
            if (g := [r for r in asked if r.asked == f and r.type in ("Is_there", "Yes_No")])
        },
        "ada_rows_without_citation": sum(not r.target.temuan_id for r in ada),
        "ada_rows": len(ada),
    }
