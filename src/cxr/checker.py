"""Contract C: does MedGemma's answer agree with the detector? Plain code, no model.

Two cases go beyond the table in the handoff (see docs/decisions.md):

* The answer is ``ada`` without a usable citation although the detector DID find the class.
  "lokasi tidak ditemukan detektor" would be false there, so the flag is "perlu ditinjau".
* The answer names one side and every cited box is on the other side: "perlu ditinjau".
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from cxr.contracts import DetectorOutput, Finding, VlmAnswer, parse_vlm_answer
from cxr.labels import mentioned_findings

DISCLAIMER = "Prototipe riset. Bukan untuk diagnosis. Hasil harus ditinjau dokter."
FLAG_NOT_LOCATED = "lokasi tidak ditemukan detektor"
FLAG_REVIEW = "perlu ditinjau"

Reason = Literal[
    "not_located",
    "not_cited",
    "detector_disagrees",
    "side_mismatch",
    "model_unsure",
]


class CheckedAnswer(BaseModel):
    """Contract C."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: Literal["ok", "error"]
    answer: VlmAnswer | None
    boxes: list[Finding]
    flag: str | None
    flag_reason: Reason | None
    dropped_ids: list[str]
    disclaimer: str = DISCLAIMER


def _named_sides(text: str) -> set[str]:
    return {s for s in ("kanan", "kiri") if re.search(rf"\b{s}\b", text, re.IGNORECASE)}


def check(answer: VlmAnswer, detector: DetectorOutput, question: str) -> CheckedAnswer:
    """``detector`` must already be cut at the operating threshold."""
    asked = mentioned_findings(question)
    by_id = {f.id: f for f in detector.findings}
    relevant = [f for f in detector.findings if not asked or f.label in asked]

    cited_ids = list(dict.fromkeys(answer.temuan_id))
    cited = [by_id[i] for i in cited_ids if i in by_id and (not asked or by_id[i].label in asked)]
    kept = {f.id for f in cited}
    dropped = [i for i in cited_ids if i not in kept]

    boxes: list[Finding] = []
    flag: str | None = None
    reason: Reason | None = None

    if answer.status == "ada":
        if cited:
            boxes = cited
            named = _named_sides(answer.jawaban)
            if len(named) == 1 and not any(f.side in named | {"tengah"} for f in cited):
                flag, reason = FLAG_REVIEW, "side_mismatch"
        elif relevant:
            flag, reason = FLAG_REVIEW, "not_cited"
        else:
            flag, reason = FLAG_NOT_LOCATED, "not_located"
    elif answer.status == "tidak_ada":
        dropped = cited_ids  # a "no" has nothing to point at
        if relevant:
            boxes, flag, reason = relevant, FLAG_REVIEW, "detector_disagrees"
    else:
        dropped = cited_ids
        flag, reason = FLAG_REVIEW, "model_unsure"

    return CheckedAnswer(
        state="ok",
        answer=answer.model_copy(update={"temuan_id": [f.id for f in cited]})
        if answer.status == "ada"
        else answer.model_copy(update={"temuan_id": []}),
        boxes=boxes,
        flag=flag,
        flag_reason=reason,
        dropped_ids=dropped,
    )


def answer_and_check(
    generate: Callable[[int], str], detector: DetectorOutput, question: str, max_tries: int = 2
) -> CheckedAnswer:
    """Call ``generate(attempt)`` and retry once on invalid JSON. Never guesses an answer."""
    for attempt in range(max_tries):
        parsed = parse_vlm_answer(generate(attempt))
        if parsed is not None:
            return check(parsed, detector, question)
    return CheckedAnswer(
        state="error", answer=None, boxes=[], flag=None, flag_reason=None, dropped_ids=[]
    )
