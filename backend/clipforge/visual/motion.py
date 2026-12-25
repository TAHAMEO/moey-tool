"""Motion effects and the pacing engine.

**Decisions** (:func:`plan`) come from the clip's editorial structure and measured signals, and
every effect says why it is there:

* *hook* — a slow push-in over the opening line holds attention (ease in-out);
* *payoff* — a punch-in lands the payoff/conclusion line (quick ease-out, then hold);
* *comedy* — a punch-in on the reaction after a punchline;
* *emphasis* — one punch-in on the loudest, most emotional development line;
* *pacing* — where nothing changes on screen for longer than the content allows (2.5 s for
  energetic speech, 3.5 s normally, 5 s for slow or emotional passages), a tighter framing cuts
  in at a word boundary and holds to the end of that phrase. Cuts, scene changes, re-hook zooms
  and the alternating punch-ins on jump cuts already count as changes.

Restraint is enforced: one intensity setting caps the zoom (subtle 4-8 %, normal 6-12 %, strong
8-16 %), effects never overlap or come closer than 0.5 s, they cover at most half of the clip,
and an effect that does not end on a cut eases back instead of snapping.

**Rendering** (:func:`perspective_filter`): the analytic zoom curve drives FFmpeg's ``perspective``
filter, which maps the zoom window (centred on the focus point) onto the frame with sub-pixel
precision — smooth by construction. (The earlier ``scale`` + ``crop`` version rounded every frame
to whole pixels, and because ``crop`` reads the frame size only once it zoomed towards the
top-left corner instead of the focus point: the picture slid sideways during a zoom.)
:func:`eased_zoom_supported` checks once that the installed FFmpeg evaluates ``perspective`` per
frame; if not, effects are skipped and say so.
"""

from __future__ import annotations

import functools
import itertools
import logging
import shutil
import subprocess
from dataclasses import dataclass

import numpy as np

from ..media import textutils as tu
from .contracts import MotionEffect

log = logging.getLogger(__name__)

INTENSITY = {  # (push-in scale, punch-in scale, pacing punch scale)
    "subtle": (1.04, 1.08, 1.06),
    "normal": (1.06, 1.12, 1.10),
    "strong": (1.08, 1.16, 1.13),
}
#: These rise slowly (ease in and out); the others land fast and settle.
SLOW_KINDS = ("push_in", "eye_push")
MAX_SHARE = 0.5
MIN_GAP_S = 0.5
MAX_EFFECTS = 10


@dataclass
class RoleSpan:
    role: str
    start: float
    end: float
    text: str = ""


@dataclass
class MotionInputs:
    duration: float
    words: list[dict]                                  # output-timeline words
    cuts: list[float]                                  # output-timeline cut points
    roles: list[RoleSpan]                              # editorial roles on the output timeline (may be empty)
    existing_changes: list[float]                      # re-hook zooms, scene cuts, alternating punch-ins …
    blocked: list[tuple[float, float]]                 # windows owned by other effects (re-hook zoom, B-roll)
    focus_y: callable = None                           # f(out_start, out_end) -> 0-1 vertical focus
    energy: callable = None                            # f(out_start, out_end) -> loudness z-score


# ------------------------------------------------------------------ helpers
def _on_cut(t: float, cuts: list[float], tol: float = 0.06) -> bool:
    return any(abs(t - c) <= tol for c in cuts)


def _release(end: float, cuts: list[float], duration: float, span: float) -> float:
    """Ease back unless the effect ends on a cut (or at the end of the clip)."""
    if _on_cut(end, cuts) or end >= duration - 0.05:
        return 0.0
    return round(min(0.35, span / 3), 3)


def _sentences(words: list[dict]) -> list[tu.Sentence]:
    return tu.sentences(words) if words else []


def _free(start: float, end: float, taken: list[tuple[float, float]]) -> bool:
    return all(end + MIN_GAP_S <= a or start >= b + MIN_GAP_S for a, b in taken)


def pace_interval(words: list[dict], t: float, *, role: str | None = None, emotional: bool = False) -> float:
    """How long a shot may hold at output time ``t``: faster for energetic speech, longer for
    slow or emotional passages and for payoffs."""
    near = [w for w in words if t - 3.0 <= w["start"] <= t + 3.0]
    span = (max(w["end"] for w in near) - min(w["start"] for w in near)) if len(near) > 1 else 0.0
    wps = len(near) / span if span > 0.5 else 0.0
    if emotional or role in ("payoff", "punchline", "reaction"):
        return 5.0
    if wps >= 3.3:
        return 2.5
    if 0 < wps <= 2.0:
        return 5.0
    return 3.5


