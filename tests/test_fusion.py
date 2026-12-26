import itertools

import pytest

from cxr.data.fusion import ReaderBox, average_models, fuse_boxes

A = ReaderBox("R1", "ILD", (100, 100, 200, 200))
B = ReaderBox("R2", "ILD", (110, 100, 210, 200))
C = ReaderBox("R3", "ILD", (600, 600, 700, 700))


def test_two_agree_one_apart():
    fused = sorted(fuse_boxes([A, B, C]), key=lambda f: -f.n_readers)
    assert [f.n_readers for f in fused] == [2, 1]
    assert fused[0].box == pytest.approx((105, 100, 205, 200))
    assert fused[1].box == C.box


def test_two_lesions_are_never_averaged_into_one():
    left, right = (100, 100, 200, 200), (700, 100, 800, 200)
    boxes = [ReaderBox(r, "Nodule/Mass", b) for r in ("R1", "R2", "R3") for b in (left, right)]
    assert sorted(f.box for f in fuse_boxes(boxes)) == [left, right]


def test_classes_do_not_mix():
    other = ReaderBox("R2", "Infiltration", A.box)
    assert {(f.label, f.n_readers) for f in fuse_boxes([A, other])} == {
        ("ILD", 1),
        ("Infiltration", 1),
    }


def test_same_reader_twice_counts_once():
    (fused,) = fuse_boxes([A, ReaderBox("R1", "ILD", (105, 100, 205, 200))])
    assert (fused.n_readers, fused.n_boxes) == (1, 2)


def test_order_does_not_matter():
    results = {tuple(fuse_boxes(p)) for p in itertools.permutations([A, B, C])}
    assert len(results) == 1


def test_model_average_penalises_lone_boxes():
    one = [("ILD", 0.8, (0.0, 0.0, 10.0, 10.0)), ("ILD", 0.6, (50.0, 50.0, 60.0, 60.0))]
    two = [("ILD", 0.8, (0.0, 0.0, 10.0, 10.0))]
    out = average_models([one, two])
    assert [round(s, 3) for _, s, _ in out] == [0.8, 0.3]
