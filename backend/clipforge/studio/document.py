"""What a project is made of (0.10.0): tracks with items on them, the same for a video and for a single picture.

Places and sizes are shares of the picture, so a project fits every size: ``x``/``y`` is where the middle of an item stands
(0.5/0.5 = the middle), ``scale`` 1 = as large as the item naturally is. Times are seconds. ``clean`` lets through only what is
known and inside its limits: whatever the browser sends, the engine gets something it can draw.
"""

from __future__ import annotations

import bisect
import itertools
import math
import re
import uuid
from typing import Any

from . import colour

VERSION = 1
MAX_ITEMS, MAX_TRACKS, MAX_SECONDS = 3000, 40, 4 * 3600
VISUAL = ("video", "image", "text", "shape", "draw", "adjust")
TYPES = (*VISUAL, "audio")
BLENDS = {"normal": "Normal", "multiply": "Multiply", "screen": "Screen", "overlay": "Overlay", "darken": "Darken", "lighten": "Lighten", "dodge": "Color dodge",
          "burn": "Color burn", "hard": "Hard light", "soft": "Soft light", "difference": "Difference", "exclusion": "Exclusion", "add": "Add", "hue": "Hue",
          "saturation": "Saturation", "color": "Color", "luminosity": "Luminosity"}
#: What a keyframe can move, with its limits.
KEYED = {"x": (-3, 4), "y": (-3, 4), "scale": (0.01, 20), "stretch_x": (0.05, 10), "stretch_y": (0.05, 10), "rotate": (-3600, 3600), "opacity": (0, 1), "volume": (0, 4), "blur": (0, 100),
         "mask_x": (-2, 3), "mask_y": (-2, 3), "mask_w": (0.01, 4), "mask_h": (0.01, 4), "mask_rotate": (-3600, 3600), "exposure": (-100, 100),
         "contrast": (-100, 100), "saturation": (-100, 100), "temperature": (-100, 100)}
#: Curves between two keyframes: a cubic Bezier as in CSS and in every editor's graph, or a shape of its own.
EASES: dict[str, tuple[str, tuple[float, float, float, float] | None]] = {
    "linear": ("Straight", (0, 0, 1, 1)), "smooth": ("Smooth", (0.42, 0, 0.58, 1)), "in": ("Slow start", (0.55, 0, 1, 0.45)), "out": ("Slow end", (0, 0.55, 0.45, 1)),
    "sharp": ("Sharp", (0.85, 0, 0.15, 1)), "overshoot": ("Overshoot", (0.34, 1.56, 0.64, 1)), "bounce": ("Bounce", None), "elastic": ("Elastic", None), "hold": ("Jump", None)}
MASKS = {"rect": "Rectangle", "ellipse": "Circle", "line": "Split", "mirror": "Mirror strip", "heart": "Heart", "star": "Star", "gradient": "Soft gradient", "brush": "Brush",
         "person": "The person", "background": "Everything but the person", "area": "What I selected"}
SHAPES = {"rect": "Rectangle", "ellipse": "Circle", "triangle": "Triangle", "line": "Line", "arrow": "Arrow", "star": "Star", "heart": "Heart", "bubble": "Speech bubble",
          "frame": "Frame", "ring": "Ring", "burst": "Burst", "hexagon": "Hexagon", "bracket": "Brackets", "underline": "Underline", "cross": "Cross", "check": "Check mark",
          "free": "My own shape"}
