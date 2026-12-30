"""The one place where MedGemma's prompt is built, for training and for inference."""

from __future__ import annotations

from cxr.contracts import DetectorOutput, VlmAnswer, dump_vlm_answer
from cxr.geometry import px_to_prompt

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


def user_text(question: str, detector: DetectorOutput | None, decided: bool = False) -> str:
    """``detector=None`` is the image-only condition (Phase 3 and run R4)."""
    asked = f"Pertanyaan: {question.strip()}" + (f"\n\n{EXPLAIN}" if decided else "")
    return asked if detector is None else f"{findings_block(detector)}\n\n{asked}"


def messages(
    image, question: str, detector: DetectorOutput | None, decided: bool = False
) -> list[dict]:
    """The conversation for the model's own chat template, picture first."""
    return [
        {"role": "system", "content": [{"type": "text", "text": SYSTEM}]},
        {
            "role": "user",
            "content": [
                {"type": "image", "image": image},
                {"type": "text", "text": user_text(question, detector, decided)},
            ],
        },
    ]
