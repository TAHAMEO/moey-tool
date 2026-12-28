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
from ..studio.compose import Composer, Sources, see_through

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
    new = out
    while new:  # 0.12.0: what several things were made one of has to stay too, so that it can be taken apart again
        ids, inner = [uuid.UUID(a) for a in new], set()
        for k in range(0, len(ids), 500):
            for info in db.execute(select(MediaAsset.info).where(MediaAsset.id.in_(ids[k:k + 500]))).scalars():
                if isinstance(made := (info or {}).get("made_of"), dict):
                    inner |= {a for a in document.assets(document.clean(made)) if ":" not in a}
        new = inner - out
        out |= new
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
    c = Composer(doc, src, lut=find)
    im = c.frame(0.0)
    if doc["background"]["type"] == "none":  # nothing behind it: see-through where the file can be, white where it can't
        im = see_through(c)
        if Path(name).suffix == ".jpg":
            a = im[..., 3:].astype(np.float32) / 255
            im = (im[..., :3] * a + 255 * (1 - a) + 0.5).astype(np.uint8)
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
    out = {"id": str(row.id), "kind": row.kind, "title": row.title, "revision": row.revision, "clip_id": str(row.clip_id) if row.clip_id else None, "cover": row.cover, "by_hand": row.by_hand, "template": bool((row.info or {}).get("template")),
           "width": doc.get("w"), "height": doc.get("h"), "preview_url": f"/api/media/{row.preview_asset_id}" if row.preview_asset_id else None,
           "result_url": f"/api/media/{row.result_asset_id}" if row.result_asset_id else None, "updated_at": row.updated_at.isoformat() if row.updated_at else None,
           "duration": round(document.duration(doc), 2) if row.kind == "video" and doc.get("tracks") else 0}
    if not full and not row.preview_asset_id:  # something to know it by in the list
        first = next((i for t in doc.get("tracks") or [] for i in t.get("items") or [] if i.get("type") in ("video", "image") and i.get("asset")), None)
        out["poster"] = {"asset": first["asset"], "type": first["type"], "t": round(float(first.get("in") or 0) + 0.5, 1)} if first else None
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


def empty_tracks(kind: str) -> list[dict[str, Any]]:
    return [{"type": "visual", "name": "Layers", "items": []}] if kind == "picture" else [
        {"type": "visual", "name": "Video", "items": []}, {"type": "visual", "name": "Layer", "items": []}, {"type": "visual", "name": "Words", "items": []}, {"type": "audio", "name": "Sound", "items": []}]


def from_file(db: Session, asset: str, *, kind: str, title: str = "") -> StudioProject:
    """A new project in the shape of a photo or video."""
    info = about(asset)
    row = db.get(MediaAsset, uuid.UUID(asset)) if ":" not in asset else None
    name = title or Path(str(((row.info or {}).get("filename") if row else "") or "")).stem
    w, h = int(info["width"] or 1080), int(info["height"] or 1920)
    if kind == "picture":
        if info["type"] != "image":
            raise EditorError("Choose a picture for that.", code="kind")
        k = min(1.0, 4096 / max(w, h))
    else:
        k = min(1.0, 1920 / max(w, h))
    w, h = max(64, round(w * k)), max(64, round(h * k))
    tracks = empty_tracks(kind)
    one = {"asset": asset, "name": name[:60], "start": 0}
    if info["type"] == "audio":
        tracks[-1]["items"].append({**one, "type": "audio", "duration": info["duration"]})
    else:
        tracks[0]["items"].append({**one, "type": info["type"], "duration": info["duration"] or 5})
    return new(db, {"kind": kind, "w": w, "h": h, "fps": min((24, 25, 30, 50, 60), key=lambda f: abs(f - float(info.get("fps") or 30))), "tracks": tracks}, title=name)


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


def export_video(studio_id: uuid.UUID, *, quality: str, progress: Callable[[float, str], None], stop: Callable[[], bool], start: float = 0.0, end: float | None = None, kind: str = "mp4", short: int = 0, fps: int = 0) -> dict[str, Any]:
    from ..studio import export

    with session_scope() as db:
        row = get(db, studio_id)
        doc, title = document.clean(row.doc), row.title
    if doc["kind"] != "video":
        raise EditorError("This is a picture; export it as a picture.", code="kind")
    _label, ending, mime, _seen = export.FORMATS[kind]
    key = f"studio/exports/{uuid.uuid4()}.{ending}"
    storage = get_storage()
    dest = storage.path_for_write(key) if hasattr(storage, "path_for_write") else storage.cache.path_for_write(key)
    try:
        made = export.video(doc, sources, dest, quality=quality, lut=find, progress=progress, stop=stop, start=start, end=end, kind=kind, short=short, fps=fps)
        size = storage.put_file(dest, key)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    with session_scope() as db:
        asset = MediaAsset(kind="studio_export", storage_key=key, mime=mime, size_bytes=size, sha256=sha256_file(storage.local_path(key)), duration_s=made["duration"], width=made["width"], height=made["height"],
                           info={"filename": file_name(title, ending), "name": title, "studio_id": str(studio_id), "quality": quality, "format": kind})
        db.add(asset)
        db.flush()
        row = db.get(StudioProject, studio_id)
        if row is not None and kind in ("mp4", "hevc"):
            row.result_asset_id = asset.id
        return {"asset_id": str(asset.id), "url": f"/api/media/{asset.id}", "filename": file_name(title, ending), **made}


