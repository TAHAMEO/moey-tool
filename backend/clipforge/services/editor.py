"""Projects edited by hand (0.10.0): kept in the database, saved with every change, with their earlier versions; pictures of them for the
screen; and the finished file. Exporting never costs anything, never puts a watermark on it and is never held back."""

from __future__ import annotations

import copy
import logging
import re
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.base import session_scope, utcnow
from ..db.models import Clip, MediaAsset, StudioProject, StudioVersion
from ..storage import asset_present, get_storage, sha256_file
from ..studio import document
from ..studio.compose import Composer, Sources

log = logging.getLogger(__name__)
#: Earlier versions kept, and how far apart they are at least while somebody is working.
VERSIONS, APART = 30, timedelta(minutes=3)
#: What may be used in a project.
USABLE = {"upload", "clip", "picture", "studio", "studio_export", "library", "thumbnail", "mezzanine", "proxy"}


class EditorError(ValueError):
    def __init__(self, message: str, *, code: str = "editor", status: int = 400, **more: Any):
        super().__init__(message)
        self.code, self.status, self.more = code, status, more


# ------------------------------------------------------------------ files
def find(asset: str) -> Path | None:
    """The file of an asset, for the engine."""
    try:
        key = uuid.UUID(asset)
    except ValueError:
        return None
    with session_scope() as db:
        row = db.get(MediaAsset, key)
        if row is None or row.kind not in USABLE or not asset_present(row):
            return None
        return get_storage().local_path(row.storage_key)


def cache_dir() -> Path:
    path = get_settings().data_dir / "cache" / "studio"
    path.mkdir(parents=True, exist_ok=True)
    return path


def sources() -> Sources:
    return Sources(find, cache_dir())


def used(db: Session) -> set[str]:
    """Files that projects use: the clean-up leaves them alone."""
    out: set[str] = set()
    for doc in db.execute(select(StudioProject.doc)).scalars():
        out |= {a for a in document.assets(document.clean(doc)) if ":" not in a}
    return out


def save_image(im: np.ndarray, path: Path, *, quality: int = 94) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    picture = Image.fromarray(im)
    if path.suffix.lower() == ".png":
        picture.save(path, "PNG")
    elif path.suffix.lower() == ".webp":
        picture.save(path, "WEBP", quality=quality)
    else:
        picture.convert("RGB").save(path, "JPEG", quality=quality, subsampling=0, optimize=True)


def draw_to_asset(doc: dict[str, Any], src: Sources, *, kind: str, name: str, project_id: uuid.UUID | None = None, info: dict[str, Any] | None = None) -> uuid.UUID:
    """A picture project as a finished file in the store."""
    im = Composer(doc, src, lut=find).frame(0.0)
    tmp = cache_dir() / f"draw-{uuid.uuid4().hex}{Path(name).suffix}"
    try:
        save_image(im, tmp)
        if tmp.stat().st_size > 1_950_000 and tmp.suffix == ".jpg":  # some platforms refuse thumbnails over 2 MB
            save_image(im, tmp, quality=84)
        sha = sha256_file(tmp)
        size = get_storage().put_file(tmp, name, move=True)
    finally:
        tmp.unlink(missing_ok=True)
    mime = {".png": "image/png", ".webp": "image/webp"}.get(Path(name).suffix, "image/jpeg")
    with session_scope() as db:
        row = MediaAsset(kind=kind, storage_key=name, project_id=project_id, mime=mime, size_bytes=size, sha256=sha, width=im.shape[1], height=im.shape[0], info={"size": [im.shape[1], im.shape[0]], **(info or {})})
        db.add(row)
        db.flush()
        return row.id


