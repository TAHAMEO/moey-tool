"""One-click tools for photos and frames (0.11.0): cut out anything, select what is clicked on, take something out of a photo, make it
larger, stand it upright, take red eyes away. Small models on the processor; each is downloaded the first time it is used.
What they make is ordinary: a mask, an outline, a new picture. So everything can still be changed by hand afterwards."""

from __future__ import annotations

import atexit
import logging
import math
import os
import threading
import time
from collections.abc import Callable
from typing import Any

import cv2
import numpy as np

from .. import tidy

log = logging.getLogger(__name__)
#: How large the downloads are, for the words on the screen.
NEEDS = {"cutout": ("smart_cutout",), "erase": ("smart_eraser",), "larger": ("smart_larger",), "select": ("smart_select",), "separate": ("smart_voice", "smart_music")}
IDLE_S = 180
_lock, _sessions, _busy = threading.Lock(), {}, threading.Lock()
_touch: Any = None
_rest: threading.Timer | None = None


def ready(what: str) -> bool:
    from ..media import models

    return all(models.is_available(k) for k in NEEDS[what])


def megabytes(what: str) -> int:
    """What still has to be downloaded for a tool (once)."""
    from ..media import models

    sizes = {(m.packed[1] if m.packed else k): (m.packed[2] if m.packed else m.size) for k in NEEDS[what] if not models.is_available(k) for m in [models.MODELS[k]]}
    return math.ceil(sum(sizes.values()) / 1e6)


def fetch(what: str, say: Callable[[float, str], None] | None = None) -> None:
    from ..media import models

    left = megabytes(what)
    for k in NEEDS[what]:
        models.ensure(k, (lambda p: say(p, f"Getting this tool ready, only this once ({left} MB)")) if say else None)


def session(key: str) -> Any:
    """A model that stays in memory while it is used, and leaves it afterwards."""
    import onnxruntime as ort

    from ..media import models

    global _rest
    with _lock:
        now = time.monotonic()
        for name in [n for n, (_s, used) in _sessions.items() if n != key and now - used > IDLE_S]:
            del _sessions[name]
        if key not in _sessions:
            o = ort.SessionOptions()
            o.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) - 1))
            o.log_severity_level = 3
            o.enable_cpu_mem_arena = o.enable_mem_pattern = False  # else each keeps its largest working memory: 1.8 GB after a few photos, now 0.75
            _sessions[key] = (ort.InferenceSession(str(models.ensure(key)), o, providers=["CPUExecutionProvider"]), now)
        s = _sessions[key][0]
        _sessions[key] = (s, now)
        if _rest is None:
            _rest = threading.Timer(IDLE_S, _tidy)
            _rest.daemon = True
            _rest.start()
        return s


def _tidy() -> None:
    """Nobody has used a tool for a while: the memory goes back to the computer. Who is using one right now holds on to it."""
    global _rest
    with _lock:
        now = time.monotonic()
        for name in [n for n, (_s, used) in _sessions.items() if now - used >= IDLE_S]:
            del _sessions[name]
        _rest = threading.Timer(max(1, IDLE_S - now + min(used for _s, used in _sessions.values())), _tidy) if _sessions else None
        if _rest is not None:
            _rest.daemon = True
            _rest.start()
    tidy.give_back()


def forget() -> None:
    global _touch
    with _lock:
        _sessions.clear()
    with _busy:
        if _touch is not None:
            _touch.close()
            _touch = None
    global _seek
    with _seeking:
        if _seek is not None:
            _seek.close()
            _seek = None


# ------------------------------------------------------------------ cutting out
def _guided(guide: np.ndarray, mask: np.ndarray, r: int, eps: float) -> np.ndarray:
    """The mask with the edges of the picture (hair, leaves)."""
    k = (2 * r + 1, 2 * r + 1)
    mg, mm = cv2.blur(guide, k), cv2.blur(mask, k)
    a = (cv2.blur(guide * mask, k) - mg * mm) / (cv2.blur(guide * guide, k) - mg * mg + eps)
    return np.clip(cv2.blur(a, k) * guide + cv2.blur(mm - a * mg, k), 0, 1)


