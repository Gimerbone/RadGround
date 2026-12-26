# Handoff: Indonesian chest X-ray assistant with MedGemma

You are Claude Code. This file is the full plan. Read all of it before you act. The owner is Softcase.

Facts below were checked on 27 Dec 2026. Library APIs, model IDs and prices move, so check current docs before you write code that depends on them.

---

## 0. Owner fills this in first

| Item | Value |
|---|---|
| RunPod budget | **No set cap.** Use the credit already in the account. If it runs short, the owner can add **USD 10** |
| PhysioNet credentialed access to VinDr-CXR approved, DUA signed | yes / no |
| Indo-CXR-VQA with its DICOM images | **Already prepared by the owner.** Folder path: ____ |
| `annotations_train.csv` and `image_labels_train.csv` from VinDr-CXR | have / need to download. Path: ____ |
| Official VinDr-CXR test set (3,000 DICOMs + its annotation CSVs) | have / do not have |
| Supervisor or PhysioNet has confirmed that processing on rented cloud GPUs is acceptable | yes / no |
| Terms accepted on Hugging Face for `google/medgemma-1.5-4b-it` and `google/medgemma-2-E4B-it` | yes / no |
| Senior's permission to reuse code or weights, and how to credit | not yet asked |

If the DUA row is not "yes", do only the text audit and code in Phase 0. If only the cloud row is not "yes", do Phases 0 and 1 locally, then stop and tell the owner.

## 1. Goal

A research prototype that takes a frontal chest X-ray and a question in Indonesian, and returns:

1. an answer and a short reason in Indonesian,
2. zero or more boxes, each one drawn by a detector and cited by the answer,
3. a visible flag whenever the text and the detector disagree.

**Done means:** a detector and a MedGemma adapter evaluated once on locked test sets, an inference API that follows the contracts in section 3, a results report, and no RunPod compute left running.

**Not in scope:** the web front end, clinical deployment, publishing weights or data.

## 2. Hard rules

These override anything later in this file. Copy this section into `CLAUDE.md` in the repo root as your first action, so it survives new sessions.

### Data
- VinDr-CXR is credentialed PhysioNet data, licensed for scientific research only. Access may not be shared.
- **Never bring VinDr-CXR content into your own context.** Do not open, view or describe its images or overlays. Do not print rows from its annotation CSVs. Whatever you read goes to an external model provider. Work through scripts that print only aggregates: counts, shapes, metrics, histograms.
- When a picture has to be checked by eye, save it on the volume and ask the owner to look.
- Rows of the owner's `Softcase/Indo-CXR-VQA` and of `Dangindev/VinDR-CXR-VQA` may be read as text. Both are released as CC BY 4.0 annotations. The images are not covered.
- Use RunPod **Secure Cloud** only, never Community Cloud. No VinDr-CXR data in Docker images, Git, Hugging Face, W&B or any hosted tracker. Log to TensorBoard files on the volume.
- Run Claude Code on the owner's computer, not inside the pod.

### Secrets
- Never ask for, print, echo, commit or write down an API key, token or password. Never `cat ~/.runpod/config.toml` or `~/.netrc`.
- The owner signs in to RunPod, creates the Hugging Face token as a RunPod secret, and types PhysioNet credentials themselves if a download is ever needed.

### Money
- The owner has authorised spending the RunPod credit already in the account on this project. There is no separate cap, so **the balance is the limit**.
- Read the balance and the current hourly spend before the first paid resource. If other pods or volumes are already using credit, tell the owner. Do not touch them.
- Before the **first** paid resource, show the balance, the plan it can cover (see "Fitting the balance" in section 5) and the prices, then wait for one yes. After that, go ahead without asking for each pod, and report spend and balance at the end of every phase.
- Base estimates on a timed smoke run (at least 50 steps), not on a guess. Do not start a job that the balance cannot finish with USD 2 to spare.
- If the credit is short, say what is left to do, what it will cost and what USD 10 more would buy. Ask **before** the balance runs low, not after. The owner tops up. Never add funds, change the payment method or turn on auto-pay.
- Every long job gets a maximum runtime and stops its own pod when it finishes or fails. Prove this works on the first pod with a one-minute dummy job.
- Touch only resources whose name starts with `cxr-`. Never change or delete anything else in the account.
- Keep `docs/spend.md`: pod, start, stop, cost, balance after.

