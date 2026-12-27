# Desktop app (Tauri 2)

The doctor's screen of the CXR assistant: open an X-ray (DICOM, PNG, JPEG), correct the AI's boxes and
findings or draw new ones, and save the review. The app starts the Python service in `src/cxr/api` and talks
to it as described in [API.md](API.md). Without a trained model, everything except automatic findings and
question answering works.

Research prototype. Not for diagnosis.

![Editing a finding](docs/1-edit.png)

More in `docs/`, all with made-up pictures.

## Run

Needs Node 22.12 or later, Rust, the Visual Studio C++ Build Tools, WebView2, and the Python environment of
the repo (`uv sync` in the repo root). Run these in `app/`:

```powershell
npm ci
npm run tauri dev                    # desktop window, reloads on changes
npm run tauri build -- --no-bundle   # src-tauri\target\release\cxr-app.exe
```

The app looks for the repo (`.venv` and `src/cxr`) in `CXR_HOME`, else where it was built.

`npm run dev` serves only the page, at http://127.0.0.1:1420. Start a service by hand
(`python -m cxr.api`, with `CXR_TOKEN` set) and enter its address under Pengaturan, "Untuk pengembang".

## Check

```powershell
npm run check         # types
npm test              # unit tests
cargo test --manifest-path src-tauri/Cargo.toml
npm run build
npm run e2e           # drives the built page in Edge
npm run e2e -- app    # drives the built desktop app; opens windows
```

`npm run e2e` runs the real service with a test folder for its reviews and pictures it draws itself. Some
stories add an invented detector and language model (`e2e/home`). Screenshots go to `e2e/work/shots`.

After a change to `contracts.py`, `checker.py`, `geometry.py` or `labels.py`, regenerate the fixtures
(command at the top of `tests/fixtures/make_fixtures.py`). `npm test` then shows where the TypeScript copy is
out of step.

## Where things are

| | |
|---|---|
| `src/lib/workspace.svelte.ts` | The state: open picture, findings, undo, saving, conflicts, unsaved work |
| `src/lib/viewport.ts`, `edit.ts` | Screen to image and back; moving, resizing and drawing boxes |
| `src/lib/review.ts` | The doctor's findings next to the AI's, and the review that is sent |
| `src/lib/contracts.ts`, `client.ts`, `http.ts` | Checks on every response, and the requests |
| `src-tauri/src/service.rs` | Starts and stops the Python service |

## Choices

- **The AI's version is never changed.** A finding keeps a link to the AI finding it came from. Whether it was
  edited is computed by comparing the two, so moving a box back makes it "belum diubah" again. The score is
  shown only while they are equal.
- **Boxes are stored in original pixels.** Zoom, contrast and invert change only the display. Edited boxes
  land on whole pixels.
- **AI findings that arrive late** join the list while nothing has been saved. After a save they are only
  offered, so a reviewed list never changes by itself.
- **"Selesai ditinjau" with an empty list means a normal X-ray**, and the dialog says so.
- **Demo mode** (in Pengaturan) works only on a picture the app draws. Its client refuses any other file.
- **Finding names are the dataset's.** `docs/glossary.md` is a draft that waits for a radiologist. The search
  box also knows Indonesian words.
- **Svelte 5, no component library, system fonts.** Valibot checks responses without `eval`, which the CSP
  forbids.
- **No installer yet** (`bundle.active` is false), so nothing is downloaded or signed.
- The first grid column in `App.svelte` is kept free for the case list of a later batch review.

## Privacy

- The CSP allows connections only to `127.0.0.1` and `localhost`, and `parseBaseUrl` refuses any other
  address. The window cannot navigate to, or open, another site.
- Port and token of the service reach the page through a command of the app, which Tauri accepts only from the
  app's own page. The page has no other Tauri permission (`src-tauri/capabilities/main.json` is empty).
- Patient data and the file name appear only in the details drawer, which is closed for every new picture. The
  file name is never sent. The reviewer's name is saved with the review.
- The window uses a private WebView2 profile, so the page remembers nothing between starts.
- The app has no telemetry. WebView2 is part of Windows and follows the Windows diagnostic settings.

## Limits

- "Kanan pasien" and "Kiri pasien" assume a standard frontal view. The service warns when the DICOM header
  says otherwise. A PNG or JPEG has no such header.
- "Zona" is a third of the picture's height, not a lung zone.
- Brightness and contrast work on the 8-bit picture from `/render`, not on the raw DICOM values.
