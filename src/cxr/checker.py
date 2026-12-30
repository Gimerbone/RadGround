"""Contract C: the one answer the app shows. Plain code, no model.

Three models work on a picture, and nobody should have to know. The boxes and the classifier decide
the verdict (``cxr.decision``). MedGemma adds sentences to it, and only those that fit are kept: a
sentence is dropped when it repeats the verdict, contradicts a box, or names or denies something
that the boxes cannot confirm. So the text never says something else than its heading.

Questions that are not about findings MedGemma answers freely (verdict ``general``), and the same
rule applies to every sentence about this picture. Only when it is asked for something that the
boxes do not know, such as pneumonia, may it name what it sees without a box: then its own look is
the answer, and the note asks the reader to confirm it. A question can also point to boxes on the
screen: then the text begins with what these boxes are (``cxr.pointing``).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from cxr.contracts import (
    Classification,
    DetectorOutput,
    Finding,
    VlmAnswer,
    parse_free_answer,
    parse_vlm_answer,
)
from cxr.decision import CONFIRM, Decision, Hits, Verdict, decide, rules_out
from cxr.labels import mentioned_findings, starts_with_finding, without_findings
from cxr.pointing import asks_if_right, describe
from cxr.question import ILLNESS, Question, read

DISCLAIMER = "Prototipe riset. Bukan untuk diagnosis. Hasil harus ditinjau dokter."

GENERAL = "Ini jawaban umum dari AI dan bisa salah."
ABOUT_BOX = "Penjelasan AI bisa salah."
IMPRESSION = "Ini kesan AI dari foto. Mohon dikonfirmasi pada foto dan data klinis pasien."
NOT_SEEN = "Tidak terlihatnya tanda belum menyingkirkan temuan ini."
SIGNS = "Tanda dan letaknya adalah kesan AI. Mohon dikonfirmasi pada foto dan data klinis pasien."
UNCONFIRMED = "AI tidak bisa memastikan apakah kotaknya benar, jadi periksa sendiri fotonya."
ADVICE = "Kegawatan, pengobatan, dan pemeriksaan lanjutan adalah keputusan dokter."


class CheckedAnswer(BaseModel):
    """Contract C. ``text`` and ``note`` are shown as one paragraph."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: Verdict | Literal["general"] | None  # None: no usable answer
    text: str
    note: str  # what the answer is worth
    warn: bool  # the reader has to look for themselves
    boxes: list[Finding]  # what the answer rests on
    disclaimer: str = DISCLAIMER


_CLAUSE = re.compile(r"[.;]|\b(?:tetapi|tapi|namun|but)\b", re.IGNORECASE)
NEGATION = re.compile(r"\b(?:tidak|tanpa|bukan|no|not|without)\b", re.IGNORECASE)
# After a comma these begin something new. Without them a list goes on: "tidak ada efusi, nodul,
# atau konsolidasi yang terlihat" denies all three.
_NEW = re.compile(
    r"(?<!yang )\b(?:tampak|terlihat|terdapat|ada|ditemukan|menunjukkan|kanan|kiri|atas|bawah"
    r"|zona|lobus|is|are|shows?|seen|there|right|left|upper|lower)\b",
    re.IGNORECASE,
)


_OR = re.compile(r"\s*(?:atau|maupun|or|nor)\b", re.IGNORECASE)


def _by_negation(text: str) -> tuple[set[str], set[str]]:
    """Findings a text says are there, and findings it says are not."""
    claimed: set[str] = set()
    denied: set[str] = set()
    for clause in _CLAUSE.split(text):
        negated = False
        for part in clause.split(","):
            goes_on = _OR.match(part) or not _NEW.search(part)
            negated = bool(NEGATION.search(part)) or (negated and goes_on)
            (denied if negated else claimed).update(mentioned_findings(part))
    return claimed, denied


def claimed_findings(text: str) -> set[str]:
    return _by_negation(text)[0]


