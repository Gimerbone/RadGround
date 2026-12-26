"""Phase 0 text audit. CPU only, reads text parquet files, prints aggregates only.

uv run python -m cxr.data.audit            # writes reports/text_audit.json
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, roc_auc_score
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline

from cxr.labels import FINDINGS, NO_FINDING, mentioned_findings

ROOT = Path(__file__).resolve().parents[3]
KEY = ["image_id", "qa_idx", "type"]
_NUMBERS = {
    **{w: i for i, w in enumerate("nol satu dua tiga empat lima enam tujuh delapan".split())},
    **{w: i for i, w in enumerate("zero one two three four five six seven eight".split())},
}
_COUNT = re.compile(
    rf"\b({'|'.join(_NUMBERS)}|\d+)\b(?=[^.]*?\b(?:temuan|kelainan|finding|abnormalit|area|region|lesi))",
    re.IGNORECASE,
)


def stated_count(text: str) -> int | None:
    """The number a How_many answer states, or None when it states none."""
    match = _COUNT.search(text)
    if match is None:
        match = re.search(rf"\b({'|'.join(_NUMBERS)}|\d+)\b", text, re.IGNORECASE)
    if match is None:
        return None
    word = match.group(1).lower()
    return _NUMBERS[word] if word in _NUMBERS else int(word)


def sides(text: str) -> frozenset[str]:
    text = text.lower()
    out = set()
    if re.search(r"\b(right|kanan)\b", text):
        out.add("right")
    if re.search(r"\b(left|kiri)\b", text):
        out.add("left")
    if re.search(r"\b(bilateral|both|kedua)\b", text):
        out |= {"left", "right"}
    return frozenset(out)


def leak_score(texts: pd.Series, y: np.ndarray, groups: pd.Series) -> dict[str, float]:
    """5-fold, grouped by image, so no image is on both sides."""
    model = make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), min_df=2),
        LogisticRegression(max_iter=1000, class_weight="balanced"),
    )
    predicted = cross_val_predict(model, texts, y, groups=groups, cv=GroupKFold(5))
    return {
        "n": int(len(y)),
        "majority_accuracy": float(max(y.mean(), 1 - y.mean())),
        "accuracy": float((predicted == y).mean()),
        "balanced_accuracy": float(balanced_accuracy_score(y, predicted)),
    }


def mask_finding(question: str) -> str:
    for label in FINDINGS:
        question = re.sub(re.escape(label), "TEMUAN", question, flags=re.IGNORECASE)
    return question


def audit(noloc: pd.DataFrame, raw: pd.DataFrame) -> dict:
    out: dict = {}
    negative = noloc.gt_finding.eq(NO_FINDING)
    pos, neg = noloc[~negative], noloc[negative]
    out["size"] = {
        "rows": len(noloc),
        "images": noloc.image_id.nunique(),
        "positive_images": pos.image_id.nunique(),
        "negative_images": neg.image_id.nunique(),
        "exact_duplicate_rows": int(noloc.duplicated([*KEY, "question", "answer"]).sum()),
        "duplicate_keys": int(noloc.duplicated(KEY).sum()),
    }

    # 1. Does "no" always mean "normal X-ray"?
    says_no = noloc.answer.str.strip().str.lower().str.startswith("tidak")
    out["1_shortcut"] = {
        "negative_rows": len(neg),
        "images_with_both_kinds": len(set(pos.image_id) & set(neg.image_id)),
        "answers_starting_tidak_on_abnormal_images": int((says_no & ~negative).sum()),
    }

    # 2. Does the wording of the question give the answer away?
    templates = noloc.assign(t=noloc.question.map(mask_finding)).groupby("type").t
    pos_t, neg_t = (d.assign(t=d.question.map(mask_finding)) for d in (pos, neg))
    out["2_templates"] = {
        t: {
            "positive": int(pos_t[pos_t.type == t].t.nunique()),
            "negative": int(neg_t[neg_t.type == t].t.nunique()),
            "shared": len(set(pos_t[pos_t.type == t].t) & set(neg_t[neg_t.type == t].t)),
            "rows_whose_template_occurs_on_one_side_only": float(
                1
                - noloc[noloc.type == t]
                .question.map(mask_finding)
                .isin(set(pos_t[pos_t.type == t].t) & set(neg_t[neg_t.type == t].t))
                .mean()
            ),
        }
        for t in templates.groups
    }
    out["2_leak"] = {}
    for name, types in {"Is_there+Yes_No": ["Is_there", "Yes_No"], "all types": None}.items():
        rows = noloc if types is None else noloc[noloc.type.isin(types)]
        y = rows.gt_finding.ne(NO_FINDING).to_numpy()
        views = {"question": rows.question, "wording only": rows.question.map(mask_finding)}
        if types:
            views["finding name only"] = rows.question.map(
                lambda q: " ".join(sorted(mentioned_findings(q))).replace(" ", "_")
            )
        out["2_leak"][name] = {k: leak_score(v, y, rows.image_id) for k, v in views.items()}
    yn = noloc[noloc.type.isin(["Is_there", "Yes_No"])]
    asked = yn.question.map(lambda q: next(iter(mentioned_findings(q)), None))
    share = yn.gt_finding.ne(NO_FINDING).groupby(asked).agg(["mean", "size"])
    out["2_yes_share_by_asked_finding"] = {
        k: [round(float(m), 3), int(n)] for k, m, n in share.itertuples()
    }

    # 3. How_many. English answers come from the raw bilingual file.
    how_en = raw[raw.type == "How_many"]
    how_id = pos[pos.type == "How_many"]
    c_en, c_id = how_en.answer.map(stated_count), how_id.answer.map(stated_count)
    out["3_how_many"] = {
        "stated_count_en": _counts(c_en),
        "stated_count_id": _counts(c_id),
        "named_findings_en": _counts(how_en.answer.map(lambda a: len(mentioned_findings(a)))),
        "named_findings_id": _counts(how_id.answer.map(lambda a: len(mentioned_findings(a)))),
    }

    # 4. One finding per image in the labels, more in the text?
    per_image = pos.groupby("image_id")
    en_mentions = (
        (raw.answer + " " + raw.reason)
        .map(mentioned_findings)
        .groupby(raw.image_id)
        .agg(lambda s: set().union(*s))
    )
    gt = pos.groupby("image_id").gt_finding.first()
    extra = en_mentions.reindex(gt.index).map(len) - [
        int(g in en_mentions[i]) for i, g in gt.items()
    ]
    what = pos[pos.type.isin(["What", "Which"])]
    named = what.answer.map(mentioned_findings)
    whole = what.image_id.map(en_mentions)
    out["4_single_finding"] = {
        "distinct_gt_finding_per_image": _counts(per_image.gt_finding.nunique()),
        "distinct_gt_location_per_image": _counts(per_image.gt_location.nunique()),
        "images_whose_text_names_other_findings": float((extra > 0).mean()),
        "what_which_rows_naming_fewer_than_the_image_text": {
            t: float((named.map(len) < whole.map(len))[what.type == t].mean())
            for t in ("What", "Which")
        },
        "what_which_findings_named": {
            t: _counts(named[what.type == t].map(len)) for t in ("What", "Which")
        },
    }

    # 5. Rare classes, by image.
    images = pos.groupby("gt_finding").image_id.nunique()
    rows = pos.gt_finding.value_counts()
    out["5_classes"] = {
        f: {"images": int(images.get(f, 0)), "rows": int(rows.get(f, 0))} for f in FINDINGS
    }

    # 6. Coordinates: only the range can be checked without VinDr-CXR.
    loc = pos.drop_duplicates("image_id").gt_location.str.extract(
        r"^<loc_(\d+)_(\d+)_(\d+)_(\d+)>$"
    )
    loc = loc.astype(float)
    out["6_coordinates"] = {
        "unparsed": int(loc.isna().any(axis=1).sum()),
        "inverted": int(((loc[2] <= loc[0]) | (loc[3] <= loc[1])).sum()),
        "max_x": float(loc[2].max()),
        "max_y": float(loc[3].max()),
        "share_with_a_value_over_1000": float((loc.max(axis=1) > 1000).mean()),
    }

    # 7. Join of the two languages.
    left = pos.drop_duplicates(KEY)
    right = raw.drop_duplicates(KEY)
    joined = left.merge(right, on=KEY, how="left", suffixes=("", "_en"), indicator=True)
    both = joined[joined._merge == "both"]
    missing_types = right.merge(left[KEY], on=KEY, how="left", indicator=True)
    missing_types = missing_types[missing_types._merge == "left_only"].type.value_counts()
    en_text, id_text = both.answer_en, both.answer
    en_side, id_side = en_text.map(sides), id_text.map(sides)
    has_side = en_side.map(len) == 1
    en_find, id_find = en_text.map(mentioned_findings), id_text.map(mentioned_findings)
    out["7_join"] = {
        "indonesian_rows": len(left),
        "matched_to_english": len(both),
        "same_finding": float((both.gt_finding == both.gt_finding_en).mean()),
        "same_box": float((both.gt_location == both.gt_location_en).mean()),
        "english_rows_without_indonesian": {k: int(v) for k, v in missing_types.items()},
        "one_sided_english_answers": int(has_side.sum()),
        "indonesian_keeps_the_side": float((en_side == id_side)[has_side].mean()),
        "indonesian_flips_the_side": int(
            ((en_side != id_side) & (id_side.map(len) == 1))[has_side].sum()
        ),
        "indonesian_drops_the_side": int((id_side.map(len) == 0)[has_side].sum()),
        "same_findings_named": float((en_find == id_find).mean()),
    }

    # 8. Whose left? Patient's right should sit at small x.
    x = loc.set_axis(["x0", "y0", "x1", "y1"], axis=1)
    centre = pd.Series(
        ((x.x0 + x.x1) / 2).to_numpy(), index=pos.drop_duplicates("image_id").image_id
    )
    where = right[right.type.isin(["Where", "Which"])]
    s = (where.answer).map(sides)
    where = where[s.map(len) == 1].assign(left=s.map(lambda v: "left" in v))
    where = where.assign(x=where.image_id.map(centre))
    out["8_side_convention"] = {
        t: {
            "rows": int(len(part)),
            "median_x_when_text_says_right": float(part[~part.left].x.median()),
            "median_x_when_text_says_left": float(part[part.left].x.median()),
            "auc_x_predicts_left": float(roc_auc_score(part.left, part.x)),
        }
        for t, part in where.groupby("type")
    }
    out["8_clear_boxes"] = clear_box_agreement(pos.drop_duplicates(KEY))
    return out


def clear_box_agreement(pos: pd.DataFrame, low: int = 1000, high: int = 1500) -> dict:
    """Does the Indonesian text name the right side and height, on boxes that leave no doubt?

    Image sizes are unknown here. A box ending before ``low`` or starting after ``high`` is on
    one side for any width from 2 x ``low`` to 2 x ``high``.
    """
    box = pos.gt_location.str.extract(r"^<loc_(\d+)_(\d+)_(\d+)_(\d+)>$").astype(float)
    pos = pos.assign(said=pos.answer.map(sides))
    one = pos.said.map(len) == 1
    on_left, on_right = box[2] < low, box[0] > high  # of the picture
    says_right = pos.said.map(lambda s: s == frozenset({"right"}))
    side_ok = (on_left & says_right) | (on_right & ~says_right)
    upper = pos.answer.str.contains(r"\b(?:atas|apeks|apikal)\b", case=False)
    lower = pos.answer.str.contains(
        r"\b(?:bawah|basal|dasar|kostofrenikus|costophrenic)\b", case=False
    )
    high_up, low_down = box[3] < low, box[1] > high
    height_ok = (high_up & upper) | (low_down & lower)
    out: dict = {}
    for kind in ("Where", "Which"):
        t = pos.type == kind
        a, b = t & one & (on_left | on_right), t & (upper ^ lower) & (high_up | low_down)
        out[kind] = {
            "side_rows": int(a.sum()),
            "names_patient_side": float(side_ok[a].mean()),
            "height_rows": int(b.sum()),
            "names_right_height": float(height_ok[b].mean()),
        }
    # Same image, same single box, two answers. Needs no assumption about image width.
    pairs = pos[one & pos.type.isin(["Where", "Which"])]
    for name, part in (("all", pairs), ("clear_boxes", pairs[(on_left | on_right)[pairs.index]])):
        table = part.pivot(index="image_id", columns="type", values="said").dropna()
        out[f"images_with_both_{name}"] = len(table)
        out[f"contradicting_{name}"] = int((table.Where != table.Which).sum())
    return out


def _counts(series: pd.Series) -> dict[str, int]:
    counted = series.map(lambda v: "none" if pd.isna(v) else str(int(v))).value_counts()
    return {k: int(v) for k, v in sorted(counted.items())}


def main() -> None:
    paths = yaml.safe_load((ROOT / "configs/paths.yaml").read_text(encoding="utf-8"))["text"]
    result = audit(pd.read_parquet(paths["indo_noloc"]), pd.read_parquet(paths["bilingual_raw"]))
    target = ROOT / "reports/text_audit.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
