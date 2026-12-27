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
import itertools
import logging
import math
import re
import shutil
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
from . import cutpoints, ffmpeg_tools, hardware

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
#: Above this many kept pieces the render reads the source once instead of once per piece.
MAX_PIECE_INPUTS = 150
#: 0.7.60 render progress: share of the render's time spent finding the speaker before the encode,
#: and where the encode ends when the words-behind pass follows it (measured, docs/TEST_RESULTS.md).
PROGRESS_PREPARED = 0.18
PROGRESS_ENCODED = 0.86
#: room on the command line for the per-piece inputs (Windows allows 32,767 characters in all)
PIECE_INPUT_CHARS = 16000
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
    #: 0.7.15: move a caption line off the speaker's face (clips.caption_face_aware).
    caption_face_aware: bool = True
    #: 0.8.6: "style", or the owner's own place: low, middle, high (clips.caption_place)
    caption_place: str = "style"
    #: 0.7.15: frame above subtitles already burned into the source (clips.hide_source_subtitles).
    hide_source_subtitles: bool = True
    #: 0.7.15: bring a small, far-away speaker closer (clips.close_framing).
    close_framing: bool = True
    #: 0.7.15: even out the voice before loudnorm, so clips reach the loudness target (VOICE_LEVELER).
    voice_leveling: bool = True
    #: 0.7.15: a light luma-only sharpen after a crop is enlarged (clips.sharpen_upscale, UPSCALE_SHARPEN).
    sharpen_upscale: bool = True
    #: 0.7.15: cut rumble under 80 Hz and gently reduce steady background noise (clips.voice_cleanup).
    voice_cleanup: bool = True
    #: 0.7.15: a thin bar that fills as the clip plays (clips.progress_bar).
    progress_bar: bool = False
    #: 0.7.20: the caption look chosen by the editing style and the owner (font key, text_color,
    #: highlight_color, keyword_color, effect, size, case); see apply_caption_look.
    caption_look: dict = field(default_factory=dict)
    #: 0.7.20: the editing style used (styles.resolve), for the clip's details.
    edit_style: str = ""
    #: 0.7.20: transition where the clip jumps over skipped content: "none", "flash", "dip", "blur", "paparazzi" (0.8.7).
    transition: str = "none"
    #: 0.7.20: a soft synthesized whoosh under each transition (kept for older callers: same as
    #: sfx_level "transitions").
    transition_sound: bool = False
    #: 0.7.20 sound effects (media/sfx.py): "none", "transitions", "soft" (+ hook pop) or "full"
    #: (+ re-hook ding, emphasis impact); their level; the owner's own sounds by effect name.
    sfx_level: str = "none"
    sfx_db: float = -16.0
    sfx_library: dict = field(default_factory=dict)
    #: 0.8.5: every own sound (path, title, tags): the ones whose tags are said play there
    sfx_said: list = field(default_factory=list)
    #: The effects the render placed (filled by build_filtergraph), for the clip's details.
    sfx_used: list = field(default_factory=list)
    #: 0.7.20: big key words behind the speaker (media/behind_text.py), and a soft blur that rises
    #: from the bottom of the frame (draws the eye up to the speaker, and steadies the captions).
    text_behind: bool = False
    #: 0.7.40: "focus" moments: the background blurs (the speaker stays sharp) on the strongest lines.
    focus_blur: bool = False
    focus_look: str = "blur"
    focus_span: str = "moments"
    behind_used: dict = field(default_factory=dict)
    #: the big words' colour: "auto" (against the background) or #RRGGBB
    behind_color: str = "auto"
    bottom_blur: bool = False
    bottom_fade: bool = False
    #: 0.7.20: keyword icons (media/icons.py) and the ones placed, for the clip's details.
    keyword_icons: bool = False
    icons_used: list = field(default_factory=list)
    #: 0.7.20: 2D animations that follow the dialogue (media/animations.py): off / auto / more.
    animations: str = "off"
    #: 0.7.40: generated explainer cards (cut-aways: blurred frame, big icon, the word; media/explainer.py)
    explainer_cards: bool = False
    cards_used: list = field(default_factory=list)
    animation_kinds: list = field(default_factory=list)
    animations_used: list = field(default_factory=list)
    #: What is said that a sound can follow (filled by render): "numbers" (a number or a strong word
    #: is said) and "answers" (the answer to a question starts), output seconds.
    sfx_moments: dict = field(default_factory=dict)
    #: 0.7.20: a light contrast and colour lift (clips.color_boost).
    color_boost: bool = False
    #: 0.7.50: the colour grade (media/grading.py): an FFmpeg chain and why each part is there.
    grade_chain: str | None = None
    #: the .cube file the grade chain's ``lut3d`` names (copied next to the encode)
    grade_lut: str | None = None
    grade_reasons: list = field(default_factory=list)
    #: 0.7.15: leave "um"/"uh" out of the captions (they are often too short to cut cleanly from the
    #: audio); set with clips.remove_filler_words.
    caption_hide_hesitations: bool = False
    #: 0.7.15: the source's picture already shows the spoken words (a text card); set by the reframing step.
    source_shows_words: bool = False
    music: str | None = None
    music_db: float = -22.0
    fade_s: float = 0.15
    #: Shorts: frame one must be a real picture (no fade from black) and a loop must not end in black.
    #: 0.10.0: off: the first picture is what people see before they decide to watch, never black
    fade_in: bool = False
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
    #: 0.8.6: each shot framed for the people in it (visual/groups.py), and whether the one who talks may fill the frame
    group_framing: bool = True
    group_follow: bool = True
    #: … and may put several people, or a person and the picture beside them, above each other (Split screen in Settings)
    group_rows: bool = True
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
    #: Framing for a source whose shape is far from the output's (clips.framing): "fill" crops to
    #: fill the frame, "fit" shows the whole frame over a blurred fill, "auto" gives square and
    #: close-up shots a wider (4:5) window over a blurred fill so the person is not over-zoomed.
    framing: str = "fill"
    #: 0.7.60: an audio interview published as text cards becomes an audiogram (``text_card_audiogram``)
    text_card_audiogram: bool = True
    audiogram: bool = False
    #: 0.7.60: a reaction video (a facecam laid over the video it reacts to): shown whole over the
    #: blurred fill, as one picture, instead of a crop that keeps only one of the two.
    picture_in_picture: bool = False
    #: 0.8.0 templates: the picture in a panel instead of full screen ({"y", "h" (shares of the height),
    #: "background": "blur" or #RRGGBB, "title", "title_style", "title_color", "title_box", "second": the
    #: path of a looping second video under the panel}); see panel_for and apply_panel.
    panel: dict | None = None
    #: 0.8.2 moments (media/moments.py): the frame moves to the eyes, zooms on strong words, and gives a
    #: shocked moment a look ("auto" or one of moments.LOOKS).
    reactions: bool = False
    reaction_look: str = "auto"
    eye_focus: bool = False
    word_zoom: bool = False
    moments_used: list = field(default_factory=list)
    #: 0.8.2 memes (media/memes.py): "off", "on" or "more"; own_memes: {path, title, tags} from the library.
    memes: str = "off"
    meme_kinds: list = field(default_factory=list)
    meme_language: str = "en"
    meme_sounds: bool = True
    own_memes: list = field(default_factory=list)
    memes_used: list = field(default_factory=list)
    #: 0.8.2 animated scenes (media/scenes.py): "off", "mix" (between the speaker) or "full" (all animation).
    scenes: str = "off"
    scene_palette: str = "auto"
    #: 0.8.3: "full", "share" (above the speaker) or "auto" (both in turn)
    scene_layout: str = "auto"
    scenes_calm: bool = False
    #: 0.8.3 colour per shot (media/grading.py Shot list, clip time): one grade does not fit a cut to another camera.
    grade_shots: list = field(default_factory=list)
    #: 0.8.3 the sound of the next moment starts a little before its picture (see sound_leads)
    sound_leads: bool = False
    leads_used: int = 0
    #: 0.9.0: hardly a word is said in this short clip (a meme): letters drawn beside a face are what it is about
    wordless: bool = False
    #: 0.9.0: the stretch is perfectly silent (a video without a sound track, a muted part)
    silent_source: bool = False
    #: 0.9.0: where the source shows words to read (a slide, a title), clip time
    reading: list = field(default_factory=list)
    screen_focus: bool = False  # follow what changes on a screen recording (media/screen_focus.py)
    scenes_auto: bool = False  # the edit plan asked for the scenes, not the owner
    picture: dict = field(default_factory=dict)
    scenes_used: list = field(default_factory=list)
    #: 0.8.5: the "title" layout's headline over the full-screen picture (title_for)
    top_title: dict | None = None
    #: 0.8.2 decoration (media/decoration.py) and a new background (media/background.py; "custom:<id>"
    #: uses background_path).
    decoration: str = "off"
    frame: str = "off"
    background_swap: str = "off"
    background_path: str | None = None
    background_used: dict = field(default_factory=dict)
    #: 0.8.4 another voice (speech/narration.py): its sound as long as the edit, what happens to the clip's own
    #: sound ("mute", "under" or "duck": down only while the voice speaks), and its words on the edit's time.
    voice_track: str | None = None
    voice_original: str = "under"
    spoken_words: list = field(default_factory=list)
    #: 0.9.0 (media/wordcare.py, media/signs.py): covered swear words [(from, to)] on the finished clip, the names shown
    #: ({name, role, at, seconds}), a label in the corner ("PART 2 OF 5"), and the framing the owner chose by hand.
    beeps: list = field(default_factory=list)
    #: 0.9.0: the captions are in this language and not in the spoken one ("" = the spoken one)
    caption_language: str = ""
    names: list = field(default_factory=list)
    names_used: list = field(default_factory=list)
    label: str = ""
    hand_frames: list = field(default_factory=list)
    #: an advert in the clip (services/adverts.py): {"path", "at", "seconds", "place", "note"}
    adverts: list = field(default_factory=list)
    #: 0.9.0: a part of a long video (media/longcut.py): its sound stays plain samples, levelled once over the whole
    plain_sound: bool = False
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
                     reach_s: float = 0.15, gap: bool = False) -> list[tuple[float, float]]:
    """Single hesitation words ("um", "uh", "ہمم" — tagged by media.speech.tag_fillers) inside the
    clip. Never the first or last word, and the cut stays inside the gap to the neighbouring words.
    0.7.15: speech recognition often gives an "um" only 0.05-0.1 s although it lasts longer, and
    puts it up to ~0.2 s off; the candidate is the whole gap between the neighbouring words and
    the waveform check (cutpoints, kind "hesitation") finds the "um" in it, or keeps it. Before,
    such short "um"s were never cut. Without the audio, the cut is the word plus ``reach_s``."""
    inside = [w for w in words if w["start"] >= clip_start - 0.01 and w["end"] <= clip_end + 0.01]
    cuts = []
    for i in range(1, len(inside) - 1):
        word = inside[i]
        if word.get("filler") != "hesitation":
            continue
        # the whole gap between the neighbouring words: cutpoints.refine finds the "um" in it
        a, b = inside[i - 1]["end"] + 0.01, inside[i + 1]["start"] - 0.01
        if not gap:
            a, b = max(a, word["start"] - reach_s), min(b, word["end"] + reach_s)
        if b - a >= min_s:
            cuts.append((round(a, 3), round(b, 3)))
    return cuts


#: Under this share of speech a clip is about its picture, and its quiet parts are not "pauses" (0.8.3).
QUIET_SHARE = 0.25


def hardly_a_word(words: list[dict], start: float, end: float) -> bool:
    """0.9.0: a meme, a craft, a game: a word now and then. Its "pauses" are the video (a meme of 7 seconds came out with 2.6)."""
    said = [w for w in words if w["end"] > start and w["start"] < end]
    long = max(0.1, end - start)
    return len(said) < max(3, 0.3 * long) and sum(w["end"] - w["start"] for w in said) < 0.2 * long


def plan_edits(clip_start: float, clip_end: float, silences: list[tuple[float, float]], words: list[dict], *,
               remove_silences: bool = True, min_silence_s: float = 0.7, keep_pad_s: float = 0.15,
               remove_fillers: bool = True, remove_hesitations: bool = False, wav: Path | None = None,
               min_piece_s: float = 0.8, remove_retakes: bool = False, **options) -> EditPlan:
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
    hesitation_cuts = _hesitation_cuts(words, clip_start, clip_end, gap=wav is not None) if remove_hesitations else []
    filler_cuts = filler_cuts + hesitation_cuts
    failed: list[dict] = []
    if remove_retakes:  # 0.9.0: a sentence begun again, or said twice: the first try goes
        from . import retakes

        failed = retakes.find(words, clip_start, clip_end)
        filler_cuts += [(t["start"], t["end"]) for t in failed]
        if failed:
            notes.append(f"{len(failed)} failed take(s) taken out: " + "; ".join(f"“{t['text'][:60]}” ({t['why']})" for t in failed[:4]))
    if remove_silences or filler_cuts:
        speech = [(w["start"], w["end"]) for w in words if w["end"] > clip_start and w["start"] < clip_end]
        cuts: list[tuple[float, float, str]] = []
        if remove_silences and (clip_end - clip_start >= 8 or hardly_a_word(words, clip_start, clip_end)):
            # 0.8.3: a clip where hardly anybody speaks (a game, a walk, a craft) is about its picture: cutting its
            # "pauses" left 5 seconds of 70
            heard = sum(max(0.0, min(b, clip_end) - max(a, clip_start)) for a, b in speech)
            if heard < QUIET_SHARE * (clip_end - clip_start):
                remove_silences = False
                notes.append(f"speech in only {heard / (clip_end - clip_start):.0%} of the clip: it is about the picture, so its "
                             "quiet parts stay")
        pauses = list(silences) if remove_silences else []
        if remove_silences and wav is not None:  # 0.7.15: also the pauses the 0.5 s grid misses
            pauses += cutpoints.fine_pauses(wav, clip_start, clip_end, min_s=min_silence_s)
        for a, b in pauses:
            a, b = max(a, clip_start + 0.3), min(b, clip_end - 0.3)
            if b - a < min_silence_s:
                continue
            # Never cut into a word (silence detection is energy based, on a coarse grid). 0.7.15:
            # a pause that a word's edge reaches into keeps its word-free part (before, the whole
            # pause was skipped: a 2.5 s silence stayed in the clip because one word touched it).
            free, cursor = [], a
            for ws, we in sorted(speech):
                if we <= cursor or ws >= b:
                    continue
                if ws > cursor:
                    free.append((cursor, ws))
                cursor = max(cursor, we)
            if cursor < b:
                free.append((cursor, b))
            for fa, fb in free:
                if fb - fa < min_silence_s:
                    continue
                ca, cb = fa + keep_pad_s, fb - keep_pad_s
                if cb - ca > 0.2:
                    cuts.append((ca, cb, "pause"))
        cuts += [(a, b, "hesitation" if (a, b) in hesitation_cuts else "speech") for a, b in filler_cuts]
        # Merge overlapping cuts (a filler sentence usually sits between two pauses); a cut that
        # removes words is a "speech" cut.
        merged: list[tuple[float, float, str]] = []
        for ca, cb, kind in sorted(cuts):
            if merged and ca <= merged[-1][1] + 0.05:
                pa, pb, pkind = merged[-1]
                rank = {"pause": 0, "hesitation": 1, "speech": 2}
                merged[-1] = (pa, max(pb, cb), max(pkind, kind, key=rank.get))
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
                         + (f" incl. {len(filler_cuts) - len(hesitation_cuts) - len(failed)} filler aside(s)"
                            if len(filler_cuts) > len(hesitation_cuts) + len(failed) else "")
                         + (f" and {len(hesitation_cuts)} um/uh" if hesitation_cuts else ""))
    return EditPlan(clip_start=clip_start, clip_end=clip_end, keep=keep, removed_silence_s=round(removed, 2), notes=notes,
                    **options)


#: Timeline roles whose pauses are part of the edit (comedic timing): never shortened.
KEEP_TIMING_ROLES = ("punchline", "reaction")


def plan_timeline(segments: list[dict], silences: list[tuple[float, float]], words: list[dict], *,
                  remove_silences: bool = True, min_silence_s: float = 0.7, remove_hesitations: bool = False,
                  wav: Path | None = None, min_piece_s: float = 0.8, remove_retakes: bool = False, **options) -> EditPlan:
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
                         remove_retakes=remove_retakes and not timing)
        keep += sub.keep
        removed += sub.removed_silence_s
        notes += [f"{seg.get('role', 'segment')}: {n}" for n in sub.notes]
    if len(segments) > 1:
        notes.insert(0, f"editorial timeline: {len(segments)} segments in play order")
    return EditPlan(clip_start=min(float(s["start_s"]) for s in segments),
                    clip_end=max(float(s["end_s"]) for s in segments), keep=keep,
                    removed_silence_s=round(removed, 2), notes=notes, **options)


def upscale_sharpen(scale: float) -> str | None:
    """0.7.15: a 9:16 crop of a landscape video is enlarged 1.8x (2.5x with close framing), which
    softens it. A light unsharp on the brightness, applied to the crop BEFORE it is enlarged,
    brings it back nearer the full-resolution picture. Measured against it on a 1080p interview
    (PSNR): +1.8 dB at 1.3x, +1.1 dB at 1.8x, +0.7 dB at 2.5x. That is as good as sharpening the
    enlarged picture (within 0.05 dB) at a third to a sixth of the work; stronger amounts measured
    worse (halos). Nothing below 1.15x."""
    if scale < 1.15:
        return None
    return "unsharp=3:3:0.4:3:3:0"


