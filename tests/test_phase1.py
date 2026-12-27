"""The whole local pipeline on synthetic files. No real image is ever opened here."""

import json
import sys
from dataclasses import asdict

import numpy as np
import pytest
import yaml
from PIL import Image

from cxr import gates
from cxr.data import phase1
from cxr.data.annotations import ImageTruth, load_truth, truth_from_json
from cxr.data.fusion import FusedBox
from cxr.data.make_splits import build, finalise
from cxr.data.splits import split_hash
from cxr.data.vqa_build import ImageCase
from test_dicom import make


@pytest.fixture
def dicoms(tmp_path):
    folder = tmp_path / "dicom"
    folder.mkdir()
    rng = np.random.default_rng(0)
    for n in range(5):
        # Smooth random pictures: noise alone has no stable hash.
        small = Image.fromarray(rng.integers(0, 255, (12, 10), np.uint8))
        pixels = (
            np.asarray(small.resize((1500, 1800), Image.Resampling.BICUBIC)).astype(np.uint16) * 16
        )
        make(pixels).save_as(folder / f"img{n}.dicom", enforce_file_format=True)
        if n == 4:  # the same picture, slightly brighter
            make(pixels + 20).save_as(folder / "copy.dicom", enforce_file_format=True)
    (folder / "broken.dicom").write_bytes(b"nope")
    return folder


def test_gate_is_closed_until_the_owner_opens_it(tmp_path, monkeypatch):
    for text in ("dua_signed: false", "dua_signed: 'yes'", "other: true"):
        path = tmp_path / "gates.yaml"
        path.write_text(text)
        with pytest.raises(gates.GateClosed):
            gates.require("dua_signed", path)
    path.write_text("dua_signed: true")
    gates.require("dua_signed", path)


def test_gated_entry_points_check_before_touching_files(monkeypatch, tmp_path):
    def closed(name, *args):
        raise gates.GateClosed(name)

    monkeypatch.setattr("cxr.data.annotations.require", closed)
    monkeypatch.setattr(phase1, "require", closed)
    monkeypatch.setattr(phase1, "load_paths", lambda: pytest.fail("read paths before the gate"))
    with pytest.raises(gates.GateClosed):
        load_truth(tmp_path / "does_not_exist.csv")
    steps = (
        "inventory",
        "labels",
        "convert",
        "midlines",
        "duplicates",
        "splits",
        "questions",
        "overlays",
    )
    for step in steps:
        monkeypatch.setattr(sys, "argv", ["phase1", step])
        with pytest.raises(gates.GateClosed):
            phase1.main()


def test_inventory_counts(dicoms):
    files = phase1.find_dicoms([dicoms])
    got = phase1.inventory(files, {"train": ["img0", "img1", "gone"], "test": ["broken"]})
    assert got["dicom_files"] == 7 and got["vqa_images"] == 4
    assert got["vqa_images_with_a_good_dicom"] == 2
    assert got["missing_by_split"] == {"train": 1, "test": 0}
    assert got["extra_images"] == 4 and got["problems"] == {"InvalidDicomError": 1}


def test_convert_resume_and_duplicates(dicoms, tmp_path):
    files, out = phase1.find_dicoms([dicoms]), tmp_path / "data"
    first = phase1.convert(files, out, workers=2)
    assert first == {"converted_now": 6, "total": 6, "failed": {"InvalidDicomError": 1}}
    (out / "png/img0.png").unlink()  # as if interrupted
    good = {k: v for k, v in files.items() if k != "broken"}
    assert phase1.convert(good, out, workers=1)["converted_now"] == 1
    assert phase1.convert(good, out, workers=1)["converted_now"] == 0

    hashes = {p.stem: phase1.difference_hash(p) for p in (out / "png").glob("*.png")}
    assert phase1.duplicate_groups(hashes) == [{"copy", "img4"}]


def test_overlay_is_drawn_in_png_pixels(tmp_path):
    png, target = tmp_path / "a.png", tmp_path / "o" / "a.png"
    Image.fromarray(np.zeros((1000, 500), np.uint8)).save(png)
    phase1.draw_overlay(png, (1000, 2000), [("ILD", (200, 800, 400, 1200), 2)], target)
    lit = np.asarray(Image.open(target))[300:, :, 0] > 0  # skip the caption
    ys, xs = np.nonzero(lit)
    assert (xs.min(), ys.min() + 300) == (100, 400) and ys.max() + 300 == 600


