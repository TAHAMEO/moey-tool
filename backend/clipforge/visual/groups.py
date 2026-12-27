"""0.8.6: every shot is framed for the people in it.

Before, one camera followed one person, and a shot of three to six people was shown whole: a strip a third of the screen
high between two blurred bars, every face the size of a fingernail. Here each shot is looked at on its own:

* everybody fits into one 9:16 window: that window, on all of them;
* two to six people further apart: the picture is cut into rows, each row a close window on the people who sit together,
  and the window goes with them when they move;
* a longer shot in which one mouth clearly does the talking: that person fills the frame for a while, then everybody again;
* a small camera in the corner of a game or of a video that is watched: the camera above, the game below;
* one person beside a picture is not a reaction video: the person is followed.

Rows, not a grid of cut-out heads: a row keeps shoulders, hands and the room, and nobody's face is cut at an edge."""

from __future__ import annotations

import itertools
import logging
import math
import statistics
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy, Tile
from ..vendor.autoclip.reframe.smoothing import SmoothingConfig, keep_in_view, smooth_series

log = logging.getLogger(__name__)

#: a face narrower than this share of the picture, or than this share of the largest one, is somebody in the background
FACE_MIN, FACE_SHARE = 0.018, 0.42
#: more people than this are a crowd: the picture stays whole
CROWD = 8
#: a source pixel is never drawn larger than this many output pixels, or the picture goes soft
SHARPEST = 4.2
#: how long everybody shows before the one who talks fills the frame, and how long that stays
TOGETHER_S, ALONE_S, SHORTEST_S = 3.0, 4.6, 1.8
GAP = 6  # the line between two rows, pixels


@dataclass
class Person:
    """One face through one shot: ``(time, centre x, centre y, width)`` in source pixels, clip time."""

    seen: list[tuple[float, float, float, float]] = field(default_factory=list)
    #: how often a second look agreed that it is a face (split.sample_faces with ``check``)
    sure: int = 1

    def middle(self, k: int) -> float:
        return statistics.median(p[k] for p in self.seen)

    @property
    def cx(self) -> float:
        return self.middle(1)

    @property
    def cy(self) -> float:
        return self.middle(2)

    @property
    def w(self) -> float:
        return self.middle(3)

    @property
    def roams(self) -> float:
        """How far the face goes from its middle place, in face widths (nine times out of ten)."""
        return float(np.percentile([max(abs(p[1] - self.cx), abs(p[2] - self.cy)) for p in self.seen], 90)) / max(1.0, self.w)


# ------------------------------------------------------------------ who is there
def sure_enough(width: float) -> float:
    """The share of the second looks that must have seen a face (``width``: of the picture). 0.8.7: a near face shows its eyes, nose
    and mouth (75 to 100 % of the looks at real people, a plant behind a speaker 29 %); a far one often does not (17 % at a long table)."""
    return 0.45 if width >= 0.09 else 0.15


def people(samples: list[dict], src: tuple[int, int], shift: float = 0.0) -> list[Person]:
    """The faces of :func:`split.sample_faces`, joined into people; only those there for most of the shot."""
    found: list[Person] = []
    for s in samples:
        free = list(found)
        for f in sorted(s["faces"], key=lambda f: -f["area"]):
            side = (f["area"] * src[0] * src[1]) ** 0.5
            x, y = f["cx"] * src[0], f["cy"] * src[1]
            near = min(free, key=lambda p: abs(p.seen[-1][1] - x) + abs(p.seen[-1][2] - y), default=None)
            if near and max(abs(near.seen[-1][1] - x), abs(near.seen[-1][2] - y)) < 1.3 * max(side, near.seen[-1][3]) and 0.45 < side / near.seen[-1][3] < 2.2:
                near.seen.append((s["t"] - shift, x, y, side))
                near.sure += bool(f.get("sure", True))
                free.remove(near)
            else:
                found.append(Person([(s["t"] - shift, x, y, side)], sure=int(bool(f.get("sure", True)))))
    need = max(1, round(0.5 * len(samples)))
    there = [p for p in found if len(p.seen) >= need and p.w >= FACE_MIN * src[0] and p.sure >= max(1, sure_enough(p.w / src[0]) * len(p.seen))]
    largest = max((p.w for p in there), default=0.0)
    return [p for p in there if p.w >= FACE_SHARE * largest]


