"""The classifier's hints: when they are given, what they say, and what they never do."""

import json

import numpy as np
import pytest
from pydantic import ValidationError

from cxr.checker import NOT_SEEN, SIGNS, respond
from cxr.contracts import Classification, build_classification, build_detector_output
from cxr.decision import ANY, decide
from cxr.labels import FINDINGS
from cxr.question import read
from cxr.vlm.prompt import LOOK, LOOK_BEGINS, free_beginning, free_messages

RIGHT = (50, 700, 300, 900)
DET = build_detector_output("x", 1000, 1000, [("Pleural effusion", 0.9, RIGHT)])
EMPTY = build_detector_output("x", 1000, 1000, [])
HITS = {"Pleural effusion": (30, 50), "Pneumothorax": (0, 47), "Atelectasis": (0, 51), ANY: (9, 10)}
OPEN = "Kelainan apa yang tampak pada foto ini?"


def classes(detector=EMPTY, **above):
    names = {f: f.replace(" ", "_") for f in FINDINGS}
    scores = {f: above.get(names[f], 0.1) for f in FINDINGS}
    limits, tested = dict.fromkeys(FINDINGS, 0.2), dict.fromkeys(FINDINGS, (33, 135))
    return build_classification("uji", scores, limits, tested, detector)


def test_a_box_is_never_doubled_by_a_hint():
    got = classes(DET, Pleural_effusion=0.9, Pneumothorax=0.3)
    assert [f.label for f in got.findings if f.possible] == ["Pneumothorax"]
    at_the_limit = classes(Pneumothorax=0.2)
    assert not any(f.possible for f in at_the_limit.findings)


@pytest.mark.parametrize("change", [
    lambda c: c["findings"].pop(), lambda c: c["findings"].reverse(),
    lambda c: c["findings"][0].update(possible=True), lambda c: c["findings"][0].update(right=200),
    lambda c: c["findings"][0].update(score=1.1), lambda c: c.update(classifier=""),
])  # fmt: skip
def test_impossible_results_are_refused(change):
    body = classes().model_dump()
    Classification.model_validate(body)
    change(body)
    with pytest.raises(ValidationError):
        Classification.model_validate(body)


def test_a_hint_makes_a_no_into_a_maybe():
    question = "Apakah ada pneumotoraks?"
    with_hint = decide(question, EMPTY, HITS, classes(Pneumothorax=0.3))
    assert with_hint.verdict == "possible" and with_hint.answer.temuan_id == []
    assert with_hint.says == [
        "Ada kemungkinan Pneumothorax, tetapi lokasinya belum dapat ditandai dengan kotak."
    ]
    # How often boxes find it no longer matters.
    assert with_hint.note == (
        "Saat diuji, dugaan serupa benar pada sekitar 24 dari 100 foto. "
        "Mohon dikonfirmasi pada foto."
    )
    # Without one everything stays as it was, also for what the boxes hardly ever find.
    assert decide(question, EMPTY, HITS, classes()) == decide(question, EMPTY, HITS)


def test_only_what_was_asked_for():
    d = decide("Apakah ada efusi pleura?", EMPTY, HITS, classes(Pneumothorax=0.3))
    assert d.answer.status == "tidak_ada" and d.hints == []
    d = decide("Apakah ada pneumotoraks atau atelektasis?", EMPTY, HITS, classes(Pneumothorax=0.3))
    assert "Ada kemungkinan Pneumothorax," in d.answer.jawaban
    assert "belum bisa menilai ada tidaknya Atelectasis." in d.answer.jawaban


def test_a_box_stays_a_yes_and_the_hint_comes_on_top():
    d = decide(OPEN, DET, HITS, classes(DET, Pneumothorax=0.3))
    assert d.answer.status == "ada" and d.answer.temuan_id == ["F1"]
    assert "Ada kemungkinan Pneumothorax juga, " in d.answer.jawaban
    d = decide("Apakah foto ini normal?", EMPTY, HITS, classes(Pneumothorax=0.3))
    assert d.verdict == "possible" and "tidak menemukan" not in d.answer.jawaban


