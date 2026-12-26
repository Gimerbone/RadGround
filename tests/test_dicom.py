"""Synthetic DICOMs only."""

import numpy as np
import pydicom
import pytest
from PIL import Image
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, generate_uid

from cxr.data.dicom import convert_file, header_problem, resize_longest, to_uint8


def make(pixels, photometric="MONOCHROME2", window=None):
    meta = FileMetaDataset()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    meta.MediaStorageSOPClassUID = "1.2.840.10008.5.1.4.1.1.1.1"
    meta.MediaStorageSOPInstanceUID = generate_uid()
    ds = FileDataset(None, {}, file_meta=meta, preamble=b"\0" * 128)
    ds.PatientName = "SECRET^NAME"
    ds.Rows, ds.Columns = pixels.shape
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, photometric
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
    if window:
        ds.WindowCenter, ds.WindowWidth = window
    ds.PixelData = pixels.astype(np.uint16).tobytes()
    return ds


@pytest.fixture
def ramp():
    return np.tile(np.linspace(0, 4095, 300, dtype=np.uint16), (200, 1))


def test_range_and_size(ramp):
    out = to_uint8(make(ramp))
    assert (out.width, out.height) == (300, 200)
    assert out.image.dtype == np.uint8 and out.image.min() == 0 and out.image.max() == 255


def test_monochrome1_is_inverted(ramp):
    normal, inverted = to_uint8(make(ramp)).image, to_uint8(make(ramp, "MONOCHROME1")).image
    assert (
        np.array_equal(inverted, 255 - normal)
        or np.abs(inverted.astype(int) + normal - 255).max() <= 1
    )
    assert inverted[0, 0] == 255


def test_window_is_applied(ramp):
    out = to_uint8(make(ramp, window=(2048, 400))).image
    assert (out[0, :100] == 0).all() and (out[0, -100:] == 255).all()


def test_constant_image_fails_loudly():
    with pytest.raises(ValueError):
        to_uint8(make(np.full((10, 10), 7)))


def test_file_conversion_drops_header(tmp_path, ramp):
    source, target = tmp_path / "a.dicom", tmp_path / "out" / "a.png"
    make(np.tile(ramp, (8, 5))).save_as(source, enforce_file_format=True)
    before = source.read_bytes()
    assert convert_file(source, target, longest=1024) == (1500, 1600)
    with Image.open(target) as image:
        assert max(image.size) == 1024 and image.mode == "L" and not image.info
    assert b"SECRET" not in target.read_bytes()
    assert source.read_bytes() == before
    assert [p.name for p in target.parent.iterdir()] == ["a.png"]


def test_small_images_are_not_enlarged(ramp):
    assert resize_longest(to_uint8(make(ramp)).image, 1024).shape == (200, 300)


def test_header_problem(tmp_path, ramp):
    good, bad = tmp_path / "good.dicom", tmp_path / "bad.dicom"
    make(ramp).save_as(good, enforce_file_format=True)
    bad.write_bytes(b"not a dicom")
    assert header_problem(good) is None
    assert header_problem(bad) == pydicom.errors.InvalidDicomError.__name__
