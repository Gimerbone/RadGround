"""Merging, calibration, thresholds and the way into the service. Synthetic data only."""

import io
import json
import os
import subprocess
import sys

import httpx
import numpy as np
import pandas  # noqa: F401  (before torch on Windows)
import pytest
from PIL import Image

from cxr.data.dicom import convert_file
from cxr.detector.data import Item, Sample, prepare
from cxr.detector.phrases import ALL
from cxr.detector.scores import (
    Calibration,
    calibrate,
    choose,
    cross_calibrated,
    hit_counts,
    merge,
    operating_points,
)
from cxr.eval.metrics import DetectionImage, average_precision, normal_images_with_any_box
from cxr.labels import FINDINGS

A, B = FINDINGS[:2]
BOX, NEAR, FAR = (0, 0, 100, 100), (0, 0, 100, 110), (500, 500, 600, 600)


def test_merge_averages_what_both_found():
    both = merge([[(A, 0.8, BOX)], [(A, 0.4, NEAR)]])
    ((label, score, box),) = both
    assert label == A and score == pytest.approx(0.6)
    assert box == pytest.approx((0, 0, 100, (0.8 * 100 + 0.4 * 110) / 1.2))


def test_merge_halves_what_one_found_and_keeps_labels_apart():
    found = merge([[(A, 0.8, BOX), (B, 0.6, BOX)], [(A, 0.5, FAR)]])
    assert [(d[0], d[1]) for d in found] == [(A, 0.4), (B, 0.3), (A, 0.25)]


def test_merge_with_one_model_only_joins_duplicates():
    found = merge([[(A, 0.8, BOX), (A, 0.3, NEAR), (A, 0.2, FAR)]])
    assert [d[1] for d in found] == [0.8, 0.2]
    assert merge([[], []]) == []


def simulated(n, seed=0, rare=B):
    """Raw scores are too low: a box with raw score s is right with chance sqrt(s)."""
    rng = np.random.default_rng(seed)
    images = []
    for i in range(n):
        truth, predicted = [], []
        for slot, label in enumerate((A, A, A, rare if i % 40 == 0 else A)):
            box = (slot * 200, 0, slot * 200 + 100, 100)
            score = float(rng.uniform(0.02, 0.98))
            predicted.append((label, score, box))
            if rng.uniform() < score**0.5:
                truth.append((label, box))
        images.append(DetectionImage(truth, predicted, not truth))
    return images


def test_calibration_recovers_the_chance_of_being_right():
    images = simulated(1500)
    fitted = calibrate(images)
    for raw in (0.1, 0.3, 0.6, 0.9):
        assert fitted(A, raw) == pytest.approx(raw**0.5, abs=0.06)
    assert abs(fitted.by_label[FINDINGS[5]]) < 1e-6  # never seen: the common curve
    after = [DetectionImage(i.truth, fitted.apply(i.predicted)) for i in images]
    assert average_precision(after, A) == pytest.approx(average_precision(images, A))
    with pytest.raises(ValueError):
        calibrate([DetectionImage()])


def test_images_are_calibrated_without_themselves():
    images = simulated(200)
    honest = cross_calibrated(images)
    first = calibrate([i for k, i in enumerate(images) if k % 5])
    assert honest[0].predicted == first.apply(images[0].predicted)
    assert honest[0].truth is images[0].truth


def test_operating_points():
    images = [
        DetectionImage([(A, BOX), (B, FAR)], [(A, 0.9, BOX), (B, 0.5, BOX)]),
        DetectionImage([], [(A, 0.3, BOX)], True),
        DetectionImage([], [], True),
    ]
    low, middle, high = operating_points(images, [0.2, 0.4, 0.95])
    assert (low.sensitivity, low.precision) == (0.5, pytest.approx(1 / 3))
    assert (low.false_per_image, low.normal_with_box) == (pytest.approx(2 / 3), 0.5)
    assert low.normal_with_box == normal_images_with_any_box(images, 0.2)
    assert (middle.false_per_image, middle.normal_with_box) == (pytest.approx(1 / 3), 0)
    assert high.sensitivity == 0 and np.isnan(high.precision)
    points = [high, low, middle]
    assert choose(points, 1, 1) is low
    assert choose(points, 0.5, 1) is choose(points, 1, 0.2) is middle
    with pytest.raises(ValueError):
        choose([low], 0.1, 1)


# --- the released detector inside the service -----------------------------------------

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")

from cxr.api import app as service  # noqa: E402
from cxr.api import detector as adapter  # noqa: E402
from cxr.detector import kinds  # noqa: E402
from cxr.detector.infer import prepared  # noqa: E402
from cxr.detector.release import as_images, write  # noqa: E402
from test_api import TOKEN, client, dicom, post  # noqa: E402
from test_detector import TINY, tiny  # noqa: E402
from test_dicom import make  # noqa: E402


@pytest.mark.parametrize("shape", [(1500, 1210), (700, 900)])
def test_service_and_training_see_the_same_picture(tmp_path, shape):
    noise = np.random.default_rng(0).integers(0, 4096, shape, dtype=np.uint16)
    ds = make(noise)
    source, png = tmp_path / "a.dcm", tmp_path / "a.png"
    ds.save_as(source, enforce_file_format=True)
    width, height = convert_file(source, png)
    trained, *_ = prepare(Item("a", png, width, height, (), (), True), 256)
    from cxr.api.study import read_study

    assert np.array_equal(prepared(read_study(source.read_bytes()).pixels, 256), trained)


@pytest.mark.parametrize("kinds_used", [("grounding", "grounding"), ("rtdetr", "rtdetr"),
                                        ("grounding", "rtdetr")])  # fmt: skip
