import numpy as np
import pandas as pd
import pytest

from cxr.contracts import build_detector_output, dump_vlm_answer, parse_vlm_answer
from cxr.data.annotations import box_match_rate, build_truth, summarise
from cxr.data.audit import leak_score, mask_finding
from cxr.data.vqa_build import BuildConfig, ImageCase, _answer, build_rows
from cxr.data.vqa_build import summarise as summarise_rows
from cxr.eval.metrics import yes_no_metrics
from cxr.labels import FINDINGS, NO_FINDING
from cxr.vlm.alone import check

W = H = 1000
RIGHT_LOW = (50, 700, 300, 900)  # patient's right
LEFT_LOW = (700, 700, 950, 900)


def frame(rows):
    cols = ["image_id", "rad_id", "class_name", "x_min", "y_min", "x_max", "y_max"]
    return pd.DataFrame([(i, r, c, *(b or (None,) * 4)) for i, r, c, b in rows], columns=cols)


def case(rows, detections=()):
    (truth,) = build_truth(frame(rows)).values()
    return ImageCase(truth, W, H, build_detector_output(truth.image_id, W, H, list(detections)))


EFFUSION = [("a", r, "Pleural effusion", RIGHT_LOW) for r in ("R1", "R2", "R3")]


def test_truth_groups():
    rows = [
        *EFFUSION[:2],
        ("a", "R3", "ILD", LEFT_LOW),
        *[("n", r, NO_FINDING, None) for r in ("R1", "R2", "R3")],
        *[("x", r, NO_FINDING, None) for r in ("R1", "R2")],
        ("x", "R3", "Rib fracture", LEFT_LOW),
    ]
    truth = build_truth(frame(rows))
    assert truth["a"].present() == {"Pleural effusion"}
    assert truth["a"].disputed() == {"ILD"}
    assert "ILD" not in truth["a"].absent() and "Cardiomegaly" in truth["a"].absent()
    assert truth["n"].is_normal
    assert not truth["x"].is_normal  # an unused label is still an abnormality
    s = summarise(truth)
    assert (s["normal_images"], s["images_with_only_extra_labels"]) == (1, 1)


def test_bad_annotation_files_are_rejected():
    with pytest.raises(ValueError, match="unknown class"):
        build_truth(frame([("a", "R1", "Efusi", RIGHT_LOW)]))
    with pytest.raises(ValueError, match="no box"):
        build_truth(frame([("a", "R1", "ILD", None)]))


def test_box_match_rate():
    raw = frame(EFFUSION)
    good = {"a": ("Pleural effusion", (50, 700, 300, 901))}
    got = box_match_rate(good, raw)
    assert got["rate"] == got["rate_same_finding"] == 1
    assert got["images_with_one_finding"] == got["images_with_one_finding_matched_same"] == 1
    # A real box filed under the wrong finding: coordinates fine, pairing wrong.
    wrong = box_match_rate({"a": ("ILD", (50, 700, 300, 901))}, raw)
    assert wrong["rate"] == 1 and wrong["rate_same_finding"] == 0
    assert box_match_rate({"a": ("Pleural effusion", (5, 5, 9, 9))}, raw)["rate"] == 0


def test_citation_rules():
    seen = ("Pleural effusion", 0.9, (60, 710, 310, 900))
    false_alarm = ("Pleural effusion", 0.8, LEFT_LOW)
    wrong_class = ("ILD", 0.7, RIGHT_LOW)
    a = _answer(
        case(EFFUSION, [seen, false_alarm, wrong_class]), "Yes_No", "Pleural effusion", "id", 2
    )
    assert (a.status, a.temuan_id) == ("ada", ["F1"])
    missed = _answer(case(EFFUSION, [false_alarm]), "Yes_No", "Pleural effusion", "id", 2)
    assert (missed.status, missed.temuan_id) == ("ada", [])


def test_side_comes_from_the_box():
    a = _answer(case(EFFUSION), "Where", "Pleural effusion", "id", 2)
    assert a.jawaban == "Pleural effusion terletak di sisi kanan, zona bawah."
    e = _answer(case(EFFUSION), "Where", "Pleural effusion", "en", 2)
    assert e.jawaban == "Pleural effusion is located at the right side, lower zone."


