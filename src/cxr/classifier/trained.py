"""Train a small classifier on the features of ``cxr.classifier.encoders``.

    uv run --group train python -m cxr.classifier.trained rad-dino|medgemma|medsiglip|xrv

The encoder stays as published. Learned are only the 14 findings, from the pictures of one half,
and the other half gets the scores: the same halves as the box model, so that the two can be
compared and combined. Which kind of head, how fast and how long it learns and how strongly it is
held back is decided inside the training half alone. A picture counts for a finding if at least
two radiologists marked it, against it if none did, and not at all if one did.

``vqa_val`` belongs to neither half and decides nothing here. Its scores are the mean over the
heads of both halves, as the app would use them.

Writes the scores to ``data/classifier/trained-<name>.npz`` and the heads next to it. ``--again``
trains with the settings that were chosen before. Prints totals only. The locked test is never read.
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
import torch.nn.functional as F
from safetensors import safe_open
from safetensors.torch import save_file
from torch import nn

from cxr.classifier.encoders import ENCODERS
from cxr.classifier.metrics import auc
from cxr.data.annotations import ImageTruth, truth_from_json
from cxr.detector.data import MIN_READERS
from cxr.gates import ROOT, require
from cxr.labels import FINDINGS

EPOCHS = (4, 8, 12, 20, 30)  # looked at while choosing
PARTS = 3  # inner parts of a training half
SEEDS = 3  # heads that vote at the end


@dataclass(frozen=True)
class Setting:
    look: bool  # True: every finding looks for its own places. False: only the picture as a whole
    rate: float  # how fast it learns
    decay: float


SETTINGS = [
    Setting(look, rate, decay)
    for look in (False, True)
    for rate in (1e-4, 3e-4, 1e-3)
    for decay in (0.01, 1.0)
]


class Head(nn.Module):
    def __init__(self, size: int, look: bool, width: int = 256):
        super().__init__()
        self.look = look
        self.whole = nn.Sequential(nn.Dropout(0.2), nn.Linear(2 * size, len(FINDINGS)))
        if look:
            self.part = nn.Sequential(nn.Linear(size, width), nn.GELU(), nn.Dropout(0.3))
            self.where = nn.Linear(width, len(FINDINGS))
            self.what = nn.Parameter(torch.zeros(len(FINDINGS), width))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        """``x``: N x (1 + parts) x C, the picture as a whole first."""
        out = self.whole(torch.cat([x[:, 0], x[:, 1:].mean(1)], 1))
        if self.look:
            part = self.part(x[:, 1:])
            found = self.where(part).softmax(1).transpose(1, 2) @ part  # N x findings x width
            out = out + (found * self.what).sum(2)
        return out


def targets(truth: dict[str, ImageTruth], ids: list[str]) -> np.ndarray:
    """1 there, 0 not there, -1 the radiologists do not agree."""
    rows = []
    for i in ids:
        there, absent = truth[i].present(MIN_READERS), truth[i].absent()
        rows.append([1 if f in there else 0 if f in absent else -1 for f in FINDINGS])
    return np.array(rows, np.int8)


def mean_auc(scores: np.ndarray, y: np.ndarray) -> float:
    """Over the findings that have pictures on both sides."""
    columns = [(scores[:, k], y[:, k]) for k in range(y.shape[1])]
    each = [auc(s[t == 1], s[t == 0]) for s, t in columns if (t == 1).any() and (t == 0).any()]
    return float(np.mean(each))


def train(
    x: torch.Tensor,
    y: torch.Tensor,
    use: torch.Tensor,
    setting: Setting,
    seed: int,
    stops: tuple[int, ...],
) -> dict[int, tuple[Head, torch.Tensor, torch.Tensor]]:
    """On the pictures ``use``. A copy of the head at every stop, and how to scale features."""
    torch.manual_seed(seed)
    some = x[use[torch.randperm(len(use), device=use.device)[:500]]].float()  # all need too much
    groups = some[:, 0], some[:, 1:].flatten(0, 1)  # the picture as a whole, its parts
    mean = torch.stack([g.mean(0) for g in groups])
    sd = torch.stack([g.std(0) for g in groups]) + 1e-6
    del some, groups
    head = Head(x.shape[2], setting.look).to(x.device)
    optimizer = torch.optim.AdamW(head.parameters(), setting.rate, weight_decay=setting.decay)
    known, there = y >= 0, (y[use] == 1).sum(0).clamp(min=1)
    weight = ((y[use] == 0).sum(0) / there).sqrt()  # rare findings count more, not fully
    batch, kept = 64, {}
    steps, step = max(stops) * -(-len(use) // batch), 0
    for epoch in range(1, max(stops) + 1):
        head.train()
        for k in use[torch.randperm(len(use), device=use.device)].split(batch):
            for group in optimizer.param_groups:
                group["lr"] = setting.rate * min(1, (step + 1) / 50) * (1 - 0.9 * step / steps)
            loss = F.binary_cross_entropy_with_logits(
                head(scaled(x[k], mean, sd)),
                y[k].clamp(min=0).float(),
                pos_weight=weight,
                reduction="none",
            )
            optimizer.zero_grad()
            (loss * known[k]).sum().div(known[k].sum()).backward()
            optimizer.step()
            step += 1
        if epoch in stops:
            copy = Head(x.shape[2], setting.look).to(x.device).eval()
            copy.load_state_dict(head.state_dict())
            kept[epoch] = (copy, mean, sd)
    return kept


def scaled(x: torch.Tensor, mean: torch.Tensor, sd: torch.Tensor) -> torch.Tensor:
    """Limited, because a feature that is almost always 0 is enormous when it is not."""
    x = x.float()
    x = torch.cat([(x[:, :1] - mean[0]) / sd[0], (x[:, 1:] - mean[1]) / sd[1]], 1)
    return x.clamp(-10, 10)


@torch.inference_mode()
def scores(trained: tuple, x: torch.Tensor, use: torch.Tensor) -> np.ndarray:
    head, mean, sd = trained
    return torch.cat([head(scaled(x[k], mean, sd)) for k in use.split(256)]).cpu().numpy()


def choose(x: torch.Tensor, y: torch.Tensor) -> tuple[Setting, int, dict]:
    """The setting and number of epochs that do best on parts of this half that were left out."""
    part = torch.randperm(len(x), generator=torch.Generator().manual_seed(0)).to(x.device) % PARTS
    truth, table = y.cpu().numpy(), {}
    for setting in SETTINGS:
        out = {e: np.zeros(truth.shape, np.float32) for e in EPOCHS}
        for p in range(PARTS):
            learn, left_out = (part != p).nonzero()[:, 0], (part == p).nonzero()[:, 0]
            for epoch, one in train(x, y, learn, setting, 0, EPOCHS).items():
                out[epoch][left_out.cpu().numpy()] = scores(one, x, left_out)
        table |= {(setting, epoch): mean_auc(s, truth) for epoch, s in out.items()}
    setting, epoch = max(table, key=table.get)
    return setting, epoch, table


def store(heads: list[tuple[Head, torch.Tensor, torch.Tensor]], file: Path) -> None:
    numbers = {}
    for n, (head, mean, sd) in enumerate(heads):
        numbers |= {f"{n}.{k}": v for k, v in head.state_dict().items()}
        numbers |= {f"{n}.mean": mean, f"{n}.sd": sd}
    look = json.dumps([head.look for head, _, _ in heads])
    save_file({k: v.contiguous().cpu() for k, v in numbers.items()}, file, {"look": look})


def load(file: Path, device: str = "cpu") -> list[tuple[Head, torch.Tensor, torch.Tensor]]:
    with safe_open(file, "pt", device=device) as stored:
        numbers = {k: stored.get_tensor(k) for k in stored.keys()}  # noqa: SIM118  (not a dict)
        looks = json.loads(stored.metadata()["look"])
    heads = []
    for n, look in enumerate(looks):
        own = {k.removeprefix(f"{n}."): v for k, v in numbers.items() if k.startswith(f"{n}.")}
        mean, sd = own.pop("mean"), own.pop("sd")
        head = Head(mean.shape[1], look).to(device).eval()
        head.load_state_dict(own)
        heads.append((head, mean, sd))
    return heads


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", choices=ENCODERS)
    p.add_argument("--again", action="store_true", help="with the settings chosen before")
    a = p.parse_args()
    require("dua_signed")
    data = ROOT / "data"
    folder = data / "classifier/features"
    row = {i: k for k, i in enumerate(json.loads((folder / f"{a.name}.json").read_text()))}
    stored = np.load(folder / f"{a.name}.npy", mmap_mode="r")
    truth = truth_from_json(json.loads((data / "truth.json").read_text()))
    halves = [json.loads((data / f"splits/det_fold_{h}.json").read_text()) for h in (0, 1)]
    if set(halves[0]) & set(halves[1]):
        raise SystemExit("the two halves share pictures")

    def features(ids: list[str]) -> torch.Tensor:
        return torch.from_numpy(stored[[row[i] for i in ids]]).to("cuda")

    val = json.loads((data / "splits/vqa_val.json").read_text())
    if set(val) & (set(halves[0]) | set(halves[1])):
        raise SystemExit("a validation picture is in a training half")
    target: Path = data / "classifier" / f"trained-{a.name}.npz"
    before = json.loads(str(np.load(target)["report"])) if a.again else None
    start, ids, out, report, every, on_val = time.time(), [], [], [], [], []
    for h in (0, 1):
        x, y = features(halves[h]), torch.from_numpy(targets(truth, halves[h])).to("cuda")
        if before:
            setting = Setting(*(before[h][k] for k in ("look", "rate", "decay")))
            epoch, inner = before[h]["epochs"], before[h]["inner_auc"]
        else:
            setting, epoch, table = choose(x, y)
            inner = table[setting, epoch]
            for look in (False, True):
                best = max(v for (s, _), v in table.items() if s.look == look)
                print(f"half {h}, {'looks for places' if look else 'whole picture':17} {best:.3f}")
        everything = torch.arange(len(x), device=x.device)
        heads = [train(x, y, everything, setting, s, (epoch,))[epoch] for s in range(SEEDS)]
        del x
        other = features(halves[1 - h])
        everything = torch.arange(len(other), device=other.device)
        votes = np.mean([scores(head, other, everything) for head in heads], 0)
        other = features(val)
        everything = torch.arange(len(other), device=other.device)
        on_val += [scores(head, other, everything) for head in heads]
        every += heads
        del other
        report.append(asdict(setting) | {"epochs": epoch, "inner_auc": inner})
        print(f"half {h}, chosen: {report[-1]}")
        ids += halves[1 - h]
        out.append(votes)
        print(f"        other half: {mean_auc(votes, targets(truth, halves[1 - h])):.3f}")
    print(f"validation: {mean_auc(np.mean(on_val, 0), targets(truth, val)):.3f}")
    np.savez(
        target,
        ids=np.array(ids),
        scores=np.concatenate(out),
        val_ids=np.array(val),
        val_scores=np.mean(on_val, 0),
        report=json.dumps(report),
    )
    store(every, target.with_suffix(".safetensors"))
    print(f"{len(ids)} pictures, {time.time() - start:.0f} s")


if __name__ == "__main__":
    main()
