"""Clip rendering with FFmpeg (Part 12) — one filtergraph pass per output.

Pipeline for one clip and aspect ratio:

1. Edit plan: kept intervals (internal silences removed), punch-in pattern,
   captions style, loudness target, optional licensed music and watermark.
2. Crop path from the vendored AutoClip reframer (face-aware, speaker-aware,
   One-Euro smoothed; never interpolates across scene cuts).
3. Pieces = kept intervals × crop segments. Each piece is trimmed, brought to
   the output frame rate, cropped (a gentle punch-in on some jump cuts — see
   :func:`punch_flags`), scaled, then concatenated; audio pieces get 20 ms fades
   so joins never click. Every cut was first checked on the waveform
   (:mod:`.cutpoints`) so no word is clipped.
4. Words are re-timed onto the edited timeline and burned in with libass.
5. Loudness normalised to the target (-14 LUFS default), H.264/AAC MP4 with
   +faststart, then verified by quality checks.
"""

from __future__ import annotations

import dataclasses
import logging
import re
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..vendor.autoclip import captions as vcaptions
from ..vendor.autoclip import ffmpeg as vff
from ..vendor.autoclip.reframe import ReframeConfig, build_crop_path
from ..vendor.autoclip.reframe.croppath import (
    CropKeyframe,
    CropPath,
    CropSegment,
    centre_crop,
    segment_crop_filter,
)
from ..vendor.autoclip.transcript import Word
from . import colour as colourlib
from . import cutpoints, denoise, ffmpeg_tools, hardware
from . import finish as finishlib
from . import loudness as loudnesslib
from . import stabilize as stabilizelib

log = logging.getLogger(__name__)

RATIOS = {"9:16": (1080, 1920), "1:1": (1080, 1080), "16:9": (1920, 1080)}
#: Re-hook zoom windows (a deliberate pattern interrupt).
PUNCH_IN = 1.12
#: The punch-in that hides a jump cut: subtle, so the speaker never seems to jump at the viewer.
JUMP_PUNCH_IN = 1.08
#: No jump-cut punch-in during the opening (the first frames must be calm) …
PUNCH_SETTLE_S = 2.0
#: … nor on a piece too short to hold it (a zoom in and straight out reads as a glitch).
PUNCH_MIN_PIECE_S = 1.2
#: Default output frame rate (the render uses ``EditPlan.fps``).
FPS = 30
#: Highest frame rate the platforms play (Instagram, TikTok and YouTube Shorts).
PLATFORM_MAX_FPS = 60


@dataclass
class EditPlan:
    clip_start: float
    clip_end: float
    keep: list[tuple[float, float]]
    aspect: str = "9:16"
    caption_style: str = "bold_pop"
    burn_captions: bool = True
    punch_in: bool = True
    loudness_lufs: float = -14.0
    watermark: str | None = None
    watermark_position: str = "top_right"
    #: Brand accent colour for the highlighted caption word (styles that highlight words).
    caption_accent: str | None = None
    music: str | None = None
    music_db: float = -22.0
    fade_s: float = 0.15
    #: Shorts: frame one must be a real picture (no fade from black) and a loop must not end in black.
    fade_in: bool = True
    fade_out: bool = True
    #: Shorts: bold 1-5 word text on frame one, middle third of the screen, for ``hook_text_s`` seconds.
    hook_text: str | None = None
    hook_text_s: float = 1.5
    #: Vertical centre of the text hook (share of the height), kept inside the middle third and
    #: away from the speaker's face (see shorts.hook.text_position).
    hook_text_y: float = 0.42
    #: Shorts re-hook: more on-screen text lines ({text, start, seconds, y}) and punch-in zoom
    #: windows ([start, end] on the output timeline).
    overlays: list[dict] = field(default_factory=list)
    zoom_windows: list[list[float]] = field(default_factory=list)
    #: Kinetic captions: power-word scores for this clip (word -> 0-1), see shorts.captions.
    caption_power: dict[str, float] = field(default_factory=dict)
    #: Stage 3 visual plan (visual.contracts): eased motion effects, a split-screen layout and
    #: B-roll cutaways, all on the output timeline. Empty = rendered exactly as before.
    motion: list[dict] = field(default_factory=list)
    layout: dict | None = None
    broll: list[dict] = field(default_factory=list)
    #: Output frame rate. Above the source's rate, frames are repeated (camera moves and zooms are
    #: still computed for every output frame) or, with ``interpolate``, motion-interpolated.
    fps: float = FPS
    interpolate: bool = False
    #: Move the crop by fractions of a pixel on moving shots (clips.smooth_camera, media/smooth_camera.py).
    smooth_camera: bool = False
    #: Encoding on the processor (clips.render_quality): "best" (x264 medium, CRF 18) or "balanced".
    render_quality: str = "balanced"
    #: Standard BT.709 colour (clips.standard_colour, media/colour.py): the Short is tagged BT.709, and an
    #: edit copy or B-roll file in other colours (an HDR video prepared by 0.8.0) is converted on the way.
    standard_colour: bool = False
    #: Steady picture (clips.stabilize, media/stabilize.py): a shaky clip is stabilized (vid.stab) and its
    #: crop made a little smaller, so the picture is still cropped once.
    stabilize: bool = False
    #: Clean speech (clips.clean_speech, media/denoise.py): noise taken out from under the speech when it has
    #: some, and harsh "s" sounds softened; ``audio_events`` (the video's sound analysis, YAMNet) keeps a
    #: clip with music, laughter or applause as it is (None: not analysed, so every clip keeps its sound).
    clean_speech: bool = False
    audio_events: list[dict] | None = field(default_factory=list)
    #: Exact loudness (clips.exact_loudness, media/loudness.py): measured first, normalised in a second pass.
    exact_loudness: bool = False
    #: Picture finishing (clips.finish_picture, media/finish.py): a dark clip brightened and a grainy one
    #: cleaned (each measured first), and an enlarged picture sharpened.
    finish_picture: bool = False
    #: Automatic check (clips.auto_qc, media/qc.py): captions are kept inside the apps' safe area before the
    #: Short is encoded; the rest is checked after it, by the render job.
    auto_qc: bool = False
    #: A lower true-peak ceiling (dBTP) than loudness.TRUE_PEAK: the automatic check's fix for a Short that clipped.
    true_peak: float | None = None
    #: Framing for a source whose shape is far from the output's (clips.framing): "fill" crops to
    #: fill the frame, "fit" shows the whole frame over a blurred fill, "auto" gives square and
    #: close-up shots a wider (4:5) window over a blurred fill so the person is not over-zoomed.
    framing: str = "fill"
    removed_silence_s: float = 0.0
    notes: list[str] = field(default_factory=list)

    @property
    def output_duration(self) -> float:
        return sum(b - a for a, b in self.keep)

    def to_dict(self) -> dict:
        return asdict(self)


def _rate(fps: float) -> str:
    """A frame rate as FFmpeg reads it exactly (29.97 -> 30000/1001)."""
    for nominal in (24, 30, 60):
        if abs(fps - nominal * 1000 / 1001) < 0.005:
            return f"{nominal * 1000}/1001"
    return str(round(fps)) if abs(fps - round(fps)) < 0.005 else f"{fps:.3f}"


def output_fps(setting: str | float, source_fps: float | None) -> float:
    """The frame rate to render at. "source" keeps the source's own rate (24-60; a 25 or 24 fps
    film is never forced to 30, which made motion judder), a number asks for that rate."""
    src = float(source_fps or FPS)
    if str(setting) == "source":
        return round(min(60.0, max(24.0, src)), 3) if src > 1 else float(FPS)
    return float(setting)


META_RE = re.compile(r"\b(let me (just )?(check|see|find|look|grab|pull up)|where (was|were) (i|we)|hold on|one (second|sec)|"
                     r"give me a (second|sec)|bear with me|as i was saying|what was i saying|sorry,? (where|what))\b", re.IGNORECASE)


def _filler_sentence_cuts(words: list[dict], clip_start: float, clip_end: float) -> list[tuple[float, float]]:
    """Internal sentences that are pure hesitation or meta-talk ("let me just check my notes")."""
    from .textutils import START_FILLERS, sentences, tokens

    inside = [w for w in words if w["start"] >= clip_start - 0.01 and w["end"] <= clip_end + 0.01]
    sents = sentences(inside)
    cuts = []
    for i, sent in enumerate(sents):
        if i == 0 or i == len(sents) - 1:
            continue  # never cut the hook or the ending
        toks = tokens(sent.text)
        filler_ratio = sum(1 for t in toks if t in START_FILLERS or t in ("okay", "ok", "so", "um", "uh")) / max(1, len(toks))
        if META_RE.search(sent.text) or (filler_ratio >= 0.5 and len(toks) <= 8):
            cuts.append((sent.start - 0.05, sent.end + 0.05))
    return cuts


