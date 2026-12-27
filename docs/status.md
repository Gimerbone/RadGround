# Status: 27 December 2026

**Phase 1 has run on the real data. All three gate conditions pass.**

## Phase 1 gate

| Condition | Result |
|---|---|
| Box match at least 99% | **Pass for coordinates:** 4,111 of 4,115 (99.9%). Only 40% also carry the right finding name. That fault is in the published data (`data_audit.md`, item 9), and this project does not use those columns |
| No image in two splits | **Pass.** No near-duplicates among 6,394 images either. VinDr-CXR gives no patient IDs, so two different X-rays of one person cannot be ruled out |
| Owner confirms overlays and left/right | **Pass.** The owner found boxes and left/right right enough. "Tengah" is borderline near the midline (`decisions.md`, 18). Claude has not looked at the pictures and must not |

## Phase 1 results

| Step | Result |
|---|---|
| Inventory | 6,394 DICOMs, all readable. All 6,115 VQA images are there, plus 279 extra abnormal ones |
| Conversion | 6,394 PNGs, 0 failures, 2.6 GB, longest side 1,024. Originals untouched. In a sample of 3,000, over 99.7% show a bright centre and dark lungs, for normal and inverted DICOMs alike |
| Readers | 3 per image. 2,000 images are normal for all three |
| Patient midline | Estimated for every image, because bodies are up to about 5% off-centre (`decisions.md`, 19). The owner's 20 overlays were redrawn with it |
| Left/right rule | Heart and aorta boxes lie on the patient's left in 96% of images, as they should |
| Question leak test | On the rebuilt training questions the answer can no longer be guessed: balanced accuracy 0.48 to 0.50 in both languages (0.88 before) |

Images where at least 2 of 3 radiologists marked the finding:

| Finding | vqa_train | vqa_val | vqa_test | extra, detector only |
|---|---|---|---|---|
| **All images** | 4,895 | 609 | 611 | 279 |
| Normal | 1,598 | 201 | 201 | 0 |
| Aortic enlargement | 1,745 | 218 | 229 | 154 |
| Atelectasis | 46 | 6 | 5 | 5 |
| Calcification | 119 | 15 | 21 | 22 |
| Cardiomegaly | 1,370 | 171 | 170 | 106 |
| Consolidation | 93 | 12 | 7 | 9 |
| ILD | 113 | 14 | 15 | 10 |
| Infiltration | 187 | 23 | 19 | 16 |
| Lung Opacity | 396 | 49 | 49 | 53 |
| Nodule/Mass | 294 | 37 | 40 | 34 |
| Other lesion | 278 | 35 | 28 | 21 |
| Pleural effusion | 453 | 57 | 63 | 61 |
| Pleural thickening | 637 | 79 | 85 | 81 |
| Pneumothorax | 42 | 5 | 6 | 5 |
| Pulmonary fibrosis | 745 | 93 | 98 | 81 |

**Weak spot:** 7 of 14 findings have fewer than 30 test images. For Atelectasis (5), Pneumothorax (6) and Consolidation (7), no per-class score will mean much. The official VinDr-CXR test set is still the most useful extra download.

## Next: Phase 2

1. Free: train the 2 detector folds on the owner's RTX 3050. The speed test passed (`decisions.md`, 20). The credit can then go to MedGemma.
2. Paid: show balance, plan and prices, wait for one yes, then create `cxr-` resources only.

The RunPod secret `hf_token` exists. The owner still has to accept the MedGemma terms on Hugging Face if that has not been done.

## Not started

Detector training, MedGemma runs, calibration, the API and the RunPod scripts.
