# Status: 27 December 2026

**Phase 0 is done except for the DICOM inventory and the owner's answers. Phase 1 code is ready but has not run on real data.**

## The owner needs to answer

1. **Is the PhysioNet DUA for VinDr-CXR signed and access approved?** If yes, set `dua_signed: true` in `configs/gates.yaml`. Phase 1 can then run.
2. **Has the supervisor or PhysioNet confirmed that rented cloud GPUs are acceptable?** If yes, set `cloud_processing_ok: true`. This is only needed for Phase 2.

Before Phase 2, the owner also creates the RunPod secret `hf_token` (it does not exist yet) and accepts the MedGemma terms on Hugging Face.

## What was found on this computer

| Item | State |
|---|---|
| DICOM folder | 6,394 files (4,394 + 2,000), 72.8 GB. Not opened |
| `annotations_train.csv` | Found in the translation project. Not opened |
| `image_labels_train.csv` | Not found. Not needed for boxes |
| Official test set | Not found. The most useful extra download: `vqa_test` has fewer than 30 images, by its one published label, for 8 of 14 findings |

## Next, once the DUA is confirmed

```
uv run python -m cxr.data.phase1 inventory
uv run python -m cxr.data.phase1 labels
uv run python -m cxr.data.phase1 convert
uv run python -m cxr.data.phase1 duplicates
uv run python -m cxr.data.phase1 overlays
```

## Not started

Detector training, MedGemma runs, calibration, the API and the RunPod scripts.
