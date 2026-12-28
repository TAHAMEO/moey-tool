"""Colours (0.10.0). Every setting that looks at one pixel only becomes one lookup table (LUT): exposure, contrast, highlights and
shadows, white balance, curves, the eight colours one by one, the grading wheels, a look. The export, the preview the server draws
and the player in the browser all use this same table, so what you see is what you get. What needs the pixels around (sharpness,
clarity, haze, noise, grain, blur, vignette) follows in ``detail``.
"""

from __future__ import annotations

import functools
import json
import logging
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageFilter

log = logging.getLogger(__name__)

#: Sliders, all -100..100 (or 0..100), 0 = untouched. The names and groups the pages show.
SLIDERS: dict[str, tuple[str, str, int, int]] = {
    "exposure": ("Exposure", "light", -100, 100), "brightness": ("Brightness", "light", -100, 100), "contrast": ("Contrast", "light", -100, 100),
    "highlights": ("Highlights", "light", -100, 100), "shadows": ("Shadows", "light", -100, 100), "whites": ("Whites", "light", -100, 100),
    "blacks": ("Blacks", "light", -100, 100), "fade": ("Fade", "light", 0, 100),
    "temperature": ("Temperature", "colour", -100, 100), "tint": ("Tint", "colour", -100, 100), "vibrance": ("Vibrance", "colour", -100, 100),
    "saturation": ("Saturation", "colour", -100, 100), "hue": ("Hue", "colour", -100, 100),
    "texture": ("Texture", "detail", -100, 100), "clarity": ("Clarity", "detail", -100, 100), "dehaze": ("Remove haze", "detail", -100, 100),
    "sharpen": ("Sharpness", "detail", 0, 100), "denoise": ("Remove noise", "detail", 0, 100),
    "grain": ("Grain", "effects", 0, 100), "vignette": ("Vignette", "effects", -100, 100), "blur": ("Blur", "effects", 0, 100), "glow": ("Glow", "effects", 0, 100),
}
POINT = {k for k, v in SLIDERS.items() if v[1] in ("light", "colour")}
SPATIAL = set(SLIDERS) - POINT
#: The colours of the mixer and where they stand on the colour circle (degrees).
COLOURS = {"red": 0.0, "orange": 30.0, "yellow": 58.0, "green": 120.0, "aqua": 180.0, "blue": 225.0, "purple": 272.0, "magenta": 318.0}
WHEELS = ("shadows", "midtones", "highlights", "all")
CURVES = ("rgb", "red", "green", "blue", "luma")
SIZE = 33

_W = np.array([0.2126, 0.7152, 0.0722], np.float32)

