# Models in the app, and how to switch them

| Model | Task | Stored in |
|---|---|---|
| RT-DETRv2 R50 (since the evening of 29 December 2026; before that MM Grounding DINO Tiny) | Finds the boxes | `data/detector` |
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
uv run python -m cxr.detector.release rtdetr-fold0 rtdetr-fold1  # trained RT-DETRv2: calibrates it and uses it
uv run python -m cxr.detector.release fold0 fold1              # the same for Grounding DINO
uv run python -m cxr.vlm.release --adapter <folder> --name ft-r2     # fine-tuned MedGemma as LoRA (adapter_config.json)
uv run python -m cxr.vlm.release --model <folder> --name ft-merged   # fine-tuned MedGemma as a whole model
uv run python -m cxr.detector.release --untrained              # the starting points, as published
uv run python -m cxr.vlm.release
```

- A fine-tuned MedGemma fits without changes if it was trained on `google/medgemma-1.5-4b-it` **and** learned the answer format and prompt in `cxr/vlm/prompt.py`. One that learned another format, for example a senior's, needs its own prompt there first.
- A version that is not trained has "untrained" in its name. The app then shows a warning above the boxes, the answers and the list. The name stays in every saved review, so old boxes keep their warning after a switch.

## Measure

`uv run python -m cxr.vlm.evaluate` asks yes/no questions on `vqa_val` with the app's boxes, with the radiologists' own boxes, and with the picture alone. Run it again for each version: same questions, so the numbers can be compared. The boxes have their own measures, see `comparison.md`.

MedGemma as published, 29 December 2026, 60 questions about 58 pictures (half "yes", a quarter "no" on an abnormal picture, a quarter "no" on a normal one):

| Boxes in the prompt | Balanced accuracy (95%) | Finds what is there | Right "no", abnormal picture | Right "no", normal picture | Right without a flag | Right with a flag |
|---|---|---|---|---|---|---|
| Untrained grounding model | 0.62 (0.50 to 0.72) | 83% | 40% | 40% | 68% | 57% |
| Grounding DINO, first half | 0.70 (0.60 to 0.80) | 93% | 53% | 40% | 84% | 55% |
| Grounding DINO, both halves | 0.70 (0.60 to 0.80) | 93% | 53% | 40% | 84% | 55% |
| **RT-DETRv2, both halves (in the app)** | 0.68 (0.58 to 0.79) | 90% | 53% | 40% | 83% | 46% |
| None, picture alone | 0.73 (0.61 to 0.83) | 87% | 67% | 53% | | |
| The radiologists' own (a perfect grounding model) | 0.78 (0.69 to 0.86) | 100% | 73% | 40% | 98% | 29% |

0.50 is guessing. 60 questions are few, so the ranges are wide and overlap: this shows a direction, not a proof. The first row was measured before the checker knew contradictions. With both halves of Grounding DINO MedGemma gave the same "ada" or "tidak ada" to all 60 questions as with the first half; only some sentences differ.

- **The app's boxes do not make its answers better, not even the clearly better ones of RT-DETRv2.** It does no better with them than with the picture alone. Only with the radiologists' own boxes did it do better.
- With RT-DETRv2 it is flagged less often: 24 of 60 answers instead of 29 (15 without a box for what it claims, 9 contradict themselves). One answer was invalid twice.
- It says "ada" too often, most of all on normal pictures, even when it is told that nothing was found.
- **Part of that is the order of the answer.** It must write the status first. Then it sometimes says "ada" and writes a sentence that denies it, never the other way round:

| Boxes in the prompt | Contradictions in 60 answers | The sentence was right | Balanced accuracy by status | By sentence |
|---|---|---|---|---|
| Grounding DINO, both halves | 11 | 7 | 0.70 | 0.75 |
| None, picture alone | 6 | 4 | 0.73 | 0.77 |
| The radiologists' own | 5 | 5 | 0.78 | 0.87 |

  The app does not take the sentence's side: it shows "Tidak jelas" with a warning. The better remedy is to let the model write its reason first and the status last. That is not tried yet and has to be checked on other questions, because this was found on these 60.
- All but one or two of the 180 answers in a round came in the right format.

### The boxes alone answer yes/no questions better than MedGemma

Without MedGemma: "ada" if the app shows a box of the finding that was asked about, otherwise "tidak ada" (29 December 2026, each picture calibrated without itself).

| Who answers | Questions | Balanced accuracy | Finds what is there | Right "no", abnormal picture | Right "no", normal picture |
|---|---|---|---|---|---|
| MedGemma with the boxes of RT-DETRv2 | 60 | 0.68 | 90% | 53% | 40% |
| **Boxes of RT-DETRv2 alone** | the same 60 | 0.73 | 53% | 93% | 93% |
| Boxes of RT-DETRv2 alone | all 3,256 | 0.78 | 62% | 92% | 97% |
| Boxes of Grounding DINO alone | all 3,256 | 0.70 | 47% | 91% | 94% |

- On 60 questions, 0.73 against 0.68 is no proof. On all questions MedGemma was not measured (about 7 hours).
- The two fail in opposite ways: MedGemma says "ada" too often, the boxes too seldom. With a lower limit for questions than for showing boxes (0.10 instead of 0.19) the boxes alone reach 0.82 on all questions and 0.78 on the 60. That limit was read off the same pictures, so it is a little flattered.
- So the status could come from the boxes, and MedGemma could only put it into words. **Not built; the owner decides.**

## On the laptop (RTX 3050, 6 GB)

- **RT-DETRv2 and MedGemma fit on the card together** (highest use 5.0 of 6.0 GiB, with Windows). Boxes take about 0.5 s, and 0.8 s in the app while MedGemma is loaded.
- If an answer does not get enough room, the box model moves to the processor until the service restarts. A picture then takes 4 to 7 s. With Grounding DINO that always happens, and a picture takes 14 to 26 s.
- First boxes 7 to 10 s, because the models are loaded then. The first answer takes up to a minute for the same reason, after that 5 to 10 s per answer.
- If other programs use too much of the card, the app says so instead of taking minutes on the processor.

## What was adjusted for MedGemma as published

- Asked for "one JSON object" it wrote a list of objects, so every answer was invalid. The prompt now shows the exact shape, and the answer is started for the model with `{"status":`, which is also how every training answer begins.
- It answers English questions in Indonesian.
