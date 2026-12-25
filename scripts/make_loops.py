"""Draws the three looping videos under the "second video below" templates (0.8.5): a ball run on a neon road, a pendulum
wave and bouncing arcs. All drawn here, so they may be used in any video. No footage, no game of anybody else.

    backend/.venv/bin/python scripts/make_loops.py
"""
from __future__ import annotations

import colorsys
import math
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

OUT = Path(__file__).resolve().parents[1] / "backend" / "clipforge" / "assets" / "loops"
W, H, FPS, SECONDS = 1080, 960, 30, 12
N = FPS * SECONDS


def hue(h, s=0.75, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1, s, v)
    return (int(b * 255), int(g * 255), int(r * 255))


def fade(top, low, h=H):
    k = np.linspace(0, 1, h)[:, None, None]
    return np.repeat(np.array(top, float)[None, None, ::-1] * (1 - k) + np.array(low, float)[None, None, ::-1] * k, W, 1)


def ball(img, x, y, r, colour):
    """A lit ball: darker at the rim, a soft light at the upper left."""
    x, y, r = float(x), float(y), max(2.0, float(r))
    x0, x1, y0, y1 = max(0, int(x - r - 2)), min(W, int(x + r + 3)), max(0, int(y - r - 2)), min(H, int(y + r + 3))
    if x0 >= x1 or y0 >= y1:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.hypot(xx - x, yy - y) / r
    light = np.clip(1.15 - 0.75 * np.hypot(xx - x + r * 0.35, yy - y + r * 0.4) / r, 0.32, 1.15)[..., None]
    shine = np.clip(1 - np.hypot(xx - x + r * 0.38, yy - y + r * 0.42) / (r * 0.28), 0, 1)[..., None] * 190
    a = np.clip((1 - d) * r, 0, 1)[..., None]
    part = img[y0:y1, x0:x1]
    img[y0:y1, x0:x1] = part * (1 - a) + np.clip(np.array(colour, float) * light + shine, 0, 255) * a


def road(i):
    """A ball rolls down a neon road, changes lanes, jumps the blocks and takes the coins."""
    t, horizon, length = i / FPS, 330, 144.0          # the road repeats every 144 metres = one loop
    img = np.vstack([fade((26, 9, 58), (232, 74, 140), horizon), fade((22, 8, 46), (10, 6, 28), H - horizon)])
    cv2.circle(img, (W // 2, horizon - 40), 150, (90, 200, 255), -1, cv2.LINE_AA)
    for k in range(6):
        y = horizon - 80 + k * 14
        img[y:min(horizon, y + 3 + k)] = fade((26, 9, 58), (232, 74, 140), horizon)[y:min(horizon, y + 3 + k)]
    img[horizon:] = fade((38, 14, 74), (12, 7, 32), H - horizon)
    at = t / SECONDS * length

    def see(x, z, y=0.0):
        s = 620.0 / z
        return W / 2 + x * s, horizon + (2.6 - y) * s, s

    for z in np.arange(3 - at % 3, 90, 3):
        if z > 1.6:
            a, b = see(-30, z), see(30, z)
            v = max(0.0, 1 - z / 80)
            cv2.line(img, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), tuple(int(c * v + 20) for c in (200, 60, 190)), 2, cv2.LINE_AA)
    for x in (-14, -9, -4.5, -1.5, 1.5, 4.5, 9, 14):
        a, b = see(x, 90), see(x, 1.7)
        cv2.line(img, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), (255, 235, 90) if abs(x) == 4.5 else (170, 60, 160), 5 if abs(x) == 4.5 else 2, cv2.LINE_AA)
    lanes = [0, 1, 1, -1, 0, -1, 1, 0, 1, -1, -1, 0]  # one choice each 12 metres
    things = []
    for k, lane in enumerate(lanes):
        things += [("coin", k * 12 + j * 1.7 + 2.5, lane * 3.0) for j in range(4)]
        block = (lane + 1 + 1) % 3 - 1 if k % 3 else lane
        things.append(("block", k * 12 + 11.0, block * 3.0))
    seen = sorted(((kind, (z - at) % length, x) for kind, z, x in things), key=lambda q: -q[1])
    ahead = 5.2
    here = (at + ahead) / 12
    k, part = int(here) % 12, here % 1
    ease = np.clip((part - 0.0) / 0.2, 0, 1)
    ease = ease * ease * (3 - 2 * ease)
    bx = (lanes[k - 1] * (1 - ease) + lanes[k] * ease) * 3.0
    d = (part * 12) - 11.0 if k % 3 == 0 else 99     # the block stands in the ball's own lane: it jumps
    jump = max(0.0, 1 - (d / 2.6) ** 2) * 2.0 if abs(d) < 2.6 else 0.0
    drawn = False
    for kind, z, x in [*seen, ("end", 0, 0)]:
        if not drawn and z < ahead:
            px, py, s = see(bx, ahead, 0)
            shade = img.copy()
            cv2.ellipse(shade, (int(px), int(py)), (int(0.75 * s), int(0.2 * s)), 0, 0, 360, (5, 2, 12), -1, cv2.LINE_AA)
            img[:] = img * 0.45 + shade * 0.55
            r = 0.72 * s
            cy = py - r - jump * s
            ball(img, px, cy, r, (60, 160, 255))
            turn = at / 0.72
            for q in range(3):
                a = turn + q * 2.094
                if math.cos(a) > 0:
                    cv2.ellipse(img, (int(px), int(cy + math.sin(a) * r * 0.8)), (int(r * 0.55 * math.sqrt(max(0.05, 1 - (math.sin(a) * 0.8) ** 2))), int(r * 0.09)), 0, 0, 360, (255, 255, 255), -1, cv2.LINE_AA)
            drawn = True
        if kind == "end" or not 1.7 < z < 70:
            continue
        px, py, s = see(x, z)
        if kind == "coin":
            if z < ahead + 0.2:
                continue  # taken
            r, turn = 0.42 * s, abs(math.cos(t * 2 * math.pi * 1.5))
            c = (int(px), int(py - 0.95 * s))
            cv2.ellipse(img, c, (max(2, int(r * (0.25 + 0.75 * turn))), int(r)), 0, 0, 360, (40, 170, 245), -1, cv2.LINE_AA)
            cv2.ellipse(img, c, (max(1, int(r * 0.7 * (0.25 + 0.75 * turn))), int(r * 0.7)), 0, 0, 360, (110, 225, 255), -1, cv2.LINE_AA)
        else:
            (x0, y1, s0), (x1, y0, s1) = see(x - 1.15, z), see(x + 1.15, z + 1.6)
            h0, h1 = 1.35 * s0, 1.35 * s1
            xl, xr = x0, see(x + 1.15, z)[0]
            bl, br = see(x - 1.15, z + 1.6)[0], x1
            cv2.fillPoly(img, [np.int32([(xl, y1 - h0), (xr, y1 - h0), (br, y0 - h1), (bl, y0 - h1)])], (255, 215, 120), cv2.LINE_AA)
            cv2.fillPoly(img, [np.int32([(xl, y1), (xr, y1), (xr, y1 - h0), (xl, y1 - h0)])], (225, 90, 70), cv2.LINE_AA)
            cv2.rectangle(img, (int(xl), int(y1 - h0)), (int(xr), int(y1)), (255, 240, 190), max(1, int(0.05 * s)), cv2.LINE_AA)
    return img


