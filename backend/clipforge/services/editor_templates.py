"""Ready-made videos for the screens (0.12.0): what there is, how each one looks, making one from your files, and your own projects as templates."""

from __future__ import annotations

import copy
import functools
import itertools
import logging
import uuid
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from ..db.base import session_scope
from ..db.models import StudioProject
from ..studio import auto, document, ears, video_templates
from ..studio.compose import Composer
from . import editor
from .editor import EditorError
from .editor_tools import _faces

log = logging.getLogger(__name__)
#: Our own pictures in the samples.
_SAMPLES = ("mountains", "beach", "city", "desert", "forest", "sunset", "library", "space")
#: The moment (share of its length) that shows a template best; 0.36 for the others.
_BEST = {"beat_photos": 0.2, "album": 0.97, "wall": 0.95, "trailer": 0.95, "quiz": 0.68, "polaroids": 0.68, "birthday": 0.36, "days_left": 0.9, "thank_you": 0.5, "greeting": 0.9, "invitation": 0.2, "sale": 0.8, "product": 0.9, "hiring": 0.9, "review": 0.9,
         "property": 0.95, "quote": 0.9, "intro": 0.9, "end_screen": 0.6, "three_up": 0.5, "film_strip": 0.25, "highlights": 0.06, "velocity": 0.06, "my_day": 0.1, "travel": 0.15, "food": 0.12, "top_list": 0.36, "podcast": 0.7, "facts": 0.34, "steps": 0.5}


def _beats(path: Path) -> tuple[float, ...]:
    return _heard(str(path), path.stat().st_mtime_ns)


@functools.lru_cache(maxsize=64)
def _heard(path: str, _changed: int) -> tuple[float, ...]:
    return tuple(float(b) for b in ears.beats(Path(path), 0, 120)["beats"])


def catalog() -> list[dict[str, Any]]:
    return [{"key": t.key, "label": t.label, "group": t.group, "about": t.about, "least": t.least, "most": t.most, "good": t.good, "size": t.size, "music": t.music, "sound": t.sound,
             "fields": [{"key": k, "label": label, "example": example, "lines": "\n" in example} for k, label, example in t.fields]} for t in video_templates.TEMPLATES.values()]


def _known(key: str) -> video_templates.Template:
    if key not in video_templates.TEMPLATES:
        raise EditorError("That template doesn't exist.", code="not_found", status=404)
    return video_templates.TEMPLATES[key]


def _sample(key: str, tall: bool) -> dict[str, Any]:
    t = _known(key)
    w, h = (1080, 1920) if tall else (1920, 1080)
    first = sum(map(ord, key)) % len(_SAMPLES)
    names = [_SAMPLES[(first + i) % len(_SAMPLES)] for i in range(min(t.most, max(t.least, 5)))]
    files = [video_templates.File(f"background:{n}", "image", 1920, 1080) for n in names]
    return video_templates.make(key, video_templates.Ask(w, h, files, {k: v for k, _, v in t.fields}))


def preview(key: str, shape: str, *, moving: bool = False) -> Path:
    """How a template looks with sample words: one picture, or the whole of it in quick motion. Drawn once and kept."""
    tall = shape == "tall"
    size = (216, 384) if tall else (384, 216)
    out = editor.cache_dir() / "templates" / f"{_known(key).key}-{'tall' if tall else 'wide'}-v2.{'webp' if moving else 'jpg'}"
    if out.is_file():
        return out
    doc = _sample(key, tall)
    length = document.duration(doc)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f"{out.stem}.{uuid.uuid4().hex[:6]}.part{out.suffix}")
    with editor.sources() as src:
        c = Composer(doc, src, size)
        if moving:
            from PIL import Image

            n = min(60, max(24, round(length * 4)))
            frames = [Image.fromarray(np.ascontiguousarray(c.frame(length * (i + 0.5) / n)[..., :3])) for i in range(n)]
            frames[0].save(part, "WEBP", save_all=True, append_images=frames[1:], duration=max(90, round(length * 1000 / n * 0.6)), loop=0, quality=55, method=2)
        else:
            editor.save_image(c.frame(length * _BEST.get(key, 0.36)), part, quality=84)
    part.replace(out)
    return out


# ------------------------------------------------------------------ from your files
def _file(ctx: Any, asset: str, places: int, length: float) -> video_templates.File:
    """A file with what a template wants to know: its shape, where the face is, the good moments."""
    from .editor_smart import _best, _frames

    info = editor.about(asset)
    if info["type"] not in ("video", "image"):
        raise EditorError("Only photos and videos can go into the pictures of a template. Choose the song under Music.", code="kind")
    f = video_templates.File(asset, info["type"], int(info["width"] or 1080), int(info["height"] or 1920), float(info["duration"] or 0))
    if f.type == "video":
        f.moments = [t for t, _ in _best(editor.file_of(asset), info, max(1, places), length)] or [0.0]
        ctx.check()
        im = next((x for _, x in _frames(editor.file_of(asset), f.moments[0], min(f.duration, f.moments[0] + 0.6), 640, 2)), None)
    else:
        with editor.sources() as src:
            im = np.ascontiguousarray(src.image(asset)[..., :3])
    found = _faces(im) if im is not None else []
    f.face = max(found, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), default=None)
    return f


