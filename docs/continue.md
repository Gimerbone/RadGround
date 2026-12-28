# Where to continue

Last update: 29 December 2026.

## State

| What | Where | State |
|---|---|---|
| Desktop app, single pictures and batch review | `release/Asisten Rontgen.exe`, `app/` | Finished and tested on synthetic pictures |
| Local service | `src/cxr/api` | Finished and tested |
| Detector: training, calibration, connection to the app | `src/cxr/detector`, `src/cxr/api/detector.py` | Code tested. The long run has **not** started |
| RunPod | | Nothing created, nothing spent |

## Waiting for the owner

1. **The word to start the long detector training** (about 6.5 h plus validation, laptop left alone, plugged in, lid open).
2. Try the app with real X-rays: drag a DICOM and a folder in from Explorer, check that the patient's right is on the left of the screen, move a box, save, reopen.
3. A doctor sets the priorities in the app ("Atur prioritas") and reads the Indonesian wording.
4. Accept the MedGemma terms on Hugging Face, if not done yet.

## Next steps

1. Training: `uv run --group train python -m cxr.detector.train --fold 0`, then `--fold 1`. Ctrl+C or a file `data/detector/STOP` stops it; the same command continues it.
2. `uv run --group train python -m cxr.detector.release fold0` (later `fold0 fold1`): calibration and threshold on `vqa_val` only. After that the app finds the detector by itself.
3. MedGemma on RunPod: show balance, plan and prices first, and wait for one yes.
