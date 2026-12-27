"""Words on a picture (0.8.6), set the way a designer would: a photo from Pexels or your own, and one line of text.

What makes it look professional is decided here, not left to luck:

* **Place**: a map of what matters in the picture (faces, people, detail) is made first; the words go where it is calm,
  as large as they fit there, never on a face.
* **Reading**: the brightness under the words decides white or dark letters, and a soft shade in the picture's own
  colour is added only as strong as the contrast needs.
* **Colour**: the accent is a colour that is already in the photo.
* **Type**: every look has its own pair of fonts, line breaks of even length and spacing measured on the letters.

Hindi and Urdu are shaped by libass where Pillow can't do it (Windows).
"""

from __future__ import annotations

import colorsys
import functools
import logging
import math
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..vendor.autoclip import captions as vcaptions
from .speech import font_covers, script_of

log = logging.getLogger(__name__)

#: Shapes: what they are for, and their size.
SHAPES: dict[str, tuple[str, tuple[int, int] | None]] = {
    "keep": ("As the picture is", None),
    "9:16": ("Story, Reel or Short", (1080, 1920)),
    "4:5": ("Instagram post", (1080, 1350)),
    "1:1": ("Square post", (1080, 1080)),
    "16:9": ("YouTube thumbnail", (1920, 1080)),
}
STYLES: dict[str, tuple[str, str]] = {
    "poster": ("Poster", "Tall heavy capitals, every line as wide as the others"),
    "editorial": ("Magazine", "An elegant serif headline with a fine line"),
    "clean": ("Clean", "Modern heavy sans, plenty of room"),
    "cinema": ("Film title", "Wide-spaced capitals in the middle, like a film"),
    "behind": ("Behind the person", "One huge word that stands behind the person"),
    "label": ("Labels", "Every line on its own strip, easy to read on any picture"),
    "card": ("Card", "The picture on a card with the words under it"),
    "quote": ("Quote", "A quotation mark, serif letters and who said it"),
}
#: Fonts of each look: English, Hindi, Urdu; then the small line.
_FONTS = {
    "poster": ("Anton-Regular.ttf", "Teko-Bold.ttf", "NotoNaskhArabic-Bold.ttf", "Montserrat-ExtraBold.ttf"),
    "editorial": ("DMSerifDisplay-Regular.ttf", "NotoSansDevanagari-Bold.ttf", "NotoNaskhArabic-Bold.ttf", "Outfit-Bold.ttf"),
    "clean": ("Manrope-ExtraBold.ttf", "Poppins-ExtraBold.ttf", "NotoNaskhArabic-Bold.ttf", "Manrope-ExtraBold.ttf"),
    "cinema": ("Outfit-Bold.ttf", "Poppins-ExtraBold.ttf", "NotoNaskhArabic-Bold.ttf", "Outfit-Bold.ttf"),
    "behind": ("Anton-Regular.ttf", "Teko-Bold.ttf", "NotoNaskhArabic-Bold.ttf", "Manrope-ExtraBold.ttf"),
    "label": ("Poppins-ExtraBold.ttf", "Baloo2-ExtraBold.ttf", "NotoNaskhArabic-Bold.ttf", "Poppins-ExtraBold.ttf"),
    "card": ("DMSerifDisplay-Regular.ttf", "NotoSansDevanagari-Bold.ttf", "NotoNaskhArabic-Bold.ttf", "Outfit-Bold.ttf"),
    "quote": ("DMSerifDisplay-Regular.ttf", "NotoSansDevanagari-Bold.ttf", "NotoNaskhArabic-Bold.ttf", "Outfit-Bold.ttf"),
}
_CAPS = {"poster", "cinema", "behind"}
MAX_LETTERS = 220
#: Contrast the words get at least against what is under them (WCAG asks 3 of large letters, 4.5 of small ones).
CONTRAST, CONTRAST_SMALL = 4.2, 5.0
_REF = 200  # the size letters are measured at
WHITE, INK = "#FFFFFF", "#14151A"
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")


# ------------------------------------------------------------------ letters
def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


@functools.lru_cache(maxsize=1)
def _raqm() -> bool:
    from PIL import features

    return bool(features.check("raqm"))


@functools.lru_cache(maxsize=64)
def _pil(file: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(vcaptions.font_path(file)), max(6, size))


@functools.lru_cache(maxsize=32)
def _family(file: str) -> str:
    from fontTools.ttLib import TTFont

    with TTFont(str(vcaptions.font_path(file)), lazy=True) as font:
        return font["name"].getDebugName(1) or "Noto Sans"


@functools.lru_cache(maxsize=256)
def ink(text: str, file: str, size: int, track: float = 0.0) -> tuple[np.ndarray, int]:
    """The letters of one line as a grey picture without empty borders at the sides, and where its baseline is in it.
    ``track``: extra room between letters, as a share of the size."""
    if script_of(text) != "latin" and not _raqm():
        return _shaped(text, file, size)
    font = _pil(file, size)
    pad = size
    if track and script_of(text) == "latin":
        wide = sum(font.getlength(c) + track * size for c in text)
        im = Image.new("L", (int(wide) + 2 * pad, 3 * size), 0)
        draw, x = ImageDraw.Draw(im), float(pad)
        for i, c in enumerate(text):
            draw.text((x, 2 * size), c, font=font, fill=255, anchor="ls")
            pair = text[i:i + 2]
            x += (font.getlength(pair) - font.getlength(pair[1]) if len(pair) == 2 else font.getlength(c)) + track * size
    else:
        im = Image.new("L", (int(font.getlength(text)) + 2 * pad, 4 * size), 0)
        ImageDraw.Draw(im).text((pad, 2 * size), text, font=font, fill=255, anchor="ls")
    return _trim(np.asarray(im), 2 * size)


def _trim(a: np.ndarray, base: int) -> tuple[np.ndarray, int]:
    cols, rows = np.nonzero(a.max(0) > 8)[0], np.nonzero(a.max(1) > 8)[0]
    if not len(cols):
        return np.zeros((2, 2), np.uint8), 1
    return a[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1].copy(), base - int(rows[0])


def _shaped(text: str, file: str, size: int) -> tuple[np.ndarray, int]:
    """A Hindi or Urdu line drawn by libass (its letters join and stack the way they should)."""
    import pysubs2
    from fontTools.ttLib import TTFont

    from ..vendor.autoclip import ffmpeg as vff

    with TTFont(str(vcaptions.font_path(file)), lazy=True) as font:
        up, down, em = font["OS/2"].usWinAscent, font["OS/2"].usWinDescent, font["head"].unitsPerEm
    drawn = size * max(1.0, (up + down) / em)  # libass counts the font's whole line as its size
    w, h = round((len(text) * size + 2 * size) / 2) * 2, round((drawn + size) / 2) * 2
    subs = pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(w), str(h)
    subs.info["WrapStyle"] = "2"
    style = pysubs2.SSAStyle(fontname=_family(file), fontsize=drawn, outline=0, shadow=0, bold=False, alignment=pysubs2.Alignment.TOP_LEFT,
                             marginl=size // 2, marginr=0, marginv=size // 2, encoding=-1)
    subs.styles["T"] = style
    subs.events.append(pysubs2.SSAEvent(start=0, end=2000, style="T", text=text.replace("{", "(").replace("}", ")")))
    with tempfile.TemporaryDirectory() as tmp:
        ass = Path(tmp) / "t.ass"
        subs.save(str(ass), encoding="utf-8")
        cwd, name, _fonts = vff.relative_filter_workspace(ass, vcaptions.FONT_DIR)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=black:s={w}x{h}:r=5:d=0.2", "-vf",
                              f"ass=filename={name}:fontsdir=fonts,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"],
                             capture_output=True, check=True, timeout=60, cwd=cwd).stdout
    a = np.frombuffer(raw, np.uint8).reshape(h, w)
    a = np.clip((a.astype(np.float32) - 16) * 255 / 219, 0, 255).astype(np.uint8)
    return _trim(a, size // 2 + round(drawn * up / (up + down)))


@functools.lru_cache(maxsize=512)
def _measure(text: str, file: str, track: float) -> tuple[float, float, float]:
    """(width, above the baseline, below it) of a line, for a font size of 1."""
    a, base = ink(text, file, _REF, track)
    return a.shape[1] / _REF, base / _REF, (a.shape[0] - base) / _REF


# ------------------------------------------------------------------ the picture
def load(path: Path) -> Image.Image:
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            white = Image.new("RGBA", im.size, "#FFFFFF")
            im = Image.alpha_composite(white, im)
        im = im.convert("RGB")
    if max(im.size) > 2400:
        im.thumbnail((2400, 2400), Image.LANCZOS)
    if min(im.size) < 720:
        k = 720 / min(im.size)
        im = im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)
    return im


