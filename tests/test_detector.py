import json
import socket

import numpy as np
import pandas  # noqa: F401  (before torch on Windows)
import pytest
from PIL import Image

from cxr.detector.data import Item, Sample, ask, batches, epoch_order, load_items, prepare
from cxr.detector.phrases import ALL, encode, phrase
from cxr.labels import FINDINGS

torch = pytest.importorskip("torch")
pytest.importorskip("transformers")

from transformers import (  # noqa: E402  # noqa: E402
    BertTokenizer,
    MMGroundingDinoConfig,
    RTDetrResNetConfig,
    RTDetrV2Config,
    RTDetrV2ForObjectDetection,
)
from transformers import MMGroundingDinoForObjectDetection as Grounding  # noqa: E402

from cxr.detector import kinds, rtdetr  # noqa: E402
from cxr.detector.asked import (  # noqa: E402
    best_boxes,
    best_without_text,
    questions,
    summarise,
)
from cxr.detector.baseline import blind, usual_places  # noqa: E402
from cxr.detector.model import (  # noqa: E402
    loss_of,
    predict,
    prepare_model,
    recompute,
    train_mode,
)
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
        spot = ("kanan" if x < 300 else "kiri", "atas" if y < 233 else "tengah")
        marks = ((n % 2, *spot),)
        out.append(Item(f"i{n}", png, 800, 1000, (n % 2,), (box,), False, (spot,), marks))
    return out


def words():
    """A BERT vocabulary with only our words, at the places where the model expects its marks."""
    names = {f"[unused{k}]": k for k in range(1100)}
    vocab = {name: k for name, k in names.items() if k not in (0, 100, 101, 102, 103, 1012)}
    vocab |= {"[PAD]": 0, "[UNK]": 100, "[CLS]": 101, "[SEP]": 102, "[MASK]": 103, ".": 1012}
    ours = sorted({w for p in (*ALL, "right left upper middle lower") for w in p.split()})
    return BertTokenizer(vocab | {w: 1100 + k for k, w in enumerate(ours)})


def tiny():
    config = MMGroundingDinoConfig(
        backbone_config={
            "model_type": "swin", "embed_dim": 8, "depths": [1, 1, 1, 1], "num_heads": [1, 1, 2, 2],
            "window_size": 4, "out_features": ["stage2", "stage3", "stage4"],
        },
        text_config={
            "model_type": "bert", "vocab_size": 1200, "hidden_size": 16, "num_hidden_layers": 1,
            "num_attention_heads": 2, "intermediate_size": 16,
        },
        d_model=32, num_queries=12, encoder_layers=1, decoder_layers=2, encoder_ffn_dim=16,
        decoder_ffn_dim=16, encoder_attention_heads=2, decoder_attention_heads=2,
        auxiliary_loss=True,
    )  # fmt: skip
    return prepare_model(Grounding(config), words())


def tiny_rtdetr():
    backbone = RTDetrResNetConfig(
        embedding_size=8, hidden_sizes=[8, 8, 16, 16], depths=[1, 1, 1, 1], layer_type="basic",
        out_features=["stage2", "stage3", "stage4"],
    )  # fmt: skip
    config = RTDetrV2Config(
        backbone_config=backbone, encoder_in_channels=[8, 16, 16], encoder_hidden_dim=16,
        encoder_ffn_dim=16, encoder_attention_heads=2, d_model=16, num_queries=20,
        decoder_in_channels=[16, 16, 16], decoder_ffn_dim=16, decoder_layers=2,
        decoder_attention_heads=2, num_denoising=5, id2label=dict(enumerate(FINDINGS)),
    )  # fmt: skip
    return RTDetrV2ForObjectDetection(config)


TINY = {"grounding": tiny, "rtdetr": tiny_rtdetr}


