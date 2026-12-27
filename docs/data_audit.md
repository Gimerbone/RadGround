# Data audit (Phase 0 text, Phase 1 boxes)

Date: 27 December 2026. Script: `uv run python -m cxr.data.audit`. All numbers: `reports/text_audit.json`.
Source: the local `noloc` file (27,991 rows, 6,115 images) and the local bilingual file it was made from (16,537 rows).
Items 1 to 8 were found from text alone. Item 9 and the corrected figures in item 8 come from Phase 1, after the owner confirmed the DUA. Those scripts print totals only.

## Verdicts

| # | Suspected problem | Verdict | Evidence |
|---|---|---|---|
| 1 | "No" always means "normal X-ray" | **Confirmed** | 12,000 negative rows, all on 2,000 normal images. No image has both kinds. No answer on an abnormal image starts with "Tidak" |
| 2 | Wording gives the answer away | **Confirmed, strong** | From the question text alone: balanced accuracy 0.88 on `Is_there` + `Yes_No` (chance is 0.50) |
| 3 | `How_many` is always 1 | **Refuted, but still unusable** | Indonesian answers say 1 (1,105), 2 (503) or 3 (1,135). Never more than 3, which suggests a cap in the generator |
| 4 | Answers cover a single finding | **Confirmed** | Every abnormal image has exactly 1 `gt_finding` and 1 `gt_location`, yet the text of 79% of them names other findings too |
| 5 | Rare classes | **Confirmed, worse by image** | Atelectasis 6 images, Consolidation 12, ILD 47, Nodule/Mass 54, Pneumothorax 69, Infiltration 80 |
| 6 | Coordinates are original pixels | **Confirmed** | 4,111 of 4,115 boxes (99.9%) equal a radiologist's box on the same image within 1 pixel |
| 7 | Join of Indonesian and English | **Good** | All 15,932 distinct keys match, with the same finding and box. 545 English `Where` rows have no Indonesian copy (the pure-box rows dropped on purpose) |
| 8 | *(new)* Left and right | **Broken** | See below |
| 9 | *(new)* Finding and box belong together | **Broken in 60% of abnormal images** | See below |

## 9. The finding and the box are usually mismatched

This was not in the plan and it is the most serious finding. `gt_finding` and `gt_location` sit in the same row, but they describe the same lesion in only **1,664 of 4,115** abnormal images (40%).

- In 2,447 of the other 2,451, the box is a real radiologist's box from the same image, drawn for a **different** finding. The commonest case is "Cardiomegaly" filed with an aortic enlargement box (443 images). The last 4 boxes match no radiologist.
- Each half is right on its own: every `gt_finding` was marked by a radiologist on that image.
- With one finding on the image the pair is always right (299 of 299). With two it is wrong in 48%, with six or more in 79%. That is what choosing the finding and the box separately would produce.
- The English source has the same pairs (item 7), so the translation did not cause it.

**Who is affected:** anything that trained or was scored on the published pairs, including the `grounded` version, where the box is part of the answer. This project is not: it takes findings and boxes from `annotations_train.csv` and uses neither column.

**The gate.** The plan asks for a box match of at least 99%. For coordinates it passes (99.9%). If the finding must match too, it fails (40%), and no processing here can repair the published pairs. `phase1 labels` reports both.

## 8. Left and right contradict each other

- Measured against the radiologists' boxes of the finding in `gt_finding`, with real image widths, `Where` answers name the correct **patient** side in 248 of 502 rows (49%, a coin toss) and `Which` answers in 575 of 937 (61%).
- **Correction.** Phase 0 reported 39% and 74% here, measured against the published box, which item 9 shows is often the wrong one. With real widths that comparison gives 39% (219 of 556) and 73% (934 of 1,283). `Which` fits the mismatched box best, so those answers were probably written from it.
- 304 images have a `Where` and a `Which` answer that each name one side. **239 of them contradict each other**, although each image has a single box. On clear boxes it is 99 of 131. Some of these may come from an answer that talks about another finding.
- The translation is not the cause: no side was flipped between English and Indonesian in 2,356 one-sided answers. The error is already in the English source.

Upper and lower were also weak in Phase 0 (65% in `Where`, 79% in `Which`), measured against the published box, so those two figures carry the same doubt.

**Our own left/right rule is right for these images.** The heart and the aortic arch lie on the patient's left. The radiologists' boxes for them have their centre on that side in 96% of images (2,300 with cardiomegaly, 3,067 with aortic enlargement). One image in each group lies clearly on the other side.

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

**Checked on the real training images in Phase 1** (4,895 images, 50,427 rows per language). The leak is gone in both languages, and "yes" is right for exactly half the questions about every finding:

| What the classifier sees, `Is_there` + `Yes_No` | Published rows | Rebuilt rows |
|---|---|---|
| Full question | 0.88 | 0.49 |
| Wording only | 0.83 | 0.50 |
| Finding name only | 0.71 | 0.48 |
