"""The one place where MedGemma's prompt is built, for training and for inference."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence

from cxr.contracts import DetectorOutput, Finding, VlmAnswer, dump_vlm_answer
from cxr.description import PARTS
from cxr.geometry import px_to_prompt
from cxr.labels import mentioned_findings
from cxr.question import read

SYSTEM = (
    "Anda adalah asisten riset untuk membaca foto rontgen dada frontal. "
    "Sebuah detektor memberi daftar temuan dengan ID, sisi pasien, zona, dan kotak "
    "[y0, x0, y1, x1] berskala 0 sampai 1000. Detektor bisa keliru, jadi periksa gambarnya.\n"
    "Jawab hanya dengan satu objek JSON, tanpa teks lain, dengan bentuk ini:\n"
    '{"status": "...", "jawaban": "...", "alasan": "...", "temuan_id": [...]}\n'
    "- status: ada bila kelainan yang ditanyakan tampak pada gambar, tidak_ada bila tidak tampak, "
    "tidak_yakin bila gambar tidak cukup jelas.\n"
    "- jawaban: satu kalimat lengkap yang langsung menjawab pertanyaan.\n"
    "- alasan: satu atau dua kalimat tentang apa yang terlihat pada gambar.\n"
    '- temuan_id: ID dari daftar yang mendukung jawaban, misalnya ["F1"], atau [].\n'
    "Jangan menulis koordinat atau skor. 'Kanan' dan 'kiri' selalu berarti sisi pasien. "
    "Tulis jawaban dan alasan dalam bahasa pertanyaan."
)
# Every answer begins like this (``dump_vlm_answer``), so the model only has to go on from here.
# Without it, MedGemma as published writes a list of objects.
BEGINNING = '{"status":'
# When the boxes have decided (``cxr.decision``), MedGemma only goes on from ``"alasan": "``.
EXPLAIN = (
    "Status dan jawaban sudah ditentukan dari kotak detektor. Tulis hanya alasannya: satu atau dua "
    "kalimat tentang tanda yang terlihat pada gambar."
)
NO_DETECTIONS = "Temuan detektor: tidak ada."

# For questions that the boxes cannot answer (``cxr.question``). Plain sentences instead of JSON.
# Short and without a list: MedGemma as published reads a longer instruction back to the doctor.
FREE = (
    "Anda membantu dokter yang sedang melihat satu foto rontgen dada frontal. Jawab hanya yang "
    "ditanyakan, singkat dan langsung, paling banyak tiga kalimat. 'Kanan' dan 'kiri' berarti sisi "
    "pasien. Bila ditanya tentang hal yang tidak terlihat pada foto rontgen, misalnya hasil "
    "laboratorium, umur, atau riwayat pasien, katakan bahwa itu tidak bisa diketahui dari foto "
    "ini dan sebutkan pemeriksaan yang diperlukan. Sebut kelainan pada foto hanya bila ada dalam "
    "daftar temuan detektor. Diagnosis pasti, kegawatan, dan pengobatan adalah keputusan dokter. "
    "Bila tidak yakin, katakan tidak yakin."
)
# When the question or the app wants to know what MedGemma itself sees. Told to name only what is in
# the list of findings, it answered "tidak ada temuan yang menunjukkan pneumonia" about a photo on
# which it does see one. The findings are only a hint here, which spares many false alarms on
# healthy photos (docs/models.md).
# Told only that right and left are the patient's, it put the shadow of a pneumonia on the wrong
# side.
READER = (
    "Anda dokter radiologi yang membaca satu foto rontgen dada frontal. Sisi kiri gambar adalah "
    "sisi kanan pasien, dan sisi kanan gambar adalah sisi kiri pasien. Selalu tulis sisi pasien."
)
LOOK = (
    f"{READER} Lihat sendiri fotonya. Jawab dalam bahasa Indonesia, paling banyak tiga kalimat, "
    "dengan istilah laporan radiologi."
)
# The classifier scores the whole photo and cannot say why or where, so MedGemma looks for signs.
# Asked which signs would fit, it found some for a wrong suspicion as often as for a right one
# (docs/models.md). So it is asked first whether there are any.
SIGNS = (
    "Pemeriksaan lain menduga {names}, dan dugaan itu bisa salah.\n\nPertanyaan: Apakah tanda "
    "{names} terlihat pada foto ini? Bila ya, sebutkan tandanya dan letaknya. Bila tidak, katakan "
    "tidak terlihat."
)
# Begun like this it says first what it sees. Left alone it began with "Tidak ada pneumonia" and
# then described one, or answered an Indonesian question in English.
LOOK_BEGINS = "Pada foto ini"
# Asked for the "letak dan bentuk kelainan" too, it found a shadow on 12 of 19 healthy photos.
DESCRIBE = (
    "Deskripsikan apa yang terlihat pada foto ini, dengan satu sampai tiga kalimat lengkap untuk "
    "setiap bagian:\n" + "\n".join(f"{name}:" for name in PARTS.values())
)
DESCRIPTION_BEGINS = f"{PARTS['lungs']}:"
# Textbook facts. Without them MedGemma puts the lungs in the middle of the chest (docs/models.md).
FACTS = (
    "Fakta dasar: di tengah dada, di antara kedua paru, ada jantung, aorta, trakea, dan tulang "
    "belakang; di bawah paru ada diafragma, yaitu otot pernapasan utama, lalu hati di sisi kanan "
    "dan lambung di sisi kiri. Apeks jantung mengarah ke kiri. Pada foto rontgen udara tampak "
    "hitam, sedangkan cairan, jaringan padat, dan tulang tampak lebih putih."
)
GENERALLY = (
    "Ini pertanyaan pengetahuan umum, bukan tentang foto seorang pasien. Jawab langsung dalam "
    "kalimat biasa, tanpa daftar dan tanpa nomor."
)
# Textbook differences between findings that are easily mixed up, for questions that name both. By
# itself MedGemma said that atelectasis lets more radiation through (docs/models.md).
DIFFERENCES = {
    frozenset({"Consolidation", "Atelectasis"}): (
        "pada konsolidasi alveoli terisi cairan atau sel dan volume paru kurang lebih tetap; pada "
        "atelektasis bagian paru mengempis, volumenya berkurang, dan struktur di sekitarnya dapat "
        "tertarik ke arahnya; keduanya tampak lebih putih"
    ),
    frozenset({"Consolidation", "Infiltration"}): (
        "infiltrat adalah istilah umum untuk bercak putih yang batasnya tidak jelas; konsolidasi "
        "adalah area putih yang lebih padat karena alveoli terisi cairan atau sel"
    ),
    frozenset({"Consolidation", "Lung Opacity"}): (
        "opasitas adalah istilah umum untuk area paru yang tampak lebih putih, apa pun sebabnya; "
        "konsolidasi adalah salah satu sebabnya, yaitu alveoli yang terisi cairan atau sel"
    ),
    frozenset({"ILD", "Pulmonary fibrosis"}): (
        "penyakit paru interstisial adalah kelompok banyak penyakit pada jaringan di antara "
        "alveoli; fibrosis paru adalah jaringan parut yang menetap di paru dan dapat menjadi "
        "akibat dari sebagian penyakit itu"
    ),
    frozenset({"Pleural effusion", "Pleural thickening"}): (
        "efusi pleura adalah cairan di rongga pleura, biasanya terkumpul di bagian bawah dan dapat "
        "berpindah bila posisi pasien berubah; penebalan pleura adalah selaput pleura yang "
        "menebal, sering karena jaringan parut, dan tidak berpindah"
    ),
    frozenset({"Nodule/Mass"}): (
        "nodul dan massa dibedakan hanya dari ukurannya, yaitu nodul berdiameter paling besar 3 cm "
        "dan massa lebih dari 3 cm; keduanya bercak padat di paru"
    ),
}
_COMPARES = re.compile(r"\b(?:per)?beda(?:an|nya)?\b|\bmembedakan\b|\bdiffer", re.IGNORECASE)
_THIS_ONE = re.compile(r"\b(?:ini|itu|tersebut|pasien|this|that|patient)\b", re.IGNORECASE)
_ENGLISH = re.compile(r"\b(?:what|which|where|how|why|is|are|does|the|can)\b", re.IGNORECASE)


def beginning(decided: VlmAnswer | None) -> str:
    if decided is None:
        return BEGINNING
    whole = dump_vlm_answer(decided.model_copy(update={"alasan": ""}))
    return whole[: whole.rindex('", "temuan_id"')]


def findings_block(detector: DetectorOutput) -> str:
    if not detector.findings:
        return NO_DETECTIONS
    lines = ["Temuan detektor:"]
    for f in detector.findings:
        box = px_to_prompt(f.box_xyxy_px, detector.width, detector.height)
        lines.append(
            f"{f.id}: {f.label}, skor {f.score:.2f}, sisi {f.side}, zona {f.zone}, kotak {box}"
        )
    return "\n".join(lines)


def _pointed_text(about: Sequence[Finding]) -> str:
    listed = "; ".join(f"{f.label} (sisi {f.side}, zona {f.zone})" for f in about)
    return (
        f"Dokter menunjuk {listed} pada foto. Nama dan letaknya sudah diketahui dokter, "
        "jadi jangan diulang. Jawab tentang temuan itu saja: apa artinya, seperti apa tampaknya, "
        "atau apa penyebabnya, sesuai pertanyaan. Tulis dalam kalimat, tanpa daftar.\n\n"
    )


def _given(detector: DetectorOutput, suspected: Collection[str]) -> str:
    found = [f"{f.label} (sisi {f.side}, zona {f.zone})" for f in detector.findings]
    listed = f"Temuan pemeriksaan otomatis, bisa keliru: {'; '.join(found) or 'tidak ada'}."
    return f"{listed} Kemungkinan lain: {', '.join(sorted(suspected))}." if suspected else listed


def _asked(question: str) -> str:
    language = "\nAnswer in English." if _ENGLISH.search(question) else ""
    return f"Pertanyaan: {question.strip()}{language}"


def free_text(
    question: str,
    detector: DetectorOutput,
    about: Sequence[Finding] = (),
) -> str:
    """Without scores and coordinates: MedGemma would repeat them. Asked about some boxes it does
    not hear of the others, unless the question names them, because it would explain those too."""
    asked = _asked(question)
    named = mentioned_findings(question)
    if not about and read(question).general_knowledge and not _THIS_ONE.search(question):
        # With the findings it answers "tidak dapat ditentukan dari foto ini".
        fact = DIFFERENCES.get(frozenset(named)) if _COMPARES.search(question) else None
        return f"{GENERALLY}{f' Fakta: {fact}.' if fact else ''}\n\n{asked}"
    subject = {f.label for f in about} | named
    findings = [f for f in detector.findings if not about or f.label in subject]
    found = [f"{f.label} (sisi {f.side}, zona {f.zone})" for f in findings]
    listed = f"Temuan detektor: {'; '.join(found)}." if found else NO_DETECTIONS
    pointed = _pointed_text(about) if about else ""
    return f"{listed}\n\n{pointed}{asked}"


def user_text(question: str, detector: DetectorOutput | None, decided: bool = False) -> str:
    """``detector=None`` is the image-only condition (Phase 3 and run R4)."""
    asked = f"Pertanyaan: {question.strip()}" + (f"\n\n{EXPLAIN}" if decided else "")
    return asked if detector is None else f"{findings_block(detector)}\n\n{asked}"


def _conversation(images: Sequence, system: str, text: str) -> list[dict]:
    """For the model's own chat template, pictures first."""
    return [
        {"role": "system", "content": [{"type": "text", "text": system}]},
        {
            "role": "user",
            "content": [
                *({"type": "image", "image": image} for image in images),
                {"type": "text", "text": text},
            ],
        },
    ]