### Honesty
- The test sets are opened once, in Phase 5. All choices use validation data.
- Report failures and weak classes as they are. Never tune a threshold on test data.

## 3. Architecture

This replaces the senior's Qwen pipeline. The main idea: **the detector alone decides where, MedGemma explains, and plain code checks that they agree.**

```mermaid
flowchart TD
    A["Chest X-ray"] --> P["Preprocess: 8-bit, pad to square, keep transform"]
    Q["Question in Indonesian"] --> M
    P --> D["Detector: 14 findings, many boxes each"]
    P --> M["MedGemma + LoRA, own image encoder"]
    D --> C["Calibrated scores and thresholds"]
    C --> F["Findings list F1, F2 ... with side and zone"]
    F --> M
    M --> J["JSON: status, jawaban, alasan, temuan_id"]
    F --> V["Consistency checker, plain code"]
    J --> V
    V --> O["Answer + cited boxes + review flag"]
```

### What changed from the senior's design

| Senior's part | Decision | Why |
|---|---|---|
| RAD-DINO + BiomedCLIP into the LLM as 211 tokens | Removed | MedGemma has its own image encoder. A new projector would bypass it |
| Qwen3-0.6B | MedGemma | Owner's decision |
| One box per finding by soft-argmax | Multi-box detector | Averaging two lesions puts the box between them |
| Router that matches disease names | Consistency checker on IDs | Name matching draws a box even when the answer is "no" |
| RAD-DINO at 378 px | 518 px, in the challenger detector only | Matches its training preprocessing and gives small lesions more grid cells |
| Presence head | Kept as an idea | Normal images must be able to return zero boxes |

The senior's code is **not** available and permission is pending. Do not reproduce it from outside sources. Everything here is a fresh implementation.

### Detector

- **D1, primary:** RT-DETRv2 (R50) from Hugging Face `transformers`, fine-tuned at 1024 px, or 800 px if memory is short. Avoid Ultralytics YOLO because its AGPL licence would constrain the app.
- **D2, challenger, only if credit remains after D1:** frozen `microsoft/rad-dino` (MIT) at 518 px, patch tokens (never CLS), simple feature pyramid, anchor-free multi-box head plus a presence head. Do not use `rad-dino-maira-2`: it has a separate Microsoft research licence.
- No horizontal flips in augmentation. They swap the patient's left and right.
- Same data, same split, same metrics for both. The better one on validation goes forward.

### MedGemma

Two candidates. Phase 3 picks one on validation data.

| | `google/medgemma-1.5-4b-it` (default) | `google/medgemma-2-E4B-it` (challenger) |
|---|---|---|
| Image encoder | Medically pre-trained SigLIP | Reported to be the stock Gemma 4 encoder |
| MIMIC-CXR macro F1, top 5 | **89.5** | 86.3 |
| CheXpert macro F1, top 5 | 48.2 | 48.8 |
| Anatomy box IoU | 38.0 | **53.7** |
| Image input | 896 x 896, 256 tokens | up to 1,120 tokens; single 2D images were trained at 1,120, default is 280 |
| `transformers` | 4.50 or later | 5.10.1 or later, 5.15 recommended |

1.5 is the default because the detector already supplies the boxes, so reading the image matters more here than locating things. MedGemma 2 is newer (3 Dec 2026) and must get a fair test. For it, set the image budget to 1,120 tokens. Google evaluated both mainly in English, so neither has a published Indonesian score to rely on.

### Contract A: detector output

```json
{
  "image_id": "…",
  "width": 2336,
  "height": 2836,
  "findings": [
    {
      "id": "F1",
      "label": "Pleural effusion",
      "score": 0.81,
      "box_xyxy_px": [312, 1804, 905, 2410],
      "side": "kanan",
      "zone": "bawah"
    }
  ]
}
```

- `score` is calibrated on validation data.
- `box_xyxy_px` is in original image pixels. Convert only at the edges of the system, with one tested function per direction.
- In the MedGemma prompt, write boxes as `[y0, x0, y1, x1]` scaled 0 to 1000 on the **square-padded** image. That is the convention in Google's MedGemma localisation notebook.
- **`side` is the patient's side.** On a standard frontal X-ray the patient's right is on the left of the picture. Write a unit test for this before anything uses it.
- `zone` is atas, tengah or bawah from the box centre by thirds of the image height. It is approximate, so say so in the docs. Use `side: "tengah"` when the box spans the midline.

