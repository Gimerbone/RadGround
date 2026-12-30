"""Builds the desktop app for others: ``release/RadGround.exe``.

    uv run python scripts/build_release.py

Rust writes the folders of its packages into a program, and with them the name of the Windows user.
They are replaced here. Refuses an app that still holds the user folder, an email address or a key.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Not the folder of everyday builds: other settings there mean compiling everything again each time,
# and an app that is open cannot be replaced.
TARGET = ROOT / "app/src-tauri/target/for-others"
BUILT = TARGET / "release/cxr-app.exe"
RELEASE = ROOT / "release/RadGround.exe"
VERSION = re.compile(r'^version = "([^"]+)"', re.MULTILINE)


def versions() -> dict[str, str]:
    """They are written down in four places and must agree."""
    found = {
        name: json.loads((ROOT / name).read_text(encoding="utf-8"))["version"]
        for name in ("app/package.json", "app/src-tauri/tauri.conf.json")
    }
    for name in ("app/src-tauri/Cargo.toml", "pyproject.toml"):
        found[name] = VERSION.search((ROOT / name).read_text(encoding="utf-8")).group(1)
    return found


def private(program: bytes) -> list[str]:
    user = re.escape(Path.home().name.encode())
    looked_for = {
        "user folder": rb"(?i)users[\\/]+" + user,
        "email address": rb"[\w.+-]+@(?:gmail|yahoo|outlook|hotmail)\.",
        "key": rb"\bhf_[A-Za-z0-9]{20,}|\bgh[pousr]_[A-Za-z0-9]{20,}|\brpa_[A-Za-z0-9]{20,}",
    }
    return [name for name, pattern in looked_for.items() if re.search(pattern, program)]


def main() -> None:
    found = versions()
    if len(set(found.values())) != 1:
        sys.exit(f"The versions differ: {found}")
    cargo = os.environ.get("CARGO_HOME", str(Path.home() / ".cargo"))
    new_names = {cargo: "cargo", str(ROOT): "radground", str(Path.home()): "home"}
    # The last one that fits counts, so the longest comes last.
    flags = [f"--remap-path-prefix={old}={new_names[old]}" for old in sorted(new_names, key=len)]
    subprocess.run(
        ["npm.cmd" if os.name == "nt" else "npm", "run", "tauri", "build", "--", "--no-bundle"],
        cwd=ROOT / "app",
        env={
            **os.environ,
            "CARGO_TARGET_DIR": str(TARGET),
            "CARGO_ENCODED_RUSTFLAGS": "\x1f".join(flags),
        },
        check=True,
    )
    program = BUILT.read_bytes()
    if bad := private(program):
        sys.exit(f"Not released, the app holds: {', '.join(bad)}")
    RELEASE.parent.mkdir(exist_ok=True)
    shutil.copyfile(BUILT, RELEASE)
    print(f"{RELEASE.name} {next(iter(found.values()))}, {len(program) / 2**20:.1f} MB")
    print("SHA-256", hashlib.sha256(program).hexdigest())


if __name__ == "__main__":
    main()
