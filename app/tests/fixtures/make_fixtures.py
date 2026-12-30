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
from cxr.checker import DISCLAIMER, CheckedAnswer, respond  # noqa: E402
from cxr.contracts import (  # noqa: E402
    Classification,
    DetectorOutput,
    build_classification,
    build_detector_output,
)
from cxr.decision import ANY  # noqa: E402
from cxr.description import PARTS, Description, describe_photo  # noqa: E402
from cxr.labels import _ALIASES, FINDINGS  # noqa: E402
from cxr.pointing import Pointed, placed  # noqa: E402

DETECTIONS = [
    ("Pleural effusion", 0.81, (312, 1804, 905, 2410)),
    ("Cardiomegaly", 0.74, (850.5, 1500.25, 1800, 2200)),
    ("Nodule/Mass", 0.4, (1600, 500, 1750, 640)),
]
# Question, and what MedGemma would add or, when the question is not for the boxes, answer.
CASES = {
    "found": ("Apakah ada efusi pleura?", "Sudut kanan bawah tumpul."),
    "not_found": ("Apakah ada fibrosis paru?", "Corakan paru merata."),
    "nothing_added": ("Apakah ada efusi pleura?", "Tidak tampak efusi pleura."),
    "cannot_judge": ("Apakah ada pneumotoraks?", ""),
    "region_found": ("Apakah ada kelainan pada parenkim paru?", "Tampak bayangan bulat kecil."),
    "region_not_found": ("Apakah ada kelainan pada parenkim paru kanan bawah?", "Tampak bersih."),
    "general": ("Organ apa yang ada di bagian tengah dada?", "Di tengah dada terdapat jantung."),
    "look": ("Apakah ada pneumonia?", "Tampak infiltrat di paru kiri, sesuai dengan pneumonia."),
    "advice": ("Obat apa yang cocok untuk pasien ini?", "Itu keputusan dokter."),
    "no_answer": ("Organ apa yang ada di bagian tengah dada?", ""),
}
# Here the classifier suspects something too.
SUSPECTED = {
    "possible": ("Apakah ada atelektasis?", ""),
    "possible_too": ("Kelainan apa yang tampak pada foto ini?", "Sudut kanan bawah tumpul."),
}
# Boxes that the question points to.
OWN = {"number": 4, "label": "Calcification", "box_xyxy_px": (1500, 900, 1600, 1000)}
POINTED = {
    "about_box": ("Jelaskan temuan ini.", "Sudut kanan bawah tumpul.", ["F1"]),
    "about_boxes": ("Apakah ini berbahaya?", "", ["F2", OWN]),
}
SCORES = {"Pleural effusion": 0.92, "Cardiomegaly": 0.88, "Nodule/Mass": 0.35, "Atelectasis": 0.31,
          "Lung Opacity": 0.22, "Pleural thickening": 0.18, "Pneumothorax": 0.01}  # fmt: skip
LIMITS = {"Atelectasis": 0.09, "Pneumothorax": 0.08}


def classification(detector):
    scores = {f: SCORES.get(f, 0.04) for f in FINDINGS}
    limits = {f: LIMITS.get(f, 0.5) for f in FINDINGS}
    tested = {f: (27, 85) if f == "Atelectasis" else (50, 100) for f in FINDINGS}
    return build_classification("uji-1", scores, limits, tested, detector)


HITS = {f: (6, 10) for f in FINDINGS} | {
    "Pulmonary fibrosis": (288, 826), "Pneumothorax": (0, 47), "parenkim paru": (771, 1749),
    ANY: (3127, 3540),
}  # fmt: skip


def answered(detector, question, why, classes=None, pointed=()):
    raw = json.dumps({"status": "tidak_ada", "jawaban": "x", "alasan": why, "temuan_id": []})
    boxes = {f.id: f for f in detector.findings}
    about = [
        Pointed(**p)
        if isinstance(p, dict)
        else Pointed(number=int(p[1:]), label=boxes[p].label, box_xyxy_px=boxes[p].box_xyxy_px)
        for p in pointed
    ]
    checked = respond(
        lambda _, decided: raw if decided else why,
        detector,
        question,
        HITS,
        classes,
        about=placed(about, detector),
    )
    return {
        "detector": detector.model_dump(mode="json"),
        "checked": checked.model_dump(mode="json"),
    }


