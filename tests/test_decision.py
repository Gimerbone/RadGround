import json

import pytest

from cxr.checker import claimed_findings, denied_findings, respond
from cxr.contracts import build_detector_output
from cxr.decision import ANY, decide

RIGHT, LEFT, HEART = (50, 700, 300, 900), (700, 100, 950, 300), (300, 500, 750, 800)
DET = build_detector_output(
    "x",
    1000,
    1000,
    [("Pleural effusion", 0.9, RIGHT), ("Cardiomegaly", 0.8, HEART), ("Nodule/Mass", 0.5, LEFT)],
)
EMPTY = build_detector_output("x", 1000, 1000, [])
HITS = {"Pleural effusion": (30, 50), "Cardiomegaly": (9, 10), "Pneumothorax": (0, 5),
        "Atelectasis": (1, 6), ANY: (9, 10)}  # fmt: skip


def said(question, detector=DET, hits=HITS):
    d = decide(question, detector, hits)
    return d and (d.answer.status, d.answer.jawaban, d.answer.temuan_id)


def test_a_box_means_yes():
    expected = ("ada", "Tampak Pleural effusion (sisi kanan, zona bawah).", ["F1"])
    for question in ("Apakah ada efusi pleura?", "Di mana letak efusi pleura?"):
        assert said(question) == expected
    d = decide("Apakah ada efusi pleura?", DET, HITS)
    assert (d.verdict, d.note) == ("found", "")


def test_no_box_means_no_with_what_that_is_worth():
    d = decide("Apakah ada efusi pleura?", EMPTY, HITS)
    assert (d.answer.status, d.answer.jawaban) == (
        "tidak_ada",
        "AI tidak menemukan Pleural effusion.",
    )
    assert d.verdict == "not_found" and d.note == (
        "Saat diuji, AI melewatkan Pleural effusion pada sekitar 40 dari 100 foto yang memilikinya."
    )


def test_shares_are_never_rounded_to_all_or_none():
    asked = "Apakah ada efusi pleura atau pneumotoraks?"
    note = decide(asked, EMPTY, {"Pleural effusion": (999, 1000), "Pneumothorax": (0, 47)}).note
    assert "Pleural effusion pada sekitar 1 dari 100 foto dan Pneumothorax pada semua foto" in note
    note = decide("Apakah ada pneumotoraks?", EMPTY, {"Pneumothorax": (1, 1000)}).note
    assert "sekitar 99 dari 100 foto" in note and note.endswith("Mohon dikonfirmasi pada foto.")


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
    assert (status, text) == ("tidak_ada", "AI tidak menemukan kelainan pada foto ini.")
    note = decide("Apakah foto ini normal?", EMPTY, HITS).note
    assert "14 jenis kelainan" in note and "melewatkan sekitar 10 dari 100 foto" in note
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


EFFUSION, OPEN = "Apakah ada efusi pleura?", "Kelainan apa yang tampak pada foto ini?"


