"""Questions about boxes that the doctor points to."""

import pytest

from cxr.checker import ABOUT_BOX, ADVICE, UNCONFIRMED, respond
from cxr.contracts import build_detector_output
from cxr.pointing import Pointed, asks_if_right, placed
from cxr.vlm.prompt import free_messages, free_text

HITS = {"Pleural effusion": (30, 50), "Cardiomegaly": (9, 10), "Pneumothorax": (0, 5)}
EFFUSION, HEART = (100, 700, 300, 900), (350, 500, 650, 800)
DET = build_detector_output(
    "x", 1000, 1000, [("Pleural effusion", 0.62, EFFUSION), ("Cardiomegaly", 0.9, HEART)]
)


def box(number=2, label="Pleural effusion", where=EFFUSION):
    return Pointed(number=number, label=label, box_xyxy_px=where)


def ask(question, text, *pointed):
    about = placed(pointed, DET)

    def generate(n, decided):
        assert decided is None  # the boxes are known, so MedGemma answers freely
        return text

    return respond(generate, DET, question, HITS, about=about)


def test_the_answer_begins_with_what_the_box_is_and_what_it_is_worth():
    r = ask("Jelaskan temuan ini.", "Sudut kostofrenikus kanan tampak tumpul.", box())
    assert r.text == (
        "Kotak 2: Pleural effusion (sisi kanan, zona bawah). "
        "Sudut kostofrenikus kanan tampak tumpul."
    )
    assert r.note == (
        f"Saat diuji, kotak seperti ini tepat pada sekitar 62 dari 100 kasus. {ABOUT_BOX}"
    )
    assert (r.verdict, r.warn, [f.id for f in r.boxes]) == ("general", False, ["F2"])


@pytest.mark.parametrize(
    ("question", "text", "kept"),
    [
        ("Jelaskan temuan ini.", "Tidak tampak kelainan di area ini.", False),
        ("Jelaskan temuan ini.", "Tidak tampak efusi pleura.", False),
        ("Jelaskan temuan ini.", "Terlihat di sisi kiri.", False),
        ("Jelaskan temuan ini.", "Terlihat di zona atas.", False),
        ("Jelaskan temuan ini.", "Tampak konsolidasi.", False),
        ("Jelaskan temuan ini.", "Jantung juga tampak kardiomegali.", False),
        ("Apa penyebabnya?", "Kardiomegali dapat disebabkan oleh tekanan darah tinggi.", False),
        ("Apa hubungannya dengan kardiomegali?", "Kardiomegali dapat menyebabkan efusi.", True),
        ("Jelaskan temuan ini.", "Temuan ini adalah efusi pleura pada sisi kanan.", False),
        (
            "Jelaskan temuan ini.",
            "Pada foto rontgen dada frontal ini terlihat adanya efusi pleura di zona bawah.",
            False,
        ),
        ("Jelaskan temuan ini.", "Efusi pleura adalah penumpukan cairan.", True),
        ("Jelaskan temuan ini.", "Pleural effusion adalah cairan pleura.", True),
        ("Jelaskan temuan ini.", "Cairan lebih banyak dari ukuran normal.", True),
        ("Apa penyebabnya?", "Beberapa kemungkinan penyebabnya meliputi:", False),
        ("Jelaskan temuan ini.", "Cairan tampak sebagai area putih yang lebih gelap.", False),
        ("Apa penyebabnya?", "Efusi dapat disebabkan oleh konsolidasi atau gagal jantung.", True),
        ("Apa penyebabnya?", "Pada area ini tampak pneumotoraks.", False),
    ],
)
def test_only_sentences_that_fit_the_box_are_kept(question, text, kept):
    r = ask(question, text, box())
    assert (text in r.text) == kept and r.text.startswith("Kotak 2: Pleural effusion")


def test_without_a_usable_sentence_the_box_is_still_explained():
    r = ask("Jelaskan temuan ini.", "", box())
    assert r.text == "Kotak 2: Pleural effusion (sisi kanan, zona bawah)."
    assert "62 dari 100" in r.note and ABOUT_BOX not in r.note


def test_a_box_of_the_doctor_has_no_score_and_counts_like_the_others():
    r = ask("Apa ini?", "Tampak nodul kecil.", box(5, "Nodule/Mass", (700, 100, 760, 160)))
    assert r.text.startswith("Kotak 5 (ditandai dokter): Nodule/Mass (sisi kiri, zona atas).")
    assert "Tampak nodul kecil." in r.text and r.note == ABOUT_BOX
    # Far away from the AI's own box of this finding it is the doctor's as well.
    assert "ditandai dokter" in ask("Apa ini?", "", box(3, where=(700, 700, 900, 900))).text
    # Moved a little it is still the AI's.
    assert "ditandai dokter" not in ask("Apa ini?", "", box(where=(110, 710, 300, 900))).text