def use_for_clip(db: Session, row: StudioProject) -> dict[str, Any]:
    """The version edited by hand becomes the clip: it is shown, and its posts go out with it. Undo at the clip brings the old one back."""
    from ..db.models import Render
    from ..handlers.media_jobs import repoint_packages
    from ..media import render as media_render
    from . import clip_edits, covers

    clip = db.get(Clip, row.clip_id) if row.clip_id else None
    made = db.get(MediaAsset, row.result_asset_id) if row.result_asset_id else None
    if clip is None or row.cover or row.kind != "video":
        raise EditorError("This project doesn't come from a clip.", code="no_clip")
    if not asset_present(made):
        raise EditorError("Export it first.", code="not_exported", status=409)
    size = (made.width, made.height)
    aspect = next((k for k, v in media_render.RATIOS.items() if v == size), None)
    if aspect is None:
        shape = next((k for k, v in media_render.RATIOS.items() if made.width and made.height and abs(made.width / made.height - v[0] / v[1]) < 0.01), None)
        raise EditorError("Export it in “Good” or “Best” quality to post it." if shape else "A post needs one of the shapes 9:16, 1:1 or 16:9.", code="shape", status=409)
    old = covers.newest(db, clip.id)
    report = media_render.quality_check(get_storage().local_path(made.storage_key), expected_duration=float(made.duration_s or 0), aspect=aspect, loudness_target=-14.0)
    if not report["passed"]:
        wrong = "; ".join(c["detail"] for c in report["checks"] if c["blocking"] and not c["ok"])
        raise EditorError(f"This file can't be posted: {wrong}.", code="quality", status=409)
    before = clip_edits.snapshot(db, clip)
    for render in db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done")).scalars():
        render.status = "superseded"
    # the words' times may have moved, so the old subtitle files don't belong to this one; what is written in the picture stays
    db.add(Render(clip_id=clip.id, aspect=aspect, status="done", video_asset_id=made.id, thumbnail_asset_id=old.thumbnail_asset_id if old else None, captions_burned=True,
                  edit_decisions={"by_hand": {"studio_id": str(row.id), "revision": row.revision}, "notes": ["edited by hand"]}, quality_report=report, subtitle_report={"passed": True}))
    clip.status = "rendered"
    clip.features = {**(clip.features or {}), "versions": [*(clip.features or {}).get("versions", []), before][-clip_edits.MAX_VERSIONS:], "undone": []}
    db.flush()
    return {"clip_id": str(clip.id), "project_id": str(clip.project_id), "posts": repoint_packages(db, clip.id)}


# ------------------------------------------------------------------ playing, hearing, seeing what is in a file
#: What every browser can play and jump in without help.
_PLAYS = {"h264", "vp8", "vp9", "av1"}


def file_of(asset: str) -> Path:
    from ..studio.compose import builtin

    path = builtin(asset) if ":" in asset else find(asset)
    if path is None or not path.is_file():
        raise EditorError("That file isn't stored any more.", code="not_found", status=404)
    return path


def about(asset: str) -> dict[str, Any]:
    """Size, length and sound of a file, and whether it can be played as it is."""
    from ..media import ffmpeg_tools

    path = file_of(asset)
    if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        from PIL import Image, ImageOps

        with Image.open(path) as im:
            w, h = ImageOps.exif_transpose(im).size if im.getexif().get(0x0112, 1) in (5, 6, 7, 8) else im.size
        return {"asset": asset, "type": "image", "width": w, "height": h, "duration": 0, "has_audio": False, "ready": True}
    p = ffmpeg_tools.probe(path)
    light = not p.has_video or (p.video_codec in _PLAYS and max(p.width or 0, p.height or 0) <= 1920 and (p.fps or 30) <= 61 and path.suffix.lower() in (".mp4", ".m4v", ".mov", ".webm") and p.says_length and not p.hdr)
    return {"asset": asset, "type": "video" if p.has_video else "audio", "width": p.width, "height": p.height, "duration": round(float(p.duration_s or 0), 3), "fps": p.fps, "has_audio": p.has_audio,
            "ready": light or _proxy(asset).is_file(), "light": light}


