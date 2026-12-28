"""What the screens of the editor ask for besides the projects themselves (0.10.0): everything there is to choose from, one item alone,
following something in a video, the settings that suit a picture, a ready-made design with your words."""

from __future__ import annotations

import base64
import functools
import logging
import math
import threading
import uuid
from typing import Any

import cv2
import numpy as np
from sqlalchemy.orm import Session

from ..db.models import Clip, MediaAsset
from ..studio import auto, colour, document, effects, templates
from ..studio.compose import ASSETS, Composer, Missing, see_through
from . import editor
from .editor import EditorError

log = logging.getLogger(__name__)


@functools.lru_cache(maxsize=1)
def _fixed() -> dict[str, Any]:
    from ..media.music import MOODS
    from ..speech.caption_language import LANGUAGES, plain_name
    from ..studio.export import FORMATS, QUALITIES, SHORT_SIDES

    def pairs(d: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"key": k, "label": v if isinstance(v, str) else v[0], **({"group": v[1]} if not isinstance(v, str) and isinstance(v[1], str) else {})} for k, v in d.items()]

    def files(folder: str, kind: str, *ends: str) -> list[dict[str, str]]:
        return [{"asset": f"{kind}:{p.stem}", "label": p.stem.replace("_", " ").replace("emoji u", "").capitalize()} for p in sorted((ASSETS / folder).iterdir()) if p.suffix in ends]

    steps = 20
    return {
        "blends": pairs(document.BLENDS), "eases": [{"key": k, "label": v[0], "points": [round(document.ease(i / steps, k), 4) for i in range(steps + 1)]} for k, v in document.EASES.items()],
        "masks": pairs({k: v for k, v in document.MASKS.items() if k != "area"}), "lit": pairs(document.LIT), "shapes": pairs({k: v for k, v in document.SHAPES.items() if k != "free"}), "fits": pairs(document.FITS), "voices": pairs(document.VOICES), "retouch": pairs({k: v for k, v in document.RETOUCH.items() if k != "redeye"}),
        "speeds": [{"key": k, "label": v[0], "curve": v[1]} for k, v in document.SPEEDS.items()], "keyed": {k: list(v) for k, v in document.KEYED.items()},
        "effects": pairs(effects.EFFECTS), "transitions": pairs(effects.TRANSITIONS),
        # the poses as numbers, so that the player in the browser moves things the same way as the export
        "in": [{"key": k, "label": v[0], "words": v[1], "poses": [{a: round(float(b), 4) for a, b in effects.pose(k, i / steps).items()} for i in range(steps + 1)]} for k, v in effects.IN.items()],
        "loop": [{"key": k, "label": v, "poses": [{a: round(float(b), 4) for a, b in effects.loop_pose(k, i / 40, 1.0, 1.0).items()} for i in range(41)]} for k, v in effects.LOOP.items()],
        "sliders": [{"key": k, "label": v[0], "group": v[1], "min": v[2], "max": v[3]} for k, v in colour.SLIDERS.items()],
        "looks": [{"key": k, "label": v[0], "group": v[1], "settings": v[2]} for k, v in colour.LOOKS.items()],
        "colours": list(colour.COLOURS), "wheels": list(colour.WHEELS), "curves": list(colour.CURVES),
        "designs": [{"key": d.key, "label": d.label, "group": d.group, "about": d.about, "wants": d.wants, "words": list(d.words), "fields": [{"key": k, "label": label, "example": example, "lines": "\n" in example} for k, label, example in d.fields]} for d in templates.DESIGNS.values()],
        "sizes": [{"key": k, "w": w, "h": h} for k, (w, h) in templates.SIZES.items()],
        "qualities": [{"key": k, "label": v[0]} for k, v in QUALITIES.items()], "languages": sorted(({"key": k, "label": plain_name(k)} for k in LANGUAGES), key=lambda x: x["label"]), "formats": [{"key": k, "label": v[0], "picture": v[3]} for k, v in FORMATS.items()], "sides": [{"key": k, "label": v} for k, v in SHORT_SIDES.items()],
        "icons": files("icons", "icon", ".png"), "backgrounds": files("backgrounds", "background", ".jpg", ".png"), "loops": files("loops", "loop", ".mp4"), "sounds": files("sfx", "sfx", ".wav", ".ogg", ".mp3"),
        "music": [{"asset": f"music:{k}", "label": label, "about": about} for k, (label, about) in MOODS.items()],
    }


