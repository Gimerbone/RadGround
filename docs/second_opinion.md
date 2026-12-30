# A classifier as second opinion

The owner's idea: a model that only says which findings a whole picture shows might notice what the box model misses. Wanted most for atelectasis, pneumothorax, calcification and "other lesion", which RT-DETRv2 never or hardly ever shows. Tested on 30 December 2026. **RAD-DINO is in the app since the same day.**

**Result: it works with a good base model that has learned our own findings. RAD-DINO and MedSigLIP notice more than twice as much as the box model's own weak boxes at the same number of false alarms. A ready-made classifier (TorchXRayVision) does not.** The first version of this page had only tested the ready-made one and called the idea useless. That was too early.

## Numbers

Only pictures in which the app shows no box of the finding. "Missed" have the finding, marked by at least two radiologists. "Noticed" is how many of them get a hint when 1% of the pictures without the finding may get a false one. In brackets: how many of all hints are right.

| Finding | Missed | Weak box | RAD-DINO + box | MedSigLIP + box | All three |
|---|---|---|---|---|---|
| **Pneumothorax** | 47 | 2 (3%) | **34 (25%)** | 22 (28%) | 34 (30%) |
| **Atelectasis** | 51 | 12 (17%) | **29 (34%)** | 24 (26%) | 29 (31%) |
| **Other lesion** | 299 | 17 (27%) | 71 (60%) | **75 (64%)** | 83 (66%) |
| **Calcification** | 139 | 23 (24%) | 29 (48%) | **34 (42%)** | 37 (43%) |
| Aortic enlargement | 157 | 15 (38%) | 48 (65%) | 35 (61%) | 51 (66%) |
| Cardiomegaly | 113 | 15 (31%) | 32 (39%) | 37 (55%) | 36 (60%) |
| Consolidation | 99 | 26 (37%) | 47 (46%) | 41 (44%) | 48 (47%) |
| ILD | 103 | 10 (16%) | 21 (36%) | 39 (38%) | 40 (43%) |
| Infiltration | 159 | 32 (37%) | 51 (54%) | 69 (57%) | 65 (52%) |
| Lung opacity | 341 | 43 (49%) | 116 (74%) | 106 (73%) | 124 (74%) |
| Nodule/mass | 162 | 25 (34%) | 50 (50%) | 44 (49%) | 47 (51%) |
| Pleural effusion | 220 | 62 (60%) | 148 (77%) | 132 (74%) | 154 (75%) |
| Pleural thickening | 612 | 90 (72%) | 207 (85%) | 193 (82%) | 195 (85%) |
| Pulmonary fibrosis | 538 | 72 (65%) | 213 (82%) | 156 (77%) | 219 (84%) |
| **All** | 3,040 | 444 (15% of them) | **1,096 (36%)** | 1,007 (33%) | 1,162 (38%) |

Check on the 609 validation pictures, which decided nothing about the classifiers. 313 findings are missed there, and about 7,000 times a finding is rightly absent:

| | Noticed of 313 | False hints of 7,001 | Mean AUC, all pictures |
|---|---|---|---|
| RAD-DINO + box | 120 | 75 | 0.935 |
| MedSigLIP + box | 97 | 54 | 0.946 |
| All three | 123 | 69 | |

RAD-DINO notices 4 of 5 pneumothoraces and 4 of 6 atelectases there, but only 2 of 15 calcifications (MedSigLIP 5).

## Does it really see the finding?

- Every classifier trained on one half of 5,174 pictures and was tested on the other half, like the box model. Its settings were chosen inside the training half.
- **No picture was known before:** none of our 6,394 pictures is in RAD-DINO's published list of 882,775 training pictures, and its authors use VinDr-CXR as an outside test. Google's report and model card for MedSigLIP do not name VinDr-CXR, but mention licensed data without naming it, so there it is likely and not proven.
- **Not only "this picture is abnormal":** against abnormal pictures without the finding, the AUC falls only a little (pneumothorax 0.96 to 0.95, atelectasis 0.91 to 0.90 with RAD-DINO).
- **Hardly any look-alikes:** without the fifth of the cases that look most like a picture of the other half, RAD-DINO's AUC stays within 0.01, only atelectasis falls from 0.91 to 0.88. VinDr-CXR has no patient numbers, so the same person in both halves cannot be ruled out. That is true for the box model too.
- **Not tested:** whether the classifier looks at the finding or at something that goes with it, such as a tube beside a pneumothorax. It gives no place, so a doctor has to look.
- 47 pneumothoraces and 51 atelectases are few. The AUC gain of RAD-DINO is clear for both (95% range +0.13 to +0.28 and +0.07 to +0.21), the exact counts are not.

## Which one

| | RAD-DINO | MedSigLIP 448 |
|---|---|---|
| Time per picture on the RTX 3050 | 0.04 s | 0.13 s |
| Graphics memory | 0.4 GB | 1.0 GB |
| Licence | MIT | Google's Health AI Developer Foundations terms |
| Better at | Pneumothorax, atelectasis, fibrosis, effusion | Calcification, ILD, infiltration |

**Recommended: RAD-DINO alone.** Both together notice 6% more on the large set and 3 more of 313 on the validation pictures, for a second model of 3.5 GB.

### MedGemma's own image reader