@pytest.mark.parametrize("seed", [None, 1, 2, 3])
def test_boxes_follow_the_picture(items, seed):
    for item in items[:5]:
        rng = None if seed is None else np.random.default_rng(seed)
        pixels, kept, boxes = prepare(item, 256, rng)
        assert pixels.shape == (256, 256) and list(kept) == [0]
        ys, xs = np.nonzero(pixels > 120)
        cx, cy, w, h = boxes[0] * 256
        want = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
        assert np.allclose([xs.min(), ys.min(), xs.max() + 1, ys.max() + 1], want, atol=2)


def test_never_flips(tmp_path):
    png = tmp_path / "a.png"
    Image.fromarray(np.tile(np.linspace(0, 200, 400).astype(np.uint8), (400, 1))).save(png)
    item = Item("a", png, 400, 400, (), (), True)
    for seed in range(20):
        pixels, kept, boxes = prepare(item, 128, np.random.default_rng(seed))
        assert pixels[64, 40] < pixels[64, 90]
        assert kept.shape == (0,) and boxes.shape == (0, 4)


def test_batches_are_complete_and_repeatable(items):
    order = epoch_order(len(items), 1, 0)
    assert sorted(order) == list(range(14)) and list(order) != list(epoch_order(14, 1, 1))
    a = list(batches(items, order, 64, 4, (1, 0)))
    assert [len(b) for b in a] == [4, 4, 4, 2]
    assert [x[0].image_id for b in a for x in b] == [items[k].image_id for k in order]
    rest = list(batches(items, order[4:], 64, 4, (1, 0)))
    for x, y in zip(a[1], rest[0], strict=True):
        assert np.array_equal(x.pixels, y.pixels) and np.array_equal(x.boxes, y.boxes)
        assert x.phrases == y.phrases and np.array_equal(x.labels, y.labels)
    assert not np.array_equal(a[0][0][1], next(batches(items, order, 64, 4, (1, 1)))[0][1])


def test_a_model_without_text_sees_the_same_pictures_and_every_box(items):
    order = range(len(items))
    with_text = [s for b in batches(items, order, 64, 4, (1, 0)) for s in b]
    without = [s for b in batches(items, order, 64, 4, (1, 0), texts=False) for s in b]
    assert any(len(s.phrases) == 1 for s in with_text)
    for a, b, item in zip(with_text, without, items, strict=True):
        assert np.array_equal(a.pixels, b.pixels)
        assert b.phrases == ALL and tuple(b.labels) == item.labels and len(b.boxes) == 1


def test_only_boxes_with_two_readers_train(tmp_path):
    boxes = [{"label": "ILD", "box": [0, 0, 5, 5], "n_readers": n, "n_boxes": n} for n in (1, 2, 3)]
    truth = {"a": {"boxes": boxes, "readers_by_label": {"ILD": 3}}}
    (tmp_path / "truth.json").write_text(json.dumps(truth))
    (tmp_path / "sizes.json").write_text(json.dumps({"a": [10, 20]}))
    (tmp_path / "midlines.json").write_text(json.dumps({"a": 0.6}))
    (item,) = load_items(tmp_path, ["a"])
    assert len(item.boxes) == 2 and not item.is_normal and (item.width, item.height) == (10, 20)
    # The picture's left is the patient's right. The mark of a single radiologist is remembered.
    assert item.where == (("kanan", "atas"),) * 2 and item.marks == ((5, "kanan", "atas"),) * 3


class Perfect(torch.nn.Module):
    """Answers with the true boxes, to test the way back to original pixels."""

    def __init__(self, samples):
        super().__init__()
        self.samples, self.tokenizer = list(samples), words()

    def forward(self, pixel_values, **_):
        n = len(pixel_values)
        now, self.samples = self.samples[:n], self.samples[n:]
        logits = torch.full((n, 1, 256), -9.0)
        for k, sample in enumerate(now):
            logits[k, 0, encode(self.tokenizer, sample.phrases)[1][sample.labels[0]]] = 9.0
        boxes = torch.from_numpy(np.stack([s.boxes for s in now]))
        return type("Out", (), {"logits": logits, "pred_boxes": boxes})()


