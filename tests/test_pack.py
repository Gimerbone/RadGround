import importlib.util
import json
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts/runpod/pack.py"
spec = importlib.util.spec_from_file_location("pack", SCRIPT)
pack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)


@pytest.fixture
def data(tmp_path):
    splits = {"det_fold_0": ["a"], "det_fold_1": ["b"], "vqa_val": ["c"], "vqa_test": ["t"]}
    (tmp_path / "splits").mkdir()
    (tmp_path / "png").mkdir()
    for name, ids in splits.items():
        (tmp_path / "splits" / f"{name}.json").write_text(json.dumps(ids))
    for i in "abct":
        (tmp_path / "png" / f"{i}.png").write_bytes(b"picture " + i.encode())
    for name in ("truth.json", "sizes.json", "midlines.json"):
        (tmp_path / name).write_text(json.dumps({i: f"{name} {i}" for i in "abct"}))
    return tmp_path


def test_nothing_of_the_test_set_leaves(data):
    assert pack.pack(data, data / "out")["pictures"] == 3
    with tarfile.open(data / "out/data.tar") as tar:
        names = set(tar.getnames())
        assert {n for n in names if n.startswith("png/")} == {"png/a.png", "png/b.png", "png/c.png"}
        assert "splits/vqa_test.json" not in names
        for name in ("truth.json", "sizes.json", "midlines.json"):
            assert set(json.load(tar.extractfile(name))) == {"a", "b", "c"}


def test_refuses_when_a_test_image_is_in_training(data):
    (data / "splits/det_fold_1.json").write_text(json.dumps(["b", "t"]))
    with pytest.raises(SystemExit):
        pack.pack(data, data / "out")
    assert not (data / "out").exists()
