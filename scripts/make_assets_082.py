"""Makes the 0.8.2 meme sounds and the studio backgrounds from code: nothing here is copied from a
meme, a film, a game or a sound library, so every file is ours to ship.

    python scripts/make_assets_082.py            (needs numpy, pillow and opencv; writes into backend/clipforge/assets)
"""
from __future__ import annotations

import sys
import wave
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ASSETS = Path(__file__).resolve().parents[1] / "backend" / "clipforge" / "assets"
SR = 44100
rng = np.random.default_rng(82)


# ------------------------------------------------------------------ sounds
def t(d):
    return np.arange(int(SR * d)) / SR


def lowpass(x, hz):
    a = 1 - np.exp(-2 * np.pi * hz / SR)
    out, y = np.empty_like(x), 0.0
    for i, v in enumerate(x):
        y += a * (v - y)
        out[i] = y
    return out


def saw(freq, n):
    ph = np.cumsum(np.broadcast_to(freq, n)) / SR
    return 2 * (ph % 1) - 1


def reverb(x, seconds=1.2, mix=0.35):
    n = int(SR * seconds)
    ir = rng.standard_normal(n) * np.exp(-np.arange(n) / SR * 5 / seconds)
    wet = np.fft.irfft(np.fft.rfft(x, len(x) + n) * np.fft.rfft(ir, len(x) + n), len(x) + n)
    wet /= np.abs(wet).max() + 1e-9
    return np.concatenate([x, np.zeros(n)]) * (1 - mix) + wet * mix * np.abs(x).max()


def env(n, attack=0.01, release=0.05):
    e = np.ones(n)
    a, r = max(1, int(SR * attack)), max(1, int(SR * release))
    e[:a] = np.linspace(0, 1, a)
    e[-r:] *= np.linspace(1, 0, r)
    return e


def seq(*parts):
    return np.concatenate(parts)


def boom():
    x = t(0.9)
    body = np.sin(2 * np.pi * np.cumsum(42 + 90 * np.exp(-22 * x)) / SR) * np.exp(-3.6 * x)
    knock = lowpass(rng.standard_normal(len(x)), 900) * np.exp(-40 * x) * 1.6
    return reverb(np.tanh(1.8 * (body + knock)), 1.5, 0.4)


def scratch():
    x = t(0.55)
    move = np.sin(2 * np.pi * 3.2 * x) * np.exp(-1.2 * x)
    noise = rng.standard_normal(len(x))
    band = lowpass(noise, 4200) - lowpass(noise, 700)
    tone = np.sin(2 * np.pi * np.cumsum(500 + 1500 * np.abs(move)) / SR)
    return (band * 1.4 + tone * 0.5) * np.abs(move) ** 0.7 * env(len(x), 0.004, 0.08)


def fail():
    out = []
    for hz, d in ((311, 0.28), (294, 0.28), (277, 0.28), (262, 0.95)):
        x = t(d)
        wob = 1 + (0.035 * np.sin(2 * np.pi * 5.5 * x) * np.clip(x * 4, 0, 1) if d > 0.5 else 0)
        bend = np.linspace(1, 0.94, len(x)) if d > 0.5 else 1.0
        s = lowpass(saw(hz * wob * bend, len(x)), 1500) * env(len(x), 0.03, 0.09)
        out += [s, np.zeros(int(SR * 0.03))]
    return reverb(seq(*out), 0.5, 0.18)


def rimshot():
    n = int(SR * 1.3)
    y = np.zeros(n)
    for at, hz in ((0.0, 210), (0.17, 150)):
        x = t(0.25)
        d = np.sin(2 * np.pi * np.cumsum(hz * (1 + 0.8 * np.exp(-40 * x))) / SR) * np.exp(-16 * x)
        d += lowpass(rng.standard_normal(len(x)), 5000) * np.exp(-50 * x) * 0.7
        i = int(at * SR)
        y[i:i + len(x)] += d
    x = t(0.9)
    hiss = rng.standard_normal(len(x))
    i = int(0.4 * SR)
    y[i:i + len(x)] += (hiss - lowpass(hiss, 5000)) * np.exp(-6 * x) * 0.55
    return y


def horn():
    out = []
    for d in (0.13, 0.13, 0.5):
        x = t(d)
        s = sum(saw(f * (1 - 0.05 * np.exp(-30 * x)), len(x)) for f in (466, 470, 587, 590, 698)) / 5
        out += [np.tanh(2.2 * lowpass(s, 4200)) * env(len(x), 0.008, 0.03), np.zeros(int(SR * 0.05))]
    return seq(*out)


