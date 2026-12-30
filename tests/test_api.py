"""The local service. Synthetic files only."""

import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from cxr.api import app as service
from cxr.contracts import build_classification, build_detector_output
from cxr.labels import FINDINGS
from test_dicom import make

TOKEN = "t" * 32
BASE = "http://127.0.0.1:8000"


def client(tmp_path, **kwargs):
    asgi = service.create_app(TOKEN, tmp_path, **kwargs)
    headers = {"X-CXR-Token": TOKEN}
    return TestClient(asgi, base_url=BASE, headers=headers, raise_server_exceptions=False)


def dicom(photometric="MONOCHROME2", **tags):
    ds = make(np.tile(np.linspace(0, 4095, 300, dtype=np.uint16), (200, 1)), photometric)
    ds.PatientName, ds.PatientSex, ds.PatientAge = "Uji^Pasien", "F", "045Y"
    ds.StudyDate, ds.ViewPosition, ds.Modality = "20261227", "PA", "DX"
    for key, value in tags.items():
        setattr(ds, key, value)
    out = io.BytesIO()
    ds.save_as(out, enforce_file_format=True)
    return out.getvalue()


def picture(kind="PNG", mode="L", exif=None):
    values = np.tile(np.linspace(0, 255, 300).astype(np.uint8), (200, 1))
    out = io.BytesIO()
    Image.fromarray(values).convert(mode).save(out, kind, **({"exif": exif} if exif else {}))
    return out.getvalue()


def post(c, path, data, **form):
    return c.post(path, files={"image": ("image", data)}, data=form)


def test_dicom_details(tmp_path):
    data = dicom()
    got = post(client(tmp_path), "/study", data).json()
    assert got["study_id"] == hashlib.sha256(data).hexdigest()
    assert (got["kind"], got["width"], got["height"]) == ("dicom", 300, 200)
    assert 0 < got["midline_px"] < 300 and got["warnings"] == [] and got["review"] is None
    tags = {t["name"]: t["value"] for g in got["tag_groups"] for t in g["tags"]}
    assert tags["Nama"] == "Uji Pasien" and tags["Usia"] == "45 tahun"
    assert tags["Jenis kelamin"] == "Perempuan" and tags["Tanggal"] == "27-12-2026"
    assert "Nomor pasien" not in tags  # empty tags are left out
    assert "(7FE0,0010)" not in {t["tag"] for t in got["all_tags"]}


@pytest.mark.parametrize(
    ("tags", "word"),
    [
        ({"ViewPosition": "LL"}, "tampak depan"),
        ({"BodyPartExamined": "KNEE"}, "foto dada"),
        ({"Modality": "CT"}, "rontgen"),
        ({"PatientOrientation": ["R", "F"]}, "tercermin"),
    ],
)
def test_warnings(tmp_path, tags, word):
    (warning,) = post(client(tmp_path), "/study", dicom(**tags)).json()["warnings"]
    assert word in warning
    normal = dicom(PatientOrientation=["L", "F"], BodyPartExamined="CHEST")
    assert post(client(tmp_path), "/study", normal).json()["warnings"] == []


def test_render_keeps_size_and_polarity(tmp_path):
    c = client(tmp_path)
    for data, bright_right in [
        (dicom(), True), (dicom("MONOCHROME1"), False), (picture(), True), (picture("JPEG"), True),
        (picture(mode="RGB"), True),
    ]:  # fmt: skip
        r = post(c, "/render", data)
        assert r.headers["content-type"] == "image/png"
        image = Image.open(io.BytesIO(r.content))
        assert image.size == (300, 200) and image.mode == "L"
        assert (image.getpixel((290, 100)) > image.getpixel((10, 100))) == bright_right


def test_16_bit_png_is_not_clipped(tmp_path):
    out = io.BytesIO()
    Image.fromarray(np.tile(np.linspace(0, 40000, 300).astype(np.uint16), (200, 1))).save(
        out, "PNG"
    )
    image = Image.open(io.BytesIO(post(client(tmp_path), "/render", out.getvalue()).content))
    assert 120 < image.getpixel((150, 100)) < 135


