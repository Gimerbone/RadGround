import json

from cxr.checker import (
    DISCLAIMER,
    FLAG_NOT_LOCATED,
    FLAG_REVIEW,
    answer_and_check,
    check,
)
from cxr.contracts import VlmAnswer, build_detector_output

W = H = 1000
LEFT_OF_PICTURE = (50, 700, 300, 900)  # patient's right, lower zone
RIGHT_OF_PICTURE = (700, 700, 950, 900)
DET = build_detector_output(
    "x",
    W,
    H,
    [("Pleural effusion", 0.9, LEFT_OF_PICTURE), ("Cardiomegaly", 0.8, (300, 500, 750, 800))],
)
EMPTY = build_detector_output("x", W, H, [])
Q = "Apakah terdapat Pleural effusion?"


def ans(status, ids=(), text=None):
    text = text or ("Ya." if status == "ada" else "Tidak.")
    return VlmAnswer(status=status, jawaban=text, alasan="", temuan_id=list(ids))


def test_ada_valid_citation():
    r = check(ans("ada", ["F1"]), DET, Q)
    assert [f.id for f in r.boxes] == ["F1"] and r.flag is None and r.state == "ok"


def test_ada_without_detector_support():
    r = check(ans("ada"), EMPTY, Q)
    assert r.boxes == [] and r.flag == FLAG_NOT_LOCATED


def test_ada_unknown_id_is_dropped():
    r = check(ans("ada", ["F9"]), EMPTY, Q)
    assert r.dropped_ids == ["F9"] and r.answer.temuan_id == [] and r.flag == FLAG_NOT_LOCATED


def test_ada_keeps_good_ids_and_drops_bad_ones():
    r = check(ans("ada", ["F9", "F1", "F1"]), DET, Q)
    assert [f.id for f in r.boxes] == ["F1"] and r.dropped_ids == ["F9"] and r.flag is None


def test_wrong_class_is_not_a_valid_citation():
    r = check(ans("ada", ["F2"]), DET, Q)
    assert r.boxes == [] and r.dropped_ids == ["F2"]
    assert (r.flag, r.flag_reason) == (FLAG_REVIEW, "not_cited")  # the detector did find it


def test_tidak_ada_but_detector_sees_it():
    r = check(ans("tidak_ada", text="Tidak."), DET, Q)
    assert [f.label for f in r.boxes] == ["Pleural effusion"] and r.flag == FLAG_REVIEW


def test_tidak_ada_and_detector_agrees():
    r = check(ans("tidak_ada", text="Tidak."), DET, "Apakah ada Pneumothorax?")
    assert r.boxes == [] and r.flag is None


def test_open_question_answered_normal_while_detector_has_findings():
    r = check(ans("tidak_ada", text="Normal."), DET, "Kelainan apa yang terlihat?")
    assert len(r.boxes) == 2 and r.flag == FLAG_REVIEW


def test_tidak_yakin():
    r = check(ans("tidak_yakin", ["F1"], "Tidak yakin."), DET, Q)
    assert r.boxes == [] and r.flag == FLAG_REVIEW and r.answer.temuan_id == []


def test_side_mismatch_is_flagged():
    assert check(ans("ada", ["F1"], "Ya, di sisi kanan."), DET, Q).flag is None
    r = check(ans("ada", ["F1"], "Ya, di sisi kiri."), DET, Q)
    assert (r.flag, r.flag_reason) == (FLAG_REVIEW, "side_mismatch") and r.boxes
    assert check(ans("ada", ["F1"], "Ada di kiri dan kanan."), DET, Q).flag is None
    # A box over the midline contradicts neither side.
    assert (
        check(ans("ada", ["F2"], "Ya, ke arah kiri."), DET, "Apakah ada Cardiomegaly?").flag is None
    )


def test_indonesian_name_in_question():
    r = check(ans("tidak_ada", text="Tidak."), DET, "Apakah ada efusi pleura?")
    assert [f.label for f in r.boxes] == ["Pleural effusion"]