def test_split_builder_keeps_the_test_set():
    finding = {f"i{n}": ("A" if n % 4 else "B") for n in range(400)}
    test = {f"i{n}" for n in range(40)}
    splits = build(finding, test)
    assert set(splits["vqa_test"]) == test
    assert abs(len(splits["vqa_val"]) - 40) <= 1
    with pytest.raises(ValueError):
        build(finding, {"unknown"})


def world(n=600):
    """``n`` images. The last 60 are not in the VQA set, every third one is normal."""
    rng = np.random.default_rng(3)
    out = {}
    for k in range(n):
        found = [] if k % 3 == 0 else [f for f in ("ILD", "Cardiomegaly") if rng.random() < 0.6]
        boxes = [FusedBox(f, (10.0, 20.0, 300.0, 400.0), 2, 2) for f in found]
        out[f"i{k:03d}"] = ImageTruth(f"i{k:03d}", 3, dict.fromkeys(found, 2), boxes)
    return out


def test_final_splits_keep_test_and_separate_duplicates():
    labels = {i: t.present() for i, t in world().items()}
    ids = sorted(labels)
    test, vqa = set(ids[:54]), set(ids[:540])
    base, _, none_out = finalise(labels, test, vqa, [])
    assert none_out == 0 and len(base["det_extra"]) == 60
    val, train, extra = base["vqa_val"], base["vqa_train"], base["det_extra"]
    groups = [
        {ids[0], ids[100]},  # test and a VQA image
        {ids[1], extra[0]},  # test and an extra image
        {ids[2], ids[3]},  # both in test: nothing to do
        {val[5], train[5]},
        {train[6], train[7], train[8]},
        {val[9], extra[1]},
    ]
    splits, folds, left_out = finalise(labels, test, vqa, groups)
    assert set(splits["vqa_test"]) == test
    where = {i: s for s, images in splits.items() for i in images}
    assert ids[100] not in where and extra[0] not in where
    kept = sum(map(len, splits.values()))
    assert left_out == len(labels) - kept and 2 <= left_out <= 3
    fold = {i: s for s, images in folds.items() for i in images}
    assert set(fold) == set(splits["vqa_train"]) | set(splits["det_extra"])
    for group in groups[2:]:
        kinds = {where[i].replace("det_extra", "vqa_train") for i in group if i in where}
        assert len(kinds) == 1
        assert len({fold[i] for i in group if i in fold}) <= 1
    for name in ("ILD", "Cardiomegaly"):
        share = [np.mean([name in labels[i] for i in splits[s]]) for s in ("vqa_train", "vqa_val")]
        assert abs(share[0] - share[1]) < 0.05
    with pytest.raises(ValueError):
        finalise(labels, {ids[-1]}, vqa, [])


def test_write_splits_refuses_a_changed_test_set(tmp_path):
    truth = world()
    ids = sorted(truth)
    old = {"vqa_test": ids[:54], "vqa_val": ids[54:108], "vqa_train": ids[108:540]}
    lock = tmp_path / "lock.yaml"
    text = yaml.safe_dump({"splits": {"vqa_test": {"sha256": split_hash(ids[:54])}}})
    lock.write_text(text)
    got = phase1.write_splits(truth, old, [], tmp_path, lock)
    saved = yaml.safe_load(lock.read_text())
    assert saved == got and saved["splits"]["vqa_test"]["sha256"] == split_hash(ids[:54])
    assert json.loads((tmp_path / "vqa_test.json").read_text()) == ids[:54]
    assert not any(i in lock.read_text() for i in ids)
    with pytest.raises(ValueError):
        phase1.write_splits(truth, {**old, "vqa_test": ids[:53]}, [], tmp_path, lock)


def test_rebuilt_questions_do_not_give_the_answer_away():
    cases = {i: ImageCase(t, 1000, 1200, None) for i, t in world().items()}
    leak = phase1.question_report(cases)["leak"]
    assert set(leak) == {f"{a} {b}" for a in ("id", "en") for b in ("Is_there + Yes_No", "Where")}
    for scores in leak.values():
        assert all(abs(s["balanced_accuracy"] - 0.5) < 0.06 for s in scores.values())


def test_truth_survives_json():
    truth = world(30)
    saved = json.loads(json.dumps({i: asdict(t) for i, t in truth.items()}))
    assert truth_from_json(saved) == truth
