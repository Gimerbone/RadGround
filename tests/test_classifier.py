import pickle

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from cxr.classifier import xrv  # noqa: E402


class Evil:
    def __reduce__(self):
        return print, ("this must not run",)


def test_the_published_file_becomes_the_same_numbers(tmp_path, monkeypatch):
    # The published file names TorchXRayVision's own classes, this one torchvision's.
    monkeypatch.setattr(xrv._NumbersOnly, "PARTS", ("torch.nn.modules.", "torchvision.models."))
    newer = {("__builtin__", "set"), ("builtins", "set")}  # and a newer PyTorch stores a set
    monkeypatch.setattr(xrv._NumbersOnly, "ALLOWED", xrv._NumbersOnly.ALLOWED | newer)
    torch.manual_seed(0)
    model = xrv.build().eval()
    torch.save(model, tmp_path / "old.pt", _use_new_zipfile_serialization=False)
    xrv.convert(tmp_path / "old.pt", tmp_path / "x" / "new.safetensors")
    again, picture = xrv.load(tmp_path / "x" / "new.safetensors"), torch.randn(1, 1, 224, 224)
    with torch.no_grad():
        assert torch.equal(model(picture).sigmoid(), xrv.scores(again, picture))


def test_nothing_else_in_the_file_runs(tmp_path, capsys):
    torch.save(Evil(), tmp_path / "evil.pt", _use_new_zipfile_serialization=False)
    with pytest.raises(pickle.UnpicklingError):
        xrv.convert(tmp_path / "evil.pt", tmp_path / "new.safetensors")
    assert "must not run" not in capsys.readouterr().out


def test_the_picture_is_the_middle_square_from_minus_to_plus_1024():
    pixels = np.zeros((300, 200), np.uint8)
    pixels[50:250] = 255  # the middle square of an upright picture
    small = xrv.prepared(pixels)
    assert small.shape == (1, 224, 224) and small.min() == small.max() == 1024
    assert xrv.prepared(np.zeros((40, 40), np.uint8)).max() == -1024


def test_the_highest_of_several_outputs_counts():
    row = np.zeros(len(xrv.OUTPUTS))
    row[xrv.OUTPUTS.index("Mass")] = 0.7
    assert xrv.of_finding(row, "Nodule/Mass") == 0.7 and xrv.of_finding(row, "Pneumothorax") == 0
    assert "Calcification" not in xrv.MEANS
