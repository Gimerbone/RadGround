"""MedGemma's part, with a tiny model of the same kind that has random weights."""

import socket

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("bitsandbytes")

import peft  # noqa: E402
from tokenizers import Tokenizer, decoders, models, pre_tokenizers  # noqa: E402
from transformers import (  # noqa: E402
    Gemma3Config,
    Gemma3ForConditionalGeneration,
    Gemma3ImageProcessor,
    Gemma3Processor,
    PreTrainedTokenizerFast,
)

from cxr import releases  # noqa: E402
from cxr.api import answerer as adapter  # noqa: E402
from cxr.api.detector import Detector  # noqa: E402
from cxr.contracts import (  # noqa: E402
    VlmAnswer,
    build_detector_output,
    dump_vlm_answer,
    parse_vlm_answer,
)
from cxr.decision import decide  # noqa: E402
from cxr.vlm import infer  # noqa: E402
from cxr.vlm.prompt import BEGINNING, EXPLAIN, SYSTEM, beginning, user_text  # noqa: E402
from cxr.vlm.release import store_adapter, store_model  # noqa: E402
from test_api import client, dicom, post  # noqa: E402

SPECIAL = ["<pad>", "<eos>", "<bos>", "<start_of_image>", "<end_of_image>", "<image_soft_token>"]
TEMPLATE = (
    "{{ bos_token }}{% for m in messages %}{% for c in m['content'] %}"
    "{% if c['type'] == 'image' %}<start_of_image>{% else %}{{ c['text'] }}{% endif %}"
    "{% endfor %}{% endfor %}"
)


