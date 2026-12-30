import json
from pathlib import Path

import pytest

from cxr.checker import ADVICE, GENERAL, IMPRESSION, respond
from cxr.contracts import (
    build_classification,
    build_detector_output,
    free_answer_ended,
    parse_free_answer,
)
from cxr.data.vqa_build import QUESTIONS
from cxr.decision import ANY, decide
from cxr.labels import FINDINGS
from cxr.question import REGIONS, read
from cxr.vlm.prompt import (
    FACTS,
    FREE,
    LOOK,
    LOOK_BEGINS,
    before_echo,
    echoes,
    free_beginning,
    free_messages,
    free_text,
)

RIGHT, LEFT, HEART = (50, 700, 300, 900), (700, 100, 950, 300), (300, 500, 750, 800)
DET = build_detector_output(
    "x",
    1000,
    1000,
    [("Pleural effusion", 0.9, RIGHT), ("Cardiomegaly", 0.8, HEART), ("Nodule/Mass", 0.5, LEFT)],
)
OUTSIDE_LUNG = build_detector_output(
    "x", 1000, 1000, [("Pleural effusion", 0.9, RIGHT), ("Cardiomegaly", 0.8, HEART)]
)
HITS = {
    "parenkim paru": (44, 100),
    "paru": (52, 100),
    "pleura": (4, 100),
    "Cardiomegaly": (92, 100),
    ANY: (9, 10),
}

# The owner's examples, 30 December 2026.
ORGAN = "Organ apa yang ada di bagian tengah dada?"
BLOOD = "Apakah kelainan kadar lemak dalam darah dapat diketahui dari foto ini?"
PARENCHYMA = "Apakah ada kelainan pada kedua parenchym?"


def test_every_question_of_the_dataset_is_for_the_boxes():
    names = {"id": "efusi pleura", "en": "pleural effusion"}
    for lang, kinds in QUESTIONS.items():
        for wording in (w for words in kinds.values() for w in words):
            assert read(wording.format(f=names[lang])).for_boxes, wording


@pytest.mark.parametrize(
    ("question", "findings", "regions", "side", "height"),
    [
        (PARENCHYMA, set(), ("parenkim paru",), None, None),
        ("Apakah parenkim paru kanan normal?", set(), ("parenkim paru",), "kanan", None),
        ("Apakah ada kelainan di paru kiri bagian atas?", set(), ("paru",), "kiri", "atas"),
        ("Is there any abnormality in the lungs?", set(), ("paru",), None, None),
        ("Bagaimana kondisi jantungnya?", {"Cardiomegaly"}, (), None, None),
        ("Apakah jantungnya membesar?", {"Cardiomegaly"}, (), None, None),
        ("Apakah ada efusi?", {"Pleural effusion"}, (), None, None),
        ("Kelainan pada pleura dan jantung?", {"Cardiomegaly"}, ("pleura",), None, None),
        ("Jelaskan foto ini", set(), (), None, None),
        ("Apakah foto ini normal?", set(), (), None, None),
    ],
)
def test_questions_for_the_boxes(question, findings, regions, side, height):
    q = read(question)
    assert q.for_boxes and (q.findings, q.regions) == (findings, regions)
    assert (q.side, q.height) == (side, height)


@pytest.mark.parametrize(
    ("question", "doubt"),
    [
        (ORGAN, None),
        (BLOOD, None),
        ("Di mana letak jantung?", None),
        ("Berapa umur pasien?", None),
        ("Apa itu kardiomegali?", None),
        ("Apa penyebab efusi pleura?", None),
        ("Siapa presiden Indonesia?", None),
        ("Apakah ada kelainan pada tulang rusuk?", "look"),
        ("Apakah ada patah tulang rusuk?", "look"),
        ("Apakah ada efusi perikardium?", "look"),
        ("Penyakit apa yang diderita pasien ini?", "look"),
        ("Apakah efusi pleura ini berbahaya?", "advice"),
        ("Obat apa yang cocok untuk pasien ini?", "advice"),
        ("Pemeriksaan apa yang sebaiknya dilakukan selanjutnya?", "advice"),
    ],
)
def test_questions_for_medgemma(question, doubt):
    q = read(question)
    assert not q.for_boxes and q.doubt == doubt
    assert decide(question, DET, HITS) is None


