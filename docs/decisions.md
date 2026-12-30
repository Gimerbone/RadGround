# Decisions that depart from the plan

The owner allowed adjustments and was away on 27 December 2026, so these were made without asking. Each can be reversed.

| # | Decision | Reason |
|---|---|---|
| 1 | In Phase 0, nothing that opens DICOMs or `annotations_train.csv` was run | The DUA row was blank then. See the owner's answers below |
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

| 12 | `gt_finding` and `gt_location` are not used for anything | They describe the same lesion in only 40% of abnormal images (audit, item 9) |
| 13 | The 99% box gate is read as a test of coordinates (99.9%, pass). The finding match (40%) is reported next to it, not hidden | The gate exists to prove the coordinate system. The mismatch is in the published data and cannot be fixed here |
| 14 | `vqa_train` and `vqa_val` are split again on the findings that at least 2 radiologists marked. `vqa_test` stays exactly as locked | The first split only knew one published label per image. Nothing had been trained or scored yet |
| 15 | An image that is a near-duplicate of a test image would be left out of training, not moved | Keeps the test set fixed for the comparison with the Qwen project |
| 16 | The abnormal images on disk that are outside the VQA set also train the detector | More examples at no cost. They are in no VQA split |
| 17 | The detector gets 2 folds, as in the plan's minimum version | Fits the credit. `finalise(n_folds=3)` gives 3 if there is budget |
| 18 | The 10% midline rule (8) stays. Side scoring in Phase 5 must report kanan/kiri swaps as errors and "tengah" against a neighbouring side separately, as borderline | The owner noticed "tengah" is inconsistent. On training images, two readers' boxes for one lesion get different sides in 3.7% of 12,107 pairs, never kanan against kiri. 409 of about 445 cases are aortic enlargement, which lies next to the midline. Shares from 5% to 40% gave 1.9% to 4.5%, and the low end only by almost giving up "tengah" |
| 19 | Sides are measured from each patient's own midline, not the picture's centre. It is the line around which the upper chest mirrors best (`cxr/data/midline.py`), and falls back to the centre when the search fails (57 of 6,394 images) | The owner's idea. On all training images the spread (IQR) of aorta positions around the midline falls from 4.2% to 1.7% of the width, and aorta boxes labelled "tengah" from 26% to 9%. It does not make readers agree more: their boxes for one lesion get different sides in 4.1% of pairs (3.7% before), so item 18's scoring rule stays. The API must use the same function |
| 20 | Proposed: train the detector on the owner's RTX 3050 instead of RunPod | Measured 27 December with `cxr.detector.speed`: R50 at 1024 px, batch 2, 200 steps, 0.379 s per image, peak 4.54 GB. Batch 4 runs out of memory. One pass over both folds (5,174 images) takes about 33 minutes, so 12 passes take about 6.5 hours and 24 about 13, before validation and augmentation. The card ran at 85 to 88 C with some thermal slowdown. Needs checkpoints and resume. How many passes are needed is not known yet |
| 21 | The desktop app (Tauri) is the main product, on the owner's word. It starts a local Python service itself (`src/cxr/api`, interface in `app/API.md`) | The handoff expected only an API with a Next.js and Go front end. Opening DICOMs needs Python, and a doctor should not have to start a service |
| 22 | The doctor's boxes are saved as their own version, one new file per save in `data/reviews`, next to an untouched copy of the detector's result | Keeps the AI's version for comparison and makes every change traceable. Files are named by the hash of the X-ray, never by patient |
| 23 | The app warns when a DICOM's `PatientOrientation` says the picture is mirrored, or when it is not a frontal chest X-ray | Left and right would silently be swapped. 160 real files read without a failure or a warning |
| 24 | The detector trains on boxes that at least 2 radiologists drew, and batch norm stays frozen | Same rule as the questions (6). Two images per step are too few to estimate batch statistics |
| 25 | A batch is ordered by what the detector finds and how sure it is. A doctor can mark findings as high, medium or low priority in the app; nothing is marked in advance | The data has no severity labels. Any preset would be invented medical advice |
| 26 | Confidence shown in the app = share of such boxes that were right on `vqa_val`: one curve for all findings plus a held-back shift per finding | Calibrating each finding alone is impossible: five validation images show a pneumothorax. The numbers reported for it come from images left out of the fit |
| 27 | Starting rule for the threshold: the lowest one with at most 0.5 false boxes per image and a box on at most 20% of normal images, on `vqa_val` (`cxr.detector.release`) | One false box per image, as in the handoff's metric, would mark most normal X-rays and make a ranked batch useless. To be confirmed when real validation results exist |
| 28 | In a batch, a case is placed by its most urgent finding and that finding's own score. Files that cannot be read or are not frontal chest X-rays stand on top as "perlu dicek manual" | Otherwise a sure but harmless finding would lift a case with a doubtful urgent one above a case where the urgent finding is sure |
| 29 | Every saved review records the detector version | Later nobody could tell which version the doctor corrected |
| 30 | A visual grounding model (MM Grounding DINO Tiny) replaces the RT-DETRv2 detector. Plan in `grounding.md` | The owner said on 29 December 2026 that the app is required to use one. RT-DETRv2 takes no text, so it is not one. Items 17, 24, 26 and 27 stay; the times in 20 no longer apply |
| 31 | MedGemma still writes no coordinates | Fine-tuned MedGemma found 9% of the boxes in the VinDr-CXR-VQA paper. Two separate models also make a disagreement visible |
| 32 | The app will search only for the 14 trained findings | For any other word the boxes are untested, but would look just as sure |
| 33 | The grounding model trains on RunPod, not on the laptop | The owner's choice on 29 December 2026. MedGemma waits for the senior's answer |
| 34 | The text part of the grounding model stays frozen. Half of the training questions name all 14 findings, a quarter one finding, a quarter a finding with a place | 14 fixed names are too little to train a language model on. Questions about absent findings teach it to draw nothing |
| 35 | Two faults of transformers 5.27.1 are corrected in `cxr/detector/model.py` instead of changing the library version | See `grounding.md`. Both have a test, so an update of the library shows whether they are still needed |
| 36 | The automatic stop is proven on a small pod without a card, and the training pod uses its own disk instead of a network volume | See `runpod.md`. The A40 is scarce, and a stop could lose it |
| 37 | The paid training was on hold until the untrained grounding model was measured | The owner's request on 29 December 2026. Result in `grounding.md`: practically zero, below a blind guess |
| 38 | The training runs on an RTX 4090, 10 epochs per fold instead of 12, in full precision | The owner said "start the training" on 29 December 2026. The A40 was gone. Ten epochs keep the cost near the estimate given to the owner. Rounding makes the learning direction less exact and saves only 8% |
| 39 | The app keeps the paths of the last 20 pictures and of the chosen folder on this computer | Needed for the home screen that the owner asked for on 29 December 2026. File names may hold patient names, so nothing else is stored and the doctor can empty the list. The review screen still hides names |
| 40 | Choosing a folder shows its files first. "Tinjau N foto" opens them all as a list | Before, the AI started on the whole folder at once |
| 41 | Both models are in the app before any training, with a warning, as versions that can be switched | The owner's request on 29 December 2026: see how they work in the system, adjust, and switch to the fine-tuned ones later. The untrained grounding model shows raw scores from 0.30, which mean nothing |
| 42 | MedGemma runs through transformers in 4 bits, not through llama.cpp | A LoRA training can be used as it comes, with the same rounding and prompt as in training |
| 43 | The answer is started for the model with `{"status":` | MedGemma as published otherwise writes a list of objects, and every answer was invalid. Invalid text is still never repaired |
| 44 | The code is public at github.com/Gimerbone/RadGround. A check runs before every push, and commits use GitHub's no-reply address | The owner's request on 29 December 2026. No X-ray data, image IDs or secrets may be published |
| 45 | An answer whose status and words say the opposite is flagged, and the app shows "Tidak jelas" instead of a big "Ada" | Seen with MedGemma as published: "ada" above "Tidak ada kelainan yang terlihat". The checker compared answers only with the boxes |
| 46 | mAP50 is reported with duplicates joined, as the app shows the boxes, and the raw number next to it | See `grounding.md`. The joining and its limit (IoU 0.55) were fixed before the training |
| 47 | The app uses both trained halves together, although they pass the gate only just (0.202, 95% range 0.185 to 0.236) | Better than fold 0 alone on the same pictures, by 0.004 to 0.026. The price is time: about 14 s instead of 8 s per picture when MedGemma holds the card |
| 48 | RT-DETRv2 is back as a second model that finds the boxes, next to the grounding model. Both use the same code for training, scoring and the app | The owner proposed the detector and got approval on 29 December 2026, and asked for a comparison. This lifts item 30's exclusion of a model without text |
| 49 | Same pictures, 10 epochs and learning rates for both; the rule for choosing was written before the detector had a result | See `comparison.md`. Otherwise the result could shape the rule |
| 50 | The detector trains on the laptop in exact numbers | Free, about 8 hours for both halves. Rounded numbers would save 2 hours, but the other model did not use them |
| 51 | **RT-DETRv2 finds the boxes in the app** (`rtdetrv2-r50-fold0-fold1-20261229`). Grounding DINO stays stored and can be switched back | mAP50 0.348 against 0.202, 95% range of the difference +0.109 to +0.181, so rule 2 of `comparison.md` decides. All four halves together: 0.344, no gain |
| 52 | The box model stays on the graphics card next to MedGemma and leaves only when an answer does not get enough room | It needs 0.6 GB instead of 2.8. The old rule moved it to the processor at the first question, until a restart |
| 53 | The 95% ranges match the boxes once and reuse that in every draw | Same numbers (tested). The old way had not finished after 10 minutes, the new one takes about 2 |
| 54 | **The boxes decide "ada" or "tidak ada", and MedGemma only gives the reason** (owner, 30 December 2026) | On 400 validation questions the boxes reach 0.80 and MedGemma 0.70 (`models.md`). This changes section 3 of the handoff, where MedGemma answers and the checker compares |
| 55 | The headings are "Ditemukan", "Tidak ditemukan" and "Tidak bisa dinilai" | The app never says that something is not there. Below 1 in 5 pictures found, "no box" says nothing: ILD, thickening, consolidation, atelectasis, calcification, pneumothorax, "other lesion" |
| 56 | Only findings are decided by boxes. Other questions stay with MedGemma and always carry a warning | The boxes know 14 findings. Before, an answer about broken ribs was flagged as if the boxes disagreed |
| 57 | How often each finding is found is counted on 5,174 pictures that the counting half never saw, not on the 609 validation pictures | Ten times as many, and they chose nothing. The validation pictures made ILD (43% against 16%) and thickening (22% against 15%) look better |
| 58 | The **ready-made** TorchXRayVision does not go into the app | It notices less than the box model's own weak boxes for every finding but pneumothorax (`second_opinion.md`) |
| 59 | Its 512-pixel weights are never used | Trained on VinDr-CXR, perhaps on our locked test pictures |
| 60 | A small classifier on top of RAD-DINO or MedSigLIP was tested, both asked for by the owner | Both notice more than twice as many missed findings as weak boxes. The earlier "a classifier adds nothing" was true only for the ready-made one |
| 61 | **RAD-DINO goes into the app** as "Mungkin ada", and its scores are shown (owner, 30 December 2026). Hints at 1% false alarms | Nearly as good as together with MedSigLIP, faster, smaller, MIT licence. At 5% false alarms most hints for rare findings would be wrong |
| 62 | Its score decides alone, without the weak box | Otherwise a number would be on the screen that is not the one that decides. Cost: `second_opinion.md` |
| 63 | A hint is "tidak_yakin" with the reason `possible` in the answer format, not a fourth status | MedGemma's format stays as it is, and it cannot answer "mungkin ada" by itself |
| 64 | In the case list, pictures with only a hint stand after those with a box and before those without anything | Nobody has said how urgent a hint is. The doctor's priorities still apply only to boxes |
| 65 | "Tidak bisa dinilai" keeps its rule from the boxes alone | With hints, 33 of 47 missed pneumothoraces are noticed, so "tidak ditemukan" would be possible for more findings. That is for a doctor to decide |
| 66 | The models load as soon as the app opens (owner, 30 December 2026): boxes, then classification, then MedGemma | Nobody waits for them later. The cost: about 4 GB of the graphics card is taken while the app is open, also without a question. If it was too full for MedGemma, nothing is said until somebody asks |
| 67 | MedGemma is stopped as soon as its answer is complete | As published it often writes the same answer twice. That took seconds, and the checker threw the doubled text away and asked again |
| 68 | MedGemma's own image reader is not used for hints | Alone it notices a little less than RAD-DINO, together only 6% more, and hints would have to wait for MedGemma to load (`second_opinion.md`) |
| 69 | **Any question may be asked** (owner, 30 December 2026). What is not about the 14 findings gets up to three plain sentences by MedGemma, without "ada" or "tidak ada" | A status only makes sense for something that can be present. "Organ apa...?" has none |
| 70 | "Kelainan" in a question is for the boxes only if every other word is known | The blood fat question has that word too and was answered with boxes. A missing word costs little: MedGemma answers, and the app says so |
| 71 | Questions about one region count only its findings, and name the others | "Kelainan pada parenkim?" was answered with a large heart. Calcification and "other lesion" count as lung: a box too many is seen, one left out is not. A doctor should check the lists |
| 72 | Every free answer carries the line "Bisa salah", the amber warning only some | MedGemma's general knowledge has mistakes that no code can notice. If every answer were amber, nobody would look at the amber ones |
| 73 | `/analyze` no longer repeats MedGemma's answer in `vlm` | It was the same text twice, and a free answer does not have that form |
| 74 | Free questions carry a line of textbook anatomy | MedGemma put the lungs in the middle of the chest in half of the answers to the owner's own example. With the line it named the heart every time (`models.md`) |

## Owner's answers

The owner looked at overlays on 27 December 2026 (asked for at least the first five) and found boxes and left/right right enough, with "tengah" inconsistent near the middle. The owner is not a radiologist; this checks the drawing, not the diagnoses.

On 27 December 2026 the owner confirmed in chat that PhysioNet access is approved and the DUA is signed, and that the supervisor or PhysioNet accepts processing on RunPod Secure Cloud GPUs. The owner asked Claude to record both in `configs/gates.yaml`. Any later change to that file is again the owner's.

## Proposals that need the owner

- **Data centre and cards.** Train the detector on an RTX A5000 (24 GB, USD 0.27/h) and use the A40 (48 GB, USD 0.59/h) only for MedGemma. EU-SE-1 had both, and also the A6000, early on 27 December. By 07:38 the A5000 was out of stock everywhere, so the A40 may have to do both. Whether the detector fits in 24 GB must be shown by the smoke run.
- **Volume size.** Start `cxr-vol` smaller than 50 GB. A volume can grow but never shrink. Decide after the PNGs have been measured.
- **`tidak_yakin`.** Nothing in the data teaches this status. One option is a small, capped share of findings marked by 1 of 3 radiologists.