def comings_and_goings(samples: list[dict], src: tuple[int, int], start: float, end: float, shift: float = 0.0) -> list[tuple[float, float]]:
    """0.10.0: one shot, cut where somebody walks out of the picture (or the camera leaves them) or comes in: their row stayed, half empty.
    Only somebody last seen at the side of the picture is gone; a face not found for a while in the middle looks down."""
    times = [s["t"] - shift for s in samples]
    if len(times) < 6 or end - start < 2 * SHORTEST_S:
        return [(start, end)]
    found: list[Person] = []
    for s in samples:
        free = list(found)
        for f in sorted(s["faces"], key=lambda f: -f["area"]):
            side = (f["area"] * src[0] * src[1]) ** 0.5
            x, y = f["cx"] * src[0], f["cy"] * src[1]
            near = min(free, key=lambda p: abs(p.seen[-1][1] - x) + abs(p.seen[-1][2] - y), default=None)
            if near and max(abs(near.seen[-1][1] - x), abs(near.seen[-1][2] - y)) < 1.3 * max(side, near.seen[-1][3]):
                near.seen.append((s["t"] - shift, x, y, side))
                free.remove(near)
            else:
                found.append(Person([(s["t"] - shift, x, y, side)]))
    found = [p for p in found if len(p.seen) >= max(4, 0.2 * len(times)) and p.w >= FACE_MIN * src[0]]
    largest = max((p.w for p in found), default=0.0)
    cuts: set[float] = set()
    for p in found:
        if p.w < FACE_SHARE * largest:
            continue
        whole = {t for t, x, _y, w in p.seen if 0.42 * w <= x <= src[0] - 0.42 * w}
        there = sorted(whole)
        if not there:
            continue
        beside = {t: min(x, src[0] - x) < 1.5 * w for t, x, _y, w in p.seen}
        if there[0] - start >= SHORTEST_S and beside[there[0]]:
            cuts.add(there[0])
        if end - there[-1] >= SHORTEST_S and beside[there[-1]]:
            cuts.add(min(t for t in [*times, end] if t > there[-1]))
        for t0, t1 in itertools.pairwise(there):
            if t1 - t0 >= SHORTEST_S and beside[t0] and beside[t1]:
                cuts |= {min(t for t in times if t > t0), t1}
    out, last = [], start
    for t in sorted(cuts):
        if t - last >= SHORTEST_S and end - t >= SHORTEST_S:
            out.append((last, t))
            last = t
    return [*out, (last, end)]


def reading_order(persons: list[Person]) -> list[Person]:
    """Left to right; the faces of a video call in rows are read row by row."""
    left = sorted(persons, key=lambda p: p.cy)
    bands: list[list[Person]] = []
    for p in left:
        if bands and p.cy - bands[-1][-1].cy < 1.6 * max(p.w, bands[-1][-1].w):
            bands[-1].append(p)
        else:
            bands.append([p])
    if any(max(a, key=lambda p: p.cx).cx <= min(b, key=lambda p: p.cx).cx for a, b in itertools.permutations(bands, 2)):
        bands = [left]  # somebody stands, somebody sits: still one line of people
    return [p for band in bands for p in sorted(band, key=lambda p: p.cx)]


# ------------------------------------------------------------------ windows
def _around(group: list[Person]) -> tuple[float, float, float, float]:
    """The faces of a group with their hair, ears and chins: (left, top, right, bottom)."""
    return (min(p.cx - 0.85 * p.w for p in group), min(p.cy - 1.05 * p.w for p in group),
            max(p.cx + 0.85 * p.w for p in group), max(p.cy + 1.0 * p.w for p in group))


