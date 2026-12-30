"""The local service behind the desktop app. The interface is described in app/API.md."""

from __future__ import annotations

import hashlib
import hmac
import io
import sys
import threading
import traceback
from collections import OrderedDict
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import numpy as np
from fastapi import FastAPI, File, Form, UploadFile
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from PIL import Image
from pydantic import Field, TypeAdapter, ValidationError
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartParser
from starlette.middleware.cors import CORSMiddleware

from cxr.api.answerer import Answerer, Interrupted, NoRoom, load_answerer
from cxr.api.classifier import Classifier, load_classifier
from cxr.api.detector import Detector, load_detector
from cxr.api.reviews import (
    NO_PRIORITIES,
    Conflict,
    Priorities,
    PrioritiesInput,
    Review,
    ReviewInput,
    Revisions,
)
from cxr.api.study import NotAnImage, Study, UnsupportedImage, read_study
from cxr.checker import respond, suspicions
from cxr.contracts import Classification, DetectorOutput, VlmAnswer
from cxr.description import Description, describe_photo
from cxr.pointing import MOST, Pointed, placed

MAX_BYTES = 200 * 2**20
REMEMBERED = 200  # pictures that the models need not look at again
ORIGINS = ["http://tauri.localhost", "tauri://localhost", "http://127.0.0.1:1420"]
# FastAPI resolves annotations by name in the module, so these cannot live in create_app.
ImageFile = Annotated[UploadFile, File()]
Key = Annotated[str, PathParam(pattern=r"^[0-9a-f]{64}$")]
POINTED = TypeAdapter(Annotated[list[Pointed], Field(max_length=MOST)])
# Uploads stay in memory. By default Starlette puts larger ones in a temporary file.
MultiPartParser.spool_max_size = MAX_BYTES + 2**20

MESSAGES = {
    "forbidden": "Permintaan ditolak.",
    "not_found": "Belum ada hasil tinjauan untuk gambar ini.",
    "conflict": "Ada versi yang lebih baru.",
    "too_large": "Berkas terlalu besar. Batasnya 200 MB.",
    "not_an_image": "Berkas ini bukan PNG, JPEG, atau DICOM yang utuh.",
    "unsupported_image": "Berkas ini tidak berisi satu gambar rontgen skala abu yang bisa dibaca.",
    "invalid": "Permintaan tidak sesuai aturan.",
    "no_model": "AI belum tersedia.",
    "no_room": "Memori kartu grafis tidak cukup untuk menjawab. "
    "Tutup aplikasi lain yang memakainya, lalu coba lagi.",
    "interrupted": "Dihentikan karena ada permintaan lain.",
    "error": "Layanan mengalami kesalahan.",
}


def problem(status: int, code: str, **more) -> JSONResponse:
    return JSONResponse({"code": code, "message": MESSAGES[code], **more}, status)


def conflict(error: Conflict) -> JSONResponse:
    current = error.current and error.current.model_dump(mode="json")
    return problem(409, "conflict", current=current)


class _TooLarge(Exception):
    pass


class Guard:
    """Host, origin, token and size. Also the last stop for errors, so none is logged in full:
    exception texts can quote what was sent."""

    def __init__(self, app, token: str) -> None:
        self.app, self.token = app, token.encode()

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        port = scope["server"][1]
        host_ok = headers.get("host") in (f"127.0.0.1:{port}", f"localhost:{port}")
        if not host_ok or headers.get("origin", ORIGINS[0]) not in ORIGINS:
            return await problem(403, "forbidden")(scope, receive, send)
        given = headers.get("x-cxr-token", "").encode()
        if not hmac.compare_digest(given, self.token):
            return await problem(401, "forbidden")(scope, receive, send)
        length = headers.get("content-length", "0")
        if not length.isdigit() or int(length) > MAX_BYTES + 2**16:
            return await problem(413, "too_large")(scope, receive, send)

        started, received, oversize = False, 0, False

        async def counted():
            nonlocal received, oversize
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BYTES + 2**16:
                oversize = True
                raise _TooLarge
            return message

        async def noted(message):
            nonlocal started
            if oversize and not started:
                return  # the framework's own idea of an answer. Ours follows below
            started = True
            await send(message)

        try:
            await self.app(scope, counted, noted)
        except Exception as error:
            if not oversize:
                last = traceback.extract_tb(error.__traceback__)[-1]
                where = f"{Path(last.filename).name}:{last.lineno}"
                print(f"{type(error).__name__} at {where}", file=sys.stderr, flush=True)
            if not started and not oversize:
                await problem(500, "error")(scope, receive, send)
        if oversize and not started:
            await problem(413, "too_large")(scope, receive, send)