#: Ready-made looks: nothing but settings, so each can be opened and changed. name -> (label, group, settings)
LOOKS: dict[str, tuple[str, str, dict[str, Any]]] = {
    "clean": ("Clean", "Everyday", {"contrast": 10, "vibrance": 14, "highlights": -10, "shadows": 10}),
    "bright": ("Bright and airy", "Everyday", {"exposure": 16, "contrast": -8, "shadows": 30, "highlights": -18, "vibrance": 12, "fade": 8}),
    "punchy": ("Punchy", "Everyday", {"contrast": 28, "vibrance": 30, "blacks": -14, "whites": 10, "clarity": 18}),
    "soft": ("Soft skin tones", "Everyday", {"contrast": -6, "highlights": -16, "shadows": 14, "temperature": 7, "clarity": -12,
                                             "mixer": {"orange": {"s": -8, "l": 10}, "red": {"s": -8}}}),
    "teal_orange": ("Teal and orange", "Film", {"contrast": 18, "vibrance": 10, "wheels": {"shadows": {"h": 195, "s": 34}, "highlights": {"h": 36, "s": 26}},
                                                "mixer": {"blue": {"h": -18, "s": 6}, "green": {"h": 24, "s": -22}}}),
    "blockbuster": ("Blockbuster", "Film", {"contrast": 30, "blacks": -10, "saturation": -8, "clarity": 16, "wheels": {"shadows": {"h": 208, "s": 40, "l": -4}, "midtones": {"h": 32, "s": 10}, "highlights": {"h": 42, "s": 24}}}),
    "golden": ("Golden hour", "Film", {"temperature": 26, "tint": 4, "contrast": 8, "shadows": 12, "vibrance": 12, "wheels": {"highlights": {"h": 44, "s": 30}}}),
    "night": ("Blue night", "Film", {"exposure": -8, "temperature": -26, "contrast": 18, "shadows": -8, "wheels": {"shadows": {"h": 225, "s": 38}}}),
    "moody": ("Moody", "Film", {"exposure": -8, "contrast": 24, "highlights": -24, "saturation": -20, "clarity": 14, "wheels": {"shadows": {"h": 170, "s": 16}}}),
    "matrix": ("Green code", "Film", {"contrast": 24, "saturation": -30, "tint": -22, "wheels": {"shadows": {"h": 130, "s": 30}, "midtones": {"h": 110, "s": 14}}}),
    "kodak": ("Warm film", "Vintage", {"contrast": 12, "fade": 14, "temperature": 10, "saturation": -6, "grain": 22, "wheels": {"shadows": {"h": 205, "s": 10}, "highlights": {"h": 40, "s": 18}}}),
    "faded": ("Faded", "Vintage", {"contrast": -14, "fade": 38, "saturation": -24, "grain": 16, "temperature": 6}),
    "seventies": ("Seventies", "Vintage", {"contrast": 6, "fade": 22, "temperature": 24, "saturation": -12, "grain": 28, "vignette": -24, "mixer": {"blue": {"h": -26, "s": -30}, "green": {"h": -22, "s": -18}}}),
    "polaroid": ("Instant photo", "Vintage", {"exposure": 8, "contrast": -10, "fade": 26, "tint": 8, "temperature": -6, "wheels": {"shadows": {"h": 250, "s": 14}, "highlights": {"h": 52, "s": 16}}}),
    "bw": ("Black and white", "Black and white", {"saturation": -100, "contrast": 20, "clarity": 12}),
    "noir": ("Noir", "Black and white", {"saturation": -100, "contrast": 48, "blacks": -22, "vignette": -40, "grain": 22}),
    "silver": ("Silver", "Black and white", {"saturation": -100, "contrast": 6, "fade": 20, "grain": 14}),
    "neon": ("Neon", "Strong", {"contrast": 26, "vibrance": 46, "temperature": -8, "glow": 26, "wheels": {"shadows": {"h": 268, "s": 46}, "highlights": {"h": 320, "s": 20}}}),
    "gaming": ("Gaming", "Strong", {"contrast": 30, "vibrance": 48, "clarity": 34, "sharpen": 30, "blacks": -10, "wheels": {"shadows": {"h": 255, "s": 20}}}),
    "pop": ("Thumbnail pop", "Strong", {"exposure": 6, "contrast": 24, "vibrance": 42, "clarity": 26, "sharpen": 34, "shadows": 18, "highlights": -10}),
    "sunset": ("Pink sunset", "Strong", {"temperature": 14, "tint": 16, "vibrance": 24, "wheels": {"shadows": {"h": 290, "s": 26}, "highlights": {"h": 18, "s": 32}}}),
    "ice": ("Ice", "Strong", {"temperature": -34, "contrast": 16, "saturation": -14, "whites": 14, "wheels": {"highlights": {"h": 200, "s": 20}}}),
    # 0.12.0
    "food": ("Tasty food", "Everyday", {"exposure": 6, "contrast": 14, "temperature": 14, "vibrance": 28, "clarity": 14, "mixer": {"red": {"s": 14}, "orange": {"s": 14, "l": 4}, "green": {"s": 8}, "blue": {"s": -20}}}),
    "nature": ("Green outdoors", "Everyday", {"contrast": 14, "vibrance": 22, "dehaze": 16, "clarity": 10, "mixer": {"green": {"h": 8, "s": 18, "l": -6}, "yellow": {"h": 10, "s": 6}, "blue": {"s": 14, "l": -8}}}),
    "sky": ("Deep blue sky", "Everyday", {"contrast": 12, "highlights": -28, "dehaze": 14, "vibrance": 12, "mixer": {"blue": {"s": 26, "l": -18}, "aqua": {"h": 14, "s": 18, "l": -8}}}),
    "indoor": ("Take the yellow light away", "Everyday", {"temperature": -22, "tint": 5, "exposure": 8, "shadows": 18, "vibrance": 8, "mixer": {"yellow": {"s": -26}, "orange": {"s": -10, "l": 6}}}),
    "product": ("Clean product", "Everyday", {"exposure": 12, "contrast": 14, "whites": 16, "highlights": -6, "shadows": 16, "sharpen": 22, "clarity": 8, "saturation": 4}),
    "bleach": ("Bleached film", "Film", {"saturation": -46, "contrast": 38, "clarity": 24, "blacks": -10, "highlights": -8, "grain": 10}),
    "desert": ("Desert", "Film", {"temperature": 30, "contrast": 20, "saturation": -12, "dehaze": 10, "wheels": {"shadows": {"h": 28, "s": 20}, "highlights": {"h": 46, "s": 26}}, "mixer": {"blue": {"h": -30, "s": -34}, "green": {"h": -26, "s": -20}}}),
    "forest": ("Dark forest", "Film", {"exposure": -8, "contrast": 16, "highlights": -20, "temperature": -8, "wheels": {"shadows": {"h": 155, "s": 24}}, "mixer": {"green": {"h": 16, "s": -16, "l": -14}, "yellow": {"h": 18, "s": -24}}}),
    "crime": ("Cold crime series", "Film", {"exposure": -6, "contrast": 22, "saturation": -34, "temperature": -16, "clarity": 18, "vignette": -22, "wheels": {"shadows": {"h": 200, "s": 24}, "highlights": {"h": 70, "s": 10}}}),
    "romance": ("Romance", "Film", {"exposure": 8, "contrast": -8, "fade": 12, "temperature": 12, "tint": 8, "glow": 22, "clarity": -14, "wheels": {"highlights": {"h": 24, "s": 22}, "shadows": {"h": 330, "s": 10}}}),
    "anime": ("Painted sky", "Film", {"exposure": 8, "contrast": 12, "vibrance": 40, "highlights": -14, "shadows": 20, "mixer": {"blue": {"h": -8, "s": 22, "l": 8}, "green": {"h": 10, "s": 18, "l": 8}, "aqua": {"s": 20}}}),
    "portra": ("Portrait film", "Vintage", {"exposure": 8, "contrast": -4, "fade": 10, "temperature": 8, "saturation": -8, "grain": 14, "wheels": {"shadows": {"h": 165, "s": 10}, "highlights": {"h": 34, "s": 14}}, "mixer": {"orange": {"s": -6, "l": 8}, "green": {"h": 12, "s": -24}}}),
    "sepia": ("Sepia", "Vintage", {"saturation": -100, "contrast": 12, "fade": 12, "grain": 16, "vignette": -24, "wheels": {"all": {"h": 36, "s": 44}}}),
    "nineties": ("Nineties camera", "Vintage", {"contrast": 18, "saturation": 12, "temperature": -8, "tint": 6, "sharpen": 26, "grain": 24, "highlights": 14, "wheels": {"shadows": {"h": 230, "s": 16}}}),
    "expired": ("Old roll of film", "Vintage", {"contrast": -6, "fade": 30, "tint": 18, "saturation": -10, "grain": 34, "vignette": -18, "wheels": {"shadows": {"h": 285, "s": 24}, "highlights": {"h": 64, "s": 28}}}),
    "chalk": ("High contrast", "Black and white", {"saturation": -100, "contrast": 62, "whites": 24, "blacks": -26, "clarity": 26}),
    "blueprint": ("Blue tone", "Black and white", {"saturation": -100, "contrast": 16, "wheels": {"all": {"h": 214, "s": 52}}}),
    "selenium": ("Warm tone", "Black and white", {"saturation": -100, "contrast": 24, "clarity": 10, "wheels": {"shadows": {"h": 350, "s": 14}, "highlights": {"h": 42, "s": 14}}}),
    "cyber": ("Night city", "Strong", {"contrast": 28, "vibrance": 36, "temperature": -18, "glow": 18, "wheels": {"shadows": {"h": 190, "s": 42}, "highlights": {"h": 312, "s": 30}}, "mixer": {"orange": {"h": -20}, "yellow": {"h": -40, "s": 10}}}),
    "candy": ("Candy", "Strong", {"exposure": 12, "contrast": -4, "fade": 10, "vibrance": 44, "tint": 14, "wheels": {"shadows": {"h": 300, "s": 18}, "highlights": {"h": 190, "s": 12}}}),
    "fire": ("Fire", "Strong", {"contrast": 30, "temperature": 34, "vibrance": 20, "blacks": -16, "wheels": {"shadows": {"h": 4, "s": 36}, "highlights": {"h": 40, "s": 36}}, "mixer": {"blue": {"s": -50}}}),
}


