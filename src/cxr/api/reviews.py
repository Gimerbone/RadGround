"""The doctor's version of the findings. Every save is a new file; nothing is overwritten."""

from __future__ import annotations

import os
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from cxr import geometry
from cxr.contracts import DetectorOutput
from cxr.labels import FINDINGS

StudyId = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Note = Annotated[str, Field(max_length=4000)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ReviewFinding(_Strict):
    id: Annotated[str, Field(pattern=r"^D[1-9]\d*$")]
    label: Literal[FINDINGS]  # type: ignore[valid-type]
    box_xyxy_px: tuple[float, float, float, float]
    side: geometry.Side
    zone: geometry.Zone
    note: Note = ""
    ai_id: str | None = None


class _Content(_Strict):
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    midline_px: float | None = None
    status: Literal["draft", "final"]
    reviewer: str = Field(default="", max_length=100)
    note: Note = ""
    findings: list[ReviewFinding] = Field(default_factory=list, max_length=200)
    ai: DetectorOutput | None = None

    @model_validator(mode="after")
    def _consistent(self):
        if self.midline_px is not None and not 0 < self.midline_px < self.width:
            raise ValueError("midline is outside the image")
        if self.status == "final" and not self.reviewer.strip():
            raise ValueError("a final review needs a reviewer")
        ids = [f.id for f in self.findings]
        if len(ids) != len(set(ids)):
            raise ValueError("finding IDs must be unique")
        for f in self.findings:
            geometry.check_box(f.box_xyxy_px, self.width, self.height)
            if f.side != geometry.patient_side(f.box_xyxy_px, self.width, self.midline_px):
                raise ValueError(f"{f.id}: side does not match the box")
            if f.zone != geometry.zone(f.box_xyxy_px, self.height):
                raise ValueError(f"{f.id}: zone does not match the box")
        if self.ai and (self.ai.width, self.ai.height) != (self.width, self.height):
            raise ValueError("the detector output belongs to another image size")
        origins = [f.ai_id for f in self.findings if f.ai_id is not None]
        known = {f.id for f in self.ai.findings} if self.ai else set()
        if len(origins) != len(set(origins)) or not set(origins) <= known:
            raise ValueError("ai_id must point to one detector finding, once")
        return self


class ReviewInput(_Content):
    base_revision: int = Field(ge=0)


class Review(_Content):
    study_id: StudyId
    revision: int = Field(ge=1)
    saved_at: datetime


class Conflict(Exception):
    def __init__(self, current: Review | None) -> None:
        self.current = current


class ReviewStore:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._lock = threading.Lock()

    def latest(self, study_id: str) -> Review | None:
        files = list((self.folder / study_id).glob("[0-9]*.json"))
        if not files:
            return None
        newest = max(files, key=lambda p: int(p.stem))
        return Review.model_validate_json(newest.read_text(encoding="utf-8"))

    def save(self, study_id: str, new: ReviewInput) -> Review:
        with self._lock:
            current = self.latest(study_id)
            if new.base_revision != (current.revision if current else 0):
                raise Conflict(current)
            review = Review(
                **new.model_dump(exclude={"base_revision"}),
                study_id=study_id,
                revision=new.base_revision + 1,
                saved_at=datetime.now(UTC),
            )
            folder = self.folder / study_id
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{review.revision:06d}.json"
            partial = folder / f"{uuid.uuid4().hex}.partial"
            with partial.open("w", encoding="utf-8") as f:
                f.write(review.model_dump_json(indent=1))
                f.flush()
                os.fsync(f.fileno())
            try:
                if target.exists():  # rename replaces silently outside Windows
                    raise FileExistsError
                partial.rename(target)
            except FileExistsError:  # another service process was faster
                partial.unlink()
                raise Conflict(self.latest(study_id)) from None
            return review