@dataclass
class Look:
    """What is in the picture: faces (x0, y0, x1, y1 as shares), the person's cut-out, and the map of what must stay free."""

    faces: list[tuple[float, float, float, float]] = field(default_factory=list)
    maybe: list[tuple[float, float, float, float]] = field(default_factory=list)
    person: np.ndarray | None = None
    busy: np.ndarray | None = None

    @property
    def person_share(self) -> float:
        return float((self.person > 0.5).mean()) if self.person is not None else 0.0


def _people(im: Image.Image) -> tuple[list, list, np.ndarray | None]:
    """(faces, places that may be a face, the cut-out of the people)"""
    try:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import (
            FaceDetector,
            FaceDetectorOptions,
            ImageSegmenter,
            ImageSegmenterOptions,
        )

        from ..visual.split import _is_face, _second_look
        from . import models
        from .analysis import _detect_faces_tiled

        small = im.copy()
        small.thumbnail((1280, 1280), Image.LANCZOS)
        a = np.asarray(small)
        with FaceDetector.create_from_options(FaceDetectorOptions(
                base_options=BaseOptions(model_asset_path=str(models.ensure("face_detector"))), min_detection_confidence=0.45)) as detector:
            faces, maybe, second = [], [], _second_look()
            for f in _detect_faces_tiled(detector, mp, a):
                side = math.sqrt(f["area"] * a.shape[0] * a.shape[1])
                # a setting sun and the head of a robot had passed for faces; one seen from the side or looking down is no sure
                # face either, so the place is only kept freer than others
                sure = _is_face(second, a, f["cx"] * a.shape[1], f["cy"] * a.shape[0], side)
                if not sure and side > 0.45 * min(a.shape[:2]):
                    continue
                rx, ry = side / a.shape[1] / 2, side / a.shape[0] / 2
                (faces if sure else maybe).append((f["cx"] - rx * 1.15, f["cy"] - ry * 1.75, f["cx"] + rx * 1.15, f["cy"] + ry * 1.35))  # hair and chin too
            second.close()
        with ImageSegmenter.create_from_options(ImageSegmenterOptions(
                base_options=BaseOptions(model_asset_path=str(models.ensure("selfie_segmenter"))), output_confidence_masks=True,
                output_category_mask=False)) as segmenter:
            result = segmenter.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(a)))
            mask = np.squeeze(result.confidence_masks[0].numpy_view()).astype(np.float32).copy() if result.confidence_masks else None
        return faces, maybe, mask
    except Exception as exc:  # noqa: BLE001 - without the models the calm places are still found by detail
        log.warning("Nobody could be looked for in the picture: %s", exc)
        return [], [], None


def look_at(im: Image.Image, faces=None, maybe=None, person=None, *, known: bool = False) -> Look:
    if not known:
        faces, maybe, person = _people(im)
    w = 160
    h = max(20, round(w * im.height / im.width))
    small = cv2.resize(np.asarray(im), (w, h), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_RGB2LAB).astype(np.float32)
    detail = sum(np.abs(cv2.Sobel(lab[..., c], cv2.CV_32F, *d)) for c in range(3) for d in ((1, 0), (0, 1)))
    detail = cv2.GaussianBlur(detail, (0, 0), 2.2)
    detail = np.clip(detail / 90, 0, 1)
    apart = np.linalg.norm(cv2.GaussianBlur(lab, (0, 0), 2) - lab.reshape(-1, 3).mean(0), axis=1 if lab.ndim == 2 else 2)  # stands out from the rest
    apart = np.clip((apart - 18) / 70, 0, 1)
    busy = 1.0 * detail + 0.45 * apart * (0.4 + detail)
    if person is not None and 0.01 < float((person > 0.5).mean()) < 0.85:
        busy = busy + 1.1 * cv2.resize(person, (w, h), interpolation=cv2.INTER_AREA)
    for (x0, y0, x1, y1), much in [(f, 8.0) for f in faces] + [(f, 2.5) for f in maybe]:
        busy[max(0, int(y0 * h)):max(0, math.ceil(y1 * h)), max(0, int(x0 * w)):max(0, math.ceil(x1 * w))] += much
    return Look(list(faces), list(maybe), person, busy)


def crop_to(im: Image.Image, look: Look, size: tuple[int, int] | None) -> tuple[Image.Image, Look]:
    """The picture in the wanted shape: the window that keeps the most of what matters, with every face whole if it fits."""
    if size is None:
        return im, look
    tw, th = size
    k = max(tw / im.width, th / im.height)
    cw, ch = min(im.width, round(tw / k)), min(im.height, round(th / k))
    room_x, room_y = im.width - cw, im.height - ch
    weight = look.busy + 0.02
    h, w = weight.shape
    best, where = -1e9, (room_x / 2, room_y / 2)
    for i in range(25):
        x, y = room_x * i / 24, room_y * i / 24
        a = weight[int(y / im.height * h):max(1, round((y + ch) / im.height * h)), int(x / im.width * w):max(1, round((x + cw) / im.width * w))]
        cut = 0.0
        for fx0, fy0, fx1, fy1 in look.faces + look.maybe:
            inside = max(0.0, min(fx1 * im.width, x + cw) - max(fx0 * im.width, x)) * max(0.0, min(fy1 * im.height, y + ch) - max(fy0 * im.height, y))
            whole = max(1.0, (fx1 - fx0) * im.width * (fy1 - fy0) * im.height)
            cut += 1 - min(1.0, inside / whole)
        score = float(a.sum()) / float(weight.sum()) - 1.5 * cut - 0.12 * abs(i / 24 - 0.5)
        if score > best:
            best, where = score, (x, y)
    x, y = round(where[0]), round(where[1])
    out = im.crop((x, y, x + cw, y + ch)).resize((tw, th), Image.LANCZOS)

    def moved(boxes: list) -> list:
        boxes = [((a * im.width - x) / cw, (b * im.height - y) / ch, (c * im.width - x) / cw, (d * im.height - y) / ch) for a, b, c, d in boxes]
        return [(max(0.0, a), max(0.0, b), min(1.0, c), min(1.0, d)) for a, b, c, d in boxes if c > 0.02 and a < 0.98 and d > 0.02 and b < 0.98]

    person = look.person
    if person is not None:
        ph, pw = person.shape
        person = person[int(y / im.height * ph):max(1, round((y + ch) / im.height * ph)), int(x / im.width * pw):max(1, round((x + cw) / im.width * pw))]
    return out, look_at(out, moved(look.faces), moved(look.maybe), person, known=True)