# ------------------------------------------------------------------ projects
def describe(row: StudioProject, *, full: bool = False) -> dict[str, Any]:
    doc = row.doc or {}
    out = {"id": str(row.id), "kind": row.kind, "title": row.title, "revision": row.revision, "clip_id": str(row.clip_id) if row.clip_id else None, "cover": row.cover, "by_hand": row.by_hand,
           "width": doc.get("w"), "height": doc.get("h"), "preview_url": f"/api/media/{row.preview_asset_id}" if row.preview_asset_id else None,
           "result_url": f"/api/media/{row.result_asset_id}" if row.result_asset_id else None, "updated_at": row.updated_at.isoformat() if row.updated_at else None,
           "duration": round(document.duration(doc), 2) if row.kind == "video" and doc.get("tracks") else 0}
    if full:
        out["doc"] = document.clean(doc)
    return out


def get(db: Session, studio_id: uuid.UUID) -> StudioProject:
    row = db.get(StudioProject, studio_id)
    if row is None:
        raise EditorError("That project isn't there any more.", code="not_found", status=404)
    return row


def new(db: Session, doc: dict[str, Any], *, title: str = "", clip_id: uuid.UUID | None = None) -> StudioProject:
    doc = document.clean(doc)
    row = StudioProject(kind=doc["kind"], title=(title or ("New video" if doc["kind"] == "video" else "New picture"))[:200], doc=doc, clip_id=clip_id, by_hand=True)
    db.add(row)
    db.flush()
    return row


def listing(db: Session, kind: str = "", limit: int = 60) -> list[dict[str, Any]]:
    q = select(StudioProject).order_by(StudioProject.updated_at.desc()).limit(limit)
    if kind:
        q = q.where(StudioProject.kind == kind)
    # thumbnails the tool made by itself would fill the list: only the ones somebody changed
    return [describe(r) for r in db.execute(q.where((StudioProject.cover.is_(None)) | StudioProject.by_hand)).scalars()]


def keep_version(db: Session, row: StudioProject, label: str = "") -> StudioVersion:
    version = StudioVersion(studio_id=row.id, doc=copy.deepcopy(row.doc), label=label[:80])
    db.add(version)
    db.flush()
    old = select(StudioVersion.id).where(StudioVersion.studio_id == row.id).order_by(StudioVersion.created_at.desc(), StudioVersion.id).offset(VERSIONS)
    db.execute(delete(StudioVersion).where(StudioVersion.id.in_(old)))
    return version


def save(db: Session, studio_id: uuid.UUID, doc: dict[str, Any] | None, *, revision: int | None = None, title: str | None = None) -> StudioProject:
    """Save by itself: every change lands here. An older version is kept every few minutes, so nothing is ever lost."""
    row = db.execute(select(StudioProject).where(StudioProject.id == studio_id).with_for_update()).scalar_one_or_none()
    if row is None:
        raise EditorError("That project isn't there any more.", code="not_found", status=404)
    if revision is not None and revision != row.revision:
        raise EditorError("This project was changed in another window. Load it again to see that, or save yours as a copy.", code="changed", status=409, revision=row.revision)
    if title is not None:
        row.title = title.strip()[:200] or row.title
    if doc is not None:
        clean = document.clean(doc)
        if clean["kind"] != row.kind:
            raise EditorError("A picture can't become a video here.", code="kind")
        if clean != row.doc:
            last = db.execute(select(func.max(StudioVersion.created_at)).where(StudioVersion.studio_id == row.id)).scalar()
            if last is None or utcnow() - last > APART or _much_gone(row.doc, clean):
                keep_version(db, row)
            row.doc, row.by_hand = clean, True
    row.revision += 1
    row.updated_at = utcnow()
    db.flush()
    return row


def _much_gone(old: dict[str, Any], now: dict[str, Any]) -> bool:
    """Half of it was deleted at once: that moment is worth a version of its own."""
    def n(doc: dict[str, Any]) -> int:
        return sum(len(t.get("items") or []) for t in doc.get("tracks") or [])

    return n(old) >= 4 and n(now) <= n(old) / 2


