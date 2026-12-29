# Plan change: a visual grounding model finds the boxes

29 December 2026. The owner said the app is required to use a visual grounding model. This page replaces the detector part of `HANDOFF.md` (D1, D2 and "Phase 2"). Everything else there still holds.

**State:** training, calibration and the service use the new model, tested on synthetic pictures and on a few training pictures. The long training has not started; it will run on RunPod (`runpod.md`).

## What changes

| | Before | Now |
|---|---|---|
| Model that finds the boxes | RT-DETRv2: picture in, boxes for a fixed list of 14 findings | **MM Grounding DINO Tiny**: picture **and a written finding** in, boxes for that text |
| "Ada efusi pleura?" | Looks up the finding in a finished list | Searches the picture for "pleural effusion" |
| Batch review | All 14 findings | The same: all 14 names are given as text |
| MedGemma | Explains and cites boxes, writes no coordinates | The same |
| Checker, app, saved reviews, calibration, folds | | The same. The output format (contract A) does not change |

RT-DETRv2 was never trained on real data beyond a 12-image check, so no result is lost.

```
question (Indonesian) -> finding name -> grounding model -> numbered boxes -> MedGemma -> checker -> app
```

## Why this model

| Candidate | Published result on VinDr-CXR | Verdict |
|---|---|---|
| Grounding DINO, fine-tuned (VICCA) | mAP 34.4, mean IoU 38.3 | **Chosen family.** 172 M parameters, Apache 2.0, fits the laptop |
| RadVLM, 7B | mAP50 34.6 | Same level, about 40 times larger |
| CheXagent, 3B | mAP50 26.0 | Weaker and larger |
| MAIRA-2 | mAP50 11.3 | Weak on this data, English only, too large for the laptop, research licence |
| MedGemma 4B draws its own boxes, fine-tuned | recall 9% at IoU 0.3 | Too weak. Kept as a possible comparison |

The papers use different test images and rules, so these numbers show the order of size, not a ranking. VICCA does not state its IoU threshold, and leaves normal images out of training. We keep them, so our score may be lower.