def face_top_out(plan: EditPlan, path: CropPath) -> float | None:
    """0.7.20: the top of the speaker's face on the output frame (share of the height, the median
    over the shots), or None when no face was tracked."""
    tops = []
    for seg in path.segments:
        if seg.subject_bottom > seg.subject_top:
            top, shown_h = _fit_place(plan, seg.width, seg.height) if seg.fit else (0.0, 1.0)
            tops.append(top + seg.subject_top * shown_h)
    return float(sorted(tops)[len(tops) // 2]) if tops else None


def _power_of(words: list) -> dict:
    from ..shorts import captions as scaptions

    return scaptions.power_scores(" ".join(w.text for w in words))


def sound_moments(words: list, power: dict | None) -> dict:
    """0.7.20: what is said that a sound effect can follow: when a number or a very strong word
    (power score >= 0.85: the topic word, a strong emotion) is said, and when the answer to a
    question starts (the word after one ending in "?", within 3 s)."""
    numbers, answers = [], []
    seen: set[str] = set()
    for i, w in enumerate(words):
        text = w.text.strip()
        core = text.lower().strip(".,!?;:\"'")
        if (any(ch.isdigit() for ch in core) or (power or {}).get(core, 0.0) >= 0.85) and core not in seen:
            numbers.append(round(w.start, 3))
            seen.add(core)
        if text.endswith("?") and i + 1 < len(words) and words[i + 1].start - w.end <= 3.0:
            answers.append(round(words[i + 1].start, 3))
    return {"numbers": numbers, "answers": answers}


#: Spoken hesitations, left out of captions when ``EditPlan.caption_hide_hesitations`` is on.
HESITATIONS = {"um", "umm", "uh", "uhh", "uhm", "erm", "er", "ah", "hmm", "mm"}


def _norm_word(text: str) -> str:
    return text.lower().strip(".,!?;:\"'…-— ")


def remap_words(words: list[dict], keep: list[tuple[float, float]]) -> list[Word]:
    """Map source-time words onto the edited output timeline.

    0.7.15: a word is kept when most of it is heard in the piece (before, only words lying wholly
    inside a piece were kept, and the word at a cut — often the first word of the clip — had no
    caption). A word is captioned once, in the piece where most of it is heard."""
    out: list[Word] = []
    offset = 0.0
    for a, b in keep:
        for w in words:
            ws, we = float(w["start"]), float(w["end"])
            heard = min(b, we) - max(a, ws)
            if heard <= 0 or heard < 0.5 * max(0.01, we - ws):
                continue
            out.append(Word(text=w["text"], start=round(offset + max(0.0, ws - a), 3),
                            end=round(offset + min(b, we) - a, 3), speaker=w.get("speaker"), fixed=bool(w.get("fixed"))))
        offset += b - a
    return out


#: Captions keep clear of this much of the bottom (the platforms' name, caption and buttons) …
CAPTION_SAFE_BOTTOM = 0.20
#: (0.8.3: down to here when the face leaves no other place)
CAPTION_LOWEST = 0.18
#: 0.8.6: the owner's own places for the captions (distance from the bottom).
CAPTION_PLACES = {"low": CAPTION_SAFE_BOTTOM, "middle": 0.46, "high": 0.74}
#: … and of the top (the platforms' search and camera icons).
CAPTION_SAFE_TOP = 0.12


def caption_placement(plan: EditPlan, path: CropPath, default_margin: float,
                      text_regions: list[tuple[float, float, float, float]] | None = None):
    """0.7.15: where each caption line goes so it stays off faces. Returns ``f(start, end, block) ->
    margin | None`` on the output timeline (margin = distance from the bottom, share of the height).

    The face band of each shot (from the reframer) is mapped onto the output frame. 0.7.20: so is
    on-screen text that stays put (``text_regions``, source shares, from
    source_subtitles.detect_text_regions) where it crosses the caption's width. A line that would
    cover either moves to the nearest free place (just below or above it) inside the platforms'
    safe zone; when there is none it stays where it was."""
    spans = obstacle_spans(plan, path, text_regions)

    def place(start: float, end: float, block: float) -> float | None:
        obstacles = [(t - 0.01, b + 0.01) for s0, s1, t, b in spans if s0 < end and s1 > start]
        if not obstacles:
            return None

        def free(bottom: float) -> bool:
            top = bottom - block
            return (top >= CAPTION_SAFE_TOP and bottom <= 1 - CAPTION_SAFE_BOTTOM
                    and all(bottom <= t or top >= b for t, b in obstacles))

        default_bottom = 1 - default_margin
        if all(default_bottom <= t or default_bottom - block >= b for t, b in obstacles):
            return None  # already clear
        candidates = [b + 0.005 + block for _, b in obstacles] + [t - 0.005 for t, _ in obstacles]
        options = sorted((abs(c - default_bottom), c) for c in candidates if free(c))
        if not options:
            # 0.8.3: a face that fills the picture leaves no free place: the lowest one covers the chin or the
            # collar, where the usual one was on the lips
            lowest = 1 - CAPTION_LOWEST
            if lowest - block > default_bottom - block + 0.01 and any(t < default_bottom - block * 0.5 < b for t, b in obstacles):
                place.moved += 1
                return round(1 - lowest, 4)
            return None
        place.moved += 1
        return round(1 - options[0][1], 4)

    place.moved = 0
    return place


def obstacle_spans(plan: EditPlan, path: CropPath,
                   text_regions: list[tuple[float, float, float, float]] | None = None) -> list[tuple[float, float, float, float]]:
    """(out_start, out_end, top, bottom): where the speaker's face (and on-screen text that stays put)
    is on the output frame, in shares of the height, on the output timeline."""
    spans = []  # (out_start, out_end, top, bottom) obstacles in output shares of the height
    out_t = 0.0
    sw, sh = max(1, path.source_width), max(1, path.source_height)
    for a, b in plan.keep:
        ra, rb = a - plan.clip_start, b - plan.clip_start
        for seg in path.segments:
            pa, pb = max(ra, seg.start_s), min(rb, seg.end_s)
            if pb - pa <= 0.05:
                continue
            y0, shown_h = _fit_place(plan, seg.width, seg.height) if seg.fit else (0.0, 1.0)

            def to_out(top: float, bottom: float, shown_h: float = shown_h, y0: float = y0) -> tuple[float, float]:
                return y0 + top * shown_h, y0 + bottom * shown_h

            if seg.subject_bottom > seg.subject_top:
                spans.append((out_t + pa - ra, out_t + pb - ra, *to_out(seg.subject_top, seg.subject_bottom)))
            if seg.tiles:  # 0.8.6: people in rows: a band for each row, nothing else is known about the picture
                tall = sum(t.h for t in seg.tiles)
                for t in seg.tiles:
                    if t.segment.subject_bottom > t.segment.subject_top:
                        spans.append((out_t + pa - ra, out_t + pb - ra, (t.y + t.segment.subject_top * t.h) / tall, (t.y + t.segment.subject_bottom * t.h) / tall))
                continue
            if text_regions:
                kx = sum(k.x for k in seg.keyframes) / len(seg.keyframes) if seg.keyframes else 0.0
                ky = sum(k.y for k in seg.keyframes) / len(seg.keyframes) if seg.keyframes else 0.0
                for top, bottom, left, right in text_regions:
                    # into the window's shares
                    wl, wr = (left * sw - kx) / max(1, seg.width), (right * sw - kx) / max(1, seg.width)
                    wt, wb = (top * sh - ky) / max(1, seg.height), (bottom * sh - ky) / max(1, seg.height)
                    if wr <= 0.1 or wl >= 0.9 or wb <= 0 or wt >= 1:
                        continue  # outside the window, or beside the caption
                    spans.append((out_t + pa - ra, out_t + pb - ra, *to_out(max(0.0, wt), min(1.0, wb))))
        out_t += b - a
    return spans


WHOLE_NOTE = "reaction layout (a facecam over a video): the frame is kept whole as one picture"


def crop_path_for(mezzanine: Path, plan: EditPlan, *, has_video: bool, transcript=None) -> CropPath:
    out_w, out_h = RATIOS[plan.aspect]
    info = ffmpeg_tools.probe(mezzanine)
    duration = plan.clip_end - plan.clip_start
    if not has_video:
        return CropPath(source_width=out_w, source_height=out_h,
                        segments=[CropSegment(0.0, duration, out_w, out_h, fit=False)])
    src_ratio = (info.width or 1) / (info.height or 1)
    if split_layout(plan) is not None:
        # Split-screen crops each person itself; the plain segments only split the pieces (0.8.4: one for
        # each view, so the picture can go to the person who talks).
        fps = info.fps or plan.fps
        cuts = sorted({min(duration, max(0.0, round((v["start"] - plan.clip_start) * fps) / fps))
                       for v in split_layout(plan).get("views") or []} | {0.0, duration})
        cuts = [c for i, c in enumerate(cuts) if i in (0, len(cuts) - 1) or c - cuts[i - 1] > 0.2]
        return CropPath(source_width=info.width, source_height=info.height,
                        segments=[CropSegment(a, b, info.width, info.height) for a, b in itertools.pairwise(cuts)])
    aw, ah = (9, 16) if plan.aspect == "9:16" else (1, 1) if plan.aspect == "1:1" else (16, 9)
    if abs(src_ratio - out_w / out_h) < 0.02:
        # Already the right shape (a phone video for a Short). 0.7.15: the source's own subtitles
        # are still framed out and a far-away speaker still brought closer (before, the whole
        # frame was always used: two sets of words on screen, a tiny speaker).
        tracked = plan.close_framing and plan.aspect == "9:16"
        path = None
        if tracked:
            try:
                path = build_crop_path(mezzanine, start_s=plan.clip_start, end_s=plan.clip_end, transcript=transcript,
                                       config=ReframeConfig(aspect_w=aw, aspect_h=ah, sample_fps=4.0))
            except Exception as exc:  # noqa: BLE001 - reframing must never block a render
                log.warning("Reframing failed (%s); using the whole frame", exc)
        if path is None:
            path = centre_crop(info.width, info.height, duration, aspect_w=out_w, aspect_h=out_h)
        if tracked:
            frame_closer(path, plan)
        if plan.hide_source_subtitles and plan.burn_captions:
            _hide_source_subtitles(mezzanine, path, plan)
        return path
    try:
        path = build_crop_path(mezzanine, start_s=plan.clip_start, end_s=plan.clip_end, transcript=transcript,
                               config=ReframeConfig(aspect_w=aw, aspect_h=ah, sample_fps=4.0))
    except Exception as exc:  # noqa: BLE001 - reframing must never block a render
        log.warning("Reframing failed (%s); using centre crop", exc)
        plan.notes.append("face-aware reframing unavailable; centre crop used")
        path = centre_crop(info.width, info.height, duration, aspect_w=aw, aspect_h=ah)
    if plan.aspect == "9:16" and src_ratio > 1.2 and _camera_on_top(mezzanine, plan, path, (out_w, out_h)):
        plan.picture_in_picture = False  # the visual plan had already chosen the whole picture
        plan.notes[:] = [n for n in plan.notes if n != WHOLE_NOTE and "kept as one picture" not in n]
        return path
    if plan.aspect == "9:16" and not plan.picture_in_picture and src_ratio > 1.2:
        found = getattr(path, "picture_in_picture", False)
        if found and not _somebody_large(path):
            from ..visual import split as vsplit

            try:
                found = vsplit.corner_is_a_face(mezzanine, [(plan.clip_start, plan.clip_end)])
            except Exception as exc:  # noqa: BLE001 - then what the first look said stays
                log.debug("The second look at the corner was skipped: %s", exc)
        if not found:
            try:  # a facecam too small for the face detector still has a frame of its own
                from ..visual import split as vsplit

                found = vsplit.inset_box(mezzanine, plan.clip_start, plan.clip_end) is not None
            except Exception as exc:  # noqa: BLE001 - layout polish must never block a render
                log.debug("Inset check skipped: %s", exc)
        if found and _somebody_large(path):
            found = False  # 0.8.6: a person in front of the camera with a picture beside them is no facecam
        if found:
            plan.picture_in_picture = True
            plan.notes.append(WHOLE_NOTE)
    if plan.group_framing and plan.aspect == "9:16" and not plan.panel and not plan.picture_in_picture and plan.framing != "fit":
        from ..visual import groups

        try:
            if note := groups.arrange(mezzanine, path, clip_start=plan.clip_start, clip_end=plan.clip_end, out=(out_w, out_h), follow_talk=plan.group_follow, stack=plan.group_rows):
                plan.notes.append(note)
        except Exception as exc:  # noqa: BLE001 - the framing before stays
            log.warning("Framing the people of each shot failed: %s", exc)
    try:
        _part_from_slides(mezzanine, path, plan)
    except Exception as exc:  # noqa: BLE001 - the framing before stays
        log.warning("Looking for slides inside the shots failed: %s", exc)
    _protect_offscreen_content(mezzanine, path, plan)
    if plan.wordless and plan.aspect == "9:16" and not plan.panel:
        try:
            _keep_letters_beside_a_face(mezzanine, path, plan)
        except Exception as exc:  # noqa: BLE001 - the framing before stays
            log.warning("Looking for letters beside a face failed: %s", exc)
    if plan.screen_focus and plan.aspect in ("9:16", "1:1") and not plan.panel:
        from . import screen_focus

        try:
            close = screen_focus.apply(mezzanine, path, plan)
            if close:
                plan.notes.append(f"screen: the camera goes to where things happen ({close} close view(s))")
        except Exception as exc:  # noqa: BLE001 - the whole screen is shown instead
            log.warning("Following the screen failed: %s", exc)
    if plan.close_framing and plan.aspect == "9:16":
        frame_closer(path, plan)
    if plan.hide_source_subtitles and plan.burn_captions:
        _hide_source_subtitles(mezzanine, path, plan)
    apply_framing(path, plan)
    return path


#: Close framing (0.7.15): a speaker whose face is narrower than this share of the 9:16 window is far
#: away (seated, full body: the face was 12 % of the width in the test interview) …
CLOSE_FRAMING_BELOW = 0.20
#: … and is brought to this share: a medium close-up, head and shoulders, as the most-watched clips do.
CLOSE_FRAMING_TARGET = 0.30
#: The window never gets shorter than this share of the source height, so the picture stays sharp
#: (a 1080p source is then enlarged at most 2.5x for the 1920-high Short).
CLOSE_FRAMING_MIN_HEIGHT = 0.70


def frame_closer(path: CropPath, plan: EditPlan) -> None:
    """0.7.15: bring a small, far-away speaker closer (tracked single-speaker shots only). The window
    keeps its 9:16 shape and its horizontal centre on the face; vertically the face sits a little
    above the middle, as in a head-and-shoulders shot."""
    from ..vendor.autoclip.reframe.croppath import Strategy

    tightened = 0
    for seg in path.segments:
        if seg.fit or seg.strategy != Strategy.TRACK or not seg.subject_width or seg.subject_bottom <= seg.subject_top:
            continue
        share = seg.subject_width / max(1, seg.width)
        if share >= CLOSE_FRAMING_BELOW:
            continue
        zoom = min(CLOSE_FRAMING_TARGET / share, seg.height / (CLOSE_FRAMING_MIN_HEIGHT * path.source_height))
        if zoom < 1.08:
            continue
        new_h = int(seg.height / zoom) // 2 * 2
        new_w = int(seg.width / zoom) // 2 * 2
        face_top = seg.subject_top * seg.height
        face_bottom = seg.subject_bottom * seg.height
        old_first_y = seg.keyframes[0].y if seg.keyframes else 0.0
        first_face_x = None
        for k in seg.keyframes:
            centre_y = k.y + (face_top + face_bottom) / 2
            centre_x = k.x + (seg.subject_cx * seg.width if seg.subject_cx else seg.width / 2)
            k.x = max(0.0, min(path.source_width - new_w, centre_x - new_w / 2))
            if first_face_x is None:
                first_face_x = (centre_x - k.x) / new_w
            k.y = max(0.0, min(path.source_height - new_h, centre_y - 0.40 * new_h))
        if seg.keyframes:  # the face band inside the new window (where captions must not go)
            shift = seg.keyframes[0].y - old_first_y
            seg.subject_top = round(max(0.0, (face_top - shift) / new_h), 3)
            seg.subject_bottom = round(min(1.0, (face_bottom - shift) / new_h), 3)
            if seg.subject_cx:
                seg.subject_cx = round(min(1.0, max(0.0, first_face_x)), 3)
        seg.width, seg.height = new_w, new_h
        tightened += 1
    if tightened:
        plan.notes.append(f"close framing: {tightened} shot(s) of a far-away speaker brought closer "
                          "(head and shoulders)")


def _hide_source_subtitles(mezzanine: Path, path: CropPath, plan: EditPlan) -> None:
    """0.7.15: subtitles already burned into the source stay out of the picture (the crop ends above
    them), so they never show under or behind CLIPFORGE's own captions (media/source_subtitles.py)."""
    from ..vendor.autoclip.reframe.croppath import Strategy
    from . import source_subtitles

    if (plan.text_card_audiogram and plan.aspect == "9:16"
            and not any(seg.strategy == Strategy.TRACK for seg in path.segments)):
        # 0.7.60: a text-card interview first (its centred words also look like a subtitle band)
        _skip_captions_on_text_card(mezzanine, path, plan)
        if plan.audiogram:
            return
    try:
        band = source_subtitles.detect_band(mezzanine, plan.clip_start, plan.clip_end)
    except Exception as exc:  # noqa: BLE001 - a detection problem must never block a render
        log.warning("Subtitle detection failed (%s)", exc)
        return
    if band is None:
        _skip_captions_on_text_card(mezzanine, path, plan)
        return
    changed = source_subtitles.crop_above(path, band, plan.reading)
    if changed:
        plan.notes.append(f"the source has subtitles burned in (from {band * 100:.0f}% of the height): "
                          f"{changed} shot(s) framed above them so only CLIPFORGE's captions show")


def _people_on_screen(mezzanine: Path, plan: EditPlan) -> bool:
    """0.8.5: somebody is seen in most of the clip. Two people sitting still before a plain wall, with moving mouths and
    hands, looked like changing words on a card, and their picture was replaced by a waveform."""
    from ..visual import split

    try:
        looks = split.sample_faces(mezzanine, [(plan.clip_start, plan.clip_end)], fps=0.5, max_samples=8)
    except Exception as exc:  # noqa: BLE001 - without the check it stays what the card check said
        log.warning("Looking for people failed (%s)", exc)
        return False
    return bool(looks) and sum(any(f["area"] > 0.008 for f in s["faces"]) for s in looks) >= 0.6 * len(looks)


def _skip_captions_on_text_card(mezzanine: Path, path: CropPath, plan: EditPlan) -> None:
    """0.7.15: a video whose picture is the spoken words (an audio interview published as a text
    card, no person in it) already shows every word; CLIPFORGE's captions only repeated it."""
    from ..vendor.autoclip.reframe.croppath import Strategy
    from . import source_subtitles

    if any(seg.strategy == Strategy.TRACK for seg in path.segments):
        return  # a person is on screen: the words in the picture are something else
    try:
        card = source_subtitles.detect_text_card(mezzanine, plan.clip_start, plan.clip_end)
    except Exception as exc:  # noqa: BLE001 - a detection problem must never block a render
        log.warning("Text card detection failed (%s)", exc)
        return
    if card and _people_on_screen(mezzanine, plan):
        return
    if card and plan.text_card_audiogram and plan.aspect == "9:16":
        # 0.7.60: the cards shrunk into a Short were small grey words on black. The sound is the content:
        # it is made as an audiogram (waveform, CLIPFORGE's captions), the cards are not shown.
        plan.audiogram = True
        plan.notes.append("an audio interview shown as text cards: made as an audiogram (waveform and large "
                          "captions) instead of the small cards")
    elif card:
        plan.burn_captions = False
        plan.source_shows_words = True  # the words are in the picture: Instagram's rule is met
        plan.notes.append("the video already shows the spoken words on screen: CLIPFORGE's captions were left "
                          "out so the words are not shown twice")


#: "auto" framing: a source this close to square (width / height) is shown through a wider window …
SQUARE_RATIO_MAX = 1.3
#: … and so is a close-up whose face would be wider than this share of the 9:16 window.
CLOSE_UP_FACE_SHARE = 0.6
#: 0.7.15: … but only when the face is at least this share of the 9:16 window (or unknown). A small,
#: seated speaker in a square video does not fill the screen: widening made them smaller still
#: (face 25 % of the window -> 17 % of the Short), so their shot is cropped like a wide video.
SQUARE_WIDEN_MIN_FACE = 0.35
#: The wider window (width / height) for 9:16 output: 4:5, the shape Reels shows feed posts in.
WIDE_WINDOW_RATIO = 4 / 5


def apply_framing(path: CropPath, plan: EditPlan) -> None:
    """``plan.framing`` for 9:16 output. A full-height 9:16 window of a square video (or of a
    close-up) is a narrow slice blown up 1.8x: the person fills the screen, soft. "auto" shows
    such shots through a 4:5 window over a blurred fill instead (the person keeps their place in
    the window); "fit" shows every shot whole over the blurred fill; "fill" crops as before."""
    if plan.aspect != "9:16" or plan.framing not in ("auto", "fit"):
        return
    whole = plan.framing == "fit" or plan.picture_in_picture
    src_w, src_h = path.source_width, path.source_height
    widened = 0
    for seg in path.segments:
        if seg.fit:
            continue
        if whole:
            seg.fit, seg.width, seg.height = True, src_w, src_h
            seg.keyframes = [CropKeyframe(t=seg.start_s, x=0.0, y=0.0)]
            widened += 1
            continue
        square = src_w / max(1, src_h) <= SQUARE_RATIO_MAX and (
            not seg.subject_width or seg.subject_width >= SQUARE_WIDEN_MIN_FACE * seg.width)
        close_up = seg.subject_width > CLOSE_UP_FACE_SHARE * seg.width
        # 0.8.6: a face wider than that window is shown whole too
        new_w = min(src_w, int(max(seg.height * WIDE_WINDOW_RATIO, 1.45 * seg.subject_width if close_up else 0)) // 2 * 2)
        if not (square or close_up) or new_w <= seg.width:
            continue
        shift = (new_w - seg.width) / 2
        seg.keyframes = [CropKeyframe(t=k.t, x=max(0.0, min(src_w - new_w, k.x - shift)), y=k.y) for k in seg.keyframes]
        seg.width, seg.fit = new_w, True
        widened += 1
    if widened:
        plan.notes.append(f"framing ({plan.framing}): {widened} shot(s) shown "
                          + ("whole" if whole else "through a wider 4:5 window")
                          + " over a blurred fill so the person is not over-zoomed")


def _somebody_large(path: CropPath) -> bool:
    """Most of the clip follows one face at least a fifth of the window wide."""
    held = sum(s.duration_s for s in path.segments if s.subject_width >= 0.2 * s.width)
    return held >= 0.6 * max(0.1, path.duration_s)


def _camera_on_top(mezzanine: Path, plan: EditPlan, path: CropPath, out: tuple[int, int]) -> bool:
    """0.8.6: a facecam in a corner goes on top, the game or the watched video under it (visual/stacks.py)."""
    if not plan.group_framing or not plan.group_rows or plan.panel or plan.framing == "fit":
        return False
    from ..visual import stacks
    from ..visual.split import sample_faces

    try:
        samples = sample_faces(mezzanine, [(plan.clip_start, plan.clip_end)], fps=1.0, max_samples=30, check=True)
        camera = stacks.camera_box(mezzanine, plan.clip_start, plan.clip_end, (path.source_width, path.source_height), samples)
        if camera is None:
            return False
        stacks.camera_over(path, *camera, out)
    except Exception as exc:  # noqa: BLE001 - the whole picture is shown instead
        log.warning("Putting the facecam on top failed: %s", exc)
        return False
    plan.notes.append("facecam layout: the camera on top, the picture it belongs to under it")
    return True


def _part_from_slides(mezzanine: Path, path: CropPath, plan: EditPlan) -> None:
    """0.9.0: a person fades into a slide: that is no cut, so the slide stayed in the person's shot and was cropped to where the
    face had been ("cing / ws" for three seconds). Where nobody is seen any more and the picture is another one, a new shot begins."""
    import cv2
    import numpy as np

    from ..vendor.autoclip.reframe.croppath import Strategy

    out: list[CropSegment] = []
    for seg in path.segments:
        out.append(seg)
        seen = sorted(t for t, _cx, _w in path.faces if seg.start_s <= t < seg.end_s)
        if seg.strategy == Strategy.GENERAL or seg.fit or seg.duration_s < 1.6 or not seen:
            continue
        if len(set(seen)) == 1 and seg.duration_s >= 1.5 and not seg.tiles:
            # seen in one look out of many: a light on a slide taken for a face, and the crop held on to it
            seg.strategy, seg.subject_width, seg.subject_top, seg.subject_bottom, seg.subject_cx = Strategy.GENERAL, 0.0, 0.0, 0.0, 0.0
            seg.keyframes = [CropKeyframe(t=seg.start_s, x=(path.source_width - seg.width) / 2, y=0.0)]
            continue
        ends = seg.end_s - seen[-1] >= 1.2
        if not ends and seen[0] - seg.start_s < 1.2:
            continue
        looks = [(t - plan.clip_start, cv2.resize(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), (64, 36), interpolation=cv2.INTER_AREA).astype(np.int16))
                 for t, f in ffmpeg_tools.sample_frames(mezzanine, fps=6, width=160, start_s=plan.clip_start + seg.start_s + 0.05, end_s=plan.clip_start + seg.end_s - 0.05)]
        if len(looks) < 6:
            continue
        person = min(looks, key=lambda x: abs(x[0] - (seen[-1] if ends else seen[0])))[1]
        slide = looks[-1 if ends else 0][1]
        apart = float(np.abs(person - slide).mean())
        if apart < 28:
            continue  # the same picture with the person turned away
        like = [t for t, look in looks if float(np.abs(look - slide).mean()) < 0.45 * apart]
        at = round(min(like) if ends else max(like) + 1 / 6, 4)
        if at <= seg.start_s + 0.3 if ends else at >= seg.end_s - 0.3:
            # the person is only the end of the picture before (or the beginning of the next): all of it is the slide
            seg.strategy, seg.subject_width, seg.subject_top, seg.subject_bottom, seg.subject_cx = Strategy.GENERAL, 0.0, 0.0, 0.0, 0.0
            seg.keyframes = [CropKeyframe(t=seg.start_s, x=(path.source_width - seg.width) / 2, y=0.0)]
            continue
        if at >= seg.end_s - 0.5 if ends else at <= seg.start_s + 0.5:
            continue
        other = CropSegment(start_s=at if ends else seg.start_s, end_s=seg.end_s if ends else at, width=seg.width, height=seg.height)
        other.keyframes = [CropKeyframe(t=other.start_s, x=(path.source_width - seg.width) / 2, y=0.0)]
        moves = [k for k in seg.keyframes if (k.t < at if ends else k.t >= at)] or [seg.keyframes[-1 if ends else 0]] if seg.keyframes else []
        if ends:
            seg.end_s, seg.keyframes = at, moves
            out.append(other)
        else:
            seg.start_s = at
            seg.keyframes = [CropKeyframe(t=at, x=moves[0].x, y=moves[0].y), *[k for k in moves if k.t > at]] if moves else moves
            out.insert(-1, other)
    path.segments = out


def _protect_offscreen_content(mezzanine: Path, path: CropPath, plan: EditPlan, *, threshold: float = 0.3) -> None:
    """Switch no-face shots to the blurred 'fit' layout when cropping would cut text or graphics.

    Centre-cropping a slide, screen recording or title card to 9:16 slices its
    content. For shots without a tracked face we compare edge density outside
    the crop window with the whole frame; if a meaningful share of the detail
    lies outside, the whole frame is kept over a blurred fill instead.
    """
    import cv2
    import numpy as np

    from ..vendor.autoclip.reframe.croppath import Strategy

    walked: list[tuple[CropSegment, list]] = []
    brief: list[tuple[CropSegment, list]] = []  # too short to say: they go with the others

    def passers(seg: CropSegment) -> bool:
        """A crowd walking by is no group to show whole: small faces, never the same ones for long."""
        near = [w for t, _cx, w in path.faces if seg.start_s <= t < seg.end_s]
        return (seg.fit and seg.strategy == Strategy.WIDE and not seg.tiles and seg.duration_s >= 1.0 and plan.framing != "fit"
                and not plan.picture_in_picture and (not near or float(np.median(near)) < 0.12 * path.source_height))

    crowd = {id(s) for s in path.segments if passers(s)}
    looked = [s for s in path.segments if id(s) in crowd or not s.fit and s.strategy == Strategy.GENERAL]
    for seg in path.segments:
        if id(seg) not in crowd and (seg.fit or seg.strategy != Strategy.GENERAL) or seg.duration_s < 0.15:
            continue
        times = [plan.clip_start + seg.start_s + seg.duration_s * f for f in (0.1, 0.3, 0.5, 0.7, 0.88)]
        outside_share, columns, lit, grays, calm = [], [], [], [], []
        for t in times:
            # 0.9.0: at one picture a second FFmpeg gives one from almost half a second later: of a short shot, one of the next
            frames = list(ffmpeg_tools.sample_frames(mezzanine, fps=10, width=640, start_s=t, end_s=t + 0.2))
            if not frames:
                continue
            gray = cv2.cvtColor(frames[0][1], cv2.COLOR_RGB2GRAY)
            edges = cv2.Canny(gray, 80, 160) > 0
            scale = gray.shape[1] / path.source_width
            x0 = int((seg.keyframes[0].x if seg.keyframes else (path.source_width - seg.width) / 2) * scale)
            x1 = int(x0 + seg.width * scale)
            total = edges.sum()
            if total < 150:  # flat frame: nothing to protect
                continue
            grays.append(gray)
            lit.append(np.percentile(gray, 98, axis=1))
            columns.append(edges.sum(axis=0) / total)
            inside = edges[:, max(0, x0):min(edges.shape[1], x1)].sum()
            outside_share.append(1 - inside / total)
            calm.append(total < 0.05 * edges.size)
        # 0.8.6: on a calm picture (a title on a colour) nearly every line is a letter: one moment with a part of
        # them outside is enough ("PREVIOU", "cing WS" was what a viewer read)
        letters = any(c and o >= 0.12 for c, o in zip(calm, outside_share, strict=True)) and sum(calm) >= len(calm) / 2
        if outside_share and (float(np.median(outside_share)) >= threshold or letters or id(seg) in crowd):
            on_the_way = not letters and _walks(grays) and not (_letters_in_a_line(grays[2:]) >= 8 and _standing_title(grays))
            seg.fit, seg.width, seg.height = True, path.source_width, path.source_height
            seg.keyframes = [CropKeyframe(t=seg.start_s, x=0.0, y=0.0)]
            # scenery (a game, a walk): the part where nearly everything is, a little of the edge may go
            # (much moves from one look to the next: a game with its numbers around it, not a page to read)
            lively = len(grays) > 2 and float(np.median([np.abs(a.astype(np.int16) - b).mean() for a, b in itertools.pairwise(grays)])) > 12
            title = _standing_title(grays) if lively and not on_the_way else []
            if on_the_way or not letters and not title and seg.duration_s < 1.0 and len(grays) > 1 and _busy(grays):
                (walked if on_the_way else brief).append((seg, [np.abs(a.astype(np.int16) - b).mean(axis=0) for a, b in itertools.pairwise(grays)]))
            if id(seg) in crowd:
                continue  # it is shown whole already
            if letters or title:
                plan.reading.append((seg.start_s, seg.end_s))  # nothing is put over words somebody has to read
            loose = not letters and not title and (plan.picture or {}).get("kind") != "screen" and (lively or _is_scenery(mezzanine, plan, seg))
            if loose and len(grays) > 1:  # where things move, not where the most lines are (a timer beside a game)
                moved = [np.abs(a.astype(np.int16) - b).mean(axis=0) for a, b in itertools.pairwise(grays)]
                columns = moved if max(m.max() for m in moved) > 6 else columns
            if loose and plan.aspect == "9:16":
                # 0.8.6: scenery fills a 4:5 window where the most happens: whole, it was a strip a third of the screen
                # high between two blurs
                x, seg.width = _liveliest(columns, path, [(cx, w) for t, cx, w in path.faces if seg.start_s <= t < seg.end_s])
            else:
                x, seg.width = _tight_window(title or columns, path, edge=0.10 if loose else 0.004 if letters or title else 0.012, air=0.05 if letters or title else 0.02) or (0, path.source_width)
            top, seg.height = _without_bars(lit, path.source_height)
            # 0.9.0: and without the black beside it: a small picture in a black frame stayed small
            left, across = _without_bars([np.percentile(g, 98, axis=0) for g in grays], path.source_width)
            air = round(0.03 * path.source_width) if (letters or title) and seg.height == path.source_height else 0  # letters on black
            begin, end = max(x, left - air, 0), min(x + seg.width, left + across + air, path.source_width)
            if across < path.source_width and end - begin > 0.2 * path.source_width:
                x, seg.width = begin, round((end - begin) / 2) * 2
            seg.keyframes = [CropKeyframe(t=seg.start_s, x=float(x), y=float(top))]
            plan.notes.append(f"kept full frame for a {seg.duration_s:.1f}s shot with text/graphics outside the crop")
    # 0.9.0: a street, a market, a landscape filmed on the way fills the screen, no bars above and below. Most of the shots
    # decide, so a video keeps one layout.
    if (plan.aspect == "9:16" and not plan.panel and (plan.picture or {}).get("kind") not in ("screen", "still")
            and walked and sum(s.duration_s for s, _m in walked) >= 0.6 * sum(s.duration_s for s in looked)):
        walked += brief
        width = min(path.source_width, round(path.source_height * 9 / 32) * 2)
        for seg, moved in walked:
            x, seg.width = _liveliest(moved, path, [(cx, w) for t, cx, w in path.faces if seg.start_s <= t < seg.end_s], width=width)
            seg.fit, seg.height, seg.keyframes = False, path.source_height, [CropKeyframe(t=seg.start_s, x=float(x), y=0.0)]
        plan.notes.append(f"{len(walked)} shot(s) filmed on the way fill the screen")


def _keep_letters_beside_a_face(mezzanine: Path, path: CropPath, plan: EditPlan) -> None:
    """0.9.0: a meme with a face in close-up and formulas or words drawn next to it: the crop followed the face and cut the joke."""
    import cv2
    import numpy as np

    from ..vendor.autoclip.reframe.croppath import Strategy

    held = [s for s in path.segments if not s.fit and not s.tiles and s.strategy == Strategy.TRACK]
    looks = [f for _t, f in ffmpeg_tools.sample_frames(mezzanine, fps=4.0, width=640, start_s=plan.clip_start, end_s=plan.clip_end)] if held else []
    if len(looks) < 4:
        return
    scale = looks[0].shape[1] / path.source_width
    grays = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in looks]
    thin = [cv2.morphologyEx(g, cv2.MORPH_TOPHAT, np.ones((9, 9), np.uint8)) > 70 for g in grays]  # bright strokes on something darker
    found = 0
    for seg in held:
        first, last = int(seg.start_s * 4), min(len(thin) - 1, int(seg.end_s * 4))
        x0 = min((k.x for k in seg.keyframes), default=(path.source_width - seg.width) / 2) * scale
        x1 = max((k.x for k in seg.keyframes), default=(path.source_width - seg.width) / 2) * scale + seg.width * scale
        for i in range(first, last):
            stay = thin[i] & thin[i + 1]
            stay[:, max(0, int(x0)):int(x1)] = False
            if stay.mean() > 0.0025 and stay.sum() > 0.6 * (thin[i][:, :max(0, int(x0))].sum() + thin[i][:, int(x1):].sum()):
                found += 1
                break
    if not found:
        return
    top, height = _without_bars([np.percentile(g, 98, axis=1) for g in grays], path.source_height)
    left, width = _without_bars([np.percentile(g, 98, axis=0) for g in grays], path.source_width)
    for seg in held:
        seg.strategy, seg.fit, seg.width, seg.height = Strategy.GENERAL, True, width, height
        seg.subject_width = seg.subject_top = seg.subject_bottom = seg.subject_cx = 0.0
        seg.keyframes = [CropKeyframe(t=seg.start_s, x=float(left), y=float(top))]
        plan.reading.append((seg.start_s, seg.end_s))
    plan.notes.append("the picture stays whole: there are words or drawings beside the face")


def _busy(grays: list) -> bool:
    import cv2
    import numpy as np

    return float(np.mean([(cv2.Canny(g, 80, 160) > 0).mean() for g in grays])) > 0.06


def _walks(grays: list) -> bool:
    """0.9.0: the camera itself moves: between looks at one shot no line stays where it was. A slide, a screen or a game has
    something that stands still (its letters, its numbers); a street filmed while walking has not."""
    import cv2
    import numpy as np

    if len(grays) < 4:
        return False
    edges = [cv2.Canny(g, 80, 160) > 0 for g in grays]
    lines = float(np.mean([e.mean() for e in edges]))
    if lines < 0.03 or float(np.median([np.abs(a.astype(np.int16) - b).mean() for a, b in itertools.pairwise(grays)])) < 6:
        return False
    wide = [cv2.dilate(e.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(np.float32) for e in edges]
    stays = edges[0] & (np.stack(wide).min(axis=0) > 0)
    # in a busy picture some lines meet by chance: only what stays beyond that counts, over all of it and in any one corner
    chance = np.prod([cv2.blur(w, (41, 41)) for w in wide[1:]], axis=0) * edges[0]
    more = (stays - chance).astype(np.float32)
    return float(more.mean()) < 0.035 * lines and float(cv2.resize(more, (16, 9), interpolation=cv2.INTER_AREA).max()) < 0.09


def _letters_in_a_line(grays: list) -> int:
    """0.9.0: how many thin bright shapes of one size stand side by side in the same place in all looks. A title that grew at
    its start, on gold glitter, was taken for a street filmed while walking and cut at its side ("CONCEP"). Measured: 10 on that
    title; at most 6 on 42 shots of streets with shop signs that had anything standing still."""
    import cv2
    import numpy as np

    if len(grays) < 3:
        return 0
    bright = np.min([cv2.morphologyEx(g, cv2.MORPH_TOPHAT, np.ones((13, 13), np.uint8)) for g in grays], axis=0) > 60
    count, _labels, stats, _ = cv2.connectedComponentsWithStats(bright.astype(np.uint8), connectivity=8)
    shapes = [(y + h / 2, h) for _x, y, _w, h, area in stats[1:count] if 8 <= h < 80 and area >= 16]
    return max((sum(abs(m - y) < 0.4 * h and 0.5 < k / h < 2 for m, k in shapes) for y, h in shapes), default=0)


def _standing_title(grays: list) -> list:
    """0.8.6: where the lines of a title are that stands still in the middle of a moving picture (gold glitter behind "The Judging:
    I. Concept"), as one row of counts per look; [] when there is none. A game's numbers stand still too, but around the edge."""
    import cv2
    import numpy as np

    if len(grays) < 4:
        return []
    edges = np.stack([cv2.dilate(cv2.Canny(g, 80, 160), np.ones((2, 2), np.uint8)) > 0 for g in grays])

    def still(some) -> np.ndarray:
        count, labels, stats, _ = cv2.connectedComponentsWithStats(some.all(axis=0).astype(np.uint8), connectivity=8)
        # specks that happened to meet are no letters
        return np.isin(labels, [i for i in range(1, count) if max(stats[i][2], stats[i][3]) >= 8])

    always = still(edges)
    h, w = always.shape
    middle = always[int(0.15 * h):int(0.85 * h), int(0.15 * w):int(0.85 * w)].sum()
    if always.mean() < 0.0015 or middle < 0.6 * always.sum():
        return []
    return [m.sum(axis=0) for m in (always, still(edges[:3]), still(edges[-3:])) if m.any()]  # a line may come later or go sooner


def _is_scenery(mezzanine: Path, plan: EditPlan, seg: CropSegment) -> bool:
    """A place, a walk, a game: nothing has to be read at the sides. A slide or a screen keeps its writing in one place."""
    kind = (plan.picture or {}).get("kind")
    if kind in ("scenery", "screen", "still"):
        return kind == "scenery"
    from . import source_subtitles

    try:
        a = plan.clip_start + seg.start_s
        return seg.duration_s >= 0.8 and not source_subtitles.detect_text_regions(mezzanine, a, a + seg.duration_s)
    except Exception as exc:  # noqa: BLE001 - then it is shown whole
        log.debug("Looking for writing in a shot failed: %s", exc)
        return False


def _liveliest(columns: list, path: CropPath, faces: list[tuple[float, float]] | None = None, width: int | None = None) -> tuple[int, int]:
    """(x, width) of the 4:5 window that holds the most of a shot; the middle, unless another place is clearly richer or
    has the people (``faces``: middle and width of each one seen in the shot)."""
    import numpy as np

    detail = np.mean(np.asarray(columns, dtype=np.float64), axis=0)
    n, width = len(detail), width or min(path.source_width, round(path.source_height * WIDE_WINDOW_RATIO / 2) * 2)
    span = max(1, round(width / path.source_width * n))
    held = np.convolve(detail, np.ones(span), mode="valid")
    middle = (n - span) / 2
    pull = held / max(1e-9, held.max()) - 0.35 * np.abs(np.arange(len(held)) - middle) / max(1.0, middle)
    for cx, w in faces or []:
        x = np.arange(len(held)) / n * path.source_width
        pull = pull + 0.7 * w / sum(f[1] for f in faces) * ((x < cx - 0.6 * w) & (cx + 0.6 * w < x + width))
    return round(int(np.argmax(pull)) / n * path.source_width), width


def _without_bars(lit: list, height: int) -> tuple[int, int]:
    """0.8.3: (top, height) of the picture without the black bars the video itself has above and below."""
    import numpy as np

    rows = np.flatnonzero(np.max(lit, axis=0) > 24) if lit else []
    if len(rows) < 2:
        return 0, height
    n = len(lit[0])
    top, bottom = rows[0] / n, (rows[-1] + 1) / n
    if top + 1 - bottom < 0.04 or bottom - top < 0.4:
        return 0, height
    first = round(top * height / 2) * 2
    return first, min(height - first, round((bottom - top) * height / 2) * 2)


def _tight_window(columns: list, path: CropPath, edge: float = 0.012, air: float = 0.02) -> tuple[int, int] | None:
    """0.8.3: (x, width) of the narrowest window that holds nearly all the detail of a shot that is kept whole,
    or None when that is (almost) the whole picture. A screen in a dark hall was a third of the frame between
    two blurred bars; without the empty walls beside it, it is shown a good deal larger. Never narrower than 4:5."""
    import numpy as np

    if not columns:
        return None
    detail = np.max(columns, axis=0)
    share = np.cumsum(detail) / detail.sum()
    n = len(detail)
    x0, x1 = int(np.searchsorted(share, edge)) / n, (int(np.searchsorted(share, 1 - edge)) + 1) / n
    x0, x1 = max(0.0, x0 - air), min(1.0, x1 + air)
    width = max((x1 - x0) * path.source_width, path.source_height * 0.8)
    if width > 0.88 * path.source_width:
        return None
    x = min(max(0.0, (x0 + x1) / 2 * path.source_width - width / 2), path.source_width - width)
    return round(x), round(width / 2) * 2


def on_output(plan: EditPlan, a: float, b: float) -> list[tuple[float, float]]:
    """Where the stretch ``a``..``b`` (clip time) is on the finished clip."""
    out, offset = [], 0.0
    for ka, kb in plan.keep:
        s, e = max(ka - plan.clip_start, a), min(kb - plan.clip_start, b)
        if e > s:
            out.append((offset + s - (ka - plan.clip_start), offset + e - (ka - plan.clip_start)))
        offset += kb - ka
    return out


def _pieces(plan: EditPlan, path: CropPath) -> list[tuple[float, float, CropSegment]]:
    pieces = []
    for a, b in plan.keep:
        ra, rb = a - plan.clip_start, b - plan.clip_start
        for seg in path.segments:
            pa, pb = max(ra, seg.start_s), min(rb, seg.end_s)
            if pb - pa > 0.05:
                pieces.append((round(pa, 4), round(pb, 4), seg))
    return pieces


#: how much of the making goes into the pictures when they are made in groups
GROUPS_SHARE = 0.55


def _in_groups(plan: EditPlan, path: CropPath, pieces: list, source: Path, shift: float, workspace: Path, words, size: int, *,
               source_fps: float | None, cancelled, on_progress) -> Path:
    """The pictures of all pieces, ``size`` pieces at a time, as files next to each other; gives the list FFmpeg reads them from."""
    frames = piece_frames(pieces, plan.fps)
    folder = workspace / "groups"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    if plan.grade_lut and Path(plan.grade_lut).exists():
        shutil.copyfile(plan.grade_lut, folder / Path(plan.grade_lut).name)
    voiced = sound_leads(plan, pieces, frames, words)
    plan.leads_used = len(voiced)
    count = max(1, -(-len(pieces) // size))
    edges = [round(k * len(pieces) / count) for k in range(count + 1)]
    names, total, done = [], sum(frames), 0
    for k in range(count):
        first, last = edges[k], edges[k + 1]
        inputs: list[str] = []
        for pa, pb, _seg in pieces[first:last]:
            inputs += ["-threads", "2", "-ss", f"{plan.clip_start + pa - shift:.4f}", "-t", f"{pb - pa + 0.25:.4f}", "-an", "-i", str(source)]
        leads, index = {}, last - first
        for n, many in voiced.items():
            if first <= n < last:
                inputs += ["-threads", "2", "-ss", f"{plan.clip_start + pieces[n - 1][1] - shift:.4f}", "-t", f"{many / plan.fps + 0.25:.4f}", "-an", "-i", str(source)]
                leads[n] = {"index": index, "frames": many}
                index += 1
        graph, _sound = build_filtergraph(plan, path, has_video=True, has_audio=False, subtitle_name=None, watermark_index=None, music_index=None,
                                          source_fps=source_fps, piece_inputs=True, leads=leads, only=(first, last))
        many, begun, name = sum(frames[first:last]), done, f"g{k:03d}.mkv"
        # nearly without loss and quick: the finished Short is made from it, and it is thrown away
        ffmpeg_tools.run([*inputs, "-filter_complex", graph, "-map", "[vcat]", "-r", _rate(plan.fps), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "8",
                          "-pix_fmt", "yuv420p", "-frames:v", str(many), str(folder / name)], duration_s=many / plan.fps, cancelled=cancelled, cwd=folder,
                         on_progress=lambda f, b=begun, m=many: on_progress((b + f * m) / total))
        done += many
        names.append(name)
    listing = folder / "all.txt"
    listing.write_text("".join(f"file '{n}'\n" for n in names), encoding="utf-8")
    return listing


def snap_to_frames(plan: EditPlan, info) -> None:
    """Move every cut onto a source picture (at most half a frame, 0.7.15). A cut between two
    pictures has no picture of its own: the first frame of the piece was then shown twice — a tiny
    freeze at about every second cut."""
    fps = info.fps or 0.0
    if fps <= 1:
        return
    offset = info.video_offset_s

    def snap(t: float) -> float:
        return round(offset + round((t - offset) * fps) / fps, 4)

    keep = []
    for a, b in plan.keep:
        sa, sb = snap(a), snap(b)
        if sb - sa >= 1 / fps:
            keep.append((sa, sb))
    if keep:
        plan.keep = keep


def piece_frames(pieces: list[tuple[float, float, CropSegment]], fps: float) -> list[int]:
    """Output frames per piece (0.7.15). Counted on the running total, so the edit never drifts:
    every piece is a whole number of frames, and the end of piece k is within half a frame of the
    true edit time. Video and audio of a piece get exactly this length, so they always stay
    together (before, each piece's video was rounded on its own and the audio was not, and the
    differences added up: the picture froze at the end while the sound went on)."""
    counts, total_s, done = [], 0.0, 0
    for pa, pb, _seg in pieces:
        total_s += pb - pa
        frames = max(1, round(total_s * fps) - done)
        counts.append(frames)
        done += frames
    return counts


def output_length(plan: EditPlan, path: CropPath) -> float:
    """The exact length of the rendered edit (whole frames)."""
    return sum(piece_frames(_pieces(plan, path), plan.fps)) / plan.fps


LEAD_S = 0.16


def sound_leads(plan: EditPlan, pieces: list, frames: list[int], words: list[dict]) -> dict[int, int]:
    """0.8.3: {piece: frames} that start on the picture of the piece before (a J-cut), so a jump to another
    moment is heard an instant before it is seen and feels like one thought. Only where the clip jumps over
    content, nothing is said in the source right after the cut (no lips without a voice), and there is no
    transition effect on it."""
    out: dict[int, int] = {}
    count = round(LEAD_S * plan.fps)
    if not plan.sound_leads or plan.transition in TRANSITIONS or split_layout(plan) is not None or plan.grade_lut:
        return out
    for n in range(1, len(pieces)):
        end, start = pieces[n - 1][1], pieces[n][0]
        if not (start - end >= TRANSITION_MIN_SKIP_S or start < end - 0.05) or frames[n] < 6 * count or frames[n - 1] < 3 * count:
            continue
        a = plan.clip_start + end
        if any(w["start"] < a + LEAD_S + 0.05 and w["end"] > a + 0.03 for w in words):
            continue
        out[n] = count
    return out


def piece_grade(plan: EditPlan, pa: float, pb: float, fps: float) -> str | None:
    """0.8.3: the colour filters of one piece: the correction of the shot it is from (or of each shot in it, for
    just as long as that shot is on screen), then the look they all share."""
    from . import grading

    here = [s for s in plan.grade_shots if s["filters"] and min(pb, s["end"]) - max(pa, s["start"]) > 0.02]
    inside = [s for s in plan.grade_shots if min(pb, s["end"]) - max(pa, s["start"]) > 0.02]
    chains = []
    if here and len({tuple(s["filters"]) for s in inside}) == 1:
        chains = [",".join(here[0]["filters"])]
    else:
        half = 0.5 / max(1.0, fps)  # a cut lies between two pictures
        chains = [grading.windowed(s["filters"], (s["start"] - pa - half) if s["start"] > pa else -1.0,
                                   (s["end"] - pa - half - 1e-4) if s["end"] < pb else 1e5) for s in here]
    return ",".join([*chains, *([plan.grade_chain] if plan.grade_chain else [])]) or None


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
        if flags[n] and any(a < pb and b > pa for a, b in plan.reading):
            flags[n] = False  # 0.9.0: no zoom on a slide: its first and last letters were cut
    return flags




def split_layout(plan: EditPlan) -> dict | None:
    layout = plan.layout or None
    return layout if layout and layout.get("kind") == "split" and plan.aspect == "9:16" else None


#: Template layouts: where the picture sits (shares of the height). The headline has its own band above
#: and the captions the one below, both inside the platforms' safe zone.
HEADLINE_PANEL = {"y": 0.235, "h": 0.49}
STACK_PANEL = {"y": 0.0, "h": 0.5}
#: 0.8.5 "explain": pictures that explain above, the speaker underneath for the whole clip
EXPLAIN_PANEL = {"y": 0.42, "h": 0.58, "explain": True, "background": "#000000"}
#: 0.8.5 "card": the picture as a rounded card on a page, like a post with a video in it
CARD_PANEL = {"y": 0.26, "h": 0.46, "inset": 0.045, "radius": 0.045}
#: 0.8.5 "title": the whole screen, with the headline staying at the top
TITLE_BAND = 0.25


def panel_for(template, title: str | None, library: list) -> dict | None:
    """The panel of a template's layout, or None for full-screen layouts. "stack" needs a second video
    from the media library (tag "gameplay", "satisfying", "background" or "loop"); 0.8.5: without one,
    the template's own loop (assets/loops), drawn for CLIPFORGE."""
    if template.layout == "explain":
        return dict(EXPLAIN_PANEL)
    if template.layout not in ("headline", "stack", "card"):
        return None
    if template.layout == "stack":
        from ..templates import STACK_TAGS

        second = next((c for c in library if {t.lower() for t in c.tags} & set(STACK_TAGS) and Path(c.path).exists()), None)
        if second is not None:
            return {**STACK_PANEL, "background": "blur", "second": second.path, "second_title": second.title}
        from ..templates import loop_file

        own = loop_file(template.second)
        return {**STACK_PANEL, "background": "blur", "second": str(own), "second_title": f"CLIPFORGE loop “{own.stem}”"}
    return {**(CARD_PANEL if template.layout == "card" else HEADLINE_PANEL), "background": template.background, **title_of(template, title)}


def title_of(template, title: str | None) -> dict:
    return {"title": (title or "").strip(), "title_style": template.title, "title_color": template.title_color, "title_box": template.title_box}


def title_for(template, title: str | None) -> dict | None:
    """0.8.5: the headline that stays over a full-screen picture ("title" layout)."""
    if template.layout != "title" or not (title or "").strip():
        return None
    return {"y": TITLE_BAND, "h": 1.0 - TITLE_BAND, **title_of(template, title)}


def set_panel(plan: EditPlan, panel: dict) -> None:
    """Switch the plan to a panel layout: effects that treat the whole screen as the picture are off."""
    if panel.get("note"):
        plan.notes.append(panel["note"])
    plan.panel = panel
    if panel.get("title"):
        plan.hook_text = None  # the headline already says it


def title_band(faces: list[tuple[float, float, float, float]], caption_top: float, least: float = 0.10) -> tuple[float, float] | None:
    """0.8.7: where the headline over a full-screen picture goes when a face is where it usually is: on the chest, between
    the chin and the captions; over the head, smaller, when only there is room. None: at the top, as usual. All in shares
    of the height; ``faces``: :func:`obstacle_spans`; ``least``: the lowest band that still reads well."""
    held = [f for f in faces if f[1] - f[0] > 0.05]
    # a face is found from the brows down: the forehead is a fifth more
    if not held or min(f[2] - 0.2 * (f[3] - f[2]) for f in held) >= TITLE_BAND - 0.01:
        return None
    first, last = max(f[3] for f in held) + 0.02, caption_top - 0.02  # (the span ends well under the chin)
    if last - first >= least:
        return first, min(last, first + 0.15)
    over = min(f[2] for f in held) - 0.03  # the hair begins above the face that was found
    return (0.07, over) if over >= 0.15 else None


def set_title(plan: EditPlan, title: dict) -> None:
    """The headline over a full-screen picture; the opening words on the screen would say the same twice."""
    plan.top_title, plan.hook_text = title, None


def _fit_place(plan: EditPlan, width: int, height: int) -> tuple[float, float]:
    """(top, height) of a fitted picture of this shape on the output frame, in shares of the height."""
    out_w, out_h = RATIOS[plan.aspect]
    y, h = (plan.panel["y"], plan.panel["h"]) if plan.panel else (0.0, 1.0)
    shown = min(h, out_w * height / max(1, width) / out_h)
    return y + (h - shown) / 2, shown


def panel_spans(plan: EditPlan, path: CropPath) -> list[tuple[float, float, float, float]]:
    """0.8.7: the faces of a picture that has the upper part of the screen for itself (over a game, say): an icon landed on
    the chin there. In the other layouts the words stand well clear of the picture."""
    if plan.panel["y"] > 0.02:
        return []
    h = plan.panel["h"]
    # (a fitted picture is already placed inside the panel)
    return obstacle_spans(plan, path) if any(s.fit for s in path.segments) else [(a, b, t * h, bt * h) for a, b, t, bt in obstacle_spans(plan, path)]


def apply_panel(path: CropPath, plan: EditPlan) -> None:
    """Every shot through a window of the panel's shape, still following the speaker's face."""
    out_w, out_h = RATIOS[plan.aspect]
    ratio = out_w / (plan.panel["h"] * out_h)
    src_w, src_h = path.source_width, path.source_height
    for seg in path.segments:
        if seg.fit and seg.width >= src_w and seg.height >= src_h:
            continue  # a shot that must stay whole (a group, a screen) is shown whole in the panel
        height = min(src_h, seg.height)
        width = round(height * ratio / 2) * 2
        if width > src_w:
            width, height = src_w // 2 * 2, min(src_h, round(src_w / ratio / 2) * 2)
        known = seg.subject_bottom > seg.subject_top
        face = (seg.subject_top + seg.subject_bottom) / 2 * seg.height if known else seg.height * 0.42
        keys = []
        for k in seg.keyframes or [CropKeyframe(t=seg.start_s, x=0.0, y=0.0)]:
            x = min(max(0.0, k.x + (seg.width - width) / 2), src_w - width)
            y = min(max(0.0, k.y + face - 0.42 * height), src_h - height) if height < seg.height else k.y
            keys.append(CropKeyframe(t=k.t, x=x, y=y))
        if known:
            shift = (seg.keyframes[0].y - keys[0].y) if seg.keyframes else 0.0
            top, bottom = seg.subject_top * seg.height + shift, seg.subject_bottom * seg.height + shift
            seg.subject_top, seg.subject_bottom = max(0.0, top / height), min(1.0, bottom / height)
        seg.keyframes, seg.width, seg.height, seg.fit, seg.zoom = keys, width, height, True, 0.0


def page_picture(panel: dict, width: int, height: int, path: Path) -> Path | None:
    """0.8.5: the page around a panel, as a picture with a hole for the video: one colour or two that flow into
    each other, and the hole's round corners. None when a plain page without round corners is enough."""
    colours = str(panel.get("background") or "blur").split(",")
    if colours == ["blur"] or len(colours) == 1 and not panel.get("radius"):
        return None
    import numpy as np
    from PIL import Image, ImageDraw

    a, b = (np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], float) for c in (colours[0], colours[-1]))
    y, x = np.mgrid[0:height, 0:width] / np.array([height, width])[:, None, None]
    k = np.clip(y * 0.8 + x * 0.2, 0, 1)[..., None]
    noise = np.random.default_rng(1).normal(0, 0.8, (height, width, 1)) if len(colours) > 1 else 0  # no bands in the flow
    page = Image.fromarray(np.clip(a * (1 - k) + b * k + noise, 0, 255).astype(np.uint8)).convert("RGBA")
    s, side = 2, float(panel.get("inset") or 0.0) * width
    hole = Image.new("L", (width * s, height * s), 255)
    ImageDraw.Draw(hole).rounded_rectangle([side * s, panel["y"] * height * s, (width - side) * s - 1, (panel["y"] + panel["h"]) * height * s - 1],
                                           radius=float(panel.get("radius") or 0.0) * width * s, fill=0)
    page.putalpha(hole.resize((width, height), Image.LANCZOS))
    page.save(path)
    return path


def second_video_chain(parts: list[str], current: str, plan: EditPlan, index: int, out_w: int, out_h: int, total: float,
                       fps: str) -> str:
    """The looping second video under the panel."""
    top = round((plan.panel["y"] + plan.panel["h"]) * out_h / 2) * 2
    parts.append(f"[{index}:v]fps={fps},scale={out_w}:{out_h - top}:force_original_aspect_ratio=increase:flags=lanczos,"
                 f"crop={out_w}:{out_h - top},setsar=1,format=yuv420p,trim=end={total:.3f},setpts=PTS-STARTPTS[second]")
    parts.append(f"{current}[second]overlay=0:{top}:eof_action=repeat[stacked]")
    return "[stacked]"


def dark_on_light(words: str, page: str | None) -> bool:
    def light(c: str) -> float:
        return sum(int(c[i:i + 2], 16) * k for i, k in ((1, 0.3), (3, 0.59), (5, 0.11)))

    return bool(page and page.startswith("#") and light(page.split(",")[-1]) > 170 and light(words) < 110)


def mark_place(near: list, a: float, b: float, bottom: float, tall: float, *, title: bool) -> tuple[float, float] | None:
    """0.8.5: where an icon or a mark goes when the face is right above the captions, so that it never lands on the
    chin: beside the forehead, at the left edge (shares of the picture). None: above the captions, as usual.
    ``near``: :func:`obstacle_spans`; ``bottom``: where it would end; ``tall``: its height."""
    hit = [f for f in near if f[0] < b and f[1] > a and f[3] > bottom - tall + 0.012 and f[2] < bottom]
    return (0.13, 0.33 if title else 0.2) if hit else None


def _round_box(x0: float, y0: float, x1: float, y1: float, r: float, upper: bool = True, lower: bool = True) -> str:
    """A rounded rectangle as an ASS drawing."""
    k, a, b = 0.45 * r, r if upper else 0, r if lower else 0
    ka, kb = (k if upper else 0), (k if lower else 0)
    p = [("m", x0 + a, y0), ("l", x1 - a, y0), ("b", x1 - ka, y0, x1, y0 + ka, x1, y0 + a), ("l", x1, y1 - b), ("b", x1, y1 - kb, x1 - kb, y1, x1 - b, y1),
         ("l", x0 + b, y1), ("b", x0 + kb, y1, x0, y1 - kb, x0, y1 - b), ("l", x0, y0 + a), ("b", x0, y0 + ka, x0 + ka, y0, x0 + a, y0)]
    return " ".join(" ".join([q[0], *(str(round(v)) for v in q[1:])]) for q in p)


def add_headline(ass_path: Path, panel: dict, seconds: float, *, width: int, height: int, font: str = "",
                 away: list[tuple[float, float]] | None = None) -> Path:
    """The template's headline: up to three lines in the band above the picture, for the whole clip.
    "box" words in a box, "plain" words, 0.8.5 "question" a card with a coloured top like a question to the viewer,
    "post" like the words of a post: to the left, not in capitals. ``away``: when something else fills the whole screen."""
    import pysubs2

    from .speech import font_for

    look = panel.get("title_style")
    text = " ".join(str(panel["title"]).split())
    subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path.exists() else pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    family, file = vcaptions.FONTS.get(font, ("Montserrat", vcaptions.FONTS["montserrat"][1]))[:2]
    script = font_for(text, file)
    if script:
        family, file = script[0], script[1]
    words, lines = text.split(), []
    limit = max(16, -(-len(text) // min(3, max(1, -(-len(text) // 24)))) + 3)
    for word in words:
        if lines and len(lines[-1]) + 1 + len(word) <= limit:
            lines[-1] += " " + word
        else:
            lines.append(word)
    if len(lines) > 3:
        lines = [*lines[:2], " ".join(lines[2:])]
        lines[2] = lines[2] if len(lines[2]) <= limit + 4 else lines[2][:limit].rsplit(" ", 1)[0] + "…"
    widest = max(vcaptions.line_width(line, file) for line in lines) * 1.03  # of the font size
    band_top, band_bottom = (v * height for v in panel.get("band") or (0.095, panel["y"] - 0.012))
    bar = 0.026 * height if look == "question" else 0.0  # the card's coloured top
    size = min(height * 0.05, width * (0.83 if look == "question" else 0.84) / widest,
               (band_bottom - band_top - bar) / (len(lines) * 1.08 + (0.5 if look == "question" else 0.3)))
    style = pysubs2.SSAStyle()
    style.fontname, style.fontsize, style.bold = family, round(size), False
    style.primarycolor = vcaptions.hex_to_ass(panel["title_color"])
    boxed = look == "box"
    style.borderstyle = 3 if boxed else 1
    style.outlinecolor = vcaptions.hex_to_ass(panel["title_box"])
    style.outline, style.shadow = (round(size * 0.24, 1) if boxed else 0), 0
    if look == "plain" and panel["h"] + panel["y"] >= 0.999:  # plain words over a picture need an edge of their own
        style.outline, style.outlinecolor = round(size * 0.07, 1), pysubs2.Color(0, 0, 0, 40)
    style.alignment = pysubs2.Alignment.MIDDLE_LEFT if look == "post" else pysubs2.Alignment.MIDDLE_CENTER
    if family == "Noto Naskh Arabic":
        style.encoding = -1
        if look == "post":
            style.alignment = pysubs2.Alignment.MIDDLE_RIGHT
    subs.styles["Headline"] = style
    x, y = width // 2, round((band_top + band_bottom) / 2)
    if look == "post":
        x = round(width * (0.94 if family == "Noto Naskh Arabic" else 0.06))
        y = round(band_bottom - len(lines) * size * 0.62)
    before = len(subs.events)
    end = pysubs2.make_time(s=seconds)
    if look == "question":
        tall = bar + (len(lines) * 1.08 + 0.5) * size
        wide = min(width * 0.94, max(width * 0.56, widest * size + size * 1.3))
        x0, x1, y0 = (width - wide) / 2, (width + wide) / 2, (band_top + band_bottom - tall) / 2
        r = 0.028 * width
        subs.styles["HeadlineCard"] = pysubs2.SSAStyle(fontname=family, fontsize=20, outline=0, shadow=0, alignment=pysubs2.Alignment.TOP_LEFT)

        def colour(value: str) -> str:
            c = vcaptions.hex_to_ass(value)
            return f"\\1c&H{c.b:02X}{c.g:02X}{c.r:02X}&"

        subs.events.append(pysubs2.SSAEvent(start=0, end=end, style="HeadlineCard", layer=7, text=f"{{\\pos(0,0){colour('#FFFFFF')}\\p1}}{_round_box(x0, y0, x1, y0 + tall, r)}"))
        subs.events.append(pysubs2.SSAEvent(start=0, end=end, style="HeadlineCard", layer=8, text=f"{{\\pos(0,0){colour(panel['title_box'])}\\p1}}{_round_box(x0, y0, x1, y0 + bar, r, lower=False)}"))
        for k in range(3):  # three dots, as on a window
            cx, cy, d = x0 + r * (1.1 + k * 0.95), y0 + bar / 2, 0.009 * width
            subs.events.append(pysubs2.SSAEvent(start=0, end=end, style="HeadlineCard", layer=9, text=f"{{\\pos(0,0)\\1a&H50&{colour('#FFFFFF')}\\p1}}{_round_box(cx - d, cy - d, cx + d, cy + d, d)}"))
        y = round(y0 + bar + (tall - bar) / 2)
    subs.events.append(pysubs2.SSAEvent(start=0, end=end, style="Headline", layer=9,
                                        text=f"{{\\pos({x},{y})}}" + r"\N".join(lines)))
    if away:
        shown, at = [], 0.0
        for a, b in sorted(away):
            if a - at > 0.4:
                shown.append((at, a))
            at = max(at, b)
        if seconds - at > 0.4:
            shown.append((at, seconds))
        parts, subs.events[before:] = subs.events[before:], []
        for a, b in shown:
            for e in parts:
                copy = e.copy()
                copy.start, copy.end = pysubs2.make_time(s=a), pysubs2.make_time(s=b)
                subs.events.append(copy)
    subs.save(str(ass_path), encoding="utf-8")
    return ass_path


#: 0.8.4: the upper person's share of the height when they are the larger one.
LEAD_SHARE = 0.62


def split_view(plan: EditPlan, start_s: float, end_s: float) -> dict:
    """What a two-person clip shows during these seconds of the edit window."""
    middle = plan.clip_start + (start_s + end_s) / 2
    views = (split_layout(plan) or {}).get("views") or []
    return next((v for v in views if v["start"] <= middle < v["end"]), {"kind": "half", "person": None})


def view_spans(plan: EditPlan, path: CropPath, *, both: bool = False) -> list[tuple[float, float, float, float]]:
    """Like :func:`obstacle_spans` while the picture follows who talks: the face when one person fills the frame
    (speakers.person_box puts the eyes at 38 % of the height, a small picture less far down: ``heads`` says where).
    ``both`` (0.8.6): also the two faces while both people show, one above the other."""
    spans, done = [], 0.0
    layout = split_layout(plan) or {}
    heads = layout.get("heads") or []

    def face(box: dict, who: int | None) -> tuple[float, float]:
        if who is None or who >= len(heads):
            return 0.2, 0.62
        _x, y, side = heads[who]
        return max(0.0, (y - 0.75 * side - box["y"]) / box["h"]), min(1.0, (y + 0.75 * side - box["y"]) / box["h"])

    pieces = _pieces(plan, path)
    for (pa, pb, _seg), count in zip(pieces, piece_frames(pieces, plan.fps), strict=True):
        view = split_view(plan, pa, pb)
        who, ends = view.get("person"), done + count / plan.fps
        if view["kind"] in ("full", "close"):
            boxes = view.get("boxes") and view["boxes"] * 2 or layout.get(view["kind"]) or []
            spans.append((done, ends, *(face(boxes[who], who) if who is not None and who < len(boxes) else (0.2, 0.62))))
        elif both and heads and view["kind"] != "whole":
            seam = LEAD_SHARE if view["kind"] == "lead" else 0.5
            for n, (y0, tall) in enumerate(((0.0, seam), (seam, 1 - seam))):
                top, bottom = face((view.get("boxes") or [layout["top"], layout["bottom"]])[n], n)
                spans.append((done, ends, y0 + top * tall, y0 + bottom * tall))
        done += count / plan.fps
    return spans


def split_caption_placement(plan: EditPlan, path: CropPath, usual: float):
    """0.8.4: captions on the seam while both people show, in their usual place while one fills the frame."""
    spans, done = [], 0.0
    pieces = _pieces(plan, path)
    for (pa, pb, _seg), count in zip(pieces, piece_frames(pieces, plan.fps), strict=True):
        kind = split_view(plan, pa, pb)["kind"]
        spans.append((done, done + count / plan.fps, {"half": 0.47, "lead": 1 - LEAD_SHARE - 0.03}.get(kind, usual)))
        done += count / plan.fps

    def place(start: float, end: float, _block: float) -> float | None:
        middle = (start + end) / 2
        return next((margin for a, b, margin in spans if a <= middle < b), None)

    place.moved = 0
    place.breaks = [a for a, _b, _m in spans[1:]]
    return place


def _reshaped(box: dict, aspect: float) -> dict:
    """The same middle of a crop box in another shape, never larger than the box."""
    w, h = (box["w"], box["w"] / aspect) if box["w"] / box["h"] < aspect else (box["h"] * aspect, box["h"])
    w, h = int(w) // 2 * 2, int(h) // 2 * 2
    # the eyes sit at 42 % of the half: keep them there
    return {"w": w, "h": h, "x": box["x"] + (box["w"] - w) // 2, "y": box["y"] + round((box["h"] - h) * 0.42)}


def split_piece_chain(trim: str, n: int, layout: dict, out_w: int, out_h: int, fps: str | float = FPS,
                      view: dict | None = None) -> list[str]:
    """Two people, one above the other: each half is a face-safe crop of the source frame, with a
    thin divider between them. 0.8.4: or one of them alone (``view``)."""
    kind = (view or {}).get("kind", "half")
    own = (view or {}).get("boxes") or []
    if kind == "whole":  # 0.8.6: neither of the two is in this shot (a title, a film): all of it over a blurred fill
        return [f"{trim},split=2[sa{n}][sb{n}]",
                f"[sa{n}]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},boxblur=40:2,setsar=1[st{n}]",
                f"[sb{n}]scale={out_w}:-2:flags=lanczos,setsar=1[sbo{n}]",
                f"[st{n}][sbo{n}]overlay=0:(H-h)/2,setsar=1,format=yuv420p,fps={fps}[v{n}]"]
    if kind in ("full", "close") and layout.get(kind):
        box = own[0] if own else layout[kind][view.get("person") or 0]
        sharpen = upscale_sharpen(out_h / box["h"])
        return [(f"{trim},crop={box['w']}:{box['h']}:{box['x']}:{box['y']},{sharpen + ',' if sharpen else ''}"
                 f"scale={out_w}:{out_h}:flags=lanczos,setsar=1,format=yuv420p,fps={fps}[v{n}]")]
    half = out_h // 2
    top, bottom = own if len(own) == 2 else (layout["top"], layout["bottom"])
    if kind == "lead":
        half = round(out_h * LEAD_SHARE / 2) * 2
        top, bottom = _reshaped(top, out_w / half), _reshaped(bottom, out_w / (out_h - half))
    return [
        f"{trim},split=2[sa{n}][sb{n}]",
        f"[sa{n}]crop={top['w']}:{top['h']}:{top['x']}:{top['y']},scale={out_w}:{half}:flags=lanczos,setsar=1[st{n}]",
        (f"[sb{n}]crop={bottom['w']}:{bottom['h']}:{bottom['x']}:{bottom['y']},scale={out_w}:{out_h - half}:flags=lanczos,"
        f"setsar=1[sbo{n}]"),
        (f"[st{n}][sbo{n}]vstack=inputs=2,drawbox=x=0:y={half - 3}:w={out_w}:h=6:color=black@0.85:t=fill,"
        f"setsar=1,format=yuv420p,fps={fps}[v{n}]"),
    ]


def soft_background(out_w: int, out_h: int) -> str:
    """The picture as a soft, slightly darker wash behind itself. 0.9.0: made from a small copy, which is quicker and really soft:
    behind a face in close-up a giant eye had looked out of the old blur."""
    w, h = round(out_w / 16) * 2, round(out_h / 16) * 2
    return (f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=area,crop={w}:{h},boxblur=luma_radius={round(w * 0.11)}:luma_power=3:"
            f"chroma_radius={round(w * 0.05)}:chroma_power=3,scale={out_w}:{out_h}:flags=bicubic,eq=brightness=-0.05")


def tile_chain(trim: str, k: int | str, seg: CropSegment, path: CropPath, plan: EditPlan, pa: float, pb: float, out_w: int, out_h: int,
               interpolate: bool) -> list[str]:
    """0.8.6: several windows of one shot, one above the other, with a thin line between them."""
    n = len(seg.tiles)
    chain = [f"{trim},split={n}" + "".join(f"[g{k}_{i}]" for i in range(n))]
    for i, tile in enumerate(seg.tiles):
        s = tile.segment
        cut = CropSegment(start_s=pa, end_s=pb, width=s.width, height=s.height, keyframes=s.keyframes, strategy=s.strategy)
        sharpen = upscale_sharpen(tile.h / max(1, s.height)) if plan.sharpen_upscale else ""
        chain.append(f"[g{k}_{i}]{_smooth_crop(plan, cut, path, interpolate) or segment_crop_filter(cut, relative=True)},"
                     f"{sharpen + ',' if sharpen else ''}scale={tile.w}:{tile.h}:flags=lanczos{',' + COLOR_BOOST if plan.color_boost else ''},setsar=1[t{k}_{i}]")
    lines = "".join(f",drawbox=x=0:y={t.y - 3}:w={out_w}:h=6:color=black@0.85:t=fill" for t in seg.tiles[1:])
    chain.append("".join(f"[t{k}_{i}]" for i in range(n)) + f"vstack=inputs={n}{lines},setsar=1,format=yuv420p[v{k}]")
    return chain


def tile_spans(plan: EditPlan, path: CropPath) -> list[tuple[float, float, CropSegment]]:
    """(start, end, segment) on the output timeline while several people show in rows."""
    spans, done = [], 0.0
    pieces = _pieces(plan, path)
    for (_pa, _pb, seg), count in zip(pieces, piece_frames(pieces, plan.fps), strict=True):
        if seg.tiles:
            spans.append((done, done + count / plan.fps, seg))
        done += count / plan.fps
    return spans


def on_the_seam(plan: EditPlan, path: CropPath, elsewhere):
    """0.8.6: while people show in rows, the captions sit on the line between two rows; else where ``elsewhere`` puts them."""
    spans = tile_spans(plan, path)
    if not spans:
        return elsewhere
    # a card over the whole screen has no rows: on the line between them the words stood on its number
    covered = [(float(b["start"]), float(b["end"])) for b in plan.broll if b.get("scene") and not b.get("share")]

    def place(start: float, end: float, block: float) -> float | None:
        middle = (start + end) / 2
        if any(a <= middle < b for a, b in covered):
            return None  # the usual place
        seg = next((s for a, b, s in spans if a <= middle < b), None)
        if seg is None:
            found = elsewhere(start, end, block) if elsewhere else None
            place.moved = getattr(elsewhere, "moved", 0)
            return found
        height = sum(t.h for t in seg.tiles)
        seam = seg.tiles[-1].y / height if len(seg.tiles) > 2 else seg.tiles[1].y / height
        return round(1 - seam - block / 2, 4)

    place.moved = getattr(elsewhere, "moved", 0)
    place.breaks = sorted({t for a, b, *_s in [*spans, *covered] for t in (a, b) if t > 0.05} | set(getattr(elsewhere, "breaks", []) or []))
    return place


def motion_chain(parts: list[str], current: str, effects: list[dict], out_w: int, out_h: int, total: float, *,
                 fps: float = FPS) -> str:
    """Eased zooms (visual.motion): for each effect a zoomed copy of its frames is laid over the
    edit while it runs. The zoom curve is analytic (smooth by construction) and drawn with
    sub-pixel precision by the ``perspective`` filter, centred on the effect's focus point."""
    from ..visual import motion as vmotion
    from ..visual.contracts import MotionEffect

    # 0.7.40: all the zooms in one filter (see vmotion.combined_perspective): flat memory however many
    usable = []
    for raw in effects:
        e = MotionEffect(**raw)
        a, b = max(0.0, e.start), min(total, e.end)
        if b - a >= 0.2:
            usable.append(e.model_copy(update={"start": a, "end": b}))
    one = vmotion.combined_perspective(sorted(usable, key=lambda e: e.start), fps=fps)
    if one is not None:
        parts.append(f"{current}{one},setsar=1[mo]")
        return "[mo]"
    for n, raw in enumerate(effects):
        e = MotionEffect(**raw)
        a, b = max(0.0, e.start), min(total, e.end)
        if b - a < 0.2:
            continue
        if e.attack_s <= 0 and e.release_s <= 0:
            # 0.7.15: a zoom that holds one size (pacing / payoff punch-ins) is a plain crop of the
            # window at the focus point, enlarged with lanczos: the same window as ``perspective``
            # gives, sharper, and at a small fraction of its work (measured 1080x1920: perspective
            # cubic ~15 ms a frame, crop + scale ~0 ms). Eased zooms keep ``perspective``.
            zoom = max(1.0, e.scale)
            cw, ch = max(2, round(out_w / zoom / 2) * 2), max(2, round(out_h / zoom / 2) * 2)
            zoomed = (f"crop={cw}:{ch}:{round((out_w - cw) * e.focus_x)}:{round((out_h - ch) * e.focus_y)},"
                      f"scale={out_w}:{out_h}:flags=lanczos")
        else:
            zoomed = vmotion.perspective_filter(e, fps=fps, offset_s=a)
        parts.append(f"{current}split=2[mb{n}][ms{n}]")
        parts.append(f"[ms{n}]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS+{a:.3f}/TB,"
                     f"{zoomed},setsar=1[mz{n}]")
        parts.append(f"[mb{n}][mz{n}]overlay=0:0:eof_action=pass:enable='between(t,{a:.3f},{b:.3f})'[mo{n}]")
        current = f"[mo{n}]"
    return current


#: 0.7.20: the colour boost.
COLOR_BOOST = "eq=contrast=1.05:saturation=1.12:gamma=1.02"

#: 0.7.20 transitions: (filter, seconds before the cut, seconds after it).
TRANSITIONS = {
    "flash": ("drawbox=x=0:y=0:w=iw:h=ih:color=white@0.75:t=fill", 0.0, 0.07),
    "dip": ("drawbox=x=0:y=0:w=iw:h=ih:color=black@0.55:t=fill", 0.04, 0.06),
    "blur": ("boxblur=luma_radius=14:luma_power=1:chroma_radius=10:chroma_power=1", 0.06, 0.1),
    # 0.8.7: photographers: three flashes, one after the other
    "paparazzi": ("drawbox=x=0:y=0:w=iw:h=ih:color=white@0.85:t=fill", 0.0, 0.05),
}
#: When the flashes of a transition go off, after the cut (seconds).
FLASHES = {"paparazzi": (0.0, 0.13, 0.31)}
#: A transition only where the clip skips at least this much of the source (a removed pause stays a
#: plain cut), and at most one every this many seconds, never in the first or last second.
TRANSITION_MIN_SKIP_S = 1.2
TRANSITION_SPACING_S = 5.0


#: 0.7.20 bottom focus blur: from this height down the picture blurs (fully from BLUR_FULL down)
#: and darkens a little, so the eye goes up to the speaker and the captions read steadily.
BLUR_FROM, BLUR_FULL = 0.70, 0.90


def _bottom_ramp(parts: list[str], label: str, out_w: int, out_h: int, total: float, fps: str,
                 start: float, full: float, peak: int = 255, crop_top: int = 0) -> None:
    """A still vertical alpha ramp (0 above ``start``, ``peak`` from ``full`` down), made once and
    repeated for the whole clip, as ``label`` (only from ``crop_top`` down when given)."""
    a, b = round(out_h * start) - crop_top, round(out_h * full) - crop_top
    parts.append(f"color=c=black:s={out_w}x{out_h - crop_top}:r={fps}:d=0.1,format=gray,"
                 f"geq=lum='if(lt(Y,{a}),0,if(gt(Y,{b}),{peak},{peak}*(Y-{a})/{b - a}))',"
                 f"loop=loop=-1:size=1,trim=duration={total + 0.5:.3f},setpts=N/({fps})/TB[{label}]")


def bottom_blur_chain(parts: list[str], current: str, out_w: int, out_h: int, total: float, *, fps: str, away: list[tuple[float, float]] | None = None) -> str:
    """A soft blur rising from the bottom of the frame: a blurred, slightly darker copy laid over the
    picture with a ramp as its alpha (alpha, not maskedmerge: a grey mask there blends the colour
    planes of the whole frame)."""
    # 0.7.60: only the band that shows the blur is blurred (from a little above where the ramp starts:
    # the blur reaches 36 px, the band starts 64 px higher), not the whole frame: the same picture
    # for a third of the work.
    top = max(0, (round(out_h * BLUR_FROM) - 64) // 2 * 2)
    parts.append(f"{current}split=2[bbsharp][bbsoft]")
    parts.append(f"[bbsoft]crop={out_w}:{out_h - top}:0:{top},"
                 "boxblur=luma_radius=18:luma_power=2:chroma_radius=12:chroma_power=2,"
                 "eq=brightness=-0.05,format=yuva420p[bbblur]")
    _bottom_ramp(parts, "bbmask", out_w, out_h, total, fps, BLUR_FROM, BLUR_FULL, crop_top=top)
    parts.append("[bbblur][bbmask]alphamerge[bbalpha]")
    # 0.8.6: not while people show in rows: the lowest row is a person, not the bottom of a picture
    on = f":enable='not({'+'.join(f'between(t,{a:.3f},{b:.3f})' for a, b in away)})'" if away else ""
    parts.append(f"[bbsharp][bbalpha]overlay=0:{top}:format=yuv420{on}[vbb]")
    return "[vbb]"


#: 0.7.20 bottom dark fade: black rising from the bottom (up to this opacity at the very bottom).
FADE_FROM, FADE_FULL, FADE_PEAK = 0.62, 1.0, 190


def bottom_fade_chain(parts: list[str], current: str, out_w: int, out_h: int, total: float, *, fps: str) -> str:
    """A soft dark fade rising from the bottom of the frame (the captions read on any footage)."""
    parts.append(f"color=c=black:s={out_w}x{out_h}:r={fps}:d=0.1,format=yuva420p,"
                 f"loop=loop=-1:size=1,trim=duration={total + 0.5:.3f},setpts=N/({fps})/TB[bfblack]")
    _bottom_ramp(parts, "bfmask", out_w, out_h, total, fps, FADE_FROM, FADE_FULL, FADE_PEAK)
    parts.append("[bfblack][bfmask]alphamerge[bfalpha]")
    parts.append(f"{current}[bfalpha]overlay=0:0:format=yuv420[vbf]")
    return "[vbf]"


def transition_times(pieces: list, frames: list[int], fps: float) -> list[float]:
    """Output times of the cuts that jump over skipped content (or go back in time, a reordered
    clip), for transitions."""
    times, t, last = [], 0.0, -TRANSITION_SPACING_S
    total = sum(frames) / fps
    for n in range(len(pieces) - 1):
        t += frames[n] / fps
        skip = pieces[n + 1][0] - pieces[n][1]
        if (skip >= TRANSITION_MIN_SKIP_S or skip < -0.05) and 1.0 <= t <= total - 1.0 and t - last >= TRANSITION_SPACING_S:
            times.append(round(t, 3))
            last = t
    return times


def flash_moments(cuts: list[float], strong: list[float], total: float) -> list[float]:
    """0.8.7: when the photographers flash: as the Short opens, on its jumps and on its strong words, never close together."""
    times: list[float] = []
    for at in [0.4, *cuts, *sorted(strong)]:
        if 0.3 <= at <= total - 1.0 and all(abs(at - other) >= 3.5 for other in times):
            times.append(round(at, 3))
    return sorted(times)


def transition_chain(parts: list[str], current: str, times: list[float], kind: str) -> str:
    """0.7.20: a short flash, dip to black or blur around each cut in ``times``."""
    if not times:
        return current
    effect, before, after = TRANSITIONS[kind]
    window = "+".join(f"between(t,{max(0.0, c - before):.3f},{c + after:.3f})" for cut in times for c in (cut + late for late in FLASHES.get(kind, (0.0,))))
    parts.append(f"{current}{effect}:enable='{window}'[vtr]")
    return "[vtr]"


#: 0.8.3: how long B-roll takes to come in and leave.
BROLL_IN_S, SHARE_IN_S = 0.24, 0.34


def _slide(a: float, b: float, d: float) -> str:
    """0 -> 1 -> 0 between ``a`` and ``b``: eased (cubic) in and out over ``d`` seconds."""
    return f"(1-pow(1-clip((t-{a:.3f})/{d:.3f}\\,0\\,1)\\,3))*(1-pow(clip((t-{b - d * 0.8:.3f})/{d * 0.8:.3f}\\,0\\,1)\\,3))"


def share_chain(parts: list[str], current: str, raw: dict, index: int, n: int, out_w: int, out_h: int, *, fps: str | float) -> str:
    """0.8.3: a scene above the speaker. The picture slides down (never over its own face), the scene comes in
    from the top edge, and both go back: nothing is cut away, so the speaker keeps talking in view."""
    a, b = float(raw["start"]), float(raw["end"])
    rows, shift, p = round(out_h * raw["share"] / 2) * 2, round(out_h * raw.get("shift", 0.0)), "1" if raw.get("stays") else _slide(a, b, SHARE_IN_S)
    window = f"enable='between(t,{a:.3f},{b:.3f})'"
    if shift > 1:
        # 0.9.0: both copies run side by side. With only the frames of the scene in the second one, FFmpeg kept every picture up
        # to it: 6 GB for a scene at 80 seconds, a gigabyte and more for one in an ordinary Short.
        parts.append(f"{current}split=2[sa{n}][sb{n}]")
        parts.append(f"[sa{n}][sb{n}]overlay=x=0:y='{shift}*{p}':eof_action=pass:{window}[sd{n}]")
        current = f"[sd{n}]"
    parts.append(f"[{index}:v]scale={out_w}:{rows}:force_original_aspect_ratio=increase:flags=lanczos,crop={out_w}:{rows},setsar=1,fps={fps},format=yuv420p,setpts=PTS-STARTPTS+{a:.3f}/TB[br{n}]")
    parts.append(f"{current}[br{n}]overlay=x=0:y='{rows}*({p}-1)':eof_action=pass:{window}[bo{n}]")
    return f"[bo{n}]"


def broll_chain(parts: list[str], current: str, placements: list[dict], indices: list[int], out_w: int,
                out_h: int, *, fps: str | float = FPS) -> str:
    """B-roll cutaways over the edit (the dialogue audio is untouched): each library clip is
    scaled to cover the frame, retimed to its slot and shown only during it."""
    for n, (raw, index) in enumerate(zip(placements, indices, strict=True)):
        a, b = float(raw["start"]), float(raw["end"])
        if raw.get("share"):
            current = share_chain(parts, current, raw, index, n, out_w, out_h, fps=fps)
            continue
        parts.append(f"[{index}:v]scale={out_w}:{out_h}:force_original_aspect_ratio=increase:flags=lanczos,"
                     f"crop={out_w}:{out_h},setsar=1,fps={fps},format=yuv420p,setpts=PTS-STARTPTS+{a:.3f}/TB[br{n}]")
        # 0.8.3: a found or library picture pushes in from the side (every second one from the other side) and
        # is cut away on the voice; a scene draws its own way in
        side = 0 if raw.get("scene") or b - a < 1.0 else (1 if n % 2 == 0 else -1)
        x = f"'{side * out_w}*pow(1-clip((t-{a:.3f})/{BROLL_IN_S}\\,0\\,1)\\,3)'" if side else "0"
        parts.append(f"{current}[br{n}]overlay={x}:0:eof_action=pass:enable='between(t,{a:.3f},{b:.3f})'[bo{n}]")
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
                      source_fps: float | None = None, piece_inputs: bool = False, second_index: int | None = None, page_index: int | None = None, sound_index: int | None = None, voice_index: int | None = None,
                      sfx_inputs: dict[str, int] | None = None, icons: list | None = None,
                      cards: list | None = None, extras=None, leads: dict[int, dict] | None = None,
                      ads: list | None = None, ad_indices: list[int] | None = None,
                      only: tuple[int, int] | None = None, joined: int | None = None) -> tuple[str, str]:
    """Build the filter graph. With ``still_at`` a caption- and watermark-free frame of the
    reframed edit is also exposed as ``[still]`` (used for thumbnails). ``source_fps`` is the
    mezzanine's frame rate (motion interpolation only applies above it).

    ``piece_inputs`` (0.7.15): input ``n`` is piece ``n`` already cut out of the source (``-ss``/``-t``
    per piece, see :func:`render`). Before, every piece was trimmed out of one shared input: FFmpeg
    then keeps every decoded frame that a later piece still needs, and memory grew with every cut
    (20 cuts took 8 GB, 40 crashed). Per-piece inputs keep it flat (40 cuts: 2.6 GB).

    ``only`` (0.9.0): just the pictures of the pieces ``only[0]`` up to ``only[1]`` as ``[vcat]`` (input 0 is the first of
    them). ``joined``: the input that already holds the pictures of all pieces, made that way (see :func:`_in_groups`)."""
    out_w, out_h = RATIOS[plan.aspect]
    fps = _rate(plan.fps)
    pieces = _pieces(plan, path)
    frames = piece_frames(pieces, plan.fps)
    punched = punch_flags(plan, pieces)
    # Frame rate first, so crop moves are computed for every output frame. Above the source's
    # rate with ``interpolate``, new in-between frames are made from the motion instead (per
    # piece, so nothing is ever interpolated across a cut).
    interpolate = bool(plan.interpolate and source_fps and plan.fps > source_fps + 0.5)
    # ``start_time=0``: output frame k of a piece is the source picture at (piece start + k / fps).
    rate = (f"minterpolate=fps={fps}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1" if interpolate
            else f"fps=fps={fps}:start_time=0")
    parts: list[str] = []
    vlabels, alabels = [], []
    total = sum(frames) / plan.fps
    leads = leads or {}

    def picture(k: int | str, index: int, pa: float, pb: float, seg: CropSegment, punch: bool, first: int, last: int,
                grade: str | None) -> None:
        """The picture of one piece as ``[vx{k}]``: its frames ``first`` up to ``last``."""
        # The piece's clock starts at its cut point, NOT at its first picture (0.7.15): the first
        # picture after a cut is up to one frame later, and "PTS-STARTPTS" pulled the picture
        # that much ahead of the sound at every cut (measured: 18-29 ms on average, 54 ms worst).
        trim = (f"[{index}:v]setpts=PTS" if piece_inputs
                else f"[0:v]trim=start={pa:.4f}:end={pb:.4f},setpts=PTS-{pa:.4f}/TB")
        if split_layout(plan) is not None:  # the layout replaces single-subject framing
            parts.extend(split_piece_chain(f"{trim},{rate}", k, split_layout(plan), out_w, out_h, fps, split_view(plan, pa, pb)))
        elif seg.tiles:
            parts.extend(tile_chain(f"{trim},{rate}{',' + grade if grade else ''}", k, seg, path, plan, pa, pb, out_w, out_h, interpolate))
        elif seg.fit:
            # The whole frame — or, for "auto" framing of square and close-up shots, a wider
            # window of it — over a blurred fill.
            window = ""
            if seg.width < path.source_width or seg.height < path.source_height:
                piece_seg = CropSegment(start_s=pa, end_s=pb, width=seg.width, height=seg.height,
                                        keyframes=seg.keyframes, strategy=seg.strategy)
                window = f",{segment_crop_filter(piece_seg, relative=True)}"
            box_h = round(plan.panel["h"] * out_h / 2) * 2 if plan.panel else out_h
            box_y = round(plan.panel["y"] * out_h / 2) * 2 if plan.panel else 0
            fit_sharpen = upscale_sharpen(min(out_w / max(1, seg.width), box_h / max(1, seg.height)))
            fit_sharpen = f"{fit_sharpen}," if plan.sharpen_upscale and fit_sharpen else ""
            parts.append(f"{trim},{rate}{window}{',' + grade if grade else ''}[s{k}]")
            solid = plan.panel["background"].split(",")[0] if plan.panel and plan.panel["background"] != "blur" else None
            if solid:
                # a plain page: the picture padded onto the colour (one input, nothing to blur)
                parts.append(f"[s{k}]null[ff{k}]")
            else:
                parts.extend([
                    f"[s{k}]split=2[fb{k}][ff{k}]",
                    f"[fb{k}]{soft_background(out_w, out_h)}[bg{k}]"])
            shrink = f"{fit_sharpen}scale={out_w}:{box_h}:force_original_aspect_ratio=decrease:flags=lanczos"
            place_y = f"{box_y}+({box_h}-h)/2" if plan.panel else "(H-h)/2"
            parts.extend([
                f"[ff{k}]{shrink},pad={out_w}:{out_h}:(ow-iw)/2:{box_y}+({box_h}-ih)/2:color=0x{solid[1:]},setsar=1,format=yuv420p[v{k}]",
            ] if solid else [
                f"[ff{k}]{shrink}[fg{k}]",
                f"[bg{k}][fg{k}]overlay=(W-w)/2:{place_y},setsar=1,format=yuv420p[v{k}]",
            ])
        else:
            piece_seg = CropSegment(start_s=pa, end_s=pb, width=seg.width, height=seg.height,
                                    keyframes=seg.keyframes, strategy=seg.strategy, zoom=seg.zoom)
            chain = [_smooth_crop(plan, piece_seg, path, interpolate) or segment_crop_filter(piece_seg, relative=True)]
            chain = [rate, *chain] if not interpolate else [*chain, rate]
            if punch:
                chain.append(f"crop=iw/{JUMP_PUNCH_IN}:ih/{JUMP_PUNCH_IN}:(iw-ow)/2:(ih-oh)/2")
            if grade:
                # 0.7.50: the colour grade on the cropped picture, before it is enlarged (a third of
                # the pixels of the 1080x1920 frame: the same look, far less work)
                chain.append(grade)
            sharpen = upscale_sharpen(out_h * (JUMP_PUNCH_IN if punch else 1.0) / max(1, seg.height))
            if plan.sharpen_upscale and sharpen:
                chain.append(sharpen)
            chain += [f"scale={out_w}:{out_h}:flags=lanczos", *([COLOR_BOOST] if plan.color_boost else []), "setsar=1",
                      "format=yuv420p"]
            parts.append(f"{trim},{','.join(chain)}[v{k}]")
        # Exactly ``frames[n]`` frames: a piece that comes up a frame short repeats its last
        # frame (never the next piece's), a longer one is cut.
        parts.append(f"[v{k}]tpad=stop_mode=clone:stop=3,trim={f'start_frame={first}:' if first else ''}end_frame={last},"
                     f"setpts=PTS-STARTPTS[vx{k}]")

    base = only[0] if only else 0
    for n, (pa, pb, seg) in enumerate(pieces):
        exact = frames[n] / plan.fps
        if only and not only[0] <= n < only[1]:
            continue
        if has_video and joined is None:
            lead = leads.get(n)
            picture(n, n - base, pa, pb, seg, punched[n], lead["frames"] if lead else 0, frames[n],
                    piece_grade(plan, pa, pb, plan.fps))
            if lead:
                # 0.8.3 J-cut: this piece's sound starts over the last picture of the piece before it
                _a, end, before = pieces[n - 1]
                picture(f"l{n}", lead["index"], end, end + lead["frames"] / plan.fps, before, punched[n - 1], 0, lead["frames"],
                        piece_grade(plan, max(_a, end - 0.1), end, plan.fps))
                parts.append(f"[vxl{n}][vx{n}]concat=n=2:v=1:a=0[vj{n}]")
            vlabels.append(f"[vj{n}]" if lead else f"[vx{n}]")
        if has_audio:
            fade = min(0.012, exact / 4)
            if split_layout(plan) is not None and (split_layout(plan).get("views")):
                fade = min(0.003, fade)  # the voice runs on through a change of view
            source = (f"[{sound_index}:a]atrim=start={pa:.4f}:end={pa + exact:.6f}" if sound_index is not None
                      else f"[{n}:a]atrim=end={exact:.6f}" if piece_inputs
                      else f"[0:a]atrim=start={pa:.4f}:end={pa + exact:.6f}")
            # Same length as the picture: each input runs 0.25 s past the piece, so the trim always
            # lands; the joint concat pads a piece the source ends in with silence. (``apad`` here
            # made FFmpeg hold the whole edit in memory: 20 cuts went past 6 GB.)
            parts.append(f"{source},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,"
                         f"afade=t=in:d={fade:.3f},afade=t=out:st={max(0.0, exact - fade):.4f}:d={fade:.3f}[a{n}]")
            alabels.append(f"[a{n}]")
    if only:
        parts.append(f"{''.join(vlabels)}concat=n={len(vlabels)}:v=1:a=0[vcat]")
        return ";".join(parts), ""
    if joined is not None:
        parts.append(f"[{joined}:v]setpts=N/({fps})/TB,fps=fps={fps},settb=AVTB,setsar=1,format=yuv420p[vjoin]")
        vlabels = ["[vjoin]"]
    if not has_video:
        # Audiogram for audio-only sources: brand background + waveform.
        parts.append(f"color=c=0x101820:s={out_w}x{out_h}:r={fps}:d={total:.3f}[bgc]")
        parts.append(f"{''.join(alabels)}concat=n={len(alabels)}:v=0:a=1,asplit=2[acat][awave]")
        # 0.7.60: louder-looking (square-root scale) and a little higher, so the captions have the middle
        parts.append(f"[awave]showwaves=s={out_w}x{out_h // 4}:mode=cline:scale=sqrt:draw=full:colors=0xFFD400:rate={fps}[wave]")
        parts.append(f"[bgc][wave]overlay=0:{round(out_h * 0.26)},format=yuv420p[vcat]")
    elif has_audio and len(vlabels) > 1 and joined is None:
        # Picture and sound joined in ONE concat (0.7.15): with two separate ones the sound raced
        # ahead through the pieces and FFmpeg had to hold every decoded picture it had read on the
        # way, which is most of the memory a long edit used.
        pairs = "".join(f"{v}{a}" for v, a in zip(vlabels, alabels, strict=True))
        parts.append(f"{pairs}concat=n={len(vlabels)}:v=1:a=1[vcat][acat]")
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
    if second_index is not None:
        current = second_video_chain(parts, current, plan, second_index, out_w, out_h, total, fps)
    if page_index is not None:
        parts.append(f"{current}[{page_index}:v]overlay=0:0:eof_action=repeat:format=auto,format=yuv420p[paged]")
        current = "[paged]"
    if has_video:
        for n, (za, zb) in enumerate(plan.zoom_windows):
            za, zb = max(0.0, za), min(total, zb)
            if zb - za < 0.2:
                continue
            # A punch-in for this window only: a zoomed copy of these frames laid over the edit.
            parts.append(f"{current}split=2[zb{n}][zs{n}]")
            # 0.9.0: outside of it a frame twice a second, so nothing is held back until it begins
            parts.append(f"[zs{n}]select='between(t\\,{za:.3f}\\,{zb:.3f})+not(mod(n\\,{max(1, round(plan.fps / 2))}))',"
                         f"crop=iw/{PUNCH_IN}:ih/{PUNCH_IN}:(iw-ow)/2:(ih-oh)/2,scale={out_w}:{out_h}:flags=lanczos,setsar=1[zz{n}]")
            parts.append(f"[zb{n}][zz{n}]overlay=0:0:eof_action=pass:enable='between(t,{za:.3f},{zb:.3f})'[zo{n}]")
            current = f"[zo{n}]"
    if has_video and plan.motion:
        rows = tile_spans(plan, path)  # 0.8.6: a zoom would push the people in rows out of the frame
        current = motion_chain(parts, current, [m for m in plan.motion if not any(float(m.get("start", 0)) < b and float(m.get("end", 0)) > a for a, b, _s in rows)],
                               out_w, out_h, total, fps=plan.fps)
    cut_times = transition_times(pieces, frames, plan.fps) if has_video and plan.transition in TRANSITIONS else []
    if has_video and plan.transition == "paparazzi":
        cut_times = flash_moments(cut_times, [float(m.get("start", 0.0)) for m in plan.motion or [] if m.get("kind") == "punch_in"], total)
    if cut_times:
        current = transition_chain(parts, current, cut_times, plan.transition)
    if still_at is not None:
        t0 = max(0.0, min(still_at, total - 0.25))
        parts.append(f"{current}split=2[vmain][vstill]")
        # 0.8.0: a frame twice a second up to the wanted one, each over the last (-update 1). With only the
        # wanted frame, this output has nothing until then, so FFmpeg ran ahead to it and kept every finished
        # frame of the Short in memory: 2.7 GB for 32 seconds, now about 1.5 GB.
        k, step = max(0, math.ceil(t0 * plan.fps - 1e-6)), max(1, round(plan.fps / 2))
        parts.append(f"[vstill]trim=end_frame={k + 1},select='not(mod(n\\,{step}))+eq(n\\,{k})'[still]")
        current = "[vmain]"
    from . import extras as extras_mod

    extras = extras or extras_mod.Extras()
    if has_video and extras.reactions:
        current = extras_mod.look_chain(parts, current, extras.reactions, fps=plan.fps)
    if broll_indices:
        current = broll_chain(parts, current, plan.broll, broll_indices, out_w, out_h, fps=fps)
    fade_out_at = max(0.0, total - plan.fade_s)
    fades = ([f"fade=t=in:st=0:d={plan.fade_s}"] if plan.fade_in else []) + \
        ([f"fade=t=out:st={fade_out_at:.3f}:d={plan.fade_s}"] if plan.fade_out else [])
    parts.append(f"{current}{','.join(fades) or 'null'}[vfade]")
    current = extras_mod.air_chain(parts, "[vfade]", extras.air_index, out_w, out_h, fps)
    if has_video and plan.bottom_blur:
        current = bottom_blur_chain(parts, current, out_w, out_h, total, fps=fps, away=[(a, b) for a, b, _s in tile_spans(plan, path)])
    if has_video and plan.bottom_fade:
        current = bottom_fade_chain(parts, current, out_w, out_h, total, fps=fps)
    if has_video and cards:
        from . import explainer

        out_w_, out_h_ = RATIOS[plan.aspect]
        card_graph, current = explainer.card_parts([c for c, _ in cards], [x for _, x in cards], current,
                                                   out_w=out_w_, out_h=out_h_)
        parts += card_graph
    if has_video and icons:
        from . import icons as icon_mod

        out_w_, out_h_ = RATIOS[plan.aspect]
        icon_parts, current = icon_mod.overlay_parts([i for i, *_ in icons], [x[1] for x in icons], current,
                                                     out_w=out_w_, out_h=out_h_, tops=[x[2] for x in icons], places=[x[3] for x in icons])
        parts += icon_parts
    current = extras_mod.overlay_chain(parts, current, extras)
    if ads:
        from . import adverts

        current = adverts.chain(parts, current, ads, ad_indices or [], width=out_w, height=out_h)
    if watermark_index is not None:
        margin = 40
        x = {"top_left": f"{margin}", "bottom_left": f"{margin}"}.get(plan.watermark_position, f"W-w-{margin}")
        y = {"bottom_left": f"H-h-{margin}", "bottom_right": f"H-h-{margin}"}.get(plan.watermark_position, f"{margin}")
        parts.append(f"[{watermark_index}:v]scale={int(out_w * 0.14)}:-1,format=rgba,colorchannelmixer=aa=0.85[wm]")
        parts.append(f"{current}[wm]overlay={x}:{y}[vwm]")
        current = "[vwm]"
    if subtitle_name:
        parts.append(f"{current}ass=filename={subtitle_name}:fontsdir=fonts[vsub]")
        current = "[vsub]"
    if has_video and plan.progress_bar and total > 1.0:
        current = progress_bar_chain(parts, current, out_w, out_h, total, fps=fps, color=plan.caption_accent or "#FFE500")
    parts.append(f"{current}null[vout]")
    audio_out = ""
    if has_audio:
        speech = "[acat]"
        if voice_index is not None:
            # 0.8.4: the other voice; the clip's own sound off, low all through (a dub), or down while it speaks
            parts.append(f"[{voice_index}:a]aformat=sample_rates=48000:channel_layouts=stereo,apad,atrim=0:{total:.3f}[nv]")
            if plan.voice_original == "duck":
                parts += ["[nv]asplit=2[nv1][nv2]", f"{speech}volume=-4dB[own]",
                          "[own][nv1]sidechaincompress=threshold=0.02:ratio=9:attack=30:release=500[ownd]",
                          "[nv2][ownd]amix=inputs=2:normalize=0:duration=first[dub]"]
            else:
                parts += [f"{speech}volume={'0' if plan.voice_original == 'mute' else '-20dB'}[own]",
                          "[nv][own]amix=inputs=2:normalize=0:duration=first[dub]"]
            speech = "[dub]"
        if plan.beeps:  # 0.9.0: the word is not heard; the tone comes in after the clean-up, which would take it for noise
            rude = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in plan.beeps)
            parts.append(f"{speech}asetnsamples=n=256,volume=volume=0:enable='{rude}'[hush]")
            speech = "[hush]"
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
        leveler = (f"{VOICE_CLEANUP}," if plan.voice_cleanup else "") + (f"{VOICE_LEVELER}," if plan.voice_leveling else "")
        from . import sfx

        level = plan.sfx_level if plan.sfx_level != "none" else ("transitions" if plan.transition_sound else "none")
        effects = sfx.plan_effects(
            level=level, total_s=total, transitions=cut_times, hook=bool(plan.hook_text),
            rehooks=[float(o.get("start", 0.0)) for o in plan.overlays],
            emphasis=[float(m.get("start", 0.0)) for m in (plan.motion or []) if m.get("kind") == "punch_in"],
            library=plan.sfx_library, numbers=plan.sfx_moments.get("numbers"), answers=plan.sfx_moments.get("answers"),
            transition_kind=plan.transition, extra=extras.sounds) if has_video else []
        if effects:
            # 0.7.20: the effects are mixed after the voice clean-up (which would take them out as
            # noise) and before loudnorm, well under the voice.
            plan.sfx_used = [{"at": e.at, "name": e.name,
                              "source": "yours" if e.path and Path(e.path).parent != sfx.SFX_DIR
                              else "bundled" if e.path else "made by CLIPFORGE"} for e in effects]
            fx_parts, fx_labels = sfx.filter_parts(effects, plan.sfx_db, sfx_inputs or {})
            parts.append(f"{speech}{leveler}anull[prefx]")
            parts += fx_parts
            parts.append(f"[prefx]{''.join(fx_labels)}amix=inputs={len(fx_labels) + 1}:normalize=0:duration=first[withfx]")
            speech, leveler = "[withfx]", ""
        if plan.beeps:
            parts += [f"{speech}{leveler}anull[prebeep]",
                      (f"sine=frequency=1000:sample_rate=48000:duration={total:.3f},asetnsamples=n=256,volume=volume='if({rude},1.5,0)':eval=frame,"
                      "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[tone]"),
                      "[prebeep][tone]amix=inputs=2:normalize=0:duration=first[beeped]"]
            speech, leveler = "[beeped]", ""
        if plan.silent_source:
            leveler = ""  # nothing to clean, and the noise reduction and loudnorm turn perfect silence into "not a number"
        level_all = "" if plan.plain_sound else "alimiter=limit=0.84:level=disabled," if plan.silent_source else f"loudnorm=I={plan.loudness_lufs}:TP=-1.5:LRA=11,"
        parts.append(f"{speech}{leveler}{level_all}aresample=48000,"
                     f"aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[aout]")
        audio_out = "[aout]"
    return ";".join(parts), audio_out


#: Progress bar (0.7.15): height as a share of the frame height, and the dark track behind it.
PROGRESS_BAR_H = 0.0065
PROGRESS_TRACK = "black@0.35"


def progress_bar_chain(parts: list[str], current: str, out_w: int, out_h: int, total: float, *, fps: str,
                       color: str = "#FFE500") -> str:
    """A thin bar along the top edge that fills from left to right as the clip plays (clips.progress_bar).
    It sits above the platform's top buttons' row (the top 12 % is kept free of captions, and the bar
    is only about 12 px of it) and away from the bottom, where the platform draws its own bar."""
    h = max(6, round(out_h * PROGRESS_BAR_H / 2) * 2)
    hex_color = (color or "").lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", hex_color):
        hex_color = "FFE500"
    parts.append(f"color=c=0x{hex_color}:s={out_w}x{h}:r={fps}:d={total:.3f}[pbar]")
    parts.append(f"{current}drawbox=x=0:y=0:w=iw:h={h}:color={PROGRESS_TRACK}:t=fill[ptrack]")
    # Slides in from the left: at time t, t/total of the width is filled.
    parts.append(f"[ptrack][pbar]overlay=x='-w+w*t/{total:.3f}':y=0:eof_action=pass:shortest=0[vprog]")
    return "[vprog]"


#: 0.7.15 voice leveling: a gentle 3:1 compressor above -24 dB. Measured on an interview: loudnorm
#: alone gave -16.1 / -17.1 LUFS for a -14 target (its true-peak limit holds the gain back), with
#: this first -14.8 / -15.0.
#: 0.7.15 voice clean-up, before the leveler (which would otherwise lift the noise in the pauses
#: with the quiet words): a high-pass at 80 Hz (rumble, handling noise) and FFT noise reduction of
#: at most 12 dB that follows the noise. Measured with pink noise added to an interview, after the
#: whole sound chain: the noise in the pauses 4-5 dB lower (-33.1 -> -37.4 dB), the speech level
#: unchanged (-10.7 dB); on the clean interview 2 dB lower.
VOICE_CLEANUP = "highpass=f=80,afftdn=nr=12:nf=-40:tn=1"
VOICE_LEVELER = "acompressor=threshold=-24dB:ratio=3:attack=10:release=150:makeup=1"

def _reach_loudness(out_path: Path, target: float, workspace: Path, cancelled=None) -> dict | None:
    """0.9.0: the finished clip is measured. One loud laugh kept a whole clip at -16.2 instead of -14 (loudnorm lowers everything so
    the peak fits): then it is lifted, and only the peaks are held back. The picture is copied, so this takes a second or two."""
    from . import sound_check

    level = sound_check.integrated(out_path)
    if level is None or not 0.7 < target - level < 12:
        return None
    before, other, gain, now = level, workspace / f"louder{out_path.suffix}", target - level, None
    for _round in range(3):
        gain = min(14.0, gain)
        ffmpeg_tools.run(["-i", str(out_path), "-map", "0:v?", "-map", "0:a:0", "-c:v", "copy", "-af",
                          f"volume={gain:.2f}dB,aresample=192000,alimiter=limit=0.80:attack=4:release=60:level=disabled,aresample=48000",
                          "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart", str(other)], cancelled=cancelled)
        now = sound_check.integrated(other)
        if now is None or abs(target - now) < 0.5:
            break
        gain += 1.25 * (target - now)
    if now is None or abs(target - now) >= abs(target - before):
        other.unlink(missing_ok=True)
        return None
    shutil.move(str(other), str(out_path))
    return {"was": round(before, 1), "is": round(now, 1)}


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
                  y_ratio: float = 0.42, font: str = "", avoid: list[tuple[float, float]] | None = None) -> Path:
    """Add the frame-one text hook to the clip's .ass file (created if captions are off): big,
    white on a heavy black outline, centred in the middle third, visible from the very first frame."""
    # One or two words are the thumbnail on Shorts: much bigger than a sentence-long hook.
    size = 0.11 if len(text.split()) <= 2 else 0.075
    return add_overlay_text(ass_path, text, 0.0, seconds, width=width, height=height, accent=accent, y_ratio=y_ratio,
                            max_size_ratio=size, font=font, avoid=avoid)


def free_text_y(y: float, half: float, avoid: list[tuple[float, float]], *, top: float, bottom: float) -> float:
    """0.7.40: the centre (share of the height) nearest ``y`` for a text block ``2 * half`` tall between
    ``top`` and ``bottom`` that covers none of ``avoid`` (faces: (top, bottom) shares). When nothing is
    free, the place that covers the least of them."""
    if bottom - top < 2 * half:
        return y
    lo, hi = top + half, bottom - half

    def overlap(c: float) -> float:
        return sum(max(0.0, min(c + half, b) - max(c - half, t)) for t, b in avoid)

    candidates = {min(hi, max(lo, y))}
    for t, b in avoid:
        candidates |= {min(hi, max(lo, b + 0.012 + half)), min(hi, max(lo, t - 0.012 - half))}
    steps = 40
    candidates |= {lo + (hi - lo) * k / steps for k in range(steps + 1)}
    return min(candidates, key=lambda c: (round(overlap(c), 4), abs(c - y)))


def add_overlay_text(ass_path: Path, text: str, start_s: float, seconds: float, *, width: int, height: int,
                     accent: str, y_ratio: float = 0.42, fade_in_ms: int = 0, max_size_ratio: float = 0.075,
                     font: str = "", avoid: list[tuple[float, float]] | None = None) -> Path:
    """Bold on-screen text (text hook, re-hook) in the middle third, above the caption zone. ``font``
    (0.7.20): a vendor.autoclip.captions.FONTS key, so the hook matches the editing style's captions."""
    import pysubs2

    subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path.exists() else pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    lines = wrap_hook(text)
    style = pysubs2.SSAStyle()
    from .speech import font_covers, font_for, script_of

    family, file = vcaptions.FONTS.get(font, ("Anton", "Anton-Regular.ttf", ""))[:2]
    script = font_for(text, file if file.startswith(vcaptions.OWN) else None)
    if not script and file.startswith(vcaptions.OWN) and not font_covers(file, script_of(text)):
        family, file = "Anton", "Anton-Regular.ttf"
    style.fontname = script[0] if script else family
    longest = max(len(line) for line in lines)
    # Fit the longest line into 86 % of the width (Anton capitals are about half an em wide).
    per_char = 0.5 if script or family == "Anton" else (vcaptions.char_width(file, True) or 0.6)
    style.fontsize = round(min(height * max_size_ratio, width * 0.86 / (longest * per_char)))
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
    # 0.7.20: never on the caption lines shown at the same time (they may have moved up, off a face
    # or off on-screen text): the text sits above the highest of them.
    caption_top = caption_top_during(subs, start_s, start_s + seconds, height)
    if caption_top is not None and y + half_block > caption_top - 0.015 * height:
        y = max(0.13 * height + half_block, caption_top - 0.015 * height - half_block)
    if avoid:
        # 0.7.40: never on the speaker's face (it was kept in the middle third, where a close-up's face is)
        limit = (caption_top - 0.015 * height) if caption_top is not None else 0.7 * height
        share = half_block / height
        place = free_text_y(y / height, share, avoid, top=0.1, bottom=limit / height)
        if caption_top is not None and any(min(place + share, b) - max(place - share, t) > 0.01 for t, b in avoid):
            # 0.8.7: too little room between the chin and the captions, or the captions moved up over the head (a low face): the
            # text goes on the chest, a little smaller if it must
            first = max(b for _, b in avoid) + 0.012
            last = 0.8 if caption_top / height < first else limit / height
            fits = min(1.0, (last - first) / (2 * share))
            if fits >= 0.6:
                style = style.copy()
                style.fontsize = round(style.fontsize * fits)
                name = f"{HOOK_STYLE}{style.fontsize}"
                subs.styles[name] = style
                place = first + share * fits
        y = height * place
    body = r"\N".join(lines)
    # 0.7.15: the text pops in (92 % -> 100 % in 160 ms) instead of standing still; frame one, which
    # is the thumbnail on Shorts, already shows every word, nearly full size.
    fade = f"\\fad({fade_in_ms},180)\\fscx92\\fscy92\\t(0,160,\\fscx100\\fscy100)"
    subs.events.append(pysubs2.SSAEvent(start=pysubs2.make_time(s=start_s), end=pysubs2.make_time(s=start_s + seconds),
                                        style=name, layer=10, text=f"{{\\pos({width // 2},{round(y)}){fade}}}{body}"))
    subs.save(str(ass_path), encoding="utf-8")
    return ass_path


def caption_top_during(subs, start_s: float, end_s: float, height: int) -> float | None:
    """The top (pixels from the top) of the highest caption line shown between ``start_s`` and
    ``end_s``, or None when no caption is shown then."""
    tops = []
    for event in subs.events:
        if not event.style.startswith(vcaptions.STYLE_NAME):
            continue
        if event.end / 1000 <= start_s or event.start / 1000 >= end_s:
            continue
        style = subs.styles.get(event.style)
        if style is None:
            continue
        margin = event.marginv or style.marginv
        tops.append(height - margin - style.fontsize * 1.25)
    return min(tops) if tops else None


def set_rtl(ass_path: Path) -> None:
    """Let libass pick the base direction from the text (ASS Encoding -1): without it an Urdu line
    is laid out left to right and reads backwards."""
    import pysubs2

    subs = pysubs2.load(str(ass_path), encoding="utf-8")
    for style in subs.styles.values():
        style.encoding = -1
    subs.save(str(ass_path), encoding="utf-8")


#: Caption size choices, as a factor of the style's own size.
CAPTION_SIZES = {"small": 0.85, "medium": 1.0, "large": 1.15}
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")


def apply_caption_look(style: vcaptions.CaptionStyle, look: dict | None) -> vcaptions.CaptionStyle:
    """0.7.20: the owner's / the editing style's caption choices over a preset: font, colours of the
    text, of the spoken word and of the key words, effect (shadow, glow, neon, lightning), size and
    letter case. Unknown or empty values keep the preset's own."""
    if not look:
        return style
    changes: dict = {}
    font = vcaptions.load_own_fonts().get(str(look.get("font") or ""))
    size = style.size_ratio
    if font and font[1] != style.font_file:
        changes.update(font=font[0], font_file=font[1], bold=look.get("font") in vcaptions.BOLD_FONTS)
        # the same visible capital height as the preset's own font (fonts differ a lot: Anton's
        # capitals are 0.86 of the size, Poppins' 0.71), at most 25 % larger
        old_cap, new_cap = vcaptions.cap_height(style.font_file), vcaptions.cap_height(font[1])
        if old_cap and new_cap:
            grow = min(1.25, old_cap / new_cap)
            # 0.8.0: by the size libass really draws (it differs per font: Kanit and Baloo came out a
            # fifth smaller than Anton); never smaller than before
            drawn = (old_cap / vcaptions.win_scale(style.font_file)) / (new_cap / vcaptions.win_scale(font[1]))
            size = round(size * max(grow, min(1.6, drawn)), 4)
    for key, attr in (("text_color", "primary"), ("highlight_color", "accent"), ("keyword_color", "emphasis_colour"),
                      ("glow_color", "glow_colour")):
        value = str(look.get(key) or "")
        if _HEX.fullmatch(value) and (attr != "accent" or style.accent):
            changes[attr] = value.upper()
    if look.get("effect") in vcaptions.FONT_EFFECTS:
        changes["effect"] = look["effect"]
    if look.get("size") in CAPTION_SIZES:
        size = round(size * CAPTION_SIZES[look["size"]], 4)
    if size != style.size_ratio:
        changes["size_ratio"] = size
    box = str(look.get("box_color") or "")
    if _HEX.fullmatch(box):
        # libass draws an opaque box (BorderStyle 3) in the outline colour, as wide as the outline
        changes.update(box_colour=box.upper(), boxed=True, box_alpha=0, outline=box.upper(),
                       outline_width=max(style.outline_width, 9.0))
    if look.get("case") in ("upper", "sentence"):
        changes["all_caps"] = look["case"] == "upper"
    return dataclasses.replace(style, **changes) if changes else style


def _firmer_captions(mezzanine: Path, plan: EditPlan, path: CropPath, style: vcaptions.CaptionStyle) -> vcaptions.CaptionStyle:
    """0.9.0: thin white words are fine over a dark, quiet place. Over a shirt with a print, a name strip or a white wall nobody
    could read them: there they get a real outline."""
    import cv2
    import numpy as np

    if style.boxed or style.outline_width >= 3.0 or plan.panel or not path.segments or not plan.keep:
        return style
    hard = seen = 0
    for a, b in plan.keep if len(plan.keep) >= 8 else [(a + (b - a) * k / 4, a + (b - a) * (k + 1) / 4) for a, b in plan.keep for k in range(4)]:
        if seen >= 12:
            break
        at = (a + b) / 2
        seg = next((s for s in path.segments if s.start_s <= at - plan.clip_start < s.end_s), None)
        if seg is not None and seg.tiles:  # on the line between two people
            seen, hard = seen + 1, hard + 1
        if seg is None or seg.tiles or seg.fit:
            continue
        frame = next((f for _t, f in ffmpeg_tools.sample_frames(mezzanine, fps=10, width=960, start_s=at, end_s=at + 0.2)), None)
        if frame is None:
            continue
        scale = frame.shape[1] / path.source_width
        k = max((k for k in seg.keyframes if k.t <= at - plan.clip_start), key=lambda k: k.t, default=seg.keyframes[0] if seg.keyframes else None)
        x, y = (k.x, k.y) if k else ((path.source_width - seg.width) / 2, 0.0)
        low = y + seg.height * (1 - style.margin_v_ratio + 0.01)
        band = frame[max(0, int((low - 0.09 * seg.height) * scale)):int(low * scale), int((x + 0.12 * seg.width) * scale):int((x + 0.88 * seg.width) * scale)]
        if band.size < 300:
            continue
        gray = cv2.cvtColor(band, cv2.COLOR_RGB2GRAY)
        seen += 1
        hard += bool((cv2.Canny(gray, 70, 150) > 0).mean() > 0.035 or np.percentile(gray, 60) > 150)
    if not seen or hard < max(1, 0.25 * seen):
        return style
    return dataclasses.replace(style, outline_width=4.6, shadow=max(style.shadow, 3.0))


def caption_style_for(plan: EditPlan, text: str = "") -> vcaptions.CaptionStyle:
    """The preset caption style, with the brand accent colour on the highlighted word. Hindi
    (Devanagari) and Urdu (Arabic script) captions switch to a bundled Noto font that has their
    glyphs; capitals do not exist in those scripts, so all-caps is turned off."""
    from .speech import font_covers, font_for, script_of

    style = preset = vcaptions.get_style(plan.caption_style)
    if plan.caption_accent and style.accent:  # presets without a highlight stay plain
        style = dataclasses.replace(style, accent=plan.caption_accent)
    style = apply_caption_look(style, plan.caption_look)
    if text and style.font_file.startswith(vcaptions.OWN) and script_of(text) == "latin" and not font_covers(style.font_file, "latin"):
        style = dataclasses.replace(style, font=preset.font, font_file=preset.font_file, bold=preset.bold)  # an own Urdu or Hindi font, English words
    script_font = font_for(text, style.font_file) if text else None
    if script_font:
        style = dataclasses.replace(style, font=script_font[0], font_file=script_font[1], all_caps=False)
    return style


def render(mezzanine: Path, plan: EditPlan, words: list[dict], out_path: Path, work_dir: Path, *, has_video: bool,
           has_audio: bool, transcript=None, crop_path: CropPath | None = None, on_progress=None, cancelled=None,
           still_at: float | None = None, still_path: Path | None = None) -> dict:
    """Render one clip. Returns the edit decisions actually applied.

    ``still_at``/``still_path`` additionally write one clean frame (no captions or
    watermark) at that output time, from the same FFmpeg pass.
    """
    want_still = still_at is not None and still_path is not None
    out_w, out_h = RATIOS[plan.aspect]
    workspace = work_dir / out_path.stem
    workspace.mkdir(parents=True, exist_ok=True)

    # 0.7.60: the whole render reports progress (it reported none, so the time bar could only guess
    # from history): finding the speaker, then the encode, then the words-behind pass.
    def report(fraction: float) -> None:
        if on_progress is not None:
            try:
                on_progress(max(0.0, min(1.0, fraction)))
            except Exception as exc:  # noqa: BLE001 - a progress line must never stop a render
                log.debug("Progress report failed: %s", exc)

    report(0.01)
    plan.wordless = plan.clip_end - plan.clip_start <= 60 and hardly_a_word(words, plan.clip_start, plan.clip_end)
    path = crop_path or crop_path_for(mezzanine, plan, has_video=has_video, transcript=transcript)
    if plan.panel and (split_layout(plan) is not None or not has_video or plan.audiogram or plan.aspect != "9:16"):
        plan.panel = None
    if plan.panel:
        apply_panel(path, plan)
        plan.motion, plan.zoom_windows = [], []
        plan.text_behind = plan.focus_blur = plan.bottom_blur = plan.bottom_fade = plan.explainer_cards = False
    if plan.hand_frames and has_video and not plan.audiogram:
        from . import signs

        shape = out_w / (plan.panel["h"] * out_h) if plan.panel else out_w / out_h
        by_hand = signs.apply_hand(path, plan.hand_frames, clip_start=plan.clip_start, ratio=shape, fit=bool(plan.panel))
        if by_hand:
            plan.picture_in_picture = False
            still = [span for a, b in by_hand for span in on_output(plan, a, b)]  # no zooms of our own over it
            plan.motion = [m for m in plan.motion if not any(float(m.get("start", 0)) < b and float(m.get("end", 0)) > a for a, b in still)]
            plan.zoom_windows = [z for z in plan.zoom_windows if not any(z[0] < b and z[1] > a for a, b in still)]
            plan.notes.append(f"framing: {len(by_hand)} stretch(es) as you set them by hand")
    if plan.reading and has_video:  # 0.9.0: words to read stand still
        slides = [span for a, b in plan.reading for span in on_output(plan, a, b)]
        plan.motion = [m for m in plan.motion if not any(float(m.get("start", 0)) < b and float(m.get("end", 0)) > a for a, b in slides)]
        plan.zoom_windows = [z for z in plan.zoom_windows if not any(z[0] < b and z[1] > a for a, b in slides)]
    report(PROGRESS_PREPARED)
    if has_audio and not (plan.music and Path(plan.music).exists()) and not (plan.voice_track and Path(plan.voice_track).exists()):
        from . import sound_check

        plan.silent_source = sound_check.is_silent(mezzanine, plan.clip_start, plan.clip_end)
    if plan.audiogram:
        has_video = False  # the picture is not used: waveform and captions (0.7.60)
    if has_video:
        snap_to_frames(plan, ffmpeg_tools.probe(mezzanine))
    from . import extras as extras_mod

    source, shift = mezzanine, 0.0  # the picture that is edited: with a new background it is a copy of the stretch
    prepared = PROGRESS_PREPARED
    if has_video and plan.background_swap not in ("", "off"):
        prepared = 0.4
        source, shift = extras_mod.swap_background(plan, mezzanine, workspace, cancelled=cancelled,
                                                   on_progress=lambda f: report(PROGRESS_PREPARED + f * (0.4 - PROGRESS_PREPARED)))
    out_words = ([Word(text=w["text"], start=w["start"], end=w["end"]) for w in plan.spoken_words] if plan.spoken_words
                 else remap_words(words, plan.keep))
    if plan.sfx_level in ("soft", "full"):
        plan.sfx_moments = sound_moments(out_words, plan.caption_power)
    cap_words = ([w for w in out_words if _norm_word(w.text) not in HESITATIONS]
                 if plan.caption_hide_hesitations else out_words)
    simple = split_layout(plan) is None and not plan.panel and not plan.source_shows_words
    extras = extras_mod.before_captions(plan, path, mezzanine, cap_words, workspace, has_video=has_video, simple=simple,
                                        total=output_length(plan, path), width=out_w, height=out_h, cancelled=cancelled)
    if plan.sfx_said and cap_words:
        from . import sfx as own_sfx

        extras.sounds += own_sfx.said_sounds(plan.sfx_said, cap_words)
    if plan.sfx_level == "full" and cap_words:
        from . import sfx as topic_sfx

        extras.sounds += topic_sfx.topic_sounds(cap_words, [at for at, _ in extras.sounds])
    all_scenes = plan.scenes == "full" and bool(plan.scenes_used)
    subtitle_name = None
    cwd = None
    ass_path = None
    power_words: list[str] = []
    if plan.burn_captions and cap_words:
        style = caption_style_for(plan, " ".join(w.text for w in cap_words))
        if plan.caption_place in CAPTION_PLACES:
            style = dataclasses.replace(style, margin_v_ratio=CAPTION_PLACES[plan.caption_place])
        if split_layout(plan) is not None:
            # Split-screen: captions sit on the divider, never on either person's face.
            usual_margin = style.margin_v_ratio
            style = dataclasses.replace(style, margin_v_ratio=0.47)
        elif plan.panel:
            # a template's panel: on the seam above the second video, or in the band under the picture
            style = dataclasses.replace(style, margin_v_ratio=0.47 if plan.panel.get("second") else 0.545 if plan.panel.get("explain") else CAPTION_SAFE_BOTTOM)
        elif not has_video and not all_scenes:
            # 0.7.60: an audiogram: the words are the picture, a little below the middle and larger
            style = dataclasses.replace(style, margin_v_ratio=0.36, size_ratio=style.size_ratio * 1.25)
        if plan.panel and not plan.panel.get("second") and dark_on_light(style.primary, plan.panel.get("background")):
            style = dataclasses.replace(style, outline=plan.panel["background"].split(",")[-1], shadow=0.0)  # dark words on a light page need no dark edge
        if has_video and not all_scenes and split_layout(plan) is None:
            try:
                style = _firmer_captions(mezzanine, plan, path, style)
            except Exception as exc:  # noqa: BLE001 - the captions stay as the look has them
                log.warning("Looking at what is behind the captions failed: %s", exc)
        emphasis = None
        # 0.8.0: every animation that colours key words gets them (rise, smooth, bounce, typewriter and
        # hollow never did, so their key-word colour was never seen)
        if style.animation in ("kinetic", "highlight", "signature") or (
                style.emphasis_colour and style.animation not in ("scale", "karaoke", "reveal", "none")):
            from ..shorts import captions as scaptions

            scores = plan.caption_power or scaptions.power_scores(" ".join(w.text for w in cap_words))
            emphasis = scaptions.emphasis(scores, strict=style.animation not in ("kinetic", "highlight"))
            # the same groups the captions file is made of (0.7.60: with its one-line limit too)
            for group in vcaptions.group_words(cap_words, max_words=style.max_words,
                                               max_chars=vcaptions.line_chars(style, width=out_w, height=out_h)):
                power_words += [group.words[i].text.strip(".,!?;:\"'") for i in emphasis([w.text for w in group.words])]
        placement = None
        if split_layout(plan) is not None and split_layout(plan).get("views"):
            placement = split_caption_placement(plan, path, usual_margin)
        if has_video and split_layout(plan) is None and not plan.panel and plan.caption_face_aware and not all_scenes:
            from . import source_subtitles

            try:  # 0.7.20: on-screen text that stays put, and the source's own subtitles, are kept clear too
                regions = source_subtitles.detect_text_regions(mezzanine, plan.clip_start, plan.clip_end)
                band = source_subtitles.detect_band(mezzanine, plan.clip_start, plan.clip_end, search_from=0.55)
                if band is not None:
                    regions.append((band, 1.0, 0.12, 0.88))
            except Exception as exc:  # noqa: BLE001 - placement polish must never block a render
                log.warning("On-screen text check failed (%s)", exc)
                regions = []
            placement = caption_placement(plan, path, style.margin_v_ratio, text_regions=regions)
        if has_video and not plan.panel and not all_scenes:
            placement = on_the_seam(plan, path, placement)
        ass_path = vcaptions.write_ass(workspace / "captions.ass", cap_words, style, width=out_w, height=out_h,
                                       emphasis=emphasis, placement=placement)
        if placement is not None and placement.moved:
            plan.notes.append(f"{placement.moved} caption line(s) moved off a face or on-screen text")
        if style.font in ("Noto Naskh Arabic",):
            set_rtl(ass_path)
    faces = []
    if has_video and not all_scenes and (plan.hook_text or plan.overlays or extras.memes):
        # 0.8.6: two people: the plain segments know no faces there, and the opening words stood on a chin
        faces = view_spans(plan, path, both=True) if split_layout(plan) is not None else obstacle_spans(plan, path)

    def faces_during(a: float, b: float) -> list[tuple[float, float]]:
        return [(t, bt) for s0, s1, t, bt in faces if s0 < b and s1 > a]

    if plan.hook_text:
        ass_path = add_text_hook(ass_path or workspace / "captions.ass", plan.hook_text, plan.hook_text_s,
                                 width=out_w, height=out_h, accent=plan.caption_accent or "#FFE500",
                                 y_ratio=plan.hook_text_y, font=str(plan.caption_look.get("font") or ""),
                                 avoid=faces_during(0.0, plan.hook_text_s))
    for overlay in plan.overlays:
        ass_path = add_overlay_text(ass_path or workspace / "captions.ass", overlay["text"], overlay["start"],
                                    overlay["seconds"], width=out_w, height=out_h,
                                    accent=plan.caption_accent or "#FFE500", y_ratio=overlay.get("y", 0.42),
                                    fade_in_ms=120, font=str(plan.caption_look.get("font") or ""),
                                    avoid=faces_during(overlay["start"], overlay["start"] + overlay["seconds"]))
    if not plan.panel and split_layout(plan) is not None:
        plan.top_title = None
    low = None  # the band of a headline that went down onto the chest
    if plan.top_title:
        import pysubs2

        words_shown = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path is not None and ass_path.exists() else None
        floor = caption_top_during(words_shown, 0.0, 1e9, out_h) if words_shown is not None else None
        band = title_band(obstacle_spans(plan, path) if has_video and not all_scenes else [], (floor if floor is not None else out_h * 0.8) / out_h,
                          least=0.10 if plan.top_title.get("title_style") == "question" else 0.07)
        if band:
            plan.top_title = {**plan.top_title, "band": band}
            low = band if band[0] > TITLE_BAND else None
            plan.notes.append("headline: " + ("on the chest" if low else "over the head") + ", so the face stays clear")
    if headline := plan.panel if plan.panel and plan.panel.get("title") else plan.top_title:
        ass_path = add_headline(ass_path or workspace / "captions.ass", headline, output_length(plan, path) + 1.0,
                                width=out_w, height=out_h, font=str(plan.caption_look.get("font") or ""),
                                away=[(float(b["start"]), float(b["end"])) for b in plan.broll if not plan.panel])
    if plan.names or plan.label:
        from . import signs

        length_s = output_length(plan, path)
        accent = plan.caption_accent or "#FFE500"
        if plan.label and not (plan.panel and plan.panel.get("title")) and not plan.top_title:
            ass_path = signs.add_label(ass_path or workspace / "captions.ass", plan.label, width=out_w, height=out_h, accent=accent, end=length_s, size=0.027)
        if plan.names:
            wanted = signs.times(plan.names, length_s, first=(plan.hook_text_s + 0.2) if plan.hook_text else signs.NAME_FIRST_S)
            here = panel_spans(plan, path) if plan.panel else obstacle_spans(plan, path) if has_video and split_layout(plan) is None else \
                view_spans(plan, path, both=True) if has_video and split_layout(plan) is not None else []
            ass_path, plan.names_used = signs.add_names(
                ass_path or workspace / "captions.ass", wanted, width=out_w, height=out_h, accent=accent,
                faces=lambda a, b: [(t, m) for s0, s1, t, m in here if s0 < b and s1 > a], busy_low=low[0] - 0.01 if low else None)
            extras.busy += [(s["at"] - 0.2, s["at"] + s["seconds"] + 0.2) for s in plan.names_used]
    ads: list = []
    if plan.adverts:
        from . import adverts, signs

        ads = adverts.place(plan.adverts, aspect=plan.aspect, width=out_w, height=out_h, total=output_length(plan, path), workspace=workspace,
                            low=bool(plan.top_title or plan.panel and plan.panel.get("title")))
        for ad in ads:
            under = (ad.top + ad.size[1]) / out_h + 0.006 if ad.place != "full" else 0.085
            ass_path = signs.add_label(ass_path or workspace / "captions.ass", ad.note, width=out_w, height=out_h, accent="#FFFFFF", start=ad.at,
                                       end=ad.at + ad.seconds, left=ad.place != "badge", top=under, size=0.0165)
            extras.busy.append((ad.at - 0.2, ad.at + ad.seconds + 0.2))
    if any(r.look == "blackout" for r in extras.reactions):
        ass_path = extras_mod.blackout_words(ass_path or workspace / "captions.ass", extras.reactions, width=out_w, height=out_h,
                                             font=vcaptions.FONTS.get(str(plan.caption_look.get("font") or ""), ("Anton",))[0])
    meme_subs = None
    if extras.memes and ass_path is not None and ass_path.exists():
        import pysubs2

        meme_subs = pysubs2.load(str(ass_path), encoding="utf-8")

    def meme_floor(m) -> float:
        top = caption_top_during(meme_subs, m.at, m.at + m.seconds, out_h) if meme_subs is not None else None
        floor = (top if top is not None else out_h * 0.72) / out_h
        return min(floor, low[0] - 0.01) if low else floor

    headline = plan.top_title or (plan.panel if plan.panel and plan.panel.get("title") else None)
    for m in extras.memes:
        m.top = float(headline["y"]) if headline and not low else 0.0  # nothing lands on the headline
    extras_mod.after_captions(plan, extras, mezzanine, workspace, work_dir / "decoration", caption_top=meme_floor, faces=faces,
                              simple=simple, has_video=has_video, width=out_w, height=out_h)
    extras.busy += [span for a, b in plan.reading for span in on_output(plan, a, b)]
    card_plan: list = []
    if has_video and plan.explainer_cards and out_words and not plan.source_shows_words and split_layout(plan) is None:
        from . import explainer

        busy = [(0.0, plan.hook_text_s if plan.hook_text else 0.0)]
        busy += [(float(o.get("start", 0.0)), float(o.get("start", 0.0)) + float(o.get("seconds", 1.5))) for o in plan.overlays]
        busy += extras.busy
        card_plan = explainer.plan_cards(cap_words if plan.burn_captions else out_words, output_length(plan, path), busy=busy)
        if card_plan:
            ass_path = explainer.add_labels(ass_path or workspace / "captions.ass", card_plan, width=out_w, height=out_h,
                                            accent=plan.caption_accent or "#FFE500",
                                            font=vcaptions.FONTS.get(str(plan.caption_look.get("font") or ""),
                                                                     ("Anton",))[0])
            plan.cards_used = [{"at": c.at, "concept": c.concept, "word": c.word} for c in card_plan]
    icon_plan: list = []
    # (not on a text-card video: its picture already shows the words)
    if has_video and plan.keyword_icons and out_words and not plan.source_shows_words:
        from . import icons as icon_mod

        busy = [(0.0, plan.hook_text_s if plan.hook_text else 0.0)]
        busy += [(float(o.get("start", 0.0)), float(o.get("start", 0.0)) + float(o.get("seconds", 1.5))) for o in plan.overlays]
        busy += extras.busy
        busy += [(c.at - 0.5, c.at + 2.5) for c in card_plan]
        chosen = icon_mod.plan_icons(cap_words if plan.burn_captions else out_words, output_length(plan, path), busy=busy)
        chosen = [i for i in chosen if i.concept not in {c.concept for c in card_plan}]  # a card already showed it
        if chosen:
            import pysubs2

            subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path is not None and ass_path.exists() else None
            near = panel_spans(plan, path) if plan.panel else view_spans(plan, path) if split_layout(plan) is not None else obstacle_spans(plan, path)
            near += [(0.0, 1e9, *low)] if low else []
            for icon in chosen:
                top = caption_top_during(subs, icon.at, icon.at + icon_mod.SHOW_S, out_h) if subs else None
                top = top if top is not None else out_h * 0.66
                icon_plan.append((icon, top, mark_place(near, icon.at, icon.at + icon_mod.SHOW_S, top / out_h, 0.12, title=bool(plan.top_title) and not low)))
            plan.icons_used = [{"at": i.at, "concept": i.concept} for i, *_ in icon_plan]
    if has_video and plan.animations in ("auto", "more") and out_words and not plan.source_shows_words:
        from . import animations as anim_mod

        busy = [(0.0, plan.hook_text_s if plan.hook_text else 0.0)]
        busy += [(float(o.get("start", 0.0)), float(o.get("start", 0.0)) + float(o.get("seconds", 1.5))) for o in plan.overlays]
        busy += extras.busy
        busy += [(i.at, i.at + 1.4) for i, *_ in icon_plan] + [(c.at - 0.3, c.at + 2.3) for c in card_plan]
        chosen_anims = anim_mod.plan(cap_words if plan.burn_captions else out_words, output_length(plan, path),
                                     level=plan.animations, kinds=plan.animation_kinds or None, busy=busy,
                                     power=plan.caption_power)
        # 0.8.3: a burst is a ring around a word: with the face right above the captions it was drawn on the chin
        near = [] if not chosen_anims else view_spans(plan, path) if split_layout(plan) is not None else obstacle_spans(plan, path)
        near += [(0.0, 1e9, *low)] if low and chosen_anims else []
        chosen_anims = [a for a in chosen_anims if a.kind != "burst" or not any(
            f[0] < a.at + anim_mod.SHOW_S and f[1] > a.at and f[3] > 0.56 for f in near)]
        if chosen_anims:
            import pysubs2

            ass_path = ass_path or workspace / "captions.ass"
            subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path.exists() else None
            bottoms, centres = [], []
            for a in chosen_anims:
                top = caption_top_during(subs, a.at, a.at + anim_mod.SHOW_S, out_h) if subs else None
                bottoms.append((top if top is not None else out_h * 0.66) - out_h * 0.015)
                spot = mark_place(near, a.at, a.at + anim_mod.SHOW_S, bottoms[-1] / out_h, 0.10, title=bool(plan.top_title) and not low) if not plan.panel else None
                centres.append((out_w // 2, round(out_h * 0.15)) if spot and a.kind == "counter" and (low or not plan.top_title)  # a wide number: over the head
                               else (round(spot[0] * out_w), round(spot[1] * out_h)) if spot and a.kind != "counter" else None)
            anim_mod.add_to_ass(ass_path, chosen_anims, width=out_w, height=out_h, bottoms=bottoms,
                                accent=plan.caption_accent or "#FFE500",
                                font=str(plan.caption_look.get("font") or "") or "Anton", centres=centres)
            plan.animations_used = [{"at": a.at, "kind": a.kind, "word": a.word} for a in chosen_anims]
    if ass_path is not None:
        cwd, subtitle_name, _fonts = vff.relative_filter_workspace(ass_path, vcaptions.FONT_DIR)
    pieces = _pieces(plan, path)
    # 0.7.15: one input per kept piece (flat memory, see build_filtergraph); a very long edit falls
    # back to one shared input so the command line stays within Windows' limit.
    # 0.7.60: the inputs themselves must also fit (the filter graph now goes in a file, see
    # vendor ffmpeg.externalise_long_filters): each piece repeats the source's full path.
    from . import machine

    piece_inputs = (0 < len(pieces) <= min(MAX_PIECE_INPUTS, machine.profile().piece_input_limit)
                    and len(pieces) * (len(str(source)) + 60) <= PIECE_INPUT_CHARS)
    # 0.8.3: the sound comes from an input of its own. Read together, FFmpeg went on through the pieces for
    # their sound and kept every enlarged picture it met on the way: 5.2 GB for a 32 s Short at 60 fps, and the
    # same graph with the sound apart stays flat and is about a third faster.
    apart = bool(piece_inputs and has_video and has_audio and len(pieces) > 1)
    sound_index = None
    grouped = None
    size = machine.profile().piece_group
    if has_video and len(pieces) > size * 1.5:
        # 0.9.0: many shots: their pictures are made a few at a time and laid in one file, then everything else goes over
        # it. In one pass every shot keeps a decoder and its enlarged pictures: 63 shots took 4.4 GB, a laptop has 4 to 8.
        grouped = _in_groups(plan, path, pieces, source, shift, workspace, words, size, source_fps=ffmpeg_tools.probe(mezzanine).fps if plan.interpolate else None,
                             cancelled=cancelled, on_progress=lambda f: report(prepared + f * GROUPS_SHARE * (0.99 - prepared)))
        prepared += GROUPS_SHARE * (0.99 - prepared)
        piece_inputs, apart = True, has_audio
    at = ["-itsoffset", f"{max(0.0, shift - plan.clip_start):.4f}"] if shift else ["-ss", f"{plan.clip_start:.4f}"]
    whole = [*at, "-t", f"{plan.clip_end - plan.clip_start + 0.25:.4f}", "-i", str(source)]
    if grouped:
        inputs = ["-f", "concat", "-safe", "0", "-i", str(grouped)]
        next_index = 1
    elif piece_inputs:
        inputs = []
        for pa, pb, _seg in pieces:
            # Two decoding threads per piece: only one piece decodes at a time, and each extra
            # thread holds frames of its own (40 cuts: 2.9 GB -> 1.9 GB, same speed).
            inputs += ["-threads", "2", "-ss", f"{plan.clip_start + pa - shift:.4f}", "-t", f"{pb - pa + 0.25:.4f}",
                       *(["-an"] if apart else []), "-i", str(source)]
        next_index = len(pieces)
    else:
        # (the copy with a new background starts at the first kept picture: its clock is moved there)
        inputs = whole
        next_index = 1
    if apart:
        inputs += ["-vn", *whole]
        sound_index = next_index
        next_index += 1
    leads: dict[int, dict] = {}
    if piece_inputs and has_video and not grouped:
        for n, count in sound_leads(plan, pieces, piece_frames(pieces, plan.fps), words).items():
            inputs += ["-threads", "2", "-ss", f"{plan.clip_start + pieces[n - 1][1] - shift:.4f}", "-t", f"{count / plan.fps + 0.25:.4f}",
                       "-an", "-i", str(source)]
            leads[n] = {"index": next_index, "frames": count}
            next_index += 1
        plan.leads_used = len(leads)
    second_index = None
    if plan.panel and plan.panel.get("second") and has_video:
        inputs += ["-stream_loop", "-1", "-t", f"{output_length(plan, path) + 0.5:.3f}", "-i", plan.panel["second"]]
        second_index = next_index
        next_index += 1
    page_index = None
    if plan.panel and has_video and (page := page_picture(plan.panel, out_w, out_h, workspace / "page.png")):
        inputs += ["-i", str(page)]
        page_index = next_index
        next_index += 1
    watermark_index = music_index = None
    if plan.watermark and Path(plan.watermark).exists():
        inputs += ["-i", plan.watermark]
        watermark_index = next_index
        next_index += 1
    if plan.music and Path(plan.music).exists() and has_audio:
        inputs += ["-stream_loop", "-1", "-i", plan.music]
        music_index = next_index
        next_index += 1
    voice_index = None
    if plan.voice_track and Path(plan.voice_track).exists() and has_audio:
        inputs += ["-i", plan.voice_track]
        voice_index = next_index
        next_index += 1
    card_indices: list[int] = []
    for card in card_plan:
        inputs += ["-loop", "1", "-framerate", _rate(plan.fps), "-t", "2.0", "-i", card.path]
        card_indices.append(next_index)
        next_index += 1
    icon_indices: list[int] = []
    for icon, *_where in icon_plan:
        inputs += ["-loop", "1", "-framerate", _rate(plan.fps), "-t", "1.6", "-i", icon.path]
        icon_indices.append(next_index)
        next_index += 1
    sfx_inputs: dict[str, int] = {}
    if has_audio and (plan.sfx_level != "none" or plan.transition_sound):
        from . import sfx as sfx_mod

        for sound in sorted({name[4:] for _at, name in extras.sounds if name.startswith("own:")} | set(plan.sfx_library.values()) | set(sfx_mod.bundled_paths(extras.sounds, plan.transition))):
            if Path(sound).exists():
                inputs += ["-i", sound]
                sfx_inputs[sound] = next_index
                next_index += 1
    broll_indices: list[int] = []
    if has_video or all_scenes:
        usable = [b for b in plan.broll if b.get("path") and Path(b["path"]).exists()]
        if len(usable) != len(plan.broll):
            plan.notes.append(f"{len(plan.broll) - len(usable)} B-roll file(s) missing; skipped")
        plan.broll = usable
        for b in usable:
            inputs += ["-ss", f"{float(b.get('source_offset_s', 0.0)):.3f}",
                       "-t", f"{float(b['end']) - float(b['start']) + 0.1:.3f}", "-i", b["path"]]
            broll_indices.append(next_index)
            next_index += 1
    next_index = extras_mod.add_inputs(extras, inputs, next_index, total=output_length(plan, path), fps=_rate(plan.fps))
    ad_indices: list[int] = []
    if ads:
        from . import adverts

        for one in adverts.inputs(ads, _rate(plan.fps)):
            inputs += one
            ad_indices.append(next_index)
            next_index += 1
    source_fps = ffmpeg_tools.probe(mezzanine).fps if has_video and plan.interpolate else None
    graph, audio_label = build_filtergraph(plan, path, has_video=has_video, has_audio=has_audio,
                                           subtitle_name=subtitle_name, watermark_index=watermark_index,
                                           music_index=music_index, still_at=still_at if want_still else None,
                                           broll_indices=broll_indices, source_fps=source_fps,
                                           piece_inputs=piece_inputs, second_index=second_index, page_index=page_index, sound_index=sound_index, voice_index=voice_index, sfx_inputs=sfx_inputs,
                                           icons=[(i, idx, top, place) for (i, top, place), idx in zip(icon_plan, icon_indices, strict=True)],
                                           cards=list(zip(card_plan, card_indices, strict=True)), extras=extras, leads=leads,
                                           ads=ads, ad_indices=ad_indices, joined=0 if grouped else None)
    length = output_length(plan, path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    head = [*inputs, "-filter_complex", graph, "-map", "[vout]"]
    if audio_label:
        # 320k (0.7.15; was 192k): YouTube recommends 384 kbps stereo AAC for uploads, and the
        # platforms encode the sound once more after upload.
        head += ["-map", audio_label, *(["-c:a", "pcm_s16le"] if plan.plain_sound else ["-c:a", "aac", "-b:a", "320k"]), "-ar", "48000"]
    # No colour tags (tried in 0.7.15): players already show untagged HD video as BT.709, and tagged
    # outputs then differed from their JPEG cover frame (6x the colour difference in a test).
    tail = ["-r", _rate(plan.fps), "-g", str(round(plan.fps * 2)), "-movflags", "+faststart",
            "-t", f"{length:.4f}", str(out_path)]
    if want_still:
        still_path.parent.mkdir(parents=True, exist_ok=True)
        tail += ["-map", "[still]", "-fps_mode:v", "vfr", "-q:v", "2", "-update", "1", str(still_path)]
    encode_cwd = cwd
    if plan.grade_lut and Path(plan.grade_lut).exists():
        encode_cwd = cwd or workspace
        shutil.copyfile(plan.grade_lut, Path(encode_cwd) / Path(plan.grade_lut).name)
    behind_pass = bool(has_video and (plan.text_behind or plan.focus_blur) and not plan.source_shows_words
                       and split_layout(plan) is None)
    encode_end = PROGRESS_ENCODED if behind_pass else 0.99
    report(prepared + 0.02)
    # On the graphics card when it works (redone on the processor if it fails there).
    encoder = hardware.run_encode(lambda video: [*head, *video, *tail], run=ffmpeg_tools.run,
                                  kind="short_best" if plan.render_quality == "best" else "short",
                                  duration_s=length, cancelled=cancelled, cwd=encode_cwd,
                                  on_progress=lambda f: report(prepared + 0.02 + f * (encode_end - prepared - 0.02)))
    if cwd is not None:
        shutil.rmtree(cwd, ignore_errors=True)
    if grouped:
        shutil.rmtree(grouped.parent, ignore_errors=True)
    if source != mezzanine:
        source.unlink(missing_ok=True)  # a large copy, only needed for this encode
    if (has_video and (plan.text_behind or plan.focus_blur) and not plan.source_shows_words
            and split_layout(plan) is None):
        from . import behind_text

        busy = [(0.0, plan.hook_text_s if plan.hook_text else 0.0)]
        busy += [(float(o.get("start", 0.0)), float(o.get("start", 0.0)) + float(o.get("seconds", 1.5))) for o in plan.overlays]
        busy += extras.busy
        busy += [(a, b) for a, b, _s in tile_spans(plan, path)]  # 0.8.6: people in rows
        # never on an explainer card (the person is cut out and put back sharp: it would show through)
        busy += [(c["at"] - 0.3, c["at"] + 2.3) for c in plan.cards_used]
        power = plan.caption_power or _power_of(cap_words or out_words)
        items = (behind_text.pick_words(cap_words or out_words, power, output_length(plan, path), busy=busy)
                 if plan.text_behind else [])
        busy_all = busy + [(at - 0.2, at + behind_text.SHOW_S) for at, _ in items]
        if plan.focus_blur and plan.focus_span == "whole":
            # the whole clip, except while the hook text, a re-hook line, a card or a behind-word shows
            length, focus, t = output_length(plan, path), [], 0.3
            for a, b in [*sorted(busy_all), (length - 0.3, length)]:
                if a - t > 1.0:
                    focus.append((round(t, 2), round(a, 2)))
                t = max(t, b + 0.1)
        else:
            focus = (behind_text.pick_focus(cap_words or out_words, power, output_length(plan, path), busy=busy_all)
                     if plan.focus_blur else [])
        if focus:
            # only above the captions and what sits just above them (icons, animations): they stay as made
            import pysubs2

            subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path is not None and ass_path.exists() else None
            sharp = []
            for a, b in focus:
                top = caption_top_during(subs, a, b, out_h) if subs is not None else None
                # colour-only moods reach down to the captions; blurs stop above the icons/animations zone
                gap = 0.02 if plan.focus_look in ("mono", "dim", "warm", "cool") else 0.13
                sharp.append((a, b, round(max(0.3, (top / out_h if top is not None else 0.68) - gap), 3), plan.focus_look))
            focus = sharp
        if items or focus:
            try:
                layered = out_path.with_name(out_path.stem + "_behind" + out_path.suffix)
                family, file = vcaptions.FONTS.get(str(plan.caption_look.get("font") or ""), ("Anton", "Anton-Regular.ttf"))[:2]
                # Made on the processor: only the stretches with words are redrawn, with the same settings.
                same = None if encoder is not None else [
                    *hardware.cpu_args("short_best" if plan.render_quality == "best" else "short"),
                    "-r", _rate(plan.fps), "-g", str(round(plan.fps * 2))]
                plan.behind_used = behind_text.apply(out_path, items, layered, workspace / "behind", font=family,
                                                     font_file=file, colour=plan.behind_color,
                                                     face_top=face_top_out(plan, path), encode=same, focus=focus)
                layered.replace(out_path)
                if plan.behind_used.get("no_room"):
                    plan.notes.append(f"{plan.behind_used['no_room']} big word(s) behind the speaker left out: no room above the head")
            except Exception as exc:  # noqa: BLE001 - the layered words are polish; the Short is already made
                log.warning("Text behind the speaker failed (%s); the Short is kept without it", exc)
                plan.notes.append("text behind the speaker was skipped (the person could not be cut out)")
    report(1.0)
    if has_audio and not plan.plain_sound and out_path.exists():
        try:
            if lifted := _reach_loudness(out_path, plan.loudness_lufs, workspace, cancelled):
                plan.notes.append(f"sound lifted from {lifted['was']} to {lifted['is']} LUFS (one loud moment had kept everything quiet)")
        except ffmpeg_tools.MediaError as exc:
            log.warning("Lifting the loudness failed, the clip stays as it was: %s", exc)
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
        "captions_burned": bool(subtitle_name) or plan.source_shows_words,
        "still": str(still_path) if want_still and still_path.exists() else None,
        "caption_style": plan.caption_style,
        "text_hook": plan.hook_text,
        "overlays": plan.overlays,
        "zoom_windows": plan.zoom_windows,
        "power_words": power_words,
        "edit_style": plan.edit_style,
        "sound_effects": plan.sfx_used,
        "icons": plan.icons_used,
        "animations": plan.animations_used,
        "explainer_cards": plan.cards_used,
        "color": plan.grade_reasons,
        "color_shots": len({tuple(x["filters"]) for x in plan.grade_shots}),
        "sound_leads": plan.leads_used,
        "picture": plan.picture,
        **extras_mod.report(plan),
        "text_behind": plan.behind_used,
        "focus_blur": (plan.behind_used or {}).get("focus") if isinstance(plan.behind_used, dict) else None,
        "transition": plan.transition,
        "edit_style_reason": next((n.removeprefix("editing style: ") for n in plan.notes if n.startswith("editing style: ")), ""),
        "motion": plan.motion,
        "layout": split_layout(plan) or ({"kind": "stack" if plan.panel.get("second") else "explain" if plan.panel.get("explain") else "headline",
                                          **{k: v for k, v in plan.panel.items() if k != "second"}} if plan.panel else None),
        "broll": [{k: v for k, v in b.items() if k != "path"} for b in plan.broll],
        "music": bool(music_index is not None),
        "voice": bool(voice_index is not None),
        "watermark": bool(watermark_index is not None),
        "loudness_target": plan.loudness_lufs,
        "encoder": encoder.label if encoder else ("Processor (x264, best quality)" if plan.render_quality == "best"
                                                  else "Processor (x264)"),
        "smooth_camera": bool(plan.smooth_camera and has_video and split_layout(plan) is None and any(
            not s.fit and _smooth_crop(plan, s, path, plan.interpolate) for s in path.segments)),
        "notes": plan.notes,
        "words": [{"text": w.text, "start": w.start, "end": w.end, **({"fixed": True} if w.fixed else {})} for w in out_words],
        "beeps": len(plan.beeps),
        "names": plan.names_used,
        "label": plan.label,
        "hand_frames": len(plan.hand_frames),
        "adverts": [{"at": a.at, "seconds": a.seconds, "place": a.place, "note": a.note} for a in ads],
        "caption_language": plan.caption_language,
    }


def quality_check(path: Path, *, expected_duration: float, aspect: str, loudness_target: float,
                  expected_fps: float | None = None, dark_by_design: bool = False, expect_audio: bool = False) -> dict:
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
    if expect_audio:
        check("has_sound", bool(info.has_audio), "sound" if info.has_audio else "the video came out without its sound")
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
    # A text-on-black card source (EditPlan.source_shows_words) is dark on purpose (0.7.15).
    check("black_frames", visual["black_ratio"] < 0.2 or dark_by_design,
          f"{visual['black_s']}s black" + (" (the source is a text-on-black card)" if dark_by_design else ""),
          blocking=False)
    report["visual"] = visual
    report["probe"] = info.to_dict()
    return report
