"""Pictures into numbers with a published X-ray model that stays as it is (docs/second_opinion.md).

    uv run --group train python -m cxr.classifier.encoders rad-dino|medgemma|medsiglip|xrv

- ``rad-dino``: microsoft/rad-dino (MIT). None of our pictures is in its list of training pictures.
- ``medgemma``: the image encoder inside MedGemma 1.5, a MedSigLIP that reads 896 pixels.
- ``medsiglip``: google/medsiglip-448. Its terms have to be accepted on Hugging Face first.
- ``xrv``: TorchXRayVision's last layer before its own 18 answers, for comparison.

Keeps for every picture one vector for the whole and 16 x 16 for its parts, in
``data/classifier/features/<name>.npy``. Only pictures outside the locked test are read.
"""

from __future__ import annotations

import argparse
import json
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
import torch.nn.functional as F
from PIL import Image
from torch import nn

from cxr.classifier import xrv
from cxr.gates import ROOT, require

GRID = 16
SPLITS = ("vqa_train", "vqa_val", "det_extra")  # never vqa_test

# A batch of pictures to (whole: N x C, parts: N x C x h x w).
Run = Callable[[torch.Tensor], tuple[torch.Tensor, torch.Tensor]]


@dataclass(frozen=True)
class Encoder:
    model: nn.Module
    run: Run
    prepare: Callable[[Image.Image], torch.Tensor]
    batch: int


