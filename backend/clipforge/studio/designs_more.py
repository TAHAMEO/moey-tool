"""Picture designs for posts, shops and occasions (0.12.0): menus, events, collages, greetings… Made the same way as those in ``templates``:
ordinary items that can all be opened and changed. Drawn by us; nothing is taken from another program.
"""

from __future__ import annotations

import math
import random
from typing import Any

from . import drawing
from .templates import (
    SOFT,
    STROKE,
    Ask,
    Item,
    Photo,
    _clip,
    _dark,
    _reads,
    design,
    fit,
    grade,
    icon,
    place,
    rect,
    shade,
)

Area = tuple[float, float, float, float]


# ------------------------------------------------------------------ parts
def _pic(a: Ask, i: int, area: Area, **more) -> Item:
    """Photo number ``i`` filling ``area`` (x, y, w, h), the face kept in sight."""
    p: Photo = a.photos[i % len(a.photos)]
    return {**_clip(a, place(a, p, at=(area[0] + area[2] / 2, area[1] + area[3] * 0.46), area=area), p, area, {}), **more}


def _ground(fill: Any) -> Item:
    return rect(0.5, 0.5, 1.02, 1.02, fill, name="Background")


def _round(a: Ask, x: float, y: float, size: float, fill: Any, shape: str = "ellipse", **more) -> Item:
    """A shape as wide as it is high; ``size`` is a share of the short side."""
    s = size * min(a.w, a.h)
    return {"type": "shape", "shape": shape, "x": x, "y": y, "w": s / a.w, "h": s / a.h, "fill": fill, **more}


def _disc(a: Ask, i: int, x: float, y: float, size: float, **more) -> Item:
    s = size * min(a.w, a.h)
    area = (x - s / a.w / 2, y - s / a.h / 2, s / a.w, s / a.h)
    return {**_pic(a, i, area), "radius": 1.0, **more}


def _lines(a: Ask, key: str, most: int = 6) -> list[str]:
    return [x.strip() for x in a.more.get(key, "").split("\n") if x.strip()][:most]


def _one(a: Ask, key: str) -> str:
    return " ".join(a.more.get(key, "").split())


def _say(a: Ask, text: str, area: Area, **more) -> list[Item]:
    return [fit(a, text, area, **{"caps": False, "font": "poppins", "lines": 1, "name": "Line", **more})] if text else []


def _many(a: Ask, most: int = 4) -> int:
    """How many lines the headline may have where a short one stands in a single line."""
    n = len(a.headline.split())
    return 1 if n <= 5 else min(most, math.ceil(n / 5))


def _rows(a: Ask, rows: list[str], area: Area, *, gap: float = 0.35, **more) -> list[Item]:
    """Lines under each other, all in the same size: that of the longest."""
    if not rows:
        return []
    step = area[3] / len(rows)
    made = [fit(a, r, (area[0], area[1] - area[3] / 2 + step * (i + 0.5), area[2], step * (1 - gap)), **{"caps": False, "font": "poppins", "lines": 1, "align": "left", "name": f"Line {i + 1}", **more}) for i, r in enumerate(rows)]
    size = min(m["size"] for m in made)
    for m in made:
        m["size"] = size
        m["y"] += size * 0.09  # small letters stand lower than their line: like this they look centred
        _edge(a, m, area[0] - area[2] / 2)
    return made


def _edge(a: Ask, m: Item, left: float) -> None:
    """Left-aligned words begin exactly at ``left``."""
    if m["align"] == "left":
        m["x"] = left + drawing.layout(m, max(4, round(m["size"] * a.h)), 10 ** 6)[1] / a.w / 2


def _pairs(a: Ask, rows: list[str], area: Area, ink: str, price: str, **more) -> list[Item]:
    """'Burger = 450' as a name on the left and a price on the right with dots between."""
    out: list[Item] = []
    cut = [r.rpartition("=") if "=" in r else (r, "", "") for r in rows]
    left, step = area[0] - area[2] / 2, area[3] / max(1, len(rows))
    names = _rows(a, [n.strip() for n, _, _ in cut], (left + area[2] * 0.34, area[1], area[2] * 0.68, area[3]), fill=ink, gap=0.45, **more)
    prices = _rows(a, [p.strip() or " " for _, _, p in cut], (area[0] + area[2] / 2 - area[2] * 0.12, area[1], area[2] * 0.24, area[3]), fill=price, gap=0.45, align="right", **more)
    size = min([m["size"] for m in [*names, *prices]], default=0)
    for i, (n, p) in enumerate(zip(names, prices, strict=True)):
        n["size"] = p["size"] = size
        _edge(a, n, left)
        p["x"] = area[0] + area[2] / 2 - drawing.layout(p, max(4, round(size * a.h)), 10 ** 6)[1] / a.w / 2
        out += [n, *([p] if p["text"].strip() else []), rect(area[0], area[1] - area[3] / 2 + step * (i + 1) - step * 0.04, area[2], 0.0016 * a.w / a.h + 0.0006, ink + "33", name="Line")]
    return out


def _button(a: Ask, text: str, area: Area, fill: str) -> list[Item]:
    return _say(a, text, area, caps=True, fill=_reads(fill), box={"fill": fill, "pad": 0.7, "radius": 1.0}, name="Button")


def _colour(a: Ask, other: str) -> str:
    """The colour the user chose; ``other`` when none was chosen."""
    return other if a.accent == "#FFD400" else a.accent


# ------------------------------------------------------------------ posts
@design("photo_letters", "Photo in the letters", "Posts", "Your photo is seen only through huge letters.", words=("SUMMER *2027*", "The best days"), fields=())
def _letters(a: Ask) -> list[Item]:
    p = a.photo
    word = fit(a, a.headline.replace("*", ""), (0.5, 0.46, 0.92, 0.62) if a.tall else (0.5, 0.45, 0.94, 0.70), font="anton", lines=3 if a.tall else 2, biggest=0.5, line=1.0, fill="#222222", accent="#222222", stroke={"colour": "#222222", "width": 0.022}, name="Headline")
    return [_ground("#F6F3EC"), {**word, "inside": {"asset": p.asset, "type": "image", "x": (p.face[0] + p.face[2]) / 2 if p.face else 0.5, "y": (p.face[1] + p.face[3]) / 2 if p.face else 0.5, "zoom": 1}},
            *_say(a, a.small, (0.5, 0.90, 0.6, 0.028) if a.tall else (0.5, 0.91, 0.5, 0.045), font="outfit", caps=True, spacing=0.3, fill="#222222")]


@design("tip", "Tip card", "Posts", "One tip on a clean card, made for swiping through.", wants="none", words=("Film in *daylight*, near a window", "Tip 1"), fields=(("text", "A sentence more", "Soft light from the side makes every phone look like a good camera."), ("name", "Your name", "@yourname")))
def _tip(a: Ask) -> list[Item]:
    c = _colour(a, "#4F46E5")
    return [_ground(c), _round(a, 0.96, 0.05, 0.75, "#FFFFFF1C"), _round(a, 0.02, 0.98, 0.55, "#FFFFFF14"),
            *_say(a, a.small, (0.20, 0.12, 0.24, 0.026) if a.tall else (0.13, 0.15, 0.16, 0.045), fill=_dark(c, 0.55), caps=True, box={"fill": "#FFFFFF", "pad": 0.55, "radius": 1.0}, name="Number"),
            fit(a, a.headline, (0.5, 0.40, 0.84, 0.36) if a.tall else (0.5, 0.42, 0.88, 0.38), font="poppins_black", caps=False, lines=4, biggest=0.09, align="left", fill=_reads(c), accent="#FFE45E"),
            *_say(a, _one(a, "text"), (0.5, 0.70, 0.84, 0.13) if a.tall else (0.5, 0.75, 0.88, 0.14), lines=4, biggest=0.032, align="left", line=1.35, fill=_reads(c) + "D9"),
            *_say(a, _one(a, "name"), (0.27, 0.93, 0.38, 0.019) if a.tall else (0.2, 0.93, 0.28, 0.034), align="left", fill=_reads(c) + "B0"), {"type": "shape", "shape": "arrow", "x": 0.88, "y": 0.93, "w": 0.09, "h": 0.05 * a.w / a.h, "fill": _reads(c), "name": "Swipe"}]


