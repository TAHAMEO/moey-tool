"""Moments (0.8.2): the camera goes to the eyes, a word gets its own zoom, and a surprise looks surprising.

* **Eye focus** (``eye_push``): on a line spoken straight to the viewer the frame moves slowly to the
  eyes and then follows them, so they hold their place on screen while the head moves.
* **Word zoom** (``word_in`` / ``word_out``): the frame jumps in on one strong word, or starts close
  and eases out of it, turn by turn.
* **Reactions**: a shocked or surprised moment gets one of six looks (``LOOKS``): a snap zoom on the eyes
  with a shake, a black-and-white slow burn, comic speed lines, a colour glitch, a black screen with only
  the word, or a red alert.

The eyes are found with MediaPipe's face landmarks in the source picture, only around the moments that
need them, and mapped through the crop onto the finished frame. No face: the zoom goes to where faces
usually are; the eye moves are left out.
"""

from __future__ import annotations

import bisect
import logging
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

#: How long each lasts, how many per clip and how far apart.
EYE_S, EYE_MOST, EYE_SPACING = 2.4, 2, 9.0
WORD_S, WORD_MOST, WORD_SPACING = 0.95, 5, 3.6
REACT_S, REACT_MOST, REACT_SPACING = 1.35, 3, 6.0

#: Looks of a reaction and what each does (Settings shows these).
LOOKS = {
    "shock": "Snap zoom on the eyes with a shake and a deep boom",
    "dramatic": "Black and white, cinema bars, a slow push to the eyes",
    "manga": "Comic speed lines rush in around the face",
    "glitch": "The colours split and jump, like a broken signal",
    "blackout": "The screen goes black, only the word is left",
    "alarm": "Red alarm light and a pulsing edge",
}
REACT_SOUND = {"shock": "boom", "dramatic": "suspense", "manga": "snap", "glitch": "glitch", "blackout": "boom", "alarm": "error"}

_SHOCK = re.compile(
    r"^(what|wow|whoa|omg|insane|crazy|shocking|shocked|unbelievable|impossible|suddenly|exploded?|boom|dead|died|"
    r"disappeared|vanished|secret|illegal|terrifying|scary|horrifying|literally|ridiculous|incredible|surprised?|"
    r"kya|arre|arey|achanak|hairan|pagal|sachi|क्या|अरे|अचानक|हैरान|पागल|सच|مفاجأة|کیا|ارے|اچانک|حیران)$", re.IGNORECASE)
_SHOCK_PAIR = re.compile(r"\b(no way|oh my|wait what|you won'?t believe|plot twist|guess what|out of nowhere|for real|"
                         r"what the|are you serious|turned out|it was gone)\b", re.IGNORECASE)
_SERIOUS = re.compile(r"\b(died|dead|death|lost|cried|alone|war|prison|cancer|afraid|fear|pain|sorry|goodbye|killed|sad)\b", re.IGNORECASE)
_FUNNY = re.compile(r"\b(funny|laugh\w*|joke|stupid|silly|weird|ridiculous|hilarious|crazy|lol|dude|bro)\b", re.IGNORECASE)
_TECH = re.compile(r"\b(ai|computer|software|code|hack\w*|robot|internet|phone|app|data|algorithm|tech\w*)\b", re.IGNORECASE)
_DANGER = re.compile(r"\b(danger\w*|warning|illegal|police|emergency|never do|stop doing|scam|fraud|careful|risk\w*)\b", re.IGNORECASE)
_DIRECT = re.compile(r"\b(listen|look at me|trust me|believe me|let me tell you|i promise|honestly|the truth is|remember this|"
                     r"i want you|you have to|you need to|i was|i felt|i realized|imagine|suno|suniye|dekho|सुनो|सुनिए|देखो|सोचो|سنو|دیکھو)\b", re.IGNORECASE)


@dataclass
class Eyes:
    """The eyes on the finished frame at one time (shares of the frame; ``dist``: of its width)."""
    t: float
    x: float
    y: float
    dist: float
    tilt: float = 0.0  # degrees


