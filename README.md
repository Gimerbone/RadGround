# CXR assistant (Viskom VG-CXR)

Research prototype. A detector (RT-DETRv2, which did better than a visual grounding model: [docs/comparison.md](docs/comparison.md)) decides **what is there and where**, a classifier on RAD-DINO hints at what the detector may have missed ([docs/second_opinion.md](docs/second_opinion.md)), MedGemma explains the answer in Indonesian, and plain code checks that the two agree. A desktop app lets a doctor correct the boxes and ask questions ([app/README.md](app/README.md)).
Not for diagnosis.

- Plan: [docs/HANDOFF.md](docs/HANDOFF.md)
- Models, and how to switch them: [docs/models.md](docs/models.md)
- Status and open questions: [docs/status.md](docs/status.md)
- Decisions that depart from the plan: [docs/decisions.md](docs/decisions.md)
- Text audit: [docs/data_audit.md](docs/data_audit.md)

```
uv sync
uv run pytest
```

No X-rays, image IDs, annotations or model weights are in this repository. VinDr-CXR is available from [PhysioNet](https://physionet.org/content/vindr-cxr/1.0.0/) under its own terms. To check every push for them:

```
printf '#!/bin/sh\nexec uv run --no-sync python scripts/safe_to_push.py\n' > .git/hooks/pre-push
```
