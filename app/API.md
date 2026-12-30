# Interface between the app and the local service

The service is `src/cxr/api` (Python). The app side is `app/src/lib`. Everything stays on this computer.

## Start and stop

The app starts the service itself:

```
<repo>/.venv/Scripts/python.exe -m cxr.api --port 0
```

- Environment: `CXR_TOKEN`, a random secret made by the app at every start.
- The service writes exactly one line to stdout when it is ready: `{"port": 51234}`. Logs go to stderr and
  hold no image, file name, tag, question or answer.
- The service ends when its stdin closes, so it cannot outlive the app.
- The page gets port and token from the app's own command `connect_service`, which only the app's page may call.
- Models load with `/prepare`, or else on first use. `/health`, `/study` and `/render` never wait for them.

## Rules for every request

- Header `X-CXR-Token` must equal `CXR_TOKEN`, else 401. `OPTIONS` needs no token.
- `Host` must be `127.0.0.1` or `localhost` with the service's port, else 403.
- `Origin`, when present, must be `http://tauri.localhost`, `tauri://localhost` or `http://127.0.0.1:1420`, else 403.
- Files are `multipart/form-data`, field `image`, file name always `image`: real names can identify a patient.
  At most 200 MB. The type is decided from the content.
- Errors are `{"code": "...", "message": "..."}`, message in Indonesian and safe to show.

| Status | code | Meaning |
|---|---|---|
| 401 / 403 | `forbidden` | Wrong token, host or origin |
| 404 | `not_found` | No saved review |
| 409 | `conflict` | A newer revision exists. Body also holds `current`, the stored review |
| 413 | `too_large` | Over 200 MB |
| 415 | `not_an_image` | Not PNG, JPEG or DICOM, or broken |
| 422 | `unsupported_image` / `invalid` | A DICOM without one greyscale picture / a request that breaks the contract |
| 503 | `no_model` | This model is not installed yet |
| 503 | `no_room` | Other programs use too much of the graphics card for an answer |
| 503 | `interrupted` | Only `/describe`: another request needed a model. Ask again later |

"Original pixels" are those of the DICOM pixel matrix, or of a PNG/JPEG **after** its EXIF orientation.

## GET /health

```json
{"status": "ok", "models": {"detector": null, "classifier": null, "vlm": null}}
```

A model is a name with version, or `null` while there is none. A name with `untrained` in it makes the app warn.

## POST /prepare

No body -> `{"ready": {"detector": true, "classifier": true, "vlm": true}}` once the models are loaded. The app calls it as soon as
the service runs, so that the first picture and question do not have to wait. Order: boxes, classification, MedGemma. Meanwhile
every other request works, and a picture never waits for MedGemma. `false`: not installed, or no room on the graphics card for
MedGemma. Calling it is optional: a model that is not loaded yet loads when it is needed.

## POST /study

Reads one file. Fast, no model.

```json
{
  "study_id": "64 hex characters: SHA-256 of the file",
  "kind": "dicom",
  "width": 2336, "height": 2836,
  "midline_px": 1190.5,
  "warnings": ["Foto ini tampaknya bukan tampak depan (ViewPosition: LL)."],
  "tag_groups": [
    {"title": "Pasien", "tags": [{"tag": "(0010,0010)", "name": "Nama", "value": "..."}]}
  ],
  "all_tags": [{"tag": "(0008,0060)", "name": "Modality", "value": "DX"}],
  "review": null
}
```

- `kind` is `dicom`, `png` or `jpeg`. For the last two both tag lists are empty.
- `tag_groups` holds the useful tags with Indonesian names and readable values, empty ones left out: Pasien,
  Pemeriksaan, Gambar, Alat. `all_tags` is the full header without binary values, long values cut at 200 characters.
- **Tags may identify the patient.** Show them only when asked, never store them.
- `review` is the latest saved review of this file, or `null`.

## POST /render

`image` -> `image/png`, 8-bit greyscale, `width` x `height` as in `/study`. For every kind.

## POST /detect

`image` -> `DetectorOutput` (contract A), with the same size and `midline_px` as `/study`; the app refuses anything else. `detector` holds the version that found this and stays
in every saved review. 503 `no_model` while no version is stored. The service remembers the boxes of the last 200 pictures, so
that an answer is about the boxes on the screen.

## POST /classify

`image` -> `Classification` (contract D), the second opinion on the whole picture. 503 `no_model` until the detector and the
classifier both exist: it looks for the boxes first if `/detect` was not called. Remembered like the boxes.

```json
{"image_id": "...", "classifier": "rad-dino-20261230", "findings": [
  {"label": "Atelectasis", "score": 0.31, "limit": 0.09, "possible": true, "right": 27, "hints": 85}
]}
```

- `findings` holds all 14, always in the same order. `score` is the share of test pictures with such a score that had the finding.
- `possible`: the score is above `limit` and there is no box of this finding. In the test `right` of `hints` such hints were right.
- It says nothing about where, and it is not part of a review.

## POST /describe

`image` -> `Description` (contract E), what the photo looks like in MedGemma's words. 503 `no_model` until the detector and
MedGemma both exist. Takes 5 to 10 seconds. Nobody asked for it, so it **gives way**: as soon as another request waits for a
model it stops with 503 `interrupted`. The app asks again after the answer. Remembered like the boxes.