@dataclass
class Reaction:
    at: float
    end: float
    look: str
    word: str
    eyes: list[Eyes] = field(default_factory=list)


# ------------------------------------------------------------------ where things are on the finished frame
class OutMap:
    """Output time -> the source picture at that time and where a point of it lands on the finished frame."""

    def __init__(self, plan, path):
        from . import render

        self.plan, self.path = plan, path
        self.pieces = render._pieces(plan, path)
        self.punched = render.punch_flags(plan, self.pieces)
        self.zoom = render.JUMP_PUNCH_IN
        frames = render.piece_frames(self.pieces, plan.fps)
        self.starts, t = [], 0.0
        for n in frames:
            self.starts.append(t)
            t += n / plan.fps
        self.total = t
        self.fit_place = render._fit_place
        self.out_w, self.out_h = render.RATIOS[plan.aspect]

    def piece(self, t: float) -> int:
        return max(0, bisect.bisect_right(self.starts, t + 1e-6) - 1)

    def cuts(self) -> list[float]:
        """Where the picture really changes: another shot, or a jump over more than a pause. (A removed
        pause keeps the same shot: a move may run over it, the eyes are found again on both sides.)"""
        return [self.starts[n] for n in range(1, len(self.pieces))
                if self.pieces[n][2] is not self.pieces[n - 1][2] or not -0.05 <= self.pieces[n][0] - self.pieces[n - 1][1] <= 1.2]

    def source_time(self, t: float) -> float:
        n = self.piece(t)
        return self.plan.clip_start + self.pieces[n][0] + (t - self.starts[n])

    def window(self, t: float) -> tuple[float, float, float, float, bool, bool]:
        """(x, y, width, height) of the crop in source pixels at output time ``t``, fitted?, punched in?"""
        n = self.piece(t)
        pa, _pb, seg = self.pieces[n]
        rel = pa + (t - self.starts[n])
        keys = seg.keyframes
        if keys:
            ts = [k.t for k in keys]
            x, y = float(np.interp(rel, ts, [k.x for k in keys])), float(np.interp(rel, ts, [k.y for k in keys]))
        else:
            x = y = 0.0
        return x, y, float(seg.width), float(seg.height), bool(seg.fit), self.punched[n]

    def to_out(self, t: float, u: float, v: float) -> tuple[float, float]:
        """A point of the crop window (shares) on the finished frame (shares)."""
        _x, _y, w, h, fit, punched = self.window(t)
        if fit:
            top, shown = self.fit_place(self.plan, w, h)
            wide = min(1.0, shown * self.out_h * w / max(1.0, h) / self.out_w)
            return (1 - wide) / 2 + u * wide, top + v * shown
        if punched:
            return (u - 0.5) * self.zoom + 0.5, (v - 0.5) * self.zoom + 0.5
        return u, v


_LEFT, _RIGHT = (33, 133), (362, 263)  # the corners of each eye in MediaPipe's face mesh