def _linear(a: np.ndarray) -> np.ndarray:
    """Brightness as the eye counts it (0 to 1) of an RGB picture."""
    v = a.astype(np.float32) / 255
    v = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    return v @ np.array([0.2126, 0.7152, 0.0722], np.float32)


def _light(colour: str) -> float:
    return float(_linear(np.array([[_rgb(colour)]], np.uint8))[0, 0])


def _ratio(a: float, b: float) -> float:
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def accent_of(im: Image.Image) -> tuple[float, float] | None:
    """(hue, saturation) of the colour that gives the photo its character, or None in a grey one."""
    a = cv2.resize(np.asarray(im), (96, 96), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(a, cv2.COLOR_RGB2HSV).reshape(-1, 3).astype(np.float32)
    keep = hsv[(hsv[:, 1] > 85) & (hsv[:, 2] > 70)]
    if len(keep) < 0.012 * len(hsv):
        return None
    weight = (keep[:, 1] / 255) ** 1.6 * (keep[:, 2] / 255)
    hist = np.bincount((keep[:, 0] / 10).astype(int) % 18, weights=weight, minlength=18)
    smooth = hist + 0.5 * np.roll(hist, 1) + 0.5 * np.roll(hist, -1)
    warm = np.array([1.3 if 0 <= i * 20 <= 60 or i * 20 >= 320 else 1.0 for i in range(18)])  # warm colours come forward
    top = int(np.argmax(smooth * warm))
    near = np.isin((keep[:, 0] / 10).astype(int) % 18, [(top - 1) % 18, top, (top + 1) % 18])
    angle = keep[near, 0] / 90 * math.pi
    hue = math.atan2(float((np.sin(angle) * weight[near]).sum()), float((np.cos(angle) * weight[near]).sum())) / (2 * math.pi) % 1.0
    return hue, float(np.average(keep[near, 1], weights=weight[near])) / 255


def _accent(im: Image.Image, under: float, chosen: str = "", want: float = 3.6) -> str:
    """The accent as it reads on a ground of this brightness: the photo's colour, lighter or darker until it does."""
    if _HEX.fullmatch(chosen or ""):
        hue, _l, sat = colorsys.rgb_to_hls(*(c / 255 for c in _rgb(chosen)))
        if _ratio(_light(chosen), under) >= 2.6:
            return chosen
    else:
        found = accent_of(im)
        hue, sat = (found[0], max(0.72, min(0.95, found[1] + 0.25))) if found else (0.125 if under < 0.35 else 0.985, 0.95 if under < 0.35 else 0.80)
        if under >= 0.35 and 0.05 < hue < 0.20:
            hue = 0.045  # yellow made dark is olive: a burnt orange instead
    up = under < 0.35
    for step in range(30):
        light = 0.55 + step * 0.013 if up else 0.46 - step * 0.014
        colour = "#{:02X}{:02X}{:02X}".format(*tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, min(0.94, max(0.06, light)), sat)))
        if _ratio(_light(colour), under) >= want:
            return colour
    return colour


# ------------------------------------------------------------------ setting the lines
@dataclass
class Block:
    """Lines at a size each, relative to the block's top left corner."""

    lines: list[str]
    sizes: list[int]
    widths: list[int]
    base: list[int]  # y of each baseline
    width: int
    height: int
    file: str
    track: float = 0.0


def break_lines(words: list[str], n: int, file: str, track: float) -> list[str] | None:
    """``n`` lines as even as they can be; a short word doesn't end a line when it can start the next."""
    if n > len(words):
        return None
    wide = [_measure(w, file, track)[0] for w in words]
    space = 0.26 + track
    full = (sum(wide) + space * (len(words) - n)) / n

    @functools.cache
    def best(i: int, left: int) -> tuple[float, tuple[int, ...]]:
        if left == 1:
            w = sum(wide[i:]) + space * (len(words) - i - 1)
            return ((w - full) / full) ** 2, (len(words),)
        found = (1e9, ())
        for j in range(i + 1, len(words) - left + 2):
            w = sum(wide[i:j]) + space * (j - i - 1)
            tail = 0.05 if len(words[j - 1]) <= 3 and not words[j - 1].endswith((",", ".", "!", "?", ":", "—")) else -0.05 if words[j - 1].endswith((",", ".", "!", "?", ":", "—", ";")) else 0
            rest = best(j, left - 1)
            cost = ((w - full) / full) ** 2 + tail + rest[0]
            if cost < found[0]:
                found = (cost, (j, *rest[1]))
        return found

    cuts = best(0, n)[1]
    return [" ".join(words[a:b]) for a, b in zip((0, *cuts[:-1]), cuts, strict=True)]


def set_even(lines: list[str], size: float, file: str, *, track: float = 0.0, gap: float = 0.16) -> Block:
    """Every line at the same size; the distance between lines is measured on the letters."""
    m = [_measure(line, file, track) for line in lines]
    up, down = max(x[1] for x in m), max(x[2] for x in m)
    if all(line.upper() == line for line in lines) and script_of(lines[0]) == "latin":
        down = min(down, 0.06)  # capitals: a comma's tail doesn't push the lines apart
    elif script_of(lines[0]) == "latin":
        down = max(down, 0.19)  # small letters keep their distance when no line has a tail (g, p, y)
    pitch = up + down + gap
    base = [round((up + i * pitch) * size) for i in range(len(lines))]
    return Block(lines, [round(size)] * len(lines), [round(x[0] * size) for x in m], base, round(max(x[0] for x in m) * size),
                 round((up + (len(lines) - 1) * pitch + max(m[-1][2], 0)) * size), file, track)


def set_stack(lines: list[str], width: float, file: str, *, gap: float = 0.11, most: float = 1e9) -> Block:
    """A poster: every line as wide as the block."""
    m = [_measure(line, file, 0.0) for line in lines]
    sizes = [min(most, width / x[0]) for x in m]
    y, base = 0.0, []
    for i, (x, s) in enumerate(zip(m, sizes, strict=True)):
        y += x[1] * s + (gap * (sizes[i - 1] + s) / 2 if i else 0)
        base.append(round(y))
        y += min(x[2], 0.03) * s
    return Block(lines, [round(s) for s in sizes], [round(x[0] * s) for x, s in zip(m, sizes, strict=True)], base,
                 round(max(x[0] * s for x, s in zip(m, sizes, strict=True))), round(y), file)


# ------------------------------------------------------------------ where they go
def _table(busy: np.ndarray) -> np.ndarray:
    return cv2.integral(busy.astype(np.float32))


def _under(table: np.ndarray, W: int, H: int, x: float, y: float, w: float, h: float) -> float:
    th, tw = table.shape[0] - 1, table.shape[1] - 1
    x0, x1 = (int(np.clip(v / W * tw, 0, tw)) for v in (x, x + w))
    y0, y1 = (int(np.clip(v / H * th, 0, th)) for v in (y, y + h))
    x1, y1 = max(x0 + 1, x1), max(y0 + 1, y1)
    x0, y0 = min(x0, tw - 1), min(y0, th - 1)
    x1, y1 = min(x1, tw), min(y1, th)
    return float(table[y1, x1] - table[y0, x1] - table[y1, x0] + table[y0, x0]) / max(1, (x1 - x0) * (y1 - y0))


@dataclass
class Place:
    x: int
    y: int
    align: str  # left | center | right
    cost: float


def _margins(W: int, H: int) -> tuple[int, int, int]:
    """(side, top, bottom): a story keeps clear of what the apps draw over it."""
    side = round(min(W, H) * 0.075)
    return (side, round(H * 0.10), round(H * 0.13)) if H / W > 1.6 else (side, side, side)