FITS = {"cover": "Fill the picture", "contain": "Show everything", "stretch": "Stretch"}
#: Speed curves as in CapCut: where on the clip (0-1) it runs how fast.
SPEEDS: dict[str, tuple[str, list[list[float]]]] = {
    "montage": ("Montage", [[0, 1.2], [0.18, 3.2], [0.32, 3.2], [0.45, 0.6], [0.6, 0.6], [0.78, 3.0], [1, 1.0]]),
    "hero": ("Hero time", [[0, 2.6], [0.25, 2.6], [0.4, 0.4], [0.62, 0.4], [0.78, 2.6], [1, 2.6]]),
    "bullet": ("Bullet", [[0, 4.0], [0.35, 4.0], [0.42, 0.3], [0.6, 0.3], [0.67, 4.0], [1, 4.0]]),
    "jump": ("Jump cut", [[0, 1.0], [0.4, 1.0], [0.44, 5.0], [0.56, 5.0], [0.6, 1.0], [1, 1.0]]),
    "flash_in": ("Flash in", [[0, 5.0], [0.3, 4.0], [0.55, 1.0], [1, 1.0]]),
    "flash_out": ("Flash out", [[0, 1.0], [0.45, 1.0], [0.7, 4.0], [1, 5.0]]),
    "breathe": ("Slow and fast", [[0, 0.6], [0.25, 1.8], [0.5, 0.6], [0.75, 1.8], [1, 0.6]]),
}
#: How the word that is being said stands out in captions (0.11.0).
LIT = {"colour": "The word lights up", "box": "A box jumps from word to word", "pop": "The word jumps out", "fill": "The line fills up", "one": "Words appear as they are said", "underline": "A line under the word"}
_ID = re.compile(r"[A-Za-z0-9_-]{1,40}")
_HEX = re.compile(r"#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?")
_ASSET = re.compile(r"(?:[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}|(?:icon|background|loop|sfx|music):[A-Za-z0-9_.-]{1,60})")


def new_id() -> str:
    return uuid.uuid4().hex[:10]


def _n(v: Any, lo: float, hi: float, default: float) -> float:
    return round(colour._num(v, lo, hi, default), 5)


def _hex(v: Any, default: str) -> str:
    return v if isinstance(v, str) and _HEX.fullmatch(v) else default


def _pick(v: Any, allowed, default: str) -> str:
    return v if isinstance(v, str) and v in allowed else default


def _points(raw: Any, most: int, lo: float = -2, hi: float = 3) -> list[list[float]]:
    return [[_n(p[0], lo, hi, 0), _n(p[1], lo, hi, 0)] for p in (raw if isinstance(raw, list) else [])[:most] if isinstance(p, (list, tuple)) and len(p) >= 2]


def _strokes(raw: Any) -> list[dict[str, Any]]:
    out = []
    for s in (raw if isinstance(raw, list) else [])[:400]:
        if isinstance(s, dict) and (pts := _points(s.get("points"), 2000)):
            out.append({"points": pts, "size": _n(s.get("size"), 0.001, 1, 0.03), "soft": _n(s.get("soft"), 0, 1, 0.3), "colour": _hex(s.get("colour"), "#FFFFFF"),
                        "opacity": _n(s.get("opacity"), 0, 1, 1), "erase": bool(s.get("erase"))})
    return out


def _rings(raw: Any) -> list[list[list[float]]]:
    """Outlines of a selection: each a closed line; one inside another is a hole."""
    return [pts for r in (raw if isinstance(raw, list) else [])[:120] if len(pts := _points(r, 1200)) >= 3]


