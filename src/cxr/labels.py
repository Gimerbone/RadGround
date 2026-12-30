"""Finding names. Always written as the dataset writes them (see docs/glossary.md)."""

from __future__ import annotations

import re

FINDINGS: tuple[str, ...] = (
    "Aortic enlargement",
    "Atelectasis",
    "Calcification",
    "Cardiomegaly",
    "Consolidation",
    "ILD",
    "Infiltration",
    "Lung Opacity",
    "Nodule/Mass",
    "Other lesion",
    "Pleural effusion",
    "Pleural thickening",
    "Pneumothorax",
    "Pulmonary fibrosis",
)
NO_FINDING = "No finding"

# The 8 local VinDr-CXR labels that the VQA set does not use. An image carrying one of
# these is abnormal, so it must never be counted as normal.
EXTRA_LOCAL_LABELS: tuple[str, ...] = (
    "Clavicle fracture",
    "Edema",
    "Emphysema",
    "Enlarged PA",
    "Lung cavity",
    "Lung cyst",
    "Mediastinal shift",
    "Rib fracture",
)

# Used to read which finding a question asks about and which ones an answer claims.
# Boxes are never chosen by name.
_ALIASES: dict[str, tuple[str, ...]] = {
    "Aortic enlargement": (
        "pembesaran aorta",
        "pelebaran aorta",
        "aorta melebar",
        "aorta membesar",
    ),
    "Atelectasis": ("atelektasis",),
    "Calcification": ("kalsifikasi",),
    "Cardiomegaly": ("kardiomegali", "pembesaran jantung", "jantung membesar"),
    "Consolidation": ("konsolidasi",),
    "ILD": ("interstitial lung disease", "penyakit paru interstisial"),
    "Infiltration": ("infiltrasi", "infiltrat"),
    "Lung Opacity": ("opasitas paru", "paru-paru opacity", "opasitas", "opacity"),
    "Nodule/Mass": ("nodul/massa", "nodule/massa", "nodul", "nodule", "massa", "mass"),
    "Other lesion": ("lesi lain", "lesi lainnya"),
    "Pleural effusion": ("efusi pleura", "cairan pleura"),
    "Pleural thickening": ("penebalan pleura",),
    "Pneumothorax": ("pneumotoraks", "pneumothoraks", "pneumotorax"),
    "Pulmonary fibrosis": ("fibrosis paru", "fibrosis pulmonal"),
}
_PATTERNS = sorted(
    ((alias, label) for label in FINDINGS for alias in (label.lower(), *_ALIASES[label])),
    key=lambda pair: -len(pair[0]),
)
_REGEX = [(re.compile(rf"(?<!\w){re.escape(a)}(?!\w)", re.IGNORECASE), lab) for a, lab in _PATTERNS]


def mentioned_findings(text: str) -> set[str]:
    """Labels named in a text, longest name first so 'opasitas paru' is not read twice."""
    found: set[str] = set()
    rest = text
    for regex, label in _REGEX:
        if regex.search(rest):
            found.add(label)
            rest = regex.sub(" ", rest)
    return found


def starts_with_finding(text: str) -> bool:
    return any(regex.match(text) for regex, _ in _REGEX)


def without_findings(text: str) -> tuple[str, int]:
    """The text without the names of findings, and how many there were."""
    count = 0
    for regex, _ in _REGEX:
        text, n = regex.subn(" ", text)
        count += n
    return text, count
