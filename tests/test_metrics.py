import math
import random

import numpy as np
import pytest

from cxr.eval.metrics import (
    DetectionImage,
    average_precision,
    bootstrap_by_image,
    finding_f1,
    mean_ap,
    mean_ap_of_draws,
    normal_images_with_any_box,
    sensitivity_at_fp,
    yes_no_metrics,
)

BOX, FAR = (0, 0, 10, 10), (100, 100, 110, 110)


def img(true=(), pred=(), normal=False):
    return DetectionImage([("A", b) for b in true], [("A", s, b) for s, b in pred], normal)


def test_ap_by_hand():
    assert average_precision([img([BOX], [(0.9, BOX)])], "A") == 1
    assert average_precision([img([BOX])], "A") == 0
    # Hit, miss, hit with 2 true boxes: 0.5 * 1 + 0.5 * 2/3.
    images = [img([BOX], [(0.9, BOX)]), img([BOX], [(0.8, FAR), (0.7, BOX)])]
    assert average_precision(images, "A") == pytest.approx(0.5 + 0.5 * 2 / 3)


def test_second_hit_on_one_box_is_false():
    images = [img([BOX, FAR], [(0.9, BOX), (0.8, BOX), (0.7, FAR)])]
    assert average_precision(images, "A") == pytest.approx(0.5 + 0.5 * 2 / 3)


def test_tied_scores_do_not_depend_on_order():
    a, b = img([BOX], [(0.5, BOX)]), img([BOX], [(0.5, FAR)])
    assert average_precision([a, b], "A") == average_precision([b, a], "A") == pytest.approx(0.25)


def test_class_without_truth_is_nan_and_skipped():
    images = [img([BOX], [(0.9, BOX)])]
    assert math.isnan(average_precision(images, "B"))
    assert mean_ap(images, ["A", "B"]) == 1


def test_draws_give_the_same_numbers_as_scoring_the_drawn_images():
    rng = random.Random(1)

    def boxes(n):
        corners = [(rng.randrange(60), rng.randrange(60)) for _ in range(n)]
        return [(x, y, x + 30, y + 30) for x, y in corners]

    images = [
        DetectionImage(
            truth=[(rng.choice("AB"), b) for b in boxes(rng.randrange(3))],
            predicted=[(rng.choice("AB"), rng.randrange(9) / 10, b) for b in boxes(6)],
        )
        for _ in range(20)
    ]
    draws = [[rng.randrange(20) for _ in range(20)] for _ in range(5)]
    slow = [mean_ap([images[k] for k in drawn], ["A", "B"]) for drawn in draws]
    assert mean_ap_of_draws(images, ["A", "B"], draws) == slow


def test_sensitivity_at_one_false_box_per_image():
    images = [img([BOX], [(0.9, FAR), (0.8, FAR), (0.7, BOX)])]
    assert sensitivity_at_fp(images, ["A"], 1) == 0
    assert sensitivity_at_fp(images, ["A"], 2) == 1


def test_normal_images_with_any_box():
    images = [img(normal=True), img(pred=[(0.4, BOX)], normal=True), img([BOX], [(0.9, BOX)])]
    assert normal_images_with_any_box(images, 0.3) == 0.5
    assert normal_images_with_any_box(images, 0.5) == 0


def test_yes_no_strata():
    rows = [
        ("present", "ada"),
        ("present", "tidak_yakin"),
        ("normal", "tidak_ada"),
        ("normal", "tidak_ada"),
        ("absent_abnormal", "ada"),
        ("absent_abnormal", None),
    ]
    m = yes_no_metrics(rows)
    assert m["sensitivity"] == 0.5 and m["specificity"] == 0.5
    assert m["specificity_normal"] == 1 and m["specificity_abnormal"] == 0
    assert m["valid_rate"] == pytest.approx(5 / 6)


def test_finding_f1():
    m = finding_f1([({"A"}, {"A", "B"}), ({"B"}, set())], ["A", "B"])
    assert m["micro_f1"] == pytest.approx(0.5)
    assert m["macro_f1"] == pytest.approx(0.5)
    assert m["hallucinated_share"] == pytest.approx(0.5)


def test_bootstrap_resamples_images_not_rows():
    # 40 images with 50 identical rows each. Resampling rows would give a far too narrow interval.
    rng = np.random.default_rng(0)
    rows = [(i, float(v)) for i, v in enumerate(rng.integers(0, 2, 40)) for _ in range(50)]
    ci = bootstrap_by_image(
        rows, lambda r: r[0], lambda rs: float(np.mean([r[1] for r in rs])), 500
    )
    assert ci.n_images == 40 and ci.can_claim
    assert ci.high - ci.low > 0.2
    small = bootstrap_by_image(rows[:50], lambda r: r[0], lambda rs: 1.0, 10)
    assert small.n_images == 1 and not small.can_claim
