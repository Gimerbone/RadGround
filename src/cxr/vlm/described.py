"""How good is what MedGemma says it sees: the description, and "Apakah ada pneumonia?"

    uv run --group train python -m cxr.vlm.described [--pictures 60]

Asks both, as the app does, about pictures of ``vqa_val`` drawn at random, and about every picture
there with a consolidation or an infiltration, which are what pneumonia looks like. Nothing local
says who had pneumonia. Prints totals only. The texts describe VinDr-CXR pictures: they go to
``data/vlm/evaluation/described.raw`` and never leave this computer.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import time
from collections import Counter

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from PIL import Image

from cxr import releases
from cxr.checker import _CLAUSE, NEGATION, claimed_findings, respond, suspicions
from cxr.classifier.infer import calibrated
from cxr.classifier.second_opinion import second
from cxr.contracts import build_classification, build_detector_output, free_answer_ended
from cxr.data.annotations import truth_from_json
from cxr.description import describe_photo, ended
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS
from cxr.vlm.prompt import DESCRIPTION_BEGINS, LOOK_BEGINS, description_messages, free_messages

PNEUMONIA = "Apakah ada pneumonia?"
SIGNS = {"Consolidation", "Infiltration"}
SHADOW = re.compile(
    r"\b(?:pneumoni\w*|infiltra\w*|konsolidasi|opasitas|opacity|perselubungan)\b", re.IGNORECASE
)
AT_ONCE = 4


def says_yes(text: str) -> bool:
    """Something like a pneumonia is there, in a clause without a "tidak"."""
    return any(SHADOW.search(c) and not NEGATION.search(c) for c in _CLAUSE.split(text))


@torch.inference_mode()
def write(vlm, conversations: list, begins: str, longest: int, ended) -> list[str]:
    """Several pictures together, which is twice as fast. The prompts differ in length."""
    from cxr.vlm.infer import WhenComplete, _go_on

    texts = []
    vlm.processor.tokenizer.padding_side = "left"
    for n in range(0, len(conversations), AT_ONCE):
        some = conversations[n : n + AT_ONCE]
        inputs = vlm.processor.apply_chat_template(
            some,
            add_generation_prompt=True,
            tokenize=True,
            return_dict=True,
            return_tensors="pt",
            processor_kwargs={"padding": True},
        ).to(vlm.model.device, dtype=torch.bfloat16)
        asked = _go_on(vlm, inputs, begins)

        def text_of(ids: torch.Tensor, asked: int = asked) -> str:
            return vlm.processor.decode(ids[asked:], skip_special_tokens=True)

        stop = [WhenComplete(text_of, ended)]  # as in the app, or it would go on to the limit
        out = vlm.model.generate(
            **inputs, max_new_tokens=longest, stopping_criteria=stop, do_sample=False
        )
        texts += map(text_of, out)
        print(f"  {len(texts)} of {len(conversations)}", flush=True)
    return texts


def results(data, boxes: dict, own: dict, chosen: list[str]) -> tuple[dict, dict, dict]:
    """Each picture as MedGemma gets it, its boxes and its classification, as in the app."""
    from cxr.detector import infer as boxes_of
    from cxr.vlm.infer import prepared

    sizes, middles = (json.loads((data / f"{n}.json").read_text()) for n in ("sizes", "midlines"))
    ids = json.loads((data / "splits/vqa_val.json").read_text())
    raw = second(data, own["encoder"], ids, "val_")
    models = boxes_of.load([data / "detector" / m for m in boxes["members"]])
    pictures, found, classes = {}, {}, {}
    for i in chosen:
        pixels = np.asarray(Image.open(data / "png" / f"{i}.png"))
        (width, height), (h, w) = sizes[i], pixels.shape
        x, y = width / w, height / h
        some = [
            (label, s, (b[0] * x, b[1] * y, b[2] * x, b[3] * y))
            for label, s, b in boxes_of.find(models, pixels, boxes)
        ]
        found[i] = build_detector_output(i, width, height, some, middles[i] * width)
        n = ids.index(i)
        scores = {f: calibrated(float(raw[f][n]), own["lines"][f]) for f in FINDINGS}
        classes[i] = build_classification(
            own["version"], scores, own["limits"], own["tested"], found[i]
        )
        pictures[i] = prepared(pixels)
    del models
    torch.cuda.empty_cache()
    return pictures, found, classes


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pictures", type=int, default=60)
    a = p.parse_args()
    require("dua_signed")
    from cxr.api.answerer import graphics_card
    from cxr.vlm import infer

    data = ROOT / "data"
    release, boxes, own = (releases.current(data / n) for n in ("vlm", "detector", "classifier"))
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    ids = json.loads((data / "splits/vqa_val.json").read_text())
    two = {i: {b.label for b in truth[i].boxes if b.n_readers >= 2} for i in ids}
    one = {i: {b.label for b in truth[i].boxes} for i in ids}
    drawn = random.Random(2027).sample(sorted(ids), a.pictures)
    shadow = [i for i in ids if two[i] & SIGNS]
    chosen = list(dict.fromkeys([*drawn, *shadow]))
    pictures, found, classes = results(data, boxes, own, chosen)
    adapter = release["adapter"] and data / "vlm" / release["adapter"]
    vlm = infer.load(data / "vlm" / release["model"], adapter, graphics_card())

    def asked_of(i: str) -> tuple:
        return pictures[i], found[i], suspicions(classes[i])

    start = time.time()
    described = write(
        vlm,
        [description_messages(*asked_of(i)) for i in chosen],
        DESCRIPTION_BEGINS,
        infer.MAX_DESCRIPTION_TOKENS,
        ended,
    )
    answers = write(
        vlm,
        [free_messages(im, PNEUMONIA, f, (), s) for im, f, s in map(asked_of, chosen)],
        LOOK_BEGINS,
        infer.MAX_FREE_TOKENS,
        free_answer_ended,
    )
    print(f"{len(chosen)} pictures, {(time.time() - start) / len(chosen):.1f} s each for both")
    kept, shown = {}, {}
    for i, text, answer in zip(chosen, described, answers, strict=True):
        kept[i] = describe_photo(lambda _, t=text: t, found[i], classes[i], "m")
        shown[i] = respond(
            lambda *_, t=answer: t, found[i], PNEUMONIA, boxes["hits"], classes[i]
        ).text
    (data / "vlm/evaluation/described.raw").write_text(
        json.dumps(
            {
                i: {
                    "description": d,
                    "shown": kept[i].model_dump(),
                    "pneumonia": t,
                    "text": shown[i],
                }
                for i, d, t in zip(chosen, described, answers, strict=True)
            }
        ),
        encoding="utf-8",
    )
    print("parts shown:", dict(Counter(len(k.parts) for k in kept.values())))
    print("answers left empty:", sum(not t for t in shown.values()))
    groups = {
        "consolidation or infiltration": shadow,
        "drawn, nobody marked anything": [i for i in drawn if not one[i]],
        "drawn, marked, but no shadow": [
            i for i in drawn if one[i] and not one[i] & (SIGNS | {"Lung Opacity"})
        ],
    }
    for name, those in groups.items():
        said = sum(says_yes(" ".join(kept[i].sentences)) for i in those)
        yes = sum(says_yes(shown[i]) for i in those)
        both = sum(says_yes(" ".join(kept[i].sentences)) == says_yes(shown[i]) for i in those)
        print(f"{name}: {len(those)}; a shadow in the description {said}, in the answer {yes}; "
              f"the same in both {both}")  # fmt: skip
    # What no box and no hint says: how often is the description right about it?
    for name, those in {
        "drawn": drawn,
        "drawn, without any box": [i for i in drawn if not found[i].findings],
    }.items():
        alone = Counter()
        for i in those:
            known = {f.label for f in found[i].findings} | suspicions(classes[i])
            for label in claimed_findings(" ".join(kept[i].sentences)) - known:
                alone["named"] += 1
                alone["one radiologist or more"] += label in one[i]
                alone["two or more"] += label in two[i]
            alone["pictures with such a name"] += bool(
                claimed_findings(" ".join(kept[i].sentences)) - known
            )
        print(f"{name} ({len(those)}), named only by the description: {dict(alone)}")


if __name__ == "__main__":
    main()
