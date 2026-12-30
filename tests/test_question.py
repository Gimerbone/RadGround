import pytest

from cxr.checker import FLAG_REVIEW, respond
from cxr.contracts import build_detector_output, free_answer_ended, parse_free_answer
from cxr.data.vqa_build import QUESTIONS
from cxr.decision import ANY, HitRate, decide
from cxr.labels import FINDINGS
from cxr.question import REGIONS, read
from cxr.vlm.prompt import FACTS, FREE, before_echo, echoes, free_messages, free_text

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
        ("Apakah ada kelainan pada tulang rusuk?", "not_checked"),
        ("Apakah ada patah tulang rusuk?", "not_checked"),
        ("Apakah ada efusi perikardium?", "not_checked"),
        ("Penyakit apa yang diderita pasien ini?", "not_checked"),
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
    assert d.hit_rates == [HitRate(label=None, region="parenkim paru", found=44, images=100)]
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
    assert text.endswith("jadi belum dijawab: patah tulang.")


def test_regions_cover_every_finding_once_or_more():
    assert set().union(*REGIONS.values()) == set(FINDINGS)
    assert not REGIONS["parenkim paru"] & REGIONS["pleura"]


def free(question, text, detector=DET):
    asked = []
    r = respond(lambda n, decided: asked.append(decided) or text, detector, question, HITS)
    assert r.answer is None and r.decided_by == "model" and r.boxes == []
    assert (r.flag == FLAG_REVIEW) == (r.flag_reason is not None)
    return r, asked


@pytest.mark.parametrize(
    ("question", "text", "problem"),
    [
        (ORGAN, "Di bagian tengah dada terdapat jantung.", None),
        (ORGAN, "Jantung, dan tampak kardiomegali.", None),  # there is a box of it
        (ORGAN, "Jantung, dan tampak pneumotoraks.", "unsupported"),
        (ORGAN, "Jantung. Tidak tampak efusi pleura.", "denies_box"),
        (BLOOD, "Tidak, itu tidak dapat diketahui dari foto ini. Diperlukan tes darah.", None),
        ("Apakah ada patah tulang rusuk?", "Tidak terlihat patah tulang rusuk.", "not_checked"),
        ("Apakah pasien ini perokok?", "Itu tidak dapat ditentukan dari foto ini.", None),
        ("Seberapa parah kondisinya?", "Itu tidak dapat ditentukan dari foto ini.", "advice"),
        ("Berapa lama foto ini berlaku?", "Pasien harus segera dioperasi.", "advice"),
        ("Apa penyebab efusi pleura?", "Efusi dapat disebabkan oleh konsolidasi.", None),
        ("Apa penyebab efusi pleura?", "Pada foto ini tampak pneumotoraks.", "unsupported"),
    ],
)
def test_a_free_answer_is_compared_with_the_boxes(question, text, problem):
    r, asked = free(question, text)
    assert (r.state, r.free, r.flag_reason, asked) == ("ok", text, problem, [None])


def test_no_free_answer_is_an_error():
    r, asked = free(ORGAN, "  \n")
    assert (r.state, r.free, len(asked)) == ("error", None, 2)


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
