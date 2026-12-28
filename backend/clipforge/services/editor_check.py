"""“Look it over” (0.12.0): the mistakes that are only noticed after a video is posted, found before, each with its remedy: words cut off at
the edge or under the buttons of the apps, too small, too short or hard to read; holes; music over the voice; blurry photos.

The words are judged by what is really drawn (the same drawing as in the export), not by their settings."""

from __future__ import annotations

import copy
import re
from typing import Any

import numpy as np

from ..studio import document, drawing
from ..studio.compose import Composer
from . import editor
from .editor import EditorError

#: What YouTube, TikTok and Instagram lay over an upright video: their title and buttons.
TOP, BOTTOM, RIGHT = 0.05, 0.80, 0.86
MOST = 40
#: Letters lower than this share of the picture's longer side can't be read on a phone.
LEAST_HEIGHT = 0.019
_LINES = ("lit", "said")


def _light(rgb: np.ndarray) -> np.ndarray:
    v = rgb.astype(np.float32) / 255
    v = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    return v @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def contrast(with_it: np.ndarray, without: np.ndarray) -> float:
    """How well something stands out from what is around it: 1 = not at all, 21 = black on white. Measured at the edges of what it adds:
    an outline or a box counts like the letters themselves."""
    import cv2

    diff = np.abs(with_it.astype(np.int16) - without.astype(np.int16)).max(axis=2)
    changed = (diff > max(6.0, 0.35 * float(np.percentile(diff, 99.5)))).astype(np.uint8)  # a soft shadow or glow around it isn't its edge
    if changed.sum() < 12:
        return 1.0
    rim = (changed > 0) & (cv2.erode(changed, np.ones((3, 3), np.uint8)) == 0)
    a, five = _light(with_it), np.ones((7, 7), np.uint8)
    step = ((cv2.dilate(a, five) + 0.05) / (cv2.erode(a, five) + 0.05))[rim]
    return float(np.percentile(step, 40))


def _on_its_box(it: dict[str, Any]) -> float | None:
    """Letters on a box of their own: their colour against the box (what is behind it doesn't matter then)."""
    box, fill = it.get("box") or {}, it.get("fill") or {}
    if box.get("opacity", 0) < 0.7 or it.get("stroke") or fill.get("gradient") or (box.get("fill") or {}).get("gradient"):
        return None
    a, b = (float(_light(np.array([[int(str(c.get("colour") or d)[n:n + 2], 16) for n in (1, 3, 5)]], np.uint8))[0]) for c, d in ((fill, "#FFFFFF"), (box.get("fill") or {}, "#000000")))
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _short(it: dict[str, Any]) -> str:
    text = " ".join(str(it.get("text") or "").replace("*", "").split())
    return text if len(text) < 34 else text[:32].rsplit(" ", 1)[0] + "…"


