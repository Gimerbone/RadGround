"""How well does the stored MedGemma answer yes/no questions? On ``vqa_val`` only.

    uv run python -m cxr.vlm.evaluate [--questions 60] [--boxes app true none]

Asks the same Indonesian questions three times: as the app does, where the boxes decide and MedGemma
explains; with the radiologists' own boxes (what a perfect box model would give) and with the
picture alone, where MedGemma decides. After a new box model only the first changes: ``--boxes
app``. Writes
``data/vlm/evaluation/<version>--<grounding model>.json`` with the totals, and next to it the raw
answers, which stay on this computer. Prints totals only.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from PIL import Image

from cxr import releases
from cxr.checker import CheckedAnswer, respond
from cxr.contracts import DetectorOutput, VlmAnswer, build_detector_output
from cxr.data.annotations import truth_from_json
from cxr.data.vqa_build import ImageCase, VqaRow, build_rows
from cxr.eval.metrics import bootstrap_by_image, yes_no_metrics
from cxr.gates import ROOT, require
from cxr.vlm.alone import OwnAnswer, answer_and_check

MIN_READERS = 2


def draw(rows: list[VqaRow], number: int, seed: int = 0) -> list[VqaRow]:
    """Half yes, a quarter no on an abnormal picture, a quarter no on a normal one."""
    usable = [r for r in rows if r.lang == "id" and r.type in ("Is_there", "Yes_No")]
    chosen = []
    for stratum, share in (("present", 2), ("absent_abnormal", 1), ("normal", 1)):
        group = [r for r in usable if r.stratum == stratum]
        chosen += random.Random(seed).sample(group, min(len(group), number * share // 4))
    return chosen


def true_boxes(case: ImageCase) -> DetectorOutput:
    boxes = [(b.label, 0.9, b.box) for b in case.truth.boxes if b.n_readers >= MIN_READERS]
    return build_detector_output(case.truth.image_id, case.width, case.height, boxes, case.midline)


def of_app(r: CheckedAnswer) -> tuple[str | None, str | None]:
    """Status and why the reader is warned, the same for the app and for MedGemma alone."""
    said = {"found": "ada", "not_found": "tidak_ada", None: None, "general": None}
    return said.get(r.verdict, "tidak_yakin"), r.verdict if r.warn else None


def of_medgemma(r: OwnAnswer) -> tuple[str | None, str | None]:
    return r.answer and r.answer.status, r.flag_reason


def score(rows: list[VqaRow], results: list[tuple[str | None, str | None]]) -> dict:
    """``results``: status and, if it was flagged, why."""
    said = [status for status, _ in results]
    pairs = [(row.stratum, s) for row, s in zip(rows, said, strict=True)]
    right = np.array([s == row.target.status for s, row in zip(said, rows, strict=True)])
    flagged = np.array([bool(why) for _, why in results])
    interval = bootstrap_by_image(
        list(zip(rows, pairs, strict=True)),
        lambda both: both[0].image_id,
        lambda drawn: yes_no_metrics([pair for _, pair in drawn])["balanced_accuracy"],
    )
    return yes_no_metrics(pairs) | {
        "balanced_accuracy_95": [interval.low, interval.high],
        "answers": dict(Counter(map(str, said))),
        "flagged": float(flagged.mean()),
        "reasons": dict(Counter(str(why) for _, why in results)),
        "right_when_flagged": float(right[flagged].mean()) if flagged.any() else None,
        "right_without_flag": float(right[~flagged].mean()) if (~flagged).any() else None,
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--questions", type=int, default=60)
    p.add_argument(
        "--boxes", nargs="+", choices=("app", "true", "none"), default=["app", "true", "none"]
    )
    a = p.parse_args()
    require("dua_signed")
    from cxr.detector import infer as grounding
    from cxr.vlm import infer

    data = ROOT / "data"
    release, boxes = releases.current(data / "vlm"), releases.current(data / "detector")
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    sizes, middles = (json.loads((data / f"{n}.json").read_text()) for n in ("sizes", "midlines"))
    images = json.loads((data / "splits/vqa_val.json").read_text())
    cases = {i: ImageCase(truth[i], *sizes[i], None, middles[i] * sizes[i][0]) for i in images}
    rows = draw(build_rows(cases), a.questions)
    pixels = {
        i: np.asarray(Image.open(data / "png" / f"{i}.png")) for i in {r.image_id for r in rows}
    }

    models = grounding.load([data / "detector" / m for m in boxes["members"]])
    given: dict[str, dict] = {"app": {}, "true": {}, "none": dict.fromkeys(pixels)}
    for i, picture in pixels.items():
        case, (height, width) = cases[i], picture.shape
        x, y = case.width / width, case.height / height
        found = [
            (label, s, (b[0] * x, b[1] * y, b[2] * x, b[3] * y))
            for label, s, b in grounding.find(models, picture, boxes)
        ]
        given["app"][i] = build_detector_output(i, case.width, case.height, found, case.midline)
        given["true"][i] = true_boxes(case)
    del models
    torch.cuda.empty_cache()

    adapter = release["adapter"] and data / "vlm" / release["adapter"]
    vlm = infer.load(data / "vlm" / release["model"], adapter)
    report = {"questions": len(rows), "images": len(pixels), "grounding": boxes["version"]}
    target = data / "vlm/evaluation" / f"{release['version']}--{boxes['version']}.json"
    target.parent.mkdir(exist_ok=True)
    for name in a.boxes:
        outputs = given[name]
        start, results, raw = time.time(), [], []
        for row in rows:
            found = outputs[row.image_id]

            def attempt(
                n: int, decided: VlmAnswer | None = None, row=row, found=found, raw=raw
            ) -> str:
                text = infer.answer(vlm, pixels[row.image_id], row.question, found, n, decided)
                raw.append({"key": row.key, "attempt": n, "text": text})
                return text

            if name == "app":
                results.append(of_app(respond(attempt, found, row.question, boxes["hits"])))
                continue
            # Without boxes there is nothing to check against, so only the answer counts.
            case = cases[row.image_id]
            empty = build_detector_output(row.image_id, case.width, case.height, [], case.midline)
            results.append(of_medgemma(answer_and_check(attempt, found or empty, row.question)))
        report[name] = score(rows, results) | {
            "asked_medgemma": len({r["key"] for r in raw}),
            "second_tries": sum(r["attempt"] > 0 for r in raw),
            "seconds_per_question": (time.time() - start) / len(rows),
        }
        if name == "none":
            for key in ("flagged", "reasons", "right_when_flagged", "right_without_flag"):
                del report[name][key]
        target.write_text(json.dumps(report, indent=1))
        target.with_suffix(f".{name}.raw").write_text(json.dumps(raw), encoding="utf-8")
        print(name, json.dumps(report[name]), flush=True)


if __name__ == "__main__":
    main()