def window(group: list[Person], others: list[Person], aspect: float, src: tuple[int, int], out_w: int, *, roomy: float = 3.3
           ) -> tuple[float, float, float, float] | None:
    """The best window of this shape on a group: (x, y, w, h), or None when it cannot hold them. Nobody else's face is cut by its
    edge: it is all in or all out."""
    sw, sh = src
    left, top, right, bottom = _around(group)
    left, top, right, bottom = max(0.0, left), max(0.0, top), min(float(sw), right), min(float(sh), bottom)
    face = statistics.median(p.w for p in group)
    need = max((right - left) / aspect, bottom - top, out_w / SHARPEST / aspect)
    if need > sh + 1 or need * aspect > sw + 1:
        return None
    best = None
    for tall in sorted({need, max(need, 2.6 * face), max(need, roomy * face), max(need, 1.3 * roomy * face)}, reverse=True):
        h = min(tall, sh, sw / aspect)
        w = h * aspect
        cx = (left + right) / 2
        for shift in (0.0, -0.12, 0.12, -0.24, 0.24):
            x = min(max(cx + shift * w - w / 2, 0.0), sw - w)
            if x > left + 1 or x + w < right - 1:
                continue
            y = min(max(statistics.fmean(p.cy for p in group) - 0.42 * h, 0.0), sh - h)
            y = min(y, top) if y > top else max(y, bottom - h) if y + h < bottom else y
            y = min(max(y, 0.0), sh - h)
            cut = twice = 0
            for p in others:
                a, b = p.cx - 0.5 * p.w, p.cx + 0.5 * p.w
                inside = max(0.0, min(b, x + w) - max(a, x)) / max(1.0, b - a)
                shown = min(p.cy + 0.6 * p.w, y + h) - max(p.cy - 0.6 * p.w, y) > 0.3 * p.w
                cut += shown and 0.04 < inside < 0.96
                twice += shown and inside >= 0.96
            score = -3.0 * cut - 0.6 * twice - abs(shift) - 0.25 * abs(h - max(need, roomy * face)) / h
            if best is None or score > best[0]:
                best = (score, (x, y, w, h))
    return best[1] if best else None


def _shown_in(p: Person, box: tuple[float, float, float, float]) -> bool:
    x, y, w, h = box
    return x < p.cx < x + w and y < p.cy < y + h


def _parts(items: list, n: int):
    """Every way to cut a line of people into ``n`` runs."""
    for cuts in itertools.combinations(range(1, len(items)), n - 1):
        edges = (0, *cuts, len(items))
        yield [items[a:b] for a, b in itertools.pairwise(edges)]


def rows(persons: list[Person], src: tuple[int, int], out: tuple[int, int]) -> list[tuple[list[Person], tuple[float, float, float, float]]] | None:
    """The people of a shot in two to four rows, so that the smallest face is as large as it can be."""
    line, best = reading_order(persons), None
    for n in range(2, min(4, len(line)) + 1):
        aspect = out[0] / (out[1] / n)
        for groups in _parts(line, n):
            placed = [window(g, [p for p in line if p not in g], aspect, src, out[0]) for g in groups]
            if any(w is None for w in placed):
                continue
            sizes = [p.w * out[0] / w[2] for g, w in zip(groups, placed, strict=True) for p in g]
            score = min(min(sizes), 330) + 0.35 * min(statistics.fmean(sizes), 330)
            score *= {2: 1.0, 3: 0.93, 4: 0.78}[n]
            # 0.9.0: three people close together: the one in the middle stood in both rows
            score *= 0.72 ** sum(_shown_in(p, w) for g, w in zip(groups, placed, strict=True) for p in line if p not in g)
            if best is None or score > best[0]:
                best = (score, list(zip(groups, placed, strict=True)))
    return best[1] if best else None


def _follow(group: list[Person], box: tuple[float, float, float, float], start: float, end: float, src: tuple[int, int]) -> list[CropKeyframe]:
    """The window stays where it is while the faces stay in its middle, and goes with them when they leave it."""
    x, y, w, h = box
    centre = [statistics.fmean(p.cx for p in group), statistics.fmean(p.cy for p in group)]
    if max(p.roams * p.w for p in group) < 0.10 * w or min(len(p.seen) for p in group) < 3:
        return [CropKeyframe(start, x, y)]
    times = sorted({t for p in group for t, *_ in p.seen})
    moves = []
    for t in times:
        now = [[float(np.interp(t, [q[0] for q in p.seen], [q[k] for q in p.seen])) for k in (1, 2)] for p in group]
        moves.append((t, statistics.fmean(v[0] for v in now) - centre[0], statistics.fmean(v[1] for v in now) - centre[1]))
    smooth, face = SmoothingConfig(), max(p.w for p in group)
    left, _t, right, _b = _around(group)
    want = [(t, x + dx) for t, dx, _ in moves], [(t, y + dy) for t, _, dy in moves]
    xs = keep_in_view(smooth_series(want[0], smooth), want[0], max(0.05 * w, (w - (right - left) - 0.2 * face) / 2))
    ys = keep_in_view(smooth_series(want[1], smooth), want[1], 0.12 * h)
    keys = [CropKeyframe(t, min(max(a, 0.0), src[0] - w), min(max(b, 0.0), src[1] - h)) for (t, a), (_, b) in zip(xs, ys, strict=True)]
    if keys[0].t > start:
        keys.insert(0, CropKeyframe(start, keys[0].x, keys[0].y))
    if keys[-1].t < end:
        keys.append(CropKeyframe(end, keys[-1].x, keys[-1].y))
    return keys


