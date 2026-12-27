# Desktop app (Tauri 2)

First version of the screen for the CXR assistant. **No model is behind it yet.** It starts in
"Mode contoh", where every answer and box is made up. "Layanan lokal" talks to the later FastAPI
service on this computer; its interface is in [API.md](API.md).

Research prototype. Not for diagnosis.

## Run

Needs Node 22.12 or later, Rust, the Visual Studio C++ Build Tools and WebView2.
Run these in `app/`:

```powershell
npm ci
npm run tauri dev                    # desktop window, reloads on changes
npm run tauri build -- --no-bundle   # src-tauri\target\release\cxr-app.exe
npm run dev                          # only the page, in a browser at http://127.0.0.1:1420
```

Checks:

```powershell
npm run check     # types
npm test          # unit tests
npm run build     # production front end
cargo test --manifest-path src-tauri/Cargo.toml
```

A made-up test picture, from the repo root:
`uv run --no-project --with pillow python app/scripts/synthetic.py OUT.png`

After a change to `contracts.py`, `checker.py`, `geometry.py` or `labels.py`, regenerate the
fixtures (command at the top of `tests/fixtures/make_fixtures.py`). `npm test` then shows where the
TypeScript copy is out of step.

## Choices

- **Svelte 5, no component library.** One screen with a few pieces of state. Svelte compiles to
  plain code, so the page is small, and its scoped styles go into a CSS file, which the strict CSP
  allows. Valibot checks responses; it works without `eval`, which the CSP forbids.
- **All coordinate conversion is in `src/lib/viewport.ts`.** The view stores the image point at the
  centre of the frame, so boxes and picture are computed from the same three numbers at any size.
- **All detector findings are drawn, and only the cited ones are highlighted.** Orange: cited. Red:
  the detector contradicts the answer. Thin dashed blue: not part of this answer; can be hidden.
- **Finding names are the dataset's.** `docs/glossary.md` is a draft that waits for a radiologist.
- **An example answer is marked four times:** the purple bar, a label on the picture, the heading,
  and `[CONTOH]` in the text itself.
- **No installer yet** (`bundle.active` is false), so nothing is downloaded or signed.

## Privacy

- The CSP allows connections only to `127.0.0.1` and `localhost`, and `parseBaseUrl` refuses any other
  address. The window cannot navigate to, or open, another site.
- The page has no Tauri permission at all (`src-tauri/capabilities/main.json` is empty). Files come
  from the normal file picker or a drop, so no file system access is needed.
- The window uses a private WebView2 profile. Nothing is remembered between starts, including the
  service address, so the app always starts in "Mode contoh".
- The file name is shown on screen but not sent.
- The app has no telemetry. WebView2 is part of Windows and follows the Windows diagnostic settings.

## Limits

- The app cannot tell a frontal X-ray from another picture, or see that one is mirrored. The labels
  "Kanan pasien" and "Kiri pasien" assume a standard frontal view.
- No window/level control. A 16-bit PNG is shown as the web view converts it.