def _emotional(text: str) -> bool:
    return max([tu.EMOTION.get(tok, 0.0) for tok in tu.tokens(text)] or [0.0]) >= 0.7


# ------------------------------------------------------------------ planning
def plan(inputs: MotionInputs, *, intensity: str = "subtle", pacing: bool = True,
         role_effects: bool = True, drift: bool = False) -> tuple[list[MotionEffect], dict]:
    """Effects in time order and a pacing report."""
    push, punch, pace_scale = INTENSITY.get(intensity, INTENSITY["subtle"])
    dur = inputs.duration
    cuts = sorted({round(c, 3) for c in inputs.cuts if 0 < c < dur})
    taken: list[tuple[float, float]] = list(inputs.blocked)
    effects: list[MotionEffect] = []
    sents = _sentences(inputs.words)

    def focus(a: float, b: float) -> float:
        return float(np.clip(inputs.focus_y(a, b), 0.25, 0.6)) if inputs.focus_y else 0.42

    def add(kind: str, start: float, end: float, scale: float, attack: float, reason: str) -> bool:
        start, end = round(max(0.0, start), 3), round(min(dur, end), 3)
        if end - start < 0.6 or not _free(start, end, taken) or len(effects) >= MAX_EFFECTS:
            return False
        if sum(e.duration for e in effects) + (end - start) > MAX_SHARE * dur:
            return False
        # A pacing punch is a cut to a tighter framing and back: both ends are visual changes.
        release = 0.0 if kind == "pace_punch" else _release(end, cuts, dur, end - start)
        attack = min(attack, max(0.0, end - start - release))
        effects.append(MotionEffect(kind=kind, start=start, end=end, scale=scale, attack_s=round(attack, 3),
                                    release_s=release, focus_y=round(focus(start, end), 3), reason=reason[:200]))
        taken.append((start, end))
        return True

    roles = {r.role: r for r in inputs.roles}
    if role_effects:
        # Hook: slow push-in over the opening line (at most 3.5 s).
        hook = roles.get("hook") or (RoleSpan("hook", 0.0, sents[0].end, sents[0].text) if sents else None)
        if hook and hook.end - hook.start >= 1.2:
            end = min(hook.end, hook.start + 3.0)
            add("push_in", hook.start, end, push, end - hook.start,
                f"hook: slow push-in holds attention on “{_short(hook.text)}”")
        # Payoff: punch-in on the payoff/conclusion line.
        payoff = roles.get("payoff")
        if payoff is None and sents:
            late = [s for s in sents if s.start >= dur * 0.55 and tu.CONCLUSION_MARKERS.search(s.text)]
            payoff = RoleSpan("payoff", late[-1].start, late[-1].end, late[-1].text) if late else None
        if payoff:
            add("punch_in", payoff.start, min(payoff.end, payoff.start + 3.5), punch, 0.18,
                f"payoff: punch-in lands “{_short(payoff.text)}”")
        # Comedy: the reaction after the punchline.
        reaction = roles.get("reaction") or (
            RoleSpan("reaction", roles["punchline"].end - 1.2, roles["punchline"].end + 1.3) if "punchline" in roles else None)
        if reaction:
            add("punch_in", reaction.start, min(reaction.end, reaction.start + 2.5), punch, 0.15,
                "comedy: punch-in on the reaction after the punchline")
        # Emphasis: the most energetic development line (one per clip).
        if inputs.energy and sents:
            scored = [(inputs.energy(s.start, s.end), s) for s in sents
                      if s.start > 3.0 and s.end < dur - 1.0 and s.end - s.start >= 1.0]
            loud = [(z, s) for z, s in scored if z >= 1.5 or (_emotional(s.text) and z >= 0.8)]
            if loud:
                _z, s = max(loud, key=lambda zs: zs[0])
                add("punch_in", s.start, min(s.end, s.start + 3.0), punch, 0.18,
                    f"emphasis: louder, emotional line “{_short(s.text)}”")

    report: dict = {}
    if pacing:
        report = _pace(inputs, effects, add, pace_scale, cuts)
    if drift:
        report["drifts"] = _drift(inputs, effects, taken, cuts, push, focus)
    effects.sort(key=lambda e: e.start)
    return effects, report


