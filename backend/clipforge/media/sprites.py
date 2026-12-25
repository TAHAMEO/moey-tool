"""Sprites (0.8.2): small animated pictures with a transparent background, drawn frame by frame.

A sprite is a short clip (FFV1 with alpha) that the render lays over the Short: a sticker that bounces
in, a funny alert card, pixel sunglasses, question marks, confetti, comic speed lines, floating dust.
Drawing them here (Pillow and OpenCV) gives real spring motion and works the same on every FFmpeg.
"""

from __future__ import annotations

import functools
import math
import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..vendor.autoclip.captions import font_path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
ACCENTS = ("#FFE500", "#FF3B7F", "#22D3EE", "#3CF07A", "#FF7A1A", "#A78BFA")


def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


@functools.lru_cache(maxsize=64)
def font(file: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(font_path(file)), max(6, size))


# ------------------------------------------------------------------ motion curves (0 -> 1)
def spring(t: float, d: float = 0.5, bounce: float = 0.32) -> float:
    """Shoots past 1 and settles."""
    if t <= 0:
        return 0.0
    p = t / d
    return 1.0 if p >= 1.6 else 1 - math.exp(-5.2 * p) * (math.cos(9 * p) + bounce * math.sin(9 * p))


def out_cubic(t: float, d: float) -> float:
    p = min(1.0, max(0.0, t / d))
    return 1 - (1 - p) ** 3


def in_cubic(t: float, d: float) -> float:
    return min(1.0, max(0.0, t / d)) ** 3


# ------------------------------------------------------------------ frames
def _warp(picture: np.ndarray, width: int, height: int, cx: float, cy: float, scale: float, angle: float):
    """The picture scaled and turned about its middle, with the box of the canvas it lands on."""
    h, w = picture.shape[:2]
    c, si = abs(math.cos(math.radians(angle))) * scale, abs(math.sin(math.radians(angle))) * scale
    hw, hh = (w * c + h * si) / 2 + 2, (w * si + h * c) / 2 + 2
    x0, y0 = max(0, math.floor(cx - hw)), max(0, math.floor(cy - hh))
    x1, y1 = min(width, math.ceil(cx + hw)), min(height, math.ceil(cy + hh))
    if x1 <= x0 or y1 <= y0:
        return None
    if scale < 0.6:  # a clean reduction first: no shimmer while something small grows
        k = max(scale, 1 / max(1, min(w, h)))
        picture = cv2.resize(picture, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
        h, w, scale = *picture.shape[:2], 1.0
    m = cv2.getRotationMatrix2D((w / 2 - 0.5, h / 2 - 0.5), angle, scale)
    m[0, 2] += cx - x0 - w / 2
    m[1, 2] += cy - y0 - h / 2
    return cv2.warpAffine(picture, m, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0)), np.s_[y0:y1, x0:x1]


def place(canvas: np.ndarray, picture: np.ndarray, cx: float, cy: float, scale: float = 1.0, angle: float = 0.0,
          opacity: float = 1.0) -> None:
    """Lay an RGBA picture (premultiplied) on an RGBA canvas (premultiplied), centred, scaled and turned."""
    if scale <= 0.01 or opacity <= 0.01:
        return
    warped = _warp(picture, canvas.shape[1], canvas.shape[0], cx, cy, scale, angle)
    if warped is None:
        return
    moved, box = warped
    if opacity < 1:
        moved = moved * opacity
    canvas[box] = moved + canvas[box] * (1 - moved[..., 3:4] / 255.0)


def stamp(canvas: np.ndarray, picture: np.ndarray, cx: float, cy: float, scale: float = 1.0, angle: float = 0.0,
          opacity: float = 1.0) -> None:
    """The same onto an opaque 8-bit RGB frame."""
    if scale <= 0.01 or opacity <= 0.01:
        return
    warped = _warp(picture, canvas.shape[1], canvas.shape[0], cx, cy, scale, angle)
    if warped is not None:
        moved, box = warped
        canvas[box] = np.clip(moved[..., :3] * opacity + canvas[box] * (1 - moved[..., 3:4] * (opacity / 255.0)), 0, 255).astype(np.uint8)


def premultiplied(im: Image.Image) -> np.ndarray:
    a = np.asarray(im.convert("RGBA"), np.float32).copy()
    a[..., :3] *= a[..., 3:4] / 255.0
    return a


