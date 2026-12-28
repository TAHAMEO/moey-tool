"""0.10.0: the editing section: videos, pictures and thumbnails by hand. services/editor.py and services/editor_tools.py do the work."""

from __future__ import annotations

import contextlib
import mimetypes
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...db.base import get_db
from ...db.models import Clip
from ...jobs import queue
from ...security.audit import audit
from ...services import editor as service
from ...services import editor_pro, editor_smart, editor_templates
from ...services import editor_tools as tools
from ...studio import colour, document
from ...studio.compose import Missing
from ..deps import Principal, client_ip, editor, viewer

router = APIRouter(prefix="/editor", tags=["editor"])
_ASSET = r"^(?:[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|(?:icon|background|loop|sfx|music):[A-Za-z0-9_.-]{1,60})$"


@contextlib.contextmanager
def _said():
    """Errors of the service as answers the screen can show."""
    try:
        yield
    except service.EditorError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc), **exc.more}) from exc
    except Missing as exc:
        raise HTTPException(404, {"code": "missing", "message": str(exc)}) from exc


class NewProject(BaseModel):
    kind: str = Field("video", pattern="^(video|picture)$")
    title: str = Field("", max_length=200)
    w: int = Field(1080, ge=64, le=7680)
    h: int = Field(1920, ge=64, le=7680)
    #: A finished clip to go on with.
    clip_id: uuid.UUID | None = None
    #: A photo or video to begin with.
    asset: str | None = Field(None, pattern=_ASSET)
    #: Or a whole project (a copy out of another window).
    doc: dict[str, Any] | None = None


class Save(BaseModel):
    doc: dict[str, Any] | None = None
    revision: int | None = None
    title: str | None = Field(None, max_length=200)


class Look(BaseModel):
    doc: dict[str, Any]
    t: float = Field(0.0, ge=0, le=document.MAX_SECONDS)
    width: int = Field(540, ge=64, le=1920)
    without: list[str] = Field(default_factory=list, max_length=200)


class One(BaseModel):
    doc: dict[str, Any]
    item: str = Field(..., max_length=40)
    t: float | None = Field(None, ge=0)
    width: int = Field(540, ge=64, le=1920)


class Follow(BaseModel):
    doc: dict[str, Any]
    video: str = Field(..., max_length=40)
    item: str = Field(..., max_length=40)
    t: float = Field(0.0, ge=0)
    box: tuple[float, float, float, float]
    end: float | None = None
    size: bool = True


class DesignAsk(BaseModel):
    key: str = Field(..., max_length=40)
    w: int = Field(1080, ge=64, le=7680)
    h: int = Field(1920, ge=64, le=7680)
    headline: str = Field("", max_length=300)
    small: str = Field("", max_length=200)
    more: dict[str, str] = Field(default_factory=dict, max_length=12)
    photos: list[str] = Field(default_factory=list, max_length=4)
    accent: str = Field("", pattern=r"^(#[0-9A-Fa-f]{6})?$")
    font: str = Field("", max_length=60)


class Export(BaseModel):
    quality: str = Field("good", pattern="^(draft|good|best)$")
    start: float = Field(0.0, ge=0)
    end: float | None = Field(None, gt=0)
    ending: str = Field("jpg", pattern="^(jpg|png|webp|psd|pdf)$")
    #: 0.12.0, for a PDF: how large it is printed, and whether there are 3 mm more to cut off
    paper: str = Field("a4", max_length=10)
    edge: bool = True
    #: 0.11.0: what kind of file, how large, how many pictures a second (0 = as the project)
    format: str = Field("mp4", pattern="^(mp4|hevc|mov|gif|mp3|wav)$")
    short: int = Field(0, ge=0, le=2160)
    fps: int = Field(0, ge=0, le=60)