def _drift(inputs: MotionInputs, effects: list[MotionEffect], taken: list[tuple[float, float]], cuts: list[float],
           push: float, focus) -> int:
    """0.7.40 ("podcast" camera): the camera is never quite still. Every stretch of a shot left without
    an effect (3 s or more) drifts slowly in on the speaker, about half the hook's push, eased; it
    resets on the next cut, like a podcast camera operator easing in during an answer."""
    # 0.8.3: the video's own cuts count too, and a long answer changes between wide and close
    dur = inputs.duration
    cuts = sorted({*cuts, *(round(c, 3) for c in inputs.existing_changes if 0 < c < dur)})
    points = sorted({0.0, dur, *cuts, *(t for a, b in taken for t in (a, b))})
    added = 0
    scale = round(1 + (push - 1) * 0.7, 4)
    for start, stop in itertools.pairwise(points):
        # a drift may run right up to the cut that ends the one before (the cut is the change)
        if stop - start < 3.07 or any(x < stop - 0.02 and start + 0.05 < y for x, y in taken):
            continue
        edges = [start, *_framings(inputs.words, start, stop), stop]
        for n, (a, b) in enumerate(itertools.pairwise(edges)):
            close = n % 2 == 1
            a, b = a + (0.05 if n == 0 else 0.0), b - (0.02 if n == len(edges) - 2 else 0.0)
            release = 0.0 if close or n < len(edges) - 2 else _release(b, cuts, dur, b - a)
            effects.append(MotionEffect(
                kind="pace_punch" if close else "push_in", start=round(a, 3), end=round(b, 3), scale=CLOSER if close else scale,
                attack_s=0.0 if close else round(max(0.0, b - a - release), 3), release_s=release, focus_y=round(focus(a, b), 3),
                reason=(f"camera: a closer framing for this sentence ({b - a:.1f}s), the shot runs {stop - start:.0f}s" if close
                        else f"camera: slow drift in on the speaker over {b - a:.1f}s")))
            added += 1
        taken.append((start + 0.05, stop - 0.02))
    return added


#: How much closer the second framing of a long shot is: less than this reads as a mistake, not as a cut.
CLOSER = 1.12


def _framings(words: list[dict], start: float, stop: float, *, hold: float = 7.0, least: float = 3.5) -> list[float]:
    """Where a long shot of somebody talking changes its framing: at the end of a sentence (or the longest
    breath) about every ``hold`` seconds. None where nobody talks: there the picture is the subject."""
    said = [w for w in words if start <= w["start"] and w["end"] <= stop]
    if stop - start < hold + least or len(said) < 0.8 * (stop - start):
        return []
    out: list[float] = []
    at = start
    while stop - at >= hold + least:
        best = None
        for w, nxt in itertools.pairwise(said):
            if not at + least <= nxt["start"] <= min(at + hold + least, stop - least):
                continue
            ends = w["text"].rstrip().endswith((".", "!", "?", "।", "؟", "۔"))
            worth = (2.0 if ends else 0.0) + min(1.0, 2 * (nxt["start"] - w["end"])) - abs(nxt["start"] - at - hold) / hold
            if best is None or worth > best[0]:
                best = (worth, nxt["start"] - min(0.04, max(0.0, nxt["start"] - w["end"])))
        if best is None:
            break
        at = round(best[1], 3)
        out.append(at)
    return out


def _changes(inputs: MotionInputs, effects: list[MotionEffect], cuts: list[float]) -> list[float]:
    points = {0.0, inputs.duration, *cuts, *inputs.existing_changes}
    for e in effects:
        points.add(e.start)
        if e.release_s == 0:
            points.add(e.end)
    for a, b in inputs.blocked:
        points.update((a, b))
    return sorted(p for p in points if 0 <= p <= inputs.duration)


def longest_static(inputs: MotionInputs, effects: list[MotionEffect], cuts: list[float]) -> float:
    pts = _changes(inputs, effects, cuts)
    return round(max((b - a for a, b in itertools.pairwise(pts)), default=0.0), 2)


