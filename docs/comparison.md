# RT-DETRv2 against Grounding DINO

On 29 December 2026 the owner proposed going back to a detector and got approval for it. This compares the detector of the original plan with the grounding model that is already trained. **The rules below were written before the detector had any result.**

| | RT-DETRv2 (R50) | MM Grounding DINO Tiny |
|---|---|---|
| Input | Picture | Picture and the names of the findings |
| Output | Boxes for 14 fixed findings | Boxes for the finding that is written |
| Learned before from | COCO: 118,000 everyday photos, 80 things | Several much larger sets of photos with texts |
| Can be asked "where is ...?" | Only for the 14 findings | Only for the 14 findings either: it was trained on no others |
| Folder of a half | `data/detector/rtdetr-fold0`, `rtdetr-fold1` | `data/detector/fold0`, `fold1` |

## Same for both

- The same two halves of the training pictures, the same variations of each picture, boxes that at least 2 of 3 radiologists drew, no flips.
- 1,024 pixels, 10 epochs, 8 pictures per update, the same learning rates and the same running average of the weights.
- The best epoch, the calibration and the threshold are chosen on the 609 `vqa_val` pictures, with the same code. `vqa_test` stays locked.
- Duplicates are joined as in the app (`scores.merge`).

Different: the grounding model trained on RunPod, the detector on the laptop.

## How it is decided

1. **Main number:** mAP50 over the 14 findings with both halves together, and the 95% range of the difference on the same pictures (`cxr.detector.compare`).
2. If that range excludes 0, the better model goes into the app.
3. If it does not, they count as equal. Then the detector goes into the app, because it is the owner's approved plan and faster.
4. Also reported, whatever they show: each finding, sensitivity at 1 false box per picture, normal pictures with a box, the best box when one finding is asked for, seconds per picture, and both models together.

Equal epochs are not equal chances: a model that is still improving after 10 epochs may win with more. The curves are reported for that reason.

## Result: RT-DETRv2 is better and is in the app

29 December 2026, 609 `vqa_val` pictures, both halves of each model together, boxes joined as in the app.

| | Grounding DINO | **RT-DETRv2** | All four halves |
|---|---|---|---|
| **mAP50 over 14 findings** (gate: 0.20) | 0.202 | **0.348** | 0.344 |
| 95% range | 0.186 to 0.236 | 0.318 to 0.398 | |
| 95% range of the difference from Grounding DINO | | **+0.109 to +0.181** | +0.106 to +0.179 |
| Findings caught at 1 false box per picture | 55% | 65% | 64% |
| Asked for one finding that is there (703): best box right, first and second half | 70%, 68% | 77%, 78% | |
| Mean overlap (IoU) of that box | 0.60, 0.59 | 0.66, 0.67 | |
| Tells present from absent findings (AUC) | 0.81, 0.75 | 0.91, 0.91 | |
| One picture on the graphics card (RTX 3050) | 1.32 s | 0.44 s | |
| One picture on the processor | 26 s | 7 s | |
| Memory on the card for one picture | 2.8 GB | 0.6 GB | |
| Parameters of one half | 172 M | 42 M | |

The range of the difference excludes 0, so by rule 2 RT-DETRv2 goes into the app. Using all four halves together is not better than RT-DETRv2 alone, so the app does not.

**In the app** (each model at its own threshold, chosen on `vqa_val` with the same limits):

| | Grounding DINO, 0.35 | RT-DETRv2, 0.19 |
|---|---|---|
| Radiologists' boxes found | 47% | 58% |
| Shown boxes that are right | 64% | 60% |
| Normal pictures with a box | 19% | 13% |

