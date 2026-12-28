"""Effects, transitions and animations (0.10.0), drawn on one picture at a time. Our own code, so free of anybody's licence.

An effect gets the picture (RGB, uint8), how strong it is (0-1), the time, and the picture size against 1080 so that a preview
looks like the result. The same moment always looks the same: what seems random comes from the frame's number.
"""

from __future__ import annotations

import math
from collections.abc import Callable

import cv2
import numpy as np

Fx = Callable[[np.ndarray, float, float, float, str], np.ndarray]
#: key -> (label, group, function)
EFFECTS: dict[str, tuple[str, str, Fx]] = {}


def effect(key: str, label: str, group: str):
    def add(fn: Fx) -> Fx:
        EFFECTS[key] = (label, group, fn)
        return fn
    return add


def _rng(t: float, rate: float = 12) -> np.random.Generator:
    return np.random.default_rng(int(max(0, t) * rate) * 7919 + 17)


def _shift(im: np.ndarray, dx: int, dy: int) -> np.ndarray:
    return cv2.warpAffine(im, np.float32([[1, 0, dx], [0, 1, dy]]), (im.shape[1], im.shape[0]), borderMode=cv2.BORDER_REPLICATE)


def _zoom(im: np.ndarray, k: float, angle: float = 0.0, dx: float = 0.0, dy: float = 0.0) -> np.ndarray:
    h, w = im.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, k)
    m[:, 2] += (dx, dy)
    return cv2.warpAffine(im, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def _mix(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    return cv2.addWeighted(a, 1 - k, b, k, 0)


def _tint(colour: str) -> np.ndarray:
    return np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


# ---- digital
@effect("rgb_split", "Colour split", "Digital")
def _rgb_split(im, k, t, s, c):
    d = max(1, round((4 + 26 * k) * s * (0.8 + 0.2 * math.sin(t * 9))))
    out = im.copy()
    out[..., 0], out[..., 2] = _shift(im[..., 0], d, 0), _shift(im[..., 2], -d, 0)
    return out


@effect("glitch", "Glitch", "Digital")
def _glitch(im, k, t, s, c):
    r, out = _rng(t, 14), _rgb_split(im, k * 0.6, t, s, c)
    if r.random() < 0.35:
        return out
    h, w = im.shape[:2]
    for _ in range(int(3 + 12 * k)):
        y, high = int(r.integers(0, h)), int(max(2, r.random() * h * 0.06))
        out[y:y + high] = np.roll(out[y:y + high], int((r.random() - 0.5) * w * 0.35 * k), axis=1)
    return out


@effect("pixelate", "Pixels", "Digital")
def _pixelate(im, k, t, s, c):
    n = max(2, round((6 + 54 * k) * s))
    h, w = im.shape[:2]
    return cv2.resize(cv2.resize(im, (max(1, w // n), max(1, h // n)), interpolation=cv2.INTER_AREA), (w, h), interpolation=cv2.INTER_NEAREST)


@effect("scanlines", "Screen lines", "Digital")
def _scan(im, k, t, s, c):
    step = max(2, round(4 * s))
    lines = 1 - 0.55 * k * (((np.arange(im.shape[0]) + int(t * 40 * s)) // max(1, step // 2)) % 2)
    return (im * lines[:, None, None].astype(np.float32)).astype(np.uint8)


@effect("vhs", "VHS tape", "Retro")
def _vhs(im, k, t, s, c):
    h, w = im.shape[:2]
    y = cv2.cvtColor(im, cv2.COLOR_RGB2YCrCb)
    soft = cv2.blur(y[..., 1:], (max(1, int((3 + 24 * k) * s)) | 1, 1))
    y[..., 1:] = np.roll(soft.reshape(h, w, 2), max(1, int(5 * k * s)), axis=1)
    out = cv2.cvtColor(y, cv2.COLOR_YCrCb2RGB)
    r = _rng(t, 25)
    jitter = cv2.GaussianBlur(r.standard_normal((h, 1), np.float32), (1, 0 | 9), 3).ravel() * 5 * k * s
    band = int((t * 0.23 % 1.2) * h)
    jitter[band:band + int(0.05 * h)] += 22 * k * s
    rows, cols = np.mgrid[0:h, 0:w].astype(np.float32)
    out = cv2.remap(out, cols + jitter[:, None].astype(np.float32), rows, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    noise = cv2.resize(r.integers(0, 40, (h // 3 + 1, w // 6 + 1), np.uint8), (w, h))
    return _scan(cv2.add(out, cv2.merge([noise] * 3) // max(1, int(4 - 3 * k))), 0.4 * k, 0, s, c)


@effect("film", "Old film", "Retro")
def _film(im, k, t, s, c):
    r, h, w = _rng(t, 16), *im.shape[:2]
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32)
    sepia = np.stack([g * 1.06 + 12, g * 0.96 + 4, g * 0.76], 2)
    out = im * (1 - k) + sepia * k
    out *= 1 + 0.10 * k * (r.random() - 0.5)
    out = np.clip(out, 0, 255).astype(np.uint8)
    for _ in range(int(5 * k)):
        x = int(r.integers(0, w))
        cv2.line(out, (x, 0), (x + int(r.integers(-4, 5)), h), (225, 215, 190), max(1, round(s)))
    for _ in range(int(16 * k)):
        cv2.circle(out, (int(r.integers(0, w)), int(r.integers(0, h))), max(1, int(r.integers(1, 5) * s)), (30, 26, 20), -1)
    return _shift(out, 0, int(r.integers(-3, 4) * s * k))


@effect("leak", "Light leak", "Light")
def _leak(im, k, t, s, c):
    h, w = im.shape[:2]
    y, x = np.mgrid[0:1:24j, 0:1:24j].astype(np.float32)
    a = np.exp(-(((x - (0.1 + 0.25 * math.sin(t * 0.9))) / 0.35) ** 2 + ((y - 0.3 - 0.3 * math.cos(t * 0.6)) / 0.6) ** 2))
    b = np.exp(-(((x - (0.95 + 0.2 * math.cos(t * 0.7))) / 0.28) ** 2 + ((y - 0.7 - 0.2 * math.sin(t)) / 0.5) ** 2))
    glow = cv2.resize(np.stack([a * 255 + b * 250, a * 120 + b * 60, a * 30 + b * 120], 2), (w, h)) * 0.85 * k
    return (255 - (255 - im.astype(np.float32)) * (1 - np.clip(glow / 255, 0, 1))).astype(np.uint8)


@effect("bokeh", "Floating lights", "Light")
def _bokeh(im, k, t, s, c):
    h, w = im.shape[:2]
    r, layer = np.random.default_rng(5), np.zeros((h // 4 + 1, w // 4 + 1, 3), np.float32)
    for _ in range(int(10 + 30 * k)):
        x, y, size, speed = r.random(), r.random(), r.random(), 0.02 + r.random() * 0.05
        col = [(255, 200, 120), (255, 150, 170), (150, 190, 255)][int(r.integers(0, 3))]
        a = (0.3 + 0.7 * abs(math.sin(t * (0.5 + r.random()) + x * 9))) * 0.5
        cv2.circle(layer, (int(((x + t * speed * 0.4) % 1) * layer.shape[1]), int(((y - t * speed) % 1) * layer.shape[0])), max(1, int((3 + 12 * size) * s)), [v * a for v in col], -1, cv2.LINE_AA)
    glow = cv2.resize(cv2.GaussianBlur(layer, (0, 0), 1.6 * max(0.3, s)), (w, h)) * (0.4 + 0.6 * k)
    return (255 - (255 - im.astype(np.float32)) * (1 - np.clip(glow / 255, 0, 1))).astype(np.uint8)


@effect("rays", "Light rays", "Light")
def _rays(im, k, t, s, c):
    h, w = im.shape[:2]
    small = cv2.resize(im, (max(8, w // 4), max(8, h // 4)), interpolation=cv2.INTER_AREA)
    bright = np.clip(small.astype(np.float32) - 150, 0, None) * 2.2
    m = cv2.getRotationMatrix2D((small.shape[1] * (0.5 + 0.2 * math.sin(t * 0.5)), 0), 0, 1.06)
    acc = bright.copy()
    for i in range(14):
        bright = cv2.warpAffine(bright, m, (small.shape[1], small.shape[0]))
        acc += bright * 0.9 ** i
    glow = cv2.resize(acc / 6, (w, h)) * k
    return (255 - (255 - im.astype(np.float32)) * (1 - np.clip(glow / 255, 0, 1))).astype(np.uint8)


# ---- movement
@effect("shake", "Shake", "Movement")
def _shake(im, k, t, s, c):
    a = 30 * k * s
    return _zoom(im, 1 + 0.07 * k, 1.6 * k * math.sin(t * 31), a * math.sin(t * 43 + 1), a * math.sin(t * 37))


@effect("pulse", "Zoom pulse", "Movement")
def _pulse(im, k, t, s, c):
    return _zoom(im, 1 + 0.16 * k * math.exp(-((t * 2) % 1) * 5))


@effect("sway", "Sway", "Movement")
def _sway(im, k, t, s, c):
    return _zoom(im, 1 + 0.10 * k, 3.5 * k * math.sin(t * 1.6), 14 * k * s * math.sin(t * 1.1))


@effect("strobe", "Strobe", "Movement")
def _strobe(im, k, t, s, c):
    # at most three flashes a second, and never to full white: more can cause a seizure
    return im if (t * 3) % 1 > 0.22 else _mix(im, np.full_like(im, 235), 0.6 * k)


# ---- blur and lens
@effect("motion_blur", "Motion blur", "Lens")
def _motion(im, k, t, s, c):
    n = max(3, int((8 + 70 * k) * s) | 1)
    return cv2.blur(im, (n, 1))


@effect("radial_blur", "Zoom blur", "Lens")
def _radial(im, k, t, s, c):
    out = im.astype(np.float32)
    for i in range(1, 9):
        out += _zoom(im, 1 + 0.022 * k * i)
    return (out / 9).astype(np.uint8)


@effect("tilt", "Miniature", "Lens")
def _tilt(im, k, t, s, c):
    soft = cv2.GaussianBlur(im, (0, 0), max(0.5, (3 + 14 * k) * s))
    y = np.abs(np.linspace(-1, 1, im.shape[0], dtype=np.float32))
    a = np.clip((y - 0.22) / 0.4, 0, 1)[:, None, None]
    return (im * (1 - a) + soft * a).astype(np.uint8)


@effect("fisheye", "Fisheye", "Lens")
def _fisheye(im, k, t, s, c):
    h, w = im.shape[:2]
    y, x = np.mgrid[-1:1:h * 1j, -1:1:w * 1j].astype(np.float32)
    r = 1 - 0.42 * k * (1 - np.clip(x * x + y * y, 0, 2) / 2)
    return cv2.remap(im, (x * r + 1) * (w - 1) / 2, (y * r + 1) * (h - 1) / 2, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


@effect("mirror", "Mirror", "Lens")
def _mirror(im, k, t, s, c):
    out = im.copy()
    half = im.shape[1] // 2
    out[:, im.shape[1] - half:] = im[:, :half][:, ::-1]
    return out


@effect("kaleidoscope", "Kaleidoscope", "Lens")
def _kaleido(im, k, t, s, c):
    h, w = im.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = x - w / 2, y - h / 2
    r, part = np.hypot(dx, dy), 2 * math.pi / (4 + 2 * round(4 * k))
    a = np.abs((np.arctan2(dy, dx) + t * 0.2) % part - part / 2)
    return cv2.remap(im, w / 2 + r * np.cos(a), h / 2 + r * np.sin(a), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


@effect("wave", "Waves", "Lens")
def _wave(im, k, t, s, c):
    h, w = im.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    return cv2.remap(im, x + 22 * k * s * np.sin(y / (60 * s) + t * 4), y + 14 * k * s * np.sin(x / (70 * s) + t * 3), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


# ---- art
@effect("cartoon", "Cartoon", "Art")
def _cartoon(im, k, t, s, c):
    soft = cv2.bilateralFilter(im, 7, 40, 7)
    n = 10 - 5 * k
    flat = (np.round(soft / 255 * n) / n * 255).astype(np.uint8)
    edges = cv2.adaptiveThreshold(cv2.medianBlur(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), 5), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, max(3, int(9 * s) | 1), 5)
    return cv2.bitwise_and(_mix(im, flat, 0.5 + 0.5 * k), cv2.merge([cv2.max(edges, int(200 * (1 - k)))] * 3))


@effect("sketch", "Pencil", "Art")
def _sketch(im, k, t, s, c):
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    soft = cv2.GaussianBlur(255 - g, (0, 0), max(0.6, 9 * s))
    return _mix(im, cv2.merge([cv2.divide(g, 255 - soft, scale=250)] * 3), k)


@effect("edges", "Neon lines", "Art")
def _edges(im, k, t, s, c):
    g = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), (0, 0), max(0.5, 1.4 * s))
    e = np.clip(np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1)) * 1.4 - 40, 0, 255)
    e = np.maximum(e, cv2.GaussianBlur(e, (0, 0), max(0.6, 7 * s)) * 1.3)
    line = e[..., None] / 255 * _tint(c if len(c) >= 7 else "#22D3EE")
    return np.clip(im * (1 - 0.75 * k) + line * k * 1.4, 0, 255).astype(np.uint8)


@effect("duotone", "Two colours", "Art")
def _duotone(im, k, t, s, c):
    y = (cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255)[..., None]
    deep = _tint(c if len(c) >= 7 else "#7C3AED")
    return np.clip(im * (1 - k) + (deep * 0.35 * (1 - y) + (deep * 0.35 + (255 - deep * 0.35) * np.array([1, 0.93, 0.8], np.float32)) * y) * k, 0, 255).astype(np.uint8)


@effect("posterize", "Poster", "Art")
def _poster(im, k, t, s, c):
    n = 9 - 6 * k
    return (np.round(im / 255 * n) / n * 255).astype(np.uint8)


@effect("halftone", "Comic dots", "Art")
def _halftone(im, k, t, s, c):
    h, w = im.shape[:2]
    p = max(3.0, (6 + 12 * k) * s)
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    dots = (np.sin((x + y) * math.pi / p) * np.sin((x - y) * math.pi / p) + 1) / 2
    lum = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    on = np.clip((lum - dots * 0.9) * 6 + 0.5, 0, 1)[..., None]
    return np.clip(im * (1 - 0.8 * k * (1 - on)) + 18 * k * on, 0, 255).astype(np.uint8)


@effect("invert", "Negative", "Art")
def _invert(im, k, t, s, c):
    return _mix(im, 255 - im, k)


# ---- weather
def _fall(im, k, t, s, *, count: int, speed: float, length: float, size: float, drift: float, shine: int):
    h, w = im.shape[:2]
    r, layer = np.random.default_rng(3), np.zeros((h, w), np.uint8)
    for _ in range(int(count * (0.3 + 0.7 * k))):
        x0, y0, z = r.random() * 1.2 - 0.1, r.random(), 0.4 + 0.6 * r.random()
        y = ((y0 + t * speed * z) % 1.1) * h
        x = (x0 + drift * math.sin(t * 1.3 + x0 * 20) * z) * w
        if length:
            cv2.line(layer, (int(x), int(y)), (int(x - length * 0.12 * h * z), int(y + length * h * z)), int(shine * z), max(1, round(size * z * s)), cv2.LINE_AA)
        else:
            cv2.circle(layer, (int(x), int(y)), max(1, round(size * z * s)), int(shine * z), -1, cv2.LINE_AA)
    if not length:
        layer = cv2.GaussianBlur(layer, (0, 0), max(0.5, 1.1 * s))
    return cv2.add(im, cv2.merge([layer] * 3))


@effect("rain", "Rain", "Weather")
def _rain(im, k, t, s, c):
    return _fall(_mix(im, np.zeros_like(im), 0.12 * k), k, t, s, count=420, speed=1.9, length=0.045, size=1.6, drift=0, shine=120)


@effect("snow", "Snow", "Weather")
def _snow(im, k, t, s, c):
    return _fall(im, k, t, s, count=300, speed=0.16, length=0, size=6, drift=0.02, shine=235)


@effect("sparks", "Sparks", "Weather")
def _sparks(im, k, t, s, c):
    h, w = im.shape[:2]
    r, layer = np.random.default_rng(9), np.zeros((h, w, 3), np.uint8)
    for _ in range(int(30 + 150 * k)):
        x0, y0, z = r.random(), r.random(), 0.3 + 0.7 * r.random()
        y, x = ((y0 - t * 0.28 * z) % 1.05) * h, (x0 + 0.03 * math.sin(t * 2 * z + x0 * 30)) * w
        cv2.circle(layer, (int(x), int(y)), max(1, round(3.4 * z * s)), (255, int(130 + 80 * z), 40), -1, cv2.LINE_AA)
    return cv2.add(im, cv2.addWeighted(layer, 1, cv2.GaussianBlur(layer, (0, 0), max(0.6, 5 * s)), 1.6, 0))


def apply(im: np.ndarray, fx: list[dict], t: float, scale: float) -> np.ndarray:
    for e in fx:
        if e["amount"] > 0:
            im = EFFECTS[e["type"]][2](im, e["amount"] / 100, float(t), max(0.2, scale), e.get("colour", ""))
    return im


# ------------------------------------------------------------------ an item comes and goes
#: key -> (label, only for words). What each does to (dx, dy, scale, angle, opacity, blur, show from the left, words one by one).
IN: dict[str, tuple[str, bool]] = {
    "fade": ("Fade", False), "slide_left": ("Slide from the right", False), "slide_right": ("Slide from the left", False), "slide_up": ("Slide up", False), "slide_down": ("Slide down", False),
    "zoom_in": ("Zoom in", False), "zoom_out": ("Zoom out", False), "pop": ("Pop", False), "drop": ("Drop and bounce", False), "spin": ("Spin", False), "swing": ("Swing", False), "blur": ("Out of the blur", False),
    "wipe": ("Wipe", False), "stretch": ("Stretch", False), "whip": ("Whip", False), "typewriter": ("Typewriter", True), "words_rise": ("Word by word, rising", True), "words_pop": ("Word by word, popping", True),
    "words_fade": ("Word by word, fading", True)}
LOOP: dict[str, str] = {"pulse": "Pulse", "float": "Float", "wiggle": "Wiggle", "spin": "Spin", "blink": "Blink", "heartbeat": "Heartbeat", "sway": "Sway", "shake": "Shake", "drift_in": "Slowly closer", "drift_out": "Slowly away"}


def pose(key: str, p: float) -> dict[str, float]:
    """The pose at ``p`` (0 = not there yet, 1 = in place)."""
    from .document import ease

    if key in _MORE["in"]:
        return effects_more.pose(key, p)
    e, o = ease(p, "out"), {"opacity": min(1.0, p * 2.5)}
    q = 1 - e
    return {"fade": {"opacity": p}, "slide_left": {"dx": 0.6 * q, **o}, "slide_right": {"dx": -0.6 * q, **o}, "slide_up": {"dy": 0.4 * q, **o}, "slide_down": {"dy": -0.4 * q, **o},
            "zoom_in": {"scale": 0.3 + 0.7 * e, **o}, "zoom_out": {"scale": 1 + 1.2 * q, **o}, "pop": {"scale": max(0.01, ease(p, "overshoot")), "opacity": min(1.0, p * 5)},
            "drop": {"dy": -0.6 * (1 - ease(p, "bounce")), "opacity": min(1.0, p * 6)}, "spin": {"angle": -360 * q, "scale": max(0.01, e), **o},
            "swing": {"angle": 32 * (1 - ease(p, "elastic")), "opacity": min(1.0, p * 5)}, "blur": {"blur": 26 * (1 - p), "opacity": p}, "wipe": {"show": e}, "stretch": {"wide": 1 + 2.4 * q, "opacity": p},
            "whip": {"dx": 1.3 * q, "smear": q, "opacity": min(1.0, p * 5)}, "typewriter": {"type": p}, "words_rise": {"rise": p}, "words_pop": {"grow": p}, "words_fade": {"each": p}}[key]


def loop_pose(key: str, t: float, period: float, length: float) -> dict[str, float]:
    if key in _MORE["loop"]:
        return effects_more.loop_pose(key, t, period)
    a = 2 * math.pi * t / max(0.05, period)
    beat = (t / max(0.05, period)) % 1
    return {"pulse": {"scale": 1 + 0.06 * math.sin(a)}, "float": {"dy": 0.012 * math.sin(a)}, "wiggle": {"angle": 5 * math.sin(a)}, "spin": {"angle": -360 * beat}, "blink": {"opacity": 1.0 if beat < 0.6 else 0.0},
            "heartbeat": {"scale": 1 + 0.12 * (math.exp(-((beat - 0.1) / 0.06) ** 2) + 0.7 * math.exp(-((beat - 0.32) / 0.07) ** 2))}, "sway": {"angle": 3 * math.sin(a), "dx": 0.01 * math.sin(a)},
            "shake": {"dx": 0.006 * math.sin(t * 57), "dy": 0.006 * math.sin(t * 71)}, "drift_in": {"scale": 1 + 0.14 * t / max(0.1, length)}, "drift_out": {"scale": 1.14 - 0.14 * t / max(0.1, length)}}[key]


# ------------------------------------------------------------------ from one clip to the next
TRANSITIONS: dict[str, tuple[str, str]] = {
    "dissolve": ("Dissolve", "Simple"), "black": ("Through black", "Simple"), "white": ("Through white", "Simple"), "blur": ("Blur", "Simple"), "flash": ("Flash", "Simple"),
    "slide_left": ("Slide left", "Slide"), "slide_right": ("Slide right", "Slide"), "slide_up": ("Slide up", "Slide"), "slide_down": ("Slide down", "Slide"),
    "push_left": ("Push left", "Slide"), "push_up": ("Push up", "Slide"), "whip": ("Whip pan", "Slide"),
    "wipe_left": ("Wipe left", "Wipe"), "wipe_right": ("Wipe right", "Wipe"), "wipe_down": ("Wipe down", "Wipe"), "circle": ("Circle", "Wipe"), "clock": ("Clock", "Wipe"), "doors": ("Doors", "Wipe"), "blinds": ("Blinds", "Wipe"),
    "diagonal": ("Diagonal", "Wipe"), "zoom_in": ("Zoom in", "Camera"), "zoom_out": ("Zoom out", "Camera"), "spin": ("Spin", "Camera"), "glitch": ("Glitch", "Digital"), "pixels": ("Pixels", "Digital"),
    "burn": ("Light burn", "Light")}


def transition(key: str, a: np.ndarray, b: np.ndarray, p: float, s: float = 1.0) -> np.ndarray:
    """``a`` turns into ``b``, both RGB uint8 of the same size (0.10.0)."""
    from .document import ease

    p = max(0.0, min(1.0, p))
    if key in _MORE["transitions"]:
        return effects_more.transition(key, a, b, p, s)
    h, w = a.shape[:2]
    e = ease(p, "smooth")
    if key == "dissolve":
        return _mix(a, b, p)
    if key in ("black", "white", "flash"):
        to = np.zeros_like(a) if key == "black" else np.full_like(a, 255)
        if key == "flash":
            return _mix(a, to, p * 4) if p < 0.25 else _mix(to, b, (p - 0.25) / 0.75)
        return _mix(a, to, p * 2) if p < 0.5 else _mix(to, b, p * 2 - 1)
    if key == "blur":
        k = max(0.3, 34 * s * math.sin(math.pi * p))
        return cv2.GaussianBlur(_mix(a, b, e), (0, 0), k)
    if key.startswith(("slide", "push")) or key == "whip":
        e = ease(p, "sharp")
        way = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}.get(key.split("_")[-1], (-1, 0))
        dx, dy = round(way[0] * w * e), round(way[1] * h * e)
        out = a.copy() if key.startswith("slide") else _paste(np.zeros_like(a), a, dx, dy)
        out = _paste(out, b, dx - way[0] * w, dy - way[1] * h)
        return cv2.blur(out, (max(1, int(110 * s * math.sin(math.pi * p))) | 1, 1)) if key == "whip" else out
    if key in ("zoom_in", "zoom_out", "spin"):
        out = p < 0.5
        q = ease(p * 2 if out else (1 - p) * 2, "in")
        angle = (90 * q if out else -90 * q) if key == "spin" else 0
        k = 1 + 1.4 * q if (key != "zoom_out") == out or key == "spin" else 1 / (1 + 0.9 * q)
        return _radial(_zoom(a if out else b, k, angle), min(1, 2 * q), 0, s, "")
    if key == "glitch":
        return _glitch(a if p < 0.5 else b, 0.4 + 0.6 * math.sin(math.pi * p), p * 9, s, "")
    if key == "pixels":
        return _pixelate(_mix(a, b, 1.0 if p > 0.5 else 0.0), math.sin(math.pi * p), 0, s, "")
    if key == "burn":
        glow = _leak(_mix(a, b, e), 1.0, p * 3, s, "")
        return _mix(_mix(a, b, e), np.clip(glow.astype(np.int16) + int(110 * math.sin(math.pi * p)), 0, 255).astype(np.uint8), math.sin(math.pi * p))
    y, x = np.mgrid[0:1:h * 1j, 0:1:w * 1j].astype(np.float32)
    front = {"wipe_left": 1 - x, "wipe_right": x, "wipe_down": y, "diagonal": (x + y) / 2, "doors": np.abs(x - 0.5) * 2, "blinds": (y * 8) % 1,
             "circle": np.hypot((x - 0.5) * w, (y - 0.5) * h) / (math.hypot(w, h) / 2), "clock": (np.arctan2(x - 0.5, 0.5 - y) / (2 * math.pi)) % 1}.get(key)
    if front is None:
        return _mix(a, b, p)
    soft = 0.02
    on = np.clip((e * (1 + soft) - front) / soft, 0, 1)[..., None]
    return (a * (1 - on) + b * on).astype(np.uint8)


def _paste(on: np.ndarray, im: np.ndarray, dx: int, dy: int) -> np.ndarray:
    h, w = on.shape[:2]
    x0, y0, x1, y1 = max(0, dx), max(0, dy), min(w, w + dx), min(h, h + dy)
    if x1 > x0 and y1 > y0:
        on[y0:y1, x0:x1] = im[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    return on


#: What was there before the second file added its own (0.12.0): the rest is drawn by it.
_OWN = {"in": set(IN), "loop": set(LOOP), "transitions": set(TRANSITIONS)}
from . import effects_more

_MORE = {"in": set(IN) - _OWN["in"], "loop": set(LOOP) - _OWN["loop"], "transitions": set(TRANSITIONS) - _OWN["transitions"]}