def _pace(inputs: MotionInputs, effects: list[MotionEffect], add, scale: float, cuts: list[float]) -> dict:
    before = longest_static(inputs, effects, cuts)
    added = 0
    roles = inputs.roles
    for _ in range(40):  # bounded: each pass fills the first gap that is too long
        pts = _changes(inputs, effects, cuts)
        filled = False
        for a, b in itertools.pairwise(pts):
            role = next((r.role for r in roles if r.start <= a < r.end), None)
            text = " ".join(w["text"] for w in inputs.words if a <= w["start"] < b)
            limit = pace_interval(inputs.words, a + (b - a) / 2, role=role, emotional=_emotional(text))
            if b - a <= limit + 0.25:
                continue
            # Cut in at the first word that starts after the shot has held for `limit`; hold to the
            # end of that phrase (a pause) — never mid-word, never longer than the next limit.
            for w0 in (w for w in inputs.words if a + limit - 0.6 <= w["start"] <= b - 1.0):
                phrase_end = next((w["end"] for w in inputs.words if w["start"] >= w0["start"]
                                   and (w["text"].rstrip().endswith((".", "!", "?", ",", "۔", "؟", "।"))
                                        or w["end"] >= b - 0.3)), b)
                end = min(phrase_end + 0.1, w0["start"] + limit, b - 0.3)
                if add("pace_punch", w0["start"] - 0.02, end, scale, 0.0,
                       f"pacing: the shot held {b - a:.1f}s (limit {limit:.1f}s here); tighter framing cuts in"):
                    added += 1
                    filled = True
                    break
            if filled:
                break
        if not filled:
            break
    after = longest_static(inputs, effects, cuts)
    return {"longest_static_before_s": before, "longest_static_after_s": after, "pacing_effects": added}


def _short(text: str, limit: int = 48) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


# ------------------------------------------------------------------ rendering expressions
def _ease(p: str) -> str:
    """smoothstep(p) for p already clipped to 0-1."""
    return f"(({p})*({p})*(3-2*({p})))"


def zoom_value(e: MotionEffect, t: str = "t") -> str:
    """The zoom factor at time ``t`` (an FFmpeg expression for the time) as an FFmpeg expression
    (1.0 outside the envelope)."""
    a, b = e.start, e.end
    if e.attack_s > 0:
        p_in = f"clip(({t}-{a:.3f})/{e.attack_s:.3f},0,1)"
        rise = _ease(p_in) if e.kind in SLOW_KINDS else f"(1-(1-{p_in})*(1-{p_in}))"
    else:
        rise = "1"
    if e.release_s > 0:
        fall = _ease(f"clip(({b:.3f}-({t}))/{e.release_s:.3f},0,1)")
    else:
        fall = "1"
    return f"(1+{e.scale - 1:.4f}*{rise}*{fall})"


def perspective_filter(e: MotionEffect, *, fps: float, offset_s: float = 0.0, interpolation: str = "cubic") -> str:
    """The zoom as a ``perspective`` filter: per frame, the window of the frame that fills the
    output (1/zoom of it, placed at the focus point) is mapped onto the whole frame. The filter
    counts frames (``in``) from ``offset_s`` on the output timeline at ``fps``."""
    z = zoom_value(e, t=f"({offset_s:.4f}+in/{float(fps):.4f})")
    left, top = f"(W-W/{z})*{e.focus_x:.3f}", f"(H-H/{z})*{e.focus_y:.3f}"
    right, bottom = f"({left}+W/{z})", f"({top}+H/{z})"
    corners = {"x0": left, "y0": top, "x1": right, "y1": top, "x2": left, "y2": bottom, "x3": right, "y3": bottom}
    return "perspective=" + ":".join(f"{k}='{v}'" for k, v in corners.items()) + f":interpolation={interpolation}:eval=frame"


def combined_perspective(effects: list[MotionEffect], *, fps: float, interpolation: str = "cubic") -> str | None:
    """0.7.40: every zoom of a clip in ONE ``perspective`` filter: the zoom and its focus point are
    piecewise expressions of the time (effects never overlap), and the filter runs only while one
    is on (``enable``). The earlier version laid a zoomed copy over the edit for each effect
    (split + trim + overlay): with many effects (the podcast camera drifts through every shot) the
    overlays held frames back and one 100 s clip took 13 GB of memory."""
    if not effects:
        return None
    t = f"(in/{float(fps):.4f})"
    zoom = "+".join(f"{e.scale - 1:.4f}*{_rise_fall(e, t)}*between({t},{e.start:.3f},{e.end:.3f})" for e in effects)
    z = f"(1+{zoom})"
    on = "+".join(f"between({t},{e.start:.3f},{e.end:.3f})" for e in effects)

    def focus(attr: str) -> str:
        return "(" + "+".join(f"{_focus_at(e, attr, t)}*between({t},{e.start:.3f},{e.end:.3f})" for e in effects) + \
            f"+0.5*(1-min(1,{on})))"

    left, top = f"(W-W/{z})*{focus('focus_x')}", f"(H-H/{z})*{focus('focus_y')}"
    right, bottom = f"({left}+W/{z})", f"({top}+H/{z})"
    corners = {"x0": left, "y0": top, "x1": right, "y1": top, "x2": left, "y2": bottom, "x3": right, "y3": bottom}
    enable = "+".join(f"between(t,{e.start:.3f},{e.end:.3f})" for e in effects)
    return ("perspective=" + ":".join(f"{k}='{v}'" for k, v in corners.items())
            + f":interpolation={interpolation}:eval=frame:enable='{enable}'")


