# HTTP interface between the app and the local service (proposal)

`docs/HANDOFF.md`, Phase 6, fixes `POST /analyze` (contracts A, B and C in one response) and
`GET /health` (with model versions). The rest is a proposal: the field names around the
contracts, `/render`, and the rules below. The app side is `src/lib/http.ts` and
`src/lib/contracts.ts`.

## POST /analyze

Request: `multipart/form-data`

| Field | Content |
|---|---|
| `image` | The file as the user opened it: PNG, JPEG or DICOM. Decide the type from the content. The file name is always `image`, because real names can identify a patient |
| `question` | Text, at most 500 characters |

Response 200: `application/json`

```json
{
  "detector": {
    "image_id": "any string",
    "width": 2336,
    "height": 2836,
    "midline_px": 1190.5,
    "findings": [
      {"id": "F1", "label": "Pleural effusion", "score": 0.81,
       "box_xyxy_px": [312, 1804, 905, 2410], "side": "kanan", "zone": "bawah"}
    ]
  },
  "vlm": {"status": "ada", "jawaban": "Ya, ...", "alasan": "...", "temuan_id": ["F1", "F9"]},
  "checked": {
    "state": "ok",
    "answer": {"status": "ada", "jawaban": "Ya, ...", "alasan": "...", "temuan_id": ["F1"]},
    "boxes": [
      {"id": "F1", "label": "Pleural effusion", "score": 0.81,
       "box_xyxy_px": [312, 1804, 905, 2410], "side": "kanan", "zone": "bawah"}
    ],
    "flag": null,
    "flag_reason": null,
    "dropped_ids": ["F9"],
    "disclaimer": "Prototipe riset. Bukan untuk diagnosis. Hasil harus ditinjau dokter."
  }
}
```

- `detector` is `DetectorOutput`, already cut at the operating threshold: the same object that
  was given to the model and the checker. The app lists every finding in it.
- `vlm` is `VlmAnswer` as parsed, before the checker. It is `null` when both tries were invalid.
  Then `checked.state` is `"error"`, with status 200: the detector result is still shown.
- `checked` is `CheckedAnswer`.
- Use `model_dump(mode="json")` without rounding. The app recomputes `side` and `zone` from the box,
  as `DetectorOutput` does, so a rounded box can fail the check.

The app refuses the whole response, and says so, if a field is missing, unknown or invalid, if
the parts contradict each other, or if `width` and `height` differ from the picture on screen.

### Which pixels

"Original pixels" are those of the picture **after** its EXIF orientation is applied, since that
is what the window draws. In Pillow, call `ImageOps.exif_transpose` first. The size check catches a
missed quarter turn, but not a half turn or a mirrored picture.

## POST /render

For DICOM only, which a web view cannot draw. Request: `multipart/form-data` with `image`.
Response 200: `image/png`, 8-bit, with the same width and height that `/analyze` reports for that
file, not resized or cropped. The app shows this PNG and still sends the DICOM to `/analyze`.

## GET /health

```json
{"status": "ok", "models": {"detector": "name and version", "vlm": "name and version"}}
```

## Errors

Any 4xx is shown as "the service refused this image or question", any 5xx as "the service failed".
The body is not shown. Suggested: 413 too large, 415 not an image, 422 invalid question.
Redirects are refused. The app waits 5 minutes for `/analyze`, 1 minute for `/render`, 5 seconds for
`/health`. If the user cancels, the connection closes.

## Rules for the service

- Listen on `127.0.0.1` only, never `0.0.0.0`.
- CORS: allow the origin `http://tauri.localhost` (the desktop app on Windows), and
  `http://127.0.0.1:1420` during development. Never `*`: any website open in a browser on this
  computer could then read answers.
- CORS does not stop another website from *sending* a form. Refuse a request whose `Origin` is not on
  that list, and one whose `Host` is not `127.0.0.1` or `localhost` with the right port.
- Do not write images, questions or answers to logs or disk.
