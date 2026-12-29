"""The two models that can find the boxes. Everything else uses them through the same functions.

* ``grounding``: MM Grounding DINO, looks for a written finding (``cxr.detector.model``).
* ``rtdetr``: RT-DETRv2, finds the 14 findings and reads no text (``cxr.detector.rtdetr``).
"""

from __future__ import annotations

import json
from importlib import import_module
from pathlib import Path
from types import ModuleType

import pandas  # noqa: F401  (must be imported before torch on Windows)
import torch
from torch import nn

MODULES = {"grounding": "cxr.detector.model", "rtdetr": "cxr.detector.rtdetr"}
NAMES = {"grounding": "mm-gdino-t", "rtdetr": "rtdetrv2-r50"}  # in the names of versions
# Room on the graphics card for one picture at a time, both halves loaded. Measured: 2.8 and 0.6
GPU_BYTES = {"grounding": 3 * 2**30, "rtdetr": 2**30}  # with less they run on the processor
_KIND_OF_TYPE = {"mm-grounding-dino": "grounding", "rt_detr_v2": "rtdetr"}


def functions(kind: str) -> ModuleType:
    """``build``, ``load_folder``, ``train_mode``, ``recompute``, ``loss_of``, ``predict``."""
    return import_module(MODULES[kind])


def of(model: nn.Module) -> ModuleType:
    return functions(_KIND_OF_TYPE[model.config.model_type])


def of_folder(folder: Path) -> str:
    return _KIND_OF_TYPE[json.loads((folder / "config.json").read_text())["model_type"]]


def load_folder(folder: Path) -> nn.Module:
    """A released model of either kind, from disk only."""
    return functions(of_folder(folder)).load_folder(folder)


def settings_of(fold: Path) -> dict:
    """How a fold was trained. Folds from before there were two kinds are grounding models."""
    return {"kind": "grounding"} | json.loads((fold / "history.json").read_text())["settings"]


def trained(fold: Path) -> nn.Module:
    """The best weights of a trained fold."""
    model = functions(settings_of(fold)["kind"]).build()
    best = torch.load(fold / "best.pt", map_location="cpu", weights_only=True)
    model.load_state_dict(best)
    return model


def version_name(folds: dict[str, str]) -> str:
    """``{"rtdetr-fold0": "rtdetr", ...}`` to ``rtdetrv2-r50-fold0-...``."""
    parts = []
    for kind in dict.fromkeys(folds.values()):
        parts += [NAMES[kind], *(f.removeprefix(f"{kind}-") for f, k in folds.items() if k == kind)]
    return "-".join(parts)