```json
{"image_id": "...", "vlm": "medgemma-1.5-4b-untrained-20261229", "parts": [
  {"part": "lungs", "text": "Tampak konsolidasi di lobus bawah paru kiri."},
  {"part": "heart", "text": "Ukuran jantung normal."}
]}
```

- `parts`: `lungs`, `pleura` (with the diaphragm), `heart` (with the mediastinum), `bones` (with soft tissue), always in this order.
  A part is left out when nothing usable was written about it.
- It may name what no box shows. It never denies a box or a suspicion of `/classify`, and never rules out a pneumothorax
  (`cxr/description.py`). Every box is named in its part.
- It is an impression, not part of a review.

## POST /analyze

`image`, `question` (1 to 500 characters) and, if the question points to boxes, `about` ->
`{"detector": DetectorOutput, "checked": CheckedAnswer}`. 503 `no_model` until both models exist. Numbers are not rounded: the app
recomputes `side` and `zone` from the box.

`about` is a JSON list of up to 10 boxes as they are on the screen, so also those the doctor drew or changed:
`[{"number": 3, "label": "Nodule/Mass", "box_xyxy_px": [1360, 580, 1520, 740]}]`. A box outside the picture, a number used twice or
an unknown label is 422 `invalid`.

`checked` is **one finished answer**. The app shows it as it is and adds nothing about where it came from:

```json
{
  "verdict": "found",
  "text": "Tampak Pleural effusion (sisi kanan, zona bawah). Sudut kanan bawah tumpul.",
  "note": "",
  "warn": false,
  "boxes": [{"id": "F1", "...": "..."}],
  "disclaimer": "..."
}
```

| `verdict` | Meaning | `warn` |
|---|---|---|
| `found` | There is a box for it | no |
| `possible` | No box, but `/classify` suspects it, or the text of `/describe` names it. `text` then also says which signs the AI sees, or that it sees none | yes |
| `not_found` | Neither | no |
| `cannot_judge` | Neither, for a finding that the box model shows on fewer than 1 in 5 of the pictures that have it | yes |
| `general` | A question that is not about the 14 findings, or one about boxes (`about`). `text` then begins with what each box is | when it asks for urgency or treatment, or gives an impression of this photo that no box confirms |
| `null` | MedGemma gave nothing usable twice. `text` is empty | no |

- `note`: what such an answer was worth when tested, or why the reader has to look. Shown behind `text`, softer.
- `boxes`: what the answer rests on. With `about` these are the boxes sent, with `id` = `F` + `number`.
- Sentences by MedGemma that do not fit the verdict or the boxes are left out before anything is sent (`cxr/checker.py`), so the text
  never argues with its own heading.

## Reviews: the doctor's version

`GET /reviews/{study_id}` -> `Review`. `PUT /reviews/{study_id}` with a `ReviewInput` -> the stored `Review`.

```json
{
  "base_revision": 0,
  "width": 2336, "height": 2836, "midline_px": 1190.5,
  "status": "draft",
  "reviewer": "dr. A",
  "note": "free text",
  "findings": [
    {"id": "D1", "label": "Pleural effusion", "box_xyxy_px": [312, 1804, 905, 2410],
     "side": "kanan", "zone": "bawah", "note": "", "ai_id": "F1"}
  ],
  "ai": null
}
```

- That is `ReviewInput`. `Review` is the same without `base_revision`, plus `study_id`, `revision` (from 1) and
  `saved_at` (UTC, ISO 8601).
- `base_revision` is the revision the edit started from, 0 for none. If it is not the latest: 409.
- `status`: `draft` or `final`. `reviewer` up to 100 characters, required when `final`. Notes up to 4,000.
- `findings`: the doctor's full list. `id` is `D1`, `D2`, ... `label` is one of the 14 findings. `ai_id` is the detector
  finding it came from, or `null` when the doctor drew it. A detector finding that no entry points to was rejected.
  An empty list in a `final` review means a normal X-ray. In a `draft` it means nothing yet, so statistics count only
  final reviews. Changing a final review and saving a draft makes the draft the latest revision; the final one stays.
- `ai`: the untouched `DetectorOutput` the doctor started from, or `null`. Kept so that both versions can be compared.
- Every save is a new file. Nothing is ever overwritten or deleted by the service.

## Priorities: what the doctor calls urgent

Used only to order the case list of a batch. The data has no severity labels, so neither the service nor the
app may invent any.

`GET /priorities` -> `Priorities`. `PUT /priorities` with a `PrioritiesInput` -> the stored `Priorities`.

```json
{"base_revision": 0, "set_by": "dr. A", "levels": {"Pneumothorax": "high", "Calcification": "low"}}
```

- That is `PrioritiesInput`. `Priorities` has `revision` and `saved_at` instead of `base_revision`. Before the first
  save it is `{"revision": 0, "saved_at": null, "set_by": "", "levels": {}}`.
- `levels`: one of the 14 findings -> `high`, `medium` or `low`. A finding that is missing has no level yet.
- `set_by` is required, up to 100 characters. 409 works as for reviews, `current` holds the stored `Priorities`.
