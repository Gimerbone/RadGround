"""Train one fold of a model that finds the boxes. Can be stopped and resumed at any time.

    uv run --group train python -m cxr.detector.train --fold 0

On a 6 GB card add ``--batch 1 --recompute``. ``--kind rtdetr`` trains RT-DETRv2 instead of the
grounding model, on the same pictures, into ``rtdetr-fold0`` and ``rtdetr-fold1``.

Run the same command again to go on where it stopped. To stop, press Ctrl+C or create the
file ``data/detector/STOP``. Everything is saved under ``data/detector``, which Git ignores.
Choices are made on ``vqa_val`` only. The test images are never loaded.
"""

from __future__ import annotations

import argparse
import copy
import ctypes
import json
import math
import signal
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from torch import nn

from cxr.detector import kinds
from cxr.detector.data import Item, batches, epoch_order, load_items
from cxr.eval.metrics import (
    DetectionImage,
    average_precision,
    mean_ap,
    normal_images_with_any_box,
    sensitivity_at_fp,
)
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS


@dataclass(frozen=True)
class Settings:
    kind: str = "grounding"
    epochs: int = 12
    side: int = 1024
    batch: int = 4
    accumulate: int = 2  # 8 images per optimiser step
    recompute: bool = False
    rounded: bool = False
    lr: float = 5e-5
    backbone_lr: float = 5e-6
    weight_decay: float = 1e-4
    clip: float = 0.1
    warmup_steps: int = 200
    ema: float = 0.999
    seed: int = 2026


def lr_factor(step: int, total: int, warmup: int) -> float:
    """Linear warm-up, then a cosine down to 5%."""
    if step < warmup:
        return (step + 1) / warmup
    done = (step - warmup) / max(1, total - warmup)
    return 0.05 + 0.95 * 0.5 * (1 + math.cos(math.pi * min(1.0, done)))


def groups(model: nn.Module, s: Settings) -> list[dict]:
    parts: dict[tuple[bool, bool], list] = {}
    for name, p in model.named_parameters():
        if p.requires_grad:
            parts.setdefault(("backbone" in name, p.ndim > 1), []).append(p)
    return [
        {
            "params": params,
            "lr": s.backbone_lr if backbone else s.lr,
            "base": s.backbone_lr if backbone else s.lr,
            "weight_decay": s.weight_decay if decay else 0.0,
        }
        for (backbone, decay), params in parts.items()
    ]


def scores_of(images: list[DetectionImage]) -> dict:
    per_class = {f: average_precision(images, f) for f in FINDINGS}
    return {
        "map50": mean_ap(images, FINDINGS),
        "map40": mean_ap(images, FINDINGS, 0.4),
        "sensitivity_at_1_fp": sensitivity_at_fp(images, FINDINGS),
        "normal_with_box_at_0.3": normal_images_with_any_box(images, 0.3),
        "ap50": {f: None if math.isnan(v) else round(v, 4) for f, v in per_class.items()},
    }


def evaluate(model: nn.Module, items: list[Item], s: Settings, device: torch.device) -> dict:
    images = []
    predict = kinds.functions(s.kind).predict
    for batch in batches(items, range(len(items)), s.side, s.batch):
        for (item, *_), found in zip(batch, predict(model, batch, device), strict=True):
            truth = [(FINDINGS[k], b) for k, b in zip(item.labels, item.boxes, strict=True)]
            images.append(DetectionImage(truth, found, item.is_normal))
    return scores_of(images)