def padded(picture: Image.Image, side: int) -> Image.Image:
    """The whole picture in a black square. Cutting a square out would lose the lung bases."""
    scale = side / max(picture.size)
    size = [max(1, round(s * scale)) for s in picture.size]
    square = Image.new("L", (side, side))
    small = picture.resize(size, Image.Resampling.BICUBIC)
    square.paste(small, ((side - size[0]) // 2, (side - size[1]) // 2))
    return square


def grey(picture: Image.Image, mean: float, sd: float) -> torch.Tensor:
    return ((torch.from_numpy(np.array(picture, np.float32)) / 255 - mean) / sd)[None]


def _grid(tokens: torch.Tensor) -> torch.Tensor:
    side = round(tokens.shape[1] ** 0.5)
    return tokens.transpose(1, 2).unflatten(2, (side, side))


def _ready(model: nn.Module, device: str) -> nn.Module:
    """In half precision on the graphics card. Processors are slow with that."""
    return model.to(device, torch.float16 if device == "cuda" else torch.float32).eval()


def _coloured(model: nn.Module, x: torch.Tensor) -> torch.Tensor:
    """Three equal channels, where and how the model is right now."""
    weight = next(model.parameters())
    return x.to(weight.device, weight.dtype).expand(-1, 3, -1, -1)


def rad_dino(data: Path, device: str = "cuda") -> Encoder:
    from transformers import AutoModel

    folder = data / "classifier/rad-dino"
    model = _ready(AutoModel.from_pretrained(folder, local_files_only=True), device)

    def run(x: torch.Tensor):
        out = model(pixel_values=_coloured(model, x)).last_hidden_state
        return out[:, 0], _grid(out[:, 1:])

    return Encoder(model, run, lambda p: grey(padded(p, 518), 0.5307, 0.2583), 8)


def _siglip(model: nn.Module, side: int, batch: int, device: str) -> Encoder:
    model = _ready(model, device)

    def run(x: torch.Tensor):
        parts = model(pixel_values=_coloured(model, x)).last_hidden_state
        return parts.mean(1), _grid(parts)

    def prepare(p: Image.Image) -> torch.Tensor:  # stretched to a square, as in its training
        return grey(p.resize((side, side), Image.Resampling.BILINEAR), 0.5, 0.5)

    return Encoder(model, run, prepare, batch)


def medgemma(data: Path, device: str = "cuda") -> Encoder:
    from safetensors import safe_open
    from transformers import SiglipVisionConfig, SiglipVisionModel

    folder = data / "vlm/source/medgemma-1.5-4b-it"
    config = json.loads((folder / "config.json").read_text())["vision_config"]
    model = SiglipVisionModel(SiglipVisionConfig(**config)).half()
    weights = json.loads((folder / "model.safetensors.index.json").read_text())["weight_map"]
    start, numbers = "vision_tower.", {}
    for file in {f for name, f in weights.items() if name.startswith(start)}:
        with safe_open(folder / file, "pt") as stored:
            for name in stored.keys():  # noqa: SIM118  (not a dict)
                if name.startswith(start):
                    numbers[name.removeprefix(start)] = stored.get_tensor(name)
    wanted = set(model.state_dict())
    if not set(numbers) <= wanted:  # newer versions of transformers dropped the outer name
        numbers = {k.removeprefix("vision_model."): v for k, v in numbers.items()}
    model.load_state_dict(numbers)
    return _siglip(model, 896, 2, device)


def medsiglip(data: Path, device: str = "cuda") -> Encoder:
    from transformers import SiglipVisionModel

    folder = data / "classifier/medsiglip-448"
    model = SiglipVisionModel.from_pretrained(folder, dtype=torch.float16, local_files_only=True)
    return _siglip(model, 448, 8, device)


def torchxrayvision(data: Path, device: str = "cuda") -> Encoder:
    model = xrv.load(data / "classifier/densenet121-res224-all.safetensors").to(device)

    def run(x: torch.Tensor):
        parts = F.relu(model.features(x.to(device)))
        return parts.mean((2, 3)), parts

    return Encoder(model, run, lambda p: xrv.prepared(np.asarray(p)), 32)


ENCODERS = {
    "rad-dino": rad_dino,
    "medgemma": medgemma,
    "medsiglip": medsiglip,
    "xrv": torchxrayvision,
}


def pictures(data: Path) -> list[str]:
    ids = [i for n in SPLITS for i in json.loads((data / f"splits/{n}.json").read_text())]
    if set(ids) & set(json.loads((data / "splits/vqa_test.json").read_text())):
        raise SystemExit("a picture of the locked test is in another split")
    return ids


@torch.inference_mode()
def features(encoder: Encoder, batch: torch.Tensor) -> torch.Tensor:
    """N x (1 + 256) x C, half precision: the picture as a whole first, then its parts."""
    whole, parts = encoder.run(batch)
    parts = F.adaptive_avg_pool2d(parts.float(), GRID).flatten(2).transpose(1, 2)
    return torch.cat([whole.float()[:, None], parts], 1).half()


def finished(out: np.ndarray, batch: int) -> int:
    """How many pictures an earlier run wrote. Its last batch may be incomplete, so it is redone."""
    low, high = 0, len(out)
    while low < high:
        middle = (low + high) // 2
        low, high = (middle + 1, high) if out[middle].any() else (low, middle)
    return max(0, (low - 1) // batch * batch)


@torch.inference_mode()
def extract(encoder: Encoder, files: list[Path], target: Path | None) -> np.ndarray:
    """N x (1 + 256) x C, half precision. Written while it runs, because it may be large, and
    continued where an earlier run was stopped."""
    out, done = None, 0
    if target and target.exists():
        out = np.lib.format.open_memmap(target, "r+")
        if len(out) != len(files):
            raise SystemExit(f"{target.name} belongs to another list of pictures")
        done = finished(out, encoder.batch)

    def read(file: Path) -> torch.Tensor:
        with Image.open(file) as picture:
            return encoder.prepare(picture.convert("L"))

    with ThreadPoolExecutor(6) as pool:
        for k in range(done, len(files), encoder.batch):
            batch = torch.stack(list(pool.map(read, files[k : k + encoder.batch])))
            both = features(encoder, batch).cpu().numpy()
            if not np.isfinite(both).all():
                raise SystemExit("the encoder gave numbers that are not finite")
            if out is None:
                shape = (len(files), *both.shape[1:])
                out = (
                    np.zeros(shape, np.float16)
                    if target is None
                    else np.lib.format.open_memmap(target, "w+", np.float16, shape)
                )
            out[done : done + len(both)] = both
            done += len(both)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name", choices=ENCODERS)
    p.add_argument("--time", type=int, help="only time this many pictures, keep nothing")
    a = p.parse_args()
    require("dua_signed")
    data = ROOT / "data"
    ids = pictures(data)[: a.time]
    files = [data / "png" / f"{i}.png" for i in ids]
    encoder, folder = ENCODERS[a.name](data), data / "classifier/features"
    folder.mkdir(parents=True, exist_ok=True)
    start, unfinished = time.time(), folder / f"{a.name}.part.npy"
    shape = extract(encoder, files, None if a.time else unfinished).shape
    seconds = time.time() - start
    print(f"{a.name}: {shape}, {seconds:.0f} s, {seconds / len(ids):.3f} s per picture")
    print(f"most memory {torch.cuda.max_memory_allocated() / 2**20:.0f} MiB")
    if not a.time:
        unfinished.replace(folder / f"{a.name}.npy")
        (folder / f"{a.name}.json").write_text(json.dumps(ids))


if __name__ == "__main__":
    main()
