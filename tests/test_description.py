import pytest

from cxr.contracts import build_classification, build_detector_output
from cxr.description import PARTS, describe_photo, ended, in_parts
from cxr.labels import FINDINGS
from cxr.vlm.prompt import DESCRIBE, DESCRIPTION_BEGINS, description_messages

EMPTY = build_detector_output("x", 1000, 1000, [])
DET = build_detector_output(
    "x",
    1000,
    1000,
    [("Pleural effusion", 0.9, (50, 700, 300, 900)), ("Cardiomegaly", 0.8, (300, 500, 750, 800))],
)


WRITTEN = {
    "lungs": "Paru bersih.",
    "pleura": "Diafragma normal.",
    "heart": "Jantung normal.",
    "bones": "Tulang utuh.",
}


def written(lungs=None, **more):
    said = WRITTEN | more | ({"lungs": lungs} if lungs else {})
    return "\n".join(f"{name}: {said[part]}" for part, name in PARTS.items())


def suspected(*labels, detector=EMPTY):
    scores = {f: 0.3 if f in labels else 0.0 for f in FINDINGS}
    same = dict.fromkeys
    return build_classification("k", scores, same(FINDINGS, 0.1), same(FINDINGS, (1, 4)), detector)


def shown(text, detector=EMPTY, classes=None):
    d = describe_photo(lambda _: text, detector, classes, "m")
    return {p.part: p.text for p in d.parts}


def test_it_is_read_part_by_part():
    assert in_parts(written()) == WRITTEN
    marked = written().replace("Paru:", "**Paru:**").replace("\n", "\n\n- ")
    assert in_parts(marked)["lungs"] == "Paru bersih."
    # "paru" in a sentence begins no new part.
    assert in_parts(written("Kedua lapang\nparu bersih."))["lungs"] == "Kedua lapang paru bersih."
    for bad in ("", "Paru: bersih.", f"{written()}\n{written()}", written(bones="")):
        assert in_parts(bad) is None


def test_medgemma_stops_after_the_last_part():
    assert not ended(written()[:-6]) and not ended(written())
    assert ended(f"{written()}\n") and ended(f"{written()}\nKesan: normal")
    assert DESCRIBE.endswith("Tulang dan jaringan lunak:") and DESCRIPTION_BEGINS == "Paru:"
    assert description_messages("foto", EMPTY)[1]["content"][0]["image"] == "foto"


def test_medgemma_hears_of_the_other_results_as_something_that_may_be_wrong():
    text = description_messages("foto", DET, {"Pulmonary fibrosis"})[1]["content"][1]["text"]
    assert text.startswith("Temuan pemeriksaan otomatis, bisa keliru: Pleural effusion (sisi kanan")
    assert "Kemungkinan lain: Pulmonary fibrosis." in text and text.endswith(DESCRIBE)


def test_it_may_see_what_no_box_shows():
    seen = "Tampak infiltrat di lobus bawah paru kiri, yang mungkin menunjukkan pneumonia."
    assert shown(written(seen))["lungs"] == seen


def test_it_comes_to_the_point():
    said = "Pada foto rontgen dada frontal ini, terlihat konsolidasi di paru kiri."
    assert shown(written(said))["lungs"] == "Terlihat konsolidasi di paru kiri."


def test_it_never_argues_with_a_box_or_a_suspicion():
    said = shown(written(pleura="Tidak ada efusi pleura. Diafragma terlihat jelas."), DET)
    assert said["heart"] == "Tampak Cardiomegaly (garis tengah, zona tengah)."
    assert said["pleura"].startswith("Tampak Pleural effusion (sisi kanan, zona bawah).")
    assert "Tidak ada" not in said["pleura"] and said["pleura"].endswith("terlihat jelas.")
    # Its own words are enough when they name the box, on the right side.
    own = "Tampak efusi pleura kanan."
    assert shown(written(pleura=own), DET)["pleura"] == own
    assert "kiri" not in shown(written(pleura="Tampak efusi pleura kiri."), DET)["pleura"]
    hint = suspected("Pulmonary fibrosis")
    assert "lungs" not in shown(written("Paru bersih."), classes=hint)
    assert shown(written("Tidak tampak fibrosis paru. Corakan meningkat."), classes=hint)[
        "lungs"
    ] == ("Corakan meningkat.")
    assert shown(written(), classes=hint)["heart"] == "Jantung normal."


@pytest.mark.parametrize(
    ("text", "left"),
    [
        ("Tidak ada pneumotoraks atau efusi pleura.", "Tidak ada efusi pleura."),
        ("Tidak ada efusi pleura atau pneumotoraks.", "Tidak ada efusi pleura."),
        ("Tidak ada efusi pleura, pneumotoraks, atau penebalan pleura.",
         "Tidak ada efusi pleura, atau penebalan pleura."),
        ("Tidak ada pneumotoraks. Diafragma licin.", "Diafragma licin."),
        ("Tampak pneumotoraks kanan.", "Tampak pneumotoraks kanan."),
    ],
)  # fmt: skip
def test_nothing_here_can_rule_out_a_pneumothorax(text, left):
    assert shown(written(pleura=text))["pleura"] == left


def test_what_is_cut_off_or_urgent_is_left_out():
    said = shown(
        written("Corakan normal. Perlu tindakan segera.", bones="Tulang utuh. Jaringan lun")
    )
    assert (said["lungs"], said["bones"]) == ("Corakan normal.", "Tulang utuh.")


def test_a_second_try_and_what_is_left_without_medgemma():
    tries = []

    def generate(n):
        tries.append(n)
        return written() if n else "Foto dada."

    assert len(describe_photo(generate, EMPTY, None, "m").parts) == 4 and tries == [0, 1]
    assert describe_photo(lambda _: "", EMPTY, None, "m").parts == []
    assert set(shown("", DET)) == {"pleura", "heart"}