MedGemma is in the app anyway, so its image reader was tested in the same way (30 December 2026), with a small classifier of its own on top:

| | Noticed of 3,040, with the weak box | On validation: noticed of 313 | False hints of 7,001 | Time per picture |
|---|---|---|---|---|
| RAD-DINO | **1,096** | 120 | 75 | 0.04 s |
| MedGemma's image reader | 1,048 | 104 | 70 | 0.37 s |
| Both | 1,166 | 122 | 63 | 0.41 s |

It is better at calcification (39 against 29 of 139) and ILD (44 against 21 of 103), and worse at fibrosis (155 against 213 of 538) and pneumothorax (25 against 34 of 47). **RAD-DINO alone stays in the app:** both together notice 6% more on the large set and 2 more on the validation pictures, and hints would have to wait for MedGemma to load. Not tested: the 4-bit form that the app uses; these numbers come from the full one. Whether MedGemma has seen VinDr-CXR in its training is as unproven as for MedSigLIP.

## In the app (since 30 December 2026)

- **"Mungkin ada"** is a new answer between "Ditemukan" and "Tidak ditemukan": there is no box, but the classifier suspects the finding. It always carries a warning, says how many such hints were right in the test, and says that nobody knows where. MedGemma is not asked for a reason.
- **"Peluang jenis temuan lain"** below the list of findings, folded away, shows the scores of the findings without a box, suspicions first. A hint is named above the list with what it is worth, and in the case list of a folder ("Mungkin Pneumothorax").
- **It never draws a box, never takes one away, and never enters the doctor's review by itself.**
- The score is a share: of the test pictures with a score like this, so many had the finding. On the validation pictures it holds well (said 0.50, true 0.55; said 0.94, true 0.94).
- **The classifier's score decides alone**, without the weak box of the tables above. Then the number on the screen is the one that decides. It costs little on the large set (1,053 instead of 1,096 of 3,040 noticed) and more on the 609 validation pictures (98 instead of 120 of 313, with 63 instead of 75 false hints).
- Of all 1,781 hints in the test, 59% were right: from 24% for pneumothorax to 83% for pleural thickening. In a hospital where findings are rarer than in this data, fewer would be right.
- 4 of the 201 healthy validation pictures get a hint.
- "Tidak bisa dinilai" stays for the hard findings without a box and without a hint. Its rule still looks at the boxes only.

What it changes on the 3,256 yes/no questions about the validation pictures (`cxr.detector.answers`):

| | Boxes only | With hints |
|---|---|---|
| Ditemukan | 1,092, 92% right | the same |
| **Mungkin ada** | | **213, the finding was there in 196** |
| Tidak ditemukan | 1,554, 78% right | 1,437, 83% right |
| of these wrong | 344 | **240** |
| Tidak bisa dinilai | 610 | 514 |

Half of these questions are about something that is there, much more than in daily use, so "Mungkin ada" is right far less often there: see the 59% above.

Speed on the RTX 3050: 0.16 s per picture with reading the file, 0.2 GB. On the processor about 1.1 s. When MedGemma needs the whole card, the classifier moves to the processor, like the box model.

## TorchXRayVision

- **Ready-made** (`densenet121-res224-all`, its own 18 answers): at 5% false alarms it noticed 1 of 51 atelectases, 11 of 47 pneumothoraces and 26 of 299 other lesions, against 24, 8 and 49 for weak boxes. It has no answer for calcification.
- **With our findings learned on top**, the same way as the other two: mean AUC 0.88 on the validation pictures and 703 of 3,040 noticed together with the box (23%). So learning our findings helps, and the better base model helps more.
- **Do not use its `resnet50-res512-all`.** It was trained on VinDr-CXR, perhaps on our locked test pictures too.

## How the classifiers were trained

- The base model stays as published. It turns each picture into one vector for the whole and 16 x 16 vectors for its parts (`cxr.classifier.encoders`). The whole picture goes in, with black borders for RAD-DINO, because its usual square cut would remove more than 10% of two thirds of our pictures.
- A small network on top learns the 14 findings. For each finding it looks for the parts that matter (`cxr.classifier.trained`). This did better than judging only the picture as a whole for all of them.
- Limits for hints are chosen on one half and tested on the other. For the validation pictures they come from all 5,174 (`cxr.classifier.second_opinion`).

## Repeat it

RAD-DINO goes to `data/classifier/rad-dino` (revision `110cbc18`), MedSigLIP to `data/classifier/medsiglip-448` (revision `9cea28a1`, its terms have to be accepted on Hugging Face), TorchXRayVision to `data/classifier/download/model.pt` (SHA-256 in `xrv.py`, which takes only the numbers out of the file and runs none of its code).

```powershell
uv run --group train python -m cxr.detector.other_half rtdetr-fold0 rtdetr-fold1
```

```powershell
uv run --group train python -m cxr.classifier.encoders rad-dino
```

```powershell
uv run --group train python -m cxr.classifier.trained rad-dino
```

```powershell
uv run --group train python -m cxr.classifier.second_opinion rtdetr-fold0 rtdetr-fold1 --classifier rad-dino --alarms 0.01
```

Add `--validation` to the last one for the check on `vqa_val`. To put a trained classifier into the app (limits and shares are made for the box model that is in use, so repeat this after a new one):

```powershell
uv run --group train python -m cxr.classifier.release rad-dino
```