@pytest.mark.parametrize(
    ("question", "says"),
    [
        ("Apakah ini kardiomegali?", "AI menandai Cardiomegaly di tempat lain, bukan di area ini."),
        ("Apakah ini konsolidasi?", "AI ini belum bisa menilai ada tidaknya Consolidation."),
    ],
)
def test_another_finding_asked_about_the_box(question, says):
    assert says in ask(question, "", box()).text


def test_a_finding_that_is_not_there_or_in_the_same_place():
    hits = {**HITS, "Nodule/Mass": (5, 10)}
    r = respond(lambda *_: "", DET, "Apakah ini nodul?", hits, about=placed([box()], DET))
    assert "AI tidak menemukan Nodule/Mass pada foto ini." in r.text
    assert "melewatkan Nodule/Mass pada sekitar 50 dari 100 foto" in r.note
    near = box(4, "Nodule/Mass", (400, 550, 500, 650))
    assert "AI juga menandai Cardiomegaly di area ini." in ask("Ini kardiomegali?", "", near).text


def test_several_boxes_and_advice():
    r = ask("Apakah ini berbahaya?", "", box(1), box(2, "Cardiomegaly", HEART))
    assert "Kotak 1: Pleural effusion" in r.text and "Kotak 2: Cardiomegaly" in r.text
    assert "62 dari 100 kasus untuk kotak 1 dan sekitar 90 dari 100 kasus untuk kotak 2" in r.note
    assert r.note.endswith(ADVICE) and r.warn


def test_wrong_boxes_are_refused():
    for bad in ([box(1), box(1)], [box(where=(0, 0, 1001, 5))], [box(where=(5, 5, 5, 9))]):
        with pytest.raises(ValueError):
            placed(bad, DET)


def test_an_answer_does_not_say_what_the_app_is_made_of():
    r = ask("Jelaskan temuan ini.", "Menurut detektor sudut kanan tampak tumpul.", box())
    assert "Menurut AI sudut kanan tampak tumpul." in r.text


def test_medgemma_hears_only_of_the_boxes_in_question():
    about = placed([box()], DET)
    assert "Cardiomegaly" not in free_text("Apa ini?", DET, about)
    assert "Cardiomegaly" in free_text("Apa hubungannya dengan kardiomegali?", DET, about)
    assert "Cardiomegaly" in free_text("Apa ini?", DET)


def test_medgemma_hears_what_is_pointed_to():
    text = free_text("Apa ini?", DET, placed([box()], DET))
    assert "Dokter menunjuk Pleural effusion (sisi kanan, zona bawah) pada foto." in text
    assert "menunjuk" not in free_text("Apa ini?", DET)
    content = free_messages("whole", "Apa ini?", DET, placed([box()], DET))[1]["content"]
    assert content == [{"type": "image", "image": "whole"}, {"type": "text", "text": text}]


@pytest.mark.parametrize(
    ("question", "asks"),
    [
        ("Apakah ini benar nodul?", True),
        ("Benarkah ini nodul?", True),
        ("Apakah kotak 2 kardiomegali?", True),
        ("Apakah ini memang sebuah nodul?", True),
        ("Apakah ada efusi pleura di area ini?", True),
        ("Apakah AI yakin?", True),
        ("Is this really a nodule?", True),
        ("Jelaskan temuan ini.", False),
        ("Apa penyebab pasti efusi ini?", False),
        ("Apakah ini bisa disebabkan oleh infeksi?", False),
        ("Apa beda kotak 2 dengan nodul?", False),
    ],
)
def test_questions_that_ask_whether_a_box_is_right(question, asks):
    assert asks_if_right(question) == asks


def test_medgemma_does_not_confirm_a_box():
    r = ask("Apakah ini benar efusi pleura?", "Ya, ini benar efusi pleura.", box())
    assert r.text == "Kotak 2: Pleural effusion (sisi kanan, zona bawah)."
    assert "62 dari 100" in r.note and r.note.endswith(UNCONFIRMED) and r.warn
    advice = ask("Apakah ini benar berbahaya?", "Ya.", box())
    assert advice.note.endswith(ADVICE)
