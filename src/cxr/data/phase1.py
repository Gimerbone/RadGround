"""Phase 1, on the owner's computer. Every step refuses to run until ``dua_signed`` is true.

    uv run python -m cxr.data.phase1 inventory    # counts of usable DICOMs
    uv run python -m cxr.data.phase1 labels       # fuse boxes, check VQA coordinates
    uv run python -m cxr.data.phase1 convert      # DICOM -> PNG, resumable
    uv run python -m cxr.data.phase1 midlines     # each patient's midline
    uv run python -m cxr.data.phase1 duplicates   # near-duplicates across splits
    uv run python -m cxr.data.phase1 splits       # final splits and detector folds
    uv run python -m cxr.data.phase1 questions    # leak test on the rebuilt questions
    uv run python -m cxr.data.phase1 overlays     # 20 pictures for the OWNER to look at

Only aggregates are printed. Image IDs and pictures stay under ``data/`` and
``reports/private/``, which Git ignores.
"""

from __future__ import annotations

import argparse
import json
import os
import random
from collections import Counter
from collections.abc import Iterable, Mapping
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from PIL import Image, ImageDraw, ImageFont

from cxr.data.annotations import (
    ImageTruth,
    box_match_rate,
    build_truth,
    summarise,
    truth_from_json,
)
from cxr.data.audit import leak_score, mask_finding
from cxr.data.dicom import convert_file, header_problem
from cxr.data.make_splits import SEED, finalise
from cxr.data.midline import midline_of_file
from cxr.data.splits import split_hash
from cxr.data.vqa_build import ImageCase, build_rows
from cxr.data.vqa_build import summarise as summarise_rows
from cxr.gates import ROOT, load_paths, require
from cxr.geometry import patient_side
from cxr.labels import FINDINGS