def find_place(look: Look, W: int, H: int, w: int, h: int, *, aligns: tuple[str, ...], prefer: float | None = None, below: float = 0.0) -> Place | None:
    """The calmest place for a block of this size. ``prefer``: how high it would like to sit (0 top … 1 bottom); ``below``: not
    above this line."""
    side, top, bottom = _margins(W, H)
    top = max(top, round(below))
    if w > W - 2 * side + 2 or h > H - top - bottom + 2:
        return None
    table, found = _table(look.busy), None
    pad = round(min(W, H) * 0.012)
    for align in aligns:
        x = side if align == "left" else W - side - w if align == "right" else (W - w) // 2
        for i in range(21):
            y = top + (H - top - bottom - h) * i / 20
            cost = _under(table, W, H, x - pad, y - pad, w + 2 * pad, h + 2 * pad)
            cost += 0.05 * min(abs(i / 20 - g) for g in (0.0, 1.0))  # held by an edge, not adrift
            if prefer is not None:
                cost += 0.10 * abs(i / 20 - prefer)
            cost += 0.02 * aligns.index(align)
            if found is None or cost < found.cost:
                found = Place(round(x), round(y), align, cost)
    return found


# ------------------------------------------------------------------ drawing
class Canvas:
    def __init__(self, im: Image.Image, look: Look):
        self.a = np.asarray(im).astype(np.float32).copy()
        self.im, self.look = im, look
        self.H, self.W = self.a.shape[:2]
        self.u = min(self.W, self.H)

    def ground(self, x: float, y: float, w: float, h: float) -> np.ndarray:
        pad = self.u * 0.015
        x0, y0 = max(0, int(x - pad)), max(0, int(y - pad))
        a = self.a[y0:min(self.H, int(y + h + pad)), x0:min(self.W, int(x + w + pad))]
        a = cv2.resize(a, (min(96, a.shape[1]), min(96, a.shape[0])), interpolation=cv2.INTER_AREA)
        return _linear(np.clip(a, 0, 255))

    def tint(self, dark: bool) -> np.ndarray:
        """A very dark or very light shade of the picture's own colour."""
        mean = self.a[::16, ::16].reshape(-1, 3).mean(0)
        hue, _l, sat = colorsys.rgb_to_hls(*(mean / 255))
        return np.array(colorsys.hls_to_rgb(hue, 0.055 if dark else 0.965, min(0.35, sat)), np.float32) * 255

    def shade(self, x: float, y: float, w: float, h: float, *, dark: bool, need: float, strongest: float = 0.86) -> float:
        """A soft shade under the words, only as strong as it takes to read them. It runs out of the nearest edge, as light falls, so no
        box can be seen. Returns the brightness under the words afterwards."""
        ground = self.ground(x, y, w, h)
        tint = self.tint(dark)
        shade = float(_linear(tint.reshape(1, 1, 3).astype(np.uint8))[0, 0])
        worst = float(np.percentile(ground, 92 if dark else 8))
        goal = 1.05 / need - 0.05 if dark else need * (_light(INK) + 0.05) - 0.05
        if worst <= goal if dark else worst >= goal:
            alpha = 0.0
        else:  # mixing is done on the screen values, so the strength is found by trying
            seen = np.clip(cv2.resize(self.a[max(0, int(y)):int(y + h) + 1, max(0, int(x)):int(x + w) + 1], (48, 48), interpolation=cv2.INTER_AREA), 0, 255)
            alpha = strongest
            for tenth in np.arange(0.08, strongest, 0.04):
                after = _linear(seen * (1 - tenth) + tint * tenth)
                if (np.percentile(after, 92) <= goal) if dark else (np.percentile(after, 8) >= goal):
                    alpha = float(tenth)
                    break
        if alpha:
            k = 8
            sw, sh = self.W // k + 1, self.H // k + 1
            mask = np.zeros((sh, sw), np.float32)
            grow = self.u * 0.05
            x0, x1, y0, y1 = x - grow, x + w + grow, y - grow, y + h + grow
            if x0 < self.W * 0.14:
                x0 = -self.W
            if x1 > self.W * 0.86:
                x1 = 2 * self.W
            if y1 > self.H * 0.80:
                y1 = 2 * self.H
            if y0 < self.H * 0.20:
                y0 = -self.H
            mask[max(0, int(y0 / k)):max(0, int(y1 / k)), max(0, int(x0 / k)):max(0, int(x1 / k))] = 1.0
            soft = max(self.u * 0.10, min(w, h) * 0.32) / k
            edge = int(soft * 3)
            mask = cv2.GaussianBlur(cv2.copyMakeBorder(mask, edge, edge, edge, edge, cv2.BORDER_REPLICATE), (0, 0), soft)[edge:edge + sh, edge:edge + sw]
            part = mask[max(0, int(y / k)):max(1, int((y + h) / k)), max(0, int(x / k)):max(1, int((x + w) / k))]
            mask = np.clip(mask / max(0.35, float(np.percentile(part, 6)) if part.size else 1.0), 0, 1) * alpha
            mask = cv2.resize(mask, (self.W, self.H), interpolation=cv2.INTER_CUBIC)[..., None]
            rng = np.random.default_rng(7)
            self.a = self.a * (1 - mask) + tint * mask + rng.normal(0, 0.9, (self.H, self.W, 1)).astype(np.float32) * (mask > 0.02)  # a little grain: no bands
        after = self.ground(x, y, w, h)
        return float(np.median(after)) if after.size else shade

    def paint(self, mask: np.ndarray, x: int, y: int, colour: str, opacity: float = 1.0, hide: np.ndarray | None = None) -> None:
        h, w = mask.shape
        x0, y0, x1, y1 = max(0, x), max(0, y), min(self.W, x + w), min(self.H, y + h)
        if x1 <= x0 or y1 <= y0:
            return
        m = mask[y0 - y:y1 - y, x0 - x:x1 - x].astype(np.float32) / 255 * opacity
        if hide is not None:
            m = m * (1 - hide[y0:y1, x0:x1])
        part = self.a[y0:y1, x0:x1]
        self.a[y0:y1, x0:x1] = part * (1 - m[..., None]) + np.array(_rgb(colour), np.float32) * m[..., None]

    def shadow(self, mask: np.ndarray, x: int, y: int, size: int, strength: float = 0.42) -> None:
        soft = max(2.0, size * 0.07)
        pad = int(soft * 3)
        m = cv2.GaussianBlur(cv2.copyMakeBorder(mask, pad, pad, pad, pad, cv2.BORDER_CONSTANT), (0, 0), soft)
        self.paint(m, x - pad, y - pad + round(size * 0.035), "#000000", strength)

    def rect(self, x: float, y: float, w: float, h: float, colour: str, radius: float = 0.0, opacity: float = 1.0) -> None:
        k = 4
        im = Image.new("L", (max(1, round(w * k)), max(1, round(h * k))), 0)
        ImageDraw.Draw(im).rounded_rectangle((0, 0, im.width - 1, im.height - 1), radius * k, fill=255)
        self.paint(np.asarray(im.resize((max(1, round(w)), max(1, round(h))), Image.LANCZOS)), round(x), round(y), colour, opacity)

    def line(self, block: Block, i: int, x: int, y: int, colour: str, *, accent: str = "", key: set[str] = frozenset(), shadow: float = 0.0,
             hide: np.ndarray | None = None, opacity: float = 1.0) -> None:
        """One line of a block, its key words in the accent colour (found by drawing the line up to them)."""
        text, size = block.lines[i], block.sizes[i]
        mask, base = ink(text, block.file, size, block.track)
        top = y + block.base[i] - base
        if shadow:
            self.shadow(mask, x, top, size, shadow)
        words = text.split(" ")
        if accent and script_of(text) != "arabic" and any(_core(w) in key for w in words):
            edges, seen = [], ""
            for n, w in enumerate(words):
                start = _measure(seen, block.file, block.track)[0] * size if seen else 0.0
                seen = f"{seen} {w}".strip()
                edges.append((start, _measure(seen, block.file, block.track)[0] * size, _core(w) in key, n))
            cols = np.zeros(mask.shape[1], bool)
            for n, (start, end, on, _) in enumerate(edges):
                if on:
                    gap = 0.12 * size
                    cols[max(0, int(start + (gap if n else 0))):mask.shape[1] if n == len(edges) - 1 else int(end + gap)] = True
            self.paint(mask * ~cols, x, top, colour, opacity, hide)
            self.paint(mask * cols, x, top, accent, opacity, hide)
        else:
            self.paint(mask, x, top, accent if accent and key and script_of(text) == "arabic" and any(_core(w) in key for w in words) else colour, opacity, hide)

    def block(self, block: Block, place: Place, colour: str, **how) -> None:
        for i, w in enumerate(block.widths):
            self.line(block, i, place.x + (0 if place.align == "left" else block.width - w if place.align == "right" else (block.width - w) // 2), place.y, colour, **how)

    def done(self) -> Image.Image:
        return Image.fromarray(np.clip(self.a + 0.5, 0, 255).astype(np.uint8))


def _core(word: str) -> str:
    return re.sub(r"[^\w%₹$€£]", "", word.casefold())


# ------------------------------------------------------------------ what is written
@dataclass
class Words:
    head: str
    small: str = ""
    key: set[str] = field(default_factory=set)
    author: str = ""
    quoted: bool = False

    @property
    def script(self) -> str:
        return script_of(self.head)

    @property
    def below(self) -> str:
        """The small line: what was given, else who said it."""
        return self.small or self.author


def words_of(text: str, small: str = "") -> Words:
    """A headline, a small line (after a line break or "|"), and the word that carries it. *stars* choose that word yourself."""
    text = re.sub(r"[ \t]+", " ", str(text or "")).strip()[:MAX_LETTERS]
    if not small and (cut := re.split(r"\s*(?:\n+|\|)\s*", text, maxsplit=1))[1:]:
        text, small = cut
    author = ""
    if m := re.search(r"^(.{12,}?)\s*(?:—|–|\s-\s|~)\s*([^—–~]{2,40})$", text):
        text, author = m[1], m[2]
    quoted = bool(author) or text[:1] in "“\"«" and text[-1:] in "”\"»"
    text = text.strip("“”\"«» ") if quoted else text
    starred = {_core(w) for part in re.findall(r"\*([^*]+)\*", text) for w in part.split()}
    text = re.sub(r"\s+", " ", text.replace("*", "")).strip()
    return Words(text, re.sub(r"\s+", " ", small).strip()[:120], starred or _carries(text), author, quoted)


#: Small Hindi and Urdu words that never carry a line, in the three ways they are written.
_LITTLE = {"hai", "hain", "ho", "hi", "ka", "ki", "ke", "ko", "se", "me", "mein", "main", "aur", "ya", "par", "pe", "to", "toh", "jo", "wo", "woh", "ye", "yeh", "is", "us", "nahi", "na", "bhi", "tha", "thi", "the", "kya", "kyun", "jab", "tab", "tak", "ek", "apna", "apni", "apne", "है", "हैं", "हो", "ही", "का", "की", "के", "को", "से", "में", "मैं", "और", "या", "पर", "तो", "जो", "वो", "वह", "ये", "यह", "इस", "उस", "नहीं", "न", "ना", "भी", "था", "थी", "थे", "क्या", "क्यों", "जब", "तब", "तक", "एक", "अपना", "अपनी", "अपने", "ہے", "ہیں", "ہو", "ہی", "کا", "کی", "کے", "کو", "سے", "میں", "اور", "یا", "پر", "تو", "جو", "وہ", "یہ", "اس", "نہیں", "نہ", "بھی", "تھا", "تھی", "تھے", "کیا", "کیوں", "جب", "تب", "تک", "ایک", "اپنا", "اپنی", "اپنے"}


def _carries(text: str) -> set[str]:
    """The one word the eye should land on: a number, else the last strong word."""
    from .textutils import STOPWORDS

    words = [_core(w) for w in text.split()]
    if len(words) < 3:
        return set()
    if number := next((w for w in words if any(c.isdigit() for c in w)), ""):
        return {number}
    strong = [(len(w) + (1.5 if i >= len(words) / 2 else 0) + (0.5 if i == len(words) - 1 else 0), w) for i, w in enumerate(words)
              if w and w not in STOPWORDS and w not in _LITTLE and len(w) > 2]
    return {max(strong)[1]} if strong else set()


# ------------------------------------------------------------------ the looks
@dataclass
class Made:
    style: str
    image: Image.Image
    cost: float
    where: tuple[int, int, int, int] = (0, 0, 0, 0)

    @property
    def name(self) -> str:
        return STYLES[self.style][0]


@dataclass
class Order:
    words: Words
    font: str = ""  # a file of vcaptions.FONTS
    colour: str = ""
    size: float = 1.0

    def file(self, style: str) -> str:
        script = self.words.script
        if self.font and font_covers(self.font, script):
            return self.font
        return _FONTS[style][{"latin": 0, "devanagari": 1}.get(script, 2)]

    def small_file(self, style: str, text: str) -> str:
        script = script_of(text)
        return _FONTS[style][3] if script == "latin" else _FONTS["clean"][1] if script == "devanagari" else _FONTS["clean"][2]

    def head(self, style: str) -> str:
        return self.words.head.upper() if style in _CAPS and self.words.script == "latin" else self.words.head


def _best(canvas: Canvas, order: Order, style: str, *, width: float, height: float, biggest: float, counts: range, aligns: tuple[str, ...],
          prefer: float | None = None, track: float = 0.0, gap: float = 0.16, under: float = 0.0, stack: bool = False, least: float = 0.052) -> tuple[Block, Place] | None:
    """Every way of breaking the lines, at a few sizes, where it is calmest: large and calm wins. ``under``: height kept for the small line."""
    W, H, u = canvas.W, canvas.H, canvas.u
    words, file, found = order.head(style).split(), order.file(style), None
    if order.words.script == "arabic":
        aligns = tuple({"left": "right", "right": "left"}.get(a, a) for a in aligns)
    for n in counts:
        lines = break_lines(words, n, file, track)
        if not lines:
            continue
        for k in (1.0, 0.86, 0.74, 0.62, 0.5):
            if stack:
                block = set_stack(lines, width * k * W, file, most=biggest * u * order.size)
                if block.height > height * H:
                    block = set_stack(lines, width * k * W * height * H / block.height, file, most=biggest * u * order.size)
                even = max(block.sizes) / max(1, min(block.sizes))
                if even > 3.2 or block.width < 0.3 * W:
                    continue
            else:
                m = [_measure(line, file, track) for line in lines]
                pitch = max(x[1] for x in m) + max(x[2] for x in m) + gap
                size = min(width * W / max(x[0] for x in m), height * H / (n * pitch), biggest * u) * k * order.size
                size = min(size, (W - 2 * _margins(W, H)[0]) / max(x[0] for x in m))
                block, even = set_even(lines, size, file, track=track, gap=gap), 1.0
            letters = min(block.sizes) / u
            if letters < least:
                continue
            place = find_place(canvas.look, W, H, block.width, block.height + round(under), aligns=aligns, prefer=prefer)
            if place is None:
                continue
            area = block.width * block.height / (W * H)
            cost = place.cost - 0.16 * math.log2(max(0.02, min(area, 0.30)) / 0.10) + (0.05 * (even - 2) if even > 2 else 0)
            cost += 0.14 * max(0, 0.075 - letters) / 0.02
            if not stack and n > 2:  # a ladder of single words is hard to read
                cost += 0.30 * sum(" " not in line for line in lines) / n
            if found is None or cost < found[0]:
                found = (cost, block, place)
    if found is None:
        return None
    found[2].cost = found[0]
    return found[1], found[2]


def _small(canvas: Canvas, order: Order, style: str, text: str, width: float, *, size: float = 0.032, track: float = 0.12, caps: bool = True) -> Block:
    """The small line: spaced capitals, broken only when it must."""
    latin = script_of(text) == "latin"
    text, track = (text.upper() if caps else text, track) if latin else (text, 0.0)
    file, words = order.small_file(style, text), text.split()
    for n in range(1, len(words) + 1):
        block = set_even(break_lines(words, n, file, track), size * canvas.u, file, track=track, gap=0.42)
        if block.width <= width or n == 4:
            break
    if block.width > width:
        block = set_even(block.lines, size * canvas.u * width / block.width, file, track=track, gap=0.42)
    return block


def _colours(canvas: Canvas, order: Order, place: Place, w: int, h: int, *, need: float = CONTRAST) -> tuple[str, str, bool]:
    """White or dark letters, with the shade they need: (letters, accent, dark ground)."""
    ground = canvas.ground(place.x, place.y, w, h)
    dark = float(np.percentile(ground, 8)) < 0.34  # dark letters only where all of it is light: a pale veil over trees looks like fog
    under = canvas.shade(place.x, place.y, w, h, dark=dark, need=need)
    return (WHITE if dark else INK), _accent(canvas.im, under, order.colour), dark


def _follow(block: Block, below: Block, align: str, x: int) -> int:
    return x + (0 if align == "left" else block.width - below.width if align == "right" else (block.width - below.width) // 2)


def poster(canvas: Canvas, order: Order) -> Made | None:
    W, u = canvas.W, canvas.u
    side = _margins(W, canvas.H)[0]
    small = _small(canvas, order, "poster", order.words.below, W - 2 * side) if order.words.below else None
    under = small.height + 0.045 * u if small else 0
    count = len(order.words.head.split())
    if count > 14:
        return None
    wide = canvas.W > canvas.H * 1.15
    got = _best(canvas, order, "poster", width=(0.46 if wide else 0.86), height=0.62 if wide else 0.5, biggest=0.42, counts=range(1, min(6, count) + 1), aligns=("left", "center", "right"),
                stack=True, under=under)
    if got is None:
        return None
    block, place = got
    w, h = block.width, block.height + round(under)
    ink_colour, accent, dark = _colours(canvas, order, place, w, h, need=CONTRAST_SMALL if small else CONTRAST)
    canvas.block(block, place, ink_colour, accent=accent, key=order.words.key, shadow=0.35 if dark else 0.0)
    if small:
        at = Place(_follow(block, small, place.align, place.x), place.y + block.height + round(0.045 * u), place.align, 0)
        canvas.block(small, at, ink_colour)
    return Made("poster", canvas.done(), place.cost, (place.x, place.y, w, h))


def editorial(canvas: Canvas, order: Order, style: str = "editorial") -> Made | None:
    W, u = canvas.W, canvas.u
    side = _margins(W, canvas.H)[0]
    small = _small(canvas, order, style, order.words.below, (W - 2 * side) * 0.9, size=0.026, track=0.2) if order.words.below else None
    rule = round(0.035 * u)
    over = rule + (small.height + round(0.05 * u) if small else 0)
    wide = W > canvas.H * 1.15
    got = _best(canvas, order, style, width=0.5 if wide else 0.84, height=0.5, biggest=0.15, counts=range(1, 8), aligns=("left", "center"), gap=0.05, under=over + round(0.03 * u))
    if got is None:
        return None
    block, place = got
    w, h = max(block.width, small.width if small else 0), block.height + over + round(0.03 * u)
    colour, accent, dark = _colours(canvas, order, place, w, h, need=CONTRAST_SMALL if small else CONTRAST)
    line = round(0.13 * u)
    middle = place.align == "center"
    canvas.rect(place.x + ((block.width - line) / 2 if middle else block.width - line if place.align == "right" else 0), place.y, line, max(3, 0.0055 * u), accent)
    y = place.y + rule
    if small:
        canvas.block(small, Place(_follow(block, small, place.align, place.x), y, place.align, 0), colour, opacity=0.92)
        y += small.height + round(0.05 * u)
    canvas.block(block, Place(place.x, y + round(0.012 * u), place.align, 0), colour, accent=accent, key=order.words.key, shadow=0.22 if dark else 0.0)
    return Made(style, canvas.done(), place.cost, (place.x, place.y, w, h))


def clean(canvas: Canvas, order: Order) -> Made | None:
    W, u = canvas.W, canvas.u
    side = _margins(W, canvas.H)[0]
    small = _small(canvas, order, "clean", order.words.below, (W - 2 * side) * 0.9, size=0.036, track=0.0, caps=False) if order.words.below else None
    under = small.height + 0.045 * u if small else 0
    wide = W > canvas.H * 1.15
    got = _best(canvas, order, "clean", width=0.5 if wide else 0.8, height=0.42, biggest=0.115, counts=range(1, 8), aligns=("left",), gap=0.12, under=under)
    if got is None:
        return None
    block, place = got
    w, h = max(block.width, small.width if small else 0), block.height + round(under)
    colour, accent, dark = _colours(canvas, order, place, w, h, need=CONTRAST_SMALL if small else CONTRAST)
    canvas.block(block, place, colour, accent=accent, key=order.words.key, shadow=0.25 if dark else 0.0)
    if small:
        canvas.block(small, Place(_follow(block, small, place.align, place.x), place.y + block.height + round(0.045 * u), place.align, 0), colour, opacity=0.86)
    return Made("clean", canvas.done(), place.cost, (place.x, place.y, w, h))


def cinema(canvas: Canvas, order: Order) -> Made | None:
    if len(order.words.head) > 60:
        return None
    W, u = canvas.W, canvas.u
    latin = order.words.script == "latin"
    small = _small(canvas, order, "cinema", order.words.below, W * 0.8, size=0.024, track=0.34) if order.words.below else None
    under = small.height + 0.05 * u if small else 0
    got = _best(canvas, order, "cinema", width=0.8, height=0.34, biggest=0.10, counts=range(1, 5), aligns=("center",), track=0.24 if latin else 0.0, gap=0.42, under=under + 0.10 * u)
    if got is None:
        return None
    block, place = got
    h = block.height + round(under + 0.10 * u)
    colour, accent, dark = _colours(canvas, order, place, block.width, h, need=CONTRAST_SMALL)
    thin, line = max(2, 0.003 * u), 0.16 * u
    canvas.rect((W - line) / 2, place.y, line, thin, accent)
    canvas.block(block, Place(place.x, place.y + round(0.05 * u), "center", 0), colour, shadow=0.25 if dark else 0.0)
    y = place.y + round(0.05 * u) + block.height
    if small:
        canvas.block(small, Place((W - small.width) // 2, y + round(0.05 * u), "center", 0), colour, opacity=0.9)
    canvas.rect((W - line) / 2, place.y + h - thin, line, thin, accent)
    return Made("cinema", canvas.done(), place.cost, (place.x, place.y, block.width, h))


def label(canvas: Canvas, order: Order) -> Made | None:
    W, H, u = canvas.W, canvas.H, canvas.u
    pad = 0.34
    wide = W > H * 1.15
    got = _best(canvas, order, "label", width=0.42 if wide else 0.68, height=0.4, biggest=0.095, counts=range(1, 8), aligns=("left", "center"), gap=0.62)
    if got is None:
        return None
    block, place = got
    size = block.sizes[0]
    m = [_measure(line, block.file, 0.0) for line in block.lines]
    up, down = max(x[1] for x in m), max(max(x[2] for x in m), 0.12)
    light = float(np.median(canvas.ground(place.x, place.y, block.width, block.height)))
    paper, colour = (WHITE, INK) if light < 0.55 else (INK, WHITE)
    accent = _accent(canvas.im, 0.05 if light > 0.3 else 0.12, order.colour, 4.0)
    on_accent = INK if _ratio(_light(INK), _light(accent)) > _ratio(1.0, _light(accent)) else WHITE
    side = _margins(W, H)[0]
    for i, w in enumerate(block.widths):
        x = place.x + (0 if place.align == "left" else block.width - w if place.align == "right" else (block.width - w) // 2)
        x = min(max(x, side + round(pad * size) - round(0.02 * u)), W - side - w)
        keyed = any(_core(word) in order.words.key for word in block.lines[i].split())
        top = place.y + block.base[i] - (up + 0.20) * size
        canvas.rect(x - pad * size, top, w + 2 * pad * size, (up + down + 0.36) * size, accent if keyed else paper, radius=0.16 * size)
        canvas.line(block, i, x, place.y, on_accent if keyed else colour)
    if order.words.below:
        small = _small(canvas, order, "label", order.words.below, W - 2 * side - 2 * pad * size, size=0.03, track=0.02, caps=False)
        y = place.y + block.height + 0.62 * size
        if y + small.height < H - _margins(W, H)[2] + 0.05 * H:
            x = place.x if place.align != "center" else (W - small.width) // 2
            canvas.rect(x - pad * size, y - 0.016 * u, small.width + 2 * pad * size, small.height + 0.034 * u, paper, radius=0.012 * u, opacity=0.94)
            canvas.block(small, Place(round(x), round(y), "left" if place.align != "center" else "center", 0), colour)
    return Made("label", canvas.done(), 0.5 * place.cost + 0.28, (place.x, place.y, block.width, block.height))


def _cut_out(im: Image.Image, person: np.ndarray) -> np.ndarray:
    """The person's mask at full size with the edges of the photo (hair, fingers): a guided filter on the brightness."""
    W, H = im.size
    k = max(1, round(min(W, H) / 540))
    w, h = W // k, H // k
    guide = cv2.resize(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY), (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    mask = cv2.resize(person, (w, h), interpolation=cv2.INTER_CUBIC).astype(np.float32)
    r, eps = 2 * max(3, round(min(w, h) * 0.012)) + 1, 5e-4

    def mean(a: np.ndarray) -> np.ndarray:
        return cv2.blur(a, (r, r))

    mg, mm = mean(guide), mean(mask)
    a = (mean(guide * mask) - mg * mm) / (mean(guide * guide) - mg * mg + eps)
    b = mm - a * mg
    full = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    out = cv2.resize(mean(a), (W, H)) * full + cv2.resize(mean(b), (W, H))
    out = np.clip((np.clip(out, 0, 1) - 0.38) / 0.40, 0, 1)
    count, parts, stats, _ = cv2.connectedComponentsWithStats((out > 0.25).astype(np.uint8))
    if count > 2:  # loose patches of the wall are nobody
        largest = stats[1:, cv2.CC_STAT_AREA].max()
        out = out * np.isin(parts, [i for i in range(1, count) if stats[i, cv2.CC_STAT_AREA] >= 0.12 * largest])
    return out.astype(np.float32)


def _half_cut(mask: np.ndarray, face: tuple[float, float, float, float]) -> bool:
    """Whether a face is not surely in the cut-out (small people in a group: the model is made for one person who is near)."""
    H, W = mask.shape
    x0, y0, x1, y1 = face
    dx, dy = 0.25 * (x1 - x0), 0.25 * (y1 - y0)
    inner = mask[max(0, int((y0 + dy) * H)):max(1, int((y1 - dy) * H)), max(0, int((x0 + dx) * W)):max(1, int((x1 - dx) * W))]
    return inner.size > 0 and float((inner < 0.8).mean()) > 0.08


def behind(canvas: Canvas, order: Order) -> Made | None:
    """One huge word at head height, the person in front of it; the rest of the line small below."""
    look, W, H = canvas.look, canvas.W, canvas.H
    if look.person is None or not 0.07 < look.person_share < 0.6 or not look.faces or len(look.faces) > 3:
        return None
    head, file = order.head("behind"), order.file("behind")
    words = head.split()
    if len(words) > 9 or order.words.script == "arabic":
        return None
    word = head if len(head) <= 11 else next((w for w in words if _core(w) in order.words.key), max(words, key=len)).strip(".,!?:;")
    if len(word) < 3 or len(word) > 12:
        return None
    rest = "" if word == head else head
    side, top, bottom = _margins(W, H)
    wide, up, _down = _measure(word, file, 0.0)
    size = min((W - 1.1 * side) / wide, 0.42 * H / up)
    block = set_even([word], size, file)
    mask = _cut_out(canvas.im, look.person)
    if any(_half_cut(mask, f) for f in look.faces + look.maybe):
        return None  # 0.9.0: the letters would shine through a face
    face_top = min(f[1] for f in look.faces) * H
    face_mid = max((f[1] + f[3]) / 2 for f in look.faces) * H
    letters, _base = ink(word, file, block.sizes[0])
    x, best = (W - block.width) // 2, None
    for y in np.linspace(top * 0.7, max(top * 0.7, face_mid - 0.35 * block.height), 16):  # how much of the word can still be read
        y = int(y)
        part = mask[y:y + letters.shape[0], max(0, x):x + letters.shape[1]]
        shown = letters[:part.shape[0], max(0, -x):max(0, -x) + part.shape[1]] / 255
        cols = shown.sum(0) > 0
        hidden = float((shown * part).sum() / max(1.0, shown.sum()))
        gone = float(((shown * part).sum(0)[cols] / np.maximum(1, shown.sum(0)[cols]) > 0.80).mean())  # letters that vanish whole
        over = max(0.0, (y + letters.shape[0] - face_top) / letters.shape[0])  # it must meet the head, or it is not behind anything
        score = abs(hidden - 0.16) + 1.6 * gone + (0.5 if hidden < 0.03 else 0) + 0.1 * max(0, over - 0.7)
        if best is None or score < best[0]:
            best = (score, y, hidden, gone)
    if best is None or best[2] > 0.42 or best[2] < 0.03 or best[3] > 0.20:
        return None
    y = best[1]
    around = canvas.ground(x, y, block.width, block.height)
    dark = float(np.median(around)) < 0.42
    colour = WHITE if dark else INK
    accent = _accent(canvas.im, float(np.median(around)), order.colour, 2.8)
    canvas.line(block, 0, x, y, accent if _ratio(_light(accent), float(np.median(around))) >= 2.6 else colour, hide=mask)
    if rest or order.words.below:
        text = rest or order.words.below
        room = Canvas(canvas.im, canvas.look)
        small = _small(room, Order(order.words, order.font), "behind", text, W - 2 * side, size=0.05 if rest else 0.038, track=0.03)
        place = find_place(look, W, H, small.width, small.height, aligns=("center", "left", "right"), prefer=1.0, below=max(0.6 * H, y + block.height * 1.1))
        if place is None:
            place = Place((W - small.width) // 2, H - bottom - small.height, "center", 0)
        letters_colour, _a, d = _colours(canvas, order, place, small.width, small.height, need=CONTRAST_SMALL)
        canvas.block(small, place, letters_colour, accent=_a, key=order.words.key, shadow=0.3 if d else 0)
    return Made("behind", canvas.done(), best[0] - 0.45, (x, y, block.width, block.height))


def _on_card(canvas: Canvas, order: Order) -> Made | None:
    """The photo with a border on a card in its own colour, the words under it: nothing is written on the picture."""
    W, H, u = canvas.W, canvas.H, canvas.u
    dark = float(np.median(canvas.ground(0, 0, W, H))) < 0.10
    found = accent_of(canvas.im)
    hue = found[0] if found else 0.11
    card = tuple(round(c * 255) for c in colorsys.hls_to_rgb(hue, 0.085 if dark else 0.945, 0.22 if dark else 0.42))
    colour, edge = (WHITE if dark else INK), round(0.05 * u)
    under = float(_linear(np.array([[card]], np.uint8))[0, 0])
    accent = _accent(canvas.im, under, order.colour, 3.4)
    file, words, latin = order.file("card"), order.head("card").split(), order.words.script == "latin"
    wide = W > H * 1.15
    small = _small(canvas, order, "card", order.words.below, (W * 0.38 if wide else W - 2 * edge) * 0.92, size=0.026, track=0.18) if order.words.below else None
    extra = small.height + 0.04 * u if small else 0
    room_w, room_h = (W * 0.38 - edge, H - 4 * edge - extra) if wide else (W - 2.6 * edge, H * (0.26 if H > W * 1.05 else 0.27) - extra)
    best = None
    for n in range(1, 8):
        if lines := break_lines(words, n, file, 0.0):
            m = [_measure(line, file, 0.0) for line in lines]
            size = min(room_w / max(x[0] for x in m), room_h / (n * (max(x[1] for x in m) + max(x[2] for x in m) + (0.05 if latin else 0.12))), 0.125 * u)
            if best is None or size > best[0] * 1.03:
                best = (size, lines)
    if best is None or best[0] < 0.034 * u:
        return None
    block = set_even(best[1], best[0], file, gap=0.05 if latin else 0.12)
    text_h = block.height + round(extra)
    out = np.empty((H, W, 3), np.float32)
    out[:] = card
    if wide:
        pw, ph, px, py = round(W * 0.60 - edge), H - 2 * edge, round(W * 0.40), edge
    else:
        pw, ph, px, py = W - 2 * edge, H - 2 * edge - text_h - round(1.7 * edge), edge, edge
    picture, _ = crop_to(canvas.im, canvas.look, (pw, ph))
    k = 3
    hole = Image.new("L", (pw * k, ph * k), 0)
    ImageDraw.Draw(hole).rounded_rectangle((0, 0, pw * k - 1, ph * k - 1), 0.022 * u * k, fill=255)
    m = np.asarray(hole.resize((pw, ph), Image.LANCZOS)).astype(np.float32)[..., None] / 255
    out[py:py + ph, px:px + pw] = out[py:py + ph, px:px + pw] * (1 - m) + np.asarray(picture).astype(np.float32) * m
    canvas.a = out
    right = order.words.script == "arabic"
    x, y = (edge if wide else round(1.3 * edge)), ((H - text_h) // 2 if wide else py + ph + round(0.95 * edge))
    if right:
        x = (round(W * 0.40) - edge if wide else W - round(1.3 * edge)) - block.width
    place = Place(x, y, "right" if right else "left", 0)
    canvas.block(block, place, colour, accent=accent, key=order.words.key)
    if small:
        canvas.block(small, Place(_follow(block, small, place.align, x), y + block.height + round(0.04 * u), place.align, 0), colour, opacity=0.7)
    return Made("card", canvas.done(), 0.34, (x, y, block.width, text_h))


def quote(canvas: Canvas, order: Order) -> Made | None:
    if len(order.words.head) < 18:
        return None
    W, u = canvas.W, canvas.u
    who = order.words.author or order.words.below
    small = _small(canvas, order, "quote", who, W * 0.7, size=0.028, track=0.16) if who else None
    mark, _ = ink("“", "DMSerifDisplay-Regular.ttf", round(0.30 * u))
    over = mark.shape[0] + round(0.035 * u)
    under = small.height + round(0.05 * u) if small else 0
    wide = W > canvas.H * 1.15
    got = _best(canvas, order, "quote", width=0.52 if wide else 0.82, height=0.42, biggest=0.095, counts=range(2, 9), aligns=("left", "center"), gap=0.10, under=over + under)
    if got is None:
        return None
    block, place = got
    h, w = block.height + over + under, max(block.width, small.width if small else 0)
    colour, accent, dark = _colours(canvas, order, place, w, h, need=CONTRAST_SMALL)
    canvas.paint(mark, place.x + ((block.width - mark.shape[1]) // 2 if place.align == "center" else block.width - mark.shape[1] if place.align == "right" else 0), place.y, accent)
    canvas.block(block, Place(place.x, place.y + over, place.align, 0), colour, shadow=0.22 if dark else 0.0)
    if small:
        canvas.block(small, Place(_follow(block, small, place.align, place.x), place.y + over + block.height + round(0.05 * u), place.align, 0), colour, opacity=0.9)
    return Made("quote", canvas.done(), place.cost, (place.x, place.y, block.width, h))


_DRAW = {"poster": poster, "editorial": editorial, "clean": clean, "cinema": cinema, "behind": behind, "label": label, "card": _on_card, "quote": quote}


def make(path: Path, text: str, *, small: str = "", styles: list[str] | None = None, shape: str = "keep", font: str = "", colour: str = "", size: float = 1.0,
         most: int = 4) -> list[Made]:
    """The picture with the words on it, in the looks that suit it best (or the ones asked for), best first."""
    words = words_of(text, small)
    if not words.head:
        raise ValueError("Tell me what to write on the picture.")
    im = load(path)
    im, look = crop_to(im, look_at(im), SHAPES.get(shape, SHAPES["keep"])[1])
    file = vcaptions.load_own_fonts()[font][1] if font in vcaptions.load_own_fonts() else ""
    order = Order(words, file, colour if _HEX.fullmatch(colour or "") else "", min(1.4, max(0.6, size)))
    wanted = [s for s in styles or [] if s in _DRAW]
    made: list[Made] = []
    for style in wanted or _DRAW:
        try:
            if (one := _DRAW[style](Canvas(im, look), order)) is not None:
                made.append(one)
        except Exception as exc:  # noqa: BLE001 - one look that fails doesn't take the others with it
            log.warning("The look %s failed: %s", style, exc)
    if not wanted:
        count = len(words.head.split())
        for m in made:
            m.cost += {"poster": -0.10 if count <= 8 else 0.15, "cinema": -0.02 if count <= 4 else 0.2, "quote": -0.4 if words.quoted else 0.35,
                       "label": 0.08, "card": 0.0 if count > 9 else 0.1, "clean": 0.0, "editorial": -0.05, "behind": -0.1}[m.style]
        made.sort(key=lambda m: m.cost)
        made = [m for i, m in enumerate(made) if m.cost < max(0.8, made[0].cost + 0.35) or i < 3 and m.cost < 1.5]  # only the ones that came out well
    if not made and wanted:  # the look asked for can't be made with this picture
        return make(path, text, small=small, shape=shape, font=font, colour=colour, size=size, most=1)
    return made[:max(1, most)]