### Contract B: MedGemma output

```json
{
  "status": "ada",
  "jawaban": "Ya, tampak efusi pleura di sisi kanan bawah.",
  "alasan": "…",
  "temuan_id": ["F1"]
}
```

- `status` is `ada`, `tidak_ada` or `tidak_yakin`.
- MedGemma never writes coordinates. It only cites IDs it was given.
- Same keys for English questions, with the text in English. The system prompt says to answer in the language of the question.

### Contract C: consistency checker

Deterministic code, no model.

| Case | Shown to the user |
|---|---|
| `ada`, cites valid IDs of the right class | Answer and those boxes |
| `ada`, no valid ID | Answer, no box, flag "lokasi tidak ditemukan detektor" |
| `tidak_ada`, detector is above threshold for the finding asked about | Answer, detector box, flag "perlu ditinjau" |
| `tidak_ada`, detector agrees | Answer, no box |
| `tidak_yakin` | Answer, flag "perlu ditinjau" |
| Unknown ID or invalid JSON | Drop the ID; retry once, then return an error state, never a guess |

Every response carries: "Prototipe riset. Bukan untuk diagnosis. Hasil harus ditinjau dokter."

## 4. Data

### Sources

| Data | Use | Notes |
|---|---|---|
| VinDr-CXR 1.0.0 (PhysioNet) | Images, boxes | 15,000 train images, each read by 3 radiologists; 3,000 test images with 5-radiologist consensus. DICOM |
| `Softcase/Indo-CXR-VQA`, config `noloc` | Indonesian Q&A | 27,991 rows, 6,115 images (4,115 abnormal + 2,000 normal). `gt_finding` and `gt_location` are separate columns |
| `Dangindev/VinDR-CXR-VQA` | English Q&A | 17,597 pairs, 4,394 images. The source of the Indonesian set |

Use `noloc`, not `grounded`. Otherwise MedGemma learns to write coordinates that compete with the detector.

### Images the owner already has

The owner has Indo-CXR-VQA prepared with DICOMs. **Use those. Do not download the training images again.** In Phase 0, run a local script that prints only counts:

- how many of the 6,115 `image_id`s have a DICOM that opens, and how many are missing or broken,
- how many extra VinDr-CXR images are in the folder,
- whether the two training CSVs and the official test set are there.

The CSVs are needed even with the DICOMs. The VQA rows carry one box each and may not list every lesion, and the hard negatives depend on what all 3 radiologists marked.

Pick the data plan from those counts:

| What is there | Data plan |
|---|---|
| Only the 6,115 VQA images | **Compact.** `det_train` = the VQA training images (about 4,900), `det_val` = `vqa_val`, `det_test` = `vqa_test` |
| VQA images + official test set | Compact, but `det_test` = the official 3,000 images. **Preferred** |
| All of VinDr-CXR | The full split table below |

Compact is enough for a prototype and cheaper to train. Its limits go in the results report: about 600 test images if there is no official test set, few examples of rare classes, and fewer normal images than the full set. If the official test set is missing, tell the owner it is the most useful extra download, and let them decide.

### Phase 0 audit of the text data

Run locally on CPU. Write `docs/data_audit.md`. The plan assumes these problems, so confirm or refute each:

1. **Shortcut between normal and abnormal.** All 12,000 negative rows appear to come from normal images. If so, "no" always means "normal X-ray", and the model never learns to say "no pneumothorax" on an abnormal one.
2. **Template leakage.** Negatives are template-generated and positives are translated, so question wording alone may reveal the answer. Train a TF-IDF + logistic regression classifier on the question text of `Is_there` and `Yes_No` rows. If it clearly beats the majority class, the leak is real.
3. **`How_many`.** Project notes say the count is always 1, while the dataset card says genuine multi-finding answers were kept. Measure it.
4. **Single-finding answers.** Each row is tied to one finding. For `What` and `Which`, check whether an image with several findings has incomplete answers.
5. **Rare classes.** The card lists 21 rows for Atelectasis and 49 for Consolidation. Count images, not rows.
6. **Coordinates.** `gt_location` looks like original pixels. Confirm by matching to VinDr-CXR boxes in Phase 1, with a script that prints only the match rate.
7. **Join quality** between the Indonesian and English sets on `image_id` and question order.

### Fixes to build into the training set

