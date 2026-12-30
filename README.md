<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/radground-dark.png">
    <img src="docs/images/radground.png" alt="RadGround: Detection-Grounded Visual Question Answering for Chest X-rays in Indonesian" width="620">
  </picture>
</p>

RadGround is a desktop app for frontal chest X-rays. It marks findings with boxes, answers questions in Indonesian, and shows which boxes an answer rests on. A doctor can correct everything and save the review. All of it runs on one computer; no X-ray leaves it.

> [!WARNING]
> **Research prototype. Not for diagnosis.** It misses findings, and some kinds it never finds ([How well it works](#how-well-it-works)). A doctor has to check every result.

![RadGround on a public chest X-ray: asked whether there is pneumonia, it describes a shadow in the lower left lung](docs/images/pneumonia.png)

<p align="center"><em>Asked "Apakah ada pneumonia?", RadGround points to the lower left lung. The CDC describes this X-ray as early pneumonia of the left lower lobe.<br>X-ray: CDC/ Dr. Thomas Hooten, <a href="https://wwwn.cdc.gov/PHIL/Details.aspx?pid=5800">PHIL #5800</a>, public domain. The CDC does not endorse this project.</em></p>

## What it does

- **Opens** DICOM, PNG and JPEG, one at a time or a whole folder as a list. DICOM details stay in a side panel until someone wants them.
- **Marks 14 kinds of findings** with boxes, each kind in its own colour.
- **Describes the photo in words**, part by part: lungs, pleura and diaphragm, heart and mediastinum, bones and soft tissue.
- **Answers questions in Indonesian**: about findings, a region of the lungs, one particular box, or anything else. It suggests questions that fit the picture.
- **Says when it does not know.** Besides "Ditemukan" and "Tidak ditemukan" there is "Mungkin ada" and "Tidak bisa dinilai".
- **Lets the doctor decide**: move, resize, rename, add or remove boxes, then save. The AI's own version is kept next to the doctor's.

| The photo in words | An answer and the box it rests on |
|---|---|
| ![The description of the same public X-ray, part by part](docs/images/description.png) | ![A box around the effusion that the answer names, on a drawn picture](docs/images/app.png) |
| The X-ray of the CDC from above. Nobody has confirmed the hint at fibrosis: the CDC names only the pneumonia. | A drawn picture with invented findings, not a patient. |

## How it works

1. **RT-DETRv2** finds the boxes. They decide what is there and where.
2. **A small classifier on RAD-DINO** looks at the whole picture and hints at what the boxes may have missed ("Mungkin ada").
3. **MedGemma 1.5 4B** describes the photo, explains the answers, and says what it sees when a question is not about the 14 findings ("Apakah ada pneumonia?"). That is an impression and always marked as one.
4. **Plain code** compares the text with the boxes and leaves out what contradicts them.

## Hardware

| | Minimum | Recommended |
|---|---|---|
| Graphics card | NVIDIA GeForce RTX 20 series or newer, **6 GB** | NVIDIA GeForce RTX 30 series or newer, **8 GB or more** |
| Graphics driver | 580 or newer | The latest |
| Memory (RAM) | 16 GB | 32 GB |
| Processor | 64-bit, 4 cores | 64-bit, 8 cores or more |
| Free disk space | 10 GB, SSD | 20 GB, SSD (enough to build the app too) |
| Screen | 1280 x 720 | 1920 x 1080 |
| System | Windows 11, 64-bit | Windows 11, 64-bit |

**Only one computer has been tested:** a laptop with an RTX 3050 (6 GB), a Core i7-13650HX and 20 GB of RAM. The minimum is worked out from what the app used there. The recommended column is an estimate.

| Measured on that laptop | |
|---|---|
| Graphics memory, all three models | 4.1 GB at most, so close games and other AI programs |
| RAM, without the window itself | 4.6 GB while the models load, then 2.5 GB |
| Loading the models after the start | 17 seconds, or about a minute the first time after switching on |
| Boxes | 1.8 seconds for the first picture, then about half a second |
| An answer | 2 to 5 seconds |
| Disk | 3.5 GB for Python and its packages, 3.8 GB for the models |

**Without a suitable NVIDIA card** the app still opens pictures, marks findings (about 4 seconds for a picture on the processor) and saves reviews. It cannot answer questions.

## Install and run

Needs Windows 11, [Git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/). There is no installer: the app uses the Python part in this folder.

```powershell
git clone https://github.com/Gimerbone/RadGround.git
cd RadGround
uv sync
```

Then download `RadGround.exe` from the [latest release](https://github.com/Gimerbone/RadGround/releases/latest), put it into the `RadGround` folder and open it. It has to stay in that folder, or `CXR_HOME` has to name the folder. The app is not signed, so Windows may warn before the first start.

To build the app yourself, install [Node](https://nodejs.org/) 22.12 or later, [Rust](https://rustup.rs/) and the Visual Studio C++ Build Tools as well:

```powershell
cd app
npm ci
npm run tauri build -- --no-bundle
.\src-tauri\target\release\cxr-app.exe
```

**The models are not in this repository.** Without them the app opens, edits and saves, but finds and answers nothing. How to add and switch them: [docs/models.md](docs/models.md). MedGemma needs its terms accepted on [Hugging Face](https://huggingface.co/google/medgemma-1.5-4b-it).

## How well it works

Measured on 609 validation pictures. The final test has not been run yet.

- **Boxes:** mAP50 of 0.348 over the 14 findings (95% range 0.318 to 0.398).
- **Good:** a large heart or aorta gets a box in 92% of the pictures that have one.
- **Weak:** effusion 57%, nodule or mass 51%, fibrosis 35%, lung opacity 24%, infiltration 22%, interstitial lung disease 16%, pleural thickening 15%.
- **Hardly ever or never found:** consolidation (3%), calcification (1%), atelectasis, pneumothorax and "other lesion".

The share of pictures with a box comes from 5,174 training pictures, each judged by the half of the model that had not seen it.

| On 3,256 yes/no questions, the app says | Times | |
|---|---|---|
| Ditemukan | 1,092 | right in 92% |
| Mungkin ada | 213 | it was there in 92% |
| Tidak ditemukan | 1,437 | right in 83% |
| Tidak bisa dinilai | 514 | no verdict |

Half of these questions are about something that is there. That is far more than in daily work, where "Mungkin ada" will be right much less often.

What MedGemma writes by itself, such as the description, has not been checked by a doctor and is often wrong. On 87 validation pictures it mentioned a lung shadow on 27 of 30 that had a consolidation or infiltration, on 2 of 19 healthy ones, but also on 12 of 27 with only other findings. The app asks the reader to confirm every such text.

## Data and privacy

- The models learned from [VinDr-CXR](https://physionet.org/content/vindr-cxr/1.0.0/), which PhysioNet gives out under its own terms. **No X-rays, image IDs, annotations or model weights are in this repository.** The screenshots show drawn pictures and one public X-ray of the CDC ([docs/images/phil-5800.jpg](docs/images/phil-5800.jpg)).
- The app talks only to its own service on the same computer. No telemetry, no cloud.
- Reviews are files in `data/reviews`, which Git ignores.

## Read more

| | |
|---|---|
| [app/README.md](app/README.md) | The app: screens, shortcuts, tests, privacy, limits |
| [docs/models.md](docs/models.md) | The models, how to switch them, how good the answers are |
| [docs/comparison.md](docs/comparison.md) | RT-DETRv2 against Grounding DINO |
| [docs/second_opinion.md](docs/second_opinion.md) | The classifier behind "Mungkin ada" |
| [docs/data_audit.md](docs/data_audit.md) | Faults found in the question data |
| [docs/status.md](docs/status.md) | Where the project stands |
| [docs/decisions.md](docs/decisions.md) | Choices and their reasons |
| [docs/HANDOFF.md](docs/HANDOFF.md) | The original plan |

## For developers

```powershell
uv run pytest -q
```

The tests use drawn pictures, and one of them the public X-ray of the CDC. Those of the app are listed in [app/README.md](app/README.md#check).

Before the first push, add the check that keeps X-rays, image IDs and secrets out of GitHub (in Git Bash):

```bash
printf '#!/bin/sh\nexec uv run --no-sync python scripts/safe_to_push.py\n' > .git/hooks/pre-push
```
