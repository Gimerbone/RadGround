"""Time real training steps of the detector. Saves no weights and prints totals only.

uv run --group train python -m cxr.detector.speed --model r50 --size 1024 --batch 1
"""

from __future__ import annotations

import argparse
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from PIL import Image
from transformers import AutoModelForObjectDetection

from cxr.gates import ROOT, require
from cxr.labels import FINDINGS

MODELS = {"r50": "PekingU/rtdetr_v2_r50vd", "r18": "PekingU/rtdetr_v2_r18vd"}


def load(image_id: str, truth: dict, sizes: dict, side: int) -> tuple[torch.Tensor, dict]:
    """Aspect ratio kept, padded bottom right, boxes as normalised cx, cy, w, h."""
    width, height = sizes[image_id]
    scale = side / max(width, height)
    with Image.open(ROOT / "data/png" / f"{image_id}.png") as image:
        small = image.convert("L").resize((round(width * scale), round(height * scale)))
    canvas = np.zeros((side, side), np.uint8)
    canvas[: small.height, : small.width] = np.asarray(small)
    boxes = [b for b in truth[image_id]["boxes"] if b["n_readers"] >= 2]
    xyxy = np.array([b["box"] for b in boxes], np.float32).reshape(-1, 4) * scale / side
    centre, extent = (xyxy[:, :2] + xyxy[:, 2:]) / 2, xyxy[:, 2:] - xyxy[:, :2]
    return torch.from_numpy(canvas), {
        "class_labels": torch.tensor([FINDINGS.index(b["label"]) for b in boxes]).long(),
        "boxes": torch.from_numpy(np.concatenate([centre, extent], 1)),
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", choices=MODELS, default="r50")
    p.add_argument("--size", type=int, default=1024)
    p.add_argument("--batch", type=int, default=1)
    p.add_argument("--steps", type=int, default=50)
    p.add_argument("--warmup", type=int, default=5)
    a = p.parse_args()
    require("dua_signed")

    data = ROOT / "data"
    truth, sizes = (json.loads((data / f).read_text()) for f in ("truth.json", "sizes.json"))
    ids = json.loads((data / "splits/det_fold_0.json").read_text())
    n = a.steps + a.warmup
    chosen = random.Random(0).sample(ids, n * a.batch)

    free, total = torch.cuda.mem_get_info()
    # Windows would quietly spill into slow system memory. Fail instead.
    torch.cuda.set_per_process_memory_fraction(min(1.0, (free - 200 * 2**20) / total))
    torch.manual_seed(0)
    model = AutoModelForObjectDetection.from_pretrained(
        MODELS[a.model],
        num_labels=len(FINDINGS),
        ignore_mismatched_sizes=True,
        anchor_image_size=None,
        token=False,
    ).cuda()
    model.train()
    optimiser = torch.optim.AdamW(model.parameters(), lr=5e-5, weight_decay=1e-4)
    out = {"model": a.model, "size": a.size, "batch": a.batch, "free_gb": round(free / 2**30, 2)}
    times, waits, losses = [], [], []
    try:
        with ThreadPoolExecutor(4) as pool:
            jobs = [pool.submit(load, i, truth, sizes, a.size) for i in chosen]
            for step in range(n):
                t0 = time.perf_counter()
                batch = [j.result() for j in jobs[step * a.batch : (step + 1) * a.batch]]
                t1 = time.perf_counter()
                pixels = torch.stack([b[0] for b in batch]).cuda()[:, None].float() / 255
                labels = [{k: v.cuda() for k, v in b[1].items()} for b in batch]
                with torch.autocast("cuda", torch.bfloat16):
                    loss = model(pixel_values=pixels.expand(-1, 3, -1, -1), labels=labels).loss
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 0.1)
                optimiser.step()
                optimiser.zero_grad(set_to_none=True)
                losses.append(loss.item())  # waits for the GPU
                if step >= a.warmup:
                    waits.append(t1 - t0)
                    times.append(time.perf_counter() - t0)
        out |= {
            "seconds_per_image": round(float(np.mean(times)) / a.batch, 3),
            "median_step": round(float(np.median(times)), 3),
            "slowest_step": round(max(times), 3),
            "loading_share": round(sum(waits) / sum(times), 3),
            "loss_first10_last10": [
                round(float(np.mean(x)), 2) for x in (losses[:10], losses[-10:])
            ],
            "all_finite": bool(np.isfinite(losses).all()),
        }
    except torch.OutOfMemoryError:
        out["result"] = "out of memory"
    out["peak_gb"] = round(torch.cuda.max_memory_reserved() / 2**30, 2)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
