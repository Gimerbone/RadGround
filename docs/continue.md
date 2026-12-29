# Where to continue

Last update: 29 December 2026.

## State

| What | Where | State |
|---|---|---|
| Desktop app, single pictures and batch review | `release/Asisten Rontgen.exe`, `app/` | Finished and tested on synthetic pictures. Home screen with recent files, folder and search since 29 December |
| Local service | `src/cxr/api` | Finished and tested |
| Model that finds the boxes | `src/cxr/detector`, `src/cxr/api/detector.py` | MM Grounding DINO Tiny. **In training on RunPod**, see `grounding.md` |
| MedGemma 1.5 4B | `src/cxr/vlm`, `src/cxr/api/answerer.py`, `data/vlm` | In the app as published, 4 bits, tested. Not fine-tuned. Switching: `models.md` |
| GitHub | https://github.com/Gimerbone/RadGround (public) | Commit and push after every finished step. `scripts/safe_to_push.py` runs before every push |
| RunPod | `scripts/runpod`, `runpod.md` | Pod `cxr-ground` (id `5wdku8f14kprr6`, RTX 4090, USD 0.89 per hour) trains both folds. It stops by itself after the job, at the latest on 29 December at 08:00 UTC |

## Waiting for the owner

1. Nothing for the training: the owner said yes on 29 December 2026.
2. Is `../Qwen 2B FT` (Qwen3.5-2B-MedVL, fine-tuned on Indo-CXR-VQA, text only, about 2 GB) the model the owner remembered, and should it answer instead of MedGemma? It trained on 526 of our 609 `vqa_val` images and on none of `vqa_test`. Otherwise the senior's answer about a MedGemma trained on Indo-CXR-VQA. Needed with it: exact base model, **which images it was trained on** (if our `vqa_val` or `vqa_test` images are among them, our test is not valid for it), prompt and answer format.
3. The exact wording of the grounding requirement. If one model must both answer and draw the boxes, the plan does not meet it.
4. Try the app with real X-rays: drag a DICOM and a folder in from Explorer, check that the patient's right is on the left of the screen, move a box, save, reopen.
5. A doctor sets the priorities in the app ("Atur prioritas") and reads the Indonesian wording.

## Next steps

1. Results come to `data/detector/fold0` and `fold1` through `scripts/runpod/collect.sh <fold> <address> <port>`. If the laptop was off when the job ended, they are on the stopped pod's `/workspace/detector`: start the pod, copy, compare checksums. Then delete the pod (a stopped one still costs a little) and complete `spend.md`.
2. `uv run --group train python -m cxr.detector.release fold0 fold1`: calibration and threshold on `vqa_val` only. The gate is mAP50 of at least 0.20. After that the app finds the model by itself.
3. "Cari di foto" in the app, only for the 14 trained findings.
4. MedGemma: measure every new version with `cxr.vlm.evaluate`.
