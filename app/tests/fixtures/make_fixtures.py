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
from cxr.checker import DISCLAIMER, CheckedAnswer, answer_and_check  # noqa: E402
from cxr.contracts import DetectorOutput, VlmAnswer, build_detector_output, parse_vlm_answer  # noqa: E402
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


def analysis(case, midline):
    question, status, text, ids = case
    detector = build_detector_output("sintetis", 2336, 2836, DETECTIONS, midline)
    raw = json.dumps({"status": status, "jawaban": text, "alasan": "a", "temuan_id": ids})
    vlm = parse_vlm_answer(raw)
    checked = answer_and_check(lambda _: raw, detector, question)
    return {
        "detector": detector.model_dump(mode="json"),
        "vlm": vlm and vlm.model_dump(mode="json"),
        "checked": checked.model_dump(mode="json"),
    }


# Demo mode. Everything here is invented and fits the picture drawn in src/lib/demo.ts.
DEMO_DETECTIONS = [
    ("Pleural effusion", 0.81, (150, 850, 445, 1050)),
    ("Cardiomegaly", 0.74, (365, 590, 750, 950)),
    ("Nodule/Mass", 0.46, (680, 290, 760, 370)),
]
DEMO_ANSWERS = [
    ("Apakah ada efusi pleura?", "ada", "Ya, tampak efusi pleura di sisi kanan bawah.",
     "Temuan F1 berada di sisi kanan pasien, bagian bawah.", ["F1"]),
    ("Apakah ada pembesaran jantung?", "tidak_ada", "Tidak tampak pembesaran jantung.",
     "Bayangan jantung tampak normal.", []),
    ("Di mana letak nodul?", "ada", "Nodul berada di sisi kanan.", "Mengacu pada temuan F3.", ["F3"]),
    ("Kelainan apa yang tampak pada foto ini?", "ada", "Tampak konsolidasi.",
     "Mengacu pada temuan F1.", ["F1"]),
    ("Apakah ada pneumotoraks?", "ada", "Ya, tampak pneumotoraks.",
     "Tidak ada temuan detektor yang dapat dirujuk.", []),
    ("Apakah ada penebalan pleura?", "tidak_yakin", "Tidak dapat dipastikan.",
     "Batas pleura kurang jelas.", []),
    ("Apakah ada fibrosis paru?", "tidak_ada", "Tidak tampak fibrosis paru.",
     "Detektor juga tidak menemukannya.", []),
    ("Apakah ada atelektasis?", None, "", "", []),
]


def demo():
    detector = build_detector_output("demo", 1000, 1200, DEMO_DETECTIONS, 502.0)
    answers = []
    for question, status, text, why, ids in DEMO_ANSWERS:
        raw = json.dumps(
            {"status": status, "jawaban": f"[Demo] {text}", "alasan": f"[Demo] {why}", "temuan_id": ids}
        )
        vlm = parse_vlm_answer(raw)
        checked = answer_and_check(lambda _, raw=raw: raw, detector, question)
        body = {
            "detector": detector.model_dump(mode="json"),
            "vlm": vlm and vlm.model_dump(mode="json"),
            "checked": checked.model_dump(mode="json"),
        }
        answers.append({"question": question, "analysis": body})
    return {"detector": detector.model_dump(mode="json"), "answers": answers}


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
        for m in (DetectorOutput, VlmAnswer, CheckedAnswer)
    },
    "analyses": {k: analysis(c, 1190.5 if i % 2 else None) for i, (k, c) in enumerate(CASES.items())},
    "geometry": geometry_cases(),
}
(HERE / "contracts.json").write_text(
    json.dumps(fixtures, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
)
(HERE.parents[1] / "src" / "lib" / "demo.json").write_text(
    json.dumps(demo(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
)
