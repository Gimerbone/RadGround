# Where to continue

Last update: 30 December 2026.

## State

| What | Where | State |
|---|---|---|
| Desktop app, single pictures and batch review | `release/RadGround.exe`, `app/` | **Version 1.0.0, a GitHub release since 30 December.** Built with `scripts/build_release.py`. Finished and tested on synthetic pictures. Home screen with recent files, folder and search since 29 December |
| Local service | `src/cxr/api` | Finished and tested |
| Model that finds the boxes | `src/cxr/detector`, `src/cxr/api/detector.py` | **RT-DETRv2, both halves, in the app** as `rtdetrv2-r50-fold0-fold1-20261230-2` (the same model as `...-20261229`, plus the hit rates of findings and regions). mAP50 0.348 (gate 0.20), see `comparison.md`. MM Grounding DINO Tiny (0.202, `grounding.md`) stays stored as `mm-gdino-t-fold0-fold1-20261229` |
| Second opinion on the whole picture | `src/cxr/classifier`, `src/cxr/api/classifier.py`, `data/classifier` | **RAD-DINO with our own small classifier, in the app** as `rad-dino-20261230`. `second_opinion.md` |
| MedGemma 1.5 4B | `src/cxr/vlm`, `src/cxr/api/answerer.py`, `data/vlm` | In the app as published, 4 bits, tested. Not fine-tuned. Since 30 December it explains what the boxes decided (`cxr/decision.py`), explains boxes the doctor points to (`cxr/pointing.py`), describes the photo (`cxr/description.py`), looks for the signs of what is only suspected (`cxr.checker`) and answers all other questions in its own words (`cxr/question.py`). What does not fit the boxes is left out (`cxr/checker.py`). Switching: `models.md` |
| GitHub | https://github.com/Gimerbone/RadGround (public) | Commit and push after every finished step, **without a co-author line** (owner, 30 December). The history was rewritten that day to remove the old ones, so copies made before need a fresh clone. `scripts/safe_to_push.py` runs before every push |
| RunPod | `scripts/runpod`, `runpod.md` | Nothing is running or stored there. Balance USD 3.03 on 29 December, of which USD 2 is the reserve |

## Waiting for the owner

1. Whether to train RT-DETRv2 further for the rare findings: free on the laptop, about 3.5 hours for 10 epochs of one half.
2. Is `../Qwen 2B FT` (Qwen3.5-2B-MedVL, fine-tuned on Indo-CXR-VQA, text only, about 2 GB) the model the owner remembered, and should it answer instead of MedGemma? It trained on 526 of our 609 `vqa_val` images and on none of `vqa_test`. Otherwise the senior's answer about a MedGemma trained on Indo-CXR-VQA. Needed with it: exact base model, **which images it was trained on** (if our `vqa_val` or `vqa_test` images are among them, our test is not valid for it), prompt and answer format.
3. Answered on 29 December: a detector is approved as well, and it won the comparison.
4. Try the app with real X-rays: drag a DICOM and a folder in from Explorer, check that the patient's right is on the left of the screen, move a box, save, reopen.
5. A doctor sets the priorities in the app ("Atur prioritas") and reads the Indonesian wording.
6. A doctor: may "Tidak ditemukan" replace "Tidak bisa dinilai" for findings that boxes and hints together notice often enough (`decisions.md`, 65)?
7. A doctor: which findings belong to "parenkim paru", "paru", "pleura" and "mediastinum" (`cxr/question.py`, `decisions.md` 71)?
8. A doctor: are the six textbook lines right that MedGemma gets for comparisons (`DIFFERENCES` in `cxr/vlm/prompt.py`)?

## Next steps

1. Further training of RT-DETRv2, if the owner wants it: start from `data/detector/rtdetr-fold0/best.pt` and `rtdetr-fold1/best.pt`, show pictures with rare findings more often (not written yet), and keep the choices on `vqa_val`. Atelectasis (46 training pictures) and pneumothorax (42) may stay out of reach without more data.
2. Afterwards `cxr.detector.compare`, `cxr.detector.other_half` (12 minutes per half), `cxr.detector.release rtdetr-fold0 rtdetr-fold1`, `cxr.classifier.release rad-dino`, `cxr.detector.answers rtdetr-fold0 rtdetr-fold1` and `cxr.vlm.evaluate --boxes app`, to compare with the tables in `comparison.md` and `models.md`.
3. "Cari di foto" in the app, only for the 14 trained findings.
4. MedGemma: measure every new version with `cxr.vlm.evaluate` (reasons), `cxr.vlm.free` (free answers), `cxr.vlm.explained` (signs of a hint) and `cxr.vlm.described` (description, pneumonia).
