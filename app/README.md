# Desktop app (Tauri 2)

RadGround, the doctor's screen of the CXR assistant: find an X-ray on the home screen, open it (DICOM, PNG, JPEG), correct the AI's boxes and
findings or draw new ones, and save the review. Or open many at once: the AI goes through them in the
background and puts them in a reading order. The app starts the Python service in `src/cxr/api` and talks
to it as described in [API.md](API.md). Which models it uses, and how to switch them: [docs/models.md](../docs/models.md). Without a model,
everything except automatic findings and question answering works.

Research prototype. Not for diagnosis.

![Editing a finding](docs/1-edit.png)

More in `docs/`, all with made-up pictures.

## Home screen

![The home screen](docs/9-home.png)

- **Terakhir dibuka:** the last 20 pictures that were on screen. One click opens one again. A file that has moved away says so.
- **Isi folder:** every possible X-ray in the chosen folder and below it (Ctrl+Shift+O). Open one, or all of them as a list
  with "Tinjau N foto". The folder is read again at the next start and with "Baca ulang", not by itself.
- **Search (Ctrl+F)** looks at name and folder, in both lists at once. "Tinjau N foto" then takes only what was found.
- **Going home closes nothing.** Unsaved work stays, and Esc goes back to the picture.
- **Dropped files** come without a path, so they are in the recent list only until the app closes.
- At most 20,000 files of a folder are looked at, and the screen says when that was not all.

## The photo in words

"Deskripsi foto" stands above the findings: lungs, pleura and diaphragm, heart and mediastinum, bones and soft tissue. The AI writes it
as soon as the boxes are there, stops when the doctor asks something, and goes on afterwards.

- **It is an impression, not a finding.** It may name what no box shows, says that it can be wrong, and is not part of a review.
- It never denies a box, and no answer denies what it says.
- One click on the title folds it away, also for the next pictures.

## Many patients

![The list](docs/7-list.png)

"Tinjau N foto" on the home screen, or several files at once from the dialog or dropped. The AI checks them one at a time, and the
picture the doctor opens goes first. `L` hides the list, Page Up and Page Down go through it.

- **The order is a reading aid, not a measure of how ill someone is.** First what needs a check by hand
  (unreadable, or the DICOM header warns), then the highest priority level among the AI's findings, then the
  AI's score for the finding with that level. Pictures in which the AI found nothing come last and are never called normal.
- **No priority is preset.** A doctor sets them under "Atur prioritas", with their name. A finding without a
  level stands between Sedang and Rendah.
- **The list does not move under the doctor's hand.** It orders itself once, when the screening ends and no picture
  is open. After that, new results wait for "Perbarui urutan", and the open case keeps its
  place. A saved review does not move a case, because the order uses only the AI's result.
- **The list is not stored, reviews are.** After opening the same folder again, the AI checks it again, but
  every picture with a saved review shows it, and its stored AI result is used.
- **Files that are not X-rays are skipped and counted.** A file named like a picture always stays in the
  list, also when it is broken.

## Run

What the computer needs: [Hardware](../README.md#hardware).

Needs Node 22.12 or later, Rust, the Visual Studio C++ Build Tools, WebView2, and the Python environment of
the repo (`uv sync` in the repo root). Run these in `app/`:

```powershell
npm ci
npm run tauri dev                    # desktop window, reloads on changes
npm run tauri build -- --no-bundle   # src-tauri\target\release\cxr-app.exe
```

The app looks for the repo (`.venv` and `src/cxr`) in `CXR_HOME`, else in the folders above the app itself, else where it was built.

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
node e2e/run.mjs app 'the real models'   # the same with the stored models; needs the graphics card
node e2e/run.mjs app 'the real models on a photo of the CDC'   # makes the pictures for the README
```

`npm run e2e -- app` also answers the real Windows dialogs (`e2e/dialog.ps1`). `npm run e2e` runs the real service with a test folder for its reviews and pictures it draws itself. Some
stories add an invented detector and language model (`e2e/home`). Screenshots go to `e2e/work/shots`.

After a change to `contracts.py`, `checker.py`, `geometry.py` or `labels.py`, regenerate the fixtures
(command at the top of `tests/fixtures/make_fixtures.py`). `npm test` then shows where the TypeScript copy is
out of step.

## Where things are

| | |
|---|---|
| `src/lib/workspace.svelte.ts` | The state: open picture, findings, undo, saving, conflicts, unsaved work |
| `src/lib/batch.svelte.ts` | The list of pictures: the queue, failures, what each row knows |
| `src/lib/shelf.svelte.ts`, `disk.ts`, `src-tauri/src/shelf.rs` | The home screen: recent files, the chosen folder, the Windows dialogs, reading files |
| `src/lib/cases.ts`, `files.ts` | Order and filters; which files of a folder can be X-rays |
| `src/lib/priorities.svelte.ts` | The doctor's priority per finding |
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

- **An untrained model is always announced**, above the boxes, the answers and the list. The app reads it from the
  version's name, which every saved review keeps.

## Privacy

- The CSP allows connections only to `127.0.0.1` and `localhost`, and `parseBaseUrl` refuses any other
  address. The window cannot navigate to, or open, another site.
- Port and token of the service reach the page through a command of the app, which Tauri accepts only from the
  app's own page. The page has no other Tauri permission (`src-tauri/capabilities/main.json` is empty).
- **The home screen shows and remembers file names, which may hold a patient's name.** The paths and times of the last
  20 pictures and the path of the chosen folder are kept in `%APPDATA%\id.vgcxr.asisten\home.json` (or in
  `CXR_APP_DATA`), nothing else. "Kosongkan daftar" and "Tutup folder" remove them.
- The page has no access to the disk. It can read only files that were chosen in a Windows dialog, are in the chosen
  folder, or are in the recent list.
- While a picture is reviewed, patient data and the file name appear only in the details drawer, which is closed for
  every new picture. The file name is never sent. The reviewer's name is saved with the review.
- The list shows numbers. File names, which may hold a patient's name, appear only after a click, and that
  choice is not remembered. Rows keep no DICOM tags and no pixels.
- The window uses a private WebView2 profile, so the page itself remembers nothing between starts.
- The app has no telemetry. WebView2 is part of Windows and follows the Windows diagnostic settings.

## Limits

- "Kanan pasien" and "Kiri pasien" assume a standard frontal view. The service warns when the DICOM header
  says otherwise. A PNG or JPEG has no such header.
- "Zona" is a third of the picture's height, not a lung zone.
- Brightness and contrast work on the 8-bit picture from `/render`, not on the raw DICOM values.