def rough(im: np.ndarray) -> np.ndarray:
    """What the picture is about, 0-1, in the size of the model."""
    x = cv2.resize(im, (1024, 1024), interpolation=cv2.INTER_AREA if max(im.shape[:2]) > 1024 else cv2.INTER_LINEAR).astype(np.float32)
    x = x / max(1.0, float(x.max())) - 0.5
    s = session("smart_cutout")
    with _busy:
        y = s.run(None, {s.get_inputs()[0].name: x.transpose(2, 0, 1)[None]})[0][0, 0]
    lo, hi = float(y.min()), float(y.max())
    return ((y - lo) / max(1e-6, hi - lo)).astype(np.float32)


def cut_out(im: np.ndarray) -> np.ndarray:
    """What the picture is about, 0-1, at its full size, with fine edges. Anything: a cup, a car, a dog, a group of people."""
    h, w = im.shape[:2]
    m = np.clip(cv2.resize(rough(im), (w, h), interpolation=cv2.INTER_CUBIC), 0, 1)
    if max(h, w) > 1100:  # the model saw a smaller picture: the edges come from the large one
        g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
        fine = _guided(g, m, max(2, round(max(h, w) / 1024 * 2)), 1e-4)
        edge = np.clip(1 - np.abs(m - 0.5) * 2, 0, 1) ** 0.5
        m = m * (1 - edge) + fine * edge
    return np.clip((m - 0.12) / 0.8, 0, 1).astype(np.float32)


def clean_edges(rgb: np.ndarray, a: np.ndarray) -> np.ndarray:
    """Hair and edges keep a shine of the old background; they get the colour of what is just inside instead."""
    edge = (a > 0.004) & (a < 0.97)
    if not edge.any():
        return rgb
    solid = (a >= 0.97).astype(np.float32)
    s = max(1.5, max(rgb.shape[:2]) / 300)
    near = cv2.GaussianBlur(solid, (0, 0), s)
    inside = cv2.GaussianBlur(rgb.astype(np.float32) * solid[..., None], (0, 0), s) / np.maximum(near, 1e-3)[..., None]
    k = (edge * np.clip(near * 6, 0, 1) * (1 - a) ** 0.5)[..., None]
    return np.clip(rgb * (1 - k) + inside * k, 0, 255).astype(np.uint8)


# ------------------------------------------------------------------ selecting
def _touched(im: np.ndarray, x: float, y: float) -> np.ndarray:
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    from mediapipe.tasks.python.components.containers import keypoint

    from ..media import models

    global _touch
    with _busy:
        if _touch is None:
            _touch = vision.InteractiveSegmenterLegacy.create_from_options(vision.InteractiveSegmenterLegacyOptions(
                base_options=BaseOptions(model_asset_buffer=models.ensure("smart_select").read_bytes()), output_category_mask=False, output_confidence_masks=True))
        region = vision.InteractiveSegmenterLegacyRegionOfInterest
        got = _touch.segment(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(im)), region(format=region.Format.KEYPOINT, keypoint=keypoint.NormalizedKeypoint(x, y)))
        return np.array(np.squeeze(got.confidence_masks[-1].numpy_view()), np.float32)


