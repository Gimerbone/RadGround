"""Draws made-up chests for the end-to-end test: python files.py FOLDER

FOLDER/pasien is a folder of 40 X-rays and two other files, FOLDER/banyak has 500 small ones.
found.json holds what the invented detector says about them, by the SHA-256 of the file.

Nothing here comes from a real X-ray. The letter L is the patient's left, on the right.
"""

import hashlib
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import DigitalXRayImageStorageForPresentation, ExplicitVRLittleEndian, generate_uid

W, H = 2000, 2400


def chest() -> Image.Image:
    image = Image.new("L", (W, H), 18)

    def soft(shape, box, fill, blur):
        layer = Image.new("L", (W, H), 0)
        getattr(ImageDraw.Draw(layer), shape)(box, fill=255)
        image.paste(fill, (0, 0, W, H), layer.filter(ImageFilter.GaussianBlur(blur)))

    soft("ellipse", (140, 240, 1860, 2880), 118, 28)
    soft("ellipse", (760, 0, 1240, 680), 130, 28)
    soft("ellipse", (336, 460, 936, 1940), 34, 32)
    soft("ellipse", (1080, 460, 1680, 1940), 34, 32)
    soft("rectangle", (956, 180, 1052, 2300), 150, 20)
    soft("ellipse", (750, 1200, 1470, 1880), 168, 32)
    soft("ellipse", (300, 1780, 900, 2060), 128, 40)
    soft("ellipse", (1388, 608, 1492, 712), 92, 12)
    ribs = Image.new("L", (W, H), 0)
    draw = ImageDraw.Draw(ribs)
    for i in range(9):
        y = 560 + i * 156
        draw.arc((280, y, 1030, y + 420), 195, 330, fill=70, width=30)
        draw.arc((990, y, 1740, y + 420), 210, 345, fill=70, width=30)
    image.paste(200, (0, 0, W, H), ribs.filter(ImageFilter.GaussianBlur(9)))
    draw = ImageDraw.Draw(image)
    draw.text((1790, 90), "L", fill=235, font_size=130)
    draw.text((W / 2, 2330), "GAMBAR SINTETIS, BUKAN PASIEN", fill=235, font_size=62, anchor="mm")
    return image


def dicom(image: Image.Image, path: Path, **tags) -> None:
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = DigitalXRayImageStorageForPresentation
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = FileDataset(str(path), {}, file_meta=meta, preamble=b"\0" * 128)
    ds.PatientName, ds.PatientID = "RAHASIA^UJI", "UJI-12345"
    ds.PatientSex, ds.PatientAge = "F", "047Y"
    ds.StudyDate, ds.StudyTime = "20260102", "093000"
    ds.InstitutionName, ds.StudyDescription = "Rumah Sakit Contoh", "Thorax PA"
    ds.Modality, ds.BodyPartExamined, ds.ViewPosition = "DX", "CHEST", "PA"
    ds.Manufacturer, ds.KVP, ds.PixelSpacing = "Alat Contoh", 120, [0.16, 0.16]
    for name, value in tags.items():
        setattr(ds, name, value)
    pixels = (np.asarray(image).astype(np.uint16) * 16).astype("<u2")
    ds.Rows, ds.Columns = pixels.shape
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
    ds.PixelData = pixels.tobytes()
    ds.save_as(path, enforce_file_format=True)


folder = Path(sys.argv[1])
folder.mkdir(parents=True, exist_ok=True)
picture = chest()
picture.save(folder / "sintetis.png")
picture.resize((900, 1080)).convert("RGB").save(folder / "kecil.jpg")
dicom(picture, folder / "rahasia_uji.dcm")
dicom(picture, folder / "samping.dcm", ViewPosition="LL", PatientID="UJI-2")
(folder / "rusak.png").write_text("bukan gambar")

LABELS = [
    "Aortic enlargement", "Atelectasis", "Calcification", "Cardiomegaly", "Consolidation", "ILD",
    "Infiltration", "Lung Opacity", "Nodule/Mass", "Other lesion", "Pleural effusion",
    "Pleural thickening", "Pneumothorax", "Pulmonary fibrosis",
]  # fmt: skip
rng = random.Random(7)
found = {}


def invent(path: Path, count: int, seconds: float) -> None:
    findings = []
    for _ in range(count):
        x, y = rng.uniform(0.15, 0.6), rng.uniform(0.2, 0.65)
        box = (x, y, x + rng.uniform(0.08, 0.25), y + rng.uniform(0.06, 0.2))
        findings.append((rng.choice(LABELS), round(rng.uniform(0.2, 0.97), 3), box))
    key = hashlib.sha256(path.read_bytes()).hexdigest()
    found[key] = {"name": path.name, "seconds": seconds, "findings": findings}


def numbered(small: Image.Image, number: int) -> Image.Image:
    image = small.copy()
    ImageDraw.Draw(image).text((8, 8), str(number), fill=235, font_size=small.width // 14)
    return image


patients = folder / "pasien"
(patients / "sub").mkdir(parents=True, exist_ok=True)
half = picture.resize((1000, 1200))
for n in range(1, 41):
    image, name = numbered(half, n), f"rahasia_{n:02}"
    if n == 7:
        path = patients / f"{name}.png"
        path.write_text("bukan gambar")
        continue
    if n in (12, 23):  # no extension, as on many DICOM discs
        path = patients / name
        dicom(image, path, PatientID=f"UJI-{n}", ViewPosition="LL" if n == 23 else "PA")
    else:
        path = patients / ("sub" if n > 30 else "") / f"{name}.png"
        image.save(path)
    # Every sixth has none.
    invent(path, 2 if n == 23 else 0 if n % 6 == 0 else rng.randint(1, 4), 0.12)
(patients / "catatan.txt").write_text("bukan foto " * 40)
dicom(half, patients / "DICOMDIR")

many = folder / "banyak"
many.mkdir(exist_ok=True)
small = picture.resize((300, 360))
for n in range(1, 501):
    path = many / f"{n}.png"
    numbered(small, n).save(path, compress_level=1)
    invent(path, rng.randint(0, 3), 0.01)
(folder / "found.json").write_text(json.dumps(found))