def test_exif_rotation_is_applied(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6
    got = post(client(tmp_path), "/study", picture("JPEG", exif=exif)).json()
    assert (got["kind"], got["width"], got["height"]) == ("jpeg", 200, 300)


def test_bad_files(tmp_path):
    c = client(tmp_path)
    for data in (b"", b"hello", picture()[:200], dicom()[:140], b"GIF89a" + b"\0" * 200):
        r = post(c, "/study", data)
        assert (r.status_code, r.json()["code"]) in {
            (415, "not_an_image"),
            (422, "unsupported_image"),
        }
    colour = dicom("RGB")
    assert post(c, "/study", colour).json()["code"] == "unsupported_image"
    assert c.post("/study").json()["code"] == "invalid"


def test_only_the_app_gets_in(tmp_path):
    c = client(tmp_path)
    assert c.get("/health").json() == {
        "status": "ok",
        "models": {"detector": None, "classifier": None, "vlm": None},
    }
    assert c.get("/health", headers={"X-CXR-Token": "wrong"}).status_code == 401
    for headers in (
        {"Origin": "https://example.com"},
        {"Origin": "null"},
        {"Host": "evil.example:8000"},
        {"Host": "127.0.0.1:9999"},
    ):
        r = c.get("/health", headers=headers)
        assert (r.status_code, r.json()["code"]) == (403, "forbidden")
    origin = {"Origin": "http://tauri.localhost"}
    refused = c.get("/health", headers={**origin, "X-CXR-Token": "wrong"})
    assert refused.headers["access-control-allow-origin"] == origin["Origin"]
    ask = {"Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "x-cxr-token"}
    assert c.options("/health", headers={**origin, **ask}).status_code == 200
    assert c.options("/health", headers={**ask, "Origin": "https://example.com"}).status_code == 400
    for path in ("/docs", "/nothing"):
        assert c.get(path).status_code == 404
    with pytest.raises(ValueError):
        service.create_app("short", tmp_path)


def test_size_limit_with_and_without_declared_length(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "MAX_BYTES", 1000)
    c = client(tmp_path)
    assert post(c, "/study", b"x" * 200_000).json()["code"] == "too_large"

    def stream():
        yield b'--b\r\nContent-Disposition: form-data; name="image"; filename="image"\r\n\r\n'
        for _ in range(50):
            yield b"x" * 10_000

    r = c.post(
        "/study", content=stream(), headers={"Content-Type": "multipart/form-data; boundary=b"}
    )
    assert (r.status_code, r.json()["code"]) == (413, "too_large")


def fake_detector(fail=False):
    def detect(study):
        if fail:
            raise RuntimeError("Uji Pasien")
        found = [("Pleural effusion", 0.9, (20, 150, 90, 190))]
        return build_detector_output(
            study.study_id, study.width, study.height, found, study.midline_px
        )

    return service.Detector("uji", detect, hits={"Pleural effusion": (6, 10), "any": (9, 10)})


def test_models(tmp_path):
    c = client(tmp_path)
    for path, form in (("/detect", {}), ("/analyze", {"question": "Apakah ada efusi pleura?"})):
        r = post(c, path, picture(), **form)
        assert (r.status_code, r.json()["code"]) == (503, "no_model")

    good = {"status": "tidak_ada", "jawaban": "Tidak.", "alasan": "Terlihat cairan."}
    answers = {0: "rusak", 1: json.dumps(good | {"temuan_id": []})}
    free = ["Umur tidak dapat ditentukan dari foto ini."]
    pointed = []

    def generate(_study, _found, _question, n, decided, about, _suspected):
        pointed.append([f.label for f in about])
        return answers[n] if decided else free[0]

    answerer = service.Answerer("uji", generate)
    c = client(tmp_path, detector=fake_detector(), answerer=answerer)
    assert c.get("/health").json()["models"] == {
        "detector": "uji", "classifier": None, "vlm": "uji",
    }  # fmt: skip
    got = post(c, "/detect", picture()).json()
    assert got["findings"][0]["side"] == "kanan" and got["detector"] == "uji"
    r = post(c, "/analyze", picture(), question="Apakah ada efusi pleura?").json()
    assert r["detector"]["detector"] == "uji" and set(r) == {"detector", "checked"}
    assert r["checked"]["warn"] is False
    # The boxes decide, and only the reason is MedGemma's.
    assert r["checked"]["verdict"] == "found" and "Terlihat cairan." in r["checked"]["text"]
    r = post(c, "/analyze", picture(), question="Berapa umur pasien?").json()["checked"]
    assert (r["text"], r["verdict"]) == (free[0], "general")
    for question in ("", "   ", "x" * 501):
        assert post(c, "/analyze", picture(), question=question).status_code == 422

    # A question that points to a box of the doctor.
    own = {"number": 7, "label": "Nodule/Mass", "box_xyxy_px": [1, 1, 5, 5]}
    r = post(c, "/analyze", picture(), question="Apa ini?", about=json.dumps([own])).json()
    assert r["checked"]["text"].startswith("Kotak 7 (ditandai dokter): Nodule/Mass (")
    assert [b["id"] for b in r["checked"]["boxes"]] == ["F7"]
    assert pointed[0] == [] and pointed[-1] == ["Nodule/Mass"]
    for wrong in (
        "bukan json",
        json.dumps([own, own]),
        json.dumps([own | {"label": "Patah tulang"}]),
        json.dumps([own | {"box_xyxy_px": [1, 1, 9999, 5]}]),
        json.dumps([own | {"number": n} for n in range(1, 12)]),
    ):
        r = post(c, "/analyze", picture(), question="Apa ini?", about=wrong)
        assert (r.status_code, r.json()["code"]) == (422, "invalid")
    free[0] = ""
    r = post(c, "/analyze", picture(), question="Organ apa ini?").json()["checked"]
    assert (r["text"], r["verdict"]) == ("", None)


def test_second_opinion(tmp_path):
    c = client(tmp_path, detector=fake_detector())
    assert post(c, "/classify", picture()).json()["code"] == "no_model"
    asked, room = [], []

    def classify(study, found):
        asked.append(study.study_id)
        scores = {f: 0.3 if f in ("Pneumothorax", "Pleural effusion") else 0.0 for f in FINDINGS}
        same = dict.fromkeys
        return build_classification("k", scores, same(FINDINGS, 0.1), same(FINDINGS, (1, 4)), found)

    def generate(*_):
        if not room:
            raise service.NoRoom
        return "rusak"

    classifier = service.Classifier("k", classify, lambda: room.append("k"))
    assert post(client(tmp_path, classifier=classifier), "/classify", picture()).status_code == 503
    c = client(tmp_path, detector=fake_detector(), answerer=service.Answerer("uji", generate),
               classifier=classifier)  # fmt: skip
    assert c.get("/health").json()["models"]["classifier"] == "k"
    got = post(c, "/classify", picture()).json()
    assert got["classifier"] == "k" and len(got["findings"]) == 14
    assert [f["label"] for f in got["findings"] if f["possible"]] == ["Pneumothorax"]
    r = post(c, "/analyze", picture(), question="Apakah ada pneumotoraks?").json()["checked"]
    assert r["verdict"] == "possible" and "Pneumothorax" in r["text"]
    assert len(asked) == 1  # the answer is about the numbers on the screen
    # MedGemma needs the graphics card for itself.
    assert post(c, "/analyze", picture(), question="Apakah ada efusi?").status_code == 200
    assert room == ["k"]


def test_the_photo_in_words(tmp_path):
    c = client(tmp_path, detector=fake_detector(), answerer=service.Answerer("uji", None))
    assert post(c, "/describe", picture()).json()["code"] == "no_model"
    asked, busy, begun = [], threading.Event(), threading.Event()
    lungs = "Tampak infiltrat di paru kiri."
    text = f"Paru: {lungs}\nPleura dan diafragma: Tidak ada efusi pleura.\n"
    text += "Jantung dan mediastinum: Jantung normal.\nTulang dan jaringan lunak: Tulang utuh."

    def describe(_study, found, suspected, n, give_up):
        asked.append((n, [f.label for f in found.findings], suspected))
        if not busy.is_set():
            return text
        begun.set()
        for _ in range(2000):
            if give_up():
                raise service.Interrupted
            time.sleep(0.005)
        raise AssertionError("nobody else came")

    def generate(*_):
        return "Jantung."

    answerer = service.Answerer("uji", generate, describe=describe)
    c = client(tmp_path, detector=fake_detector(), answerer=answerer)
    question = "Apakah ada infiltrat?"
    before = post(c, "/analyze", picture(), question=question).json()["checked"]
    assert before["verdict"] == "cannot_judge"
    for _ in range(2):  # the second time it is remembered
        got = post(c, "/describe", picture()).json()
        assert [p["part"] for p in got["parts"]] == ["lungs", "pleura", "heart", "bones"]
        # The box is said, and "tidak ada" next to it is not.
        assert got["parts"][1]["text"].startswith("Tampak Pleural effusion (sisi kanan")
    assert asked == [(0, ["Pleural effusion"], frozenset())]
    # An answer does not deny what the description on the screen says.
    after = post(c, "/analyze", picture(), question=question).json()["checked"]
    assert (after["verdict"], after["text"], after["warn"]) == ("possible", lungs, True)

    # Nobody asked for it, so a question does not wait for its end.
    busy.set()
    other = picture("JPEG")
    with ThreadPoolExecutor(1) as pool:
        slow = pool.submit(post, c, "/describe", other)
        assert begun.wait(20)
        assert post(c, "/analyze", picture(), question="Organ apa ini?").status_code == 200
        assert (slow.result().status_code, slow.result().json()["code"]) == (503, "interrupted")


def test_models_are_loaded_early_and_boxes_do_not_wait_for_medgemma(tmp_path):
    order, loading, go_on = [], threading.Event(), threading.Event()

    def slow():
        order.append("vlm")
        loading.set()
        assert go_on.wait(20)

    def full():
        raise service.NoRoom

    def parts(prepare):
        detector = replace(fake_detector(), prepare=lambda: order.append("detector"))
        classifier = service.Classifier("k", None, prepare=lambda: order.append("classifier"))
        answerer = service.Answerer("uji", None, prepare)
        return {"detector": detector, "classifier": classifier, "answerer": answerer}

    c = client(tmp_path, **parts(slow))
    with ThreadPoolExecutor(1) as pool:
        early = pool.submit(c.post, "/prepare")
        assert loading.wait(20)
        assert post(c, "/detect", picture()).status_code == 200  # MedGemma is still loading
        assert not early.done()
        go_on.set()
        assert early.result().json() == {
            "ready": {"detector": True, "classifier": True, "vlm": True}
        }
    assert order == ["detector", "classifier", "vlm"]
    # A full graphics card is no error as long as nobody asks anything.
    r = client(tmp_path, **parts(full)).post("/prepare")
    assert r.status_code == 200 and r.json()["ready"]["vlm"] is False
    assert client(tmp_path).post("/prepare").json()["ready"]["detector"] is False


def test_errors_are_not_logged_in_full(tmp_path, capfd):
    r = post(client(tmp_path, detector=fake_detector(fail=True)), "/detect", picture())
    assert (r.status_code, r.json()["code"]) == (500, "error")
    out = "".join(capfd.readouterr())
    assert "RuntimeError at test_api.py" in out and "Pasien" not in out


BOX = {"box_xyxy_px": [20.5, 150, 90, 190], "side": "kanan", "zone": "bawah"}


def review(**changes):
    detector = build_detector_output(
        "a", 300, 200, [("Pleural effusion", 0.9, (20, 150, 90, 190))], 150
    )
    return {
        "base_revision": 0, "width": 300, "height": 200, "midline_px": 150.0, "status": "draft",
        "reviewer": "", "note": "catatan é",
        "findings": [{"id": "D1", "label": "Pleural effusion", **BOX, "note": "", "ai_id": "F1"}],
        "ai": detector.model_dump(mode="json"), **changes,
    }  # fmt: skip


def test_review_is_saved_and_never_overwritten(tmp_path):
    c, data = client(tmp_path), dicom()
    url = f"/reviews/{hashlib.sha256(data).hexdigest()}"
    assert c.get(url).status_code == 404
    first = c.put(url, json=review()).json()
    assert first["revision"] == 1 and first["findings"][0]["box_xyxy_px"][0] == 20.5
    assert first["ai"]["findings"][0]["box_xyxy_px"][0] == 20  # the AI's version is untouched
    normal = review(base_revision=1, status="final", reviewer="dr. A", findings=[])
    second = c.put(url, json=normal).json()
    assert second["revision"] == 2 and second["findings"] == []
    assert c.get(url).json() == second == post(c, "/study", data).json()["review"]

    r = c.put(url, json=review(base_revision=1))
    assert (r.status_code, r.json()["code"], r.json()["current"]) == (409, "conflict", second)
    files = sorted(p.name for p in (tmp_path / "reviews").rglob("*") if p.is_file())
    assert files == ["000001.json", "000002.json"]
    assert client(tmp_path).get(url).json() == second  # after a restart
    assert "Uji" not in "".join(
        p.read_text(encoding="utf-8") for p in (tmp_path / "reviews").rglob("*.json")
    )


def test_two_saves_at_once_cannot_both_win(tmp_path):
    c = client(tmp_path)
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(lambda _: c.put(f"/reviews/{'a' * 64}", json=review()).status_code, range(8))
        )
    assert sorted(codes) == [200] + [409] * 7


def test_priorities(tmp_path):
    c = client(tmp_path)
    empty = {"revision": 0, "saved_at": None, "set_by": "", "levels": {}}
    assert c.get("/priorities").json() == empty
    new = {"base_revision": 0, "set_by": "dr. A", "levels": {"Pneumothorax": "high"}}
    stored = c.put("/priorities", json=new).json()
    assert stored["revision"] == 1 and stored["levels"] == new["levels"]
    assert client(tmp_path).get("/priorities").json() == stored
    r = c.put("/priorities", json=new)
    assert (r.status_code, r.json()["current"]) == (409, stored)
    for bad in ({"set_by": " "}, {"levels": {"Flu": "high"}}, {"levels": {"ILD": "urgent"}}):
        r = c.put("/priorities", json={**new, "base_revision": 1, **bad})
        assert (r.status_code, r.json()["code"]) == (422, "invalid")
    assert c.get("/priorities").json() == stored


def finding(**changes):
    return review(findings=[{**review()["findings"][0], **changes}])


@pytest.mark.parametrize(
    "bad",
    [
        finding(side="kiri"),
        finding(zone="atas"),
        finding(box_xyxy_px=[20, 150, 900, 190]),
        finding(box_xyxy_px=[90, 150, 20, 190]),
        finding(label="Flu"),
        finding(ai_id="F7"),
        finding(id="F1"),
        review(ai=None),
        review(status="final", reviewer=" "),
        review(findings=review()["findings"] * 2),
        review(width=301),
        review(extra=1),
        {},
    ],
)
def test_bad_reviews_are_refused(tmp_path, bad):
    r = client(tmp_path).put(f"/reviews/{'a' * 64}", json=bad)
    assert (r.status_code, r.json()["code"]) == (422, "invalid")
    assert not (tmp_path / "reviews").exists()


def test_review_address_must_be_a_hash(tmp_path):
    for key in ("..", "a" * 63, "A" * 64, "..%2F..%2Fx"):
        assert client(tmp_path).get(f"/reviews/{key}").status_code in (404, 422)


def test_real_process_starts_and_stops_with_the_app(tmp_path):
    env = {**os.environ, "CXR_TOKEN": TOKEN}
    command = [sys.executable, "-m", "cxr.api", "--saved", str(tmp_path)]
    process = subprocess.Popen(
        command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    try:
        port = json.loads(process.stdout.readline())["port"]
        ask = urllib.request.Request(
            f"http://127.0.0.1:{port}/health", headers={"X-CXR-Token": TOKEN}
        )
        with urllib.request.urlopen(ask, timeout=5) as r:
            assert json.load(r)["status"] == "ok"
        process.stdin.close()
        assert process.wait(10) == 0
        assert process.stdout.read() == b"" and process.stderr.read() == b""
    finally:
        process.kill()
    del env["CXR_TOKEN"]
    refused = subprocess.run(command, env=env, capture_output=True, stdin=subprocess.DEVNULL)
    assert refused.returncode != 0
