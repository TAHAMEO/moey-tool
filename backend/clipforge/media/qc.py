"""Automatic check of every Short (0.8.1): what viewers notice first, found and fixed before anyone sees it.

Settings → Clips → "Check and fix every Short" (``auto_qc``, on). Each Short is checked when it is made for a
black or frozen picture, missing sound, clipping, captions under the apps' own buttons and text, and a face cut
by the edge of the picture. A problem is compared with the video itself at the same moments, so one that is in
the video (a fade to black, a still slide, a silent stretch) is told apart from one the render made. Then it is
fixed where it can be, by making the Short again (``run``, called by the render job):

- black that is in the video, with no word spoken over it, is cut out of the Short;
- a black or frozen picture the render made is rendered again the 0.8.0 way (no stabilizing, picture finishing,
  smooth camera or in-between frames; B-roll over it left out);
- sound that dropped out is rendered again with the 0.8.0 sound (no speech cleaning, one loudness pass);
- sound that clipped gets a lower ceiling for its peaks;
- a cut face is framed again: the window moved so the face is wholly in or out, or, where no move works, the
  whole picture shown over a blurred fill; a zoom that cut it is left out.

The second Short is checked too and kept only when it is better; the job's notes say what was found and done.
Captions are checked before the Short is encoded (``fit_captions``, called by render.render) and moved inside
the safe zone then, so they need no second render. Measured figures: docs/TEST_RESULTS.md (0.8.1, part D).
"""

from __future__ import annotations

import copy
import logging
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..vendor.autoclip import captions as vcaptions
from ..vendor.autoclip import ffmpeg as vff
from . import ffmpeg_tools

log = logging.getLogger(__name__)

#: Where the apps draw their own buttons and text over a 9:16 Short, in pixels of a 1080x1920 frame: the
#: strictest of the organic layouts of TikTok, Instagram Reels and YouTube Shorts in published safe-zone
#: templates (tabs at the top, the like/comment/share column on the right, the account name and caption at
#: the bottom). Ad templates ask for more at the bottom (up to 35%); Shorts are checked as posts, not ads.
SAFE_ZONE = {"top": 220, "bottom": 420, "left": 60, "right": 120}
#: How far text may reach into the zone (its outline and shadow), in pixels at 1080 wide.
TOLERANCE_PX = 8
#: Captions are drawn this many times a second, at this share of the Short's size, to find where they are.
CAPTION_FPS = 4.0
CAPTION_SCALE = 0.5
#: Text drawn on a grey canvas: a pixel this far from the grey is part of it (letters, outline, box, shadow).
CANVAS_GREY = 128
INK = 16

#: blackdetect and freezedetect, as quality_check uses them.
BLACK_MIN_S = 0.5
FROZEN_MIN_S = 2.0
#: Sound, in windows of WINDOW_S: silent when quieter than SILENT_DB (RMS, dBFS) for SILENT_MIN_S; the video
#: has sound there when its windows are louder than SOUND_DB (their median).
WINDOW_S = 0.1
SILENT_DB = -60.0
SILENT_MIN_S = 1.0
SOUND_DB = -50.0
#: A sample at this level or above has clipped (about -0.09 dBFS); this many make a problem.
CLIP_LEVEL = 0.99
CLIP_MIN_SAMPLES = 10
#: The fix for a Short that clipped: this ceiling for its true peaks (dBTP) instead of loudness.TRUE_PEAK.
QUIETER_PEAKS = -3.0
#: A face counts when it is at least FACE_MIN_SHARE of the picture's width (people far behind are not
#: checked); it is cut when more than CUT_MIN but less than CUT_MAX of its width is in the picture (of its
#: height: less than CUT_MAX_HEIGHT, as a tight close-up may lose the top of the forehead), for FACE_MIN_S.
FACE_MIN_SHARE = 0.10
CUT_MIN, CUT_MAX, CUT_MAX_HEIGHT = 0.10, 0.90, 0.75
FACE_MIN_S = 0.5
#: Black is cut out of a Short only where no word is spoken, and at most this share of the Short.
MAX_CUT_SHARE = 0.25
MIN_LEFT_S = 3.0


@dataclass
class Problem:
    """Something wrong with a Short, between ``start`` and ``end`` (its own seconds)."""

    kind: str  # black | frozen | silent | clipping | captions | face
    start: float
    end: float
    detail: str
    #: True: the video itself is like this there; False: the render made it; None: not compared.
    in_video: bool | None = None
    #: The fix when the Short is made again: "cut", "render_as_before", "sound_as_before", "quieter_peaks",
    #: "reframe"; None: it can't be fixed by making the Short again.
    fix: str | None = None
    data: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "start": round(self.start, 2), "end": round(self.end, 2), "detail": self.detail,
                "in_video": self.in_video, "fix": self.fix}


# ----------------------------------------------------------------------------------------- the timeline
def to_source(keep: list[tuple[float, float]], a: float, b: float) -> list[tuple[float, float]]:
    """The stretches of the video (its own seconds) that the Short shows between ``a`` and ``b``."""
    out, t = [], 0.0
    for ka, kb in keep:
        length = kb - ka
        lo, hi = max(a, t), min(b, t + length)
        if hi - lo > 1e-3:
            out.append((ka + lo - t, ka + hi - t))
        t += length
    return out


