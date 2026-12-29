# Training the grounding model on RunPod

In use since 29 December 2026, after the owner's yes. What it cost: `spend.md`.

## What leaves the laptop

- 5,783 pictures (2.4 GB): both training folds and `vqa_val`, with their boxes, sizes and midlines. The 611 locked test images, and everything about them, stay on the laptop; `scripts/runpod/pack.py` refuses to pack them and a test checks that.
- The code of the last commit.
- Only to a pod on RunPod **Secure Cloud**, by scp, straight from this laptop. Nothing goes to Hugging Face, Git or a tracker.

## Pod

| | |
|---|---|
| Name | `cxr-ground` |
| Card | RTX 4090, 24 GB (Secure Cloud, USD 0.89 per hour). Planned was an A40; it and the two cheaper cards were gone within a minute |
| Image | official template `runpod-torch-v280`, host CUDA 13.0 or newer. Our own versions are installed from `uv.lock` |
| Disk | 40 GB container, 20 GB volume disk at `/workspace` |
| Access | a new SSH key made only for this pod, given as its `PUBLIC_KEY`. The account's keys are not changed |
| Safety | restart policy "never", a stop time (`stopAt`) set by RunPod itself, and `job.sh`, which stops the pod after the job, also when it fails |

## Steps

1. `uv run python scripts/runpod/pack.py` (laptop).
2. Prove the automatic stop on a small pod without a card (`cxr-stoptest`, 2 processors, USD 0.06 per hour, a few minutes): `job.sh dummy 0.1 sleep 60`, then read back that RunPod shows it as stopped, and delete it. Not on the A40: a stop wipes its main disk, and the card may be taken before it starts again.
   Then create `cxr-ground` with a stop time 1 hour ahead.
3. Copy `data/upload/*` to `/workspace/upload`, unpack `setup.sh` from `code.tar` and run it. It compares checksums and prints counts only.
4. Timed trial: `cxr.detector.train --fold 0 --name smoke --epochs 1 --stop-after-steps 60 --val-limit 40`. From its seconds per picture follow the hours and the price of the whole job.
5. **Stop here if the job does not fit in the balance with USD 2 to spare.** First choice then: fewer epochs. Second: 800 px.
6. Set the stop time to the expected end plus a margin. Start `job.sh train <hours> env MAX_HOURS_PER_FOLD=<h> bash scripts/runpod/train.sh`.
7. `scripts/runpod/collect.sh 0 <address> <port>` and `collect.sh 1 <address> <port> last`, both running on the laptop meanwhile. Each waits for its fold, copies `best.pt`, `history.json` and `asked.json`, compares checksums, and the last one creates `/workspace/COLLECTED`, so that the pod stops.
8. Delete the pod. The volume disk goes with it, so only after step 7. Write `spend.md`.

## Why the pod's own disk and not a network volume

A network volume ties the job to one data centre, and the A40 is in short supply in the only two that have it (one of them offers no volumes at all). The risk: a stopped pod may not get its card back. That is why results are copied while the pod still runs.
