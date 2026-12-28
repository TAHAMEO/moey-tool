"""One click in the editor (0.11.0): what the big buttons do. Each gives back something ordinary (a mask, keyframes, a new file, items for
the timeline), so nothing is final: undo takes it back and everything can be changed by hand.

Quick things answer at once (``select``, ``straighten``, ``spoken``…); the rest runs as the job ``editor.smart`` with what is being done in words."""

from __future__ import annotations

import logging
import math
import re
import subprocess
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from sqlalchemy import select as query

from ..db.base import session_scope
from ..db.models import MediaAsset
from ..storage import asset_present, get_storage, sha256_file
from ..studio import document, drawing, ears, smart
from ..studio.compose import Composer
from . import editor, editor_templates
from .editor import EditorError
from .editor_tools import Shown, _faces, _thin

log = logging.getLogger(__name__)
Say = Callable[[float, str], None]


class Ctx:
    """What a job may say and when it has to stop."""

    def __init__(self, say: Say | None = None, check: Callable[[], None] | None = None):
        self.say, self.check = say or (lambda _p, _label: None), check or (lambda: None)

    def fetch(self, what: str) -> None:
        def tell(p: float, label: str) -> None:
            self.check()
            self.say(0.02 + 0.4 * p, label)
        if not smart.ready(what):
            smart.fetch(what, tell)


# ------------------------------------------------------------------ files made here
def keep(path: Path, kind: str, mime: str, *, width: int | None = None, height: int | None = None, seconds: float | None = None, **info: Any) -> str:
    """A finished file into the store; its id."""
    key = f"studio/made/{uuid.uuid4()}{path.suffix}"
    sha = sha256_file(path)
    size = get_storage().put_file(path, key, move=True)
    with session_scope() as db:
        row = MediaAsset(kind=kind, storage_key=key, mime=mime, size_bytes=size, sha256=sha, width=width, height=height, duration_s=seconds, info=info)
        db.add(row)
        db.flush()
        return str(row.id)


def keep_picture(im: np.ndarray, name: str = "", kind: str = "studio") -> str:
    clear = im.shape[2] == 4 and int(im[..., 3].min()) < 255
    tmp = editor.cache_dir() / f"made-{uuid.uuid4().hex}{'.png' if clear else '.jpg'}"
    editor.save_image(im if clear else im[..., :3], tmp, quality=96)
    return keep(tmp, kind, "image/png" if clear else "image/jpeg", width=im.shape[1], height=im.shape[0], filename=name or "Picture")


def _photo(asset: str) -> np.ndarray:
    with editor.sources() as src:
        try:
            return src.image(asset)
        except (OSError, ValueError) as exc:
            raise EditorError("Choose a photo first.", code="picture") from exc


def _item(doc: dict[str, Any], item_id: str, *kinds: str) -> dict[str, Any]:
    it = next((i for tr in doc["tracks"] for i in tr["items"] if i["id"] == item_id and i["type"] in kinds), None)
    if it is None:
        raise EditorError("Choose a video first." if kinds == ("video",) else "Choose a photo first." if kinds == ("image",) else "Choose something on the timeline first.", code="nothing")
    return it


def _name(asset: str) -> str:
    with session_scope() as db:
        row = db.get(MediaAsset, uuid.UUID(asset)) if ":" not in asset else None
        return str(((row.info or {}).get("filename") if row else "") or "")


# ------------------------------------------------------------------ selecting (at once)
def select(asset: str, how: str, *, x: float = 0.5, y: float = 0.5, tolerance: float = 25, joined: bool = True, line: list[list[float]] | None = None, size: float = 0.05, before: list[Any] | None = None, mode: str = "new") -> dict[str, Any]:
    """An outline around what was meant: clicked on, the same colour, inside a line drawn by hand, or what the photo is about.
    ``mode``: a new selection, or added to / taken off the one there is."""
    im = np.ascontiguousarray(_photo(asset)[..., :3])
    h, w = im.shape[:2]
    if how == "object":
        with editor.sources() as src:
            got = smart.pick(im, x, y, src.person(("select", asset), im))
    elif how == "colour":
        got = smart.wand(im, x, y, tolerance, joined=joined)
    elif how in ("lasso", "box"):
        got = drawing.selected([p for p in [line or []] if len(p) >= 3], w, h)
    elif how == "paint":
        got = drawing.brush(document._strokes([{"points": line or [], "size": size, "soft": 0}]), w, h)
    elif how == "main":
        with editor.sources() as src:
            got = src.matte(asset).astype(np.float32) / 255
    elif how == "person":
        with editor.sources() as src:
            who = src.person(("select", asset), im)
        got = np.zeros((h, w), np.float32) if who is None else who
    elif how == "turn":
        got, mode = 1 - drawing.selected(document._rings(before), w, h), "new"
    elif how in ("grow", "shrink"):
        r = max(2, round(min(h, w) * 0.006))
        brush = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))
        got, mode = (cv2.dilate if how == "grow" else cv2.erode)(cv2.copyMakeBorder(drawing.selected(document._rings(before), w, h), 1, 1, 1, 1, cv2.BORDER_REPLICATE), brush)[1:-1, 1:-1], "new"
    else:
        raise EditorError("There is no such way of selecting.", code="how")
    if mode != "new" and before:
        old = drawing.selected(document._rings(before), w, h)
        got = np.maximum(old, got) if mode == "add" else np.minimum(old, 1 - got)
    rings = smart.rings(got)
    return {"rings": rings, "share": round(float((got > 0.5).mean()), 4), "found": bool(rings)}


def straighten(asset: str, crop: dict[str, float] | None = None) -> dict[str, Any]:
    """The turn that puts the horizon flat, and how much larger the photo has to be so that no corner is empty."""
    im = np.ascontiguousarray(Composer._cropped(_photo(asset), crop)[..., :3])
    turn = smart.tilt(im)
    h, w = im.shape[:2]
    a = math.radians(abs(turn))
    return {"rotate": turn, "scale": round(max(math.cos(a) + h / w * math.sin(a), math.cos(a) + w / h * math.sin(a)), 4)}