def _num(v: Any, lo: float, hi: float, default: float = 0.0) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(x) else max(lo, min(hi, x))


def clean(raw: Any) -> dict[str, Any]:
    """Only known settings, inside their limits; what is at rest is left out."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for key, (_label, _group, lo, hi) in SLIDERS.items():
        if (v := round(_num(raw.get(key), lo, hi), 1)) != 0:
            out[key] = v
    curves = {}
    for name in CURVES:
        points = (raw.get("curves") or {}).get(name) if isinstance(raw.get("curves"), dict) else None
        if not isinstance(points, list):
            continue
        got = sorted({round(_num(p[0], 0, 1), 4): round(_num(p[1], 0, 1), 4) for p in points[:16] if isinstance(p, (list, tuple)) and len(p) >= 2}.items())
        if len(got) >= 2 and any(abs(x - y) > 0.002 for x, y in got):
            curves[name] = [list(p) for p in got]
    if curves:
        out["curves"] = curves
    for part, names, keys in (("mixer", COLOURS, ("h", "s", "l")), ("wheels", WHEELS, ("h", "s", "l"))):
        got = {}
        for name in names:
            one = (raw.get(part) or {}).get(name) if isinstance(raw.get(part), dict) else None
            if isinstance(one, dict):
                vals = {k: round(_num(one.get(k), *((0, 360) if part == "wheels" and k == "h" else (0, 100) if part == "wheels" and k == "s" else (-100, 100))), 1) for k in keys}
                if vals["s"] or vals["l"] or (part == "mixer" and vals["h"]):
                    got[name] = {k: v for k, v in vals.items() if v}
        if got:
            out[part] = got
    if raw.get("look") in LOOKS:
        out["look"] = raw["look"]
        out["look_amount"] = round(_num(raw.get("look_amount", 100), 0, 100, 100), 1)
    if isinstance(raw.get("lut"), str) and raw["lut"]:
        out["lut"] = raw["lut"][:80]
        out["lut_amount"] = round(_num(raw.get("lut_amount", 100), 0, 100, 100), 1)
    return out


# ------------------------------------------------------------------ the table
def _curve(points: list[list[float]]):
    """A smooth curve through the points that never swings past them (monotone cubic)."""
    x, y = np.array([p[0] for p in points], np.float64), np.array([p[1] for p in points], np.float64)
    if len(x) == 2:
        return lambda v: np.interp(v, x, y).astype(np.float32)
    h, d = np.diff(x), np.diff(y) / np.maximum(np.diff(x), 1e-6)
    m = np.zeros_like(x)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(x) - 1):
        m[i] = 0.0 if d[i - 1] * d[i] <= 0 else 3 * (h[i - 1] + h[i]) / ((2 * h[i] + h[i - 1]) / d[i - 1] + (h[i] + 2 * h[i - 1]) / d[i])

    def at(v: np.ndarray) -> np.ndarray:
        k = np.clip(np.searchsorted(x, v, side="right") - 1, 0, len(h) - 1)
        t = np.clip((v - x[k]) / h[k], 0, 1)
        out = ((1 + 2 * t) * (1 - t) ** 2 * y[k] + t * (1 - t) ** 2 * h[k] * m[k] + t * t * (3 - 2 * t) * y[k + 1] + t * t * (t - 1) * h[k] * m[k + 1])
        return np.clip(out, 0, 1).astype(np.float32)

    return at


def _hsv(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb.reshape(1, -1, 3).astype(np.float32), cv2.COLOR_RGB2HSV).reshape(-1, 3)


def _rgb(hsv: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(hsv.reshape(1, -1, 3).astype(np.float32), cv2.COLOR_HSV2RGB).reshape(-1, 3)


def _tone(hue: float) -> np.ndarray:
    """A pure colour of the circle without its brightness: what is added to tint something."""
    c = _rgb(np.array([[hue % 360, 1.0, 1.0]], np.float32))[0]
    return c - float(c @ _W)


def _smooth(x: np.ndarray, a: float, b: float) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _points(rgb: np.ndarray, s: dict[str, Any]) -> np.ndarray:
    """The settings on an (n, 3) list of colours, 0-1."""
    g = {k: float(s.get(k, 0)) / 100 for k in POINT}
    c = rgb.astype(np.float32)
    if g["temperature"] or g["tint"]:
        gain = np.array([1 + 0.32 * g["temperature"] + 0.10 * g["tint"], 1 - 0.20 * g["tint"], 1 - 0.36 * g["temperature"] + 0.10 * g["tint"]], np.float32)
        gain /= float(gain @ _W)  # the brightness stays
        c = c * gain
    if g["exposure"]:  # stops, in light and not in numbers, with a soft shoulder instead of burnt whites
        lin = np.power(np.clip(c, 0, None), 2.2) * 2 ** (2.0 * g["exposure"])
        if g["exposure"] > 0:
            over = np.clip(lin - 0.7, 0, None)
            lin = np.where(lin > 0.7, 0.7 + 0.3 * (1 - np.exp(-over / 0.3)), lin)
        c = np.power(np.clip(lin, 0, None), 1 / 2.2)
    if g["brightness"]:
        c = np.power(np.clip(c, 0, 1), 2 ** (-1.1 * g["brightness"]))
    if g["blacks"] or g["whites"]:
        c = c + g["blacks"] * 0.18 * np.power(1 - np.clip(c, 0, 1), 4) + g["whites"] * 0.20 * np.power(np.clip(c, 0, 1), 4)
    if g["shadows"] or g["highlights"]:
        y = np.clip(c @ _W, 0, 1)
        # both curves keep rising everywhere, so full strength never turns light and dark round
        lift = g["shadows"] * (2.3 if g["shadows"] > 0 else 0.95) * y * (1 - y) ** 3 + g["highlights"] * (2.3 if g["highlights"] < 0 else 0.95) * (1 - y) * y ** 3
        new = np.clip(y + lift, 0, 1)
        c = np.where(y[:, None] > 0.02, c * (new / np.maximum(y, 0.02))[:, None], c + (new - y)[:, None])
    if g["contrast"]:
        k = g["contrast"]
        x = np.clip(c, 0, 1)
        if k > 0:
            s_curve = np.where(x < 0.5, 0.5 * np.power(2 * x, 1 + 1.3 * k), 1 - 0.5 * np.power(2 * (1 - x), 1 + 1.3 * k))
            c = s_curve
        else:
            c = 0.5 + (x - 0.5) * (1 + 0.65 * k)
    c = np.clip(c, 0, 1)
    curves = s.get("curves") or {}
    if curves:
        if "luma" in curves:
            y = np.clip(c @ _W, 0, 1)
            c = np.clip(c * (_curve(curves["luma"])(y) / np.maximum(y, 1e-3))[:, None], 0, 1)
        if "rgb" in curves:
            c = _curve(curves["rgb"])(c)
        for i, name in enumerate(("red", "green", "blue")):
            if name in curves:
                c[:, i] = _curve(curves[name])(c[:, i])
    mixer = s.get("mixer") or {}
    if mixer or g["hue"]:
        hsv = _hsv(np.clip(c, 0, 1))
        hue, turn, sat, light = hsv[:, 0].copy(), np.zeros(len(hsv), np.float32), np.zeros(len(hsv), np.float32), np.zeros(len(hsv), np.float32)
        names, at = list(COLOURS), list(COLOURS.values())
        for i, name in enumerate(names):
            one = mixer.get(name)
            if not one:
                continue
            left, right = (at[i] - at[i - 1]) % 360, (at[(i + 1) % len(at)] - at[i]) % 360
            away = (hue - at[i] + 180) % 360 - 180
            w = np.where(away < 0, 1 - np.clip(-away / left, 0, 1), 1 - np.clip(away / right, 0, 1)) * np.clip(hsv[:, 1] * 4, 0, 1)  # greys have no colour
            turn += w * float(one.get("h", 0)) * 0.35
            sat += w * float(one.get("s", 0)) / 100
            light += w * float(one.get("l", 0)) / 100
        hsv[:, 0] = (hue + turn + 180 * g["hue"]) % 360
        hsv[:, 1] = np.clip(hsv[:, 1] * (1 + sat), 0, 1)
        y0 = c @ _W
        c = _rgb(hsv)
        if mixer:
            y1 = np.maximum(c @ _W, 1e-3)
            keep = np.clip(y0 * (1 + 0.6 * light), 0, 1) / y1
            c = np.clip(c * np.where((turn != 0) | (light != 0), keep, 1.0)[:, None], 0, 1)
    if g["vibrance"] or g["saturation"]:
        y = (c @ _W)[:, None]
        most, least = c.max(1), c.min(1)
        have = np.where(most > 0, (most - least) / np.maximum(most, 1e-4), 0)
        skin = np.clip(1 - np.abs((_hsv(np.clip(c, 0, 1))[:, 0] - 26 + 180) % 360 - 180) / 26, 0, 1)
        k = 1 + g["saturation"] * (1.0 if g["saturation"] < 0 else 1.1) + g["vibrance"] * 0.95 * (1 - have) * (1 - 0.55 * skin * (g["vibrance"] > 0))
        c = y + (c - y) * np.maximum(k, 0)[:, None]
    wheels = s.get("wheels") or {}
    if wheels:
        y = np.clip(c @ _W, 0, 1)
        dark, bright = 1 - _smooth(y, 0.05, 0.60), _smooth(y, 0.40, 0.95)
        parts = {"shadows": dark, "highlights": bright, "midtones": np.clip(1 - np.abs(y - 0.5) * 2.1, 0, 1), "all": np.ones_like(y)}
        room = np.sqrt(np.clip(y * (1 - y) * 4, 0, 1)) * 0.75 + 0.25  # black stays black, white white
        for name, one in wheels.items():
            w = parts[name] * room
            c = c + (w * float(one.get("s", 0)) / 100 * 0.42)[:, None] * _tone(float(one.get("h", 0))) + (w * float(one.get("l", 0)) / 100 * 0.35)[:, None]
    if g["fade"]:
        c = c * (1 - 0.20 * g["fade"]) + 0.16 * g["fade"]
    return np.clip(c, 0, 1)


def _mix(settings: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """(the owner's own settings, the look scaled to its strength)"""
    name = settings.get("look")
    if name not in LOOKS:
        return settings, None
    k = float(settings.get("look_amount", 100)) / 100
    look: dict[str, Any] = {}
    for key, v in LOOKS[name][2].items():
        if isinstance(v, dict):
            look[key] = {n: {p: (x if p == "h" and key == "wheels" else x * k) for p, x in one.items()} for n, one in v.items()}
        else:
            look[key] = v * k
    return settings, look


@functools.lru_cache(maxsize=1)
def _grid() -> np.ndarray:
    r = np.linspace(0, 1, SIZE, dtype=np.float32)
    b, g, red = np.meshgrid(r, r, r, indexing="ij")  # red runs fastest, as in a .cube file and in Pillow
    return np.stack([red.ravel(), g.ravel(), b.ravel()], 1)


@functools.lru_cache(maxsize=64)
def _table(key: str, lut: str, mtime: float) -> np.ndarray | None:
    settings = json.loads(key)
    own, look = _mix(settings)
    base = _grid()
    c = _points(base, own)
    if look:
        c = _points(c, look)
    if lut and (cube := read_cube(Path(lut))) is not None:
        k = float(settings.get("lut_amount", 100)) / 100
        c = c * (1 - k) + _sample(cube, c) * k
    return None if np.abs(c - base).max() < 0.002 else c


def table(settings: dict[str, Any], lut_file: Path | None = None) -> np.ndarray | None:
    """(33³, 3) floats, or None when the settings change no colour."""
    if not any(k in settings for k in (*POINT, "curves", "mixer", "wheels", "look", "lut")):
        return None
    lut = str(lut_file) if lut_file and lut_file.exists() else ""
    return _table(json.dumps({k: v for k, v in settings.items() if k not in SPATIAL}, sort_keys=True), lut, lut_file.stat().st_mtime if lut else 0.0)


def read_cube(path: Path) -> np.ndarray | None:
    """An own .cube file as (n, n, n, 3), blue slowest."""
    try:
        size, rows = 0, []
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            part = line.split()
            if len(part) == 2 and part[0] == "LUT_3D_SIZE":
                size = int(part[1])
            elif len(part) == 3 and (part[0][0].isdigit() or part[0][0] in "-."):
                rows.append([float(x) for x in part])
        a = np.array(rows, np.float32)
        return np.clip(a, 0, 1).reshape(size, size, size, 3) if 2 <= size <= 65 and len(a) == size ** 3 else None
    except (OSError, ValueError):
        return None


def _sample(cube: np.ndarray, c: np.ndarray) -> np.ndarray:
    n = cube.shape[0]
    p = np.clip(c, 0, 1) * (n - 1)
    lo = np.minimum(p.astype(int), n - 2)
    f = p - lo
    out = np.zeros_like(c)
    for i in range(8):
        d = np.array([i & 1, i >> 1 & 1, i >> 2 & 1])
        w = np.prod(np.where(d, f, 1 - f), axis=1)
        at = lo + d
        out += w[:, None] * cube[at[:, 2], at[:, 1], at[:, 0]]
    return out


def strip(settings: dict[str, Any], lut_file: Path | None = None) -> np.ndarray:
    """The table as a picture (33 squares side by side) for the player in the browser."""
    t = table(settings, lut_file)
    c = (_grid() if t is None else t).reshape(SIZE, SIZE, SIZE, 3)  # blue, green, red
    return np.concatenate([(c[b] * 255 + 0.5).astype(np.uint8) for b in range(SIZE)], axis=1)


def apply_table(rgb: np.ndarray, t: np.ndarray | None) -> np.ndarray:
    if t is None:
        return rgb
    im = Image.fromarray(np.ascontiguousarray(rgb))
    return np.array(im.filter(_filter(id(t), t)))  # a copy: Pillow gives a picture that can't be written to


_FILTERS: dict[int, tuple[np.ndarray, ImageFilter.Color3DLUT]] = {}


def _filter(key: int, t: np.ndarray) -> ImageFilter.Color3DLUT:
    hit = _FILTERS.get(key)
    if hit is None or hit[0] is not t:
        if len(_FILTERS) > 64:
            _FILTERS.clear()
        hit = _FILTERS[key] = (t, ImageFilter.Color3DLUT(SIZE, t.ravel().tolist()))
    return hit[1]


# ------------------------------------------------------------------ what needs the pixels around
def soften(a: np.ndarray, sigma: float) -> np.ndarray:
    """A Gaussian blur; a wide one is made on a smaller copy, which nobody can tell apart and takes a tenth of the time."""
    n = int(sigma / 3.5)
    if n < 2 or min(a.shape[:2]) < 8 * n:
        return cv2.GaussianBlur(a, (0, 0), max(0.3, sigma))
    h, w = a.shape[:2]
    small = cv2.resize(a, (max(2, w // n), max(2, h // n)), interpolation=cv2.INTER_AREA)
    return cv2.resize(cv2.GaussianBlur(small, (0, 0), sigma / n), (w, h), interpolation=cv2.INTER_LINEAR)


def detail(rgb: np.ndarray, settings: dict[str, Any], *, scale: float = 1.0, seed: int = 0) -> np.ndarray:
    """Sharpness, clarity, haze, noise, grain, blur, glow, vignette. ``scale``: picture size against 1080 on its short side,
    so a small preview looks like the large result."""
    _, look = _mix(settings)
    v = {k: max(SLIDERS[k][2], min(SLIDERS[k][3], float(settings.get(k, 0)) + float((look or {}).get(k, 0)))) / 100 for k in SPATIAL}
    if not any(v.values()):
        return rgb
    out = rgb
    px = max(0.2, scale)
    if v["denoise"]:
        k = v["denoise"]
        soft = cv2.bilateralFilter(out, 0, 8 + 42 * k, max(0.8, (1.2 + 2.6 * k) * px))
        out = cv2.addWeighted(out, 1 - min(1, 0.4 + k), soft, min(1, 0.4 + k), 0)
    if v["dehaze"]:
        out = _dehaze(out, v["dehaze"], px)
    if v["clarity"] or v["texture"]:
        f = out.astype(np.float32)
        y = f @ _W
        if v["clarity"]:
            broad = y - soften(y, 28 * px)
            mid = 1 - np.abs(y / 127.5 - 1) ** 2  # the middle tones, no halos in the bright and dark ends
            f += (broad * mid * 0.75 * v["clarity"])[..., None]
        if v["texture"]:
            fine = cv2.GaussianBlur(y, (0, 0), max(0.5, 1.0 * px)) - cv2.GaussianBlur(y, (0, 0), 5 * px)
            f += (fine * 1.1 * v["texture"])[..., None]
        out = np.clip(f, 0, 255).astype(np.uint8)
    if v["sharpen"]:
        soft = cv2.GaussianBlur(out, (0, 0), max(0.6, 1.3 * px))
        out = cv2.addWeighted(out, 1 + 1.5 * v["sharpen"], soft, -1.5 * v["sharpen"], 0)
    if v["glow"]:
        bright = np.clip(out.astype(np.float32) - 110, 0, None) * 1.6
        halo = soften(bright, 22 * px)
        out = np.clip(255 - (255 - out.astype(np.float32)) * (1 - np.clip(halo * 0.9 * v["glow"] / 255, 0, 1)), 0, 255).astype(np.uint8)
    if v["blur"]:
        out = soften(out, 40 * v["blur"] ** 1.6 * px)
    if v["vignette"]:
        h, w = out.shape[:2]
        fall = _vignette(w, h) * abs(v["vignette"]) * 0.85
        f = out.astype(np.float32)
        out = np.clip(f * (1 - fall) if v["vignette"] < 0 else f + (255 - f) * fall, 0, 255).astype(np.uint8)
    if v["grain"]:
        h, w = out.shape[:2]
        rng = np.random.default_rng(seed)
        gh, gw = max(2, round(h / max(1, 1.4 * px))), max(2, round(w / max(1, 1.4 * px)))
        noise = cv2.resize(rng.standard_normal((gh, gw), np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
        y = out.astype(np.float32) @ _W / 255
        out = np.clip(out.astype(np.float32) + (noise * 26 * v["grain"] * (0.35 + 0.65 * (1 - np.abs(2 * y - 1))))[..., None], 0, 255).astype(np.uint8)
    return out


@functools.lru_cache(maxsize=8)
def _vignette(w: int, h: int) -> np.ndarray:
    y, x = np.ogrid[-1:1:h * 1j, -1:1:w * 1j]
    return _smooth(np.sqrt(x * x + y * y).astype(np.float32), 0.45, 1.42)[..., None]


def _dehaze(rgb: np.ndarray, k: float, px: float) -> np.ndarray:
    f = rgb.astype(np.float32) / 255
    if k < 0:
        return np.clip((f * (1 + 0.45 * k) - 0.38 * k) * 255, 0, 255).astype(np.uint8)
    veil = soften(cv2.erode(f.min(2), np.ones((max(3, int(9 * px) | 1),) * 2, np.uint8)), 16 * px)
    air = max(0.6, float(np.percentile(veil, 99.5)))
    t = np.clip(1 - 0.85 * k * veil / air, 0.25, 1)[..., None]
    out = (f - air) / t + air
    y = (out @ _W)[..., None]
    return np.clip((y + (out - y) * (1 + 0.15 * k)) * 255, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ by itself
def suggest(rgb: np.ndarray, faces: list[tuple[float, float, float, float]] | None = None) -> tuple[dict[str, Any], list[str]]:
    """What a careful editor would set for this picture, in the same sliders you have, and why (0.10.0: "Make it look good").
    ``faces`` as shares of the picture. A face's own skin tone is never "corrected"; it is only lifted out of a shadow."""
    k = 480 / max(rgb.shape[:2])
    small = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else rgb
    f = small.astype(np.float32) / 255
    y = f @ _W
    p1, p50, p99 = (float(x) for x in np.percentile(y, (1, 50, 99)))
    out: dict[str, Any] = {}
    why: list[str] = []
    face, lit = None, None
    for x0, y0, x1, y1 in faces or []:
        h, w = y.shape
        part = y[max(0, int(y0 * h)):int(y1 * h), max(0, int(x0 * w)):int(x1 * w)]
        if part.size > 30 and (face is None or float(np.median(part)) > face):
            face, lit = float(np.median(part)), small[max(0, int(y0 * h)):int(y1 * h), max(0, int(x0 * w)):int(x1 * w)]
    dark_scene = p50 < 0.22 and p99 > 0.75
    if face is not None and face < 0.26 and p50 > face * 1.4:
        out["shadows"] = 34
        why.append("The face was in the shadow: shadows lifted")
    elif p50 < 0.36 and not dark_scene:
        out["exposure"] = round(min(34, (0.40 - p50) * 130))
        out["shadows"] = 14
        why.append("The picture was dark: more light")
    elif p50 > 0.66:
        out["exposure"] = -round(min(26, (p50 - 0.62) * 90))
        out["highlights"] = -22
        why.append("The picture was too bright: toned down")
    if float((y > 0.97).mean()) > 0.03:
        out["highlights"] = min(out.get("highlights", 0), -28)
        why.append("Burnt-out parts brought back")
    spread = p99 - p1
    if spread < 0.72:
        out["whites"] = round(min(30, (0.95 - p99) * 90)) if p99 < 0.93 else 0
        out["blacks"] = -round(min(26, max(0.0, p1 - 0.03) * 150))
        out["contrast"] = round(min(26, (0.86 - spread) * 60))
        if out.get("shadows"):  # deep blacks and strong contrast would take away the light it just got
            out["blacks"], out["contrast"] = max(-6, out["blacks"]), min(8, out["contrast"])
        why.append("The picture was flat: " + ("brighter whites" if out.get("shadows") else "deeper blacks, brighter whites"))
    else:
        out["contrast"] = 8
    most, least = f.max(2), f.min(2)
    sat = float(((most - least) / np.maximum(most, 0.05)).mean())
    grey = (most - least < 0.16) & (y > 0.18) & (y < 0.92)
    if float(grey.mean()) > 0.05:
        r, g, b = (float(f[..., i][grey].mean()) for i in range(3))
        # few grey parts between strong colours (a red suit) say little about the light: then only a little is corrected
        sure = min(1.0, float(grey.mean()) / 0.3) * min(1.0, max(0.25, 1.35 - sat))
        warm = (r - b) / max(0.1, g) * sure
        if abs(warm) > 0.05:
            out["temperature"] = -round(max(-24, min(24, warm * 95)))
            why.append("White balance: the greys were too " + ("orange" if warm > 0 else "blue"))
        green = (g - (r + b) / 2) / max(0.1, g) * sure
        if abs(green) > 0.03:
            out["tint"] = round(max(-18, min(18, green * 130)))
            why.append("White balance: a " + ("green" if green > 0 else "pink") + " cast taken out")
    if 0.03 < sat < 0.42:
        out["vibrance"] = round(min(30, (0.46 - sat) * 85))
        why.append("The colours were pale: livelier, skin left natural")
    grey8 = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    if float(cv2.Laplacian(grey8, cv2.CV_64F).var()) < 220:
        out["sharpen"] = 26
        out["clarity"] = 10
        why.append("A little soft: sharpened")
    else:
        out["clarity"] = 12
    noise = float(np.median(np.abs(cv2.Laplacian(cv2.resize(rgb, None, fx=min(1, 900 / max(rgb.shape[:2])), fy=min(1, 900 / max(rgb.shape[:2]))), cv2.CV_32F))))
    if p50 < 0.3 and noise > 9:
        out["denoise"] = 30
        why.append("Noise from the dark taken out")
    burnt = float((most > 0.98).mean())
    if p50 <= 0.62:  # never darker than it was, except where it was too bright; a dark picture and a face in the shadow really come out lighter
        def level(area: np.ndarray) -> float:
            return float(np.median((apply_table(area, table({k: v for k, v in out.items() if v}, None)).astype(np.float32) / 255) @ _W))

        aims = [(small, max(p50 * 0.98, min(0.34, p50 * 1.6)) if "exposure" in out and p50 < 0.36 and (face or 0) < 0.4 else p50 * 0.98)]
        if out.get("shadows") == 34 and face is not None and lit is not None:
            aims.append((lit, min(0.36, face * 1.45)))
        for _ in range(10):
            short = max(aim - level(area) for area, aim in aims)
            if short <= 0.005 or out.get("exposure", 0) >= 60:
                break
            had = out.get("exposure", 0)
            out["exposure"] = round(min(60, had + 3 + short * 90))
            if had and float((apply_table(small, table({k: v for k, v in out.items() if v}, None)).max(2) > 250).mean()) > burnt + 0.03:  # not at the price of the bright parts
                out["exposure"] = had
                break
    return {k: v for k, v in out.items() if v}, why or ["The picture was already good: only a little more depth"]
