# Status: 30 December 2026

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
- **Run it:** `release/RadGround.exe` (not in Git; built with `uv run python scripts/build_release.py`, and on GitHub under Releases since 1.0.0). It starts the Python service itself.
- **Checked with:** Python tests, app unit tests, native tests, and end-to-end runs in the browser and in the built app, all on synthetic pictures. 160 real DICOMs went through the reader without a failure (totals only).
- **Home screen** (asked for on 29 December): recently opened files, the files of a chosen folder, and a search bar. Checked with the real Windows dialogs and across a restart.
- **Not checked:** dragging a file in from Windows Explorer, a real X-ray in the window (only the owner may look), other computers.
- **Boxes and answers work in the app since 29 December.** The boxes come from RT-DETRv2 (both halves), which replaced Grounding DINO the same evening. Switching versions: `models.md`.
- **The boxes answer, MedGemma explains (30 December).** "Ditemukan" or "Tidak ditemukan" comes from the boxes, with how often the box model finds that finding at all. Where a missing box says nothing, the app shows "Tidak bisa dinilai". MedGemma as published adds the reason. Why: `models.md`.
- **One answer without contradictions (30 December).** One heading and one paragraph, without the names of models. What MedGemma says against the boxes is left out before the answer is shown (`models.md`, `decisions.md` 75 to 78).
- **Colours and questions about a box (30 December).** Each kind of finding has its own colour. A doctor can click a box, or write "kotak 2", and ask about it, also about a box they drew themselves.
- **Suggested questions (30 December).** Labels below the question field that follow the photo and what was asked already (`decisions.md` 83 and 84).
- **A second opinion on the whole picture (30 December).** A small classifier on RAD-DINO gives a score for all 14 findings. Where it suspects something without a box, the app says "Mungkin ada". On the validation questions, wrong "tidak ditemukan" fell from 344 to 240. Details and limits: `second_opinion.md`.
- **Any question can be asked (30 December).** Questions about findings, also in one region ("parenkim paru kanan"), are answered from the boxes. For everything else MedGemma writes up to three sentences of its own, always marked as not from the boxes and possibly wrong. Tests and limits: `models.md`.
- **The photo in words (30 December, evening).** "Deskripsi foto" above the findings describes lungs, pleura, heart and bones. Questions the boxes cannot answer ("Apakah ada pneumonia?") now get what MedGemma sees itself, as an impression to be confirmed (`models.md`, `decisions.md` 87 to 89).
- **Batch review works:** a folder or several files become a list. The AI checks them in the background, and the list is ordered by the priorities a doctor set, then by score. Nothing is preset. Checked with 40 synthetic patients and with 500 small pictures.
- **Speed on the RTX 3050:** the models load when the app opens (about 17 s). Then 1.8 s for the first picture, about half a second for the next ones, and 3 to 4 s per answer. All three models fit on the card together. Details: `models.md`.

## Phase 2: the model that finds the boxes

**Result, 29 December 2026: RT-DETRv2 reaches mAP50 0.348 (95% range 0.318 to 0.398; gate 0.20) and is in the app.** Grounding DINO reached 0.202 on the same pictures. Details, each finding and the weak spots: `comparison.md`. Still never or hardly ever found: atelectasis, pneumothorax, calcification and "other lesion". A small classifier on RAD-DINO notices 163 of 536 such missed cases at 1% false alarms (weak boxes: 54). It is in the app since 30 December (`second_opinion.md`).

How it came to this:

**In the morning of 29 December the app had to use a visual grounding model, so MM Grounding DINO Tiny replaced RT-DETRv2.** Reasons, measurements and training recipe: `grounding.md`.

1. **Done, free:** training, calibration and the service use the grounding model. The learning check and its result are in `grounding.md`.
2. **Done on 29 December for USD 3.56:** both folds on RunPod, 10 epochs each. **mAP50 0.202 against a gate of 0.20, so it passes only just** (95% range 0.185 to 0.236). Heart and aorta are found reliably; atelectasis, consolidation and pneumothorax never. Details: `grounding.md`.
3. Calibrated and in the app until the evening. It stays stored and can be switched back.
4. MedGemma 1.5 4B as published is in the app (`models.md`). For a trained one the owner asks a senior for a model already trained on Indo-CXR-VQA. Otherwise the untrained model, or more credit.

The RunPod secret `hf_token` exists. The owner has accepted the MedGemma terms on Hugging Face (checked on 29 December).

**In the afternoon** the owner got a detector approved too. RT-DETRv2 trained on the laptop for 7 hours, free, and won the comparison.

**MedGemma does not profit from the better boxes** (balanced accuracy 0.68 on 60 yes/no questions, 0.70 before). The boxes alone answer the same questions with 0.73: `models.md`.

## Not started

"Cari di foto", training with rare findings shown more often, and fine-tuning MedGemma. The test pictures (`vqa_test`) are still locked.