Sources: [VICCA, table 5](https://arxiv.org/html/2501.17726v1), [RadVLM, table 4](https://arxiv.org/html/2502.03333), [VinDr-CXR-VQA, tables 5 and 6](https://arxiv.org/html/2511.00504), [MAIRA-2](https://huggingface.co/microsoft/maira-2), [MM Grounding DINO Tiny](https://huggingface.co/openmmlab-community/mm_grounding_dino_tiny_o365v1_goldg_v3det).

## Measured on the owner's laptop

The real model on training pictures, 56 timed pictures per size, one per step, text part frozen, layers recomputed instead of stored (`--batch 1 --recompute`).

| Picture size | Training memory | Training, per picture | One pass over both folds (5,174 pictures) | Answer |
|---|---|---|---|---|
| 800 px | 2.8 GB | 1.16 s | about 1.7 h | 0.34 s, 2.4 GB |
| 1,024 px | 3.7 GB | 1.78 s | about 2.6 h | 0.53 s, 3.1 GB |

Twelve passes would take about 20 h (800 px) or 31 h (1,024 px) on the laptop. The owner chose RunPod for this.

Rounded numbers (bfloat16) give the same score as full precision (mAP50 0.247 and 0.246 with the same weights), and boxes move by half a pixel of 640 (median). That is for answering. **For training, rounding is off:** with it, the loss of a picture changes by up to 11 (of about 40) when only the order of the findings changes, and in full precision not at all. Measured on 10 training pictures at 640 px: the direction the model learns in agrees with the exact one by 0.965 (median) and 0.859 (worst) with rounding, and by 1.000 and 0.948 with full precision and fast matrix products (TF32), which is what the training uses. On the RTX 4090 rounding would save only 8% of the time.

## Baseline: the model before any training

29 December 2026, on the owner's request, before any paid training. All 609 `vqa_val` pictures, same measures as for the trained folds (`python -m cxr.detector.baseline`). The blind guess never looks at the picture: for each finding it draws the one box that fits the training pictures best.

| | Untrained, 800 px | Untrained, 1,024 px | Blind guess |
|---|---|---|---|
| mAP50 over 14 findings | 0.0004 | 0.0005 | 0.0047 |
| Findings caught at 1 false box per picture | 0% | 0% | 6.6% |
| Normal pictures with a box scored at least 0.3 | 61% | 47% | not comparable |
| Asked for one finding that is there (703 questions): best box right | 0.1% | 0.1% | 20.9% |
| Mean overlap (IoU) of that box | 0.04 | 0.04 | 0.26 |
| Tells present from absent findings (AUC, 0.5 is guessing) | 0.48 | 0.48 | 0.50 |
| Tells right from left (AUC) | 0.47 | 0.48 | 0.50 |

The same code finds a flower (0.71) and a building (0.64) in ordinary photos and gives X-ray words about 0.01 there, so the model is fed correctly. **It knows everyday things, not X-ray findings, and cannot be used without training.** A trained model has to beat the blind guess by far: its gate is mAP50 of at least 0.20.

## Learning check

Can the complete recipe (varied pictures, mixed questions) master a few pictures at all? Judged on the same training pictures, so this shows that the code works, **not** how good the model is.

| Check | Updates | mAP50 | Asked for one finding: best box right |
|---|---|---|---|
| 12 pictures, 640 px | 192 | 0.17 | 4 of 14 |
| 8 pictures, 512 px, more rounds | 400 | 0.64 (mAP at IoU 0.4: 0.78) | 7 of 7 |

It learns, but slowly at first. One round over a training fold is about 320 updates, so twelve rounds are about 3,800.

## Trained: first half

10 epochs on fold 0 (2,541 pictures), RTX 4090, 1.7 hours, 29 December 2026. Scored on the 609 `vqa_val` pictures.

| | Untrained | After training |
|---|---|---|
| mAP50 over 14 findings, as the app shows the boxes | 0.0005 | **0.187** (gate: 0.20) |
| Findings caught at 1 false box per picture | 0% | 53% |
| Asked for one finding that is there (703 questions): best box right | 0.1% | 70% |
| Mean overlap (IoU) of that box | 0.04 | 0.60 |
| Tells present from absent findings (AUC) | 0.48 | 0.81 |
| Tells right from left (AUC) | 0.48 | 0.58 |

**In the app** (threshold 0.32, chosen on `vqa_val`): it finds 47% of the radiologists' boxes, 63% of the boxes it shows are right, and 19% of the normal pictures get a box. A score of 0.7 means that about 7 of 10 such boxes are right.

The training log says 0.139 for the same model. It scores the raw boxes, and the model often draws two around one finding, of which one counts as false. The app joins them (`scores.merge`, written before the training). Both ways on the same boxes: 0.137 and 0.187. **Compare only numbers of the same kind.**

| Finding | AP50 raw | AP50 as in the app |
|---|---|---|
| Cardiomegaly | 0.53 | 0.76 |
| Aortic enlargement | 0.72 | 0.75 |
| Nodule/Mass | 0.32 | 0.37 |
| Pleural effusion | 0.09 | 0.23 |
| Pulmonary fibrosis | 0.09 | 0.22 |
| Infiltration, Lung Opacity | 0.07 | 0.11 |
| Pleural thickening | 0.02 | 0.03 |
| Calcification | 0.01 | 0.02 |
| ILD, Other lesion | below 0.01 | below 0.01 |
| Atelectasis, Consolidation, Pneumothorax | 0 | 0 |

- The raw score grew until epoch 8 (0.137) and then stood still, which is also when the learning rate gets small.
- It hardly understands a side in the question. The app must not rely on "kanan" or "kiri" in a search.

### Why it is below the gate

`cxr.detector.diagnose fold0`, 300 pictures each, duplicates joined as in the app:

| | Pictures it trained on | Pictures it never saw |
|---|---|---|
| mAP50 over 14 findings | 0.18 | 0.23 |
| The same boxes, whatever the name (AP50) | 0.48 | 0.54 |
| Findings caught at 1 false box per picture | 55% | 61% |

- **It is under-trained, not short of pictures.** A model that lacked data would do clearly better on the pictures it trained on. This one does not, so more training should help. The difference between the columns is chance: 300 pictures hold few boxes of most findings.
- **The rarest findings were hardly practised.** Half a data set holds 25 boxes of pneumothorax, 19 of atelectasis and 41 of consolidation. The model gives them no useful score even on its own training pictures. Showing pictures with rare findings more often is the usual remedy.
- **mAP50 counts all 14 findings the same,** and `vqa_val` has 3 boxes of pneumothorax, 5 of atelectasis and 11 of consolidation. One box more or less moves the mean visibly.

## Two faults in transformers 5.27.1, both handled in `model.py`

1. **Loss.** With more than two pictures that are asked for different things, the loss took the phrases of the wrong picture. One method is replaced; a test covers it.
2. **Internet.** By default the library looks for compiled add-ons on huggingface.co when a model is loaded and at every change between training and answering. It had already downloaded one on the laptop. The app would have contacted the internet with every question (no picture is sent, but it must work offline). Now off; a test fails at any connection attempt.

## How it is trained

1. **Text.** The model reads English, so Indonesian questions are turned into the dataset's finding names with the list in `cxr/labels.py`.
2. **Three kinds of question**, from boxes that at least 2 radiologists drew: all 14 findings in a new order each time (half of the questions), one finding (a quarter), one finding with a place such as "right lower pleural effusion" (a quarter).
3. **About half of the questions about one finding are for something that is not there**, with no box as the right answer. Without them a grounding model tends to draw a box for whatever it is asked. A finding that only one radiologist marked is never asked alone, and no side is asked when a box lies on the midline.
4. Never flip pictures. Two folds, as before, so that MedGemma trains on honest boxes. `vqa_test` stays locked.
5. The published `grounded` columns are not used: 60% pair the wrong finding with the box (`data_audit.md`, item 9).

## How it is judged

On `vqa_val` only, until Phase 5:

- mAP50 over the 14 findings. The gate stays at 0.20.
- **Asked for a finding that is there:** share found at IoU 0.5, and mean IoU.
- **Asked for a finding that is not there:** how often it draws a box anyway.
- Prompts with a place: how often the box is on the wrong side.

## In the app

- A question searches for its finding, and the answer cites the boxes.
- New: **Cari di foto**. The doctor types or picks a finding and sees where the model finds it, without MedGemma.
- Only the 14 trained findings are accepted, in Indonesian or English, with or without a place. Any other text gets "belum bisa dicari". A box for an untrained word would look just as sure and mean nothing.

## Order of work

| Step | Where | State |
|---|---|---|
| 1. Switch training, calibration and service to the model | Laptop | Done |
| 2. Check that it learns, and time it | Laptop | See above and `status.md` |
| 3. Long training of both folds | RunPod, `runpod.md` | First half done, second half running (29 December) |
| 4. Calibrate, then **Cari di foto** in the app | Laptop, free | After 3 |
| 5. MedGemma: the senior's trained model, else the untrained one, else train it | RunPod | Untrained one in the app, see `models.md` |

## Open point

No written requirement is in the project folder, so this follows the usual meaning: a model that takes a picture and a text and returns the place. The owner's dataset card describes the same split ("a separate grounding model"). If the requirement means that **one** model must both answer and draw the boxes, this plan does not meet it, and MedGemma would have to be trained to write coordinates.