def test_perfect_predictions_score_one(items):
    s = Settings(side=128, batch=4)
    samples = [x for b in batches(items, range(len(items)), 128, 4) for x in b]
    got = evaluate(Perfect(samples), items, s, CPU)
    assert got["map50"] == 1 and got["sensitivity_at_1_fp"] == 1
    ((label, _, box),) = predict(Perfect([samples[3]]), [samples[3]], CPU)[0]
    assert label == FINDINGS[items[3].labels[0]] and np.allclose(box, items[3].boxes[0], atol=0.1)


def test_perfect_predictions_of_fixed_findings_score_one(items):
    class Fixed(torch.nn.Module):
        def __init__(self, samples):
            super().__init__()
            self.samples = list(samples)

        def forward(self, pixel_values):
            n = len(pixel_values)
            now, self.samples = self.samples[:n], self.samples[n:]
            logits = torch.full((n, 1, len(FINDINGS)), -9.0)
            for k, sample in enumerate(now):
                logits[k, 0, sample.labels[0]] = 9.0
            boxes = torch.from_numpy(np.stack([s.boxes for s in now]))
            return type("Out", (), {"logits": logits, "pred_boxes": boxes})()

    samples = [x for b in batches(items, range(len(items)), 128, 4) for x in b]
    got = evaluate(Fixed(samples), items, Settings(kind="rtdetr", side=128, batch=4), CPU)
    assert got["map50"] == 1 and got["sensitivity_at_1_fp"] == 1
    ((label, _, box),) = rtdetr.predict(Fixed([samples[3]]), [samples[3]], CPU)[0]
    assert label == FINDINGS[items[3].labels[0]] and np.allclose(box, items[3].boxes[0], atol=0.1)


def test_phrases():
    assert phrase("ILD") == "interstitial lung disease"
    assert phrase("Pleural effusion", "kanan", "bawah") == "right lower pleural effusion"
    ids, spans = encode(words(), ("pleural effusion", "cardiomegaly"))
    assert (ids[0], ids[3], ids[5], ids[6]) == (101, 1012, 1012, 102) and len(ids) == 7
    assert spans == [slice(1, 3), slice(4, 5)] and 100 not in encode(words(), ALL)[0]


def test_questions_for_training_match_the_boxes(tmp_path):
    A, B, RIGHT, LEFT = 0, 10, ("kanan", "bawah"), ("kiri", "atas")
    boxes = ((0, 0, 1, 1),) * 3
    # B is on both sides, C (number 3) was marked by one radiologist only, A is on the midline.
    marks = ((B, *RIGHT), (B, *LEFT), (A, "tengah", "atas"), (3, *RIGHT))
    where = (RIGHT, LEFT, ("tengah", "atas"))
    item = Item("a", tmp_path, 9, 9, (B, B, A), boxes, False, where, marks)
    normal = Item("n", tmp_path, 9, 9, (), (), True)
    doubtful = phrase(FINDINGS[3])
    kinds = {"all": 0, "one": 0, "place": 0, "nothing": 0}
    for seed in range(2000):
        rng = np.random.default_rng(seed)
        phrases, labels = ask(item, np.arange(3), rng)
        if len(phrases) == len(FINDINGS):
            kinds["all"] += 1
            assert sorted(phrases) == sorted(ALL)
            assert [phrases[k] for k in labels] == [ALL[B], ALL[B], ALL[A]]
        else:
            (text,) = phrases
            assert doubtful not in text  # disputed: neither there nor not there
            kinds["one" if text in ALL else "place"] += 1
            kinds["nothing"] += labels == [None] * 3
            want = [0 if text.endswith(ALL[k]) else None for k in (B, B, A)]
            for n, (side, zone) in enumerate(where):
                first = text.split()
                wrong_side = {"right": "kiri", "left": "kanan"}.get(first[0]) == side
                named = {"upper": "atas", "middle": "tengah", "lower": "bawah"}
                asked_zone = next((named[w] for w in first if w in named), zone)
                if wrong_side or asked_zone != zone:
                    want[n] = None
            assert labels == want, text
            assert not (text.endswith(ALL[A]) and text.split()[0] in ("right", "left"))
        phrases, labels = ask(normal, np.arange(0), np.random.default_rng(seed))
        assert labels == [] and len(phrases) in (1, len(FINDINGS))
    assert 900 < kinds["all"] < 1100 and min(kinds["one"], kinds["place"]) > 400
    assert 400 < kinds["nothing"] < 600