def denied_findings(text: str) -> set[str]:
    return _by_negation(text)[1]


def _named(words: tuple[str, str], text: str) -> set[str]:
    return {w for w in words if re.search(rf"\b{w}\b", text, re.IGNORECASE)}


def contradicted(words: tuple[str, str], text: str, actual: set[str]) -> bool:
    """The text names exactly one of the two words and every box says the other.

    "tengah" borders on both, so it contradicts neither.
    """
    return len(named := _named(words, text)) == 1 and not actual & (named | {"tengah"})


_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_THIS_PICTURE = re.compile(
    r"\b(?:foto|gambar|citra|rontgen|dada|pasien)\s+ini\b|\bthis\s+(?:\w+\s+)?(?:image|patient|x-ray)\b",
    re.IGNORECASE,
)
_THIS_BOX = re.compile(r"\b(?:area|daerah|kotak|lokasi|tampak|terlihat|here)\b", re.IGNORECASE)
# The verdict says this already, together with what it is worth.
_NOTHING = re.compile(
    r"\b(?:tidak|tanpa)\b.{0,60}\b(?:kelainan|abnormal\w*|temuan|tanda|tanda-tanda|patologi\w*)\b"
    r"|(?<!tidak )(?<!dari )(?<!dari ukuran )(?<!dari batas )\bnormal\b"
    r"|\b(?:bersih|jernih|sehat|wajar)\b|\bno\b.{0,60}\b(?:abnormal|finding)"
    r"|\b(?:clear|healthy|unremarkable)\b",
    re.IGNORECASE,
)
# Said without a name, but not of a picture on which nothing was found.
_SIGN = re.compile(
    r"abnormal|kelainan|bayangan|selubung|opa[ck]|membesar|pembesaran|melebar|pelebaran|tumpul"
    r"|cairan|menebal|penebalan|kabur|peningkatan|gelap|lesi|opaci|enlarged|blunt|fluid|shadow",
    re.IGNORECASE,
)
_ILLNESS = re.compile(rf"\b(?:{ILLNESS})\b", re.IGNORECASE)
# "Umur tidak dapat ditentukan dari foto ini" claims nothing about the patient.
_DECLINES = re.compile(
    r"\btidak\s+(?:dapat|bisa|mungkin)\s+(?:di)?(?:me\w+|ketahui|tentukan|lihat|nilai|pastikan)\b"
    r"|\b(?:cannot|can't|not possible to|unable to)\b",
    re.IGNORECASE,
)
# Before a list, or a piece of one: "... meliputi:", "Pneumonia 2."
_LIST = re.compile(r":$|(?:^|\s)\d{1,2}[.)]$")
# Says two opposite things of one place: "area putih yang lebih gelap".
_BLACK_WHITE = re.compile(
    r"\bputih\s+(?:yang|atau)\s+(?:lebih\s+)?(?:gelap|hitam)\b"
    r"|\b(?:gelap|hitam)\s+(?:yang|atau)\s+(?:lebih\s+)?putih\b",
    re.IGNORECASE,
)
# What is dense looks white on an X-ray. MedGemma finds the right place and then writes "yang tampak
# sebagai area yang lebih gelap": the clause goes, the finding stays.
_DENSE = re.compile(
    r"\b(?:infiltra\w*|konsolidasi|opasitas|opacity|perselubungan|pneumoni\w*|efusi|massa|nodul)\b",
    re.IGNORECASE,
)
_DARK = re.compile(
    r"\s*,?\s*(?:\b(?:yang|dan)\s+)?(?:(?:di)?(?:tampak|terlihat|tandai)\s+)?(?:(?:sebagai|dengan)\s+)?"
    r"(?:adanya\s+)?(?:(?:area|daerah|bagian|bayangan)\s+)?(?:yang\s+)?(?:tampak\s+)?"
    r"lebih\s+(?:gelap|hitam)\b(?:(?!\s(?:pada|di)\b)[^,.;])*",
    re.IGNORECASE,
)
# The reader does not need to know what the app is made of.
_INNER_WORDS = re.compile(r"\bdete[kc]tor\b", re.IGNORECASE)


