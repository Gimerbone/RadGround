import json

import numpy as np
import pandas  # noqa: F401  (before torch on Windows)
import pytest
from PIL import Image

from cxr.detector.data import Item, batches, epoch_order, load_items, prepare
from cxr.labels import FINDINGS

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")

from transformers import RTDetrResNetConfig, RTDetrV2Config, RTDetrV2ForObjectDetection  # noqa: E402

from cxr.detector.model import predict  # noqa: E402
from cxr.detector.train import Settings, Trainer, evaluate, lr_factor  # noqa: E402

CPU = torch.device("cpu")


@pytest.fixture
def items(tmp_path):
    """Dark 800 x 1000 pictures with one bright box, stored at half size."""
    rng = np.random.default_rng(0)
    out = []
    for n in range(14):
        x, y = rng.integers(100, 400, 2)
        pixels = np.full((500, 400), 20, np.uint8)
        pixels[y // 2 : y // 2 + 100, x // 2 : x // 2 + 100] = 220
        png = tmp_path / f"i{n}.png"
        Image.fromarray(pixels).save(png)
        box = (float(x), float(y), float(x + 200), float(y + 200))
        out.append(Item(f"i{n}", png, 800, 1000, (n % 2,), (box,), False))
    return out


def tiny():
    names = dict(enumerate(FINDINGS))
    backbone = RTDetrResNetConfig(
        embedding_size=8, hidden_sizes=[8, 8, 16, 16], depths=[1, 1, 1, 1], layer_type="basic",
        out_features=["stage2", "stage3", "stage4"],
    )  # fmt: skip
    config = RTDetrV2Config(
        backbone_config=backbone, encoder_in_channels=[8, 16, 16], encoder_hidden_dim=16,
        encoder_ffn_dim=16, encoder_attention_heads=2, d_model=16, num_queries=20,
        decoder_in_channels=[16, 16, 16], decoder_ffn_dim=16, decoder_layers=2,
        decoder_attention_heads=2, num_denoising=5, id2label=names,
    )  # fmt: skip
    return RTDetrV2ForObjectDetection(config)


@pytest.mark.parametrize("seed", [None, 1, 2, 3])
def test_boxes_follow_the_picture(items, seed):
    for item in items[:5]:
        rng = None if seed is None else np.random.default_rng(seed)
        pixels, labels, boxes = prepare(item, 256, rng)
        assert pixels.shape == (256, 256) and list(labels) == list(item.labels)
        ys, xs = np.nonzero(pixels > 120)
        cx, cy, w, h = boxes[0] * 256
        want = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
        assert np.allclose([xs.min(), ys.min(), xs.max() + 1, ys.max() + 1], want, atol=2)


def test_never_flips(tmp_path):
    png = tmp_path / "a.png"
    Image.fromarray(np.tile(np.linspace(0, 200, 400).astype(np.uint8), (400, 1))).save(png)
    item = Item("a", png, 400, 400, (), (), True)
    for seed in range(20):
        pixels, labels, boxes = prepare(item, 128, np.random.default_rng(seed))
        assert pixels[64, 40] < pixels[64, 90]
        assert labels.shape == (0,) and boxes.shape == (0, 4)


def test_batches_are_complete_and_repeatable(items):
    order = epoch_order(len(items), 1, 0)
    assert sorted(order) == list(range(14)) and list(order) != list(epoch_order(14, 1, 1))
    a = list(batches(items, order, 64, 4, (1, 0)))
    assert [len(b) for b in a] == [4, 4, 4, 2]
    assert [x[0].image_id for b in a for x in b] == [items[k].image_id for k in order]
    rest = list(batches(items, order[4:], 64, 4, (1, 0)))
    for x, y in zip(a[1], rest[0], strict=True):
        assert np.array_equal(x[1], y[1]) and np.array_equal(x[3], y[3])
    assert not np.array_equal(a[0][0][1], next(batches(items, order, 64, 4, (1, 1)))[0][1])


def test_only_boxes_with_two_readers_train(tmp_path):
    boxes = [{"label": "ILD", "box": [0, 0, 5, 5], "n_readers": n, "n_boxes": n} for n in (1, 2, 3)]
    truth = {"a": {"boxes": boxes, "readers_by_label": {"ILD": 3}}}
    (tmp_path / "truth.json").write_text(json.dumps(truth))
    (tmp_path / "sizes.json").write_text(json.dumps({"a": [10, 20]}))
    (item,) = load_items(tmp_path, ["a"])
    assert len(item.boxes) == 2 and not item.is_normal and (item.width, item.height) == (10, 20)


class Perfect(torch.nn.Module):
    """Answers with the true boxes, to test the way back to original pixels."""

    def __init__(self, targets):
        super().__init__()
        self.targets = list(targets)

    def forward(self, pixel_values):
        n = len(pixel_values)
        now, self.targets = self.targets[:n], self.targets[n:]
        logits = torch.full((n, 1, len(FINDINGS)), -9.0)
        for k, (labels, _) in enumerate(now):
            logits[k, 0, labels[0]] = 9.0
        boxes = torch.from_numpy(np.stack([b for _, b in now]))
        return type("Out", (), {"logits": logits, "pred_boxes": boxes})()


def test_perfect_predictions_score_one(items):
    s = Settings(side=128, batch=4)
    model = Perfect([prepare(i, 128)[1:] for i in items])
    got = evaluate(model, items, s, CPU)
    assert got["map50"] == 1 and got["sensitivity_at_1_fp"] == 1
    batch = next(batches(items, [3], 128, 1))
    ((label, _, box),) = predict(Perfect([prepare(items[3], 128)[1:]]), batch, CPU)[0]
    assert label == FINDINGS[items[3].labels[0]] and np.allclose(box, items[3].boxes[0], atol=0.1)


def test_learning_rate():
    values = [lr_factor(k, 1000, 100) for k in range(1000)]
    assert values[0] == 0.01 and max(values) == 1 and values[-1] == pytest.approx(0.05, abs=0.001)


def test_stop_and_resume_gives_the_same_model(items, tmp_path):
    torch.set_num_threads(2)
    s = Settings(epochs=2, side=64, batch=2, accumulate=2, warmup_steps=2, lr=1e-3)
    train, val, quiet = items[:10], items[10:], lambda _: None

    whole = Trainer(tmp_path / "whole", train, val, s, CPU, tiny)
    before = [p.clone() for p in whole.model.parameters()]
    assert whole.run(log=quiet) and whole.step == 6  # 5 batches: groups of 2, 2 and 1
    assert any(not torch.equal(a, b) for a, b in zip(before, whole.model.parameters(), strict=True))

    folder, stops = tmp_path / "parts", 0
    while True:  # stops after every single optimiser step
        part = Trainer(folder, train, val, s, CPU, tiny)
        if part.run(lambda: True, log=quiet):
            break
        stops += 1
    assert stops >= 5 and part.step == 6
    for name in ("model", "ema"):
        a, b = getattr(whole, name).state_dict(), getattr(part, name).state_dict()
        assert all(torch.equal(a[k], b[k]) for k in a), name
    assert [h["loss"] for h in whole.history] == [h["loss"] for h in part.history]
    assert (folder / "best.pt").exists() and not list(folder.glob("*.partial"))


def test_running_average_counts_shared_weights_once(items, tmp_path):
    t = Trainer(tmp_path / "e", items[:4], items[10:], Settings(side=64, ema=0.9), CPU, tiny)
    assert len(t.ema.state_dict()) > len([*t.ema.parameters(), *t.ema.buffers()])  # some are shared
    t.step = 10**6  # past the ramp
    old = [p.clone() for p in t.ema.parameters()]
    with torch.no_grad():
        for p in t.model.parameters():
            p.add_(1.0)
    t._update()  # no gradients, so the optimiser itself changes nothing
    for a, b in zip(old, t.ema.parameters(), strict=True):
        assert torch.allclose(b - a, torch.full_like(a, 0.1), atol=1e-4)


def test_run_with_other_settings_is_refused(items, tmp_path):
    s = Settings(epochs=1, side=64)
    Trainer(tmp_path / "r", items[:4], items[10:], s, CPU, tiny).save()
    with pytest.raises(ValueError, match="other settings"):
        Trainer(tmp_path / "r", items[:4], items[10:], Settings(epochs=2, side=64), CPU, tiny)
    with pytest.raises(ValueError, match="both training and validation"):
        Trainer(tmp_path / "x", items[:4], items[3:5], s, CPU, tiny)
