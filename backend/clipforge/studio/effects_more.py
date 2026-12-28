"""More effects, transitions and movements (0.12.0). Our own code, like ``effects.py``, whose lists these are added to.

Everything that has to be worked out for every point of the picture is worked out on a smaller one and enlarged, so that a laptop without a
graphics card keeps up.
"""

from __future__ import annotations

import functools
import math

import cv2
import numpy as np

from .effects import (
    IN,
    LOOP,
    TRANSITIONS,
    _leak,
    _mix,
    _paste,
    _radial,
    _rgb_split,
    _rng,
    _shift,
    _tint,
    _zoom,
    effect,
)

F = np.float32


@functools.lru_cache(maxsize=6)
def _grid(h: int, w: int) -> tuple[np.ndarray, np.ndarray]:
    """x and y of every point, 0-1."""
    y, x = np.mgrid[0:h, 0:w].astype(F)
    return x / max(1, w - 1), y / max(1, h - 1)


def _add(im: np.ndarray, light: np.ndarray, k: float = 1.0) -> np.ndarray:
    """Light on the picture; ``light`` may be smaller."""
    if light.shape[:2] != im.shape[:2]:
        light = cv2.resize(light, (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR)
    return cv2.addWeighted(im, 1, light, k, 0)


def _small(im: np.ndarray, side: int) -> np.ndarray:
    k = side / max(im.shape[:2])
    return cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im


def _warp(im: np.ndarray, dx: np.ndarray, dy: np.ndarray) -> np.ndarray:
    """Every point taken from (dx, dy) away; both given in points of ``im`` on a grid that may be smaller."""
    h, w = im.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(F)
    if dx.shape != (h, w):
        dx, dy = (cv2.resize(d.astype(F), (w, h), interpolation=cv2.INTER_LINEAR) for d in (dx, dy))
    return cv2.remap(im, x + dx.astype(F), y + dy.astype(F), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def _clouds(h: int, w: int, t: float, seed: int = 5, side: int = 7) -> np.ndarray:
    """Soft moving clouds, 0-1."""
    r = np.random.default_rng(seed)
    out = np.zeros((h, w), F)
    for n, strong in ((side, 0.6), (side * 2, 0.28), (side * 4, 0.12)):
        field = r.random((n + 2, n * 3 + 2)).astype(F)
        at = (t * 0.35 * (1 + n / 20)) % (n * 2)
        x, y = np.meshgrid(np.linspace(at, at + n, w, dtype=F), np.linspace(0, n, h, dtype=F))
        out += strong * cv2.remap(field, x, y, cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101)
    return np.clip(out, 0, 1)


def _parts(t: float, n: int, seed: int, *, up: float = 0.0, side: float = 0.0, wave: float = 0.02) -> list[tuple[float, float, float, float]]:
    """``n`` things that move over the picture for ever: (x, y, a number of their own 0-1, how far they have turned)."""
    r = np.random.default_rng(seed)
    a = r.random((n, 5))
    out = []
    for x, y, own, speed, turn in a:
        v = 0.6 + 0.8 * speed
        out.append((float((x + side * t * v + wave * math.sin(t * 1.7 + 7 * own)) % 1.2 - 0.1), float((y - up * t * v) % 1.2 - 0.1), float(own), float(turn * 6.28 + t * (1 + 2 * speed))))
    return out


# ---- digital
@effect("hologram", "Hologram", "Digital")
def _hologram(im, k, t, s, c):
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(F)
    lines = 0.78 + 0.22 * np.sin(np.arange(im.shape[0], dtype=F) / max(1.2, 2.2 * s) - t * 14)[:, None]
    blue = np.clip(g[..., None] * lines[..., None] * np.array([0.35, 0.95, 1.25], F) + np.array([0, 18, 34], F), 0, 255).astype(np.uint8)
    out = _mix(im, blue, min(1.0, 0.35 + 0.65 * k))
    y = int((t * 0.45 % 1.2) * im.shape[0])
    out[max(0, y - int(10 * s)):y] = np.clip(out[max(0, y - int(10 * s)):y].astype(np.int16) + 45, 0, 255)
    return _rgb_split(out, k * 0.25, t, s, c)


@effect("night_vision", "Night vision", "Digital")
def _night(im, k, t, s, c):
    g = cv2.createCLAHE(3.0, (6, 6)).apply(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY))
    h, w = g.shape
    noise = cv2.resize((_rng(t, 24).random((max(2, h // 3), max(2, w // 3))) * 60).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    g = cv2.add(g, noise).astype(F)
    x, y = _grid(h, w)
    g *= np.clip(1.25 - 1.5 * np.hypot(x - 0.5, y - 0.5), 0.05, 1)
    return _mix(im, np.clip(g[..., None] * np.array([0.25, 1.1, 0.35], F), 0, 255).astype(np.uint8), k)


@effect("thermal", "Heat camera", "Digital")
def _thermal(im, k, t, s, c):
    g = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), (0, 0), max(0.6, 3 * s))
    return _mix(im, cv2.cvtColor(cv2.applyColorMap(g, cv2.COLORMAP_JET), cv2.COLOR_BGR2RGB), k)


@effect("signal", "Lost signal", "Digital")
def _signal(im, k, t, s, c):
    h, w = im.shape[:2]
    r = _rng(t, 15)
    line = cv2.resize((r.random((max(4, h // 14), 1)) ** 4).astype(F), (1, h), interpolation=cv2.INTER_LINEAR)[:, 0]
    out = _warp(im, np.repeat((line * 0.22 * k * w * (1 if r.random() < 0.5 else -1))[:, None], 2, 1), np.zeros((h, 2), F))
    snow = cv2.resize((r.random((max(2, h // 3), max(2, w // 3))) * 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
    return _mix(out, cv2.cvtColor(snow, cv2.COLOR_GRAY2RGB), 0.45 * k * (0.5 + 0.5 * float(r.random())))


@effect("blocks", "Broken blocks", "Digital")
def _blocks(im, k, t, s, c):
    h, w = im.shape[:2]
    r, out, n = _rng(t, 9), im.copy(), max(6, int(46 * s))
    for _ in range(int(6 + 46 * k)):
        bw, bh = int(n * (1 + 3 * r.random())), int(n * (0.5 + r.random()))
        if bw >= w or bh >= h:
            continue
        x, y, u, v = int(r.integers(0, w - bw)), int(r.integers(0, h - bh)), int(r.integers(0, w - bw)), int(r.integers(0, h - bh))
        out[y:y + bh, x:x + bw] = im[v:v + bh, u:u + bw] if r.random() < 0.7 else 255 - im[y:y + bh, x:x + bw]
    return out


@effect("camera_view", "Camera screen", "Digital")
def _viewfinder(im, k, t, s, c):
    out, (h, w) = im.copy(), im.shape[:2]
    line, m, arm = max(1, round(3 * s)), int(0.06 * min(h, w)), int(0.09 * min(h, w))
    white = (255, 255, 255)
    for x, y, dx, dy in ((m, m, 1, 1), (w - m, m, -1, 1), (m, h - m, 1, -1), (w - m, h - m, -1, -1)):
        cv2.line(out, (x, y), (x + dx * arm, y), white, line, cv2.LINE_AA)
        cv2.line(out, (x, y), (x, y + dy * arm), white, line, cv2.LINE_AA)
    a = arm // 3
    cv2.line(out, (w // 2 - a, h // 2), (w // 2 + a, h // 2), white, line, cv2.LINE_AA)
    cv2.line(out, (w // 2, h // 2 - a), (w // 2, h // 2 + a), white, line, cv2.LINE_AA)
    big = 1.1 * s
    if t % 1.2 < 0.75:
        cv2.circle(out, (m + int(26 * s), m + int(38 * s)), max(2, int(11 * s)), (235, 40, 40), -1, cv2.LINE_AA)
    cv2.putText(out, "REC", (m + int(46 * s), m + int(50 * s)), cv2.FONT_HERSHEY_SIMPLEX, big, white, line, cv2.LINE_AA)
    clock = f"{int(t // 3600):02d}:{int(t // 60 % 60):02d}:{int(t % 60):02d}"
    wide = cv2.getTextSize(clock, cv2.FONT_HERSHEY_SIMPLEX, big, line)[0][0]
    cv2.putText(out, clock, (w - m - wide - int(14 * s), m + int(50 * s)), cv2.FONT_HERSHEY_SIMPLEX, big, white, line, cv2.LINE_AA)
    return _mix(im, out, min(1.0, 0.4 + 0.6 * k))


# ---- retro
@effect("old_tv", "Old television", "Retro")
def _old_tv(im, k, t, s, c):
    h, w = im.shape[:2]
    sh, sw = max(8, h // 8), max(8, w // 8)
    x, y = _grid(sh, sw)
    x, y = x * 2 - 1, y * 2 - 1
    bend = 0.16 * k
    dx, dy = x * (y * y) * bend * w / 2, y * (x * x) * bend * h / 2
    out = _warp(im, dx, dy).astype(F)
    step = max(2, round(3 * s))
    out *= (1 - 0.28 * k * ((np.arange(h) // step) % 2))[:, None, None].astype(F)
    out *= 1 + 0.03 * k * math.sin(t * 53)
    edge = np.clip((1.06 - np.maximum(np.abs(x) * (1 + bend * y * y), np.abs(y) * (1 + bend * x * x))) * 14, 0, 1) * np.clip(1.25 - 0.5 * np.hypot(x, y), 0, 1)
    out *= cv2.resize((1 - k + k * edge).astype(F), (w, h))[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


@effect("super8", "Super 8 film", "Retro")
def _super8(im, k, t, s, c):
    r = _rng(t, 16)
    out = _zoom(im, 1 + 0.02 * k, 0, float(r.normal(0, 2.4 * k * s)), float(r.normal(0, 3.2 * k * s))).astype(F)
    out = out * (1 + 0.09 * k * float(r.normal())) * np.array([1 + 0.14 * k, 1 + 0.03 * k, 1 - 0.2 * k], F) + 10 * k
    h, w = im.shape[:2]
    x, y = _grid(max(8, h // 8), max(8, w // 8))
    d = np.hypot(np.maximum(np.abs(x - 0.5) - 0.4, 0) / 0.1, np.maximum(np.abs(y - 0.5) - 0.4, 0) / 0.1)
    out *= cv2.resize((1 - k * np.clip((d - 0.75) * 4, 0, 1)).astype(F), (w, h))[..., None]
    out = np.clip(out, 0, 255).astype(np.uint8)
    for _ in range(int(r.integers(0, 2 + int(5 * k)))):
        cv2.circle(out, (int(r.integers(0, w)), int(r.integers(0, h))), max(1, int(r.integers(1, 5) * s)), (20, 14, 10) if r.random() < 0.6 else (235, 225, 200), -1, cv2.LINE_AA)
    return out


@effect("newspaper", "Newspaper", "Retro")
def _newspaper(im, k, t, s, c):
    h, w = im.shape[:2]
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(F) / 255
    n = max(3.0, (4 + 7 * k) * s)
    y, x = np.mgrid[0:h, 0:w].astype(F)
    a, b = (x + y) * math.pi / n, (x - y) * math.pi / n
    dots = 0.5 + 0.25 * (np.cos(a) + np.cos(b))
    ink = np.clip((g - dots) * 5 + 0.5, 0, 1)[..., None]
    return np.clip(ink * np.array([240, 232, 212], F) + (1 - ink) * np.array([34, 30, 28], F), 0, 255).astype(np.uint8)


@effect("stop_motion", "Paper, stop motion", "Retro")
def _stop(im, k, t, s, c):
    r = _rng(t, 8)
    out = _zoom(im, 1.012, float(r.normal(0, 0.5 * k)), float(r.normal(0, 3 * k * s)), float(r.normal(0, 3 * k * s)))
    h, w = im.shape[:2]
    paper = cv2.resize(r.normal(0, 1, (max(4, h // 5), max(4, w // 5))).astype(F), (w, h), interpolation=cv2.INTER_CUBIC)
    fold = _clouds(max(4, h // 16), max(4, w // 16), int(t * 8) * 3.1, 11, 5)
    light = 1 + k * (0.05 * paper + 0.35 * (cv2.resize(fold, (w, h)) - 0.5))
    return np.clip(out * light[..., None], 0, 255).astype(np.uint8)


# ---- light
@effect("dream", "Dream glow", "Light")
def _dream(im, k, t, s, c):
    small = cv2.GaussianBlur(_small(im, 480), (0, 0), 14)
    soft = cv2.resize(small, (im.shape[1], im.shape[0]))
    bright = 255 - cv2.multiply(255 - im, 255 - soft, scale=1 / 255)
    return _mix(im, bright, 0.25 + 0.6 * k)


@effect("flare", "Lens flare", "Light")
def _flare(im, k, t, s, c):
    h, w = im.shape[:2]
    sh, sw = max(8, h // 4), max(8, w // 4)
    x, y = _grid(sh, sw)
    r = w / h
    lx, ly = 0.5 + 0.55 * math.sin(t * 0.35 + 0.8), 0.24 + 0.05 * math.sin(t * 0.9)
    d = np.hypot((x - lx) * r, y - ly)
    light = np.exp(-(d / 0.09) ** 2)[..., None] * np.array([255, 236, 205], F) + (0.5 * np.exp(-(d / 0.3) ** 2))[..., None] * np.array([255, 150, 70], F)
    light += (np.exp(-np.abs(y - ly) / 0.006) * np.exp(-np.abs(x - lx) / 0.35))[..., None] * np.array([90, 150, 255], F)
    for at, size, tint in ((0.5, 0.05, (90, 200, 140)), (0.85, 0.09, (120, 90, 220)), (1.35, 0.04, (240, 140, 80)), (1.7, 0.13, (60, 110, 190))):
        px, py = lx + (0.5 - lx) * at, ly + (0.5 - ly) * at
        e = np.hypot((x - px) * r, y - py)
        light += (0.35 * np.clip((size - e) * 60, 0, 1) * (0.4 + 0.6 * np.clip(e / size, 0, 1)))[..., None] * np.array(tint, F)
    return _add(im, np.clip(light, 0, 255).astype(np.uint8), k)


@effect("disco", "Disco lights", "Light")
def _disco(im, k, t, s, c):
    h, w = im.shape[:2]
    x, y = _grid(max(8, h // 8), max(8, w // 8))
    out = np.zeros((*x.shape, 3), F)
    for n, tint in enumerate(((255, 40, 120), (40, 120, 255), (255, 190, 30), (80, 255, 140))):
        a = math.sin(t * (1.1 + 0.3 * n) + n * 1.7) * 0.9
        px = 0.15 + 0.23 * n
        along = (x - px) * math.cos(a) * w / h - y * math.sin(a)
        out += (np.exp(-(along / (0.05 + 0.13 * y)) ** 2) * (1 - 0.6 * y))[..., None] * np.array(tint, F)
    return _add(_mix(im, (im * 0.55).astype(np.uint8), k), np.clip(out, 0, 255).astype(np.uint8), 0.75 * k)


@effect("flashes", "Camera flashes", "Light")
def _flashes(im, k, t, s, c):
    r = np.random.default_rng(int(t * 5) * 31 + 7)
    if r.random() > 0.3 + 0.4 * k:
        return im
    h, w = im.shape[:2]
    x, y = _grid(max(8, h // 8), max(8, w // 8))
    d = np.hypot((x - r.random()) * w / h, y - r.random() * 0.8)
    fade = max(0.0, 1 - (t * 5 % 1) * 1.6)
    return _add(im, np.clip(255 * (np.exp(-(d / 0.16) ** 2) + 0.35)[..., None].repeat(3, 2) * fade, 0, 255).astype(np.uint8), k)


@effect("lightning", "Lightning", "Light")
def _lightning(im, k, t, s, c):
    n = int(t / 1.4)
    r, at = np.random.default_rng(n * 97 + 3), t % 1.4
    dark = (im * (1 - 0.35 * k)).astype(np.uint8)
    if at > 0.42 or 0.12 < at < 0.17:
        return dark
    h, w = im.shape[:2]
    bolt, x, y = np.zeros((h, w), np.uint8), w * (0.2 + 0.6 * r.random()), 0.0
    while y < h * 0.8:
        nx, ny = x + float(r.normal(0, 0.05)) * w, y + h * (0.02 + 0.04 * r.random())
        cv2.line(bolt, (int(x), int(y)), (int(nx), int(ny)), 255, max(1, round(5 * s)), cv2.LINE_AA)
        if r.random() < 0.25:
            cv2.line(bolt, (int(nx), int(ny)), (int(nx + float(r.normal(0, 0.14)) * w), int(ny + 0.1 * h)), 150, max(1, round(2 * s)), cv2.LINE_AA)
        x, y = nx, ny
    glow = cv2.resize(cv2.GaussianBlur(cv2.resize(bolt, (max(2, w // 6), max(2, h // 6)), interpolation=cv2.INTER_AREA), (0, 0), max(1.0, 7 * s)), (w, h))
    fade = 1 - at / 0.42
    light = np.clip((bolt[..., None].astype(F) + glow[..., None].astype(F) * 2.2 * np.array([0.6, 0.7, 1], F) + 46) * fade, 0, 255).astype(np.uint8)
    return _add(dark, light, k)


@effect("glitter", "Glitter on bright spots", "Light")
def _glitter(im, k, t, s, c):
    h, w = im.shape[:2]
    step = max(6, int(20 * s))
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    small = cv2.resize(g, (max(2, w // step), max(2, h // step)), interpolation=cv2.INTER_AREA)
    ys, xs = np.nonzero(small > min(225, max(110, float(np.percentile(small, 88)))))
    light = np.zeros_like(im)
    r = np.random.default_rng(5)
    for i in r.permutation(len(xs))[: int(20 + 90 * k)]:
        own = (int(xs[i]) * 37 + int(ys[i]) * 91) % 100 / 100
        a = max(0.0, math.sin(t * (3 + 3 * own) + own * 40)) ** 4
        if a < 0.08:
            continue
        x, y, n = int((xs[i] + own) * step), int((ys[i] + 1 - own) * step), max(2, int((8 + 26 * own) * s * a))
        v = (int(255 * a),) * 3
        cv2.line(light, (x - n, y), (x + n, y), v, max(1, round(1.6 * s)), cv2.LINE_AA)
        cv2.line(light, (x, y - n), (x, y + n), v, max(1, round(1.6 * s)), cv2.LINE_AA)
        cv2.circle(light, (x, y), max(1, n // 5), v, -1, cv2.LINE_AA)
    return _add(im, light)


# ---- camera
@effect("punch", "Punch zoom", "Camera")
def _punch(im, k, t, s, c):
    a = math.exp(-(t % 0.5) * 9)
    return _radial(_zoom(im, 1 + 0.28 * k * a), 0.5 * k * a, t, s, c) if a > 0.04 else im


@effect("quake", "Earthquake", "Camera")
def _quake(im, k, t, s, c):
    r = _rng(t, 30)
    d = (18 + 60 * k) * s
    return _zoom(im, 1.03 + 0.1 * k, float(r.normal(0, 1.6 * k)), float(r.uniform(-d, d)), float(r.uniform(-d, d)))


@effect("handheld", "Held by hand", "Camera")
def _handheld(im, k, t, s, c):
    dx, dy = (12 + 26 * k) * s * (math.sin(t * 1.3) + 0.5 * math.sin(t * 2.9 + 1)) / 1.5, (10 + 22 * k) * s * (math.sin(t * 1.7 + 2) + 0.5 * math.sin(t * 3.7)) / 1.5
    return _zoom(im, 1.04 + 0.06 * k, 0.9 * k * math.sin(t * 0.9), dx, dy)


@effect("focus", "Looks for focus", "Camera")
def _focus(im, k, t, s, c):
    a = (0.5 + 0.5 * math.sin(t * 2.6)) ** 2
    blur = 26 * k * a * s
    return cv2.GaussianBlur(_zoom(im, 1 + 0.03 * a), (0, 0), blur) if blur > 0.4 else im


@effect("spin_blur", "Turning blur", "Camera")
def _spin_blur(im, k, t, s, c):
    out = im.astype(F)
    for n in range(1, 6):
        out += _zoom(im, 1, (2 + 14 * k) * n / 5 * 0.6)
        out += _zoom(im, 1, -(2 + 14 * k) * n / 5 * 0.6)
    x, y = _grid(max(8, im.shape[0] // 8), max(8, im.shape[1] // 8))
    clear = cv2.resize(np.clip(1.5 - 4 * np.hypot(x - 0.5, y - 0.45), 0, 1).astype(F), (im.shape[1], im.shape[0]))[..., None]
    return np.clip(im * clear + out / 11 * (1 - clear), 0, 255).astype(np.uint8)


@effect("bars", "Cinema bars", "Camera")
def _bars(im, k, t, s, c):
    out, n = im.copy(), int(im.shape[0] * (0.03 + 0.14 * k))
    out[:n] = 0
    out[im.shape[0] - n:] = 0
    return out


# ---- shape
def _tiles(im: np.ndarray, across: int, down: int) -> np.ndarray:
    h, w = im.shape[:2]
    out = np.empty_like(im)
    xs, ys = [round(w * i / across) for i in range(across + 1)], [round(h * i / down) for i in range(down + 1)]
    for a in range(across):
        for b in range(down):
            tw, th = xs[a + 1] - xs[a], ys[b + 1] - ys[b]
            k = max(tw / w, th / h)  # every tile is filled, nothing is stretched
            part = cv2.resize(im, (max(tw, math.ceil(w * k)), max(th, math.ceil(h * k))), interpolation=cv2.INTER_AREA)
            x, y = (part.shape[1] - tw) // 2, (part.shape[0] - th) // 2
            out[ys[b]:ys[b + 1], xs[a]:xs[a + 1]] = part[y:y + th, x:x + tw]
    return out


@effect("three", "Three on top of each other", "Shape")
def _three(im, k, t, s, c):
    return _mix(im, _tiles(im, 1, 3) if im.shape[0] >= im.shape[1] else _tiles(im, 3, 1), 1 if k > 0.05 else k * 20)


@effect("four", "Four at once", "Shape")
def _four(im, k, t, s, c):
    n = 2 if k < 0.7 else 3
    return _tiles(im, n, n)


@effect("ripple", "Water ripple", "Shape")
def _ripple(im, k, t, s, c):
    h, w = im.shape[:2]
    x, y = _grid(max(8, h // 6), max(8, w // 6))
    x, y = (x - 0.5) * w, (y - 0.5) * h
    d = np.hypot(x, y) + 1e-3
    a = (4 + 18 * k) * min(1, k * 8) * s * np.sin(d / (26 * s) - t * 7) * np.clip(1.2 - d / (0.62 * max(w, h)), 0, 1)
    return _warp(im, x / d * a, y / d * a)


@effect("swirl", "Swirl", "Shape")
def _swirl(im, k, t, s, c):
    h, w = im.shape[:2]
    x, y = _grid(max(8, h // 6), max(8, w // 6))
    x, y = (x - 0.5) * w, (y - 0.5) * h
    a = 3.2 * k * math.sin(t * 0.9) * np.clip(1 - np.hypot(x, y) / (0.6 * min(w, h)), 0, 1) ** 2
    return _warp(im, x * np.cos(a) - y * np.sin(a) - x, x * np.sin(a) + y * np.cos(a) - y)


@effect("glass", "Ribbed glass", "Shape")
def _glass(im, k, t, s, c):
    h, w = im.shape[:2]
    n = max(8.0, (24 + 60 * k) * s)
    at = (np.arange(w, dtype=F) % n) / n - 0.5
    out = cv2.remap(im, np.repeat((np.arange(w, dtype=F) - at * n * 1.6 * k)[None], h, 0), np.repeat(np.arange(h, dtype=F)[:, None], w, 1), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
    return np.clip(out * (1 + 0.16 * k * np.cos(at * 6.28))[None, :, None], 0, 255).astype(np.uint8)


@effect("shards", "Broken glass", "Shape")
def _shards(im, k, t, s, c):
    h, w = im.shape[:2]
    cells, edge, r = _cells(max(8, h // 4), max(8, w // 4), 34)
    move = r * (30 + 110 * k) * s
    dx, dy = move[cells, 0], move[cells, 1]
    out = cv2.remap(im, cv2.resize(dx, (w, h), interpolation=cv2.INTER_NEAREST) + np.arange(w, dtype=F)[None], cv2.resize(dy, (w, h), interpolation=cv2.INTER_NEAREST) + np.arange(h, dtype=F)[:, None], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
    return _add(out, (cv2.resize(edge, (w, h))[..., None].repeat(3, 2) * 200).astype(np.uint8), 0.4 + 0.6 * k)


@functools.lru_cache(maxsize=4)
def _cells(h: int, w: int, n: int, seed: int = 3) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The picture in ``n`` cells round points: (which cell, the edges 0-1, a direction for each)."""
    r = np.random.default_rng(seed)
    pts = r.random((n, 2)) * (w, h)
    y, x = np.mgrid[0:h, 0:w].astype(F)
    d = np.stack([np.hypot(x - px, y - py) for px, py in pts])
    two = np.partition(d, 1, axis=0)[:2]
    return d.argmin(0), np.clip(1.6 - (two[1] - two[0]) * 0.9, 0, 1).astype(F), r.normal(0, 0.5, (n, 2)).astype(F)


@effect("prism", "Prism", "Shape")
def _prism(im, k, t, s, c):
    out = im.astype(F) * 0.5
    for n, tint in enumerate(((1.0, 0.35, 0.35), (0.35, 1.0, 0.45), (0.4, 0.5, 1.0))):
        a = t * 0.7 + n * 2.09
        out += _shift(im, int(70 * k * s * math.cos(a)), int(70 * k * s * math.sin(a))).astype(F) * np.array(tint, F) * 0.36
    return np.clip(out, 0, 255).astype(np.uint8)


# ---- art
@effect("oil", "Oil painting", "Art")
def _oil(im, k, t, s, c):
    small = _small(im, 640)
    r = max(2, round(2 + 5 * k))
    lab = small
    for _ in range(2):  # flat patches with clear edges
        lab = cv2.bilateralFilter(lab, r * 2 + 1, 60, r * 2)
    lab = cv2.medianBlur(lab, r | 1)
    g = cv2.cvtColor(lab, cv2.COLOR_RGB2GRAY).astype(F)
    relief = cv2.GaussianBlur(cv2.Sobel(g, cv2.CV_32F, 1, 1), (0, 0), 1) * 0.35
    out = np.clip(lab * 1.04 + relief[..., None], 0, 255).astype(np.uint8)
    return _mix(im, cv2.resize(out, (im.shape[1], im.shape[0]), interpolation=cv2.INTER_CUBIC), min(1.0, 0.4 + 0.7 * k))


@effect("watercolour", "Watercolour", "Art")
def _water(im, k, t, s, c):
    small = _small(im, 640)
    flat = cv2.edgePreservingFilter(small, flags=1, sigma_s=30, sigma_r=0.4).astype(F)
    g = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    edge = cv2.GaussianBlur(np.abs(cv2.Laplacian(cv2.GaussianBlur(g, (0, 0), 1.6), cv2.CV_32F, ksize=3)), (0, 0), 0.9)
    stain = _clouds(max(4, small.shape[0] // 6), max(4, small.shape[1] // 6), 0, 8, 6)
    paper = 0.88 + 0.2 * cv2.resize(stain, (small.shape[1], small.shape[0]))
    out = 255 - (255 - flat) * 0.7
    out = np.clip(out * paper[..., None] * 1.1 - np.minimum(edge, 22)[..., None] * 2.4, 0, 255).astype(np.uint8)
    return _mix(im, cv2.resize(out, (im.shape[1], im.shape[0]), interpolation=cv2.INTER_CUBIC), min(1.0, 0.4 + 0.7 * k))


@effect("pencil", "Coloured pencil", "Art")
def _pencil(im, k, t, s, c):
    g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY)
    soft = cv2.resize(cv2.GaussianBlur(_small(255 - g, 720), (0, 0), 7), (im.shape[1], im.shape[0]))
    lines = cv2.divide(g, 255 - soft, scale=256)
    y, x = np.mgrid[0:im.shape[0], 0:im.shape[1]].astype(F)
    stroke = 0.93 + 0.07 * np.sin((x + y * 0.8) / max(0.9, 1.7 * s))
    out = lines[..., None].astype(F) / 255 * (255 - (255 - im.astype(F)) * 0.75) * stroke[..., None]
    return _mix(im, np.clip(out, 0, 255).astype(np.uint8), min(1.0, 0.4 + 0.6 * k))


@effect("pop_art", "Pop art, four colours", "Art")
def _pop_art(im, k, t, s, c):
    four = _tiles(im, 2, 2)
    g = cv2.cvtColor(four, cv2.COLOR_RGB2GRAY)
    h, w = g.shape
    level = np.clip((g.astype(np.int16) - 40) // 60, 0, 3)
    sets = (((40, 0, 90), (230, 0, 120), (255, 140, 0), (255, 240, 80)), ((0, 40, 90), (0, 130, 200), (90, 230, 200), (255, 255, 200)),
            ((70, 0, 30), (220, 30, 40), (255, 150, 170), (255, 240, 230)), ((10, 60, 20), (30, 160, 70), (190, 230, 40), (255, 255, 210)))
    out = np.empty_like(four)
    for n, tones in enumerate(sets):
        a, b = slice(h // 2 * (n // 2), h if n // 2 else h // 2), slice(w // 2 * (n % 2), w if n % 2 else w // 2)
        out[a, b] = np.array(tones, np.uint8)[level[a, b]]
    return _mix(four, out, k)


@effect("mosaic", "Mosaic stones", "Art")
def _mosaic(im, k, t, s, c):
    h, w = im.shape[:2]
    n = max(5, round((10 + 26 * k) * s))
    small = cv2.resize(im, (max(1, w // n), max(1, h // n)), interpolation=cv2.INTER_AREA)
    out = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST).astype(F)
    gx, gy = (np.arange(w) * small.shape[1] / w) % 1, (np.arange(h) * small.shape[0] / h) % 1
    line = np.minimum(np.minimum(gx, 1 - gx)[None], np.minimum(gy, 1 - gy)[:, None])
    shine = 1.08 - 0.16 * (gx[None] + gy[:, None]) / 2
    return np.clip(out * (np.clip(line * 9, 0.25, 1) * shine)[..., None], 0, 255).astype(np.uint8)


@effect("letters", "Made of letters", "Art")
def _letters(im, k, t, s, c):
    h, w = im.shape[:2]
    n = max(7, round((11 + 13 * k) * s))
    rows, cols = max(1, h // n), max(1, w // n)
    small = cv2.resize(im, (cols, rows), interpolation=cv2.INTER_AREA)
    level = np.clip(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY).astype(int) * 10 // 256, 0, 9)
    out = _signs(n)[level].transpose(0, 2, 1, 3).reshape(rows * n, cols * n)
    tint = cv2.resize(cv2.convertScaleAbs(small, alpha=1.4, beta=60), (cols * n, rows * n), interpolation=cv2.INTER_NEAREST)
    done = (tint * (out[..., None].astype(F) / 255)).astype(np.uint8)
    return cv2.resize(done, (w, h), interpolation=cv2.INTER_LINEAR) if done.shape[:2] != (h, w) else done


@functools.lru_cache(maxsize=8)
def _signs(n: int) -> np.ndarray:
    big = 40
    out = np.zeros((10, big, big), np.uint8)
    for i, sign in enumerate(" .:-=+*#%@"):
        (sw, sh), _ = cv2.getTextSize(sign, cv2.FONT_HERSHEY_SIMPLEX, 1.25, 3)
        cv2.putText(out[i], sign, ((big - sw) // 2, (big + min(sh, 28)) // 2), cv2.FONT_HERSHEY_SIMPLEX, 1.25, 255, 3, cv2.LINE_AA)
    return np.stack([cv2.resize(o, (n, n), interpolation=cv2.INTER_AREA) for o in out])


@effect("emboss", "Stamped in metal", "Art")
def _emboss(im, k, t, s, c):
    g = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), (0, 0), max(0.5, 1.1 * s)).astype(F)
    d = max(1, round(2 * s))
    out = np.clip(128 + (g - np.roll(g, (-d, -d), (0, 1))) * (1.5 + 3 * k), 0, 255)
    return _mix(im, np.clip(out[..., None] * np.array([1.0, 0.97, 0.9], F), 0, 255).astype(np.uint8), min(1, 0.4 + 0.6 * k))


# ---- colour
@effect("one_colour", "One colour stays", "Colour")
def _one(im, k, t, s, c):
    want = cv2.cvtColor(np.uint8([[_tint(c if len(c) >= 7 else "#E11D2E")]]), cv2.COLOR_RGB2HSV)[0, 0]
    hsv = cv2.cvtColor(im, cv2.COLOR_RGB2HSV).astype(np.int16)
    d = np.abs(hsv[..., 0] - int(want[0]))
    keep = np.clip((22 - np.minimum(d, 180 - d)) / 8, 0, 1) * np.clip((hsv[..., 1] - 60) / 40, 0, 1)
    grey = cv2.cvtColor(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), cv2.COLOR_GRAY2RGB)
    keep = (1 - k * (1 - cv2.GaussianBlur(keep.astype(F), (0, 0), max(0.6, 1.5 * s))))[..., None]
    return np.clip(im * keep + grey * (1 - keep), 0, 255).astype(np.uint8)


@effect("rainbow", "Colours run round", "Colour")
def _rainbow(im, k, t, s, c):
    hsv = cv2.cvtColor(im, cv2.COLOR_RGB2HSV)
    turn = np.array([(i + int(t * 60)) % 180 for i in range(256)], np.uint8)
    hsv[..., 0] = cv2.LUT(hsv[..., 0], turn)
    return _mix(im, cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB), k)


@effect("neon_edges", "Neon outlines", "Colour")
def _neon(im, k, t, s, c):
    g = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), (0, 0), max(0.6, 1.4 * s))
    e = np.hypot(cv2.Sobel(g, cv2.CV_32F, 1, 0), cv2.Sobel(g, cv2.CV_32F, 0, 1))
    e = np.clip(e * 1.7 - 26, 0, 255).astype(np.uint8)
    glow = cv2.resize(cv2.GaussianBlur(_small(e, 480), (0, 0), 5), (im.shape[1], im.shape[0]))
    x, y = _grid(*im.shape[:2])
    hue = ((x * 60 + y * 70 + t * 40) % 180).astype(np.uint8)
    tint = cv2.cvtColor(np.dstack([hue, np.full_like(hue, 210), np.full_like(hue, 255)]), cv2.COLOR_HSV2RGB)
    light = (tint * (cv2.addWeighted(e, 1, glow, 1.3, 0)[..., None].astype(F) / 255)).astype(np.uint8)
    return _add((im * (1 - 0.85 * k)).astype(np.uint8), light, 0.3 + 0.7 * k)


# ---- in the air
@effect("fog", "Fog", "Weather")
def _fog(im, k, t, s, c):
    h, w = im.shape[:2]
    a = _clouds(max(4, h // 12), max(4, w // 12), t, 21, 4)
    a = np.clip((a - 0.25) * 1.5, 0, 1) * np.linspace(0.55, 1.1, a.shape[0], dtype=F)[:, None]
    a = cv2.resize(np.clip(a * 0.95 * k, 0, 1).astype(F), (w, h))[..., None]
    return np.clip(im * (1 - a) + 226 * a, 0, 255).astype(np.uint8)


def _pieces(im: np.ndarray, spots: list[tuple[float, float, float, float]], draw, k: float) -> np.ndarray:
    out = im.copy()
    h, w = im.shape[:2]
    for x, y, own, turn in spots:
        draw(out, x * w, y * h, own, turn)
    return _mix(im, out, min(1.0, 0.5 + 0.5 * k))


_BRIGHT = ((255, 71, 87), (255, 200, 40), (46, 213, 115), (30, 144, 255), (165, 94, 234), (255, 127, 80), (255, 255, 255))


@effect("confetti", "Confetti", "Weather")
def _confetti(im, k, t, s, c):
    def one(out, x, y, own, turn):
        a, b = (7 + 9 * own) * s, (12 + 10 * own) * s * abs(math.cos(turn * 1.6)) + 1
        box = cv2.boxPoints(((x, y), (a * 2, b), math.degrees(turn)))
        cv2.fillConvexPoly(out, (box * 8).astype(np.int32), _BRIGHT[int(own * 97) % len(_BRIGHT)], cv2.LINE_AA, 3)
    return _pieces(im, _parts(t, int(30 + 150 * k), 4, up=-0.3, wave=0.03), one, k)


@functools.lru_cache(maxsize=2)
def _heart_line() -> np.ndarray:
    a = np.linspace(0, 2 * math.pi, 28)
    return np.stack([16 * np.sin(a) ** 3, -(13 * np.cos(a) - 5 * np.cos(2 * a) - 2 * np.cos(3 * a) - np.cos(4 * a))], 1) / 16


def _flat(out: np.ndarray, pts: np.ndarray, x: float, y: float, size: float, turn: float, colour) -> None:
    cos, sin = math.cos(turn), math.sin(turn)
    p = pts @ np.array([[cos, sin], [-sin, cos]]) * size + (x, y)
    cv2.fillPoly(out, [(p * 8).astype(np.int32)], colour, cv2.LINE_AA, 3)


@effect("hearts", "Hearts", "Weather")
def _hearts(im, k, t, s, c):
    def one(out, x, y, own, turn):
        _flat(out, _heart_line(), x, y, (12 + 26 * own) * s, 0.35 * math.sin(turn), ((255, 60, 100), (255, 120, 150), (230, 30, 70))[int(own * 31) % 3])
    return _pieces(im, _parts(t, int(10 + 40 * k), 6, up=0.16, wave=0.04), one, k)


@effect("petals", "Flower petals", "Weather")
def _petals(im, k, t, s, c):
    def one(out, x, y, own, turn):
        size = (9 + 13 * own) * s
        cv2.ellipse(out, (int(x), int(y)), (max(1, int(size)), max(1, int(size * (0.25 + 0.4 * abs(math.sin(turn)))))), math.degrees(turn), 0, 360, ((255, 183, 206), (255, 209, 220), (248, 150, 180))[int(own * 31) % 3], -1, cv2.LINE_AA)
    return _pieces(im, _parts(t, int(14 + 60 * k), 9, up=-0.11, side=0.07, wave=0.05), one, k)


@effect("leaves", "Autumn leaves", "Weather")
def _leaves(im, k, t, s, c):
    a = np.linspace(0, 2 * math.pi, 20)
    leaf = np.stack([np.cos(a), 0.45 * np.sin(a) * (1 + 0.5 * np.cos(a))], 1)

    def one(out, x, y, own, turn):
        _flat(out, leaf * (1, max(0.2, abs(math.sin(turn * 0.9)))), x, y, (14 + 18 * own) * s, turn, ((196, 82, 26), (222, 135, 32), (150, 52, 30), (228, 174, 50))[int(own * 41) % 4])
    return _pieces(im, _parts(t, int(12 + 46 * k), 13, up=-0.14, side=0.09, wave=0.06), one, k)


@effect("bubbles", "Soap bubbles", "Weather")
def _bubbles(im, k, t, s, c):
    out = im.copy()
    h, w = im.shape[:2]
    for x, y, own, _ in _parts(t, int(8 + 28 * k), 17, up=0.09, wave=0.04):
        px, py, r = int(x * w), int(y * h), max(3, int((14 + 44 * own) * s))
        ring = out.copy() if own > 2 else out
        cv2.circle(ring, (px, py), r, (200, 225, 255) if own < 0.5 else (255, 215, 240), max(1, round(1.6 * s)), cv2.LINE_AA)
        cv2.ellipse(ring, (px, py), (int(r * 0.7), int(r * 0.7)), 0, 200, 250, (255, 255, 255), max(1, round(3 * s)), cv2.LINE_AA)
    return _mix(im, out, 0.55 + 0.35 * k)


def _dots(im: np.ndarray, spots, size: float, tint: tuple[int, int, int], s: float, k: float, blink: float = 0.0) -> np.ndarray:
    h, w = im.shape[:2]
    sh, sw = max(8, h // 2), max(8, w // 2)
    light = np.zeros((sh, sw, 3), np.uint8)
    for x, y, own, turn in spots:
        a = (0.5 + 0.5 * math.sin(turn * blink + own * 20)) ** 2 if blink else 0.5 + 0.5 * own
        wide = size * s * (0.5 + own) / 2
        a *= min(1.0, wide) ** 1.5  # smaller than a point: weaker instead of larger, so a small preview shows what the video will show
        cv2.circle(light, (int(x * sw), int(y * sh)), max(1, round(wide)), tuple(int(v * a) for v in tint), -1, cv2.LINE_AA)
    soft = cv2.GaussianBlur(light, (0, 0), max(0.7, size * s * 0.7))
    return _add(im, cv2.addWeighted(light, 1, soft, 1.6, 0), 0.4 + 0.8 * k)


@effect("fireflies", "Fireflies", "Weather")
def _fireflies(im, k, t, s, c):
    return _dots(im, _parts(t, int(16 + 60 * k), 23, up=0.02, side=0.01, wave=0.07), 5, (255, 225, 110), s, k, 1.3)


@effect("embers", "Glowing embers", "Weather")
def _embers(im, k, t, s, c):
    return _dots(im, _parts(t, int(26 + 120 * k), 29, up=0.32, side=0.05, wave=0.03), 3.4, (255, 120, 30), s, k)


@effect("dust", "Dust in the light", "Weather")
def _dust(im, k, t, s, c):
    return _dots(im, _parts(t, int(40 + 140 * k), 37, up=0.012, side=0.015, wave=0.03), 2.4, (190, 180, 160), s, k * 0.8, 0.5)


# ------------------------------------------------------------------ an item comes and goes
IN.update({"flip": ("Flip over", False), "slam": ("Slam down", False), "roll": ("Roll in", False), "elastic": ("Rubber band", False), "zoom_blur": ("Zoom out of the blur", False), "rise": ("Rise softly", False),
           "sink": ("Sink softly", False), "tilt_in": ("Tilt in", False), "tv_on": ("Television on", False), "from_far": ("From far away", False), "blink_in": ("Blink on", False), "corner": ("From the corner", False)})
LOOP.update({"bounce": "Bounce", "jelly": "Jelly", "orbit": "Small circle", "beat": "Kick on the beat", "breathe": "Breathe", "turn": "Turn over", "nervous": "Nervous", "flicker": "Flicker"})


def pose(key: str, p: float) -> dict[str, float]:
    from .document import ease

    e, q, there = ease(p, "out"), 1 - ease(p, "out"), min(1.0, p * 3)
    return {"flip": lambda: {"wide": max(0.02, abs(math.cos(math.pi * 1.5 * (1 - e)))) if p < 1 else 1.0, "opacity": min(1.0, p * 5)},
            "slam": lambda: {"scale": 1 + 2.6 * (1 - ease(min(1.0, p * 1.7), "in")) if p < 0.59 else 1 + 0.05 * math.sin((p - 0.59) / 0.41 * math.pi) * (1 - p), "opacity": there},
            "roll": lambda: {"dx": -0.7 * q, "angle": 360 * q, "opacity": there}, "elastic": lambda: {"scale": max(0.02, ease(p, "elastic")), "opacity": min(1.0, p * 6)},
            "zoom_blur": lambda: {"scale": 1 + 0.9 * q, "blur": 24 * q, "opacity": p}, "rise": lambda: {"dy": 0.06 * q, "opacity": p}, "sink": lambda: {"dy": -0.06 * q, "opacity": p},
            "tilt_in": lambda: {"angle": -18 * q, "dy": 0.2 * q, "opacity": there}, "tv_on": lambda: {"wide": 1 + 1.6 * q, "scale": max(0.02, e), "blur": 6 * q, "opacity": there},
            "from_far": lambda: {"scale": 0.05 + 0.95 * e, "dy": -0.12 * q, "blur": 8 * q, "opacity": there}, "blink_in": lambda: {"opacity": 1.0 if p > 0.75 or int(p * 9) % 2 else 0.0},
            "corner": lambda: {"dx": 0.6 * q, "dy": 0.45 * q, "scale": 0.4 + 0.6 * e, "opacity": there}}[key]()


def loop_pose(key: str, t: float, period: float) -> dict[str, float]:
    at = t / max(0.05, period)
    a, beat = 2 * math.pi * at, at % 1
    return {"bounce": lambda: {"dy": -0.03 * abs(math.sin(a / 2))}, "jelly": lambda: {"wide": 1 + 0.06 * math.sin(a), "scale": 1 - 0.03 * math.sin(a)}, "orbit": lambda: {"dx": 0.012 * math.cos(a), "dy": 0.012 * math.sin(a)},
            "beat": lambda: {"scale": 1 + 0.16 * math.exp(-beat * 7)}, "breathe": lambda: {"scale": 1 + 0.03 * math.sin(a), "opacity": 0.9 + 0.1 * math.sin(a)}, "turn": lambda: {"wide": max(0.03, abs(math.cos(a / 2)))},
            "nervous": lambda: {"dx": 0.004 * math.sin(a * 7), "dy": 0.004 * math.sin(a * 9 + 1), "angle": 1.2 * math.sin(a * 8)},
            "flicker": lambda: {"opacity": 1.0 if beat < 0.55 or 0.6 < beat < 0.68 or beat > 0.74 else 0.35}}[key]()


# ------------------------------------------------------------------ from one clip to the next
TRANSITIONS.update({
    "push_right": ("Push right", "Slide"), "push_down": ("Push down", "Slide"), "whip_up": ("Whip up", "Slide"), "whip_down": ("Whip down", "Slide"), "swap": ("Cards change places", "Slide"), "film_roll": ("Film runs through", "Slide"),
    "wipe_up": ("Wipe up", "Wipe"), "curtain": ("Curtain opens", "Wipe"), "heart": ("Heart", "Wipe"), "star": ("Star", "Wipe"), "squares": ("Squares", "Wipe"), "checker": ("Chess board", "Wipe"), "stripes": ("Stripes", "Wipe"), "ink": ("Ink", "Wipe"),
    "paint": ("Brush strokes", "Wipe"), "cube": ("Cube", "3D"), "flip": ("Flip over", "3D"), "page": ("Turn the page", "3D"), "door": ("Door opens", "3D"), "fold": ("Fold", "3D"),
    "zoom_blur": ("Fast zoom", "Camera"), "shake": ("Shake", "Camera"), "bounce": ("Bounce in", "Camera"), "roll": ("Roll over", "Camera"), "swirl": ("Swirl", "Shape"), "ripple": ("Water", "Shape"), "stretch": ("Stretch", "Shape"),
    "shatter": ("Glass breaks", "Shape"), "split": ("Colours split", "Digital"), "signal": ("Lost signal", "Digital"), "tv_off": ("Television off and on", "Digital"), "strobe": ("Quick flashes", "Light"), "leak": ("Light leak", "Light"),
    "colour_flash": ("Through a colour", "Light")})


def _quad(im: np.ndarray, to: list[tuple[float, float]], on: np.ndarray | None = None, shade: float = 0.0) -> np.ndarray:
    """The picture with its corners (left top, right top, right bottom, left bottom) in other places."""
    h, w = im.shape[:2]
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), np.float32([[x * w, y * h] for x, y in to]))
    if shade:
        im = (im * (1 - shade)).astype(np.uint8)
    base = np.zeros_like(im) if on is None else on.copy()
    return cv2.warpPerspective(im, m, (w, h), dst=base, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_TRANSPARENT)


def transition(key: str, a: np.ndarray, b: np.ndarray, p: float, s: float) -> np.ndarray:
    from .document import ease

    h, w = a.shape[:2]
    e, mid = ease(p, "smooth"), math.sin(math.pi * p)
    if key in ("push_right", "push_down", "whip_up", "whip_down", "film_roll"):
        e = ease(p, "sharp")
        if key == "film_roll":  # several pictures run past before the new one stops
            run = 3 * ease(p, "smooth")
            n, part = int(run), run % 1
            one, two = (a if n % 2 == 0 else b), (b if n % 2 == 0 else a)
            if n >= 3:
                return b
            out = _paste(np.zeros_like(a), one, 0, -round(h * part))
            out = _paste(out, two, 0, h - round(h * part))
            return cv2.blur(out, (1, max(1, int(90 * s * mid)) | 1))
        way = {"push_right": (1, 0), "push_down": (0, 1), "whip_up": (0, -1), "whip_down": (0, 1)}[key]
        dx, dy = round(way[0] * w * e), round(way[1] * h * e)
        out = _paste(_paste(np.zeros_like(a), a, dx, dy), b, dx - way[0] * w, dy - way[1] * h)
        return cv2.blur(out, (1, max(1, int(150 * s * mid)) | 1)) if key.startswith("whip") else out
    if key == "swap":
        q = 0.32 * math.sin(math.pi * e)
        k = 1 - 0.22 * mid
        def card(im, dx):
            x0, y0 = 0.5 - k / 2 + dx, 0.5 - k / 2
            return [(x0, y0), (x0 + k, y0), (x0 + k, y0 + k), (x0, y0 + k)]
        first, second = ((a, -q), (b, q)) if p > 0.5 else ((b, q), (a, -q))
        out = _quad(first[0], card(*first), shade=0.35 * mid)
        return _quad(second[0], card(*second), out)
    if key in ("wipe_up", "curtain", "heart", "star", "squares", "checker", "stripes", "ink", "paint"):
        sh, sw = (h, w) if key in ("checker", "stripes") else (max(8, h // 3), max(8, w // 3))
        x, y = _grid(sh, sw)
        r = w / h
        if key == "wipe_up":
            front = 1 - y
        elif key == "curtain":
            front = np.abs(x - 0.5) * 2
        elif key in ("heart", "star"):
            u, v = (x - 0.5) * r * 2, (y - 0.5) * 2
            if key == "heart":
                v = v * 1.05 + 0.12
                front = np.sqrt(u * u + (v + 0.62 * np.sqrt(np.abs(u) + 1e-6)) ** 2)
            else:
                a5 = np.abs((np.arctan2(u, -v) + math.pi / 5) % (2 * math.pi / 5) - math.pi / 5)  # from the middle of the nearest point
                front = np.hypot(u, v) * (np.cos(a5) + np.sin(a5) * 2.52)
            front = front / front.max()
        elif key == "squares":
            n = 7
            cells = np.random.default_rng(2).random((max(1, round(n / r)) + 1, n + 1)).astype(F)
            front = cells[(y * (cells.shape[0] - 1e-3)).astype(int), (x * (n + 1 - 1e-3)).astype(int)]
        elif key == "checker":
            u, v = x * 8 * min(1, r), y * 8 / r
            front = 0.5 * ((np.floor(u) + np.floor(v)) % 2) + 0.5 * (u % 1)
        elif key == "stripes":
            lane = np.floor(x * 9)
            front = np.where(lane % 2 == 0, y, 1 - y)
        elif key == "ink":
            front = 0.35 * np.hypot((x - 0.5) * r, y - 0.5) / math.hypot(r / 2, 0.5) + 0.65 * _clouds(sh, sw, 0, 14, 5)
        else:
            lane = np.floor(y * 7)
            along = np.where(lane % 2 == 0, x, 1 - x)
            front = (lane + along) / 7 + 0.05 * (_clouds(sh, sw, 0, 19, 14) - 0.5)
        front = (front - front.min()) / max(1e-6, float(front.max() - front.min()))
        soft = 0.03 if key not in ("ink",) else 0.09
        on = np.clip((e * (1 + soft) - front) / soft, 0, 1).astype(F)
        on = cv2.resize(on, (w, h))[..., None] if on.shape != (h, w) else on[..., None]
        return (a * (1 - on) + b * on).astype(np.uint8)
    if key == "cube":
        x, deep = 1 - e, 0.12 * mid
        out = np.zeros_like(a)
        if x > 0.002:
            out = _quad(a, [(0, deep * (1 - x)), (x, 0), (x, 1), (0, 1 - deep * (1 - x))], out, 0.45 * e)
        if x < 0.998:
            out = _quad(b, [(x, 0), (1, deep * x), (1, 1 - deep * x), (x, 1)], out, 0.45 * (1 - e))
        return out
    if key in ("flip", "fold"):
        first = p < 0.5
        c = max(0.004, abs(math.cos(math.pi * e)))
        d = 0.09 * math.sin(math.pi * e)
        im = a if first else b
        if key == "flip":
            l, r_ = 0.5 - c / 2, 0.5 + c / 2
            near, far = (d, 0) if first else (0, d)
            return _quad(im, [(l, near), (r_, far), (r_, 1 - far), (l, 1 - near)], shade=0.4 * mid)
        t0, t1 = 0.5 - c / 2, 0.5 + c / 2
        near, far = (d, 0) if first else (0, d)
        return _quad(im, [(near, t0), (1 - near, t0), (1 - far, t1), (far, t1)], shade=0.4 * mid)
    if key == "page":
        x = 1 - e  # the left page turns over to the left, the new one lies under it
        out = b.copy()
        edge = int(x * w)
        n = max(2, int(0.12 * w))
        if edge < w:
            dark = np.ones(w, F)
            dark[edge:min(w, edge + n)] = np.linspace(1 - 0.55 * min(1.0, 5 * (1 - e)), 1, n, dtype=F)[: max(0, min(w, edge + n) - edge)]
            out = (out * dark[None, :, None]).astype(np.uint8)
        out[:, :edge] = a[:, :edge]
        back = min(edge, int((w - edge) * 0.55))  # the page's other side
        if back > 2:
            turned = cv2.resize(a[:, max(0, w - (w - edge)):][:, ::-1], (back, h)) if edge < w else None
            if turned is not None:
                light = np.linspace(0.62, 1.0, back, dtype=F)
                out[:, edge - back:edge] = np.clip((0.35 * turned + 150) * light[None, :, None], 0, 255).astype(np.uint8)
        return out
    if key == "door":
        c, d = math.cos(e * math.pi / 2), 0.16 * math.sin(e * math.pi / 2)
        out = _zoom(b, 0.8 + 0.2 * e)
        out = (out * (0.4 + 0.6 * e)).astype(np.uint8)
        half = 0.5 * c
        if half > 0.004:
            left, right = a.copy(), a.copy()
            m = w // 2
            lq = cv2.getPerspectiveTransform(np.float32([[0, 0], [m, 0], [m, h], [0, h]]), np.float32([[0, 0], [half * w, -d * h], [half * w, h + d * h], [0, h]]))
            rq = cv2.getPerspectiveTransform(np.float32([[0, 0], [w - m, 0], [w - m, h], [0, h]]), np.float32([[w - half * w, -d * h], [w, 0], [w, h], [w - half * w, h + d * h]]))
            out = cv2.warpPerspective(left[:, :m], lq, (w, h), dst=out, borderMode=cv2.BORDER_TRANSPARENT)
            out = cv2.warpPerspective(right[:, m:], rq, (w, h), dst=out, borderMode=cv2.BORDER_TRANSPARENT)
        return out
    if key == "zoom_blur":
        first = p < 0.5
        q = ease(p * 2 if first else (1 - p) * 2, "in")
        return _radial(_radial(_zoom(a if first else b, 1 + (2.4 if first else 0.9) * q), min(1, 1.6 * q), 0, s, ""), min(1, 1.6 * q), 0, s, "")
    if key in ("shake", "bounce", "roll"):
        if key == "shake":
            return _rgb_split(_quake(a if p < 0.5 else b, mid, p * 3, s, ""), 0.8 * mid, 0, s, "")
        if key == "bounce":
            q = 1 - ease(p, "bounce")
            return _paste((a * (1 - 0.4 * p)).astype(np.uint8), b, 0, -round(h * q))
        first = p < 0.5
        q = ease(p * 2 if first else (1 - p) * 2, "in")
        return cv2.GaussianBlur(_zoom(a if first else b, 1 + 0.5 * q, (180 if first else -180) * q), (0, 0), max(0.3, 9 * s * q))
    if key == "swirl":
        x, y = _grid(max(8, h // 6), max(8, w // 6))
        x, y = (x - 0.5) * w, (y - 0.5) * h
        turn = 7 * (p if p < 0.5 else p - 1) * np.clip(1 - np.hypot(x, y) / (0.75 * max(w, h)), 0, 1)
        return _warp(_mix(a, b, min(1, max(0, (p - 0.35) / 0.3))), x * np.cos(turn) - y * np.sin(turn) - x, x * np.sin(turn) + y * np.cos(turn) - y)
    if key == "ripple":
        return _ripple(_mix(a, b, e), 1.6 * mid, p * 2, s, "")
    if key == "stretch":
        first = p < 0.5
        q = ease(p * 2 if first else (1 - p) * 2, "in")
        im, n = (a if first else b), max(2, int(w * (1 - 0.93 * q)))
        x0 = w - n if first else 0
        return cv2.resize(im[:, x0:x0 + n], (w, h), interpolation=cv2.INTER_LINEAR)
    if key == "shatter":
        cells, edge, r = _cells(max(8, h // 3), max(8, w // 3), 34)
        fall = 1.25 * ease(p, "in")
        mids = np.random.default_rng(8).random(len(r)).astype(F)
        dx, dy = r[:, 0] * w * 0.7 * fall, -(0.25 + 1.4 * mids) * h * fall * 1.3
        # where a piece has gone the new picture shows: a point belongs to the piece that would land on it
        big = cv2.resize(cells.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST)
        out = b.copy()
        for n in range(len(r)):
            ys, xs = np.nonzero(cells == n)
            if not len(xs):
                continue
            fy, fx = h / cells.shape[0], w / cells.shape[1]
            y0, y1, x0, x1 = max(0, int(ys.min() * fy) - 2), min(h, int((ys.max() + 1) * fy) + 2), max(0, int(xs.min() * fx) - 2), min(w, int((xs.max() + 1) * fx) + 2)
            tx, ty = int(-dx[n]), int(-dy[n])
            ax, ay = max(0, x0 + tx), max(0, y0 + ty)
            bx, by = min(w, x1 + tx), min(h, y1 + ty)
            if bx <= ax or by <= ay:
                continue
            m = big[ay - ty:by - ty, ax - tx:bx - tx] == n
            out[ay:by, ax:bx][m] = a[ay - ty:by - ty, ax - tx:bx - tx][m]
        shine = cv2.resize(edge, (w, h))[..., None].repeat(3, 2) * 180 * max(0.0, 1 - 3 * p) * min(1, p * 12)
        return _add(out, shine.astype(np.uint8))
    if key == "split":
        im = _mix(a, b, min(1, max(0, (p - 0.4) / 0.2)))
        d = max(1, round(130 * s * mid))
        out = im.copy()
        out[..., 0], out[..., 2] = _shift(im[..., 0], d, 0), _shift(im[..., 2], -d, 0)
        return out
    if key == "signal":
        return _signal(a if p < 0.5 else b, mid, p * 2, s, "")
    if key == "tv_off":
        first = p < 0.5
        q = ease(p * 2 if first else (1 - p) * 2, "in")
        out, im = np.zeros_like(a), a if first else b
        high = max(2, round(h * (1 - q)))
        wide = w if q < 0.85 else max(2, round(w * (1 - (q - 0.85) / 0.15)))
        part = cv2.convertScaleAbs(cv2.resize(im, (wide, high), interpolation=cv2.INTER_AREA), alpha=1, beta=150 * q)
        out[(h - high) // 2:(h - high) // 2 + high, (w - wide) // 2:(w - wide) // 2 + wide] = part
        return out
    if key == "strobe":
        n = int(p * 7)
        im = a if p < 0.5 else b
        return im if n % 2 == 0 or n >= 6 else (cv2.convertScaleAbs(im, alpha=1, beta=160) if n % 4 == 1 else (im * 0.12).astype(np.uint8))
    if key == "leak":
        out = _mix(a, b, e)
        x, y = _grid(max(8, h // 8), max(8, w // 8))
        d = np.abs(x + 0.25 * y - (-0.4 + 2.0 * p))
        light = np.exp(-(d / 0.32) ** 2)[..., None] * np.array([255, 150, 50], F) + np.exp(-(d / 0.12) ** 2)[..., None] * np.array([90, 90, 60], F)
        return _add(_leak(out, mid, p * 2, s, ""), np.clip(light, 0, 255).astype(np.uint8), min(1.0, 1.6 * mid))
    if key == "colour_flash":
        to = np.empty_like(a)
        to[:] = (124, 58, 237)
        return _mix(a, to, ease(p * 2, "out")) if p < 0.5 else _mix(to, b, ease(p * 2 - 1, "in"))
    return _mix(a, b, p)
