"""Writes contracts.json (for the TypeScript tests) and src/lib/demo.json (for the demo mode)
from the real Python contracts and checker.

Synthetic values only. Needs pydantic and numpy. From the repo root, without the project's .venv:

    uv run --no-project --with pydantic --with numpy python app/tests/fixtures/make_fixtures.py
"""

import json
import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "src"))

from cxr import geometry  # noqa: E402
from cxr.checker import DISCLAIMER, CheckedAnswer, answer_and_check, respond  # noqa: E402
from cxr.contracts import (  # noqa: E402
    Classification,
    DetectorOutput,
    VlmAnswer,
    build_classification,
    build_detector_output,
)
from cxr.decision import ANY  # noqa: E402
from cxr.labels import _ALIASES, FINDINGS  # noqa: E402

DETECTIONS = [
    ("Pleural effusion", 0.81, (312, 1804, 905, 2410)),
    ("Cardiomegaly", 0.74, (850.5, 1500.25, 1800, 2200)),
    ("Nodule/Mass", 0.4, (1600, 500, 1750, 640)),
]
CASES = {
    "agree": ("Apakah ada efusi pleura?", "ada", "Ya, di sisi kanan.", ["F1"]),
    "not_located": ("Apakah ada pneumotoraks?", "ada", "Ya.", ["F9"]),
    "not_cited": ("Apakah ada kardiomegali?", "ada", "Ya.", []),
    "detector_disagrees": ("Apakah ada efusi pleura?", "tidak_ada", "Tidak.", []),
    "side_mismatch": ("Apakah ada efusi pleura?", "ada", "Ya, di sisi kiri.", ["F1"]),
    "finding_mismatch": (
        "Kelainan apa yang tampak pada foto ini?",
        "ada",
        "Tampak pneumotoraks.",
        ["F1"],
    ),
    "zone_mismatch": ("Apakah ada efusi pleura?", "ada", "Ya, di zona atas.", ["F1"]),
    "contradicts_itself": ("Apakah ada efusi pleura?", "ada", "Tidak tampak efusi pleura.", ["F1"]),
    "model_unsure": ("Apakah ada nodul?", "tidak_yakin", "Tidak pasti.", ["F3"]),
    "agree_no": ("Apakah ada pneumotoraks?", "tidak_ada", "Tidak.", []),
    "invalid": ("Apakah ada efusi pleura?", None, "", []),
}


# As the app does it: the boxes decide, and MedGemma (here: the last text) only explains.
BOXES_DECIDE = {
    "boxes_yes": ("Apakah ada efusi pleura?", "Sudut kanan bawah tumpul."),
    "boxes_no": ("Apakah ada fibrosis paru?", "Paru tampak bersih."),
    "explanation_disagrees": ("Apakah ada efusi pleura?", "Tidak tampak efusi pleura."),
    "cannot_judge": ("Apakah ada pneumotoraks?", ""),
    "region_yes": ("Apakah ada kelainan pada parenkim paru?", "Tampak bayangan bulat kecil."),
    "region_no": ("Apakah ada kelainan pada parenkim paru kanan bawah?", "Tampak bersih."),
}
# Questions that the boxes cannot answer: MedGemma writes its own sentences.
FREE = {
    "free": ("Organ apa yang ada di bagian tengah dada?", "Di tengah dada terdapat jantung."),
    "not_checked": ("Apakah ada patah tulang rusuk?", "Tulang rusuk tampak utuh."),
    "unsupported": ("Organ apa yang ada di sisi kiri?", "Paru kiri, dan tampak pneumotoraks."),
    "denies_box": ("Organ apa yang ada di sisi kanan?", "Paru kanan. Tidak tampak efusi pleura."),
    "advice": ("Obat apa yang cocok untuk pasien ini?", "Itu keputusan dokter."),
    "free_invalid": ("Organ apa yang ada di bagian tengah dada?", ""),
}
# Here the classifier suspects something too.
SUSPECTED = {
    "possible": ("Apakah ada atelektasis?", ""),
    "possible_too": ("Kelainan apa yang tampak pada foto ini?", "Sudut kanan bawah tumpul."),
}
SCORES = {"Pleural effusion": 0.92, "Cardiomegaly": 0.88, "Nodule/Mass": 0.35, "Atelectasis": 0.31,
          "Lung Opacity": 0.22, "Pleural thickening": 0.18, "Pneumothorax": 0.01}  # fmt: skip
LIMITS = {"Atelectasis": 0.09, "Pneumothorax": 0.08}


def classification(detector):
    scores = {f: SCORES.get(f, 0.04) for f in FINDINGS}
    limits = {f: LIMITS.get(f, 0.5) for f in FINDINGS}
    tested = {f: (27, 85) if f == "Atelectasis" else (50, 100) for f in FINDINGS}
    return build_classification("uji-1", scores, limits, tested, detector)


