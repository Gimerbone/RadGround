# Where to continue

Last update: 29 December 2026.

## State

| What | Where | State |
|---|---|---|
| Desktop app, single pictures and batch review | `release/Asisten Rontgen.exe`, `app/` | Finished and tested on synthetic pictures. Home screen with recent files, folder and search since 29 December |
| Local service | `src/cxr/api` | Finished and tested |
| Model that finds the boxes | `src/cxr/detector`, `src/cxr/api/detector.py` | MM Grounding DINO Tiny, both halves trained and in the app as `mm-gdino-t-fold0-fold1-20261229`. mAP50 0.202 (gate 0.20), see `grounding.md`. **RT-DETRv2 is training on the laptop to be compared with it**, see `comparison.md` |
| MedGemma 1.5 4B | `src/cxr/vlm`, `src/cxr/api/answerer.py`, `data/vlm` | In the app as published, 4 bits, tested. Not fine-tuned. Switching: `models.md` |
| GitHub | https://github.com/Gimerbone/RadGround (public) | Commit and push after every finished step. `scripts/safe_to_push.py` runs before every push |
| RunPod | `scripts/runpod`, `runpod.md` | Nothing is running or stored there. Balance USD 3.03 on 29 December, of which USD 2 is the reserve |

## Waiting for the owner

1. Whether to train the grounding model further, and where: free on the laptop (about 75 minutes per epoch and half) or on RunPod (about USD 1.50 for 10 epochs of one half on an RTX 4090, so both halves need more credit).
2. Is `../Qwen 2B FT` (Qwen3.5-2B-MedVL, fine-tuned on Indo-CXR-VQA, text only, about 2 GB) the model the owner remembered, and should it answer instead of MedGemma? It trained on 526 of our 609 `vqa_val` images and on none of `vqa_test`. Otherwise the senior's answer about a MedGemma trained on Indo-CXR-VQA. Needed with it: exact base model, **which images it was trained on** (if our `vqa_val` or `vqa_test` images are among them, our test is not valid for it), prompt and answer format.
3. Answered in part on 29 December: a detector is approved as well.
4. Try the app with real X-rays: drag a DICOM and a folder in from Explorer, check that the patient's right is on the left of the screen, move a box, save, reopen.
5. A doctor sets the priorities in the app ("Atur prioritas") and reads the Indonesian wording.

## Next steps

0. **First:** finish the RT-DETRv2 training, compare, and put the better one into the app. Commands and rules: `comparison.md`.
1. Further training of the grounding model, if the owner wants it: start from `data/detector/fold0/best.pt` and `fold1/best.pt`, show pictures with rare findings more often (not written yet), and keep the choices on `vqa_val`. The optimiser states were not kept.
2. Afterwards `cxr.detector.release fold0 fold1` and `cxr.vlm.evaluate --boxes app`, to compare with the tables in `grounding.md` and `models.md`.
3. "Cari di foto" in the app, only for the 14 trained findings.
4. MedGemma: measure every new version with `cxr.vlm.evaluate`.