def red_eyes(asset: str) -> dict[str, Any]:
    im = np.ascontiguousarray(_photo(asset)[..., :3])
    faces = _faces(im) or _every_face(im)
    return {"marks": smart.red_eyes(im, faces), "faces": len(faces)}


# ------------------------------------------------------------------ photos (jobs)
def cutout(ctx: Ctx, asset: str, **_: Any) -> dict[str, Any]:
    """Get the cut-out ready; the item only needs ``cutout: object`` after that."""
    ctx.fetch("cutout")
    ctx.say(0.6, "Cutting it out")
    with editor.sources() as src:
        share = float((src.matte(asset) > 127).mean())
    if share < 0.003:
        raise EditorError("Nothing stands out from the background here. Select it by clicking on it instead.", code="nothing")
    return {"share": round(share, 3)}


def erase(ctx: Ctx, asset: str, rings: list[Any] | None = None, strokes: list[Any] | None = None, **_: Any) -> dict[str, Any]:
    """The photo without what was selected or painted over."""
    ctx.fetch("erase")
    im = _photo(asset)
    h, w = im.shape[:2]
    mask = drawing.selected(document._rings(rings), w, h)
    if marks := document._strokes(strokes):
        mask = np.maximum(mask, drawing.brush(marks, w, h))
    if float(mask.max(initial=0)) < 0.3:
        raise EditorError("Select what should go first.", code="nothing")
    ctx.say(0.5, "Taking it out")

    def say(p: float) -> None:
        ctx.check()
        ctx.say(0.5 + 0.45 * p, "Filling in what is behind it")
    try:
        out = smart.erase(np.ascontiguousarray(im[..., :3]), mask, say)
    except ValueError as exc:
        raise EditorError(str(exc), code="too_much") from exc
    return {"asset": keep_picture(np.dstack([out, im[..., 3]]), _name(asset))}


def larger(ctx: Ctx, asset: str, times: float = 2, **_: Any) -> dict[str, Any]:
    ctx.fetch("larger")
    im = _photo(asset)

    def say(p: float) -> None:
        ctx.check()
        ctx.say(0.45 + 0.5 * p, "Making it sharper" if times <= 1 else "Making it larger and sharper")
    try:
        out = smart.larger(im, max(1.0, min(4.0, float(times))), say=say)
    except ValueError as exc:
        raise EditorError(str(exc), code="too_large") from exc
    return {"asset": keep_picture(out, _name(asset)), "width": out.shape[1], "height": out.shape[0]}


# ------------------------------------------------------------------ anything out of a video
MATTE_FPS, MATTE_SIDE = 10, 640