@pytest.mark.parametrize(
    ("question", "detector", "reason", "kept"),
    [
        (EFFUSION, DET, "Sudut kanan bawah tumpul.", True),
        (EFFUSION, DET, "Sudut kostofrenikus tidak terlihat jelas.", True),
        (EFFUSION, DET, "Tampak juga kardiomegali.", True),
        (EFFUSION, DET, "Bentuknya tidak normal.", True),
        # Against the boxes, or beyond them.
        (EFFUSION, DET, "Tidak tampak efusi pleura.", False),
        (EFFUSION, DET, "Paru tampak normal.", False),
        (EFFUSION, DET, "Tampak juga pneumotoraks.", False),
        (EFFUSION, DET, "Terlihat di kiri.", False),
        (EFFUSION, DET, "Terlihat di zona atas.", False),
        (EFFUSION, DET, "Tampak efusi pleura kiri.", False),
        (EFFUSION, DET, "Ini khas untuk gagal jantung.", False),
        # Nothing was found: no sign of the opposite, and no "no" that the boxes cannot give.
        (EFFUSION, EMPTY, "Kedua sudut tajam.", True),
        (EFFUSION, EMPTY, "Tidak tampak efusi pleura.", True),
        (EFFUSION, EMPTY, "Tidak tampak pneumotoraks.", False),
        (EFFUSION, EMPTY, "Tampak efusi pleura.", False),
        (EFFUSION, EMPTY, "Sudut kanan bawah tumpul.", False),
        (OPEN, EMPTY, "Tampak nodul.", False),
        (OPEN, EMPTY, "Tidak ada tanda-tanda kelainan yang terlihat.", False),
    ],
)
def test_only_sentences_that_fit_the_verdict_are_kept(question, detector, reason, kept):
    r, _ = ask(question, reason, detector)
    d = decide(question, detector, HITS)
    assert (r.verdict, r.warn, r.boxes) == (d.verdict, False, d.boxes)
    assert r.text == " ".join([d.says[0], *([reason] if kept else []), *d.says[1:]])


def test_the_owners_example_becomes_one_text():
    reason = (
        "Foto rontgen dada frontal ini menunjukkan tulang dada, tulang belakang, dan tulang "
        "selangka yang jelas. Tidak ada tanda-tanda kelainan seperti pneumothoraks, pneumonitis, "
        "atau lesi parenkim yang terlihat."
    )
    r, _ = ask(OPEN, reason, EMPTY)
    assert r.text == (
        "AI tidak menemukan kelainan pada foto ini. Foto rontgen dada frontal ini menunjukkan "
        "tulang dada, tulang belakang, dan tulang selangka yang jelas."
    )
    assert r.note == (
        "AI hanya mengenal 14 jenis kelainan, dan saat diuji melewatkan sekitar 10 dari 100 foto "
        "yang ada kelainannya."
    )


def test_medgemma_is_not_asked_when_the_boxes_cannot_judge():
    r, asked = ask("Apakah ada pneumotoraks?", "Paru mengembang baik.")
    assert (r.verdict, r.warn, asked) == ("cannot_judge", True, [])
    assert r.text == "AI ini belum bisa menilai ada tidaknya Pneumothorax."
    assert "melewatkan Pneumothorax pada semua foto yang memilikinya. Mohon dikonfirmasi" in r.note


def test_the_verdict_stands_without_a_reason():
    r = respond(lambda n, decided: "rusak", DET, EFFUSION, HITS)
    assert (r.verdict, r.text) == ("found", "Tampak Pleural effusion (sisi kanan, zona bawah).")


def test_no_model_is_ever_named():
    for question in (EFFUSION, OPEN, "Apakah ada pneumotoraks?", "Organ apa ini?"):
        for detector in (DET, EMPTY):
            r, _ = ask(question, "Sudut tajam.", detector)
            shown = f"{r.text} {r.note}".lower()
            assert not any(w in shown for w in ("medgemma", "kotak", "penanda", "klasifikasi"))


@pytest.mark.parametrize(
    ("text", "claimed", "denied"),
    [
        (
            "Tidak ada kelainan seperti efusi pleura, nodul, atau konsolidasi yang terlihat.",
            set(),
            {"Pleural effusion", "Nodule/Mass", "Consolidation"},
        ),
        ("Tidak tampak efusi pleura, tampak nodul.", {"Nodule/Mass"}, {"Pleural effusion"}),
        ("Tidak ada nodul, konsolidasi di kiri.", {"Consolidation"}, {"Nodule/Mass"}),
        ("Tidak ada nodul tetapi konsolidasi.", {"Consolidation"}, {"Nodule/Mass"}),
        ("Tampak nodul, bukan konsolidasi.", {"Nodule/Mass"}, {"Consolidation"}),
    ],
)
def test_a_no_counts_for_the_whole_list(text, claimed, denied):
    assert (claimed_findings(text), denied_findings(text)) == (claimed, denied)