def options() -> dict[str, Any]:
    from ..vendor.autoclip import captions as vcaptions

    fonts = vcaptions.load_own_fonts()
    return {**_fixed(), "fonts": [{"key": k, "label": f[0], "own": k.startswith(vcaptions.OWN)} for k, f in sorted(fonts.items(), key=lambda f: (not f[0].startswith(vcaptions.OWN), f[1][0]))]}


# ------------------------------------------------------------------ pictures for the screen
def _coded(im: np.ndarray) -> str:
    if im.shape[2] == 4:
        ok, data = cv2.imencode(".webp", cv2.cvtColor(im, cv2.COLOR_RGBA2BGRA), [cv2.IMWRITE_WEBP_QUALITY, 90])
        kind = "webp"
    else:
        ok, data = cv2.imencode(".jpg", im[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 88])
        kind = "jpeg"
    if not ok:
        raise EditorError("The picture couldn't be made.")
    return f"data:image/{kind};base64,{base64.b64encode(data.tobytes()).decode()}"


def frame(key: str, doc: dict[str, Any], t: float, *, width: int, without: list[str] | None = None) -> dict[str, Any]:
    """The picture at ``t`` exactly as the export has it, and where every item stands in it."""
    doc = document.clean(doc)
    w = max(64, min(1920, width, doc["w"]))
    with editor.desk.at(key) as src:
        c = Composer(doc, src, (w, max(2, round(doc["h"] * w / doc["w"]))), lut=editor.find)
        im = (see_through(c, t, without=set(without or ())) if doc["background"]["type"] == "none" else c.frame(t, without=set(without) if without else None))
    return {"image": _coded(im), "boxes": {k: [round(x, 5) for x in v] for k, v in c.boxes.items()}, "t": t}


def sprite(key: str, doc: dict[str, Any], item_id: str, *, width: int, t: float | None = None) -> dict[str, Any]:
    """One item alone with nothing behind it."""
    doc = document.clean(doc)
    it = next((i for tr in doc["tracks"] for i in tr["items"] if i["id"] == item_id and i["type"] not in ("audio", "adjust")), None)
    if it is None:
        raise EditorError("That item isn't in the project any more.", code="not_found", status=404)
    w = max(64, min(1920, width, doc["w"]))
    if it["type"] == "video":  # the browser plays the video itself; it only needs the shape of its mask
        from ..studio import drawing

        if not it.get("mask") or it["mask"]["shape"] in ("person", "background"):
            return {"image": None}
        size = 360
        c = Composer(doc, editor.sources())
        info = editor.about(it["asset"])
        nw, nh = c._natural(it, int(info["width"] or 1), int(info["height"] or 1))
        k = size / max(nw, nh)
        a = (drawing.mask_of(it["mask"], max(2, round(nw * k)), max(2, round(nh * k))) * 255).astype(np.uint8)
        return {"image": _coded(np.dstack([np.full((*a.shape, 3), 255, np.uint8), a])), "mask": True}
    with editor.desk.at(key) as src:
        got = Composer(doc, src, (w, max(2, round(doc["h"] * w / doc["w"]))), lut=editor.find).sprite(it, it["duration"] / 2 if t is None else t)
    if got is None:
        return {"image": None}
    im, middle = got
    return {"image": _coded(im), "w": im.shape[1] / w, "h": im.shape[0] / max(2, round(doc["h"] * w / doc["w"])), "middle": [round(x, 5) for x in middle]}


# ------------------------------------------------------------------ colours that suit a picture
_face_lock = threading.Lock()


@functools.lru_cache(maxsize=1)
def _finder() -> Any:
    return auto._landmarker()