def test_only_findings_of_the_region_count():
    d = decide(PARENCHYMA, DET, HITS)
    assert d.answer.status == "ada" and d.answer.temuan_id == ["F3"]
    assert d.answer.jawaban.startswith("Tampak 1 temuan: Nodule/Mass (sisi kiri, zona atas).")
    # What is left out is said, so that nobody takes the answer for the whole picture.
    assert "Temuan lain pada foto: Pleural effusion (sisi kanan, zona bawah)" in d.answer.jawaban

    d = decide(PARENCHYMA, OUTSIDE_LUNG, HITS)
    assert d.answer.status == "tidak_ada" and d.boxes == []
    assert d.answer.jawaban.startswith("AI tidak menemukan kelainan di parenkim paru.")
    assert d.note == (
        "Saat diuji, AI melewatkan kelainan di parenkim paru pada sekitar 56 dari 100 foto yang "
        "memilikinya."
    )
    # The lungs as a whole have the pleura with them, the heart never.
    assert decide("Apakah paru normal?", OUTSIDE_LUNG, HITS).answer.temuan_id == ["F1"]
    assert decide("Apakah jantung normal?", DET, HITS).answer.temuan_id == ["F2"]


def test_a_region_where_no_box_says_nothing():
    empty = build_detector_output("x", 1000, 1000, [])
    d = decide("Apakah ada kelainan pada pleura dan jantung?", empty, HITS)
    assert d.answer.status == "tidak_yakin"
    assert "tidak menemukan Cardiomegaly." in d.answer.jawaban
    assert "belum bisa menilai ada tidaknya kelainan di pleura." in d.answer.jawaban
    # A version from before the regions were counted.
    assert decide(PARENCHYMA, empty, {ANY: (9, 10)}).answer.status == "tidak_yakin"


def test_above_and_below():
    d = decide("Apakah ada nodul di paru kiri atas?", DET, HITS)
    assert d.answer.temuan_id == ["F3"]
    d = decide("Apakah ada nodul di paru kiri bawah?", DET, HITS | {"Nodule/Mass": (5, 10)})
    assert d.answer.status == "tidak_ada"
    assert "Di luar sisi kiri zona bawah tampak Nodule/Mass" in d.answer.jawaban


def test_what_the_boxes_do_not_know_is_not_passed_over():
    text = decide("Apakah ada efusi pleura atau patah tulang?", DET, HITS).answer.jawaban
    assert text.endswith("dalam jawaban ini: patah tulang. Tanyakan secara terpisah.")


def test_regions_cover_every_finding_once_or_more():
    assert set().union(*REGIONS.values()) == set(FINDINGS)
    assert not REGIONS["parenkim paru"] & REGIONS["pleura"]


def free(question, *texts):
    asked = []

    def generate(n, decided):
        asked.append(decided)
        return texts[min(n, len(texts) - 1)]

    r = respond(generate, DET, question, HITS)
    assert r.boxes == [] and set(asked) == {None}
    return r, len(asked)


@pytest.mark.parametrize(
    ("question", "text", "kept", "note"),
    [
        (ORGAN, "Di bagian tengah dada terdapat jantung.", None, GENERAL),
        (ORGAN, "Jantung, dan tampak kardiomegali.", None, GENERAL),  # there is a box of it
        # What does not fit the boxes is left out. The rest stands.
        (ORGAN, "Jantung. Tampak juga pneumotoraks.", "Jantung.", GENERAL),
        (ORGAN, "Jantung. Tidak tampak efusi pleura.", "Jantung.", GENERAL),
        (ORGAN, "Jantung. Tidak tampak pneumotoraks.", "Jantung.", GENERAL),
        (BLOOD, "Tidak, itu tidak dapat diketahui dari foto ini. Perlu tes darah.", None, GENERAL),
        ("Apakah ada patah tulang rusuk?", "Tidak terlihat patah tulang.", None, IMPRESSION),
        ("Apakah pasien ini perokok?", "Itu tidak dapat ditentukan dari foto.", None, GENERAL),
        ("Seberapa parah kondisinya?", "Itu tidak dapat ditentukan dari foto.", None, ADVICE),
        ("Berapa lama foto ini berlaku?", "Pasien harus segera dioperasi.", None, ADVICE),
        ("Apa penyebab efusi pleura?", "Efusi dapat disebabkan konsolidasi.", None, GENERAL),
    ],
)
def test_a_free_answer_fits_the_boxes(question, text, kept, note):
    r, tries = free(question, text)
    assert (r.verdict, r.text, r.note, tries) == ("general", kept or text, note, 1)
    assert r.warn == (note != GENERAL)


PNEUMONIA = "Apakah ada pneumonia?"


