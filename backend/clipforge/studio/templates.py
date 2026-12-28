"""Ready-made designs (0.10.0). A design is a small function that lays out the same items you have in the editor: photo, words, shapes,
colours. So every finished one can be opened and changed, down to the last letter, and the automatic thumbnail uses nothing you can't use.

A design knows where the faces are: the photo is moved and enlarged so the face stands where the design wants it, and the words are
made as large as their place allows.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from . import document, drawing

Item = dict[str, Any]


@dataclass
class Photo:
    asset: str
    w: int
    h: int
    face: tuple[float, float, float, float] | None = None  # x0, y0, x1, y1 as shares
    person: float = 0.0  # how much of the picture is a person that can be cut out


@dataclass
class Ask:
    w: int
    h: int
    headline: str
    small: str = ""
    photos: list[Photo] = field(default_factory=list)
    accent: str = "#FFD400"
    font: str = ""
    more: dict[str, str] = field(default_factory=dict)  # further lines some designs have: date, place, a list

    @property
    def tall(self) -> bool:
        return self.h >= self.w

    @property
    def photo(self) -> Photo | None:
        return self.photos[0] if self.photos else None


@dataclass
class Design:
    key: str
    label: str
    group: str
    about: str
    make: Callable[[Ask], list[Item]]
    wants: str = "photo"  # photo | person (works best with somebody to cut out) | two (two photos) | four (up to four) | none
    words: tuple[str, str] = ("THIS CHANGES *everything*", "")
    fields: tuple[tuple[str, str, str], ...] = ()  # key, what it is, an example


DESIGNS: dict[str, Design] = {}


def design(key: str, label: str, group: str, about: str, **more):
    def add(fn):
        DESIGNS[key] = Design(key, label, group, about, fn, **more)
        return fn
    return add


# ------------------------------------------------------------------ parts
def place(a: Ask, p: Photo, *, at: tuple[float, float] = (0.5, 0.36), face_h: float = 0.0, area: tuple[float, float, float, float] = (0, 0, 1, 1), **more) -> Item:
    """The photo over ``area`` (x, y, w, h of the canvas) with the face's middle at ``at`` and ``face_h`` high (shares of the canvas), as far as
    the photo reaches: no empty border ever shows."""
    nw, nh = p.w * max(a.w / p.w, a.h / p.h), p.h * max(a.w / p.w, a.h / p.h)
    least = max(area[2] * a.w / nw, area[3] * a.h / nh)
    x0, y0, x1, y1 = p.face or (0.35, 0.18, 0.65, 0.5)
    fx, fy, fh = (x0 + x1) / 2, (y0 + y1) / 2, max(0.02, y1 - y0)
    s = max(least, min(2.6 * least, face_h * a.h / (fh * nh))) if face_h and p.face else least
    x, y = at[0] - (fx - 0.5) * nw * s / a.w, at[1] - (fy - 0.5) * nh * s / a.h
    half_w, half_h = nw * s / a.w / 2, nh * s / a.h / 2
    x = min(area[0] + half_w, max(area[0] + area[2] - half_w, x))
    y = min(area[1] + half_h, max(area[1] + area[3] - half_h, y))
    return {"type": "image", "asset": p.asset, "x": x, "y": y, "scale": s, "fit": "cover", "name": "Photo", **more}


def marked_words(text: str) -> list[str]:
    """The words, each with its own stars: a coloured phrase stays coloured when it is broken into two lines."""
    out, on = [], False
    for w in text.split():
        if not (plain := w.replace("*", "")):
            continue
        out.append(f"*{plain}*" if on or w.startswith("*") else plain)
        on ^= w.count("*") % 2 == 1
    return out or [""]


def fit(a: Ask, text: str, area: tuple[float, float, float, float], *, font: str = "anton", caps: bool = True, lines: int = 4, align: str = "center", biggest: float = 0.24, line: float = 1.06, **more) -> Item:
    """The words as large as they fit in ``area`` (x, y of its middle, w, h), broken into lines of even length."""
    font = a.font or font
    words = marked_words(text)
    lines = lines if lines == 1 else max(lines, math.ceil(len(words) / 3.5))  # a long sentence gets more lines instead of tiny letters
    base = {"type": "text", "text": " ".join(words), "font": font, "caps": caps, "size": 0.1, "align": align, "width": 3, "line": line, "spacing": more.get("spacing", 0.0)}
    ref = 200
    wide = [drawing.layout({**base, "text": w or "x"}, ref, 10 ** 6)[1] / ref for w in words]
    gap = 0.24 + base["spacing"]
    best: tuple[float, list[list[str]]] | None = None
    longest_of: dict[tuple, float] = {}
    for n in range(1, min(lines, len(words)) + 1):
        rows = _even(wide, gap, n)
        longest = max(sum(wide[i] for i in r) + gap * (len(r) - 1) for r in rows)
        size = min(area[2] * a.w / longest, area[3] * a.h / (0.98 + (n - 1) * line)) / a.h
        texts = [[words[i] for i in r] for r in rows]
        longest_of[tuple(map(tuple, texts))] = longest
        if best is None or size > best[0] * 1.04:
            best = (size, texts)
    size, rows_w = best or (0.1, [words])
    size = min(size, biggest * (1 if a.tall else 1.35)) * 0.97
    x = area[0]
    if align == "left":  # every left-aligned line of a design starts at the same edge
        x += (longest_of[tuple(map(tuple, rows_w))] * size * a.h / a.w - area[2]) / 2
    return {**base, "text": "\n".join(" ".join(r) for r in rows_w), "x": x, "y": area[1], "size": size, "accent": a.accent, "fill": "#FFFFFF", "name": "Small line" if text == a.small else "Headline", **more}


def _even(wide: list[float], gap: float, n: int) -> list[list[int]]:
    """Words into ``n`` lines so that the longest line is as short as can be."""
    lo, hi = max(wide), sum(wide) + gap * len(wide)
    for _ in range(18):
        mid = (lo + hi) / 2
        if len(_fill_lines(wide, gap, mid)) <= n:
            hi = mid
        else:
            lo = mid
    return _fill_lines(wide, gap, hi)


def _fill_lines(wide: list[float], gap: float, most: float) -> list[list[int]]:
    rows, used = [[0]], wide[0]
    for i in range(1, len(wide)):
        if used + gap + wide[i] <= most + 1e-6:
            rows[-1].append(i)
            used += gap + wide[i]
        else:
            rows.append([i])
            used = wide[i]
    return rows


def head(a: Ask, p: Photo, it: Item) -> tuple[float, float, float, float]:
    """Where the face of a placed photo is on the canvas: x0, y0, x1, y1."""
    k = max(a.w / p.w, a.h / p.h) * it["scale"]
    x0, y0, x1, y1 = p.face or (0.35, 0.18, 0.65, 0.5)
    return (it["x"] + (x0 - 0.5) * p.w * k / a.w, it["y"] + (y0 - 0.5) * p.h * k / a.h, it["x"] + (x1 - 0.5) * p.w * k / a.w, it["y"] + (y1 - 0.5) * p.h * k / a.h)


def rect(x: float, y: float, w: float, h: float, fill: Any, **more) -> Item:
    return {"type": "shape", "shape": "rect", "x": x, "y": y, "w": w, "h": h, "fill": fill, **more}


def shade(side: str = "bottom", colour: str = "#000000", reach: float = 0.55, strength: float = 0.88) -> Item:
    """A soft dark end of the picture, so words can be read on any photo."""
    tone = f"{colour}{round(strength * 255):02X}"
    y, invert = (1 - reach / 2, False) if side == "bottom" else (reach / 2, True)
    return {**rect(0.5, 0.5, 1.02, 1.02, tone), "mask": {"shape": "gradient", "x": 0.5, "y": y, "w": 1, "h": reach * 0.62, "feather": 0, "invert": invert}, "name": "Shade"}


def grade(**settings) -> Item:
    return {"type": "adjust", "colour": settings, "name": "Colours"}


def icon(code: str, x: float, y: float, size: float, a: Ask, **more) -> Item:
    """An emoji ``size`` of the short side high."""
    return {"type": "image", "asset": f"icon:emoji_{code}", "fit": "contain", "scale": size, "x": x, "y": y, "name": "Emoji", **more}


def _dark(hex_colour: str, k: float) -> str:
    r, g, b = drawing.rgb(hex_colour)
    return f"#{round(r * k):02X}{round(g * k):02X}{round(b * k):02X}"


def _reads(on: str) -> str:
    """Black or white, whichever is easier to read on a colour."""
    r, g, b = drawing.rgb(on)
    return "#111111" if 0.3 * r + 0.59 * g + 0.11 * b > 140 else "#FFFFFF"


def _low(a: Ask) -> bool:
    """The face is so low that the words are better on top."""
    return bool(a.photo and a.photo.face and (a.photo.face[1] + a.photo.face[3]) / 2 > 0.66)


STROKE = {"colour": "#000000", "width": 0.09}
SOFT = {"colour": "#000000", "opacity": 0.6, "blur": 0.012, "y": 0.006}


# ------------------------------------------------------------------ the designs
@design("impact", "Impact", "Shorts", "The face large, heavy words under it. Works for everything.")
def _impact(a: Ask) -> list[Item]:
    if a.tall:
        return [place(a, a.photo, at=(0.5, 0.34), face_h=0.30), grade(look="pop", look_amount=70), shade(reach=0.62), fit(a, a.headline, (0.5, 0.775, 0.90, 0.31), stroke=STROKE, shadow=SOFT)]
    return [place(a, a.photo, at=(0.72, 0.46), face_h=0.52), grade(look="pop", look_amount=70), {**rect(0.5, 0.5, 1.02, 1.02, "#000000E0"), "mask": {"shape": "gradient", "x": 0.33, "y": 0.5, "w": 1, "h": 0.42, "rotate": 90, "feather": 0}},
            fit(a, a.headline, (0.30, 0.5, 0.52, 0.80), align="left", stroke=STROKE, shadow=SOFT)]


@design("behind", "Behind the person", "Shorts", "The words stand between the person and the background.", wants="person")
def _behind(a: Ask) -> list[Item]:
    p = place(a, a.photo, at=(0.5, 0.58) if a.tall else (0.5, 0.60), face_h=0.22 if a.tall else 0.40)
    top = head(a, a.photo, p)[1]
    # only the lower third of the words is hidden, so they can always be read
    h = max(0.10, min(0.30 if a.tall else 0.50, (top - 0.05) / 0.72))
    dark = {"exposure": -22, "saturation": -20, "blur": 12}
    words = fit(a, a.headline, (0.5, 0.045 + h / 2, 0.94, h), lines=2 if h < 0.2 else 3, fill=a.accent, accent="#FFFFFF", shadow=SOFT)
    return [{**p, "colour": dark}, words, {**p, "cutout": "person", "name": "Person", "colour": {"look": "pop", "look_amount": 60}, "shadow": {"opacity": 0.55, "blur": 0.02}},
            *([fit(a, a.small, (0.5, 0.92, 0.86, 0.045), font="poppins", caps=False, lines=1, box={"fill": "#000000B0", "pad": 0.4, "radius": 0.5})] if a.small else [])]


@design("sticker", "Cut-out with outline", "Shorts", "The person cut out with a white edge on a colour, as big channels do it.", wants="person")
def _sticker(a: Ask) -> list[Item]:
    p = place(a, a.photo, at=(0.5, 0.34) if a.tall else (0.74, 0.44), face_h=0.27 if a.tall else 0.50, cutout="person", name="Person", colour={"look": "pop", "look_amount": 80}, outline={"colour": "#FFFFFF", "width": 0.007},
              shadow={"opacity": 0.5, "blur": 0.03, "x": 0.01, "y": 0.01})
    deep = _dark(a.accent, 0.42)
    ground = [rect(0.5, 0.5, 1.02, 1.02, {"gradient": [a.accent, deep], "angle": 70}, name="Background"),
              {"type": "shape", "shape": "burst", "x": 0.5 if a.tall else 0.74, "y": 0.36 if a.tall else 0.5, "w": 1.5 if a.tall else 0.9, "h": (1.5 if a.tall else 0.9) * a.w / a.h, "fill": "#FFFFFF", "opacity": 0.16}]
    words = fit(a, a.headline, (0.5, 0.79, 0.92, 0.28) if a.tall else (0.28, 0.5, 0.50, 0.82), align="center" if a.tall else "left", stroke={"colour": "#000000", "width": 0.12}, accent="#FFFFFF" if _reads(a.accent) == "#111111" else "#FFE500", shadow=SOFT)
    return [*ground, p, *([shade(reach=0.5, colour=deep, strength=1.0)] if a.tall else []), words]


@design("strips", "Strips", "Shorts", "Every line on its own strip: easy to read on any photo.")
def _strips(a: Ask) -> list[Item]:
    low = _low(a)
    box = (0.5, 0.17 if low else 0.78, 0.82, 0.27) if a.tall else (0.31, 0.5, 0.48, 0.74)
    return [place(a, a.photo, at=(0.5, 0.62 if low else 0.36) if a.tall else (0.74, 0.46), face_h=0.27 if a.tall else 0.48), grade(look="punchy", look_amount=60),
            fit(a, a.headline, box, font="poppins", lines=4, line=1.42, align="center" if a.tall else "left", fill=_reads(a.accent), accent=_reads(a.accent), box={"fill": a.accent, "pad": 0.24, "radius": 0.12, "each_line": True, "slant": 4}, rotate=-2, shadow=SOFT)]


@design("news", "Breaking news", "News", "A red band and a clear line: for gaming news, sport, politics.", words=("New trailer *leaked* last night", "BREAKING"))
def _news(a: Ask) -> list[Item]:
    y, h = (0.79, 0.24) if a.tall else (0.77, 0.32)
    tag = fit(a, a.small or "BREAKING", (0.27 if a.tall else 0.15, y - h / 2 - (0.022 if a.tall else 0.04), 0.40 if a.tall else 0.22, 0.036 if a.tall else 0.07), font="poppins_black", lines=1, fill="#FFFFFF", box={"fill": "#D90429", "pad": 0.42, "radius": 0.0}, name="Tag")
    return [place(a, a.photo, at=(0.5, 0.36), face_h=0.27 if a.tall else 0.40), grade(contrast=14, vibrance=16, clarity=16), shade(reach=0.5, strength=0.7),
            rect(0.5, y, 0.94, h, "#FFFFFFF5", radius=0.04, name="Band"), rect(0.036, y, 0.014 if a.tall else 0.009, h, "#D90429"), fit(a, a.headline, (0.51, y, 0.84, h * 0.80), font="poppins", caps=False, lines=3, fill="#111111", accent="#D90429"), tag]


@design("two_hosts", "Two hosts", "News", "Two pictures side by side, one line across.", wants="two", words=("They *don't agree* on this", ""))
def _hosts(a: Ask) -> list[Item]:
    p, q = a.photos[0], a.photos[1 % len(a.photos)]
    cut = {"shape": "rect", "x": 0.5, "y": 0.5, "w": 1, "h": 1}
    if a.tall:
        one, two = place(a, p, at=(0.5, 0.22), face_h=0.21, area=(0, 0, 1, 0.5)), place(a, q, at=(0.5, 0.76), face_h=0.21, area=(0, 0.5, 1, 0.5))
        parts = [_clip(a, one, p, (0, 0, 1, 0.5), cut), _clip(a, two, q, (0, 0.5, 1, 0.5), cut), rect(0.5, 0.5, 1.02, 0.15, a.accent), fit(a, a.headline, (0.5, 0.5, 0.92, 0.12), lines=2, fill=_reads(a.accent), accent=_reads(a.accent))]
    else:
        one, two = place(a, p, at=(0.25, 0.40), face_h=0.42, area=(0, 0, 0.5, 1)), place(a, q, at=(0.75, 0.40), face_h=0.42, area=(0.5, 0, 0.5, 1))
        parts = [_clip(a, one, p, (0, 0, 0.5, 1), cut), _clip(a, two, q, (0.5, 0, 0.5, 1), cut), rect(0.5, 0.5, 0.008, 1.02, a.accent), shade(reach=0.55), fit(a, a.headline, (0.5, 0.82, 0.92, 0.26), lines=2, stroke=STROKE)]
    return [parts[0], parts[1], grade(look="punchy", look_amount=60), *parts[2:]]


def _clip(a: Ask, it: Item, p: Photo, area: tuple[float, float, float, float], cut: dict) -> Item:
    """Only the part of a photo that lies in ``area``: a crop, so it is just as easy to change in the editor."""
    k = max(a.w / p.w, a.h / p.h) * it["scale"]
    w, h = p.w * k / a.w, p.h * k / a.h
    left, top = it["x"] - w / 2, it["y"] - h / 2
    crop = {"l": max(0.0, (area[0] - left) / w), "t": max(0.0, (area[1] - top) / h), "r": max(0.0, (left + w - area[0] - area[2]) / w), "b": max(0.0, (top + h - area[1] - area[3]) / h)}
    cw, ch = p.w * (1 - crop["l"] - crop["r"]), p.h * (1 - crop["t"] - crop["b"])
    return {**it, "crop": crop, "x": area[0] + area[2] / 2, "y": area[1] + area[3] / 2, "scale": k / max(a.w / cw, a.h / ch)}


@design("versus", "Versus", "Gaming", "Two sides against each other with a lightning-bright line.", wants="two", words=("VS", ""))
def _versus(a: Ask) -> list[Item]:
    p, q = a.photos[0], a.photos[1 % len(a.photos)]
    if a.tall:
        one, two = _clip(a, place(a, p, at=(0.5, 0.24), face_h=0.24, area=(0, 0, 1, 0.5)), p, (0, 0, 1, 0.5), {}), _clip(a, place(a, q, at=(0.5, 0.74), face_h=0.24, area=(0, 0.5, 1, 0.5)), q, (0, 0.5, 1, 0.5), {})
        line = rect(0.5, 0.5, 1.3, 0.016, "#FFFFFF", rotate=-6)
    else:
        one, two = _clip(a, place(a, p, at=(0.25, 0.45), face_h=0.5, area=(0, 0, 0.5, 1)), p, (0, 0, 0.5, 1), {}), _clip(a, place(a, q, at=(0.75, 0.45), face_h=0.5, area=(0.5, 0, 0.5, 1)), q, (0.5, 0, 0.5, 1), {})
        line = rect(0.5, 0.5, 0.012, 1.4, "#FFFFFF", rotate=8)
    one["colour"], two["colour"] = {"look": "gaming", "wheels": {"all": {"h": 215, "s": 34}}}, {"look": "gaming", "wheels": {"all": {"h": 5, "s": 34}}}
    long = len(a.headline.replace("*", "")) > 6
    out = [one, two, {**line, "shadow": {"colour": "#FFFFFF", "opacity": 1, "blur": 0.02}}, fit(a, "VS" if long else a.headline, (0.5, 0.5, 0.42 if a.tall else 0.2, 0.17 if a.tall else 0.36), lines=1, stroke={"colour": "#000000", "width": 0.1}, fill={"colour": "#FFFFFF", "gradient": ["#FFFFFF", a.accent]}, rotate=-6)]
    return [*out, shade(reach=0.3), fit(a, a.headline, (0.5, 0.92, 0.92, 0.10), lines=2, stroke=STROKE)] if long else out


@design("neon", "Neon", "Gaming", "Glowing words and strong colours for gaming clips.", words=("NOBODY *expected* this", ""))
def _neon(a: Ask) -> list[Item]:
    return [place(a, a.photo, at=(0.5, 0.36) if a.tall else (0.68, 0.46), face_h=0.28 if a.tall else 0.46), grade(look="neon", vignette=-46, clarity=20), shade(reach=0.5, colour="#12002B"),
            fit(a, a.headline, (0.5, 0.79, 0.9, 0.27) if a.tall else (0.32, 0.66, 0.56, 0.56), font="russo", align="center" if a.tall else "left", glow={"colour": "#C026FF", "amount": 85}, accent="#22D3EE", stroke={"colour": "#2A0060", "width": 0.05}),
            {"type": "shape", "shape": "frame", "x": 0.5, "y": 0.5, "w": 0.95, "h": 0.97 if a.tall else 0.93, "thick": 0.008, "radius": 0.06, "fill": {"gradient": ["#22D3EE", "#C026FF"], "angle": 60}, "shadow": {"colour": "#C026FF", "opacity": 1, "blur": 0.012, "y": 0}}]


@design("level", "Level up", "Gaming", "Pixel letters and a score, like an old arcade.", words=("NEW *RECORD*", "LEVEL 99"))
def _level(a: Ask) -> list[Item]:
    return [place(a, a.photo, at=(0.5, 0.42) if a.tall else (0.6, 0.5), face_h=0.27 if a.tall else 0.45), grade(look="gaming"), {"type": "adjust", "effects": [{"type": "scanlines", "amount": 45}]}, shade("top", reach=0.4), shade(reach=0.4),
            fit(a, a.headline, (0.5, 0.82, 0.9, 0.20) if a.tall else (0.5, 0.80, 0.9, 0.26), font="pixel", lines=3, line=1.35, stroke={"colour": "#000000", "width": 0.14}, accent="#39FF14", depth={"colour": "#B91C1C", "amount": 45, "angle": 60}),
            fit(a, a.small or "LEVEL 99", (0.5, 0.075, 0.6, 0.03) if a.tall else (0.16, 0.10, 0.26, 0.06), font="pixel", lines=1, fill="#39FF14")]


@design("shock", "Look at this", "Reaction", "A ring and an arrow point at the face, an emoji reacts.", words=("Wait for *his face*", ""))
def _shock(a: Ask) -> list[Item]:
    p = place(a, a.photo, at=(0.56, 0.40) if a.tall else (0.68, 0.46), face_h=0.22 if a.tall else 0.40)
    out = [p, grade(look="pop"), shade(reach=0.5)]
    if a.photo.face:
        x0, y0, x1, y1 = head(a, a.photo, p)
        fx, fy = (x0 + x1) / 2, (y0 + y1) / 2
        d = min(0.92 * a.w, 1.32 * max((x1 - x0) * a.w, (y1 - y0) * a.h))
        fx = max(d / a.w / 2 + 0.01, min(1 - d / a.w / 2 - 0.01, fx))
        out += [{"type": "shape", "shape": "ring", "x": fx, "y": fy, "w": d / a.w, "h": d / a.h, "thick": 0.05, "fill": "#FF1F1F", "shadow": SOFT, "name": "Ring"}]
        left = fx > 0.5
        reach = min(0.34 * a.w, (fx * a.w if left else a.w - fx * a.w) - d / 2 - 0.02 * a.w)
        if reach > 0.12 * a.w:
            out += [{"type": "shape", "shape": "arrow", "x": fx + (-1 if left else 1) * (d / 2 + reach / 2) / a.w, "y": fy + 0.06, "w": reach / a.w, "h": 0.55 * reach / a.h, "rotate": (-14 if left else 194), "fill": "#FF1F1F", "outline": {"colour": "#FFFFFF", "width": 0.004}, "shadow": SOFT, "name": "Arrow"}]
    return [*out, fit(a, a.headline, (0.5, 0.80, 0.90, 0.25) if a.tall else (0.27, 0.74, 0.48, 0.44), font="luckiest", stroke={"colour": "#000000", "width": 0.13}, align="center" if a.tall else "left", rotate=-2),
            icon("u1f631", 0.14 if a.tall else 0.09, 0.13 if a.tall else 0.17, 0.2, a, rotate=-10)]


@design("comic", "Comic", "Reaction", "Dots, thick lines and a speech bubble.", words=("WHAT did he *say*?!", ""))
def _comic(a: Ask) -> list[Item]:
    y, h = (0.17, 0.27) if a.tall else (0.27, 0.46)
    w, x = (0.90, 0.5) if a.tall else (0.52, 0.29)
    return [{**place(a, a.photo, at=(0.5, 0.60) if a.tall else (0.72, 0.52), face_h=0.27 if a.tall else 0.46), "effects": [{"type": "cartoon", "amount": 80}]}, {"type": "adjust", "effects": [{"type": "halftone", "amount": 26}], "colour": {"vibrance": 50, "contrast": 14}},
            {"type": "shape", "shape": "bubble", "x": x, "y": y + h * 0.10, "w": w, "h": h * 1.2, "radius": 0.5, "fill": "#FFFFFF", "outline": {"colour": "#111111", "width": 0.006}, "name": "Bubble"},
            fit(a, a.headline, (x, y - h * 0.02, w * 0.86, h * 0.78), font="bangers", fill="#111111", accent="#E11D48")]


@design("quote", "Quote", "Podcast", "What was said, large and calm, and who said it.", words=("Discipline beats *motivation* every day", "Name of the guest"))
def _quote(a: Ask) -> list[Item]:
    out = [place(a, a.photo, at=(0.5, 0.32) if a.tall else (0.74, 0.44), face_h=0.24 if a.tall else 0.46, colour={"saturation": -100, "contrast": 16}), shade(reach=0.78, strength=0.94, colour="#0B0B10")]
    if not a.tall:
        out[1] = {**rect(0.5, 0.5, 1.02, 1.02, "#0B0B10F2"), "mask": {"shape": "gradient", "x": 0.40, "y": 0.5, "w": 1, "h": 0.34, "rotate": 90, "feather": 0}}
    box = (0.5, 0.755, 0.84, 0.23) if a.tall else (0.29, 0.52, 0.48, 0.56)
    side = "center" if a.tall else "left"
    return [*out, {"type": "text", "text": "“", "font": "dm_serif", "size": 0.17 if a.tall else 0.30, "x": 0.5 if a.tall else 0.09, "y": 0.63 if a.tall else 0.24, "fill": a.accent, "name": "Quotation mark"},
            fit(a, a.headline, box, font="dm_serif", caps=False, lines=5, align=side, biggest=0.085),
            *([fit(a, a.small, (0.5 if a.tall else 0.29, 0.92 if a.tall else 0.88, 0.7 if a.tall else 0.48, 0.026 if a.tall else 0.05), font="poppins", caps=False, lines=1, align=side, fill=a.accent)] if a.small else [])]


@design("podcast", "Podcast card", "Podcast", "The guest on a card with round corners, the topic under it.", words=("How I lost *everything* at 25", "EPISODE 12"))
def _podcast(a: Ask) -> list[Item]:
    p = a.photo
    card = (0.09, 0.10, 0.82, 0.50) if a.tall else (0.53, 0.09, 0.42, 0.82)
    pic = _clip(a, place(a, p, at=(card[0] + card[2] / 2, card[1] + card[3] * 0.45), face_h=0.20 if a.tall else 0.36, area=card), p, card, {})
    words = (0.5, 0.775, 0.84, 0.22) if a.tall else (0.27, 0.54, 0.44, 0.60)
    tag = (0.5, 0.635, 0.5, 0.024) if a.tall else (0.27, 0.15, 0.36, 0.05)
    return [rect(0.5, 0.5, 1.02, 1.02, {"gradient": ["#17171F", _dark(a.accent, 0.28)], "angle": 65}, name="Background"), {**pic, "radius": 0.09, "shadow": {"opacity": 0.7, "blur": 0.03, "y": 0.012}, "colour": {"look": "clean"}},
            fit(a, a.headline, words, font="poppins", caps=False, lines=4, align="center" if a.tall else "left"), *([fit(a, a.small, tag, font="poppins", lines=1, spacing=0.14, fill=a.accent, align="center" if a.tall else "left")] if a.small else []),
            *[rect(0.5 + (i - 14) * 0.026 if a.tall else 0.06 + i * 0.0145, 0.93, 0.010 if a.tall else 0.006, 0.012 + 0.036 * abs(math.sin(i * 1.7) * math.cos(i * 0.6)), a.accent, radius=1.0, group="wave", name="Sound wave") for i in range(29)]]


@design("magazine", "Magazine", "Clean", "A serif headline and lots of air, like a cover.", words=("The quiet *life*", "ISSUE ONE"))
def _magazine(a: Ask) -> list[Item]:
    return [place(a, a.photo, at=(0.5, 0.48) if a.tall else (0.66, 0.48), face_h=0.22 if a.tall else 0.40), grade(look="soft", contrast=8, exposure=-6), shade("top", reach=0.55 if a.tall else 1.0, strength=0.8), shade(reach=0.35, strength=0.6),
            fit(a, a.headline, (0.5, 0.15, 0.88, 0.17) if a.tall else (0.30, 0.42, 0.50, 0.56), font="dm_serif", caps=False, lines=3, shadow=SOFT, align="center" if a.tall else "left", accent=a.accent if a.accent != "#FFD400" else "#F3D9A4"),
            rect(0.5 if a.tall else 0.11, 0.905 if a.tall else 0.80, 0.16 if a.tall else 0.1, 0.002 if a.tall else 0.004, "#FFFFFF"), *([fit(a, a.small, (0.5, 0.935, 0.6, 0.018) if a.tall else (0.25, 0.86, 0.38, 0.034), font="outfit", lines=1, spacing=0.25, align="center" if a.tall else "left")] if a.small else [])]


@design("minimal", "Minimal", "Clean", "One calm line, nothing else.", words=("Do *less*. Better.", ""))
def _minimal(a: Ask) -> list[Item]:
    low = _low(a)
    return [place(a, a.photo), grade(look="clean"), shade("top" if low else "bottom", reach=0.42, strength=0.62), fit(a, a.headline, (0.5, 0.13 if low else 0.86, 0.80, 0.13) if a.tall else (0.5, 0.14 if low else 0.84, 0.86, 0.16), font="manrope", caps=False, lines=2, biggest=0.07)]


@design("film", "Film poster", "Clean", "Wide letters, black bars and film colours.", words=("The last *night*", "A true story"))
def _film(a: Ask) -> list[Item]:
    bar = 0.075 if a.tall else 0.10
    return [place(a, a.photo, at=(0.5, 0.42), face_h=0.24 if a.tall else 0.36), grade(look="blockbuster", grain=14, vignette=-34), shade(reach=0.45), rect(0.5, bar / 2, 1.02, bar, "#000000", name="Bar"), rect(0.5, 1 - bar / 2, 1.02, bar, "#000000", name="Bar"),
            fit(a, a.headline, (0.5, 0.80 if a.tall else 0.74, 0.84, 0.13 if a.tall else 0.2), font="outfit", spacing=0.12, lines=3, biggest=0.09, line=1.2), *([fit(a, a.small, (0.5, 0.895 if a.tall else 0.865, 0.6, 0.017 if a.tall else 0.032), font="outfit", spacing=0.3, lines=1, fill="#D6D3CE")] if a.small else [])]


@design("number", "Big number", "Learning", "A number everybody sees first, then what it is about.", words=("mistakes that keep you *poor*", "5"))
def _number(a: Ask) -> list[Item]:
    import re

    found = re.search(r"\d+", a.headline)
    number = a.small if a.small and len(a.small) <= 4 else found.group(0) if found else "3"
    rest = a.headline if number == a.small else (a.headline[:found.start()] + a.headline[found.end():]).strip() if found else a.headline
    return [place(a, a.photo, at=(0.62, 0.38) if a.tall else (0.74, 0.46), face_h=0.27 if a.tall else 0.46), grade(look="punchy", look_amount=70), shade(reach=0.6),
            fit(a, number, (0.22, 0.52, 0.36, 0.22) if a.tall else (0.15, 0.30, 0.24, 0.48), lines=1, fill=a.accent, biggest=0.3, stroke={"colour": "#000000", "width": 0.05}, shadow=SOFT, name="Number"), fit(a, rest, (0.5, 0.79, 0.90, 0.26) if a.tall else (0.30, 0.74, 0.52, 0.38), align="center" if a.tall else "left", stroke=STROKE)]


@design("howto", "How to", "Learning", "A check mark, a clear promise, plain colours.", words=("Edit a video in *5 minutes*", "STEP BY STEP"))
def _howto(a: Ask) -> list[Item]:
    p = a.photo
    area = (0, 0, 1, 0.58) if a.tall else (0.46, 0, 0.54, 1)
    pic = _clip(a, place(a, p, at=(0.5, 0.30) if a.tall else (0.74, 0.46), face_h=0.24 if a.tall else 0.44, area=area), p, area, {})
    ground = "#FFFFFF"
    return [rect(0.5, 0.5, 1.02, 1.02, ground, name="Background"), {**pic, "colour": {"look": "bright"}}, rect(0.5, 0.58, 1.02, 0.012, a.accent) if a.tall else rect(0.46, 0.5, 0.012, 1.02, a.accent),
            {"type": "shape", "shape": "ellipse", "x": 0.5 if a.tall else 0.10, "y": 0.58 if a.tall else 0.17, "w": 0.17 if a.tall else 0.10, "h": (0.17 if a.tall else 0.10) * a.w / a.h, "fill": "#16A34A"}, {"type": "shape", "shape": "check", "x": 0.5 if a.tall else 0.10, "y": 0.58 if a.tall else 0.17, "w": 0.09 if a.tall else 0.054, "h": (0.075 if a.tall else 0.045) * a.w / a.h, "fill": "#FFFFFF"},
            fit(a, a.headline, (0.5, 0.79, 0.88, 0.24) if a.tall else (0.235, 0.54, 0.39, 0.50), font="poppins", caps=False, lines=4, fill="#111827", accent="#16A34A", align="center" if a.tall else "left"),
            *([fit(a, a.small, (0.5, 0.945, 0.7, 0.022) if a.tall else (0.235, 0.88, 0.39, 0.045), font="poppins", lines=1, spacing=0.08, fill="#6B7280", align="center" if a.tall else "left")] if a.small else [])]


@design("money", "Money", "Business", "Green, gold and a growing line.", words=("From 0 to *10 lakh*", ""))
def _money(a: Ask) -> list[Item]:
    steps = [rect(0.12 + i * 0.105 if a.tall else 0.55 + i * 0.055, (0.60 if a.tall else 0.96) - (0.02 + 0.017 * i) * (1 if a.tall else 2.6) / 2, 0.07 if a.tall else 0.036, (0.02 + 0.017 * i) * (1 if a.tall else 2.6), {"colour": "#22C55E", "gradient": ["#86EFAC", "#15803D"], "angle": 90}, radius=0.15, opacity=0.85, group="chart", name="Chart") for i in range(8)]
    return [place(a, a.photo, at=(0.5, 0.33) if a.tall else (0.74, 0.44), face_h=0.27 if a.tall else 0.46), {**grade(contrast=16, vibrance=14, temperature=6), "colour": {"contrast": 16, "vibrance": 14, "temperature": 6, "wheels": {"shadows": {"h": 150, "s": 28}}}}, shade(reach=0.66, colour="#02140A"), *steps,
            fit(a, a.headline, (0.5, 0.78, 0.90, 0.27) if a.tall else (0.27, 0.56, 0.48, 0.70), fill={"colour": "#FFE58A", "gradient": ["#FFF3B0", "#F5B301"]}, accent="#4ADE80", stroke={"colour": "#06210F", "width": 0.09}, align="center" if a.tall else "left"), icon("u1f4b8", 0.85, 0.12 if a.tall else 0.16, 0.18, a, rotate=12)]


@design("poster", "Two-colour poster", "Business", "The photo in one strong colour, heavy white words.", words=("Stop *waiting*", ""))
def _poster(a: Ask) -> list[Item]:
    tone = a.accent if a.accent != "#FFD400" else "#E11D2E"
    return [{**place(a, a.photo, at=(0.5, 0.36) if a.tall else (0.7, 0.46), face_h=0.27 if a.tall else 0.46), "effects": [{"type": "duotone", "amount": 100, "colour": tone}], "colour": {"contrast": 30}}, shade(reach=0.6, colour=_dark(tone, 0.25)),
            fit(a, a.headline, (0.5, 0.78, 0.92, 0.32) if a.tall else (0.30, 0.52, 0.54, 0.84), lines=4, line=0.98, align="left", accent="#FFFFFF")]


@design("question", "Question", "Learning", "A huge question mark behind the person.", wants="person", words=("Why does *nobody* say this?", ""))
def _question(a: Ask) -> list[Item]:
    p = place(a, a.photo, at=(0.5, 0.42) if a.tall else (0.72, 0.48), face_h=0.25 if a.tall else 0.46)
    return [{**p, "colour": {"exposure": -30, "saturation": -40, "blur": 18}}, {"type": "text", "text": "?", "font": "poppins_black", "size": 0.56 if a.tall else 0.98, "x": 0.76 if a.tall else 0.50, "y": 0.29 if a.tall else 0.45, "fill": a.accent, "opacity": 0.95, "rotate": 8, "name": "Question mark"},
            {**p, "cutout": "person", "name": "Person", "colour": {"look": "pop", "look_amount": 60}}, shade(reach=0.5), fit(a, a.headline, (0.5, 0.81, 0.9, 0.24) if a.tall else (0.27, 0.62, 0.48, 0.56), stroke=STROKE, align="center" if a.tall else "left")]


@design("story", "Story time", "Story", "Handwriting on warm film colours.", words=("The day I *left* home", ""))
def _story(a: Ask) -> list[Item]:
    return [place(a, a.photo, at=(0.5, 0.40) if a.tall else (0.66, 0.48), face_h=0.24 if a.tall else 0.42), grade(look="kodak", vignette=-30), {"type": "adjust", "effects": [{"type": "leak", "amount": 42}]}, shade(reach=0.5, colour="#1A0D05"),
            fit(a, a.headline, (0.5, 0.80, 0.88, 0.22) if a.tall else (0.31, 0.70, 0.54, 0.46), font="permanent_marker", caps=False, lines=3, align="center" if a.tall else "left", rotate=-3, accent="#FFC46B", shadow=SOFT), {"type": "shape", "shape": "underline", "x": 0.5 if a.tall else 0.26, "y": 0.925 if a.tall else 0.935, "w": 0.5 if a.tall else 0.34, "h": 0.016 if a.tall else 0.03, "fill": "#FFC46B", "rotate": -3}]


@design("secret", "Secret", "Story", "Dark, one light on the face, a red stamp.", words=("What they *hid* from you", "TOP SECRET"))
def _secret(a: Ask) -> list[Item]:
    face = a.photo.face
    p = place(a, a.photo, at=(0.5, 0.36) if a.tall else (0.68, 0.46), face_h=0.28 if a.tall else 0.46)
    x0, y0, x1, y1 = head(a, a.photo, p)
    fx, fy = ((x0 + x1) / 2, (y0 + y1) / 2) if face else (0.5, 0.38)
    return [p, {"type": "adjust", "colour": {"exposure": -46, "saturation": -40, "contrast": 20}, "mask": {"shape": "ellipse", "x": fx, "y": fy, "w": 0.75 if a.tall else 0.42, "h": 0.42 if a.tall else 0.75, "feather": 0.42, "invert": True}, "name": "Light on the face"}, shade(reach=0.5),
            fit(a, a.headline, (0.5, 0.80, 0.9, 0.24) if a.tall else (0.28, 0.64, 0.50, 0.56), accent="#FF3B30", align="center" if a.tall else "left", stroke={"colour": "#000000", "width": 0.06}),
            fit(a, a.small or "TOP SECRET", (0.30, 0.10, 0.42, 0.045) if a.tall else (0.17, 0.14, 0.26, 0.08), font="black_ops", lines=1, fill="#FFFFFF", box={"fill": "#C81E1E", "pad": 0.35, "radius": 0.12}, rotate=-9, spacing=0.04, name="Stamp")]


@design("before_after", "Before and after", "Learning", "Two pictures with a clear line between them.", wants="two", words=("*30 days* later", ""))
def _before(a: Ask) -> list[Item]:
    p, q = a.photos[0], a.photos[1 % len(a.photos)]
    first, second = ((0, 0, 1, 0.5), (0, 0.5, 1, 0.5)) if a.tall else ((0, 0, 0.5, 1), (0.5, 0, 0.5, 1))
    one = _clip(a, place(a, p, at=(first[2] / 2, first[3] * 0.45), face_h=0.2 if a.tall else 0.4, area=first), p, first, {})
    two = _clip(a, place(a, q, at=(second[0] + second[2] / 2, second[1] + second[3] * 0.45), face_h=0.2 if a.tall else 0.4, area=second), q, second, {})
    one["colour"], two["colour"] = {"saturation": -45, "exposure": -10}, {"look": "bright"}
    tag = {"font": "poppins", "caps": True, "size": 0.026 if a.tall else 0.05, "type": "text", "fill": "#FFFFFF"}
    return [one, two, rect(0.5, 0.5, 1.02 if a.tall else 0.006, 0.006 if a.tall else 1.02, "#FFFFFF"), {**tag, "text": "Before", "x": 0.16 if a.tall else 0.09, "y": 0.06 if a.tall else 0.09, "box": {"fill": "#111111", "pad": 0.4, "radius": 0.4}},
            {**tag, "text": "After", "x": 0.86 if a.tall else 0.93, "y": 0.95 if a.tall else 0.09, "box": {"fill": "#16A34A", "pad": 0.4, "radius": 0.4}}, fit(a, a.headline, (0.5, 0.5, 0.84, 0.10) if a.tall else (0.5, 0.87, 0.8, 0.17), lines=2, stroke={"colour": "#000000", "width": 0.12})]


@design("sale", "Offer", "Business", "For products: a price, a badge, a clean ground.", words=("New *collection*", "-30%"))
def _sale(a: Ask) -> list[Item]:
    p = a.photo
    area = (0.07, 0.24, 0.86, 0.50) if a.tall else (0.48, 0.08, 0.47, 0.84)
    pic = {**_clip(a, place(a, p, at=(area[0] + area[2] / 2, area[1] + area[3] / 2), area=area), p, area, {}), "radius": 0.06, "shadow": {"opacity": 0.35, "blur": 0.025, "y": 0.012}}
    size = 0.24 if a.tall else 0.14
    bx, by = (0.82, 0.25) if a.tall else (0.50, 0.17)
    return [rect(0.5, 0.5, 1.02, 1.02, {"gradient": ["#FFF7ED", "#FED7AA"], "angle": 80}, name="Background"), pic, fit(a, a.headline, (0.5, 0.13, 0.86, 0.15) if a.tall else (0.24, 0.50, 0.40, 0.60), font="poppins_black", caps=False, lines=3, fill="#1C1917", accent="#EA580C", align="center" if a.tall else "left"),
            {"type": "shape", "shape": "burst", "x": bx, "y": by, "w": size, "h": size * a.w / a.h, "fill": "#EA580C", "rotate": 10, "name": "Badge"}, fit(a, a.small or "NEW", (bx, by, size * 0.68, size * 0.40 * a.w / a.h), font="poppins_black", lines=1, rotate=-10, name="Badge text"),
            fit(a, "Shop now", (0.5, 0.86, 0.5, 0.032) if a.tall else (0.24, 0.89, 0.26, 0.05), font="poppins", caps=False, lines=1, box={"fill": "#1C1917", "pad": 0.7, "radius": 1.0}, name="Button")]


@design("words_only", "Only words", "Clean", "No photo: a strong line on a colour.", wants="none", words=("Nobody is *coming* to save you", ""))
def _words(a: Ask) -> list[Item]:
    deep = _dark(a.accent, 0.30) if a.accent != "#FFD400" else "#1E1B4B"
    return [rect(0.5, 0.5, 1.02, 1.02, {"gradient": [deep, "#0B0B12"], "angle": 80}, name="Background"), {"type": "shape", "shape": "ellipse", "x": 0.85, "y": 0.12, "w": 0.9, "h": 0.9 * a.w / a.h, "fill": a.accent, "opacity": 0.16, "mask": {"shape": "ellipse", "x": 0.5, "y": 0.5, "w": 0.6, "h": 0.6, "feather": 0.5}},
            fit(a, a.headline, (0.5, 0.48, 0.84, 0.5) if a.tall else (0.5, 0.48, 0.84, 0.66), lines=6, biggest=0.14, align="left"), *([fit(a, a.small, (0.5, 0.88, 0.8, 0.026), font="poppins", caps=False, lines=1, fill="#CBD5E1")] if a.small else [])]


def _mirror(items: list[Item]) -> list[Item]:
    """The same design with left and right changed over; photos and words are not turned round themselves."""
    out = []
    for it in items:
        it = {**it, "x": 1 - it.get("x", 0.5)}
        if it["type"] == "shape" and it["shape"] in ("arrow", "bubble", "line"):
            if it["shape"] == "bubble":
                it["flip_h"] = True
            else:
                it["rotate"] = 180 - it.get("rotate", 0)
        elif it["type"] != "text":
            it["rotate"] = -it.get("rotate", 0)
        if c := it.get("crop"):
            it["crop"] = {**c, "l": c["r"], "r": c["l"]}
        if m := it.get("mask"):
            it["mask"] = {**m, "x": 1 - m.get("x", 0.5), "rotate": -m.get("rotate", 0)}
        out.append(it)
    return out


SIZES = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350)}


def make(key: str, a: Ask) -> dict[str, Any]:
    """A design with these words and photos, as a project for the picture editor."""
    d = DESIGNS[key]
    a = replace(a, more={k: str(a.more.get(k, example)) for k, _, example in d.fields})
    if not a.photos:
        a.photos = [Photo("background:spotlight", 1920, 1080)]
    # A wide photo with the face on its left can't be moved far enough to the right: the design is turned round instead of
    # writing over the face.
    first = a.photo.face
    turn = not a.tall and d.wants not in ("two", "four") and first is not None and (first[0] + first[2]) / 2 < 0.42
    if turn:
        a = replace(a, photos=[replace(p, face=(1 - p.face[2], p.face[1], 1 - p.face[0], p.face[3]) if p.face else None) for p in a.photos])
    items = [i for i in d.make(a) if i]
    if turn:
        items = _mirror(items)
    for i in items:
        if i.get("type") == "text" and not i["text"].strip():
            i["hidden"] = True
    return document.clean({"kind": "picture", "w": a.w, "h": a.h, "background": {"colour": "#111116"}, "tracks": [{"type": "visual", "name": "Picture", "items": items}]})


from . import designs_more  # noqa: F401 - adds its designs to the list above