def pendulum(i):
    """Fifteen balls on strings, each a little faster than its neighbour: they part into waves and come together again."""
    img, t = fade((18, 24, 58), (58, 30, 104)), i / N
    cv2.rectangle(img, (60, 70), (W - 60, 88), (235, 225, 220), -1, cv2.LINE_AA)
    for k in range(15):
        x0, long = 540, 330 + 34 * k
        a = 0.62 * math.cos(2 * math.pi * t * (20 - k))
        depth = 1 - k * 0.028
        x, y = x0 + math.sin(a) * long * 1.12, 80 + math.cos(a) * long * depth
        cv2.line(img, (x0 + (k - 7) * 4, 84), (int(x), int(y)), (190, 175, 200), 2, cv2.LINE_AA)
    for k in range(15):
        a = 0.62 * math.cos(2 * math.pi * t * (20 - k))
        long = 330 + 34 * k
        ball(img, 540 + math.sin(a) * long * 1.12, 80 + math.cos(a) * long * (1 - k * 0.028), 30 + k * 0.8, hue(0.93 + k / 15 * 0.8))
    return img


def arcs(i):
    """Balls run back and forth on half circles, every one at its own pace, and light their line when they touch down."""
    img, t = fade((8, 12, 24), (16, 30, 52)), i / N
    base = 820
    cv2.line(img, (40, base), (W - 40, base), (240, 235, 230), 4, cv2.LINE_AA)
    for k in range(14):
        r, turns = 480 - 32 * k, 6 + k
        p = (t * turns * 2) % 2
        a = math.pi * (p if p < 1 else 2 - p)
        near = min(p % 1, 1 - p % 1) / turns * SECONDS
        glow = max(0.0, 1 - near / 0.22)
        c = hue(0.5 + k / 14 * 0.55)
        cv2.ellipse(img, (540, base), (r, r), 0, 180, 360, tuple(int(v * (0.28 + 0.72 * glow)) for v in c), 3 + int(4 * glow), cv2.LINE_AA)
        ball(img, 540 - math.cos(a) * r, base - math.sin(a) * r, 15, c)
    return img


def make(name):
    draw = {"run": road, "pendulum": pendulum, "arcs": arcs}[name]
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-an",
                          "-c:v", "libx264", "-crf", "21", "-preset", "slow", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(OUT / f"{name}.mp4")],
                         stdin=subprocess.PIPE)
    for i in range(N):
        p.stdin.write(np.clip(draw(i), 0, 255).astype(np.uint8).tobytes())
    p.stdin.close()
    p.wait()
    return name


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(3) as pool:
        print(list(pool.map(make, sys.argv[1:] or ["run", "pendulum", "arcs"])))
