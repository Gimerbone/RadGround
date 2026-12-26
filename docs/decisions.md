# Decisions that depart from the plan

The owner allowed adjustments and was away on 27 December 2026, so these were made without asking. Each can be reversed.

| # | Decision | Reason |
|---|---|---|
| 1 | Nothing that opens DICOMs or `annotations_train.csv` was run, including the inventory | The DUA row is blank. `configs/gates.yaml` enforces this in code, and only the owner may edit it |
| 2 | `vqa_test` is the 611-image test split of the earlier Qwen project | Its class balance is close to an ideal 10%, and it allows a comparison with that model on images neither has trained on. Aggregate Qwen scores on it have been seen before; no choice in this project used them |
| 3 | `vqa_val` was stratified afresh | The earlier validation split had 1 Pneumothorax image |
| 4 | Side and zone words always come from boxes | The published text contradicts itself (audit, item 8) |
| 5 | `alasan` is built from facts in the boxes, not from the published reasons | Those are unverified LLM text and carry the side errors |
| 6 | "Ada" needs at least 2 of 3 radiologists. A finding marked by only 1 becomes neither "ada" nor "tidak ada" | Avoids teaching either answer on disputed findings. `min_readers` in `BuildConfig`. To be checked against real counts in Phase 1 |
| 7 | "Ada" and "tidak ada" are balanced per finding, not only overall | The finding's name alone predicted the answer (0.71) |
| 8 | A box counts as spanning the midline only if at least 10% of its width is on each side | The picture's midline is only roughly the patient's |
| 9 | Checker: "ada" without a usable citation, although the detector did find the class, is flagged "perlu ditinjau" | The plan's text, "lokasi tidak ditemukan detektor", would be false there |
| 10 | Checker: a side named in the answer that no cited box supports is flagged "perlu ditinjau" | The plan asks for a flag whenever text and detector disagree, and side errors are the known weakness |
| 11 | Local files are used, not the published dataset | They hold corrections that were never published |

## Proposals that need the owner

- **Data centre and cards.** Train the detector on an RTX A5000 (24 GB, USD 0.27/h) and use the A40 (48 GB, USD 0.59/h) only for MedGemma. EU-SE-1 had both, and also the A6000, on 27 December. Whether the detector fits in 24 GB must be shown by the smoke run.
- **Volume size.** Start `cxr-vol` smaller than 50 GB. A volume can grow but never shrink. Decide after the PNGs have been measured.
- **`tidak_yakin`.** Nothing in the data teaches this status. One option is a small, capped share of findings marked by 1 of 3 radiologists.
