"""Draws the five landscapes of 0.12.0 (mountains, beach, city, desert, forest). Made for CLIPFORGE; no photos of others."""

from pathlib import Path

import cv2
import numpy as np

OUT = Path(__file__).resolve().parent.parent / "backend/clipforge/assets/backgrounds"
W, H = 1920, 1080
S = 2  # drawn twice as large
w, h = W * S // 2, H * S // 2
F = np.float32


def sky(stops):
    y = np.linspace(0, 1, h)
    xs = [s[0] for s in stops]
    c = np.stack(
        [np.interp(y, xs, [s[1][k] for s in stops]) for k in range(3)], 1
    ).astype(F)
    return np.repeat(c[:, None], w, 1)


def noise(rng, n, rough=0.55, base=3):
    x = np.linspace(0, 1, n)
    y = np.zeros(n)
    for o in range(8):
        k = base * 2**o + 2
        y += np.interp(x * (k - 2), np.arange(k), rng.uniform(-1, 1, k)) * rough**o
    return y


def ridge(im, rng, at, high, colour, fog, rough=0.5, base=3):
    top = (at - high * noise(rng, w, rough, base)) * h
    y = np.arange(h)[:, None]
    m = np.clip(y - top[None], 0, 1)[..., None]
    d = np.clip((y - top[None]) / (0.35 * h), 0, 1)[..., None]
    c = np.array(colour, F) * (1 - d) + np.array(fog, F) * d
    return im * (1 - m) + c * m


def sun(im, x, y, r, c, glow):
    yy, xx = np.mgrid[0:h, 0:w].astype(F)
    d = np.hypot(xx - x * w, yy - y * h)
    im = im + np.array(c, F) * (glow * np.exp(-((d / (r * 7 * h)) ** 1.1)))[..., None]
    m = np.clip(r * h - d + 0.5, 0, 1)[..., None]
    return im * (1 - m) + np.array((255, 255, 246), F) * m


def clouds(rng, sx, sy):
    c = np.zeros((h, w), F)
    for o in range(6):
        k = 2**o
        c += (
            cv2.resize(
                rng.random((max(2, int(sy * k)), max(2, int(sx * k)))).astype(F),
                (w, h),
                interpolation=cv2.INTER_CUBIC,
            )
            * 0.55**o
        )
    c -= c.min()
    return c / c.max()


def save(im, name):
    im = np.clip(
        im + np.random.default_rng(1).normal(0, 1.6, (h, w, 1)), 0, 255
    ).astype(np.uint8)
    im = cv2.resize(im, (1600, 900), interpolation=cv2.INTER_AREA)
    cv2.imwrite(f"{OUT}/{name}.jpg", im[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, 84])
    return im


out = []
# mountains in the morning
r = np.random.default_rng(4)
im = sky(
    [
        (0, (64, 112, 178)),
        (0.45, (240, 178, 150)),
        (0.62, (255, 222, 178)),
        (1, (255, 226, 190)),
    ]
)
im = sun(im, 0.66, 0.46, 0.035, (255, 190, 110), 0.9)
c = (
    np.clip(clouds(r, 3, 7) - 0.55, 0, 1)[..., None]
    * 2.0
    * np.clip(1 - np.arange(h) / (0.6 * h), 0, 1)[:, None, None]
)
im = im * (1 - c * 0.7) + np.array((255, 214, 196), F) * c * 0.7
for at, hi, col, fog, ba in (
    (0.52, 0.10, (150, 136, 170), (230, 190, 180), 4),
    (0.62, 0.10, (104, 104, 146), (196, 160, 168), 5),
    (0.74, 0.09, (58, 74, 108), (120, 110, 136), 6),
    (0.90, 0.07, (22, 38, 56), (34, 52, 70), 9),
):
    im = ridge(im, r, at, hi, col, fog, base=ba)
