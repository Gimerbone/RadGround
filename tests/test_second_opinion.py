import numpy as np
import pytest

pytest.importorskip("torch")

from cxr.classifier.second_opinion import auc, fitted, on_the_other_half  # noqa: E402

RNG = np.random.default_rng(0)


def test_auc_counts_ties_as_half():
    assert auc(np.array([2.0, 3.0]), np.array([0.0, 1.0])) == 1
    assert auc(np.array([1.0]), np.array([1.0, 1.0])) == 0.5
    assert auc(np.array([1.0, 0.0]), np.array([0.5])) == 0.5


def test_two_weak_signs_are_better_than_one():
    sick = np.arange(4000) % 10 == 0
    signs = RNG.normal(size=(4000, 2)) + sick[:, None]
    half = np.arange(4000) // 2000
    one, right, wrong = on_the_other_half(signs[:, :1], sick, half, 0.05)
    both, more, _ = on_the_other_half(signs, sick, half, 0.05)
    assert 0.72 < one < 0.80 < both < 0.88 and more > right
    assert 0.03 < wrong / (~sick).sum() < 0.07  # the promised false alarms, on unseen pictures


def test_a_sign_without_meaning_gets_no_weight():
    sick = np.arange(4000) % 2 == 0
    signs = np.c_[RNG.normal(size=4000) + 2 * sick, RNG.normal(size=4000)]
    score = fitted(signs, sick)
    step = score(np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]))
    assert step[1] - step[0] > 10 * abs(step[2] - step[0])
