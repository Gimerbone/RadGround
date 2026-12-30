"""Contracts A (detector) and B (MedGemma) from the handoff, section 3, and D (classifier)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from cxr import geometry
from cxr.labels import FINDINGS

FindingId = Annotated[str, Field(pattern=r"^F[1-9]\d*$")]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Finding(_Strict):
    id: FindingId
    label: Literal[FINDINGS]  # type: ignore[valid-type]
    score: float = Field(ge=0, le=1)
    box_xyxy_px: tuple[float, float, float, float]
    side: geometry.Side
    zone: geometry.Zone


class DetectorOutput(_Strict):
    """Contract A. ``side`` and ``zone`` must agree with the box."""

    image_id: str
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    midline_px: float | None = None  # patient midline; None means the picture's centre
    detector: str | None = Field(default=None, max_length=200)  # version that found this
    findings: list[Finding] = Field(default_factory=list)

    @model_validator(mode="after")
    def _consistent(self) -> DetectorOutput:
        ids = [f.id for f in self.findings]
        if len(ids) != len(set(ids)):
            raise ValueError("finding IDs must be unique")
        if self.midline_px is not None and not 0 < self.midline_px < self.width:
            raise ValueError("midline is outside the image")
        for f in self.findings:
            geometry.check_box(f.box_xyxy_px, self.width, self.height)
            if f.side != geometry.patient_side(f.box_xyxy_px, self.width, self.midline_px):
                raise ValueError(f"{f.id}: side does not match the box")
            if f.zone != geometry.zone(f.box_xyxy_px, self.height):
                raise ValueError(f"{f.id}: zone does not match the box")
        return self


def build_detector_output(
    image_id: str,
    width: int,
    height: int,
    detections: Sequence[tuple[str, float, Sequence[float]]],
    midline: float | None = None,
) -> DetectorOutput:
    """Build Contract A from ``(label, calibrated score, xyxy px)``, highest score first."""
    ordered = sorted(detections, key=lambda d: (-d[1], d[0], tuple(d[2])))
    findings = []
    for number, (label, score, raw_box) in enumerate(ordered, start=1):
        box = geometry.clip_box(raw_box, width, height)
        findings.append(
            Finding(
                id=f"F{number}",
                label=label,
                score=score,
                box_xyxy_px=box,
                side=geometry.patient_side(box, width, midline),
                zone=geometry.zone(box, height),
            )
        )
    return DetectorOutput(
        image_id=image_id, width=width, height=height, midline_px=midline, findings=findings
    )


class ClassScore(_Strict):
    """What the classifier says about one finding."""

    label: Literal[FINDINGS]  # type: ignore[valid-type]
    score: float = Field(ge=0, le=1)  # calibrated: of pictures with this score, so many have it
    limit: float = Field(ge=0, le=1)  # above it, a finding without a box is "possible"
    possible: bool
    right: int = Field(ge=0)  # when tested, so many of ...
    hints: int = Field(gt=0)  # ... these "possible" were right


class Classification(_Strict):
    """Contract D. A second opinion on the whole picture. It cannot say where a finding is."""

    image_id: str
    classifier: str = Field(min_length=1, max_length=200)
    findings: list[ClassScore]

    @model_validator(mode="after")
    def _consistent(self) -> Classification:
        if tuple(f.label for f in self.findings) != FINDINGS:
            raise ValueError("every finding must be there once, in the usual order")
        for f in self.findings:
            if f.right > f.hints or (f.possible and f.score <= f.limit):
                raise ValueError(f"{f.label}: the numbers contradict each other")
        return self


def build_classification(
    classifier: str,
    scores: Mapping[str, float],
    limits: Mapping[str, float],
    tested: Mapping[str, Sequence[int]],
    detector: DetectorOutput,
) -> Classification:
    """``tested``: finding -> (right hints, all hints). Only a finding without a box is a hint."""
    boxed = {f.label for f in detector.findings}
    return Classification(
        image_id=detector.image_id,
        classifier=classifier,
        findings=[
            ClassScore(
                label=f,
                score=scores[f],
                limit=limits[f],
                possible=scores[f] > limits[f] and f not in boxed,
                right=tested[f][0],
                hints=tested[f][1],
            )
            for f in FINDINGS
        ],
    )


class VlmAnswer(_Strict):
    """Contract B. MedGemma cites IDs and never writes coordinates."""

    status: Literal["ada", "tidak_ada", "tidak_yakin"]
    jawaban: str = Field(min_length=1)
    alasan: str
    temuan_id: list[str]


_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def parse_vlm_answer(text: str) -> VlmAnswer | None:
    """Strict parse of the model's text. ``None`` means invalid, and is never repaired."""
    stripped = text.strip()
    fenced = _FENCE.match(stripped)
    try:
        answer = VlmAnswer.model_validate(json.loads(fenced.group(1) if fenced else stripped))
    except (json.JSONDecodeError, ValidationError, RecursionError):
        return None
    return answer if answer.jawaban.strip() else None


FREE_SENTENCES = 3
_END_OF_FREE = re.compile(r"\n\s*\n|```|\n\s*[\[{]")
_SENTENCE = re.compile(r"[^\s](?:.*?)[.!?][\"')]*(?=\s|$)")


def _free_sentences(text: str) -> tuple[list[str], str]:
    """The whole sentences of the first paragraph, each once, and what comes after them."""
    said = _END_OF_FREE.split(text.strip(), maxsplit=1)[0]
    said = " ".join(re.sub(r"^\s*[-*]\s+|[*#`]", "", said, flags=re.MULTILINE).split())
    found = list(_SENTENCE.finditer(said))
    rest = said[found[-1].end() :] if found else said
    return list(dict.fromkeys(m.group() for m in found)), rest.strip()


def free_answer_ended(text: str) -> bool:
    """MedGemma as published goes on after its answer: with lists of boxes, or the same again."""
    count = len(_SENTENCE.findall(" ".join(text.split())))
    return count >= FREE_SENTENCES or bool(_END_OF_FREE.search(text.lstrip()))


def parse_free_answer(text: str) -> str | None:
    """At most three plain sentences. One that was cut off is left out."""
    sentences, rest = _free_sentences(text)
    return " ".join(sentences[:FREE_SENTENCES]) or rest or None


def dump_vlm_answer(answer: VlmAnswer) -> str:
    """The one serialisation used for training targets, so parse and dump cannot drift."""
    return json.dumps(answer.model_dump(), ensure_ascii=False)
