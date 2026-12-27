"""The thumbnail of a finished clip (0.10.0): made by itself, attached by itself, published by itself.

* ``make``: the best picture of the clip, a headline out of its words, a design that suits both; tall (Shorts, Reels, TikTok) and wide.
  Both are projects of the picture editor, so every letter can be changed.
* ``attach``: the clip, its videos and everything still to be published use it.
* ``into_video``: TikTok only takes a frame of the video as its cover, and Instagram wants a picture from a public address, which a
  computer at home doesn't have. For those the thumbnail becomes the last fifth of a second of the video that is sent, and the
  cover points there.
"""

from __future__ import annotations

import hashlib
import logging
import subprocess
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.base import session_scope
from ..db.models import Clip, MediaAsset, OutputPackage, Project, Render, Source, StudioProject
from ..storage import StorageError, asset_present, get_storage

log = logging.getLogger(__name__)
#: How long the thumbnail stands at the end of a video that is sent with it.
TAIL_S = 0.2
SHAPES = {"tall": (1080, 1920), "wide": (1280, 720)}


class CoverError(ValueError):
    pass


# ------------------------------------------------------------------ making it
def _where(db: Session, clip: Clip) -> tuple[Path, list[tuple[float, float]], bool]:
    """(video to look at, its stretches that are in the clip, whether captions are burnt into it)"""
    segments = (clip.editorial or {}).get("segments") or []
    spans = [(float(s["start_s"]), float(s["end_s"])) for s in segments if float(s.get("end_s") or 0) > float(s.get("start_s") or 0)] or [(clip.start_s, clip.end_s)]
    source = db.execute(select(MediaAsset).where(MediaAsset.source_id == clip.source_id, MediaAsset.kind == "mezzanine").order_by(MediaAsset.created_at.desc())).scalars().first()
    if asset_present(source) and source.width:
        return get_storage().local_path(source.storage_key), spans, False
    render = newest(db, clip.id)
    video = db.get(MediaAsset, render.video_asset_id) if render is not None and render.video_asset_id else None
    if not asset_present(video):
        raise CoverError("The video of this clip isn't stored any more. Make the clip again first.")
    return get_storage().local_path(video.storage_key), [(0.0, float(video.duration_s or clip.end_s - clip.start_s))], bool(render.captions_burned)


def newest(db: Session, clip_id: uuid.UUID) -> Render | None:
    renders = {r.aspect: r for r in db.execute(select(Render).where(Render.clip_id == clip_id, Render.status == "done").order_by(Render.created_at)).scalars()}
    return renders.get("9:16") or next(iter(renders.values()), None)


