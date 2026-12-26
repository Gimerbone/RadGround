"""Section 0 of the handoff as code: gated steps stop until the owner says yes."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


class GateClosed(RuntimeError):
    pass


def require(gate: str, path: Path = ROOT / "configs/gates.yaml") -> None:
    value = yaml.safe_load(path.read_text(encoding="utf-8")).get(gate)
    if value is not True:  # a quoted "yes" is not a yes
        raise GateClosed(f"'{gate}' is not true in {path.name}. The owner has to confirm it first.")


def load_paths(path: Path = ROOT / "configs/paths.yaml") -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))
