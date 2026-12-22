"""Decoration (0.8.2): something soft in the air and a frame around the picture.

``AIR``: floating dust, light leaks, film grain with scratches, bokeh, snow, sparks, a VHS tape.
``FRAMES``: rounded corners, a photo border, a neon edge, film strips, a camcorder display, cinema bars.

The air is a seamless six-second loop drawn once per shape and kept in the cache; it lies over the
picture and under the captions. The frame is one still picture. Neither touches the speaker's sharpness.
"""

from __future__ import annotations

import math
import threading
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import sprites

LOOP_S, FPS = 6.0, 30
AIR = {
    "dust": "Tiny specks of dust drift through the light",
    "light_leak": "Warm light leaks slowly across the picture",
    "film": "Old film: grain, scratches and a soft flicker",
    "bokeh": "Big soft lights float by",
    "snow": "Gentle snow",
    "sparks": "Glowing sparks rise from below",
    "vhs": "A video tape: scan lines and a tracking stripe",
}
FRAMES = {
    "rounded": "Rounded corners on black",
    "photo": "A white photo border",
    "neon": "A glowing neon edge",
    "film_strip": "Film holes along both sides",
    "camcorder": "A camcorder display with REC and a timer",
    "cinema": "Black cinema bars above and below",
}
_lock = threading.Lock()
VERSION = 1  # a new number redraws the cache


def _half(w: int, h: int) -> tuple[int, int]:
    return round(w / 4) * 2, round(h / 4) * 2


def air(name: str, width: int, height: int, cache: Path) -> Path:
    """The loop (half size: it is soft by nature), drawn on first use."""
    w, h = _half(width, height)
    path = cache / f"{name}-{w}x{h}-v{VERSION}.mkv"
    with _lock:
        if not path.exists():
            sprites.write(path, _AIR[name](w, h), w, h, FPS)
    return path


def _specks(w, h, n, *, size, speed, colour, alpha, seed, rise=False, sway=0.02, soft=0.6, twinkle=True):
    """Drifting points of light that loop without a seam: each crosses a whole number of frames' heights."""
    rng = np.random.default_rng(seed)
    x, y, z = rng.uniform(0, 1, n), rng.uniform(0, 1, n), rng.uniform(0.35, 1, n)
    laps = np.maximum(1, np.round(rng.uniform(*speed, n))) * (-1 if rise else 1)
    ph, beat = rng.uniform(0, 2 * math.pi, n), rng.integers(1, 4, n)
    cols = [np.array(sprites._rgb(colour[i % len(colour)]), np.float32) for i in range(n)]
    total = round(LOOP_S * FPS)
    k = 1.2
    for f in range(total):
        p = f / total
        c = np.zeros((h, w, 4), np.float32)
        for i in range(n):
            r = max(0.7, size * z[i] * w)
            px = (x[i] + sway * math.sin(2 * math.pi * p * beat[i] + ph[i])) * w
            py = ((y[i] + laps[i] * p) % 1.0 * k - (k - 1) / 2) * h
            a = alpha * z[i] * (0.6 + 0.4 * math.sin(2 * math.pi * p * beat[i] * 2 + ph[i]) if twinkle else 1)
            _dot(c, px, py, r, cols[i], a, soft)
        yield c


def _dot(c, px, py, r, col, a, soft):
    m = math.ceil(r * (1 + soft)) + 1
    x0, x1, y0, y1 = int(px) - m, int(px) + m + 1, int(py) - m, int(py) + m + 1
    if x1 <= 0 or y1 <= 0 or x0 >= c.shape[1] or y0 >= c.shape[0]:
        return
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(c.shape[1], x1), min(c.shape[0], y1)
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.hypot(xx - px, yy - py)
    v = np.clip((r * (1 + soft) - d) / max(0.8, r * soft), 0, 1)[..., None] * a
    part = c[y0:y1, x0:x1]
    part[..., :3] += col * v * (1 - part[..., 3:4] / 255)
    part[..., 3:4] += 255 * v * (1 - part[..., 3:4] / 255)