def boing():
    x = t(0.75)
    f = 170 + 260 * np.exp(-3 * x) * (0.5 + 0.5 * np.sin(2 * np.pi * (17 - 9 * x) * x))
    ph = 2 * np.pi * np.cumsum(f) / SR
    return (np.sin(ph) + 0.35 * np.sin(2 * ph)) * np.exp(-4.2 * x) * env(len(x), 0.004)


def alert():
    out = []
    for hz in (880, 1175):
        x = t(0.17)
        out.append((np.sin(2 * np.pi * hz * x) + 0.3 * np.sin(4 * np.pi * hz * x)) * np.exp(-6 * x) * env(len(x), 0.004))
    x = t(0.4)
    out.append((np.sin(2 * np.pi * 1568 * x) + 0.25 * np.sin(4 * np.pi * 1568 * x)) * np.exp(-9 * x))
    return seq(*out)


def error():
    x = t(0.17)
    b = np.tanh(3 * lowpass(saw(116, len(x)) + saw(123, len(x)), 1600)) * env(len(x), 0.004, 0.02)
    return seq(b, np.zeros(int(SR * 0.06)), np.tile(b, 2)[: int(SR * 0.3)] * env(int(SR * 0.3), 0.004, 0.04))


def win():
    out = []
    for hz, d in ((523, .08), (659, .08), (784, .08), (1047, .4)):
        x = t(d)
        out.append(np.sign(np.sin(2 * np.pi * hz * x)) * 0.5 * np.exp(-(3 if d > .2 else 1) * x) * env(len(x), .003, .02))
    return lowpass(seq(*out), 6000)


def suspense():
    out = []
    for hz, d in ((98, .32), (98, .32), (78, 1.2)):
        x = t(d)
        s = sum(saw(hz * m * (1 + .002 * k), len(x)) for k, m in enumerate((1, 1.189, 1.414, 2))) / 4
        out += [lowpass(s, 900) * env(len(x), .02, .1) * np.exp(-.9 * x), np.zeros(int(SR * .06))]
    return reverb(seq(*out), 1.2, .35)


def crickets():
    y = np.zeros(int(SR * 1.6))
    for at in (0.05, 0.55, 1.05):
        for k in range(4):
            x = t(0.045)
            i = int((at + k * 0.07) * SR)
            y[i:i + len(x)] += np.sin(2 * np.pi * 4300 * x) * np.hanning(len(x)) * (0.6 + 0.1 * k)
    return y


def heartbeat():
    y = np.zeros(int(SR * 1.7))
    for at, g in ((0.0, 1), (0.25, .7), (0.85, 1), (1.1, .7)):
        x = t(0.24)
        i = int(at * SR)
        y[i:i + len(x)] += g * np.sin(2 * np.pi * np.cumsum(48 + 35 * np.exp(-30 * x)) / SR) * np.exp(-15 * x) * env(len(x), .006)
    return np.tanh(1.6 * y)


def snap():
    x = t(0.32)
    n = rng.standard_normal(len(x))
    sweep = lowpass(n, 6500) - lowpass(n, 500)
    return sweep * (x / x[-1]) ** 2.2 * env(len(x), .01, .02)


def save_wav(name, x):
    x = x / (np.abs(x).max() + 1e-9) * 0.89
    keep = np.nonzero(np.abs(x) > 0.002)[0]
    x = x[: keep[-1] + 200]
    x[-400:] *= np.linspace(1, 0, 400)
    with wave.open(str(ASSETS / "sfx" / f"{name}.wav"), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())
    print(f"{name}.wav {len(x) / SR:.2f}s")


# ------------------------------------------------------------------ backgrounds (1920x1080)
W, H = 1920, 1080
Y, X = np.mgrid[0:H, 0:W].astype(np.float32)


def rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


def vgrad(*stops):
    p = np.linspace(0, 1, len(stops))
    cols = np.stack([rgb(s) for s in stops])
    y = np.linspace(0, 1, H)
    col = np.stack([np.interp(y, p, cols[:, c]) for c in range(3)], 1)
    return np.repeat(col[:, None, :], W, 1).astype(np.float32)


def glow(img, x, y, r, colour, power):
    d = np.exp(-(((X - x) / r) ** 2 + ((Y - y) / r) ** 2))
    return img + d[..., None] * rgb(colour) * power


def blur(img, s):
    return cv2.GaussianBlur(img, (0, 0), s)


def draw(fn, size=(W, H), base="#000000"):
    im = Image.new("RGB", size, base)
    fn(ImageDraw.Draw(im, "RGBA"))
    return np.asarray(im, np.float32)


