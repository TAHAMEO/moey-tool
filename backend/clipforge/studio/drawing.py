"""Words, shapes, brush strokes, masks, retouching and blending (0.10.0). Everything is made at the size it is shown in, so it stays sharp."""

from __future__ import annotations

import functools
import json
import math
from typing import Any

import cv2
import numpy as np

from ..media import picture_text
from ..media.speech import font_for
from ..vendor.autoclip import captions as vcaptions
from .colour import soften


def rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _alpha(colour: str) -> float:
    return int(colour[7:9], 16) / 255 if len(colour) == 9 else 1.0


def paint(fill: dict[str, Any], w: int, h: int) -> np.ndarray:
    """A colour or a gradient as a picture (RGB, float)."""
    stops = fill.get("gradient")
    if not stops:
        return np.full((h, w, 3), rgb(fill["colour"]), np.float32)
    a = math.radians(fill.get("angle", 90))
    y, x = np.mgrid[-0.5:0.5:h * 1j, -0.5:0.5:w * 1j].astype(np.float32)
    reach = abs(math.cos(a)) + abs(math.sin(a))
    t = np.clip((x * math.cos(a) + y * math.sin(a)) / max(reach, 1e-3) + 0.5, 0, 1)
    at = np.linspace(0, 1, len(stops))
    cols = np.array([rgb(c) for c in stops], np.float32)
    return np.stack([np.interp(t, at, cols[:, i]) for i in range(3)], 2).astype(np.float32)


# ------------------------------------------------------------------ words
def font_file(key: str, text: str) -> str:
    """The file of a font; letters it doesn't have (Hindi, Urdu…) come from one that does."""
    fonts = vcaptions.FONTS if key in vcaptions.FONTS else vcaptions.load_own_fonts()
    file = (fonts.get(key) or vcaptions.FONTS["anton"])[1]
    other = font_for(text, file)
    return other[1] if other else file


class Word:
    __slots__ = ("base", "ink", "line", "marked", "x", "y")

    def __init__(self, ink: np.ndarray, base: int, marked: bool):
        self.ink, self.base, self.marked = ink, base, marked
        self.x = self.y = self.line = 0


@functools.lru_cache(maxsize=512)
def _ink(text: str, file: str, size: int, track: float) -> tuple[np.ndarray, int]:
    return picture_text.ink(text, file, size, track)