def make(clip_id: uuid.UUID, *, design: str = "", headline: str = "", choice: int = 0, by_hand: bool = False) -> dict[str, Any]:
    """Make the thumbnail of a clip, tall and wide, and attach it. ``choice``: the next best picture instead of the best one.
    Takes a few seconds; call it outside a database transaction."""
    import cv2

    from ..media import thumbnails
    from ..services import brands
    from ..studio import auto, templates
    from . import editor

    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        if clip is None:
            raise CoverError("That clip isn't there any more.")
        video, spans, burnt = _where(db, clip)
        project = db.get(Project, clip.project_id)
        source = db.get(Source, clip.source_id) if clip.source_id else None
        about = " ".join(str(x or "") for x in ((source.source_metadata or {}).get("title") if source else "", clip.title, clip.hook))
        words = headline.strip() or auto.headline((clip.features or {}).get("cover_text") or "", clip.title.split(" #")[0], clip.hook, clip.transcript_text[:400])
        accent, channel, project_id = brands.look(db, brands.of(db, project, clip)).accent_color, "", clip.project_id
    found = auto.moments(video, spans, free_bottom=0.0)
    if not found:
        raise CoverError("This clip has no picture to make a thumbnail from.")
    best = found[choice % len(found)]
    storage = get_storage()
    key = f"projects/{project_id}/clips/{clip_id}/cover_{uuid.uuid4().hex[:8]}.jpg"
    frame = storage.path_for_write(key) if hasattr(storage, "path_for_write") else storage.cache.path_for_write(key)
    thumbnails.extract_frame(video, best.t, frame)
    im = cv2.imread(str(frame))
    if im is None:
        raise CoverError("The picture couldn't be read from the video.")
    im = im[..., ::-1]
    size = storage.put_file(frame, key)
    with session_scope() as db:
        shot = MediaAsset(kind="studio", storage_key=key, project_id=project_id, mime="image/jpeg", size_bytes=size, width=im.shape[1], height=im.shape[0], info={"clip_id": str(clip_id), "at": best.t})
        db.add(shot)
        db.flush()
        shot_id = str(shot.id)
    photo = templates.Photo(shot_id, im.shape[1], im.shape[0], best.face)
    out: dict[str, Any] = {"headline": words, "picture": {"t": best.t, "why": best.look, "of": len(found)}, "burnt": burnt}
    with editor.sources() as sources:
        photo.person = auto.person_share(im, sources)
        fits = auto.choose(words, photo, faces=best.faces, game=auto.is_game(about))
        chosen = design if design in templates.DESIGNS else fits[0]
        # The brand's own colour when it has one, else the one that stands out most from this picture.
        colour = accent if accent and accent.upper() not in ("#FFD400", "#FFD60A", "#FFFFFF") else auto.accent_for(im)
        made: dict[str, tuple[dict, uuid.UUID]] = {}
        for shape, (w, h) in SHAPES.items():
            doc = templates.make(chosen, templates.Ask(w, h, words, channel, photos=[photo], accent=colour))
            made[shape] = (doc, editor.draw_to_asset(doc, sources, kind="thumbnail", project_id=project_id, name=f"projects/{project_id}/clips/{clip_id}/thumb_{shape}_{uuid.uuid4().hex[:8]}.jpg",
                                                     info={"designed": True, "clip_id": str(clip_id), "shape": shape, "design": chosen}))
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        if clip is None:
            raise CoverError("That clip isn't there any more.")
        for shape, (doc, asset_id) in made.items():
            row = db.execute(select(StudioProject).where(StudioProject.clip_id == clip_id, StudioProject.cover == shape)).scalars().first()
            if row is None:
                row = StudioProject(kind="picture", clip_id=clip_id, cover=shape, title=f"Thumbnail: {clip.title or clip.hook}"[:200], doc=doc)
                db.add(row)
            else:
                editor.keep_version(db, row, "Before it was made anew")
                row.doc, row.revision = doc, row.revision + 1
            row.by_hand, row.preview_asset_id, row.result_asset_id = by_hand, asset_id, asset_id
            db.flush()
            out[shape] = {"studio_id": str(row.id), "asset_id": str(asset_id), "url": f"/api/media/{asset_id}"}
        clip.features = {**(clip.features or {}), "cover": {"tall": out["tall"]["asset_id"], "wide": out["wide"]["asset_id"], "design": chosen, "headline": words, "by_hand": by_hand, "choice": choice}}
        out["packages"] = attach(db, clip)
    out.update(design=chosen, designs=fits)
    return out


# ------------------------------------------------------------------ attaching it
def of(db: Session, clip: Clip | None, *, wide: bool = False) -> MediaAsset | None:
    """The designed thumbnail of a clip, when it has one and the file is there."""
    key = ((clip.features or {}).get("cover") or {}).get("wide" if wide else "tall") if clip is not None else None
    asset = db.get(MediaAsset, uuid.UUID(key)) if key else None
    return asset if asset_present(asset) else None


def for_package(db: Session, render: Render) -> uuid.UUID | None:
    """The thumbnail a post of this video goes out with. YouTube shows Shorts with an upright one since November 2026 (it cuts others to
    9:16), so every platform gets the one in the shape of the video."""
    asset = of(db, db.get(Clip, render.clip_id), wide=render.aspect == "16:9")
    return asset.id if asset is not None else render.thumbnail_asset_id


def attach(db: Session, clip: Clip) -> int:
    """Every finished video of the clip, and everything of it that is still to be published, gets the thumbnail. How many posts changed."""
    from ..publishing import schedule

    tall, wide = of(db, clip), of(db, clip, wide=True)
    if tall is None and wide is None:
        return 0
    db.flush()
    for render in db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done")).scalars():
        old = db.get(MediaAsset, render.thumbnail_asset_id) if render.thumbnail_asset_id else None
        new = (wide if render.aspect == "16:9" else tall) or tall or wide
        if old is not None and "frame_time" in (old.info or {}) and "frame_time" not in (new.info or {}):
            new.info = {**(new.info or {}), "frame_time": old.info["frame_time"]}
        render.thumbnail_asset_id = new.id
    changed = 0
    for package in db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id)).scalars():
        if package.status in ("published", "in_inbox") or schedule.remote_publication(db, package.id) is not None:
            continue
        render = db.get(Render, package.render_id) if package.render_id else None
        asset = (wide if render is not None and render.aspect == "16:9" else tall) or tall or wide
        if package.platform == "youtube":
            package.thumbnail_asset_id = asset.id
        else:
            package.cover_asset_id = asset.id
        changed += 1
    return changed