HITS = {"Pulmonary fibrosis": (288, 826), "Pneumothorax": (0, 47), "parenkim paru": (771, 1749),
        ANY: (3127, 3540)}  # fmt: skip


def by_boxes(detector, question, status, text, why, ids=(), classes=None):
    raw = json.dumps({"status": status, "jawaban": text, "alasan": why, "temuan_id": list(ids)})
    checked = respond(lambda _, decided: raw if decided else why, detector, question, HITS, classes)
    return {
        "detector": detector.model_dump(mode="json"),
        "checked": checked.model_dump(mode="json"),
    }


def analysis(case, midline, suspected=False):
    detector = build_detector_output("sintetis", 2336, 2836, DETECTIONS, midline)
    if len(case) == 2:
        classes = classification(detector) if suspected else None
        return by_boxes(detector, case[0], "tidak_ada", "Tidak.", case[1], classes=classes)
    question, status, text, ids = case
    raw = json.dumps({"status": status, "jawaban": text, "alasan": "a", "temuan_id": ids})
    checked = answer_and_check(lambda _: raw, detector, question)
    return {
        "detector": detector.model_dump(mode="json"),
        "checked": checked.model_dump(mode="json"),
    }


# Demo mode. Everything here is invented and fits the picture drawn in src/lib/demo.ts.
DEMO_DETECTIONS = [
    ("Pleural effusion", 0.81, (150, 850, 445, 1050)),
    ("Cardiomegaly", 0.74, (365, 590, 750, 950)),
    ("Nodule/Mass", 0.46, (680, 290, 760, 370)),
]
# Question, and what MedGemma would add. The last two it answers by itself.
DEMO_ANSWERS = [
    ("Apakah ada efusi pleura?", "Sudut kostofrenikus kanan tampak tumpul."),
    ("Apakah ada pembesaran jantung?", "Bayangan jantung tampak normal."),
    ("Di mana letak nodul?", "Tampak bayangan bulat kecil di paru kanan."),
    ("Kelainan apa yang tampak pada foto ini?", "Tampak pula konsolidasi."),
    ("Apakah ada atelektasis?", ""),
    ("Apakah ada pneumotoraks?", ""),
    ("Apakah ada fibrosis paru?", "Corakan paru tampak dalam batas wajar."),
    ("Organ apa yang ada di bagian tengah dada?", "Di bagian tengah dada terdapat jantung."),
    ("Apakah ada patah tulang rusuk?", "Tulang rusuk tampak utuh."),
]


def demo():
    detector = build_detector_output("demo", 1000, 1200, DEMO_DETECTIONS, 502.0)
    classes = classification(detector)
    answers = []
    for question, why in DEMO_ANSWERS:
        body = by_boxes(detector, question, "tidak_ada", "Tidak.", why and f"[Demo] {why}", classes=classes)
        if answer := body["checked"]["answer"]:
            answer["jawaban"] = f"[Demo] {answer['jawaban']}"
        answers.append({"question": question, "analysis": body})
    return {
        "detector": detector.model_dump(mode="json"),
        "classification": classes.model_dump(mode="json"),
        "answers": answers,
    }


def geometry_cases(n=400):
    rng = random.Random(0)
    out = []
    for i in range(n):
        width, height = rng.randint(50, 3000), rng.randint(50, 3000)
        x0, x1 = sorted(rng.sample(range(width + 1), 2))
        y0, y1 = sorted(rng.sample(range(height + 1), 2))
        box = (x0, y0, x1, y1)
        midline = None if i % 2 else rng.uniform(0.4, 0.6) * width
        side = geometry.patient_side(box, width, midline)
        out.append([box, width, height, midline, side, geometry.zone(box, height)])
    # Exactly on the 10% limit and on the thirds.
    for box in [(40, 0, 140, 200), (41, 0, 141, 200), (0, 0, 10, 200), (0, 100, 10, 300)]:
        side = geometry.patient_side(box, 100 if box[0] else 200, 50)
        out.append([box, 100 if box[0] else 200, 300, 50, side, geometry.zone(box, 300)])
    return out


fixtures = {
    "findings": FINDINGS,
    "aliases": _ALIASES,
    "disclaimer": DISCLAIMER,
    "schemas": {
        m.__name__: m.model_json_schema(mode="serialization")
        for m in (DetectorOutput, Classification, VlmAnswer, CheckedAnswer)
    },
    "analyses": {
        k: analysis(c, 1190.5 if i % 2 else None, k in SUSPECTED)
        for i, (k, c) in enumerate((CASES | BOXES_DECIDE | FREE | SUSPECTED).items())
    },
    "classification": classification(
        build_detector_output("sintetis", 2336, 2836, DETECTIONS, None)
    ).model_dump(mode="json"),
    "geometry": geometry_cases(),
}
(HERE / "contracts.json").write_text(
    json.dumps(fixtures, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
)
(HERE.parents[1] / "src" / "lib" / "demo.json").write_text(
    json.dumps(demo(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
)
