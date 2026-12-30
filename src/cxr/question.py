"""What does a question ask about? Plain code, no model.

* About one of the 14 findings, or about anything abnormal, perhaps in one region: the boxes answer
  (``cxr.decision``).
* About anything else, for example an organ or a blood value: MedGemma answers freely.
* About something that may be on this photo but is not one of the 14, for example pneumonia or a
  broken rib (``look``): MedGemma looks at the photo itself and says what it sees.

A question about "anything abnormal" is only for the boxes when every one of its words is known
here. "Apakah kelainan kadar lemak dalam darah dapat diketahui dari foto ini?" has the word
"kelainan" too, but the boxes know nothing about blood. A word that is missing here costs little:
MedGemma answers, its answer is compared with the boxes, and the app says that it is not from them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from cxr.labels import FINDINGS, mentioned_findings

PLEURA = frozenset({"Pleural effusion", "Pleural thickening", "Pneumothorax"})
MIDDLE = frozenset({"Aortic enlargement", "Cardiomegaly"})
# Calcification and "other lesion" can be in the lung or outside. Here they count as lung: a box too
# many is seen by the doctor, one that is left out is not.
REGIONS: dict[str, frozenset[str]] = {
    "parenkim paru": frozenset(FINDINGS) - PLEURA - MIDDLE,
    "paru": frozenset(FINDINGS) - MIDDLE,
    "pleura": PLEURA,
    "mediastinum": MIDDLE,
}


def _words(text: str) -> re.Pattern[str]:
    return re.compile(rf"\b(?:{text})\b", re.IGNORECASE)


_LUNG = r"paru(?:-paru|2)?(?:nya)?|lungs?|pulmo(?:nary)?"
_REGIONS = (  # the longest first: what is read is taken out of the question
    ("parenkim paru", _words(rf"paren[ck]h?[iy]m\w*(?:\s+(?:{_LUNG}))?|lung\s+paren\w+")),
    ("pleura", _words(r"(?:rongga\s+)?pleura\w*|(?:sudut|sinus)\s+[ck]osto[a-z]+")),
    ("mediastinum", _words(r"mediastin\w*")),
    ("Cardiomegaly", _words(r"jantung(?:nya)?|cor|heart|cardiac")),
    ("Aortic enlargement", _words(r"aorta(?:nya)?|aortic")),
    ("paru", _words(_LUNG)),
)
# Other ways to ask for a finding. Not in cxr.labels, which also reads what MedGemma writes.
_ALSO_CALLED = (
    (
        "Cardiomegaly",
        _words(r"(?:jantung(?:nya)?|heart)\b.{0,30}\b(?:mem)?(?:besar|bengkak|enlarged|big)"),
    ),
    (
        "Aortic enlargement",
        _words(r"aorta(?:nya)?\b.{0,30}\b(?:membesar|melebar|lebar|besar|dilat\w+)"),
    ),
    ("Pleural effusion", _words(r"efusi(?!\s+peri[ck]ard)|(?<!pericardial )effusions?")),
    ("Pulmonary fibrosis", _words(r"fibrosis|fibrotik|fibrotic")),
    ("Pneumothorax", _words(r"pneumoth?ora[kx]s?|pneumothoraks")),
    ("Calcification", _words(r"pengapuran|calcifications?")),
    ("Infiltration", _words(r"infiltrates?")),
    ("Lung Opacity", _words(r"opacities|perselubungan")),
    ("Nodule/Mass", _words(r"nodules|masses")),
)
_GENERAL = _words(
    r"(?:ke)?abnormal\w*|kelainan(?:nya)?|temuan(?:nya)?|normal|sehat|lesi|gangguan|masalah"
    r"|bermasalah|patologi\w*|kondisi(?:nya)?|keadaan(?:nya)?|findings?|healthy|lesions?|problems?"
    r"|condition|terkena|affected"
)
_DESCRIBE = re.compile(
    r"^\s*(?:tolong\s+|coba\s+)?(?:jelaskan|gambarkan|deskripsikan|bagaimana|describe|how\b)"
    r"|^\s*apa\s+(?:saja\s+)?(?:yang\s+)?(?:terlihat|tampak|nampak)\b"
    r"|^\s*what\s+(?:is|can\s+be)\s+(?:seen|visible)\b",
    re.IGNORECASE,
)
_KNOWN = frozenset(
    """
    apa apakah ada adakah saja yang mana manakah berapa banyak jumlah di pada dalam dari ke dan atau
    juga serta ini itu tersebut foto citra gambar hasil rontgen ronsen rontgennya radiografi x ray
    x-ray xray toraks thorax torak dada pasien tampak terlihat kelihatan nampak terdapat ditemukan
    terdeteksi teridentifikasi dilihat diketahui dideteksi menunjukkan menunjukan memperlihatkan
    berada letak letaknya lokasi lokasinya posisi sisi bagian daerah area zona lobus lapang lapangan
    kanan kiri atas bawah tengah kedua dua semua seluruh keseluruhan bilateral secara umum tolong
    mohon coba sebutkan jelaskan gambarkan deskripsikan tunjukkan bagaimana seperti terkena
    mengalami memiliki mempunyai punya sesuatu suatu sebuah tidak bukan ya tanda tanda-tanda dok
    dokter bisa dapat sama sekali masih benar dengan ukuran bentuk
    is are there any what which where how many the a an of in on at this that these image photo
    picture scan chest radiograph patient does do show shows shown visible seen see identified
    present located location position side part area zone lobe field fields left right upper lower
    middle both all number signs sign look looks have has it and or to can be describe
    """.split()
)
# About a disease or a finding in general, not about what this picture shows.
_KNOWLEDGE = _words(
    r"apa\s+itu|arti(?:nya)?|definisi|pengertian|maksud(?:nya)?|penyebab(?:nya)?|menyebabkan"
    r"|disebabkan|kenapa|mengapa|gejala(?:nya)?|komplikasi(?:nya)?|risiko(?:nya)?|perbedaan|beda(?:nya)?"
    r"|membedakan|cara|pencegahan|mencegah|menular|why|causes?|caused|symptoms?|means?|meaning"
    r"|differences?|risks?|what\s+is\s+(?:an?\s+)?(?=\w+\s*\?*$)"
)
# "Mengapa ada kemungkinan fibrosis?" is about this photo, "mengapa fibrosis terjadi?" is not.
_WHY_HERE = re.compile(
    r"\b(?:mengapa|kenapa|why)\b.*\b(?:kemungkinan|di?duga|dugaan|dicurigai|curiga|kecurigaan"
    r"|ditemukan|terdeteksi|ditandai|disebut|dikatakan|foto\s+ini|pasien\s+ini|suspected|possible"
    r"|likely|this\s+(?:image|photo|patient|x-ray))\b",
    re.IGNORECASE,
)
_ADVICE = _words(
    r"gawat|kegawatan|darurat|urgen\w*|segera|parah|keparahan|(?:ber)?bahaya(?:nya)?|prioritas"
    r"|obat\w*|(?:peng|meng|di)obat\w*|terapi(?:nya)?|(?:di)?operasi|(?:di)?rawat|perawatan|tindakan"
    r"|penanganan(?:nya)?|ditangani|prognosis(?:nya)?|sembuh|meninggal|emergency|urgent|sever\w+"
    r"|treat\w*|surgery|dangerous|sebaiknya|disarankan|rekomendasi(?:nya)?|saran(?:nya)?|should"
)
# About the patient's life or blood. Asked to look for it, MedGemma talks about the lungs instead.
_NOT_ON_A_PHOTO = _words(
    r"(?:pe|me)?rokok|smok\w*|riwayat|umur(?:nya)?|usia(?:nya)?|tua|muda|nama(?:nya)?|alergi|hamil"
    r"|diabetes|gula|kolesterol|lemak|darah|hipertensi|tensi|demam|batuk|nyeri|sesak|age|old|young"
    r"|history|allerg\w*|pregnant|blood|cholesterol|fever|cough\w*|pain"
)
_CAN_IT_BE_SEEN = re.compile(
    r"\b(?:dapat|bisa(?:kah)?|dapatkah|mungkin(?:kah)?|can|could|possible)\b.*\b(?:diketahui|dilihat"
    r"|terlihat|dinilai|dideteksi|terdeteksi|didiagnosis|ditentukan|diukur|dibaca|mengetahui|melihat"
    r"|menilai|mendeteksi|known|seen|detected?|diagnosed?|measured?|assessed|show)\b",
    re.IGNORECASE,
)
_YES_OR_NO = re.compile(
    r"^\s*(?:tolong\s+)?(?:\w+kah|ada|is|are|does|do|has|have)\b|\bada\s+(?:atau\s+)?tidak\b",
    re.IGNORECASE,
)
ILLNESS = (
    r"patah\s+tulang(?:\s+\w*rusuk)?|fraktur|fractures?|emfisema|emphysema|edema(?:\s+paru)?|hernia"
    r"|s[ck]oliosis|pneumoni\w+|tuber[ck]ulosis|tbc?|kanker|cancer|tumou?r|bron[ck]h?itis|asma|asthma"
    r"|covid(?:-19)?|kavitas|cavity|kista|cysts?|selang|kateter|catheter|alat\s+pacu\s+jantung"
    r"|pacemaker|benda\s+asing|efusi\s+peri[ck]ard\w*|gagal\s+jantung|heart\s+failure"
)
_OUTSIDE = _words(ILLNESS)
_ABOUT_ILLNESS = _words(rf"penyakit(?:nya)?|diagnos\w*|(?:men)?derita|diderita|disease|{ILLNESS}")
_SIDES = {"kanan": _words("kanan|right"), "kiri": _words("kiri|left")}
_HEIGHTS = {"atas": _words("atas|upper|apeks|apex"), "bawah": _words("bawah|lower|basal|basis")}

Doubt = Literal["advice", "look"]


@dataclass(frozen=True)
class Question:
    """``for_boxes`` with neither ``findings`` nor ``regions``: about anything abnormal."""

    for_boxes: bool
    findings: frozenset[str] = frozenset()
    regions: tuple[str, ...] = ()
    side: str | None = None
    height: str | None = None
    outside: tuple[str, ...] = ()  # asked along with a finding, but unknown to the boxes
    general_knowledge: bool = False  # not about this picture
    doubt: Doubt | None = None  # why a free answer needs a warning whatever it says

    @property
    def labels(self) -> frozenset[str]:
        """Empty: all of them."""
        return self.findings.union(*(REGIONS[r] for r in self.regions))


def _only(places: dict[str, re.Pattern[str]], text: str) -> str | None:
    named = [name for name, pattern in places.items() if pattern.search(text)]
    return named[0] if len(named) == 1 else None


def _known(word: str) -> bool:
    return word in _KNOWN or re.sub(r"(?:nya|kah|lah)$", "", word) in _KNOWN


def read(question: str) -> Question:
    side, height = _only(_SIDES, question), _only(_HEIGHTS, question)
    knowledge = bool(_KNOWLEDGE.search(question)) and not _WHY_HERE.search(question)
    advice = bool(_ADVICE.search(question))
    named = mentioned_findings(question)
    named |= {label for label, pattern in _ALSO_CALLED if pattern.search(question)}
    if named and not knowledge and not advice:
        outside = tuple(dict.fromkeys(m.group().lower() for m in _OUTSIDE.finditer(question)))
        return Question(True, frozenset(named), (), side, height, outside)

    rest, places = question, []
    for name, pattern in _REGIONS:
        if pattern.search(rest):
            places.append(name)
            rest = pattern.sub(" ", rest)
    general = _GENERAL.search(rest) or _DESCRIBE.search(rest)
    words = re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", _GENERAL.sub(" ", rest).lower())
    if general and not named and all(map(_known, words)):
        findings = frozenset(p for p in places if p in FINDINGS)
        return Question(True, findings, tuple(p for p in places if p in REGIONS), side, height)

    doubt: Doubt | None = None
    if advice:
        doubt = "advice"
    elif not (knowledge or _CAN_IT_BE_SEEN.search(question) or _NOT_ON_A_PHOTO.search(question)):
        if _YES_OR_NO.search(question) or _ABOUT_ILLNESS.search(question):
            doubt = "look"
    return Question(False, side=side, height=height, general_knowledge=knowledge, doubt=doubt)
