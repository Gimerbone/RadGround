"""One opened file: pixels, size, midline and, for DICOM, its header in readable form.

Header values can identify a patient. They are returned to the app and go nowhere else.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import pydicom
from PIL import Image, ImageOps, UnidentifiedImageError
from pydicom.dataelem import DataElement

from cxr.data.dicom import to_uint8
from cxr.data.midline import midline_share

Kind = Literal["dicom", "png", "jpeg"]
BINARY = {"OB", "OD", "OF", "OL", "OV", "OW", "UN"}
MAX_VALUE = 200


class NotAnImage(ValueError):
    """Not PNG, JPEG or DICOM, or broken."""


class UnsupportedImage(ValueError):
    """A readable file without one greyscale picture."""


@dataclass(frozen=True)
class Tag:
    tag: str
    name: str
    value: str


@dataclass(frozen=True)
class TagGroup:
    title: str
    tags: list[Tag]


@dataclass(frozen=True)
class Study:
    study_id: str
    kind: Kind
    pixels: np.ndarray  # uint8, height x width, original resolution
    midline_px: float
    warnings: list[str] = field(default_factory=list)
    tag_groups: list[TagGroup] = field(default_factory=list)
    all_tags: list[Tag] = field(default_factory=list)

    @property
    def width(self) -> int:
        return self.pixels.shape[1]

    @property
    def height(self) -> int:
        return self.pixels.shape[0]


_GROUPS: dict[str, tuple[tuple[str, str], ...]] = {
    "Pasien": (
        ("PatientName", "Nama"),
        ("PatientID", "Nomor pasien"),
        ("PatientBirthDate", "Tanggal lahir"),
        ("PatientAge", "Usia"),
        ("PatientSex", "Jenis kelamin"),
    ),
    "Pemeriksaan": (
        ("StudyDate", "Tanggal"),
        ("StudyTime", "Jam"),
        ("StudyDescription", "Pemeriksaan"),
        ("SeriesDescription", "Seri"),
        ("AccessionNumber", "Nomor akses"),
        ("InstitutionName", "Institusi"),
        ("ReferringPhysicianName", "Dokter pengirim"),
    ),
    "Gambar": (
        ("Modality", "Modalitas"),
        ("BodyPartExamined", "Bagian tubuh"),
        ("ViewPosition", "Posisi foto"),
        ("PatientOrientation", "Orientasi pasien"),
        ("ImageLaterality", "Sisi"),
        ("Columns", "Lebar (px)"),
        ("Rows", "Tinggi (px)"),
        ("PixelSpacing", "Jarak piksel (mm)"),
        ("ImagerPixelSpacing", "Jarak piksel detektor (mm)"),
        ("BitsStored", "Bit per piksel"),
        ("PhotometricInterpretation", "Jenis skala abu"),
        ("WindowCenter", "Pusat jendela"),
        ("WindowWidth", "Lebar jendela"),
    ),
    "Alat": (
        ("Manufacturer", "Pabrikan"),
        ("ManufacturerModelName", "Model"),
        ("KVP", "Tegangan (kVp)"),
        ("ExposureTime", "Waktu paparan (ms)"),
        ("XRayTubeCurrent", "Arus tabung (mA)"),
        ("Exposure", "Paparan (mAs)"),
    ),
}
_SEX = {"M": "Laki-laki", "F": "Perempuan", "O": "Lainnya"}
_AGE = {"Y": "tahun", "M": "bulan", "W": "minggu", "D": "hari"}


def _plain(element: DataElement) -> str:
    value = element.value
    if value is None:
        return ""
    if element.VR == "SQ":
        return f"{len(value)} bagian"
    parts = value if isinstance(value, pydicom.multival.MultiValue) else [value]
    text = " / ".join(str(v).strip() for v in parts)
    return text if len(text) <= MAX_VALUE else text[: MAX_VALUE - 1] + "…"


def _readable(element: DataElement) -> str:
    text = _plain(element)
    if element.VR == "PN":
        return " ".join(text.replace("^", " ").replace("=", " ").split())
    if element.VR == "DA" and len(text) == 8 and text.isdigit():
        return f"{text[6:]}-{text[4:6]}-{text[:4]}"
    if element.VR == "TM" and len(text) >= 4 and text[:4].isdigit():
        return f"{text[:2]}.{text[2:4]}"
    if element.VR == "AS" and len(text) == 4 and text[:3].isdigit() and text[3] in _AGE:
        return f"{int(text[:3])} {_AGE[text[3]]}"
    if element.keyword == "PatientSex":
        return _SEX.get(text, text)
    return text


def _number(element: DataElement) -> str:
    return f"({element.tag.group:04X},{element.tag.element:04X})"


def tag_groups(ds: pydicom.Dataset) -> list[TagGroup]:
    groups = []
    for title, wanted in _GROUPS.items():
        tags = [
            Tag(_number(ds[key]), name, value)
            for key, name in wanted
            if key in ds and (value := _readable(ds[key]))
        ]
        if tags:
            groups.append(TagGroup(title, tags))
    return groups


def all_tags(ds: pydicom.Dataset) -> list[Tag]:
    out = []
    for key in ds.keys():
        try:
            element = ds[key]
            if element.VR not in BINARY:
                out.append(Tag(_number(element), element.name, _plain(element)))
        except Exception:  # one unreadable private tag must not hide the rest
            number = f"({key.group:04X},{key.element:04X})"
            out.append(Tag(number, "Tidak terbaca", ""))
    return out


def dicom_warnings(ds: pydicom.Dataset) -> list[str]:
    """What the header says against a standard frontal chest picture."""

    def text(key: str) -> str:
        return _plain(ds[key]).upper() if key in ds else ""

    out = []
    view = text("ViewPosition")
    if view and view not in ("PA", "AP"):
        out.append(f"Foto ini tampaknya bukan tampak depan (ViewPosition: {view}).")
    part = text("BodyPartExamined")
    if part and not any(word in part for word in ("CHEST", "THORAX", "TORAX", "LUNG", "DADA")):
        out.append(f"Foto ini tampaknya bukan foto dada (BodyPartExamined: {part}).")
    modality = text("Modality")
    if modality and modality not in ("DX", "CR", "RG", "DR"):
        out.append(f"Berkas ini tampaknya bukan foto rontgen (Modality: {modality}).")
    # First value: where the patient lies towards the right edge of the picture.
    if text("PatientOrientation").startswith("R"):
        out.append(
            "Menurut data DICOM, gambar ini tercermin: sisi kanan pasien ada di kanan gambar. "
            "Label kanan dan kiri bisa terbalik."
        )
    return out


def _open_picture(data: bytes) -> tuple[Kind, np.ndarray]:
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG")) as image:
            kind: Kind = "png" if image.format == "PNG" else "jpeg"
            image = ImageOps.exif_transpose(image)
            if image.mode.startswith(("I", "F")):  # more than 8 bits: convert("L") would clip
                values = np.asarray(image, np.float64)
                span = values.max() - values.min()
                pixels = np.rint((values - values.min()) / (span or 1) * 255).astype(np.uint8)
            else:
                pixels = np.asarray(image.convert("L"))
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        raise NotAnImage from error
    except Image.DecompressionBombError as error:
        raise UnsupportedImage from error
    return kind, pixels


def read_study(data: bytes) -> Study:
    study_id = hashlib.sha256(data).hexdigest()
    warnings: list[str] = []
    groups: list[TagGroup] = []
    tags: list[Tag] = []
    if data[128:132] == b"DICM":
        kind: Kind = "dicom"
        try:
            ds = pydicom.dcmread(io.BytesIO(data))
        except Exception as error:
            raise NotAnImage from error
        if "PixelData" not in ds or str(ds.get("PhotometricInterpretation")) not in (
            "MONOCHROME1",
            "MONOCHROME2",
        ):
            raise UnsupportedImage
        try:
            pixels = to_uint8(ds).image
        except Exception as error:  # broken or unusual pixel data, many decoder-specific types
            raise UnsupportedImage from error
        warnings, groups, tags = dicom_warnings(ds), tag_groups(ds), all_tags(ds)
    else:
        kind, pixels = _open_picture(data)
    middle = midline_share(Image.fromarray(pixels)) * pixels.shape[1]
    return Study(study_id, kind, pixels, middle, warnings, groups, tags)