def test_lists_and_counts_use_all_findings():
    rows = [
        *EFFUSION,
        *[("a", r, "Nodule/Mass", b) for r in ("R1", "R2") for b in (RIGHT_LOW, LEFT_LOW)],
    ]
    c = case(rows)
    assert _answer(c, "What", None, "id", 2).jawaban == "Tampak Nodule/Mass dan Pleural effusion."
    assert _answer(c, "How_many", None, "id", 2).jawaban == (
        "Terdapat 3 temuan: 2 Nodule/Mass dan 1 Pleural effusion."
    )
    assert _answer(c, "Which", None, "id", 2).jawaban == (
        "Kelainan tampak di sisi kanan dan sisi kiri pasien."
    )


@pytest.fixture(scope="module")
def world():
    """400 synthetic images. Common and rare findings, disputed ones, and normal images."""
    rng = np.random.default_rng(0)
    rows = []
    for n in range(400):
        marks = []
        if n % 3:
            for k, f in enumerate(FINDINGS):
                if rng.random() < 0.35 / (k + 1):
                    x, y = rng.integers(0, 700, 2)
                    readers = rng.permutation(["R1", "R2", "R3"])[: rng.integers(1, 4)]
                    marks += [(f"i{n}", r, f, (x, y, x + 200, y + 200)) for r in readers]
        silent = {"R1", "R2", "R3"} - {m[1] for m in marks}
        rows += marks + [(f"i{n}", r, NO_FINDING, None) for r in sorted(silent)]
    truth = build_truth(frame(rows))
    cases = {}
    for i, t in truth.items():
        found = [(b.label, 0.9, b.box) for b in t.boxes if rng.random() < 0.7]
        cases[i] = ImageCase(t, W, H, build_detector_output(i, W, H, found))
    return cases, build_rows(cases)


def test_no_row_contradicts_the_radiologists(world):
    cases, rows = world
    for r in rows:
        truth = cases[r.image_id].truth
        if r.asked and r.target.status == "ada":
            assert r.asked in truth.present()
        if r.asked and r.target.status == "tidak_ada":
            assert r.asked in truth.absent()  # never a disputed finding
        if not r.asked and r.target.status == "tidak_ada":
            assert truth.is_normal
        assert (r.stratum == "present") == (r.target.status == "ada")


def test_answers_are_balanced_per_finding(world):
    _, rows = world
    share = summarise_rows(rows)["yes_share_by_finding"]
    assert share and all(abs(v - 0.5) < 0.01 for v in share.values())
    negatives = [r.stratum for r in rows if r.asked and r.stratum != "present"]
    assert 0.45 < np.mean([s == "absent_abnormal" for s in negatives]) < 0.65


def test_question_text_no_longer_leaks_the_answer(world):
    _, rows = world
    yn = pd.DataFrame(
        [
            (r.image_id, r.question, r.target.status == "ada")
            for r in rows
            if r.lang == "id" and r.type in ("Is_there", "Yes_No")
        ],
        columns=["image_id", "question", "y"],
    )
    for view in (yn.question, yn.question.map(mask_finding)):
        assert leak_score(view, yn.y.to_numpy(), yn.image_id)["balanced_accuracy"] < 0.56


def test_languages_are_parallel(world):
    _, rows = world
    by_key = {}
    for r in rows:
        by_key.setdefault(r.key, {})[r.lang] = r
    for pair in by_key.values():
        assert pair["id"].target.status == pair["en"].target.status
        assert pair["id"].target.temuan_id == pair["en"].target.temuan_id


def test_targets_survive_the_parser_and_the_checker(world):
    cases, rows = world
    for r in rows:
        assert parse_vlm_answer(dump_vlm_answer(r.target)) == r.target
        if r.lang == "id" and r.target.temuan_id:
            result = check(r.target, cases[r.image_id].detector, r.question)
            assert result.boxes and not result.dropped_ids


def test_reproducible(world):
    cases, rows = world
    assert build_rows(cases) == rows
    assert build_rows(cases, BuildConfig(seed=1)) != rows


def test_perfect_model_scores_one(world):
    _, rows = world
    yn = [(r.stratum, r.target.status) for r in rows if r.type == "Yes_No"]
    assert yes_no_metrics(yn)["balanced_accuracy"] == 1
