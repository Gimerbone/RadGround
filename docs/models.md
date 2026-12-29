# Models in the app, and how to switch them

| Model | Task | Stored in |
|---|---|---|
| MM Grounding DINO Tiny | Finds the boxes | `data/detector` |
| MedGemma 1.5 4B, 4 bits | Answers questions, cites boxes, writes no coordinates | `data/vlm` |

Nothing in `data/` goes to Git. Every version has its own folder under `releases`, and nothing is ever overwritten.

## See and switch

```powershell
uv run python -m cxr.releases                  # lists the versions, * is in use
uv run python -m cxr.releases use <version>    # switch, also back
```

Then **Pengaturan, "Jalankan ulang layanan"** in the app. Pengaturan shows which versions run.

## Add a version

```powershell
uv run python -m cxr.detector.release fold0 fold1              # trained grounding model: calibrates it and uses it
uv run python -m cxr.vlm.release --adapter <folder> --name ft-r2     # fine-tuned MedGemma as LoRA (adapter_config.json)
uv run python -m cxr.vlm.release --model <folder> --name ft-merged   # fine-tuned MedGemma as a whole model
uv run python -m cxr.detector.release --untrained              # the starting points, as published
uv run python -m cxr.vlm.release
```

- A fine-tuned MedGemma fits without changes if it was trained on `google/medgemma-1.5-4b-it` **and** learned the answer format and prompt in `cxr/vlm/prompt.py`. One that learned another format, for example a senior's, needs its own prompt there first.
- A version that is not trained has "untrained" in its name. The app then shows a warning above the boxes, the answers and the list. The name stays in every saved review, so old boxes keep their warning after a switch.

## Measure

`uv run python -m cxr.vlm.evaluate` asks yes/no questions on `vqa_val` with the app's boxes, with the radiologists' own boxes, and with the picture alone. Run it again for each version: same questions, so the numbers can be compared. The boxes have their own measures, see `grounding.md`.

## On the laptop (RTX 3050, 6 GB)

- MedGemma needs 3.3 GiB of the card and the grounding model 2.2 GiB, so both do not fit next to Windows. **With the first question the grounding model moves to the processor** until the service restarts. A picture then takes about 8 seconds instead of half a second. For a large folder, screen first and ask later.
- First boxes about 15 s and first answer about 18 s, because the models are loaded then. After that 4 to 6 s per answer.
- If other programs use too much of the card, the app says so instead of taking minutes on the processor.

## What was adjusted for MedGemma as published

- Asked for "one JSON object" it wrote a list of objects, so every answer was invalid. The prompt now shows the exact shape, and the answer is started for the model with `{"status":`, which is also how every training answer begins.
- It answers English questions in Indonesian.
