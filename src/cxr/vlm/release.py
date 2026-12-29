"""Make a version of MedGemma available to the desktop app.

    uv run python -m cxr.vlm.release                                     # as Google published it
    uv run python -m cxr.vlm.release --adapter <folder> --name ft-r2     # a LoRA training on top
    uv run python -m cxr.vlm.release --model <folder> --name ft-merged   # a whole trained model

A whole model is rounded to 4 bits once and stored, so that it fits on a 6 GB card and starts
faster. A LoRA training is only stored next to a rounded model. The new version is used from the
next start of the service on; ``cxr.releases`` switches back.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from cxr import releases
from cxr.gates import ROOT

SOURCE = ROOT / "data/vlm/source/medgemma-1.5-4b-it"
UNTRAINED = "medgemma-1.5-4b-untrained"


def store_model(folder: Path, source: Path, name: str, trained: bool, device: str = "cuda") -> dict:
    from cxr.vlm.infer import in_4_bit, load

    version, target = releases.new_version(folder, name)
    vlm = load(source, device=device, quantization_config=in_4_bit())
    vlm.model.save_pretrained(target / "model")
    vlm.processor.save_pretrained(target / "model")
    model = f"releases/{version}/model"
    release = {"version": version, "trained": trained, "model": model, "adapter": None}
    releases.publish(folder, release)
    return release


def store_adapter(folder: Path, adapter: Path, name: str, base: str | None = None) -> dict:
    """``base``: the version it was trained on. By default the model as Google published it."""
    whole = [r for r in releases.every(folder) if not r["adapter"]]
    fitting = [r for r in whole if r["version"] == base or (not base and not r["trained"])]
    if not fitting:
        raise SystemExit("Store the model that this was trained on first")
    version, target = releases.new_version(folder, name)
    shutil.copytree(adapter, target / "adapter")
    release = {
        "version": version,
        "trained": True,
        "model": fitting[-1]["model"],
        "adapter": f"releases/{version}/adapter",
    }
    releases.publish(folder, release)
    return release


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    what = p.add_mutually_exclusive_group()
    what.add_argument("--adapter", type=Path, help="folder with adapter_config.json")
    what.add_argument("--model", type=Path, help="folder with a whole trained model")
    p.add_argument("--name", help="required for a trained one, such as ft-r2")
    p.add_argument("--base", help="version that the adapter was trained on")
    a = p.parse_args()
    folder = ROOT / "data/vlm"
    if (a.adapter or a.model) and not a.name:
        p.error("a trained model needs --name")
    if a.adapter:
        release = store_adapter(folder, a.adapter, a.name, a.base)
    else:
        release = store_model(folder, a.model or SOURCE, a.name or UNTRAINED, bool(a.model))
    print(f"The app now uses {release['version']}")


if __name__ == "__main__":
    main()
