"""Make a trained classifier available to the desktop app, for "Mungkin ada".

    uv run --group train python -m cxr.classifier.release rad-dino

Turns its scores into shares ("of pictures with this score, so many have it") and sets for every
finding the limit above which a picture without a box gets a hint: 1% of the pictures without the
finding are above it. Both come from the training pictures of the box model that the app uses, each
scored by heads and box models that saw only the other half. How many hints were right comes from
limits chosen on one half and tested on the other. ``vqa_val`` only checks the result.

Writes ``data/classifier/release.json``. Prints totals only. The locked test is never read.
"""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np

from cxr import releases
from cxr.classifier.encoders import ENCODERS
from cxr.classifier.infer import calibrated
from cxr.classifier.second_opinion import (
    Pictures,
    logistic,
    on_the_other_half,
    tested_pictures,
    validation_pictures,
)
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS

ALARMS = 0.01  # of the pictures without a finding, so many may get a false hint
EVERY = 2.0  # a threshold that no box reaches: take all pictures


def line(x: np.ndarray, sick: np.ndarray) -> tuple[float, float]:
    """Slope and shift that turn a raw score into a share of sick pictures."""
    mean, sd = float(x.mean()), float(x.std()) + 1e-9
    z = np.c_[(x - mean) / sd, np.ones(len(x))]
    b = logistic(z, sick, np.full(len(x), 1 / len(x)), 1e-6)
    return float(b[0] / sd), float(b[1] - b[0] * mean / sd)


def measured(old: Pictures, half: np.ndarray, threshold: float, alarms: float = ALARMS) -> dict:
    """``lines``, ``limits`` and ``tested`` (right hints, all hints) of the first classifier."""
    out: dict = {"lines": {}, "limits": {}, "tested": {}}
    for finding in FINDINGS:
        _, sick, (_, x) = old.of(finding, EVERY)
        own = line(x, sick)
        if own[0] <= 0:
            raise SystemExit(f"{finding}: a higher score does not mean more sick pictures")
        k, sick, (_, x) = old.of(finding, threshold)
        test = on_the_other_half(x[:, None], sick, half[k], alarms)
        out["lines"][finding] = own
        out["limits"][finding] = calibrated(float(np.quantile(x[~sick], 1 - alarms)), own)
        out["tested"][finding] = [test.caught, test.caught + test.false]
    return out


def checked(new: Pictures, release: dict, threshold: float) -> dict:
    """What the app would have done on pictures that decided nothing about the classifier."""
    total = dict.fromkeys(("missed", "noticed", "absent", "false"), 0)
    share, there, hinted = [], [], np.zeros(len(new.ids), bool)
    for finding in FINDINGS:
        own, limit = release["lines"][finding], release["limits"][finding]
        _, sick, (_, x) = new.of(finding, EVERY)
        share += [calibrated(float(v), own) for v in x]
        there += sick.tolist()
        k, sick, (_, x) = new.of(finding, threshold)
        hint = np.array([calibrated(float(v), own) for v in x]) > limit
        hinted[np.flatnonzero(k)[hint]] = True
        for name, n in (("missed", sick), ("noticed", hint & sick), ("absent", ~sick),
                        ("false", hint & ~sick)):  # fmt: skip
            total[name] += int(n.sum())
    healthy = np.array([len(new.truth[i].absent()) == len(FINDINGS) for i in new.ids])
    share, there = np.array(share), np.array(there)
    edges = [0, 0.02, 0.05, 0.1, 0.2, 0.4, 0.6, 0.8, 1.0001]
    groups = [(share >= a) & (share < b) for a, b in zip(edges, edges[1:], strict=False)]
    return total | {
        "pictures": len(new.ids),
        "healthy": int(healthy.sum()),
        "healthy_with_hint": int((healthy & hinted).sum()),
        "calibration": [
            [float(share[g].mean()), float(there[g].mean()), int(g.sum())]
            for g in groups
            if g.any()
        ],
    }


def store(folder: Path, name: str, heads: Path, release: dict) -> dict:
    version, target = releases.new_version(folder, name)
    target.mkdir(parents=True)
    shutil.copyfile(heads, target / "heads.safetensors")
    release = {
        "version": version,
        "trained": True,
        "heads": f"releases/{version}/heads.safetensors",
        **release,
    }
    releases.publish(folder, release)
    return release


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", choices=ENCODERS)
    a = p.parse_args()
    require("dua_signed")
    data = ROOT / "data"
    boxes = releases.current(data / "detector")
    folds = [m.rsplit("/", 1)[-1] for m in boxes["members"]]
    old, half = tested_pictures(data, folds, [a.name])
    release = {"encoder": a.name, "boxes": boxes["version"], "alarms": ALARMS}
    release |= measured(old, half, boxes["threshold"])
    new = validation_pictures(data, folds, [a.name])
    release["validation"] = checked(new, release, boxes["threshold"])
    release = store(
        data / "classifier", a.name, data / "classifier" / f"trained-{a.name}.safetensors", release
    )
    print("The app now uses", release["version"])
    print(f"{'':20} limit  right hints")
    for f in FINDINGS:
        right, hints = release["tested"][f]
        print(f"{f:20} {release['limits'][f]:5.2f}  {right} of {hints} ({right / hints:.0%})")
    print(json.dumps({k: v for k, v in release["validation"].items() if k != "calibration"}))
    print("score  there  cases on validation")
    for mean, right, count in release["validation"]["calibration"]:
        print(f"{mean:5.2f}  {right:5.2f}  {count}")


if __name__ == "__main__":
    main()