WORKERS = max(1, (os.cpu_count() or 2) // 2)
HASH_SIDE = 16  # 256-bit difference hash


def find_dicoms(folders: Iterable[str | Path]) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for folder in folders:
        for path in sorted(Path(folder).glob("*.dicom")):
            out.setdefault(path.stem, path)
    return out


def inventory(files: Mapping[str, Path], wanted: Mapping[str, Iterable[str]]) -> dict:
    with ThreadPoolExecutor(WORKERS) as pool:
        problems = dict(zip(files, pool.map(header_problem, files.values()), strict=True))
    all_wanted = {i for images in wanted.values() for i in images}
    return {
        "dicom_files": len(files),
        "vqa_images": len(all_wanted),
        "vqa_images_with_a_good_dicom": sum(i in files and not problems[i] for i in all_wanted),
        "missing_by_split": {k: sum(i not in files for i in v) for k, v in wanted.items()},
        "extra_images": len(set(files) - all_wanted),
        "problems": dict(Counter(p for p in problems.values() if p)),
    }


def _convert(job: tuple[str, Path, Path, int]) -> tuple[str, int, int, str | None]:
    image_id, source, target, longest = job
    try:
        width, height = convert_file(source, target, longest)
        return image_id, width, height, None
    except Exception as error:  # counted and reported below, one bad file must not stop 6,000
        return image_id, 0, 0, type(error).__name__


def convert(
    files: Mapping[str, Path], out: Path, longest: int = 1024, workers: int = WORKERS
) -> dict:
    """Resumable: an image is done when its PNG exists and its original size is recorded."""
    sizes_file = out / "sizes.json"
    sizes = json.loads(sizes_file.read_text()) if sizes_file.exists() else {}
    jobs = [
        (i, p, out / "png" / f"{i}.png", longest)
        for i, p in files.items()
        if i not in sizes or not (out / "png" / f"{i}.png").exists()
    ]
    failed: Counter[str] = Counter()
    out.mkdir(parents=True, exist_ok=True)

    def save() -> None:
        partial = sizes_file.with_suffix(".partial")
        partial.write_text(json.dumps(sizes))
        partial.replace(sizes_file)

    if jobs:
        with ProcessPoolExecutor(workers) as pool:
            for n, (image_id, w, h, error) in enumerate(pool.map(_convert, jobs, chunksize=4), 1):
                if error:
                    failed[error] += 1
                else:
                    sizes[image_id] = [w, h]
                if n % 200 == 0:
                    save()
                    print(f"{n}/{len(jobs)}", flush=True)
        save()
    return {
        "converted_now": len(jobs) - failed.total(),
        "total": len(sizes),
        "failed": dict(failed),
    }


def difference_hash(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        small = image.convert("L").resize((HASH_SIDE + 1, HASH_SIDE), Image.Resampling.BOX)
    pixels = np.asarray(small, dtype=np.int16)
    return np.packbits(pixels[:, 1:] > pixels[:, :-1])


def duplicate_groups(hashes: Mapping[str, np.ndarray], max_distance: int = 8) -> list[set[str]]:
    """Images whose 256-bit hashes differ in at most ``max_distance`` bits, joined into groups."""
    ids = sorted(hashes)
    matrix = (
        np.stack([hashes[i] for i in ids]) if ids else np.zeros((0, HASH_SIDE**2 // 8), np.uint8)
    )
    parent = list(range(len(ids)))

    def root(k: int) -> int:
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for k in range(len(ids) - 1):
        distance = np.bitwise_count(matrix[k + 1 :] ^ matrix[k]).sum(axis=1)
        for other in np.nonzero(distance <= max_distance)[0]:
            parent[root(k)] = root(k + 1 + int(other))
    groups: dict[int, set[str]] = {}
    for k, image_id in enumerate(ids):
        groups.setdefault(root(k), set()).add(image_id)
    return [g for g in groups.values() if len(g) > 1]


def draw_overlay(
    png: Path,
    size: tuple[int, int],
    boxes: Iterable[tuple[str, tuple, int]],
    target: Path,
    midline: float | None = None,
) -> None:
    """Boxes plus the side the code assigns, so the owner can check left and right by eye.

    Yellow: at least 2 radiologists. Thin orange: only 1.
    """
    with Image.open(png) as image:
        canvas = image.convert("RGB")
    scale = canvas.width / size[0]
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default(size=20)
    draw.text((8, 8), "KANAN PASIEN", fill="cyan", font=font)
    draw.text((canvas.width - 8, 8), "KIRI PASIEN", fill="cyan", font=font, anchor="ra")
    if midline is not None:
        draw.line([(midline * scale, 0), (midline * scale, canvas.height)], fill="cyan", width=1)
    for label, box, readers in sorted(boxes, key=lambda b: b[2]):
        colour, width = ("yellow", 3) if readers >= 2 else ("orange", 1)
        draw.rectangle([v * scale for v in box], outline=colour, width=width)
        text = f"{label} {readers}/3 | {patient_side(box, size[0], midline)}"
        at = (box[0] * scale + 5, box[1] * scale + 3)
        draw.text(at, text, fill=colour, font=font, stroke_width=2, stroke_fill="black")
    target.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(target)


def vqa_boxes(rows: pd.DataFrame) -> dict[str, tuple[str, tuple]]:
    rows = rows[rows.gt_location != ""].drop_duplicates("image_id")
    box = rows.gt_location.str.extract(r"^<loc_(\d+)_(\d+)_(\d+)_(\d+)>$").astype(float)
    values = box.itertuples(index=False, name=None)
    return dict(zip(rows.image_id, zip(rows.gt_finding, values, strict=True), strict=True))


def write_splits(
    truth: Mapping[str, ImageTruth],
    old: Mapping[str, list[str]],
    groups: list[list[str]],
    folder: Path,
    lock: Path,
) -> dict:
    """Final splits. Refuses if the test images are not the ones locked in Phase 0."""
    locked = yaml.safe_load(lock.read_text(encoding="utf-8"))["splits"]["vqa_test"]["sha256"]
    if split_hash(old["vqa_test"]) != locked:
        raise ValueError("vqa_test differs from configs/splits.lock.yaml")
    labels = {i: t.present() for i, t in truth.items()}
    vqa = {i for name in ("vqa_train", "vqa_val", "vqa_test") for i in old[name]}
    splits, folds, left_out = finalise(labels, old["vqa_test"], vqa, groups)

    summary: dict = {"seed": SEED, "left_out_as_duplicates": left_out, "splits": {}}
    for name, images in {**splits, **folds}.items():
        (folder / f"{name}.json").write_text(json.dumps(images), encoding="utf-8")
        summary["splits"][name] = {
            "images": len(images),
            "sha256": split_hash(images),
            "normal": sum(truth[i].is_normal for i in images),
            "images_present": {f: sum(f in labels[i] for i in images) for f in FINDINGS},
        }
    lock.write_text(
        "# Written by cxr.data.phase1 splits. vqa_test must never change.\n"
        "# images_present: at least 2 of 3 radiologists marked the finding.\n"
        + yaml.safe_dump(summary, sort_keys=False),
        encoding="utf-8",
    )
    return summary


def question_report(cases: Mapping[str, ImageCase]) -> dict:
    """Can the answer still be guessed from the question alone? 0.5 means it cannot."""
    rows = build_rows(cases)
    out: dict = {"images": len(cases), **summarise_rows(rows)}
    # Boxes from the detector do not exist yet, so nothing can be cited.
    del out["ada_rows_without_citation"]
    out["leak"] = {}
    for lang in ("id", "en"):
        for name, kinds in (("Is_there + Yes_No", ("Is_there", "Yes_No")), ("Where", ("Where",))):
            part = pd.DataFrame(
                [
                    (r.image_id, r.question, r.asked, r.target.status == "ada")
                    for r in rows
                    if r.lang == lang and r.type in kinds
                ],
                columns=["image", "question", "asked", "yes"],
            )
            views = {
                "question": part.question,
                "wording only": part.question.map(mask_finding),
                "finding only": part.asked,
            }
            out["leak"][f"{lang} {name}"] = {
                k: leak_score(v, part.yes.to_numpy(), part.image) for k, v in views.items()
            }
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "step",
        choices=[
            "inventory",
            "labels",
            "convert",
            "midlines",
            "duplicates",
            "splits",
            "questions",
            "overlays",
        ],
    )
    step = parser.parse_args().step
    require("dua_signed")

    paths, data = load_paths(), ROOT / "data"
    splits = {
        p.stem: json.loads(p.read_text()) for p in sorted((data / "splits").glob("vqa_*.json"))
    }
    files = find_dicoms(paths["gated"]["dicom_dirs"])
    if step == "inventory":
        result = inventory(files, splits)
        result["annotations_train_csv"] = Path(paths["gated"]["annotations_train_csv"]).exists()
        result["image_labels_train_csv"] = bool(paths["gated"]["image_labels_train_csv"])
        result["official_test_set"] = bool(paths["gated"]["official_test_dir"])
    elif step == "labels":
        raw = pd.read_csv(paths["gated"]["annotations_train_csv"])
        truth = build_truth(raw)
        have = {i: t for i, t in truth.items() if i in files}
        (data / "truth.json").write_text(json.dumps({i: asdict(t) for i, t in have.items()}))
        rows = pd.read_parquet(paths["text"]["indo_noloc"])
        result = {"on_disk": summarise(have), "coordinates": box_match_rate(vqa_boxes(rows), raw)}
    elif step == "convert":
        result = convert(files, data)
    elif step == "midlines":
        pngs = sorted((data / "png").glob("*.png"))
        with ProcessPoolExecutor(WORKERS) as pool:
            shares = dict(
                zip(
                    (p.stem for p in pngs),
                    pool.map(midline_of_file, pngs, chunksize=32),
                    strict=True,
                )
            )
        (data / "midlines.json").write_text(json.dumps(shares))
        shift = np.array(list(shares.values())) - 0.5
        result = {
            "images": len(shares),
            "shift_quantiles_5_25_50_75_95": np.quantile(shift, [0.05, 0.25, 0.5, 0.75, 0.95])
            .round(4)
            .tolist(),
            "exactly_centred_or_failed": int((shift == 0).sum()),
        }
    elif step == "duplicates":
        pngs = sorted((data / "png").glob("*.png"))
        with ThreadPoolExecutor(WORKERS) as pool:
            hashes = dict(zip((p.stem for p in pngs), pool.map(difference_hash, pngs), strict=True))
        groups = duplicate_groups(hashes)
        where = {i: name for name, images in splits.items() for i in images}
        crossing = [g for g in groups if len({where.get(i, "extra") for i in g}) > 1]
        (data / "duplicate_groups.json").write_text(json.dumps([sorted(g) for g in groups]))
        result = {
            "images": len(pngs),
            "groups": len(groups),
            "group_sizes": dict(Counter(map(len, groups))),
            "groups_across_splits": len(crossing),
        }
    elif step == "splits":
        truth = truth_from_json(json.loads((data / "truth.json").read_text()))
        groups = json.loads((data / "duplicate_groups.json").read_text())
        lock = ROOT / "configs/splits.lock.yaml"
        result = write_splits(truth, splits, groups, data / "splits", lock)
    elif step == "questions":
        # Validation questions stay out as well: this only checks the recipe.
        truth = truth_from_json(json.loads((data / "truth.json").read_text()))
        sizes = json.loads((data / "sizes.json").read_text())
        middle = json.loads((data / "midlines.json").read_text())
        images = [i for i in splits["vqa_train"] if i in sizes]
        result = question_report(
            {i: ImageCase(truth[i], *sizes[i], None, middle[i] * sizes[i][0]) for i in images}
        )
    else:
        truth = json.loads((data / "truth.json").read_text())
        sizes = json.loads((data / "sizes.json").read_text())
        middle = json.loads((data / "midlines.json").read_text())
        # Never from the locked test images.
        usable = [i for i in splits["vqa_train"] if i in sizes and truth.get(i, {}).get("boxes")]
        folder = ROOT / "reports/private/overlays"
        chosen = random.Random(2026).sample(usable, 20)
        for n, i in enumerate(chosen, 1):
            boxes = [(b["label"], tuple(b["box"]), b["n_readers"]) for b in truth[i]["boxes"]]
            draw_overlay(
                data / "png" / f"{i}.png",
                tuple(sizes[i]),
                boxes,
                folder / f"{n:02d}.png",
                middle[i] * sizes[i][0],
            )
        result = {"overlays_for_the_owner": len(chosen), "folder": str(folder)}

    report = ROOT / "reports" / f"phase1_{step}.json"
    report.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
