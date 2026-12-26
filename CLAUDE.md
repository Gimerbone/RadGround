# CLAUDE.md: CXR assistant (Viskom VG-CXR)

Full plan: `docs/HANDOFF.md`. Departures from it: `docs/decisions.md`.
The section below is copied word for word from the handoff and overrides everything else.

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

## Project notes

- Section 0 of the handoff is a gate. While the DUA row is not "yes", do not open DICOMs or `annotations_train.csv`, not even through scripts. While the cloud row is not "yes", upload nothing.
- Data locations are in `configs/paths.yaml`. Everything under `data/` and `reports/private/` is ignored by Git because it contains image IDs or VinDr-CXR content.
- Run tests with `uv run pytest -q`. Tests use synthetic data only.
- On this Windows machine, importing `torch` before `datasets`/`pyarrow` crashes the interpreter. Import `pandas`/`datasets` first.
- Do not read the `.env` files in sibling project folders. They hold tokens.
