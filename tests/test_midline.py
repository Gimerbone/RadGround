import numpy as np
import pytest
from PIL import Image

from cxr.contracts import build_detector_output
from cxr.data.annotations import ImageTruth
from cxr.data.midline import midline_share
from cxr.data.vqa_build import ImageCase
from cxr.geometry import patient_side


def body(centre: float, size: int = 800) -> Image.Image:
    """Bright body, two dark lungs and a small one-sided shape, on black."""
    x = np.arange(size) / size - centre
    row = 150.0 * (np.abs(x) < 0.38) - 100.0 * (np.abs(np.abs(x) - 0.18) < 0.1)
    picture = np.tile(row, (size, 1))
    picture[200:300, (x > 0.03) & (x < 0.08)] += 60
    noise = np.random.default_rng(0).normal(0, 8, picture.shape)
    return Image.fromarray(np.clip(picture + noise, 0, 255).astype(np.uint8))


@pytest.mark.parametrize("centre", [0.42, 0.47, 0.5, 0.56])
def test_finds_an_off_centre_body(centre):
    assert midline_share(body(centre)) == pytest.approx(centre, abs=0.01)


def test_failed_search_falls_back_to_the_centre():
    # A broad bright band centred at 0.3, outside the range that is searched.
    x = np.arange(800) / 800
    band = np.tile(255 * np.exp(-(((x - 0.3) / 0.25) ** 2)), (800, 1)).astype(np.uint8)
    assert midline_share(Image.fromarray(band)) == 0.5


def test_blank_picture_falls_back_to_the_centre():
    assert midline_share(Image.new("L", (300, 400))) == 0.5


def test_side_follows_the_patient_not_the_picture():
    box = (510, 0, 580, 10)
    assert patient_side(box, 1000) == "kiri"
    assert patient_side(box, 1000, 600) == "kanan"
    assert patient_side(box, 1000, 545) == "tengah"


def test_midline_is_carried_and_checked():
    found = [("ILD", 0.9, (510, 0, 580, 10))]
    out = build_detector_output("a", 1000, 1000, found, 600)
    assert out.midline_px == 600 and out.findings[0].side == "kanan"
    with pytest.raises(ValueError):
        build_detector_output("a", 1000, 1000, found, 1200)
    with pytest.raises(ValueError):
        ImageCase(ImageTruth("a", 3, {}), 1000, 1000, out)
