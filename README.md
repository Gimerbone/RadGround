# CXR assistant (Viskom VG-CXR)

Research prototype. A visual grounding model decides **where** (see [docs/grounding.md](docs/grounding.md); not trained yet), MedGemma explains in Indonesian, and plain code checks that the two agree.
Not for diagnosis.

- Plan: [docs/HANDOFF.md](docs/HANDOFF.md)
- Status and open questions: [docs/status.md](docs/status.md)
- Decisions that depart from the plan: [docs/decisions.md](docs/decisions.md)
- Text audit: [docs/data_audit.md](docs/data_audit.md)

```
uv sync
uv run pytest
```