def layout(it: dict[str, Any], size: int, most: int) -> tuple[list[Word], int, int, list[tuple[int, int, int, int]]]:
    """Every word with its place; the width and height of the block; the box of every line."""
    from ..media.speech import script_of

    text = it["text"].upper() if it.get("caps") else it["text"]
    file = font_file(it["font"], text)
    track = it.get("spacing", 0.0)
    space = max(1, round(size * (0.24 + track)))
    rows: list[list[Word]] = []
    for part in text.split("\n"):
        row: list[Word] = []
        wide, marked = 0, False
        for raw in part.split():
            on = marked or raw.startswith("*")
            if raw.count("*") % 2:
                marked = not marked
            clean = raw.replace("*", "")
            if not clean:
                continue
            ink, base = _ink(clean, file, size, track)
            if row and wide + space + ink.shape[1] > most:
                rows.append(row)
                row, wide = [], 0
            row.append(Word(ink, base, on))
            wide += (space if len(row) > 1 else 0) + ink.shape[1]
        rows.append(row)
    right_to_left = script_of(text) == "arabic"
    up, down = (picture_text._measure("Hg" if script_of(text) == "latin" and not it.get("caps") else "H" if script_of(text) == "latin" else text[:40] or "H", file, 0.0)[1:3])
    up, down = max(1, round(up * size)), max(0, round(down * size))
    step = max(1, round(size * it.get("line", 1.05)))
    widths = [sum(w.ink.shape[1] for w in r) + space * max(0, len(r) - 1) for r in rows]
    W, words, boxes = max(widths, default=1), [], []
    for n, (row, wide) in enumerate(zip(rows, widths, strict=True)):
        x = {"left": 0, "center": (W - wide) // 2, "right": W - wide}[it["align"]]
        boxes.append((x, n * step, wide, up + down))
        for w in reversed(row) if right_to_left else row:
            w.x, w.y, w.line = x, n * step + up - w.base, n
            x += w.ink.shape[1] + space
        words += row  # in the order they are read
    return words, max(1, W), max(1, (len(rows) - 1) * step + up + down), boxes


_LOWER = ("type", "rise", "grow", "each", "now", "beat")


def text_picture(it: dict[str, Any], W: int, H: int, zoom: float, state: dict[str, float] | None = None) -> np.ndarray:
    """The words as RGBA (straight alpha). ``zoom``: how large they are shown, so large words aren't blown-up small ones.
    ``state``: a word-by-word animation at a moment."""
    key = json.dumps({k: it.get(k) for k in ("text", "font", "size", "fill", "accent", "align", "width", "line", "spacing", "caps", "underline", "italic", "curve", "stroke", "glow", "depth", "box")}, sort_keys=True)
    return _text_picture(key, W, H, round(zoom, 3), json.dumps({k: round(v, 3) for k, v in (state or {}).items() if k in _LOWER} | ({"lit": it["lit"]} if "now" in (state or {}) else {})))


def room(it: dict[str, Any], size: float, lit: str = "") -> int:
    """The free edge around the letters in their picture: for outlines, glow and boxes."""
    glow, depth, box = ((it.get(k) or {}) for k in ("glow", "depth", "box"))
    return math.ceil(max(size * 0.22 if lit in ("box", "pop") else 0, (it.get("stroke") or {}).get("width", 0) * size * 1.2, glow.get("amount", 0) / 100 * size * 0.9, depth.get("amount", 0) / 100 * size * 0.28 * 1.1,
                         box["pad"] * size * 1.05 if box else 0) + size * 0.12) + 2


@functools.lru_cache(maxsize=48)
def _text_picture(key: str, W: int, H: int, zoom: float, state_key: str) -> np.ndarray:
    it, state = json.loads(key), json.loads(state_key)
    now, beat, lit = state.pop("now", None), state.pop("beat", 1.0), state.pop("lit", "")
    size = max(4, min(1400, round(it["size"] * H * zoom)))
    words, bw, bh, boxes = layout(it, size, max(8, round(it["width"] * W * zoom)))
    stroke = (it.get("stroke") or {}).get("width", 0) * size
    glow = (it.get("glow") or {}).get("amount", 0) / 100
    depth = (it.get("depth") or {}).get("amount", 0) / 100 * size * 0.28
    box = it.get("box")
    pad = room(it, size, lit)
    w, h = bw + 2 * pad, bh + 2 * pad
    plain, marked = np.zeros((h, w), np.uint8), np.zeros((h, w), np.uint8)
    letters_all = max(1, sum(max(1, x.ink.shape[1]) for x in words))
    done, spot = 0, None
    for n, x in enumerate(words):
        ink, px, py, k = x.ink, x.x + pad, x.y + pad, 1.0
        if now is not None:  # the word that is being said
            if lit == "one" and n > now:
                continue
            on = n <= now if lit == "fill" else n == now
            x.marked = on and lit in ("colour", "fill", "pop") or x.marked and lit in ("one", "box", "underline")
            if on and lit in ("box", "underline"):
                spot = (px, pad + boxes[x.line][1], ink.shape[1], boxes[x.line][3])
            if on and lit == "pop":
                from .document import ease

                s = 1 + 0.16 * ease(beat, "overshoot")
                big = cv2.resize(ink, (max(1, round(ink.shape[1] * s)), max(1, round(ink.shape[0] * s))), interpolation=cv2.INTER_LINEAR)
                px, py, ink = px + (ink.shape[1] - big.shape[1]) // 2, py + (ink.shape[0] - big.shape[0]) // 2, big
        if "type" in state:
            left = state["type"] * letters_all - done
            done += ink.shape[1]
            if left <= 0:
                break
            if left < ink.shape[1]:
                ink = ink.copy()
                ink[:, int(left):] = 0
        elif state:
            how, p = next(iter(state.items()))
            u = max(0.0, min(1.0, (p * (len(words) + 2) - n) / 3))
            if u <= 0:
                continue
            if how == "grow":
                from .document import ease

                s = max(0.05, ease(u, "overshoot"))
                small = cv2.resize(ink, (max(1, round(ink.shape[1] * s)), max(1, round(ink.shape[0] * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
                px, py, ink = px + (ink.shape[1] - small.shape[1]) // 2, py + (ink.shape[0] - small.shape[0]) // 2, small
            elif how == "rise":
                py += round((1 - u) ** 2 * size * 0.6)
            k = min(1.0, u * 1.6)
        target = marked if x.marked else plain
        y0, x0, y1, x1 = max(0, py), max(0, px), min(h, py + ink.shape[0]), min(w, px + ink.shape[1])
        if y1 > y0 and x1 > x0:
            part = ink[y0 - py:y1 - py, x0 - px:x1 - px]
            target[y0:y1, x0:x1] = np.maximum(target[y0:y1, x0:x1], part if k >= 1 else (part * k).astype(np.uint8))
    if it.get("underline"):
        for bx, by, wide, high in boxes:
            cv2.rectangle(plain, (pad + bx, pad + by + high), (pad + bx + wide, pad + by + high + max(2, size // 14)), 255, -1)
    both = np.maximum(plain, marked)
    out_rgb, out_a = np.zeros((h, w, 3), np.float32), np.zeros((h, w), np.float32)

    def lay(colour, a: np.ndarray) -> None:
        nonlocal out_rgb, out_a
        a = np.clip(a, 0, 1).astype(np.float32)
        new = a + out_a * (1 - a)
        out_rgb = np.where(new[..., None] > 1e-4, (np.asarray(colour, np.float32) * a[..., None] + out_rgb * (out_a * (1 - a))[..., None]) / np.maximum(new, 1e-4)[..., None], out_rgb)
        out_a = new

    if box and words:
        m = np.zeros((h, w), np.uint8)
        p, r = box["pad"] * size, box["radius"]
        spans = boxes if box["each_line"] else [(min(b[0] for b in boxes), 0, bw if len(boxes) > 1 else boxes[0][2], bh)]
        for bx, by, wide, high in spans:
            if wide:
                _round_rect(m, pad + bx - p, pad + by - p * 0.62, wide + 2 * p, high + 1.24 * p, r, box.get("slant", 0))
        lay(paint(box["fill"], w, h), m / 255 * box["opacity"] * _alpha(box["fill"]["colour"]))
    if glow:
        g = both.astype(np.float32) / 255
        halo = cv2.GaussianBlur(g, (0, 0), max(0.6, size * 0.05)) * 0.9 + soften(g, size * 0.22 * (0.4 + glow)) * 1.5
        lay(rgb(it["glow"]["colour"]), np.clip(halo * (0.35 + 0.9 * glow), 0, 1))
    if spot:
        m = np.zeros((h, w), np.uint8)
        bx, by, wide, high = spot
        if lit == "box":
            grow = (1 + 0.5 * (1 - beat)) * size * 0.13
            _round_rect(m, bx - grow, by - grow * 0.8, wide + 2 * grow, high + 1.6 * grow, 0.35)
        else:
            _round_rect(m, bx, by + high + size * 0.08, max(2, wide * beat), max(3, size * 0.09), 1.0)
        lay(rgb(it["accent"]), m / 255)
    outer = both.astype(np.float32) / 255
    if stroke >= 0.5:
        outer = _grow(both, stroke)
    if depth >= 1:
        a = math.radians(it["depth"]["angle"])
        solid = outer.copy()
        for i in range(1, math.ceil(depth) + 1):
            solid = np.maximum(solid, cv2.warpAffine(outer, np.float32([[1, 0, math.cos(a) * i], [0, 1, math.sin(a) * i]]), (w, h)))
        lay(rgb(it["depth"]["colour"]), solid)
    if stroke >= 0.5:
        lay(rgb(it["stroke"]["colour"]), outer)
    fill = paint(it["fill"], bw, bh)
    full = cv2.copyMakeBorder(fill, pad, pad, pad, pad, cv2.BORDER_REPLICATE)
    lay(full, plain / 255 * _alpha(it["fill"]["colour"]))
    if marked.any():
        lay(rgb(it["accent"]), marked / 255)
    out = np.dstack([np.clip(out_rgb, 0, 255), out_a * 255]).astype(np.uint8)
    if it.get("italic"):
        m = np.float32([[1, -0.2, 0.2 * h * 0.5], [0, 1, 0]])
        side = math.ceil(0.1 * h)
        m[0, 2] += side
        out = cv2.warpAffine(out, m, (w + 2 * side, h), flags=cv2.INTER_LINEAR)
    if it.get("curve"):
        out = _bend(out, it["curve"])
    return out


def _grow(mask: np.ndarray, r: float) -> np.ndarray:
    """The letters made fatter by ``r`` pixels with a smooth edge (a distance map, not a square brush)."""
    away = cv2.distanceTransform((mask < 128).astype(np.uint8), cv2.DIST_L2, 5)
    return np.maximum(np.clip(r + 0.5 - away, 0, 1), mask.astype(np.float32) / 255)


def _bend(im: np.ndarray, degrees: float) -> np.ndarray:
    """The block along an arc: + like a rainbow, - like a smile."""
    h, w = im.shape[:2]
    turn = math.radians(min(355.0, abs(degrees)))
    r = w / turn
    up = degrees > 0
    outer, inner = r + h / 2, max(1.0, r - h / 2)
    half = min(turn / 2, math.pi)
    W = math.ceil(2 * outer * (math.sin(half) if half < math.pi / 2 else 1)) + 4
    H = math.ceil(outer - inner * math.cos(half) if half < math.pi / 2 else outer - outer * math.cos(half)) + 4
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    x -= W / 2
    y = (outer + 2 - y) if up else (outer + 2 - (H - 1 - y))
    rad, ang = np.hypot(x, y), np.arctan2(x, y)
    u = ang / turn * w + w / 2
    v = (outer - rad) if up else (h - (outer - rad))
    return cv2.remap(im, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))


# ------------------------------------------------------------------ shapes
def _round_rect(m: np.ndarray, x: float, y: float, w: float, h: float, radius: float, slant: float = 0.0) -> None:
    r = max(0.0, min(1.0, radius)) * min(w, h) / 2
    pts = []
    for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
        n = 1 if r < 0.5 else 14
        pts += [(cx + r * math.cos(math.radians(a0 + 90 * i / n)), cy + r * math.sin(math.radians(a0 + 90 * i / n))) for i in range(n + 1)]
    if slant:
        k = math.tan(math.radians(slant))
        pts = [(px - (py - y - h / 2) * k, py) for px, py in pts]
    _fill(m, pts)


def _fill(m: np.ndarray, pts) -> None:
    cv2.fillPoly(m, [np.round(np.array(pts, np.float64) * 16).astype(np.int32)], 255, cv2.LINE_AA, shift=4)


def _star(n: int, inner: float, turn: float = -90.0) -> list[tuple[float, float]]:
    return [((0.5 + 0.5 * (1 if i % 2 == 0 else inner) * math.cos(math.radians(turn + 180 * i / n))), 0.5 + 0.5 * (1 if i % 2 == 0 else inner) * math.sin(math.radians(turn + 180 * i / n))) for i in range(2 * n)]


def _heart() -> list[tuple[float, float]]:
    out = []
    for i in range(72):
        a = 2 * math.pi * i / 72
        out.append((0.5 + 16 * math.sin(a) ** 3 / 34, 0.46 - (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)) / 31))
    return out


_OUTLINES = {"triangle": [(0.5, 0), (1, 1), (0, 1)], "star": _star(5, 0.42), "heart": _heart(), "burst": _star(14, 0.76), "hexagon": [(0.5 + 0.5 * math.cos(math.radians(60 * i)), 0.5 + 0.5 * math.sin(math.radians(60 * i))) for i in range(6)],
             "check": [(0.0, 0.55), (0.14, 0.41), (0.36, 0.63), (0.86, 0.12), (1.0, 0.26), (0.36, 0.91)],
             "cross": [(0.14, 0), (0.5, 0.36), (0.86, 0), (1, 0.14), (0.64, 0.5), (1, 0.86), (0.86, 1), (0.5, 0.64), (0.14, 1), (0, 0.86), (0.36, 0.5), (0, 0.14)]}


def smooth(ring: list[list[float]], closed: bool = True, steps: int = 10) -> list[list[float]]:
    """A round line through all points (Catmull-Rom, centripetal enough for what a hand clicks)."""
    if len(ring) < 3:
        return ring
    p = np.array(ring, np.float64)
    before, after = (np.roll(p, 1, 0), np.roll(p, -1, 0)) if closed else (np.r_[p[:1], p[:-1]], np.r_[p[1:], p[-1:]])
    out = []
    for i in range(len(p) if closed else len(p) - 1):
        j = (i + 1) % len(p)
        long = np.linalg.norm(p[j] - p[i])
        t0, t1 = (after[i] - before[i]) / 2, (after[j] - before[j]) / 2
        t0, t1 = (t * min(1.0, 1.2 * long / max(1e-9, np.linalg.norm(t))) for t in (t0, t1))  # no loops where points stand close together
        for s in np.arange(steps) / steps:
            out.append(((2 * s**3 - 3 * s**2 + 1) * p[i] + (s**3 - 2 * s**2 + s) * t0 + (-2 * s**3 + 3 * s**2) * p[j] + (s**3 - s**2) * t1).tolist())
    return out if closed else [*out, p[-1].tolist()]


def shape_picture(it: dict[str, Any], w: int, h: int) -> np.ndarray:
    """A shape as RGBA, ``w`` x ``h`` pixels plus a small rim for its smooth edge."""
    kind, thick = it["shape"], max(1.0, it["thick"] * min(w, h) if it["shape"] not in ("line", "arrow", "underline") else it["thick"] * h)
    if it.get("open"):
        thick = max(1.0, it["thick"] * max(w, h) / 2)
    pad = 3 + (math.ceil(thick / 2) if it.get("open") else 0)
    if kind == "free":
        lines = [np.array(smooth(r, not it.get("open")) if it.get("smooth") else r, np.float64) for r in it["rings"]]
        if it.get("smooth"):  # a round line swings out over its points
            over = max(float(max(-q[:, 0].min(), q[:, 0].max() - 1)) * w for q in lines), max(float(max(-q[:, 1].min(), q[:, 1].max() - 1)) * h for q in lines)
            pad += math.ceil(min(max(0.0, *over), max(w, h)))
    m = np.zeros((h + 2 * pad, w + 2 * pad), np.uint8)
    if kind in ("rect", "frame"):
        _round_rect(m, pad, pad, w, h, it["radius"])
    elif kind in ("ellipse", "ring"):
        cv2.ellipse(m, (int((pad + w / 2) * 16), int((pad + h / 2) * 16)), (int(w * 8), int(h * 8)), 0, 0, 360, 255, -1, cv2.LINE_AA, 4)
    elif kind == "line":
        _round_rect(m, pad, pad + h / 2 - max(1, h / 2), w, max(2, h), 1.0)
    elif kind == "arrow":
        head = min(w * 0.5, h * 0.95)
        _fill(m, [(pad + x, pad + y) for x, y in ((0, h * 0.34), (w - head, h * 0.34), (w - head, 0), (w, h / 2), (w - head, h), (w - head, h * 0.66), (0, h * 0.66))])
    elif kind == "underline":  # a brush stroke by hand
        xs = np.linspace(0, 1, 40)
        top = 0.35 - 0.25 * np.sin(xs * math.pi * 0.9) + 0.05 * np.sin(xs * 19)
        low = top + 0.42 * np.sin(np.clip(xs * 1.04, 0, 1) * math.pi) ** 0.45 * (1 - 0.35 * xs)
        _fill(m, [(pad + x * w, pad + y * h) for x, y in zip(xs, top, strict=True)] + [(pad + x * w, pad + y * h) for x, y in zip(xs[::-1], low[::-1], strict=True)])
    elif kind == "bubble":
        _round_rect(m, pad, pad, w, h * 0.8, max(0.2, it["radius"]))
        _fill(m, [(pad + w * 0.18, pad + h * 0.74), (pad + w * 0.42, pad + h * 0.74), (pad + w * 0.14, pad + h)])
    elif kind == "bracket":
        _round_rect(m, pad, pad, w, h, 0)
        t = round(max(1.0, thick))
        m[pad + t:pad + h - t, pad + t:pad + w - t] = 0
        m[:, pad + round(w * 0.22):pad + w - round(w * 0.22)] = 0
    elif kind == "free":
        lines = [q * (w, h) + pad for q in lines]
        if it.get("open"):
            cv2.polylines(m, [np.round(lines[0] * 16).astype(np.int32)], False, 255, max(1, round(thick)), cv2.LINE_AA, 4)
        else:
            cv2.fillPoly(m, [np.round(q * 16).astype(np.int32) for q in lines], 255, cv2.LINE_AA, shift=4)
    else:
        _fill(m, [(pad + x * w, pad + y * h) for x, y in _OUTLINES[kind]])
    if kind in ("frame", "ring") or (not it["filled"] and not it.get("open") and kind not in ("line", "arrow", "underline", "bracket", "check", "cross")):
        inside = cv2.distanceTransform((np.pad(m, 1) > 127).astype(np.uint8), cv2.DIST_L2, 5)[1:-1, 1:-1]
        m = (m * np.clip(thick + 0.5 - inside, 0, 1)).astype(np.uint8)
    body = paint(it["fill"], w, h)
    return np.dstack([cv2.copyMakeBorder(body, pad, pad, pad, pad, cv2.BORDER_REPLICATE), m.astype(np.float32) * _alpha(it["fill"]["colour"])]).astype(np.uint8)


# ------------------------------------------------------------------ brushes
def brush(strokes: list[dict[str, Any]], w: int, h: int, *, colour: bool = False) -> np.ndarray:
    """Strokes as a mask (0-1), or as RGBA when they have colours. Points are shares of the area, sizes of its short side."""
    side = min(w, h)
    mask, cols = np.zeros((h, w), np.float32), np.zeros((h, w, 3), np.float32) if colour else None
    for s in strokes:
        r = max(0.6, s["size"] * side / 2)
        line = np.zeros((h, w), np.uint8)
        pts = np.round(np.array([(x * w, y * h) for x, y in s["points"]], np.float64) * 16).astype(np.int32)
        if len(pts) == 1:
            cv2.circle(line, tuple(int(v) for v in pts[0]), int(r * 16), 255, -1, cv2.LINE_AA, 4)
        else:
            cv2.polylines(line, [pts], False, 255, max(1, round(2 * r)), cv2.LINE_AA, 4)
        a = line.astype(np.float32) / 255
        if s.get("soft", 0) > 0.02:
            a = cv2.GaussianBlur(a, (0, 0), max(0.4, r * 0.55 * s["soft"]))
        a *= s.get("opacity", 1)
        if s.get("erase"):
            mask *= 1 - a
        elif cols is not None:
            new = a + mask * (1 - a)
            cols = np.where(new[..., None] > 1e-4, (np.array(rgb(s["colour"]), np.float32) * a[..., None] + cols * (mask * (1 - a))[..., None]) / np.maximum(new, 1e-4)[..., None], cols)
            mask = new
        else:
            mask = np.maximum(mask, a)
    return mask if cols is None else np.dstack([cols, mask * 255]).astype(np.uint8)


def selected(rings: list[list[list[float]]], w: int, h: int) -> np.ndarray:
    """A selection as a mask (0-1): inside its outlines; an outline inside another is a hole."""
    m = np.zeros((h, w), np.uint8)
    cv2.fillPoly(m, [np.round((np.array(r, np.float64) * (w, h) - 0.5) * 16).astype(np.int32) for r in rings if len(r) >= 3], 255, cv2.LINE_AA, shift=4)
    return m.astype(np.float32) / 255


def mask_of(m: dict[str, Any], w: int, h: int, *, person: np.ndarray | None = None) -> np.ndarray:
    """A mask over an area of ``w`` x ``h`` pixels (float 0-1). ``person``: where people are, for the masks that ask for it."""
    kind, side = m["shape"], min(w, h)
    if kind == "brush":
        a = brush(m.get("strokes") or [], w, h)
    elif kind == "area":
        a = selected(m.get("rings") or [], w, h)
        if m["feather"] > 0.0005:
            a = cv2.GaussianBlur(a, (0, 0), max(0.4, m["feather"] * side * 0.25))
    elif kind in ("person", "background"):
        a = np.ones((h, w), np.float32) if person is None else cv2.resize(person, (w, h), interpolation=cv2.INTER_LINEAR)
        if kind == "background" and person is not None:
            a = 1 - a
        if m["feather"] > 0.021:
            a = cv2.GaussianBlur(a, (0, 0), max(0.5, m["feather"] * side * 0.25))
    else:
        cx, cy, ang = m["x"] * w, m["y"] * h, math.radians(m["rotate"])
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        dx, dy = x + 0.5 - cx, y + 0.5 - cy
        u, v = dx * math.cos(ang) + dy * math.sin(ang), -dx * math.sin(ang) + dy * math.cos(ang)
        hw, hh, soft = m["w"] * w / 2, m["h"] * h / 2, max(0.75, m["feather"] * side)
        if kind == "line":
            a = np.clip(v / soft + 0.5, 0, 1)
        elif kind == "gradient":
            a = np.clip(v / max(1.0, 2 * hh) + 0.5, 0, 1)
        elif kind == "mirror":
            a = np.clip((hh - np.abs(v)) / soft + 0.5, 0, 1)
        elif kind == "ellipse":
            r = np.sqrt((u / hw) ** 2 + (v / hh) ** 2)
            a = np.clip((1 - r) * min(hw, hh) / soft + 0.5, 0, 1)
        elif kind == "rect":
            r = m.get("radius", 0) * min(hw, hh)
            qx, qy = np.abs(u) - hw + r, np.abs(v) - hh + r
            d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
            a = np.clip(0.5 - d / soft, 0, 1)
        else:
            area = np.zeros((h, w), np.uint8)
            c, s = math.cos(ang), math.sin(ang)
            _fill(area, [(cx + (px - 0.5) * 2 * hw * c - (py - 0.5) * 2 * hh * s, cy + (px - 0.5) * 2 * hw * s + (py - 0.5) * 2 * hh * c) for px, py in _OUTLINES[kind]])
            a = area.astype(np.float32) / 255
            if soft > 1:
                a = cv2.GaussianBlur(a, (0, 0), soft / 2)
    return 1 - a if m.get("invert") else a


# ------------------------------------------------------------------ green screen
def chroma(im: np.ndarray, key: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """(the picture without the colour's shine on hair and skin, the mask). In YCrCb, where light and shadow on the cloth don't matter."""
    c = np.array([[rgb(key["colour"])]], np.uint8)
    kc = cv2.cvtColor(c, cv2.COLOR_RGB2YCrCb)[0, 0, 1:].astype(np.float32)
    y = cv2.cvtColor(im, cv2.COLOR_RGB2YCrCb)[..., 1:].astype(np.float32)
    d = np.linalg.norm(y - kc, axis=2)
    lo = 8 + key["similar"] * 0.85
    a = np.clip((d - lo) / (2 + key["smooth"] * 0.8), 0, 1)
    a = cv2.GaussianBlur(a, (3, 3), 0)
    out = im
    if key["spill"]:
        f = im.astype(np.float32)
        main = int(np.argmax(c[0, 0]))
        others = [i for i in range(3) if i != main]
        most = np.maximum(f[..., others[0]], f[..., others[1]])
        f[..., main] = np.where(f[..., main] > most, most + (f[..., main] - most) * (1 - key["spill"] / 100), f[..., main])
        out = f.astype(np.uint8)
    return out, a


# ------------------------------------------------------------------ retouching a photo
def retouch(im: np.ndarray, marks: list[dict[str, Any]]) -> np.ndarray:
    h, w = im.shape[:2]
    out = im.copy()
    for m in marks:
        area = brush([{**m, "opacity": 1}], w, h)
        ys, xs = np.nonzero(area > 0.004)
        if not len(xs):
            continue
        r = max(4, round(m["size"] * min(w, h)))
        y0, y1, x0, x1 = max(0, ys.min() - r), min(h, ys.max() + r + 1), max(0, xs.min() - r), min(w, xs.max() + r + 1)
        part, a, k = out[y0:y1, x0:x1], area[y0:y1, x0:x1, None], m["amount"] / 100
        if m["kind"] == "heal":
            new = heal(part, (area[y0:y1, x0:x1] > 0.12).astype(np.uint8) * 255)
            k = 1.0
        elif m["kind"] == "clone":  # the same picture, moved: what stands at ``from`` away from the brush
            dx, dy = round(m["from"][0] * w), round(m["from"][1] * h)
            new = out[np.clip(np.arange(y0, y1) + dy, 0, h - 1)[:, None], np.clip(np.arange(x0, x1) + dx, 0, w - 1)[None]].copy()
            k = 1.0 if k > 0.98 else k
        elif m["kind"] == "redeye":
            f = part.astype(np.float32)
            dark = np.minimum(f[..., 1], f[..., 2])[..., None]
            red = np.clip((f[..., :1] - dark - 25) / 40, 0, 1)
            new = f * (1 - red) + (dark * 0.75 + 0.06 * f[..., :1]) * red
        elif m["kind"] == "smooth":
            soft = cv2.bilateralFilter(part, 0, 18 + 30 * k, max(1.0, min(h, w) / 260))
            new = np.clip(soft.astype(np.float32) + 0.35 * (part.astype(np.float32) - cv2.GaussianBlur(part, (0, 0), 1.2).astype(np.float32)), 0, 255)  # pores stay
        elif m["kind"] in ("lighten", "darken"):
            f = part.astype(np.float32) / 255
            new = np.power(f, 0.55 if m["kind"] == "lighten" else 1.7) * 255
        elif m["kind"] in ("saturate", "desaturate"):
            g = cv2.cvtColor(part, cv2.COLOR_RGB2GRAY).astype(np.float32)[..., None]
            new = np.clip(g + (part.astype(np.float32) - g) * (1.8 if m["kind"] == "saturate" else 0.0), 0, 255)
        elif m["kind"] == "sharpen":
            new = cv2.addWeighted(part, 2.4, cv2.GaussianBlur(part, (0, 0), max(0.8, min(h, w) / 900)), -1.4, 0)
        elif m["kind"] == "blur":
            new, k = cv2.GaussianBlur(part, (0, 0), max(0.6, k * min(h, w) / 45)), 1.0
        else:
            n = max(4, round((0.4 + k) * min(h, w) / 45))
            ph, pw = part.shape[:2]
            new, k = cv2.resize(cv2.resize(part, (max(1, pw // n), max(1, ph // n)), interpolation=cv2.INTER_AREA), (pw, ph), interpolation=cv2.INTER_NEAREST), 1.0
        out[y0:y1, x0:x1] = np.clip(part * (1 - a * k) + np.asarray(new, np.float32) * a * k, 0, 255).astype(np.uint8)
    return out


def heal(part: np.ndarray, hole: np.ndarray) -> np.ndarray:
    """Fill a hole with what is around it: the shape from the edges, and the grain of the surroundings so the place isn't smooth as plastic."""
    side = max(part.shape[:2])
    k = min(1.0, 520 / side)
    small, sh = (cv2.resize(part, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.resize(hole, None, fx=k, fy=k, interpolation=cv2.INTER_NEAREST)) if k < 1 else (part, hole)
    filled = cv2.inpaint(small, cv2.dilate(sh, np.ones((3, 3), np.uint8)), 4, cv2.INPAINT_TELEA)
    if k < 1:
        filled = cv2.resize(filled, (part.shape[1], part.shape[0]), interpolation=cv2.INTER_CUBIC)
    f = part.astype(np.float32)
    grain = f - cv2.GaussianBlur(f, (0, 0), 2.0)
    outside = hole < 1
    if outside.sum() > 50:
        level = float(np.std(grain[outside]))
        noise = cv2.GaussianBlur(np.random.default_rng(1).standard_normal(part.shape[:2], np.float32), (0, 0), 0.8)
        noise *= min(level, 9.0) / max(1e-3, float(noise.std()))
        filled = np.clip(filled.astype(np.float32) + noise[..., None], 0, 255)
    return np.where(hole[..., None] > 0, filled, part).astype(np.uint8)


# ------------------------------------------------------------------ blending
def _lum(c: np.ndarray) -> np.ndarray:
    return (c @ np.array([0.3, 0.59, 0.11], np.float32))[..., None]


def _set_lum(c: np.ndarray, y: np.ndarray) -> np.ndarray:
    c = c + y - _lum(c)
    y2, lo, hi = _lum(c), c.min(2, keepdims=True), c.max(2, keepdims=True)
    c = np.where(lo < 0, y2 + (c - y2) * y2 / np.maximum(y2 - lo, 1e-5), c)
    return np.where(hi > 1, y2 + (c - y2) * (1 - y2) / np.maximum(hi - y2, 1e-5), c)


def _sat(c: np.ndarray) -> np.ndarray:
    return c.max(2, keepdims=True) - c.min(2, keepdims=True)


def _set_sat(c: np.ndarray, s: np.ndarray) -> np.ndarray:
    lo = c.min(2, keepdims=True)
    return (c - lo) / np.maximum(_sat(c), 1e-5) * s


_MODES = {
    "multiply": lambda b, s: b * s, "screen": lambda b, s: 1 - (1 - b) * (1 - s), "overlay": lambda b, s: np.where(b < 0.5, 2 * b * s, 1 - 2 * (1 - b) * (1 - s)),
    "darken": np.minimum, "lighten": np.maximum, "dodge": lambda b, s: np.where(b <= 0, 0, np.minimum(1, b / np.maximum(1 - s, 1e-4))), "burn": lambda b, s: np.where(b >= 1, 1, 1 - np.minimum(1, (1 - b) / np.maximum(s, 1e-4))),
    "hard": lambda b, s: np.where(s < 0.5, 2 * b * s, 1 - 2 * (1 - b) * (1 - s)),
    "soft": lambda b, s: np.where(s <= 0.5, b - (1 - 2 * s) * b * (1 - b), b + (2 * s - 1) * (np.where(b <= 0.25, ((16 * b - 12) * b + 4) * b, np.sqrt(np.maximum(b, 0))) - b)),
    "difference": lambda b, s: np.abs(b - s), "exclusion": lambda b, s: b + s - 2 * b * s, "add": lambda b, s: np.minimum(1, b + s),
    "hue": lambda b, s: _set_lum(_set_sat(s, _sat(b)), _lum(b)), "saturation": lambda b, s: _set_lum(_set_sat(b, _sat(s)), _lum(b)), "color": lambda b, s: _set_lum(s, _lum(b)),
    "luminosity": lambda b, s: _set_lum(b, _lum(s))}


def blend(on: np.ndarray, im: np.ndarray, a: np.ndarray, mode: str = "normal") -> np.ndarray:
    """``im`` over ``on`` where ``a`` (0-1, or uint8) says; the same formulas as in the browser and in Photoshop."""
    a = a.astype(np.float32) / 255 if a.dtype == np.uint8 else a.astype(np.float32, copy=False)
    if mode == "normal":  # by far the most used, and several times faster this way
        return cv2.blendLinear(np.ascontiguousarray(im), np.ascontiguousarray(on), a, 1 - a)
    a = a[..., None]
    b = on.astype(np.float32)
    s = im.astype(np.float32)
    s = _MODES[mode](b / 255, s / 255).astype(np.float32) * 255
    return np.clip(b + (s - b) * a + 0.5, 0, 255).astype(np.uint8)
