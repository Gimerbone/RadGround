import numpy as np
import pytest

pytest.importorskip("torch")

from cxr.classifier.metrics import auc  # noqa: E402
from cxr.classifier.second_opinion import fitted, gain, on_the_other_half  # noqa: E402

RNG = np.random.default_rng(0)


def test_auc_counts_ties_as_half():
    assert auc(np.array([2.0, 3.0]), np.array([0.0, 1.0])) == 1
    assert auc(np.array([1.0]), np.array([1.0, 1.0])) == 0.5
    assert auc(np.array([1.0, 0.0]), np.array([0.5])) == 0.5


def test_two_weak_signs_are_better_than_one():
    sick = np.arange(4000) % 10 == 0
    signs = RNG.normal(size=(4000, 2)) + sick[:, None]
    half = np.arange(4000) // 2000
    one = on_the_other_half(signs[:, :1], sick, half, 0.05)
    both = on_the_other_half(signs, sick, half, 0.05)
    assert 0.72 < one.auc < 0.80 < both.auc < 0.88 and both.caught > one.caught
    assert 0.03 < one.false / (~sick).sum() < 0.07  # the promised false alarms, on unseen pictures
    low, high = gain(one.scores, both.scores, sick, half, 100)
    assert 0 < low < both.auc - one.auc < high


def test_noise_is_not_a_gain():
    sick, half = np.arange(4000) % 10 == 0, np.arange(4000) // 2000
    sign = RNG.normal(size=4000) + sick
    noisy = on_the_other_half(np.c_[sign, RNG.normal(size=4000)], sick, half, 0.05)
    low, high = gain(sign, noisy.scores, sick, half, 100)
    assert low < 0.005 and high < 0.01


def test_a_sign_without_meaning_gets_no_weight():
    sick = np.arange(4000) % 2 == 0
    signs = np.c_[RNG.normal(size=4000) + 2 * sick, RNG.normal(size=4000)]
    score = fitted(signs, sick)
    step = score(np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]))
    assert step[1] - step[0] > 10 * abs(step[2] - step[0])


def test_a_few_odd_pictures_do_not_spoil_a_sign():
    sick = np.arange(3000) % 60 == 0
    sign = RNG.normal(size=3000) + 2 * sick
    sign[[7, 11]] = 40, -40  # healthy, and far away from everything else
    score = fitted(sign[:, None], sick)
    assert auc(score(sign[sick][:, None]), score(sign[~sick][:, None])) > 0.88
    assert score(np.array([[2.0]]))[0] - score(np.array([[0.0]]))[0] > 1
