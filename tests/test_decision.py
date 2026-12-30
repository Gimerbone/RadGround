import itertools
import json

import pytest

from cxr.checker import FLAG_REVIEW, respond
from cxr.contracts import build_detector_output
from cxr.decision import ANY, HitRate, decide

RIGHT, LEFT, HEART = (50, 700, 300, 900), (700, 100, 950, 300), (300, 500, 750, 800)
DET = build_detector_output(
    "x",
    1000,
    1000,
    [("Pleural effusion", 0.9, RIGHT), ("Cardiomegaly", 0.8, HEART), ("Nodule/Mass", 0.5, LEFT)],
)
EMPTY = build_detector_output("x", 1000, 1000, [])
HITS = {"Pleural effusion": (30, 50), "Pneumothorax": (0, 5), "Atelectasis": (1, 6), ANY: (9, 10)}


def said(question, detector=DET, hits=HITS):
    d = decide(question, detector, hits)
    return d and (d.answer.status, d.answer.jawaban, d.answer.temuan_id)


def test_a_box_means_yes():
    expected = ("ada", "Tampak Pleural effusion (sisi kanan, zona bawah).", ["F1"])
    for question in ("Apakah ada efusi pleura?", "Di mana letak efusi pleura?"):
        assert said(question) == expected
    assert decide("Apakah ada efusi pleura?", DET, HITS).hit_rates == []


def test_no_box_means_no_with_what_that_is_worth():
    d = decide("Apakah ada efusi pleura?", EMPTY, HITS)
    assert (d.answer.status, d.answer.jawaban) == (
        "tidak_ada",
        "AI tidak menemukan Pleural effusion.",
    )
    assert d.hit_rates == [HitRate(label="Pleural effusion", found=30, images=50)]


@pytest.mark.parametrize("question", ["Apakah ada pneumotoraks?", "Apakah ada atelektasis?",
                                      "Apakah ada fibrosis paru?"])  # fmt: skip
def test_no_box_says_nothing_about_what_is_hardly_ever_found(question):
    status, text, _ = said(question)
    assert status == "tidak_yakin" and text.startswith("AI ini belum bisa menilai")


def test_several_findings_in_one_question():
    status, text, ids = said("Apakah ada efusi pleura atau pneumotoraks?")
    assert (
        status == "ada" and ids == ["F1"] and "belum bisa menilai ada tidaknya Pneumothorax" in text
    )
    status, text, _ = said("Apakah ada efusi pleura atau pneumotoraks?", EMPTY)
    assert status == "tidak_yakin" and "tidak menemukan Pleural effusion." in text


def test_a_side_in_the_question():
    assert said("Apakah ada efusi pleura di kanan?")[0] == "ada"
    status, text, ids = said("Apakah ada efusi pleura di kiri?")
    assert status == "tidak_ada" and ids == []
    assert "tidak menemukan Pleural effusion di sisi kiri" in text
    assert "Di luar sisi kiri tampak Pleural effusion (sisi kanan, zona bawah)" in text
    assert said("Efusi pleura di kanan atau kiri?")[0] == "ada"
    # The heart lies over the middle, which belongs to both sides.
    assert said("Apa kelainan di sisi kiri?")[2] == ["F2", "F3"]


def test_open_questions():
    status, text, ids = said("Kelainan apa yang tampak pada foto ini?")
    assert status == "ada" and ids == ["F1", "F2", "F3"] and text.startswith("Tampak 3 temuan: ")
    status, text, _ = said("Apakah foto ini normal?", EMPTY)
    assert status == "tidak_ada" and "14 jenis temuan" in text
    assert said("Apakah foto ini normal?", EMPTY, {})[0] == "tidak_yakin"


def test_two_boxes_of_one_finding():
    twice = [("Nodule/Mass", 0.9, LEFT), ("Nodule/Mass", 0.8, RIGHT)]
    text = said("Di mana nodul?", build_detector_output("x", 1000, 1000, twice))[1]
    assert text == "Tampak 2 Nodule/Mass (sisi kiri, zona atas; sisi kanan, zona bawah)."


def test_other_questions_are_not_for_the_boxes():
    for question in (
        "Apakah ada patah tulang rusuk?",
        "Berapa umur pasien?",
        "Alat apa yang terlihat?",
    ):
        assert said(question) is None


def ask(question, reason, detector=DET, status="ada"):
    asked = []

    def generate(n, decided):
        asked.append(decided)
        return json.dumps({"status": status, "jawaban": "x", "alasan": reason, "temuan_id": []})

    return respond(generate, detector, question, HITS), asked


@pytest.mark.parametrize(
    ("question", "detector", "reason", "problem"),
    [
        ("Apakah ada efusi pleura?", DET, "Sudut kanan bawah tumpul.", None),
        ("Apakah ada efusi pleura?", DET, "Sudut kostofrenikus tidak terlihat jelas.", None),
        ("Apakah ada efusi pleura?", DET, "Tidak tampak efusi pleura.", "explanation_disagrees"),
        ("Apakah ada efusi pleura?", DET, "Paru tampak normal.", "explanation_disagrees"),
        ("Apakah ada efusi pleura?", DET, "Bentuknya tidak normal.", None),
        ("Apakah ada efusi pleura?", DET, "Tampak juga pneumotoraks.", "finding_mismatch"),
        ("Apakah ada efusi pleura?", DET, "Tampak juga kardiomegali.", None),
        ("Apakah ada efusi pleura?", DET, "Terlihat di kiri.", "side_mismatch"),
        ("Apakah ada efusi pleura?", DET, "Terlihat di zona atas.", "zone_mismatch"),
        ("Apakah ada efusi pleura?", EMPTY, "Kedua sudut tajam.", None),
        ("Apakah ada efusi pleura?", EMPTY, "Tidak tampak efusi pleura.", None),
        ("Apakah ada efusi pleura?", EMPTY, "Tampak efusi pleura.", "explanation_disagrees"),
        ("Apa kelainannya, temuan apa?", EMPTY, "Tampak nodul.", "explanation_disagrees"),
        ("Apa kelainannya, temuan apa?", DET, "Jantung tampak normal.", None),
    ],
)
def test_a_reason_against_the_boxes_is_flagged(question, detector, reason, problem):
    r, _ = ask(question, reason, detector)
    assert (r.flag_reason, r.flag) == (problem, FLAG_REVIEW if problem else None)
    assert r.decided_by == "boxes" and r.answer.alasan == reason


def test_medgemma_is_not_asked_when_the_boxes_cannot_judge():
    r, asked = ask("Apakah ada pneumotoraks?", "Paru mengembang baik.")
    assert (r.answer.status, r.answer.alasan, r.flag_reason) == ("tidak_yakin", "", "cannot_judge")
    assert asked == [] and r.hit_rates == [HitRate(label="Pneumothorax", found=0, images=5)]


def test_an_answer_by_medgemma_alone_always_carries_a_flag():
    for status, detector in itertools.product(("ada", "tidak_ada"), (EMPTY, DET)):
        r, asked = ask("Apakah ada patah tulang rusuk?", "", detector, status)
        assert r.decided_by == "model" and asked == [None] and r.boxes == []
        assert (r.flag, r.flag_reason) == (FLAG_REVIEW, "not_checked")


def test_the_answer_of_the_boxes_stands_without_a_reason():
    r = respond(lambda n, decided: "rusak", DET, "Apakah ada efusi pleura?", HITS)
    assert (r.state, r.answer.status, r.answer.alasan, r.flag) == ("ok", "ada", "", None)
