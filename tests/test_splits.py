import numpy as np
import pytest

from cxr.data.splits import assert_disjoint, move_duplicate_groups, split_hash, stratified_split

FRACTIONS = {"train": 0.8, "val": 0.1, "test": 0.1}


@pytest.fixture
def labels():
    rng = np.random.default_rng(0)
    probs = {"common": 0.5, "medium": 0.1, "rare": 0.02}
    return {f"img{i}": {k for k, p in probs.items() if rng.random() < p} for i in range(3000)}


def test_sizes_and_balance(labels):
    splits = stratified_split(labels, FRACTIONS, seed=1)
    assert_disjoint(splits)
    assert sum(map(len, splits.values())) == len(labels)
    for label in ("common", "medium", "rare"):
        total = sum(label in v for v in labels.values())
        for name, fraction in FRACTIONS.items():
            got = sum(label in labels[i] for i in splits[name])
            assert abs(got - fraction * total) <= 2, (label, name)


def test_reproducible(labels):
    assert stratified_split(labels, FRACTIONS, 1) == stratified_split(labels, FRACTIONS, 1)
    assert stratified_split(labels, FRACTIONS, 1) != stratified_split(labels, FRACTIONS, 2)


def test_overlap_is_caught():
    with pytest.raises(ValueError):
        assert_disjoint({"a": ["1", "2"], "b": ["2"]})


def test_hash_ignores_order():
    assert split_hash(["b", "a"]) == split_hash(["a", "b", "a"]) != split_hash(["a"])


def test_duplicates_leave_the_test_set():
    splits = {"test": ["a", "b"], "val": ["c"], "train": ["d", "e"]}
    out = move_duplicate_groups(splits, [{"a", "d"}, {"b", "c"}], ["test", "val", "train"])
    assert out == {"test": [], "val": ["b", "c"], "train": ["a", "d", "e"]}