@design("checklist", "Checklist", "Posts", "A title and up to six points with a check mark each.", wants="none", words=("Before you *post*", "Save this"), fields=(("lines", "The points", "Is the first second strong?\nCan it be read without sound?\nIs there one clear idea?\nDoes it end with a question?"),))
def _check(a: Ask) -> list[Item]:
    rows, c = _lines(a, "lines"), _colour(a, "#16A34A")
    area = (0.56, 0.60, 0.72, min(0.52, 0.12 * len(rows))) if a.tall else (0.70, 0.5, 0.46, min(0.8, 0.15 * len(rows)))
    step = area[3] / max(1, len(rows))
    ticks = [x for i in range(len(rows)) for y in [area[1] - area[3] / 2 + step * (i + 0.5)] for x in (_round(a, area[0] - area[2] / 2 - (0.075 if a.tall else 0.05), y, 0.075, c, name="Tick"), _round(a, area[0] - area[2] / 2 - (0.075 if a.tall else 0.05), y, 0.04, "#FFFFFF", "check", name="Tick"))]
    return [_ground("#FFFDF5"), rect(0.5, 0.012, 1.02, 0.03, c), fit(a, a.headline, (0.5, 0.19, 0.84, 0.20) if a.tall else (0.22, 0.46, 0.34, 0.5), font="poppins_black", caps=False, lines=3, biggest=0.085, fill="#18181B", accent=c, align="center" if a.tall else "left"),
            *ticks, *_rows(a, rows, area, fill="#27272A"), *_say(a, a.small, (0.5, 0.93, 0.5, 0.022) if a.tall else (0.22, 0.88, 0.3, 0.036), fill="#71717A", caps=True, spacing=0.2)]


@design("quote_card", "Quote card", "Posts", "Large quotation marks, calm paper, a name.", wants="none", words=("You don't have to be *great* to start. You have to start.", "Your name"))
def _quote_card(a: Ask) -> list[Item]:
    c = _colour(a, "#B4532A")
    return [{"type": "image", "asset": "background:paper", "fit": "cover", "name": "Paper", "colour": {"exposure": 10, "saturation": -30}}, *_say(a, "“", (0.5, 0.20, 0.30, 0.22) if a.tall else (0.12, 0.30, 0.16, 0.42), font="dm_serif", biggest=0.5, fill=c, name="Quotation mark"),
            fit(a, a.headline, (0.5, 0.52, 0.80, 0.44) if a.tall else (0.55, 0.47, 0.72, 0.60), font="dm_serif", caps=False, lines=6, line=1.18, biggest=0.075 if a.tall else 0.095, fill="#292524", accent=c, align="center" if a.tall else "left"),
            rect(0.5 if a.tall else 0.24, 0.80 if a.tall else 0.84, 0.10, 0.003, c), *_say(a, a.small, (0.5, 0.85, 0.6, 0.026) if a.tall else (0.55, 0.90, 0.72, 0.045), font="outfit", fill="#57534E", align="center" if a.tall else "left")]


@design("news_card", "News card", "Posts", "The photo on top, the headline under it, date and source.", words=("The city opens its *longest* bridge", "LOCAL NEWS"), fields=(("name", "Source or date", "Monday, 8 March"),))
def _news_card(a: Ask) -> list[Item]:
    c = _colour(a, "#DC2626")
    if a.tall:
        return [_ground("#FFFFFF"), _pic(a, 0, (0, 0, 1, 0.56)), rect(0.5, 0.56, 1.02, 0.008, c), *_say(a, a.small, (0.5, 0.56, 0.6, 0.022), caps=True, box={"fill": c, "pad": 0.6, "radius": 0.15}, fill=_reads(c)),
                fit(a, a.headline, (0.5, 0.75, 0.86, 0.24), font="archivo", caps=False, lines=4, biggest=0.07, fill="#111111", accent=c), *_say(a, _one(a, "name"), (0.5, 0.94, 0.7, 0.02), fill="#6B7280")]
    return [_ground("#FFFFFF"), _pic(a, 0, (0.46, 0, 0.54, 1)), rect(0.46, 0.5, 0.008, 1.02, c), *_say(a, a.small, (0.15, 0.13, 0.20, 0.036), caps=True, box={"fill": c, "pad": 0.6, "radius": 0.15}, fill=_reads(c)),
            fit(a, a.headline, (0.235, 0.52, 0.39, 0.56), font="archivo", caps=False, lines=5, fill="#111111", accent=c, align="left"), *_say(a, _one(a, "name"), (0.235, 0.91, 0.39, 0.036), fill="#6B7280", align="left")]


@design("ring", "Round photo", "Posts", "The photo in a circle with a coloured ring, words beside it.", words=("Meet the *new* host", "Every Friday"))
def _ring(a: Ask) -> list[Item]:
    c = _colour(a, "#F97316")
    x, y, s = (0.5, 0.36, 0.78) if a.tall else (0.73, 0.5, 0.80)
    if a.h == a.w:
        y, s = 0.35, 0.58
    return [_ground({"gradient": ["#12121C", _dark(c, 0.34)], "angle": 70}), _round(a, x + 0.05, y - 0.03, s * 1.12, c, opacity=0.25), _round(a, x, y, s * 1.07, {"gradient": [c, "#FFFFFF"], "angle": 40}, name="Ring"), _disc(a, 0, x, y, s),
            fit(a, a.headline, (0.5, 0.79, 0.88, 0.20) if a.tall else (0.26, 0.47, 0.44, 0.56), font="poppins_black", caps=False, lines=3, accent=c, align="center" if a.tall else "left"), *_say(a, a.small, (0.5, 0.935, 0.6, 0.026) if a.tall else (0.26, 0.86, 0.44, 0.045), fill="#CBD5E1", align="center" if a.tall else "left")]