def test_a_hint_knows_no_side():
    d = decide("Apakah ada pneumotoraks di kiri?", EMPTY, HITS, classes(Pneumothorax=0.3))
    assert "belum dapat ditandai" in d.answer.jawaban and "kiri" not in d.answer.jawaban
    # The box is on the other side, so the classifier has nothing to add.
    d = decide("Apakah ada efusi pleura di kiri?", DET, HITS, classes(DET, Pleural_effusion=0.9))
    assert d.answer.status == "tidak_ada" and d.hints == []


FIBROSIS = classes(Pulmonary_fibrosis=0.3)
SEEN = "Pada foto ini, terlihat garis retikuler di zona atas paru kanan."


def explained(question, *said, seen=()):
    asked = []

    def generate(attempt, decided):
        asked.append(decided)
        return said[min(attempt, len(said) - 1)]

    return respond(generate, EMPTY, question, HITS, FIBROSIS, seen=seen), asked


@pytest.mark.parametrize(
    "question",
    [
        "mengapa ada kemungkinan Pulmonary fibrosis",
        "dimana adanya kemungkinan Pulmonary fibrosis",
        "Apakah ada fibrosis paru?",
        "Kenapa pasien ini diduga fibrosis paru?",
    ],
)
def test_medgemma_explains_what_is_only_suspected(question):
    """The owner's questions of 30 December 2026. The answer was the suspicion once more."""
    r, asked = explained(question, SEEN)
    assert (r.verdict, r.warn, r.boxes, asked) == ("possible", True, [], [None])
    assert r.text == (
        "Ada kemungkinan Pulmonary fibrosis, tetapi lokasinya belum dapat ditandai dengan kotak. "
        + SEEN
    )
    assert r.note.startswith("Saat diuji, dugaan serupa benar") and r.note.endswith(SIGNS)
    assert r.note.count("Mohon dikonfirmasi") == 1
    system, user = free_messages(None, question, EMPTY, (), {"Pulmonary fibrosis", "ILD"})
    text = user["content"][-1]["text"]
    assert system["content"][0]["text"] == LOOK and free_beginning(question) == LOOK_BEGINS
    assert "menduga Pulmonary fibrosis, dan" in text and "ILD" not in text
    assert text.endswith("katakan tidak terlihat.")


def test_it_may_see_no_sign_of_it():
    none = "Pada foto ini, tidak terlihat tanda fibrosis yang jelas."
    question = "Di mana fibrosis parunya?"
    r = explained(question, none)[0]
    assert r.text.endswith(none) and NOT_SEEN in r.note  # it misses the signs of many right ones
    assert NOT_SEEN not in explained(question, SEEN)[0].note
    # Not when the description on the screen does see one, and then on the same side.
    left = "Tampak fibrosis paru di sisi kiri."
    r, asked = explained(question, none, SEEN, seen=[left])
    assert len(asked) == 2 and r.text.endswith(left) and "kanan" not in r.text
    fits = "Pada foto ini, terlihat garis retikuler di paru kiri."
    assert explained(question, f"{none} {fits}", seen=[left])[0].text.endswith(f"kotak. {fits}")
    # Nothing here can rule out a pneumothorax, so then only the suspicion is said.
    r = respond(
        lambda *_: "Pada foto ini, tidak terlihat pneumotoraks.",
        EMPTY,
        "Apakah ada pneumotoraks?",
        HITS,
        classes(Pneumothorax=0.3),
    )
    assert r.text.endswith("dengan kotak.") and r.note.endswith("Mohon dikonfirmasi pada foto.")


def test_why_in_general_is_still_a_question_about_medicine():
    for question in ("Mengapa fibrosis paru terjadi?", "Apa penyebab fibrosis paru?"):
        assert read(question).general_knowledge
    assert read("Mengapa ada kemungkinan pneumonia?").doubt == "look"


def test_medgemma_does_not_hear_of_a_mere_suspicion_next_to_a_box():
    heard = []

    def generate(attempt, decided):
        heard.append(decided)
        why = {"status": "ada", "jawaban": "-", "alasan": "Sudut tumpul.", "temuan_id": []}
        return json.dumps(why)

    r = respond(generate, DET, OPEN, HITS, classes(DET, Pneumothorax=0.3))
    assert "Pneumothorax" not in heard[0].jawaban and "Pneumothorax" in r.text
    assert "Sudut tumpul." in r.text and (r.verdict, r.warn) == ("found", False)


