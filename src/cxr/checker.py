"""Contract C: does what MedGemma says agree with the boxes? Plain code, no model.

``respond`` is what the app uses. For questions about findings the boxes decide (``cxr.decision``)
and MedGemma only gives the reason, which is flagged when it says something else than the boxes.
Other questions MedGemma answers freely, in its own sentences (``free``). The app always says so.
Such an answer is flagged when it names a finding without a box or denies one with a box, and when
the question asks for a claim about the patient, for treatment or for urgency (``cxr.question``).

``check`` is for answers where MedGemma decides, which only ``cxr.vlm.evaluate`` still measures.
These cases go beyond the table in the handoff
(see docs/decisions.md):

* The answer is ``ada`` without a usable citation although the detector DID find the class.
  "lokasi tidak ditemukan detektor" would be false there, so the flag is "perlu ditinjau".
* The answer or its reason names one side and every cited box is on the other side, or
  "atas" when every cited box is "bawah" and the reverse: "perlu ditinjau".
* The answer or its reason names a finding that no cited box shows: "perlu ditinjau".
* The status and the answer's own words say the opposite of each other: "perlu ditinjau". This comes
  first, because then it is not known what the model means.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict

from cxr.contracts import (
    Classification,
    ClassScore,
    DetectorOutput,
    Finding,
    VlmAnswer,
    parse_free_answer,
    parse_vlm_answer,
)
from cxr.decision import Decision, HitRate, Hits, decide
from cxr.labels import mentioned_findings
from cxr.question import Question, read

DISCLAIMER = "Prototipe riset. Bukan untuk diagnosis. Hasil harus ditinjau dokter."
FLAG_NOT_LOCATED = "lokasi tidak ditemukan detektor"
FLAG_REVIEW = "perlu ditinjau"

Reason = Literal[
    "contradicts_itself",
    "not_located",
    "not_cited",
    "detector_disagrees",
    "finding_mismatch",
    "side_mismatch",
    "zone_mismatch",
    "model_unsure",
    "explanation_disagrees",
    "possible",
    "cannot_judge",
    "not_checked",
    "unsupported",
    "denies_box",
    "advice",
]


class CheckedAnswer(BaseModel):
    """Contract C."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: Literal["ok", "error"]
    answer: VlmAnswer | None
    free: str | None = None  # instead of ``answer``: MedGemma's own sentences
    boxes: list[Finding]
    flag: str | None
    flag_reason: Reason | None
    dropped_ids: list[str]
    decided_by: Literal["boxes", "model"] = "model"
    hit_rates: list[HitRate] = []
    hints: list[ClassScore] = []  # suspected by the classifier, without a box
    disclaimer: str = DISCLAIMER


_CLAUSE = re.compile(r"[.;,]|\b(?:tetapi|tapi|namun|but)\b", re.IGNORECASE)
_YES = re.compile(r"\s*(?:ya|ada|yes)\b", re.IGNORECASE)
_NEGATION = re.compile(r"\b(?:tidak|tanpa|bukan|no|not|without)\b", re.IGNORECASE)
_ALL_CLEAR = re.compile(
    r"\b(?:tidak|tanpa)\s+(?:(?:ada|tampak|terlihat|terdapat|ditemukan)\s+)?(?:kelainan|abnormal)"
    r"|(?<!tidak )\bnormal\b",
    re.IGNORECASE,
)


def _claimed_findings(text: str) -> set[str]:
    """Findings a text says are there. Clauses with a negation are left out."""
    return {
        label
        for clause in _CLAUSE.split(text)
        if not _NEGATION.search(clause)
        for label in mentioned_findings(clause)
    }


def _denied_findings(text: str) -> set[str]:
    return {
        label
        for clause in _CLAUSE.split(text)
        if _NEGATION.search(clause)
        for label in mentioned_findings(clause)
    }


def _contradicts_itself(answer: VlmAnswer, asked: set[str]) -> bool:
    """``ada`` with a text that only denies, or ``tidak_ada`` with a text that affirms."""
    first = next((c for c in _CLAUSE.split(answer.jawaban) if c.strip()), "")
    denied = _NEGATION.search(first) is not None
    claimed = _claimed_findings(answer.jawaban)
    if answer.status == "ada":
        return denied and not claimed
    if answer.status == "tidak_ada":
        # "Tidak, tetapi tampak kardiomegali" is no contradiction when effusion was asked for.
        return not denied and bool(_YES.match(first) or (claimed & asked if asked else claimed))
    return False


def _named(words: tuple[str, str], text: str) -> set[str]:
    return {w for w in words if re.search(rf"\b{w}\b", text, re.IGNORECASE)}


def _contradicted(words: tuple[str, str], texts: tuple[str, ...], actual: set[str]) -> bool:
    """One text names exactly one of the two words and every box says the other.

    "tengah" borders on both, so it contradicts neither.
    """
    return any(
        len(named := _named(words, text)) == 1 and not actual & (named | {"tengah"})
        for text in texts
    )