# ------------------------------------------------------------------ business
@design("menu", "Menu or price list", "Business", "Names on the left, prices on the right.", words=("Our *menu*", "Open every day until 11"), fields=(("lines", "The list (name = price)", "Chicken burger = 450\nCheese fries = 280\nMango shake = 320\nClub sandwich = 390\nBrownie = 250"),))
def _menu(a: Ask) -> list[Item]:
    rows, c = _lines(a, "lines", 9), _colour(a, "#F59E0B")
    if a.tall:
        return [_ground("#1C1410"), _pic(a, 0, (0, 0, 1, 0.38)), {**rect(0.5, 0.20, 1.02, 0.42, "#1C1410"), "mask": {"shape": "gradient", "x": 0.5, "y": 0.78, "w": 1, "h": 0.55, "feather": 0}, "name": "Shade"},
                fit(a, a.headline, (0.5, 0.32, 0.86, 0.12), font="shrikhand", caps=False, lines=_many(a), accent=c, shadow=SOFT), *_pairs(a, rows, (0.5, 0.645, 0.80, 0.46), "#FDF6EC", c), *_say(a, a.small, (0.5, 0.94, 0.7, 0.022), fill="#D6C7B5")]
    return [_ground("#1C1410"), _pic(a, 0, (0, 0, 0.42, 1)), {**rect(0.22, 0.5, 0.44, 1.02, "#1C1410"), "mask": {"shape": "gradient", "x": 0.72, "y": 0.5, "w": 1, "h": 0.5, "rotate": -90, "feather": 0}, "name": "Shade"},
            fit(a, a.headline, (0.68, 0.15, 0.52, 0.17), font="shrikhand", caps=False, lines=_many(a), accent=c), *_pairs(a, rows, (0.68, 0.56, 0.52, 0.60), "#FDF6EC", c), *_say(a, a.small, (0.68, 0.93, 0.5, 0.036), fill="#D6C7B5")]


@design("event", "Event poster", "Business", "The photo in one strong colour, a huge title, date and place.", words=("NIGHT *OF* MUSIC", "Live on stage"), fields=(("when", "When", "SAT 14 JUNE · 8 PM"), ("where", "Where", "Open Air Theatre"), ("button", "What to do", "Tickets at the door")))
def _event(a: Ask) -> list[Item]:
    c = _colour(a, "#FF3D81")
    middle = (0.5, 0.50, 0.90, 0.38) if a.tall else (0.36, 0.44, 0.62, 0.58)
    side = {"align": "center"} if a.tall else {"align": "left"}
    return [{**_pic(a, 0, (0, 0, 1, 1)), "colour": {"saturation": -100, "contrast": 30}}, {**_ground({"gradient": ["#2B0A6B", c], "angle": 75}), "blend": "multiply", "name": "Colour"}, {**_ground({"gradient": ["#2A0F55", "#000000"], "angle": 75}), "blend": "screen", "name": "Colour of the shadows"}, shade(reach=0.5, strength=0.7),
            *_say(a, a.small, (0.5, 0.25, 0.6, 0.026) if a.tall else (0.36, 0.10, 0.62, 0.044), caps=True, spacing=0.3, **side), fit(a, a.headline, middle, font="anton", lines=4, line=1.0, accent="#FFE45E", **side),
            *_say(a, _one(a, "when"), (0.5, 0.78, 0.86, 0.045) if a.tall else (0.36, 0.80, 0.62, 0.07), font="bebas", fill="#FFE45E", spacing=0.06, **side), *_say(a, _one(a, "where"), (0.5, 0.84, 0.8, 0.028) if a.tall else (0.36, 0.89, 0.62, 0.045), **side),
            *_button(a, _one(a, "button"), (0.5, 0.915, 0.5, 0.022) if a.tall else (0.83, 0.87, 0.24, 0.044), "#FFFFFF")]


@design("opening", "Opening", "Business", "Gold on dark, with confetti: a shop, a channel, an office opens.", wants="none", words=("Grand *opening*", "You are invited"), fields=(("when", "When", "Friday 5 PM"), ("where", "Where", "Main Market, Shop 12")))
def _opening(a: Ask) -> list[Item]:
    gold = {"colour": "#F5C451", "gradient": ["#FFF0BF", "#D99A1F"], "angle": 80}
    r = random.Random(7)
    bits = [_round(a, r.random(), r.random() ** 1.6 * 0.30 if i % 4 else 1 - r.random() ** 1.6 * 0.18, 0.012 + 0.016 * (i % 4) / 3, ("#F5C451", "#FFFFFF", "#E0483E", "#FFF0BF")[i % 4], ("rect", "ellipse", "star")[i % 3], rotate=i * 47 % 180, name="Confetti", group="confetti") for i in range(70)]
    return [_ground({"gradient": ["#1A1030", "#0A0712"], "angle": 90}), _round(a, 0.5, 0.42, 1.3, "#F5C451", opacity=0.10, mask={"shape": "ellipse", "x": 0.5, "y": 0.5, "w": 0.5, "h": 0.5, "feather": 0.5}), *bits,
            *_say(a, a.small, (0.5, 0.28, 0.6, 0.026) if a.tall else (0.5, 0.17, 0.4, 0.044), font="outfit", caps=True, spacing=0.3, fill="#F1E3C0"), fit(a, a.headline, (0.5, 0.45, 0.88, 0.26) if a.tall else (0.5, 0.44, 0.80, 0.38), font="shrikhand", caps=False, lines=2, fill=gold, accent="#FFFFFF", shadow=SOFT),
            *_say(a, _one(a, "when"), (0.5, 0.67, 0.8, 0.045) if a.tall else (0.5, 0.73, 0.6, 0.07)), *_say(a, _one(a, "where"), (0.5, 0.73, 0.8, 0.028) if a.tall else (0.5, 0.82, 0.6, 0.045), fill="#D9CFE8")]


@design("review_card", "Customer review", "Business", "Five stars, what was said, who said it.", words=("They answered in *ten minutes* and fixed it the same day.", "Sara, Lahore"))
def _review_card(a: Ask) -> list[Item]:
    c = _colour(a, "#0F766E")
    y = 0.36 if a.tall else 0.24
    stars = [_round(a, 0.5 + (i - 2) * (0.085 if a.tall else 0.05), y, 0.075, "#F59E0B", "star", name="Star", group="stars") for i in range(5)]
    card = rect(0.5, 0.56, 0.88, 0.62, "#FFFFFF", radius=0.10, shadow={"opacity": 0.28, "blur": 0.03, "y": 0.01}, name="Card") if a.tall else rect(0.5, 0.52, 0.86, 0.78, "#FFFFFF", radius=0.10, shadow={"opacity": 0.28, "blur": 0.03, "y": 0.01}, name="Card")
    return [_ground({"gradient": [c, _dark(c, 0.45)], "angle": 80}), card, _disc(a, 0, 0.5, 0.24 if a.tall else 0.12, 0.26 if a.tall else 0.22, outline={"colour": "#FFFFFF", "width": 0.01}), *[{**s, "y": y + ((0.02 if a.h > a.w * 1.1 else 0.06) if a.tall else 0.06)} for s in stars],
            fit(a, a.headline, (0.5, 0.58, 0.74, 0.28) if a.tall else (0.5, 0.56, 0.74, 0.34), font="poppins", caps=False, lines=5, line=1.22, biggest=0.055, fill="#1F2937", accent=c), *_say(a, a.small, (0.5, 0.79, 0.6, 0.025) if a.tall else (0.5, 0.82, 0.5, 0.042), fill="#6B7280")]