def _segment(group: list[Person], box: tuple[float, float, float, float], start: float, end: float, src: tuple[int, int], *, alone: bool) -> CropSegment:
    x, y, w, h = box
    w, h = int(w) // 2 * 2, int(h) // 2 * 2
    keys = _follow(group, (x, y, w, h), start, end, src)
    _l, top, _r, bottom = _around(group)
    return CropSegment(start_s=start, end_s=end, width=w, height=h, keyframes=keys, strategy=Strategy.TRACK if alone else Strategy.WIDE,
                       subject_width=round(statistics.median(p.w for p in group), 1) if alone else 0.0,
                       subject_top=round(min(1.0, max(0.0, (top - y) / h)), 3), subject_bottom=round(min(1.0, max(0.0, (bottom - y) / h)), 3),
                       subject_cx=round(min(1.0, max(0.0, (statistics.fmean(p.cx for p in group) - x) / w)), 3))


def _tiles(placed: list, start: float, end: float, src: tuple[int, int], out: tuple[int, int]) -> CropSegment:
    """One shot in rows."""
    n, tiles = len(placed), []
    for k, (group, box) in enumerate(placed):
        y0, y1 = round(out[1] * k / n / 2) * 2, round(out[1] * (k + 1) / n / 2) * 2
        tiles.append(Tile(_segment(group, box, start, end, src, alone=False), 0, y0, out[0], y1 - y0))
    return CropSegment(start_s=start, end_s=end, width=src[0], height=src[1], keyframes=[CropKeyframe(start, 0.0, 0.0)], strategy=Strategy.WIDE, tiles=tiles)


# ------------------------------------------------------------------ who talks
def talking(video: Path, persons: list[Person], start: float, end: float, shift: float, src: tuple[int, int]) -> list[tuple[float, float, int | None]]:
    """``[(start, end, who)]`` in clip time (visual/speakers.py)."""
    from . import speakers
    from .contracts import SplitBox

    boxes = []
    for p in persons:
        side = min(3.0 * p.w * (1 + min(1.0, p.roams)), src[1])
        boxes.append(SplitBox(x=int(max(0, min(p.cx - side / 2, src[0] - side))), y=int(max(0, min(p.cy - side / 2, src[1] - side))), w=int(side), h=int(side)))
    keep = [(start + shift, end + shift)]
    moving, spoken = speakers.who_talks(video, boxes, keep, src)
    if sum(len(m) >= 0.4 * (end - start) * speakers.FPS for m in moving) < 2:
        return []
    return [(a - shift, b - shift, who) for a, b, who in spoken]


def _views(spoken: list[tuple[float, float, int | None]], start: float, end: float) -> list[tuple[float, float, int | None]]:
    """Everybody first, then the one who talks, then everybody again; None: everybody."""
    out: list[tuple[float, float, int | None]] = []
    t = start + TOGETHER_S
    if end - t < SHORTEST_S:
        return [(start, end, None)]
    out.append((start, t, None))
    while end - t > 0.05:
        who = next(((a, b, w) for a, b, w in spoken if a <= t + 0.2 < b), None)
        until = min(who[1], end) if who else end
        if who and who[2] is not None and until - t >= SHORTEST_S and out[-1][2] is None:
            stop = min(until, t + ALONE_S)
            stop = end if end - stop < SHORTEST_S else stop
            out.append((t, stop, who[2]))
        else:
            stop = min(end, max(t + SHORTEST_S, min(until, t + TOGETHER_S)))
            stop = end if end - stop < SHORTEST_S else stop
            if out[-1][2] is None:
                out[-1] = (out[-1][0], stop, None)
            else:
                out.append((t, stop, None))
        t = stop
    return out


