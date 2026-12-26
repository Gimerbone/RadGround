"""The one place where MedGemma's prompt is built, for training and for inference."""

from __future__ import annotations

from cxr.contracts import DetectorOutput
from cxr.geometry import px_to_prompt

SYSTEM = (
    "Anda adalah asisten riset untuk membaca foto rontgen dada frontal. "
    "Sebuah detektor memberi daftar temuan dengan ID, sisi pasien, zona, dan kotak "
    "[y0, x0, y1, x1] berskala 0 sampai 1000. Detektor bisa keliru, jadi periksa gambarnya. "
    "Jawab hanya dengan satu objek JSON dengan kunci status, jawaban, alasan, temuan_id. "
    "status adalah ada, tidak_ada, atau tidak_yakin. "
    "temuan_id hanya berisi ID dari daftar yang mendukung jawaban, atau daftar kosong. "
    "Jangan menulis koordinat. 'Kanan' dan 'kiri' selalu berarti sisi pasien. "
    "Tulis jawaban dan alasan dalam bahasa pertanyaan."
)
NO_DETECTIONS = "Temuan detektor: tidak ada."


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


def user_text(question: str, detector: DetectorOutput | None) -> str:
    """``detector=None`` is the image-only condition (Phase 3 and run R4)."""
    asked = f"Pertanyaan: {question.strip()}"
    return asked if detector is None else f"{findings_block(detector)}\n\n{asked}"