@design("for_sale", "For sale", "Business", "A car, a phone, a flat: photo, the facts, the price.", words=("Honda *City* 2021", "PKR 3,950,000"), fields=(("lines", "The facts", "One owner\n42,000 km\nFull history"), ("button", "Contact", "Call 0300 1234567")))
def _for_sale(a: Ask) -> list[Item]:
    c, facts = _colour(a, "#2563EB"), _lines(a, "lines", 4)
    if a.tall:
        pills = [fit(a, f, (0.06 + 0.88 / len(facts) * (i + 0.5), 0.735, 0.80 / len(facts), 0.022), font="poppins", caps=False, lines=1, fill="#1F2937", box={"fill": "#E8EDF7", "pad": 0.5, "radius": 0.4}, name="Fact") for i, f in enumerate(facts)]
        return [_ground("#FFFFFF"), _pic(a, 0, (0, 0, 1, 0.54)), fit(a, a.headline, (0.5, 0.64, 0.88, 0.10), font="poppins_black", caps=False, lines=2, fill="#0F172A", accent=c), *_same(pills), rect(0.5, 0.91, 1.02, 0.20, c), fit(a, a.small or " ", (0.5, 0.873, 0.86, 0.07), font="poppins_black", caps=False, lines=1, fill=_reads(c), name="Price"),
                *_say(a, _one(a, "button"), (0.5, 0.95, 0.7, 0.026), fill=_reads(c))]
    return [_ground("#FFFFFF"), _pic(a, 0, (0, 0, 0.60, 1)), fit(a, a.headline, (0.80, 0.20, 0.35, 0.26), font="poppins_black", caps=False, lines=2, fill="#0F172A", accent=c), *_rows(a, facts, (0.80, 0.49, 0.32, 0.24), fill="#334155", align="center"), rect(0.805, 0.82, 0.41, 0.40, c),
            fit(a, a.small or " ", (0.80, 0.76, 0.35, 0.14), font="poppins_black", caps=False, lines=1, fill=_reads(c), name="Price"), *_say(a, _one(a, "button"), (0.80, 0.90, 0.33, 0.05), fill=_reads(c))]


def _same(items: list[Item]) -> list[Item]:
    size = min((i["size"] for i in items), default=0)
    return [{**i, "size": size} for i in items]


@design("we_hire", "We are hiring", "Business", "Who you look for, what you offer, how to reach you.", words=("Video *editor* wanted", "WE ARE HIRING"), fields=(("lines", "What you offer", "Work from home\nGood pay\nFriendly team"), ("button", "How to reach you", "Write to us today")))
def _we_hire(a: Ask) -> list[Item]:
    c, rows = _colour(a, "#7C3AED"), _lines(a, "lines", 4)
    if a.tall:
        return [_ground(c), _round(a, 0.98, 0.02, 0.8, "#FFFFFF1A"), _disc(a, 0, 0.72, 0.21, 0.62 if a.h > a.w * 1.1 else 0.36, outline={"colour": "#FFFFFF", "width": 0.012}), *_say(a, a.small, (0.24, 0.07, 0.34, 0.024), caps=True, fill=c, box={"fill": "#FFFFFF", "pad": 0.5, "radius": 0.25}),
                fit(a, a.headline, (0.5, 0.52, 0.86, 0.22), font="poppins_black", caps=False, lines=3, align="left", fill=_reads(c), accent="#FFE45E"), *_rows(a, [f"•  {r}" for r in rows], (0.5, 0.74, 0.86, 0.15), biggest=0.034, fill=_reads(c)), *_button(a, _one(a, "button"), (0.5, 0.905, 0.64, 0.028), "#FFFFFF")]
    return [_ground(c), _round(a, 0.95, 0.05, 1.3, "#FFFFFF1A"), _disc(a, 0, 0.77, 0.5, 0.78, outline={"colour": "#FFFFFF", "width": 0.012}), *_say(a, a.small, (0.16, 0.11, 0.2, 0.04), caps=True, fill=c, box={"fill": "#FFFFFF", "pad": 0.5, "radius": 0.25}),
            fit(a, a.headline, (0.29, 0.36, 0.48, 0.34), font="poppins_black", caps=False, lines=2, align="left", fill=_reads(c), accent="#FFE45E"), *_rows(a, [f"•  {r}" for r in rows], (0.29, 0.67, 0.48, 0.24), biggest=0.05, fill=_reads(c)), *_button(a, _one(a, "button"), (0.19, 0.89, 0.24, 0.045), "#FFFFFF")]


@design("giveaway", "Giveaway", "Business", "A present, the prize, what one has to do.", words=("WIN a *new phone*", "GIVEAWAY"), fields=(("lines", "What to do", "Follow us\nLike this post\nTag two friends"), ("when", "Until when", "Ends on Sunday")))
def _giveaway(a: Ask) -> list[Item]:
    c, rows = _colour(a, "#EC4899"), _lines(a, "lines", 4)
    rays = [{"type": "shape", "shape": "triangle", "x": 0.5 + 0.55 * math.cos(i * math.tau / 14) * min(a.w, a.h) / a.w * 1.25, "y": 0.40 + 0.55 * math.sin(i * math.tau / 14) * min(a.w, a.h) / a.h * 1.25, "w": 0.24 * min(a.w, a.h) / a.w * 1.1, "h": 1.35 * min(a.w, a.h) / a.h, "fill": "#FFFFFF", "opacity": 0.10, "rotate": math.degrees(i * math.tau / 14) - 90, "name": "Ray", "group": "rays"} for i in range(14)]
    if a.tall:
        return [_ground(c), *rays, *_say(a, a.small, (0.5, 0.085, 0.6, 0.032), font="poppins_black", caps=True, fill=c, box={"fill": "#FFFFFF", "pad": 0.55, "radius": 1.0}), fit(a, a.headline, (0.5, 0.225, 0.90, 0.17), font="lilita", lines=2, stroke={"colour": _dark(c, 0.4), "width": 0.10}, accent="#FFE45E"),
                _disc(a, 0, 0.5, 0.49, 0.60 if a.h > a.w * 1.1 else 0.33, outline={"colour": "#FFFFFF", "width": 0.014}), icon("u1f381", 0.76, 0.62 if a.h > a.w * 1.1 else 0.60, 0.20, a), *_rows(a, [f"{i + 1}.  {r}" for i, r in enumerate(rows)], (0.5, 0.79, 0.62, 0.17), biggest=0.04, fill="#FFFFFF"), *_say(a, _one(a, "when"), (0.5, 0.935, 0.7, 0.024), fill="#FFFFFF")]
    return [_ground(c), *rays, _disc(a, 0, 0.75, 0.48, 0.76, outline={"colour": "#FFFFFF", "width": 0.014}), icon("u1f381", 0.90, 0.80, 0.30, a), *_say(a, a.small, (0.16, 0.12, 0.2, 0.05), font="poppins_black", caps=True, fill=c, box={"fill": "#FFFFFF", "pad": 0.55, "radius": 1.0}),
            fit(a, a.headline, (0.28, 0.37, 0.46, 0.32), font="lilita", lines=2, align="left", stroke={"colour": _dark(c, 0.4), "width": 0.10}, accent="#FFE45E"), *_rows(a, [f"{i + 1}.  {r}" for i, r in enumerate(rows)], (0.28, 0.70, 0.46, 0.26), biggest=0.055, fill="#FFFFFF"), *_say(a, _one(a, "when"), (0.28, 0.92, 0.46, 0.04), fill="#FFFFFF", align="left")]