def test_from_trained_folds_to_the_app(kinds_used, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(kinds, "GPU_BYTES", dict.fromkeys(kinds.GPU_BYTES, 2**60))  # processor
    torch.manual_seed(0)
    models = {f"fold{n}": TINY[k]().eval() for n, k in enumerate(kinds_used)}
    images = simulated(300)
    present = [{label for label, _ in image.truth} for image in images]
    folder = tmp_path / "detector"
    folder.mkdir()
    release, _ = write(folder, models, 128, images, present, "x", max_false=5, max_normal=1)
    again, _ = write(folder, models, 128, images, present, "x", max_false=5, max_normal=1)
    assert again["version"] == release["version"] + "-2"  # nothing is overwritten
    release = {**again, "threshold": 0.0}
    (folder / "release.json").write_text(json.dumps(release))

    c = client(tmp_path)
    assert c.get("/health").json()["models"]["detector"] == release["version"]
    data = dicom()
    got = post(c, "/detect", data).json()
    study = post(c, "/study", data).json()
    assert (got["width"], got["height"], got["midline_px"]) == (300, 200, study["midline_px"])

    pixels = np.asarray(Image.open(io.BytesIO(post(c, "/render", data).content)))
    item = Item("", tmp_path, 300, 200, (), (), False)
    batch = [Sample(item, prepared(pixels, 128), ALL, None, None)]
    cpu = torch.device("cpu")
    found = merge([kinds.of(m).predict(m, batch, cpu)[0] for m in models.values()])
    want = Calibration(**release["calibration"]).apply(found)
    assert len(got["findings"]) == len(want) > 0
    top = max(want, key=lambda d: d[1])
    assert got["findings"][0]["label"] == top[0]
    assert got["findings"][0]["score"] == pytest.approx(top[1], abs=1e-5)
    assert got["findings"][0]["box_xyxy_px"] == pytest.approx(top[2], abs=0.05)
    assert post(c, "/detect", data).json() == got
    assert isinstance(service.load_detector(folder), adapter.Detector)


def test_real_process_can_load_the_detector(tmp_path):
    """PyTorch once froze here, because another thread was waiting for the app to close."""
    (tmp_path / "detector").mkdir()
    models, images = {"fold0": tiny()}, simulated(100)
    write(tmp_path / "detector", models, 128, images, [set()] * 100, "x", 5, 1)
    process = subprocess.Popen(
        [sys.executable, "-m", "cxr.api", "--saved", str(tmp_path)],
        env={**os.environ, "CXR_TOKEN": TOKEN, "CUDA_VISIBLE_DEVICES": "-1"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        port = json.loads(process.stdout.readline())["port"]
        address, headers = f"http://127.0.0.1:{port}/detect", {"X-CXR-Token": TOKEN}
        r = httpx.post(address, files={"image": dicom()}, headers=headers, timeout=90)
        assert r.status_code == 200 and r.json()["width"] == 300
        process.stdin.close()
        assert process.wait(10) == 0
    finally:
        process.kill()


def test_as_images_merges_and_keeps_the_truth(tmp_path):
    item = Item("a", tmp_path, 700, 700, (0,), (BOX,), False)
    (image,) = as_images([item], [[[(A, 0.8, BOX)]], [[(A, 0.4, BOX)]]])
    assert image.truth == [(A, BOX)] and image.predicted[0][1] == pytest.approx(0.6)


def test_diagnosis_tells_a_wrong_name_from_a_wrong_place():
    from cxr.detector.diagnose import one_name, present_auc, summary
    from cxr.eval.metrics import DetectionImage

    box, far = (0.0, 0.0, 10.0, 10.0), (50.0, 50.0, 60.0, 60.0)
    images = [
        DetectionImage([("ILD", box)], [("Infiltration", 0.9, box)], False),  # right place
        DetectionImage([("ILD", box)], [("ILD", 0.8, far)], False),  # right name
        DetectionImage([], [], True),
    ]
    result = summary(images)
    assert result["findings"]["ILD"]["ap50"] == 0 and result["ap50_any_name"] > 0
    assert one_name(images)[0].truth[0][0] == one_name(images)[0].predicted[0][0]
    assert present_auc(images, "ILD") == 0.75  # one of two is scored above the normal picture
    assert result["findings"]["ILD"]["boxes"] == 2


def test_comparing_two_models_on_the_same_pictures():
    from cxr.detector.compare import differences, summary

    images = simulated(120)
    blind = [DetectionImage(i.truth, [], i.is_normal) for i in images]
    assert differences(images, images, 20) == (0, 0)
    low, high = differences(blind, images, 20)
    assert 0 < low <= high <= 1
    assert summary(blind)["map50"] == 0 < summary(images)["map50"]


def test_hit_counts_are_about_pictures_not_boxes():
    here, there = (0, 0, 10, 10), (50, 50, 60, 60)
    images = [
        DetectionImage([("ILD", here), ("ILD", there)], [("ILD", 0.9, there), ("ILD", 0.8, here)]),
        DetectionImage([("ILD", here)], [("ILD", 0.1, here), ("Cardiomegaly", 0.9, here)]),
        DetectionImage([("Pneumothorax", here)], []),
        DetectionImage([], [("ILD", 0.9, here)], is_normal=True),
        DetectionImage([], []),  # marked by two radiologists, but not at the same place
    ]
    counts = hit_counts(images, [{"ILD"}, {"ILD"}, {"Pneumothorax"}, set(), {"ILD"}], 0.5)
    assert counts["ILD"] == [1, 3] and counts["Pneumothorax"] == [0, 1]
    assert counts["Cardiomegaly"] == [0, 0] and counts["any"] == [2, 4]