def _hesitation_cuts(words: list[dict], clip_start: float, clip_end: float, *, min_s: float = 0.12,
                     pad_s: float = 0.03) -> list[tuple[float, float]]:
    """Single hesitation words ("um", "uh", "ہمم" — tagged by media.speech.tag_fillers) inside the
    clip. Never the first or last word, never shorter than ``min_s`` (a clipped "um" is worse than
    a whole one), and the cut stays inside the gap to the neighbouring words."""
    inside = [w for w in words if w["start"] >= clip_start - 0.01 and w["end"] <= clip_end + 0.01]
    cuts = []
    for i in range(1, len(inside) - 1):
        word = inside[i]
        if word.get("filler") != "hesitation" or word["end"] - word["start"] < min_s:
            continue
        a = max(inside[i - 1]["end"] + 0.01, word["start"] - pad_s)
        b = min(inside[i + 1]["start"] - 0.01, word["end"] + pad_s)
        if b - a >= min_s:
            cuts.append((round(a, 3), round(b, 3)))
    return cuts


def _discourse_cuts(words: list[dict], clip_start: float, clip_end: float, *, before_s: float = 0.12,
                    after_s: float = 0.08, pad_s: float = 0.03) -> list[tuple[float, float]]:
    """Discourse fillers said on their own ("matlab, …", "اچھا، تو…", "you know, …"; tagged by
    media.speech.tag_fillers and listed in speech.CUTTABLE_DISCOURSE): a pause or a sentence end before
    them and a pause or comma after. Never the first or last word, so a clip never starts on a cut."""
    from .speech import CUTTABLE_DISCOURSE, norm

    inside = [w for w in words if w["start"] >= clip_start - 0.01 and w["end"] <= clip_end + 0.01]
    cuts = []
    i = 1
    while i < len(inside) - 1:
        if inside[i].get("filler") != "discourse":
            i += 1
            continue
        j = i
        pair = " ".join(norm(w["text"]) for w in inside[i:i + 2])
        if i + 1 < len(inside) - 1 and inside[i + 1].get("filler") == "discourse" and pair in CUTTABLE_DISCOURSE:
            j = i + 1  # "you know", "i mean": both words
        phrase = " ".join(norm(w["text"]) for w in inside[i:j + 1])
        prev, nxt = inside[i - 1], inside[j + 1]
        apart_before = (inside[i]["start"] - prev["end"] >= before_s
                        or prev["text"].rstrip().endswith((".", "?", "!", "۔", "؟", "।", ",", "،")))
        apart_after = nxt["start"] - inside[j]["end"] >= after_s or inside[j]["text"].rstrip().endswith((",", "،"))
        if phrase in CUTTABLE_DISCOURSE and apart_before and apart_after:
            a = max(prev["end"] + 0.01, inside[i]["start"] - pad_s)
            b = min(nxt["start"] - 0.01, inside[j]["end"] + pad_s)
            if b - a >= 0.12:
                cuts.append((round(a, 3), round(b, 3)))
        i = j + 1
    return cuts


def plan_edits(clip_start: float, clip_end: float, silences: list[tuple[float, float]], words: list[dict], *,
               remove_silences: bool = True, min_silence_s: float = 0.7, keep_pad_s: float = 0.15,
               remove_fillers: bool = True, remove_hesitations: bool = False, wav: Path | None = None,
               min_piece_s: float = 0.8, remove_discourse: bool = False, **options) -> EditPlan:
    """Keep everything except internal pauses longer than ``min_silence_s`` and filler asides
    (and, when ``remove_hesitations`` is on, single "um"/"uh" words).

    With the source's speech audio (``wav``) every cut is re-checked on the waveform first
    (:func:`.cutpoints.refine`): ends move off words into real quiet, and a cut with no clean
    place to land is skipped. Kept pieces shorter than ``min_piece_s`` are then tidied
    (:func:`.cutpoints.tidy_pieces`) so the picture never stutters."""
    keep = [(clip_start, clip_end)]
    removed = 0.0
    notes: list[str] = []
    filler_cuts = _filler_sentence_cuts(words, clip_start, clip_end) if remove_fillers else []
    hesitation_cuts = _hesitation_cuts(words, clip_start, clip_end) if remove_hesitations else []
    # 0.8: with filler cutting on, also "matlab", "yaani", "acha", "you know" said on their own.
    if remove_hesitations and remove_discourse:
        hesitation_cuts = sorted(hesitation_cuts + _discourse_cuts(words, clip_start, clip_end))
    filler_cuts = filler_cuts + hesitation_cuts
    if remove_silences or filler_cuts:
        speech = [(w["start"], w["end"]) for w in words if w["end"] > clip_start and w["start"] < clip_end]
        cuts: list[tuple[float, float, str]] = []
        for a, b in (silences if remove_silences else []):
            a, b = max(a, clip_start + 0.3), min(b, clip_end - 0.3)
            if b - a < min_silence_s:
                continue
            ca, cb = a + keep_pad_s, b - keep_pad_s
            # Never cut into a word (silence detection is energy based).
            if any(ws < cb and we > ca for ws, we in speech):
                continue
            if cb - ca > 0.2:
                cuts.append((ca, cb, "pause"))
        cuts += [(a, b, "speech") for a, b in filler_cuts]
        # Merge overlapping cuts (a filler sentence usually sits between two pauses); a cut that
        # removes words is a "speech" cut.
        merged: list[tuple[float, float, str]] = []
        for ca, cb, kind in sorted(cuts):
            if merged and ca <= merged[-1][1] + 0.05:
                pa, pb, pkind = merged[-1]
                merged[-1] = (pa, max(pb, cb), "speech" if "speech" in (pkind, kind) else "pause")
            else:
                merged.append((ca, cb, kind))
        spans = [(a, b) for a, b, _ in merged]
        if wav is not None and spans:
            spans, report = cutpoints.refine(wav, spans, kinds=[k for _, _, k in merged])
            if report["moved"] or report["dropped"]:
                notes.append(f"checked {report['checked']} cut(s) on the waveform: {report['moved']} moved off words, "
                             f"{report['dropped']} skipped (no clean place to cut)")
        if spans:
            keep = []
            cursor = clip_start
            for ca, cb in sorted(spans):
                if ca > cursor:
                    keep.append((round(cursor, 3), round(ca, 3)))
                cursor = max(cursor, cb)
            if clip_end > cursor:
                keep.append((round(cursor, 3), round(clip_end, 3)))
            keep, tidy = cutpoints.tidy_pieces(keep, words, min_piece_s=min_piece_s)
            if tidy["joined"] or tidy["dropped"]:
                notes.append(f"tidied short pieces: {tidy['joined']} joined to a neighbour (pause kept), "
                             f"{tidy['dropped']} without speech removed")
            removed = (clip_end - clip_start) - sum(b - a for a, b in keep)
            done = len(keep) - 1 + (keep[0][0] > clip_start + 0.01) + (keep[-1][1] < clip_end - 0.01)
            notes.append(f"removed {done} pause(s)/aside(s), {removed:.1f}s total"
                         + (f" incl. {len(filler_cuts) - len(hesitation_cuts)} filler aside(s)"
                            if len(filler_cuts) > len(hesitation_cuts) else "")
                         + (f" and {len(hesitation_cuts)} um/uh" if hesitation_cuts else ""))
    return EditPlan(clip_start=clip_start, clip_end=clip_end, keep=keep, removed_silence_s=round(removed, 2), notes=notes,
                    **options)


#: Timeline roles whose pauses are part of the edit (comedic timing): never shortened.
KEEP_TIMING_ROLES = ("punchline", "reaction")


def plan_timeline(segments: list[dict], silences: list[tuple[float, float]], words: list[dict], *,
                  remove_silences: bool = True, min_silence_s: float = 0.7, remove_hesitations: bool = False,
                  wav: Path | None = None, min_piece_s: float = 0.8, remove_discourse: bool = False,
                  **options) -> EditPlan:
    """An edit plan for an editorial timeline: source segments in PLAY order (a cold open may come
    from later in the source). Each segment gets the usual clean-up of long pauses and filler
    asides — except punchlines and reactions, whose pauses are the timing of the joke."""
    keep: list[tuple[float, float]] = []
    removed = 0.0
    notes: list[str] = []
    for seg in segments:
        a, b = float(seg["start_s"]), float(seg["end_s"])
        timing = seg.get("role") in KEEP_TIMING_ROLES
        sub = plan_edits(a, b, silences, words, remove_silences=remove_silences and not timing,
                         min_silence_s=min_silence_s, remove_fillers=not timing,
                         remove_hesitations=remove_hesitations and not timing, wav=wav, min_piece_s=min_piece_s,
                         remove_discourse=remove_discourse)
        keep += sub.keep
        removed += sub.removed_silence_s
        notes += [f"{seg.get('role', 'segment')}: {n}" for n in sub.notes]
    if len(segments) > 1:
        notes.insert(0, f"editorial timeline: {len(segments)} segments in play order")
    return EditPlan(clip_start=min(float(s["start_s"]) for s in segments),
                    clip_end=max(float(s["end_s"]) for s in segments), keep=keep,
                    removed_silence_s=round(removed, 2), notes=notes, **options)


