# Where to continue

Last update: 29 December 2026.

## State

| What | Where | State |
|---|---|---|
| Desktop app, single pictures and batch review | `release/Asisten Rontgen.exe`, `app/` | Finished and tested on synthetic pictures |
| Local service | `src/cxr/api` | Finished and tested |
| Model that finds the boxes | `src/cxr/detector`, `src/cxr/api/detector.py` | Switched to MM Grounding DINO Tiny and tested. **Not trained yet**, see `grounding.md` |
| RunPod | `scripts/runpod`, `runpod.md` | Scripts ready, upload packed in `data/upload`. Nothing created, nothing spent |

## Waiting for the owner

1. RunPod is **on hold** (owner, 29 December 2026). The baseline is measured, see `grounding.md`. Before anything paid: show balance, plan and prices again and wait for one yes.
2. Is `../Qwen 2B FT` (Qwen3.5-2B-MedVL, fine-tuned on Indo-CXR-VQA, text only, about 2 GB) the model the owner remembered, and should it answer instead of MedGemma? It trained on 526 of our 609 `vqa_val` images and on none of `vqa_test`. Otherwise the senior's answer about a MedGemma trained on Indo-CXR-VQA. Needed with it: exact base model, **which images it was trained on** (if our `vqa_val` or `vqa_test` images are among them, our test is not valid for it), prompt and answer format.
3. The exact wording of the grounding requirement. If one model must both answer and draw the boxes, the plan does not meet it.
4. Try the app with real X-rays: drag a DICOM and a folder in from Explorer, check that the patient's right is on the left of the screen, move a box, save, reopen.
5. A doctor sets the priorities in the app ("Atur prioritas") and reads the Indonesian wording.
6. Accept the MedGemma terms on Hugging Face, if not done yet.

## Next steps

1. After the yes: `runpod.md`, step by step. Read balance and stock again first.
2. `uv run --group train python -m cxr.detector.release fold0 fold1`: calibration and threshold on `vqa_val` only. The gate is mAP50 of at least 0.20. After that the app finds the model by itself.
3. "Cari di foto" in the app, only for the 14 trained findings.
4. MedGemma.
