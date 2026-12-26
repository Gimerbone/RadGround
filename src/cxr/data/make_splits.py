"""Lock the VQA test images and split the rest. Uses only the text dataset.

    uv run python -m cxr.data.make_splits

``vqa_test`` is the 611-image test split of the earlier Qwen project (seed 42), so the two
systems can be compared on images neither trained on. ``vqa_val`` is stratified afresh.
Image IDs go to ``data/splits`` (ignored by Git); only hashes and counts are committed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import yaml

from cxr.data.splits import assert_disjoint, split_hash, stratified_split
from cxr.gates import ROOT, load_paths

SEED = 2026


def build(finding_by_image: dict[str, str], test_images: set[str], seed: int = SEED) -> dict:
    unknown = test_images - set(finding_by_image)
    if unknown:
        raise ValueError(f"{len(unknown)} test images are not in the VQA set")
    rest = {i: [f] for i, f in finding_by_image.items() if i not in test_images}
    n_val = len(test_images) / len(rest)  # same size as the test split
    parts = stratified_split(rest, {"vqa_train": 1 - n_val, "vqa_val": n_val}, seed)
    splits = {**parts, "vqa_test": sorted(test_images)}
    assert_disjoint(splits)
    return splits


def main() -> None:
    text = load_paths()["text"]
    rows = pd.read_parquet(text["indo_noloc"], columns=["image_id", "gt_finding"])
    finding = rows.drop_duplicates("image_id").set_index("image_id").gt_finding
    test = pd.read_parquet(Path(text["earlier_qwen_split_dir"]) / "test.parquet")
    splits = build(finding.to_dict(), set(test.image_id))

    folder = ROOT / "data/splits"
    folder.mkdir(parents=True, exist_ok=True)
    summary: dict = {"seed": SEED, "splits": {}}
    for name, images in splits.items():
        (folder / f"{name}.json").write_text(json.dumps(images), encoding="utf-8")
        counts = finding[images].value_counts().sort_index()
        summary["splits"][name] = {
            "images": len(images),
            "sha256": split_hash(images),
            "images_per_label": {k: int(v) for k, v in counts.items()},
        }
    (ROOT / "configs/splits.lock.yaml").write_text(
        "# Written by cxr.data.make_splits. vqa_test must never change.\n"
        + yaml.safe_dump(summary, sort_keys=False),
        encoding="utf-8",
    )
    print({k: v["images"] for k, v in summary["splits"].items()})


if __name__ == "__main__":
    main()