| Finding | Boxes in `vqa_val` | AP50 Grounding DINO | AP50 RT-DETRv2 | Found / shown in the app, Grounding DINO | Found / shown in the app, RT-DETRv2 |
|---|---|---|---|---|---|
| Cardiomegaly | 170 | 0.82 | 0.91 | 156 / 244 | 156 / 214 |
| Aortic enlargement | 216 | 0.76 | 0.84 | 197 / 311 | 191 / 279 |
| Pleural effusion | 44 | 0.24 | 0.52 | 0 / 0 | 25 / 48 |
| Infiltration | 22 | 0.16 | 0.48 | 0 / 0 | 10 / 22 |
| Nodule/Mass | 48 | 0.40 | 0.42 | 14 / 14 | 23 / 45 |
| Consolidation | 11 | 0.00 | 0.41 | 0 / 0 | 1 / 3 |
| ILD | 22 | 0.02 | 0.38 | 0 / 0 | 7 / 16 |
| Pulmonary fibrosis | 97 | 0.24 | 0.33 | 3 / 6 | 27 / 61 |
| Lung Opacity | 35 | 0.13 | 0.25 | 0 / 0 | 10 / 33 |
| Pleural thickening | 57 | 0.04 | 0.18 | 0 / 0 | 8 / 37 |
| Calcification | 20 | 0.02 | 0.13 | 0 / 0 | 0 / 0 |
| Pneumothorax | 3 | 0.00 | 0.02 | 0 / 0 | 0 / 0 |
| Other lesion | 33 | 0.00 | 0.01 | 0 / 0 | 0 / 2 |
| Atelectasis | 5 | 0.00 | 0.00 | 0 / 0 | 0 / 0 |

- **Nearly everything Grounding DINO showed in the app was heart or aorta.** RT-DETRv2 also shows effusion, infiltration, ILD, opacity, fibrosis and thickening.
- **Still never found:** atelectasis, pneumothorax, calcification and "other lesion". So an empty picture never means "no pneumothorax".
- **Still often wrong:** outside the heart, the aorta, effusion and nodules, more than half of the shown boxes are wrong.
- Findings with fewer than 30 boxes give shaky numbers (consolidation, ILD, infiltration, calcification, atelectasis, pneumothorax).
- `vqa_val` also chose the epochs, the calibration and the thresholds, which flatters both models a little. The honest number comes from the locked `vqa_test` in Phase 5.

**Curves** (mAP50 of the raw boxes after each epoch; only comparable with each other):

| Epoch | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| RT-DETRv2, first half | 0.098 | 0.145 | 0.197 | 0.239 | 0.251 | 0.276 | 0.288 | **0.302** | 0.302 | 0.298 |
| RT-DETRv2, second half | 0.096 | 0.131 | 0.174 | 0.222 | 0.241 | 0.268 | 0.264 | 0.275 | 0.277 | **0.278** |
| Grounding DINO, second half | 0.045 | 0.069 | 0.063 | 0.069 | 0.081 | 0.124 | **0.135** | 0.131 | 0.134 | 0.130 |

Both have flattened, also because the learning rate ends near 0. So this does not show that Grounding DINO would catch up with more epochs, nor does it rule it out: other settings might suit it better, and none were searched for either model.

Training took 3.4 and 3.6 hours on the laptop and cost nothing. No picture is in both the training and the validation or test lists.

## Run it again

```powershell
uv run --group train python -m cxr.detector.train --kind rtdetr --fold 0 --batch 2 --epochs 10
```

Then `--fold 1`, `python -m cxr.detector.asked rtdetr-fold0` and `rtdetr-fold1`, and:

```powershell
uv run --group train python -m cxr.detector.compare fold0+fold1 rtdetr-fold0+rtdetr-fold1 fold0+fold1+rtdetr-fold0+rtdetr-fold1
```

## Also considered: hierarchy-consistency classification

Azhad, Al Abrar and Rachmawati (Telkom University), "Does Hierarchy-Consistency Regularization Help Multi-Label Chest Radiograph Classification?", sent by the owner on 29 December 2026. **Not a replacement for a detector:**

- It says for a whole picture which findings are there (DenseNet121, 224 pixels). It draws no boxes. Boxes made afterwards from its heat maps (Grad-CAM) overlap the true ones by 0.15 on average, with AP 0.10 at IoU 0.5, and only the heart works.
- Its main result is negative: the hierarchy does not improve the classification, and the authors recommend training without it.
- **Its trained model must not be used here without checking its split.** It trained on VinDr-CXR too, so our locked test pictures may be among its training pictures.

Possible use: a classifier as a second opinion for findings that the box models miss, such as pneumothorax. Tested on 30 December (`second_opinion.md`): TorchXRayVision, which the paper starts from, adds almost nothing as published. A small classifier on RAD-DINO or MedSigLIP does help. TorchXRayVision's 512-pixel weights must not be used, because they were trained on VinDr-CXR.