class Smart(BaseModel):
    """One click (0.11.0); what each needs is in services/editor_smart.py."""

    what: str = Field(..., max_length=20)
    asset: str | None = Field(None, pattern=_ASSET)
    one: str | None = Field(None, pattern=_ASSET)
    two: str | None = Field(None, pattern=_ASSET)
    music: str | None = Field(None, pattern=_ASSET)
    files: list[Annotated[str, Field(pattern=_ASSET)]] | None = Field(None, max_length=300)
    doc: dict[str, Any] | None = None
    item: str | None = Field(None, max_length=40)
    items: list[str] | None = Field(None, max_length=200)
    start: float | None = Field(None, ge=0)
    end: float | None = Field(None, gt=0)
    t: float | None = Field(None, ge=0)
    x: float | None = Field(None, ge=0, le=1)
    y: float | None = Field(None, ge=0, le=1)
    w: int | None = Field(None, ge=64, le=7680)
    h: int | None = Field(None, ge=64, le=7680)
    times: float | None = Field(None, ge=1, le=4)
    seconds: float | None = Field(None, gt=0, le=1200)
    how: str | None = Field(None, max_length=20)
    rings: list[Any] | None = Field(None, max_length=120)
    strokes: list[Any] | None = Field(None, max_length=400)
    text: str | None = Field(None, max_length=5000)
    voice: str | None = Field(None, max_length=40)
    speed: float | None = Field(None, ge=0.5, le=2)
    lines: list[str] | None = Field(None, max_length=2000)
    language: str | None = Field(None, max_length=20)
    #: 0.12.0: ready-made videos: which one, the words for it, its colour; or a project of your own to be made once more
    key: str | None = Field(None, max_length=40)
    words: dict[Annotated[str, Field(max_length=40)], Annotated[str, Field(max_length=2000)]] | None = Field(None, max_length=40)
    accent: str | None = Field(None, pattern=r"^(auto|#[0-9A-Fa-f]{6})$")
    project: uuid.UUID | None = None


class Select(BaseModel):
    asset: str = Field(..., pattern=_ASSET)
    how: str = Field("object", max_length=20)
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.5, ge=0, le=1)
    tolerance: float = Field(25, ge=0, le=100)
    joined: bool = True
    line: list[tuple[float, float]] | None = Field(None, max_length=5000)
    #: How wide the brush is, as a share of the shorter side.
    size: float = Field(0.05, gt=0, le=1)
    before: list[Any] | None = Field(None, max_length=120)
    mode: str = Field("new", pattern="^(new|add|less)$")


class Photo(BaseModel):
    asset: str = Field(..., pattern=_ASSET)
    crop: dict[str, float] | None = None


class Said(BaseModel):
    words: list[dict[str, Any]] = Field(..., max_length=60000)
    language: str = Field("", max_length=20)


class Listen(BaseModel):
    language: str = Field("auto", max_length=20)
    start: float = Field(0.0, ge=0)
    end: float | None = Field(None, gt=0)


class Thumbnail(BaseModel):
    design: str = Field("", max_length=40)
    headline: str = Field("", max_length=300)
    choice: int = Field(0, ge=0, le=50)


# ------------------------------------------------------------------ choices
@router.get("/options")
def options(_: Principal = Depends(viewer)) -> dict:
    return tools.options()