def messages(
    image, question: str, detector: DetectorOutput | None, decided: bool = False
) -> list[dict]:
    return _conversation([image], SYSTEM, user_text(question, detector, decided))


def free_messages(
    image,
    question: str,
    detector: DetectorOutput,
    about: Sequence[Finding] = (),
    suspected: Collection[str] = (),
) -> list[dict]:
    """``about``: boxes that the question points to. ``suspected``: findings without a box. A
    question for the boxes only comes here to have such a suspicion explained."""
    asked = read(question)
    if not about and asked.for_boxes:
        names = sorted(n for n in suspected if not asked.labels or n in asked.labels)
        text = f"{_given(detector, ())} {SIGNS.format(names=' dan '.join(names))}"
        return _conversation([image], LOOK, text)
    if not about and asked.doubt == "look":
        text = f"{_given(detector, suspected)}\n\nPertanyaan: {question.strip()}"
        return _conversation([image], LOOK, text)
    text = free_text(question, detector, about)
    return _conversation([image], f"{FREE} {FACTS}", text)


def free_beginning(question: str, about: Sequence[Finding] = ()) -> str:
    asked = read(question)
    return LOOK_BEGINS if not about and (asked.for_boxes or asked.doubt == "look") else ""


def description_messages(
    image, detector: DetectorOutput, suspected: Collection[str] = ()
) -> list[dict]:
    return _conversation([image], READER, f"{_given(detector, suspected)}\n\n{DESCRIBE}")


def _parts(text: str) -> list[str]:
    return [p.strip().lower() for p in re.split(r"[.:\n]", text)]


def echoes(text: str) -> bool:
    """The model reads its instruction back instead of answering. ``FACTS`` may be an answer, and
    so may words from the middle of a sentence: "Itu tidak bisa diketahui dari foto ini"."""
    said = [p for p in _parts(text) if len(p.split()) >= 5]
    return any(own.startswith(p) for p in said for own in _parts(f"{FREE} {LOOK}"))


def before_echo(text: str) -> str:
    """What the model said by itself before it began to read back its instruction."""
    if not echoes(text):
        return text
    own = []
    for sentence in re.split(r"(?<=[.!?:\n])\s*", text):
        if echoes(sentence):
            break
        own.append(sentence)
    return " ".join(own)
