"""Refuses a push that would publish X-ray data, image IDs, secrets or a private email address.

    uv run python scripts/safe_to_push.py [--all]

Git runs it before every push (.git/hooks/pre-push). It reads every version of every file that
GitHub does not have yet, or with --all the whole history. Prints file names and counts, never
what it found.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 5 * 2**20
FORBIDDEN = {
    "private key": rb"-----BEGIN [A-Z ]*PRIVATE KEY",
    "Hugging Face token": rb"\bhf_[A-Za-z0-9]{20,}",
    "RunPod key": rb"\brpa_[A-Za-z0-9]{20,}",
    "GitHub token": rb"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}",
    "API key": rb"\b(?:sk-[A-Za-z0-9-]{20,}|AKIA[0-9A-Z]{16})",
    "email address": rb"[\w.+-]+@(?:gmail|yahoo|outlook|hotmail)\.",
}
DATA = {".dcm", ".dicom", ".csv", ".parquet", ".jsonl", ".pt", ".pth", ".safetensors", ".gguf"}
CODE = re.compile(rb"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])")


def git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True)
    return done.stdout.decode("utf-8", "replace")


def image_ids(folder: Path) -> set[bytes]:
    lists = [json.loads(f.read_text(encoding="utf-8")) for f in folder.glob("*.json")]
    return {i.encode() for found in lists for i in found if isinstance(i, str)}


def problems(path: str, data: bytes, ids: set[bytes]) -> list[str]:
    found = [name for name, pattern in FORBIDDEN.items() if re.search(pattern, data)]
    if ids & set(CODE.findall(data)):
        found.append("image ID")
    if Path(path).suffix.lower() in DATA or data[128:132] == b"DICM":
        found.append("data or model file")
    if len(data) > MAX_BYTES:
        found.append("over 5 MB")
    return found


def new_files(which: list[str]) -> Iterator[tuple[str, bytes]]:
    lines = [line.partition(" ") for line in git("rev-list", "--objects", *which).splitlines()]
    wanted = [(sha, path) for sha, _, path in lines if path]
    command = ["git", "cat-file", "--batch"]
    with subprocess.Popen(command, cwd=ROOT, stdin=-1, stdout=-1) as reader:
        for sha, path in wanted:
            reader.stdin.write(sha.encode() + b"\n")
            reader.stdin.flush()
            _, kind, size = reader.stdout.readline().split()
            data = reader.stdout.read(int(size))
            reader.stdout.read(1)
            if kind == b"blob":
                yield path, data
        reader.stdin.close()


def main() -> None:
    which = ["HEAD"] if "--all" in sys.argv else ["HEAD", "--not", "--remotes=origin"]
    ids = image_ids(ROOT / "data/splits")
    if not ids:
        sys.exit("Not pushed: data/splits is missing, so image IDs cannot be recognised.")
    checked, bad = 0, []
    for path, data in new_files(which):
        checked += 1
        bad += [f"{path}: {name}" for name in problems(path, data, ids)]
    texts = git("log", "--format=%ae %ce %B", *which).encode()
    bad += [f"commit messages: {name}" for name in problems("", texts, ids)]
    if bad:
        sys.exit("Not pushed:\n  " + "\n  ".join(sorted(set(bad))))
    print(f"safe to push: {checked} file versions checked against {len(ids)} image IDs")


if __name__ == "__main__":
    main()