def test_retry_once_then_error():
    good = json.dumps({"status": "ada", "jawaban": "Ya.", "alasan": "", "temuan_id": ["F1"]})
    calls = []

    def flaky(attempt):
        calls.append(attempt)
        return good if attempt else "rusak"

    assert answer_and_check(flaky, DET, Q).state == "ok" and calls == [0, 1]

    calls.clear()

    def broken(attempt):
        calls.append(attempt)
        return "rusak"

    r = answer_and_check(broken, DET, Q)
    assert r.state == "error" and r.answer is None and r.boxes == [] and calls == [0, 1]


def test_disclaimer_always_present():
    for r in (check(ans("ada", ["F1"]), DET, Q), answer_and_check(lambda _: "", DET, Q)):
        assert (
            r.disclaimer
            == DISCLAIMER
            == ("Prototipe riset. Bukan untuk diagnosis. Hasil harus ditinjau dokter.")
        )


OPEN = "Kelainan apa yang tampak pada foto ini?"


def full(ids, text, why=""):
    return VlmAnswer(status="ada", jawaban=text, alasan=why, temuan_id=list(ids))


def test_named_finding_needs_a_box_of_that_finding():
    r = check(full(["F1"], "Tampak pneumotoraks."), DET, OPEN)
    assert (r.flag, r.flag_reason) == (FLAG_REVIEW, "finding_mismatch") and r.boxes
    # One supported and one unsupported finding is still a problem, also inside the reason.
    both = "Tampak efusi pleura dan pneumotoraks."
    assert check(full(["F1"], both), DET, OPEN).flag_reason == "finding_mismatch"
    assert check(full(["F1"], "Ya.", both), DET, Q).flag_reason == "finding_mismatch"
    good = full(["F1", "F2"], "Tampak efusi pleura dan kardiomegali.")
    assert check(good, DET, OPEN).flag is None


def test_denied_finding_needs_no_box():
    text = "Tampak efusi pleura, tidak ada pneumotoraks."
    assert check(full(["F1"], text), DET, OPEN).flag is None


def test_a_status_against_its_own_words():
    def reason(status, text, question=OPEN, ids=("F1",)):
        r = check(ans(status, ids, text), DET, question)
        assert (r.flag is None) == (r.flag_reason is None)
        return r.flag_reason

    for text in ("Tidak ada kelainan yang terlihat.", "Tidak, efusi pleura tidak tampak.", "No."):
        assert reason("ada", text) == "contradicts_itself"
    for text in ("Ya, tampak efusi pleura.", "Ada.", "Terlihat efusi pleura di kanan."):
        assert reason("tidak_ada", text, Q) == "contradicts_itself"
    # These are not contradictions.
    assert reason("ada", "Ya, tetapi batasnya tidak jelas.", Q) is None
    assert reason("ada", "Tidak ada pneumotoraks, tetapi tampak efusi pleura.") is None
    calm = check(ans("tidak_ada", (), "Tidak, tetapi tampak kardiomegali."), EMPTY, Q)
    assert calm.flag is None
    assert check(ans("tidak_ada", (), "Foto dada normal."), EMPTY, OPEN).flag is None
    # A wrong box is not hidden by it.
    assert check(ans("tidak_ada", (), "Ya."), DET, Q).boxes


def test_side_and_zone_are_checked_in_the_reason_too():
    assert check(full(["F1"], "Ya.", "Terlihat di kiri."), DET, Q).flag_reason == "side_mismatch"
    assert check(full(["F1"], "Ya, di zona atas."), DET, Q).flag_reason == "zone_mismatch"
    assert check(full(["F1"], "Ya, di kanan bawah."), DET, Q).flag is None
    middle = full(["F2"], "Ya, di bagian atas.")  # the box is in the middle third
    assert check(middle, DET, "Apakah jantung membesar?").flag is None
