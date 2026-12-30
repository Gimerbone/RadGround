"""Which model versions the desktop app has, and which ones it uses.

    uv run python -m cxr.releases                  # list them
    uv run python -m cxr.releases use <version>    # switch, then restart the service in the app

``data/detector`` finds the boxes, ``data/classifier`` gives a second opinion on the whole picture
and ``data/vlm`` answers questions. Each has a folder per version
under ``releases``, and its ``release.json`` is a copy of the one in use. Nothing is deleted here.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from cxr.gates import ROOT

KINDS = {
    "detector": "finds the boxes",
    "classifier": "second opinion on the whole picture",
    "vlm": "answers questions",
}


def new_version(folder: Path, name: str) -> tuple[str, Path]:
    """A name that is still free, and its folder."""
    base = f"{name}-{date.today():%Y%m%d}"
    version, number = base, 1
    while (folder / "releases" / version).exists():
        number += 1
        version = f"{base}-{number}"
    return version, folder / "releases" / version


def _write(file: Path, release: dict) -> None:
    partial = file.with_suffix(".partial")
    partial.write_text(json.dumps(release, indent=1), encoding="utf-8")
    partial.replace(file)


def publish(folder: Path, release: dict) -> None:
    """Store a finished version and use it from now on. The app warns when it reads "untrained" in
    the name, which also stays in every saved review."""
    if ("untrained" in release["version"]) == release["trained"]:
        raise ValueError("the name must say whether the model is untrained")
    _write(folder / "releases" / release["version"] / "release.json", release)
    _write(folder / "release.json", release)


def current(folder: Path) -> dict | None:
    file = folder / "release.json"
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None


def every(folder: Path) -> list[dict]:
    files = sorted((folder / "releases").glob("*/release.json"))
    return [json.loads(f.read_text(encoding="utf-8")) for f in files]


def use(data: Path, version: str) -> str:
    """Switch to a stored version. Returns which of the models it is."""
    for kind in KINDS:
        for release in every(data / kind):
            if release["version"] == version:
                _write(data / kind / "release.json", release)
                return kind
    raise SystemExit(f"There is no version called {version}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", nargs="?", choices=["use"])
    p.add_argument("version", nargs="?")
    a = p.parse_args()
    data = ROOT / "data"
    if a.action:
        if not a.version:
            p.error("which version?")
        use(data, a.version)
    for kind, what in KINDS.items():
        used = current(data / kind)
        print(f"{kind} ({what})")
        for release in every(data / kind):
            mark = "*" if used and used["version"] == release["version"] else " "
            print(f"  {mark} {release['version']}{'' if release['trained'] else '  (untrained)'}")


if __name__ == "__main__":
    main()