def studio():
    img = vgrad("#23262d", "#1a1c22", "#0e0f13")
    panel = (X % 120)
    img *= (1 - 0.35 * np.exp(-((panel - 60) / 5) ** 2) + 0.05 * np.cos(panel / 120 * 2 * np.pi))[..., None]
    img = blur(img, 2.2)
    for x in (320, 960, 1600):
        img = glow(img, x, 60, 520, "#ffb060" if x != 960 else "#8fb4ff", 0.42)
    return img


def neon():
    img = vgrad("#0b0720", "#1a0b3a", "#2a0b3c", "#080616")
    for _ in range(150):
        x, y, r = rng.uniform(0, W), rng.uniform(180, 1000), rng.uniform(12, 52)
        c = ["#ff2fa0", "#28d7ff", "#8a4dff", "#ffb13d"][rng.integers(4)]
        d = np.clip((r - np.hypot(X - x, Y - y)) / 5, 0, 1)
        img += d[..., None] * rgb(c) * rng.uniform(0.1, 0.42)
    return blur(img, 3)


def sunset():
    img = vgrad("#2b1b52", "#8b2f6b", "#f2645a", "#ffb35c", "#ffd98a")
    for x in (1150,):
        d = np.clip((150 - np.hypot(X - x, Y - 640)) / 6, 0, 1)
        img = img * (1 - d[..., None]) + rgb("#fff0c2") * d[..., None]
        img = glow(img, x, 640, 380, "#ffcf80", 0.35)
    for base, amp, c, f in ((760, 60, "#6b2a5e", 310), (850, 50, "#41204d", 210), (950, 40, "#1f1433", 150)):
        ridge = base + amp * np.sin(X / f + base) + amp * .5 * np.sin(X / (f * .37))
        m = np.clip((Y - ridge) / 3, 0, 1)[..., None]
        img = img * (1 - m) + rgb(c) * m
    return blur(img, 1.6)


def library():
    def books(d):
        for row in range(6):
            y0 = row * 190 - 30
            d.rectangle((0, y0 + 172, W, y0 + 190), fill="#3a2415")
            x = 0
            while x < W:
                w, h = int(rng.integers(16, 44)), int(rng.integers(105, 165))
                c = ["#7a2e2a", "#2f4a5f", "#3d5a3b", "#8a6a34", "#51304f", "#a08558", "#263145", "#6b3b22"][rng.integers(8)]
                d.rectangle((x, y0 + 172 - h, x + w - 2, y0 + 172), fill=c)
                d.rectangle((x + 3, y0 + 172 - h + 16, x + w - 5, y0 + 172 - h + 21), fill="#d8b86a90")
                x += w
    img = blur(draw(books, base="#1c110a"), 7) * 0.72
    for x in (300, 960, 1620):
        img = glow(img, x, 120, 430, "#ffb765", 0.4)
    return img