def _mismatch(answer: VlmAnswer, cited: list[Finding]) -> Reason | None:
    """Does what the text says fit the boxes it cites? The most serious problem first."""
    texts = (answer.jawaban, answer.alasan)
    claimed = set().union(*map(_claimed_findings, texts))
    if claimed - {f.label for f in cited}:
        return "finding_mismatch"
    if _contradicted(("kanan", "kiri"), texts, {f.side for f in cited}):
        return "side_mismatch"
    if _contradicted(("atas", "bawah"), texts, {f.zone for f in cited}):
        return "zone_mismatch"
    return None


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
            reason = _mismatch(answer, cited)
            flag = FLAG_REVIEW if reason else None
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
    if _contradicts_itself(answer, asked):
        flag, reason = FLAG_REVIEW, "contradicts_itself"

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


_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_THIS_PICTURE = re.compile(
    r"\b(?:foto|gambar|citra|rontgen|dada|pasien)\s+ini\b|\bthis\s+(?:\w+\s+)?(?:image|patient|x-ray)\b",
    re.IGNORECASE,
)
# "Umur tidak dapat ditentukan dari foto ini" claims nothing about the patient.
_DECLINES = re.compile(
    r"\btidak\s+(?:dapat|bisa|mungkin)\s+(?:di)?(?:me\w+|ketahui|tentukan|lihat|nilai|pastikan)\b"
    r"|\b(?:cannot|can't|not possible to|unable to)\b",
    re.IGNORECASE,
)
_URGENT = re.compile(r"\b(?:gawat|darurat|segera|mengancam|emergency|urgent\w*)\b", re.IGNORECASE)


def _free_problem(text: str, detector: DetectorOutput, question: Question) -> Reason | None:
    """Does a free answer fit the boxes? In an answer about medicine in general, only what it says
    about this picture counts: "efusi dapat disebabkan oleh pneumonia" claims nothing."""
    parts = _SENTENCE.split(text)
    if question.general_knowledge:
        parts = [p for p in parts if _THIS_PICTURE.search(p)]
    claimed = set().union(*map(_claimed_findings, parts))
    denied = set().union(*map(_denied_findings, parts))
    there = {f.label for f in detector.findings}
    if (denied & there) - claimed:
        return "denies_box"
    if claimed - there:
        return "unsupported"
    if _URGENT.search(text):
        return "advice"
    declined = question.doubt == "not_checked" and _DECLINES.search(parts[0] if parts else "")
    return None if declined else question.doubt


def _free(
    generate: Callable[[int], str], detector: DetectorOutput, question: str, max_tries: int
) -> CheckedAnswer:
    said = next(filter(None, (parse_free_answer(generate(n)) for n in range(max_tries))), None)
    problem = _free_problem(said, detector, read(question)) if said else None
    return CheckedAnswer(
        state="ok" if said else "error",
        answer=None,
        free=said,
        boxes=[],
        flag=FLAG_REVIEW if problem else None,
        flag_reason=problem,
        dropped_ids=[],
    )


def _reason_problem(decision: Decision, reason: str, detector: DetectorOutput) -> Reason | None:
    """Does MedGemma's reason fit what the boxes decided? The most serious problem first."""
    claimed, there = _claimed_findings(reason), {f.label for f in decision.boxes}
    if decision.answer.status == "ada":
        clear = decision.asked and _ALL_CLEAR.search(reason)
        if (_denied_findings(reason) & there) - claimed or (clear and not claimed & there):
            return "explanation_disagrees"
    elif claimed & decision.asked or (claimed and not decision.asked):
        return "explanation_disagrees"
    if claimed - {f.label for f in detector.findings}:
        return "finding_mismatch"
    if there and _contradicted(("kanan", "kiri"), (reason,), {f.side for f in decision.boxes}):
        return "side_mismatch"
    if there and _contradicted(("atas", "bawah"), (reason,), {f.zone for f in decision.boxes}):
        return "zone_mismatch"
    return None


def _decided(decision: Decision, reason: str, detector: DetectorOutput) -> CheckedAnswer:
    if decision.answer.status == "tidak_yakin":
        problem: Reason | None = "possible" if decision.hints else "cannot_judge"
    else:
        problem = _reason_problem(decision, reason, detector)
    return CheckedAnswer(
        state="ok",
        answer=decision.answer.model_copy(update={"alasan": reason}),
        boxes=decision.boxes,
        flag=FLAG_REVIEW if problem else None,
        flag_reason=problem,
        dropped_ids=[],
        decided_by="boxes",
        hit_rates=decision.hit_rates,
        hints=decision.hints,
    )


def respond(
    generate: Callable[[int, VlmAnswer | None], str],
    detector: DetectorOutput,
    question: str,
    hits: Hits,
    classes: Classification | None = None,
    max_tries: int = 2,
) -> CheckedAnswer:
    """``generate(attempt, decided)`` is MedGemma. With ``decided`` it only adds the reason, with
    ``None`` it answers freely.

    Without a valid reason the answer of the boxes still stands. When the boxes cannot judge,
    MedGemma is not asked: its reason would sound like an answer. Nor does it hear about what only
    the classifier suspects, because it should describe what is in the boxes.
    """
    decision = decide(question, detector, hits, classes)
    if decision is None:
        return _free(lambda n: generate(n, None), detector, question, max_tries)
    if decision.answer.status == "tidak_yakin":
        return _decided(decision, "", detector)
    boxes_only = decide(question, detector, hits).answer
    for attempt in range(max_tries):
        parsed = parse_vlm_answer(generate(attempt, boxes_only))
        if parsed is not None:
            return _decided(decision, parsed.alasan.strip(), detector)
    return _decided(decision, "", detector)
