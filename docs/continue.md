# Where to continue

Last update: 29 December 2026.

## State

| What | Where | State |
|---|---|---|
| Desktop app, single pictures and batch review | `release/Asisten Rontgen.exe`, `app/` | Finished and tested on synthetic pictures. Home screen with recent files, folder and search since 29 December |
| Local service | `src/cxr/api` | Finished and tested |
| Model that finds the boxes | `src/cxr/detector`, `src/cxr/api/detector.py` | **RT-DETRv2, both halves, in the app** as `rtdetrv2-r50-fold0-fold1-20261229`. mAP50 0.348 (gate 0.20), see `comparison.md`. MM Grounding DINO Tiny (0.202, `grounding.md`) stays stored as `mm-gdino-t-fold0-fold1-20261229` |
| MedGemma 1.5 4B | `src/cxr/vlm`, `src/cxr/api/answerer.py`, `data/vlm` | In the app as published, 4 bits, tested. Not fine-tuned. Switching: `models.md` |
| GitHub | https://github.com/Gimerbone/RadGround (public) | Commit and push after every finished step. `scripts/safe_to_push.py` runs before every push |
| RunPod | `scripts/runpod`, `runpod.md` | Nothing is running or stored there. Balance USD 3.03 on 29 December, of which USD 2 is the reserve |

## Waiting for the owner

1. Whether to train RT-DETRv2 further for the rare findings: free on the laptop, about 3.5 hours for 10 epochs of one half.
2. Is `../Qwen 2B FT` (Qwen3.5-2B-MedVL, fine-tuned on Indo-CXR-VQA, text only, about 2 GB) the model the owner remembered, and should it answer instead of MedGemma? It trained on 526 of our 609 `vqa_val` images and on none of `vqa_test`. Otherwise the senior's answer about a MedGemma trained on Indo-CXR-VQA. Needed with it: exact base model, **which images it was trained on** (if our `vqa_val` or `vqa_test` images are among them, our test is not valid for it), prompt and answer format.
3. Answered on 29 December: a detector is approved as well, and it won the comparison.
4. Try the app with real X-rays: drag a DICOM and a folder in from Explorer, check that the patient's right is on the left of the screen, move a box, save, reopen.
5. A doctor sets the priorities in the app ("Atur prioritas") and reads the Indonesian wording.

6. Whether "ada" or "tidak ada" should come from the boxes, with MedGemma only putting it into words. The boxes alone answer yes/no questions better (`models.md`).

## Next steps

1. Further training of RT-DETRv2, if the owner wants it: start from `data/detector/rtdetr-fold0/best.pt` and `rtdetr-fold1/best.pt`, show pictures with rare findings more often (not written yet), and keep the choices on `vqa_val`. Atelectasis (46 training pictures) and pneumothorax (42) may stay out of reach without more data.
2. Afterwards `cxr.detector.compare`, `cxr.detector.release rtdetr-fold0 rtdetr-fold1` and `cxr.vlm.evaluate --boxes app`, to compare with the tables in `comparison.md` and `models.md`.
3. "Cari di foto" in the app, only for the 14 trained findings.
4. MedGemma: measure every new version with `cxr.vlm.evaluate`.
