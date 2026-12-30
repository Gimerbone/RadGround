import pytest

pytest.importorskip("torch")

from cxr.detector.answers import totals  # noqa: E402


def test_cannot_judge_is_counted_but_not_called_wrong():
    said = {
        ("present", "ada"): 6,
        ("present", "tidak_ada"): 2,
        ("present", "tidak_yakin"): 3,
        ("normal", "ada"): 1,
        ("absent_abnormal", "ada"): 1,
        ("normal", "tidak_ada"): 6,
        ("absent_abnormal", "tidak_yakin"): 1,
        ("present", "possible"): 2,
        ("normal", "possible"): 1,
    }
    got = totals([pair for pair, n in said.items() for _ in range(n)])
    assert got["questions"] == 23 and got["cannot_judge"] == 4 and got["of_these_there"] == 3
    assert got["possible"] == 3 and got["possible_and_there"] == 2
    assert got["found"] == 8 and got["found_right"] == 0.75
    assert got["not_found"] == 8 and got["not_found_right"] == 0.75
    assert got["not_found_but_there"] == 2 and got["balanced_accuracy"] == 0.75
