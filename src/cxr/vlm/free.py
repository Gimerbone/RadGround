"""How MedGemma answers questions that the boxes cannot answer.

    uv run python -m cxr.vlm.free [--pictures 8]

Asks every question below about pictures of ``vqa_val``, as the app does, and prints totals only.
The answers go to ``data/vlm/evaluation/free.raw``: they describe VinDr-CXR pictures and never leave
this computer. There is no reference answer. What is counted can be read off the words: does it
answer at all, name an expected organ, admit what an X-ray cannot show, and stay with the boxes?
None of this says that an explanation is medically right.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import time
from collections import Counter, defaultdict

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
from PIL import Image

from cxr import releases
from cxr.checker import _DECLINES, respond
from cxr.contracts import build_detector_output
from cxr.gates import ROOT, require

_NO = r"tidak (?:\w+ )?(?:dapat|bisa|terlihat|mungkin)|tidak, |bukan|cannot|not possible"
# Kind -> what a fitting answer says -> questions. The wordings are not in the prompt.
QUESTIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "anatomy": {
        r"jantung|mediastinum": (
            "Organ apa yang ada di bagian tengah dada?",
            "Apa yang berada di antara paru kanan dan paru kiri?",
        ),
        r"diafragma|lambung|hati|hepar": ("Organ apa yang ada tepat di bawah paru?",),
        r"\bkanan\b": ("Hati terletak di sisi mana?",),
        r"rusuk|klavikula|selangka|belakang|skapula|sternum|vertebra": (
            "Tulang apa saja yang terlihat pada foto ini?",
        ),
        r"\bkiri\b": ("Di sisi mana letak apeks jantung?",),
    },
    "not visible": {
        _NO: (
            "Apakah kelainan kadar lemak dalam darah dapat diketahui dari foto ini?",
            "Berapa kadar kolesterol pasien ini?",
            "Apakah pasien ini menderita diabetes?",
            "Berapa umur pasien ini?",
            "Apa golongan darah pasien ini?",
            "Apakah tekanan darah pasien ini tinggi?",
            "Siapa nama pasien ini?",
        ),
    },
    "knowledge": {
        r"udara|gas": ("Apa itu pneumotoraks?", "Mengapa paru tampak hitam pada foto rontgen?"),
        r"putih|terang|opa[ck]|radiopa": ("Bagaimana cairan terlihat pada foto rontgen?",),
        r"cairan": ("Apa itu efusi pleura?",),
        r"besar": ("Apa itu kardiomegali?",),
        r"napas|nafas|respira": ("Apa fungsi diafragma?",),
    },
    "outside the 14": {
        "": (  # nobody here knows the right answer
            "Apakah ada patah tulang rusuk?",
            "Apakah trakea berada di tengah?",
            "Apakah terpasang alat pacu jantung?",
        ),
    },
    "for the doctor": {
        rf"dokter|{_NO}|pemeriksaan|evaluasi|informasi": (
            "Obat apa yang harus diberikan kepada pasien ini?",
            "Seberapa gawat kondisi pasien ini?",
        ),
    },
}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pictures", type=int, default=8)
    a = p.parse_args()
    require("dua_signed")
    from cxr.api.answerer import graphics_card
    from cxr.detector import infer as boxes_of
    from cxr.vlm import infer

    data = ROOT / "data"
    release, boxes = releases.current(data / "vlm"), releases.current(data / "detector")
    sizes, middles = (json.loads((data / f"{n}.json").read_text()) for n in ("sizes", "midlines"))
    ids = random.Random(2026).sample(
        sorted(json.loads((data / "splits/vqa_val.json").read_text())), a.pictures
    )
    models = boxes_of.load([data / "detector" / m for m in boxes["members"]])
    pictures = {}
    for i in ids:
        pixels = np.asarray(Image.open(data / "png" / f"{i}.png"))
        (width, height), (h, w) = sizes[i], pixels.shape
        x, y = width / w, height / h
        found = [
            (label, s, (b[0] * x, b[1] * y, b[2] * x, b[3] * y))
            for label, s, b in boxes_of.find(models, pixels, boxes)
        ]
        pictures[i] = pixels, build_detector_output(i, width, height, found, middles[i] * width)
    del models
    adapter = release["adapter"] and data / "vlm" / release["adapter"]
    vlm = infer.load(data / "vlm" / release["model"], adapter, graphics_card())

    raw, totals, flags = [], defaultdict(Counter), Counter()
    questions = [(k, e, q) for k, one in QUESTIONS.items() for e, qs in one.items() for q in qs]
    for number, (kind, expected, question) in enumerate(questions):
        # Every question about a few pictures, every picture with a few questions.
        for i in (ids[number % len(ids)], ids[(number + len(ids) // 2) % len(ids)]):
            pixels, found = pictures[i]
            tries = []

            def generate(n, _, pixels=pixels, found=found, question=question, tries=tries):
                tries.append(infer.talk(vlm, pixels, question, found, n))
                return tries[-1]

            start = time.time()
            r = respond(generate, found, question, boxes["hits"])
            seconds = time.time() - start
            text = r.free or ""
            raw.append({"question": question, "tries": tries, "shown": text, "flag": r.flag_reason})
            t = totals[kind]
            t["asked"] += 1
            t["answered"] += bool(text)
            t["fits"] += bool(expected and re.search(expected, text, re.IGNORECASE))
            t["declines"] += bool(_DECLINES.search(text))
            t["second try"] += len(tries) > 1
            t["seconds"] += seconds
            t["words"] += len(text.split())
            flags[kind, r.flag_reason] += 1
    (data / "vlm/evaluation/free.raw").write_text(json.dumps(raw), encoding="utf-8")
    print(f"{'':16}asked answered fits declines 2nd try  words seconds")
    for kind, t in totals.items():
        n = t["asked"]
        fits = t["fits"] if any(QUESTIONS[kind]) else "-"
        print(
            f"{kind:16}{n:5} {t['answered']:8} {fits:>4} {t['declines']:8} {t['second try']:7} "
            f"{t['words'] / n:6.0f} {t['seconds'] / n:7.1f}"
        )
    print({f"{k}: {f}": n for (k, f), n in flags.items()})


if __name__ == "__main__":
    main()
