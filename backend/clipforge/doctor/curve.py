"""Where people left: reading an audience-retention curve.

A curve is ``[(second, share)]``: of 100 people who were there at the start, how many are there at that second.
The share can go up again: people who jumped back to hear something once more.
"""

from __future__ import annotations

import itertools
import statistics
from dataclasses import asdict, dataclass

#: Half of the people leaving in the first moment is normal in a feed: what matters is who stays after it.
OPENING_S = 3.0
#: Still there at 3 seconds: below this the opening itself is the problem.
OPENING_OK = 0.70


@dataclass
class Leak:
    start: float
    end: float
    #: the second it went down the fastest
    at: float
    #: of the people there when it began, the share that was gone when it ended
    lost: float

    def to_dict(self) -> dict:
        return {k: round(v, 3) for k, v in asdict(self).items()}


def clean(points: list, duration: float) -> list[tuple[float, float]]:
    """YouTube's 100 points (share of the video, watch ratio, …) as seconds and shares of those who began.
    A ratio above 1 at the start means the clip was looped; the start is what everything is measured against."""
    pts = sorted((float(p[0]), max(0.0, float(p[1]))) for p in points or [] if p and p[0] is not None and p[1] is not None)
    if len(pts) < 5 or duration <= 0:
        return []
    head = max(v for x, v in pts[: max(1, len(pts) // 30)])
    if head <= 0:
        return []
    out = [(x * duration, v / head) for x, v in pts]
    if out[0][0] > 0.01:
        out.insert(0, (0.0, 1.0))
    # one odd point is not people leaving: the middle one of three
    mid = [out[0][1], *(sorted((out[i - 1][1], out[i][1], out[i + 1][1]))[1] for i in range(1, len(out) - 1)), out[-1][1]]
    return [(round(t, 3), round(v, 4)) for (t, _), v in zip(out, mid, strict=True)]


def at(curve: list[tuple[float, float]], t: float) -> float:
    """The share at a second (in between two points: in between their shares)."""
    if not curve:
        return 0.0
    if t <= curve[0][0]:
        return curve[0][1]
    for (a, x), (b, y) in itertools.pairwise(curve):
        if t <= b:
            return y if b <= a else x + (y - x) * (t - a) / (b - a)
    return curve[-1][1]


def lost_between(curve: list[tuple[float, float]], a: float, b: float) -> float:
    """Of the people there at ``a``, the share gone at ``b`` (below 0: some came back)."""
    before = at(curve, a)
    return (before - at(curve, b)) / before if before > 0 else 0.0


def usual_loss(curve: list[tuple[float, float]], window: float) -> float:
    """What this clip loses in any ordinary stretch of ``window`` seconds."""
    if not curve:
        return 0.0
    end, step, t, seen = curve[-1][0], max(0.2, window / 6), 0.0, []
    while t + window <= end:
        seen.append(lost_between(curve, t, t + window))
        t += step
    return max(0.0, statistics.median(seen)) if seen else 0.0


def leaks(curve: list[tuple[float, float]], *, most: int = 3) -> list[Leak]:
    """The stretches where clearly more people left than usual for this clip, the worst first. The last moments
    don't count: at the end of a clip everybody goes."""
    if not curve:
        return []
    end = curve[-1][0]
    window = min(3.0, max(1.2, end * 0.08))
    last = end - max(1.0, end * 0.07)
    normal = usual_loss(curve, window)
    stretches = []
    t = 0.0
    while t + window <= last:
        lost = lost_between(curve, t, t + window)
        if lost >= (max(0.22, 1.5 * normal) if t < 1.0 else max(0.08, 1.8 * normal)):
            stretches.append((lost, t))
        t += 0.2
    joined: list[Leak] = []
    for lost, t in sorted(stretches, key=lambda x: -x[0]):  # the worst stretch, then the next one that isn't part of it
        if t > 2.5 and lost_between(curve, t - 2.5, t + window) <= 1.5 * normal * (2.5 + window) / window:
            continue  # people had jumped back to something and now go on: nobody was lost
        if any(t < x.end - 0.05 and t + window > x.start + 0.05 for x in joined):
            continue
        a, b = _tight(curve, *_whole(curve, t, t + window, last, 1.6 * normal / window))
        steps = [(lost_between(curve, x, x + 0.6), x + 0.3) for x in _steps(a, max(a, b - 0.6), 0.1)]
        joined.append(Leak(a, b, max(steps)[1], lost_between(curve, a, b)))
    gone = {id(x): at(curve, x.start) - at(curve, x.end) for x in joined}
    return sorted(joined, key=lambda x: -gone[id(x)])[:most]


def _steps(a: float, b: float, by: float) -> list[float]:
    out, t = [a], a + by
    while t <= b:
        out.append(t)
        t += by
    return out


def _whole(curve: list[tuple[float, float]], a: float, b: float, last: float, rate: float) -> tuple[float, float]:
    """The stretch, longer on both sides for as long as people keep leaving faster than usual."""
    fast = max(0.02, rate)
    while a >= 0.4 and lost_between(curve, a - 0.4, a) / 0.4 > fast:
        a -= 0.2
    while b + 0.4 <= last and lost_between(curve, b, b + 0.4) / 0.4 > fast:
        b += 0.2
    return a, b


def _tight(curve: list[tuple[float, float]], a: float, b: float) -> tuple[float, float]:
    """Without the flat bits at both ends."""
    whole = at(curve, a) - at(curve, b)
    if whole <= 0:
        return a, b
    while b - a > 0.8 and at(curve, a) - at(curve, a + 0.2) < 0.04 * whole:
        a += 0.2
    while b - a > 0.8 and at(curve, b - 0.2) - at(curve, b) < 0.04 * whole:
        b -= 0.2
    return round(a, 2), round(b, 2)


def from_seconds(seconds: list[float], duration: float) -> list[Leak]:
    """The seconds the owner read off YouTube Studio themselves."""
    return [Leak(max(0.0, s - 0.8), min(duration, s + 0.8), s, 0.0) for s in sorted(set(seconds)) if 0 <= s < duration][:3]


def thin(curve: list[tuple[float, float]], points: int = 60) -> list[list[float]]:
    """Few enough points to draw."""
    if len(curve) <= points:
        return [list(p) for p in curve]
    end = curve[-1][0]
    return [[round(end * i / (points - 1), 2), round(at(curve, end * i / (points - 1)), 4)] for i in range(points)]