def in_plain_words(text: str) -> str:
    """MedGemma sometimes begins an Indonesian word with the Turkish capital I."""
    return _INNER_WORDS.sub("AI", text).replace("\u0130", "I")


def without_dark(sentence: str) -> str:
    """Without the clause that calls a dense finding dark."""
    return _DARK.sub("", sentence) if _DENSE.search(sentence) else sentence


# Without them nothing is left of "Temuan ini menunjukkan nodul pada sisi kiri, zona atas".
_PLACE_WORDS = re.compile(
    r"\b(?:temuan|ini|itu|tersebut|adalah|merupakan|yaitu|ada|terdapat|terletak|berada|tampak"
    r"|terlihat|ditemukan|menunjukkan|adanya|atau|pada|di|dan|yang|dengan|sisi|zona|bagian|area|daerah|kotak|foto|rontgen|dada|frontal|pasien"
    r"|kanan|kiri|tengah|garis|atas|bawah|jelas|the|this|is|a|an|in|on|of|finding|side|zone|right"
    r"|left|middle|upper|lower|shows?|seen)\b|[\W\d_]+",
    re.IGNORECASE,
)
_PLACE = re.compile(r"\b(?:sisi|zona|side|zone)\b", re.IGNORECASE)
_URGENT = re.compile(r"\b(?:gawat|darurat|segera|mengancam|emergency|urgent\w*)\b", re.IGNORECASE)


def _fits(sentence: str, detector: DetectorOutput, hits: Hits) -> bool:
    """Does a sentence about this picture agree with its boxes?"""
    claimed, denied = claimed_findings(sentence), denied_findings(sentence)
    there = {f.label for f in detector.findings}
    if claimed - there or not all(rules_out(label, detector, hits) for label in denied):
        return False
    of_these = [f for f in detector.findings if f.label in claimed]
    return not (
        of_these
        and (
            contradicted(("kanan", "kiri"), sentence, {f.side for f in of_these})
            or contradicted(("atas", "bawah"), sentence, {f.zone for f in of_these})
        )
    )


def suspicions(classes: Classification | None) -> frozenset[str]:
    return frozenset(c.label for c in classes.findings if c.possible) if classes else frozenset()


def suits(sentence: str, detector: DetectorOutput, suspected: frozenset[str]) -> bool:
    """May MedGemma say this about what it sees itself? It may name what has no box, but not deny
    what has one, or what the classifier suspects, and not move it elsewhere."""
    seen = {f.label for f in detector.findings} | suspected
    if denied_findings(sentence) & (seen | {"Pneumothorax"}):  # nothing here can rule that out
        return False
    claimed = claimed_findings(sentence)
    of_these = [f for f in detector.findings if f.label in claimed]
    return not of_these or not (
        contradicted(("kanan", "kiri"), sentence, {f.side for f in of_these})
        or contradicted(("atas", "bawah"), sentence, {f.zone for f in of_these})
    )


def _explains(sentence: str, decision: Decision, detector: DetectorOutput, hits: Hits) -> bool:
    """Can MedGemma's sentence stand next to the verdict?"""
    if _NOTHING.search(sentence) or _ILLNESS.search(sentence):
        return False
    if not _fits(sentence, detector, hits):
        return False
    if decision.verdict == "not_found":
        return not (_SIGN.search(sentence) and not NEGATION.search(sentence))
    if claimed_findings(sentence):
        return True
    return not (
        contradicted(("kanan", "kiri"), sentence, {f.side for f in decision.boxes})
        or contradicted(("atas", "bawah"), sentence, {f.zone for f in decision.boxes})
    )