def remap_words(words: list[dict], keep: list[tuple[float, float]]) -> list[Word]:
    """Map source-time words onto the edited output timeline."""
    out: list[Word] = []
    offset = 0.0
    for a, b in keep:
        for w in words:
            if w["start"] >= a - 0.05 and w["end"] <= b + 0.05:
                out.append(Word(text=w["text"], start=round(offset + max(0.0, w["start"] - a), 3),
                                end=round(offset + min(b, w["end"]) - a, 3), speaker=w.get("speaker")))
        offset += b - a
    return out


def needs_faces(info, aspect: str) -> bool:
    """Whether framing ``aspect`` from a picture of this shape looks for faces (a source already
    in the output's shape is centre-cropped)."""
    out_w, out_h = RATIOS[aspect]
    return bool(info and info.width and info.height) and abs(info.width / info.height - out_w / out_h) >= 0.02


def crop_path_for(mezzanine: Path, plan: EditPlan, *, has_video: bool, transcript=None, look=None,
                  info=None, steady=None) -> CropPath:
    """``look``: what one read of the clip found (clipscan.Look), used instead of reading the video
    again; ``info``: the video's probe, when the caller has it; ``steady``: the clip's stabilization
    (stabilize.Stabilization): the faces the read found are moved as their frames will be."""
    out_w, out_h = RATIOS[plan.aspect]
    info = info or ffmpeg_tools.probe(mezzanine)
    duration = plan.clip_end - plan.clip_start
    if not has_video:
        return CropPath(source_width=out_w, source_height=out_h,
                        segments=[CropSegment(0.0, duration, out_w, out_h, fit=False)])
    src_ratio = (info.width or 1) / (info.height or 1)
    if split_layout(plan) is not None:
        # Split-screen crops each person itself; one plain segment only splits the pieces.
        return CropPath(source_width=info.width, source_height=info.height,
                        segments=[CropSegment(0.0, duration, info.width, info.height)])
    if abs(src_ratio - out_w / out_h) < 0.02:
        return centre_crop(info.width, info.height, duration, aspect_w=out_w, aspect_h=out_h)
    aw, ah = (9, 16) if plan.aspect == "9:16" else (1, 1) if plan.aspect == "1:1" else (16, 9)
    found = look.observations() if look is not None else None
    if found is not None and steady is not None:
        found = steady.steady_faces(found, plan.clip_start)
    try:
        path = build_crop_path(mezzanine, start_s=plan.clip_start, end_s=plan.clip_end, transcript=transcript,
                               config=ReframeConfig(aspect_w=aw, aspect_h=ah,
                                                    sample_fps=(look.sample_fps or 4.0) if found is not None else 4.0,
                                                    min_presence=MIN_FACE_PRESENCE if found is not None else 0.0,
                                                    rejoin_gap_s=FACE_REJOIN_GAP_S if found is not None else 0.0),
                               info=info,
                               observations=found,
                               shots=look.shots if found is not None and look.cuts is not None else None)
    except Exception as exc:  # noqa: BLE001 - reframing must never block a render
        log.warning("Reframing failed (%s); using centre crop", exc)
        plan.notes.append("face-aware reframing unavailable; centre crop used")
        path = centre_crop(info.width, info.height, duration, aspect_w=aw, aspect_h=ah)
    _protect_offscreen_content(mezzanine, path, plan, look=look, info=info)
    apply_framing(path, plan)
    return path


#: Framing from one read of the clip (clipscan.py): a face must be seen in this share of a shot's frames,
#: and for about a second (reframe._segments_for_shot), to be framed. In our tests real people were seen
#: in 40-100% of their shots' frames (40%: the second person of a two-shot); stray "faces" (a hand,
#: food, the badge on a butter pack) in at most 16% of a shot, or in 3 frames of a 2-second shot.
#: Counting every sighting (as 0.7 does) let such strays decide the framing of cut-away shots
#: (docs/TEST_RESULTS.md, 0.8.0).
MIN_FACE_PRESENCE = 0.2
#: Framing from one read: a face gone for up to this long (looking away, a hand in front) that comes back
#: in the same place is the same person. 0.7 ended a track after 0.8 s, so one speaker could become
#: "two people" in one spot; a shot with two people who move further apart than the crop is shown
#: whole and small, which happened to a single speaker in our tests (docs/TEST_RESULTS.md, 0.8.0).
FACE_REJOIN_GAP_S = 2.0

#: "auto" framing: a source this close to square (width / height) is shown through a wider window …
SQUARE_RATIO_MAX = 1.3
#: … and so is a close-up whose face would be wider than this share of the 9:16 window.
CLOSE_UP_FACE_SHARE = 0.6
#: The wider window (width / height) for 9:16 output: 4:5, the shape Reels shows feed posts in.
WIDE_WINDOW_RATIO = 4 / 5


