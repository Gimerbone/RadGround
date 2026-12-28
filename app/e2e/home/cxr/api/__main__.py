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

    from cxr.api.app import Answerer, Detector, create_app
    from cxr.contracts import build_detector_output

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

    def generate(study, found, question, attempt):
        yes = "efusi" in question
        side = "kiri" if "mana" in question else "kanan"
        return json.dumps(
            {
                "status": "ada" if yes else "tidak_ada",
                "jawaban": f"Ya, tampak efusi pleura di sisi {side}." if yes else "Tidak tampak kelainan.",
                "alasan": "Mengacu pada temuan F1." if yes else "",
                "temuan_id": ["F1"] if yes else [],
            }
        )

    service["create_app"] = lambda token, saved: create_app(
        token, saved, Detector("uji-1", detect), Answerer("uji-1", generate)
    )

sys.argv += ["--saved", os.environ["E2E_SAVED"]]
service["main"]()
