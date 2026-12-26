import json

import pytest
from pydantic import ValidationError

from cxr.contracts import (
    DetectorOutput,
    VlmAnswer,
    build_detector_output,
    dump_vlm_answer,
    parse_vlm_answer,
)

HANDOFF_A = {
    "image_id": "x",
    "width": 2336,
    "height": 2836,
    "findings": [
        {
            "id": "F1",
            "label": "Pleural effusion",
            "score": 0.81,
            "box_xyxy_px": [312, 1804, 905, 2410],
            "side": "kanan",
            "zone": "bawah",
        }
    ],
}
HANDOFF_B = {
    "status": "ada",
    "jawaban": "Ya, tampak efusi pleura di sisi kanan bawah.",
    "alasan": "…",
    "temuan_id": ["F1"],
}


def test_handoff_example_a_is_valid():
    assert DetectorOutput.model_validate(HANDOFF_A).findings[0].side == "kanan"


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("side", "kiri"),
        ("zone", "atas"),
        ("score", 1.2),
        ("label", "Efusi"),
        ("id", "1"),
        ("box_xyxy_px", [905, 1804, 312, 2410]),
        ("box_xyxy_px", [312, 1804, 9999, 2410]),
    ],
)
def test_contract_a_rejects(key, value):
    bad = json.loads(json.dumps(HANDOFF_A))
    bad["findings"][0][key] = value
    with pytest.raises(ValidationError):
        DetectorOutput.model_validate(bad)


def test_duplicate_ids_rejected():
    bad = json.loads(json.dumps(HANDOFF_A))
    bad["findings"] *= 2
    with pytest.raises(ValidationError):
        DetectorOutput.model_validate(bad)


def test_builder_orders_by_score_and_clips():
    out = build_detector_output(
        "x", 100, 100, [("ILD", 0.2, (0, 0, 10, 10)), ("Cardiomegaly", 0.9, (30, 60, 130, 90))]
    )
    assert [(f.id, f.label) for f in out.findings] == [("F1", "Cardiomegaly"), ("F2", "ILD")]
    assert out.findings[0].box_xyxy_px == (30, 60, 100, 90)


def test_contract_b_round_trip_and_fence():
    answer = VlmAnswer.model_validate(HANDOFF_B)
    text = dump_vlm_answer(answer)
    assert "…" in text  # not escaped to \u2026
    assert parse_vlm_answer(text) == answer
    assert parse_vlm_answer(f"```json\n{text}\n```") == answer


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Ya, ada.",
        "[]",
        "{",
        json.dumps({**HANDOFF_B, "status": "mungkin"}),
        json.dumps({**HANDOFF_B, "box": [1, 2, 3, 4]}),
        json.dumps({**HANDOFF_B, "jawaban": "  "}),
        json.dumps({k: v for k, v in HANDOFF_B.items() if k != "temuan_id"}),
        json.dumps(HANDOFF_B) + " tambahan",
    ],
)
def test_invalid_model_output_is_none(text):
    assert parse_vlm_answer(text) is None