class Truth:
    def __init__(self, there):
        self.there = there

    def present(self, readers):
        return self.there

    def absent(self):
        return set(FINDINGS) - self.there


def invented(seed, n=3000):
    """The classifier sees every finding a little, the boxes see nothing."""
    from cxr.classifier.second_opinion import Pictures

    rng = np.random.default_rng(seed)
    ids = [f"{seed}-{k}" for k in range(n)]
    sick = {f: rng.random(n) < 0.1 for f in FINDINGS}
    truth = {i: Truth({f for f in FINDINGS if sick[f][k]}) for k, i in enumerate(ids)}
    logits = {f: 3 * sick[f] + rng.normal(size=n) + 5 for f in FINDINGS}
    return Pictures(ids, {f: np.zeros(n) for f in FINDINGS}, [logits], truth)


def test_a_release_keeps_its_promise_on_new_pictures(tmp_path):
    pytest.importorskip("torch")
    from cxr import releases
    from cxr.classifier.release import checked, measured, store

    old = invented(0)
    release = measured(old, np.arange(len(old.ids)) % 2, 0.19)
    result = checked(invented(1), release, 0.19)
    assert 0.007 < result["false"] / result["absent"] < 0.013  # 1% was asked for
    assert result["noticed"] / result["missed"] > 0.5
    assert all(abs(said - there) < 0.05 for said, there, n in result["calibration"] if n > 300)
    right, hints = (sum(v) for v in zip(*release["tested"].values(), strict=True))
    now = result["noticed"] / (result["noticed"] + result["false"])
    assert abs(right / hints - now) < 0.05

    heads = tmp_path / "trained.safetensors"
    heads.write_bytes(b"heads")
    first, second = (store(tmp_path, "rad-dino", heads, release) for _ in range(2))
    assert first["version"] != second["version"]
    assert releases.current(tmp_path)["version"] == second["version"]
    assert (tmp_path / second["heads"]).read_bytes() == b"heads"


def test_a_classifier_that_is_wrong_way_round_is_refused():
    pytest.importorskip("torch")
    from cxr.classifier.release import measured

    old = invented(0, 400)
    old.others[0]["ILD"] *= -1
    with pytest.raises(SystemExit, match="ILD"):
        measured(old, np.arange(400) % 2, 0.19)


def test_one_picture_goes_the_same_way_as_in_training(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    from PIL import Image

    from cxr.classifier import encoders, infer, trained

    class Tiny(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.weight = torch.nn.Parameter(torch.ones(1))

    def tiny(data, device="cuda"):
        model = encoders._ready(Tiny(), device)

        def run(x):
            x = encoders._coloured(model, x) * model.weight
            return x.mean((2, 3)), x

        return encoders.Encoder(
            model, run, lambda p: encoders.grey(encoders.padded(p, 32), 0.5, 1), 1
        )

    monkeypatch.setitem(encoders.ENCODERS, "tiny", tiny)
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    heads = [(trained.Head(3, True).eval(), torch.zeros(2, 3), torch.ones(2, 3)) for _ in range(2)]
    for head, _, _ in heads:
        torch.nn.init.normal_(head.what)
    (tmp_path / "classifier").mkdir()
    trained.store(heads, tmp_path / "classifier/heads.safetensors")
    release = {"encoder": "tiny", "heads": "heads.safetensors",
               "lines": {f: (1.0, 0.0) for f in FINDINGS}}  # fmt: skip
    loaded = infer.load_release(tmp_path, release)
    pixels = np.random.default_rng(0).integers(0, 255, (60, 40), np.uint8)
    x = encoders.features(loaded.encoder, loaded.encoder.prepare(Image.fromarray(pixels))[None])
    votes = [head(trained.scaled(x, mean, sd)) for head, mean, sd in heads]
    expected = torch.sigmoid(sum(votes) / 2)[0].tolist()
    got = infer.scores(loaded, pixels, release)
    assert list(got.values()) == pytest.approx(expected, abs=1e-5)
    loaded.to_processor()
    assert infer.scores(loaded, pixels, release) == pytest.approx(got)