def _proxy(asset: str) -> Path:
    return cache_dir() / "proxies" / f"{re.sub(r'[^A-Za-z0-9-]', '_', asset)}.mp4"


def playable(asset: str) -> Path:
    proxy = _proxy(asset)
    return proxy if proxy.is_file() else file_of(asset)


def make_proxy(asset: str, *, stop: Callable[[], bool], progress: Callable[[float, str], None]) -> Path | None:
    """A 540p copy that jumps quickly: only the player on the screen uses it, never the export."""
    from ..media import ffmpeg_tools

    src, out = file_of(asset), _proxy(asset)
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f"{out.stem}.part-{uuid.uuid4().hex[:6]}.mp4")
    info = ffmpeg_tools.probe(src)
    try:
        ffmpeg_tools.run(["-i", str(src), "-vf", f"scale='if(gt(iw,ih),-2,min(540,iw))':'if(gt(iw,ih),min(540,ih),-2)',{ffmpeg_tools.normal_light(info.hdr)}format=yuv420p", "-r", f"{min(30.0, float(info.fps or 30)):.5f}", "-c:v", "libx264", "-preset", "veryfast",
                          "-crf", "26", "-g", "15", "-c:a", "aac", "-b:a", "96k", "-ac", "2", "-movflags", "+faststart", str(part)], duration_s=info.duration_s,
                         on_progress=lambda f: progress(f, "Making a light copy to edit with"), cancelled=stop)
        if stop():
            return None
        part.replace(out)
    finally:
        part.unlink(missing_ok=True)
    kept = sorted(out.parent.glob("*.mp4"), key=lambda p: p.stat().st_mtime)
    while len(kept) > 3 and sum(p.stat().st_size for p in kept) > 4e9:  # at most 4 GB of light copies; the oldest go
        kept.pop(0).unlink(missing_ok=True)
    return out


