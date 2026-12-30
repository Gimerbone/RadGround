import numpy as np
import pytest

torch = pytest.importorskip("torch")

from PIL import Image  # noqa: E402

from cxr.classifier import encoders, trained  # noqa: E402
from cxr.classifier.metrics import auc  # noqa: E402
from cxr.labels import FINDINGS  # noqa: E402


class Truth:
    def __init__(self, two=(), one=()):
        self.two, self.one = set(two), set(one)

    def present(self, readers):
        return self.two

    def absent(self):
        return set(FINDINGS) - self.two - self.one


def test_a_finding_of_one_radiologist_counts_for_neither_side():
    y = trained.targets({"a": Truth(["ILD"], ["Nodule/Mass"])}, ["a"])[0]
    assert y[FINDINGS.index("ILD")] == 1 and y[FINDINGS.index("Nodule/Mass")] == -1
    assert (y == 0).sum() == len(FINDINGS) - 2


def small_finding(pictures: int, seed: int):
    """Finding 0 shows in one of 16 parts only, finding 1 in the picture as a whole."""
    rng = torch.Generator().manual_seed(seed)
    x = torch.randn(pictures, 17, 24, generator=rng)
    y = torch.zeros(pictures, len(FINDINGS), dtype=torch.int8)
    y[:, 0], y[:, 1] = torch.arange(pictures) % 3 == 0, torch.arange(pictures) % 2 == 0
    place = 1 + torch.randint(16, (pictures,), generator=rng)
    x[torch.arange(pictures), place, 3] += 5.0 * y[:, 0]
    x[:, 0, 5] += 2.0 * y[:, 1]
    return x.half(), y


def test_looking_for_places_finds_what_the_whole_picture_hides():
    (x, y), (new, truth) = small_finding(1500, 0), small_finding(600, 1)
    everything, found = torch.arange(len(x)), {}
    for look in (False, True):
        setting = trained.Setting(look, 3e-3, 0.01)
        head = trained.train(x, y, everything, setting, 0, (20,))[20]
        s = trained.scores(head, new, torch.arange(len(new)))
        found[look] = [auc(s[truth[:, k] == 1, k], s[truth[:, k] == 0, k]) for k in (0, 1)]
    assert found[True][0] > 0.9 > found[False][0]
    assert min(found[True][1], found[False][1]) > 0.85


def test_only_the_named_pictures_are_learned_from():
    x, y = small_finding(400, 0)
    use = torch.arange(200)
    setting = trained.Setting(True, 1e-3, 0.1)
    before = trained.scores(trained.train(x, y, use, setting, 0, (2,))[2], x, use)
    x[200:], y[200:] = 100, 1 - y[200:]
    after = trained.scores(trained.train(x, y, use, setting, 0, (2,))[2], x, use)
    assert np.allclose(before, after)


def test_a_feature_that_is_almost_always_zero_cannot_explode():
    x, y = small_finding(600, 0)
    x[:, :, 9] = 0
    x[599, :, 9] = 1  # once
    head = trained.train(x, y, torch.arange(500), trained.Setting(True, 1e-3, 1.0), 0, (3,))[3]
    assert np.abs(trained.scores(head, x, torch.arange(600))).max() < 20


def test_stored_heads_answer_the_same(tmp_path):
    x, y = small_finding(300, 0)
    everything = torch.arange(300)
    heads = [
        trained.train(x, y, everything, trained.Setting(look, 1e-3, 0.1), 0, (1,))[1]
        for look in (True, False)
    ]
    trained.store(heads, tmp_path / "heads.safetensors")
    for one, again in zip(heads, trained.load(tmp_path / "heads.safetensors"), strict=True):
        assert np.array_equal(
            trained.scores(one, x, everything), trained.scores(again, x, everything)
        )


def test_padding_keeps_the_whole_picture_and_its_shape():
    tall = Image.fromarray(np.full((200, 100), 255, np.uint8))
    square = np.asarray(encoders.padded(tall, 64))
    assert square.shape == (64, 64) and (square[:, 16:48] == 255).all()
    assert (square[:, :16] == 0).all() and (square[:, 48:] == 0).all()


def test_every_picture_gets_its_own_row_in_order(tmp_path, monkeypatch):
    monkeypatch.setattr(torch.Tensor, "to", lambda self, *a, **k: self)
    files = []
    for n in range(5):
        files.append(tmp_path / f"{n}.png")
        Image.fromarray(np.full((8, 8), n * 10, np.uint8)).save(files[-1])

    def run(x):
        return x.mean((2, 3)), x

    encoder = encoders.Encoder(torch.nn.Identity(), run, lambda p: encoders.grey(p, 0, 1) * 255, 2)
    out = encoders.extract(encoder, files, tmp_path / "x.npy")
    assert out.shape == (5, 257, 1)
    assert np.allclose(np.load(tmp_path / "x.npy")[:, 0, 0], [0, 10, 20, 30, 40])


def test_a_stopped_run_is_continued(tmp_path, monkeypatch):
    monkeypatch.setattr(torch.Tensor, "to", lambda self, *a, **k: self)
    files, seen = [], []
    for n in range(7):
        files.append(tmp_path / f"{n}.png")
        Image.fromarray(np.full((8, 8), n + 1, np.uint8)).save(files[-1])

    def run(x):
        seen.extend(x.mean((1, 2, 3)).round().int().tolist())
        return x.mean((2, 3)), x

    encoder = encoders.Encoder(torch.nn.Identity(), run, lambda p: encoders.grey(p, 0, 1) * 255, 2)
    whole = np.array(encoders.extract(encoder, files, tmp_path / "x.npy"))
    # Stopped in the middle of the third batch: picture 5 was written, picture 6 was not.
    part = np.load(tmp_path / "x.npy", mmap_mode="r+")
    part[5:] = 0
    part.flush()
    del part
    seen.clear()
    again = np.array(encoders.extract(encoder, files, tmp_path / "x.npy"))
    assert seen == [5, 6, 7]
    assert (again == whole).all()
    with pytest.raises(SystemExit, match="another list"):
        encoders.extract(encoder, files[:6], tmp_path / "x.npy")