def apply_framing(path: CropPath, plan: EditPlan) -> None:
    """``plan.framing`` for 9:16 output. A full-height 9:16 window of a square video (or of a
    close-up) is a narrow slice blown up 1.8x: the person fills the screen, soft. "auto" shows
    such shots through a 4:5 window over a blurred fill instead (the person keeps their place in
    the window); "fit" shows every shot whole over the blurred fill; "fill" crops as before."""
    if plan.aspect != "9:16" or plan.framing not in ("auto", "fit"):
        return
    src_w, src_h = path.source_width, path.source_height
    widened = 0
    for seg in path.segments:
        if seg.fit:
            continue
        if plan.framing == "fit":
            seg.fit, seg.width, seg.height = True, src_w, src_h
            seg.keyframes = [CropKeyframe(t=seg.start_s, x=0.0, y=0.0)]
            widened += 1
            continue
        square = src_w / max(1, src_h) <= SQUARE_RATIO_MAX
        close_up = seg.subject_width > CLOSE_UP_FACE_SHARE * seg.width
        new_w = min(src_w, int(seg.height * WIDE_WINDOW_RATIO) // 2 * 2)
        if not (square or close_up) or new_w <= seg.width:
            continue
        shift = (new_w - seg.width) / 2
        seg.keyframes = [CropKeyframe(t=k.t, x=max(0.0, min(src_w - new_w, k.x - shift)), y=k.y) for k in seg.keyframes]
        seg.width, seg.fit = new_w, True
        widened += 1
    if widened:
        plan.notes.append(f"framing ({plan.framing}): {widened} shot(s) shown "
                          + ("whole" if plan.framing == "fit" else "through a wider 4:5 window")
                          + " over a blurred fill so the person is not over-zoomed")


def _edge_columns(mezzanine: Path, t: float, info=None):
    """Edge pixels per column of the frame at ``t``, 640 px wide (the 0.7 way: one decode per frame)."""
    import cv2

    frames = list(ffmpeg_tools.sample_frames(mezzanine, fps=1, width=640, start_s=t, end_s=t + 0.9, info=info))
    if not frames:
        return None
    gray = cv2.cvtColor(frames[0][1], cv2.COLOR_RGB2GRAY)
    return (cv2.Canny(gray, 80, 160) > 0).sum(axis=0)


def _protect_offscreen_content(mezzanine: Path, path: CropPath, plan: EditPlan, *, threshold: float = 0.3,
                               look=None, info=None) -> None:
    """Switch no-face shots to the blurred 'fit' layout when cropping would cut text or graphics.

    Centre-cropping a slide, screen recording or title card to 9:16 slices its
    content. For shots without a tracked face we compare edge density outside
    the crop window with the whole frame; if a meaningful share of the detail
    lies outside, the whole frame is kept over a blurred fill instead. The edges
    come from the one read of the clip (``look``) when there is one.
    """
    import numpy as np

    from ..vendor.autoclip.reframe.croppath import Strategy

    for seg in path.segments:
        if seg.fit or seg.strategy != Strategy.GENERAL or seg.duration_s < 0.5:
            continue
        times = [plan.clip_start + seg.start_s + seg.duration_s * f for f in (0.25, 0.5, 0.75)]
        outside_share = []
        for t in times:
            # A moment the one read did not cover (between far-apart parts of a timeline) is read here.
            columns = look.edge_columns(t) if look is not None else None
            if columns is None:
                columns = _edge_columns(mezzanine, t, info)
            if columns is None:
                continue
            scale = len(columns) / path.source_width
            x0 = int((seg.keyframes[0].x if seg.keyframes else (path.source_width - seg.width) / 2) * scale)
            x1 = int(x0 + seg.width * scale)
            total = columns.sum()
            if total < 500:  # flat frame: nothing to protect
                continue
            inside = columns[max(0, x0):min(len(columns), x1)].sum()
            outside_share.append(1 - inside / total)
        if outside_share and float(np.median(outside_share)) >= threshold:
            seg.fit, seg.width, seg.height = True, path.source_width, path.source_height
            seg.keyframes = [CropKeyframe(t=seg.start_s, x=0.0, y=0.0)]
            plan.notes.append(f"kept full frame for a {seg.duration_s:.1f}s shot with text/graphics outside the crop")


def _pieces(plan: EditPlan, path: CropPath) -> list[tuple[float, float, CropSegment]]:
    pieces = []
    for a, b in plan.keep:
        ra, rb = a - plan.clip_start, b - plan.clip_start
        for seg in path.segments:
            pa, pb = max(ra, seg.start_s), min(rb, seg.end_s)
            if pb - pa > 0.05:
                pieces.append((round(pa, 4), round(pb, 4), seg))
    return pieces


def punch_flags(plan: EditPlan, pieces: list[tuple[float, float, CropSegment]]) -> list[bool]:
    """Which pieces get the jump-cut punch-in (``JUMP_PUNCH_IN``).

    Only a real jump cut — the start of a new kept interval — may change the zoom: a crop-segment
    change inside a kept interval is not a cut, and zooming there looked like the video pushing
    at the viewer. Never during the opening ``PUNCH_SETTLE_S`` seconds, never on an interval
    shorter than ``PUNCH_MIN_PIECE_S`` (a zoom in and straight back out reads as a glitch); an
    eligible cut zooms in when the previous interval was not zoomed, and back out after it."""
    flags = [False] * len(pieces)
    if not plan.punch_in or len(plan.keep) < 2:
        return flags
    zoomed: list[bool] = []
    out_t = 0.0
    for k, (a, b) in enumerate(plan.keep):
        eligible = k > 0 and out_t >= PUNCH_SETTLE_S and b - a >= PUNCH_MIN_PIECE_S
        zoomed.append(eligible and not zoomed[-1])
        out_t += b - a
    for n, (pa, pb, _seg) in enumerate(pieces):
        mid = plan.clip_start + (pa + pb) / 2
        k = next((i for i, (a, b) in enumerate(plan.keep) if a - 0.01 <= mid <= b + 0.01), None)
        flags[n] = bool(k is not None and zoomed[k])
    return flags




def split_layout(plan: EditPlan) -> dict | None:
    layout = plan.layout or None
    return layout if layout and layout.get("kind") == "split" and plan.aspect == "9:16" else None


def split_piece_chain(trim: str, n: int, layout: dict, out_w: int, out_h: int, fps: str | float = FPS) -> list[str]:
    """Two people, one above the other: each half is a face-safe crop of the source frame, with a
    thin divider between them."""
    half = out_h // 2
    top, bottom = layout["top"], layout["bottom"]
    return [
        f"{trim},split=2[sa{n}][sb{n}]",
        f"[sa{n}]crop={top['w']}:{top['h']}:{top['x']}:{top['y']},scale={out_w}:{half}:flags=lanczos,setsar=1[st{n}]",
        (f"[sb{n}]crop={bottom['w']}:{bottom['h']}:{bottom['x']}:{bottom['y']},scale={out_w}:{out_h - half}:flags=lanczos,"
        f"setsar=1[sbo{n}]"),
        (f"[st{n}][sbo{n}]vstack=inputs=2,drawbox=x=0:y={half - 3}:w={out_w}:h=6:color=black@0.85:t=fill,"
        f"setsar=1,format=yuv420p,fps={fps}[v{n}]"),
    ]


def motion_chain(parts: list[str], current: str, effects: list[dict], out_w: int, out_h: int, total: float, *,
                 fps: float = FPS) -> str:
    """Eased zooms (visual.motion): for each effect a zoomed copy of its frames is laid over the
    edit while it runs. The zoom curve is analytic (smooth by construction) and drawn with
    sub-pixel precision by the ``perspective`` filter, centred on the effect's focus point."""
    from ..visual import motion as vmotion
    from ..visual.contracts import MotionEffect

    for n, raw in enumerate(effects):
        e = MotionEffect(**raw)
        a, b = max(0.0, e.start), min(total, e.end)
        if b - a < 0.2:
            continue
        parts.append(f"{current}split=2[mb{n}][ms{n}]")
        parts.append(f"[ms{n}]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS+{a:.3f}/TB,"
                     f"{vmotion.perspective_filter(e, fps=fps, offset_s=a)},setsar=1[mz{n}]")
        parts.append(f"[mb{n}][mz{n}]overlay=0:0:eof_action=pass:enable='between(t,{a:.3f},{b:.3f})'[mo{n}]")
        current = f"[mo{n}]"
    return current


def broll_chain(parts: list[str], current: str, placements: list[dict], indices: list[int], out_w: int,
                out_h: int, *, fps: str | float = FPS, filters: list[str] | None = None) -> str:
    """B-roll cutaways over the edit (the dialogue audio is untouched): each library clip is
    scaled to cover the frame, retimed to its slot and shown only during it. ``filters``: each clip's
    conversion to standard colour ("" when it needs none)."""
    for n, (raw, index) in enumerate(zip(placements, indices, strict=True)):
        a, b = float(raw["start"]), float(raw["end"])
        convert = filters[n] if filters and n < len(filters) and filters[n] else ""
        parts.append(f"[{index}:v]{convert + ',' if convert else ''}"
                     f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase:flags=lanczos,"
                     f"crop={out_w}:{out_h},setsar=1,fps={fps},format=yuv420p,setpts=PTS-STARTPTS+{a:.3f}/TB[br{n}]")
        parts.append(f"{current}[br{n}]overlay=0:0:eof_action=pass:enable='between(t,{a:.3f},{b:.3f})'[bo{n}]")
        current = f"[bo{n}]"
    return current


def _smooth_crop(plan: EditPlan, segment: CropSegment, path: CropPath, interpolate: bool) -> str | None:
    """The sub-pixel crop of a moving shot (media/smooth_camera.py), or ``None`` for the classic crop:
    smooth camera off, a still shot, a motion-interpolated render (frames are counted after the crop
    there), or an FFmpeg on which the self-test did not line up."""
    if not plan.smooth_camera or interpolate or segment.is_static:
        return None
    from . import smooth_camera

    offset = smooth_camera.perspective_frame_offset()
    if offset is None:
        return None
    return smooth_camera.smooth_crop_filter(segment, fps=plan.fps, source_width=path.source_width,
                                            source_height=path.source_height, frame_offset=offset)


def build_filtergraph(plan: EditPlan, path: CropPath, *, has_video: bool, has_audio: bool, subtitle_name: str | None,
                      watermark_index: int | None, music_index: int | None,
                      still_at: float | None = None, broll_indices: list[int] | None = None,
                      source_fps: float | None = None, colour_filter: str | None = None,
                      broll_filters: list[str] | None = None, stabilize: str | None = None,
                      audio_index: int = 0, voice: str | None = None, loudness: str | None = None) -> tuple[str, str]:
    """Build the filter graph. With ``still_at`` a caption- and watermark-free frame of the
    reframed edit is also exposed as ``[still]`` (used for thumbnails). ``source_fps`` is the
    mezzanine's frame rate (motion interpolation only applies above it). ``colour_filter`` converts the
    mezzanine's picture to standard colour, ``broll_filters`` each B-roll file's (media/colour.py).
    ``stabilize``: the vidstabtransform filter (media/stabilize.py), run once on every frame of the clip
    before it is cut into pieces (vid.stab counts the frames it gets). The sound: from input
    ``audio_index`` (the cleaned speech, media/denoise.py, timed like input 0), through ``voice`` (the
    de-esser) and the loudness filter ``loudness`` (media/loudness.py; default: one pass), see finish_audio."""
    out_w, out_h = RATIOS[plan.aspect]
    fps = _rate(plan.fps)
    pieces = _pieces(plan, path)
    punched = punch_flags(plan, pieces)
    # Frame rate first, so crop moves are computed for every output frame. Above the source's
    # rate with ``interpolate``, new in-between frames are made from the motion instead (per
    # piece, so nothing is ever interpolated across a cut).
    interpolate = bool(plan.interpolate and source_fps and plan.fps > source_fps + 0.5)
    rate = f"minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1" if interpolate else f"fps={fps}"
    parts: list[str] = []
    vlabels, alabels = [], []
    total = sum(pb - pa for pa, pb, _ in pieces)
    steady = bool(has_video and stabilize and pieces)
    if steady:
        head = f"[0:v]{colour_filter + ',' if colour_filter else ''}{stabilize}"
        parts.append(f"{head}[sv0]" if len(pieces) == 1
                     else f"{head},split={len(pieces)}" + "".join(f"[sv{n}]" for n in range(len(pieces))))
        colour_filter = None  # converted once, before stabilizing
    for n, (pa, pb, seg) in enumerate(pieces):
        if has_video:
            trim = (f"[{f'sv{n}' if steady else '0:v'}]trim=start={pa:.4f}:end={pb:.4f},setpts=PTS-STARTPTS"
                    + (f",{colour_filter}" if colour_filter else ""))
            if split_layout(plan) is not None:  # the layout replaces single-subject framing
                parts += split_piece_chain(f"{trim},{rate}", n, split_layout(plan), out_w, out_h, fps)
            elif seg.fit:
                # The whole frame — or, for "auto" framing of square and close-up shots, a wider
                # window of it — over a blurred fill.
                window = ""
                if seg.width < path.source_width or seg.height < path.source_height:
                    piece_seg = CropSegment(start_s=pa, end_s=pb, width=seg.width, height=seg.height,
                                            keyframes=seg.keyframes, strategy=seg.strategy)
                    window = f",{segment_crop_filter(piece_seg, relative=True)}"
                parts.append(f"{trim},{rate}{window}[s{n}]")
                sharp = _sharpen(plan, min(out_w / seg.width, out_h / seg.height))
                parts += [
                    f"[s{n}]split=2[fb{n}][ff{n}]",
                    f"[fb{n}]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},boxblur=24:2[bg{n}]",
                    f"[ff{n}]scale={out_w}:{out_h}:force_original_aspect_ratio=decrease:flags=lanczos{sharp}[fg{n}]",
                    f"[bg{n}][fg{n}]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v{n}]",
                ]
            else:
                piece_seg = CropSegment(start_s=pa, end_s=pb, width=seg.width, height=seg.height,
                                        keyframes=seg.keyframes, strategy=seg.strategy, zoom=seg.zoom)
                chain = [_smooth_crop(plan, piece_seg, path, interpolate) or segment_crop_filter(piece_seg, relative=True)]
                chain = [rate, *chain] if not interpolate else [*chain, rate]
                if punched[n]:
                    chain.append(f"crop=iw/{JUMP_PUNCH_IN}:ih/{JUMP_PUNCH_IN}:(iw-ow)/2:(ih-oh)/2")
                enlarged = out_h / max(1, seg.height) * (JUMP_PUNCH_IN if punched[n] else 1.0)
                chain += [f"scale={out_w}:{out_h}:flags=lanczos{_sharpen(plan, enlarged)}", "setsar=1", "format=yuv420p"]
                parts.append(f"{trim},{','.join(chain)}[v{n}]")
            vlabels.append(f"[v{n}]")
        if has_audio:
            parts.append(audio_piece(n, pa, pb, audio_index))
            alabels.append(f"[a{n}]")
    if not has_video:
        # Audiogram for audio-only sources: brand background + waveform.
        parts.append(f"color=c=0x101820:s={out_w}x{out_h}:r={fps}:d={total:.3f}[bgc]")
        parts.append(f"{''.join(alabels)}concat=n={len(alabels)}:v=0:a=1,asplit=2[acat][awave]")
        parts.append(f"[awave]showwaves=s={out_w}x{out_h // 4}:mode=cline:colors=0xFFD400:rate={fps}[wave]")
        parts.append("[bgc][wave]overlay=0:(H-h)/2,format=yuv420p[vcat]")
    else:
        if len(vlabels) == 1:
            parts.append(f"{vlabels[0]}null[vcat]")
        else:
            parts.append(f"{''.join(vlabels)}concat=n={len(vlabels)}:v=1:a=0[vcat]")
        if has_audio:
            if len(alabels) == 1:
                parts.append(f"{alabels[0]}anull[acat]")
            else:
                parts.append(f"{''.join(alabels)}concat=n={len(alabels)}:v=0:a=1[acat]")
    current = "[vcat]"
    if has_video:
        for n, (za, zb) in enumerate(plan.zoom_windows):
            za, zb = max(0.0, za), min(total, zb)
            if zb - za < 0.2:
                continue
            # A punch-in for this window only: a zoomed copy of these frames laid over the edit.
            parts.append(f"{current}split=2[zb{n}][zs{n}]")
            parts.append(f"[zs{n}]trim=start={za:.3f}:end={zb:.3f},setpts=PTS-STARTPTS+{za:.3f}/TB,"
                         f"crop=iw/{PUNCH_IN}:ih/{PUNCH_IN}:(iw-ow)/2:(ih-oh)/2,scale={out_w}:{out_h}:flags=lanczos,setsar=1[zz{n}]")
            parts.append(f"[zb{n}][zz{n}]overlay=0:0:eof_action=pass:enable='between(t,{za:.3f},{zb:.3f})'[zo{n}]")
            current = f"[zo{n}]"
    if has_video and plan.motion:
        current = motion_chain(parts, current, plan.motion, out_w, out_h, total, fps=plan.fps)
    if still_at is not None:
        t0 = max(0.0, min(still_at, total - 0.25))
        parts.append(f"{current}split=2[vmain][vstill]")
        parts.append(f"[vstill]trim=start={t0:.3f}:duration=0.2,setpts=PTS-STARTPTS[still]")
        current = "[vmain]"
    if has_video and broll_indices:
        current = broll_chain(parts, current, plan.broll, broll_indices, out_w, out_h, fps=fps, filters=broll_filters)
    fade_out_at = max(0.0, total - plan.fade_s - 0.05)
    fades = ([f"fade=t=in:st=0:d={plan.fade_s}"] if plan.fade_in else []) + \
        ([f"fade=t=out:st={fade_out_at:.3f}:d={plan.fade_s}"] if plan.fade_out else [])
    parts.append(f"{current}{','.join(fades) or 'null'}[vfade]")
    current = "[vfade]"
    if watermark_index is not None:
        margin = 40
        x = {"top_left": f"{margin}", "bottom_left": f"{margin}"}.get(plan.watermark_position, f"W-w-{margin}")
        y = {"bottom_left": f"H-h-{margin}", "bottom_right": f"H-h-{margin}"}.get(plan.watermark_position, f"{margin}")
        parts.append(f"[{watermark_index}:v]scale={int(out_w * 0.14)}:-1,format=rgba,colorchannelmixer=aa=0.85[wm]")
        parts.append(f"{current}[wm]overlay={x}:{y}[vwm]")
        current = "[vwm]"
    if subtitle_name:
        parts.append(f"{current}ass=filename={subtitle_name}:fontsdir=fonts[vout]")
    else:
        parts.append(f"{current}null[vout]")
    audio_out = ""
    if has_audio:
        audio_out = finish_audio(parts, plan, "[acat]", music_index=music_index, total=total, voice=voice,
                                 loudness=loudness)
    return ";".join(parts), audio_out


def _sharpen(plan: EditPlan, enlarged: float) -> str:
    """",<sharpening>" after a picture enlarged ``enlarged`` times, when picture finishing is on (media/finish.py)."""
    sharp = finishlib.sharpen_filter(enlarged) if plan.finish_picture else None
    return f",{sharp}" if sharp else ""


def audio_piece(n: int, pa: float, pb: float, audio_index: int = 0) -> str:
    """One kept piece of the sound (``[a{n}]``), with 20 ms fades so cuts don't click."""
    dur = pb - pa
    fade = min(0.02, dur / 4)
    return (f"[{audio_index}:a]atrim=start={pa:.4f}:end={pb:.4f},asetpts=PTS-STARTPTS,"
            f"aformat=sample_rates=48000:channel_layouts=stereo,"
            f"afade=t=in:d={fade:.3f},afade=t=out:st={max(0.0, dur - fade):.3f}:d={fade:.3f}[a{n}]")


def finish_audio(parts: list[str], plan: EditPlan, speech: str, *, music_index: int | None, total: float,
                 voice: str | None = None, loudness: str | None = None, label: str = "aout") -> str:
    """The speech's chain after the pieces are joined: ``voice`` (the de-esser), music ducked under the
    speech, then loudness (``loudness``, default one pass) and the output format. Returns ``[label]``."""
    if voice:
        parts.append(f"{speech}{voice}[avoice]")
        speech = "[avoice]"
    if music_index is not None:
        parts.append(f"{speech}asplit=2[sp1][sp2]")
        parts.append(f"[{music_index}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={plan.music_db}dB,"
                     f"atrim=0:{total:.3f}[mus]")
        parts.append("[mus][sp1]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[duck]")
        parts.append("[sp2][duck]amix=inputs=2:normalize=0:duration=first[mix]")
        speech = "[mix]"
    # loudnorm leaves the channel layout open; FFmpeg 6.0 (the Windows build) then can't pick one
    # for the AAC encoder when it re-initialises the graph mid-render ("Cannot select channel
    # layout … format_out"). Naming the output format makes every FFmpeg version agree.
    parts.append(f"{speech}{loudness or loudnesslib.one_pass(plan.loudness_lufs, plan.true_peak)},aresample=48000,"
                 f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[{label}]")
    return f"[{label}]"


def audio_graph(plan: EditPlan, pieces: list, *, audio_index: int = 0, music_index: int | None = None,
                voice: str | None = None, loudness: str | None = None) -> str:
    """The render's sound alone (the same pieces, de-esser and music), for measuring it: output ``[aout]``."""
    parts = [audio_piece(n, pa, pb, audio_index) for n, (pa, pb, _seg) in enumerate(pieces)]
    if len(parts) == 1:
        parts.append("[a0]anull[acat]")
    else:
        parts.append("".join(f"[a{n}]" for n in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[acat]")
    finish_audio(parts, plan, "[acat]", music_index=music_index, total=sum(pb - pa for pa, pb, _ in pieces),
                 voice=voice, loudness=loudness)
    return ";".join(parts)


HOOK_STYLE = "TextHook"


def wrap_hook(text: str, max_lines: int = 3) -> list[str]:
    """Balanced lines for the text hook: the narrowest wrap that fits in ``max_lines``; every word kept."""
    words = text.split()
    longest = max((len(w) for w in words), default=1)
    for max_chars in range(max(10, longest), 40):
        lines: list[str] = []
        for word in words:
            if lines and len(lines[-1]) + 1 + len(word) <= max_chars:
                lines[-1] += " " + word
            else:
                lines.append(word)
        if len(lines) <= max_lines:
            return lines
    return [" ".join(words)]


def add_text_hook(ass_path: Path, text: str, seconds: float, *, width: int, height: int, accent: str,
                  y_ratio: float = 0.42) -> Path:
    """Add the frame-one text hook to the clip's .ass file (created if captions are off): big,
    white on a heavy black outline, centred in the middle third, visible from the very first frame."""
    # One or two words are the thumbnail on Shorts: much bigger than a sentence-long hook.
    size = 0.11 if len(text.split()) <= 2 else 0.075
    return add_overlay_text(ass_path, text, 0.0, seconds, width=width, height=height, accent=accent, y_ratio=y_ratio,
                            max_size_ratio=size)


def add_overlay_text(ass_path: Path, text: str, start_s: float, seconds: float, *, width: int, height: int,
                     accent: str, y_ratio: float = 0.42, fade_in_ms: int = 0, max_size_ratio: float = 0.075) -> Path:
    """Bold on-screen text (text hook, re-hook) in the middle third, above the caption zone."""
    import pysubs2

    subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path.exists() else pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    lines = wrap_hook(text)
    style = pysubs2.SSAStyle()
    from .speech import font_for

    style.fontname = (font_for(text) or ("Anton", ""))[0]
    longest = max(len(line) for line in lines)
    # Anton capitals are about half an em wide: fit the longest line into 86 % of the width.
    style.fontsize = round(min(height * max_size_ratio, width * 0.86 / (longest * 0.5)))
    style.primarycolor = vcaptions.hex_to_ass("#FFFFFF")
    style.secondarycolor = vcaptions.hex_to_ass(accent)
    style.outlinecolor = vcaptions.hex_to_ass("#000000")
    style.backcolor = vcaptions.hex_to_ass("#000000", alpha=120)
    style.bold = True
    style.outline = round(height / 1920 * 9 * max(1.0, style.fontsize / (height * 0.075)), 1)
    style.shadow = round(height / 1920 * 4, 1)
    style.alignment = pysubs2.Alignment.MIDDLE_CENTER
    if style.fontname == "Noto Naskh Arabic":
        style.encoding = -1  # libass: detect the base direction (Urdu reads right to left)
    # One style per size (the text hook and a re-hook line can differ).
    name = f"{HOOK_STYLE}{style.fontsize}"
    subs.styles[name] = style
    # Middle third, and the whole block above the captions (which start about 68 % down).
    half_block = len(lines) * style.fontsize * 1.2 / 2
    y = max(0.36 * height, min(0.62 * height, y_ratio * height, 0.68 * height - half_block))
    body = r"\N".join(lines)
    fade = f"\\fad({fade_in_ms},180)"
    subs.events.append(pysubs2.SSAEvent(start=pysubs2.make_time(s=start_s), end=pysubs2.make_time(s=start_s + seconds),
                                        style=name, layer=10, text=f"{{\\pos({width // 2},{round(y)}){fade}}}{body}"))
    subs.save(str(ass_path), encoding="utf-8")
    return ass_path


def set_rtl(ass_path: Path) -> None:
    """Let libass pick the base direction from the text (ASS Encoding -1): without it an Urdu line
    is laid out left to right and reads backwards."""
    import pysubs2

    subs = pysubs2.load(str(ass_path), encoding="utf-8")
    for style in subs.styles.values():
        style.encoding = -1
    subs.save(str(ass_path), encoding="utf-8")


def caption_style_for(plan: EditPlan, text: str = "") -> vcaptions.CaptionStyle:
    """The preset caption style, with the brand accent colour on the highlighted word. Hindi
    (Devanagari) and Urdu (Arabic script) captions switch to a bundled Noto font that has their
    glyphs; capitals do not exist in those scripts, so all-caps is turned off."""
    from .speech import font_for

    style = vcaptions.get_style(plan.caption_style)
    if plan.caption_accent and style.accent:  # presets without a highlight stay plain
        style = dataclasses.replace(style, accent=plan.caption_accent)
    script_font = font_for(text) if text else None
    if script_font:
        style = dataclasses.replace(style, font=script_font[0], font_file=script_font[1], all_caps=False)
    return style


def render(mezzanine: Path, plan: EditPlan, words: list[dict], out_path: Path, work_dir: Path, *, has_video: bool,
           has_audio: bool, transcript=None, crop_path: CropPath | None = None, on_progress=None, cancelled=None,
           still_at: float | None = None, still_path: Path | None = None, look=None, info=None) -> dict:
    """Render one clip. Returns the edit decisions actually applied.

    ``still_at``/``still_path`` additionally write one clean frame (no captions or
    watermark) at that output time, from the same FFmpeg pass. ``look``: what one
    read of the clip found (clipscan.Look); ``info``: the video's probe.
    """
    want_still = still_at is not None and still_path is not None
    out_w, out_h = RATIOS[plan.aspect]
    workspace = work_dir / out_path.stem
    workspace.mkdir(parents=True, exist_ok=True)
    stab = None
    if has_video and plan.stabilize:
        # Measured first (from the one read when there is one); stabilized only when it helps.
        stab = stabilizelib.prepare(mezzanine, clip_start=plan.clip_start, clip_end=plan.clip_end, keep=plan.keep,
                                    info=info or ffmpeg_tools.probe(mezzanine), look=look, work_dir=work_dir,
                                    cancelled=cancelled)
    path = crop_path or crop_path_for(mezzanine, plan, has_video=has_video, transcript=transcript, look=look,
                                      info=info, steady=stab if stab is not None and stab.stabilized else None)
    out_words = remap_words(words, plan.keep)
    subtitle_name = None
    cwd = None
    ass_path = None
    power_words: list[str] = []
    if plan.burn_captions and out_words:
        style = caption_style_for(plan, " ".join(w.text for w in out_words))
        if split_layout(plan) is not None:
            # Split-screen: captions sit on the divider, never on either person's face.
            style = dataclasses.replace(style, margin_v_ratio=0.47)
        emphasis = None
        if style.animation in ("kinetic", "highlight"):
            from ..shorts import captions as scaptions

            scores = plan.caption_power or scaptions.power_scores(" ".join(w.text for w in out_words))
            emphasis = scaptions.emphasis(scores)
            for group in vcaptions.group_words(out_words, max_words=style.max_words):
                power_words += [group.words[i].text for i in emphasis([w.text for w in group.words])]
        ass_path = vcaptions.write_ass(workspace / "captions.ass", out_words, style, width=out_w, height=out_h,
                                       emphasis=emphasis)
        if style.font in ("Noto Naskh Arabic",):
            set_rtl(ass_path)
    if plan.hook_text:
        ass_path = add_text_hook(ass_path or workspace / "captions.ass", plan.hook_text, plan.hook_text_s,
                                 width=out_w, height=out_h, accent=plan.caption_accent or "#FFE500",
                                 y_ratio=plan.hook_text_y)
    for overlay in plan.overlays:
        ass_path = add_overlay_text(ass_path or workspace / "captions.ass", overlay["text"], overlay["start"],
                                    overlay["seconds"], width=out_w, height=out_h,
                                    accent=plan.caption_accent or "#FFE500", y_ratio=overlay.get("y", 0.42),
                                    fade_in_ms=120)
    captions_check = None
    if ass_path is not None and plan.auto_qc and plan.aspect == "9:16":
        # Kept clear of the apps' own buttons and text (media/qc.py), before the Short is encoded.
        from . import qc as qclib

        captions_check = qclib.fit_captions(ass_path, width=out_w, height=out_h, duration=plan.output_duration,
                                            cancelled=cancelled)
        for style, done in (captions_check.get("moved") or {}).items():
            what = "On-screen text" if style.startswith(HOOK_STYLE) else "Captions"
            plan.notes.append(f"{what} kept clear of the apps' buttons and text: {', '.join(done)}")
    if ass_path is not None:
        cwd, subtitle_name, _fonts = vff.relative_filter_workspace(ass_path, vcaptions.FONT_DIR)
    # The same frames vid.stab measured (stabilize.input_args), whether or not it is used.
    inputs = stabilizelib.input_args(mezzanine, plan.clip_start, plan.clip_end)
    next_index = 1
    # Clean speech (media/denoise.py): measured first; music, laughter and applause keep the clip's own sound.
    cleaning, held_back, audio_index = None, None, 0
    if has_audio and plan.clean_speech:
        held_back = denoise.held_back_by(plan.audio_events, plan.clip_start, plan.clip_end)
        cleaning = (denoise.Cleaning(False, reason=held_back) if held_back else
                    denoise.prepare(mezzanine, clip_start=plan.clip_start, clip_end=plan.clip_end,
                                    events=plan.audio_events, work_dir=work_dir, cancelled=cancelled))
        if cleaning.applied:
            inputs += ["-i", str(cleaning.path)]
            audio_index = next_index
            next_index += 1
            plan.notes.append(f"Speech cleaned: background noise {cleaning.snr_db:.0f} dB under it, lowered by up to "
                              f"{denoise.ATTEN_LIM_DB:.0f} dB")
        elif cleaning.reason and cleaning.reason.startswith("failed"):
            plan.notes.append("Cleaning the speech failed; the clip keeps its own sound")
    watermark_index = music_index = None
    if plan.watermark and Path(plan.watermark).exists():
        inputs += ["-i", plan.watermark]
        watermark_index = next_index
        next_index += 1
    if plan.music and Path(plan.music).exists() and has_audio:
        inputs += ["-stream_loop", "-1", "-i", plan.music]
        music_index = next_index
        next_index += 1
    broll_indices: list[int] = []
    if has_video:
        usable = [b for b in plan.broll if b.get("path") and Path(b["path"]).exists()]
        if len(usable) != len(plan.broll):
            plan.notes.append(f"{len(plan.broll) - len(usable)} B-roll file(s) missing; skipped")
        plan.broll = usable
        for b in usable:
            inputs += ["-ss", f"{float(b.get('source_offset_s', 0.0)):.3f}",
                       "-t", f"{float(b['end']) - float(b['start']) + 0.1:.3f}", "-i", b["path"]]
            broll_indices.append(next_index)
            next_index += 1
    source_fps = (info or ffmpeg_tools.probe(mezzanine)).fps if has_video and plan.interpolate else None
    colour_filter, colour_tags, broll_filters, converted = None, [], [], None
    if has_video and plan.standard_colour:
        colour_filter, standard, converted = colourlib.to_standard(info or ffmpeg_tools.probe(mezzanine), mezzanine)
        colour_tags = colourlib.BT709_TAGS if standard else []
        if converted:
            plan.notes.append(f"Colours converted to standard BT.709 while rendering ({converted})")
        elif not standard:
            plan.notes.append("The video's colours could not be converted to standard BT.709 (FFmpeg lacks zscale)")
        broll_filters = [colourlib.to_standard(None, Path(b["path"]))[0] or "" for b in plan.broll]
    picture = None
    if has_video and plan.finish_picture:
        # Measured on the picture as it will look (after the colour conversion); applied with it.
        probe = info or ffmpeg_tools.probe(mezzanine)
        full = not colour_tags and finishlib.full_range(probe.color_range, probe.pix_fmt)
        picture = finishlib.measure(mezzanine, plan.keep, colour_filter=colour_filter, full_range=full,
                                    cancelled=cancelled)
        extra = picture.filters()
        if extra:
            colour_filter = f"{colour_filter},{extra}" if colour_filter else extra
            done = ([f"brightened {picture.gain:.2f}x (it was dark)"] if picture.gain else []) + \
                   (["grain cleaned"] if picture.denoise else [])
            plan.notes.append("Picture: " + " and ".join(done))
        if picture.reason:
            plan.notes.append(f"Picture: {picture.reason}, so that step was left out" if picture.measured else
                              f"The picture could not be measured ({picture.reason}); it was left as it is")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if want_still:
        still_path.parent.mkdir(parents=True, exist_ok=True)
    voice, loudness, sound = None, None, {}
    if has_audio and (plan.exact_loudness or (cleaning is not None and not held_back)):
        voice, loudness, sound = _measure_sound(mezzanine, plan, _pieces(plan, path), cleaning=cleaning,
                                                held_back=held_back, music=music_index is not None,
                                                cancelled=cancelled)
    sound["clean_speech"] = cleaning.to_dict() if cleaning is not None else None

    def encode(crop: CropPath, steady: str | None):
        graph, audio_label = build_filtergraph(plan, crop, has_video=has_video, has_audio=has_audio,
                                               subtitle_name=subtitle_name, watermark_index=watermark_index,
                                               music_index=music_index, still_at=still_at if want_still else None,
                                               broll_indices=broll_indices, source_fps=source_fps,
                                               colour_filter=colour_filter, broll_filters=broll_filters,
                                               stabilize=steady, audio_index=audio_index, voice=voice,
                                               loudness=loudness)
        head = [*inputs, "-filter_complex", graph, "-map", "[vout]"]
        if audio_label:
            head += ["-map", audio_label, "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
        # No metadata from the source (a phone's location, its software, chapters): the edit copy can be
        # the original file itself since 0.8.0 (smart_source.py), and a Short must not carry them.
        tail = ["-r", _rate(plan.fps), "-g", str(round(plan.fps * 2)), "-movflags", "+faststart",
                "-map_metadata", "-1", "-map_chapters", "-1", *colour_tags,
                "-t", f"{plan.output_duration + 0.05:.3f}", str(out_path)]
        if want_still:
            tail += ["-map", "[still]", "-frames:v", "1", "-q:v", "2", "-update", "1", str(still_path)]
        # On the graphics card when it works (redone on the processor if it fails there).
        return hardware.run_encode(lambda video: [*head, *video, *tail], run=ffmpeg_tools.run,
                                   kind="short_best" if plan.render_quality == "best" else "short",
                                   duration_s=plan.output_duration, on_progress=on_progress, cancelled=cancelled,
                                   cwd=cwd)

    used = path
    if stab is not None and stab.stabilized:
        # One crop: every window (and the split screen's two) kept clear of the edge vid.stab may leave.
        inset = stab.margin + stabilizelib.SAFETY_PX
        steady_path, stab.zoom = stabilizelib.inset_path(path, inset)
        used = steady_path
        layout = plan.layout
        if split_layout(plan) is not None:
            plan.layout = stabilizelib.inset_layout(layout, path.source_width, path.source_height, inset)
        cwd = cwd or workspace
        try:
            encoder = encode(steady_path, stabilizelib.stage(stab, cwd))
            plan.notes.append(f"Stabilized: shake {stab.shake.level:.2f}% of the picture, about "
                              f"{stab.shake.predicted:.2f}% left; the picture comes {(stab.zoom - 1) * 100:.1f}% closer")
        except ffmpeg_tools.MediaError as exc:
            log.warning("Rendering %s stabilized failed (%s); rendering it without", out_path.name, exc)
            stab.stabilized, stab.reason = False, "failed while rendering"
            plan.layout = layout
            plan.notes.append("Stabilizing failed while rendering; the clip was rendered without it")
            path = crop_path or crop_path_for(mezzanine, plan, has_video=has_video, transcript=transcript, look=look,
                                              info=info)
            used = path
            encoder = encode(path, None)
    else:
        if stab is not None and stab.reason == "this FFmpeg lacks vid.stab":
            plan.notes.append(f"Not stabilized (shake {stab.shake.level:.2f}%): this FFmpeg lacks vid.stab")
        encoder = encode(path, None)
    if cwd is not None:
        shutil.rmtree(cwd, ignore_errors=True)
    return {
        "aspect": plan.aspect,
        "output_size": [out_w, out_h],
        "kept_intervals": plan.keep,
        "removed_silence_s": plan.removed_silence_s,
        "punch_in_cuts": sum(punch_flags(plan, _pieces(plan, path))),
        "fps": plan.fps,
        "frame_interpolation": bool(source_fps and plan.fps > source_fps + 0.5),
        "framing": plan.framing,
        "crop_strategies": sorted({str(s.strategy) for s in path.segments}),
        "crop_segments": len(path.segments),
        "captions_burned": bool(subtitle_name),
        "still": str(still_path) if want_still and still_path.exists() else None,
        "caption_style": plan.caption_style,
        "text_hook": plan.hook_text,
        "overlays": plan.overlays,
        "zoom_windows": plan.zoom_windows,
        "power_words": power_words,
        "motion": plan.motion,
        "layout": split_layout(plan),
        "broll": [{k: v for k, v in b.items() if k != "path"} for b in plan.broll],
        "music": bool(music_index is not None),
        "watermark": bool(watermark_index is not None),
        "loudness_target": plan.loudness_lufs,
        "sound": sound if has_audio else None,
        "colour": {"standard": bool(colour_tags), "converted": converted} if has_video and plan.standard_colour else None,
        "stabilize": stab.to_dict() if stab is not None else None,
        "picture": {**picture.to_dict(), "sharpened": _sharpened(plan, path, out_w, out_h)} if picture is not None else None,
        "encoder": encoder.label if encoder else ("Processor (x264, best quality)" if plan.render_quality == "best"
                                                  else "Processor (x264)"),
        "smooth_camera": bool(plan.smooth_camera and has_video and split_layout(plan) is None and any(
            not s.fit and _smooth_crop(plan, s, path, plan.interpolate) for s in path.segments)),
        "captions_check": captions_check,
        "notes": plan.notes,
        "words": [{"text": w.text, "start": w.start, "end": w.end} for w in out_words],
        # For the automatic check (media/qc.py), not stored: the crop path the Short was made with (inset when
        # stabilized) and the one it was made from.
        "_crop_path": used if has_video else None,
        "_base_crop_path": path if has_video else None,
    }


def _sharpened(plan: EditPlan, path: CropPath, out_w: int, out_h: int) -> bool:
    """Whether any piece of the Short was enlarged enough to be sharpened (media/finish.py)."""
    if not plan.finish_picture or split_layout(plan) is not None:
        return False
    return any(finishlib.sharpen_filter(min(out_w / s.width, out_h / s.height) if s.fit else out_h / max(1, s.height))
               for s in path.segments)


def _measure_sound(mezzanine: Path, plan: EditPlan, pieces: list, *, cleaning, held_back: str | None, music: bool,
                   cancelled=None) -> tuple[str | None, str | None, dict]:
    """The measuring passes before the render (audio only, a second or two): the speech's loudness, so the
    de-esser gets it at the target level, and then the finished sound's, for exact loudness. Returns the
    de-esser chain, the loudness filter and what was done; anything that fails falls back (no de-esser,
    one pass) and says so in the clip's notes."""
    sources = stabilizelib.input_args(mezzanine, plan.clip_start, plan.clip_end)
    audio_index = music_index = None
    if cleaning is not None and cleaning.applied:
        sources += ["-i", str(cleaning.path)]
        audio_index = 1
    if music:
        sources += ["-stream_loop", "-1", "-i", str(plan.music)]
        music_index = 2 if audio_index else 1
    measuring = loudnesslib.first_pass(plan.loudness_lufs, plan.true_peak)
    voice, loudness = None, None
    report: dict = {"de_ess": False, "loudness": {"passes": 1}}
    started = time.perf_counter()
    if cleaning is not None and not held_back and not ffmpeg_tools.has_filters("deesser"):
        plan.notes.append("This FFmpeg has no de-esser; it was left out")
    elif cleaning is not None and not held_back:
        try:
            speech = loudnesslib.measure(sources, audio_graph(plan, pieces, audio_index=audio_index or 0,
                                                              loudness=measuring), "[aout]", cancelled=cancelled)
            if speech is not None:
                voice = denoise.voice_filter(speech["input_i"], plan.loudness_lufs)
                report["de_ess"] = True
        except loudnesslib.MeasureFailed as exc:
            log.warning("Measuring the speech of %s failed (%s); no de-esser", mezzanine.name, exc)
            plan.notes.append("Measuring the speech failed; the de-esser was left out")
    if plan.exact_loudness:
        try:
            measured = loudnesslib.measure(sources, audio_graph(plan, pieces, audio_index=audio_index or 0,
                                                                music_index=music_index, voice=voice,
                                                                loudness=measuring), "[aout]", cancelled=cancelled)
        except loudnesslib.MeasureFailed as exc:
            log.warning("Measuring the loudness of %s failed (%s); one pass", mezzanine.name, exc)
            plan.notes.append("Measuring the loudness failed; it was set in one pass, as before")
            measured = None
        if measured is not None:
            loudness = loudnesslib.second_pass(plan.loudness_lufs, measured, plan.true_peak)
            report["loudness"] = {"passes": 2, "measured_lufs": round(measured["input_i"], 1),
                                  "measured_true_peak": round(measured["input_tp"], 1),
                                  "measured_range": round(measured["input_lra"], 1),
                                  "mode": loudnesslib.mode(plan.loudness_lufs, measured, plan.true_peak)}
    report["measuring_s"] = round(time.perf_counter() - started, 2)
    return voice, loudness, report


def quality_check(path: Path, *, expected_duration: float, aspect: str, loudness_target: float,
                  expected_fps: float | None = None) -> dict:
    """Verify the rendered file meets the platform package requirements."""
    out_w, out_h = RATIOS[aspect]
    report: dict = {"checks": [], "passed": True}

    def check(name: str, ok: bool, detail: str, blocking: bool = True):
        report["checks"].append({"name": name, "ok": ok, "detail": detail, "blocking": blocking})
        if blocking and not ok:
            report["passed"] = False

    try:
        info = ffmpeg_tools.probe(path)
    except ffmpeg_tools.MediaError as exc:
        check("readable", False, str(exc))
        return report
    check("container", path.suffix == ".mp4", "MP4 container")
    check("video_codec", info.video_codec == "h264", f"video codec {info.video_codec}")
    check("audio_codec", info.audio_codec in ("aac", None), f"audio codec {info.audio_codec}")
    check("dimensions", (info.width, info.height) == (out_w, out_h), f"{info.width}x{info.height} (expected {out_w}x{out_h})")
    if expected_fps:
        check("frame_rate", info.fps is not None and abs(info.fps - expected_fps) <= 0.5,
              f"{info.fps:.2f} fps (expected {expected_fps:g})" if info.fps else "unknown fps")
    else:
        check("frame_rate", info.fps is not None and 23 <= info.fps <= 120, f"{info.fps:.2f} fps" if info.fps else "unknown fps")
    if info.fps and info.fps > PLATFORM_MAX_FPS + 0.5:
        check("platform_frame_rate", False, f"{info.fps:.0f} fps: Instagram, TikTok and YouTube Shorts play at most "
              f"{PLATFORM_MAX_FPS} fps, so a {PLATFORM_MAX_FPS} fps copy is uploaded there", blocking=False)
    check("duration", abs(info.duration_s - expected_duration) <= 0.35,
          f"{info.duration_s:.2f}s (expected {expected_duration:.2f}s)")
    check("size_limit", path.stat().st_size < 300 * 1024 * 1024, f"{path.stat().st_size / 1e6:.1f} MB")
    if info.has_audio:
        loud = ffmpeg_tools.measure_loudness(path)
        lufs = loud.get("integrated_lufs")
        check("loudness", lufs is not None and abs(lufs - loudness_target) <= 2.0,
              f"{lufs} LUFS integrated (target {loudness_target})", blocking=False)
        peak = loud.get("true_peak_dbtp")
        check("true_peak", peak is not None and peak <= -0.5, f"true peak {peak} dBTP", blocking=False)
        report["loudness"] = loud
    visual = ffmpeg_tools.detect_black_and_freeze(path, info.duration_s)
    check("black_frames", visual["black_ratio"] < 0.2, f"{visual['black_s']}s black", blocking=False)
    report["visual"] = visual
    report["probe"] = info.to_dict()
    return report