@design("product_facts", "Product with facts", "Business", "The product in the middle, up to four good reasons round it.", wants="person", words=("The *quiet* fan", "PKR 7,900"), fields=(("lines", "Good reasons", "Silent at night\nCharges in 1 hour\n2 years guarantee\nWeighs 300 g"),))
def _facts(a: Ask) -> list[Item]:
    c, rows, cut = _colour(a, "#0EA5E9"), _lines(a, "lines", 4), a.photo.person > 0.02
    product = {**place(a, a.photo), "cutout": "person", "fit": "contain", "scale": 0.62 if a.tall else 0.66, "x": 0.5, "y": 0.52, "shadow": {"opacity": 0.4, "blur": 0.03, "y": 0.02}} if cut else _disc(a, 0, 0.5, 0.52 if not a.tall or a.h < a.w * 1.1 else 0.50, 0.62 if a.h > a.w * 1.1 else 0.52, shadow={"opacity": 0.35, "blur": 0.03, "y": 0.012})
    spots = [(0.20, 0.29), (0.80, 0.29), (0.20, 0.71), (0.80, 0.71)] if a.tall else [(0.16, 0.36), (0.84, 0.36), (0.16, 0.68), (0.84, 0.68)]
    tags = _same([fit(a, r, (*spots[i], 0.32 if a.tall else 0.25, 0.055 if a.tall else 0.09), font="poppins", caps=False, lines=2, biggest=0.03 if a.tall else 0.045, fill="#0F172A", box={"fill": "#FFFFFF", "pad": 0.55, "radius": 0.3}, shadow={"opacity": 0.18, "blur": 0.012, "y": 0.004}, name="Reason") for i, r in enumerate(rows)])
    return [_ground({"gradient": ["#FFFFFF", "#DCEBF7"], "angle": 90}), _round(a, 0.5, 0.50 if a.h > a.w * 1.1 else 0.52, 0.92 if a.h > a.w * 1.1 else 0.70, c, opacity=0.16), product, *tags,
            fit(a, a.headline, (0.5, 0.105, 0.88, 0.12) if a.tall else (0.5, 0.10, 0.7, 0.13), font="poppins_black", caps=False, lines=2 if a.tall else 1, fill="#0F172A", accent=c), *_say(a, a.small, (0.5, 0.90, 0.5, 0.038) if a.tall else (0.5, 0.92, 0.3, 0.055), font="poppins_black", caps=True, fill=_reads(c), box={"fill": c, "pad": 0.6, "radius": 1.0}, name="Price")]


@design("week", "Week plan", "Business", "What happens on which day: lessons, streams, opening hours.", words=("This *week*", ""), wants="none", fields=(("lines", "Day = what", "Mon = Live at 8 PM\nWed = New video\nFri = Questions\nSun = Rest"),))
def _week(a: Ask) -> list[Item]:
    c, rows = _colour(a, "#6D28D9"), [r.partition("=")[::2] for r in _lines(a, "lines", 7)]
    top, bottom, x0, wide = (0.27, 0.94, 0.5, 0.88) if a.tall else (0.06, 0.94, 0.67, 0.60)
    step, out = (bottom - top) / max(1, len(rows)), []
    for i, (_day, _what) in enumerate(rows):
        y = top + step * (i + 0.5)
        out += [rect(x0, y, wide, step * 0.84, "#FFFFFF", radius=0.35, name="Row"), rect(x0 - wide * 0.385, y, wide * 0.23, step * 0.84, c, radius=0.35, name="Day")]
    days = _same([fit(a, d.strip() or " ", (x0 - wide * 0.385, top + step * (i + 0.5), wide * 0.18, step * 0.34), font="poppins_black", lines=1, biggest=0.05, fill=_reads(c), name="Day") for i, (d, _) in enumerate(rows)])
    return [_ground({"gradient": [_dark(c, 0.55), _dark(c, 0.25)], "angle": 80}), *out, *days, *_rows(a, [w.strip() or " " for _, w in rows], (x0 + wide * 0.13, (top + bottom) / 2, wide * 0.66, bottom - top), gap=0.62, biggest=0.045, fill="#1F2937"),
            fit(a, a.headline, (0.5, 0.14, 0.86, 0.14) if a.tall else (0.18, 0.46, 0.27, 0.42), font="poppins_black", caps=False, lines=2, accent="#FFE45E", align="center" if a.tall else "left"), *_say(a, a.small, (0.5, 0.235, 0.7, 0.022) if a.tall else (0.18, 0.80, 0.27, 0.04), fill="#E9D5FF")]


# ------------------------------------------------------------------ occasions
def _balloon(a: Ask, x: float, y: float, s: float, fill: str) -> list[Item]:
    m = min(a.w, a.h)
    more = {"group": f"balloon{round(x * 100)}{round(y * 100)}", "name": "Balloon"}
    return [rect(x, y + s * m / a.h * 0.95, 0.002, s * m / a.h * 0.9, "#9CA3AF", **more), {"type": "shape", "shape": "ellipse", "x": x, "y": y, "w": s * m / a.w * 0.82, "h": s * m / a.h, "fill": {"gradient": [fill, _dark(fill, 0.72)], "angle": 60}, **more},
            {"type": "shape", "shape": "ellipse", "x": x - s * m / a.w * 0.17, "y": y - s * m / a.h * 0.22, "w": s * m / a.w * 0.16, "h": s * m / a.h * 0.24, "fill": "#FFFFFF", "opacity": 0.45, "rotate": 24, **more}]


@design("birthday_card", "Birthday", "Occasions", "Balloons, a photo in a circle, the name.", words=("Happy birthday *Sara*!", "Have a wonderful year"))
def _birthday(a: Ask) -> list[Item]:
    colours = ("#F43F5E", "#F59E0B", "#3B82F6", "#22C55E", "#A855F7", "#EC4899")
    spots = [(0.12, 0.14, 0.26), (0.88, 0.12, 0.28), (0.26, 0.07, 0.20), (0.75, 0.05, 0.18), (0.05, 0.36, 0.20), (0.95, 0.36, 0.20)] if a.tall else [(0.05, 0.20, 0.30), (0.95, 0.20, 0.32), (0.14, 0.10, 0.22), (0.97, 0.62, 0.24), (0.04, 0.62, 0.24), (0.60, 0.07, 0.18)]
    big = a.h > a.w * 1.1
    x, y, s = (0.5, 0.40, 0.66 if big else 0.44) if a.tall else (0.31, 0.5, 0.70)
    return [_ground({"gradient": ["#FFF1F5", "#FDE4C8"], "angle": 80}), *[i for k, (bx, by, bs) in enumerate(spots) for i in _balloon(a, bx, by, bs, colours[k])], _round(a, x, y, s * 1.09, "#FFFFFF", shadow={"opacity": 0.25, "blur": 0.02, "y": 0.008}), _disc(a, 0, x, y, s),
            fit(a, a.headline, (0.5, 0.75, 0.88, 0.19) if a.tall else (0.70, 0.46, 0.38, 0.46), font="lilita", caps=False, lines=3, fill="#3B1D4F", accent="#E11D74"), *_say(a, a.small, (0.5, 0.90, 0.8, 0.032) if a.tall else (0.72, 0.80, 0.40, 0.05), fill="#7C5C76")]