def _drifts(sentence: str, subject: set[str], others: set[str]) -> bool:
    """Only about the other boxes, or only what the first line says already: name and place.

    "Cardiomegaly adalah pembesaran jantung" names it twice and explains the word.
    """
    named, (rest, times) = mentioned_findings(sentence), without_findings(sentence)
    if named & others and not named & subject:
        return True
    known = _PLACE.search(sentence) or any(n.lower() in sentence.lower() for n in subject)
    explains = times > 1 and starts_with_finding(sentence)
    return bool(known) and not explains and not _PLACE_WORDS.sub("", rest)


def _suits_box(sentence: str, about: Sequence[Finding]) -> bool:
    """Not "tidak tampak kelainan di sini", and not another place than that of the boxes."""
    return not (
        _NOTHING.search(sentence)
        or contradicted(("kanan", "kiri"), sentence, {f.side for f in about})
        or contradicted(("atas", "bawah"), sentence, {f.zone for f in about})
    )


def _general(
    generate: Callable[[int], str],
    detector: DetectorOutput,
    question: Question,
    hits: Hits,
    max_tries: int,
    about: Sequence[Finding] = (),
    suspected: frozenset[str] = frozenset(),
) -> CheckedAnswer:
    """In an answer about medicine in general only what it says about this picture is compared:
    "efusi dapat disebabkan oleh pneumonia" claims nothing."""
    # What the doctor drew counts like what the AI found.
    drawn = [
        f.model_copy(update={"id": f"F{n}"})
        for n, f in enumerate([*detector.findings, *about], start=1)
    ]
    known = detector.model_copy(update={"findings": drawn})
    subject = {f.label for f in about} | question.labels
    others = {f.label for f in detector.findings} - subject
    said: list[str] = []
    for attempt in range(max_tries):
        for sentence in _SENTENCE.split(parse_free_answer(generate(attempt)) or ""):
            of_books = question.general_knowledge and not (
                _THIS_PICTURE.search(sentence) or (about and _THIS_BOX.search(sentence))
            )
            if question.doubt == "look" and not about:
                sentence = without_dark(sentence)
                right = suits(sentence, known, suspected) and not sentence.endswith("?")
            else:
                right = _fits(sentence, known, hits) and (not about or _suits_box(sentence, about))
            if _LIST.search(sentence) or _BLACK_WHITE.search(sentence):
                continue
            if about and _drifts(sentence, subject, others):
                continue
            if sentence and (of_books or right):
                said.append(sentence)
        if said:
            break
    text = in_plain_words(" ".join(dict.fromkeys(said)))
    if question.doubt == "advice" or _URGENT.search(text):
        note, warn = ADVICE, True
    elif said and question.doubt == "look" and not _DECLINES.search(said[0]):
        note, warn = IMPRESSION, True
    else:
        note, warn = (ABOUT_BOX if about else GENERAL) if said else "", False
    if about:
        first, worth = describe(about, detector, question.labels, hits)
        text, note = " ".join([*first, *filter(None, [text])]), f"{worth} {note}".strip()
    elif not said:
        return CheckedAnswer(verdict=None, text="", note="", warn=False, boxes=[])
    return CheckedAnswer(verdict="general", text=text, note=note, warn=warn, boxes=list(about))


def _named_by(seen: Sequence[str], decision: Decision, question: Question) -> list[str]:
    """The sentences of the description that name what is asked for, at the place asked for."""
    return [
        s
        for s in seen
        if (claimed := claimed_findings(s))
        and (not decision.asked or claimed & decision.asked)
        and not (question.side and contradicted(("kanan", "kiri"), s, {question.side}))
        and not (question.height and contradicted(("atas", "bawah"), s, {question.height}))
    ]