out.append(save(im, "mountains"))
# the sea
r = np.random.default_rng(8)
im = sky([(0, (36, 132, 206)), (0.5, (168, 222, 240)), (1, (168, 222, 240))])
c = np.clip(clouds(r, 3, 9) - 0.5, 0, 1)[..., None] * 2.2
im = im * (1 - c) + np.array((255, 255, 255), F) * c
yy, xx = np.mgrid[0:h, 0:w].astype(F)
hor = 0.5 * h
sea = yy > hor
z = (yy - hor) / (h - hor) + 1e-3
wave = np.sin(
    xx * 0.012 / np.maximum(z, 0.02) * 0.35
    + 7 * np.sin(yy * 0.04 / np.maximum(z, 0.03))
) * np.sin(yy * 0.9 / np.maximum(z * 3, 0.1))
base = (
    np.array((14, 116, 160), F) * (1 - z[..., None])
    + np.array((52, 186, 190), F) * z[..., None]
)
s = base + (26 * wave * np.clip(z * 2, 0.2, 1))[..., None]
im = np.where(sea[..., None], s, im)
shore = (0.80 + 0.035 * np.sin(np.arange(w) / w * 7 + 1) + 0.01 * noise(r, w)) * h
d = yy - shore[None]
foam = np.exp(-((d / (0.012 * h)) ** 2))[..., None]
sand = (
    np.array((240, 214, 168), F)
    + r.normal(0, 5, (h, w, 1)).astype(F)
    - np.clip(30 - np.abs(d) * 0.35, 0, 30)[..., None]
)
m = np.clip(d, 0, 1)[..., None]
im = im * (1 - m) + sand * m
im = im * (1 - foam * 0.9) + 255 * foam * 0.9
out.append(save(im, "beach"))
# a city in the evening
r = np.random.default_rng(3)
im = sky(
    [
        (0, (18, 20, 58)),
        (0.45, (110, 52, 120)),
        (0.72, (255, 128, 96)),
        (1, (255, 170, 110)),
    ]
)
im = sun(im, 0.3, 0.70, 0.05, (255, 140, 80), 0.7)
for layer, (bot, lo, hi, col) in enumerate(
    (
        (1, 0.36, 0.58, (92, 54, 104)),
        (1, 0.26, 0.52, (52, 36, 78)),
        (1, 0.10, 0.40, (18, 16, 38)),
    )
):
    x = -20
    while x < w:
        bw = int(r.integers(50, 150))
        bh = int(r.uniform(lo, hi) * h * (0.9 if layer else 0.8))
        y0 = h - bh
        im[y0:, max(0, x) : x + bw] = np.array(col, F) * (0.92 + 0.16 * r.random())
        if r.random() < 0.25:
            im[
                max(0, y0 - int(0.06 * h)) : y0,
                max(0, x + bw // 2 - 2) : x + bw // 2 + 2,
            ] = col
        for yy_ in range(y0 + 14, h, 22):
            for xx_ in range(max(0, x) + 9, x + bw - 10, 17):
                if r.random() < (0.12, 0.22, 0.34)[layer]:
                    im[yy_ : yy_ + 10, xx_ : xx_ + 8] = np.array((255, 214, 130), F) * (
                        r.uniform(0.55, 1)
                    )
        x += bw + int(r.integers(-6, 14))
g = cv2.GaussianBlur(im, (0, 0), 14)
im = np.maximum(im, im * 0.8 + g * 0.32)
out.append(save(im, "city"))
# dunes
r = np.random.default_rng(12)
im = sky([(0, (86, 150, 190)), (0.5, (252, 214, 170)), (1, (252, 214, 170))])
im = sun(im, 0.24, 0.24, 0.03, (255, 214, 150), 0.6)
for at, hi, a, b, ba in (
    (0.52, 0.05, (226, 158, 100), (240, 186, 130), 2),
    (0.63, 0.07, (206, 126, 72), (236, 170, 108), 2),
    (0.80, 0.09, (168, 88, 48), (224, 146, 84), 1),
):
    im = ridge(im, r, at, hi, a, b, rough=0.28, base=ba)
out.append(save(im, "desert"))
# forest in the fog
r = np.random.default_rng(21)
im = sky([(0, (196, 214, 206)), (1, (222, 232, 220))])
im = sun(im, 0.55, 0.28, 0.0001, (70, 60, 30), 0.6)
for k, (at, col, n, size) in enumerate(
    (
        (0.60, (150, 178, 166), 70, 0.20),
        (0.72, (92, 130, 114), 52, 0.28),
        (0.86, (42, 78, 64), 34, 0.40),
        (1.04, (14, 34, 30), 20, 0.56),
    )
):
    lay = np.zeros((h, w), np.uint8)
    for x in np.sort(r.uniform(-0.03, 1.03, n)):
        t = size * r.uniform(0.7, 1.15) * h
        cx = x * w
        by = at * h + r.uniform(-0.02, 0.02) * h
        top = by - t
        cv2.rectangle(
            lay,
            (int(cx - t * 0.012), int(by - t * 0.2)),
            (int(cx + t * 0.012), int(by + h * 0.1)),
            255,
            -1,
        )
        for i in range(11):
            f = i / 11
            yy0 = top + t * f * 0.92
            wd = t * 0.23 * (0.12 + f) * r.uniform(0.85, 1.12)
            cv2.fillPoly(
                lay,
                [
                    np.int32(
                        [
                            [cx, yy0 - t * 0.03],
                            [cx + wd, yy0 + t * 0.12],
                            [cx + wd * 0.35, yy0 + t * 0.10],
                            [cx, yy0 + t * 0.12],
                            [cx - wd * 0.35, yy0 + t * 0.10],
                            [cx - wd, yy0 + t * 0.12],
                        ]
                    )
                ],
                255,
                cv2.LINE_AA,
            )
    lay[int(at * h) :] = 255
    m = (lay / 255.0).astype(F)[..., None]
    fade = np.clip((np.arange(h) - (at - size * 0.9) * h) / (size * h), 0, 1)[
        :, None, None
    ]
    im = (
        im * (1 - m)
        + (
            np.array(col, F) * (1 - 0.35 * fade)
            + np.array((214, 226, 216), F) * 0.35 * fade
        )
        * m
    )
out.append(save(im, "forest"))
