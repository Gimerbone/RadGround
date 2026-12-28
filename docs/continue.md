# Where to continue

Paused on 27 December 2026 at the owner's request, to shut the computer down. Nothing was running.

## State

| What | Where | State |
|---|---|---|
| Desktop app, one picture at a time | branch `main`, `release/Asisten Rontgen.exe` | Finished and tested |
| Local service, with storage for priorities | branch `main`, `src/cxr/api` | Finished and tested |
| Batch review | branch `batch-review` | Started, see below |
| Detector training code | branch `main`, `src/cxr/detector` | Tested. The long run has **not** started |
| RunPod | | Nothing created, nothing spent |

## Waiting for the owner

1. **Yes or no to the long detector training** (about 6.5 h plus validation, laptop left alone). Asked, not answered.
2. Try the app with real X-rays: drag a DICOM in from Explorer, check that the patient's right is on the left of the screen, move a box, save, reopen.
3. Accept the MedGemma terms on Hugging Face, if not done yet.

## Next step: finish batch review

`git switch batch-review`. Written so far, read and found harmless, but without tests:

- `app/src/lib/cases.ts`: a case, filters, the order, keeping the open case in place.
- `app/src/lib/files.ts`: files from a picker, folder or drop, and which can be X-rays.
- `app/src/lib/priorities.svelte.ts`, and `priorities` / `savePriorities` in `client.ts`, `http.ts`, `contracts.ts`.

`npm run check` gives 4 errors: a conflict can now hold a review or priorities, which `workspace.svelte.ts:402` and the mock in `tests/workspace.test.ts:53` do not handle yet; and `findLastIndex` in `cases.ts:85` needs `lib: es2023` (this also causes the fourth error).

Still to do: the queue, its connection to the workspace, the case list, the priorities dialog, tests, screenshots, a new release build.

### What it must do

- **List** in the left column, hidden while there is one picture. Several files, a drop or a folder make a batch. Files that are not X-rays are counted and skipped. Unreadable ones stay visible as "perlu dicek manual".
- **Screening** in the background, one file at a time (`/study`, then `/detect`), with progress, pause, continue and stop. The picture the doctor opens goes first. 500 files must stay smooth: keep no tags or pixels. One failure or a service restart must not end the batch; failed files can be retried.
- **Row:** number, short finding summary, highest score, state. File names may identify patients, so they are off by default and the choice is not remembered. No patient name or ID.
- **Order:** needs a manual check first; then the highest level a doctor set; then the highest score; then file order. A finding without a level stands between medium and low. No AI findings: last, worded "AI tidak menemukan kelainan", never "normal". The list does not jump: it offers "Perbarui urutan".
- **Priorities dialog:** 14 findings, high / medium / low / not set, doctor's name required, 409 handled. **Nothing is preset.**
- **Wording:** the order is a reading aid, not a measure of medical severity. Do not call it "tingkat keparahan".
- **Reviewed cases:** the doctor's findings replace the AI summary in the row; the order keeps using the AI's result.
- **Filters** (all, not reviewed, finished, needs a check), next and previous case with the unsaved-work guard, and an offer to go on after "Selesai ditinjau".
- **Without a detector:** a plain worklist in file order that says once why it is not ranked.
- **Tests:** order, queue, filters, guard, 409; end to end with about 40 synthetic pictures and a run with 500 small files; screenshots at 1280x720, 1920x1080 and 150%. Then `npm run check`, `npm test`, `cargo test`, `npm run e2e` and `npm run e2e -- app` (the last two can run together).

## After that

1. Detector training, once approved: `uv run --group train python -m cxr.detector.train --fold 0`, then `--fold 1`. Ctrl+C or a file `data/detector/STOP` stops it; the same command continues it.
2. `uv run --group train python -m cxr.detector.release fold0` (later `fold0 fold1`): calibration and threshold on `vqa_val` only. After that the app finds the detector by itself.
3. MedGemma on RunPod: show balance, plan and prices first, and wait for one yes.