def matte(ctx: Ctx, asset: str, start: float, end: float, x: float | None = None, y: float | None = None, t: float | None = None, **_: Any) -> dict[str, Any]:
    """Cut something out of a video: what was clicked on (it is followed through the video), or without a click what the video is about.
    The cut-out is a small black-and-white video that goes with the item."""
    what = "cutout" if x is None or y is None else "select"
    ctx.fetch(what)
    path, info = editor.file_of(asset), editor.about(asset)
    if info["type"] != "video":
        raise EditorError("Choose a video first.", code="nothing")
    start, end = max(0.0, start), min(end, float(info["duration"]))
    if end - start > (90 if what == "cutout" else 300):
        raise EditorError("That is a long piece. Cut the part you need out first (at most a minute and a half)." if what == "cutout" else "That is a long piece (at most five minutes). Cut the part you need out first.", code="long")
    way: list[dict[str, float]] = []
    if what == "select":
        from ..studio import motion

        ctx.say(0.42, "Finding it in every picture")
        at = min(max(t if t is not None else start, start), end - 0.05)
        shot = next((im for _, im in _frames(path, at, at + 0.3, 720, 10)), None)
        if shot is None:
            raise EditorError("There is no picture here.", code="nothing")
        box = _around(smart.pick(shot, x, y), x, y)
        way = motion.follow(path, at, end, box, fps=15)
        if at - start > 0.15:
            way = [*_backwards(path, start, at, box), *way]
        if not way:
            way = [{"t": at, "x": x, "y": y, "scale": 1.0}]
        off = (x - (box[0] + box[2] / 2), y - (box[1] + box[3] / 2))
    w, h = _small(info, MATTE_SIDE)
    out = editor.cache_dir() / f"matte-{uuid.uuid4().hex}.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", str(MATTE_FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-g", "10", str(out)], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    count, last, seen = max(1, round((end - start) * MATTE_FPS)), None, []
    try:
        for n, (at, im) in enumerate(_frames(path, start, end, 960 if what == "cutout" else 720, MATTE_FPS)):
            ctx.check()
            if what == "cutout":
                a = cv2.resize(smart.rough(im), (w, h), interpolation=cv2.INTER_AREA)
            else:
                here = min(way, key=lambda q: abs(q["t"] - at))
                a = cv2.resize(smart.pick(im, min(0.995, max(0.005, here["x"] + off[0] * here["scale"])), min(0.995, max(0.005, here["y"] + off[1] * here["scale"]))), (w, h), interpolation=cv2.INTER_AREA)
                share = float((a > 0.5).mean())
                if last is not None and seen and not 0.45 < (share + 1e-4) / (float(np.median(seen[-8:])) + 1e-4) < 2.2:
                    a = last  # it slipped for a moment: the last good one is closer to the truth
                else:
                    seen.append(share)
            if last is not None:  # calmer edges
                a = 0.75 * a + 0.25 * last
            last = a.astype(np.float32)
            p.stdin.write((np.clip(a, 0, 1) * 255).astype(np.uint8).tobytes())
            ctx.say(0.45 + 0.5 * min(1.0, (n + 1) / count), f"Cutting it out of every picture: {min(100, (n + 1) * 100 // count)} %")
        p.stdin.close()
        if p.wait(timeout=60) or last is None:
            raise EditorError("It couldn't be cut out of this video.", code="matte")
    except BaseException:
        p.kill()
        p.wait()
        out.unlink(missing_ok=True)
        raise
    return {"matte": {"asset": keep(out, "studio", "video/mp4", width=w, height=h, seconds=end - start, filename="Cut-out"), "start": round(start, 4), "end": round(end, 4)}, "clicked": what == "select"}


def _small(info: dict[str, Any], side: int) -> tuple[int, int]:
    k = min(1.0, side / max(info["width"], info["height"]))
    return max(2, round(info["width"] * k / 2) * 2), max(2, round(info["height"] * k / 2) * 2)


def _frames(path: Path, start: float, end: float, side: int, fps: float):
    from ..media import ffmpeg_tools

    info = ffmpeg_tools.probe(path)
    w, h = _small({"width": info.width or 2, "height": info.height or 2}, side)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{start:.4f}", "-t", f"{max(0.1, end - start):.4f}", "-i", str(path), "-an", "-vf", f"fps={fps}:start_time=0:round=down,scale={w}:{h}:flags=area,{ffmpeg_tools.normal_light(info.hdr)}format=rgb24", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    n = 0
    try:
        while len(raw := p.stdout.read(w * h * 3)) == w * h * 3:
            yield start + n / fps, np.frombuffer(raw, np.uint8).reshape(h, w, 3)
            n += 1
    finally:
        p.kill()
        p.stdout.close()
        p.wait()


def _around(mask: np.ndarray, x: float, y: float) -> tuple[float, float, float, float]:
    ys, xs = np.nonzero(mask > 0.5)
    if len(xs) < 20:
        return max(0.0, x - 0.05), max(0.0, y - 0.05), 0.1, 0.1
    h, w = mask.shape
    x0, x1, y0, y1 = np.percentile(xs, 2) / w, np.percentile(xs, 98) / w, np.percentile(ys, 2) / h, np.percentile(ys, 98) / h
    return float(x0), float(y0), max(0.02, float(x1 - x0)), max(0.02, float(y1 - y0))


def _backwards(path: Path, start: float, at: float, box: tuple[float, float, float, float]) -> list[dict[str, float]]:
    """Follow something towards the beginning: that piece of the video, turned round."""
    from ..studio import motion

    tmp = editor.cache_dir() / f"back-{uuid.uuid4().hex}.mp4"
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-ss", f"{start:.3f}", "-t", f"{at - start:.3f}", "-i", str(path), "-an", "-vf", "fps=15,scale='if(gt(iw,ih),640,-2)':'if(gt(iw,ih),-2,640)',reverse", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(tmp)], check=False, timeout=300)
        if not tmp.is_file():
            return []
        return [{**p, "t": at - p["t"]} for p in reversed(motion.follow(tmp, 0, at - start, box, fps=15))]
    finally:
        tmp.unlink(missing_ok=True)


# ------------------------------------------------------------------ faces: hide them, keep them in the picture
def _every_face(im: np.ndarray, near: list[tuple[float, float, float, float]] | None = None, levels: tuple[float, ...] = (1, 0.5, 0.25, 0.125)) -> list[tuple[float, float, float, float]]:
    try:
        return smart.every_face(im, near, levels)
    except Exception as exc:  # noqa: BLE001 - without the model the simpler way is still there
        log.warning("Looking for every face failed: %s", exc)
        return _faces(im)


def _faces_along(ctx: Ctx, it: dict[str, Any], fps: float, label: str) -> list[tuple[float, list[tuple[float, float, float, float]]]]:
    """[(second of the item, faces)]. The item's own times; the video may be sped up or run backwards."""
    if it.get("freeze"):
        return []
    path = editor.file_of(it["asset"])
    ends = [document.source_time(it, 0), document.source_time(it, it["duration"])]
    a, b = min(ends), max(ends)
    grid = np.linspace(0, it["duration"], max(3, int(it["duration"] * 30)))
    there = np.array([document.source_time(it, g) for g in grid])
    order = np.argsort(there, kind="stable")
    out, every = [], max(1, round(fps / 2))
    last: list[tuple[float, float, float, float]] = []
    for n, (at, im) in enumerate(_frames(path, a, b, 960, fps)):
        ctx.check()
        # twice a second the whole picture, in between only where faces were
        last = _every_face(im, None, (1, 0.5, 0.25)) if n % every == 0 else _every_face(im, last) if last else []
        out.append((float(np.interp(at, there[order], grid[order])), last))
        ctx.say(0.05 + 0.85 * min(1.0, (at - a) / max(0.1, b - a)), label)
    return sorted(out, key=lambda o: o[0])


def hide_faces(ctx: Ctx, doc: dict[str, Any], item: str, how: str = "pixelate", **_: Any) -> dict[str, Any]:
    """A layer over every face that goes along with it: [items]. Each can be moved, stretched or thrown away by hand."""
    doc = document.clean(doc)
    it = _item(doc, item, "video", "image")
    if it["type"] == "image":
        found = [(0.0, _every_face(np.ascontiguousarray(_photo(it["asset"])[..., :3])))]
        h, w = _photo(it["asset"]).shape[:2]
    elif it.get("freeze"):  # a still out of the video
        still = next((im for _, im in _frames(editor.file_of(it["asset"]), max(0.0, document.source_time(it, 0)), max(0.0, document.source_time(it, 0)) + 0.5, 1920, 10)), None)
        found = [(0.0, _every_face(still))] if still is not None else []
        info = editor.about(it["asset"])
        w, h = int(info["width"] or 1), int(info["height"] or 1)
    else:
        found = _faces_along(ctx, it, 10, "Finding every face")
        info = editor.about(it["asset"])
        w, h = int(info["width"] or 1), int(info["height"] or 1)
    tracks: list[list[tuple[float, tuple[float, float, float, float]]]] = []
    for at, faces in found:
        free = [tr for tr in tracks if at - tr[-1][0] < 0.8]
        for f in faces:
            mid, size = np.array([(f[0] + f[2]) / 2, (f[1] + f[3]) / 2]), f[2] - f[0]
            best = min(free, key=lambda tr: float(np.hypot(*(np.array([(tr[-1][1][0] + tr[-1][1][2]) / 2, (tr[-1][1][1] + tr[-1][1][3]) / 2]) - mid))), default=None)
            if best is not None:
                b = best[-1][1]
                if np.hypot((b[0] + b[2]) / 2 - mid[0], (b[1] + b[3]) / 2 - mid[1]) < 1.1 * max(size, b[2] - b[0]) + 0.25 * (at - best[-1][0]):
                    best.append((at, f))
                    free = [tr for tr in free if tr is not best]
                    continue
            tracks.append([(at, f)])
    tracks = [tr for tr in tracks if it["type"] == "image" or it.get("freeze") or len(tr) >= 3]
    if not tracks:
        raise EditorError("No face was found here. Put a shape or the “Pixels” effect over it by hand and let it follow.", code="no_face")
    where = Shown(doc, it, w, h)
    items = []
    group = document.new_id()
    for n, tr in enumerate(tracks[:40]):
        first, last = max(0.0, tr[0][0] - 0.5), min(it["duration"], tr[-1][0] + 0.5) if not it.get("freeze") else it["duration"]
        moves: dict[str, list[dict[str, Any]]] = {"mask_x": [], "mask_y": [], "mask_w": [], "mask_h": []}
        for at, (x0, y0, x1, y1) in tr:
            fw, fh = (x1 - x0) * 1.5, (y1 - y0) * 1.75  # what is found goes from the brows to the chin
            cx, cy = where.to_canvas((x0 + x1) / 2, (y0 + y1) / 2 - (y1 - y0) * 0.12, at)
            _, _, sw, sh, _ = where.at(at)
            c = where.c
            for k, v in (("mask_x", cx), ("mask_y", cy), ("mask_w", fw * abs(sw) / (1 - c["l"] - c["r"]) / doc["w"]), ("mask_h", fh * abs(sh) / (1 - c["t"] - c["b"]) / doc["h"])):
                moves[k].append({"t": round(max(0.0, at - first), 4), "v": round(float(v), 5), "ease": "linear"})
        one = {"id": document.new_id(), "type": "adjust", "name": f"Hidden face {n + 1}", "group": group, "start": round(it["start"] + first, 4), "duration": round(max(0.1, last - first), 4),
               "effects": [{"type": "pixelate", "amount": 62}] if how == "pixelate" else [], **({"blur": 100, "effects": [{"type": "pixelate", "amount": 25}]} if how == "blur" else {}),
               "mask": {"shape": "ellipse", "x": moves["mask_x"][0]["v"], "y": moves["mask_y"][0]["v"], "w": moves["mask_w"][0]["v"], "h": moves["mask_h"][0]["v"], "feather": 0.012}}
        if len(tr) > 1:
            one["keyframes"] = {k: _thin(v, 0.003) for k, v in moves.items()}
        if how == "blur":
            one["colour"] = {"blur": 90}
        items.append(document.item(one, picture=doc["kind"] == "picture"))
    return {"items": items, "faces": len(items)}


def reframe(ctx: Ctx, doc: dict[str, Any], items: list[str], w: int, h: int, **_: Any) -> dict[str, Any]:
    """Another shape (9:16, 1:1…) with the people still in it: for each video the size and the keyframes that hold the face in the middle."""
    doc = document.clean({**doc, "w": w, "h": h})
    out = {}
    for n, item_id in enumerate(items[:200]):
        it = _item(doc, item_id, "video", "image")
        info = editor.about(it["asset"])
        part = Ctx(lambda p, label, n=n: ctx.say((n + p) / len(items[:200]), label), ctx.check)
        c = {"l": 0, "t": 0, "r": 0, "b": 0, **(it.get("crop") or {})}
        cw, ch = info["width"] * (1 - c["l"] - c["r"]), info["height"] * (1 - c["t"] - c["b"])
        k = max(doc["w"] / cw, doc["h"] / ch)
        room = (max(0.0, (cw * k / doc["w"] - 1) / 2), max(0.0, (ch * k / doc["h"] - 1) / 2))
        seen = [(0.0, _every_face(np.ascontiguousarray(_photo(it["asset"])[..., :3])))] if it["type"] == "image" else _faces_along(part, it, 5, "Looking where the people are")
        cuts = [] if it["type"] == "image" or it.get("freeze") else [c for c in _cuts_of(it) if 0 < c < it["duration"]]
        side = 0 if room[0] >= room[1] else 1

        def middle(f: tuple[float, float, float, float], side: int = side, c: dict[str, float] = c) -> float:
            u = (f[0] + f[2]) / 2 if side == 0 else (f[1] + f[3]) / 2
            return (u - (c["l"], c["t"])[side]) / (1 - (c["l"] + c["r"], c["t"] + c["b"])[side])
        limit, size = room[side], (cw * k / doc["w"], ch * k / doc["h"])[side]
        frames: list[dict[str, Any]] = []
        for a, b in zip([0.0, *cuts], [*cuts, it["duration"] + 1], strict=True):
            here = [(t, max(f, key=lambda q: (q[2] - q[0]) * (q[3] - q[1]))) for t, f in seen if a <= t < b and f]
            if not here:
                frames.append({"t": round(a, 3), "v": 0.5, "ease": "hold"})
                continue
            line = [(t, max(0.5 - limit, min(0.5 + limit, 0.5 - (middle(f) - 0.5) * size))) for t, f in here]
            values = [v for _, v in line]
            smooth = [float(np.median(values[max(0, i - 2):i + 3])) for i in range(len(values))]
            at = float(np.median(smooth[:5]))
            frames.append({"t": round(a, 3), "v": round(at, 4), "ease": "hold"})
            since = None
            for i, (t, _) in enumerate(line):
                if abs(smooth[i] - at) > 0.09:
                    since = i if since is None else since
                    if t - line[since][0] >= 0.5:  # it stays there: the camera goes along, calmly
                        goal, begin = float(np.median(smooth[since:i + 1])), max(line[since][0], frames[-1]["t"] + 0.05)
                        frames += [{"t": round(begin, 3), "v": round(at, 4), "ease": "smooth"}, {"t": round(begin + 0.7, 3), "v": round(goal, 4), "ease": "hold"}]
                        at, since = goal, None
                else:
                    since = None
        clean: list[dict[str, Any]] = []
        for f in frames:
            while clean and f["t"] <= clean[-1]["t"]:
                clean.pop()
            clean.append(f)
        prop = "xy"[side]
        steady = max(f["v"] for f in clean) - min(f["v"] for f in clean) < 0.004
        out[item_id] = {"fit": "cover", "scale": 1, "x": 0.5, "y": 0.5, prop: clean[0]["v"], "keyframes": {} if steady or it["type"] == "image" else {prop: clean}, "faces": any(f for _, f in seen)}
    return {"items": out, "w": doc["w"], "h": doc["h"]}


def _cuts_of(it: dict[str, Any]) -> list[float]:
    """Seconds into the item where its video changes to another shot."""
    a, b = sorted((document.source_time(it, 0), document.source_time(it, it["duration"])))
    grid = np.linspace(0, it["duration"], max(3, int(it["duration"] * 60)))
    there = np.array([document.source_time(it, g) for g in grid])
    order = np.argsort(there, kind="stable")
    return sorted(round(float(np.interp(c, there[order], grid[order])), 3) for c in _shots(editor.file_of(it["asset"]), a, b))


def _shots(path: Path, start: float, end: float, check: Callable[[], None] | None = None) -> list[float]:
    """The first picture of every new shot, to the picture. Colours and edges both have to change, so a flash or a hand isn't a cut."""
    from ..media import ffmpeg_tools

    fps = min(30.0, float(ffmpeg_tools.probe(path).fps or 30))
    scores, times, last = [], [], None
    for t, im in _frames(path, start, end, 192, fps):
        if check and len(scores) % 300 == 0:
            check()
        hsv = cv2.cvtColor(im, cv2.COLOR_RGB2HSV)
        hist = np.concatenate([np.histogram(part[..., c], bins=n, range=(0, top))[0] for part in np.array_split(hsv, 3) for c, n, top in ((0, 12, 180), (1, 8, 256), (2, 12, 256))]).astype(np.float32) / (im.shape[0] * im.shape[1])
        tiny = cv2.resize(hsv, (24, 24), interpolation=cv2.INTER_AREA).astype(np.float32)
        if last is not None:
            scores.append(0.5 * float(np.abs(hist - last[0]).sum()) / 3 + float(np.abs(tiny - last[1])[..., 1:].mean()) / 90)
            times.append(t)
        last = (hist, tiny)
    out: list[float] = []
    s = np.array(scores)
    for i, v in enumerate(s):
        near = np.concatenate([s[max(0, i - 12):i], s[i + 1:i + 13]])
        if v > 0.30 and v == s[max(0, i - 3):i + 4].max() and v > 3.2 * (float(np.median(near)) if len(near) else 0) + 0.12 and (not out or times[i] - out[-1] > 0.3) and times[i] - start > 0.15:
            out.append(round(times[i], 4))
    return out


def shots(ctx: Ctx, asset: str, start: float, end: float, **_: Any) -> dict[str, Any]:
    ctx.say(0.2, "Looking for the cuts")
    return {"cuts": _shots(editor.file_of(asset), start, end, ctx.check)}


# ------------------------------------------------------------------ sound
def separate(ctx: Ctx, asset: str, start: float, end: float, **_: Any) -> dict[str, Any]:
    """The voice and the music of a sound as two files."""
    ctx.fetch("separate")
    path = editor.file_of(asset)
    if not editor.about(asset)["has_audio"]:
        raise EditorError("This file has no sound.", code="no_sound")
    voice, music = (editor.cache_dir() / f"apart-{uuid.uuid4().hex}.m4a" for _ in range(2))

    def say(p: float) -> None:
        ctx.check()
        ctx.say(0.45 + 0.5 * p, "Taking voice and music apart")
    try:
        if not ears.separate(path, start, end - start, voice, music, say):
            raise EditorError("This part has no sound.", code="no_sound")
        name = Path(_name(asset)).stem
        return {"voice": keep(voice, "studio", "audio/mp4", seconds=end - start, filename=f"{name} voice"), "music": keep(music, "studio", "audio/mp4", seconds=end - start, filename=f"{name} music"), "start": start}
    finally:
        voice.unlink(missing_ok=True)
        music.unlink(missing_ok=True)


def beats(ctx: Ctx, asset: str, start: float = 0.0, end: float | None = None, **_: Any) -> dict[str, Any]:
    ctx.say(0.2, "Listening for the beat")
    got = ears.beats(editor.file_of(asset), start, end - start if end else None)
    if not got["beats"]:
        raise EditorError("No beat was found in this sound.", code="no_beat")
    return got


def fit_song(ctx: Ctx, asset: str, seconds: float, **_: Any) -> dict[str, Any]:
    """The song, longer or shorter, so that it lasts as long as the video and still ends as a song does."""
    if not editor.about(asset)["has_audio"]:
        raise EditorError("This file has no sound.", code="no_sound")
    out = editor.cache_dir() / f"fit-{uuid.uuid4().hex}.m4a"
    try:
        ctx.say(0.2, "Listening for places that sound alike")
        got = ears.fit(editor.file_of(asset), max(2.0, min(1200.0, float(seconds))), out)
        ctx.check()
        return {"asset": keep(out, "studio", "audio/mp4", seconds=got["seconds"], filename=f"{Path(_name(asset)).stem} ({round(got['seconds'])} s)"), "seconds": got["seconds"], "jumps": got["jumps"]}
    finally:
        out.unlink(missing_ok=True)


def line_up(ctx: Ctx, one: str, two: str, **_: Any) -> dict[str, Any]:
    """How two recordings of the same moment lie to each other, by their sound."""
    ctx.say(0.2, "Comparing the two sounds")
    for a in (one, two):
        if not editor.about(a)["has_audio"]:
            raise EditorError("Both need sound to be lined up.", code="no_sound")
    seconds, sure = ears.lag(editor.file_of(one), editor.file_of(two))
    if sure < 0.2:
        raise EditorError("The two don't sound like the same moment, so they can't be lined up by their sound.", code="different")
    return {"offset": seconds, "sure": sure}


def speak(ctx: Ctx, text: str, voice: str = "en_female", speed: float = 1.0, **_: Any) -> dict[str, Any]:
    """Words read aloud, as a sound for the timeline."""
    from ..speech import tts

    text = text.strip()
    if not text:
        raise EditorError("Write what should be said first.", code="empty")
    if voice not in tts.VOICES:
        raise EditorError("There is no such voice.", code="not_found", status=404)
    v = tts.VOICES[voice]
    ctx.say(0.1, "Getting the voice ready, only this once" if not tts.ready(v) else "Reading it aloud")
    try:
        audio, rate = tts.speak(text[:5000], v, speed=max(0.5, min(2.0, speed)))
    except tts.SpeechUnavailable as exc:
        raise EditorError(str(exc), code="voice", status=503) from exc
    out = editor.cache_dir() / f"said-{uuid.uuid4().hex}.wav"
    out.write_bytes(tts.wav(audio, rate))
    seconds = len(audio) / rate
    return {"asset": keep(out, "upload", "audio/wav", seconds=seconds, filename=f"{text[:40]}.wav", validated=True), "duration": round(seconds, 3)}


# ------------------------------------------------------------------ words
def spoken(words: list[dict[str, Any]], language: str = "") -> dict[str, Any]:
    """What a careful editor would cut out of a talk: "um" and "uh", and sentences that were begun again."""
    from ..media import retakes, speech

    words = [{"text": str(w.get("text") or ""), "start": float(w["start"]), "end": float(w["end"])} for w in words[:60000]]
    tagged = speech.tag_fillers(words, language or None)
    sounds = [i for i, w in enumerate(tagged) if w.get("filler") == "hesitation"]
    maybe = [i for i, w in enumerate(tagged) if w.get("filler") == "discourse"]
    again = []
    for cut in retakes.find(words):
        inside = [i for i, w in enumerate(words) if w["start"] >= cut["start"] - 0.02 and w["end"] <= cut["end"] + 0.02]
        if inside:
            again.append({"words": inside, "why": cut["why"]})
    return {"um": sounds, "maybe": maybe, "again": again}


def translate(ctx: Ctx, lines: list[str], language: str, **_: Any) -> dict[str, Any]:
    from ..speech import caption_language, offline_translate
    from ..speech.narration import CantTranslate, Line

    if language not in caption_language.LANGUAGES:
        raise EditorError("That language isn't there.", code="not_found", status=404)
    said = [Line(0.0, 0.0, " ".join(str(x).split())) for x in lines[:2000]]
    full = [x for x in said if x.text]
    source, by = offline_translate.language_of(" ".join(x.text for x in full)), ""
    ctx.say(0.1, f"Translating into {caption_language.plain_name(language)}")
    try:
        for n in range(0, len(full), 24):
            ctx.check()
            by = caption_language.translate(full[n:n + 24], language, source=source, say=lambda p, label: ctx.say(0.02 + 0.08 * p, label), check=ctx.check)
            ctx.say(0.1 + 0.85 * min(1.0, (n + 24) / len(full)), f"Translating into {caption_language.plain_name(language)}")
    except CantTranslate as exc:
        raise EditorError(str(exc), code="no_model", status=409) from exc
    own = by == offline_translate.NAME
    return {"lines": [x.translated if x.text else "" for x in said], "free": own, "check": [x.translated for x in full if own and offline_translate.doubtful(x.text, x.translated)][:20]}


# ------------------------------------------------------------------ a video out of many
def montage(ctx: Ctx, files: list[str], music: str = "", seconds: float = 30.0, **_: Any) -> dict[str, Any]:
    """The best moments of these videos and photos, cut on the beat of a song: [items] and the length."""
    known = [(a, editor.about(a)) for a in files[:60]]
    seen = [(a, i) for a, i in known if i["type"] in ("video", "image")]
    if not seen:
        raise EditorError("Choose some videos or photos first.", code="nothing")
    seconds = max(3.0, min(600.0, seconds))
    if music:
        ctx.say(0.05, "Listening for the beat")
        rhythm = ears.beats(editor.file_of(music), 0, seconds + 5)
        row = [b for b in rhythm["beats"] if b < seconds + 0.01]
    else:
        row = []
    if len(row) < 4:
        row = [n * 0.55 for n in range(int(seconds / 0.55) + 1)]
    gap = float(np.median(np.diff(row)))
    step = max(1, round(1.15 / gap))
    slots = [0.0]
    n = next((i for i, b in enumerate(row) if b >= 0.5), 0)
    while n < len(row):
        if row[n] - slots[-1] >= 0.45:
            slots.append(row[n])
        # quick in the middle, a little calmer at the start and the end
        n += step * (2 if len(slots) <= 2 or row[n] > seconds * 0.88 else 1)
    if seconds - slots[-1] > 0.4:
        slots.append(min(seconds, slots[-1] + 3))
    lengths = np.diff(slots)
    want = math.ceil(len(lengths) / len(seen)) + 1
    pool: list[list[tuple[float, str, dict[str, Any], float]]] = []
    for i, (asset, info) in enumerate(seen):
        ctx.check()
        ctx.say(0.1 + 0.8 * i / len(seen), f"Finding the best moments ({i + 1} of {len(seen)})")
        pool.append([(0.0, asset, info, 0.0)] if info["type"] == "image" else [(s, asset, info, t) for t, s in _best(editor.file_of(asset), info, want, float(max(lengths, default=2)))])
    items, at, turn = [], 0.0, 0
    used = [0] * len(pool)
    for length in lengths:
        tries = 0
        while tries < len(pool) and used[turn % len(pool)] >= len(pool[turn % len(pool)]):
            turn, tries = turn + 1, tries + 1
        if tries >= len(pool):
            used = [0] * len(pool)
        k = turn % len(pool)
        _, asset, info, t = pool[k][min(used[k], len(pool[k]) - 1)]
        used[k] += 1
        turn += 1
        one = {"id": document.new_id(), "type": info["type"], "asset": asset, "start": round(at, 4), "duration": round(float(length), 4), "fit": "cover"}
        if info["type"] == "video":
            one |= {"in": round(max(0.0, min(t, info["duration"] - float(length))), 3), "volume": 0}
        else:
            up = len(items) % 2 == 0
            one["keyframes"] = {"scale": [{"t": 0, "v": 1.0 if up else 1.12, "ease": "linear"}, {"t": round(float(length), 3), "v": 1.12 if up else 1.0, "ease": "linear"}]}
        items.append(one)
        at += float(length)
    return {"items": items, "duration": round(at, 3), "beats": [round(b, 3) for b in slots[1:-1]]}


def _best(path: Path, info: dict[str, Any], most: int, length: float) -> list[tuple[float, float]]:
    """[(second, how good)]: sharp, well lit, something moves (but the camera isn't thrown about), people if there are any."""
    total = float(info["duration"])
    fps = max(0.5, min(4.0, 160 / max(1.0, total)))
    rows, last = [], None
    for t, im in _frames(path, 0, total, 320, fps):
        g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
        sharp = min(1.0, math.log10(max(1.0, cv2.Laplacian(g, cv2.CV_64F).var())) / 3)
        light = 1 - min(1.0, abs(float(g.mean()) - 120) / 120)
        rich = min(1.0, float(im.std()) / 62)
        moving = 0.0 if last is None else float(cv2.absdiff(g, last).mean())
        last = g
        rows.append((t, 0.4 * sharp + 0.15 * light + 0.15 * rich + 0.3 * math.exp(-((moving - 14) / 13) ** 2)))
    if not rows:
        return [(0.0, 0.0)]
    n = max(1, round(length * fps))
    s = np.array([r[1] for r in rows])
    mean = np.convolve(s, np.ones(n) / n, "valid") if len(s) > n else np.array([s.mean()])
    out: list[tuple[float, float]] = []
    for i in np.argsort(-mean):
        t = rows[int(i)][0]
        if all(abs(t - o[0]) >= length * 1.1 for o in out):
            out.append((t, float(mean[i])))
        if len(out) >= most:
            break
    return out


# ------------------------------------------------------------------ Photoshop files
def open_psd(data: bytes, name: str) -> dict[str, Any]:
    """A PSD as a picture project with its layers: the document."""
    from ..studio import psd

    tmp = editor.cache_dir() / f"psd-{uuid.uuid4().hex}.psd"
    tmp.write_bytes(data)
    try:
        w, h, layers = psd.read(tmp)
    except psd.BadFile as exc:
        raise EditorError(str(exc), code="psd") from exc
    except (ValueError, IndexError, OverflowError, MemoryError, __import__("struct").error, __import__("zlib").error) as exc:
        log.warning("A Photoshop file couldn't be read: %s", exc)
        raise EditorError("This Photoshop file can't be read. Save it again in Photoshop (8 bit, RGB) and try once more.", code="psd") from exc
    finally:
        tmp.unlink(missing_ok=True)
    items = []
    for n, layer in enumerate(layers[: document.MAX_ITEMS]):
        im, x, y = layer.im, layer.x, layer.y
        x0, y0, x1, y1 = max(0, x), max(0, y), min(w, x + im.shape[1]), min(h, y + im.shape[0])
        if x1 <= x0 or y1 <= y0:
            continue
        im = np.ascontiguousarray(im[y0 - y:y1 - y, x0 - x:x1 - x])
        if not im[..., 3].any():
            continue
        iw, ih = im.shape[1], im.shape[0]
        fit = max(w / iw, h / ih)  # "cover": how large it is at scale 1
        items.append({"id": document.new_id(), "type": "image", "asset": keep_picture(im, layer.name), "name": layer.name or f"Layer {n + 1}", "x": (x0 + iw / 2) / w, "y": (y0 + ih / 2) / h, "scale": 1 / fit, "fit": "cover",
                      "opacity": layer.opacity, "blend": layer.blend, **({"hidden": True} if layer.hidden else {}), **({"letters": _letters(layer.words, iw, ih, w, h)} if layer.words else {})})
    if not items:
        raise EditorError("There is no picture in this Photoshop file.", code="psd")
    return {"kind": "picture", "w": w, "h": h, "background": {"type": "colour", "colour": "#FFFFFF"}, "tracks": [{"type": "visual", "name": "Layers", "items": items}]}


#: Which of our fonts comes closest to one we don't have.
_LIKE = (("impact", "passion"), ("helvetica", "inter"), ("arial", "inter"), ("myriad", "inter"), ("futura", "outfit"), ("gotham", "montserrat"), ("proxima", "montserrat"), ("avenir", "outfit"), ("times", "dm_serif"), ("georgia", "dm_serif"),
         ("garamond", "dm_serif"), ("minion", "dm_serif"), ("playfair", "dm_serif"), ("didot", "dm_serif"), ("bodoni", "dm_serif"), ("serif", "dm_serif"), ("rockwell", "alfa_slab"), ("slab", "alfa_slab"), ("script", "caveat_brush"),
         ("brush", "caveat_brush"), ("hand", "caveat_brush"), ("marker", "permanent_marker"), ("mono", "courier"))


def _letters(words: Any, wide: int, high: int, W: int, H: int) -> dict[str, Any]:
    """The words of a Photoshop layer as ours, as large as they were there."""
    from ..vendor.autoclip import captions

    fonts = captions.load_own_fonts()
    plain = re.sub(r"[^a-z]", "", words.font.lower())
    names = sorted(((re.sub(r"[^a-z]", "", (v[0] if k.startswith(captions.OWN) else k).lower()), k) for k, v in fonts.items()), key=lambda n: -len(n[0]))
    font = next((k for n, k in names if n and n in plain), None) or next((k for n, k in _LIKE if n in plain), "inter")
    it = {"type": "text", "text": words.text, "font": font, "size": 0.1, "align": words.align, "width": 3, "fill": {"colour": words.colour}}
    im = drawing.text_picture(document.item(it, picture=True), W, H, 1.0, None)
    ys, xs = np.nonzero(im[..., 3] > 20)
    if len(xs):
        it["size"] = round(0.1 * min(wide / max(1, np.ptp(xs) + 1), 1.4 * high / max(1, np.ptp(ys) + 1)), 5)
    return {k: v for k, v in it.items() if k != "type"}


def save_psd(studio_id: uuid.UUID) -> dict[str, Any]:
    """The picture as a PSD: every layer on its own, as it looks (words and shapes become pixels)."""
    from ..studio import psd

    with session_scope() as db:
        row = editor.get(db, studio_id)
        doc, title = document.clean(row.doc), row.title
    if doc["kind"] != "picture":
        raise EditorError("Only a picture can be saved for Photoshop.", code="kind")
    layers = []
    with editor.desk.at(str(studio_id)) as src:
        c = Composer(doc, src, lut=editor.find)
        whole = c.frame(0.0)
        ground = c._ground(0.0)
        if doc["background"]["type"] != "none":
            layers.append(psd.Layer("Background", 0, 0, np.dstack([ground, np.full(ground.shape[:2], 255, np.uint8)])))
        below = ground.copy()
        for tr in doc["tracks"]:
            for it in tr["items"]:
                if tr.get("hidden"):
                    it = {**it, "hidden": True}
                if it["type"] == "adjust":  # what it does to everything under it, as pixels
                    if it.get("hidden"):
                        continue
                    done = c._place(below.copy(), it, 0.0)
                    changed = (done != below).any(2)
                    layers.append(psd.Layer(it.get("name") or "Colours", 0, 0, np.dstack([done, changed.astype(np.uint8) * 255])))
                    below = done
                    continue
                if not it.get("hidden"):
                    below = c._place(below, it, 0.0)
                got = _alone(c, it)
                if got is not None:
                    im, x, y = got
                    layers.append(psd.Layer(it.get("name") or (it.get("text") or it["type"]).replace("\n", " ").replace("*", "")[:40], x, y, im, it.get("opacity", 1.0), it["blend"], bool(it.get("hidden"))))
    out = editor.cache_dir() / f"save-{uuid.uuid4().hex}.psd"
    psd.write(out, doc["w"], doc["h"], layers, whole)
    asset = keep(out, "picture", "image/vnd.adobe.photoshop", width=doc["w"], height=doc["h"], filename=editor.file_name(title, "psd"), name=title)
    return {"asset_id": asset, "url": f"/api/media/{asset}", "filename": editor.file_name(title, "psd"), "layers": len(layers)}


def _alone(c: Composer, it: dict[str, Any]) -> tuple[np.ndarray, int, int] | None:
    """One layer turned and in its place, with its shadow and outline, on nothing."""
    parts = c._laid(it, 0.0, {"dx": 0.0, "dy": 0.0, "scale": 1.0, "angle": 0.0, "opacity": 1.0})
    if not parts:
        return None
    x0, y0, im, al, soft, fat = parts
    rgb, a = im.astype(np.float32), al[..., None]
    for under, key in ((fat, "outline"), (soft, "shadow")):
        if under is not None:
            b = under[..., None]
            whole = a + b * (1 - a)
            rgb = np.where(whole > 1e-4, (rgb * a + np.array(drawing.rgb(it[key]["colour"]), np.float32) * b * (1 - a)) / np.maximum(whole, 1e-4), rgb)
            a = whole
    return np.dstack([np.clip(rgb, 0, 255).astype(np.uint8), (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)]), x0, y0


# ------------------------------------------------------------------ all of them by name
JOBS: dict[str, Callable[..., dict[str, Any]]] = {"cutout": cutout, "erase": erase, "larger": larger, "matte": matte, "hide_faces": hide_faces, "reframe": reframe, "shots": shots, "separate": separate, "beats": beats, "fit_song": fit_song, "line_up": line_up,
                                                  "speak": speak, "translate": translate, "montage": montage, "template": editor_templates.make, "again": editor_templates.again}


def _more() -> None:
    from . import editor_check, editor_pro

    JOBS.update(editor_pro.JOBS | editor_check.JOBS)


_more()


def known_file(asset: str) -> bool:
    """Whether a file is there (used before a job is made for it)."""
    if re.match(r"(?:icon|background|loop|sfx|music):", asset):
        return True
    with session_scope() as db:
        row = db.execute(query(MediaAsset).where(MediaAsset.id == uuid.UUID(asset))).scalar_one_or_none()
        return row is not None and asset_present(row)