@design("wedding", "Wedding invitation", "Occasions", "Fine lines, two names, the day and the place.", wants="none", words=("Ayesha *&* Omar", "are getting married"), fields=(("when", "When", "Saturday, 12 December, 7 PM"), ("where", "Where", "Rose Garden Hall, Lahore")))
def _wedding(a: Ask) -> list[Item]:
    c = _colour(a, "#A47B3C")
    m = min(a.w, a.h)
    def leaf(x: float, y: float, turn: float, flip: int) -> list[Item]:
        out = []
        for k in range(7):
            d = 0.035 + 0.032 * k
            r = math.radians(turn)
            for side in (-1, 1):
                out.append({"type": "shape", "shape": "ellipse", "x": x + (math.cos(r) * d - math.sin(r) * side * 0.022) * m / a.w, "y": y + (math.sin(r) * d + math.cos(r) * side * 0.022) * m / a.h, "w": (0.050 - 0.004 * k) * m / a.w, "h": (0.019 - 0.0014 * k) * m / a.h, "fill": ("#8FA58B", "#B7C6AE")[(k + side) % 2], "rotate": turn + side * 42, "name": "Leaf", "group": f"leaf{flip}"})
        return out
    corners = [i for n, (x, y, r) in enumerate(((0.07, 0.05, 45), (0.93, 0.05, 135), (0.07, 0.95, -45), (0.93, 0.95, -135))) for i in [*leaf(x, y, r + 32, n), *leaf(x, y, r - 32, n)]]
    frame = {"type": "shape", "shape": "frame", "x": 0.5, "y": 0.5, "fill": c, "filled": False}
    return [_ground("#FBF7F0"), {**frame, "w": 0.90, "h": 1 - 0.10 * a.w / a.h if a.tall else 0.86, "thick": 0.004}, {**frame, "w": 0.87, "h": 1 - 0.13 * a.w / a.h if a.tall else 0.80, "thick": 0.0015}, *corners,
            fit(a, a.headline, (0.5, 0.42, 0.74, 0.26) if a.tall else (0.5, 0.38, 0.62, 0.30), font="instrument_serif", caps=False, lines=3 if a.tall else 1, line=1.08, biggest=0.12, fill="#3F342A", accent=c), *_say(a, a.small, (0.5, 0.60, 0.6, 0.026) if a.tall else (0.5, 0.575, 0.4, 0.044), font="outfit", spacing=0.12, fill="#6B5D4D"),
            rect(0.5, 0.655 if a.tall else 0.645, 0.12, 0.0018, c), *_say(a, _one(a, "when"), (0.5, 0.71, 0.70, 0.028) if a.tall else (0.5, 0.715, 0.5, 0.046), font="outfit", fill="#3F342A"), *_say(a, _one(a, "where"), (0.5, 0.755, 0.70, 0.024) if a.tall else (0.5, 0.79, 0.5, 0.038), font="outfit", fill="#6B5D4D")]


@design("festival", "Eid and festivals", "Occasions", "A crescent, lanterns and stars at night.", wants="none", words=("Eid *Mubarak*", "Peace and joy to you and your family"))
def _festival(a: Ask) -> list[Item]:
    night, gold, m = _colour(a, "#0B3B4A"), "#F3C969", min(a.w, a.h)
    top, low = _dark(night, 0.95), _dark(night, 0.38)
    cx, cy, s = (0.5, 0.27, 0.46) if a.tall else (0.80, 0.40, 0.56)
    r = random.Random(3)
    stars = [_round(a, r.random(), r.random() * 0.8, 0.020 if i % 6 == 0 else 0.0045 + 0.003 * (i % 3), "#FFE9B8", "star" if i % 6 == 0 else "ellipse", opacity=0.4 + 0.2 * (i % 4), name="Star", group="stars") for i in range(64)]
    def lamp(x: float, drop: float, k: float) -> list[Item]:
        g = {"group": f"lamp{round(x * 100)}", "name": "Lantern"}
        y, w, h = drop, 0.085 * k * m / a.w, 0.15 * k * m / a.h
        return [rect(x, (y - h) / 2, 0.0022, max(0.01, y - h), gold, **g), {"type": "shape", "shape": "ellipse", "x": x, "y": y, "w": w * 3.4, "h": h * 2.6, "fill": "#FFB93C", "opacity": 0.30, "mask": {"shape": "ellipse", "x": 0.5, "y": 0.5, "w": 0.4, "h": 0.4, "feather": 0.6}, **g},
                {"type": "shape", "shape": "triangle", "x": x, "y": y - h * 0.68, "w": w * 0.8, "h": h * 0.38, "fill": gold, **g}, {"type": "shape", "shape": "hexagon", "x": x, "y": y, "w": w, "h": h, "fill": {"gradient": ["#FFE9A8", "#F59E0B"], "angle": 90}, **g}, {"type": "shape", "shape": "hexagon", "x": x, "y": y, "w": w, "h": h, "fill": _dark(gold, 0.75), "filled": False, "thick": 0.07, **g},
                rect(x, y, w * 0.06, h * 0.9, _dark(gold, 0.75), **g), rect(x, y + h * 0.56, w * 0.6, h * 0.09, gold, **g)]
    lamps = [*lamp(0.12, 0.24, 1.15), *lamp(0.27, 0.13, 0.85), *lamp(0.88, 0.22, 1.1), *lamp(0.74, 0.11, 0.8)] if a.tall else [*lamp(0.06, 0.34, 1.2), *lamp(0.15, 0.20, 0.9), *lamp(0.95, 0.24, 1.0)]
    moon = {**_round(a, cx, cy, s, {"gradient": ["#FFF3C9", gold], "angle": 60}, name="Moon"), "glow": None, "mask": {"shape": "ellipse", "x": 0.66, "y": 0.42, "w": 0.82, "h": 0.82, "feather": 0.004, "invert": True}, "shadow": {"colour": "#FFD98A", "opacity": 0.55, "blur": 0.03, "y": 0}}
    side = {"align": "center"} if a.tall else {"align": "left"}
    return [_ground({"gradient": [low, top], "angle": 90}), *stars, moon, *lamps, fit(a, a.headline, (0.5, 0.62, 0.86, 0.22) if a.tall else (0.35, 0.55, 0.46, 0.36), font="dm_serif", caps=False, lines=2, fill="#FFF8E6", accent=gold, shadow=SOFT, **side),
            *_say(a, a.small, (0.5, 0.79, 0.76, 0.055) if a.tall else (0.35, 0.83, 0.46, 0.08), font="outfit", lines=2, biggest=0.03 if a.tall else 0.045, fill="#DCE9E6", **side)]


@design("thanks_card", "Thank you", "Occasions", "A warm thank-you, for customers, guests or followers.", words=("Thank *you*", "for 10,000 followers"))
def _thanks(a: Ask) -> list[Item]:
    c = _colour(a, "#FDE68A")
    return [{**_pic(a, 0, (0, 0, 1, 1)), "colour": {"look": "soft"}}, rect(0.5, 0.5, 1.02, 1.02, "#1F0F1A8C", name="Shade"), {"type": "shape", "shape": "frame", "x": 0.5, "y": 0.5, "w": 0.90, "h": 1 - 0.1 * a.w / a.h if a.tall else 0.85, "thick": 0.004, "fill": "#FFFFFFCC", "filled": False},
            fit(a, a.headline, (0.5, 0.46, 0.80, 0.28) if a.tall else (0.5, 0.44, 0.76, 0.44), font="permanent_marker", caps=False, lines=2, accent=c, shadow=SOFT), *_say(a, a.small, (0.5, 0.66, 0.7, 0.036) if a.tall else (0.5, 0.75, 0.6, 0.06)), _round(a, 0.5, 0.75 if a.tall else 0.87, 0.06, "#F43F5E", "heart")]