def write(path: Path, frames: Iterator[np.ndarray], width: int, height: int, fps: float) -> Path:
    """Premultiplied float RGBA frames -> a lossless clip with straight alpha."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".part" + path.suffix)
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{width}x{height}",
                             "-r", f"{fps:g}", "-i", "-", "-c:v", "ffv1", "-level", "3", "-pix_fmt", "yuva420p", str(tmp)],
                            stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in frames:
            alpha = f[..., 3:4]
            straight = np.where(alpha > 0.5, f[..., :3] * 255.0 / np.maximum(alpha, 0.5), f[..., :3])
            proc.stdin.write(np.clip(np.concatenate([straight, alpha], 2), 0, 255).astype(np.uint8).tobytes())
        proc.stdin.close()
        err = proc.stderr.read()
        if proc.wait(timeout=120):
            raise RuntimeError(f"drawing {path.name} failed: {err.decode('utf-8', 'replace')[-300:]}")
    except BaseException:
        proc.kill()
        proc.wait()
        tmp.unlink(missing_ok=True)
        raise
    finally:
        proc.stderr.close()
    tmp.replace(path)
    return path


def clip(path: Path, width: int, height: int, seconds: float, fps: float,
         paint: Callable[[np.ndarray, float], None]) -> Path:
    """``paint(canvas, t)`` for every frame."""
    def frames():
        for n in range(max(1, round(seconds * fps))):
            canvas = np.zeros((height, width, 4), np.float32)
            paint(canvas, n / fps)
            yield canvas
    return write(path, frames(), width, height, fps)


# ------------------------------------------------------------------ stickers
STICKER_MOVES = ("pop", "drop", "spin", "shake", "slide")


def sticker(path: Path, picture: Path | Image.Image, *, size: int, seconds: float, fps: float, move: str = "pop",
            frame: bool = False) -> tuple[Path, int]:
    """A sticker with a soft shadow. Returns the clip and its side (the sticker has room to bounce).
    ``frame``: a white photo border (the owner's own pictures)."""
    im = (Image.open(picture) if isinstance(picture, Path) else picture).convert("RGBA")
    im.thumbnail((size, size), Image.LANCZOS) if max(im.size) > size else None
    if max(im.size) < size:
        k = size / max(im.size)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    if frame:
        b = max(4, size // 28)
        card = Image.new("RGBA", (im.width + 2 * b, im.height + 2 * b), (255, 255, 255, 255))
        card.paste(im, (b, b), im)
        im = card
    side = round(size * 1.5 / 2) * 2
    pad = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    pad.paste(im, ((side - im.width) // 2, (side - im.height) // 2))
    body = premultiplied(pad)
    shadow = np.zeros_like(body)
    shadow[..., 3] = cv2.GaussianBlur(body[..., 3], (0, 0), size / 28) * 0.45
    leave = 0.18

    def paint(c, t):
        gone = 1 - in_cubic(t - (seconds - leave), leave)
        x = y = side / 2
        scale, angle, fade = 1.0, 0.0, 1.0
        if move == "drop":
            y += -(1 - min(1.0, spring(t, 0.45, 0.1))) * side * 0.9 if t < 0.3 else 0
            fade = min(1.0, t / 0.1)
            scale = 1 + 0.12 * math.sin(max(0, t - 0.12) * 26) * math.exp(-9 * max(0, t - 0.12))
        elif move == "spin":
            scale, angle = out_cubic(t, 0.3), 320 * (1 - out_cubic(t, 0.42))
        elif move == "slide":
            x += side * 0.8 * (1 - spring(t, 0.45))
            angle, fade = 14 * (1 - spring(t, 0.6)), min(1.0, t / 0.1)
        else:
            scale = spring(t, 0.42)
        if move == "shake":
            angle = 11 * math.sin(t * 34) * (0.35 + 0.65 * math.exp(-2.2 * t))
        elif t > 0.5:  # never quite still
            angle += 3.5 * math.sin((t - 0.5) * 7)
        scale, fade = scale * (0.55 + 0.45 * gone), fade * gone
        place(c, shadow, x + size * 0.02, y + size * 0.045, scale, angle, fade)
        place(c, body, x, y, scale, angle, fade)

    return clip(path, side, side, seconds, fps, paint), side


# ------------------------------------------------------------------ funny alerts
def _wrap(d: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont, width: int, most: int = 2) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        if lines and d.textlength(f"{lines[-1]} {word}", font=f) <= width:
            lines[-1] += f" {word}"
        else:
            lines.append(word)
    if len(lines) > most:
        lines = [*lines[:most - 1], " ".join(lines[most - 1:])]
        while d.textlength(lines[-1] + "…", font=f) > width and len(lines[-1]) > 1:
            lines[-1] = lines[-1][:-1]
        lines[-1] += "…"
    return lines


def alert_card(kind: str, title: str, text: str, icon: Path | None, width: int) -> Image.Image:
    """"phone": a notification, "window": a computer error box, "game": an achievement, "news": a red bar."""
    s = 2  # drawn at twice the size: smooth corners
    w = width * s
    head, body = font("PlusJakartaSans-ExtraBold.ttf", round(w * 0.038)), font("PlusJakartaSans-ExtraBold.ttf", round(w * 0.052))
    if kind == "window":
        head, body = font("Roboto-Black.ttf", round(w * 0.04)), font("Roboto-Black.ttf", round(w * 0.05))
    elif kind == "news":
        head, body = font("BarlowCondensed-Black.ttf", round(w * 0.062)), font("BarlowCondensed-Black.ttf", round(w * 0.074))
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    m, ico = round(w * 0.042), round(w * 0.135) if icon else 0
    left = m + (ico + m * 3 // 4 if icon else 0)
    lines = _wrap(probe, text, body, w - left - m)
    lh = round(body.size * 1.2)
    bar = round(head.size * (1.9 if kind in ("window", "news") else 1.35))
    foot = round(body.size * 1.9) if kind == "window" else 0
    h = max(m * 2 + bar + lh * len(lines), m * 2 + ico) + foot
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if kind == "window":
        d.rounded_rectangle((0, 0, w - 1, h - 1), 14 * s, fill="#F3F4F6")
        d.rounded_rectangle((0, 0, w - 1, bar + 14 * s), 14 * s, fill="#2563EB")
        d.rectangle((0, bar, w - 1, bar + 14 * s), fill="#F3F4F6")
        d.text((m, bar / 2), title, font=head, fill="white", anchor="lm")
        c = round(bar * 0.62)
        d.rounded_rectangle((w - c - m // 2, (bar - c) // 2, w - m // 2, (bar + c) // 2), 5 * s, fill="#EF4444")
        q = c // 4
        x0, y0 = w - m // 2 - c // 2, bar // 2
        for a in (1, -1):
            d.line((x0 - q, y0 - a * q, x0 + q, y0 + a * q), fill="white", width=3 * s)
        ink, top = "#111827", bar + m
        bx0, by0, bx1 = w - m - round(w * 0.2), h - foot, w - m
        d.rounded_rectangle((bx0, by0, bx1, by0 + round(foot * 0.66)), 7 * s, fill="#E5E7EB", outline="#9CA3AF", width=2 * s)
        d.text(((bx0 + bx1) / 2, by0 + foot * 0.33), "OK", font=font("Roboto-Black.ttf", round(w * 0.036)), fill="#111827", anchor="mm")
    elif kind == "news":
        d.rectangle((0, 0, w - 1, h - 1), fill="#FFFFFF")
        d.rectangle((0, 0, w - 1, bar), fill="#DC1F2E")
        d.text((m, bar / 2), title.upper(), font=head, fill="white", anchor="lm")
        ink, top = "#111111", bar + m // 2
    else:
        fill, edge, titlec = (("#1C1C1EF2", "#FFFFFF38", "#C9CBD1") if kind == "phone" else ("#13251AF5", "#4ADE80", "#4ADE80"))
        d.rounded_rectangle((s, s, w - 1 - s, h - 1 - s), round(w * 0.05), fill=fill, outline=edge, width=2 * s)
        d.text((left, m), title, font=head, fill=titlec)
        if kind == "phone":
            d.text((w - m, m), "now", font=head, fill="#8E8E93", anchor="ra")
        ink, top = "#FFFFFF", m + bar
    if icon:
        pic = Image.open(icon).convert("RGBA").resize((ico, ico), Image.LANCZOS)
        im.alpha_composite(pic, (m, round(top + (h - foot - top - ico) / 2) if kind in ("window", "news") else (h - ico) // 2))
    for i, line in enumerate(lines):
        d.text((left, top + i * lh), line, font=body, fill=ink)
    return im.resize((width, max(2, h // s)), Image.LANCZOS)


def alert(path: Path, card: Image.Image, *, seconds: float, fps: float) -> tuple[Path, int, int]:
    """The card slides down with a spring, buzzes once and slides away."""
    m = round(card.width * 0.05)
    w, h = round((card.width + 2 * m) / 2) * 2, round((card.height * 1.25 + 2 * m) / 2) * 2
    pad = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    pad.paste(card, ((w - card.width) // 2, (h - card.height) // 2))
    body = premultiplied(pad)
    shadow = np.zeros_like(body)
    shadow[..., 3] = cv2.GaussianBlur(body[..., 3], (0, 0), m / 3) * 0.5
    leave = 0.22

    def paint(c, t):
        gone = in_cubic(t - (seconds - leave), leave)
        y = h / 2 - h * 1.05 * (1 - spring(t, 0.5, 0.2)) - h * 1.05 * gone
        x = w / 2 + (w * 0.012 * math.sin(t * 60) * math.exp(-8 * (t - 0.4)) if 0.4 < t < 0.8 else 0)
        place(c, shadow, x, y + m * 0.3)
        place(c, body, x, y)

    return clip(path, w, h, seconds, fps, paint), w, h


# ------------------------------------------------------------------ drawn memes
def shades_picture(width: int) -> Image.Image:
    """Pixel sunglasses, drawn here block by block. The eyes sit at 27 % and 73 % of the width."""
    rows = ["############################",
            "############################",
            ".############..############.",
            ".##oo##oo####..##oo##oo####.",
            ".###oo##oo###..###oo##oo###.",
            "..############..###########..",
            "...#########....#########...",
            "....#######......#######...."]
    cols = 28
    im = Image.new("RGBA", (cols, len(rows)), (0, 0, 0, 0))
    for y, row in enumerate(rows):
        for x, ch in enumerate(row[:cols]):
            if ch != ".":
                im.putpixel((x, y), (12, 12, 14, 255) if ch == "#" else (235, 240, 250, 255))
    return im.resize((width, round(width * len(rows) / cols)), Image.NEAREST)


def shades(path: Path, *, width: int, tilt: float, seconds: float, fps: float, fall: int) -> tuple[Path, int, int]:
    """The glasses come down over ``fall`` pixels, turning, and sit on the eyes: the middle of the clip's
    bottom square is the middle of the eyes."""
    pic = shades_picture(width)
    side = round(width * 1.25 / 2) * 2
    h = round((side + fall) / 2) * 2
    pad = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    pad.paste(pic, ((side - pic.width) // 2, side // 2 - round(pic.height * 0.42)))
    body = premultiplied(pad)

    def paint(c, t):
        p = out_cubic(t, 0.75)
        gone = 1 - in_cubic(t - (seconds - 0.2), 0.2)
        place(c, body, side / 2, h - side / 2 - (1 - p) * fall, 1.0, -tilt + 40 * (1 - p), min(1.0, t / 0.1) * gone)
        k = t - 0.8  # a glint when they land
        if 0 < k < 0.35:
            r = width * 0.12 * math.sin(math.pi * k / 0.35)
            x, y = side / 2 + width * 0.24, h - side / 2 - width * 0.05
            for dx, dy in ((1, 0.12), (0.12, 1)):
                pts = np.array([[x - r * dx, y], [x, y - r * dy], [x + r * dx, y], [x, y + r * dy]], np.float32)
                cv2.fillConvexPoly(c, np.round(pts).astype(np.int32), (255, 255, 255, 255), cv2.LINE_AA)

    return clip(path, side, h, seconds, fps, paint), side, h


def _glyph(char: str, size: int, colour: str, file: str = "LuckiestGuy-Regular.ttf") -> np.ndarray:
    im = Image.new("RGBA", (round(size * 1.3), round(size * 1.4)), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((im.width / 2, im.height / 2), char, font=font(file, size), fill=colour, anchor="mm",
                            stroke_width=max(2, size // 12), stroke_fill="#111111")
    return premultiplied(im)


def confused(path: Path, *, size: int, seconds: float, fps: float) -> tuple[Path, int, int]:
    """Question marks float up around the head."""
    w, h = round(size / 2) * 2, round(size * 0.8 / 2) * 2
    marks = [(0.14, 0.62, 0.30, 0.0, -16), (0.86, 0.58, 0.34, 0.12, 14), (0.30, 0.26, 0.22, 0.26, -8), (0.70, 0.24, 0.26, 0.38, 10), (0.50, 0.16, 0.20, 0.5, 0)]
    glyphs = [_glyph("?", round(size * k), ACCENTS[i % len(ACCENTS)]) for i, (_, _, k, _, _) in enumerate(marks)]

    def paint(c, t):
        gone = 1 - in_cubic(t - (seconds - 0.25), 0.25)
        for g, (x, y, _k, at, a) in zip(glyphs, marks, strict=True):
            u = t - at
            if u > 0:
                place(c, g, x * w, y * h - h * 0.05 * u + h * 0.02 * math.sin(6 * u), spring(u, 0.4), a + 9 * math.sin(5 * u), gone)

    return clip(path, w, h, seconds, fps, paint), w, h


def confetti(path: Path, *, width: int, height: int, seconds: float, fps: float) -> Path:
    """Two bursts from the lower corners, falling and turning."""
    rng = np.random.default_rng(7)
    n = 130
    side = rng.integers(0, 2, n)
    aim, force = np.radians(np.clip(rng.normal(62, 13, n), 25, 88)), np.clip(rng.normal(1.45, 0.42, n), 0.4, 2.5) * height
    vx, vy = np.where(side == 0, 1, -1) * np.cos(aim) * force, -np.sin(aim) * force
    spin, phase, size = rng.uniform(4, 15, n), rng.uniform(0, 6.3, n), rng.uniform(0.010, 0.021, n) * width
    cols = [_rgb(ACCENTS[i % len(ACCENTS)]) for i in range(n)]

    def paint(c, t):
        gone = 1 - in_cubic(t - (seconds - 0.4), 0.4)
        drag = (1 - math.exp(-1.7 * t)) / 1.7
        for i in range(n):
            x = (0 if side[i] == 0 else width) + vx[i] * drag
            y = height * 0.86 + vy[i] * drag + 0.62 * height * t * t
            if not -20 < y < height + 20:
                continue
            a = phase[i] + spin[i] * t
            hw, hh = size[i], size[i] * 0.55 * abs(math.cos(a * 1.3)) + 1
            box = cv2.boxPoints(((x, y), (hw * 2, hh * 2), math.degrees(a)))
            cv2.fillConvexPoly(c, np.round(box).astype(np.int32), (*(v * gone for v in cols[i]), 255 * gone), cv2.LINE_AA)

    return clip(path, width, height, seconds, fps, paint)


def speed_lines(path: Path, *, width: int, height: int, cx: float, cy: float, seconds: float, fps: float,
                colour: str = "#FFFFFF") -> Path:
    """Comic speed lines pointing at the face: redrawn twelve times a second, like a hand-drawn film."""
    rng = np.random.default_rng(3)
    x0, y0, far = cx * width, cy * height, math.hypot(width, height)
    col = _rgb(colour)
    drawn: dict[int, np.ndarray] = {}

    def lines(k: int) -> np.ndarray:
        if k not in drawn:
            c = np.zeros((height, width, 4), np.float32)
            for a in np.arange(0, 2 * math.pi, 2 * math.pi / 110):
                a += rng.uniform(-0.03, 0.03)
                near = width * rng.uniform(0.33, 0.50) * (1 + 0.45 * abs(math.sin(a)))
                half = rng.uniform(0.003, 0.014)
                tip = (x0 + near * math.cos(a), y0 + near * math.sin(a))
                pts = np.array([tip, (x0 + far * math.cos(a - half), y0 + far * math.sin(a - half)),
                                (x0 + far * math.cos(a + half), y0 + far * math.sin(a + half))], np.float32)
                cv2.fillConvexPoly(c, np.round(pts * 16).astype(np.int32), (*(v * 0.92 for v in col), 235), cv2.LINE_AA, 4)
            drawn[k] = c
        return drawn[k]

    def paint(c, t):
        gone = min(1.0, t / 0.08) * (1 - in_cubic(t - (seconds - 0.2), 0.2))
        c[:] = lines(int(t * 12) % 4) * gone

    return clip(path, width, height, seconds, fps, paint)


def red_edge(path: Path, *, width: int, height: int, seconds: float, fps: float) -> Path:
    """A red alarm light around the edge, swelling twice a second (never faster: safe to look at)."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    d = np.minimum(np.minimum(xx, width - 1 - xx), np.minimum(yy, height - 1 - yy)) / (min(width, height) * 0.24)
    glow = np.clip(1 - d, 0, 1) ** 1.7
    base = np.dstack([glow * 255, glow * 24, glow * 30, glow * 235])

    def paint(c, t):
        c[:] = base * ((0.45 + 0.55 * math.sin(math.pi * 2 * t) ** 2) * min(1.0, t / 0.08) * (1 - in_cubic(t - (seconds - 0.2), 0.2)))

    return clip(path, width, height, seconds, fps, paint)
