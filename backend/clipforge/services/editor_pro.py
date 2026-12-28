"""What only the large programs could do until 0.12.0: several things made one (and taken apart again), the same design for a pile of
photos or a list of names, drawings out of SVG files, a page for the print shop."""

from __future__ import annotations

import copy
import logging
import re
import subprocess
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..db.base import session_scope
from ..db.models import MediaAsset
from ..studio import document, export, vector
from ..studio.compose import Composer, apart_from_back, over, see_through
from . import editor, editor_templates
from .editor import EditorError

log = logging.getLogger(__name__)
MOST_JOINED_S = 600
MOST_PICTURES = 300


# ------------------------------------------------------------------ several things as one
def _chosen(doc: dict[str, Any], items: list[str]) -> tuple[dict[str, Any], float, float]:
    """Only these items, beginning at 0: (document, where they began, how long they are)."""
    want = set(items)
    out = {**doc, "tracks": [{**t, "items": [copy.deepcopy(i) for i in t["items"] if i["id"] in want and not i.get("hidden")]} for t in doc["tracks"] if not t.get("hidden")], "markers": []}
    out["tracks"] = [t for t in out["tracks"] if t["items"]]
    everything = [i for t in out["tracks"] for i in t["items"]]
    if len(everything) < 2:
        raise EditorError("Choose at least two things that are shown.", code="nothing")
    first = min(i["start"] for i in everything)
    for i in everything:
        i["start"] = round(i["start"] - first, 4)
    return out, first, document.duration(out)


def join(ctx: Any, doc: dict[str, Any], items: list[str], **_: Any) -> dict[str, Any]:
    """Several clips, words and shapes become one clip (in a picture: one layer). What they were made of is kept with it."""
    from .editor_smart import keep, keep_picture

    doc = document.clean(doc)
    part, first, long = _chosen(doc, items)
    if any(i["type"] == "adjust" for t in part["tracks"] for i in t["items"]) and all(i["type"] in ("adjust", "audio") for t in part["tracks"] for i in t["items"]):
        raise EditorError("Colour layers alone can't be made one: choose what they colour too.", code="nothing")
    kept = {"kind": doc["kind"], "w": doc["w"], "h": doc["h"], "fps": doc["fps"], "background": {"type": "none"}, "tracks": part["tracks"]}
    clear = {**part, "background": {"type": "none", "colour": "#000000", "blur": 0}, "master": {"volume": 1, "even": False}}
    names = [n for t in part["tracks"] for i in t["items"] if (n := i.get("name") or i.get("text"))]
    title = f"One of {sum(len(t['items']) for t in part['tracks'])}"
    if doc["kind"] == "picture":
        ctx.say(0.3, "Making one layer")
        with editor.sources() as src:
            im = see_through(Composer(clear, src, lut=editor.find))
        if not im[..., 3].any():
            raise EditorError("Nothing of this can be seen.", code="nothing")
        asset = keep_picture(im, title)
        _remember(asset, kept)
        return {"item": {"type": "image", "asset": asset, "x": 0.5, "y": 0.5, "scale": 1, "fit": "cover", "name": title}, "names": names[:6]}
    if long > MOST_JOINED_S:
        raise EditorError("That is more than ten minutes. Choose a shorter part.", code="long")
    seen = any(t["type"] == "visual" for t in part["tracks"])
    tmp = editor.cache_dir() / f"join-{uuid.uuid4().hex}"
    tmp.mkdir(parents=True)
    try:
        if not seen:
            out = tmp / "one.wav"
            export.video(clear, editor.sources, out, kind="wav", progress=ctx.say, stop=_stop(ctx))
            asset = keep(out, "studio", "audio/wav", seconds=long, filename=title)
            _remember(asset, kept)
            return {"item": {"type": "audio", "asset": asset, "start": first, "duration": long, "in": 0, "name": title}, "names": names[:6]}
        wav = tmp / "sound.wav"
        with editor.sources() as src:
            sound = export.mix(clear, src, wav, run=_ffmpeg)
        out, matte, empty = _render(ctx, clear, long, tmp, wav if sound else None)
        if empty:
            raise EditorError("Nothing of this can be seen.", code="nothing")
        size = {"width": doc["w"], "height": doc["h"], "seconds": long}
        asset = keep(out, "studio", "video/mp4", filename=title, **size)
        _remember(asset, kept)
        item = {"type": "video", "asset": asset, "start": first, "duration": long, "in": 0, "x": 0.5, "y": 0.5, "scale": 1, "fit": "cover", "volume": 1, "name": title}
        if matte is not None:
            item |= {"matte": {"asset": keep(matte, "studio", "video/mp4", filename="Cut-out", **size), "start": 0, "end": long, "exact": True}, "cutout": "object"}
        if not sound:
            item["muted"] = True
        return {"item": item, "names": names[:6]}
    finally:
        for f in tmp.glob("*"):
            f.unlink(missing_ok=True)
        tmp.rmdir()