@pytest.fixture(scope="module")
def tiny(tmp_path_factory):
    letters = sorted(pre_tokenizers.ByteLevel.alphabet())
    words = Tokenizer(models.BPE({c: i for i, c in enumerate(SPECIAL + letters)}, []))
    words.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    words.decoder = decoders.ByteLevel()
    names = {"boi_token": SPECIAL[3], "eoi_token": SPECIAL[4], "image_token": SPECIAL[5]}
    tokenizer = PreTrainedTokenizerFast(
        tokenizer_object=words,
        pad_token="<pad>",
        eos_token="<eos>",
        bos_token="<bos>",
        extra_special_tokens=names,
    )
    pictures = Gemma3ImageProcessor(size={"height": 56, "width": 56}, image_seq_length=4)
    processor = Gemma3Processor(pictures, tokenizer, chat_template=TEMPLATE, image_seq_length=4)
    text = dict(
        vocab_size=len(tokenizer), hidden_size=32, intermediate_size=64, num_hidden_layers=2,
        num_attention_heads=2, num_key_value_heads=1, head_dim=16, sliding_window=4096,
        pad_token_id=0, eos_token_id=1, bos_token_id=2,
    )  # fmt: skip
    vision = dict(
        hidden_size=32, intermediate_size=64, num_hidden_layers=1, num_attention_heads=2,
        image_size=56, patch_size=14, vision_use_head=False,
    )  # fmt: skip
    torch.manual_seed(0)
    model = Gemma3ForConditionalGeneration(
        Gemma3Config(
            text_config=text,
            vision_config=vision,
            mm_tokens_per_image=4,
            boi_token_index=3,
            eoi_token_index=4,
            image_token_index=5,
        )  # fmt: skip
    )
    folder = tmp_path_factory.mktemp("published")
    model.save_pretrained(folder / "model")
    processor.save_pretrained(folder / "model")
    lora = peft.LoraConfig(r=2, target_modules=["q_proj", "v_proj"], init_lora_weights=False)
    peft.get_peft_model(model, lora).save_pretrained(folder / "lora")
    return folder


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(infer, "MAX_NEW_TOKENS", 12)
    monkeypatch.setattr(adapter, "graphics_card", lambda: "cpu")
    monkeypatch.setattr(socket.socket, "sendto", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def found(study=None):
    size = (study.width, study.height, study.midline_px) if study else (300, 200, 150.0)
    box = ("Cardiomegaly", 0.9, (100, 80, 200, 160))
    return build_detector_output("x", size[0], size[1], [box], size[2])


PIXELS = np.tile(np.linspace(0, 255, 300).astype(np.uint8), (200, 1))


def refuse(*_, **__):
    raise AssertionError("tried to reach the internet")


def test_stored_once_then_used_from_disk_only(tiny, tmp_path):
    release = store_model(tmp_path, tiny / "model", "medgemma-untrained", False, "cpu")
    vlm = infer.load(tmp_path / release["model"], device="cpu")
    assert vlm.model.is_loaded_in_4bit
    first = infer.answer(vlm, PIXELS, "Apakah ada kardiomegali?", found())
    assert first.startswith(BEGINNING) and len(first) > len(BEGINNING)
    assert first == infer.answer(vlm, PIXELS, "Apakah ada kardiomegali?", found())
    assert first != infer.answer(vlm, PIXELS, "Apakah ada kardiomegali?", found(), attempt=1)


def test_with_a_decision_only_the_reason_is_written(tiny, tmp_path):
    release = store_model(tmp_path, tiny / "model", "medgemma-untrained", False, "cpu")
    vlm = infer.load(tmp_path / release["model"], device="cpu")
    decided = decide("Apakah ada kardiomegali?", found(), {}).answer
    start = beginning(decided)
    assert start.endswith('"alasan": "') and "Tampak Cardiomegaly" in start
    assert parse_vlm_answer(start + dump_vlm_answer(decided)[len(start) :]) == decided
    assert infer.answer(vlm, PIXELS, "Apakah ada kardiomegali?", found(), 0, decided).startswith(
        start
    )
    assert EXPLAIN in user_text("?", found(), True) and EXPLAIN not in user_text("?", found())


def test_a_trained_version_replaces_it_and_back(tiny, tmp_path):
    data, folder = tmp_path, tmp_path / "vlm"
    with pytest.raises(SystemExit):
        store_adapter(folder, tiny / "lora", "ft-r1")  # nothing to put it on
    plain = store_model(folder, tiny / "model", "medgemma-untrained", False, "cpu")
    trained = store_adapter(folder, tiny / "lora", "ft-r1")
    assert trained["model"] == plain["model"]

    c = client(data, detector=Detector("boxes", found))
    texts = []
    for version in (trained, plain):
        assert releases.use(data, version["version"]) == "vlm"
        used = adapter.load_answerer(folder)
        texts.append(used.generate(study(), found(), "Apakah ada kardiomegali?", 0))
        c = client(data, detector=Detector("boxes", found))
        assert c.get("/health").json()["models"]["vlm"] == version["version"]
    assert texts[0] != texts[1]  # the training is really on
    with pytest.raises(SystemExit):
        releases.use(data, "nothing")
    with pytest.raises(ValueError):
        releases.publish(folder, {**plain, "trained": True})
    # Without a decision of the boxes the model answers in its own words, here nonsense.
    got = post(c, "/analyze", dicom(), question="Berapa umur pasien?").json()["checked"]
    assert got["answer"] is None and got["decided_by"] == "model"
    # What the boxes decided stands without a reason. Nonsense is never one.
    got = post(c, "/analyze", dicom(), question="Apakah ada kardiomegali?").json()["checked"]
    assert (got["answer"]["status"], got["answer"]["alasan"]) == ("ada", "")


def study():
    from cxr.api.study import read_study

    return read_study(dicom())


def test_a_full_graphics_card_is_said_plainly(tiny, tmp_path, monkeypatch):
    store_model(tmp_path / "vlm", tiny / "model", "medgemma-untrained", False, "cpu")

    def full():
        raise adapter.NoRoom

    monkeypatch.setattr(adapter, "graphics_card", full)
    asked_to_leave = []
    boxes = Detector("boxes", found, make_room=lambda: asked_to_leave.append(1))
    r = post(client(tmp_path, detector=boxes), "/analyze", dicom(), question="Normal?")
    assert (r.status_code, r.json()["code"]) == (503, "no_room") and asked_to_leave == [1]


def test_the_boxes_only_leave_the_card_when_the_answer_needs_the_room(tmp_path):
    asked_to_leave, full = [], []
    boxes = Detector("boxes", found, make_room=lambda: asked_to_leave.append(1))

    def generate(*_):
        if full and not asked_to_leave:
            raise adapter.NoRoom
        return dump_vlm_answer(VlmAnswer(status="ada", jawaban="Ya.", alasan="", temuan_id=[]))

    c = client(tmp_path, detector=boxes, answerer=adapter.Answerer("words", generate))
    for others, left in (([], []), ([1], [1]), ([1], [1])):
        full[:] = others
        r = post(c, "/analyze", dicom(), question="Normal?")
        assert r.status_code == 200 and r.json()["checked"]["answer"]["status"] == "ada"
        assert asked_to_leave == left


def test_every_answer_in_training_begins_like_this():
    answer = VlmAnswer(status="ada", jawaban="Ya.", alasan="", temuan_id=["F1"])
    assert dump_vlm_answer(answer).startswith(BEGINNING)
    assert all(f'"{key}"' in SYSTEM for key in VlmAnswer.model_fields)


def test_scores_of_yes_no_answers():
    from cxr.checker import CheckedAnswer
    from cxr.data.vqa_build import VqaRow
    from cxr.vlm.evaluate import draw, score

    def row(n, stratum):
        status = "ada" if stratum == "present" else "tidak_ada"
        target = VlmAnswer(status=status, jawaban="x", alasan="", temuan_id=[])
        return VqaRow(f"{n}", f"image{n}", "id", "Is_there", "ILD", "?", target, stratum)

    def said(status, flag=None):
        answer = status and VlmAnswer(status=status, jawaban="x", alasan="", temuan_id=[])
        state = "ok" if status else "error"
        return CheckedAnswer(
            state=state, answer=answer, boxes=[], flag=flag, flag_reason=None, dropped_ids=[]
        )

    kinds = ["present"] * 40 + ["absent_abnormal"] * 20 + ["normal"] * 20
    rows = [row(n, s) for n, s in enumerate(kinds)]
    chosen = draw(rows, 8)
    assert [r.stratum for r in chosen] == ["present"] * 4 + ["absent_abnormal"] * 2 + ["normal"] * 2
    # All four "yes" are right, one invalid and one flagged wrong "yes" among the "no".
    answers = [said("ada")] * 4 + [said("ada", "perlu ditinjau"), said("tidak_ada")]
    result = score(chosen, [*answers, said(None), said("tidak_ada")])
    assert result["sensitivity"] == 1 and result["specificity"] == 0.5
    assert result["balanced_accuracy"] == 0.75 and result["valid_rate"] == 7 / 8
    assert result["right_when_flagged"] == 0 and result["right_without_flag"] == 6 / 7


def test_an_answer_ends_where_it_is_complete():
    one = '{"status": "ada", "jawaban": "Ya, } dan ]}.", "alasan": "", "temuan_id": ["F1"]}'
    assert infer.up_to_its_end(one + "\n```json\n" + one) == one
    assert infer.up_to_its_end(one[:-1]) is None
    assert infer.up_to_its_end("") is None
    letters = torch.tensor([[ord(c) for c in one]])
    stop = infer.WhenComplete(
        lambda ids: "".join(map(chr, ids.tolist())),
        lambda text: infer.up_to_its_end(text) is not None,
    )
    first = next(n for n in range(1, len(one) + 1) if stop(letters[:, :n], None).all())
    assert first == len(one)  # not at a bracket inside a sentence
