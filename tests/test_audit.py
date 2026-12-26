import pandas as pd

from cxr.data.audit import clear_box_agreement, sides, stated_count


def test_stated_count():
    assert stated_count("Terdapat tiga temuan berbeda yang teridentifikasi.") == 3
    assert stated_count("Terdapat satu temuan yang teridentifikasi: ILD.") == 1
    assert stated_count("The total number of findings is two.") == 2
    assert stated_count("Cardiomegaly.") is None


def test_sides():
    assert sides("di paru kanan bawah") == {"right"}
    assert sides("both lungs") == {"left", "right"}
    assert sides("di tengah") == frozenset()


def test_clear_box_agreement():
    left_of_picture = "<loc_100_100_600_500>"  # patient's right, upper
    rows = pd.DataFrame(
        [
            ("a", "Where", left_of_picture, "Di paru kiri atas."),
            ("a", "Which", left_of_picture, "Sisi kanan."),
            ("b", "Where", left_of_picture, "Di paru kanan bawah."),
            ("b", "Which", left_of_picture, "Sisi kanan."),
        ],
        columns=["image_id", "type", "gt_location", "answer"],
    )
    got = clear_box_agreement(rows)
    assert got["Where"] == {
        "side_rows": 2,
        "names_patient_side": 0.5,
        "height_rows": 2,
        "names_right_height": 0.5,
    }
    assert got["Which"]["names_patient_side"] == 1
    assert (got["images_with_both_all"], got["contradicting_all"]) == (2, 1)