def lit_area(video: Path, start: float, end: float, src: tuple[int, int]) -> tuple[int, int, int, int]:
    """(x, y, w, h) of the picture without the black around it: a video shown small on black had half its window black."""
    from ..media import ffmpeg_tools

    span = end - start
    looks = [f.max(axis=2) for _t, f in ffmpeg_tools.sample_frames(video, fps=max(0.5, min(3.0, 5 / span)), width=320, start_s=start, end_s=end)][:6]
    if not looks:
        return 0, 0, *src
    light = np.max(np.stack(looks), axis=0)
    rows, cols = np.flatnonzero(np.percentile(light, 97, axis=1) > 26), np.flatnonzero(np.percentile(light, 97, axis=0) > 26)
    if len(rows) < 20 or len(cols) < 20:
        return 0, 0, *src
    k = src[0] / 320
    x0, x1, y0, y1 = cols[0] * k, (cols[-1] + 1) * k, rows[0] * k, (rows[-1] + 1) * k
    if x1 - x0 > 0.94 * src[0] and y1 - y0 > 0.94 * src[1] or (x1 - x0) * (y1 - y0) < 0.12 * src[0] * src[1]:
        return 0, 0, *src
    edge = 0.006 * src[0]  # the soft border of the picture
    x0, y0 = (x0 + edge if x0 > 1 else 0.0), (y0 + edge if y0 > 1 else 0.0)
    x1, y1 = (x1 - edge if x1 < src[0] - 1 else src[0]), (y1 - edge if y1 < src[1] - 1 else src[1])
    return round(x0), round(y0), int(x1 - x0), int(y1 - y0)


def phone_video(video: Path, start: float, end: float, src: tuple[int, int]) -> tuple[int, int, int, int] | None:
    """0.10.0: (x, y, w, h) of an upright video shown inside a wide picture, on one colour or on its own blur: news and reaction videos
    show clips from phones like that. Its sides are flat or soft from top to bottom, and stay so through the shot."""
    import cv2

    from ..media import ffmpeg_tools

    span, width = end - start, 480
    looks = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY).astype(np.float32) for _t, f in
             ffmpeg_tools.sample_frames(video, fps=max(0.5, min(6.0, 6 / span)), width=width, start_s=start + 0.08 * span, end_s=end - 0.08 * span)][:6]
    if len(looks) < 2:
        return None
    tall = looks[0].shape[0]
    # how much fine detail each column and row has: a blur and a colour have none
    fine = np.mean([np.abs(cv2.Laplacian(g, cv2.CV_32F)) for g in looks], axis=0)
    column = np.percentile(fine, 80, axis=0)
    level = float(np.percentile(column, 90))
    if level < 3:
        return None
    busy = np.convolve(column > 0.22 * level, np.ones(5) / 5, "same") > 0.5
    at = np.flatnonzero(busy)
    if len(at) < 20:
        return None
    x0, x1 = int(at[0]), int(at[-1]) + 1
    if not 0.12 * width <= x1 - x0 <= 0.5 * width or x0 < 0.12 * width or width - x1 < 0.12 * width or busy[x0:x1].mean() < 0.75:
        return None
    # a hard line on both sides, over most of the height, in the same place in every look
    def line(x: int) -> tuple[float, int]:
        best = (0.0, x)
        for c in range(max(1, x - 5), min(width - 1, x + 6)):
            step = np.min([np.abs(g[:, c] - g[:, c - 1]) for g in looks], axis=0)
            best = max(best, (float((step > 6).mean()), c))
        return best

    (one, left), (two, right) = line(x0), line(x1)
    rows = np.flatnonzero(np.percentile(fine[:, left + 2:right - 2], 80, axis=1) > 0.15 * level)
    if one < 0.3 or two < 0.3 or len(rows) < 0.5 * tall:
        return None
    k, top, bottom = src[0] / width, int(rows[0]), int(rows[-1]) + 1
    w, h = right - left - 2, bottom - top
    if not 0.42 <= w / h <= 0.85 or h < 0.55 * tall:
        return None
    return round((left + 1) * k), round(top * k), int(w * k), int(h * k)