- **Hard negatives on abnormal images:** ask about a finding that none of the 3 radiologists marked, answer "tidak ada". Aim for about half of all negatives.
- **Same wording for both answers:** build one bank of question paraphrases and sample it equally for positive and negative rows.
- **Counts:** recompute `How_many` from the fused ground-truth boxes.
- **`What` / `Which`:** where several findings exist, rebuild the answer from the full list of labels.
- **Targets in Contract B form.** `temuan_id` lists detector findings of the same class with IoU of at least 0.3 against ground truth. If the detector missed a real finding, the target stays `ada` with an empty list. If the detector raised a false alarm, the target does not cite it.
- Keep finding names as the dataset writes them. Draft an Indonesian glossary in `docs/glossary.md`, marked "needs radiologist review", and do not apply it until the owner approves.

### Splits

This is the full version. For the compact version, apply the changes in "Images the owner already has".

Split by `image_id`, never by row. The Indonesian and English copies of a question must land in the same split.

| Split | Contents | Used for |
|---|---|---|
| `vqa_test` | 10% of VQA images, stratified by finding | Opened once, Phase 5 |
| `vqa_val` | 10% of VQA images | All MedGemma choices |
| `det_val` | `vqa_val` images + 1,000 other VinDr-CXR train images | All detector choices, calibration, thresholds |
| `det_train` | Remaining VinDr-CXR train images | Detector training, in 3 folds (2 in the minimum plan) |
| `det_test` | Official VinDr-CXR test set, 3,000 images | Opened once, Phase 5 |

- **`vqa_test` images must never be used to train the detector**, because its predictions go into MedGemma's prompt.
- **Out-of-fold predictions:** for MedGemma training rows, use boxes from the fold model that did not see that image. Otherwise MedGemma trains on unrealistically good boxes. For val and test, use the final detector trained on all of `det_train`, or the averaged fold models in the minimum plan.
- Look for near-duplicate images across splits with a perceptual hash. Commit the split files' hashes, not the image IDs.

### Image preparation

- Convert DICOM to 8-bit PNG, longest side 1024 for the detector. Apply the VOI LUT and invert MONOCHROME1. Store the original size.
- **Convert on the owner's computer**, which costs nothing, and upload only the PNGs. Leave the original DICOMs untouched. Drop all DICOM header fields except the original width and height.
- If extra images must be downloaded, stream them: download one DICOM, convert, delete.
- Fuse the 3 radiologists' boxes per class with weighted box fusion. Keep the number of agreeing readers as a column.
- VinDr-CXR has 22 local labels and the VQA set uses 14. Log what happens to the other 8, and never count those images as normal.

## 5. RunPod

### Setup

Owner's steps, in Claude Code:

```bash
claude plugin marketplace add runpod/runpod-plugins-official
claude plugin install runpod@runpod
```

Then `/reload-plugins`, and `/mcp` → runpod → **Sign in with Runpod** (OAuth, so no key is stored). Confirm the right account by listing pods. If you also need `runpodctl`, the owner sets `RUNPOD_API_KEY` in their own shell.

Owner also creates a RunPod secret named `hf_token` holding a **read-only** Hugging Face token. Reference it in the pod environment as `HF_TOKEN={{ RUNPOD_SECRET_hf_token }}`.

### Resources