def _light_leak(w, h):
    total = round(LOOP_S * FPS)
    sw, sh = w // 6, h // 6  # soft light: drawn small
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    for f in range(total):
        p = 2 * math.pi * f / total
        rgb, al = np.zeros((sh, sw, 3), np.float32), np.zeros((sh, sw), np.float32)
        for i, (col, bx, by, r) in enumerate((("#ff7a2a", 0.0, 0.2, 0.55), ("#ff3d6e", 1.0, 0.65, 0.5), ("#ffd27a", 0.15, 0.95, 0.4))):
            x = (bx + 0.16 * math.sin(p + i * 2.1)) * sw
            y = (by + 0.12 * math.cos(p + i * 1.3)) * sh
            g = np.exp(-(((xx - x) / (r * sw)) ** 2 + ((yy - y) / (r * sh * 0.6)) ** 2)) * (0.34 + 0.16 * math.sin(2 * p + i * 1.7))
            rgb += g[..., None] * np.array(sprites._rgb(col), np.float32)
            al += g
        out = np.dstack([np.minimum(rgb, 255), np.minimum(al * 255, 235)])
        yield cv2.resize(out, (w, h), interpolation=cv2.INTER_CUBIC).clip(0, 255)


def _film(w, h):
    rng = np.random.default_rng(11)
    scratches = [(rng.uniform(0.05, 0.95), rng.integers(0, 40), rng.integers(5, 14)) for _ in range(5)]
    for f in range(round(1.5 * FPS)):  # grain never repeats visibly: a short loop, a small file
        c = np.zeros((h, w, 4), np.float32)
        g = rng.standard_normal((h, w)).astype(np.float32)
        a = np.clip(np.abs(g) * 17, 0, 60)
        c[..., 3] = a
        c[..., :3] = np.where(g > 0, a, 0)[..., None]
        for x, at, life in scratches:
            if at <= f < at + life:
                px = round((x + 0.002 * math.sin(f)) * w)
                cv2.line(c, (px, 0), (px + 2, h), (120, 118, 108, 120), 1, cv2.LINE_AA)
        for _ in range(int(rng.integers(0, 3))):
            cv2.ellipse(c, (int(rng.integers(0, w)), int(rng.integers(0, h))), (int(rng.integers(1, 4)), int(rng.integers(1, 6))), float(rng.uniform(0, 180)), 0, 360,
                        (0, 0, 0, 170), -1, cv2.LINE_AA)
        if f % 7 == 0:
            c[..., 3] = np.maximum(c[..., 3], 12)
        yield c


def _vhs(w, h):
    rng = np.random.default_rng(5)
    total = round(LOOP_S * FPS)
    base = np.zeros((h, w, 4), np.float32)
    base[1::4, :, 3] = base[2::4, :, 3] = 44
    for f in range(total):
        c = base.copy()
        y = round((f / total * 2 % 1) * (h + 60)) - 60
        for k in range(46):
            if 0 <= y + k < h:
                n = rng.uniform(0, 1, w) ** 3 * 150 * math.sin(math.pi * k / 46)
                c[y + k, :, 3] = np.maximum(c[y + k, :, 3], n)
                c[y + k, :, :3] = n[:, None]
        yield c


_AIR = {
    "dust": lambda w, h: _specks(w, h, 110, size=0.0042, speed=(1, 2), colour=("#FFF6DF", "#FFFFFF"), alpha=0.62, seed=1, sway=0.05, rise=True),
    "light_leak": _light_leak,
    "film": _film,
    "bokeh": lambda w, h: _specks(w, h, 20, size=0.062, speed=(1, 1), colour=("#FFD9A0", "#FFB3C7", "#BFE3FF"), alpha=0.2, seed=2, sway=0.05, rise=True, soft=0.22),
    "snow": lambda w, h: _specks(w, h, 120, size=0.0075, speed=(1, 3), colour=("#FFFFFF",), alpha=0.85, seed=3, sway=0.03, twinkle=False),
    "sparks": lambda w, h: _specks(w, h, 80, size=0.0048, speed=(1, 4), colour=("#FF9A2E", "#FFD25E", "#FF5A1F"), alpha=0.95, seed=4, sway=0.05, rise=True, soft=1.4),
    "vhs": _vhs,
}