def _faces(im: np.ndarray) -> list[tuple[float, float, float, float]]:
    """The faces in a picture as shares of it, the largest first; none when the face model isn't there."""
    try:
        import mediapipe as mp

        k = min(1.0, 960 / max(im.shape[:2]))
        with _face_lock:
            return auto._face(_finder(), mp, cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im)[0]
    except Exception as exc:  # noqa: BLE001 - without faces the whole picture is looked at
        log.warning("Looking for faces failed: %s", exc)
        return []


def suggest(key: str, doc: dict[str, Any], item_id: str, t: float) -> dict[str, Any]:
    """ "Make it look good": the sliders a careful editor would move for this item, and why."""
    doc = document.clean(doc)
    it = next((i for tr in doc["tracks"] for i in tr["items"] if i["id"] == item_id and i["type"] in ("video", "image")), None)
    if it is None:
        raise EditorError("Choose a video or a picture first.", code="nothing")
    bare = {k: v for k, v in it.items() if k not in ("colour", "effects", "cutout", "chroma", "mask", "keyframes", "corners")}
    with editor.desk.at(key) as src:
        got = Composer(doc, src, (max(2, doc["w"] // 2), max(2, doc["h"] // 2)), lut=editor.find)._raw(bare, max(0.0, t), 1.0)
    if got is None:
        raise EditorError("There is no picture here.", code="nothing")
    im = np.ascontiguousarray(got[0][..., :3])
    settings, why = colour.suggest(im, _faces(im))
    return {"colour": colour.clean(settings) or {}, "why": why}


def read_colours(asset: str, t: float = 0.0) -> dict[str, Any]:
    """The main colours of a picture, for text and shapes that suit it."""
    path = editor.playable(asset)
    if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        im = cv2.imread(str(path))
    else:
        cap = cv2.VideoCapture(str(path))
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        _ok, im = cap.read()
        cap.release()
    if im is None:
        raise EditorError("There is no picture here.", code="nothing")
    small = cv2.resize(im, (80, 80), interpolation=cv2.INTER_AREA)[..., ::-1]
    flat = small.reshape(-1, 3).astype(np.float32)
    _, labels, centres = cv2.kmeans(flat, 6, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 2, cv2.KMEANS_PP_CENTERS)
    order = np.argsort(-np.bincount(labels.ravel(), minlength=6))
    return {"colours": ["#{:02X}{:02X}{:02X}".format(*(int(v) for v in centres[i])) for i in order], "accent": auto.accent_for(np.ascontiguousarray(small))}


# ------------------------------------------------------------------ follow something
class Shown:
    """Where a point of a video's file stands on the canvas at a moment of the item, and the other way round."""

    def __init__(self, doc: dict[str, Any], v: dict[str, Any], width: int, height: int):
        self.doc, self.v, self.c = doc, v, {"l": 0, "t": 0, "r": 0, "b": 0, **(v.get("crop") or {})}
        with editor.sources() as src:
            self.nw, self.nh = Composer(doc, src)._natural(v, width, height)

    def at(self, t: float) -> tuple[float, float, float, float, float]:
        v, doc = self.v, self.doc
        s = document.value(v, "scale", t, 1.0)
        return (document.value(v, "x", t, 0.5) * doc["w"], document.value(v, "y", t, 0.5) * doc["h"], self.nw * s * document.value(v, "stretch_x", t, 1.0) * (-1 if v.get("flip_h") else 1),
                self.nh * s * document.value(v, "stretch_y", t, 1.0) * (-1 if v.get("flip_v") else 1), math.radians(document.value(v, "rotate", t, 0.0)))

    def to_file(self, x: float, y: float, t: float) -> tuple[float, float]:
        (cx, cy, w, h, angle), c = self.at(t), self.c
        dx, dy = x * self.doc["w"] - cx, y * self.doc["h"] - cy
        u, r = (dx * math.cos(angle) + dy * math.sin(angle)) / w + 0.5, (-dx * math.sin(angle) + dy * math.cos(angle)) / h + 0.5
        return c["l"] + u * (1 - c["l"] - c["r"]), c["t"] + r * (1 - c["t"] - c["b"])

    def to_canvas(self, u: float, r: float, t: float) -> tuple[float, float]:
        (cx, cy, w, h, angle), c = self.at(t), self.c
        a, b = ((u - c["l"]) / (1 - c["l"] - c["r"]) - 0.5) * w, ((r - c["t"]) / (1 - c["t"] - c["b"]) - 0.5) * h
        return (cx + a * math.cos(angle) - b * math.sin(angle)) / self.doc["w"], (cy + a * math.sin(angle) + b * math.cos(angle)) / self.doc["h"]


def follow(doc: dict[str, Any], video_id: str, item_id: str, t: float, box: tuple[float, float, float, float], *, end: float | None = None, size: bool = True) -> dict[str, Any]:
    """Keyframes that keep ``item_id`` on what is in ``box`` (x, y, w, h as shares of the canvas) at ``t`` in the video ``video_id``."""
    from ..studio import motion

    doc = document.clean(doc)
    items = {i["id"]: i for tr in doc["tracks"] for i in tr["items"]}
    v, it = items.get(video_id), items.get(item_id)
    if v is None or v["type"] != "video" or it is None or it["type"] == "audio":
        raise EditorError("Choose the video and the thing that should follow it.", code="nothing")
    if v.get("reverse") or v.get("freeze"):
        raise EditorError("Following works in a video that plays forwards.", code="backwards")
    from ..media import ffmpeg_tools

    info = ffmpeg_tools.probe(editor.file_of(v["asset"]))
    where = Shown(doc, v, int(info.width or 1), int(info.height or 1))
    c, to_canvas = where.c, where.to_canvas
    first = max(t, v["start"], it["start"])
    last = min(v["start"] + v["duration"], it["start"] + it["duration"], end if end else math.inf, first + 120)
    if last - first < 0.2:
        raise EditorError("The two don't show at the same time here.", code="apart")
    here = first - v["start"]
    mx, my = where.to_file(box[0] + box[2] / 2, box[1] + box[3] / 2, here)
    _, _, w, h, _ = where.at(here)
    bw, bh = abs(box[2] * doc["w"] / w) * (1 - c["l"] - c["r"]), abs(box[3] * doc["h"] / h) * (1 - c["t"] - c["b"])
    a, b = document.source_time(v, here), document.source_time(v, last - v["start"])
    path = motion.follow(editor.file_of(v["asset"]), a, b, (mx - bw / 2, my - bh / 2, bw, bh))
    if len(path) < 3:
        raise EditorError("It can't be followed: there is too little to hold on to. Draw the box around something with clear edges.", code="lost")
    # from the seconds of the file back to those of the timeline
    grid = np.linspace(here, last - v["start"], max(3, int((last - first) * 30)))
    at = np.interp([p["t"] for p in path], [document.source_time(v, g) for g in grid], grid)
    x0, y0 = to_canvas(path[0]["x"], path[0]["y"], at[0])
    base = {k: document.value(it, k, first - it["start"], d) for k, d in (("x", 0.5), ("y", 0.5), ("scale", 1.0))}
    frames: dict[str, list[dict[str, Any]]] = {"x": [], "y": [], **({"scale": []} if size else {})}
    for p, s in zip(path, at, strict=True):
        x, y = to_canvas(p["x"], p["y"], float(s))
        when = round(float(s) + v["start"] - it["start"], 4)
        k = p["scale"] / path[0]["scale"] if size else 1.0
        frames["x"].append({"t": when, "v": round(x + (base["x"] - x0) * k, 5), "ease": "linear"})
        frames["y"].append({"t": when, "v": round(y + (base["y"] - y0) * k, 5), "ease": "linear"})
        if size:
            frames["scale"].append({"t": when, "v": round(base["scale"] * k, 5), "ease": "linear"})
    return {"keyframes": {k: _thin(f) for k, f in frames.items()}, "until": round(float(at[-1]) + v["start"], 3), "whole": bool(at[-1] + v["start"] > last - 0.3)}


def _thin(frames: list[dict[str, Any]], slack: float = 0.0012) -> list[dict[str, Any]]:
    """Fewer keyframes that say the same, so they can still be edited by hand."""
    if len(frames) < 3:
        return frames
    keep, stack = {0, len(frames) - 1}, [(0, len(frames) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        a, b = frames[i], frames[j]
        off = [abs(frames[k]["v"] - (a["v"] + (b["v"] - a["v"]) * (frames[k]["t"] - a["t"]) / max(1e-6, b["t"] - a["t"]))) for k in range(i + 1, j)]
        worst = int(np.argmax(off))
        if off[worst] > slack:
            m = i + 1 + worst
            keep.add(m)
            stack += [(i, m), (m, j)]
    return [frames[i] for i in sorted(keep)]


# ------------------------------------------------------------------ ready-made designs
def _photo(asset: str, sources: Any) -> templates.Photo:
    im = sources.image(asset)
    rgb = np.ascontiguousarray(im[..., :3])
    face = max(_faces(rgb), key=lambda f: (f[2] - f[0]) * (f[3] - f[1]), default=None)
    return templates.Photo(asset, im.shape[1], im.shape[0], face, person=auto.person_share(rgb, sources))


def design(key: str, *, w: int, h: int, headline: str, small: str = "", photos: list[str] | None = None, accent: str = "", font: str = "", more: dict[str, str] | None = None) -> dict[str, Any]:
    if key not in templates.DESIGNS:
        raise EditorError("That design doesn't exist.", code="not_found", status=404)
    d = templates.DESIGNS[key]
    with editor.sources() as src:
        try:
            found = [_photo(a, src) for a in (photos or [])[:4]]
        except (Missing, OSError, ValueError) as exc:
            raise EditorError("That picture can't be read.", code="picture") from exc
        colour_ = accent or (auto.accent_for(np.ascontiguousarray(src.image(found[0].asset)[..., :3])) if found else "#FFD400")
        return templates.make(key, templates.Ask(w, h, headline.strip() or d.words[0], small.strip() or ("" if headline.strip() else d.words[1]), photos=found, accent=colour_, more=more or {}, **({"font": font} if font else {})))


def design_preview(key: str, shape: str) -> Any:
    """What a design looks like, with sample words; drawn once and kept."""
    if key not in templates.DESIGNS:
        raise EditorError("That design doesn't exist.", code="not_found", status=404)
    w, h = (270, 480) if shape == "tall" else (480, 270)
    out = editor.cache_dir() / "designs" / f"{key}-{'tall' if shape == 'tall' else 'wide'}-v3.jpg"
    if not out.is_file():
        doc = design(key, w=w * 4, h=h * 4, headline="", photos=["background:mountains", "background:city", "background:beach", "background:desert"] if templates.DESIGNS[key].wants in ("two", "four") else ["background:mountains"])
        part = out.with_name(f"{out.stem}.{uuid.uuid4().hex[:6]}.part.jpg")
        with editor.sources() as src:
            editor.save_image(Composer(doc, src, (w, h)).frame(0.0), part, quality=86)
        part.replace(out)
    return out


def designs_for(db: Session, clip: Clip) -> dict[str, Any]:
    """The thumbnail of a clip as it is now, for its panel."""
    from sqlalchemy import select

    from ..db.models import StudioProject

    cover = (clip.features or {}).get("cover") or {}
    rows = {r.cover: r for r in db.execute(select(StudioProject).where(StudioProject.clip_id == clip.id, StudioProject.cover.is_not(None))).scalars()}
    out: dict[str, Any] = {"design": cover.get("design"), "headline": cover.get("headline") or "", "choice": cover.get("choice") or 0, "by_hand": bool(cover.get("by_hand"))}
    for shape in ("tall", "wide"):
        asset = db.get(MediaAsset, uuid.UUID(cover[shape])) if cover.get(shape) else None
        out[shape] = {"url": f"/api/media/{asset.id}", "asset_id": str(asset.id), "studio_id": str(rows[shape].id) if shape in rows else None} if asset is not None else None
    return out
