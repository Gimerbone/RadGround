import json
import os

import pytest

pytest.importorskip("torch")

from cxr.detector import other_half  # noqa: E402
from cxr.eval.metrics import DetectionImage  # noqa: E402

BOX = (0, 0, 10, 10)


class Truth:
    def __init__(self, *labels):
        self.labels = set(labels)

    def present(self, readers):
        return self.labels


def a_half(data, number, first, second):
    (data / "splits").mkdir(exist_ok=True)
    (data / "splits/det_fold_0.json").write_text(json.dumps(first))
    (data / "splits/det_fold_1.json").write_text(json.dumps(second))
    fold = data / f"x-fold{number}"
    fold.mkdir()
    (fold / "best.pt").write_text("")
    os.utime(fold / "best.pt", (1, 1))
    return fold


def test_a_half_is_only_tested_on_the_other_one(tmp_path):
    fold = a_half(tmp_path, 0, ["a", "b"], ["c"])
    assert other_half.unseen_by(tmp_path, fold) == ["c"]
    with pytest.raises(SystemExit, match="which half"):
        other_half.unseen_by(tmp_path, tmp_path / "best-of-all")


def test_halves_that_share_a_picture_are_refused(tmp_path):
    fold = a_half(tmp_path, 1, ["a", "b"], ["b"])
    with pytest.raises(SystemExit, match="share"):
        other_half.unseen_by(tmp_path, fold)


def test_the_counts_of_both_halves_are_added(tmp_path, monkeypatch):
    folds = [a_half(tmp_path, n, ["a", "b"], ["c"]) for n in (0, 1)]
    found = {
        "x-fold0": (["c"], [DetectionImage([], [("ILD", 0.9, BOX)])]),
        "x-fold1": (["a", "b"], [DetectionImage([], [("ILD", 0.1, BOX)]), DetectionImage([], [])]),
    }
    monkeypatch.setattr(other_half, "images_of", lambda data, fold: found[fold.name])
    truth = {"a": Truth("ILD"), "b": Truth("Pneumothorax"), "c": Truth("ILD")}
    monkeypatch.setattr(other_half, "truth_from_json", lambda rows: truth)
    (tmp_path / "truth.json").write_text("{}")
    assert other_half.hits(tmp_path, folds, 0.5) is None  # no boxes yet
    for fold in folds:
        (fold / other_half.KEPT).write_text("{}")
    counts = other_half.hits(tmp_path, folds, 0.5)
    assert counts["ILD"] == [1, 2] and counts["Pneumothorax"] == [0, 1]
    assert counts["any"] == [1, 3]
    os.utime(folds[0] / other_half.KEPT, (0, 0))  # from before the training ended
    assert other_half.hits(tmp_path, folds, 0.5) is None