def frame(name: str, width: int, height: int, cache: Path, *, colour: str = "#22D3EE") -> Path:
    """The still frame as a transparent PNG at full size."""
    path = cache / f"frame-{name}-{width}x{height}-{colour.lstrip('#')}-v{VERSION}.png"
    with _lock:
        if path.exists():
            return path
        cache.mkdir(parents=True, exist_ok=True)
        s = 2
        w, h, u = width * s, height * s, min(width, height) * s
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)

        def hole(box, radius, fill):
            """Everything outside a rounded window."""
            m = Image.new("L", (w, h), 255)
            ImageDraw.Draw(m).rounded_rectangle(box, radius, fill=0)
            im.paste(Image.new("RGBA", (w, h), fill), (0, 0), m)

        if name == "rounded":
            hole((0, 0, w - 1, h - 1), round(u * 0.075), "#000000")
        elif name == "photo":
            b = round(u * 0.035)
            hole((b, b, w - b, h - b), round(u * 0.02), "#FAFAF7")
        elif name == "neon":
            b = round(u * 0.028)
            for k, a in ((5, 46), (3.4, 80), (2, 130), (1, 255)):
                t = round(u * 0.0045 * k)
                layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                ImageDraw.Draw(layer).rounded_rectangle((b - t, b - t, w - b + t, h - b + t), round(u * 0.06), outline=(*sprites._rgb(colour), a), width=2 * t)
                im.alpha_composite(layer)
            d.rounded_rectangle((b, b, w - b, h - b), round(u * 0.06), outline="#FFFFFF", width=round(u * 0.003))
        elif name == "film_strip":
            b = round(u * 0.07)
            for x0 in (0, w - b):
                d.rectangle((x0, 0, x0 + b, h), fill="#0B0B0C")
                step = round(u * 0.095)
                for y in range(step // 4, h, step):
                    d.rounded_rectangle((x0 + b * 0.24, y, x0 + b * 0.76, y + step * 0.56), round(b * 0.12), fill="#F2EFE6")
        elif name == "camcorder":
            m, ln, t = round(u * 0.05), round(u * 0.09), round(u * 0.005)
            top, low = round(h * 0.075) if h > w else m, h - (round(h * 0.13) if h > w else m)
            for x, y, dx, dy in ((m, top, 1, 1), (w - m, top, -1, 1), (m, low, 1, -1), (w - m, low, -1, -1)):
                d.line((x, y, x + dx * ln, y), fill="#FFFFFFE6", width=t)
                d.line((x, y, x, y + dy * ln), fill="#FFFFFFE6", width=t)
            f = sprites.font("Roboto-Black.ttf", round(u * 0.038))
            x, y = m + round(u * 0.035), top + round(u * 0.04)
            r = round(u * 0.014)
            d.ellipse((x, y - r, x + 2 * r, y + r), fill="#FF3B30")
            d.text((x + 3 * r, y), "REC", font=f, fill="#FFFFFF", anchor="lm")
            bx = w - m - round(u * 0.035)
            d.rounded_rectangle((bx - round(u * 0.065), y - r, bx, y + r), r // 3, outline="#FFFFFF", width=t)
            d.rectangle((bx - round(u * 0.058), y - r // 2, bx - round(u * 0.02), y + r // 2), fill="#3CF07A")
        elif name == "cinema":
            b = round(h * 0.075)
            d.rectangle((0, 0, w, b), fill="#000000")
            d.rectangle((0, h - b, w, h), fill="#000000")
        else:
            raise ValueError(f"unknown frame {name!r}")
        im.resize((width, height), Image.LANCZOS).save(path)
    return path