def _moved(persons: list[Person], dx: float, dy: float) -> list[Person]:
    return [Person([(t, x + dx, y + dy, w) for t, x, y, w in p.seen], p.sure) for p in persons]


def _shift(seg: CropSegment, dx: float, dy: float, src: tuple[int, int]) -> CropSegment:
    if seg.tiles:
        for t in seg.tiles:
            _shift(t.segment, dx, dy, src)
        seg.width, seg.height = src
        return seg
    seg.keyframes = [CropKeyframe(k.t, k.x + dx, k.y + dy) for k in seg.keyframes]
    return seg


# ------------------------------------------------------------------ the whole clip
def shot_plan(persons: list[Person], src: tuple[int, int], out: tuple[int, int]) -> tuple[str, object]:
    """("leave", None), ("one", window) for people who fit one window, or ("rows", …)."""
    if len(persons) < 2 or len(persons) > CROWD:
        return "leave", None
    whole = src[1] * out[0] / out[1]
    left, _t, right, _b = _around(persons)
    if right - left <= whole:
        box = window(persons, [], out[0] / out[1], src, out[0], roomy=4.6)
        if box is not None:
            return "one", box
    placed = rows(persons, src, out)
    return ("rows", placed) if placed else ("leave", None)


def arrange(video: Path, path: CropPath, *, clip_start: float, clip_end: float, out: tuple[int, int] = (1080, 1920), follow_talk: bool = True, stack: bool = True) -> str:
    """Frame each shot of ``path`` for the people in it (in place); a note on what was done. ``stack`` off: nothing is put
    in rows (the owner switched split screens off), only the one window is chosen better."""
    from . import stacks
    from .split import sample_faces

    whole = (path.source_width, path.source_height)
    if not whole[1] or whole[0] / whole[1] < 1.2 or not path.segments:
        return ""
    shots = path.shots or [(path.segments[0].start_s, path.segments[-1].end_s)]
    done = {"rows": 0, "one": 0, "talk": 0, "one person": 0, "beside": 0, "phone": 0}
    segments: list[CropSegment] = []
    looks = [(a, b, min(0.12, (b - a) / 8)) for a, b in shots if b - a >= 0.4]
    seen = sample_faces(video, [(clip_start + a + i, clip_start + b - i) for a, b, i in looks], fps=3.0, max_samples=260, check=True)
    path.faces = [(s["t"] - clip_start, f["cx"] * whole[0], math.sqrt(f["area"] * whole[0] * whole[1])) for s in seen for f in s["faces"]]
    parts = [part for a, b in shots for part in comings_and_goings([s for s in seen if a <= s["t"] - clip_start < b], whole, a, b, clip_start)]
    for a, b in parts:
        old = [s for s in path.segments if s.end_s > a + 0.02 and s.start_s < b - 0.02]
        samples = [s for s in seen if a <= s["t"] - clip_start < b]
        if not samples:
            segments += _cut(old, a, b)
            continue
        persons = people(samples, whole, clip_start)
        if len(persons) < 2 and (inside := phone_video(video, clip_start + a, clip_start + b, whole)):
            x, y, w, h = inside
            if not persons or x < persons[0].cx < x + w:
                cw, ch = min(w, h * out[0] / out[1]), min(h, w * out[1] / out[0])
                segments.append(CropSegment(start_s=a, end_s=b, width=int(cw) // 2 * 2, height=int(ch) // 2 * 2, strategy=Strategy.WIDE,
                                            keyframes=[CropKeyframe(a, x + (w - cw) / 2, y + (h - ch) * 0.3)]))
                done["phone"] += 1
                continue
        dx, dy, *src = lit_area(video, clip_start + a, clip_start + b, whole) if persons else (0, 0, *whole)
        src = (src[0], src[1])
        persons = _moved(persons, -dx, -dy) if dx or dy else persons
        kind, how = shot_plan(persons, src, out)
        kind = "leave" if kind == "rows" and not stack else kind
        first = len(segments)
        if kind == "leave":
            only = persons[0] if len(persons) == 1 else None
            if only and stack and b - a >= 3.0 and src == whole and only.roams < 1.2:
                shown = stacks.shown_beside(video, clip_start + a, clip_start + b, (only.cx, only.cy, only.w), src)
                if shown:
                    t = a
                    for s, e, box in [(s - clip_start, e - clip_start, box) for s, e, box in shown]:
                        s, e = (a if s - a < 0.5 else s), (b if b - e < 0.5 else e)
                        segments += _cut(old, t, s) if s > t else []
                        segments.append(stacks.above_speaker(box, (only.cx, only.cy, only.w), s, e, src, out))
                        done["beside"] += 1
                        t = e
                    segments += _cut(old, t, b) if b > t else []
                    continue
            if only and (src != whole or not any(s.strategy == Strategy.TRACK for s in old)) and only.w >= 0.035 * src[0]:
                box = window([only], [], out[0] / out[1], src, out[0], roomy=4.6)
                if box is not None:  # it was shown whole, or cut in the middle: somebody is there
                    segments.append(_shift(_segment([only], box, a, b, src, alone=True), dx, dy, whole))
                    done["one person"] += 1
                    continue
            segments += _cut(old, a, b)
            continue
        if kind == "one":
            segments.append(_shift(_segment(persons, how, a, b, src, alone=False), dx, dy, whole))
            done["one"] += 1
            continue
        done["rows"] += 1
        views: list[tuple[float, float, int | None]] = [(a, b, None)]
        if follow_talk and b - a >= TOGETHER_S + SHORTEST_S:
            try:
                views = _views(talking(video, persons, a, b, clip_start, src), a, b)
            except Exception as exc:  # noqa: BLE001 - everybody simply stays on screen
                log.warning("Finding who talks failed: %s", exc)
        for s, e, who in views:
            box = window([persons[who]], [p for p in persons if p is not persons[who]], out[0] / out[1], src, out[0], roomy=4.6) if who is not None else None
            if box is None or _cuts_somebody(box, [p for p in persons if p is not persons[who]]):
                if segments and segments[-1].tiles and abs(segments[-1].end_s - s) < 0.01 and segments[-1].start_s >= a - 0.01:
                    segments[-1].end_s = e
                    for t in segments[-1].tiles:
                        t.segment.end_s = e
                else:
                    segments.append(_tiles(how, s, e, src, out))
            else:
                segments.append(_segment([persons[who]], box, s, e, src, alone=True))
                done["talk"] += 1
        for seg in segments[first:] if dx or dy or src != whole else []:
            _shift(seg, dx, dy, whole)
    if not any(done.values()):
        return ""
    path.segments = _joined(segments, path)
    words = [f"{done['rows']} shot(s) of several people in rows" if done["rows"] else "", f"{done['talk']} view(s) on who talks" if done["talk"] else "",
             f"{done['phone']} upright video(s) inside the picture shown full" if done["phone"] else "",
             f"{done['beside']} picture(s) beside the speaker shown above them" if done["beside"] else "",
             f"{done['one']} shot(s) with everybody in one window" if done["one"] else "", f"{done['one person']} shot(s) moved onto the person" if done["one person"] else ""]
    return "framed for the people in each shot: " + ", ".join(w for w in words if w)


def _cuts_somebody(box: tuple[float, float, float, float], others: list[Person]) -> bool:
    x, y, w, h = box
    return any(0.04 < max(0.0, min(p.cx + 0.5 * p.w, x + w) - max(p.cx - 0.5 * p.w, x)) / p.w < 0.96 and y < p.cy < y + h for p in others)


def _cut(old: list[CropSegment], a: float, b: float) -> list[CropSegment]:
    """The part of the old framing that lies in this shot."""
    import dataclasses

    return [dataclasses.replace(s, start_s=max(a, s.start_s), end_s=min(b, s.end_s)) for s in old if min(b, s.end_s) - max(a, s.start_s) > 0.01]


def _joined(segments: list[CropSegment], path: CropPath) -> list[CropSegment]:
    """No gap and no overlap between two segments, from the first moment to the last."""
    first, last = path.segments[0].start_s, path.segments[-1].end_s
    segments = sorted(segments, key=lambda s: s.start_s)
    segments[0].start_s, segments[-1].end_s = first, last
    for one, two in itertools.pairwise(segments):
        one.end_s = two.start_s
    return [s for s in segments if s.duration_s > 0.01]