def _mask(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or raw.get("shape") not in MASKS:
        return None
    out = {"shape": raw["shape"], "x": _n(raw.get("x"), -2, 3, 0.5), "y": _n(raw.get("y"), -2, 3, 0.5), "w": _n(raw.get("w"), 0.01, 4, 0.6), "h": _n(raw.get("h"), 0.01, 4, 0.6),
           "rotate": _n(raw.get("rotate"), -3600, 3600, 0), "feather": _n(raw.get("feather"), 0, 1, 0.02), "radius": _n(raw.get("radius"), 0, 1, 0), "invert": bool(raw.get("invert"))}
    if raw["shape"] == "brush":
        out["strokes"] = _strokes(raw.get("strokes"))
    if raw["shape"] == "area":
        out["rings"] = _rings(raw.get("rings"))
        if not out["rings"]:
            return None
    return out


def _paint(raw: Any, default: str) -> dict[str, Any]:
    """A fill: one colour, or a gradient of up to five."""
    if isinstance(raw, str):
        return {"colour": _hex(raw, default)}
    raw = raw if isinstance(raw, dict) else {}
    out: dict[str, Any] = {"colour": _hex(raw.get("colour"), default)}
    stops = [c for c in (raw.get("gradient") if isinstance(raw.get("gradient"), list) else [])[:5] if isinstance(c, str) and _HEX.fullmatch(c)]
    if len(stops) >= 2:
        out |= {"gradient": stops, "angle": _n(raw.get("angle"), -360, 360, 90)}
    return out


def _effects(raw: Any) -> list[dict[str, Any]]:
    from .effects import EFFECTS

    return [{"type": e["type"], "amount": _n(e.get("amount"), 0, 100, 50)} | ({"colour": _hex(e.get("colour"), "#7C3AED")} if e.get("colour") else {})
            for e in (raw if isinstance(raw, list) else [])[:12] if isinstance(e, dict) and e.get("type") in EFFECTS]


def _move(raw: Any, names) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or raw.get("type") not in names:
        return None
    return {"type": raw["type"], "duration": _n(raw.get("duration"), 0.05, 20, 0.5)}


def _keyframes(raw: Any) -> dict[str, list[dict[str, Any]]]:
    out = {}
    for prop, frames in (raw.items() if isinstance(raw, dict) else ()):
        if prop not in KEYED or not isinstance(frames, list):
            continue
        got: dict[float, dict[str, Any]] = {}
        for f in frames[:600]:
            if not isinstance(f, dict):
                continue
            one: dict[str, Any] = {"t": round(_n(f.get("t"), 0, MAX_SECONDS, 0), 4), "v": _n(f.get("v"), *KEYED[prop], 0 if KEYED[prop][0] < 0 else 1), "ease": _pick(f.get("ease"), EASES, "smooth")}
            if isinstance(f.get("curve"), list) and len(f["curve"]) == 4:
                one["curve"] = [_n(f["curve"][0], 0, 1, 0.4), _n(f["curve"][1], -2, 3, 0), _n(f["curve"][2], 0, 1, 0.6), _n(f["curve"][3], -2, 3, 1)]
            got[one["t"]] = one
        if got:
            out[prop] = [got[t] for t in sorted(got)]
    return out


def _sound(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    out: dict[str, Any] = {k: _n(raw.get(k), lo, hi, 0) for k, lo, hi in (("denoise", 0, 100), ("bass", -100, 100), ("mid", -100, 100), ("treble", -100, 100), ("pitch", -12, 12), ("echo", 0, 100),
                                                                           ("reverb", 0, 100), ("compress", 0, 100), ("pan", -100, 100))}
    out["voice"] = _pick(raw.get("voice"), VOICES, "")
    out |= {k: bool(raw.get(k)) for k in ("enhance", "duck")}
    return {**{k: v for k, v in out.items() if v}, **({"keep_pitch": False} if raw.get("keep_pitch") is False else {})}


VOICES = {"deep": "Deep", "chipmunk": "Chipmunk", "robot": "Robot", "phone": "Telephone", "radio": "Old radio", "megaphone": "Megaphone", "cave": "In a cave", "monster": "Monster", "underwater": "Under water"}


def item(raw: Any, *, picture: bool = False) -> dict[str, Any] | None:
    """One item, cleaned; None when it is nothing that can be drawn or heard."""
    from .effects import IN, LOOP, TRANSITIONS

    if not isinstance(raw, dict) or raw.get("type") not in TYPES or (picture and raw["type"] in ("audio", "video")):
        return None
    kind = raw["type"]
    out: dict[str, Any] = {"id": raw["id"] if isinstance(raw.get("id"), str) and _ID.fullmatch(raw["id"]) else new_id(), "type": kind,
                           "start": 0.0 if picture else _n(raw.get("start"), 0, MAX_SECONDS, 0), "duration": 1.0 if picture else _n(raw.get("duration"), 0.02, MAX_SECONDS, 3)}
    if isinstance(raw.get("name"), str) and raw["name"].strip():
        out["name"] = raw["name"].strip()[:80]
    if isinstance(raw.get("group"), str) and _ID.fullmatch(raw["group"]):
        out["group"] = raw["group"]
    if raw.get("hidden"):
        out["hidden"] = True
    if raw.get("locked"):
        out["locked"] = True
    inside = raw.get("inside")
    if kind in ("text", "shape") and isinstance(inside, dict) and isinstance(inside.get("asset"), str) and _ASSET.fullmatch(inside["asset"]):  # a photo or a video in the letters
        out["inside"] = {"asset": inside["asset"], "type": _pick(inside.get("type"), ("image", "video"), "image"), "x": _n(inside.get("x"), 0, 1, 0.5), "y": _n(inside.get("y"), 0, 1, 0.5), "zoom": _n(inside.get("zoom"), 1, 8, 1)}
    if kind in ("video", "image", "audio"):
        if not isinstance(raw.get("asset"), str) or not _ASSET.fullmatch(raw["asset"]):
            return None
        out["asset"] = raw["asset"]
    if kind in ("video", "audio"):
        out |= {"in": _n(raw.get("in"), 0, 100 * 3600, 0), "speed": _n(raw.get("speed"), 0.05, 100, 1), "volume": _n(raw.get("volume"), 0, 4, 1),
                "fade_in": _n(raw.get("fade_in"), 0, 60, 0), "fade_out": _n(raw.get("fade_out"), 0, 60, 0)}
        curve = _points(raw.get("speed_curve"), 24, 0, 100)
        if len(curve) >= 2:
            curve = [[min(1.0, p), max(0.05, v)] for p, v in sorted(curve)]
            curve[0][0], curve[-1][0] = 0.0, 1.0
            out["speed_curve"] = curve
        out |= {k: True for k in ("reverse", "muted") if raw.get(k)}
        if sound := _sound(raw.get("sound")):
            out["sound"] = sound
    if kind == "video":
        if raw.get("freeze"):
            out["freeze"] = True
        if raw.get("stabilise"):
            out["stabilise"] = _n(raw["stabilise"] if not isinstance(raw["stabilise"], bool) else 60, 1, 100, 60)
        out["smooth"] = _pick(raw.get("smooth"), ("off", "blend", "flow"), "off")
    frames = _keyframes(raw.get("keyframes"))
    if frames and not picture:
        out["keyframes"] = frames if kind != "audio" else {k: v for k, v in frames.items() if k == "volume"}
    if kind == "audio":
        return out

    out |= {"x": _n(raw.get("x"), -3, 4, 0.5), "y": _n(raw.get("y"), -3, 4, 0.5), "scale": _n(raw.get("scale"), 0.01, 20, 1), "rotate": _n(raw.get("rotate"), -3600, 3600, 0), "opacity": _n(raw.get("opacity"), 0, 1, 1),
            "blend": _pick(raw.get("blend"), BLENDS, "normal")}
    out |= {k: v for k in ("stretch_x", "stretch_y") if (v := _n(raw.get(k), 0.05, 10, 1)) != 1}
    out |= {k: True for k in ("flip_h", "flip_v") if raw.get(k)}
    if mask := _mask(raw.get("mask")):
        out["mask"] = mask
    if (c := colour.clean(raw.get("colour"))):
        out["colour"] = c
    if fx := _effects(raw.get("effects")):
        out["effects"] = fx
    if isinstance(raw.get("shadow"), dict) and _n(raw["shadow"].get("opacity"), 0, 1, 0.6) > 0:
        s = raw["shadow"]
        out["shadow"] = {"colour": _hex(s.get("colour"), "#000000"), "opacity": _n(s.get("opacity"), 0, 1, 0.6), "blur": _n(s.get("blur"), 0, 0.3, 0.02), "x": _n(s.get("x"), -0.3, 0.3, 0),
                         "y": _n(s.get("y"), -0.3, 0.3, 0.008)}
    if isinstance(raw.get("outline"), dict) and _n(raw["outline"].get("width"), 0, 0.1, 0) > 0:
        out["outline"] = {"colour": _hex(raw["outline"].get("colour"), "#FFFFFF"), "width": _n(raw["outline"].get("width"), 0, 0.1, 0.006)}
    if not picture:
        for key, names in (("anim_in", IN), ("anim_out", IN), ("anim_loop", LOOP), ("transition", TRANSITIONS)):
            if one := _move(raw.get(key), names):
                out[key] = one
    if kind in ("video", "image"):
        out["fit"] = _pick(raw.get("fit"), FITS, "cover")
        crop = raw.get("crop") if isinstance(raw.get("crop"), dict) else {}
        crop = {k: _n(crop.get(k), 0, 0.95, 0) for k in ("l", "t", "r", "b")}
        if any(crop.values()) and crop["l"] + crop["r"] < 0.98 and crop["t"] + crop["b"] < 0.98:
            out["crop"] = crop
        if isinstance(raw.get("corners"), list) and len(pts := _points(raw["corners"], 4)) == 4:
            out["corners"] = pts  # perspective: where the four corners go
        if raw.get("cutout") in ("person", "background", "object"):
            out["cutout"] = raw["cutout"]
        if isinstance(raw.get("behind"), dict) and (n := _n(raw["behind"].get("blur"), 0, 100, 0)) > 0:
            out["behind"] = {"blur": n, "what": _pick(raw["behind"].get("what"), ("person", "object"), "person")}
        if (n := _n(raw.get("skin"), 0, 100, 0)) > 0:
            out["skin"] = n
        m = raw.get("matte")  # what was cut out of a video, worked out before (services/editor_smart.py)
        if kind == "video" and isinstance(m, dict) and isinstance(m.get("asset"), str) and _ASSET.fullmatch(m["asset"]):
            out["matte"] = {"asset": m["asset"], "start": _n(m.get("start"), 0, 100 * 3600, 0), "end": _n(m.get("end"), 0, 100 * 3600, 0), **({"exact": True} if m.get("exact") else {})}
        if kind == "image" and isinstance(raw.get("letters"), dict) and str(raw["letters"].get("text") or "").strip():  # words of a Photoshop file: shown as they looked there, written anew with one click
            words = item({**{k: raw["letters"].get(k) for k in ("text", "font", "size", "fill", "align", "line")}, "width": 3, "type": "text"}, picture=picture)
            out["letters"] = {k: words[k] for k in ("text", "font", "size", "fill", "align", "line", "width")}
        if raw.get("joined") is True:  # made of several things (services/editor_pro.py), which can be had back
            out["joined"] = True
        if isinstance(raw.get("chroma"), dict):
            c = raw["chroma"]
            out["chroma"] = {"colour": _hex(c.get("colour"), "#00FF00")[:7], "similar": _n(c.get("similar"), 0, 100, 40), "smooth": _n(c.get("smooth"), 0, 100, 20), "spill": _n(c.get("spill"), 0, 100, 50)}
        if raw.get("radius"):
            out["radius"] = _n(raw["radius"], 0, 1, 0)
    if kind == "image":
        marks = [{"kind": m["kind"], "points": pts, "size": _n(m.get("size"), 0.002, 0.6, 0.04), "amount": _n(m.get("amount"), 0, 100, 50), "soft": _n(m.get("soft"), 0, 1, 0.5),
                  **({"from": _points([m.get("from")], 1, -1, 1)[0] if _points([m.get("from")], 1, -1, 1) else [0.1, 0.0]} if m["kind"] == "clone" else {})}
                 for m in (raw.get("retouch") if isinstance(raw.get("retouch"), list) else [])[:300]
                 if isinstance(m, dict) and m.get("kind") in RETOUCH and (pts := _points(m.get("points"), 1500))]
        if marks:
            out["retouch"] = marks
    if kind == "text":
        out |= {"text": str(raw.get("text") or "")[:2000], "font": str(raw.get("font") or "anton")[:60], "size": _n(raw.get("size"), 0.005, 1.5, 0.08), "fill": _paint(raw.get("fill"), "#FFFFFF"),
                "accent": _hex(raw.get("accent"), "#FFD400"), "align": _pick(raw.get("align"), ("left", "center", "right"), "center"), "width": _n(raw.get("width"), 0.05, 3, 0.86),
                "line": _n(raw.get("line"), 0.5, 3, 1.05), "spacing": _n(raw.get("spacing"), -0.1, 1, 0)}
        out |= {k: True for k in ("caps", "underline", "italic") if raw.get(k)}
        if (curve := _n(raw.get("curve"), -360, 360, 0)):
            out["curve"] = curve
        if isinstance(raw.get("stroke"), dict) and _n(raw["stroke"].get("width"), 0, 0.5, 0) > 0:
            out["stroke"] = {"colour": _hex(raw["stroke"].get("colour"), "#000000"), "width": _n(raw["stroke"].get("width"), 0, 0.5, 0.06)}
        if isinstance(raw.get("glow"), dict) and _n(raw["glow"].get("amount"), 0, 100, 0) > 0:
            out["glow"] = {"colour": _hex(raw["glow"].get("colour"), "#FFD400"), "amount": _n(raw["glow"].get("amount"), 0, 100, 50)}
        if isinstance(raw.get("depth"), dict) and _n(raw["depth"].get("amount"), 0, 100, 0) > 0:
            out["depth"] = {"colour": _hex(raw["depth"].get("colour"), "#B45309"), "amount": _n(raw["depth"].get("amount"), 0, 100, 40), "angle": _n(raw["depth"].get("angle"), -360, 360, 60)}
        if isinstance(raw.get("box"), dict):
            b = raw["box"]
            out["box"] = {"fill": _paint(b.get("fill"), "#000000"), "opacity": _n(b.get("opacity"), 0, 1, 1), "pad": _n(b.get("pad"), 0, 3, 0.3), "radius": _n(b.get("radius"), 0, 1, 0.2),
                          "each_line": bool(b.get("each_line")), "slant": _n(b.get("slant"), -30, 30, 0)}
        # when each word is said (seconds into the item), for captions in which the word that is said stands out
        said = [_n(t, -60, MAX_SECONDS, 0) for t in (raw.get("said") if isinstance(raw.get("said"), list) else [])[:200]]
        if said:
            out["said"] = [max(said[: i + 1]) for i in range(len(said))]
            if raw.get("lit") in LIT:
                out["lit"] = raw["lit"]
    if kind == "shape":
        out |= {"shape": _pick(raw.get("shape"), SHAPES, "rect"), "w": _n(raw.get("w"), 0.002, 4, 0.3), "h": _n(raw.get("h"), 0.002, 4, 0.2), "fill": _paint(raw.get("fill"), "#FF3B30"),
                "filled": raw.get("filled") is not False, "radius": _n(raw.get("radius"), 0, 1, 0), "thick": _n(raw.get("thick"), 0.001, 1, 0.08)}
        if out["shape"] == "free":  # 0.12.0: drawn with the pen, or out of an SVG file: lines inside its own box (0-1)
            rings = _rings(raw.get("rings"))
            line = raw.get("open") is True
            if line and not rings:
                rings = [pts for r in (raw.get("rings") if isinstance(raw.get("rings"), list) else [])[:1] if len(pts := _points(r, 1200)) == 2]
            if not rings:
                return None
            out |= {"rings": rings, **({"smooth": True} if raw.get("smooth") else {}), **({"open": True} if line else {})}
    if kind == "draw":
        out["strokes"] = _strokes(raw.get("strokes"))
    return out


#: Retouching with a brush on a photo.
RETOUCH = {"heal": "Remove a spot or an object", "smooth": "Smooth", "lighten": "Lighten", "darken": "Darken", "saturate": "More colour", "desaturate": "Less colour", "sharpen": "Sharpen", "blur": "Blur",
           "pixelate": "Pixelate (hide a name, a number plate)", "clone": "Copy from another place", "redeye": "Take red eyes away"}


def clean(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    picture = raw.get("kind") == "picture"
    out: dict[str, Any] = {"v": VERSION, "kind": "picture" if picture else "video", "w": int(_n(raw.get("w"), 64, 7680, 1080)) // 2 * 2, "h": int(_n(raw.get("h"), 64, 7680, 1920)) // 2 * 2,
                           "fps": _pick(str(raw.get("fps")), ("24", "25", "30", "50", "60"), "30")}
    out["fps"] = int(out["fps"])
    while out["w"] * out["h"] > 4096 * 4096:
        out["w"], out["h"] = out["w"] // 4 * 2, out["h"] // 4 * 2
    back = raw.get("background") if isinstance(raw.get("background"), dict) else {}
    out["background"] = {"type": _pick(back.get("type"), ("colour", "blur", "none"), "colour"), **_paint(back, "#000000"), "blur": _n(back.get("blur"), 0, 100, 60)}
    tracks, count, seen = [], 0, set()
    for t in (raw.get("tracks") if isinstance(raw.get("tracks"), list) else [])[:MAX_TRACKS]:
        if not isinstance(t, dict):
            continue
        kind = "audio" if t.get("type") == "audio" else "visual"
        if picture and kind == "audio":
            continue
        items = []
        for one in t.get("items") if isinstance(t.get("items"), list) else []:
            if count >= MAX_ITEMS:
                break
            made = item(one, picture=picture)
            if made is None or (made["type"] == "audio") != (kind == "audio"):
                continue
            if made["id"] in seen:
                made["id"] = new_id()
            seen.add(made["id"])
            items.append(made)
            count += 1
        tracks.append({"id": t["id"] if isinstance(t.get("id"), str) and _ID.fullmatch(t["id"]) else new_id(), "type": kind, "name": str(t.get("name") or "")[:40],
                       "items": items if picture else sorted(items, key=lambda i: i["start"]), **{k: True for k in ("hidden", "muted", "locked") if t.get(k)}})
    out["tracks"] = tracks
    out["markers"] = [] if picture else sorted(({"t": _n(m.get("t"), 0, MAX_SECONDS, 0), "label": str(m.get("label") or "")[:80], "colour": _hex(m.get("colour"), "#FFD400")}
                                               for m in (raw.get("markers") if isinstance(raw.get("markers"), list) else [])[:500] if isinstance(m, dict)), key=lambda m: m["t"])
    master = raw.get("master") if isinstance(raw.get("master"), dict) else {}
    out["master"] = {"volume": _n(master.get("volume"), 0, 4, 1), "even": master.get("even") is not False}
    return out


def duration(doc: dict[str, Any]) -> float:
    return max((i["start"] + i["duration"] for t in doc["tracks"] for i in t["items"] if not i.get("hidden")), default=0.0)


def assets(doc: dict[str, Any]) -> set[str]:
    return {a for t in doc["tracks"] for i in t["items"] for a in (i.get("asset"), (i.get("matte") or {}).get("asset"), (i.get("inside") or {}).get("asset")) if a}


# ------------------------------------------------------------------ movement
def _bezier(u: float, x1: float, y1: float, x2: float, y2: float) -> float:
    if (x1, y1, x2, y2) == (0, 0, 1, 1):
        return u
    lo, hi = 0.0, 1.0
    for _ in range(24):
        s = (lo + hi) / 2
        x = 3 * s * (1 - s) ** 2 * x1 + 3 * s * s * (1 - s) * x2 + s ** 3
        lo, hi = (s, hi) if x < u else (lo, s)
    s = (lo + hi) / 2
    return 3 * s * (1 - s) ** 2 * y1 + 3 * s * s * (1 - s) * y2 + s ** 3


def ease(u: float, name: str = "smooth", curve: list[float] | None = None) -> float:
    u = max(0.0, min(1.0, u))
    if curve:
        return _bezier(u, *curve)
    if name == "hold":
        return 0.0 if u < 1 else 1.0
    if name == "bounce":
        v = 7.5625
        if u < 1 / 2.75:
            return v * u * u
        for off, add in ((1.5, 0.75), (2.25, 0.9375), (2.625, 0.984375)):
            if u < (off + (0.5 if off < 2.5 else 1)) / 2.75 or off == 2.625:
                return v * (u - off / 2.75) ** 2 + add
    if name == "elastic":
        return u if u in (0.0, 1.0) else 2 ** (-10 * u) * math.sin((u * 10 - 0.75) * (2 * math.pi / 3)) + 1
    return _bezier(u, *(EASES.get(name) or EASES["smooth"])[1])


def value(it: dict[str, Any], prop: str, t: float, default: float | None = None) -> float:
    """A setting at ``t`` seconds into the item, moved by its keyframes."""
    frames = (it.get("keyframes") or {}).get(prop)
    if not frames:
        return it.get(prop, default if default is not None else 0.0)
    if t <= frames[0]["t"]:
        return frames[0]["v"]
    if t >= frames[-1]["t"]:
        return frames[-1]["v"]
    k = bisect.bisect_right([f["t"] for f in frames], t) - 1
    a, b = frames[k], frames[k + 1]
    return a["v"] + (b["v"] - a["v"]) * ease((t - a["t"]) / max(1e-6, b["t"] - a["t"]), a.get("ease", "smooth"), a.get("curve"))


def played(it: dict[str, Any], t: float) -> float:
    """How many seconds of the source have run after ``t`` seconds of the item (its speed, or the area under its speed curve)."""
    curve = it.get("speed_curve")
    if not curve:
        return t * it.get("speed", 1.0)
    length = it["duration"]
    if t <= 0:
        return t * curve[0][1]
    total = 0.0
    for (u0, v0), (u1, v1) in itertools.pairwise(curve):
        a, b = u0 * length, u1 * length
        if t <= a or b <= a:
            continue
        end = min(t, b)
        v = v0 + (v1 - v0) * (end - a) / (b - a)
        total += (v0 + v) / 2 * (end - a)
    return total + max(0.0, t - length) * curve[-1][1]


def source_time(it: dict[str, Any], t: float) -> float:
    """Which second of the source shows at ``t`` seconds into the item."""
    if it.get("freeze"):
        return it.get("in", 0.0)
    if it.get("reverse"):
        return max(0.0, it.get("in", 0.0) + played(it, it["duration"]) - played(it, t))
    return max(0.0, it.get("in", 0.0) + played(it, t))
