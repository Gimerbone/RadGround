"""Contracts A (detector) and B (MedGemma) from the handoff, section 3."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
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


def dump_vlm_answer(answer: VlmAnswer) -> str:
    """The one serialisation used for training targets, so parse and dump cannot drift."""
    return json.dumps(answer.model_dump(), ensure_ascii=False)