def versions(db: Session, studio_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = db.execute(select(StudioVersion).where(StudioVersion.studio_id == studio_id).order_by(StudioVersion.created_at.desc())).scalars()
    return [{"id": str(v.id), "label": v.label, "created_at": v.created_at.isoformat(), "items": sum(len(t["items"]) for t in v.doc.get("tracks") or [])} for v in rows]


def back_to(db: Session, studio_id: uuid.UUID, version_id: uuid.UUID) -> StudioProject:
    row, version = get(db, studio_id), db.get(StudioVersion, version_id)
    if version is None or version.studio_id != row.id:
        raise EditorError("That version isn't there any more.", code="not_found", status=404)
    doc = copy.deepcopy(version.doc)
    keep_version(db, row, "Before going back")
    row.doc, row.revision, row.by_hand, row.updated_at = doc, row.revision + 1, True, utcnow()
    db.flush()
    return row


def duplicate(db: Session, studio_id: uuid.UUID) -> StudioProject:
    row = get(db, studio_id)
    return new(db, copy.deepcopy(row.doc), title=f"{row.title} (copy)")


def remove(db: Session, studio_id: uuid.UUID) -> None:
    """The project goes; videos and pictures it used, and what was exported from it, stay."""
    db.delete(get(db, studio_id))


# ------------------------------------------------------------------ pictures of it for the screen
class _Desk:
    """An open project keeps its files open for a while, so that the next picture of it comes quickly."""

    def __init__(self) -> None:
        self.lock, self.open = threading.Lock(), {}

    @contextmanager
    def at(self, key: str):
        with self.lock:
            now = time.monotonic()
            for k in [k for k, v in self.open.items() if now - v["used"] > 90 and not v["busy"].locked()]:
                self.open.pop(k)["sources"].close()
            while len(self.open) >= 4:
                idle = [k for k, v in self.open.items() if not v["busy"].locked() and k != key]
                if not idle or key in self.open:
                    break
                self.open.pop(min(idle, key=lambda k: self.open[k]["used"]))["sources"].close()
            seat = self.open.setdefault(key, {"sources": sources(), "busy": threading.Lock(), "used": now})
            seat["used"] = now
        with seat["busy"]:
            seat["used"] = time.monotonic()
            yield seat["sources"]

    def clear(self, key: str) -> None:
        with self.lock:
            seat = self.open.pop(key, None)
        if seat:
            with seat["busy"]:
                seat["sources"].close()


desk = _Desk()


def look(key: str, doc: dict[str, Any], t: float = 0.0, *, width: int = 540, only: Iterable[str] | None = None, without: Iterable[str] | None = None) -> np.ndarray:
    """One picture of a project exactly as the export will have it, in the size of the screen."""
    doc = document.clean(doc)
    w = max(64, min(1920, width, doc["w"]))
    size = (w, max(2, round(doc["h"] * w / doc["w"])))
    with desk.at(key) as src:
        return Composer(doc, src, size, lut=find).frame(t, only=set(only) if only else None, without=set(without) if without else None)


# ------------------------------------------------------------------ beginnings
def from_clip(db: Session, clip: Clip) -> StudioProject:
    """A finished clip on the timeline, ready to be changed."""
    from . import covers

    render = covers.newest(db, clip.id)
    video = db.get(MediaAsset, render.video_asset_id) if render is not None and render.video_asset_id else None
    if not asset_present(video):
        raise EditorError("The finished video of this clip isn't stored any more. Make the clip again first.", code="no_video")
    from ..media import ffmpeg_tools

    info = ffmpeg_tools.probe(get_storage().local_path(video.storage_key))
    fps = min((24, 25, 30, 50, 60), key=lambda f: abs(f - float(info.fps or 30)))
    doc = {"kind": "video", "w": info.width, "h": info.height, "fps": fps, "tracks": [
        {"type": "visual", "name": "Video", "items": [{"type": "video", "asset": str(video.id), "start": 0, "duration": float(info.duration_s), "in": 0, "name": (clip.title or "Clip")[:60]}]},
        {"type": "visual", "name": "Words", "items": []}, {"type": "audio", "name": "Sound", "items": []}]}
    return new(db, doc, title=clip.title or clip.hook or "Clip", clip_id=clip.id)


def file_name(title: str, ending: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f#]+', " ", title or "")
    name = re.sub(r"\s+", " ", name).strip(" .")[:80] or "CLIPFORGE"
    return f"{name}.{ending}"


def export_picture(studio_id: uuid.UUID, *, ending: str = "jpg") -> dict[str, Any]:
    """The finished picture; when it is the thumbnail of a clip, the clip and its posts use it from now on."""
    from . import covers

    ending = ending if ending in ("jpg", "png", "webp") else "jpg"
    with session_scope() as db:
        row = get(db, studio_id)
        if row.kind != "picture":
            raise EditorError("This is a video; export it as a video.", code="kind")
        doc, title, clip_id, cover = document.clean(row.doc), row.title, row.clip_id, row.cover
        clip = db.get(Clip, clip_id) if clip_id else None
        project_id = clip.project_id if clip is not None and cover else None
    name = f"projects/{project_id}/clips/{clip_id}/thumb_{cover}_{uuid.uuid4().hex[:8]}.jpg" if cover and project_id else f"pictures/{uuid.uuid4()}.{ending}"
    with desk.at(str(studio_id)) as src:
        asset_id = draw_to_asset(doc, src, kind="thumbnail" if cover else "picture", name=name, project_id=project_id,
                                 info={"designed": True, "clip_id": str(clip_id), "shape": cover} if cover else {"filename": file_name(title, ending), "name": title, "width": doc["w"], "height": doc["h"], "studio_id": str(studio_id)})
    with session_scope() as db:
        row = get(db, studio_id)
        row.preview_asset_id = row.result_asset_id = asset_id
        posts = 0
        if cover and (clip := db.get(Clip, clip_id)) is not None:
            row.by_hand = True
            clip.features = {**(clip.features or {}), "cover": {**((clip.features or {}).get("cover") or {}), cover: str(asset_id), "by_hand": True}}
            posts = covers.attach(db, clip)
        return {"asset_id": str(asset_id), "url": f"/api/media/{asset_id}", "filename": file_name(title, "jpg" if cover else ending), "posts": posts, "cover": cover}


def export_video(studio_id: uuid.UUID, *, quality: str, progress: Callable[[float, str], None], stop: Callable[[], bool], start: float = 0.0, end: float | None = None) -> dict[str, Any]:
    from ..studio import export

    with session_scope() as db:
        row = get(db, studio_id)
        doc, title = document.clean(row.doc), row.title
    if doc["kind"] != "video":
        raise EditorError("This is a picture; export it as a picture.", code="kind")
    key = f"studio/exports/{uuid.uuid4()}.mp4"
    storage = get_storage()
    dest = storage.path_for_write(key) if hasattr(storage, "path_for_write") else storage.cache.path_for_write(key)
    try:
        made = export.video(doc, sources, dest, quality=quality, lut=find, progress=progress, stop=stop, start=start, end=end)
        size = storage.put_file(dest, key)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    with session_scope() as db:
        asset = MediaAsset(kind="studio_export", storage_key=key, mime="video/mp4", size_bytes=size, sha256=sha256_file(storage.local_path(key)), duration_s=made["duration"], width=made["width"], height=made["height"],
                           info={"filename": file_name(title, "mp4"), "name": title, "studio_id": str(studio_id), "quality": quality})
        db.add(asset)
        db.flush()
        row = db.get(StudioProject, studio_id)
        if row is not None:
            row.result_asset_id = asset.id
        return {"asset_id": str(asset.id), "url": f"/api/media/{asset.id}", **made}