@pytest.mark.parametrize(
    "question",
    [
        "Apakah pasien ini perokok?",
        "Apakah umur pasien ini di atas 50?",
        "Apakah ada riwayat asma?",
    ],
)
def test_what_no_photo_shows_is_not_looked_for(question):
    assert read(question).doubt is None and free_beginning(question) == ""


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        (
            "Tampak konsolidasi di paru kiri, yang tampak sebagai area yang lebih gelap.",
            "Tampak konsolidasi di paru kiri.",
        ),
        ("Tampak opasitas yang lebih gelap di paru kiri.", "Tampak opasitas di paru kiri."),
        ("Lapang paru kiri tampak lebih gelap.", "Lapang paru kiri tampak lebih gelap."),
    ],
)
def test_a_dense_finding_is_not_called_dark(said, kept):
    assert free(PNEUMONIA, said)[0].text == kept
    assert free(PNEUMONIA, f"{kept} {PNEUMONIA}")[0].text == kept  # nor is the question repeated


def test_asked_for_what_the_boxes_do_not_know_medgemma_says_what_it_sees():
    """The owner's example of 30 December 2026: the photo shows pneumonia and has no box."""
    system, user = free_messages(None, PNEUMONIA, DET)
    assert system["content"][0]["text"] == LOOK
    assert free_beginning(PNEUMONIA) == LOOK_BEGINS and free_beginning(ORGAN) == ""
    assert free_beginning(PNEUMONIA, DET.findings[:1]) == ""  # then the box is the subject
    # Told to keep to the list of findings, it only repeated that the list is empty.
    text = user["content"][-1]["text"]
    assert "bisa keliru" in text and text.endswith(f"Pertanyaan: {PNEUMONIA}")
    seen = "Tampak infiltrat di lobus bawah paru kiri, yang sesuai dengan pneumonia."
    r, tries = free(PNEUMONIA, seen)
    assert (r.verdict, r.text, r.note, r.warn, tries) == ("general", seen, IMPRESSION, True, 1)
    assert "belum diuji" not in IMPRESSION and "dikonfirmasi" in IMPRESSION


@pytest.mark.parametrize(
    "wrong",
    [
        "Tidak tampak efusi pleura.",  # it has a box
        "Tampak nodul di paru kanan bawah.",  # the box is on the upper left
        "Tidak tampak pneumotoraks.",  # nothing here can rule that out
        "Tidak tampak atelektasis.",  # the second opinion suspects it
    ],
)
def test_its_own_look_does_not_argue_with_what_is_on_the_screen(wrong):
    scores = {f: 0.3 if f == "Atelectasis" else 0.0 for f in FINDINGS}
    same = dict.fromkeys
    classes = build_classification("k", scores, same(FINDINGS, 0.1), same(FINDINGS, (1, 4)), DET)
    good = "Tampak infiltrat di paru kiri."
    r = respond(lambda *_: f"{wrong} {good}", DET, PNEUMONIA, HITS, classes)
    assert r.text == good


@pytest.mark.parametrize(
    ("question", "seen", "verdict"),
    [
        ("Apakah ada konsolidasi?", "Tampak konsolidasi di paru kiri bawah.", "possible"),
        ("Apakah ada konsolidasi di kanan?", "Tampak konsolidasi di paru kiri.", "cannot_judge"),
        ("Apakah ada konsolidasi?", "Tidak tampak konsolidasi.", "cannot_judge"),
        ("Apakah ada nodul?", "Tampak nodul di paru kiri.", "found"),  # the box is the answer
    ],
)
def test_an_answer_does_not_deny_what_the_description_says(question, seen, verdict):
    r = respond(lambda *_: "", DET, question, HITS, seen=["Corakan normal.", seen])
    assert r.verdict == verdict
    if verdict == "possible":
        assert (r.text, r.note, r.warn, r.boxes) == (seen, IMPRESSION, True, [])
    empty = build_detector_output("x", 1000, 1000, [])
    assert respond(lambda *_: "", empty, "Apakah foto ini normal?", HITS).verdict == "not_found"
    seen = ["Tampak konsolidasi di paru kiri."]
    r = respond(lambda *_: "", empty, "Apakah foto ini normal?", HITS, seen=seen)
    assert (r.verdict, r.text) == ("possible", seen[0])


def test_when_nothing_of_it_fits_medgemma_is_asked_once_more():
    r, tries = free(ORGAN, "Tampak pneumotoraks.", "Jantung.")
    assert (r.text, tries) == ("Jantung.", 2)
    for bad in ("Tampak pneumotoraks.", "  \n"):
        r, tries = free(ORGAN, bad)
        assert (r.verdict, r.text, tries) == (None, "", 2)
    # About this picture it must fit, in a question about medicine too.
    assert free("Apa penyebab efusi pleura?", "Pada foto ini tampak pneumotoraks.")[0].text == ""


