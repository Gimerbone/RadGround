"""The whole local pipeline on synthetic files. No real image is ever opened here."""

import sys

import numpy as np
import pytest
from PIL import Image

from cxr import gates
from cxr.data import phase1
from cxr.data.annotations import load_truth
from cxr.data.make_splits import build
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
    for step in ("inventory", "labels", "convert", "duplicates", "overlays"):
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
    phase1.draw_overlay(png, (1000, 2000), [("ILD", (200, 800, 400, 1200))], target)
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
