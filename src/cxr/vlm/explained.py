"""Does MedGemma see signs of what only the classifier suspects, and on the right side?

    uv run --group train python -m cxr.vlm.explained [--pictures 40]

Asks "Mengapa ada kemungkinan ...?" as the app does, about pictures of ``vqa_val`` with such a
suspicion: some where two radiologists marked the finding, and some where nobody did. An
explanation is worth something only if it is given more often for the right ones. Prints totals
only. The texts go to ``data/vlm/evaluation/explained.raw`` and never leave this computer.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import time
from collections import Counter

import pandas  # noqa: F401  (must be imported before torch on Windows)

from cxr import releases
from cxr.checker import _CLAUSE, NEGATION, respond
from cxr.classifier.infer import calibrated
from cxr.classifier.second_opinion import second
from cxr.contracts import free_answer_ended
from cxr.data.annotations import truth_from_json
from cxr.gates import ROOT, require
from cxr.geometry import patient_side
from cxr.labels import FINDINGS
from cxr.vlm.described import results, write
from cxr.vlm.prompt import LOOK_BEGINS, free_messages

BOTH = re.compile(r"\b(?:kedua|bilateral)\b", re.IGNORECASE)


def sides_named(text: str) -> set[str]:
    sides = set()
    for clause in _CLAUSE.split(text):
        if not NEGATION.search(clause):
            sides |= {s for s in ("kanan", "kiri") if re.search(rf"\b{s}\b", clause, re.IGNORECASE)}
            sides |= {"kanan", "kiri"} if BOTH.search(clause) else set()
    return sides


def judged(said: set[str], real: set[str]) -> str:
    if not said:
        return "no side named"
    if not real - {"tengah"}:
        return "marked in the middle"
    return "right side" if said <= real else "one too many" if said & real else "WRONG side"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pictures", type=int, default=40, help="of each kind, at most")
    a = p.parse_args()
    require("dua_signed")
    from cxr.api.answerer import graphics_card
    from cxr.vlm import infer

    data = ROOT / "data"
    release, boxes, own = (releases.current(data / n) for n in ("vlm", "detector", "classifier"))
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    sizes, middles = (json.loads((data / f"{n}.json").read_text()) for n in ("sizes", "midlines"))
    ids = json.loads((data / "splits/vqa_val.json").read_text())
    raw = second(data, own["encoder"], ids, "val_")

    def suspected(n: int) -> bool:
        lines, limits = own["lines"], own["limits"]
        return any(calibrated(float(raw[f][n]), lines[f]) > limits[f] for f in FINDINGS)

    some = [i for n, i in enumerate(ids) if suspected(n)]
    random.Random(12).shuffle(some)
    # Most suspicions have a box as well, so more pictures are needed than are asked about.
    pictures, found, classes = results(data, boxes, own, some[: 5 * a.pictures])
    cases: dict[str, list[tuple[str, str]]] = {"right": [], "wrong": []}
    for i in pictures:
        for label in (c.label for c in classes[i].findings if c.possible):
            readers = max((b.n_readers for b in truth[i].boxes if b.label == label), default=0)
            kind = "right" if readers >= 2 else "wrong" if readers == 0 else None
            if kind and len(cases[kind]) < a.pictures:
                cases[kind].append((i, label))
                break  # one question for a picture

    adapter = release["adapter"] and data / "vlm" / release["adapter"]
    vlm = infer.load(data / "vlm" / release["model"], adapter, graphics_card())
    kept, start = {}, time.time()
    for kind, those in cases.items():
        asked = [f"Mengapa ada kemungkinan {label}?" for _, label in those]
        texts = write(
            vlm,
            [
                free_messages(pictures[i], q, found[i], (), {label})
                for (i, label), q in zip(those, asked, strict=True)
            ],
            LOOK_BEGINS,
            infer.MAX_FREE_TOKENS,
            free_answer_ended,
        )
        counts: Counter[str] = Counter()
        for (i, label), q, text in zip(those, asked, texts, strict=True):
            r = respond(lambda *_, t=text: t, found[i], q, boxes["hits"], classes[i])
            said = r.text.partition("dengan kotak.")[2]
            kept[i] = {"kind": kind, "label": label, "text": text, "shown": r.text}
            seen = "nothing shown" if not said.strip() else ""
            seen = seen or ("no sign seen" if NEGATION.search(said) else "signs seen")
            counts[seen] += 1
            if kind == "right" and seen == "signs seen":
                marked = [b.box for b in truth[i].boxes if b.label == label]
                width = sizes[i][0]
                real = {patient_side(b, width, middles[i] * width) for b in marked}
                counts[judged(sides_named(said), real)] += 1
        print(f"{kind} suspicions: {len(those)}; {dict(counts)}", flush=True)
    print(f"{(time.time() - start) / max(1, len(kept)):.1f} s each")
    (data / "vlm/evaluation/explained.raw").write_text(json.dumps(kept), encoding="utf-8")


if __name__ == "__main__":
    main()