def _stop(ctx: Any):
    def stop() -> bool:
        ctx.check()
        return False
    return stop


def _ffmpeg(args: list[str]) -> None:
    done = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args], capture_output=True, text=True, timeout=1800, check=False)
    if done.returncode:
        raise RuntimeError(done.stderr[-400:])


def _remember(asset: str, doc: dict[str, Any]) -> None:
    with session_scope() as db:
        row = db.get(MediaAsset, uuid.UUID(asset))
        row.info = {**(row.info or {}), "made_of": doc}


def _writer(out: Path, w: int, h: int, fps: int, form: str, crf: int, sound: Path | None = None) -> subprocess.Popen:
    colours = ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"] if form == "rgb24" else ["-pix_fmt", "yuv420p"]
    return subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", form, "-s", f"{w}x{h}", "-r", str(fps), "-i", "-", *(["-i", str(sound), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "256k"] if sound else []),
                             *colours, "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-g", str(fps), "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)


def _render(ctx: Any, doc: dict[str, Any], long: float, tmp: Path, sound: Path | None) -> tuple[Path, Path | None, bool]:
    """The pictures, and how see-through they are: (video, black-and-white video or None when it is solid everywhere, nothing to be seen)."""
    w, h, fps = doc["w"], doc["h"], doc["fps"]
    out, matte = tmp / "one.mp4", tmp / "matte.mp4"
    count = max(1, round(long * fps))
    solid, empty = True, True
    a, b = _writer(out, w, h, fps, "rgb24", 15, sound), _writer(matte, w, h, fps, "gray", 14)
    try:
        # over black and over white at the same time, each with its own open files
        with editor.sources() as src, editor.sources() as other, ThreadPoolExecutor(1) as beside:
            c, white = Composer(doc, src, (w, h), lut=editor.find), Composer(doc, other, (w, h), lut=editor.find)
            for n in range(count):
                if n % 5 == 0:
                    ctx.check()
                    ctx.say(0.05 + 0.9 * n / count, f"Making one clip: {n * 100 // count} %")
                second = beside.submit(over, white, n / fps, 255)
                im = apart_from_back(over(c, n / fps, 0), second.result())
                alpha = im[..., 3]
                solid, empty = solid and int(alpha.min()) >= 250, empty and not alpha.any()
                a.stdin.write(_spread(im).tobytes())
                b.stdin.write(alpha.tobytes())
        for p in (a, b):
            p.stdin.close()
            if p.wait(timeout=600):
                raise EditorError("The clip couldn't be written. Is the disk full?", code="join")
    except BaseException:
        for p in (a, b):
            p.kill()
            p.wait()
        raise
    return out, None if solid else matte, empty