def test_loss_keeps_pictures_with_different_questions_apart(items):
    """The library mixed up the phrases from the third picture on."""
    torch.manual_seed(0)
    model = tiny().eval()
    asked = [("cardiomegaly",), ("right pleural effusion", "ild"), ("nodule or mass",), ALL]
    samples = [
        Sample(i, *prepare(i, 128)[:1], p, np.array([0]), prepare(i, 128)[2])
        for i, p in zip(items, asked, strict=False)
    ]
    alone = [loss_of(model, [s], CPU) for s in samples]
    assert loss_of(model, samples, CPU).item() == pytest.approx(sum(alone).item() / 4, rel=1e-3)


def test_pictures_without_any_box_and_recomputed_layers(items):
    torch.manual_seed(0)
    model = tiny()
    empty = Sample(items[0], prepare(items[0], 128)[0], ALL, np.zeros(0, np.int64),
                   np.zeros((0, 4), np.float32))  # fmt: skip
    full = Sample(
        items[0], prepare(items[0], 128)[0], ALL, np.array([0]), prepare(items[0], 128)[2]
    )
    train_mode(model)
    assert not model.model.text_backbone.training
    loss = loss_of(model, [empty, empty], CPU)
    loss.backward()
    assert torch.isfinite(loss)

    model.eval()
    grads = []
    for again in (False, True):
        if again:
            recompute(model)
        model.zero_grad()
        loss_of(model, [full], CPU).backward()
        grads.append([p.grad.clone() for p in model.parameters() if p.grad is not None])
    assert len(grads[0]) == len(grads[1]) > 50
    assert all(torch.allclose(a, b, atol=1e-5) for a, b in zip(*grads, strict=True))
    assert all(p.grad is None for p in model.model.text_backbone.parameters())


def test_the_detector_learns_from_pictures_without_boxes_and_keeps_batch_norm(items):
    torch.manual_seed(0)
    model = tiny_rtdetr()
    empty = Sample(items[0], prepare(items[0], 128)[0], ALL, np.zeros(0, np.int64),
                   np.zeros((0, 4), np.float32))  # fmt: skip
    rtdetr.train_mode(model)
    norms = [m for m in model.modules() if isinstance(m, torch.nn.BatchNorm2d)]
    assert model.training and not any(m.training for m in norms)
    loss = rtdetr.loss_of(model, [empty, empty], CPU)
    loss.backward()
    assert torch.isfinite(loss)


@pytest.mark.parametrize("kind", TINY)
def test_a_released_model_never_uses_the_internet(kind, items, tmp_path, monkeypatch):
    model = TINY[kind]()
    model.save_pretrained(tmp_path / "model")
    if kind == "grounding":
        model.tokenizer.save_pretrained(tmp_path / "model")

    def refuse(*_, **__):
        raise AssertionError("tried to reach the internet")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    loaded = kinds.load_folder(tmp_path / "model")  # sees by itself which kind it is
    assert type(loaded) is type(model) and not loaded.use_kernels
    use = kinds.of(loaded)
    use.train_mode(loaded)
    batch = next(batches(items, [0], 128, 1))
    assert len(use.predict(loaded, batch, torch.device("cpu"))) == 1
    assert not loaded.use_kernels