def peaks(asset: str) -> dict[str, Any]:
    """How loud the file is all along, 0-100, some points a second; worked out once."""
    import json
    import subprocess

    path = file_of(asset)
    kept = cache_dir() / "peaks" / f"{re.sub(r'[^A-Za-z0-9-]', '_', asset)}.json"
    if kept.is_file():
        return json.loads(kept.read_text())
    seconds = float(about(asset)["duration"] or 0)
    rate = 50 if seconds < 600 else 20 if seconds < 3600 else 5
    hz = 8000
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map", "0:a:0?", "-ac", "1", "-ar", str(hz), "-f", "s16le", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    values: list[np.ndarray] = []
    step = hz // rate
    try:
        while data := p.stdout.read(step * 2 * 2000):
            a = np.abs(np.frombuffer(data[: len(data) // 2 * 2], "<i2").astype(np.float32))
            n = len(a) // step
            if n:
                values.append(np.sqrt((a[: n * step].reshape(n, step) ** 2).mean(1)))
    finally:
        p.stdout.close()
        p.wait()
    v = np.concatenate(values) if values else np.zeros(0, np.float32)
    top = float(np.percentile(v, 99)) if len(v) else 1.0
    out = {"rate": rate, "peaks": [int(x) for x in np.clip((v / max(top, 1.0)) ** 0.7 * 100, 0, 100)]}
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(json.dumps(out))
    return out


def strip(asset: str, start: float, end: float, count: int) -> Path:
    """Pictures along the timeline: one wide JPG with ``count`` of them."""
    import subprocess

    path = playable(asset)
    out = cache_dir() / "strips" / f"{re.sub(r'[^A-Za-z0-9-]', '_', asset)}-{start:.2f}-{end:.2f}-{count}.jpg"
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    long = max(0.1, end - start)
    part = out.with_name(f"{out.stem}.part-{uuid.uuid4().hex[:6]}.jpg")
    keys = ["-skip_frame", "nokey"] if long / count > 8 else []
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-nostdin", *keys, "-ss", f"{start:.3f}", "-t", f"{long:.3f}", "-i", str(path), "-an", "-sn", "-vf", f"fps={count / long:.6f}:round=up:start_time=0,scale=-2:72,tile={count}x1:color=black",
                    "-frames:v", "1", "-q:v", "6", str(part)], capture_output=True, timeout=120, check=False)
    if not part.is_file():
        raise EditorError("This file has no pictures to show.", code="no_picture", status=404)
    part.replace(out)
    kept = sorted(out.parent.glob("*.jpg"), key=lambda p: p.stat().st_mtime)
    for old in kept[:-1500]:
        old.unlink(missing_ok=True)
    return out


def pauses(asset: str, start: float, end: float, *, least: float = 0.45) -> list[list[float]]:
    """Where nobody speaks, for "cut the pauses out": [[from, to]] in seconds of the file, with a little air left on both sides."""
    from ..media import ffmpeg_tools

    path = file_of(asset)
    tmp = cache_dir() / f"pauses-{uuid.uuid4().hex}.wav"
    try:
        ffmpeg_tools.run(["-ss", f"{start:.3f}", "-t", f"{max(0.1, end - start):.3f}", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", str(tmp)])
        levels = ffmpeg_tools.loudness_curve(tmp, window_s=0.05)
        gaps = ffmpeg_tools.silences_from_curve(levels, window_s=0.05, min_duration_s=least)
    finally:
        tmp.unlink(missing_ok=True)
    return [[round(start + a + 0.08, 3), round(start + b - 0.08, 3)] for a, b in gaps if b - a > least]


def hear(asset: str, language: str, *, start: float, end: float | None, fetch: Callable[[str, Exception], Any], progress: Callable[[float, str], None], check: Callable[[], None]) -> list[dict[str, Any]]:
    """The words said in a file. The words a clip was made with are used again when there are any."""
    from ..db.models import Render
    from ..media import ffmpeg_tools, speech, transcription

    with session_scope() as db:
        render = db.execute(select(Render).where(Render.video_asset_id == uuid.UUID(asset))).scalars().first() if ":" not in asset else None
        known = list((render.edit_decisions or {}).get("words") or []) if render is not None else []
    if not known:
        language = speech.normalize_language(language)
        info = about(asset)
        if not info["has_audio"]:
            raise EditorError("This file has no sound.", code="no_sound")
        try:
            engine = transcription.select_engine(language)
        except transcription.TranscriptionUnavailable as exc:
            engine = fetch(language, exc)
        wav = cache_dir() / f"hear-{uuid.uuid4().hex}.wav"
        try:
            ffmpeg_tools.run(["-ss", f"{start:.3f}", *(["-t", f"{end - start:.3f}"] if end else []), "-i", str(file_of(asset)), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
            chunks = list(transcription.plan_chunks(wav))
            for n, (a, b) in enumerate(chunks):
                check()
                known += [{"text": w.text, "start": w.start + start, "end": w.end + start} for w in engine.transcribe(wav, a, b, language)]
                progress(0.05 + 0.9 * (n + 1) / len(chunks), "Writing down what is said")
            if not engine.punctuated:
                known = transcription.restore_punctuation(known)
        finally:
            wav.unlink(missing_ok=True)
            transcription.release_models()
    known = [{"text": str(w["text"]).strip(), "start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3)} for w in known if str(w.get("text") or "").strip()]
    out = [w for w in known if w["end"] > start and (end is None or w["start"] < end)]
    if not out:
        raise EditorError("No speech was found here.", code="no_speech")
    return out


def media(db: Session, kind: str = "", limit: int = 80) -> list[dict[str, Any]]:
    """What there is to use: own uploads, finished clips, pictures, exports, the media library."""
    kinds = {"uploads": ("upload",), "clips": ("clip",), "pictures": ("picture", "thumbnail"), "exports": ("studio_export",), "library": ("library",)}.get(kind, ("upload", "clip", "picture", "studio_export", "library"))
    rows = db.execute(select(MediaAsset).where(MediaAsset.kind.in_(kinds)).order_by(MediaAsset.created_at.desc()).limit(limit * 2)).scalars()
    titles = {}
    out = []
    for row in rows:
        mime = row.mime or ""
        ending = Path(row.storage_key).suffix.lower()
        what = "image" if mime.startswith("image/") or ending in (".jpg", ".jpeg", ".png", ".webp") else "audio" if mime.startswith("audio/") or ending in (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg") else "video"
        if ending in (".ttf", ".otf", ".woff", ".zip", ".cube", ".psd") or (row.info or {}).get("deleted") or not asset_present(row):
            continue
        name = (row.info or {}).get("filename") or (row.info or {}).get("name") or ""
        if row.kind == "clip":
            from ..db.models import Render

            title = titles.get(row.id) or db.execute(select(Clip.title).join(Render, Render.clip_id == Clip.id).where(Render.video_asset_id == row.id)).scalars().first()
            name = title or "Clip"
        out.append({"asset": str(row.id), "type": what, "kind": row.kind, "name": str(name or Path(row.storage_key).name)[:120], "duration": row.duration_s, "width": row.width, "height": row.height, "url": f"/api/media/{row.id}",
                    "created_at": row.created_at.isoformat()})
        if len(out) >= limit:
            break
    return out