| Resource | Choice | Listed price, Dec 2026 |
|---|---|---|
| Network volume `cxr-vol` | 50 GB, mounted at `/workspace` | USD 0.07 to 0.09 per GB per month (RunPod's pages disagree) |
| Data prep | Owner's computer | free |
| Training | RTX A6000, 48 GB, Secure Cloud | USD 0.69 per hour |
| Alternatives | A40 48 GB / RTX 4090 24 GB | USD 0.59 / 0.89 per hour |

48 GB is deliberate. A comparable MedGemma 4B QLoRA run peaked just under 25 GiB, which does not fit safely on a 24 GB card.

A network volume is tied to one data centre. **Check that the data centre has the GPU in stock before creating the volume.**

Example, to be checked against current `runpodctl` help:

```bash
runpodctl gpu list
runpodctl pod create \
  --name cxr-train \
  --cloud-type SECURE \
  --gpu-id "NVIDIA RTX A6000" \
  --image <current runpod/pytorch image> \
  --network-volume-id <cxr-vol id> \
  --volume-mount-path /workspace \
  --container-disk-in-gb 50 \
  --env '{"HF_TOKEN":"{{ RUNPOD_SECRET_hf_token }}"}'
```

### Fitting the balance

Storage counts too: 50 GB is about USD 3.50 to 4.50 a month, billed even with no pod running. Delete model caches you no longer need, and check free space before each download.

After the Phase 2 smoke run, choose the largest plan that the balance covers, including storage:

| Plan | Detector | MedGemma |
|---|---|---|
| **Minimum** | D1 as 2 fold models, each trained on half of `det_train`. Together they cost about one full run. No separate final model: average both models' boxes for val and test | Smaller Phase 3 sample (about 200 questions, 1.5 only), then R2 only |
| **Standard** | D1 final model + 3 folds | Both candidates in Phase 3, then R2 and R1 |
| **Full** | Standard + D2 | R1 to R4 |

- Always keep enough for Phase 5. A trained model that was never tested is not a result.
- To save credit, cut runs, not checks: drop D2 first, then R4, R3 and R1, then the third fold.
- Report which plan was used and what was skipped. With the minimum plan, the language comparison and the MedGemma 1.5 against 2 comparison were **not** done, so do not claim them.
- At a zero balance RunPod stops the pods. Data on the network volume is kept at first, but the volume can be deleted if storage stays unpaid. Copy adapters, detector weights, configs and metrics to the owner's computer after each phase. Do not copy VinDr-CXR images.

### Working pattern

1. Write and unit-test code locally on tiny synthetic data.
2. Start a pod, sync code by Git or rsync, run a smoke test.
3. Launch the real job in `tmux` with a maximum runtime and automatic stop.
4. Checkpoint to `/workspace` often enough to resume after an interruption, and test the resume once.
5. **Delete the pod** when the phase ends. The volume keeps the data and keeps billing.

Code, configs and metrics go in Git. Data and checkpoints stay on the volume.

## 6. Phases

Stop at the end of each phase. Give the owner a short summary: result, spend, problems, what is next.

### Phase 0: local, free
- Create the repo, `CLAUDE.md`, a pinned environment, and tests for coordinate transforms, patient side, box fusion, the JSON contracts and the checker.
- Run the DICOM inventory and the text audit.
- **Gate:** tests pass, audit written, owner has filled in section 0.

### Phase 1: data, on the owner's computer
- Convert, fuse, split, check duplicates, confirm coordinates. All local, no pod needed.
- Save 20 overlay images for the **owner** to inspect.
- After the gate, and only with the cloud row in section 0 at "yes", create the volume and upload the PNGs and prepared labels at the start of Phase 2. Compare file counts and checksums afterwards.
- **Gate:** box match rate at least 99%, no image in two splits, owner confirms the overlays and left/right.

### Phase 2: detector, GPU
- D1 smoke run, cost estimate, then the runs in the chosen plan (section 5).
- D2 only if the remaining credit covers it **and** Phases 3 to 5.
- Calibrate per class. Set thresholds on `det_val`.
- **Gate:** if mAP50 on `det_val` is below 0.20, debug before going on. Published VinDr-CXR results of roughly 0.24 to 0.39 use different splits and label sets, so treat them as a sanity range only.

### Phase 3: MedGemma baselines, GPU
- Zero-shot, no training, on a stratified sample of about 600 `vqa_val` questions, Indonesian and English versions.
- For each candidate: with image only, with image + detector findings, and with **no image**. The no-image run shows how much the text gives away.
- **Gate:** choose the model by Indonesian balanced accuracy and finding F1. If the 95% intervals overlap, keep 1.5.

### Phase 4: QLoRA, GPU
Same model, same number of optimiser steps, same validation set (Indonesian):

| Run | Training data |
|---|---|
| R1 | Indonesian only |
| R2 | 70% Indonesian, 30% English |
| R3 | English only |
| R4 | Best of the above, without detector findings in the prompt |

- Start from: 4-bit NF4, bfloat16 compute, LoRA rank 16, alpha 32, dropout 0.05, language-model layers only, learning rate 1e-4, batch 4 with 4 accumulation steps, gradient checkpointing, 1 epoch.
- Loss on the answer only. In TRL set `max_length=None` so image tokens are not cut.
- Google's current notebook targets MedGemma 2. For 1.5, use the notebook version from before December 2026 in the repo history. The two differ in model class, chat template and layer names.
- Check 5 collated batches by decoding the **label** tokens: only the answer should remain.
- Run in this order: R2, R1, R3, R4. Stop where the chosen plan stops.
- **Gate:** the best run must beat its Phase 3 baseline on Indonesian validation, and must not lose specificity on abnormal-image negatives.

### Phase 5: final evaluation, GPU
- Freeze everything and tag the commit. Run `det_test` and `vqa_test` once.
- Export 100 random Indonesian answers for a radiologist to rate: correct, partly correct, wrong, unsafe.
- Write `docs/results.md`, including what does not work.

### Phase 6: inference service
- FastAPI: `POST /analyze` takes an image and a question, returns Contracts A, B and C in one response. Load both models once. Include `/health` with model versions.
- Test 4-bit inference and report peak memory. The owner's local card is an RTX 3050 with 6 GB. If it does not fit, say so and give the smallest RunPod option with its price. Do not leave a paid endpoint running.
- The owner's front end is Next.js and Go, so deliver an OpenAPI file, not a UI.
- **Clean up:** list every `cxr-` resource and its cost. Delete pods. **Ask before deleting the volume**, since that cannot be undone. Remind the owner that VinDr-CXR data on it must be removed when the work ends.

## 7. Metrics

Give 95% bootstrap intervals, resampling by image. Always show the number of images behind a number.

**Detector:** mAP50, mAP40, AP50 per class, sensitivity at 1 false box per image, share of **normal images that get any box**.

**MedGemma:**
- `Is_there` / `Yes_No`: balanced accuracy, sensitivity, specificity. Report specificity separately for normal images and for abnormal images without the asked finding.
- `What` / `Which`: finding F1. `Where`: side and zone accuracy. `How_many`: exact match.
- Hallucinated finding rate, valid JSON rate, share of cited boxes that are correct (right class, IoU at least 0.3).

**Whole system:** share of answers flagged, and accuracy of flagged against unflagged answers. If flags do not mark worse answers, they are not useful.

Do not claim anything about a class with fewer than 30 test images. Show it and mark it.

## 8. Repo layout

```text
cxr-assistant/
  CLAUDE.md            rules from section 2
  configs/             one YAML per run
  src/cxr/
    data/              dicom, fusion, splits, vqa_build
    geometry.py        all coordinate transforms
    detector/          train, predict, calibrate
    vlm/               prompt, train_qlora, predict
    checker.py         Contract C
    eval/
    api/
  scripts/runpod/      create, watchdog, stop
  tests/
  docs/                data_audit, spend, results, glossary, decisions
```

Record each choice that departs from this plan in `docs/decisions.md`, with the reason.

## 9. Still open

- Cloud processing under the PhysioNet DUA. Its September 2025 notice bars sharing data with third parties, including through online platforms. That notice is about LLM services, and whether a rented GPU counts is for PhysioNet or the supervisor to say.
- Commercial use. The VinDr-CXR licence is research only, which would also affect models trained on it. Get proper advice before any product.
- MedGemma is under Google's Health AI Developer Foundations terms, which must be passed on with any fine-tuned model.
- The 70/30 language ratio is a judgement call, which is why R1 to R3 exist.
- Credit for the senior's design in any paper.

## 10. References

- MedGemma 2: https://huggingface.co/google/medgemma-2-E4B-it
- MedGemma 1.5: https://huggingface.co/google/medgemma-1.5-4b-it
- MedGemma notebooks: https://github.com/google-health/medgemma/tree/main/notebooks
- RAD-DINO: https://huggingface.co/microsoft/rad-dino
- VinDr-CXR: https://physionet.org/content/vindr-cxr/1.0.0/
- PhysioNet notice on LLMs and online services: https://physionet.org/news/post/llm-responsible-use/
- Indo-CXR-VQA: https://huggingface.co/datasets/Softcase/Indo-CXR-VQA
- VinDr-CXR-VQA: https://huggingface.co/datasets/Dangindev/VinDR-CXR-VQA
- RunPod agent setup: https://docs.runpod.io/agent-setup.md
- RunPod pricing: https://www.runpod.io/pricing
- TRL SFT for vision models: https://github.com/huggingface/trl/blob/main/docs/source/sft_trainer.md
- MedGemma 4B QLoRA memory use (MAGFIND-CXR): https://arxiv.org/abs/2612.10040