def _signs(
    generate: Callable[[int], str],
    detector: DetectorOutput,
    suspected: frozenset[str],
    named: Sequence[str],
    max_tries: int,
) -> list[str]:
    """What MedGemma sees that could fit a suspicion of the classifier. It may say that it sees
    nothing of the kind, unless the description on the screen (``named``) does see it. It may not
    put it on the other side than the description either."""
    described = suspected & claimed_findings(" ".join(named))
    sides = {side for side in ("kanan", "kiri") if re.search(rf"\b{side}\b", " ".join(named))}
    for attempt in range(max_tries):
        said = []
        for sentence in _SENTENCE.split(parse_free_answer(generate(attempt)) or ""):
            plain = in_plain_words(without_dark(sentence))
            if not plain or plain.endswith("?") or _LIST.search(plain) or _URGENT.search(plain):
                continue
            if _BLACK_WHITE.search(plain) or not suits(plain, detector, frozenset()):
                continue
            if described and NEGATION.search(plain):  # "tidak terlihat tanda tersebut"
                continue
            if not (sides and contradicted(("kanan", "kiri"), plain, sides)):
                said.append(plain)
        if said:
            return list(dict.fromkeys(said))
    return []


def _decided(decision: Decision, more: list[str]) -> CheckedAnswer:
    first, *rest = decision.says
    return CheckedAnswer(
        verdict=decision.verdict,
        text=" ".join([first, *more, *rest]),
        note=decision.note,
        warn=decision.verdict in ("possible", "cannot_judge"),
        boxes=decision.boxes,
    )


def respond(
    generate: Callable[[int, VlmAnswer | None], str],
    detector: DetectorOutput,
    question: str,
    hits: Hits,
    classes: Classification | None = None,
    max_tries: int = 2,
    about: Sequence[Finding] = (),
    seen: Sequence[str] = (),
) -> CheckedAnswer:
    """``generate(attempt, decided)`` is MedGemma. With ``decided`` it only adds the reason, with
    ``None`` it answers freely. ``about``: the boxes that the question points to.

    Without a valid reason the verdict still stands. When the boxes cannot judge, MedGemma is not
    asked: its reason would sound like an answer. Asked about a finding that only the classifier
    suspects, it looks for signs that would fit. It does not hear of such a suspicion when there is
    a box, because then it should describe what is in the box.

    ``seen``: the sentences of the description on the screen (``cxr.description``). When they name
    what is asked for, the answer must not say that nothing was found.
    """
    decision = None if about else decide(question, detector, hits, classes)
    if decision is None:
        asked = read(question)
        if about and asked.doubt != "advice" and asks_if_right(question):
            says, worth = describe(about, detector, asked.labels, hits)
            note = f"{worth} {UNCONFIRMED}".strip()
            return CheckedAnswer(
                verdict="general", text=" ".join(says), note=note, warn=True, boxes=list(about)
            )
        return _general(
            lambda n: generate(n, None),
            detector,
            asked,
            hits,
            max_tries,
            about,
            suspicions(classes),
        )
    named = [] if decision.boxes else _named_by(seen, decision, read(question))
    if decision.verdict == "possible" and decision.asked:
        found = frozenset(h.label for h in decision.hints)
        signs = _signs(lambda n: generate(n, None), detector, found, named, max_tries)
        if signs := signs or named:
            unseen = f"{NOT_SEEN} " if NEGATION.search(" ".join(signs)) else ""
            note = f"{decision.note.removesuffix(CONFIRM)}{unseen}{SIGNS}"
            checked = _decided(decision, signs)
            return checked.model_copy(update={"note": note})
    if named:
        says = decision.says if decision.hints else []
        note = decision.note if decision.hints else IMPRESSION
        return CheckedAnswer(
            verdict="possible", text=" ".join([*says, *named]), note=note, warn=True, boxes=[]
        )
    if decision.verdict in ("possible", "cannot_judge"):
        return _decided(decision, [])
    told = decide(question, detector, hits).answer
    for attempt in range(max_tries):
        parsed = parse_vlm_answer(generate(attempt, told))
        if parsed is not None:
            reason = _SENTENCE.split(parsed.alasan.strip())
            fitting = [s for s in reason if s and _explains(s, decision, detector, hits)]
            return _decided(decision, list(dict.fromkeys(fitting)))
    return _decided(decision, [])