def _here(on: np.ndarray, x: float, y: float) -> np.ndarray:
    """Only the piece somebody clicked on, without holes in it."""
    h, w = on.shape
    _count, parts = cv2.connectedComponents(on.astype(np.uint8))
    px, py = min(w - 1, max(0, int(x * w))), min(h - 1, max(0, int(y * h)))
    n = parts[py, px]
    if n == 0:  # beside it: the nearest piece
        r = max(3, min(h, w) // 25)
        part = parts[max(0, py - r):py + r + 1, max(0, px - r):px + r + 1]
        some = part[part > 0]
        if not len(some):
            return np.zeros_like(on, bool)
        n = np.bincount(some).argmax()
    one = (parts == n).astype(np.uint8)
    outlines, tree = cv2.findContours(one, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    for c, t in zip(outlines, tree[0] if tree is not None else (), strict=False):
        if t[3] >= 0 and cv2.contourArea(c) < 0.03 * one.sum():
            cv2.drawContours(one, [c], -1, 1, -1)
    return one > 0


def pick(im: np.ndarray, x: float, y: float, person: np.ndarray | None = None) -> np.ndarray:
    """The thing at (x, y): a mask 0-1. A person is taken whole when there is a mask of the people in the picture."""
    k = min(1.0, 1024 / max(im.shape[:2]))
    small = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im
    h, w = small.shape[:2]
    on = _touched(small, x, y)
    on = cv2.resize(on, (w, h)) if on.shape != (h, w) else on
    if person is not None:
        who = cv2.resize(person, (w, h))
        if who[min(h - 1, int(y * h)), min(w - 1, int(x * w))] > 0.6 and (on > 0.5)[who > 0.5].mean() > 0.15:
            on = np.maximum(np.where(who > 0.5, on, on * 0.4), who)
    g = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255
    on = _guided(g, on, max(2, round(max(h, w) / 300)), 3e-4)
    solid = _here(cv2.morphologyEx((on > 0.5).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0, x, y)
    return cv2.resize(np.where(cv2.dilate(solid.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0, np.maximum(on, solid * 0.6), 0).astype(np.float32), (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR)


def wand(im: np.ndarray, x: float, y: float, tolerance: float = 25, *, joined: bool = True) -> np.ndarray:
    """Everything of the same colour as the point (magic wand). ``joined``: only what hangs together with it."""
    k = min(1.0, 1400 / max(im.shape[:2]))
    lab = cv2.cvtColor(cv2.GaussianBlur(cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im, (0, 0), 0.8).astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    h, w = lab.shape[:2]
    px, py = min(w - 1, max(0, int(x * w))), min(h - 1, max(0, int(y * h)))
    seed = np.median(lab[max(0, py - 2):py + 3, max(0, px - 2):px + 3].reshape(-1, 3), axis=0)
    d = (lab - seed) * (0.7, 1.0, 1.0)
    on = np.linalg.norm(d, axis=2) < 2 + tolerance * 0.7
    if joined:
        on = _here(cv2.morphologyEx(on.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) > 0, x, y)
    return cv2.resize(on.astype(np.float32), (im.shape[1], im.shape[0]), interpolation=cv2.INTER_LINEAR)


def rings(mask: np.ndarray, most: int = 60, points: int = 600) -> list[list[list[float]]]:
    """A mask as outlines (points as shares), the way a person would draw them with the lasso. Holes are outlines inside outlines."""
    k = min(1.0, 1400 / max(mask.shape))
    m = cv2.resize(mask, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else mask
    h, w = m.shape
    m = cv2.copyMakeBorder((cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.0) > 0.5).astype(np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0)
    found, _ = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    found = sorted((c for c in found if cv2.contourArea(c) > max(12.0, 0.00006 * h * w)), key=cv2.contourArea, reverse=True)[:most]
    out = []
    for c in found:
        slack = 0.6
        while len(few := cv2.approxPolyDP(c, slack, True)) > points:
            slack *= 1.4
        if len(few) >= 3:
            out.append([[round((float(px) - 0.5) / w, 5), round((float(py) - 0.5) / h, 5)] for px, py in few[:, 0]])
    return out


# ------------------------------------------------------------------ taking something out
def _fill(part: np.ndarray, hole: np.ndarray) -> np.ndarray:
    x = cv2.resize(part, (512, 512), interpolation=cv2.INTER_AREA if part.shape[0] > 512 else cv2.INTER_CUBIC).astype(np.float32) / 255
    m = (cv2.resize(hole, (512, 512), interpolation=cv2.INTER_LINEAR) > 0.02).astype(np.float32)
    s = session("smart_eraser")
    with _busy:
        y = s.run(None, {"image": x.transpose(2, 0, 1)[None], "mask": m[None, None]})[0][0].transpose(1, 2, 0)
    return cv2.resize(np.clip(y, 0, 255), (part.shape[1], part.shape[0]), interpolation=cv2.INTER_CUBIC)


def erase(im: np.ndarray, mask: np.ndarray, say: Callable[[float], None] | None = None) -> np.ndarray:
    """The photo without what is under the mask; the rest of it isn't touched. Every separate thing is filled on its own, so each is as sharp as it can be."""
    h, w = im.shape[:2]
    out = im.copy()
    # what was selected ends a little inside the thing, and its shadow lies beside it: both would show as a dark cloud in the new part
    solid = (mask > 0.25).astype(np.uint8)
    grow = max(3, round(min(min(h, w) * 0.02, max(min(h, w) * 0.006, 0.12 * math.sqrt(float(solid.sum()))))))
    hole = cv2.dilate(solid, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1)))
    if not hole.any():
        return out
    if hole.mean() > 0.92:
        raise ValueError("Nothing of the picture would be left. Select only the thing that should go.")
    near = cv2.dilate(hole, np.ones((2 * grow + 1, 2 * grow + 1), np.uint8))
    count, parts, stats, _ = cv2.connectedComponentsWithStats(near)
    for n in range(1, count):
        x, y, bw, bh = (int(stats[n, i]) for i in (cv2.CC_STAT_LEFT, cv2.CC_STAT_TOP, cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT))
        side = min(max(h, w), max(round(max(bw, bh) * 3.0), 256))
        cx, cy = x + bw / 2, y + bh / 2
        sw, sh = min(w, side), min(h, side)
        x0, y0 = int(min(max(0, cx - sw / 2), w - sw)), int(min(max(0, cy - sh / 2), h - sh))
        area = np.s_[y0:y0 + sh, x0:x0 + sw]
        part, mine = out[area], (hole[area] > 0) & (parts[area] == n)
        every = hole[area].astype(np.float32)  # other things that go as well aren't copied from
        px, py = side - sw, side - sh
        full, holes = (cv2.copyMakeBorder(a, 0, py, 0, px, cv2.BORDER_REFLECT_101 if min(sw, sh) > max(px, py) else cv2.BORDER_REPLICATE) for a in (part, every))
        new = _fill(full, holes)[:sh, :sw]
        # the grain of the photo, so that the place doesn't look like plastic
        f = part.astype(np.float32)
        fine, outside = f - cv2.GaussianBlur(f, (0, 0), 1.5), every < 0.5
        if outside.sum() > 200:
            level = min(7.0, float(np.median(np.abs(fine[outside]))) * 1.48)
            mine_fine = float(np.median(np.abs((new - cv2.GaussianBlur(new, (0, 0), 1.5))[mine]))) * 1.48 if mine.any() else 0
            noise = cv2.GaussianBlur(np.random.default_rng(n).standard_normal((sh, sw), np.float32), (0, 0), 0.7)
            new = new + (noise / max(1e-3, float(noise.std())) * max(0.0, level - mine_fine))[..., None]
        soft = cv2.GaussianBlur(mine.astype(np.float32), (0, 0), max(0.8, min(grow * 0.4, min(h, w) * 0.003)))
        soft = np.maximum(soft, mine)[..., None]
        out[area] = np.clip(f * (1 - soft) + new * soft, 0, 255).astype(np.uint8)
        if say:
            say(n / (count - 1))
    return out


# ------------------------------------------------------------------ larger and sharper
def larger(im: np.ndarray, times: float = 2, *, strength: float = 0.8, say: Callable[[float], None] | None = None) -> np.ndarray:
    """2 or 4 times the size (or the same size, only sharper, with 1), with real detail instead of a blur. RGB or RGBA."""
    rgb, h, w = np.ascontiguousarray(im[..., :3]), im.shape[0], im.shape[1]
    W, H = round(w * times), round(h * times)
    if W * H > 60e6:
        raise ValueError("That would be too large to work with (more than 60 megapixels).")
    k = 1.0
    if times <= 1 and max(h, w) > 1200:  # only sharper: what the model adds shows best from a little smaller
        k = max(0.5, 1200 / max(h, w))
    x = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else rgb
    s, tile, edge = session("smart_larger"), 256, 16
    padded = cv2.copyMakeBorder(x, edge, edge, edge, edge, cv2.BORDER_REFLECT_101 if min(x.shape[:2]) > edge else cv2.BORDER_REPLICATE)
    rows, cols = range(0, x.shape[0], tile), range(0, x.shape[1], tile)
    out = np.zeros((H, W, 3), np.uint8)
    step = (H / x.shape[0], W / x.shape[1])
    done = 0
    for y0 in rows:
        for x0 in cols:
            y1, x1 = min(x.shape[0], y0 + tile), min(x.shape[1], x0 + tile)
            part = padded[y0:y1 + 2 * edge, x0:x1 + 2 * edge].astype(np.float32) / 255
            with _busy:
                got = s.run(None, {s.get_inputs()[0].name: part.transpose(2, 0, 1)[None]})[0][0].transpose(1, 2, 0)
            got = got[4 * edge:4 * (edge + y1 - y0), 4 * edge:4 * (edge + x1 - x0)]
            ty0, ty1, tx0, tx1 = round(y0 * step[0]), round(y1 * step[0]), round(x0 * step[1]), round(x1 * step[1])
            out[ty0:ty1, tx0:tx1] = cv2.resize(np.clip(got * 255 + 0.5, 0, 255).astype(np.uint8), (tx1 - tx0, ty1 - ty0), interpolation=cv2.INTER_AREA if step[0] < 4 else cv2.INTER_LINEAR)
            done += 1
            if say:
                say(done / (len(rows) * len(cols)))
    if strength < 1:
        out = cv2.addWeighted(out, strength, cv2.resize(rgb, (W, H), interpolation=cv2.INTER_CUBIC), 1 - strength, 0)
    if im.shape[2] == 4:
        out = np.dstack([out, cv2.resize(im[..., 3], (W, H), interpolation=cv2.INTER_CUBIC)])
    return out


# ------------------------------------------------------------------ standing upright, red eyes, skin
def tilt(im: np.ndarray, most: float = 12.0) -> float:
    """How many degrees the picture has to be turned so that the horizon lies flat and walls stand; 0 when there is nothing to go by."""
    k = min(1.0, 1000 / max(im.shape[:2]))
    g = cv2.cvtColor(cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im, cv2.COLOR_RGB2GRAY)
    side = min(g.shape)
    lines = cv2.HoughLinesP(cv2.Canny(cv2.GaussianBlur(g, (0, 0), 1.2), 50, 140), 1, np.pi / 720, max(30, side // 9), minLineLength=side * 0.12, maxLineGap=side * 0.012)
    if lines is None:
        return 0.0
    angles, weights = [], []
    for x0, y0, x1, y1 in lines.reshape(-1, 4).astype(float):
        a = math.degrees(math.atan2(y1 - y0, x1 - x0))
        off = (a + 45) % 90 - 45  # away from flat or upright
        flat = abs((a + 90) % 180 - 90) < 45
        if abs(off) <= most:
            angles.append(off)
            weights.append(math.hypot(x1 - x0, y1 - y0) ** 1.5 * (1.3 if flat else 1.0))
    if not angles or len(angles) < 3 and max(math.hypot(x1 - x0, y1 - y0) for x0, y0, x1, y1 in lines.reshape(-1, 4).astype(float)) < 0.5 * side:
        return 0.0
    a, w = np.array(angles), np.array(weights)
    grid = np.arange(-most, most + 0.01, 0.1)
    votes = (w[None] * np.exp(-0.5 * ((grid[:, None] - a[None]) / 0.45) ** 2)).sum(1)
    best = float(grid[votes.argmax()])
    if votes.max() < 0.36 * w.sum():  # lines in every direction: nothing to stand it by
        return 0.0
    return 0.0 if abs(best) < 0.15 else round(-best, 1)


_seek: Any = None
_seeking = threading.Lock()


def every_face(im: np.ndarray, near: list[tuple[float, float, float, float]] | None = None, levels: tuple[float, ...] = (1, 0.5, 0.25, 0.125)) -> list[tuple[float, float, float, float]]:
    """Every face as shares of the picture, the largest first: small ones, turned away ones and groups too. The model looks at the whole and at
    ever smaller overlapping pieces; a face is seen by many of them, a pattern that only looks like one by few. ``near``: only around these
    (the frames in between, much faster)."""
    global _seek
    import mediapipe as mp

    h, w = im.shape[:2]
    k = min(1.0, 1536 / max(h, w))
    if k < 1:
        im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        h, w = im.shape[:2]
    pieces: list[tuple[int, int, int, float]] = []
    if near is None:
        for level in levels:
            side = int(min(h, w) * level)
            if side < 64:
                continue
            xs, ys = (np.unique(np.linspace(0, n - side, math.ceil((n - side) / (side * 0.5)) + 1).astype(int)) for n in (w, h))
            pieces += [(int(x), int(y), side, level) for y in ys for x in xs]
    else:
        for x0, y0, x1, y1 in near:
            for grow in (2.2, 3.4):
                side = int(min(min(h, w), max(48, grow * max((x1 - x0) * w, (y1 - y0) * h))))
                pieces.append((int(min(max(0, (x0 + x1) / 2 * w - side / 2), w - side)), int(min(max(0, (y0 + y1) / 2 * h - side / 2), h - side)), side, grow))
    found = []
    with _seeking:
        if _seek is None:
            from mediapipe.tasks.python import BaseOptions, vision

            from ..media import models

            _seek = vision.FaceDetector.create_from_options(vision.FaceDetectorOptions(base_options=BaseOptions(model_asset_path=str(models.ensure("face_detector"))), min_detection_confidence=0.3))
        for x, y, side, level in pieces:
            part = cv2.resize(im[y:y + side, x:x + side], (256, 256), interpolation=cv2.INTER_AREA if side > 256 else cv2.INTER_LINEAR)
            for d in _seek.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(part))).detections or []:
                b, q = d.bounding_box, side / 256
                found.append((float(d.categories[0].score), x + b.origin_x * q, y + b.origin_y * q, b.width * q, b.height * q, level))
    kept: list[list[float]] = []
    for f in sorted(found, reverse=True):
        for q in kept:
            if max(0.0, min(f[1] + f[3], q[1] + q[3]) - max(f[1], q[1])) * max(0.0, min(f[2] + f[4], q[2] + q[4]) - max(f[2], q[2])) > 0.35 * min(f[3] * f[4], q[3] * q[4]):
                q[6] += 1
                break
        else:
            kept.append([*f, 1])
    sure = [f for f in kept if (f[0] > 0.55 if near is not None else (f[0] >= 0.8 and f[6] >= 8) or (f[0] >= 0.7 and f[6] >= 15 and f[5] > 0.2))]
    return [(max(0.0, f[1] / w), max(0.0, f[2] / h), min(1.0, (f[1] + f[3]) / w), min(1.0, (f[2] + f[4]) / h)) for f in sorted(sure, key=lambda f: -f[3] * f[4])]


def red_eyes(im: np.ndarray, faces: list[tuple[float, float, float, float]]) -> list[dict[str, Any]]:
    """Retouching marks on the red of the pupils."""
    h, w = im.shape[:2]
    out = []
    for fx0, fy0, fx1, fy1 in faces:
        x0, x1, top, low = int(fx0 * w), int(fx1 * w), int((fy0 + (fy1 - fy0) * 0.25) * h), int((fy0 + (fy1 - fy0) * 0.62) * h)
        part = im[max(0, top):low, max(0, x0):x1].astype(np.float32)
        if part.size < 300:
            continue
        r, g, b = part[..., 0], part[..., 1], part[..., 2]
        red = ((r > 70) & (r > 1.9 * np.maximum(g, b)) & (r - np.maximum(g, b) > 45)).astype(np.uint8)
        red = cv2.morphologyEx(red, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        wide = x1 - x0
        _, _, stats, mid = cv2.connectedComponentsWithStats(red)
        eyes = []
        for n in range(1, len(stats)):
            bw, bh, area = stats[n, cv2.CC_STAT_WIDTH], stats[n, cv2.CC_STAT_HEIGHT], stats[n, cv2.CC_STAT_AREA]
            if 0.012 * wide < max(bw, bh) < 0.17 * wide and 0.5 < bw / max(1, bh) < 2 and area > 0.45 * bw * bh:
                eyes.append((area, mid[n], max(bw, bh)))
        for _, (cx, cy), size in sorted(eyes, key=lambda e: -e[0])[:2]:
            out.append({"kind": "redeye", "points": [[round((cx + max(0, x0)) / w, 5), round((cy + max(0, top)) / h, 5)]], "size": round(size * 1.7 / min(w, h), 5), "amount": 100, "soft": 0.35})
    return out


def skin(im: np.ndarray, amount: float, people: np.ndarray | None = None) -> np.ndarray:
    """Smoother skin that still looks like skin: blotches go, pores, eyes, hair and beard stay. For photos and for every frame of a video."""
    h, w = im.shape[:2]
    k = min(1.0, 900 / max(h, w))
    small = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im
    ycc = cv2.cvtColor(small, cv2.COLOR_RGB2YCrCb).astype(np.float32)
    cr, cb = ycc[..., 1] - 128, ycc[..., 2] - 128
    # every skin colour lies near one line in Cr/Cb, light or dark
    d = np.hypot((cr - 20) / 17, (cb + 18) / 17)
    on = np.clip(1.6 - d, 0, 1) * np.clip((ycc[..., 0] - 25) / 30, 0, 1)
    if people is not None:
        on *= cv2.resize(people, (small.shape[1], small.shape[0]))
    on = cv2.GaussianBlur(on, (0, 0), max(1.0, max(small.shape[:2]) / 250))
    if float(on.mean()) < 0.002:
        return im
    r = max(2.0, max(small.shape[:2]) / 220)
    f = small.astype(np.float32) / 255
    y = ycc[..., 0] / 255
    even = _even(f, y, max(3, round(r * 1.6)), 0.0045)
    diff = (even - f) * on[..., None] * min(1.0, amount / 100) * 0.92
    if k < 1:
        diff = cv2.resize(diff, (w, h), interpolation=cv2.INTER_LINEAR)
    return np.clip(im.astype(np.float32) + diff * 255, 0, 255).astype(np.uint8)


def _even(f: np.ndarray, guide: np.ndarray, r: int, eps: float) -> np.ndarray:
    """A guided blur: flat places become even, edges stay."""
    k = (2 * r + 1, 2 * r + 1)
    mg = cv2.blur(guide, k)
    var = cv2.blur(guide * guide, k) - mg * mg + eps
    mf = cv2.blur(f, k)
    a = (cv2.blur(f * guide[..., None], k) - mg[..., None] * mf) / var[..., None]
    return cv2.blur(a, k) * guide[..., None] + cv2.blur(mf - a * mg[..., None], k)


atexit.register(forget)