def test_folds_and_versions_know_their_kind(tmp_path):
    (tmp_path / "history.json").write_text(json.dumps({"settings": {"side": 1024}}))
    assert kinds.settings_of(tmp_path) == {"kind": "grounding", "side": 1024}  # an older fold
    (tmp_path / "history.json").write_text(json.dumps({"settings": {"kind": "rtdetr"}}))
    assert kinds.settings_of(tmp_path)["kind"] == "rtdetr"
    both = {"rtdetr-fold0": "rtdetr", "rtdetr-fold1": "rtdetr"}
    assert kinds.version_name({"fold0": "grounding"}) == "mm-gdino-t-fold0"
    assert kinds.version_name(both) == "rtdetrv2-r50-fold0-fold1"
    mixed = {"fold0": "grounding"} | both
    assert kinds.version_name(mixed) == "mm-gdino-t-fold0-rtdetrv2-r50-fold0-fold1"


def test_asking_one_finding_at_a_time(items):
    asked = questions(items)
    there = [q for q in asked if q[2] is None and q[3]]
    assert len(there) == 14 and all(items[n].labels[0] == f for n, f, *_ in there)
    assert all(items[n].labels[0] != f for n, f, where, yes in asked if where is None and not yes)
    assert all((items[n].where[0][0] == where) == yes for n, _, where, yes in asked if where)
    right = [(0.9, items[n].boxes[0]) if yes else (0.1, None) for n, _, _, yes in asked]
    report = summarise(items, asked, right)
    assert report["best_box_right_at_iou_0.5"] == report["there_or_not_auc"] == 1
    assert report["right_or_left_auc"] == 1
    torch.manual_seed(0)
    got = best_boxes(tiny(), items, asked[:9], 128, CPU)
    assert len(got) == 9 and all(box is None or len(box) == 4 for _, box in got)


def test_a_model_without_text_answers_with_its_best_box(items):
    torch.manual_seed(0)
    model, one = tiny_rtdetr(), questions(items)
    one = [q for q in one if q[2] is None]
    got = best_without_text(model, items, one, 128, CPU)
    assert len(got) == len(one) and all(box is not None and score > 0 for score, box in got)
    n, finding, *_ = one[0]
    sample = next(batches(items, [n], 128, 1))
    all_boxes = rtdetr.predict(model, sample, CPU, 0.0, 10**6)[0]
    best = max(s for label, s, _ in all_boxes if label == FINDINGS[finding])
    assert got[0][0] == pytest.approx(best, abs=1e-5)
    assert summarise(items, one, got)["right_or_left_auc"] is None


def test_the_blind_guess_draws_the_usual_place():
    def one(name, x, width=100):
        box = (x * width, 10.0, (x + 0.2) * width, 30.0)
        where = (("kanan", "atas"),)
        return Item(name, None, width, 100, (3,), (box,), False, where, ((3, *where[0]),))

    train = [one("a", 0.1), one("b", 0.12), one("c", 0.7)]
    often, place = usual_places(train)[3]
    assert often == 1 and place[0] < 0.2  # the place of two of the three
    val = [one("d", 0.1, width=200), one("e", 0.7)]
    result = blind(train, val, questions(val))
    assert result["asked"]["best_box_right_at_iou_0.5"] == 0.5


def test_learning_rate():
    values = [lr_factor(k, 1000, 100) for k in range(1000)]
    assert values[0] == 0.01 and max(values) == 1 and values[-1] == pytest.approx(0.05, abs=0.001)


@pytest.mark.parametrize("kind", TINY)
def test_stop_and_resume_gives_the_same_model(kind, items, tmp_path):
    torch.set_num_threads(2)
    tiny = TINY[kind]
    s = Settings(kind=kind, epochs=2, side=64, batch=2, accumulate=2, warmup_steps=2, lr=1e-3)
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
