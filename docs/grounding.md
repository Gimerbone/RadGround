# Plan change: a visual grounding model finds the boxes

29 December 2026. The owner said the app is required to use a visual grounding model. This page replaces the detector part of `HANDOFF.md` (D1, D2 and "Phase 2"). Everything else there still holds.

**State: plan only.** No code has been changed and no model has been downloaded or trained.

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

Random weights and made-up pictures, one picture per step, text encoder frozen, layers recomputed instead of stored. **Only 4 to 7 timed steps each, so treat the times as rough.**

| Picture size | Training memory | Training, per picture | One pass over both folds (5,174 pictures) | Answer |
|---|---|---|---|---|
| 800 px | 2.7 GB | 1.0 s | about 1.5 h | 0.29 s, 1.9 GB |
| 1,024 px | 3.4 GB | 1.6 s | about 2.3 h | 0.46 s, 2.3 GB |

Without recomputing, it runs out of memory. Twelve passes at 800 px would take about 18 h, against 6.5 h for RT-DETRv2. The number of passes needed is not known. Training can stop and continue, so it can be spread over nights.

## How it is trained

1. **Text.** The model reads English, so Indonesian questions are turned into the dataset's finding names with the list in `cxr/labels.py`.
2. **Three kinds of prompt**, all from boxes that at least 2 radiologists drew:
   - all 14 findings, for screening and batches;
   - one finding, for a question;
   - a finding with a place ("pleural effusion, right lower zone"), where only the boxes in that place count.
3. **Prompts for findings that are not there**, with no box as the right answer. Without them a grounding model tends to draw a box for whatever it is asked.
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

| Step | Where | Cost | Needs |
|---|---|---|---|
| 1. Download the model (692 MB) and switch training, calibration and service to it | Laptop | Free | Owner's yes to the download |
| 2. Check that it learns on 12 training pictures, and time at least 50 steps at both sizes | Laptop | Free | |
| 3. **Cari di foto** in the app | Laptop | Free | |
| 4. Long training, one fold first | Laptop, over nights | Free | Owner's word |
| 5. MedGemma as planned | RunPod | Shown first | Owner's yes |

## Open point

No written requirement is in the project folder, so this follows the usual meaning: a model that takes a picture and a text and returns the place. The owner's dataset card describes the same split ("a separate grounding model"). If the requirement means that **one** model must both answer and draw the boxes, this plan does not meet it, and MedGemma would have to be trained to write coordinates.