def _focus_at(e: MotionEffect, attr: str, t: str) -> str:
    """The focus point of one effect on one axis: a constant, or (0.8.2) an expression that keeps the
    tracked eyes where they were when the zoom began, plus the shake as it lands."""
    axis = 1 if attr == "focus_x" else 2
    base = f"{getattr(e, attr):.3f}"
    if len(e.track) >= 2:
        eye = _along([(p[0], p[axis]) for p in e.track], t)
        first = e.track[0][axis]
        z = f"(1+{e.scale - 1:.4f}*{_rise_fall(e, t)})"
        # window left edge = eye - first / zoom, as a share of the room (1 - 1 / zoom) it can move in
        base = f"clip(({eye}-{first:.4f}/{z})/max(0.02,1-1/{z}),0,1)"
    if e.shake > 0:
        speed = 71 if axis == 1 else 97
        base = (f"clip({base}+{e.shake:.4f}*sin({speed}*({t}-{e.start:.3f}))*exp(-7*max(0,{t}-{e.start:.3f}))"
                f"*{e.scale:.3f}/{max(0.05, e.scale - 1):.3f},0,1)")
    return base


def _along(points: list[tuple[float, float]], t: str) -> str:
    """Straight lines through (time, value) points as one FFmpeg expression (held at both ends)."""
    out = f"{points[0][1]:.4f}"
    for (t0, v0), (t1, v1) in itertools.pairwise(points):
        if t1 - t0 > 1e-3 and abs(v1 - v0) >= 0.0005:
            out += f"{v1 - v0:+.4f}*clip(({t}-{t0:.3f})/{t1 - t0:.3f},0,1)"
    return f"({out})"


def _rise_fall(e: MotionEffect, t: str) -> str:
    a, b = e.start, e.end
    if e.attack_s > 0:
        p_in = f"clip(({t}-{a:.3f})/{e.attack_s:.3f},0,1)"
        rise = _ease(p_in) if e.kind in SLOW_KINDS else f"(1-(1-{p_in})*(1-{p_in}))"
    else:
        rise = "1"
    fall = _ease(f"clip(({b:.3f}-{t})/{e.release_s:.3f},0,1)") if e.release_s > 0 else "1"
    return f"({rise}*{fall})"


def sample_zoom(e: MotionEffect, t: float) -> float:
    """Python mirror of :func:`zoom_value` (tests and the UI preview)."""
    def ease(p: float) -> float:
        return p * p * (3 - 2 * p)
    if e.attack_s > 0:
        p = min(1.0, max(0.0, (t - e.start) / e.attack_s))
        rise = ease(p) if e.kind in SLOW_KINDS else 1 - (1 - p) ** 2
    else:
        rise = 1.0
    fall = ease(min(1.0, max(0.0, (e.end - t) / e.release_s))) if e.release_s > 0 else 1.0
    return 1 + (e.scale - 1) * rise * fall


@functools.lru_cache(maxsize=1)
def eased_zoom_supported() -> bool:
    """Does the installed FFmpeg evaluate ``perspective`` expressions per frame?"""
    if not shutil.which("ffmpeg"):
        return False
    effect = MotionEffect(kind="push_in", start=0.0, end=0.5, scale=1.1, attack_s=0.5, reason="capability probe")
    graph = f"[0:v]{perspective_filter(effect, fps=10)}[v]"
    try:
        proc = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                               "testsrc2=s=64x64:r=10:d=0.5", "-filter_complex", graph, "-map", "[v]",
                               "-f", "null", "-"], capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if proc.returncode != 0:
        log.warning("This FFmpeg cannot animate zooms per frame; motion effects are skipped: %s", proc.stderr[-300:])
    return proc.returncode == 0