@design("save_date", "Save the date", "Occasions", "Your photo and a date nobody misses.", words=("Save the *date*", "Ayesha & Omar"), fields=(("when", "The date", "12 · 12 · 2027"),))
def _save_date(a: Ask) -> list[Item]:
    return [_pic(a, 0, (0, 0, 1, 1)), grade(look="soft"), shade(reach=0.62 if a.tall else 0.95, strength=0.85), *_say(a, a.small, (0.5, 0.67, 0.6, 0.03) if a.tall else (0.5, 0.55, 0.5, 0.05), font="outfit", caps=True, spacing=0.25), fit(a, a.headline, (0.5, 0.77, 0.88, 0.12) if a.tall else (0.5, 0.70, 0.7, 0.18), font="instrument_serif", caps=False, lines=_many(a), accent="#F6E3B4"),
            rect(0.5, 0.848 if a.tall else 0.815, 0.18, 0.002, "#FFFFFF"), *_say(a, _one(a, "when"), (0.5, 0.895, 0.6, 0.04) if a.tall else (0.5, 0.88, 0.4, 0.065), font="outfit", spacing=0.12)]


# ------------------------------------------------------------------ collages
@design("grid", "Four photos", "Collage", "Four photos in a clean grid, a line in the middle.", wants="four", words=("Best of *2026*", ""))
def _grid(a: Ask) -> list[Item]:
    gx = 0.012
    gy = gx * a.w / a.h
    w, h = (1 - 3 * gx) / 2, (1 - 3 * gy) / 2
    pics = [_pic(a, i, (gx + (i % 2) * (w + gx), gy + (i // 2) * (h + gy), w, h)) for i in range(4)]
    return [_ground("#FFFFFF"), *pics, *_say(a, a.headline, (0.5, 0.5, 0.62 if _many(a) == 1 else 0.8, 0.042 * _many(a)) if a.tall else (0.5, 0.5, 0.40 if _many(a) == 1 else 0.7, 0.08 * _many(a)), lines=_many(a), font="poppins_black", caps=True, fill="#111111", accent=_colour(a, "#E11D48"), box={"fill": "#FFFFFF", "pad": 0.6, "radius": 0.2}, name="Headline"), *_say(a, a.small, (0.5, 0.95, 0.5, 0.02), box={"fill": "#FFFFFF", "pad": 0.5, "radius": 0.2}, fill="#444444")]


@design("mosaic", "One large, three small", "Collage", "The best photo large, three more beside it.", wants="four", words=("A day at the *sea*", ""))
def _mosaic(a: Ask) -> list[Item]:
    g, gy = 0.010, 0.010 * a.w / a.h
    if a.tall:
        big, w = (0, 0, 1, 0.60), (1 - 2 * g) / 3
        rest = [(i * (w + g), 0.60 + gy, w, 0.22) for i in range(3)]
        words = (0.5, 0.913, 0.86, 0.075)
    else:
        big, h = (0, 0, 0.66, 1), (0.74 - 2 * gy) / 3
        rest = [(0.66 + g, i * (h + gy), 0.34 - g, h) for i in range(3)]
        words = (0.835, 0.875, 0.29, 0.15)
    return [_ground("#FFFFFF"), _pic(a, 0, big), *[_pic(a, i + 1, r) for i, r in enumerate(rest)], fit(a, a.headline, words, font="dm_serif", caps=False, lines=_many(a) if a.tall else 2, fill="#1C1917", accent=_colour(a, "#0E7490"))]


@design("instants", "Instant photos", "Collage", "Three photos with a white edge, thrown on a table.", wants="four", words=("Those *days*", ""))
def _instants(a: Ask) -> list[Item]:
    m = min(a.w, a.h)
    spots = [(0.34, 0.27, -8, 0.56), (0.66, 0.50, 6, 0.56), (0.33, 0.72, -4, 0.54)] if a.tall else [(0.20, 0.46, -7, 0.60), (0.50, 0.42, 4, 0.62), (0.80, 0.48, -3, 0.60)]
    if a.w == a.h:
        spots = [(0.28, 0.30, -8, 0.42), (0.71, 0.36, 6, 0.42), (0.36, 0.70, -4, 0.40)]
    out: list[Item] = [{"type": "image", "asset": "background:paper", "fit": "cover", "name": "Table", "colour": {"exposure": -8}}]
    for i, (x, y, turn, s) in enumerate(spots):
        r, w, h = math.radians(turn), s * m / a.w, s * m / a.h
        up = 0.055 * s * m  # the photo sits a little above the middle of its card
        area = (x - w / 2, y - h / 2, w, h)
        out += [{**rect(x, y, w * 1.12, h * 1.28, "#FFFFFF"), "rotate": turn, "shadow": {"opacity": 0.45, "blur": 0.02, "y": 0.008}, "group": f"instant{i}", "name": "Card"},
                {**_pic(a, i, area), "x": x + math.sin(r) * up / a.w, "y": y - math.cos(r) * up / a.h, "rotate": turn, "group": f"instant{i}", "colour": {"look": "soft", "contrast": 8}}]
    return [*out, fit(a, a.headline, (0.62, 0.90, 0.64, 0.10) if a.tall else (0.5, 0.92, 0.6, 0.10), font="permanent_marker", caps=False, lines=_many(a), fill="#3F342A", accent=_colour(a, "#C2410C"))]


@design("booth", "Photo booth", "Collage", "Four photos under each other, like out of the machine.", wants="four", words=("Us *again*", "June 2027"))
def _booth(a: Ask) -> list[Item]:
    m = min(a.w, a.h)
    if a.tall:
        cw = min(0.56, 0.40 * a.h / a.w)
        deep = 0.80 if _many(a) == 1 else 0.70
        ph = deep / 4 * 0.94
        strip = rect(0.5, 0.485, cw, 0.92, "#FFFFFF", shadow={"opacity": 0.5, "blur": 0.03, "y": 0.01}, name="Strip")
        pics = [_pic(a, i, (0.5 - cw * 0.45, 0.045 + i * deep / 4, cw * 0.9, ph), colour={"look": "noir"} if i % 2 else {"look": "soft"}) for i in range(4)]
        return [_ground({"gradient": ["#7F1D1D", "#2A0A0A"], "angle": 80}), strip, *pics, *_say(a, a.headline, (0.5, 0.878 - (0.80 - deep) / 2, cw * 0.88, 0.045 + 0.80 - deep), lines=_many(a, 6), font="permanent_marker", fill="#1C1917", accent=_colour(a, "#B91C1C"), name="Headline"), *_say(a, a.small, (0.5, 0.923, cw * 0.6, 0.016), font="courier", fill="#78716C")]
    w = 0.215
    return [_ground({"gradient": ["#7F1D1D", "#2A0A0A"], "angle": 80}), rect(0.5, 0.5, 0.95, w * a.w / a.h * 1.2 + 0.24, "#FFFFFF", shadow={"opacity": 0.5, "blur": 0.03, "y": 0.01}, name="Strip"), *[_pic(a, i, (0.047 + i * 0.2303, 0.5 - w * a.w / a.h * 0.6 - 0.07, w, w * a.w / a.h * 1.2), colour={"look": "noir"} if i % 2 else {"look": "soft"}) for i in range(4)],
            *_say(a, a.headline, (0.5, 0.5 + w * a.w / a.h * 0.6 + 0.0, 0.62, 0.09 if _many(a) == 1 else 0.15), lines=_many(a, 3), font="permanent_marker", fill="#1C1917", accent=_colour(a, "#B91C1C"), name="Headline"), *_say(a, a.small, (0.88, 0.5 + w * a.w / a.h * 0.6, 0.12, 0.03), font="courier", fill="#78716C")] if m else []


@design("diagonal", "Slanted photos", "Collage", "Three photos cut at an angle, words across.", wants="four", words=("RUN. *JUMP.* REPEAT.", ""))
def _diagonal(a: Ask) -> list[Item]:
    out: list[Item] = []
    turn = -14.0
    for i in range(3):
        if a.tall:
            area, mask = (0, i / 3 - 0.18, 1, 1 / 3 + 0.36), {"shape": "rect", "x": 0.5, "y": 0.5, "w": 1.4, "h": 0.46, "rotate": turn, "feather": 0.0008}
        else:
            area, mask = (i / 3 - 0.13, 0, 1 / 3 + 0.26, 1), {"shape": "rect", "x": 0.5, "y": 0.5, "w": 0.49, "h": 1.4, "rotate": -turn, "feather": 0.0008}
        y = max(0.0, area[1])
        x = max(0.0, area[0])
        area = (x, y, min(1.0, area[0] + area[2]) - x, min(1.0, area[1] + area[3]) - y)
        out.append({**_pic(a, i, area), "mask": mask if i == 1 else None})
    out = [out[0], out[2], out[1]]
    return [_ground("#FFFFFF"), *out, grade(look="punchy", look_amount=70), fit(a, a.headline, (0.5, 0.5, 0.94, 0.16) if a.tall else (0.5, 0.80, 0.92, 0.22), font="anton", lines=2 if a.tall else 1, rotate=turn * 0.45 if a.tall else 0, stroke=STROKE, shadow={"colour": "#000000", "opacity": 0.8, "blur": 0.01, "y": 0.006})]


# ------------------------------------------------------------------ art
@design("double", "Two photos in one", "Art", "The second photo shines through the dark parts of the first.", wants="two", words=("Part of *it*", ""))
def _double(a: Ask) -> list[Item]:
    return [{**_pic(a, 0, (0, 0, 1, 1)), "colour": {"saturation": -70, "contrast": 35, "exposure": -4}}, {**_pic(a, 1, (0, 0, 1, 1)), "blend": "screen", "opacity": 0.85, "colour": {"look": "teal_orange", "contrast": 10}}, shade(reach=0.4, strength=0.6),
            fit(a, a.headline, (0.5, 0.86, 0.80, 0.10) if a.tall else (0.5, 0.82, 0.7, 0.18), font="outfit", caps=True, spacing=0.22 if _many(a) == 1 else 0.05, lines=_many(a))]


@design("glitch_poster", "Glitch", "Art", "Red and blue pull apart, lines run over the picture.", words=("SYSTEM *DOWN*", "2:14 AM"))
def _glitch(a: Ask) -> list[Item]:
    p = {**_pic(a, 0, (0, 0, 1, 1)), "colour": {"contrast": 25, "saturation": -30}, "effects": [{"type": "rgb", "amount": 65}, {"type": "scanlines", "amount": 45}]}
    slices = [{**_pic(a, 0, (0, y, 1, h)), "x": 0.5 + d, "colour": {"contrast": 40, "hue": t}, "name": "Slice"} for y, h, d, t in ((0.18, 0.035, 0.05, 60), (0.33, 0.02, -0.07, -40), (0.56, 0.05, 0.035, 90), (0.62, 0.014, -0.09, 0))]
    head = (0.5, 0.77, 0.90, 0.20) if a.tall else (0.5, 0.74, 0.86, 0.30)
    both = fit(a, a.headline, head, font="rubik_mono", lines=2)
    return [p, *slices, shade(reach=0.5, strength=0.7), {**both, "x": both["x"] - 0.008, "fill": {"colour": "#FF2B4E"}, "accent": "#FF2B4E", "blend": "screen", "name": "Red"}, {**both, "x": both["x"] + 0.008, "fill": {"colour": "#19E3FF"}, "accent": "#19E3FF", "blend": "screen", "name": "Blue"}, both,
            *_say(a, a.small, (0.17, 0.05, 0.22, 0.022) if a.tall else (0.10, 0.08, 0.12, 0.04), font="vt323")]


@design("match", "Match day", "Art", "Two sides, a time and a place, for sport and gaming.", wants="two", words=("MATCH *DAY*", "FINAL"), fields=(("one", "First side", "Lions"), ("two", "Second side", "Falcons"), ("when", "When", "Sunday 7 PM")))
def _match(a: Ask) -> list[Item]:
    c = _colour(a, "#EF4444")
    left = {**_pic(a, 0, (0, 0.10, 0.5, 0.56) if a.tall else (0, 0, 0.5, 1)), "colour": {"look": "punchy"}}
    right = {**_pic(a, 1, (0.5, 0.10, 0.5, 0.56) if a.tall else (0.5, 0, 0.5, 1)), "colour": {"look": "punchy"}}
    names = _same([*_say(a, _one(a, "one"), (0.25, 0.60 if a.tall else 0.62, 0.40, 0.04 if a.tall else 0.08), font="anton", caps=True, shadow=SOFT), *_say(a, _one(a, "two"), (0.75, 0.60 if a.tall else 0.62, 0.40, 0.04 if a.tall else 0.08), font="anton", caps=True, shadow=SOFT)])
    y = 0.38 if a.tall else 0.42
    return [_ground("#0B0B14"), left, right, {**rect(0.5, 0.56 if a.tall else 0.5, 1.02, 0.24 if a.tall else 1.02, "#0B0B14"), "mask": {"shape": "gradient", "x": 0.5, "y": 0.62, "w": 1, "h": 0.5, "feather": 0}, "name": "Shade"}, rect(0.5, 0.38 if a.tall else 0.42, 0.008, 0.56 if a.tall else 0.84, c), _round(a, 0.5, y, 0.24, c), *_say(a, "VS", (0.5, y, 0.14 if a.tall else 0.08, 0.045 if a.tall else 0.09), font="anton", caps=True, fill=_reads(c)), *names,
            *_say(a, a.small, (0.5, 0.055, 0.5, 0.03) if a.tall else (0.5, 0.075, 0.2, 0.05), caps=True, spacing=0.3, fill="#FFFFFF"), fit(a, a.headline, (0.5, 0.77, 0.90, 0.15) if a.tall else (0.5, 0.79, 0.8, 0.17), font="anton", lines=_many(a), accent=c), *_say(a, _one(a, "when"), (0.5, 0.90, 0.7, 0.036) if a.tall else (0.5, 0.93, 0.4, 0.05), fill="#E5E7EB")]


@design("channel", "Channel banner", "Art", "Your name, what you make and when: for the top of a channel.", words=("Your *Channel*", "New videos every Friday"), fields=())
def _channel(a: Ask) -> list[Item]:
    c = _colour(a, "#8B5CF6")
    return [_pic(a, 0, (0, 0, 1, 1)), rect(0.5, 0.5, 1.02, 1.02, {"gradient": [_dark(c, 0.5), "#0B0B14"], "angle": 30}, opacity=0.78, name="Colour"), *[_round(a, 0.90, 0.16, 0.30 + 0.22 * i, c, "ring", thick=0.012, opacity=0.5 - 0.1 * i, name="Ring", group="rings") for i in range(4)],
            fit(a, a.headline, (0.5, 0.45, 0.84, 0.26), font="poppins_black", caps=False, lines=2 if a.tall else 1, accent="#FFE45E" if a.accent == "#FFD400" else c, shadow=SOFT), *_say(a, a.small, (0.5, 0.64, 0.70, 0.032) if a.tall else (0.5, 0.66, 0.54, 0.06), fill="#E5E7EB")]
