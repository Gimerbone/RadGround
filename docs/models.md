# Models in the app, and how to switch them

| Model | Task | Stored in |
|---|---|---|
| RT-DETRv2 R50 (since the evening of 29 December 2026; before that MM Grounding DINO Tiny) | Finds the boxes | `data/detector` |
| RAD-DINO with a small classifier of our own (since 30 December 2026) | Scores the 14 findings for the whole picture, for "Mungkin ada" | `data/classifier` |
| MedGemma 1.5 4B, 4 bits | Describes the photo, explains the answers that the boxes give, answers other questions. Writes no coordinates | `data/vlm` |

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
uv run --group train python -m cxr.classifier.release rad-dino  # after a new box model too: its limits depend on it
uv run python -m cxr.vlm.release --adapter <folder> --name ft-r2     # fine-tuned MedGemma as LoRA (adapter_config.json)
uv run python -m cxr.vlm.release --model <folder> --name ft-merged   # fine-tuned MedGemma as a whole model
uv run python -m cxr.detector.release --untrained              # the starting points, as published
uv run python -m cxr.vlm.release
```

- A fine-tuned MedGemma fits without changes if it was trained on `google/medgemma-1.5-4b-it` **and** learned the answer format and prompt in `cxr/vlm/prompt.py`. One that learned another format, for example a senior's, needs its own prompt there first.
- A version that is not trained has "untrained" in its name. The app then shows a warning above the boxes, the answers and the list. The name stays in every saved review, so old boxes keep their warning after a switch.

## Measure

`uv run python -m cxr.vlm.evaluate` asks yes/no questions on `vqa_val` as the app does (the boxes decide), and lets MedGemma decide with the radiologists' own boxes and with the picture alone. Run it again for each version: same questions, so the numbers can be compared. The boxes have their own measures, see `comparison.md`.

MedGemma as published **deciding by itself**, as the app did until 29 December 2026, 60 questions about 58 pictures (half "yes", a quarter "no" on an abnormal picture, a quarter "no" on a normal one):

| Boxes in the prompt | Balanced accuracy (95%) | Finds what is there | Right "no", abnormal picture | Right "no", normal picture | Right without a flag | Right with a flag |
|---|---|---|---|---|---|---|
| Untrained grounding model | 0.62 (0.50 to 0.72) | 83% | 40% | 40% | 68% | 57% |
| Grounding DINO, first half | 0.70 (0.60 to 0.80) | 93% | 53% | 40% | 84% | 55% |
| Grounding DINO, both halves | 0.70 (0.60 to 0.80) | 93% | 53% | 40% | 84% | 55% |
| RT-DETRv2, both halves | 0.68 (0.58 to 0.79) | 90% | 53% | 40% | 83% | 46% |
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

  Solved another way since 30 December: the status and the sentence no longer come from MedGemma. For questions that no box can answer the app still shows "Tidak jelas" with a warning.
- All but one or two of the 180 answers in a round came in the right format.

### The boxes decide, MedGemma explains (since 30 December 2026)

The owner decided this after the comparison below. "Ada" here means that the app shows a box of the finding that was asked about. Same questions for both, each picture calibrated without itself:

| Who answers | Questions | Balanced accuracy | Finds what is there | Right "no", abnormal picture | Right "no", normal picture |
|---|---|---|---|---|---|
| MedGemma with the boxes of RT-DETRv2 | 400 | 0.70 | 90% | 50% | 50% |
| **Boxes of RT-DETRv2** | the same 400 | **0.80** | 64% | 93% | 97% |
| Boxes of RT-DETRv2 | all 3,256 | 0.78 | 62% | 92% | 97% |
| Boxes of Grounding DINO | all 3,256 | 0.70 | 47% | 91% | 94% |

The 95% range of the difference on the 400 questions is +0.05 to +0.14. MedGemma's answer was read from the first word of its status, which it would have written next.

What the app does with a question (`cxr/question.py` sorts it, then `cxr/decision.py`, `cxr/pointing.py` and `cxr/checker.py`). The doctor sees one heading and one paragraph, and never the name of a model:

| Question | Heading | Text | MedGemma |
|---|---|---|---|
| About one of the 14 findings, or about findings in general, with a box | Ditemukan | Written by code from the boxes: finding, side, zone | Adds a reason |
| Without a box, but the classifier suspects it (`second_opinion.md`) | Mungkin ada, with a warning | How many such hints were right in the test. No box shows where | Asked about that finding ("di mana", "mengapa"), it looks for signs that would fit, as an impression |
| Without both | Tidak ditemukan | Plus how often such a finding is missed | Adds a description |
| Without both, for a finding that is shown on fewer than 1 in 5 of the pictures that have it | Tidak bisa dinilai, with a warning | Finding nothing says nothing here | Is not asked: its reason would sound like an answer |
| About boxes the doctor points to | Tentang kotak 3 | What the box is, where, and how often such boxes were right | Explains it |
| About something the boxes do not know ("Apakah ada pneumonia?", "Apakah ada patah tulang rusuk?") | Jawaban AI, with a warning | What MedGemma sees itself, as an impression to be confirmed | Looks at the photo itself |
| Anything else ("Organ apa yang ada di bagian tengah dada?") | Jawaban AI | Up to three plain sentences, and that they can be wrong | Answers freely |

### One answer without contradictions (30 December 2026)

- **The owner asked for one text**, without models or "kotak AI", and never "tidak ditemukan" above an explanation that names a finding.
- **Sentences by MedGemma that do not fit are left out**, before anything is shown: a finding without a box, a denied box, a wrong side or height, "tidak ada kelainan" (the heading says that, with its worth), illnesses outside the 14 findings.
- **In the reason next to a verdict, what only MedGemma notices is not passed on.** (Since the evening it is shown elsewhere, as an impression: see "What MedGemma sees itself".) Measured on the 197 validation pictures without any box: in 16 cases MedGemma named a finding as present. Two or more radiologists agreed in 1 case, at least one in 3. As "Mungkin ada" that would be a false alarm 15 times out of 16. The classifier's suspicions, which are right far more often, do become "Mungkin ada".

### What MedGemma sees itself (30 December 2026)

- **The owner's example:** a public X-ray of the CDC with early pneumonia of the left lower lobe ([PHIL #5800](https://wwwn.cdc.gov/PHIL/Details.aspx?pid=5800)). No box, a hint at fibrosis, and the answer to "Apakah ada pneumonia?" was that no AI finding shows pneumonia. MedGemma had been told to name only what is in the list of findings, and the list was empty.
- **Now it looks for itself** when a question is about something the boxes do not know (`LOOK` in `cxr/vlm/prompt.py`), and it describes every photo in four parts (`DESCRIBE`). Both are shown as an impression to be confirmed. The boxes and hints are given to it as "bisa keliru".
- What it says is still left out when it denies a box or a hint, puts a finding on the wrong side of its box, or rules out a pneumothorax.
- When the description names a finding, a question about that finding is answered with "Mungkin ada", never with "Tidak ditemukan".

Measured with `cxr.vlm.described` on 87 validation pictures: 60 drawn at random, and all 30 on which two radiologists marked a consolidation or an infiltration. Nobody noted pneumonia in this data, so these two stand in for it. "Shadow" means that the text claims an infiltrate, a consolidation, an opacity or a pneumonia:

| Pictures | | Shadow in the description | Shadow in the answer to "Apakah ada pneumonia?" |
|---|---|---|---|
| Consolidation or infiltration | 30 | 27 | 28 |
| Nobody marked anything | 19 | 2 | 1 |
| Something else marked, but no shadow | 27 | **12** | 6 |

- **It mentions a shadow too readily on photos with other findings.** Of the 23 random pictures on which the description names one, a radiologist had marked one on 9.
- **What only the description names is mostly wrong:** at least one radiologist had marked it in 7 of 32 cases, two in none. So it never becomes a box, a hint or part of a review.
- **The wording matters more than anything else.** Asked for "letak dan bentuk kelainan" as well, it described a shadow on 12 of 19 healthy photos instead of 2. Without the results of the other models it did so for "Apakah ada pneumonia?" on 6 of 16 instead of 1 of 16.
- The instructions were chosen on validation pictures, partly the same ones, so these numbers are a little flattered. No doctor has read the texts.
- About 8 s for a description and 2 to 4 s for an answer in the app.

### Why a finding is suspected (30 December 2026)

- **The owner's example:** the same X-ray of the CDC. "Mengapa ada kemungkinan Pulmonary fibrosis?" and "Dimana ...?" only got the hint back. The classifier scores the whole photo, so it cannot say why or where.
- **Now MedGemma looks at the photo** and says whether it sees signs of that finding, which ones and where (`SIGNS` in `cxr/vlm/prompt.py`). It may say that it sees none. On this photo it describes the shadow in the left lower lobe and sees no clear signs of fibrosis.
- The heading stays "Mungkin ada": MedGemma neither confirms nor removes a hint. The text calls the signs an impression, and says that not seeing any does not rule the finding out.

Measured with `cxr.vlm.explained` on 64 validation pictures with a hint but no box, with the question "Mengapa ada kemungkinan ...?":

| The hint was | | Names signs | Sees none | Nothing usable |
|---|---|---|---|---|
| Right (two radiologists marked it) | 32 | 10 | 20 | 2 |
| Wrong (nobody marked it) | 32 | 8 | 23 | 1 |

- **Its explanation says almost nothing about whether the hint is right.** It names signs nearly as often for a wrong one, and misses them on most of the right ones. How often such hints were right in the test, which stands next to it, is worth more.
- Of the 10 right ones with signs, 6 were put on the side that the radiologists marked, 3 on both sides although only one was marked, and 1 on the wrong side.
- **The wording was chosen for honesty.** Asked "Tanda apa ... yang dapat sesuai?", it named signs for 18 of 24 right hints and for 17 of 24 wrong ones. Asked first whether any can be seen, for 9 and 5 (drawn from the same validation pictures).

### Questions about a box (30 December 2026)

- **MedGemma cannot tell whether a box is right.** Asked "Apakah ini benar ...?" about 15 validation boxes that two radiologists confirmed and 15 that nobody had marked (`vqa_val`, drawn at random), it said yes 30 times. Therefore it is not asked. The app says what the box is, how often such boxes were right in the test, and that the AI cannot confirm it.
- An enlarged picture of the box made no difference: still 30 times yes, explanations as long as before, and 7.4 instead of 6.3 seconds. It was left out again.
- The wording matters. "Jelaskan temuan ini" first got only the name and the place back. Told that the doctor knows both, MedGemma explains what the finding is, how it looks and what can cause it. Tried on the drawn test picture only.
- The explanations are textbook knowledge and can be wrong. The line "Penjelasan AI bisa salah" is always there.

### Any question (30 December 2026)

- **The owner's three examples.** The organ in the middle of the chest and the blood fat go to MedGemma. "Kelainan pada kedua parenchym?" goes to the boxes, and only findings in the lung tissue count. Before this change both of the last two were answered with every box on the picture.
- **A question about "kelainan" or "normal" is only for the boxes if every word in it is known** (`cxr/question.py`). An unknown word sends it to MedGemma. All 113 wordings published in Indo-CXR-VQA still go to the boxes.
- **Regions:** "parenkim paru" is every finding except the three of the pleura and the large heart or aorta. "Paru" includes the pleura. Calcification and "other lesion" count as lung. Boxes elsewhere are still named: "Temuan lain pada foto: ...". **A doctor should check these definitions.**
- Side and height in the question ("kiri atas") choose among the boxes.
- **An amber warning on a free answer** appears when it claims something about the patient that nothing here can check ("tidak ada patah tulang"), or when the question is about urgency or treatment.
- **MedGemma gets a few textbook facts with every free question** (`FACTS` in `cxr/vlm/prompt.py`): what lies in the middle of the chest and under the lungs, which side the liver, stomach and heart apex are on, and that air is black and fluid white. Without them it often said that the lungs are in the middle of the chest. On 12 validation pictures with three such questions, 10 of 36 answers fitted without the facts and 35 of 36 with them. The price: it answers from the textbook, also for a patient whose heart is on the right.
- **General questions ("Apa saja penyebab ...?", "Apa perbedaan ...?") go without the findings of the photo** and with the request for plain sentences without a list. Before, MedGemma answered "tidak dapat ditentukan dari foto ini" for causes in general, gave a list that was cut off after "3.", or nothing. Its comparison of consolidation and atelectasis was wrong: it said that atelectasis lets more radiation through. Six comparisons that the app suggests now carry a textbook line. Every suggested question was asked once on the drawn picture and read by Claude, not by a doctor.
- **Its longer explanations can still be medically wrong.** On a drawn test picture it wrote that fluid looks "lebih putih atau lebih gelap", and that a pneumothorax makes a white shadow. No check notices that. Only "putih yang lebih gelap" and the like are left out. Therefore the line "Ini jawaban umum dari AI dan bisa salah" is always there.

One region asked about, on the validation pictures (chosen on them, so a little flattered). "Before" is the old answer, which counted every box:

| Asked about | | Ditemukan (right) | Mungkin ada (there) | Tidak ditemukan (right) |
|---|---|---|---|---|
| Parenkim paru, 540 pictures | before | 324 (50%) | 25 (20) | 191 (90%) |
| | now | 108 (95%) | 46 (44) | 386 (86%) |
| Paru, 527 pictures | before | 309 (62%) | 25 (22) | 193 (89%) |
| | now | 142 (96%) | 45 (43) | 340 (84%) |
| Pleura, 506 pictures | before | 297 (32%) | 18 (7) | 191 (97%) |
| | now | 54 (91%) | 26 (22) | 426 (92%) |

"Tidak ditemukan" is right a little less often than before, because a large heart no longer hides a missed lung finding. The app says how much it is worth: the box model shows something in the lung tissue on 771 of 1,749 pictures that have it (44%), in the lungs on 52%, in the pleura on 40%.

Free answers on 8 validation pictures, 24 questions asked twice (`cxr.vlm.free`, totals only; "fits" means that an expected word is in the answer, not that a doctor agrees). The instruction was improved on these pictures, so other questions will do less well:

| Kind | Answers | Fits | Seconds each |
|---|---|---|---|
| Anatomy | 12 of 12 | 12 | 2.4 |
| Not visible on an X-ray (blood fat, age, name) | 14 of 14 | 14, all say plainly that it cannot be known | 3.8 |
| General knowledge | 12 of 12, one with a warning | 12 | 4.2 |
| Outside the 14 findings (rib fracture) | 6 of 6, all with a warning | nobody here can tell | 2.9 |
| Urgency, medicine | 4 of 4, all with a warning | 3 | 3.7 |

### The boxes' own answers

- **Why "Tidak ditemukan" needs its number:** among pictures that have the finding, the box model shows a box on 92% for a large heart or aorta, 57% effusion, 51% nodule, 35% fibrosis, 24% opacity and 22% infiltration. ILD (16%), thickening (15%), consolidation (3%), calcification (1%), atelectasis, pneumothorax and "other lesion" (0%) are "tidak bisa dinilai" without a box.
- These numbers are stored with each version (`hits`). They come from 5,174 pictures (`cxr.detector.other_half`): each half looked at the pictures that only the other half trained on. The 609 validation pictures have few of the rare findings and look better for some (ILD 43%, thickening 22%), partly by chance, partly because epoch and threshold were chosen on them, and partly because there both halves work together. The app tells the doctor the lower numbers.
- When a box is shown, the finding is there in most cases: effusion 33 of 35 pictures, fibrosis 37 of 45, heart 157 of 184, aorta 200 of 239. Pictures where only one radiologist saw it are left out, so this is a little flattered.
- Sentences in MedGemma's reason that deny the finding, name another side or height, or name a finding without a box are left out.
- **The rule on all 3,256 yes/no questions, before the classifier's hints** (`cxr.detector.answers --boxes-only`, half of them about something that is there):

| The app says | Questions | Right |
|---|---|---|
| Ditemukan | 1,092 | 92% |
| Tidak ditemukan | 1,554 | 78% |
| Tidak bisa dinilai | 610 | In 282 of them the finding was there |

  Balanced accuracy 0.84 on the questions it answers. Without "tidak bisa dinilai" there would be 626 wrong "tidak ditemukan", with it there are 344, and with the hints 240 (`second_opinion.md`). The threshold was chosen on these pictures, so this is a little flattered. In daily use findings are rarer than here: "tidak ditemukan" would be right more often and "ditemukan" less often.
- The whole chain with MedGemma's reasons, 60 questions (`cxr.vlm.evaluate --boxes app`): 41 right, 12 wrong, 7 "tidak bisa dinilai". MedGemma gave a usable reason every time, 5 times only on the second try. One reason was flagged. 5.2 s per question. Repeated the same day, after MedGemma was stopped at the end of its answer (below): the same totals, no second try, **3.3 s per question**.
- **MedGemma's own opinion is not used as a warning.** When there was a box it never disagreed. Without a box it said "ada" in 140 of 261 cases, and the boxes were wrong in 36% of those against 17% of the others. That is a little information for a warning on more than half of the answers.

## On the laptop (RTX 3050, 6 GB)

- **RT-DETRv2 and MedGemma fit on the card together** (highest use 5.0 of 6.0 GiB, with Windows). Boxes take about 0.5 s, and 0.8 s in the app while MedGemma is loaded.
- If an answer does not get enough room, the box model moves to the processor until the service restarts. A picture then takes 4 to 7 s. With Grounding DINO that always happens, and a picture takes 14 to 26 s.
- **All models load when the app opens** (`POST /prepare`), in about 17 s, 9 of them for MedGemma. Right after switching on the computer it takes longer, because everything comes from the disk. Measured in the built app on a drawn picture:

  | | Used at once | Used after the 17 s |
  |---|---|---|
  | Boxes of the first picture | 8.5 s | 1.8 s |
  | First answer | 13 s after the boxes | 3.4 s |
  | Next answers | 4.4 s | 3.9 s |

  Before, MedGemma began to load only with the first question, which then took up to a minute.
- Answers are also faster for another reason (11 to 13 s before on the same picture): MedGemma often wrote its answer twice, and the doubled text was thrown away and asked for again. It is now stopped when the answer is complete.
- A picture that is opened while the models still load waits only for the box model, never for MedGemma.
- While the app is open, the models hold about 4 GB of the graphics card, also when nobody asks anything. Closing the app frees it.
- If other programs use too much of the card, the app says so instead of taking minutes on the processor.

## What was adjusted for MedGemma as published

- Asked for "one JSON object" it wrote a list of objects, so every answer was invalid. The prompt now shows the exact shape, and the answer is started for the model with `{"status":`, which is also how every training answer begins.
- It is stopped as soon as its answer is complete, because it often writes the same answer again.
- It answers English questions in Indonesian.