def _spread(im: np.ndarray) -> np.ndarray:
    """The colours carried a little over their edge: video stores colour coarsely, and black next to it would leave a dark rim."""
    alpha = im[..., 3]
    if int(alpha.min()) >= 250:
        return np.ascontiguousarray(im[..., :3])
    h, w = alpha.shape
    small = (max(2, w // 8), max(2, h // 8))
    k = alpha.astype(np.float32) / 255
    a = cv2.resize(k, small, interpolation=cv2.INTER_AREA)
    c = cv2.resize(im[..., :3].astype(np.float32) * k[..., None], small, interpolation=cv2.INTER_AREA)
    a, c = cv2.blur(a, (5, 5)), cv2.blur(c, (5, 5))
    far = cv2.resize(c / np.maximum(a, 1e-3)[..., None], (w, h), interpolation=cv2.INTER_LINEAR)
    return np.where((alpha > 20)[..., None], im[..., :3], np.clip(far, 0, 255).astype(np.uint8))


def apart(_ctx: Any, asset: str, **_: Any) -> dict[str, Any]:
    """What a joined clip was made of: {tracks}, beginning at 0."""
    with session_scope() as db:
        row = db.get(MediaAsset, uuid.UUID(asset)) if ":" not in asset else None
        made = (row.info or {}).get("made_of") if row is not None else None
    if not isinstance(made, dict):
        raise EditorError("This isn't made of several things.", code="nothing")
    return {"tracks": document.clean(made)["tracks"]}


# ------------------------------------------------------------------ the same for many
def many(ctx: Any, doc: dict[str, Any], item: str, files: list[str] | None = None, lines: list[str] | None = None, how: str = "jpg", **_: Any) -> dict[str, Any]:
    """This picture once for every photo (``item`` is a photo) or for every line (``item`` is words): all of them in a ZIP."""
    from .editor_smart import cutout, keep

    doc = document.clean(doc)
    if doc["kind"] != "picture":
        raise EditorError("This works with pictures.", code="kind")
    it = next((i for t in doc["tracks"] for i in t["items"] if i["id"] == item), None)
    if it is None or it["type"] not in ("image", "text"):
        raise EditorError("Choose the photo or the words that shall be different in every picture.", code="nothing")
    words = it["type"] == "text"
    given = [x.strip() for x in lines or [] if x.strip()] if words else list(files or [])
    if not given:
        raise EditorError("Write one line for every picture." if words else "Add the photos first.", code="nothing")
    if len(given) > MOST_PICTURES:
        raise EditorError(f"At most {MOST_PICTURES} pictures at once.", code="long")
    how = how if how in ("jpg", "png") else "jpg"
    if doc["background"]["type"] == "none":
        how = "png"
    was = None if words else editor_templates._shape(it["asset"])
    out = editor.cache_dir() / f"many-{uuid.uuid4().hex}.zip"
    names: set[str] = set()
    failed: list[str] = []
    made, first = 0, None
    try:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
            for n, one in enumerate(given):
                ctx.check()
                ctx.say(0.02 + 0.95 * n / len(given), f"Picture {n + 1} of {len(given)}")
                mine = copy.deepcopy(doc)
                here = next(i for t in mine["tracks"] for i in t["items"] if i["id"] == item)
                label = one
                try:
                    if words:
                        here["text"], here["size"] = editor_templates._fitted(here, one)
                    else:
                        label = _file_name(one)
                        f = editor_templates._file(ctx, one, 1, 2.0)
                        cut = here.get("cutout")
                        editor_templates._exchange(here, f, was, 0)
                        if cut:
                            here["cutout"] = cut
                            if cut == "object":
                                cutout(ctx, one)
                    im = _drawn(document.clean(mine), how)
                except (EditorError, OSError, ValueError, cv2.error) as exc:
                    log.warning("One of many pictures wasn't made: %s", exc)
                    failed.append(str(label)[:80])
                    continue
                part = out.with_name(f"{out.stem}-{n}.{how}")
                try:
                    editor.save_image(im, part)
                    z.write(part, _one_of(label, how, names))
                    first = first or part.read_bytes()
                finally:
                    part.unlink(missing_ok=True)
                made += 1
        if not made:
            raise EditorError("None of these pictures could be made. Are they photos (JPG, PNG, WebP)?", code="nothing")
        asset = keep(out, "studio", "application/zip", filename=f"{made} pictures.zip")
    finally:
        out.unlink(missing_ok=True)
    return {"asset": asset, "made": made, "failed": failed[:50], "url": f"/api/media/{asset}"}


def _drawn(doc: dict[str, Any], how: str) -> np.ndarray:
    with editor.sources() as src:
        c = Composer(doc, src, lut=editor.find)
        return see_through(c) if how == "png" and doc["background"]["type"] == "none" else c.frame(0.0)


def _file_name(asset: str) -> str:
    if ":" in asset:
        return asset.split(":", 1)[1]
    with session_scope() as db:
        row = db.get(MediaAsset, uuid.UUID(asset))
        return Path(str((row.info or {}).get("filename") or "picture")).stem if row is not None else "picture"


def _one_of(label: str, how: str, taken: set[str]) -> str:
    """A file name every computer accepts, and none of them twice."""
    base = " ".join(re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", label).split())[:80].strip(" .") or "picture"
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)", base):
        base = f"{base}_"
    name, n = base, 2
    while name.lower() in taken:
        name, n = f"{base} {n}", n + 1
    taken.add(name.lower())
    return f"{name}.{how}"


# ------------------------------------------------------------------ drawings and print
def open_svg(data: bytes, w: int, h: int) -> dict[str, Any]:
    """An SVG file as shapes for a picture of this size."""
    try:
        d = vector.read(data)
    except vector.BadFile as exc:
        raise EditorError(str(exc), code="svg") from exc
    return {"items": [i for one in vector.items(d, w, h) if (i := document.item(one)) is not None], "left_out": d.left_out}


def save_pdf(studio_id: uuid.UUID, *, paper: str = "a4", edge: bool = True) -> dict[str, Any]:
    """The picture as a page for the print shop."""
    from ..studio import print_pdf
    from .editor_smart import keep

    with session_scope() as db:
        row = editor.get(db, studio_id)
        doc, title = document.clean(row.doc), row.title
    if doc["kind"] != "picture":
        raise EditorError("Only a picture can be printed.", code="kind")
    mm = print_pdf.size_mm(doc["w"], doc["h"], paper if paper in print_pdf.PAPERS else "a4")
    k = min(print_pdf.DPI / 25.4 * mm[0] / doc["w"], (24e6 / (doc["w"] * doc["h"])) ** 0.5)  # words and shapes are drawn anew in this size, photos keep what they have
    size = (max(2, round(doc["w"] * k)), max(2, round(doc["h"] * k)))
    if doc["background"]["type"] == "none":
        doc["background"] = {"type": "colour", "colour": "#FFFFFF", "blur": 0}
    with editor.desk.at(str(studio_id)) as src:
        im = Composer(doc, src, size, lut=editor.find).frame(0.0)
    out = editor.cache_dir() / f"print-{uuid.uuid4().hex}.pdf"
    try:
        print_pdf.save(im, out, mm, edge=3.0 if edge else 0.0, title=title)
        name = editor.file_name(title, "pdf")
        asset = keep(out, "picture", "application/pdf", filename=name)
    finally:
        out.unlink(missing_ok=True)
    dpi = round(size[0] / mm[0] * 25.4)
    return {"asset_id": asset, "url": f"/api/media/{asset}", "filename": name, "posts": 0, "cover": None, "print": {"mm": [round(mm[0], 1), round(mm[1], 1)], "dpi": dpi, "edge": 3 if edge else 0}}


JOBS = {"join": join, "apart": apart, "many": many}