def after_render(clip_id: uuid.UUID, *, automatic: bool) -> str:
    """Called when a clip was (re)made: a thumbnail changed by hand stays; otherwise a new one is made when that is switched on.
    Never lets a render fail."""
    try:
        with session_scope() as db:
            clip = db.get(Clip, clip_id)
            if clip is None:
                return "gone"
            mine = ((clip.features or {}).get("cover") or {}).get("by_hand") or db.execute(
                select(StudioProject.id).where(StudioProject.clip_id == clip_id, StudioProject.cover.isnot(None), StudioProject.by_hand)).first()
            if mine and of(db, clip) is not None:
                attach(db, clip)
                return "kept"
        if not automatic:
            return "off"
        make(clip_id)
        return "made"
    except Exception as exc:  # noqa: BLE001 - the plain cover made with the render is still there
        log.warning("The thumbnail of clip %s couldn't be designed: %s", clip_id, exc)
        return "failed"


# ------------------------------------------------------------------ publishing it
def for_post(db: Session, package: OutputPackage) -> Path | None:
    """The designed thumbnail that goes out with a post, or None when only a plain frame was chosen."""
    for asset_id in (package.cover_asset_id, package.thumbnail_asset_id):
        asset = db.get(MediaAsset, asset_id) if asset_id else None
        if asset is not None and (asset.info or {}).get("designed") and asset_present(asset):
            try:
                return get_storage().local_path(asset.storage_key)
            except StorageError:
                return None
    return None


def into_video(video: Path, cover: Path) -> tuple[Path, float]:
    """The same video with the thumbnail as its last fifth of a second, and the time to point the cover at. The sound is copied as it is.
    Made once per video and thumbnail."""
    from ..media import ffmpeg_tools, hardware

    stat = video.stat()
    name = hashlib.sha256(f"{video}|{stat.st_size}|{int(stat.st_mtime)}|{hashlib.sha256(cover.read_bytes()).hexdigest()}".encode()).hexdigest()[:20]
    out = get_settings().work_dir / "covers" / f"{name}.mp4"
    info = ffmpeg_tools.probe(video)
    at = round(float(info.video_duration_s if getattr(info, "video_duration_s", None) else info.duration_s) + TAIL_S / 2, 3)
    if out.is_file():
        return out, _middle_of_tail(out, at)
    out.parent.mkdir(parents=True, exist_ok=True)
    w, h, fps = int(info.width), int(info.height), float(info.fps or 30)
    part = out.with_name(f"{name}.part-{uuid.uuid4().hex[:6]}.mp4")
    # The video keeps its own colour information; the thumbnail is converted to match it.
    space = info.color_space if info.color_space in ("bt709", "smpte170m", "bt470bg") else ""
    matrix, tags = ("bt709", ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]) if space == "bt709" else ("bt601", ["-colorspace", space] if space else [])
    graph = (f"[1:v]scale={w}:{h}:force_original_aspect_ratio=increase:out_color_matrix={matrix}:out_range=tv,crop={w}:{h},fps={fps:.5f},format=yuv420p,setsar=1,settb=AVTB,setpts=PTS-STARTPTS[c];"
             f"[0:v]fps={fps:.5f},format=yuv420p,setsar=1,settb=AVTB,setpts=PTS-STARTPTS[v];[v][c]concat=n=2:v=1:a=0[out]")
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(video), "-loop", "1", "-framerate", f"{fps:.5f}", "-t", str(TAIL_S), "-i", str(cover), "-filter_complex", graph,
               "-map", "[out]", "-map", "0:a?", "-c:a", "copy", *hardware.cpu_args("short_best"), *tags, "-movflags", "+faststart", str(part)]
    done = subprocess.run(command, capture_output=True, text=True, timeout=3600, check=False)
    if done.returncode or not part.is_file():
        part.unlink(missing_ok=True)
        raise CoverError(f"The thumbnail couldn't be put into the video: {done.stderr.strip()[-300:]}")
    part.replace(out)
    return out, _middle_of_tail(out, at)


def _middle_of_tail(video: Path, fallback: float) -> float:
    from ..media import ffmpeg_tools

    seconds = _picture_seconds(video) or float(ffmpeg_tools.probe(video).duration_s or 0)
    return round(max(0.0, seconds - TAIL_S / 2), 3) if seconds else fallback


def _picture_seconds(video: Path) -> float:
    done = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration", "-of", "csv=p=0", str(video)], capture_output=True, text=True, timeout=60, check=False)
    try:
        return float(done.stdout.strip().rstrip(","))
    except ValueError:
        return 0.0


def to_send(db_package_id: uuid.UUID, video: Path, frame_s: float) -> tuple[Path, float, bool]:
    """(video to send, second of its cover, whether that is the designed thumbnail). A thumbnail that can't be put in never stops a post."""
    with session_scope() as db:
        package = db.get(OutputPackage, db_package_id)
        cover = for_post(db, package) if package is not None else None
    if cover is None:
        return video, frame_s, False
    try:
        path, at = into_video(video, cover)
        return path, at, True
    except Exception as exc:  # noqa: BLE001 - the post itself matters more
        log.warning("Posting without the designed thumbnail: %s", exc)
        return video, frame_s, False
