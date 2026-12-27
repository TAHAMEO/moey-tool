"""A clip for Premiere Pro, DaVinci Resolve or Final Cut 7 (0.9.0): a zip with the part of the recording it was cut from, a
timeline with every cut (FCP 7 XML, which all of them open), the captions as .srt, and the finished clip."""

from __future__ import annotations

import subprocess
import uuid
import zipfile
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Clip, MediaAsset, OutputPackage, Project, Render, Source
from ..storage import get_storage

HANDLES_S = 5.0   # extra seconds before and after, to be able to move a cut


class HandoverError(ValueError):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def _probe(path: Path) -> dict:
    import json

    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,sample_rate,channels:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True, timeout=60).stdout
    data = json.loads(out)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    return {"width": int(video["width"]) if video else 0, "height": int(video["height"]) if video else 0, "fps": Fraction(video["r_frame_rate"]) if video else Fraction(30),
            "rate": int(audio["sample_rate"]) if audio else 0, "channels": int(audio["channels"]) if audio else 0, "seconds": float(data["format"]["duration"])}


def _part(source: Path, start: float, end: float, out: Path) -> float:
    """Copies ``start``–``end`` without encoding it again; returns where the copy really begins (a full picture before ``start``)."""
    listed = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-read_intervals", f"{max(0.0, start - 15):.3f}%{start + 0.05:.3f}", "-show_entries", "packet=pts_time,flags",
                             "-of", "csv=p=0", str(source)], capture_output=True, text=True, timeout=120, check=False).stdout
    keys = [float(line.split(",")[0]) for line in listed.splitlines() if ",K" in line and line.split(",")[0] not in ("", "N/A")]
    at = max((k for k in keys if k <= start + 0.02), default=0.0 if start < 15 else start)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at + 0.001:.3f}" if at else "0", "-i", str(source), "-t", f"{end - at:.3f}", "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy",
                    "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", str(out)], check=True, timeout=600, capture_output=True)
    return at


def _add(parent: ET.Element, tag: str, text: object | None = None, **attributes: str) -> ET.Element:
    e = ET.SubElement(parent, tag, attributes)
    if text is not None:
        e.text = str(text)
    return e


def timeline(name: str, keep: list[tuple[float, float]], *, begins: float, source: dict, finished: dict, size: tuple[int, int]) -> str:
    """The FCP 7 XML. Track 1: the cuts, on the recording. Track 2 (switched off): the finished clip, to compare with."""
    fps = source["fps"] if source["width"] else finished["fps"]
    base = round(fps)
    ntsc = "TRUE" if fps.denominator == 1001 else "FALSE"

    def frames(seconds: float) -> int:
        return max(0, round(seconds * fps))

    def rate(parent: ET.Element) -> None:
        r = _add(parent, "rate")
        _add(r, "timebase", base)
        _add(r, "ntsc", ntsc)

    def file(parent: ET.Element, key: str, info: dict, filename: str, given: set[str]) -> None:
        f = _add(parent, "file", id=key)
        if key in given:
            return
        given.add(key)
        _add(f, "name", filename)
        _add(f, "pathurl", filename)
        rate(f)
        _add(f, "duration", frames(info["seconds"]))
        media = _add(f, "media")
        if info["width"]:
            c = _add(_add(media, "video"), "samplecharacteristics")
            _add(c, "width", info["width"])
            _add(c, "height", info["height"])
        if info["channels"]:
            a = _add(media, "audio")
            c = _add(a, "samplecharacteristics")
            _add(c, "depth", 16)
            _add(c, "samplerate", info["rate"])
            _add(a, "channelcount", info["channels"])

    root = ET.Element("xmeml", version="4")
    seq = _add(root, "sequence", id="clip")
    _add(seq, "name", name)
    cuts, at = [], 0
    for a, b in keep:
        n = frames(b) - frames(a)
        if n > 0:
            cuts.append((at, at + n, frames(a - begins), frames(a - begins) + n))
            at += n
    _add(seq, "duration", at)
    rate(seq)
    media = _add(seq, "media")
    video = _add(media, "video")
    c = _add(_add(video, "format"), "samplecharacteristics")
    rate(c)
    _add(c, "width", size[0])
    _add(c, "height", size[1])
    _add(c, "anamorphic", "FALSE")
    _add(c, "pixelaspectratio", "square")
    _add(c, "fielddominance", "none")
    given: set[str] = set()
    has_picture, has_sound = bool(source["width"]), bool(source["channels"])
    lanes = min(2, source["channels"])

    def links(item: ET.Element, n: int) -> None:
        for kind, prefix, lane in [("video", "v", 1)] * has_picture + [("audio", f"a{k + 1}-", k + 1) for k in range(lanes)]:
            link = _add(item, "link")
            _add(link, "linkclipref", f"{prefix}{n}")
            _add(link, "mediatype", kind)
            _add(link, "trackindex", lane)
            _add(link, "clipindex", n)

    def item(track: ET.Element, key: str, title: str, span: tuple[int, int, int, int], length: float, on: bool = True) -> ET.Element:
        e = _add(track, "clipitem", id=key)
        _add(e, "name", title)
        _add(e, "enabled", "TRUE" if on else "FALSE")
        _add(e, "duration", frames(length))
        rate(e)
        for tag, value in zip(("start", "end", "in", "out"), span, strict=True):
            _add(e, tag, value)
        return e

    if has_picture:
        track = _add(video, "track")
        fill = round(100 * max(size[0] / source["width"], size[1] / source["height"]), 2)
        for n, span in enumerate(cuts, 1):
            e = item(track, f"v{n}", f"{name} {n}", span, source["seconds"])
            file(e, "recording", source, "recording.mp4", given)
            effect = _add(_add(e, "filter"), "effect")
            for tag, value in (("name", "Basic Motion"), ("effectid", "basic"), ("effectcategory", "motion"), ("effecttype", "motion"), ("mediatype", "video")):
                _add(effect, tag, value)
            p = _add(effect, "parameter")
            for tag, value in (("parameterid", "scale"), ("name", "Scale"), ("valuemin", 0), ("valuemax", 1000), ("value", fill)):
                _add(p, tag, value)
            links(e, n)
    track = _add(video, "track")
    e = item(track, "finished-v", "The finished clip", (0, at, 0, at), finished["seconds"], on=not has_picture)
    file(e, "finished", finished, "finished.mp4", given)
    audio = _add(media, "audio")
    for k in range(lanes if has_sound else 0):
        track = _add(audio, "track")
        for n, span in enumerate(cuts, 1):
            e = item(track, f"a{k + 1}-{n}", f"{name} {n}", span, source["seconds"])
            file(e, "recording", source, "recording.mp4", given)
            s = _add(e, "sourcetrack")
            _add(s, "mediatype", "audio")
            _add(s, "trackindex", k + 1)
            links(e, n)
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + ET.tostring(root, encoding="unicode") + "\n"