def test_a_free_answer_is_short_and_plain():
    assert parse_free_answer("Jantung.\n\n```json\n[1]\n```") == "Jantung."
    assert parse_free_answer("Jantung.\n[\n {}") == "Jantung."
    assert parse_free_answer("- **Jantung** ada.\n- Jantung ada.\n- Paru ada.") == (
        "Jantung ada. Paru ada."
    )
    assert parse_free_answer("Satu. Dua. Tiga. Empat.") == "Satu. Dua. Tiga."
    assert parse_free_answer("Ukurannya 0.5 cm. Kalimat yang terpot") == "Ukurannya 0.5 cm."
    assert parse_free_answer("Jantung") == "Jantung"
    assert parse_free_answer("") is None
    assert [free_answer_ended(t) for t in ("Satu. Dua", "Satu. Dua. Tiga.", "Satu.\n\n", "\n")] == [
        False,
        True,
        True,
        False,
    ]


def test_the_instruction_is_not_an_answer():
    assert echoes(FREE) and echoes("Jawab: 'Kanan' dan 'kiri' berarti sisi pasien.")
    assert not echoes("Jantung berada di bagian tengah dada, sedikit ke kiri.")
    assert not echoes("Itu tidak bisa diketahui dari foto ini. Diperlukan tes darah.")
    # Good sentences before it are kept, a mere copy is nothing.
    copied = "Diagnosis pasti, kegawatan, dan pengobatan adalah keputusan dokter."
    assert before_echo(f"Ya, trakea di tengah. {copied}") == "Ya, trakea di tengah."
    assert before_echo(f"Ya, trakea di tengah. {copied[:42]}") == "Ya, trakea di tengah."
    assert before_echo(copied) == before_echo(FREE) == ""
    assert before_echo("Jantung.\n\nParu.") == "Jantung.\n\nParu."
    # A fact that was given may be the answer.
    assert not echoes(FACTS)
    assert free_messages(None, ORGAN, DET)[0]["content"][0]["text"] == f"{FREE} {FACTS}"


def test_medgemma_gets_no_coordinates_for_a_free_answer():
    text = free_text(ORGAN, DET)
    assert "Pleural effusion (sisi kanan, zona bawah)" in text and "kotak" not in text
    assert "0.9" not in text and "English" not in text
    assert free_text("What organ is this?", DET).endswith("Answer in English.")


def test_general_knowledge_is_asked_without_the_photo():
    text = free_text("Apa saja penyebab efusi pleura?", DET)
    assert "pengetahuan umum" in text and "Temuan detektor" not in text and "Fakta" not in text
    assert "Fakta: pada konsolidasi" in free_text("Apa beda atelektasis dan konsolidasi?", DET)
    assert "3 cm" not in free_text("Apa penyebab nodul?", DET)
    assert "Temuan detektor" in free_text("Apa penyebab efusi pada pasien ini?", DET)
    assert "Temuan detektor" in free_text(ORGAN, DET)


def test_a_piece_of_a_list_is_not_an_answer():
    question = "Apa saja penyebab atelektasis?"
    good = "Lendir dan tumor dapat menyumbat."
    r, tries = free(question, "Penyebabnya: 1. Tumor 2. Lendir 3.", good)
    assert (r.text, tries) == (good, 2)
    size = "\u0130nfiltrat berukuran di bawah 3 cm."
    assert free("Apa itu infiltrat?", size)[0].text == size.replace("\u0130", "I")


def test_the_questions_that_the_app_suggests_reach_the_right_place():
    words = json.loads(Path("app/src/lib/suggestions.json").read_text(encoding="utf-8"))
    assert set(words["lung"]) == REGIONS["parenkim paru"]
    assert set(FINDINGS) - set(words["names"]) == {"Other lesion"}
    for label, name in words["names"].items():
        there = read(words["check"].format(name))
        assert there.for_boxes and there.findings == {label}, label
        cause = read(words["cause"].format(name))
        assert cause.general_knowledge and not cause.for_boxes and cause.doubt is None, label
    for pair in words["pairs"].values():
        compared = read(words["compare"].format(pair))
        assert compared.general_knowledge and not compared.for_boxes, pair
        assert "Fakta: " in free_text(words["compare"].format(pair), DET), pair
    assert read(words["overview"]).for_boxes and not read(words["overview"]).labels
    for side in ("kanan", "kiri"):
        region = read(words["region"].format(side))
        assert (region.regions, region.side) == (("parenkim paru",), side)
    assert not read(words["organs"]).for_boxes and read(words["organs"]).doubt is None