def find_eyes(video: Path, out: OutMap, spans: list[tuple[float, float]], *, step: float = 0.12) -> list[list[Eyes]]:
    """The biggest face's eyes along each output-time span, smoothed. An empty list where there is no face."""
    if not spans:
        return []
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode

    from . import models

    options = FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(models.ensure("face_landmarker"))),
                                    running_mode=RunningMode.IMAGE, num_faces=2, min_face_detection_confidence=0.4)
    capture = cv2.VideoCapture(str(video))
    found: list[list[Eyes]] = []
    try:
        fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
        with FaceLandmarker.create_from_options(options) as marker:
            for a, b in spans:
                track: list[Eyes] = []
                last = -10
                joins = [s + d for s in out.starts if a + 0.05 < s < b - 0.05 for d in (-0.012, 0.012)]
                for t in sorted([*np.arange(a, b + step / 2, step), *joins]):
                    t = float(min(t, out.total - 0.02))
                    want = round(out.source_time(t) * fps)
                    if not 0 <= want - last <= 12:  # a jump: seek; close by: read on (much faster)
                        capture.set(cv2.CAP_PROP_POS_FRAMES, want)
                        last = want - 1
                    ok, frame = True, None
                    while last < want and ok:
                        ok, frame = capture.read()
                        last += 1
                    if not ok or frame is None:
                        break
                    x, y, w, h, _fit, _p = out.window(t)
                    crop = frame[max(0, int(y)):int(y + h), max(0, int(x)):int(x + w)]
                    if crop.size == 0:
                        continue
                    ch, cw = crop.shape[:2]
                    scale = min(1.0, 720 / max(ch, cw))
                    small = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else crop
                    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(small[:, :, ::-1]))
                    faces = marker.detect(image).face_landmarks or []
                    if not faces:
                        continue
                    face = max(faces, key=lambda f: abs(f[454].x - f[234].x))
                    eye = [((face[i].x + face[j].x) / 2, (face[i].y + face[j].y) / 2) for i, j in (_LEFT, _RIGHT)]
                    (ax, ay), (bx, by) = sorted(out.to_out(t, *e) for e in eye)
                    dx, dy = bx - ax, (by - ay) * out.out_h / out.out_w
                    if math.hypot(dx, dy) < 0.02:
                        continue
                    track.append(Eyes(round(t, 3), (ax + bx) / 2, (ay + by) / 2, math.hypot(dx, dy), math.degrees(math.atan2(dy, dx))))
                found.append(_smooth(track, out) if len(track) >= max(2, 0.5 * (b - a) / step) else [])
    finally:
        capture.release()
    return found


def _smooth(track: list[Eyes], out: OutMap) -> list[Eyes]:
    """A light three-point average (never over a join): landmark jitter never shows as camera shake."""
    def avg(name: str, i: int) -> float:
        near = [e for e in track[max(0, i - 1):i + 2] if out.piece(e.t) == out.piece(track[i].t)]
        return sum(getattr(e, name) for e in near) / len(near)
    return [Eyes(e.t, avg("x", i), avg("y", i), avg("dist", i), avg("tilt", i)) for i, e in enumerate(track)]


# ------------------------------------------------------------------ which moments
def _core(text: str) -> str:
    return text.strip().strip(".,!?;:\"'()।؟").lower()


def _clear(a: float, b: float, busy: list[tuple[float, float]], gap: float = 0.2) -> bool:
    return all(b + gap <= x or a >= y + gap for x, y in busy)


def _line(words: list, i: int, before: int = 6, after: int = 6) -> str:
    return " ".join(w.text for w in words[max(0, i - before):i + after + 1])


def _pick(scored: list[tuple[float, float, int]], most: int, spacing: float, seconds: float,
          busy: list[tuple[float, float]]) -> list[tuple[float, int]]:
    """The strongest (score, time, word index), apart from each other and from what is busy; in time order."""
    chosen: list[tuple[float, int]] = []
    for _score, at, i in sorted(scored, key=lambda s: (-s[0], s[1])):
        if len(chosen) >= most:
            break
        if all(abs(at - c) >= spacing for c, _ in chosen) and _clear(at, at + seconds, busy):
            chosen.append((at, i))
    return sorted(chosen)


def look_for(line: str, used: list[str]) -> str:
    """The look that suits what is said, never the same one twice running."""
    order = (["dramatic", "blackout"] if _SERIOUS.search(line) else ["alarm", "shock"] if _DANGER.search(line)
             else ["glitch", "shock"] if _TECH.search(line) else ["manga", "shock"] if _FUNNY.search(line) else ["shock", "manga", "blackout"])
    return next((k for k in order if k not in used[-1:]), order[0])