def brick():
    img = np.zeros((H, W, 3), np.float32) + rgb("#4a3d38")
    bh, bw = 54, 150
    row = (Y // bh).astype(int)
    col = ((X + (row % 2) * bw / 2) // bw).astype(int)
    tone = rng.uniform(.78, 1.12, (40, 40))[row % 40, col % 40]
    img = (rgb("#8b4a3a")[None, None] * tone[..., None]).astype(np.float32)
    mortar = ((Y % bh) < 6) | (((X + (row % 2) * bw / 2) % bw) < 6)
    img[mortar] = rgb("#3d322e")
    img += (blur(rng.standard_normal((H, W)).astype(np.float32), 1.5) * 16)[..., None]
    img = blur(img, 2.8) * 0.62
    for x in (420, 1480):
        img = glow(img, x, 160, 480, "#ffc88a", 0.34)
    return img


def space():
    img = vgrad("#04050f", "#0a0d28", "#120a2c", "#05040f")
    for _ in range(7):
        img = glow(img, rng.uniform(0, W), rng.uniform(0, H), rng.uniform(220, 480), ["#4b2fa8", "#1f5fb8", "#a8327a"][rng.integers(3)], .34)
    stars = np.zeros((H, W), np.float32)
    ys, xs = rng.integers(0, H, 1500), rng.integers(0, W, 1500)
    stars[ys, xs] = rng.uniform(.3, 1, 1500)
    big = np.zeros_like(stars)
    big[rng.integers(0, H, 60), rng.integers(0, W, 60)] = 1
    return img + (stars * 220 + blur(stars, 1) * 500 + blur(big, 3) * 9000)[..., None]


def paper():
    img = np.zeros((H, W, 3), np.float32) + rgb("#f4efe2")
    img += (blur(rng.standard_normal((H, W)).astype(np.float32), 1) * 9)[..., None]
    line = ((X % 60) < 2) | ((Y % 60) < 2)
    img[line] = img[line] * .6 + rgb("#9fc0dd") * .4
    return img * (1 - .1 * (((X - W / 2) / W) ** 2 + ((Y - H / 2) / H) ** 2))[..., None]


def comic():
    img = np.zeros((H, W, 3), np.float32) + rgb("#ffd21f")
    a = np.arctan2(Y - H * 1.5, X - W / 2)  # one fan from below, so every crop of it looks whole
    ray = (np.floor(a / (np.pi / 40)) % 2) == 0
    img[ray] = rgb("#ff9d14")
    cell = 26
    dx, dy = (X % cell) - cell / 2, (Y % cell) - cell / 2
    r = np.clip((Y / H - .25) * 13, 0, 10)
    img[np.hypot(dx, dy) < r] = rgb("#e8402c")
    return blur(img, .8)


def gold():
    img = vgrad("#1a1208", "#2b1c0b", "#120b05")
    for _ in range(120):
        x, y, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(14, 66)
        q = np.hypot(X - x, Y - y)
        d = np.clip((r - q) / 5, 0, 1) * (.7 + .5 * np.clip((q - r * .7) / (r * .3), 0, 1))
        img += d[..., None] * rgb(["#ffc766", "#ffdf9e", "#e0893a"][rng.integers(3)]) * rng.uniform(.06, .3)
    return blur(img, 3)


def newsroom():
    img = vgrad("#061a3a", "#0b3a75", "#0a2d5e", "#04142e")

    def panels(d):
        for x in range(-200, W + 200, 320):
            d.polygon([(x, 0), (x + 180, 0), (x + 60, H), (x - 120, H)], fill="#3f8fe830")
            d.line([(x + 180, 0), (x + 60, H)], fill="#8fd0ff90", width=4)
        for y in range(160, H, 220):
            d.line([(0, y), (W, y)], fill="#7fc4ff38", width=3)
    img = blur(img + draw(panels), 5)
    return glow(glow(img, 480, 500, 420, "#3f9dff", .3), 1440, 500, 420, "#3f9dff", .3)


def office():
    def room(d):
        for x in range(0, W, 480):
            d.rectangle((x + 30, 90, x + 450, 760), fill="#cfe6f5")
            for k in range(6):
                hx, hh = x + 40 + k * 68, int(rng.integers(160, 430))
                d.rectangle((hx, 760 - hh, hx + 60, 760), fill=["#9fb9cc", "#8aa7bd", "#b4cad9"][k % 3])
            d.rectangle((x + 236, 90, x + 246, 760), fill="#e9edf0")
        d.rectangle((0, 760, W, H), fill="#b9a68f")
        for x in (130, 1090):
            d.ellipse((x, 560, x + 210, 800), fill="#3f7a4d")
            d.rectangle((x + 60, 770, x + 150, 890), fill="#e8e3da")
    return glow(blur(draw(room, base="#dfe4e8"), 13), 960, 300, 700, "#ffffff", .12)


def pastel():
    img = vgrad("#ffd6e8", "#e6dcff", "#cfe8ff")
    for x, y, c in ((250, 250, "#fff3c4"), (900, 800, "#c9f2dd"), (1500, 300, "#ffc9d6"), (1800, 900, "#d0d4ff")):
        d = np.exp(-(((X - x) / 420) ** 2 + ((Y - y) / 420) ** 2))[..., None]
        img = img * (1 - .7 * d) + rgb(c) * .7 * d
    return img


def spotlight():
    img = vgrad("#050506", "#08080b", "#030304")
    for x in (0, 640, 1280, 1920):
        img = glow(img, x + 0, 420, 330, "#5a6a88", .34)
    return img


SOUNDS = {"boom": boom, "scratch": scratch, "fail": fail, "rimshot": rimshot, "horn": horn, "boing": boing, "alert": alert,
          "error": error, "win": win, "suspense": suspense, "crickets": crickets, "heartbeat": heartbeat, "snap": snap}
BACKGROUNDS = {f.__name__: f for f in (studio, neon, sunset, library, brick, space, paper, comic, gold, newsroom, office, pastel, spotlight)}

if __name__ == "__main__":
    only = set(sys.argv[1:])
    for name, make in SOUNDS.items():
        if not only or name in only:
            save_wav(name, make())
    for name, make in BACKGROUNDS.items():
        if only and name not in only:
            continue
        img = make() + rng.uniform(-1.5, 1.5, (H, W, 1))  # a little dither: no bands in the gradients
        Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(ASSETS / "backgrounds" / f"{name}.jpg", quality=88, optimize=True)
        print(name)
