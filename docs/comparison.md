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

Different: the grounding model trained on RunPod, the detector trains on the laptop.

## How it is decided

1. **Main number:** mAP50 over the 14 findings with both halves together, and the 95% range of the difference on the same pictures (`cxr.detector.compare`).
2. If that range excludes 0, the better model goes into the app.
3. If it does not, they count as equal. Then the detector goes into the app, because it is the owner's approved plan and faster.
4. Also reported, whatever they show: each finding, sensitivity at 1 false box per picture, normal pictures with a box, the best box when one finding is asked for, seconds per picture, and both models together.

Equal epochs are not equal chances: a model that is still improving after 10 epochs may win with more. The curves are reported for that reason.

## State

Both halves of the detector train on the laptop since 29 December 2026, 15:26 local time. Timed over 51 updates: 0.52 s per picture and 4.7 GB in exact numbers, so about 4 hours per half. Rounded numbers (bfloat16) would take 0.38 s and hardly change the learning direction (0.95 against 0.97 for the fast exact products), but the grounding model was trained in exact numbers too. If it stops, the same command goes on where it was:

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

Possible use: a classifier as a second opinion for findings that the box models miss, such as pneumothorax. TorchXRayVision, which the paper starts from, has ready weights whose listed training sets do not include VinDr-CXR. Not tried.