class Trainer:
    def __init__(
        self,
        folder: Path,
        train: list[Item],
        val: list[Item],
        s: Settings,
        device: torch.device,
        make_model: Callable[[], nn.Module] | None = None,
    ) -> None:
        if {i.image_id for i in train} & {i.image_id for i in val}:
            raise ValueError("an image is in both training and validation")
        self.folder, self.train, self.val, self.s, self.device = folder, train, val, s, device
        torch.manual_seed(s.seed)
        self.use = kinds.functions(s.kind)
        self.model = (make_model or self.use.build)().to(device)
        self.ema = copy.deepcopy(self.model).requires_grad_(False)
        if s.recompute:
            self.use.recompute(self.model)
        self.optimiser = torch.optim.AdamW(groups(self.model, s))
        self.epoch = self.batch = self.step = 0
        self.best = -1.0
        self.seconds = 0.0
        self.losses: list[float] = []
        self.history: list[dict] = []
        self.batches_per_epoch = math.ceil(len(train) / s.batch)
        self.steps_per_epoch = math.ceil(self.batches_per_epoch / s.accumulate)
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / "last.pt").exists():
            self._load()

    # Only ever called between optimiser steps, so no half-collected gradient is lost.
    def save(self) -> None:
        state = {
            "settings": asdict(self.s),
            "images": len(self.train),
            "model": self.model.state_dict(),
            "ema": self.ema.state_dict(),
            "optimiser": self.optimiser.state_dict(),
            "epoch": self.epoch,
            "batch": self.batch,
            "step": self.step,
            "best": self.best,
            "seconds": self.seconds,
            "losses": self.losses,
            "history": self.history,
            "rng": torch.get_rng_state(),
            "cuda_rng": torch.cuda.get_rng_state() if self.device.type == "cuda" else None,
        }
        partial = self.folder / "last.partial"
        torch.save(state, partial)
        partial.replace(self.folder / "last.pt")

    def _load(self) -> None:
        # On the CPU first: a second copy on a 6 GB card would not fit.
        state = torch.load(self.folder / "last.pt", map_location="cpu", weights_only=True)
        if state["settings"] != asdict(self.s) or state["images"] != len(self.train):
            raise ValueError(f"{self.folder} holds a run with other settings or images")
        self.model.load_state_dict(state["model"])
        self.ema.load_state_dict(state["ema"])
        self.optimiser.load_state_dict(state["optimiser"])
        for name in ("epoch", "batch", "step", "best", "seconds", "losses", "history"):
            setattr(self, name, state[name])
        torch.set_rng_state(state["rng"])
        if state["cuda_rng"] is not None and self.device.type == "cuda":
            torch.cuda.set_rng_state(state["cuda_rng"])

    def _update(self) -> None:
        total = self.steps_per_epoch * self.s.epochs
        factor = lr_factor(self.step, total, self.s.warmup_steps)
        for group in self.optimiser.param_groups:
            group["lr"] = group["base"] * factor
        nn.utils.clip_grad_norm_(self.model.parameters(), self.s.clip)
        self.optimiser.step()
        self.optimiser.zero_grad(set_to_none=True)
        self.step += 1
        keep = self.s.ema * (1 - math.exp(-self.step / 500))
        # Not state_dict(): it lists weights shared by two parts twice.
        with torch.no_grad():
            for old, new in zip(self.ema.parameters(), self.model.parameters(), strict=True):
                old.lerp_(new, 1 - keep)
            for old, new in zip(self.ema.buffers(), self.model.buffers(), strict=True):
                old.copy_(new)

    def run(
        self,
        should_stop: Callable[[], bool] = lambda: False,
        save_every: float = 600,
        log: Callable[[str], None] = print,
    ) -> bool:
        """True when all epochs are done, False when it was asked to stop."""
        s = self.s
        clock = saved = mark = time.monotonic()
        seen = 0

        def pause() -> None:
            nonlocal clock, saved
            now = time.monotonic()
            self.seconds += now - clock
            self.save()
            clock = saved = time.monotonic()

        while self.epoch < s.epochs:
            order = epoch_order(len(self.train), s.seed, self.epoch)[self.batch * s.batch :]
            self.use.train_mode(self.model)
            mark, seen = time.monotonic(), 0
            stream = batches(
                self.train,
                order,
                s.side,
                s.batch,
                (s.seed, self.epoch),
                texts=s.kind == "grounding",
            )
            for batch in stream:
                # The last group of an epoch can be shorter.
                start = self.batch // s.accumulate * s.accumulate
                size = min(s.accumulate, self.batches_per_epoch - start)
                loss = self.use.loss_of(self.model, batch, self.device, s.rounded)
                if not torch.isfinite(loss):
                    raise FloatingPointError(f"loss is not finite at step {self.step}")
                (loss / size).backward()
                self.losses.append(loss.item())
                self.batch += 1
                seen += len(batch)
                if self.batch % s.accumulate and self.batch < self.batches_per_epoch:
                    continue
                self._update()
                if self.step % 50 == 0:
                    log(
                        f"epoch {self.epoch + 1}/{s.epochs} "
                        f"image {self.batch * s.batch}/{len(self.train)} "
                        f"loss {np.mean(self.losses[-200:]):.2f} "
                        f"{(time.monotonic() - mark) / seen:.3f} s/image"
                    )
                    mark, seen = time.monotonic(), 0
                if should_stop():
                    stream.close()
                    pause()
                    return False
                if time.monotonic() - saved > save_every:
                    pause()
            metrics = evaluate(self.ema, self.val, s, self.device)
            entry = {
                "epoch": self.epoch + 1,
                "loss": round(float(np.mean(self.losses)), 3),
                **{k: round(v, 4) if isinstance(v, float) else v for k, v in metrics.items()},
            }
            self.history.append(entry)
            if metrics["map50"] > self.best:
                self.best = metrics["map50"]
                partial = self.folder / "best.partial"
                torch.save(self.ema.state_dict(), partial)
                partial.replace(self.folder / "best.pt")
            self.epoch, self.batch, self.losses = self.epoch + 1, 0, []
            pause()
            report = {
                "settings": asdict(s),
                "hours": round(self.seconds / 3600, 3),
                "history": self.history,
            }
            (self.folder / "history.json").write_text(json.dumps(report, indent=1))
            log(json.dumps({k: v for k, v in entry.items() if k != "ap50"}))
            if should_stop() and self.epoch < s.epochs:
                return False
        return True


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fold", type=int, choices=(0, 1), required=True)
    p.add_argument("--kind", choices=kinds.MODULES, default=Settings.kind)
    p.add_argument("--epochs", type=int, default=Settings.epochs)
    p.add_argument("--side", type=int, default=Settings.side)
    p.add_argument("--batch", type=int, choices=(1, 2, 4, 8), default=Settings.batch)
    p.add_argument("--recompute", action="store_true", help="less memory, more time")
    p.add_argument("--rounded", action="store_true", help="bfloat16: faster, less exact")
    p.add_argument("--max-hours", type=float, default=24)
    p.add_argument("--limit", type=int, help="trial run: only this many training images")
    p.add_argument("--val-limit", type=int, help="trial run: only this many validation images")
    p.add_argument("--stop-after-steps", type=int, help="trial run: stop at this optimiser step")
    p.add_argument("--name", help="folder under data/detector")
    a = p.parse_args()
    require("dua_signed")

    data = ROOT / "data"
    base = data / "detector"
    stop_file = base / "STOP"
    if stop_file.exists():
        sys.exit(f"{stop_file} exists. Delete it to train.")

    def ids(name: str, limit: int | None) -> list[str]:
        found = json.loads((data / "splits" / f"{name}.json").read_text())
        return found if limit is None else found[:limit]

    train = load_items(data, ids(f"det_fold_{a.fold}", a.limit))
    val = load_items(data, ids("vqa_val", a.val_limit))
    free, total = torch.cuda.mem_get_info()
    # Windows would quietly spill into slow system memory. Fail instead.
    torch.cuda.set_per_process_memory_fraction(min(1.0, (free - 200 * 2**20) / total))
    prefix = "" if a.kind == "grounding" else f"{a.kind}-"
    folder = base / (a.name or f"{prefix}fold{a.fold}")
    settings = Settings(
        kind=a.kind,
        epochs=a.epochs,
        side=a.side,
        batch=a.batch,
        accumulate=8 // a.batch,
        recompute=a.recompute,
        rounded=a.rounded,
    )
    # Matrix products with 10 instead of 23 binary digits, sums exact: fast and exact enough.
    torch.backends.cuda.matmul.allow_tf32 = torch.backends.cudnn.allow_tf32 = True
    trainer = Trainer(folder, train, val, settings, torch.device("cuda"))
    print(f"{len(train)} images, epoch {trainer.epoch + 1}, step {trainer.step}", flush=True)

    asked = False

    def ask(*_) -> None:
        nonlocal asked
        asked = True
        print("Stopping after this step ...", flush=True)

    signal.signal(signal.SIGINT, ask)
    if sys.platform == "win32":  # no sleep while this process runs. Closing the lid still sleeps.
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    end = time.monotonic() + a.max_hours * 3600

    def should_stop() -> bool:
        return (
            asked
            or stop_file.exists()
            or time.monotonic() > end
            or (a.stop_after_steps is not None and trainer.step >= a.stop_after_steps)
        )

    done = trainer.run(should_stop, log=lambda text: print(text, flush=True))
    print(
        f"{'Finished' if done else 'Stopped, run the same command to go on'}: "
        f"step {trainer.step}, {trainer.seconds / 3600:.2f} h, "
        f"peak {torch.cuda.max_memory_reserved() / 2**30:.2f} GB",
        flush=True,
    )


if __name__ == "__main__":
    main()