def _colour(files: list[video_templates.File]) -> str:
    """The colour for the words out of the first photo; the yellow everybody can read when there is none."""
    one = next((f for f in files if f.type == "image"), None)
    if one is None:
        return "#FFD400"
    with editor.sources() as src:
        return auto.accent_for(np.ascontiguousarray(src.image(one.asset)[..., :3]))


def make(ctx: Any, key: str, files: list[str] | None = None, words: dict[str, str] | None = None, w: int = 0, h: int = 0, music: str = "", accent: str = "", **_: Any) -> dict[str, Any]:
    """The finished project: {doc}. ``accent`` "auto" takes the colour out of the first photo."""
    t = _known(key)
    given = list(files or [])[: t.most]
    if len(given) < t.least:
        raise EditorError(f"This template needs {'one photo or video' if t.least == 1 else f'at least {t.least} photos or videos'}.", code="files", needs=t.least)
    if not (w and h):
        w, h = video_templates.SIZES[t.size]
    beats: list[float] = []
    if music:
        ctx.say(0.05, "Getting the music and its beat ready")
        beats = list(_beats(editor.file_of(music)))
        if len(beats) < 8:
            beats = []
        elif beats[0] > 0.3:
            beats = [0.0, *beats]
    ready = []
    for i, asset in enumerate(given):
        ctx.check()
        ctx.say(0.1 + 0.8 * i / len(given), f"Looking at your files ({i + 1} of {len(given)})")
        ready.append(_file(ctx, asset, 4 if len(given) < 5 else 2, 3.0))
    ctx.say(0.95, "Putting it together")
    said = {k: str((words or {}).get(k, "")) for k, _, _ in t.fields}
    colour = _colour(ready) if accent == "auto" else accent or "#FFD400"
    doc = video_templates.make(key, video_templates.Ask(int(w), int(h), ready, said, accent=colour, beats=beats, music=music))
    return {"doc": doc, "title": t.label, "duration": round(document.duration(doc), 2)}


# ------------------------------------------------------------------ your own projects as templates
#: What was drawn or measured on one certain picture and means nothing on another.
_ONLY_THERE = ("matte", "strokes", "rings", "retouch", "area", "stabilise", "corners")


def _places(doc: dict[str, Any]) -> list[str]:
    """The files of your own in it, in the order in which they are seen."""
    seen: dict[str, float] = {}
    for t in doc.get("tracks") or []:
        for i in t.get("items") or []:
            if i.get("type") in ("video", "image") and i.get("asset") and ":" not in i["asset"]:
                seen[i["asset"]] = min(seen.get(i["asset"], 1e9), float(i.get("start") or 0))
    return sorted(seen, key=lambda a: seen[a])


def _writing(doc: dict[str, Any]) -> list[dict[str, str]]:
    out, seen = [], set()
    for i in sorted((i for t in doc.get("tracks") or [] for i in t.get("items") or []), key=lambda i: float(i.get("start") or 0)):
        text = (i.get("text") or "").strip()
        if i.get("type") == "text" and text and i.get("group") != "captions" and not i.get("hidden") and text not in seen:
            seen.add(text)
            out.append({"key": i["id"], "text": " ".join(text.split())})
    return out[:24]


def mark(db: Session, studio_id: uuid.UUID, on: bool) -> StudioProject:
    row = editor.get(db, studio_id)
    if on and not _places(row.doc) and not _writing(row.doc):
        raise EditorError("There is nothing to exchange in this project yet: add a photo, a video or some words first.", code="nothing")
    row.info = {**(row.info or {}), "template": on}
    db.flush()
    return row


def mine(db: Session) -> list[dict[str, Any]]:
    from sqlalchemy import select

    rows = db.execute(select(StudioProject).where(StudioProject.kind.in_(("video", "picture"))).order_by(StudioProject.updated_at.desc()).limit(2000)).scalars()
    return [{**editor.describe(r), "places": len(_places(r.doc)), "texts": _writing(r.doc)} for r in rows if (r.info or {}).get("template")][:60]


