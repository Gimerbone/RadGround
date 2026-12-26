# Text data audit (Phase 0)

Date: 27 December 2026. Script: `uv run python -m cxr.data.audit`. All numbers: `reports/text_audit.json`.
Source: the local `noloc` file (27,991 rows, 6,115 images) and the local bilingual file it was made from (16,537 rows).
Only text was read. No DICOM and no VinDr-CXR CSV was opened.

## Verdicts

| # | Suspected problem | Verdict | Evidence |
|---|---|---|---|
| 1 | "No" always means "normal X-ray" | **Confirmed** | 12,000 negative rows, all on 2,000 normal images. No image has both kinds. No answer on an abnormal image starts with "Tidak" |
| 2 | Wording gives the answer away | **Confirmed, strong** | From the question text alone: balanced accuracy 0.88 on `Is_there` + `Yes_No` (chance is 0.50) |
| 3 | `How_many` is always 1 | **Refuted, but still unusable** | Indonesian answers say 1 (1,105), 2 (503) or 3 (1,135). Never more than 3, which suggests a cap in the generator |
| 4 | Answers cover a single finding | **Confirmed** | Every abnormal image has exactly 1 `gt_finding` and 1 `gt_location`, yet the text of 79% of them names other findings too |
| 5 | Rare classes | **Confirmed, worse by image** | Atelectasis 6 images, Consolidation 12, ILD 47, Nodule/Mass 54, Pneumothorax 69, Infiltration 80 |
| 6 | Coordinates are original pixels | **Consistent, not proven** | All parse, none inverted, 95% have a value over 1,000, maximum 2,973 x 3,311. The match against VinDr-CXR is a Phase 1 step |
| 7 | Join of Indonesian and English | **Good** | All 15,932 distinct keys match, with the same finding and box. 545 English `Where` rows have no Indonesian copy (the pure-box rows dropped on purpose) |
| 8 | *(new)* Left and right | **Broken** | See below |

## 8. Left and right contradict each other

This was not in the plan and it is the most serious finding.

- On boxes that lie clearly on one side, the text names the correct **patient** side in 74% of `Which` rows (726 rows) but only 39% of `Where` rows (277 rows). 50% would be a coin toss.
- 304 images have a `Where` and a `Which` answer that each name one side. **239 of them contradict each other**, although each image has a single box. On clear boxes it is 99 of 131. Some of these may come from an answer that talks about another finding, but that cannot explain `Where` doing worse than chance.
- The translation is not the cause: no side was flipped between English and Indonesian in 2,356 one-sided answers. The error is already in the English source.

"Clearly on one side" means the box ends before x = 1,000 or starts after x = 1,500, which holds for image widths from 2,000 to 3,000 px. Real widths need the DICOM headers. The 239 contradictions do not depend on that assumption.

Upper and lower are also weak: 65% agreement in `Where` and 79% in `Which` on clear boxes.

**Consequence:** no side or zone word from the published text may be a training target or a test answer. Both must come from the boxes. Any model already trained on this text has learned from contradictory sides.

## More on item 2

| What the classifier sees | Balanced accuracy |
|---|---|
| Full question | 0.88 |
| Wording only, finding name hidden | 0.83 |
| Finding name only | 0.71 |

Two separate leaks. Positives use one template per type while negatives use three, and `Where` shares no template at all between the two. The finding name also predicts the answer: "yes" is right for 84% of Cardiomegaly questions and 3% of Atelectasis questions.

The earlier MedGemma run reached 98.6% normal/abnormal accuracy. That figure cannot be trusted for two reasons: the wording leak, and the run was trained on every image it was tested on, as its own report says. It is not a usable baseline.

## Other observations

- 59 rows are exact duplicates.
- The local file is newer than the published one. 1,601 rows differ, mostly "Paru-paru Opacity" corrected to "Lung Opacity". The published file has the size of the uncorrected version.
- The dataset card says **CC BY-NC 4.0**. The handoff says CC BY 4.0. The English source is CC BY 4.0.

## What the rebuilt training set does

`src/cxr/data/vqa_build.py`, tested on synthetic data:

- one question bank for all answers, and equal numbers of "ada" and "tidak ada" per finding,
- about half of the "tidak ada" rows on abnormal images,
- sides, zones, lists and counts from the radiologists' boxes,
- `alasan` built from the boxes instead of the published LLM text.

After the rebuild, the same leak test on synthetic data stays under 0.56. It has to be repeated on the real rows in Phase 1.
