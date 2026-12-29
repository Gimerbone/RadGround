# Status: 29 December 2026

**Phase 1 has run on the real data. All three gate conditions pass.**

## Phase 1 gate

| Condition | Result |
|---|---|
| Box match at least 99% | **Pass for coordinates:** 4,111 of 4,115 (99.9%). Only 40% also carry the right finding name. That fault is in the published data (`data_audit.md`, item 9), and this project does not use those columns |
| No image in two splits | **Pass.** No near-duplicates among 6,394 images either. VinDr-CXR gives no patient IDs, so two different X-rays of one person cannot be ruled out |
| Owner confirms overlays and left/right | **Pass.** The owner found boxes and left/right right enough. "Tengah" is borderline near the midline (`decisions.md`, 18). Claude has not looked at the pictures and must not |

## Phase 1 results

| Step | Result |
|---|---|
| Inventory | 6,394 DICOMs, all readable. All 6,115 VQA images are there, plus 279 extra abnormal ones |
| Conversion | 6,394 PNGs, 0 failures, 2.6 GB, longest side 1,024. Originals untouched. In a sample of 3,000, over 99.7% show a bright centre and dark lungs, for normal and inverted DICOMs alike |
| Readers | 3 per image. 2,000 images are normal for all three |
| Patient midline | Estimated for every image, because bodies are up to about 5% off-centre (`decisions.md`, 19). The owner's 20 overlays were redrawn with it |
| Left/right rule | Heart and aorta boxes lie on the patient's left in 96% of images, as they should |
| Question leak test | On the rebuilt training questions the answer can no longer be guessed: balanced accuracy 0.48 to 0.50 in both languages (0.88 before) |

Images where at least 2 of 3 radiologists marked the finding:

| Finding | vqa_train | vqa_val | vqa_test | extra, detector only |
|---|---|---|---|---|
| **All images** | 4,895 | 609 | 611 | 279 |
| Normal | 1,598 | 201 | 201 | 0 |
| Aortic enlargement | 1,745 | 218 | 229 | 154 |
| Atelectasis | 46 | 6 | 5 | 5 |
| Calcification | 119 | 15 | 21 | 22 |
| Cardiomegaly | 1,370 | 171 | 170 | 106 |
| Consolidation | 93 | 12 | 7 | 9 |
| ILD | 113 | 14 | 15 | 10 |
| Infiltration | 187 | 23 | 19 | 16 |
| Lung Opacity | 396 | 49 | 49 | 53 |
| Nodule/Mass | 294 | 37 | 40 | 34 |
| Other lesion | 278 | 35 | 28 | 21 |
| Pleural effusion | 453 | 57 | 63 | 61 |
| Pleural thickening | 637 | 79 | 85 | 81 |
| Pneumothorax | 42 | 5 | 6 | 5 |
| Pulmonary fibrosis | 745 | 93 | 98 | 81 |

**Weak spot:** 7 of 14 findings have fewer than 30 test images. For Atelectasis (5), Pneumothorax (6) and Consolidation (7), no per-class score will mean much. The official VinDr-CXR test set is still the most useful extra download.

## Desktop app (main focus since 27 December 2026)

- **Works:** opening DICOM, PNG and JPEG; DICOM details in a closed side panel; drawing, moving, resizing and renaming boxes; undo; saving drafts and finished reviews next to the AI's untouched version.
- **Run it:** `release/Asisten Rontgen.exe` (not in Git; built with `npm run tauri build -- --no-bundle` in `app/`). It starts the Python service itself.
- **Checked with:** Python tests, app unit tests, native tests, and end-to-end runs in the browser and in the built app, all on synthetic pictures. 160 real DICOMs went through the reader without a failure (totals only).
- **Home screen** (asked for on 29 December): recently opened files, the files of a chosen folder, and a search bar. Checked with the real Windows dialogs and across a restart.
- **Not checked:** dragging a file in from Windows Explorer, a real X-ray in the window (only the owner may look), other computers.
- **Both models work in the app since 29 December, untrained:** boxes, and questions with answers. The app says that they are untrained. Switching to trained versions: `models.md`.
- **Batch review works:** a folder or several files become a list. The AI checks them in the background, and the list is ordered by the priorities a doctor set, then by score. Nothing is preset. Checked with 40 synthetic patients and with 500 small pictures.
- **Ready for the detector:** after training, `cxr.detector.release` calibrates it and the app uses it. With untrained full-size models: 0.35 s per picture for two folds on the RTX 3050, about 3 s on the processor, 14 s for the first picture.

## Next: Phase 2, changed on 29 December 2026

**The app must use a visual grounding model, so MM Grounding DINO Tiny replaces RT-DETRv2.** Reasons, measurements and training recipe: `grounding.md`.

1. **Done, free:** training, calibration and the service use the grounding model. The learning check and its result are in `grounding.md`.
2. **Running since 29 December, 03:22 UTC, after the owner's yes:** both folds on RunPod, 10 epochs each. Costs: `spend.md`. Steps and safety: `runpod.md`.
3. Then, free: `cxr.detector.release fold0 fold1` for calibration and threshold on `vqa_val`, and **Cari di foto** in the app.
4. MedGemma 1.5 4B as published is in the app (`models.md`). For a trained one the owner asks a senior for a model already trained on Indo-CXR-VQA. Otherwise the untrained model, or more credit.

The RunPod secret `hf_token` exists. The owner has accepted the MedGemma terms on Hugging Face (checked on 29 December).

## Not started

Calibration on real results, "Cari di foto" and fine-tuning MedGemma.