def again(ctx: Any, project: str, files: list[str] | None = None, words: dict[str, str] | None = None, **_: Any) -> dict[str, Any]:
    """Your own project once more with other files and other words: {doc}. The project itself stays as it is."""
    with session_scope() as db:
        row = editor.get(db, uuid.UUID(str(project)))
        doc, title = copy.deepcopy(row.doc), row.title
    old = _places(doc)
    given = list(files or [])
    ready: dict[str, video_templates.File] = {}
    swap: dict[str, video_templates.File] = {}
    uses = {a: [i for t in doc["tracks"] for i in t["items"] if i.get("asset") == a and i["type"] in ("video", "image")] for a in old}
    for n, asset in enumerate(old):
        if n >= len(given):
            break  # fewer files than places: the others stay
        ctx.check()
        ctx.say(0.05 + 0.85 * n / max(1, len(old)), f"Looking at your files ({n + 1} of {min(len(given), len(old))})")
        if given[n] not in ready:
            ready[given[n]] = _file(ctx, given[n], len(uses[asset]), max((float(i["duration"]) for i in uses[asset]), default=2.0))
        swap[asset] = ready[given[n]]
    shapes = {a: _shape(a) for a in swap}
    for asset, f in swap.items():
        for k, it in enumerate(uses[asset]):
            _exchange(it, f, shapes[asset], k)
    _sound(doc, swap)
    new = {k: str(v).strip() for k, v in (words or {}).items()}
    before = {x["key"]: x["text"] for x in _writing(doc)}
    for i in (i for t in doc["tracks"] for i in t["items"]):
        if i.get("type") != "text":
            continue
        key = next((k for k, text in before.items() if text == " ".join((i.get("text") or "").split())), None)
        if key in new and new[key] != before[key]:
            i["text"], i["size"] = _fitted(i, new[key])
            i.pop("words", None)
            i["hidden"] = not new[key]
    return {"doc": document.clean(doc), "title": title, "duration": round(document.duration(doc), 2)}


def _shape(asset: str) -> tuple[int, int]:
    try:
        i = editor.about(asset)
        return int(i["width"] or 1), int(i["height"] or 1)
    except EditorError:  # the old file isn't there any more
        return 9, 16


def _exchange(it: dict[str, Any], f: video_templates.File, old: tuple[int, int], nth: int) -> None:
    """Another file in the same place, of the same size, for the same time."""
    c = it.get("crop") or {}
    was = old[0] * (1 - c.get("l", 0) - c.get("r", 0)) / max(1e-6, old[1] * (1 - c.get("t", 0) - c.get("b", 0)))
    whole = not c and it.get("fit", "cover") == "cover" and float(it.get("scale") or 1) >= 0.999
    for k in _ONLY_THERE:
        it.pop(k, None)
    it.pop("crop", None)
    if not whole:  # a picture in a frame: the new one is cut to the same shape, around the face when there is one
        now = f.w / f.h
        x, y = ((f.face[0] + f.face[2]) / 2, (f.face[1] + f.face[3]) / 2) if f.face else (0.5, 0.45)
        kw, kh = min(1.0, was / now), min(1.0, now / was)
        left, top = min(max(0.0, x - kw / 2), 1 - kw), min(max(0.0, y - kh * 0.45), 1 - kh)
        if kw < 0.999 or kh < 0.999:
            it["crop"] = {"l": round(left, 4), "r": round(1 - kw - left, 4), "t": round(top, 4), "b": round(1 - kh - top, 4)}
    if (it.get("mask") or {}).get("shape") == "area":
        it.pop("mask")
    was_video = it["type"] == "video"
    it |= {"asset": f.asset, "type": f.type}
    if f.type == "image":
        for k in ("in", "speed", "speed_curve", "volume", "reverse", "sound", "freeze"):
            it.pop(k, None)
        return
    if not was_video:
        it["volume"] = 0.0
    length = float(it["duration"])
    curve = it.get("speed_curve")
    speed = sum((y1 + y2) / 2 * (x2 - x1) for (x1, y1), (x2, y2) in itertools.pairwise(curve)) if curve else float(it.get("speed") or 1)
    if length * speed > f.duration:
        it.pop("speed_curve", None)
        it["speed"] = speed = max(0.1, f.duration / length)
    at = f.moments[nth % len(f.moments)] if f.moments else 0.0
    it["in"] = round(max(0.0, min(at, f.duration - length * speed - 0.05)), 3)


def _sound(doc: dict[str, Any], swap: dict[str, video_templates.File]) -> None:
    """Sound taken apart from an old video goes with the old video."""
    for t in doc["tracks"]:
        t["items"] = [i for i in t["items"] if not (i["type"] == "audio" and i.get("asset") in swap)]


def _fitted(it: dict[str, Any], text: str) -> tuple[str, float]:
    """New words in about the room the old ones had: as many lines, smaller letters if they are longer."""
    from ..studio import drawing

    rows = max(1, (it.get("text") or "").count("\n") + 1)
    words = text.split()
    if not words:
        return it.get("text") or "", it["size"]
    wide = [float(drawing.layout({**it, "width": 3, "text": w}, 100, 10 ** 6)[1]) for w in words]
    from ..studio.templates import _even

    lines = "\n".join(" ".join(words[i] for i in row) for row in _even(wide, 24.0, min(rows, len(words))))
    now, then = (float(drawing.layout({**it, "width": 3, "text": x}, 100, 10 ** 6)[1]) for x in (lines, it["text"]))
    return lines, round(float(it["size"]) * min(1.0, then / max(1.0, now)), 5) if now > then else it["size"]
