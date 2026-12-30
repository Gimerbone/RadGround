"""TorchXRayVision's DenseNet121: which of 18 findings a whole picture may show. It draws no boxes.

Weights ``densenet121-res224-all`` (Apache 2.0), trained on NIH, PadChest, CheXpert, MIMIC-CXR,
Google, OpenI and RSNA, so not on VinDr-CXR. **Never use its ``resnet50-res512-all`` here: that one
was trained on VinDr-CXR**, perhaps on our locked test pictures too.

The published file is a pickled model of an old PyTorch. ``convert`` takes only the numbers out of
it, runs none of its code, and stores them as safetensors.
"""

from __future__ import annotations

import pickle
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from PIL import Image
from safetensors.torch import load_file, save_file
from torch import nn
from torchvision.models import densenet121

SOURCE = "torchxrayvision/densenet121-res224-all"
SHA256 = "56524913dd16a906422e8d8b66a7a5c46be1d82eb7ac012d8103776f1aa68899"
SIDE = 224
OUTPUTS = (
    "Atelectasis", "Consolidation", "Infiltration", "Pneumothorax", "Edema", "Emphysema",
    "Fibrosis", "Effusion", "Pneumonia", "Pleural_Thickening", "Cardiomegaly", "Nodule", "Mass",
    "Hernia", "Lung Lesion", "Fracture", "Lung Opacity", "Enlarged Cardiomediastinum",
)  # fmt: skip
# Our finding -> its outputs; the highest one counts. It has nothing for calcification.
MEANS: dict[str, tuple[str, ...]] = {
    "Atelectasis": ("Atelectasis",),
    "Cardiomegaly": ("Cardiomegaly",),
    "Consolidation": ("Consolidation",),
    "Infiltration": ("Infiltration",),
    "Lung Opacity": ("Lung Opacity",),
    "Nodule/Mass": ("Nodule", "Mass"),
    "Other lesion": ("Lung Lesion",),
    "Pleural effusion": ("Effusion",),
    "Pleural thickening": ("Pleural_Thickening",),
    "Pneumothorax": ("Pneumothorax",),
    "Pulmonary fibrosis": ("Fibrosis",),
}


def build() -> nn.Module:
    model = densenet121(weights=None, num_classes=len(OUTPUTS))
    model.features.conv0 = nn.Conv2d(1, 64, kernel_size=7, stride=2, padding=3, bias=False)
    return model


class _Part:
    """Stands in for every class in the file, so that none of its code runs."""

    dump_patches = False  # PyTorch asks every class for this

    def __setstate__(self, state):
        self.__dict__.update(state)


class _NumbersOnly(pickle.Unpickler):
    ALLOWED = {
        ("collections", "OrderedDict"),
        ("torch", "FloatStorage"),
        ("torch", "LongStorage"),
        ("torch._utils", "_rebuild_parameter"),
        ("torch._utils", "_rebuild_tensor_v2"),
    }

    PARTS = ("torch.nn.modules.", "torchxrayvision.models")

    def find_class(self, module, name):
        if (module, name) in self.ALLOWED:
            return super().find_class(module, name)
        if module.startswith(self.PARTS):
            return _Part
        raise pickle.UnpicklingError(f"unexpected content: {module}.{name}")


def _numbers(part: _Part, before: str = "") -> dict[str, torch.Tensor]:
    found = {}
    for group in ("_parameters", "_buffers"):
        for name, value in getattr(part, group, {}).items():
            if value is not None:
                found[before + name] = value.detach().clone()
    for name, inner in getattr(part, "_modules", {}).items():
        found |= _numbers(inner, f"{before}{name}.")
    return found


def convert(published: Path, target: Path) -> None:
    reader = SimpleNamespace(
        __name__="numbers only",
        Unpickler=_NumbersOnly,
        load=lambda f, **more: _NumbersOnly(f, **more).load(),
    )
    whole = torch.load(published, map_location="cpu", pickle_module=reader, weights_only=False)
    numbers = _numbers(whole)
    model = build()
    model.load_state_dict(numbers)  # refuses anything missing or left over
    target.parent.mkdir(parents=True, exist_ok=True)
    save_file(model.state_dict(), target)


def load(weights: Path) -> nn.Module:
    model = build()
    model.load_state_dict(load_file(weights))
    return model.eval()


def prepared(pixels: np.ndarray) -> torch.Tensor:
    """As in its training: the middle square, 224 pixels, black -1024 and white 1024."""
    height, width = pixels.shape
    side = min(height, width)
    x, y = (width - side) // 2, (height - side) // 2
    square = Image.fromarray(pixels[y : y + side, x : x + side])
    small = np.asarray(square.resize((SIDE, SIDE), Image.Resampling.BILINEAR), dtype=np.float32)
    return torch.from_numpy(small / 255 * 2048 - 1024)[None]


@torch.inference_mode()
def scores(model: nn.Module, pictures: torch.Tensor) -> torch.Tensor:
    """One row per picture, one column per output, 0 to 1. Not calibrated."""
    device = next(model.parameters()).device
    return model(pictures.to(device)).sigmoid().cpu()


def of_finding(row: np.ndarray, finding: str) -> float:
    return float(max(row[OUTPUTS.index(o)] for o in MEANS[finding]))