def _groups(items: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Captions look alike: one of them stands for all."""
    out: dict[Any, list[dict[str, Any]]] = {}
    for i in items:
        key = ("c", i.get("y"), i.get("size"), i.get("font"), i.get("scale")) if any(k in i for k in _LINES) else i["id"]
        out.setdefault(key, []).append(i)
    return list(out.values())


def _holes(doc: dict[str, Any], end: float) -> list[tuple[float, float]]:
    spans = sorted((i["start"], i["start"] + i["duration"]) for t in doc["tracks"] if t["type"] == "visual" and not t.get("hidden") for i in t["items"] if not i.get("hidden") and i["type"] != "adjust")
    out, at = [], 0.0
    for a, b in spans:
        if a - at > 0.05:
            out.append((round(at, 3), round(a, 3)))
        at = max(at, b)
    if spans and end - at > 0.3:
        out.append((round(at, 3), round(end, 3)))
    return out


def look(ctx: Any, doc: dict[str, Any], **_: Any) -> dict[str, Any]:
    """{found: [{key, item?, t, title, text, fix?}], looked}. ``fix`` is one of: {change: {item: {...}}}, {cut: [a, b]}, {end: s}, {action: name}."""
    doc = document.clean(doc)
    video, w, h = doc["kind"] == "video", doc["w"], doc["h"]
    shown = [i for t in doc["tracks"] if t["type"] == "visual" and not t.get("hidden") for i in t["items"] if not i.get("hidden")]
    if not shown:
        raise EditorError("There is nothing to look at yet.", code="nothing")
    k = 540 / max(w, h)
    size = (max(2, round(w * k)), max(2, round(h * k)))
    tall, total = h > w * 1.3 and video, document.duration(doc)
    found: list[dict[str, Any]] = []

    def tell(key: str, title: str, text: str, t: float = 0.0, item: str | None = None, **fix: Any) -> None:
        found.append({"key": key, "title": title, "text": text, "t": round(t, 3), **({"item": item} if item else {}), **({"fix": fix} if fix else {})})

    words = _groups([i for i in shown if i["type"] == "text" and re.search(r"\w", str(i.get("text") or ""))])
    step = max(1, len(words) // MOST + 1)
    with editor.sources() as src:
        draw = Composer(doc, src, size, lut=editor.find)
        for n, same in enumerate(words[::step]):
            ctx.check()
            ctx.say(0.05 + 0.8 * n / max(1, len(words[::step])), "Looking at the words")
            # of many captions the widest one: if that fits, all do
            it = max(same, key=lambda i: max(len(x) for x in str(i["text"]).split("\n"))) if len(same) > 1 else same[0]
            t = it["start"] + it["duration"] * 0.6 if video else 0.0
            draw.boxes.clear()
            full = draw.frame(t)
            box = draw.boxes.get(it["id"])
            if box is None:
                continue
            ids, name = [i["id"] for i in same], f"“{_short(it)}”" if len(same) == 1 else "The captions"
            many = len(same) > 1
            cx, cy, bw, bh, turn = box
            # the letters themselves, without the free edge around them
            px = it["size"] * it.get("scale", 1) * size[1]
            edge = drawing.room({k: v for k, v in it.items() if k in ("stroke", "depth", "box", "glow")}, px, it.get("lit", ""))
            bw, bh = max(bw * 0.2, bw - 2 * edge / size[0]), max(bh * 0.2, bh - 2 * edge / size[1])
            if abs(turn) % 180 < 4:
                _place(tell, it, ids, name, many, t, (cx, cy, bw, bh), tall)
            lines = max(1, len(str(it["text"]).split("\n")))
            letters = it["size"] * it.get("scale", 1)
            if letters * (h / max(w, h) if h < w else 1) < LEAST_HEIGHT and bh / lines < LEAST_HEIGHT * 2:
                tell("small", f"{name} {'are' if many else 'is'} very small", "On a phone hardly anybody can read this.", t, it["id"], change={i: {"size": round(LEAST_HEIGHT * 1.5 / it.get("scale", 1), 4)} for i in ids})
            if (it.get("blend") or "normal") == "normal" and it.get("opacity", 1) > 0.5:
                bare = draw.frame(t, without={it["id"]})
                x0, x1, y0, y1 = (max(0, int((cx - bw / 2) * size[0]) - 4), int((cx + bw / 2) * size[0]) + 5, max(0, int((cy - bh / 2) * size[1]) - 4), int((cy + bh / 2) * size[1]) + 5)
                own = _on_its_box(it)
                if (own if own is not None else contrast(full[y0:y1, x0:x1], bare[y0:y1, x0:x1])) < 2.2:
                    fill = str((it.get("fill") or {}).get("colour") or "#FFFFFF")
                    dark = float(_light(np.array([[int(fill[n:n + 2], 16) for n in (1, 3, 5)]], np.uint8))[0]) < 0.35
                    tell("faint", f"{name} {'are' if many else 'is'} hard to read", "The colour is too close to what is behind it.", t, it["id"], change={i: {"stroke": {"colour": "#FFFFFF" if dark else "#000000", "width": 0.12}} for i in ids})
            if video and not many and not any(x in it for x in _LINES) and it["type"] == "text":
                need = 0.2 + 0.28 * len(re.findall(r"\w+", it["text"]))
                if it["duration"] < need * 0.75 and it["start"] + it["duration"] < total - 0.05:
                    tell("quick", f"{name} is gone too quickly", f"Reading it takes about {need:.1f} seconds, it stays {it['duration']:.1f}.", it["start"], it["id"], change={it["id"]: {"duration": round(min(need, total - it["start"]), 3)}})
    ctx.say(0.88, "Looking at the pictures")
    _photos(tell, doc, shown)
    if video:
        _time(tell, doc, shown, total)
        _sound(tell, doc)
    order = ["hole", "end", "cutoff", "faint", "under", "quick", "small", "loudmusic", "blurry", "even", "captions"]
    found.sort(key=lambda f: (order.index(f["key"]), f["t"]))
    return {"found": found[:30], "looked": len(words[::step])}


def _place(tell: Any, it: dict[str, Any], ids: list[str], name: str, many: bool, t: float, box: tuple[float, float, float, float], tall: bool) -> None:
    cx, cy, bw, bh = box
    if any(i in (it.get("keyframes") or {}) for i in ("x", "y", "scale")):
        return  # it moves: being half outside can be meant
    left, right, top, bottom = cx - bw / 2, cx + bw / 2, cy - bh / 2, cy + bh / 2
    be = "are" if many else "is"
    out = max(-left, right - 1, -top, bottom - 1)
    if out > 0.012:
        k = min(1.0, 0.92 / bw, 0.92 / bh)
        x, y = (float(np.clip(c, 0.03 + s * k / 2, 0.97 - s * k / 2)) for c, s in ((cx, bw), (cy, bh)))
        tell("cutoff", f"{name} {be} cut off at the edge", "A part of the words is outside the picture.", t, it["id"],
             change={i: {"x": round(it.get("x", 0.5) + x - cx, 4), "y": round(it.get("y", 0.5) + y - cy, 4), "scale": round(it.get("scale", 1) * k, 4)} for i in ids})
        return
    if not tall:
        return
    low, high, side = bottom - BOTTOM, TOP - top, right - RIGHT if bottom > 0.45 else 0
    if low > 0.015 or high > 0.012 or side > 0.03 and left > 0.14:
        k = min(1.0, 0.72 / bw) if side > 0.03 else 1.0
        y = cy - max(0.0, low) + max(0.0, high)
        x = min(cx, RIGHT - bw * k / 2) if side > 0.03 else cx
        tell("under", f"{name} {'lie' if many else 'lies'} under the buttons of the apps", "TikTok, Shorts and Reels put their title and buttons there.", t, it["id"],
             change={i: {"y": round(it.get("y", 0.5) + y - cy, 4), **({"x": round(it.get("x", 0.5) + x - cx, 4)} if x != cx else {}), **({"scale": round(it.get("scale", 1) * k, 4)} if k < 1 else {})} for i in ids})


def _photos(tell: Any, doc: dict[str, Any], shown: list[dict[str, Any]]) -> None:
    for it in shown:
        if it["type"] not in ("image", "video") or not it.get("asset") or re.match(r"(?:icon|background|loop):", it["asset"]):
            continue
        try:
            a = editor.about(it["asset"])
        except EditorError:
            continue
        aw, ah = a.get("width") or 0, a.get("height") or 0
        if not aw or not ah:
            continue
        c = it.get("crop") or {}
        aw, ah = aw * (1 - c.get("l", 0) - c.get("r", 0)), ah * (1 - c.get("t", 0) - c.get("b", 0))
        fill = (max if it.get("fit", "cover") == "cover" else min)(doc["w"] / aw, doc["h"] / ah) * it.get("scale", 1)
        if fill > 2.4:
            name = it.get("name") or ("The photo" if it["type"] == "image" else "The video")
            tell("blurry", f"“{str(name)[:40]}” will look blurry", f"It has only {round(aw)} × {round(ah)} points and is shown {fill:.1f} times as large.", it["start"], it["id"], **({"action": "larger"} if it["type"] == "image" else {}))


def _time(tell: Any, doc: dict[str, Any], shown: list[dict[str, Any]], total: float) -> None:
    if doc["background"].get("type") in ("colour", "none"):
        for a, b in _holes(doc, total):
            if b >= total - 0.01:
                tell("end", "The end shows nothing", f"The picture ends at {a:.1f} s, but sound goes on until {b:.1f} s.", a, end=a)
            else:
                tell("hole", "Nothing is shown here", f"For {b - a:.1f} seconds the picture is empty.", a, cut=[a, b])


def _sound(tell: Any, doc: dict[str, Any]) -> None:
    heard = [i for t in doc["tracks"] if not t.get("muted") and not t.get("hidden") for i in t["items"] if i["type"] in ("video", "audio") and not i.get("hidden") and not i.get("muted") and i.get("volume", 1) > 0.02]
    music = [i for i in heard if str(i.get("asset")).startswith("music:")]
    voices = []
    for i in heard:
        if i in music or re.match(r"(?:sfx|loop):", str(i.get("asset"))):
            continue
        try:
            if editor.about(i["asset"]).get("has_audio"):
                voices.append(i)
        except EditorError:
            continue
    for m in music:
        over = [v for v in voices if v["start"] < m["start"] + m["duration"] and v["start"] + v["duration"] > m["start"]]
        if over and not (m.get("sound") or {}).get("duck") and m.get("volume", 1) > 0.25:
            tell("loudmusic", f"“{str(m.get('name') or 'The music')[:40]}” is loud while somebody speaks", "It should step back under the voice.", max(m["start"], over[0]["start"]), m["id"],
                 change={m["id"]: {"volume": min(0.35, m.get("volume", 1)), "sound": {**copy.deepcopy(m.get("sound") or {}), "duck": True}}})
    if heard and not doc["master"]["even"]:
        tell("even", "It may be quieter or louder than other videos", "“Same loudness as other videos” is off.", action="even")
    if voices and not any("said" in i for t in doc["tracks"] for i in t["items"]):
        tell("captions", "There are no captions", "If somebody speaks in it: many people watch without sound.", action="captions")


JOBS = {"look": look}