class _Turns:
    """A lock that knows whether somebody is waiting for it."""

    def __init__(self) -> None:
        self.lock, self.count, self.waiting = threading.Lock(), threading.Lock(), 0

    def __enter__(self) -> None:
        with self.count:
            self.waiting += 1
        self.lock.acquire()
        with self.count:
            self.waiting -= 1

    def __exit__(self, *_) -> None:
        self.lock.release()

    def wanted(self) -> bool:
        return self.waiting > 0


class _Studies:
    """The last few opened files, so that /render and /detect need not decode them again."""

    def __init__(self, keep: int = 3) -> None:
        self.keep, self.lock = keep, threading.Lock()
        self.items: OrderedDict[bytes, Study] = OrderedDict()

    def get(self, upload: UploadFile) -> Study:
        data = upload.file.read(MAX_BYTES + 1)
        key = hashlib.sha256(data).digest()
        with self.lock:
            if key not in self.items:
                self.items[key] = read_study(data)
            self.items.move_to_end(key)
            while len(self.items) > self.keep:
                self.items.popitem(last=False)
            return self.items[key]


def create_app(
    token: str,
    saved: Path,
    detector: Detector | None = None,
    answerer: Answerer | None = None,
    classifier: Classifier | None = None,
):
    if len(token) < 16:
        raise ValueError("the token is too short")
    app = FastAPI(title="CXR local service", version="1", docs_url=None, redoc_url=None)
    store, studies = Revisions(saved / "reviews", Review), _Studies()
    settings = Revisions(saved / "settings", Priorities)
    detector = detector or load_detector(saved / "detector")
    answerer = answerer or load_answerer(saved / "vlm")
    classifier = classifier or load_classifier(saved / "classifier")
    one_at_a_time = _Turns()  # one graphics card
    seen: OrderedDict[str, DetectorOutput] = OrderedDict()
    judged: OrderedDict[str, Classification] = OrderedDict()
    described: OrderedDict[str, Description] = OrderedDict()

    def remember(store: OrderedDict, key: str, make):
        """Keeps the last pictures, so that an answer is about what is on the screen."""
        if key not in store:
            store[key] = make()
        store.move_to_end(key)
        while len(store) > REMEMBERED:
            store.popitem(last=False)
        return store[key]

    def detect_with(model: Detector, s: Study) -> DetectorOutput:
        # The version is kept in every saved review: later nobody could tell which it was.
        version = {"detector": model.version}
        return remember(seen, s.study_id, lambda: model.detect(s).model_copy(update=version))

    def classify_with(model: Classifier, s: Study, found: DetectorOutput) -> Classification:
        return remember(judged, s.study_id, lambda: model.classify(s, found))

    def with_room(work):
        """MedGemma may need the graphics card for itself."""
        try:
            return work()
        except NoRoom:
            pass  # go on outside this block, which would keep a half-loaded model alive
        if detector:
            detector.make_room()
        if classifier:
            classifier.make_room()
        return work()

    @app.exception_handler(NotAnImage)
    async def _not_an_image(*_):
        return problem(415, "not_an_image")

    @app.exception_handler(UnsupportedImage)
    async def _unsupported(*_):
        return problem(422, "unsupported_image")

    @app.exception_handler(NoRoom)
    async def _no_room(*_):
        return problem(503, "no_room")

    @app.exception_handler(Interrupted)
    async def _interrupted(*_):
        return problem(503, "interrupted")

    @app.exception_handler(RequestValidationError)
    async def _invalid(*_):
        return problem(422, "invalid")

    @app.exception_handler(Exception)
    async def _error(*_):
        return problem(500, "error")

    @app.exception_handler(HTTPException)
    async def _http(_, error: HTTPException):
        return problem(error.status_code, "not_found" if error.status_code == 404 else "invalid")

    @app.get("/health")
    def health():
        models = {"detector": detector, "classifier": classifier, "vlm": answerer}
        return {
            "status": "ok",
            "models": {name: m and m.version for name, m in models.items()},
        }

    @app.post("/prepare")
    def prepare():
        """Loads the models before they are needed, and says which are ready. Pictures and
        questions may come meanwhile. MedGemma is last and outside the lock: it takes longest,
        and the boxes of a picture must not wait for it."""
        ready = dict.fromkeys(("detector", "classifier", "vlm"), False)
        for name, model in (("detector", detector), ("classifier", classifier)):
            if model:
                with one_at_a_time:
                    model.prepare()
                ready[name] = True
        if answerer:
            try:
                answerer.prepare()
                ready["vlm"] = True
            except NoRoom:
                pass  # nobody has asked anything yet. A question makes room, see /analyze
        return {"ready": ready}

    @app.post("/study")
    def study(image: ImageFile):
        s = studies.get(image)
        saved = store.latest(s.study_id)
        return {
            "study_id": s.study_id,
            "kind": s.kind,
            "width": s.width,
            "height": s.height,
            "midline_px": s.midline_px,
            "warnings": s.warnings,
            "tag_groups": [asdict(g) for g in s.tag_groups],
            "all_tags": [asdict(t) for t in s.all_tags],
            "review": saved and saved.model_dump(mode="json"),
        }

    @app.post("/render")
    def render(image: ImageFile):
        out = io.BytesIO()
        pixels = np.ascontiguousarray(studies.get(image).pixels)
        Image.fromarray(pixels).save(out, format="PNG", compress_level=1)
        return Response(out.getvalue(), media_type="image/png")

    @app.post("/detect")
    def detect(image: ImageFile):
        s = studies.get(image)
        if detector is None:
            return problem(503, "no_model")
        with one_at_a_time:
            found = detect_with(detector, s)
        return found.model_dump(mode="json")

    @app.post("/classify")
    def classify(image: ImageFile):
        """Needs the boxes too: only a finding without one can be "possible"."""
        s = studies.get(image)
        if detector is None or classifier is None:
            return problem(503, "no_model")
        with one_at_a_time:
            result = classify_with(classifier, s, detect_with(detector, s))
        return result.model_dump(mode="json")

    @app.post("/analyze")
    def analyze(
        image: ImageFile,
        question: Annotated[str, Form(min_length=1, max_length=500)],
        about: Annotated[str, Form(max_length=5000)] = "[]",
    ):
        """``about``: the boxes on the screen that the question points to, as JSON."""
        s = studies.get(image)
        try:
            pointed = POINTED.validate_json(about)
        except ValidationError:
            return problem(422, "invalid")
        if not question.strip():
            return problem(422, "invalid")
        if detector is None or answerer is None:
            return problem(503, "no_model")

        def attempt(n: int, decided: VlmAnswer | None) -> str:
            hints = suspicions(classes)
            return with_room(
                lambda: answerer.generate(s, found, question, n, decided, boxes, hints)
            )

        with one_at_a_time:
            found = detect_with(detector, s)
            try:
                boxes = placed(pointed, found)
            except ValueError:
                return problem(422, "invalid")
            classes = classify_with(classifier, s, found) if classifier else None
            seen = described[s.study_id].sentences if s.study_id in described else ()
            checked = respond(
                attempt, found, question, detector.hits, classes, about=boxes, seen=seen
            )
        return {
            "detector": found.model_dump(mode="json"),
            "checked": checked.model_dump(mode="json"),
        }

    @app.post("/describe")
    def describe(image: ImageFile):
        """Nobody asked for it, so it gives way as soon as anything else needs a model."""
        s = studies.get(image)
        if detector is None or answerer is None or answerer.describe is None:
            return problem(503, "no_model")

        def make() -> Description:
            found = detect_with(detector, s)
            classes = classify_with(classifier, s, found) if classifier else None
            return describe_photo(
                lambda n: with_room(
                    lambda: answerer.describe(
                        s, found, suspicions(classes), n, one_at_a_time.wanted
                    )
                ),
                found,
                classes,
                answerer.version,
            )

        with one_at_a_time:
            return remember(described, s.study_id, make).model_dump(mode="json")

    @app.get("/reviews/{study_id}")
    def get_review(study_id: Key):
        review = store.latest(study_id)
        return review.model_dump(mode="json") if review else problem(404, "not_found")

    @app.put("/reviews/{study_id}")
    def put_review(study_id: Key, review: ReviewInput):
        try:
            return store.save(study_id, review, study_id=study_id).model_dump(mode="json")
        except Conflict as error:
            return conflict(error)

    @app.get("/priorities")
    def get_priorities():
        return (settings.latest("priorities") or NO_PRIORITIES).model_dump(mode="json")

    @app.put("/priorities")
    def put_priorities(priorities: PrioritiesInput):
        try:
            return settings.save("priorities", priorities).model_dump(mode="json")
        except Conflict as error:
            return conflict(error)

    # CORS outside the guard, so that the app can read refusals too.
    return CORSMiddleware(
        Guard(app, token),
        allow_origins=ORIGINS,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["X-CXR-Token", "Content-Type"],
    )