def plan_reactions(words: list, total_s: float, *, look: str = "auto", power: dict | None = None,
                   busy: list[tuple[float, float]] | None = None, cuts: list[float] | None = None) -> list[Reaction]:
    scored = []
    for i, w in enumerate(words):
        core, at = _core(w.text), float(w.start) - 0.04
        if at < 1.2 or at + REACT_S > total_s - 0.4:
            continue
        score = 1.0 if _SHOCK.match(core) else 0.0
        pair = _SHOCK_PAIR.search(f"{w.text} {words[i + 1].text}" + (f" {words[i + 2].text}" if i + 2 < len(words) else "")) if i + 1 < len(words) else None
        if pair and pair.start() == 0:
            score = max(score, 1.4)
        if not score:
            continue
        if core in ("what", "kya", "क्या", "کیا", "literally") and not (pair or w.text.strip().endswith(("?", "!", "؟"))):
            continue  # "what I did" is no surprise
        score += 0.5 * (power or {}).get(core, 0.0) + (0.4 if w.text.strip().endswith("!") else 0.0)
        scored.append((score, round(at, 3), i))
    out: list[Reaction] = []
    for at, i in _pick(scored, REACT_MOST, REACT_SPACING, REACT_S, busy or []):
        end = at + REACT_S
        cut = next((c for c in cuts or [] if at + 0.6 < c < end), None)  # never across a cut
        chosen = look if look in LOOKS else look_for(_line(words, i), [r.look for r in out])
        if chosen == "blackout":
            end = min(end, at + 0.8)
        out.append(Reaction(at, round(min(end, cut or end), 3), chosen, _core(words[i].text).upper()))
    return out


def plan_eyes(words: list, total_s: float, *, busy: list[tuple[float, float]], cuts: list[float]) -> list[tuple[float, float]]:
    """Windows for the slow move to the eyes: lines said straight to the viewer, else the calmest strong line."""
    scored = []
    for i, w in enumerate(words):
        at = round(float(w.start) - 0.1, 3)
        if at < 1.5 or at + EYE_S > total_s - 0.4 or any(at < c < at + EYE_S for c in cuts):
            continue
        first = _DIRECT.search(_line(words, i, 0, 3))
        if first and first.start() == 0:
            scored.append((1.0 + 0.3 * bool(_SERIOUS.search(_line(words, i))), at, i))
        elif _SERIOUS.search(w.text):
            scored.append((0.7, at, i))
    return [(at, round(at + EYE_S, 3)) for at, _ in _pick(scored, EYE_MOST, EYE_SPACING, EYE_S, busy)]


def plan_word_zooms(words: list, total_s: float, *, power: dict | None, busy: list[tuple[float, float]],
                    cuts: list[float]) -> list[tuple[float, float, str, str]]:
    """(start, end, "word_in"/"word_out", the word)."""
    scored = []
    for i, w in enumerate(words):
        core, at = _core(w.text), round(float(w.start) - 0.03, 3)
        score = (power or {}).get(core, 0.0) + (0.4 if any(c.isdigit() for c in core) else 0.0)
        if score < 0.7 or at < 1.0 or at + WORD_S > total_s - 0.3 or any(at - 0.1 < c < at + WORD_S for c in cuts):
            continue
        scored.append((score, at, i))
    return [(at, round(at + WORD_S, 3), "word_in" if n % 2 == 0 else "word_out", words[i].text.strip())
            for n, (at, i) in enumerate(_pick(scored, WORD_MOST, WORD_SPACING, WORD_S, busy))]


# ------------------------------------------------------------------ into the edit
def _make_room(effects: list[dict], a: float, b: float) -> list[dict]:
    """Existing zooms give way: one that overlaps [a, b] ends where it begins, or is dropped."""
    kept = []
    for e in effects:
        if e["end"] <= a + 1e-3 or e["start"] >= b - 1e-3:
            kept.append(e)
        elif a - e["start"] >= 0.8:
            kept.append({**e, "end": round(a, 3), "attack_s": min(e["attack_s"], round(a - e["start"], 3)), "release_s": 0.0})
    return kept


def _effect(kind: str, a: float, b: float, scale: float, attack: float, release: float, reason: str,
            eyes: list[Eyes] | None = None, shake: float = 0.0, focus: tuple[float, float] = (0.5, 0.36)) -> dict:
    from ..visual.contracts import MotionEffect

    span = b - a
    release = min(release, span / 3)
    if eyes:
        focus = (eyes[0].x, eyes[0].y)
    fx, fy = (float(np.clip(v, 0.0, 1.0)) for v in focus)
    return MotionEffect(kind=kind, start=round(a, 3), end=round(b, 3), scale=scale, attack_s=round(min(attack, span - release), 3),
                        release_s=round(release, 3), focus_x=round(fx, 3), focus_y=round(fy, 3), shake=shake, reason=reason,
                        track=[(round(e.t, 3), round(e.x, 4), round(e.y, 4)) for e in (eyes or [])][:60]).model_dump()


