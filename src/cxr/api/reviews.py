"""What doctors save: their version of the findings, and what they call urgent.

Every save is a new file; nothing is overwritten.
"""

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


class _Priorities(_Strict):
    set_by: str = Field(max_length=100)
    levels: dict[Literal[FINDINGS], Literal["high", "medium", "low"]]  # type: ignore[valid-type]


class PrioritiesInput(_Priorities):
    base_revision: int = Field(ge=0)

    @model_validator(mode="after")
    def _signed(self):
        if not self.set_by.strip():
            raise ValueError("priorities need the name of the doctor who set them")
        return self


class Priorities(_Priorities):
    revision: int = Field(ge=0)
    saved_at: datetime | None


NO_PRIORITIES = Priorities(revision=0, saved_at=None, set_by="", levels={})


class Conflict(Exception):
    def __init__(self, current: BaseModel | None) -> None:
        self.current = current


class Revisions[T: (Review, Priorities)]:
    """Numbered JSON files in one folder per key."""

    def __init__(self, folder: Path, kind: type[T]) -> None:
        self.folder, self.kind = folder, kind
        self._lock = threading.Lock()

    def latest(self, key: str) -> T | None:
        files = list((self.folder / key).glob("[0-9]*.json"))
        if not files:
            return None
        newest = max(files, key=lambda p: int(p.stem))
        return self.kind.model_validate_json(newest.read_text(encoding="utf-8"))

    def save(self, key: str, new: ReviewInput | PrioritiesInput, **more) -> T:
        with self._lock:
            current = self.latest(key)
            if new.base_revision != (current.revision if current else 0):
                raise Conflict(current)
            stored = self.kind(
                **new.model_dump(exclude={"base_revision"}),
                **more,
                revision=new.base_revision + 1,
                saved_at=datetime.now(UTC),
            )
            folder = self.folder / key
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{stored.revision:06d}.json"
            partial = folder / f"{uuid.uuid4().hex}.partial"
            with partial.open("w", encoding="utf-8") as f:
                f.write(stored.model_dump_json(indent=1))
                f.flush()
                os.fsync(f.fileno())
            try:
                if target.exists():  # rename replaces silently outside Windows
                    raise FileExistsError
                partial.rename(target)
            except FileExistsError:  # another service process was faster
                partial.unlink()
                raise Conflict(self.latest(key)) from None
            return stored
