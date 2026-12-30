"""The real service with its reviews in a test folder. E2E_MODELS=1 adds invented models that
only accept the synthetic pictures. E2E_FAIL stands for the ways a start can go wrong."""

import os
import sys
import time
from pathlib import Path

REAL = Path(os.environ["E2E_REPO"], "src", "cxr", "api", "__main__.py")
match os.environ.get("E2E_FAIL"):
    case "once":  # fails the first time, works when tried again
        marker = Path(os.environ["E2E_SAVED"], "failed-once")
        if not marker.exists():
            marker.touch()
            sys.exit("ModuleNotFoundError: contoh kegagalan")
    case "slow":
        time.sleep(6)

source = compile(REAL.read_text("utf-8"), str(REAL), "exec")
service = {"__name__": "service", "__file__": str(REAL)}
exec(source, service)

if os.environ.get("E2E_MODELS"):
    import json

    invented = json.loads(Path(os.environ["E2E_FOUND"]).read_text())

    from cxr.api.app import Answerer, Classifier, Detector, Interrupted, create_app
    from cxr.contracts import build_classification, build_detector_output
    from cxr.labels import FINDINGS

    # Shares of a 2000 x 2400 picture drawn by e2e/files.py.
    FOUND = [
        ("Pleural effusion", 0.81, (0.150, 0.708, 0.445, 0.875)),
        ("Cardiomegaly", 0.74, (0.365, 0.492, 0.750, 0.792)),
        ("Nodule/Mass", 0.46, (0.680, 0.242, 0.760, 0.308)),
    ]

    def detect(study):
        if known := invented.get(study.study_id):
            time.sleep(known["seconds"])
            return output(study, known["findings"])
        if (study.width, study.height) != (2000, 2400):
            raise ValueError("only for the synthetic pictures")
        time.sleep(1.5)
        return output(study, FOUND)

    def output(study, findings):
        w, h = study.width, study.height
        found = [(n, s, (a * w, b * h, c * w, d * h)) for n, s, (a, b, c, d) in findings]
        return build_detector_output(study.study_id, w, h, found, study.midline_px)

    def generate(study, found, question, attempt, decided, about, suspected):
        if about:
            return "Batasnya tampak tegas."
        if decided is None:
            return "Di bagian tengah dada terdapat jantung.\n\n```json\n[]\n```"
        side = "kiri" if "mana" in question else "kanan"
        return json.dumps(
            {
                "status": "tidak_ada",
                "jawaban": "Tidak tampak.",
                "alasan": f"Terlihat cairan di sisi {side}.",
                "temuan_id": [],
            }
        )

    def describe(study, found, suspected, attempt, give_up):
        """Slow enough to be seen, and to be interrupted by a question."""
        for _ in range(20):
            if give_up():
                raise Interrupted
            time.sleep(0.1)
        return (
            "Paru: Corakan paru tampak meningkat di sisi kiri.\n"
            "Pleura dan diafragma: Tidak ada efusi pleura. Diafragma kiri terlihat jelas.\n"
            "Jantung dan mediastinum: Mediastinum berada di tengah.\n"
            "Tulang dan jaringan lunak: Tulang tampak utuh."
        )

    def classify(study, found):
        """Suspects atelectasis on the usual picture, and pneumothorax on one of the list."""
        name = invented.get(study.study_id, {"name": ""})["name"]
        own = {"rahasia_06.png": {"Pneumothorax": 0.2}, "": {"Atelectasis": 0.31}}.get(name, {})
        scores = {f: own.get(f, 0.9 if f in {x.label for x in found.findings} else 0.03) for f in FINDINGS}
        limits, tested = dict.fromkeys(FINDINGS, 0.1), dict.fromkeys(FINDINGS, (27, 85))
        return build_classification("uji-1", scores, limits, tested, found)

    HITS = {"Pleural effusion": (6, 10), "any": (9, 10)}

    service["create_app"] = lambda token, saved: create_app(
        token, saved, Detector("uji-1", detect, hits=HITS), Answerer("uji-1", generate, describe=describe), Classifier("uji-1", classify)
    )

sys.argv += ["--saved", os.environ["E2E_SAVED"]]
service["main"]()