def apply(plan, out: OutMap, video: Path, words: list, *, busy: list[tuple[float, float]]) -> list[Reaction]:
    """Plan the moments the settings ask for and put their camera moves into ``plan.motion``. Returns the
    reactions (the render draws their looks). ``plan.moments_used`` says what was done."""
    power, total, cuts = plan.caption_power, out.total, out.cuts()
    taken = [*busy, *((float(b["start"]), float(b["end"])) for b in plan.broll), *((float(a), float(b)) for a, b in plan.zoom_windows)]
    if not power:
        from .render import _power_of

        power = _power_of(words)
    reactions = plan_reactions(words, total, look=plan.reaction_look, power=power, busy=taken, cuts=cuts) if plan.reactions else []
    taken += [(r.at, r.end) for r in reactions]
    pushes = plan_eyes(words, total, busy=taken, cuts=cuts) if plan.eye_focus else []
    taken += pushes
    zooms = plan_word_zooms(words, total, power=power, busy=taken, cuts=cuts) if plan.word_zoom else []
    spans = [(r.at, r.end) for r in reactions] + pushes + [(a, a + 0.12) for a, *_ in zooms]
    try:
        tracks = find_eyes(video, out, spans)
    except Exception as exc:  # noqa: BLE001 - the moments still work without the eyes
        log.warning("Finding the eyes failed (%s); zooms go to the usual place", exc)
        tracks = [[] for _ in spans]
    used: list[dict] = []
    new: list[dict] = []
    for r, eyes in zip(reactions, tracks, strict=False):
        r.eyes = eyes
        if r.look == "blackout":
            pass
        elif r.look == "dramatic":
            new.append(_effect("eye_push", r.at, r.end, 1.45 if eyes else 1.2, r.end - r.at - 0.2, 0.2, "reaction: slow push to the eyes", eyes))
        elif r.look == "alarm":
            new.append(_effect("eye_snap", r.at, r.end, 1.18, 0.16, 0.25, "reaction: alarm", eyes, shake=0.008))
        else:
            new.append(_effect("eye_snap", r.at, r.end, (1.6 if r.look == "shock" else 1.3) if eyes else 1.18, 0.11, 0.22,
                               f"reaction: snap zoom on the eyes at “{r.word.lower()}”", eyes, shake=0.014 if r.look == "shock" else 0.006))
        used.append({"kind": "reaction", "look": r.look, "at": r.at, "word": r.word.lower(), "eyes": bool(eyes)})
    k = len(reactions)
    for (a, b), eyes in zip(pushes, tracks[k:], strict=False):
        if eyes:  # without a face there is nothing to move to
            new.append(_effect("eye_push", a, b, 1.32, 1.5, 0.45, "eye focus: the frame moves to the eyes and follows them", eyes))
            used.append({"kind": "eye_focus", "at": a})
    k += len(pushes)
    for (a, b, kind, word), eyes in zip(zooms, tracks[k:], strict=False):
        focus = (eyes[0].x, eyes[0].y) if eyes else (0.5, 0.36)
        attack, _release = (0.1, 0.3) if kind == "word_in" else (0.0, WORD_S)
        fx = _effect(kind, a, b, 1.2, attack, 0.3, f"word zoom on “{word}”"[:200], focus=focus)
        if kind == "word_out":  # starts close, eases out over the whole word
            fx["attack_s"], fx["release_s"] = attack, round(b - a, 3)
        new.append(fx)
        used.append({"kind": kind, "at": a, "word": word})
    for e in new:
        plan.motion = _make_room(plan.motion, e["start"], e["end"])
    plan.motion = sorted([*plan.motion, *new], key=lambda e: e["start"])
    plan.moments_used = sorted(used, key=lambda u: u["at"])
    return reactions