def _spoken(words: list[dict], ranges: list[tuple[float, float]]) -> bool:
    """Whether a word is spoken in any of ``ranges`` (video seconds)."""
    return any(float(w["end"]) > a + 0.05 and float(w["start"]) < b - 0.05 for w in words for a, b in ranges)


def cut(plan, spans: list[tuple[float, float]]) -> list[str]:
    """Cut ``spans`` (the Short's seconds) out of ``plan``: its kept parts, and everything timed on the Short (text
    lines, zooms, motion, B-roll) moved with what is left. Returns notes."""
    notes = []
    for a, b in sorted(spans, reverse=True):  # from the end, so earlier times stay valid
        removed = to_source(plan.keep, a, b)
        keep = []
        for ka, kb in plan.keep:
            pieces = [(ka, kb)]
            for ra, rb in removed:
                pieces = [p for pa, pb in pieces for p in ((pa, min(pb, ra)), (max(pa, rb), pb)) if p[1] - p[0] > 0.04]
            keep += pieces
        plan.keep = keep
        length = b - a

        def moved(start: float, end: float, a: float = a, b: float = b, length: float = length
                  ) -> tuple[float, float] | None:
            if end <= a + 1e-3:
                return start, end
            if start >= b - 1e-3:
                return start - length, end - length
            return None  # it overlapped the cut: left out

        overlays = []
        for o in plan.overlays:
            span = moved(float(o["start"]), float(o["start"]) + float(o["seconds"]))
            if span is not None:
                overlays.append({**o, "start": round(span[0], 3)})
        plan.overlays = overlays
        plan.zoom_windows = [list(s) for z in plan.zoom_windows if (s := moved(float(z[0]), float(z[1])))]
        plan.motion = [{**m, "start": round(s[0], 3), "end": round(s[1], 3)} for m in plan.motion
                       if (s := moved(float(m["start"]), float(m["end"])))]
        plan.broll = [{**r, "start": round(s[0], 3), "end": round(s[1], 3)} for r in plan.broll
                      if (s := moved(float(r["start"]), float(r["end"])))]
        notes.append(f"{length:.1f} s cut out at {a:.1f} s")
    return notes


