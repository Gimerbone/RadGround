import numpy as np
import pytest

from cxr import geometry as g


@pytest.mark.parametrize(("w", "h"), [(2336, 2836), (2836, 2336), (1000, 1000), (1001, 1500)])
@pytest.mark.parametrize("size", [512, 1000, 1024])
def test_square_round_trip(w, h, size):
    t = g.SquareTransform(w, h, size)
    box = (0.1 * w, 0.2 * h, 0.7 * w, 0.95 * h)
    assert t.to_original(t.to_square(box)) == pytest.approx(box)


def test_padding_matches_transform():
    """A lit rectangle must sit exactly where the transform says after padding."""
    for w, h in [(6, 11), (11, 6), (7, 7)]:
        image = np.zeros((h, w), np.uint8)
        image[2:5, 1:4] = 255
        padded = g.pad_to_square(image)
        assert padded.shape == (max(w, h),) * 2
        x0, y0, x1, y1 = (
            int(v) for v in g.SquareTransform(w, h, max(w, h)).to_square((1, 2, 4, 5))
        )
        ys, xs = np.nonzero(padded)
        assert (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1) == (x0, y0, x1, y1)


def test_prompt_box_is_y_first_on_padded_image():
    # 1000 wide, 2000 high: 500 px of padding on each side, scale 0.5.
    assert g.px_to_prompt((0, 0, 1000, 2000), 1000, 2000) == [0, 250, 1000, 750]
    assert g.px_to_prompt((100, 400, 300, 800), 1000, 2000) == [200, 300, 400, 400]


def test_prompt_round_trip_within_rounding():
    w, h = 2336, 2836
    box = (312, 1804, 905, 2410)
    back = g.prompt_to_px(g.px_to_prompt(box, w, h), w, h)
    assert np.abs(np.subtract(back, box)).max() <= max(w, h) / 1000 / 2 + 1e-6


def test_to_original_clips_padding():
    assert g.prompt_to_px([0, 0, 1000, 1000], 1000, 2000) == (0, 0, 1000, 2000)


def test_patient_right_is_picture_left():
    w = 1000
    assert g.patient_side((50, 0, 300, 10), w) == "kanan"
    assert g.patient_side((700, 0, 950, 10), w) == "kiri"


def test_side_mirrors_when_picture_is_mirrored():
    w, swap = 1000, {"kanan": "kiri", "kiri": "kanan", "tengah": "tengah"}
    for x0, x1 in [(50, 300), (300, 800), (480, 900), (100, 510)]:
        original = g.patient_side((x0, 0, x1, 1), w)
        assert g.patient_side((w - x1, 0, w - x0, 1), w) == swap[original]


def test_midline_tolerance():
    assert g.patient_side((300, 0, 700, 1), 1000) == "tengah"
    assert g.patient_side((400, 0, 505, 1), 1000) == "kanan"  # 5% over the line is a sliver
    assert g.patient_side((400, 0, 520, 1), 1000) == "tengah"  # 17% is not


def test_handoff_example():
    box = (312, 1804, 905, 2410)
    assert g.patient_side(box, 2336) == "kanan"
    assert g.zone(box, 2836) == "bawah"


@pytest.mark.parametrize(("y", "expected"), [(0.1, "atas"), (0.5, "tengah"), (0.9, "bawah")])
def test_zone(y, expected):
    assert g.zone((0, y * 900 - 5, 10, y * 900 + 5), 900) == expected


def test_iou():
    m = g.iou_matrix([[0, 0, 10, 10]], [[0, 0, 10, 10], [5, 0, 15, 10], [20, 20, 30, 30]])
    assert m[0] == pytest.approx([1, 1 / 3, 0])
    assert g.iou_matrix([], [[0, 0, 1, 1]]).shape == (0, 1)


def test_bad_boxes_are_rejected():
    for bad in [(5, 0, 5, 10), (10, 0, 5, 10), (-1, 0, 5, 5), (0, 0, 101, 5)]:
        with pytest.raises(ValueError):
            g.check_box(bad, 100, 100)
