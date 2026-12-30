"""How well do the boxes, and the classifier's hints, answer yes/no questions (``cxr.decision``)?

    uv run --group train python -m cxr.detector.answers rtdetr-fold0 rtdetr-fold1

Asks every Indonesian yes/no question about the ``vqa_val`` pictures, without MedGemma. That takes
half a minute, while ``cxr.vlm.evaluate`` needs MedGemma's reasons too and manages 60 questions.
Each picture is calibrated without itself. The hints are those of the classifier in the app;
``--boxes-only`` leaves them out. Prints totals only.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from collections.abc import Iterable

import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch

from cxr import releases
from cxr.classifier.infer import calibrated
from cxr.classifier.second_opinion import second
from cxr.contracts import build_classification, build_detector_output
from cxr.data.annotations import truth_from_json
from cxr.data.vqa_build import ImageCase, build_rows
from cxr.decision import Decision, decide
from cxr.detector.data import load_items
from cxr.detector.release import as_images, on_val
from cxr.detector.scores import cross_calibrated
from cxr.eval.metrics import yes_no_metrics
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS


def said(decision: Decision) -> str:
    """The status, with "possible" apart from "cannot judge"."""
    return "possible" if decision.hints and not decision.boxes else decision.answer.status


def totals(pairs: Iterable[tuple[str, str]]) -> dict:
    """``pairs`` of stratum and what was said. "Cannot judge" and "possible" are counted, and not
    called right or wrong."""
    count = Counter(((stratum == "present"), status) for stratum, status in pairs)
    judged = [
        ("present" if there else "normal", status)
        for (there, status), n in count.items()
        for _ in range(n)
        if status in ("ada", "tidak_ada")
    ]
    yes, no = (count[True, s] + count[False, s] for s in ("ada", "tidak_ada"))
    return {
        "questions": count.total(),
        "cannot_judge": count[True, "tidak_yakin"] + count[False, "tidak_yakin"],
        "of_these_there": count[True, "tidak_yakin"],
        "possible": count[True, "possible"] + count[False, "possible"],
        "possible_and_there": count[True, "possible"],
        "found": yes,
        "found_right": count[True, "ada"] / max(1, yes),
        "not_found": no,
        "not_found_right": count[False, "tidak_ada"] / max(1, no),
        "not_found_but_there": count[True, "tidak_ada"],
        "balanced_accuracy": yes_no_metrics(judged)["balanced_accuracy"],
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folds", nargs="+", help="the folds of the version in the app")
    p.add_argument("--boxes-only", action="store_true", help="without the classifier's hints")
    a = p.parse_args()
    require("dua_signed")
    data = ROOT / "data"
    release = releases.current(data / "detector")
    if [m.rsplit("/", 1)[-1] for m in release["members"]] != a.folds:
        raise SystemExit(f"the app uses {release['version']}, which has other folds")
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    sizes, middles = (json.loads((data / f"{n}.json").read_text()) for n in ("sizes", "midlines"))
    ids = json.loads((data / "splits/vqa_val.json").read_text())
    cases = {i: ImageCase(truth[i], *sizes[i], None, middles[i] * sizes[i][0]) for i in ids}
    items, device = load_items(data, ids), torch.device("cuda")
    found = [on_val(data / "detector" / f, items, release["side"], device)[1] for f in a.folds]
    shown = {}
    for item, image in zip(items, cross_calibrated(as_images(items, found)), strict=True):
        case = cases[item.image_id]
        boxes = [d for d in image.predicted if d[1] >= release["threshold"]]
        shown[item.image_id] = build_detector_output(
            item.image_id, case.width, case.height, boxes, case.midline
        )
    rows = [r for r in build_rows(cases) if r.lang == "id" and r.type in ("Is_there", "Yes_No")]
    classes = {}
    if (own := releases.current(data / "classifier")) and not a.boxes_only:
        print("with hints of", own["version"])
        raw = second(data, own["encoder"], ids, "val_")
        for n, i in enumerate(ids):
            scores = {f: calibrated(float(raw[f][n]), own["lines"][f]) for f in FINDINGS}
            classes[i] = build_classification(
                own["version"], scores, own["limits"], own["tested"], shown[i]
            )
    decided = [
        decide(r.question, shown[r.image_id], release["hits"], classes.get(r.image_id))
        for r in rows
    ]
    print(sum(d is None for d in decided), "questions that the boxes do not decide")
    pairs = [(r.stratum, said(d)) for r, d in zip(rows, decided, strict=True) if d]
    for name, value in totals(pairs).items():
        print(f"{name:20} {value:.3f}" if isinstance(value, float) else f"{name:20} {value}")


if __name__ == "__main__":
    main()