READ_ME = """Your clip for Premiere Pro, DaVinci Resolve and other editing programs

timeline.xml    every cut of the clip, on the recording (open or import this file)
recording.mp4   the part of the recording the clip was cut from, with {handles:.0f} extra seconds at both ends, as sharp as CLIPFORGE keeps it
captions.srt    the captions as text
finished.mp4    the finished clip; it is also on track 2, switched off, so you can compare

Premiere Pro:     File > Import > timeline.xml. If it asks where a file is, choose it in this folder.
DaVinci Resolve:  File > Import > Timeline > timeline.xml, then choose this folder when it asks for the media.
Captions:         drag captions.srt onto the timeline.

Not in the timeline: the moving picture that follows the speaker, zooms, effects, music and the look of the captions. They are
only in finished.mp4. The recording fills the picture and sits in the middle; move it where you want it.
"""


def build(db: Session, clip: Clip, work: Path) -> tuple[Path, str]:
    """(the zip, its name)."""
    from ..handlers.media_jobs import _source_paths
    from ..publishing.by_hand import filename

    render = db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done").order_by(Render.created_at.desc())).scalars().first()
    video = db.get(MediaAsset, render.video_asset_id) if render is not None and render.video_asset_id else None
    keep = [(float(a), float(b)) for a, b in ((render.edit_decisions or {}).get("kept_intervals") or [])] if render is not None else []
    if video is None or not keep:
        raise HandoverError("Finish the clip first; then it can go to another editing program.")
    storage = get_storage()
    finished = storage.local_path(video.storage_key)
    if not finished.is_file():
        raise HandoverError("The finished video is no longer stored. Make the clip again.")
    project = db.get(Project, clip.project_id)
    source = db.get(Source, clip.source_id or project.source_id)
    try:
        paths = _source_paths(source.id)
    except Exception as exc:
        raise HandoverError("The recording is no longer stored, so the cuts can't be handed over. The finished clip can be downloaded.") from exc
    work.mkdir(parents=True, exist_ok=True)
    first, last = min(a for a, _ in keep), max(b for _, b in keep)
    begins = _part(paths["mezzanine"], max(0.0, first - HANDLES_S), last + HANDLES_S, work / "recording.mp4")
    name = filename(clip.title or project.title, clip.rank).removesuffix(".mp4")
    info = _probe(finished)
    (work / "timeline.xml").write_text(timeline(name, keep, begins=begins, source=_probe(work / "recording.mp4"), finished=info, size=(info["width"], info["height"])), encoding="utf-8")
    (work / "READ ME.txt").write_text(READ_ME.format(handles=HANDLES_S), encoding="utf-8")
    package = next((p for p in db.query(OutputPackage).filter_by(clip_id=clip.id) if p.subtitle_asset_id), None)
    subtitle = db.get(MediaAsset, package.subtitle_asset_id) if package is not None else None
    out = work / f"{uuid.uuid4().hex}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for f in ("READ ME.txt", "timeline.xml", "recording.mp4"):
            z.write(work / f, f"{name}/{f}")
        z.write(finished, f"{name}/finished.mp4")
        if subtitle is not None and storage.local_path(subtitle.storage_key).is_file():
            z.write(storage.local_path(subtitle.storage_key), f"{name}/captions.srt")
    return out, f"{name}.zip"
