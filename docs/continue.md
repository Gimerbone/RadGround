# Where to continue

Last update: 29 December 2026.

## State

| What | Where | State |
|---|---|---|
| Desktop app, single pictures and batch review | `release/Asisten Rontgen.exe`, `app/` | Finished and tested on synthetic pictures |
| Local service | `src/cxr/api` | Finished and tested |
| Model that finds the boxes | `src/cxr/detector`, `src/cxr/api/detector.py` | Code tested with RT-DETRv2. **To be switched to a visual grounding model, see `grounding.md`** |
| RunPod | | Nothing created, nothing spent |

## Waiting for the owner

1. Yes to downloading MM Grounding DINO Tiny (692 MB). Later, the word to start its long training (roughly 18 h over several nights, laptop left alone, plugged in, lid open).
2. Try the app with real X-rays: drag a DICOM and a folder in from Explorer, check that the patient's right is on the left of the screen, move a box, save, reopen.
3. A doctor sets the priorities in the app ("Atur prioritas") and reads the Indonesian wording.
4. Accept the MedGemma terms on Hugging Face, if not done yet.

## Next steps

1. Switch to the grounding model: steps 1 to 3 in `grounding.md`. **Do not start the RT-DETRv2 training.**
2. Training: `uv run --group train python -m cxr.detector.train --fold 0`, then `--fold 1`. Ctrl+C or a file `data/detector/STOP` stops it; the same command continues it.
3. `uv run --group train python -m cxr.detector.release fold0` (later `fold0 fold1`): calibration and threshold on `vqa_val` only. After that the app finds the detector by itself.
4. MedGemma on RunPod: show balance, plan and prices first, and wait for one yes.