# ------------------------------------------------------------------------------------------ the picture
def _detect(video: Path, ranges: list[tuple[float, float]], kind: str, fps: float, cancelled=None) -> bool | None:
    """Whether the video itself is black (or frozen) over most of ``ranges`` (its own seconds); None when it
    could not be read."""
    total = sum(b - a for a, b in ranges)
    found = 0.0
    for a, b in ranges:
        if cancelled is not None and cancelled():
            raise vff.Cancelled("Cancelled")
        length = b - a
        if kind == "black":
            chain = f"blackdetect=d={max(0.1, min(BLACK_MIN_S, 0.8 * length)):.2f}:pix_th=0.10"
        else:
            chain = f"fps={fps:.3f},freezedetect=n=-60dB:d={max(0.3, min(FROZEN_MIN_S, 0.8 * length)):.2f}"
        try:
            proc = subprocess.run([vff.ffmpeg_path(), "-hide_banner", "-nostats", "-nostdin", "-ss", f"{a:.3f}",
                                   "-t", f"{length:.3f}", "-i", str(video), "-map", "0:v:0", "-vf", chain, "-an",
                                   "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=300, check=False)
        except (OSError, subprocess.SubprocessError):
            return None
        if proc.returncode != 0:
            return None
        spans = ffmpeg_tools.detected_intervals(proc.stderr, length)
        found += sum(y - x for x, y in spans["black" if kind == "black" else "frozen"])
    return found >= 0.5 * total if total > 0 else None


def picture_problems(visual: dict, *, mezzanine: Path, plan, words: list[dict], cancelled=None) -> list[Problem]:
    """Black and frozen stretches of the Short (``visual``: quality_check's detect_black_and_freeze), each
    compared with the video at the same moments."""
    problems = []
    black = [(float(a), float(b)) for a, b in visual.get("black") or []]
    covered = [(float(r["start"]), float(r["end"])) for r in plan.broll]
    for kind, spans in (("black", black), ("frozen", visual.get("frozen") or [])):
        for a, b in spans:
            a, b = float(a), float(b)
            if kind == "frozen" and any(x <= a + 0.2 and b <= y + 0.2 for x, y in black):
                continue  # a black stretch is still too: counted once
            on_broll = any(x < b and a < y for x, y in covered)
            ranges = to_source(plan.keep, a, b)
            in_video = False if on_broll else _detect(mezzanine, ranges, kind, plan.fps, cancelled)
            what = "black" if kind == "black" else "frozen (a still picture)"
            if in_video:
                spoken = _spoken(words, ranges)
                fix = "cut" if kind == "black" and not spoken else None
                detail = (f"The picture is {what} for {b - a:.1f} s at {a:.1f} s, as in the video itself"
                          + (", while someone speaks" if spoken and kind == "black" else ""))
            elif in_video is False:
                fix = "render_as_before"
                detail = f"The picture went {what} for {b - a:.1f} s at {a:.1f} s" + (
                    " (over B-roll)" if on_broll else "; the video is not")
            else:
                fix, detail = None, f"The picture is {what} for {b - a:.1f} s at {a:.1f} s"
            problems.append(Problem(kind, a, b, detail, in_video, fix))
    return problems


# -------------------------------------------------------------------------------------------- the sound
def _audio(video: Path, *, start: float | None = None, length: float | None = None) -> np.ndarray | None:
    """The sound as 48 kHz stereo samples (n x 2), or None when there is none or it can't be read."""
    head = ["-ss", f"{start:.3f}", "-t", f"{length:.3f}"] if start is not None and length is not None else []
    try:
        proc = subprocess.run([vff.ffmpeg_path(), "-hide_banner", "-nostats", "-v", "error", "-nostdin", *head,
                               "-i", str(video), "-map", "0:a:0", "-vn", "-sn", "-dn", "-ac", "2", "-ar", "48000",
                               "-f", "f32le", "pipe:1"], capture_output=True, timeout=300, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or len(proc.stdout) < 8:
        return None
    return np.frombuffer(proc.stdout[: len(proc.stdout) // 8 * 8], np.float32).reshape(-1, 2)


def levels(audio: np.ndarray, rate: int = 48000) -> np.ndarray:
    """RMS level (dBFS) of each WINDOW_S of the sound, both channels mixed."""
    step = round(rate * WINDOW_S)
    mono = audio.mean(axis=1) if audio.ndim == 2 else audio
    n = len(mono) // step
    if n == 0:
        return np.zeros(0)
    rms = np.sqrt(np.mean(mono[: n * step].reshape(n, step).astype(np.float64) ** 2, axis=1))
    return 20 * np.log10(np.maximum(rms, 1e-10))


def _runs(mask: np.ndarray, min_len: int) -> list[tuple[int, int]]:
    """[start, end) index runs of True at least ``min_len`` long."""
    runs, start = [], None
    for i, value in enumerate([*mask.tolist(), False]):
        if value and start is None:
            start = i
        elif not value and start is not None:
            if i - start >= min_len:
                runs.append((start, i))
            start = None
    return runs


def sound_problems(short: Path, *, mezzanine: Path, plan, words: list[dict], cancelled=None) -> list[Problem]:
    """Clipping, and stretches with no sound, each silent one compared with the video at the same moments."""
    audio = _audio(short)
    if audio is None:
        return []
    duration = len(audio) / 48000
    problems = []
    over = np.abs(audio).max(axis=1) >= CLIP_LEVEL
    count = int(over.sum())
    if count >= CLIP_MIN_SAMPLES:
        where = np.nonzero(over)[0] / 48000
        lower = plan.true_peak is None or plan.true_peak > QUIETER_PEAKS
        problems.append(Problem("clipping", float(where[0]), float(where[-1]),
                                f"The sound clipped: {count} samples at full level", False,
                                "quieter_peaks" if lower else None, {"samples": count}))
    quiet = levels(audio) < SILENT_DB
    for i, j in _runs(quiet, round(SILENT_MIN_S / WINDOW_S)):
        if cancelled is not None and cancelled():
            raise vff.Cancelled("Cancelled")
        a, b = i * WINDOW_S, min(duration, j * WINDOW_S)
        ranges = to_source(plan.keep, a, b)
        heard = [levels(x) for sa, sb in ranges if (x := _audio(mezzanine, start=sa, length=sb - sa)) is not None]
        both = np.concatenate(heard) if heard else np.zeros(0)
        in_video = None if not len(both) else bool(np.median(both) < SOUND_DB)
        edge = a <= 0.05 or b >= duration - 0.15
        if in_video is False:
            fix, detail = "sound_as_before", f"The sound dropped out for {b - a:.1f} s at {a:.1f} s; the video has sound there"
        elif in_video:
            fix = "cut" if edge and not _spoken(words, ranges) else None
            detail = f"No sound for {b - a:.1f} s at {a:.1f} s, as in the video itself"
        else:
            fix, detail = None, f"No sound for {b - a:.1f} s at {a:.1f} s"
        problems.append(Problem("silent", a, b, detail, in_video, fix))
    return problems


# ------------------------------------------------------------------------------------------- captions
def safe_zone(width: int, height: int) -> dict[str, float]:
    """SAFE_ZONE for a Short of this size."""
    return {"top": SAFE_ZONE["top"] * height / 1920, "bottom": SAFE_ZONE["bottom"] * height / 1920,
            "left": SAFE_ZONE["left"] * width / 1080, "right": SAFE_ZONE["right"] * width / 1080}


def caption_boxes(ass_path: Path, *, width: int, height: int, duration: float,
                  cancelled=None) -> dict[str, list[tuple[float, float, float, float, float]]]:
    """Where each style's text is drawn: (time, left, top, right, bottom) in pixels of the Short, CAPTION_FPS
    times a second. libass draws it on a grey canvas, so outlines, boxes and shadows count."""
    import pysubs2

    subs = pysubs2.load(str(ass_path), encoding="utf-8")
    work = ass_path.parent
    cwd, _name, fonts = vff.relative_filter_workspace(ass_path, vcaptions.FONT_DIR)
    w, h = max(2, round(width * CAPTION_SCALE) // 2 * 2), max(2, round(height * CAPTION_SCALE) // 2 * 2)
    out: dict[str, list[tuple[float, float, float, float, float]]] = {}
    for n, style in enumerate(sorted({e.style for e in subs.events})):
        if cancelled is not None and cancelled():
            raise vff.Cancelled("Cancelled")
        single = copy.copy(subs)
        single.events = [e for e in subs.events if e.style == style]
        name = f"qc{n}.ass"
        single.save(str(work / name), encoding="utf-8")
        canvas = f"color=c=0x{CANVAS_GREY:02x}{CANVAS_GREY:02x}{CANVAS_GREY:02x}:s={w}x{h}:r={CAPTION_FPS:g}"
        command = [vff.ffmpeg_path(), "-hide_banner", "-nostats", "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                   f"{canvas}:d={max(0.5, duration):.3f}", "-vf", f"ass=filename={name}:fontsdir={fonts}:original_size={width}x{height},format=gray",
                   "-f", "rawvideo", "pipe:1"]
        boxes = []
        with subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
            assert proc.stdout is not None
            frame = 0
            while chunk := proc.stdout.read(w * h):
                if len(chunk) < w * h:
                    break
                ink = np.abs(np.frombuffer(chunk, np.uint8).reshape(h, w).astype(np.int16) - CANVAS_GREY) > INK
                rows, cols = np.flatnonzero(ink.any(axis=1)), np.flatnonzero(ink.any(axis=0))
                if len(rows):
                    sx, sy = width / w, height / h
                    boxes.append((frame / CAPTION_FPS, cols[0] * sx, rows[0] * sy, (cols[-1] + 1) * sx,
                                  (rows[-1] + 1) * sy))
                frame += 1
        (work / name).unlink(missing_ok=True)
        if proc.returncode != 0:
            raise RuntimeError(f"the captions could not be drawn (FFmpeg exit {proc.returncode})")
        out[style] = boxes
    return out


def outside(boxes: dict[str, list[tuple[float, float, float, float, float]]], *, width: int,
            height: int) -> dict[str, dict]:
    """Each style whose text reaches into the safe zone: how far on each side (pixels) and on how many of the
    frames it is shown in."""
    zone = safe_zone(width, height)
    tol = TOLERANCE_PX * width / 1080
    found = {}
    for style, frames in boxes.items():
        if not frames:
            continue
        sides = {"left": max(zone["left"] - f[1] for f in frames), "top": max(zone["top"] - f[2] for f in frames),
                 "right": max(f[3] - (width - zone["right"]) for f in frames),
                 "bottom": max(f[4] - (height - zone["bottom"]) for f in frames)}
        sides = {k: round(v) for k, v in sides.items() if v > tol}
        if sides:
            bad = sum(1 for f in frames if f[1] < zone["left"] - tol or f[2] < zone["top"] - tol
                      or f[3] > width - zone["right"] + tol or f[4] > height - zone["bottom"] + tol)
            found[style] = {"sides": sides, "frames": bad, "of": len(frames),
                            "widest": round(max(f[3] - f[1] for f in frames))}
    return found


def _move(subs, style_name: str, sides: dict, widest: float, *, width: int, height: int) -> list[str]:
    """Move one style's text inside the safe zone: captions get side margins that wrap them inside it and a
    bottom margin above it; positioned text (the text hook) is made smaller to fit and moved up or down."""
    import re

    zone = safe_zone(width, height)
    tol = TOLERANCE_PX * width / 1080
    style = subs.styles[style_name]
    events = [e for e in subs.events if e.style == style_name]
    done = []
    if any("\\pos(" in e.text for e in events):
        room = width - 2 * max(zone["left"], zone["right"]) - 2 * tol
        if ("left" in sides or "right" in sides) and widest > room:
            factor = max(0.6, room / widest)
            style.fontsize = round(style.fontsize * factor, 1)
            style.outline = round(style.outline * factor, 1)
            done.append(f"smaller ({factor:.0%})")
        shift = -sides.get("bottom", 0) - tol if "bottom" in sides else (sides["top"] + tol if "top" in sides else 0)
        if shift:
            for e in events:
                e.text = re.sub(r"\\pos\(([-\d.]+),([-\d.]+)\)",
                                lambda m: f"\\pos({m.group(1)},{round(float(m.group(2)) + shift)})", e.text)
            done.append(f"moved {'up' if shift < 0 else 'down'} {abs(round(shift))} px")
        return done
    if "left" in sides or "right" in sides:
        margin = round(max(zone["left"], zone["right"]) + tol)
        if style.marginl < margin or style.marginr < margin:
            style.marginl = style.marginr = max(margin, style.marginl, style.marginr)
            done.append("wrapped inside the safe area")
        else:  # wrapped already and still too wide (a long word): smaller
            factor = max(0.7, (width - 2 * margin) / max(1.0, widest))
            style.fontsize = round(style.fontsize * factor, 1)
            done.append(f"smaller ({factor:.0%})")
    if "bottom" in sides and int(style.alignment) in (1, 2, 3):
        style.marginv = round(style.marginv + sides["bottom"] + tol)
        done.append(f"moved up {round(sides['bottom'] + tol)} px")
    elif "top" in sides and int(style.alignment) in (1, 2, 3):
        factor = max(0.7, 1 - (sides["top"] + tol) / max(1.0, height * 0.3))
        style.fontsize = round(style.fontsize * factor, 1)
        done.append(f"smaller ({factor:.0%})")
    return done


def fit_captions(ass_path: Path, *, width: int, height: int, duration: float, cancelled=None) -> dict:
    """Check the burned-in text (captions, text hook, re-hook lines) against the safe zone of a 9:16 Short and
    move it inside before the Short is encoded. Returns what was found and done (for the job's notes and
    the quality report); fails safe: an error leaves the text as it was."""
    import pysubs2

    started = time.perf_counter()
    report: dict = {"checked": False}
    try:
        found = outside(caption_boxes(ass_path, width=width, height=height, duration=duration, cancelled=cancelled),
                        width=width, height=height)
        report.update(checked=True, outside=found)
        for _ in range(2):
            if not found:
                break
            subs = pysubs2.load(str(ass_path), encoding="utf-8")
            for style, info in found.items():
                done = _move(subs, style, info["sides"], info["widest"], width=width, height=height)
                if done:
                    report.setdefault("moved", {}).setdefault(style, []).extend(done)
            subs.save(str(ass_path), encoding="utf-8")
            found = outside(caption_boxes(ass_path, width=width, height=height, duration=duration,
                                          cancelled=cancelled), width=width, height=height)
            report["after"] = found
    except vff.Cancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - the captions stay as they were; logged
        log.warning("Checking the captions against the safe area failed (%s); they were left as they were", exc)
        report["error"] = str(exc)[:300]
    report["seconds"] = round(time.perf_counter() - started, 2)
    return report


def caption_problem(report: dict | None) -> Problem | None:
    """The captions' check (fit_captions' report) as a problem, when text is still outside the safe area."""
    if not report or not report.get("checked"):
        return None
    left = report.get("after", report.get("outside")) or {}
    if not left:
        return None
    sides = sorted({side for info in left.values() for side in info["sides"]})
    return Problem("captions", 0.0, 0.0, "Text reaches into the apps' buttons and text (" + ", ".join(sides) + ")")


# ------------------------------------------------------------------------------------------------- faces
def _window(seg, t: float) -> tuple[float, float]:
    """The crop window's top-left corner at ``t`` (clip seconds), as the render moves it."""
    from ..vendor.autoclip.reframe.croppath import decimate

    frames = decimate(seg.keyframes) if seg.keyframes else []
    if not frames:
        return 0.0, 0.0
    if len(frames) == 1:
        return float(frames[0].x), float(frames[0].y)
    times = [k.t for k in frames]
    return float(np.interp(t, times, [k.x for k in frames])), float(np.interp(t, times, [k.y for k in frames]))


def _zoom(plan, t_out: float, punched: bool) -> tuple[float, float, float]:
    """The zoom over the crop window at ``t_out`` (the Short's seconds): (scale, focus x, focus y)."""
    from ..visual import motion as vmotion
    from ..visual.contracts import MotionEffect
    from . import render

    scale, fx, fy = (render.JUMP_PUNCH_IN if punched else 1.0), 0.5, 0.5
    for za, zb in plan.zoom_windows:
        if float(za) <= t_out <= float(zb):
            scale *= render.PUNCH_IN
    for raw in plan.motion:
        try:
            effect = MotionEffect(**raw)
        except (TypeError, ValueError):
            continue
        if effect.start <= t_out <= effect.end:
            z = vmotion.sample_zoom(effect, t_out)
            if z > 1.001:
                scale, fx, fy = scale * z, effect.focus_x, effect.focus_y
    return scale, fx, fy


def _inside(lo: float, hi: float, a: float, b: float) -> float:
    """The share of [lo, hi] that lies within [a, b]."""
    return max(0.0, min(hi, b) - max(lo, a)) / max(1e-6, hi - lo)


def _visible(face, crop) -> tuple[float, float, float, float]:
    """The face's box (left, right, top, bottom) within the video's own picture."""
    return (max(0.0, face.cx - face.width / 2), min(float(crop.source_width), face.cx + face.width / 2),
            max(0.0, face.cy - face.height / 2), min(float(crop.source_height), face.cy + face.height / 2))


def face_cuts(look, crop, plan, *, shifts: dict[int, float] | None = None, only: int | None = None) -> list[dict] | None:
    """Every sighting of a face that the Short's picture cuts: its time in the Short, the crop segment, which
    edge, and whether a zoom did it. None when faces were not looked for (or the picture is split in two)."""
    from . import render

    if look is None or look.faces is None or render.split_layout(plan) is not None:
        return None
    pieces = render._pieces(plan, crop)
    punched = render.punch_flags(plan, pieces)
    starts, t = [], 0.0
    for pa, pb, _seg in pieces:
        starts.append(t)
        t += pb - pa
    index = {id(seg): n for n, seg in enumerate(crop.segments)}
    covered = [(float(r["start"]), float(r["end"])) for r in plan.broll]
    cuts = []
    for face in look.faces:
        hit = next(((n, pa, seg) for n, (pa, pb, seg) in enumerate(pieces) if pa <= face.t < pb), None)
        if hit is None:
            continue
        n, pa, seg = hit
        number = index.get(id(seg), -1)
        if only is not None and number != only:
            continue
        t_out = starts[n] + face.t - pa
        if any(x <= t_out <= y for x, y in covered):
            continue
        if seg.fit and seg.width >= crop.source_width and seg.height >= crop.source_height:
            continue  # the whole picture is shown
        x, y = _window(seg, face.t)
        x = min(max(0.0, x + (shifts or {}).get(number, 0.0)), max(0.0, crop.source_width - seg.width))
        w, h = float(seg.width), float(seg.height)
        # A fitted window sits inside the blurred fill: a zoom of the whole Short crops mostly the fill.
        scale, fx, fy = (1.0, 0.5, 0.5) if seg.fit else _zoom(plan, t_out, punched[n])
        zx, zy, zw, zh = x + (w - w / scale) * fx, y + (h - h / scale) * fy, w / scale, h / scale
        if face.width < FACE_MIN_SHARE * zw:
            continue
        # The part of the face the video shows: one the video itself cuts (at the edge of its own picture) is
        # whole in the Short when the Short shows all of that part.
        left, right, top, bottom = _visible(face, crop)
        if right - left < 1 or bottom - top < 1:
            continue
        across, down = _inside(left, right, zx, zx + zw), _inside(top, bottom, zy, zy + zh)
        if CUT_MIN < across < CUT_MAX or (across >= CUT_MAX and CUT_MIN < down < CUT_MAX_HEIGHT):
            whole = _inside(left, right, x, x + w) >= CUT_MAX and _inside(top, bottom, y, y + h) >= CUT_MAX_HEIGHT
            side = ("left" if face.cx < zx + zw / 2 else "right") if across < CUT_MAX else (
                "top" if face.cy < zy + zh / 2 else "bottom")
            cuts.append({"t": t_out, "segment": number, "side": side, "zoom": bool(whole and scale > 1.001)})
    return cuts


def face_problems(look, crop, plan) -> list[Problem] | None:
    """Faces cut by the edge of the Short's picture for FACE_MIN_S or longer (None: not checked)."""
    cuts = face_cuts(look, crop, plan)
    if cuts is None:
        return None
    step = 1.0 / max(1.0, float(look.sample_fps or 4.0))
    problems: list[Problem] = []
    group: list[dict] = []

    def close() -> None:
        if group and (group[-1]["t"] - group[0]["t"] + step >= FACE_MIN_S or len(group) >= 3):
            sides = sorted({g["side"] for g in group})
            zoom = all(g["zoom"] for g in group)
            problems.append(Problem("face", group[0]["t"], group[-1]["t"] + step,
                                    f"A face is cut by the {' and '.join(sides)} edge of the picture"
                                    + (" (by a zoom)" if zoom else ""), False, "reframe",
                                    {"segments": sorted({g["segment"] for g in group}), "zoom": zoom}))

    for cut_ in sorted(cuts, key=lambda c: c["t"]):
        if group and (cut_["t"] - group[-1]["t"] > 2.5 * step or cut_["segment"] != group[-1]["segment"]):
            close()
            group = []
        group.append(cut_)
    close()
    return problems


def reframe(look, crop, base, plan, problems: list[Problem]) -> tuple[object, list[str]]:
    """Frame cut faces again: a zoom that cut one is left out; otherwise the crop segment's window is moved by
    the least that leaves every face wholly in or out of the picture (and a face in it), or, when no move does,
    the whole picture is shown over a blurred fill. ``crop``: the path the render used (inset when stabilized),
    ``base``: the one to change and render again. Returns the new path and notes."""
    from ..vendor.autoclip.reframe.croppath import CropKeyframe

    new = copy.deepcopy(base)
    notes = []
    for problem in problems:
        a, b = problem.start, problem.end
        if problem.data.get("zoom"):
            before = (len(plan.zoom_windows), len(plan.motion), plan.punch_in)
            plan.zoom_windows = [z for z in plan.zoom_windows if not (float(z[0]) < b and a < float(z[1]))]
            plan.motion = [m for m in plan.motion if not (float(m["start"]) < b and a < float(m["end"]))]
            if before[:2] == (len(plan.zoom_windows), len(plan.motion)):
                plan.punch_in = False
            notes.append(f"the zoom at {a:.1f} s left out (it cut a face)")
            continue
        shown = [(ka - plan.clip_start, kb - plan.clip_start) for ka, kb in plan.keep]
        for number in problem.data.get("segments", []):
            if not 0 <= number < len(new.segments):
                continue
            seg, used = new.segments[number], crop.segments[number]
            sightings = [f for f in look.faces if seg.start_s <= f.t < seg.end_s and any(
                ka <= f.t < kb for ka, kb in shown)]
            best = None
            for step in sorted(range(-used.width, used.width + 1, 4), key=abs):
                if step == 0:
                    continue
                if face_cuts(look, crop, plan, shifts={number: float(step)}, only=number):
                    continue
                if not _keeps_a_face(sightings, used, float(step), crop):
                    continue
                best = step
                break
            if best is not None:
                limit = max(0.0, new.source_width - seg.width)
                seg.keyframes = [CropKeyframe(t=k.t, x=round(min(max(0.0, k.x + best), limit), 2), y=k.y)
                                 for k in (seg.keyframes or [CropKeyframe(seg.start_s, 0.0, 0.0)])]
                notes.append(f"the picture at {a:.1f} s moved {abs(best)} px {'right' if best > 0 else 'left'} "
                             "so no face is cut")
            else:
                seg.fit, seg.width, seg.height = True, new.source_width, new.source_height
                seg.keyframes = [CropKeyframe(t=seg.start_s, x=0.0, y=0.0)]
                notes.append(f"the whole picture shown at {a:.1f} s (no crop left every face whole)")
    return new, notes


def _keeps_a_face(sightings, seg, shift: float, crop) -> bool:
    """Whether every moment that showed a face (whole or cut) shows a whole one with the window moved by
    ``shift``: a cut face is brought into the picture rather than moved out of it, leaving no one."""
    limit = max(0.0, crop.source_width - seg.width)
    by_time: dict[float, list] = {}
    for f in sightings:
        if f.width >= FACE_MIN_SHARE * seg.width:
            by_time.setdefault(f.t, []).append(f)
    for t, faces in by_time.items():
        x, _y = _window(seg, t)
        moved = min(max(0.0, x + shift), limit)

        def share(f, left: float) -> float:
            lo, hi, _top, _bottom = _visible(f, crop)
            return _inside(lo, hi, left, left + seg.width) if hi > lo else 0.0

        if any(share(f, x) > CUT_MIN for f in faces) and not any(share(f, moved) >= CUT_MAX for f in faces):
            return False
    return True


# ------------------------------------------------------------------------------------------- the check
def check(short: Path, *, plan, decisions: dict, quality: dict, mezzanine: Path, words: list[dict], look=None,
          has_video: bool = True, cancelled=None) -> dict:
    """Every check on one Short. Returns {"problems": [Problem], "faces_checked": bool, "seconds": float}."""
    started = time.perf_counter()
    problems: list[Problem] = []
    if has_video:
        problems += picture_problems((quality or {}).get("visual") or {}, mezzanine=mezzanine, plan=plan,
                                     words=words, cancelled=cancelled)
    problems += sound_problems(short, mezzanine=mezzanine, plan=plan, words=words, cancelled=cancelled)
    captions = caption_problem(decisions.get("captions_check"))
    if captions is not None:
        problems.append(captions)
    faces = None
    crop = decisions.get("_crop_path")
    if has_video and crop is not None:
        faces = face_problems(look, crop, plan)
        problems += faces or []
    return {"problems": problems, "faces_checked": faces is not None,
            "seconds": round(time.perf_counter() - started, 2)}


def fixable(problems: list[Problem]) -> list[Problem]:
    return [p for p in problems if p.fix]


def plan_fixes(plan, decisions: dict, look, problems: list[Problem]) -> tuple[object, object | None, list[str]]:
    """The plan (a copy) and crop path for the second Short, with every fix applied. Returns (plan, crop path
    or None for the render to frame it again, notes)."""
    new = copy.deepcopy(plan)
    new.notes = []
    notes: list[str] = []
    kinds = {p.fix for p in problems}
    duration = plan.output_duration
    # Everything timed on the first Short is fixed first; the cut (which moves those times) comes last.
    if "render_as_before" in kinds:
        new.stabilize = new.finish_picture = new.smooth_camera = new.interpolate = False
        spans = [(p.start, p.end) for p in problems if p.fix == "render_as_before"]
        before = len(new.broll)
        new.broll = [r for r in new.broll if not any(float(r["start"]) < b and a < float(r["end"]) for a, b in spans)]
        notes.append("the picture rendered again the 0.8.0 way" + (
            f", {before - len(new.broll)} B-roll cut(s) left out" if before != len(new.broll) else ""))
    if "sound_as_before" in kinds:
        new.clean_speech = new.exact_loudness = False
        notes.append("the sound rendered again the 0.8.0 way")
    if "quieter_peaks" in kinds:
        new.true_peak = QUIETER_PEAKS
        notes.append(f"the sound's peaks kept under {QUIETER_PEAKS:g} dBTP")
    # The crop path is timed in the video's seconds, so it holds after a cut. Without stabilizing it is framed
    # again from scratch (its faces were placed where the stabilized frames had them).
    crop = None if "render_as_before" in kinds else decisions.get("_base_crop_path")
    faces = [p for p in problems if p.fix == "reframe"]
    if faces and decisions.get("_crop_path") is not None and decisions.get("_base_crop_path") is not None:
        crop, framed = reframe(look, decisions["_crop_path"], decisions["_base_crop_path"], new, faces)
        notes += framed
    if "cut" in kinds:
        spans = sorted((p.start, p.end) for p in problems if p.fix == "cut")
        total = sum(b - a for a, b in spans)
        if total <= MAX_CUT_SHARE * duration and duration - total >= MIN_LEFT_S:
            notes += cut(new, spans)
        else:
            notes.append(f"{total:.1f} s of black or silence was left in: cutting it would leave too little")
    return new, crop, notes


def _weight(problems: list[Problem]) -> float:
    """How bad the problems are, for choosing between two Shorts: a render-made black, frozen or silent stretch
    is worst, a cut face or a caption in the safe area least."""
    worst = {"black": 3.0, "frozen": 2.0, "silent": 3.0, "clipping": 2.0, "face": 1.0, "captions": 1.0}
    return sum(worst.get(p.kind, 1.0) * (1.0 if p.in_video is not True else 0.25) * max(0.5, p.end - p.start)
               for p in problems)


def summary(first: dict, second: dict | None = None, *, kept: str | None = None, notes: list[str] | None = None,
            error: str | None = None) -> dict:
    """The check's record (quality_report["auto_qc"])."""
    out = {"problems": [p.to_dict() for p in first["problems"]], "faces_checked": first["faces_checked"],
           "seconds": first["seconds"]}
    if second is not None:
        out["after"] = [p.to_dict() for p in second["problems"]]
        out["seconds_after"] = second["seconds"]
    if kept:
        out["kept"] = kept
    if notes:
        out["fixes"] = notes
    if error:
        out["error"] = error
    return out


def checks(record: dict, *, has_video: bool) -> list[dict]:
    """The check's result as quality checks (shown on the clip's card). A black picture or lost sound that the
    render made and could not fix blocks publishing; the rest only warns."""
    left = record.get("after", record.get("problems", []))
    if record.get("kept") == "old":
        left = record.get("problems", [])

    def problems(*kinds: str) -> list[dict]:
        return [p for p in left if p["kind"] in kinds]

    out = []
    if has_video:
        bad = problems("black", "frozen")
        out.append({"name": "picture", "ok": not bad, "blocking": any(
            p["kind"] == "black" and p["in_video"] is False for p in bad),
            "detail": bad[0]["detail"] if bad else "No black or frozen picture"})
    bad = problems("silent", "clipping")
    out.append({"name": "sound", "ok": not bad, "blocking": any(p["kind"] == "silent" and p["in_video"] is False
                                                                for p in bad),
                "detail": bad[0]["detail"] if bad else "Sound all the way through, nothing clipped"})
    bad = problems("captions")
    out.append({"name": "caption_safe_area", "ok": not bad, "blocking": False,
                "detail": bad[0]["detail"] if bad else "Text clear of the apps' buttons and captions"})
    if has_video and record.get("faces_checked"):
        bad = problems("face")
        out.append({"name": "faces", "ok": not bad, "blocking": False,
                    "detail": bad[0]["detail"] if bad else "No face cut by the edge of the picture"})
    return out


def _add_checks(quality: dict, record: dict, *, has_video: bool) -> dict:
    """The check's record and its quality checks added to a quality report (a blocking one that fails fails it)."""
    added = checks(record, has_video=has_video)
    quality["auto_qc"] = record
    quality["checks"] = [*quality.get("checks", []), *added]
    if any(c["blocking"] and not c["ok"] for c in added):
        quality["passed"] = False
    return quality


def run(plan, decisions: dict, quality: dict, *, short: Path, mezzanine: Path, words: list[dict], look,
        has_video: bool, make, cancelled=None) -> tuple[object, dict, dict, Path]:
    """Check a Short and, when something can be fixed, make it again (``make(plan, crop_path, target)`` renders to
    ``target`` and returns (decisions, quality report)) beside it, check that one too and keep the better. Returns
    the plan, decisions, quality report (with ``auto_qc`` and the checks added) and the Short's path (always
    ``short``). Never fails the job: an error is logged and the first Short kept."""
    try:
        first = check(short, plan=plan, decisions=decisions, quality=quality, mezzanine=mezzanine, words=words,
                      look=look, has_video=has_video, cancelled=cancelled)
    except vff.Cancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - a check that fails must not lose the Short; logged
        log.warning("Checking %s failed (%s); it was kept as it is", short.name, exc)
        quality["auto_qc"] = {"error": str(exc)[:300]}
        return plan, decisions, quality, short
    todo = fixable(first["problems"])
    for p in first["problems"]:
        log.info("Check of %s: %s", short.name, p.detail)
    if not todo:
        return plan, decisions, _add_checks(quality, summary(first), has_video=has_video), short
    side = short.with_name(f"{short.stem}.qc{short.suffix}")
    try:
        new_plan, crop, notes = plan_fixes(plan, decisions, look, todo)
        new_decisions, new_quality = make(new_plan, crop, side)
        second = check(side, plan=new_plan, decisions=new_decisions, quality=new_quality, mezzanine=mezzanine,
                       words=words, look=look, has_video=has_video, cancelled=cancelled)
    except vff.Cancelled:
        side.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001 - the first Short is kept; logged
        log.warning("Making %s again to fix it failed (%s); the first one was kept", short.name, exc)
        side.unlink(missing_ok=True)
        _add_checks(quality, summary(first, error=f"making it again failed: {str(exc)[:200]}"), has_video=has_video)
        decisions.setdefault("notes", []).append("Checked: " + "; ".join(p.detail for p in first["problems"])
                                                 + ". Making it again to fix this failed; the first Short was kept")
        return plan, decisions, quality, short
    better = _weight(second["problems"]) < _weight(first["problems"]) and (
        new_quality.get("passed") or not quality.get("passed"))
    found = "; ".join(p.detail for p in first["problems"])
    if better:
        side.replace(short)
        _add_checks(new_quality, summary(first, second, kept="new", notes=notes), has_video=has_video)
        new_decisions.setdefault("notes", []).append(f"Checked: {found}. Made again: {', '.join(notes)}")
        log.info("Check of %s: made again (%s)", short.name, ", ".join(notes))
        return new_plan, new_decisions, new_quality, short
    side.unlink(missing_ok=True)
    _add_checks(quality, summary(first, second, kept="old", notes=notes), has_video=has_video)
    decisions.setdefault("notes", []).append(f"Checked: {found}. Making it again ({', '.join(notes)}) did not "
                                             "help, so the first Short was kept")
    log.info("Check of %s: making it again did not help; the first one was kept", short.name)
    return plan, decisions, quality, short
