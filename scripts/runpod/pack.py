"""Pack what the training pod needs. The locked test images and their labels stay here.

    uv run python scripts/runpod/pack.py

Writes ``data/upload/data.tar`` (pictures, boxes, splits) and ``data/upload/code.tar`` (the last
commit). Both are ignored by Git. Prints totals only.
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path

from cxr.gates import ROOT, require


def pack(data: Path, out: Path) -> dict:
    def read(name: str):
        return json.loads((data / name).read_text())

    names = ("det_fold_0", "det_fold_1", "vqa_val")
    splits = {n: read(f"splits/{n}.json") for n in names}
    ids = sorted({i for part in splits.values() for i in part})
    if set(ids) & set(read("splits/vqa_test.json")):
        raise SystemExit("a test image is in a training or validation list")
    small = {f"splits/{n}.json": part for n, part in splits.items()}
    small |= {f: {i: read(f)[i] for i in ids} for f in ("truth.json", "sizes.json")}
    middles = read("midlines.json")
    small["midlines.json"] = {i: middles[i] for i in ids}
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out / "data.tar", "w") as tar:
        for name, value in small.items():
            body = json.dumps(value).encode()
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
        for i in ids:
            tar.add(data / "png" / f"{i}.png", f"png/{i}.png")
    return {"pictures": len(ids), "gb": round((out / "data.tar").stat().st_size / 1e9, 2)}


def main() -> None:
    require("dua_signed")
    require("cloud_processing_ok")
    out = ROOT / "data/upload"
    total = pack(ROOT / "data", out)
    code = str(out / "code.tar")
    subprocess.run(["git", "archive", "-o", code, "HEAD", "src", "configs", "scripts/runpod",
                    "pyproject.toml", "uv.lock", "README.md"], cwd=ROOT, check=True)  # fmt: skip
    lines = []
    for name in ("data.tar", "code.tar"):
        with (out / name).open("rb") as file:
            lines.append(f"{hashlib.file_digest(file, 'sha256').hexdigest()}  {name}\n")
    (out / "SHA256SUMS").write_text("".join(lines), newline="\n")
    print(json.dumps(total))


if __name__ == "__main__":
    main()
