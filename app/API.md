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
- Models load on first use. `/health`, `/study` and `/render` never wait for them.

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

"Original pixels" are those of the DICOM pixel matrix, or of a PNG/JPEG **after** its EXIF orientation.

## GET /health

```json
{"status": "ok", "models": {"detector": null, "vlm": null}}
```

A model is a name with version, or `null` while there is none. A name with `untrained` in it makes the app warn.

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

## POST /analyze

`image` and `question` (1 to 500 characters) -> contracts A, B and C together:
`{"detector": DetectorOutput, "vlm": VlmAnswer | null, "checked": CheckedAnswer}`. 503 `no_model` until both models exist.
Numbers are not rounded: the app recomputes `side` and `zone` from the box.

- **`checked.decided_by` is `boxes` for questions about the 14 findings.** `status` and `jawaban` then come from the boxes
  (`cxr/decision.py`) and only `alasan` from MedGemma; `vlm` repeats this answer. No box means `tidak_ada`, or `tidak_yakin`
  with `cannot_judge` for findings that the box model shows on fewer than 1 in 5 of the pictures that have them.
- `checked.hit_rates` says what a missing box is worth: `{"label": "Pulmonary fibrosis", "found": 288, "images": 826}`, `label`
  `null` for a question about any finding. Empty when everything asked about was found.
- It is `model` for every other question. MedGemma then answers alone, always with a flag (`not_checked` if nothing
  worse). `vlm` is its own answer, or `null` when it gave no valid one twice; `checked.state` is then `"error"`.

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
