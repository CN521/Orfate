import base64
import json
import os
from collections.abc import Iterator
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener
from urllib.request import Request as RemoteRequest
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, FiniteFloat
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.algorithms.composition_adapter import calculate_color
from app.algorithms.reference import verify_startup
from app.intake.images import jpeg_preview
from app.intake.routes import ColorEntry
from intake.calibration import area_mean, decode_raw, fit_chart, reference_preview

ROOT = Path(os.environ.get("ORFATE_LOCAL_INTAKE_DIR", "intake/workspace")).resolve()
RAW_SUFFIXES = {".dng", ".cr2", ".cr3", ".nef", ".arw", ".raf", ".rw2", ".orf", ".pef"}
PHOTO_SUFFIXES = {".jpeg", ".jpg", ".png"}
app = FastAPI(openapi_url=None, docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
verify_startup()


@app.middleware("http")
async def loopback_origin(request: Request, call_next):
    if (
        request.method not in {"GET", "HEAD"}
        and request.headers.get("origin") != f"http://{request.headers.get('host')}"
    ):
        return JSONResponse({"detail": "只接受本地界面发起的请求。"}, status_code=403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'"
    )
    return response


class Region(BaseModel):
    rect: tuple[FiniteFloat, FiniteFloat, FiniteFloat, FiniteFloat]


class Patch(Region):
    xyz: tuple[FiniteFloat, FiniteFloat, FiniteFloat]


class Measure(BaseModel):
    filename: str
    patches: list[Patch] = Field(min_length=12, max_length=64)
    samples: list[Region] = Field(min_length=1, max_length=5)


def local_file(name, allowed):
    folder = (ROOT / "input").resolve()
    path = (folder / name).resolve()
    if (
        path.parent != folder
        or remaining_suffix(path) not in allowed
        or not path.is_file()
    ):
        raise ValueError("请选择输入目录中的文件。")
    if path.stat().st_size > 100_000_000:
        raise ValueError("输入文件超过 100 MB。")
    return path


def remaining_suffix(path):
    return path.suffix.lower()


@app.exception_handler(ValueError)
async def invalid(_request, error):
    return JSONResponse({"detail": str(error)}, status_code=422)


@app.get("/")
def index():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/local.js")
def javascript():
    return FileResponse(
        Path(__file__).with_name("local.js"), media_type="text/javascript"
    )


@app.get("/input")
def input_files():
    directory = ROOT / "input"
    directory.mkdir(parents=True, exist_ok=True)
    return {
        "raw": sorted(
            path.name
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() in RAW_SUFFIXES
        ),
        "photo": sorted(
            path.name
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() in PHOTO_SUFFIXES
        ),
    }


@app.get("/frame")
def frame(filename: str):
    from fastapi.responses import Response

    return Response(
        reference_preview(decode_raw(local_file(filename, RAW_SUFFIXES))),
        media_type="image/jpeg",
    )


@app.post("/measure")
def measure(body: Measure):
    image = decode_raw(local_file(body.filename, RAW_SUFFIXES))
    maximum = float(os.environ.get("ORFATE_CHART_MAX_DELTA_E", "5"))
    if not 0 < maximum <= 50:
        raise ValueError("色卡误差阈值配置无效。")
    matrix, error = fit_chart(
        [area_mean(image, patch.rect) for patch in body.patches],
        [patch.xyz for patch in body.patches],
        maximum,
    )
    values = [
        (area_mean(image, sample.rect) @ matrix).tolist() for sample in body.samples
    ]
    if any(not 0 <= value <= 1000 for xyz in values for value in xyz):
        raise ValueError("样品 XYZ 超出有效范围，请重新测量。")
    return {
        "samples_xyz": values,
        "max_delta_e": error,
        "reference": base64.b64encode(reference_preview(image)).decode(),
    }


@app.post("/color-preview")
def local_color(body: ColorEntry):
    return calculate_color(body.samples_xyz, body.layers)


def draft_path(batch_no: UUID):
    folder = ROOT / "drafts"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{batch_no}.json"


def drafts() -> Iterator[dict]:
    for path in sorted(
        (ROOT / "drafts").glob("*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    ):
        yield json.loads(path.read_text(encoding="utf-8"))


@app.get("/drafts")
def list_drafts():
    return [{key: draft[key] for key in ("batch_no", "kind")} for draft in drafts()]


@app.get("/drafts/{batch_no}")
def read_draft(batch_no: UUID):
    path = draft_path(batch_no)
    if not path.is_file():
        raise HTTPException(404, "草稿不存在。")
    return json.loads(path.read_text(encoding="utf-8"))


class Draft(BaseModel):
    kind: str
    entries: list[dict] = Field(max_length=100)
    images: dict[UUID, str] = Field(default_factory=dict, max_length=100)


@app.put("/drafts/{batch_no}")
def save_draft(batch_no: UUID, body: Draft):
    if body.kind not in {"color", "component", "piece_photo"}:
        raise ValueError("批次类型无效。")
    path = draft_path(batch_no)
    temporary = path.with_suffix(f".{uuid4().hex}.tmp")
    temporary.write_text(
        json.dumps(
            body.model_dump(mode="json") | {"batch_no": str(batch_no)},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    temporary.replace(path)
    return {"saved": True}


class Photo(BaseModel):
    filename: str


@app.post("/photo")
def photo(body: Photo):
    source = local_file(body.filename, PHOTO_SUFFIXES)
    preview = jpeg_preview(source.read_bytes())
    return {"file_no": str(uuid4()), "data": base64.b64encode(preview).decode()}


class Push(BaseModel):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    preview_digest: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def remote(method, path, token, body=None):
    origin = os.environ.get("ORFATE_INTAKE_URL", "")
    address = urlsplit(origin)
    if (
        not address.hostname
        or address.username
        or address.path
        or address.query
        or address.fragment
        or (
            address.scheme != "https"
            and not (
                address.scheme == "http"
                and address.hostname in {"localhost", "127.0.0.1"}
            )
        )
    ):
        raise ValueError("请配置专用网络的录入服务 HTTPS 地址。")
    data = json.dumps(body).encode() if body is not None else None
    request = RemoteRequest(
        origin + "/intake/v1" + path,
        data=data,
        method=method,
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
    )
    try:
        with build_opener(NoRedirect).open(request, timeout=25) as response:
            return json.load(response)
    except HTTPError as error:
        try:
            detail = json.load(error)["error"]
        except (ValueError, KeyError):
            detail = {"code": "remote_error"}
        raise HTTPException(error.code, detail) from error
    except (URLError, TimeoutError) as error:
        raise HTTPException(503, "录入服务暂不可达，本地草稿已保留。") from error


@app.post("/drafts/{batch_no}/preview")
def preview_draft(batch_no: UUID, body: Push):
    draft = read_draft(batch_no)
    if draft["kind"] == "piece_photo":
        raise HTTPException(409, "实拍图草稿可保存在本地，阶段 C 接通发布。")
    root = f"/batches/{batch_no}"
    server = remote(
        "POST",
        "/batches",
        body.token,
        {"batch_no": str(batch_no), "kind": draft["kind"]},
    )
    if server["committed"]:
        return remote("POST", root + "/preview", body.token)
    entries = draft["entries"]
    for file_no in {file_no for row in entries for file_no in row.get("files", [])}:
        image = draft["images"].get(file_no)
        if not image:
            raise ValueError("草稿引用的图片不存在。")
        remote("PUT", root + f"/files/{UUID(file_no)}", body.token, {"data": image})
    remote("PUT", root + "/entries", body.token, {"entries": entries})
    preview = remote("POST", root + "/preview", body.token)
    if draft["kind"] == "color":
        for local, server in zip(entries, preview["entries"], strict=True):
            calculated = calculate_color(local["samples_xyz"], local["layers"])
            if json.dumps(calculated, sort_keys=True) != json.dumps(
                server["color"], sort_keys=True
            ):
                raise HTTPException(409, "本地与服务器计算结果不一致，草稿已保留。")
    return preview


@app.post("/drafts/{batch_no}/commit")
def commit_draft(batch_no: UUID, body: Push):
    if not body.preview_digest:
        raise ValueError("请先确认服务器预览。")
    return remote(
        "POST",
        f"/batches/{batch_no}/commit",
        body.token,
        {"preview_digest": body.preview_digest},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765, access_log=False)
