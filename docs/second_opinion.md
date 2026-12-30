# A classifier as second opinion: tested on 30 December 2026, not in the app

The owner's idea: a model that only says which findings a whole picture shows might notice what the box model misses. Wanted most for atelectasis, pneumothorax, calcification and "other lesion", which RT-DETRv2 never shows.

**Result: TorchXRayVision adds almost nothing. The box model's own weak boxes, below the limit from which the app shows a box, notice more, and they have a place in the picture.**

## What was tested

- **The classifier:** TorchXRayVision `densenet121-res224-all` (Apache 2.0), [official weights](https://huggingface.co/torchxrayvision/densenet121-res224-all). Trained on NIH, PadChest, CheXpert, MIMIC-CXR, Google, OpenI and RSNA, not on VinDr-CXR. 18 outputs, none for calcification. For "other lesion" its "Lung Lesion" was used, which is not the same thing.
- **Do not use `resnet50-res512-all`** from the same project. It was trained on VinDr-CXR, perhaps on our locked test pictures too.
- **Pictures:** 5,174. Each half of RT-DETRv2 looked at the pictures that only the other half trained on. The classifier has seen none of them. `vqa_test` stayed closed.
- **Question:** of the pictures that have a finding but get no box of it, how many are noticed if 5% of the pictures without the finding may raise a false alarm? Limits were chosen on one half and tested on the other.

## Numbers

AUC: 0.5 is guessing, 1 is perfect. "Right" is the share of all alarms where the finding is really there.

| Finding | Missed pictures | Weak box: AUC, noticed (right) | Classifier: AUC, noticed (right) | Both: AUC, noticed (right) |
|---|---|---|---|---|
| Atelectasis | 51 | **0.77, 24** (8%) | 0.55, 1 (0%) | 0.77, 22 (7%) |
| Calcification | 139 | **0.82, 43** (15%) | no output | |
| Other lesion | 299 | **0.75, 49** (18%) | 0.59, 26 (11%) | 0.74, 43 (18%) |
| Pneumothorax | 47 | 0.75, 8 (3%) | **0.83, 11** (4%) | 0.83, 11 (4%) |
| Consolidation | 99 | 0.92, 56 (19%) | 0.90, 48 (17%) | 0.92, 62 (21%) |
| ILD | 103 | 0.86, 43 (15%) | 0.62, 19 (7%) | 0.86, 43 (14%) |
| Infiltration | 159 | 0.90, 88 (28%) | 0.82, 64 (22%) | 0.91, 93 (29%) |
| Lung opacity | 341 | 0.87, 145 (41%) | 0.82, 129 (39%) | 0.89, 175 (46%) |
| Nodule/mass | 162 | 0.87, 77 (25%) | 0.72, 42 (16%) | 0.89, 71 (24%) |
| Pleural effusion | 220 | 0.93, 148 (41%) | 0.82, 101 (31%) | 0.94, 174 (43%) |
| Pleural thickening | 612 | 0.86, 260 (59%) | 0.77, 196 (52%) | 0.88, 302 (62%) |
| Pulmonary fibrosis | 538 | 0.85, 221 (54%) | 0.65, 73 (27%) | 0.85, 233 (54%) |

- **It is better only for pneumothorax,** by 3 pictures of 47, and 96 of 100 alarms would be false.
- Together with the weak boxes it helps a little for effusion, opacity and thickening. That is not worth a third model whose outputs mean slightly different things.
- It is not a bad model: over all pictures its AUC is 0.91 for a large heart and 0.89 for effusion. Our box model has seen this kind of picture in training and it has not.

## What follows

- The classifier stays out of the app. The code stays in `src/cxr/classifier` so that this can be repeated.
- **Weak boxes could be shown as "mungkin ada"** when a doctor asks about a finding that has no clear box. Not built, the owner decides. For atelectasis it would notice about half of the missed pictures, but only 8 of 100 such hints would be right, because the finding is so rare. For fibrosis or thickening more than half would be right.
- A better box model for the four findings needs more pictures of them, or training that shows them more often (`continue.md`).

## Repeat it

The weights go to `data/classifier/download/model.pt` (28,382,008 bytes, SHA-256 in `xrv.py`). They are a pickled model, so `xrv.py` takes only the numbers out and runs none of the code inside.

```powershell
uv run --group train python -m cxr.detector.other_half rtdetr-fold0 rtdetr-fold1
```

```powershell
uv run --group train python -m cxr.classifier.second_opinion rtdetr-fold0 rtdetr-fold1
```