def description(detector, classes, texts):
    text = "\n".join(f"{name}: {texts[part]}" for part, name in PARTS.items())
    return describe_photo(lambda _: text, detector, classes, "uji-1").model_dump(mode="json")


def analysis(question, why, pointed=(), *, midline, suspected):
    detector = build_detector_output("sintetis", 2336, 2836, DETECTIONS, midline)
    classes = classification(detector) if suspected else None
    return answered(detector, question, why, classes, pointed)


# Demo mode. Everything here is invented and fits the picture drawn in src/lib/demo.ts.
DEMO_DETECTIONS = [
    ("Pleural effusion", 0.81, (150, 850, 445, 1050)),
    ("Cardiomegaly", 0.74, (365, 590, 750, 950)),
    ("Nodule/Mass", 0.46, (680, 290, 760, 370)),
]
# As above.
DEMO_ANSWERS = [
    ("Apakah ada efusi pleura?", "Sudut kostofrenikus kanan tampak tumpul."),
    ("Apakah ada pembesaran jantung?", "Bayangan jantung lebih dari separuh lebar dada."),
    ("Di mana letak nodul?", "Tampak bayangan bulat kecil berbatas tegas."),
    ("Kelainan apa yang tampak pada foto ini?", "Bayangan bulat itu tampak berbatas tegas."),
    ("Apakah ada atelektasis?", ""),
    ("Apakah ada pneumotoraks?", ""),
    ("Apakah ada fibrosis paru?", "Corakan paru tampak merata."),
    ("Organ apa yang ada di bagian tengah dada?", "Di bagian tengah dada terdapat jantung."),
    ("Apakah ada patah tulang rusuk?", "Tidak tampak garis patah pada tulang rusuk."),
]
DEMO_DESCRIPTION = {
    "lungs": "Kedua paru mengembang simetris. Tampak bayangan bulat di sisi kiri atas.",
    "pleura": "Sudut kostofrenikus kanan tumpul. Diafragma kiri berbatas tegas.",
    "heart": "Bayangan jantung lebih dari separuh lebar dada. Trakea berada di garis tengah.",
    "bones": "Tidak tampak garis patah pada tulang yang terlihat.",
}
DEMO_POINTED = ("Jelaskan temuan ini.", {
    "F1": "Batas atasnya melengkung dan menutupi sudut kostofrenikus.",
    "F2": "Bayangan jantung lebih dari separuh lebar dada.",
    "F3": "Bentuknya bulat dan berbatas tegas.",
})  # fmt: skip


def as_demo(body):
    body["checked"]["text"] = f"[Demo] {body['checked']['text']}"
    return body


def demo():
    detector = build_detector_output("demo", 1000, 1200, DEMO_DETECTIONS, 502.0)
    classes = classification(detector)
    answers = [
        {"question": q, "about": None, "analysis": as_demo(answered(detector, q, why, classes))}
        for q, why in DEMO_ANSWERS
    ]
    question, texts = DEMO_POINTED
    for f in detector.findings:
        body = as_demo(answered(detector, question, texts[f.id], classes, [f.id]))
        answers.append({"question": question, "about": f.label, "analysis": body})
    return {
        "detector": detector.model_dump(mode="json"),
        "classification": classes.model_dump(mode="json"),
        "description": description(detector, classes, DEMO_DESCRIPTION),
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
        for m in (DetectorOutput, Classification, CheckedAnswer, Pointed, Description)
    },
    "analyses": {
        k: analysis(*c, midline=1190.5 if i % 2 else None, suspected=k in SUSPECTED)
        for i, (k, c) in enumerate((CASES | SUSPECTED | POINTED).items())
    },
    "classification": classification(
        build_detector_output("sintetis", 2336, 2836, DETECTIONS, None)
    ).model_dump(mode="json"),
    "description": description(
        build_detector_output("sintetis", 2336, 2836, DETECTIONS, None), None, DEMO_DESCRIPTION
    ),
    "geometry": geometry_cases(),
}
(HERE / "contracts.json").write_text(
    json.dumps(fixtures, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
)
(HERE.parents[1] / "src" / "lib" / "demo.json").write_text(
    json.dumps(demo(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
)