@router.get("/designs/{key}/{shape}.jpg")
def design_picture(key: str, shape: str, _: Principal = Depends(viewer)) -> FileResponse:
    with _said():
        return FileResponse(tools.design_preview(key, shape), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/design")
def design(body: DesignAsk, _: Principal = Depends(editor)) -> dict:
    with _said():
        return {"doc": tools.design(body.key, w=body.w, h=body.h, headline=body.headline, small=body.small, photos=body.photos, accent=body.accent, font=body.font, more={k: v[:1000] for k, v in body.more.items()})}


@router.get("/templates")
def ready_made(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """Ready-made videos (0.12.0), and the projects you made templates yourself."""
    return {"templates": editor_templates.catalog(), "mine": editor_templates.mine(db)}


@router.get("/templates/{key}/{shape}.{ending}")
def template_picture(key: str, shape: str, ending: str, _: Principal = Depends(viewer)) -> FileResponse:
    if ending not in ("jpg", "webp"):
        raise HTTPException(404, {"code": "not_found", "message": "There is no such picture."})
    with _said():
        return FileResponse(editor_templates.preview(key, shape, moving=ending == "webp"), media_type="image/jpeg" if ending == "jpg" else "image/webp", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/media")
def media(kind: str = Query("", max_length=20), db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    return {"files": service.media(db, kind)}


# ------------------------------------------------------------------ projects
@router.get("/projects")
def projects(kind: str = Query("", max_length=10), db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    return {"projects": service.listing(db, kind)}


@router.post("/projects")
def create(body: NewProject, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    with _said():
        if body.clip_id:
            clip = db.get(Clip, body.clip_id)
            if clip is None:
                raise HTTPException(404, {"code": "not_found", "message": "Clip not found."})
            row = service.from_clip(db, clip)
        elif body.asset and not body.doc:
            row = service.from_file(db, body.asset, kind=body.kind, title=body.title)
        else:
            row = service.new(db, body.doc or {"kind": body.kind, "w": body.w, "h": body.h, "background": {"colour": "#000000" if body.kind == "video" else "#FFFFFF"}, "tracks": service.empty_tracks(body.kind)}, title=body.title)
        audit(db, "editor.new", user_id=principal.id, target_type="studio_project", target_id=row.id, details={"kind": row.kind}, ip=client_ip(request))
        return service.describe(row, full=True)


@router.get("/projects/{studio_id}")
def project(studio_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    with _said():
        return service.describe(service.get(db, studio_id), full=True)


@router.put("/projects/{studio_id}")
def save(studio_id: uuid.UUID, body: Save, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(editor)) -> dict:
    with _said():
        return service.describe(service.save(db, studio_id, body.doc, revision=body.revision, title=body.title))


@router.delete("/projects/{studio_id}")
def remove(studio_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    with _said():
        service.remove(db, studio_id)
    audit(db, "editor.delete", user_id=principal.id, target_type="studio_project", target_id=studio_id, ip=client_ip(request))
    return {"ok": True}


@router.post("/projects/{studio_id}/copy")
def copy(studio_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(editor)) -> dict:
    with _said():
        return service.describe(service.duplicate(db, studio_id))


@router.post("/projects/{studio_id}/template")
def as_template(studio_id: uuid.UUID, on: bool = Query(True), db: Session = Depends(get_db, scope="function"), _: Principal = Depends(editor)) -> dict:
    """This project can be made again and again with other files and words (or not any more)."""
    with _said():
        return service.describe(editor_templates.mark(db, studio_id, on))


@router.get("/projects/{studio_id}/versions")
def versions(studio_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    return {"versions": service.versions(db, studio_id)}


@router.post("/projects/{studio_id}/versions/{version_id}")
def back_to(studio_id: uuid.UUID, version_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(editor)) -> dict:
    with _said():
        return service.describe(service.back_to(db, studio_id, version_id), full=True)


# ------------------------------------------------------------------ seeing it (all sync: they run in the threadpool, and hold no database connection)
@router.post("/projects/{studio_id}/frame")
def frame(studio_id: uuid.UUID, body: Look, _: Principal = Depends(viewer)) -> dict:
    with _said():
        return tools.frame(str(studio_id), body.doc, body.t, width=body.width, without=body.without)


@router.post("/projects/{studio_id}/item")
def one_item(studio_id: uuid.UUID, body: One, _: Principal = Depends(viewer)) -> dict:
    with _said():
        return tools.sprite(f"{studio_id}-items", body.doc, body.item, width=body.width, t=body.t)


@router.post("/projects/{studio_id}/suggest")
def suggest(studio_id: uuid.UUID, body: One, _: Principal = Depends(editor)) -> dict:
    with _said():
        return tools.suggest(f"{studio_id}-items", body.doc, body.item, body.t or 0.0)


@router.post("/projects/{studio_id}/follow")
def follow(studio_id: uuid.UUID, body: Follow, _: Principal = Depends(editor)) -> dict:
    with _said():
        return tools.follow(body.doc, body.video, body.item, body.t, body.box, end=body.end, size=body.size)


@router.post("/projects/{studio_id}/use")
def use(studio_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """The exported video becomes the clip it was made from, and goes out with its posts."""
    with _said():
        out = service.use_for_clip(db, service.get(db, studio_id))
        audit(db, "editor.use", user_id=principal.id, target_type="studio_project", target_id=studio_id, details=out, ip=client_ip(request))
        return out


@router.post("/projects/{studio_id}/export")
def export(studio_id: uuid.UUID, body: Export, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """A picture comes back at once, a video as a job."""
    with _said():
        row = service.get(db, studio_id)
        audit(db, "editor.export", user_id=principal.id, target_type="studio_project", target_id=row.id, details={"kind": row.kind}, ip=client_ip(request))
        if row.kind == "picture":
            db.commit()
            if body.ending == "psd":
                return editor_smart.save_psd(studio_id)
            if body.ending == "pdf":
                return editor_pro.save_pdf(studio_id, paper=body.paper, edge=body.edge)
            return service.export_picture(studio_id, ending=body.ending)
        if document.duration(document.clean(row.doc)) < 0.05:
            raise HTTPException(400, {"code": "empty", "message": "There is nothing on the timeline yet."})
        job = queue.enqueue(db, "editor.export", {"studio_id": str(studio_id), "quality": body.quality, "start": body.start, "end": body.end, "format": body.format, "short": body.short, "fps": body.fps}, user_id=principal.id, priority=40)
        return {"job_id": str(job.id)}


@router.post("/colour")
def colour_table(body: dict[str, Any], _: Principal = Depends(viewer)) -> Response:
    """The colour settings as a table (33 squares side by side) for the player in the browser."""
    import cv2

    settings = colour.clean(body) or {}
    _ok, data = cv2.imencode(".png", colour.strip(settings, service.find(settings["lut"]) if settings.get("lut") else None)[..., ::-1])
    return Response(data.tobytes(), media_type="image/png")


# ------------------------------------------------------------------ one click (0.11.0)
@router.post("/smart")
def smart(body: Smart, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """The big buttons: a job with the result."""
    if body.what not in editor_smart.JOBS:
        raise HTTPException(404, {"code": "not_found", "message": "There is no such tool."})
    given = body.model_dump(exclude_none=True, mode="json")
    for a in [given.get(k) for k in ("asset", "one", "two", "music")] + list(given.get("files", [])):
        if a and not editor_smart.known_file(a):
            raise HTTPException(404, {"code": "missing", "message": "That file isn't stored any more."})
    job = queue.enqueue(db, "editor.smart", given, user_id=principal.id, priority=45)
    return {"job_id": str(job.id)}


@router.post("/select")
def select(body: Select, _: Principal = Depends(editor)) -> dict:
    """An outline around the thing somebody clicked on, a colour, or a line drawn by hand."""
    with _said():
        return editor_smart.select(body.asset, body.how, x=body.x, y=body.y, tolerance=body.tolerance, joined=body.joined, line=[list(p) for p in body.line or []], size=body.size, before=body.before, mode=body.mode)


@router.post("/straighten")
def straighten(body: Photo, _: Principal = Depends(editor)) -> dict:
    with _said():
        return editor_smart.straighten(body.asset, body.crop if body.crop and all(k in body.crop for k in "ltrb") else None)


@router.post("/red-eyes")
def red_eyes(body: Photo, _: Principal = Depends(editor)) -> dict:
    with _said():
        return editor_smart.red_eyes(body.asset)


@router.post("/spoken")
def spoken(body: Said, _: Principal = Depends(editor)) -> dict:
    """The "um"s and the sentences begun again in what was said."""
    try:
        return editor_smart.spoken(body.words, body.language)
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(400, {"code": "words", "message": "These words can't be read."}) from exc


@router.post("/photoshop")
def photoshop(file: UploadFile, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """Open a PSD: a new picture project with its layers."""
    data = file.file.read(600 * 1024**2 + 1)
    if len(data) > 600 * 1024**2:
        raise HTTPException(413, {"code": "too_large", "message": "This Photoshop file is larger than 600 MB."})
    return _photoshop(db, principal, data, file.filename or "Photoshop")


class Sent(BaseModel):
    upload_id: str = Field(..., min_length=32, max_length=32)


@router.post("/photoshop/from-upload")
def photoshop_sent(body: Sent, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """0.12.0: the same for a file sent in pieces (``/uploads``): one request can only carry 32 MB."""
    import shutil

    from ...services import chunked_uploads as cu
    from .uploads import http_error

    try:
        session, path = cu.take(body.upload_id, str(principal.id))
    except cu.UploadError as exc:
        raise http_error(exc) from exc
    try:
        return _photoshop(db, principal, path.read_bytes(), session.filename)
    finally:
        shutil.rmtree(path.parent, ignore_errors=True)


def _photoshop(db: Session, principal: Principal, data: bytes, name: str) -> dict:
    name = name.rsplit(".", 1)[0][:200]
    with _said():
        row = service.new(db, editor_smart.open_psd(data, name), title=name)
        audit(db, "editor.new", user_id=principal.id, target_type="studio_project", target_id=row.id, details={"kind": "picture", "from": "psd"})
        return service.describe(row, full=True)


@router.post("/drawing")
def drawing_file(file: UploadFile, w: int = Query(1080, ge=64, le=7680), h: int = Query(1080, ge=64, le=7680), _: Principal = Depends(editor)) -> dict:
    """0.12.0: an SVG file as shapes that can be coloured and moved: {items, left_out}."""
    data = file.file.read(8 * 1024**2 + 1)
    if len(data) > 8 * 1024**2:
        raise HTTPException(413, {"code": "too_large", "message": "This drawing is larger than 8 MB."})
    with _said():
        return editor_pro.open_svg(data, w, h)


# ------------------------------------------------------------------ files
@router.get("/files/{asset}/about")
def about(asset: str, _: Principal = Depends(viewer)) -> dict:
    with _said():
        return service.about(asset)


@router.get("/files/{asset}/play")
def play(asset: str, _: Principal = Depends(viewer)) -> FileResponse:
    """The file as the player uses it: the light copy when there is one."""
    with _said():
        path = service.playable(asset)
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream", headers={"Cache-Control": "private, max-age=600", "Content-Security-Policy": "default-src 'none'; sandbox"})


@router.post("/files/{asset}/light")
def light(asset: str, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    with _said():
        service.file_of(asset)
    job = queue.enqueue(db, "editor.proxy", {"asset_id": asset}, user_id=principal.id, dedupe_key=f"editor.proxy:{asset}", priority=30)
    return {"job_id": str(job.id)}


@router.get("/files/{asset}/peaks")
def peaks(asset: str, _: Principal = Depends(viewer)) -> dict:
    with _said():
        return service.peaks(asset)


@router.get("/files/{asset}/strip")
def strip(asset: str, start: float = Query(0.0, ge=0), end: float = Query(..., gt=0), count: int = Query(10, ge=1, le=60), _: Principal = Depends(viewer)) -> FileResponse:
    with _said():
        return FileResponse(service.strip(asset, round(start, 1), max(round(start, 1) + 0.1, round(end, 1)), count), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/files/{asset}/pauses")
def pauses(asset: str, start: float = Query(0.0, ge=0), end: float = Query(..., gt=0), least: float = Query(0.45, ge=0.2, le=5), _: Principal = Depends(viewer)) -> dict:
    with _said():
        return {"pauses": service.pauses(asset, start, end, least=least)}


@router.get("/files/{asset}/colours")
def colours(asset: str, t: float = Query(0.0, ge=0), _: Principal = Depends(viewer)) -> dict:
    with _said():
        return tools.read_colours(asset, t)


@router.post("/files/{asset}/words")
def words(asset: str, body: Listen, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    with _said():
        service.file_of(asset)
    job = queue.enqueue(db, "editor.words", {"asset_id": asset, "language": body.language, "start": body.start, "end": body.end}, user_id=principal.id, priority=40)
    return {"job_id": str(job.id)}


# ------------------------------------------------------------------ the thumbnail of a clip
@router.get("/clips/{clip_id}/thumbnail")
def thumbnail(clip_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    clip = db.get(Clip, clip_id)
    if clip is None:
        raise HTTPException(404, {"code": "not_found", "message": "Clip not found."})
    return tools.designs_for(db, clip)


@router.post("/clips/{clip_id}/thumbnail")
def make_thumbnail(clip_id: uuid.UUID, body: Thumbnail, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """One click: the best picture, a headline, a design; attached to the video and its posts."""
    clip = db.get(Clip, clip_id)
    if clip is None:
        raise HTTPException(404, {"code": "not_found", "message": "Clip not found."})
    # What somebody chose stays when the clip is made again.
    chosen = bool(body.design or body.headline or body.choice)
    job = queue.enqueue(db, "editor.thumbnail", {"clip_id": str(clip_id), **body.model_dump(), "by_hand": chosen}, user_id=principal.id, project_id=clip.project_id, priority=30)
    return {"job_id": str(job.id)}
