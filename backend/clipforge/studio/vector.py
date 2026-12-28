"""Drawings made of lines (0.12.0): SVG files become ordinary shapes of the editor, which can be coloured, moved and filled with a photo.

A small reader of our own: paths, rectangles, circles, polygons, groups, transforms and plain colours. What it can't draw (writing,
photos inside the file, filters) is left out and said."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any
from xml.etree import ElementTree

import cv2
import numpy as np

MOST_BYTES = 8 * 1024**2
MOST_SHAPES = 400
MOST_POINTS = 1200
#: As large as a drawing is painted when lines have to be turned into areas.
SIDE = 2400

Ring = list[tuple[float, float]]


class BadFile(ValueError):
    pass


@dataclass
class Shape:
    rings: list[Ring]
    colour: str
    gradient: list[str] | None = None
    opacity: float = 1.0


@dataclass
class Drawing:
    width: float
    height: float
    shapes: list[Shape] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ paths
_PART = re.compile(r"([MmZzLlHhVvCcSsQqTtAa])|([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")
_NEEDS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
_ARC = re.compile(r"\s*,?\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*,?\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*,?\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*,?\s*([01])\s*,?\s*([01])")


def _commands(d: str):
    """(letter, numbers) one after the other; a letter may be left out when it is the same again."""
    at, letter = 0, ""
    numbers: list[float] = []
    while at < len(d):
        if letter in "Aa" and letter and not numbers and (m := _ARC.match(d, at)):  # the two flags of an arc may stand without a space
            numbers, at = [float(m.group(i)) for i in range(1, 6)], m.end()
            continue
        m = _PART.search(d, at)
        if m is None:
            return
        at = m.end()
        if m.group(1):
            letter, numbers = m.group(1), []
            if letter in "Zz":
                yield letter, []
            continue
        if not letter or letter in "Zz":
            continue
        numbers.append(float(m.group(2)))
        if len(numbers) == _NEEDS[letter.upper()]:
            yield letter, numbers
            numbers = []
            letter = {"M": "L", "m": "l"}.get(letter, letter)


def _curve(p0, p1, p2, p3) -> Ring:
    long = math.dist(p0, p1) + math.dist(p1, p2) + math.dist(p2, p3)
    n = int(min(40, max(6, long ** 0.5 * 2)))
    t = np.linspace(0, 1, n + 1)[1:, None]
    pts = (1 - t) ** 3 * np.array(p0) + 3 * (1 - t) ** 2 * t * np.array(p1) + 3 * (1 - t) * t * t * np.array(p2) + t ** 3 * np.array(p3)
    return [tuple(p) for p in pts.tolist()]


def _arc(p0, rx: float, ry: float, turn: float, large: float, sweep: float, p1) -> Ring:
    """An arc from its two ends to its middle point (the sums stand in the SVG standard, F.6)."""
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-9 or ry < 1e-9 or math.dist(p0, p1) < 1e-9:
        return [p1]
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    dx, dy = (p0[0] - p1[0]) / 2, (p0[1] - p1[1]) / 2
    x, y = c * dx + s * dy, -s * dx + c * dy
    if (big := (x / rx) ** 2 + (y / ry) ** 2) > 1:
        rx, ry = rx * big ** 0.5, ry * big ** 0.5
    k = max(0.0, (rx * ry) ** 2 / max(1e-18, (rx * y) ** 2 + (ry * x) ** 2) - 1) ** 0.5 * (-1 if bool(large) == bool(sweep) else 1)
    mx, my = k * rx * y / ry, -k * ry * x / rx
    cx, cy = c * mx - s * my + (p0[0] + p1[0]) / 2, s * mx + c * my + (p0[1] + p1[1]) / 2
    a = math.atan2((y - my) / ry, (x - mx) / rx)
    way = math.atan2((-y - my) / ry, (-x - mx) / rx) - a
    if sweep and way < 0:
        way += 2 * math.pi
    if not sweep and way > 0:
        way -= 2 * math.pi
    n = max(3, int(abs(way) / (math.pi / 24)) + 1)
    out = []
    for i in range(1, n + 1):
        q = a + way * i / n
        out.append((cx + rx * math.cos(q) * c - ry * math.sin(q) * s, cy + rx * math.cos(q) * s + ry * math.sin(q) * c))
    return out


def path(d: str) -> list[tuple[Ring, bool]]:
    """The lines of a path as points: (points, whether the line is closed)."""
    out: list[tuple[Ring, bool]] = []
    now: Ring = []
    x = y = sx = sy = 0.0
    before, bx, by = "", 0.0, 0.0
    for letter, v in _commands(d[:2_000_000]):
        up, rel = letter.upper(), letter.islower()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if up == "M":
            if len(now) > 1:
                out.append((now, False))
            x, y = v[0] + ox, v[1] + oy
            sx, sy, now = x, y, [(x, y)]
        elif up == "Z":
            if len(now) > 1:
                out.append((now, True))
            x, y, now = sx, sy, [(sx, sy)]
        else:
            now = now or [(x, y)]
            if up == "L":
                x, y = v[0] + ox, v[1] + oy
                now.append((x, y))
            elif up == "H":
                x = v[0] + ox
                now.append((x, y))
            elif up == "V":
                y = v[0] + oy
                now.append((x, y))
            elif up in "CS":
                a = (v[0] + ox, v[1] + oy) if up == "C" else ((2 * x - bx, 2 * y - by) if before in ("C", "S") else (x, y))
                b = (v[-4] + ox, v[-3] + oy)
                end = (v[-2] + ox, v[-1] + oy)
                now += _curve((x, y), a, b, end)
                (bx, by), (x, y) = b, end
            elif up in "QT":
                q = (v[0] + ox, v[1] + oy) if up == "Q" else ((2 * x - bx, 2 * y - by) if before in ("Q", "T") else (x, y))
                end = (v[-2] + ox, v[-1] + oy)
                now += _curve((x, y), (x + 2 / 3 * (q[0] - x), y + 2 / 3 * (q[1] - y)), (end[0] + 2 / 3 * (q[0] - end[0]), end[1] + 2 / 3 * (q[1] - end[1])), end)
                (bx, by), (x, y) = q, end
            elif up == "A":
                end = (v[5] + ox, v[6] + oy)
                now += _arc((x, y), *v[:5], end)
                x, y = end
        before = up
    if len(now) > 1:
        out.append((now, False))
    return out


# ------------------------------------------------------------------ the file
_NAMES = {"black": "#000000", "white": "#FFFFFF", "red": "#FF0000", "green": "#008000", "blue": "#0000FF", "yellow": "#FFFF00", "orange": "#FFA500", "purple": "#800080", "pink": "#FFC0CB", "gray": "#808080", "grey": "#808080",
          "silver": "#C0C0C0", "gold": "#FFD700", "navy": "#000080", "teal": "#008080", "aqua": "#00FFFF", "cyan": "#00FFFF", "lime": "#00FF00", "maroon": "#800000", "olive": "#808000", "magenta": "#FF00FF", "fuchsia": "#FF00FF", "brown": "#A52A2A"}
_PASSED_ON = ("fill", "stroke", "stroke-width", "fill-rule", "fill-opacity", "stroke-opacity", "color", "visibility")


def _number(text: Any, whole: float = 0.0, other: float = 0.0) -> float:
    m = re.match(r"\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*(%|px|pt|mm|cm|in|em)?", str(text or ""))
    if not m:
        return other
    v = float(m.group(1)) * {"%": whole / 100, "pt": 4 / 3, "mm": 96 / 25.4, "cm": 96 / 2.54, "in": 96, "em": 16}.get(m.group(2) or "", 1)
    return v if math.isfinite(v) and abs(v) < 1e7 else other


def _transform(text: str) -> np.ndarray:
    m = np.eye(3)
    for name, raw in re.findall(r"(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)", text or ""):
        v = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", raw)]
        k = np.eye(3)
        if name == "matrix" and len(v) == 6:
            k[:2] = [[v[0], v[2], v[4]], [v[1], v[3], v[5]]]
        elif name == "translate" and v:
            k[0, 2], k[1, 2] = v[0], v[1] if len(v) > 1 else 0
        elif name == "scale" and v:
            k[0, 0], k[1, 1] = v[0], v[1] if len(v) > 1 else v[0]
        elif name == "rotate" and v:
            c, s = math.cos(math.radians(v[0])), math.sin(math.radians(v[0]))
            k[:2, :2] = [[c, -s], [s, c]]
            if len(v) == 3:
                a, b = np.eye(3), np.eye(3)
                a[:2, 2], b[:2, 2] = v[1:], [-v[1], -v[2]]
                k = a @ k @ b
        elif name in ("skewX", "skewY") and v:
            k[(0, 1) if name == "skewX" else (1, 0)] = math.tan(math.radians(v[0]))
        m = m @ k
    return m


def _tag(e: ElementTree.Element) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def _rules(text: str) -> dict[str, str]:
    return {k.strip().lower(): v.replace("!important", "").strip() for k, _, v in (p.partition(":") for p in text.split(";")) if v}


class _Reader:
    def __init__(self, root: ElementTree.Element, box: tuple[float, float, float, float]):
        self.box, self.out, self.left = box, [], set()
        self.ids = {i: e for e in root.iter() if (i := e.get("id"))}
        self.css: dict[str, dict[str, str]] = {}
        for e in root.iter():
            if _tag(e) == "style" and e.text:
                for names, body in re.findall(r"([^{}]+)\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", e.text, flags=re.DOTALL)):
                    for n in names.split(","):
                        self.css.setdefault(n.strip(), {}).update(_rules(body))

    def style(self, e: ElementTree.Element, above: dict[str, str]) -> dict[str, str]:
        out = {k: v for k, v in above.items() if k in _PASSED_ON}
        out |= {k: v for k in (*_PASSED_ON, "opacity", "display") if (v := e.get(k))}
        for n in (_tag(e), *(f".{c}" for c in (e.get("class") or "").split()), f"#{e.get('id')}"):
            out |= self.css.get(n, {})
        return out | _rules(e.get("style") or "")

    def colour(self, text: str, style: dict[str, str]) -> tuple[str, list[str] | None, float] | None:
        t = (text or "").strip()
        if t.lower() == "currentcolor":
            t = style.get("color") or "black"
        if not t or t.lower() in ("none", "transparent"):
            return None
        if m := re.match(r"url\(\s*['\"]?#([^)'\"]+)", t):
            return self.gradient(m.group(1))
        if m := re.fullmatch(r"#([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})", t):
            h = m.group(1)
            h = "".join(c * 2 for c in h) if len(h) < 6 else h
            return f"#{h[:6].upper()}", None, int(h[6:], 16) / 255 if len(h) == 8 else 1.0
        if m := re.match(r"rgba?\(([^)]*)\)", t):
            v = [_number(x, 255) for x in re.split(r"[,\s/]+", m.group(1).strip()) if x]
            if len(v) >= 3:
                a = _number(re.split(r"[,\s/]+", m.group(1).strip())[3], 1, 1) if len(v) > 3 else 1.0
                return "#" + "".join(f"{int(min(255, max(0, round(x)))):02X}" for x in v[:3]), None, min(1.0, max(0.0, a))
        return _NAMES.get(t.lower(), "#000000"), None, 1.0

    def gradient(self, name: str, deep: int = 0) -> tuple[str, list[str] | None, float] | None:
        e = self.ids.get(name)
        if e is None or deep > 5 or "Gradient" not in _tag(e):
            if e is not None:
                self.left.add("patterns")
            return ("#808080", None, 1.0) if e is not None else None
        stops = []
        for s in e:
            if _tag(s) == "stop":
                look = {**{k: v for k in ("stop-color", "stop-opacity") if (v := s.get(k))}, **self.css.get(f".{s.get('class')}", {}), **_rules(s.get("style") or "")}
                stops.append((self.colour(look.get("stop-color", "black"), {}) or ("#000000", None, 1.0))[0])
        if not stops:
            link = next((v for k, v in e.attrib.items() if k.endswith("href")), "")
            return self.gradient(link.lstrip("#"), deep + 1) if link.startswith("#") else ("#808080", None, 1.0)
        return stops[0], (stops if len(stops) <= 5 else stops[:: max(1, len(stops) // 4)][:5]) if len(set(stops)) > 1 else None, 1.0

    def lines(self, e: ElementTree.Element, tag: str) -> list[tuple[Ring, bool]]:
        _x, _y, W, H = self.box
        n = lambda k, whole=0.0: _number(e.get(k), whole)
        if tag == "path":
            return path(e.get("d") or "")
        if tag in ("polygon", "polyline"):
            v = [float(q) for q in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", e.get("points") or "")]
            return [(list(zip(v[::2], v[1::2], strict=False)), tag == "polygon")] if len(v) >= 4 else []
        if tag == "line":
            return [([(n("x1", W), n("y1", H)), (n("x2", W), n("y2", H))], False)]
        if tag in ("circle", "ellipse"):
            rx, ry = (n("r", min(W, H)),) * 2 if tag == "circle" else (n("rx", W), n("ry", H))
            cx, cy = n("cx", W), n("cy", H)
            return [([(cx + rx * math.cos(i * math.pi / 36), cy + ry * math.sin(i * math.pi / 36)) for i in range(72)], True)] if rx > 0 and ry > 0 else []
        x, y, w, h = n("x", W), n("y", H), n("width", W), n("height", H)
        if w <= 0 or h <= 0:
            return []
        rx, ry = n("rx", W) if e.get("rx") else n("ry", H), n("ry", H) if e.get("ry") else n("rx", W)
        rx, ry = min(rx, w / 2), min(ry, h / 2)
        if rx <= 0 or ry <= 0:
            return [([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)]
        return path(f"M{x + rx},{y}H{x + w - rx}A{rx},{ry} 0 0 1 {x + w},{y + ry}V{y + h - ry}A{rx},{ry} 0 0 1 {x + w - rx},{y + h}H{x + rx}A{rx},{ry} 0 0 1 {x},{y + h - ry}V{y + ry}A{rx},{ry} 0 0 1 {x + rx},{y}Z")

    def walk(self, e: ElementTree.Element, m: np.ndarray, above: dict[str, str], opacity: float, deep: int = 0) -> None:
        tag = _tag(e)
        if deep > 60 or len(self.out) >= MOST_SHAPES or tag in ("defs", "symbol", "clipPath", "mask", "marker", "pattern", "style", "title", "desc", "metadata", "linearGradient", "radialGradient", "filter", "script") and not (tag == "symbol" and above.get("_used")):
            return
        style = self.style(e, above)
        if style.get("display") == "none" or style.get("visibility") == "hidden":
            return
        opacity *= min(1.0, max(0.0, _number(style.get("opacity"), 1, 1)))
        m = m @ _transform(e.get("transform") or "")
        if tag in ("text", "image", "foreignObject"):
            self.left.add({"text": "words", "image": "photos"}.get(tag, "web pages"))
            return
        if e.get("filter") or "filter" in style:
            self.left.add("shadows and filters")
        if tag == "use":
            other = self.ids.get(next((v for k, v in e.attrib.items() if k.endswith("href")), "").lstrip("#"))
            if other is not None and other is not e:
                k = np.eye(3)
                k[:2, 2] = _number(e.get("x")), _number(e.get("y"))
                self.walk(other, m @ k, {**style, "_used": "1"}, opacity, deep + 6)
            return
        if tag in ("path", "rect", "circle", "ellipse", "polygon", "polyline", "line"):
            self.draw(self.lines(e, tag), m, style, opacity)
            return
        for child in e:
            self.walk(child, m, style, opacity, deep + 1)

    def draw(self, lines: list[tuple[Ring, bool]], m: np.ndarray, style: dict[str, str], opacity: float) -> None:
        placed = [((np.c_[np.array(p, np.float64), np.ones(len(p))] @ m.T)[:, :2], closed) for p, closed in lines if len(p) > 1]
        placed = [(p, c) for p, c in placed if np.isfinite(p).all() and np.abs(p).max() < 1e7]
        if not placed:
            return
        fill = self.colour(style.get("fill", "black"), style)
        if fill and (rings := self.area([p for p, _ in placed if len(p) > 2], style.get("fill-rule") == "evenodd")):
            self.add(rings, fill, opacity * _number(style.get("fill-opacity"), 1, 1))
        line = self.colour(style.get("stroke", "none"), style)
        wide = _number(style.get("stroke-width"), max(self.box[2:]), 1.0) * abs(np.linalg.det(m[:2, :2])) ** 0.5
        if line and wide > 0 and (rings := self.stroke(placed, wide)):
            self.add(rings, line, opacity * _number(style.get("stroke-opacity"), 1, 1))

    def add(self, rings: list[np.ndarray], paint: tuple[str, list[str] | None, float], opacity: float) -> None:
        opacity = min(1.0, max(0.0, opacity * paint[2]))
        if opacity > 0.004 and len(self.out) < MOST_SHAPES:
            self.out.append(Shape([[tuple(q) for q in _fewer(r)] for r in rings][:120], paint[0], paint[1], opacity))

    # -------------------------------------------------------------- lines to areas
    def _scale(self, pts: np.ndarray, rim: float) -> tuple[float, np.ndarray]:
        lo, hi = pts.min(0) - rim, pts.max(0) + rim
        return SIDE / max(1e-9, float((hi - lo).max())), lo

    def _outline(self, im: np.ndarray, k: float, lo: np.ndarray) -> list[np.ndarray]:
        found, _ = cv2.findContours((im > 127).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        out = [cv2.approxPolyDP(c, 0.7, True)[:, 0].astype(np.float64) / k + lo for c in found if cv2.contourArea(c) > 6]
        return [c for c in out if len(c) > 2]

    def area(self, rings: list[np.ndarray], holes: bool) -> list[np.ndarray]:
        """What a fill covers, so that a line inside another is a hole (the way the editor draws)."""
        if holes or len(rings) < 2:
            return rings
        k, lo = self._scale(np.concatenate(rings), 1e-6)
        turns, both = None, None
        for r in rings:
            one = np.zeros((SIDE + 2, SIDE + 2), np.uint8)
            cv2.fillPoly(one, [np.round((r - lo) * k * 16).astype(np.int32)], 1, shift=4)
            way = 1 if float(np.sum(r[:, 0] * np.roll(r[:, 1], -1) - np.roll(r[:, 0], -1) * r[:, 1])) >= 0 else -1
            turns = one.astype(np.int16) * way if turns is None else turns + one.astype(np.int16) * way
            both = one if both is None else both ^ one
        want = turns != 0
        if float((want != (both > 0)).mean()) < 2e-5:
            return rings
        return self._outline(want.astype(np.uint8) * 255, k, lo)

    def stroke(self, lines: list[tuple[np.ndarray, bool]], wide: float) -> list[np.ndarray]:
        k, lo = self._scale(np.concatenate([p for p, _ in lines]), wide)
        im = np.zeros((SIDE + 2, SIDE + 2), np.uint8)
        for p, closed in lines:
            cv2.polylines(im, [np.round((p - lo) * k * 16).astype(np.int32)], closed, 255, max(1, round(wide * k)), cv2.LINE_8, 4)
        return self._outline(im, k, lo)


def _fewer(ring: np.ndarray) -> list[list[float]]:
    ring = np.asarray(ring, np.float64)
    if len(ring) > MOST_POINTS:
        size = float((ring.max(0) - ring.min(0)).max())
        for share in (4000, 2000, 1000, 500):
            less = cv2.approxPolyDP(ring.astype(np.float32)[:, None], size / share, True)[:, 0]
            if len(less) <= MOST_POINTS:
                return less.tolist()
        return ring[:: len(ring) // MOST_POINTS + 1].tolist()
    return ring.tolist()


def read(data: bytes) -> Drawing:
    if len(data) > MOST_BYTES:
        raise BadFile("This drawing is larger than 8 MB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BadFile("This SVG file can't be read. Save it as plain SVG (UTF-8).") from exc
    if re.search(r"<!ENTITY", text, re.IGNORECASE):  # a file that builds itself up while it is read could fill the memory
        text = re.sub(r"<!DOCTYPE[^\[>]*(\[.*?\]\s*)?>", "", text, count=1, flags=re.DOTALL | re.IGNORECASE)
        if re.search(r"<!ENTITY", text, re.IGNORECASE) or re.search(r"&(?!amp;|lt;|gt;|quot;|apos;|#)", text):
            raise BadFile("This SVG file uses something that isn't allowed here. Save it as plain SVG.")
    try:
        root = ElementTree.fromstring(re.sub(r"^\s*<\?xml[^>]*\?>", "", text))
    except (ElementTree.ParseError, ValueError, RecursionError) as exc:
        raise BadFile("This isn't an SVG drawing.") from exc
    if _tag(root) != "svg":
        raise BadFile("This isn't an SVG drawing.")
    v = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", root.get("viewBox") or "")]
    box = (v[0], v[1], v[2], v[3]) if len(v) == 4 and v[2] > 0 and v[3] > 0 else (0.0, 0.0, _number(root.get("width"), 0, 300) or 300, _number(root.get("height"), 0, 150) or 150)
    reader = _Reader(root, box)
    base = np.eye(3)
    base[:2, 2] = -box[0], -box[1]
    try:
        reader.walk(root, base, {}, 1.0)
    except RecursionError as exc:
        raise BadFile("This SVG file is too deeply nested.") from exc
    if not reader.out:
        raise BadFile("There is nothing in this drawing that can be shown" + (f" (it only has {' and '.join(sorted(reader.left))})." if reader.left else "."))
    if len(reader.out) >= MOST_SHAPES:
        reader.left.add("everything after the first 400 shapes")
    return Drawing(box[2], box[3], reader.out, sorted(reader.left))


def items(d: Drawing, w: int, h: int, *, share: float = 0.7) -> list[dict[str, Any]]:
    """The shapes as items in the middle of a picture of ``w`` x ``h``, together ``share`` of it large."""
    from . import document

    pts = np.array([p for s in d.shapes for r in s.rings for p in r])
    lo, hi = pts.min(0), pts.max(0)
    size = np.maximum(hi - lo, 1e-6)
    k = min(w * share / size[0], h * share / size[1])
    group, out = document.new_id(), []
    for s in d.shapes:
        mine = np.array([p for r in s.rings for p in r])
        a, b = mine.min(0), mine.max(0)
        wide = np.maximum(b - a, 1e-6)
        middle = ((a + b) / 2 - (lo + hi) / 2) * k
        out.append({"id": document.new_id(), "type": "shape", "shape": "free", "group": group, "name": "Drawing", "x": round(0.5 + float(middle[0]) / w, 6), "y": round(0.5 + float(middle[1]) / h, 6),
                    "w": round(max(0.002, float(wide[0]) * k / w), 6), "h": round(max(0.002, float(wide[1]) * k / h), 6),
                    "rings": [[[round(float((x - a[0]) / wide[0]), 5), round(float((y - a[1]) / wide[1]), 5)] for x, y in r] for r in s.rings],
                    "fill": {"colour": s.colour, **({"gradient": s.gradient, "angle": 90} if s.gradient else {})}, "opacity": round(s.opacity, 3), "filled": True})
    return out
