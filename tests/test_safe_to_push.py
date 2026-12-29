import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

from safe_to_push import problems  # noqa: E402

ID = b"0123456789abcdef" * 2


@pytest.mark.parametrize(
    ("path", "data", "problem"),
    [
        ("a.md", b"image " + ID + b".png", "image ID"),
        ("a.py", b"token = 'hf_" + b"a" * 34 + b"'", "Hugging Face token"),
        ("a.txt", b"-----BEGIN OPENSSH " + b"PRIVATE KEY-----", "private key"),
        ("a.md", b"someone@" + b"gmail.com", "email address"),
        ("a.csv", b"x", "data or model file"),
        ("picture", b"\0" * 128 + b"DICM", "data or model file"),
        ("a.png", b"\0" * (5 * 2**20 + 1), "over 5 MB"),
    ],
)
def test_what_must_not_be_published(path, data, problem):
    assert problems(path, data, {ID}) == [problem]


def test_ordinary_files_pass():
    assert problems("uv.lock", b"sha256:" + b"ab" * 32 + b" " + b"cd" * 16, {ID}) == []
