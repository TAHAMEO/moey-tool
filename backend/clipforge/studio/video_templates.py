"""Ready-made videos (0.12.0): put in your photos and clips, write your words, and it is cut on the beat. All of it our own work.

A template is a small function that lays out the same items you have in the editor. So the finished video can be opened and changed like one made by
hand, down to the last letter; nothing in it is locked, and nothing in it belongs to somebody else.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from . import document, templates
from .templates import SOFT, STROKE, _clip, _dark, _reads, fit, place, rect

Item = dict[str, Any]


@dataclass
class File:
    """A photo or a clip that goes in."""
    asset: str
    type: str  # image | video
    w: int
    h: int
    duration: float = 0.0
    face: tuple[float, float, float, float] | None = None
    moments: list[float] = field(default_factory=list)  # where the good moments of a clip begin


@dataclass
class Ask:
    w: int
    h: int
    files: list[File]
    words: dict[str, str]
    accent: str = "#FFD400"
    beats: list[float] = field(default_factory=list)
    music: str = ""

    @property
    def tall(self) -> bool:
        return self.h >= self.w

    @property
    def page(self) -> templates.Ask:
        return templates.Ask(self.w, self.h, "", accent=self.accent)


@dataclass
class Template:
    key: str
    label: str
    group: str
    about: str
    make: Callable[[Reel], None]
    least: int = 1
    most: int = 12
    good: str = ""  # what to put in, in a few words
    fields: tuple[tuple[str, str, str], ...] = ()  # key, label, an example ("\n" = several lines)
    music: str = "happy"
    size: str = "9:16"
    sound: bool = False  # the clips are heard


TEMPLATES: dict[str, Template] = {}


def template(key: str, label: str, group: str, about: str, **more):
    def add(fn):
        TEMPLATES[key] = Template(key, label, group, about, fn, **more)
        return fn
    return add


# ------------------------------------------------------------------ the bench
LAYERS = ("ground", "main", "two", "three", "over", "shapes", "words", "top")


class Reel:
    """What a template works with: layers to put things on, the files in turn, and the beat."""

    def __init__(self, a: Ask):
        self.a, self.page, self.tall = a, a.page, a.tall
        self.layers: dict[str, list[Item]] = {k: [] for k in LAYERS}
        self.sounds: list[Item] = []
        self.turn, self.used = 0, dict.fromkeys(range(len(a.files)), 0)
        self.end = 0.0
        gaps = [y - x for x, y in zip(a.beats, a.beats[1:], strict=False)]
        self.gap = sorted(gaps)[len(gaps) // 2] if gaps else 0.5
        self.hears = False

    # -- words
    def say(self, key: str) -> str:
        return " ".join((self.a.words.get(key) or "").split())

    def lines(self, key: str, most: int = 12) -> list[str]:
        return [" ".join(x.split()) for x in (self.a.words.get(key) or "").splitlines() if x.strip()][:most]

    # -- time
    def beat(self, t: float) -> float:
        """The beat next to ``t``: cuts sit on it."""
        b = self.a.beats
        if not b:
            return round(t / self.gap) * self.gap
        if t > b[-1]:
            return b[-1] + round((t - b[-1]) / self.gap) * self.gap
        return min(b, key=lambda x: abs(x - t))

    def cuts(self, start: float, n: int, seconds: float) -> list[float]:
        """``n`` pieces of about ``seconds`` from ``start`` on, cut on the beat."""
        out = [start]
        for i in range(n):
            to = self.beat(start + (i + 1) * seconds)
            out.append(to if to > out[-1] + 0.24 else out[-1] + max(0.3, seconds))
        return out

    # -- things
    def put(self, layer: str, it: Item, start: float, seconds: float, *, come: str = "", go: str = "", loop: str = "", quick: float = 0.4, turn: float = 1.5) -> Item:
        it = {**it, "start": round(max(0.0, start), 4), "duration": round(max(0.05, seconds), 4)}
        if come:
            it["anim_in"] = {"type": come, "duration": min(quick, seconds / 2)}
        if go:
            it["anim_out"] = {"type": go, "duration": min(quick, seconds / 2)}
        if loop:
            it["anim_loop"] = {"type": loop, "duration": turn}
        self.layers[layer].append(it)
        self.end = max(self.end, start + seconds)
        return it

    def text(self, words: str, area: tuple[float, float, float, float], start: float, seconds: float, *, layer: str = "words", come: str = "", go: str = "", loop: str = "", quick: float = 0.4, turn: float = 1.5, **more) -> Item | None:
        if not words.strip():
            return None
        return self.put(layer, fit(self.page, words, area, **more), start, seconds, come=come, go=go, loop=loop, quick=quick, turn=turn)

    def file(self, n: int | None = None) -> tuple[int, File]:
        """The next file, or a certain one; from the beginning again when they run out."""
        if n is None:
            n = self.turn
            self.turn += 1
        n %= len(self.a.files)
        return n, self.a.files[n]

    def pic(self, start: float, seconds: float, *, layer: str = "main", n: int | None = None, area: tuple[float, float, float, float] = (0, 0, 1, 1), move: str = "in", face_h: float = 0.0, speed: str = "", how: float = 0.1, come: str = "", go: str = "",
            loop: str = "", quick: float = 0.4, heard: bool = False, by: str = "", over: float = 0.4, **more) -> Item:
        """A file over ``area`` for a while. ``move``: in / out / left / right / "" (it stands still). ``by``: how the one before turns into it."""
        n, f = self.file(n)
        photo = templates.Photo(f.asset, f.w, f.h, f.face)
        it = place(self.page, photo, at=(area[0] + area[2] / 2, area[1] + area[3] * (0.40 if area[3] > 0.45 else 0.46)), face_h=face_h * area[3], area=area)
        if area != (0, 0, 1, 1):
            it = _clip(self.page, it, photo, area, {})
        it = {**it, "type": f.type, "name": "Clip" if f.type == "video" else "Photo", **more}
        if f.type == "video":
            curve = document.SPEEDS[speed][1] if speed else None
            mean = sum((y1 + y2) / 2 * (x2 - x1) for (x1, y1), (x2, y2) in itertools.pairwise(curve)) if curve else 1.0
            need = seconds * mean
            if f.duration and need > f.duration:  # too short: slower instead of black
                it["speed"] = max(0.25, f.duration / seconds)
                curve, need = None, seconds * it["speed"]
            if curve:
                it["speed_curve"] = curve
            starts = f.moments or [0.0]
            at = starts[self.used[n] % len(starts)]
            self.used[n] += 1
            it |= {"in": round(max(0.0, min(at, f.duration - need - 0.05)), 3), "volume": 1.0 if heard else 0.0}
            self.hears |= heard
        elif speed:
            how *= 2.2
        if move and area == (0, 0, 1, 1):
            s, x = it["scale"], it["x"]
            ease = "out" if speed else "linear"
            if move in ("in", "out"):
                a, b = (s, s * (1 + how)) if move == "in" else (s * (1 + how), s)
                it["keyframes"] = {"scale": [{"t": 0, "v": a, "ease": ease}, {"t": seconds, "v": b, "ease": ease}]}
            else:
                it["scale"] = s * (1 + how)
                d = how * 0.42 * (1 if move == "left" else -1)
                it["keyframes"] = {"x": [{"t": 0, "v": x + d, "ease": ease}, {"t": seconds, "v": x - d, "ease": ease}]}
        out = self.put(layer, it, start, seconds, come=come, go=go, loop=loop, quick=quick)
        if by:
            out["transition"] = {"type": by, "duration": min(over, seconds * 0.8)}
        return out

    def full(self, colours: str | list[str], start: float, seconds: float, *, layer: str = "ground", angle: float = 80, **more) -> Item:
        fill = {"colour": colours if isinstance(colours, str) else colours[0], **({"gradient": colours, "angle": angle} if isinstance(colours, list) else {})}
        return self.put(layer, rect(0.5, 0.5, 1.02, 1.02, fill, name="Background", **more), start, seconds)

    def colours(self, start: float, seconds: float, *, layer: str = "over", effects: list[tuple[str, float]] | None = None, **settings) -> None:
        """Colours and effects over everything below."""
        self.put(layer, {"type": "adjust", "name": "Colours for all below", "colour": settings, "effects": [{"type": k, "amount": n} for k, n in effects or []]}, start, seconds)

    def shade(self, start: float, seconds: float, side: str = "bottom", reach: float = 0.55, strength: float = 0.88, colour: str = "#000000") -> None:
        self.put("shapes", templates.shade(side, colour, reach, strength), start, seconds)

    def shape(self, shape: str, x: float, y: float, w: float, h: float, fill: Any, start: float, seconds: float, *, layer: str = "shapes", come: str = "", go: str = "", loop: str = "", quick: float = 0.35, turn: float = 1.5, **more) -> Item:
        return self.put(layer, {"type": "shape", "shape": shape, "x": x, "y": y, "w": w, "h": h, "fill": fill, **more}, start, seconds, come=come, go=go, loop=loop, quick=quick, turn=turn)

    def round(self, x: float, y: float, w: float, fill: Any, start: float, seconds: float, shape: str = "ellipse", **more) -> Item:
        return self.shape(shape, x, y, w, w * self.a.w / self.a.h, fill, start, seconds, **more)

    def emoji(self, code: str, x: float, y: float, size: float, start: float, seconds: float, **more) -> Item:
        come, loop = more.pop("come", "pop"), more.pop("loop", "")
        return self.put("top", templates.icon(code, x, y, size, self.page, **more), start, seconds, come=come, go="fade", loop=loop)

    def hit(self, name: str, t: float, volume: float = 0.5) -> None:
        """A sound of our own at a moment."""
        self.sounds.append({"type": "audio", "asset": f"sfx:{name}", "name": "Sound", "start": round(max(0.0, t), 4), "duration": 1.4, "volume": volume})


def names(tr: tuple[str, ...], i: int) -> str:
    return tr[i % len(tr)]


# ------------------------------------------------------------------ photos and memories
@template("beat_photos", "Photos on the beat", "Photos", "Every photo comes on a beat with a new cut. The kind that is shared most.", least=3, most=20, good="5 to 12 photos", music="energetic",
          fields=(("title", "Title", "My *best* moments"), ("end", "Last line", "Which one is yours?")))
def _beat_photos(r: Reel) -> None:
    n = max(5, len(r.a.files))
    t = r.cuts(0, 1, 1.9)[1]
    r.pic(0, t, face_h=0.3, move="in", how=0.22)
    r.colours(0, t, exposure=-14)
    r.text(r.say("title"), (0.5, 0.5, 0.86, 0.34), 0.1, t - 0.1, come="slam", quick=0.5, stroke=STROKE, shadow=SOFT)
    at = r.cuts(t, n, 0.95)
    for i in range(n):
        r.pic(at[i], at[i + 1] - at[i], face_h=0.34, move=names(("in", "left", "out", "right"), i), how=0.16, by=names(("zoom_blur", "whip", "flash", "roll", "push_left", "split"), i), over=0.32)
    last = r.cuts(at[-1], 1, 2.4)
    r.pic(last[0], last[1] - last[0], n=0, face_h=0.3, by="zoom_blur", over=0.35)
    r.colours(last[0], last[1] - last[0], exposure=-16)
    r.text(r.say("end"), (0.5, 0.5, 0.84, 0.26), last[0] + 0.15, last[1] - last[0] - 0.15, come="pop", stroke=STROKE, shadow=SOFT)
    r.colours(0, r.end, look="pop", look_amount=70)


@template("album", "Soft album", "Photos", "Slow, warm pictures that melt into each other.", least=3, most=20, good="4 to 10 photos", music="inspiring", fields=(("title", "Title", "Our summer"), ("small", "Small line", "June to August"), ("end", "Last line", "Thank you for *everything*")))
def _album(r: Reel) -> None:
    n = max(4, len(r.a.files))
    at = r.cuts(0, n, 3.0)
    for i in range(n):
        r.pic(at[i], at[i + 1] - at[i], face_h=0.26, move=names(("in", "out", "left"), i), how=0.12, by="dissolve" if i else "", over=0.9)
    r.colours(0, r.end, look="golden", look_amount=55, fade=8, effects=[("dream", 22), ("dust", 45)])
    r.shade(0, at[1], reach=0.6, strength=0.7)
    r.text(r.say("title"), (0.5, 0.74, 0.82, 0.16), 0.4, at[1] - 0.7, font="dm_serif", caps=False, come="words_rise", go="fade", quick=1.1, lines=2, biggest=0.09)
    r.text(r.say("small"), (0.5, 0.86, 0.7, 0.024 if r.tall else 0.045), 0.9, at[1] - 1.2, font="outfit", lines=1, spacing=0.22, come="fade", go="fade")
    r.shade(at[-2], at[-1] - at[-2], reach=0.6, strength=0.7)
    r.text(r.say("end"), (0.5, 0.78, 0.82, 0.16), at[-2] + 0.7, at[-1] - at[-2] - 0.7, font="dm_serif", caps=False, come="words_rise", quick=1.0, lines=2, biggest=0.08, accent="#FFE2A8")


@template("polaroids", "Instant photos on a table", "Photos", "Photo after photo falls on the table, slightly turned.", least=3, most=12, good="4 to 9 photos", music="lofi", fields=(("title", "Title", "Weekend with *you*"), ("notes", "A word for each photo", "Friday\nLate\nSo good\nAgain?")))
def _polaroids(r: Reel) -> None:
    n = max(4, len(r.a.files))
    notes = r.lines("notes", 20)
    at = r.cuts(0.9, n, 1.35)
    end = at[-1] + 1.6
    r.put("ground", {"type": "image", "asset": "background:paper", "fit": "cover", "name": "Table", "colour": {"exposure": -6}}, 0, end)
    r.text(r.say("title"), (0.5, 0.12, 0.86, 0.13) if r.tall else (0.5, 0.10, 0.86, 0.14), 0.1, end - 0.1, font="permanent_marker", caps=False, fill="#2B2118", accent="#C2410C", lines=2, come="words_pop", quick=0.8, biggest=0.09)
    high = 0.50 if r.tall else 0.62
    wide = high * 0.82 * r.a.h / r.a.w
    for i in range(n):
        turn = (-7, 5, -3, 8, -5, 3)[i % 6]
        x, y = 0.5 + (0, 0.05, -0.06, 0.04, -0.03, 0.06)[i % 6], (0.56 if r.tall else 0.58) + (0, 0.03, -0.02, 0.04, -0.03, 0.02)[i % 6]
        if not r.tall:
            x += (i % 3 - 1) * 0.27
        group = f"photo{i}"
        start, long = at[i], end - at[i]
        layer = "main"
        r.put(layer, rect(x, y, wide, high, "#FBFAF5", name="Frame", rotate=turn, group=group, shadow={"opacity": 0.45, "blur": 0.02, "y": 0.01}), start, long, come="slam", quick=0.42)
        _k, f = r.file()
        inner = (wide * 0.89, high * 0.76)
        area = (0.5 - inner[0] / 2, 0.5 - inner[1] / 2, *inner)
        photo = templates.Photo(f.asset, f.w, f.h, f.face)
        one = _clip(r.page, place(r.page, photo, at=(0.5, 0.48), face_h=0.42 * inner[1], area=area), photo, area, {})
        a = math.radians(turn)
        up = 0.07 * high * r.a.h
        one |= {"type": f.type, "x": x + up * math.sin(a) / r.a.w, "y": y - up * math.cos(a) / r.a.h, "rotate": turn, "group": group, "name": "Photo", "colour": {"look": "polaroid", "look_amount": 60}}
        if f.type == "video":
            one |= {"in": (f.moments or [0.0])[0], "volume": 0.0}
            long = min(long, max(1.0, f.duration - one["in"]))
            if long < end - at[i]:
                one["speed"] = max(0.25, long / (end - at[i]))
        r.put(layer, one, start, end - at[i], come="slam", quick=0.42)
        if i < len(notes):
            down = 0.40 * high * r.a.h
            word = fit(r.page, notes[i], (x - down * math.sin(a) / r.a.w, y + down * math.cos(a) / r.a.h, wide * 0.8, high * 0.09), font="caveat_brush", caps=False, lines=1, fill="#33302B", rotate=turn, group=group)
            r.put(layer, word, start, end - at[i], come="slam", quick=0.42)
        r.hit("camera", start, 0.35)
    r.colours(0, end, vignette=-24)


@template("film_strip", "Film strip", "Photos", "The photos run through the picture on an old film.", least=3, most=12, good="4 to 8 photos", music="lofi", fields=(("title", "Title", "Back in *the day*"), ("small", "Small line", "1998")))
def _strip(r: Reel) -> None:
    n = max(4, len(r.a.files))
    each = 0.44 if r.tall else 0.56
    end = r.cuts(0, 1, 1.7 * n + 1)[1]
    r.full(["#17110B", "#050403"], 0, end)
    for i in range(n):
        area = (0.12, 0.5 - each / 2 + 0.012, 0.76, each - 0.024) if r.tall else (0.27, 0.5 - each / 2 + 0.015, 0.46, each - 0.03)
        it = r.pic(0, end, area=area, face_h=0.42, move="", layer=("main", "two", "three")[i % 3], colour={"look": "seventies"}, radius=0.03)
        first = 0.5 + i * each
        it["keyframes"] = {"y": [{"t": 0, "v": first + 0.14, "ease": "linear"}, {"t": end, "v": first - (n - 1) * each - 0.02, "ease": "linear"}]}
    for side in (0.055, 0.945) if r.tall else (0.235, 0.765):
        for j in range(14):
            hole = r.shape("rect", side, 0, 0.045 if r.tall else 0.018, 0.026 if r.tall else 0.04, "#F2E8D5", 0, end, radius=0.4, group="holes", name="Film", opacity=0.9)
            y = j * 0.1 - 0.12
            hole["keyframes"] = {"y": [{"t": 0, "v": y + 0.14, "ease": "linear"}, {"t": end, "v": y + 0.04, "ease": "linear"}]}
    r.colours(0, end, effects=[("super8", 70)])
    r.text(r.say("title"), (0.5, 0.5, 0.84, 0.2), 0.3, min(3.2, end - 0.5), font="permanent_marker", caps=False, lines=2, come="words_fade", go="fade", quick=0.8, shadow=SOFT, accent="#FFC46B")
    r.text(r.say("small"), (0.5, 0.66, 0.5, 0.04 if r.tall else 0.06), 0.9, min(2.6, end - 0.9), font="outfit", lines=1, spacing=0.3, come="fade", go="fade", shadow=SOFT)


@template("memories", "Memories", "Photos", "Each photo stands in the middle, with the same photo soft behind it.", least=2, most=14, good="photos in any shape", music="calm", fields=(("title", "Title", "Remember *this*?"), ("notes", "A line for each photo", "The first day\nWe got lost\nStill laughing\nHome")))
def _memories(r: Reel) -> None:
    n = max(3, len(r.a.files))
    notes = r.lines("notes", 20)
    at = r.cuts(0, n, 2.8)
    for i in range(n):
        long = at[i + 1] - at[i]
        r.pic(at[i], long, n=i, layer="ground", move="in", how=0.12, colour={"blur": 60, "exposure": -18, "saturation": -10}, by="dissolve" if i else "", over=0.8)
        area = (0.08, 0.17, 0.84, 0.56) if r.tall else (0.24, 0.09, 0.52, 0.70)
        r.pic(at[i], long, n=i, area=area, face_h=0.36, move="", come="rise", go="fade", quick=0.6, radius=0.04, outline={"colour": "#FFFFFF", "width": 0.005}, shadow={"opacity": 0.55, "blur": 0.03, "y": 0.012})
        if i < len(notes):
            r.text(notes[i], (0.5, 0.82 if r.tall else 0.89, 0.8, 0.055 if r.tall else 0.09), at[i] + 0.35, long - 0.35, font="caveat_brush", caps=False, lines=1, come="typewriter", go="fade", quick=1.0, shadow=SOFT)
    r.text(r.say("title"), (0.5, 0.09, 0.84, 0.07) if r.tall else (0.13, 0.4, 0.19, 0.4), 0.2, r.end - 0.2, font="dm_serif", caps=False, lines=1 if r.tall else 4, come="fade", quick=0.8, shadow=SOFT)
    r.colours(0, r.end, effects=[("dust", 40)])


@template("wall", "Photo wall", "Photos", "The photos fill a wall one by one; then your line comes.", least=4, most=12, good="9 photos are best", music="happy", fields=(("title", "Title", "One *great* year"),))
def _wall(r: Reel) -> None:
    cols, rows = (3, 4) if r.tall else (4, 3)
    n, g = cols * rows, 0.006
    at = r.cuts(0.25, n, 0.42)
    end = r.beat(at[-1] + 3.6)
    r.full("#0B0B12", 0, end)
    order = sorted(range(n), key=lambda i: (i * 7 + 3) % n)
    for i, cell in enumerate(order):
        c, l = cell % cols, cell // cols
        area = (c / cols + g, l / rows + g * r.a.w / r.a.h, 1 / cols - 2 * g, 1 / rows - 2 * g * r.a.w / r.a.h)
        r.pic(at[i], end - at[i], area=area, face_h=0.5, move="", layer=("main", "two", "three")[i % 3], come=names(("pop", "zoom_blur", "flip"), i), quick=0.35, radius=0.05)
    big = at[-1] + 0.35
    r.colours(big, end - big, exposure=-34, blur=26)
    r.text(r.say("title"), (0.5, 0.5, 0.86, 0.36), big + 0.1, end - big - 0.1, come="slam", quick=0.5, stroke=STROKE, shadow=SOFT)
    r.hit("boom", big + 0.25, 0.5)


@template("before_after", "Before and after", "Photos", "First how it was, then a line runs over the picture and shows how it is now.", least=2, most=2, good="the picture before, then the picture after", music="inspiring", fields=(("title", "Title", "*30 days* later"), ("one", "First label", "Before"), ("two", "Second label", "After")))
def _before(r: Reel) -> None:
    a, b, c = r.beat(2.2), r.beat(5.2), r.beat(8.4)
    r.pic(0, a, n=0, face_h=0.28, move="in", how=0.05, colour={"saturation": -30, "exposure": -6})
    r.pic(a, b - a, n=1, face_h=0.28, move="", by="wipe_right", over=1.5, colour={"look": "bright", "look_amount": 60})
    line = r.shape("rect", 0, 0.5, 0.012 if r.tall else 0.006, 1.02, "#FFFFFF", a - 0.75, 1.5, shadow={"opacity": 0.6, "blur": 0.01})
    line["keyframes"] = {"x": [{"t": 0, "v": 0.0, "ease": "smooth"}, {"t": 1.5, "v": 1.0, "ease": "smooth"}]}
    r.hit("swish", a - 0.6, 0.45)
    tag = {"font": "poppins", "lines": 1, "caps": False}
    for word, start, long, fill in ((r.say("one"), 0.2, a - 0.8, "#111111"), (r.say("two"), a + 0.8, b - a - 0.8, "#16A34A")):
        r.text(word, (0.5, 0.86, 0.5, 0.036 if r.tall else 0.06), start, long, come="pop", go="fade", box={"fill": fill, "pad": 0.5, "radius": 0.5}, **tag)
    # both at the end, one above the other (or side by side)
    first, second = ((0, 0, 1, 0.5), (0, 0.5, 1, 0.5)) if r.tall else ((0, 0, 0.5, 1), (0.5, 0, 0.5, 1))
    r.pic(b, c - b, n=0, layer="two", area=first, face_h=0.4, move="", come="slide_right" if r.tall else "slide_down", colour={"saturation": -30, "exposure": -6})
    r.pic(b, c - b, n=1, layer="three", area=second, face_h=0.4, move="", come="slide_left" if r.tall else "slide_up", colour={"look": "bright", "look_amount": 60})
    r.text(r.say("title"), (0.5, 0.5, 0.86, 0.13 if r.tall else 0.24), b + 0.3, c - b - 0.3, lines=2, come="pop", stroke={"colour": "#000000", "width": 0.12}, shadow=SOFT)


@template("covers", "Magazine covers", "Photos", "Every photo becomes the cover of a magazine.", least=2, most=8, good="photos of people", music="lofi", fields=(("title", "Name of the magazine", "STYLE"), ("notes", "A line for each cover", "The new look\nNobody asked\nStill the best")))
def _covers(r: Reel) -> None:
    n = max(3, len(r.a.files))
    notes = r.lines("notes", 12) or [""]
    at = r.cuts(0, n, 1.9)
    for i in range(n):
        long = at[i + 1] - at[i]
        r.pic(at[i], long, face_h=0.25, move="in", how=0.06, by=names(("page", "push_left", "swap"), i) if i else "", over=0.5, colour={"look": names(("soft", "bw", "teal_orange"), i)})
        r.text(names(tuple(notes), i), (0.5, 0.86, 0.82, 0.1 if r.tall else 0.16), at[i] + 0.25, long - 0.3, font="dm_serif", caps=False, lines=2, come="rise", go="fade", shadow=SOFT, biggest=0.05)
    r.shade(0, r.end, "top", 0.4, 0.55)
    r.shade(0, r.end, reach=0.4, strength=0.7)
    r.text(r.say("title"), (0.5, 0.12, 0.92, 0.15) if r.tall else (0.5, 0.17, 0.7, 0.26), 0, r.end, font="dm_serif", lines=1, biggest=0.2)
    r.shape("frame", 0.5, 0.5, 0.94, 0.965 if r.tall else 0.93, "#FFFFFF", 0, r.end, thick=0.004)


# ------------------------------------------------------------------ clips
@template("velocity", "Fast and slow", "Clips", "Speeds up, slows down on the beat, and shoots into the next clip.", least=2, most=14, good="clips in which something moves", music="energetic", fields=(("title", "Word at the start", "WAIT *for it*"),))
def _velocity(r: Reel) -> None:
    n = max(5, len(r.a.files))
    at = r.cuts(0, n, 1.75)
    for i in range(n):
        r.pic(at[i], at[i + 1] - at[i], face_h=0.3, speed=names(("bullet", "hero", "flash_out", "montage"), i), move=names(("in", "out"), i), by=names(("zoom_blur", "whip", "shake", "whip_up", "split"), i) if i else "", over=0.3)
        if i:
            r.colours(at[i], min(0.5, at[i + 1] - at[i]), effects=[("punch", 70)])
    r.colours(0, r.end, look="blockbuster", look_amount=80, sharpen=18, vignette=-18)
    r.text(r.say("title"), (0.5, 0.5, 0.86, 0.26), 0.1, at[1] - 0.2, come="slam", go="zoom_blur", stroke=STROKE, shadow=SOFT)


@template("trailer", "Cinema trailer", "Clips", "Black bars, big words between the clips, a title at the end.", least=2, most=12, good="your strongest moments", music="epic", size="16:9", fields=(("lines", "Words between the clips", "This summer\nOne *decision*\nChanges everything"), ("title", "Title", "The last *night*"), ("small", "Small line", "Coming soon")))
def _trailer(r: Reel) -> None:
    said = r.lines("lines", 6)
    t, n = 0.0, max(4, len(r.a.files))
    for i in range(n):
        a, b = r.cuts(t, 1, 2.6 if i < n - 2 else 1.4)
        r.pic(a, b - a, face_h=0.3, move=names(("in", "left", "out"), i), how=0.08, by="black" if i and i >= len(said) else "", over=0.5)
        t = b
        if i < len(said):
            a, b = r.cuts(t, 1, 1.7)
            r.full("#000000", a, b - a, layer="main")
            r.text(said[i], (0.5, 0.5, 0.8, 0.16), a + 0.05, b - a - 0.05, font="outfit", lines=2, spacing=0.14, line=1.25, come="zoom_out", go="fade", quick=0.8, biggest=0.075)
            r.hit("boom", a, 0.6)
            t = b
    a, b = r.cuts(t, 1, 4.2)
    r.full("#000000", a, b - a, layer="main")
    r.text(r.say("title"), (0.5, 0.47, 0.86, 0.26), a + 0.2, b - a - 0.2, font="outfit", spacing=0.2, lines=2, line=1.2, come="from_far", quick=1.4, biggest=0.12, fill={"colour": "#FFFFFF", "gradient": ["#FFFFFF", "#9CA3AF"], "angle": 90}, accent="#F5B301")
    r.text(r.say("small"), (0.5, 0.66, 0.6, 0.022 if r.tall else 0.04), a + 1.5, b - a - 1.5, font="outfit", lines=1, spacing=0.4, come="fade", quick=0.8, fill="#D6D3CE")
    r.hit("boom", a + 0.2, 0.8)
    r.colours(0, t, look="blockbuster", grain=12, vignette=-26)
    bar = 0.09 if r.tall else 0.11
    for y in (bar / 2, 1 - bar / 2):
        r.shape("rect", 0.5, y, 1.02, bar, "#000000", 0, r.end, layer="top", name="Bar")


@template("my_day", "A day in my life", "Clips", "Clips with the time on them, like a diary.", least=2, most=14, good="clips of one day, in order", music="lofi", fields=(("title", "Title", "A day in *my life*"), ("notes", "A line for each clip", "7:00 up already\n8:30 coffee first\n12:00 work\n18:00 finally out")))
def _day(r: Reel) -> None:
    n = max(3, len(r.a.files))
    notes = r.lines("notes", 20)
    at = r.cuts(0, n, 2.5)
    for i in range(n):
        long = at[i + 1] - at[i]
        r.pic(at[i], long, face_h=0.26, how=0.06, by=names(("dissolve", "push_left", "wipe_up"), i) if i else "", over=0.35)
        if i < len(notes):
            clock, _, rest = notes[i].partition(" ")
            timed = any(ch.isdigit() for ch in clock) and rest
            y = 0.80 if r.tall else 0.84
            if timed:
                r.text(clock, (0.5, y - (0.062 if r.tall else 0.1), 0.5, 0.05 if r.tall else 0.085), at[i] + 0.15, long - 0.2, font="outfit", lines=1, come="rise", go="fade", shadow=SOFT)
            r.text(rest if timed else notes[i], (0.5, y, 0.82, 0.05 if r.tall else 0.08), at[i] + 0.3, long - 0.35, font="caveat_brush", caps=False, lines=1, come="words_rise", go="fade", quick=0.6, shadow=SOFT)
    r.text(r.say("title"), (0.5, 0.36, 0.84, 0.2), 0.15, at[1] - 0.3, font="caveat_brush", caps=False, lines=2, come="words_pop", go="fade", quick=0.7, shadow=SOFT, accent="#FFE08A")
    r.colours(0, r.end, look="bright", look_amount=60, effects=[("film", 14)])
    r.shade(0, r.end, reach=0.4, strength=0.5)


@template("travel", "Travel", "Clips", "The name of the place large over the first picture, then the best of it.", least=3, most=14, good="landscape, food, people", music="happy", fields=(("title", "Place", "ISTANBUL"), ("small", "Small line", "4 days in the city"), ("notes", "A name for each picture", "Old town\nThe bridge\nBreakfast\nSunset")))
def _travel(r: Reel) -> None:
    n = max(4, len(r.a.files))
    notes = r.lines("notes", 20)
    first = r.cuts(0, 1, 3.0)[1]
    r.pic(0, first, move="in", how=0.16)
    r.colours(0, first, exposure=-10)
    r.text(r.say("title"), (0.5, 0.45, 0.94, 0.22), 0.2, first - 0.2, font="unbounded", lines=1, come="zoom_out", go="zoom_blur", quick=0.7, shadow=SOFT, spacing=0.02)
    r.text(r.say("small"), (0.5, 0.57 if r.tall else 0.63, 0.7, 0.026 if r.tall else 0.045), 0.7, first - 0.8, font="outfit", lines=1, spacing=0.2, come="fade", go="fade", shadow=SOFT)
    r.emoji("u1f30d", 0.5, 0.29 if r.tall else 0.2, 0.2, 0.5, first - 0.6, loop="sway")
    at = r.cuts(first, n, 1.7)
    for i in range(n):
        long = at[i + 1] - at[i]
        r.pic(at[i], long, face_h=0.24, move=names(("left", "in", "right", "out"), i), how=0.14, by=names(("whip", "circle", "push_up", "page", "diagonal"), i), over=0.4)
        if i < len(notes):
            r.text(notes[i], (0.5, 0.87, 0.7, 0.04 if r.tall else 0.07), at[i] + 0.2, long - 0.25, font="outfit", caps=False, lines=1, come="wipe", go="fade", box={"fill": "#FFFFFF", "pad": 0.45, "radius": 0.5}, fill="#111827")
    r.colours(0, r.end, look="teal_orange", look_amount=70, vibrance=14)


@template("highlights", "Game and sport highlights", "Clips", "Numbers, shaking cuts and strong colours.", least=2, most=12, good="goals, kills, tricks", music="energetic", sound=True, fields=(("title", "Title", "TOP *PLAYS*"), ("end", "Last line", "FOLLOW for more")))
def _highlights(r: Reel) -> None:
    n = max(3, len(r.a.files))
    first = r.cuts(0, 1, 1.8)[1]
    r.pic(0, first, n=0, speed="flash_in", colour={"exposure": -20, "blur": 8})
    r.text(r.say("title"), (0.5, 0.48, 0.9, 0.3), 0.1, first - 0.1, font="russo", come="slam", go="zoom_blur", stroke={"colour": "#0B1020", "width": 0.1}, glow={"colour": "#22D3EE", "amount": 60}, accent="#22D3EE")
    r.hit("boom", 0.3, 0.6)
    at = r.cuts(first, n, 3.0)
    for i in range(n):
        long = at[i + 1] - at[i]
        r.pic(at[i], long, n=i, face_h=0.26, speed="hero" if i % 2 else "", heard=True, by="shake" if i else "zoom_blur", over=0.35)
        r.text(f"#{n - i}", (0.16 if r.tall else 0.08, 0.10 if r.tall else 0.14, 0.2 if r.tall else 0.12, 0.07 if r.tall else 0.13), at[i] + 0.1, long - 0.1, font="russo", lines=1, come="flip", go="fade", fill="#22D3EE", stroke={"colour": "#0B1020", "width": 0.1})
    r.colours(0, r.end, look="gaming")
    last = r.cuts(r.end, 1, 2.0)
    r.pic(last[0], last[1] - last[0], n=0, colour={"exposure": -34, "blur": 20}, by="glitch", over=0.4)
    r.text(r.say("end"), (0.5, 0.5, 0.84, 0.24), last[0] + 0.15, last[1] - last[0] - 0.15, font="russo", come="pop", loop="beat", turn=r.gap * 2, stroke={"colour": "#0B1020", "width": 0.1}, accent="#22D3EE")


@template("top_list", "Top list, counting down", "Clips", "5, 4, 3, 2, 1: a number, then the clip with its name.", least=1, most=10, good="one clip or photo for each place", music="energetic", fields=(("title", "Title", "Top 3 *places* to eat"), ("notes", "The list, the last place first", "Street noodles\nGrandma's kitchen\nThe harbour")))
def _top(r: Reel) -> None:
    rows = r.lines("notes", 10) or ["One", "Two", "Three"]
    first = r.cuts(0, 1, 2.2)[1]
    r.pic(0, first, n=0, colour={"exposure": -26, "blur": 12}, how=0.14)
    r.text(r.say("title"), (0.5, 0.48, 0.88, 0.3), 0.1, first - 0.15, come="words_pop", go="zoom_blur", quick=0.6, stroke=STROKE, shadow=SOFT)
    t = first
    for i, name in enumerate(rows):
        a, b = r.cuts(t, 1, 0.9)
        r.full([r.a.accent, _dark(r.a.accent, 0.55)], a, b - a, layer="main")
        r.text(str(len(rows) - i), (0.5, 0.5, 0.6, 0.5), a, b - a, lines=1, fill=_reads(r.a.accent), come="slam", quick=0.4, biggest=0.5)
        r.hit("pop", a + 0.1, 0.5)
        c = r.cuts(b, 1, 2.6)[1]
        r.pic(b, c - b, face_h=0.27, by="flash", over=0.3)
        r.shade(b, c - b, reach=0.6 if r.tall else 0.45)
        r.text(f"{len(rows) - i}. {name}", (0.5, 0.73 if r.tall else 0.84, 0.88, 0.12), b + 0.1, c - b - 0.1, lines=2, come="slide_up", go="fade", stroke=STROKE, shadow=SOFT, biggest=0.08)
        t = c
    r.colours(0, r.end, look="punchy", look_amount=60)


@template("three_up", "Three pictures at once", "Clips", "Three strips come one after the other; then each has the whole picture.", least=3, most=3, good="exactly three", music="energetic", fields=(("one", "First", "Eat"), ("two", "Second", "Sleep"), ("three", "Third", "Repeat")))
def _three_up(r: Reel) -> None:
    at = r.cuts(0, 3, 0.95)
    end = r.beat(at[-1] + 1.3)
    r.full("#0B0B12", 0, end)
    g = 0.006
    for i, layer in enumerate(("main", "two", "three")):
        area = (0, i / 3 + g / 2, 1, 1 / 3 - g) if r.tall else (i / 3 + g / 2, 0, 1 / 3 - g, 1)
        r.pic(at[i], end - at[i], n=i, layer=layer, area=area, face_h=0.55, move="", come=names(("slide_right", "slide_left", "slide_right") if r.tall else ("slide_down", "slide_up", "slide_down"), i), quick=0.35)
        spot = (0.5, (i + 0.5) / 3, 0.8, 0.12) if r.tall else ((i + 0.5) / 3, 0.82, 0.28, 0.16)
        r.text(r.say(("one", "two", "three")[i]), spot, at[i] + 0.15, end - at[i] - 0.15, lines=1, come="pop", stroke=STROKE, shadow=SOFT)
        r.hit("swish", at[i], 0.4)
    solo = r.cuts(end, 3, 1.1)
    for i in range(3):
        r.pic(solo[i], solo[i + 1] - solo[i], n=i, face_h=0.32, by=names(("zoom_blur", "whip", "whip"), i) if i else "", over=0.3)
        r.text(r.say(("one", "two", "three")[i]), (0.5, 0.5, 0.86, 0.26), solo[i] + 0.05, solo[i + 1] - solo[i] - 0.05, lines=1, come="slam", stroke=STROKE, shadow=SOFT)
    r.colours(0, r.end, look="punchy", look_amount=70)


# ------------------------------------------------------------------ business
@template("product", "Product", "Business", "The product on a clean ground, three good reasons, the price.", least=1, most=4, good="photos of the product", music="lofi", fields=(("title", "Name of the product", "The *quiet* fan"), ("points", "Three reasons", "Silent at night\nCharges in 1 hour\n2 years guarantee"), ("price", "Price", "$29"), ("button", "What to do", "Link in bio")))
def _product(r: Reel) -> None:
    points = r.lines("points", 4)
    a = r.beat(2.4)
    at = r.cuts(a, max(1, len(points)), 1.4)
    b = at[-1]
    end = r.beat(b + 3.4)
    r.full(["#FFFFFF", "#E5E7EB"], 0, end)
    r.round(0.82, 0.16, 1.1 if r.tall else 0.6, f"{r.a.accent}40", 0, end, layer="ground", loop="float", turn=4)
    r.round(0.12, 0.88, 0.9 if r.tall else 0.5, f"{r.a.accent}30", 0, end, layer="ground", loop="float", turn=5)
    area = (0.09, 0.22, 0.82, 0.46) if r.tall else (0.05, 0.12, 0.46, 0.76)
    n = len(r.a.files)
    turns = r.cuts(0, n, end / n) if n > 1 else [0, end]
    turns[-1] = end
    for i in range(n):
        r.pic(turns[i], turns[i + 1] - turns[i], n=i, area=area, move="", radius=0.08, come="flip" if i else "elastic", quick=0.6 if i else 0.8, shadow={"opacity": 0.3, "blur": 0.03, "y": 0.014}, loop="float")
    r.text(r.say("title"), (0.5, 0.12, 0.86, 0.13) if r.tall else (0.76, 0.24, 0.42, 0.28), 0.3, end - 0.3, font="poppins_black", caps=False, lines=2, fill="#111827", accent=_dark(r.a.accent, 0.8) if r.a.accent == "#FFD400" else r.a.accent, come="words_rise", quick=0.8, biggest=0.08)
    y0, step = (0.755, 0.062) if r.tall else (0.46, 0.115)
    for i, p in enumerate(points):
        y = y0 + i * step
        x = 0.13 if r.tall else 0.57
        d = min(0.07, 0.8 * step * r.a.h / r.a.w) if r.tall else 0.04
        r.round(x, y, d, "#16A34A", at[i], b - at[i], come="pop", go="fade")
        r.round(x, y, d * 0.55, "#FFFFFF", at[i] + 0.05, b - at[i] - 0.05, shape="check", come="pop", go="fade")
        r.text(p, (0.56 if r.tall else 0.78, y, 0.74 if r.tall else 0.36, 0.032 if r.tall else 0.055), at[i] + 0.1, b - at[i] - 0.1, font="poppins", caps=False, lines=1, align="left", fill="#1F2937", come="slide_left", go="fade")
        r.hit("pop", at[i], 0.4)
    if r.say("price"):
        x, y = (0.5, 0.80) if r.tall else (0.77, 0.56)
        r.text(r.say("price"), (x, y, 0.6 if r.tall else 0.34, 0.1 if r.tall else 0.2), b, end - b, font="poppins_black", lines=1, fill="#111827", come="slam", quick=0.45)
    r.text(r.say("button"), (0.5, 0.915, 0.52, 0.032) if r.tall else (0.77, 0.80, 0.3, 0.05), b + 0.5, end - b - 0.5, font="poppins", caps=False, lines=1, box={"fill": "#111827", "pad": 0.75, "radius": 1.0}, come="pop", loop="breathe", turn=1.2)


@template("sale", "Sale", "Business", "Loud colours, running words, the discount as large as it goes.", least=1, most=8, good="photos of what is on sale", music="energetic", fields=(("title", "Title", "SALE"), ("off", "Discount", "-50%"), ("small", "Until when", "Only this weekend"), ("button", "What to do", "Shop now")))
def _sale(r: Reel) -> None:
    n = max(3, len(r.a.files))
    a = r.beat(1.6)
    at = r.cuts(a, n, 0.95)
    end = r.beat(at[-1] + 3.2)
    tone, ink = r.a.accent, _reads(r.a.accent)
    r.full([tone, _dark(tone, 0.72)], 0, end)
    word = r.say("title") or "SALE"
    for i in range(7 if r.tall else 4):
        row = {"type": "text", "text": "   ".join([word] * 8), "font": "anton", "size": 0.12 if r.tall else 0.2, "caps": True, "width": 3, "fill": ink, "opacity": 0.1, "x": 0.5, "y": 0.07 + i * (0.145 if r.tall else 0.27), "name": "Running words"}
        it = r.put("ground", row, 0, end)
        d = 0.4 if i % 2 else -0.4
        it["keyframes"] = {"x": [{"t": 0, "v": 0.5 - d, "ease": "linear"}, {"t": end, "v": 0.5 + d, "ease": "linear"}]}
    r.text(word, (0.5, 0.5, 0.9, 0.42), 0, a, lines=1, fill=ink, come="slam", loop="beat", turn=r.gap, quick=0.4, biggest=0.4)
    r.hit("boom", 0.2, 0.5)
    area = (0.08, 0.14, 0.84, 0.50) if r.tall else (0.05, 0.12, 0.44, 0.76)
    for i in range(n):
        r.pic(at[i], at[i + 1] - at[i], area=area, move="", radius=0.06, come=names(("elastic", "flip", "roll"), i), quick=0.4, shadow=SOFT)
    r.pic(at[-1], end - at[-1], n=0, area=area, move="", radius=0.06, come="flip", quick=0.4, shadow=SOFT)
    x = 0.5 if r.tall else 0.74
    r.text(r.say("off"), (x, 0.765 if r.tall else 0.40, 0.84 if r.tall else 0.44, 0.17 if r.tall else 0.36), a, end - a, lines=1, fill=ink, come="pop", loop="beat", turn=r.gap * 2)
    r.text(r.say("small"), (x, 0.885 if r.tall else 0.66, 0.8 if r.tall else 0.42, 0.026 if r.tall else 0.05), a + 0.4, end - a - 0.4, font="poppins", caps=False, lines=1, fill=ink, come="fade")
    r.text(r.say("button"), (x, 0.94 if r.tall else 0.80, 0.4 if r.tall else 0.24, 0.024 if r.tall else 0.045), at[-1], end - at[-1], font="poppins", caps=False, lines=1, fill="#FFFFFF", box={"fill": "#111111", "pad": 0.8, "radius": 1.0}, come="pop", loop="breathe", turn=1.0)


@template("property", "House tour", "Business", "Room after room, calm, with the price at the end.", least=3, most=14, good="wide pictures of the rooms", music="inspiring", fields=(("title", "Title", "For sale: *family house*"), ("notes", "A name for each room", "Living room\nKitchen\nBedroom\nGarden"), ("price", "Price", "$320,000"), ("small", "Details", "4 rooms · 180 m² · quiet street"), ("button", "Contact", "Call 0300 1234567")))
def _property(r: Reel) -> None:
    n = max(3, len(r.a.files))
    notes = r.lines("notes", 20)
    at = r.cuts(0, n, 2.7)
    for i in range(n):
        long = at[i + 1] - at[i]
        r.pic(at[i], long, move=names(("left", "right", "in"), i), how=0.14, by=names(("dissolve", "wipe_left", "doors"), i) if i else "", over=0.6)
        if i and i - 1 < len(notes):
            r.shape("rect", 0.13 if r.tall else 0.07, 0.86, 0.012 if r.tall else 0.005, 0.05 if r.tall else 0.09, r.a.accent, at[i] + 0.2, long - 0.4, come="rise", go="fade")
            r.text(notes[i - 1], (0.5 if r.tall else 0.33, 0.86, 0.68 if r.tall else 0.48, 0.042 if r.tall else 0.075), at[i] + 0.3, long - 0.5, font="manrope", caps=False, lines=1, align="left", come="wipe", go="fade", quick=0.5, shadow=SOFT)
    r.shade(0, r.end, reach=0.45, strength=0.65)
    r.text(r.say("title"), (0.5, 0.78, 0.86, 0.17), 0.3, at[1] - 0.5, font="manrope", caps=False, lines=2, come="words_rise", go="fade", quick=0.8, shadow=SOFT, biggest=0.08)
    a, b = r.cuts(r.end, 1, 4.0)
    r.pic(a, b - a, n=0, colour={"exposure": -30, "blur": 30}, by="dissolve", over=0.7)
    r.text(r.say("price"), (0.5, 0.42, 0.84, 0.13), a + 0.3, b - a - 0.3, font="manrope", lines=1, come="pop", fill=r.a.accent)
    r.text(r.say("small"), (0.5, 0.53, 0.86, 0.03 if r.tall else 0.05), a + 0.7, b - a - 0.7, font="manrope", caps=False, lines=1, come="fade")
    r.text(r.say("button"), (0.5, 0.64, 0.7, 0.03 if r.tall else 0.05), a + 1.1, b - a - 1.1, font="manrope", caps=False, lines=1, fill="#111827", box={"fill": "#FFFFFF", "pad": 0.7, "radius": 1.0}, come="pop")
    r.colours(0, r.end, look="bright", look_amount=55)


@template("food", "Food", "Business", "Warm colours, the dish close, what is in it.", least=1, most=8, good="the dish from close up", music="happy", fields=(("title", "Dish", "Mango *lassi*"), ("points", "What is in it", "2 mangos\nCold yoghurt\nA little honey\nIce"), ("end", "Last line", "Try it *today*")))
def _food(r: Reel) -> None:
    points = r.lines("points", 7)
    a = r.beat(2.4)
    r.pic(0, a, move="in", how=0.2)
    r.shade(0, a, reach=0.6)
    r.text(r.say("title"), (0.5, 0.78, 0.86, 0.2), 0.2, a - 0.3, font="lilita", caps=False, lines=2, come="elastic", go="fade", quick=0.7, stroke={"colour": "#3B1D0A", "width": 0.1}, accent="#FFD166")
    at = r.cuts(a, max(2, len(points)), 1.25)
    for i in range(len(at) - 1):
        r.pic(at[i], at[i + 1] - at[i], move=names(("out", "left", "in", "right"), i), how=0.12, by=names(("whip", "circle", "push_up"), i), over=0.3)
        if i < len(points):
            r.text(points[i], (0.5, 0.84, 0.84, 0.07 if r.tall else 0.12), at[i] + 0.1, at[i + 1] - at[i] - 0.1, font="lilita", caps=False, lines=1, come="pop", go="fade", fill="#3B1D0A", box={"fill": "#FFF3D6", "pad": 0.4, "radius": 0.5})
            r.hit("pop", at[i] + 0.1, 0.4)
    c, d = r.cuts(at[-1], 1, 2.6)
    r.pic(c, d - c, n=0, move="in", by="zoom_blur", over=0.35)
    r.text(r.say("end"), (0.5, 0.5, 0.84, 0.24), c + 0.3, d - c - 0.3, font="lilita", caps=False, lines=2, come="elastic", quick=0.7, stroke={"colour": "#3B1D0A", "width": 0.1}, accent="#FFD166")
    r.colours(0, r.end, temperature=14, vibrance=26, contrast=8, clarity=10)


@template("review", "What customers say", "Business", "Five stars, the words of a customer, their name.", least=1, most=3, good="a photo of the customer or of your work", music="calm", fields=(("quote", "What was said", "They answered in *ten minutes* and fixed it the same day."), ("name", "Who said it", "Sara, Lahore"), ("title", "Your name", "Bright Repairs")))
def _review(r: Reel) -> None:
    long = max(5.0, 2.6 + 0.34 * len(r.say("quote").split()))
    end = r.beat(long + 2.2)
    r.pic(0, end, n=0, layer="ground", move="in", how=0.08, colour={"blur": 46, "exposure": -22})
    r.shape("rect", 0.5, 0.53, 0.88 if r.tall else 0.66, 0.52 if r.tall else 0.72, "#FFFFFF", 0.1, end - 0.1, come="rise", quick=0.5, radius=0.08, shadow={"opacity": 0.4, "blur": 0.03, "y": 0.012}, name="Card")
    d = (0.24 if r.a.h > r.a.w * 1.4 else 0.17) if r.tall else 0.13
    area = (0.5 - d / 2, (0.27 if r.tall else 0.17) - d * r.a.w / r.a.h / 2, d, d * r.a.w / r.a.h)
    r.pic(0.25, end - 0.25, n=0, layer="top", area=area, face_h=0.62, move="", radius=1.0, come="pop", outline={"colour": "#FFFFFF", "width": 0.006})
    for i in range(5):
        s = (0.075 if r.a.h > r.a.w * 1.4 else 0.055) if r.tall else 0.036
        r.round(0.5 + (i - 2) * s * 1.25, 0.385 if r.tall else 0.33, s, "#F59E0B", 0.6 + i * 0.14, end - 0.6 - i * 0.14, shape="star", layer="top", come="pop")
    r.text(r.say("quote"), (0.5, 0.545, 0.74 if r.tall else 0.56, 0.24 if r.tall else 0.28), 1.2, end - 1.2, font="manrope", caps=False, lines=5, line=1.3, fill="#111827", accent="#D97706", come="words_fade", quick=min(3.5, long * 0.6), biggest=0.05)
    r.text(r.say("name"), (0.5, 0.725 if r.tall else 0.75, 0.66 if r.tall else 0.5, 0.026 if r.tall else 0.045), long * 0.6, end - long * 0.6, font="manrope", caps=False, lines=1, fill="#6B7280", come="fade")
    r.text(r.say("title"), (0.5, 0.88 if r.tall else 0.945, 0.7, 0.034 if r.tall else 0.05), long * 0.7, end - long * 0.7, font="manrope", caps=False, lines=1, come="rise", shadow=SOFT)


@template("hiring", "We are hiring", "Business", "Who you look for, what you offer, how to reach you.", least=1, most=6, good="your team or your place", music="happy", fields=(("title", "Title", "We are *hiring*"), ("role", "Who", "Video editor"), ("points", "What you offer", "Work from home\nGood pay\nFriendly team"), ("button", "How to reach you", "Write to us today")))
def _hiring(r: Reel) -> None:
    points = r.lines("points", 5)
    tone = r.a.accent if r.a.accent != "#FFD400" else "#7C3AED"
    a = r.beat(2.4)
    at = r.cuts(a, max(1, len(points)), 1.3)
    end = r.beat(at[-1] + 2.8)
    area = (0, 0, 1, 0.46) if r.tall else (0.5, 0, 0.5, 1)
    r.full([tone, _dark(tone, 0.4)], 0, end)
    n = max(2, len(r.a.files))
    turns = r.cuts(0, n, end / n)
    turns[-1] = end
    for i in range(n):
        r.pic(turns[i], turns[i + 1] - turns[i], area=area, face_h=0.4, move="", by="dissolve" if i else "", over=0.6)
    left = {"align": "left"} if not r.tall else {}
    r.text(r.say("title"), (0.5, 0.55, 0.88, 0.1) if r.tall else (0.25, 0.2, 0.4, 0.24), 0.2, end - 0.2, font="poppins_black", caps=False, lines=2, come="words_pop", quick=0.6, accent="#FFFFFF" if tone == "#FFD400" else "#FDE047", **left)
    r.text(r.say("role"), (0.5, 0.645, 0.8, 0.045) if r.tall else (0.25, 0.40, 0.38, 0.08), 0.8, end - 0.8, font="poppins", caps=False, lines=1, fill=tone, box={"fill": "#FFFFFF", "pad": 0.4, "radius": 0.4}, come="pop", **left)
    for i, p in enumerate(points):
        y = (0.725 + i * 0.05) if r.tall else (0.53 + i * 0.085)
        r.text(p, (0.5, y, 0.8, 0.03) if r.tall else (0.25, y, 0.38, 0.05), at[i], end - at[i], font="poppins", caps=False, lines=1, come="slide_up", **left)
    r.text(r.say("button"), (0.5, 0.945, 0.7, 0.026) if r.tall else (0.25, 0.9, 0.36, 0.045), at[-1], end - at[-1], font="poppins", caps=False, lines=1, fill="#111827", box={"fill": "#FDE047", "pad": 0.7, "radius": 1.0}, come="pop", loop="breathe", turn=1.2)


# ------------------------------------------------------------------ words
@template("quote", "Quote", "Words", "One strong sentence, word by word, over a quiet picture.", least=0, most=3, good="a calm photo, or nothing", music="calm", fields=(("quote", "The sentence", "Discipline beats *motivation* every single day."), ("name", "Who said it", "")))
def _quote(r: Reel) -> None:
    words = r.say("quote")
    end = r.beat(max(5.5, 2.4 + 0.42 * len(words.split())))
    if r.a.files:
        r.pic(0, end, move="in", how=0.12, colour={"exposure": -22, "saturation": -30})
    else:
        r.full(["#1E1B4B", "#0B0B12"], 0, end)
    r.colours(0, end, vignette=-34, effects=[("dust", 50)])
    r.text("“", (0.5, 0.27 if r.tall else 0.2, 0.3, 0.16), 0.1, end - 0.1, font="dm_serif", lines=1, fill=r.a.accent, come="fade", biggest=0.3)
    r.text(words, (0.5, 0.5, 0.84, 0.42), 0.4, end - 0.4, font="dm_serif", caps=False, lines=6, line=1.16, come="words_rise", quick=min(4.0, end * 0.5), biggest=0.075, shadow=SOFT)
    r.text(r.say("name"), (0.5, 0.80, 0.7, 0.026 if r.tall else 0.045), end * 0.55, end * 0.45, font="outfit", lines=1, spacing=0.16, fill=r.a.accent, come="fade")


@template("kinetic", "Words on the beat", "Words", "Every line hits the screen on a beat, with a new colour.", least=0, most=6, good="nothing needed; photos go behind it", music="energetic", fields=(("lines", "Your lines", "You wait\nfor the *right* time\nThere is none\nSTART"),))
def _kinetic(r: Reel) -> None:
    rows = r.lines("lines", 16) or ["START"]
    at = r.cuts(0, len(rows), 1.0)
    at[-1] = r.beat(at[-2] + 2.0)
    sets = ((r.a.accent, _reads(r.a.accent)), ("#0B0B12", "#FFFFFF"), ("#FFFFFF", "#111111"), ("#E11D48", "#FFFFFF"), ("#2563EB", "#FFFFFF"))
    for i, row in enumerate(rows):
        ground, ink = names(sets, i)
        long = at[i + 1] - at[i]
        if r.a.files and i % 2:
            r.pic(at[i], long, how=0.2, speed="hero", colour={"exposure": -24, "contrast": 20}, by="zoom_blur", over=0.24)
            ink = "#FFFFFF"
        else:
            r.full(ground, at[i], long, layer="main")
        r.text(row, (0.5, 0.5, 0.9, 0.6), at[i], long, fill=ink, accent=r.a.accent if ink != "#111111" else "#E11D48", come=names(("slam", "zoom_blur", "whip", "flip", "elastic"), i), quick=0.32, biggest=0.3, rotate=names((0, -4, 0, 4), i))
        r.hit(names(("pop", "swish"), i), at[i], 0.35)


@template("facts", "Did you know?", "Words", "Short facts with a number each, over your pictures.", least=0, most=8, good="pictures that go with the facts", music="lofi", fields=(("title", "Title", "3 things *nobody* tells you"), ("lines", "The facts", "Honey never goes bad\nOctopuses have three hearts\nBananas are berries")))
def _facts(r: Reel) -> None:
    rows = r.lines("lines", 8) or ["…"]
    a = r.beat(2.2)
    tone = r.a.accent
    if r.a.files:
        r.pic(0, a, n=0, colour={"exposure": -24, "blur": 10})
    r.text(r.say("title"), (0.5, 0.48, 0.88, 0.34), 0.1, a - 0.1, come="words_pop", quick=0.7, stroke=STROKE, shadow=SOFT)
    t = a
    for i, row in enumerate(rows):
        b = r.cuts(t, 1, max(2.4, 1.2 + 0.36 * len(row.split())))[1]
        if r.a.files:
            r.pic(t, b - t, move=names(("in", "left"), i), colour={"exposure": -16}, by=names(("push_up", "whip"), i), over=0.35)
        r.round(0.5, 0.30 if r.tall else 0.24, 0.24 if r.tall else 0.12, tone, t + 0.1, b - t - 0.1, come="elastic", go="fade")
        r.text(str(i + 1), (0.5, 0.30 if r.tall else 0.24, 0.15, 0.08 if r.tall else 0.13), t + 0.15, b - t - 0.15, lines=1, fill=_reads(tone), come="elastic", go="fade")
        r.text(row, (0.5, 0.56 if r.tall else 0.60, 0.86, 0.32), t + 0.3, b - t - 0.35, font="poppins", caps=False, lines=4, come="words_rise", go="fade", quick=0.8, shadow=SOFT, biggest=0.075, stroke={"colour": "#000000", "width": 0.05})
        r.hit("pop", t + 0.1, 0.4)
        t = b
    if not r.a.files:
        r.full([_dark(tone, 0.3), "#0B0B12"], 0, r.end)


@template("quiz", "Quiz", "Words", "A question, three answers, a countdown, and the right one turns green.", least=0, most=3, good="a picture for the background", music="tense", fields=(("title", "Question", "Which planet has the most *moons*?"), ("lines", "Three answers", "Jupiter\nSaturn\nMars"), ("right", "Number of the right one", "2"), ("end", "Last line", "Did you know it?")))
def _quiz(r: Reel) -> None:
    rows = r.lines("lines", 4) or ["Yes", "No"]
    right = next((int(c) for c in r.say("right") if c.isdigit()), 1) - 1
    ask, count = 1.2, 1.2 + 0.45 * len(rows) + 0.6
    solve = count + 3
    end = solve + 3.2
    if r.a.files:
        r.pic(0, end, layer="ground", colour={"exposure": -34, "blur": 30}, how=0.1)
    else:
        r.full(["#312E81", "#0B0B12"], 0, end)
    r.text(r.say("title"), (0.5, 0.20 if r.tall else 0.17, 0.88, 0.22 if r.tall else 0.24), 0.1, end - 0.1, font="poppins", caps=False, lines=4, come="words_pop", quick=0.8, accent=r.a.accent, biggest=0.075, shadow=SOFT)
    h, step = (0.085, 0.1) if r.tall else (0.115, 0.14)
    for i, row in enumerate(rows):
        y, a = (0.375 if r.tall else 0.42) + i * step, ask + i * 0.45
        wide = 0.84 if r.tall else 0.56
        good = i == right % len(rows)
        r.shape("rect", 0.5, y, wide, h, "#FFFFFF", a, solve - a, come="slide_up", radius=0.35)
        r.shape("rect", 0.5, y, wide, h, "#16A34A" if good else "#FFFFFF", solve, end - solve, radius=0.35, opacity=1 if good else 0.45, loop="pulse" if good else "")
        r.text(f"{'ABCD'[i]}   {row}", (0.5, y, wide * 0.86, h * 0.44), a + 0.1, solve - a - 0.1, font="poppins", caps=False, lines=1, align="left", fill="#111827", come="fade")
        r.text(f"{'ABCD'[i]}   {row}", (0.5, y, wide * 0.86, h * 0.44), solve, end - solve, font="poppins", caps=False, lines=1, align="left", fill="#FFFFFF" if good else "#374151")
    for s in range(3):
        r.text(str(3 - s), (0.5, 0.755 if r.tall else 0.90, 0.3, 0.07 if r.tall else 0.13), count + s, 1, lines=1, fill=r.a.accent, come="slam", go="fade", quick=0.3, shadow=SOFT)
        r.hit("click", count + s, 0.5)
    r.hit("ding", solve, 0.6)
    r.text(r.say("end"), (0.5, 0.755 if r.tall else 0.91, 0.8, 0.05 if r.tall else 0.08), solve + 0.5, end - solve - 0.5, font="poppins", caps=False, lines=1, come="pop", shadow=SOFT)


@template("steps", "How to, step by step", "Words", "Numbered steps over your clips, with a line that fills up.", least=1, most=10, good="one clip for each step", music="lofi", fields=(("title", "Title", "Perfect *coffee* at home"), ("lines", "The steps", "Warm the cup\nGrind it fresh\nPour slowly\nWait a minute")))
def _steps(r: Reel) -> None:
    rows = r.lines("lines", 10) or ["…"]
    a = r.beat(2.2)
    r.pic(0, a, n=len(r.a.files) - 1, how=0.12)
    r.shade(0, a, reach=0.7)
    r.text(r.say("title"), (0.5, 0.74, 0.88, 0.24), 0.1, a - 0.2, font="poppins_black", caps=False, lines=3, come="words_rise", go="fade", quick=0.7, shadow=SOFT)
    t = a
    r.turn = 0
    for i, row in enumerate(rows):
        b = r.cuts(t, 1, max(2.6, 1.4 + 0.34 * len(row.split())))[1]
        r.pic(t, b - t, face_h=0.24, by=names(("push_left", "wipe_left"), i), over=0.35)
        y = 0.72 if r.tall else 0.84
        r.shape("rect", 0.5, y, 0.9 if r.tall else 0.72, 0.13 if r.tall else 0.18, "#FFFFFF", t + 0.1, b - t - 0.15, come="slide_up", go="fade", radius=0.25, shadow=SOFT)
        x = 0.155 if r.tall else 0.195
        r.round(x, y, 0.14 if r.tall else 0.075, r.a.accent, t + 0.2, b - t - 0.25, come="pop", go="fade")
        r.text(str(i + 1), (x, y, 0.08, 0.045 if r.tall else 0.08), t + 0.25, b - t - 0.3, font="poppins_black", lines=1, fill=_reads(r.a.accent), come="pop", go="fade")
        r.text(row, (0.585 if r.tall else 0.54, y, 0.62 if r.tall else 0.56, 0.085 if r.tall else 0.12), t + 0.3, b - t - 0.35, font="poppins", caps=False, lines=2, align="left", fill="#111827", accent="#D97706", come="fade", go="fade", biggest=0.04)
        t = b
    line = r.shape("rect", 0.5, 0.012 if r.tall else 0.016, 1.0, 0.014 if r.tall else 0.02, r.a.accent, 0, r.end, layer="top", name="How far")
    line["keyframes"] = {"x": [{"t": 0, "v": -0.5, "ease": "linear"}, {"t": r.end, "v": 0.5, "ease": "linear"}]}
    r.colours(0, r.end, look="clean")


@template("news", "News", "Words", "A studio look: a red band, a headline, words that run through at the bottom.", least=1, most=8, good="pictures of what happened", music="tense", size="16:9", fields=(("title", "Headline", "City opens its *first* night market"), ("tag", "Tag", "BREAKING"), ("run", "Words that run through", "Doors open at 7 pm · Entry is free · Bring your family")))
def _news(r: Reel) -> None:
    n = max(3, len(r.a.files))
    at = r.cuts(0, n, 3.0)
    for i in range(n):
        r.pic(at[i], at[i + 1] - at[i], move=names(("in", "left", "out"), i), how=0.08, by="push_left" if i else "", over=0.5)
    end = r.end
    r.colours(0, end, contrast=12, clarity=10, vibrance=8)
    y, h = (0.77, 0.15) if r.tall else (0.79, 0.17)
    r.shape("rect", 0.5, y, 0.94, h, "#FFFFFF", 0.5, end - 0.5, come="slide_right", quick=0.5, name="Band")
    r.shape("rect", 0.04, y, 0.02 if r.tall else 0.012, h, "#D90429", 0.5, end - 0.5, come="slide_right", quick=0.5)
    r.text(r.say("title"), (0.52, y, 0.84, h * 0.74), 0.8, end - 0.8, font="poppins", caps=False, lines=2, align="left", fill="#111111", accent="#D90429", come="wipe", quick=0.6)
    tag = r.text(r.say("tag"), (0.24 if r.tall else 0.13, y - h / 2 - (0.026 if r.tall else 0.045), 0.36 if r.tall else 0.18, 0.03 if r.tall else 0.05), 0.3, end - 0.3, font="poppins_black", lines=1, box={"fill": "#D90429", "pad": 0.5, "radius": 0.0}, come="slide_right", loop="", quick=0.4)
    if tag:
        tag["name"] = "Tag"
    low = 0.925 if r.tall else 0.945
    r.shape("rect", 0.5, low, 1.02, 0.045 if r.tall else 0.07, "#111827", 0.2, end - 0.2, come="fade")
    if r.say("run"):
        it = r.put("top", {"type": "text", "text": "      ".join([r.say("run")] * 9), "font": "poppins", "size": 0.02 if r.tall else 0.034, "width": 3, "fill": "#FFFFFF", "x": 1.2, "y": low, "name": "Running words"}, 0.2, end - 0.2)
        it["keyframes"] = {"x": [{"t": 0, "v": 1.3, "ease": "linear"}, {"t": end - 0.2, "v": 1.3 - 0.13 * end, "ease": "linear"}]}
    r.hit("swish", 0.4, 0.4)


@template("days_left", "Only … days left", "Words", "Counts down to your day.", least=0, most=6, good="pictures of what is coming", music="epic", fields=(("number", "How many days", "3"), ("title", "What is coming", "Grand *opening*"), ("small", "When and where", "Saturday, 6 pm, Main Street")))
def _days(r: Reel) -> None:
    left = next((int(x) for x in ["".join(c for c in r.say("number") if c.isdigit())] if x), 3)
    count = [left + k for k in range(4, -1, -1)]
    at = r.cuts(0, 5, 0.5)
    b = r.beat(at[-2] + 2.6)
    end = r.beat(b + 3.4)
    tone = r.a.accent
    if r.a.files:
        at2 = r.cuts(0, max(2, len(r.a.files)), end / max(2, len(r.a.files)))
        at2[-1] = end
        for i in range(len(at2) - 1):
            r.pic(at2[i], at2[i + 1] - at2[i], layer="ground", colour={"exposure": -34, "contrast": 14, "blur": 6}, by="dissolve" if i else "", over=0.6)
    else:
        r.full([_dark(tone, 0.3), "#050507"], 0, end)
    for i, n in enumerate(count):
        last = i == 4
        r.text(str(n), (0.5, 0.42, 0.8, 0.44), at[i], (b if last else at[i + 1]) - at[i], lines=1, fill=tone, come="slam", quick=0.3, biggest=0.5, stroke=STROKE, shadow=SOFT, glow={"colour": tone, "amount": 30} if last else None)
        r.hit("click" if not last else "boom", at[i], 0.5)
    r.text("day left" if left == 1 else "days left", (0.5, 0.70, 0.7, 0.07 if r.tall else 0.11), at[-2] + 0.35, b - at[-2] - 0.35, lines=1, spacing=0.1, come="rise", stroke=STROKE, shadow=SOFT)
    r.text(r.say("title"), (0.5, 0.46, 0.88, 0.32), b, end - b, come="zoom_blur", quick=0.5, stroke=STROKE, shadow=SOFT)
    r.text(r.say("small"), (0.5, 0.70, 0.86, 0.036 if r.tall else 0.06), b + 0.5, end - b - 0.5, font="poppins", caps=False, lines=1, fill="#111111", box={"fill": tone, "pad": 0.5, "radius": 0.4}, come="pop")
    r.colours(0, end, effects=[("embers", 45)])


# ------------------------------------------------------------------ occasions
@template("birthday", "Birthday", "Occasions", "Confetti, the name, the photos, a wish.", least=1, most=10, good="photos of the birthday child", music="happy", fields=(("title", "Greeting", "Happy *birthday*"), ("name", "Name", "Zara"), ("end", "Your wish", "May this year be your best one yet")))
def _birthday(r: Reel) -> None:
    n = max(3, len(r.a.files))
    a = r.beat(2.6)
    at = r.cuts(a, n, 1.6)
    end = r.beat(at[-1] + 3.2)
    r.full(["#F472B6", "#7C3AED"], 0, end, angle=60)
    for i, (x, y, s) in enumerate(((0.12, 0.2, 0.3), (0.9, 0.32, 0.4), (0.1, 0.78, 0.44), (0.88, 0.85, 0.3))):
        r.round(x, y, s if r.tall else s * 0.55, "#FFFFFF1F", 0, end, layer="ground", loop="float", turn=3 + i * 0.7)
    r.text(r.say("title"), (0.5, 0.40, 0.86, 0.22), 0.1, a - 0.15, font="titan", caps=False, lines=2, come="elastic", go="zoom_blur", quick=0.8, accent="#FDE047", shadow=SOFT)
    r.text(r.say("name"), (0.5, 0.60, 0.8, 0.13), 0.7, a - 0.8, font="titan", caps=False, lines=1, come="pop", go="zoom_blur", fill="#FDE047", shadow=SOFT)
    r.emoji("u1f381", 0.5, 0.78, 0.22, 0.9, a - 1.0, loop="wiggle")
    area = (0.09, 0.14, 0.82, 0.60) if r.tall else (0.24, 0.08, 0.52, 0.72)
    for i in range(n):
        r.pic(at[i], at[i + 1] - at[i], area=area, face_h=0.36, move="", radius=0.07, rotate=names((-3, 3, -2, 2), i), come=names(("drop", "spin", "flip"), i), go="zoom_blur", quick=0.45, outline={"colour": "#FFFFFF", "width": 0.01}, shadow=SOFT)
        r.hit("pop", at[i], 0.35)
    r.text(r.say("name"), (0.5, 0.86 if r.tall else 0.9, 0.8, 0.08 if r.tall else 0.12), a, at[-1] - a, font="titan", caps=False, lines=1, come="pop", go="fade", fill="#FDE047", shadow=SOFT)
    r.pic(at[-1], end - at[-1], n=0, area=(0.29, 0.12, 0.42, 0.42 * r.a.w / r.a.h) if r.tall else (0.38, 0.07, 0.24, 0.24 * r.a.w / r.a.h), face_h=0.6, move="", radius=1.0, come="elastic", quick=0.7, outline={"colour": "#FDE047", "width": 0.008})
    r.text(r.say("end"), (0.5, 0.66 if r.tall else 0.74, 0.84, 0.28), at[-1] + 0.4, end - at[-1] - 0.4, font="titan", caps=False, lines=4, come="words_pop", quick=1.0, shadow=SOFT, biggest=0.07)
    r.colours(0, end, effects=[("confetti", 65)])


@template("invitation", "Invitation", "Occasions", "Gold, serif letters, falling petals: for a wedding or an engagement.", least=0, most=6, good="one or two photos, or none", music="inspiring", fields=(("small", "First line", "Together with their families"), ("title", "The names", "Aisha *&* Omar"), ("date", "Date", "Saturday, 14 March, 6 pm"), ("place", "Place", "Pearl Garden, Karachi"), ("end", "Last line", "We would love to have you there")))
def _invitation(r: Reel) -> None:
    n = len(r.a.files)
    a, b = r.beat(5.4), r.beat(10.4)
    end = r.beat(13.8) if r.say("end") else b
    r.full(["#FBF7EF", "#EFE3CC"], 0, end)
    gold = {"colour": "#B88A2C", "gradient": ["#D9B45B", "#8F6A1E"], "angle": 60}
    if n:
        at = r.cuts(0, n, end / n)
        at[-1] = end
        for i in range(n):
            r.pic(at[i], at[i + 1] - at[i], layer="ground", face_h=0.2, how=0.08, colour={"fade": 26, "saturation": -24, "exposure": 14}, by="dissolve" if i else "", over=1.0, opacity=0.34)
    for k, w in ((0.0, 0.003), (0.018, 0.0015)):
        r.shape("frame", 0.5, 0.5, (0.90 if r.tall else 0.94) - 2 * k, (0.94 if r.tall else 0.88) - 2 * k * r.a.w / r.a.h, gold, 0, end, thick=w * 2.2, come="fade", quick=1.0)
    ink, soft = "#3F3322", "#7A6538"
    small = 0.022 if r.tall else 0.04
    r.text(r.say("small"), (0.5, 0.24, 0.74, small), 0.4, a - 0.6, font="outfit", lines=1, spacing=0.14, fill=soft, come="fade", go="fade", quick=0.8)
    r.text(r.say("title"), (0.5, 0.47, 0.78, 0.32), 0.9, a - 1.1, font="dm_serif", caps=False, lines=3, fill=ink, accent="#B88A2C", come="words_rise", go="fade", quick=1.4, biggest=0.11)
    r.shape("heart", 0.5, 0.73, 0.06 if r.tall else 0.03, (0.06 if r.tall else 0.03) * r.a.w / r.a.h, gold, 1.8, a - 2.0, come="pop", loop="heartbeat", turn=1.4)
    r.text(r.say("date"), (0.5, 0.41, 0.76, 0.12), a, b - a - 0.2, font="dm_serif", caps=False, lines=2, fill=ink, come="rise", go="fade", quick=0.8, biggest=0.06)
    r.shape("rect", 0.5, 0.52, 0.2, 0.0015 if r.tall else 0.003, gold, a + 0.4, b - a - 0.6, come="stretch", go="fade", quick=0.8)
    r.text(r.say("place"), (0.5, 0.62, 0.76, 0.12), a + 0.7, b - a - 0.9, font="dm_serif", caps=False, lines=2, fill=ink, come="rise", go="fade", quick=0.8, biggest=0.05)
    r.text(r.say("end"), (0.5, 0.5, 0.74, 0.24), b, end - b, font="dm_serif", caps=False, lines=4, fill=ink, come="words_fade", quick=1.4, biggest=0.06)
    r.colours(0, end, effects=[("petals", 45)])


@template("greeting", "Festive greeting", "Occasions", "Night blue, gold, a moon and small lights: Eid, Ramadan, New Year, Diwali.", least=0, most=4, good="your logo or a photo, or nothing", music="inspiring", fields=(("title", "Greeting", "Eid *Mubarak*"), ("small", "Wish", "Peace and joy to you and your family"), ("name", "From", "From all of us")))
def _greeting(r: Reel) -> None:
    end = r.beat(8.6)
    r.full(["#0B1238", "#1E1B4B"], 0, end)
    if r.a.files:
        r.pic(0, end, layer="ground", colour={"exposure": -30, "blur": 34, "temperature": -20}, opacity=0.4, how=0.1)
    gold = {"colour": "#F5C451", "gradient": ["#FFE9A8", "#D99A1F"], "angle": 70}
    x, y, w = (0.70, 0.20, 0.34) if r.tall else (0.80, 0.27, 0.19)
    r.round(x, y, w, gold, 0.2, end - 0.2, come="rise", quick=1.2, shadow={"colour": "#F5C451", "opacity": 0.7, "blur": 0.03, "x": 0, "y": 0}, mask={"shape": "ellipse", "x": 0.30, "y": 0.40, "w": 0.88, "h": 0.88, "feather": 0.01, "invert": True}, name="Moon")
    for i, (sx, long) in enumerate(((0.12, 0.16), (0.27, 0.24), (0.43, 0.12))):
        r.shape("rect", sx, long / 2, 0.003, long, "#F5C45188", 0.3 + i * 0.15, end - 0.3 - i * 0.15, come="slide_down", quick=0.8)
        r.round(sx, long + 0.02, 0.075 if r.tall else 0.036, gold, 0.3 + i * 0.15, end - 0.3 - i * 0.15, shape="star", come="slide_down", quick=0.8, loop="flicker" if i == 1 else "", turn=2.5, shadow={"colour": "#F5C451", "opacity": 0.9, "blur": 0.015, "x": 0, "y": 0})
    r.text(r.say("title"), (0.5, 0.50, 0.86, 0.26), 0.9, end - 0.9, font="dm_serif", caps=False, lines=2, come="zoom_blur", quick=1.2, fill={"colour": "#FFE9A8", "gradient": ["#FFF4CF", "#E0A526"], "angle": 90}, accent="#FFFFFF", shadow=SOFT)
    r.text(r.say("small"), (0.5, 0.71, 0.78, 0.09), 2.0, end - 2.0, font="outfit", caps=False, lines=2, come="words_fade", quick=1.4, biggest=0.034 if r.tall else 0.055, line=1.3)
    r.text(r.say("name"), (0.5, 0.87, 0.7, 0.022 if r.tall else 0.04), 3.2, end - 3.2, font="outfit", lines=1, spacing=0.2, fill="#F5C451", come="fade")
    r.colours(0, end, effects=[("fireflies", 70)])


@template("thank_you", "Thank you, followers", "Occasions", "A number to be proud of, with confetti.", least=0, most=9, good="photos of your best posts", music="energetic", fields=(("number", "Number", "10,000"), ("title", "What", "followers"), ("end", "Last line", "You did *this*. Thank you.")))
def _thanks(r: Reel) -> None:
    a = r.beat(4.2)
    end = r.beat(a + 3.2)
    if r.a.files:
        at = r.cuts(0, max(3, len(r.a.files)), end / max(3, len(r.a.files)))
        at[-1] = end
        for i in range(len(at) - 1):
            r.pic(at[i], at[i + 1] - at[i], layer="ground", colour={"exposure": -30, "blur": 8}, by="zoom_blur" if i else "", over=0.3)
    else:
        r.full(["#2563EB", "#7C3AED"], 0, end, angle=50)
    digits = "".join(c for c in r.say("number") if c.isdigit())
    full = int(digits) if digits else 0
    if full >= 10:  # it counts up
        steps = [0.02, 0.09, 0.21, 0.38, 0.55, 0.71, 0.84, 0.93, 0.98]
        for i, k in enumerate(steps):
            r.text(f"{int(full * k):,}", (0.5, 0.42, 0.88, 0.24), i * 0.16, 0.16, lines=1, biggest=0.22, fill="#FFFFFF")
        start = len(steps) * 0.16
    else:
        start = 0.1
    r.text(r.say("number"), (0.5, 0.42, 0.88, 0.24), start, a - start, lines=1, come="slam", quick=0.4, biggest=0.22, fill=r.a.accent, stroke=STROKE, shadow=SOFT)
    r.hit("boom", start, 0.6)
    r.text(r.say("title"), (0.5, 0.60, 0.8, 0.08), start + 0.3, a - start - 0.3, lines=1, come="rise", shadow=SOFT)
    r.text(r.say("end"), (0.5, 0.5, 0.86, 0.36), a, end - a, come="words_pop", quick=0.9, stroke=STROKE, shadow=SOFT)
    r.colours(start, end - start, effects=[("confetti", 80)])


# ------------------------------------------------------------------ for the channel
@template("intro", "Channel intro", "Channel", "Four seconds with your picture and your name.", least=1, most=1, good="your logo or your face", music="energetic", size="16:9", fields=(("title", "Name of the channel", "TECH *TALKS*"), ("small", "What it is about", "Every Friday")))
def _intro(r: Reel) -> None:
    end = r.beat(4.4)
    tone = r.a.accent
    r.full([_dark(tone, 0.32), "#07070C"], 0, end)
    for i in range(3):
        r.round(0.5, 0.40, (0.9 + i * 0.5) * (1 if r.tall else 0.5), {"colour": tone}, 0.05 + i * 0.12, end - 0.05 - i * 0.12, shape="ring", thick=0.01, opacity=0.5 - i * 0.14, come="zoom_in", quick=0.7, loop="pulse", turn=1.6)
    d = 0.44 if r.tall else 0.22
    r.pic(0.15, end - 0.15, area=(0.5 - d / 2, 0.40 - d * r.a.w / r.a.h / 2, d, d * r.a.w / r.a.h), face_h=0.6, move="", radius=1.0, come="elastic", quick=0.8, outline={"colour": "#FFFFFF", "width": 0.008}, shadow=SOFT, layer="top")
    r.text(r.say("title"), (0.5, 0.68 if r.tall else 0.76, 0.86, 0.14 if r.tall else 0.17), 0.8, end - 0.8, lines=1, come="stretch", quick=0.4, shadow=SOFT)
    r.text(r.say("small"), (0.5, 0.79 if r.tall else 0.90, 0.7, 0.026 if r.tall else 0.045), 1.3, end - 1.3, font="outfit", lines=1, spacing=0.3, fill=tone, come="fade")
    sweep = r.shape("rect", 0, 0.5, 0.12, 1.4, "#FFFFFF", 0.75, 0.6, layer="top", opacity=0.35, rotate=18, blend="soft")
    sweep["keyframes"] = {"x": [{"t": 0, "v": -0.2, "ease": "linear"}, {"t": 0.6, "v": 1.2, "ease": "linear"}]}
    r.hit("swish", 0.2, 0.45)
    r.hit("boom", 0.8, 0.55)


@template("end_screen", "End screen", "Channel", "Room for two videos and your picture, for the last seconds on YouTube.", least=0, most=1, good="your logo or your face", music="lofi", size="16:9", fields=(("title", "Title", "Watch *next*"), ("one", "Over the first box", "Newest video"), ("two", "Over the second box", "Best for you"), ("small", "Under your picture", "Subscribe")))
def _end_screen(r: Reel) -> None:
    end = 15.0
    tone = r.a.accent
    tall = r.a.h > r.a.w * 1.2
    r.full([_dark(tone, 0.3), "#0B0B12"], 0, end)
    for i in range(5):
        r.round((i * 0.27 + 0.05) % 1, (i * 0.37 + 0.1) % 1, 0.3 if not tall else 0.6, f"{tone}14", 0, end, layer="ground", loop="float", turn=4 + i)
    if tall:
        boxes, who = ((0.5, 0.285), (0.5, 0.585)), (0.5, 0.82, 0.24)
        w = 0.80
    else:
        boxes, who = ((0.70, 0.31), (0.70, 0.74)), (0.21, 0.52, 0.17)
        w = 0.44
    h = w * r.a.w / r.a.h * 9 / 16 if not tall else w * r.a.w * 9 / 16 / r.a.h
    if not tall:
        h = min(h, 0.36)
        w = h * r.a.h * 16 / 9 / r.a.w
    r.text(r.say("title"), (0.5, 0.09, 0.8, 0.07) if tall else (0.21, 0.17, 0.32, 0.16), 0.1, end - 0.1, lines=1 if tall else 2, come="words_pop", quick=0.6)
    for (x, y), label, wait in zip(boxes, (r.say("one"), r.say("two")), (0.4, 0.7), strict=True):
        r.shape("rect", x, y, w, h, "#00000088", wait, end - wait, radius=0.05, come="pop", name="Place for a video")
        r.shape("frame", x, y, w, h, tone, wait, end - wait, radius=0.05, thick=0.014, come="pop", loop="breathe", turn=2.4)
        r.text(label, (x, y - h / 2 - (0.022 if tall else 0.035), w * 0.9, 0.022 if tall else 0.04), wait + 0.2, end - wait - 0.2, font="poppins", caps=False, lines=1, come="fade")
    x, y, d = who
    if r.a.files:
        r.pic(0.6, end - 0.6, layer="top", area=(x - d / 2, y - d * r.a.w / r.a.h / 2, d, d * r.a.w / r.a.h), face_h=0.6, move="", radius=1.0, come="elastic", quick=0.7, outline={"colour": "#FFFFFF", "width": 0.006})
    else:
        r.round(x, y, d, tone, 0.6, end - 0.6, come="elastic", quick=0.7)
    r.text(r.say("small"), (x, y + d * r.a.w / r.a.h / 2 + (0.035 if tall else 0.06), 0.4 if tall else 0.2, 0.026 if tall else 0.045), 0.9, end - 0.9, font="poppins", caps=False, lines=1, box={"fill": "#DC2626", "pad": 0.6, "radius": 0.4}, come="pop", loop="breathe", turn=1.6)


@template("podcast", "Podcast clip", "Channel", "The talk on a card, the topic over it, moving bars under it. The clip is heard.", least=1, most=1, good="a clip with somebody talking", music="", sound=True, fields=(("title", "Topic", "How I lost *everything* at 25"), ("name", "Who is talking", "Omar, founder"), ("small", "Name of the show", "THE LATE TABLE")))
def _podcast(r: Reel) -> None:
    f = r.a.files[0]
    end = min(90.0, f.duration) if f.type == "video" and f.duration else 8.0
    f.moments = [0.0]
    tone = r.a.accent
    r.full(["#17171F", _dark(tone, 0.28)], 0, end, angle=65)
    area = (0.07, 0.27, 0.86, 0.43) if r.tall else (0.05, 0.12, 0.52, 0.76)
    r.pic(0, end, area=area, face_h=0.42, move="", heard=True, radius=0.07, come="rise", quick=0.5, shadow={"opacity": 0.6, "blur": 0.03, "y": 0.012})
    side = "center" if r.tall else "left"
    r.text(r.say("small"), (0.5, 0.075, 0.7, 0.022) if r.tall else (0.79, 0.17, 0.36, 0.035), 0.1, end - 0.1, font="outfit", lines=1, spacing=0.24, fill=tone, align=side, come="fade")
    r.text(r.say("title"), (0.5, 0.17, 0.86, 0.13) if r.tall else (0.79, 0.40, 0.36, 0.36), 0.2, end - 0.2, font="poppins", caps=False, lines=3 if r.tall else 5, align=side, come="words_rise", quick=0.9, biggest=0.065)
    r.text(r.say("name"), (0.5, 0.745, 0.7, 0.026) if r.tall else (0.79, 0.64, 0.36, 0.04), 0.5, end - 0.5, font="poppins", caps=False, lines=1, align=side, fill="#D1D5DB", come="fade")
    n = 25
    for i in range(n):
        x = (0.14 + i * 0.03) if r.tall else (0.62 + i * 0.0142)
        r.shape("rect", x, 0.86 if r.tall else 0.80, 0.014 if r.tall else 0.007, 0.016 + 0.05 * abs(math.sin(i * 1.7) * math.cos(i * 0.6)), tone, 0, end, radius=1.0, group="bars", loop=names(("jelly", "pulse", "bounce"), i), turn=0.35 + (i * 7 % 5) * 0.09, name="Bars")


SIZES = templates.SIZES


def make(key: str, a: Ask) -> dict[str, Any]:
    """A finished project for the video editor."""
    t = TEMPLATES[key]
    a = replace(a, files=a.files[: t.most] or ([] if t.least == 0 else [File("background:studio", "image", 1920, 1080)]), words={k: a.words.get(k, "") for k, _, _ in t.fields})
    r = Reel(a)
    t.make(r)
    tracks = [{"type": "visual", "name": {"ground": "Background", "main": "Pictures", "two": "Pictures 2", "three": "Pictures 3", "over": "Colours", "shapes": "Shapes", "words": "Words", "top": "On top"}[k], "items": v} for k in LAYERS if (v := r.layers[k])]
    tracks = [x for one in tracks for x in _apart(one)]
    end = max((i["start"] + i["duration"] for x in tracks for i in x["items"]), default=1.0)
    if a.music:
        loud = 0.16 if r.hears else 0.8
        tracks.append({"type": "audio", "name": "Music", "items": [{"type": "audio", "asset": a.music, "name": "Music", "start": 0, "duration": end, "volume": loud, "fade_out": min(1.5, end / 4), **({"sound": {"duck": True}} if r.hears else {})}]})
    if r.sounds:
        tracks += _apart({"type": "audio", "name": "Sounds", "items": sorted(({**s, "duration": min(s["duration"], max(0.1, end - s["start"]))} for s in r.sounds if s["start"] < end), key=lambda s: s["start"])})
    return document.clean({"kind": "video", "w": a.w, "h": a.h, "fps": 30, "background": {"colour": "#000000"}, "tracks": tracks})


def _apart(track: dict[str, Any]) -> list[dict[str, Any]]:
    """Things that show at the same time get tracks of their own: on a timeline nothing lies on top of something else. The order in which they
    were put down stays the order in which they lie over each other. What belongs to one group (a photo and its frame) stays together."""
    rows: list[list[Item]] = []
    for it in track["items"]:
        a, b = it["start"], it["start"] + it["duration"]
        low = 0  # it has to be above everything it covers that was there before
        for n, row in enumerate(rows):
            if any(x["start"] < b - 1e-3 and x["start"] + x["duration"] > a + 1e-3 and not (x.get("group") and x.get("group") == it.get("group")) for x in row):
                low = n + 1
        if low == len(rows):
            rows.append([])
        rows[low].append(it)
    return [{**track, "name": track["name"] if not n else f"{track['name']} {n + 1}", "items": row} for n, row in enumerate(rows)]
