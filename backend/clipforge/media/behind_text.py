"""Text behind the speaker (0.7.20): big key words that sit BEHIND the person on screen.

The way editors do it in Premiere Pro or CapCut: the footage at the bottom, the text above it, and
a cutout of the person on top, so the words look as if they stand in the room behind the speaker.
Here, after the Short is rendered, MediaPipe's selfie segmenter (Apache 2.0, fetched from Google's
official host and verified) draws a soft mask of the person on every frame; the big words are drawn
on a copy of the Short, and the person is put back over them from the original frames.

The words are the clip's strongest ones (a number, the topic word, a strong emotion): one at a time,
huge, at head height, at most one every 3.5 s, each for about 1.8 s with a fade. The normal captions
stay in front (they are in both layers). Where no person is found the words simply show.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

import numpy as np

from . import ffmpeg_tools

log = logging.getLogger(__name__)

#: Mask resolution (the mask is smoothed and scaled up to the Short's size).
MASK_W, MASK_H = 288, 512
SHOW_S = 1.8
SPACING_S = 5.0
MAX_WORDS = 6
#: Size of the words (share of the frame height) and where their centre sits.
SIZE_RATIO = 0.24
CENTRE_Y = 0.30  # when no person is found
#: Capital height as a share of the font size (Anton), for placing the words' bottom edge.
CAP = 0.78
#: Never above this (the platforms' top bar).
SAFE_TOP = 0.06
#: Share of the letters' height tucked behind the head when it reaches into the words.
TUCK = 0.38


def pick_words(words: list, power: dict | None, total_s: float,
               busy: list[tuple[float, float]] | None = None) -> list[tuple[float, str]]:
    """(time, WORD) for the big words: the strongest word of each stretch, spaced out, never while
    other big text is on screen (``busy``: the text hook, re-hook lines)."""
    chosen: list[tuple[float, str]] = []
    for w in words:
        if any(a - SHOW_S <= w.start <= b + 0.2 for a, b in busy or []):
            continue
        text = w.text.strip().strip(".,!?;:\"'").upper()
        core = text.lower()
        score = (power or {}).get(core, 0.0)
        if any(ch.isdigit() for ch in core):
            score = max(score, 1.0)
        if score < 0.7 or len(text) < 3 or w.start > total_s - SHOW_S or w.start < 0.4 or text in {t for _, t in chosen}:
            continue
        if any(abs(w.start - t) < SPACING_S for t, _ in chosen):
            continue
        chosen.append((round(float(w.start), 3), text[:12]))
        if len(chosen) >= MAX_WORDS:
            break
    return chosen


def word_centre(mask: Path) -> float:
    """Where the big words go (share of the height): at the top of the head, so most letters show
    above and beside it. From the median person mask."""
    raw = b"".join(subprocess.run(["ffmpeg", "-v", "error", "-i", str(m), "-vf", "fps=2", "-f", "rawvideo", "-pix_fmt",
                                   "gray", "-"], capture_output=True, check=False).stdout
                   for m in (mask if isinstance(mask, list) else [mask]))
    size = MASK_W * MASK_H
    frames = [np.frombuffer(raw[i:i + size], np.uint8).reshape(MASK_H, MASK_W) for i in range(0, len(raw) - size + 1, size)]
    if not frames:
        return CENTRE_Y
    person = np.median(np.stack(frames[:60]), axis=0) > 128
    cover = person.mean(axis=1)
    rows = np.flatnonzero(cover > 0.02)
    if rows.size == 0:
        return CENTRE_Y
    top = rows[0]
    # the word sits at the top of the head: most of it shows above and beside the head, the head
    # covers the lower middle of it (the look editors make by hand)
    centre = top / MASK_H + SIZE_RATIO * 0.22
    return float(min(0.45, max(0.15, centre)))


def best_centre(mask: Path | list[Path], cap: float, width_share: float = 0.94) -> tuple[float, float, float] | None:
    """0.7.20: where the big words show best, as editors place them: big, across the top, the head
    covering only the bottom of the letters. Tries heights in the upper half and sizes down to 60%
    (a smaller word above a tall head beats a big one hidden behind it). Returns (centre share,
    covered share, size scale) or None without a mask."""
    raw = b"".join(subprocess.run(["ffmpeg", "-v", "error", "-i", str(m), "-vf", "fps=2", "-f", "rawvideo", "-pix_fmt",
                                   "gray", "-"], capture_output=True, check=False).stdout
                   for m in (mask if isinstance(mask, list) else [mask]))
    size = MASK_W * MASK_H
    frames = [np.frombuffer(raw[i:i + size], np.uint8).reshape(MASK_H, MASK_W) for i in range(0, len(raw) - size + 1, size)]
    if not frames:
        return None
    person = np.percentile(np.stack(frames[:60]), 75, axis=0) > 100  # where the person usually is (moves too)
    left = int(MASK_W * (1 - width_share) / 2)
    best = None
    for scale in (1.0, 0.9, 0.8, 0.7, 0.6):
        half = cap * scale / 2
        for centre in np.arange(SAFE_TOP + half, 0.5, 0.01):
            top, bottom = int((centre - half) * MASK_H), int((centre + half) * MASK_H)
            covered = float(person[top:bottom, left:MASK_W - left].mean())
            # a little cover is the effect (0.12); more hides the word; smaller words cost a bit
            score = 2 * max(0.0, covered - 0.12) + 0.35 * (1 - scale) + 0.02 * abs(covered - 0.12)
            if best is None or score < best[0]:
                best = (score, float(centre), covered, scale)
    return best[1], best[2], best[3]


def write_ass(path: Path, items: list[tuple[float, str]], *, width: int, height: int, font: str = "Anton",
              colour: str = "#FFFFFF", centre_y: float = CENTRE_Y, font_file: str = "Anton-Regular.ttf",
              scale: float = 1.0) -> Path:
    """The big words as an .ass file: each rises into place with a fade and settles (a small motion
    graphic), then fades out."""
    import pysubs2

    from ..vendor.autoclip import captions as vcaptions

    subs = pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    style = pysubs2.SSAStyle()
    style.fontname = font
    style.fontsize = round(height * SIZE_RATIO * scale)
    style.primarycolor = vcaptions.hex_to_ass(colour)
    dark = colour.upper() in ("#101010", "#111111", "#000000")
    style.outlinecolor = vcaptions.hex_to_ass("#FFFFFF" if dark else "#000000", alpha=200)
    style.backcolor = vcaptions.hex_to_ass("#000000", alpha=170)
    style.outline = 0
    style.shadow = round(height / 1920 * 6, 1)
    style.bold = False
    style.alignment = pysubs2.Alignment.MIDDLE_CENTER
    subs.styles["Behind"] = style
    per_char = vcaptions.char_width(font_file, True) or 0.5
    x = width // 2
    y = round(height * centre_y)
    rise = round(height * 0.035)
    for at, word in items:
        letters = max(1, len(word))
        size = min(style.fontsize, round(width * 0.94 / (letters * per_char)))
        # wide letter spacing spreads the word across the frame, so the head hides a gap, not letters
        natural = letters * per_char * size
        spacing = min(size * 0.16, max(0.0, (width * 0.94 - natural) / max(1, letters - 1)))
        tags = (f"\\move({x},{y + rise},{x},{y},0,280)\\fs{size}\\fsp{spacing:.0f}\\fad(180,240)"
                f"\\fscx90\\fscy90\\t(0,280,\\fscx100\\fscy100)")
        subs.events.append(pysubs2.SSAEvent(start=pysubs2.make_time(s=at), end=pysubs2.make_time(s=at + SHOW_S),
                                            style="Behind", text="{" + tags + "}" + word))
    subs.save(str(path), encoding="utf-8")
    return path


def word_colour(video: Path, mask: Path, centre_y: float) -> str:
    """0.7.20: white words on a dark background, near-black on a light one: the brightness of the
    background (the person left out) in the band where the words go."""
    def frame(path: Path, fmt: str, channels: int) -> np.ndarray | None:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.5", "-i", str(path), "-frames:v", "1", "-vf",
                              f"scale={MASK_W}:{MASK_H}", "-f", "rawvideo", "-pix_fmt", fmt, "-"],
                             capture_output=True, check=False).stdout
        size = MASK_W * MASK_H * channels
        return np.frombuffer(raw[:size], np.uint8).reshape(MASK_H, MASK_W) if len(raw) >= size else None

    picture, person = frame(video, "gray", 1), frame(mask, "gray", 1)
    if picture is None:
        return "#FFFFFF"
    band = slice(max(0, int((centre_y - SIZE_RATIO * 0.5) * MASK_H)), int((centre_y + SIZE_RATIO * 0.5) * MASK_H))
    region = picture[band]
    keep = (person[band] < 100) if person is not None else np.ones_like(region, bool)
    level = float(region[keep].mean()) if keep.any() else float(region.mean())
    return "#111111" if level > 150 else "#FFFFFF"


def person_mask(video: Path, dest: Path) -> int:
    """A grey mask video of the person (white) at MASK_W x MASK_H, one frame per frame of ``video``.
    Returns the number of frames that had a person."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import ImageSegmenter, ImageSegmenterOptions, RunningMode

    from . import models

    info = ffmpeg_tools.probe(video)
    fps = info.fps or 30.0
    options = ImageSegmenterOptions(base_options=BaseOptions(model_asset_path=str(models.ensure("selfie_segmenter"))),
                                    running_mode=RunningMode.VIDEO, output_confidence_masks=True,
                                    output_category_mask=False)
    reader = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"scale={MASK_W}:{MASK_H}",
                               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    writer = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray",
                               "-s", f"{MASK_W}x{MASK_H}", "-r", f"{fps:.6f}", "-i", "-", "-c:v", "ffv1", str(dest)],
                              stdin=subprocess.PIPE)
    size = MASK_W * MASK_H * 3
    found, n = 0, 0
    mask = None
    try:
        with ImageSegmenter.create_from_options(options) as segmenter:
            while True:
                raw = reader.stdout.read(size) if reader.stdout else b""
                if len(raw) < size:
                    break
                # 0.7.50: every frame (no frame reuses another's cut-out), and held over from the frame
                # before (85 %): a hand or a strand of hair the model misses for a frame stays the
                # person — the safe side, since what is in the mask is never drawn over.
                frame = np.frombuffer(raw, np.uint8).reshape(MASK_H, MASK_W, 3)
                result = segmenter.segment_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=frame),
                                                     round(n * 1000 / fps))
                conf = (result.confidence_masks[0].numpy_view() if result.confidence_masks
                        else np.zeros((MASK_H, MASK_W)))
                now = np.clip(conf, 0.0, 1.0) * 255
                if mask is not None:
                    now = np.maximum(now, mask.astype(np.float32) * 0.85)
                mask = now.astype(np.uint8)
                found += int(mask.mean() > 8)
                writer.stdin.write(mask.tobytes())
                n += 1
    finally:
        if writer.stdin:
            writer.stdin.close()
        writer.wait(timeout=600)
        reader.wait(timeout=600)
    return found


def _place(video: Path, masks: list[Path], face_top: float | None, colour: str) -> tuple[float, float | None, float, str]:
    """Where the words go (centre share), how much the person covers there, their size scale, their colour."""
    cap = SIZE_RATIO * CAP
    placed = best_centre(masks, cap)
    scale = 1.0
    if placed is not None:
        centre, covered, scale = placed
    else:
        centre, covered = (face_top - 0.01 - cap / 2 if face_top else word_centre(masks[0])), None
    centre = float(max(SAFE_TOP + cap * scale / 2, min(0.5, centre)))
    if colour == "auto" or not colour:
        colour = word_colour(video, masks[0], centre)
    return centre, covered, scale, colour


FOCUS_SIGMA = 14
FOCUS_FADE_S = 0.35
#: 0.7.50: what happens to the background (above the captions) while the speaker stays as they are.
BACKGROUNDS = {
    "blur": f"gblur=sigma={FOCUS_SIGMA}",
    "dim": "eq=brightness=-0.16:saturation=0.75,vignette=PI/4",
    "mono": "hue=s=0,eq=contrast=1.05",
    "dream": "gblur=sigma=7,eq=brightness=0.05:saturation=1.12:gamma=1.05",
    "warm": "colortemperature=temperature=4200:mix=0.75,eq=saturation=1.05",
    "cool": "colortemperature=temperature=9500:mix=0.75,eq=brightness=-0.03",
}


def _graph(subtitle_name: str, width: int, height: int, tuck: str, offset: float = 0.0,
           focus: list[tuple] | None = None, with_words: bool = True) -> str:
    # The mask is made generous (a soft confidence counts as the person, then grown by a few pixels)
    # so no edge of the hair, a shoulder or a hand is ever drawn over: the person always stays whole.
    # The person goes back on top as a cut-out with the mask as its alpha (every colour plane follows
    # it; a grey mask in maskedmerge left the words' colour faintly in the face). ``offset``: where a
    # piece starts in the Short, so the words keep their times. ``focus`` (0.7.40): windows where the
    # background softly blurs (fading in and out) while the person stays sharp in front.
    shift = f"setpts=PTS-STARTPTS+{offset:.6f}/TB," if offset else ""
    focus = [f for f in (focus or []) if f[1] - f[0] > 2 * FOCUS_FADE_S]
    if focus:
        layers = "".join(f"[f{n}]" for n in range(len(focus)))
        parts = [f"[0:v]{shift}split={len(focus) + 2}[base][orig]{layers}"]
        current = "[base]"
        for n, f in enumerate(focus):
            a, b = f[0], f[1]
            # Only above the captions (already in the Short): they, the icons and the animations stay
            # sharp. The blurred band ends in three softer steps, so there is no hard line.
            limit = f[2] if len(f) > 2 else 0.5
            hb = max(8, round(limit * height / 2) * 2)
            feather = max(2, round(0.02 * height / 2) * 2)
            # 0.7.60: the background treatment works only during its window (``enable``): a blur of
            # every frame of the stretch for a 2.6-second focus pull was most of this pass's time.
            on = f":enable='between(t,{a:.3f},{b:.3f})'"
            treat = ",".join(f + on for f in BACKGROUNDS.get(f[3] if len(f) > 3 else "blur", BACKGROUNDS["blur"]).split(","))
            parts.append(f"[f{n}]{treat},format=yuva420p,"
                         f"fade=t=in:st={a:.3f}:d={FOCUS_FADE_S}:alpha=1{on},"
                         f"fade=t=out:st={b - FOCUS_FADE_S:.3f}:d={FOCUS_FADE_S}:alpha=1{on},split=3[fa{n}][fm{n}][fz{n}]")
            parts.append(f"[fa{n}]crop=iw:{hb - 2 * feather}:0:0[fA{n}]")
            parts.append(f"[fm{n}]crop=iw:{feather}:0:{hb - 2 * feather},colorchannelmixer=aa=0.6{on}[fM{n}]")
            parts.append(f"[fz{n}]crop=iw:{feather}:0:{hb - feather},colorchannelmixer=aa=0.25{on}[fZ{n}]")
            parts.append(f"{current}[fA{n}]overlay=0:0:enable='between(t,{a:.3f},{b:.3f})':format=yuv420[g{n}a]")
            parts.append(f"[g{n}a][fM{n}]overlay=0:{hb - 2 * feather}:enable='between(t,{a:.3f},{b:.3f})':format=yuv420[g{n}b]")
            parts.append(f"[g{n}b][fZ{n}]overlay=0:{hb - feather}:enable='between(t,{a:.3f},{b:.3f})':format=yuv420[bg{n}]")
            current = f"[bg{n}]"
        parts.append(f"{current}ass=filename={subtitle_name}:fontsdir=fonts[withtext]")
        head = ";".join(parts) + ";"
    else:
        head = f"[0:v]{shift}split=2[txt][orig];[txt]ass=filename={subtitle_name}:fontsdir=fonts[withtext];"
    # Words behind the person: the mask is grown generously (nothing of the person is ever drawn over).
    # Background moods only (no words): grown once and feathered more, so no ring of untouched
    # background shows around the hair.
    grow = "dilation,dilation,dilation," if with_words else "dilation,"
    feather = 2 if with_words else 3
    return (head + f"[1:v]{shift}format=gray,lut=y='if(gt(val,70),255,val*3)',{grow}"
            f"scale={width}:{height}:flags=bicubic,{tuck}gblur=sigma={feather}[m];"
            f"[orig]format=yuva420p[origa];[origa][m]alphamerge[person];"
            f"[withtext][person]overlay=0:0:format=yuv420,format=yuv420p" + (",setpts=PTS-STARTPTS" if offset else "")
            + "[v]")


def pick_focus(words: list, power: dict | None, total_s: float, busy: list[tuple[float, float]] | None = None,
               *, most: int = 2, seconds: float = 2.6, spacing: float = 9.0) -> list[tuple[float, float]]:
    """0.7.40: the moments to pull focus on (background blurs, the speaker stays sharp): the lines that
    carry the clip's strongest words, a couple per clip, far apart, off the hook."""
    picked: list[tuple[float, float]] = []
    scored = []
    for w in words:
        key = w.text.strip().strip(".,!?;:\"'").lower()
        score = (power or {}).get(key, 0.0)
        if score >= 0.75 and 3.0 <= w.start <= total_s - seconds - 0.5:
            scored.append((score, float(w.start)))
    for _score, at in sorted(scored, reverse=True):
        a, b = max(0.0, at - 0.3), at - 0.3 + seconds
        if any(x - 0.3 < b and a < y + 0.3 for x, y in busy or []):
            continue
        if all(abs(a - pa) >= spacing for pa, _ in picked):
            picked.append((round(a, 2), round(b, 2)))
        if len(picked) >= most:
            break
    return sorted(picked)


def _tuck(centre: float, covered: float | None, scale: float, face_top: float | None, height: int) -> str:
    # When the head reaches up into the words (little headroom), only the bottom of the letters is
    # tucked behind it: above this line the words stay in front, so they read in full and still feel
    # "behind" (the editors' look). Never below the forehead: the face always stays clear.
    if covered is not None and covered <= 0.1:
        return ""
    cut = centre + SIZE_RATIO * CAP * scale * (0.5 - TUCK)
    if face_top:
        cut = min(cut, face_top - 0.015)
    return f"drawbox=x=0:y=0:w=iw:h={max(0, round(cut * height))}:color=black:t=fill,"


def keyframes(video: Path) -> list[float]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-skip_frame", "nokey", "-show_entries",
                          "frame=pts_time", "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=False).stdout
    vals = [x.strip().strip(",") for x in out.split()]
    return sorted({round(float(x), 6) for x in vals if x and x != "N/A"})


def windows(items: list[tuple[float, str]], keys: list[float], duration: float,
            focus: list[tuple] | None = None) -> list[tuple[float, float]]:
    """The stretches to redraw: each word's time (and focus moment), widened to the keyframes around it
    (so everything else is copied untouched), overlapping ones merged."""
    spans: list[list[float]] = []
    wanted = sorted([(at - 0.05, at + SHOW_S + 0.1) for at, _ in items] + [(f[0] - 0.05, f[1] + 0.05) for f in focus or []])
    for a, b in wanted:
        start = max((k for k in keys if k <= a + 1e-6), default=0.0)
        end = min((k for k in keys if k >= b - 1e-6), default=duration)
        if spans and start <= spans[-1][1] + 1e-6:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    return [(a, b) for a, b in spans]


def _frames(video: Path) -> int:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(video)], capture_output=True, text=True,
                         check=False).stdout.strip()
    return int(out) if out.isdigit() else -1


def _in_pieces(video: Path, items: list[tuple[float, str]], out: Path, work: Path, *, font: str, font_file: str,
               colour: str, face_top: float | None, encode: list[str],
               focus: list[tuple] | None = None) -> dict | None:
    """0.7.30: redraw only the stretches with a word (from keyframe to keyframe, encoded exactly like the
    Short) and copy the rest untouched: about twice as fast, and most of the Short is never encoded twice.
    None when it can't be done cleanly (the caller then redraws the whole Short)."""
    info = ffmpeg_tools.probe(video)
    width, height = info.width or 1080, info.height or 1920
    keys = keyframes(video)
    if len(keys) < 2:
        return None
    spans = windows(items, keys, info.duration_s, focus)
    if not spans or sum(b - a for a, b in spans) > 0.8 * info.duration_s:
        return None  # nearly all of it: one pass is simpler
    pieces_dir = work / "pieces"
    pieces_dir.mkdir(parents=True, exist_ok=True)
    fps = info.fps or 30.0
    # Whole GOPs, cut by frame count (with B-frames a cut by time takes a frame or two too many).
    plain = [x for i, x in enumerate(encode) if x != "-r" and (i == 0 or encode[i - 1] != "-r")]

    def frames_in(a: float, b: float) -> int:
        return round((b - a) * fps)

    def cut_copy(a: float, b: float, dest: Path, fmt: str) -> None:
        ffmpeg_tools.run(["-ss", f"{a:.6f}", "-i", str(video.resolve()), "-map", "0:v", "-frames:v", str(frames_in(a, b)),
                          "-c", "copy", *(["-bsf:v", "h264_mp4toannexb", "-f", "mpegts"] if fmt == "ts" else []),
                          str(dest.resolve())], duration_s=b - a)

    cut, masks, found = [], [], 0
    for n, (a, b) in enumerate(spans):
        src = pieces_dir / f"src{n}.mp4"
        cut_copy(a, b, src, "mp4")
        mask = pieces_dir / f"mask{n}.mkv"
        found += person_mask(src, mask)
        cut.append(src)
        masks.append(mask)
    centre, covered, scale, colour = _place(cut[0], masks, face_top, colour)
    ass = write_ass(work / "behind.ass", items, width=width, height=height, font=font, colour=colour, centre_y=centre,
                    font_file=font_file, scale=scale)
    from ..vendor.autoclip import captions as vcaptions
    from ..vendor.autoclip import ffmpeg as vff

    cwd, subtitle_name, _fonts = vff.relative_filter_workspace(ass, vcaptions.FONT_DIR)
    tuck = _tuck(centre, covered, scale, face_top, height)
    # The Short again: untouched stretches straight from it, the redrawn ones in between (as MPEG-TS,
    # which joins H.264 cleanly), then its sound as it is.
    lines: list[str] = []
    t, k = 0.0, 0
    for n, (a, b) in enumerate(spans):
        if a > t + 1e-3:
            part = pieces_dir / f"copy{k}.ts"
            k += 1
            cut_copy(t, a, part, "ts")
            lines.append(f"file '{part.resolve()}'")
        piece = pieces_dir / f"drawn{n}.ts"
        ffmpeg_tools.run(["-i", str(cut[n].resolve()), "-i", str(masks[n].resolve()), "-filter_complex",
                          _graph(subtitle_name, width, height, tuck, offset=a,
                                 focus=[(max(f[0], a), min(f[1], b), *f[2:]) for f in focus or [] if f[0] < b and f[1] > a],
                                 with_words=bool(items)),
                          "-map", "[v]", *plain,
                          "-fps_mode", "passthrough", "-frames:v", str(frames_in(a, b)), "-bsf:v", "h264_mp4toannexb",
                          "-f", "mpegts", str(piece.resolve())], duration_s=b - a, cwd=cwd)
        lines.append(f"file '{piece.resolve()}'")
        t = b
    if t < info.duration_s - 1e-3:
        part = pieces_dir / f"copy{k}.ts"
        cut_copy(t, info.duration_s + 1.0, part, "ts")
        lines.append(f"file '{part.resolve()}'")
    listing = pieces_dir / "list.txt"
    listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ffmpeg_tools.run(["-f", "concat", "-safe", "0", "-i", str(listing.resolve()), "-i", str(video.resolve()),
                      "-map", "0:v", "-map", "1:a?", "-c", "copy", "-movflags", "+faststart", str(out.resolve())],
                     duration_s=info.duration_s)
    # Checked: as many frames as the Short, the same length, and it decodes without an error.
    same = abs(_frames(out) - _frames(video)) <= 1 and abs(ffmpeg_tools.probe(out).duration_s - info.duration_s) < 0.15
    errors = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-map", "0:v", "-f", "null", "-"],
                            capture_output=True, text=True, check=False).stderr.strip()
    if not same or errors:
        log.warning("Words behind the speaker: the pieces didn't join cleanly (%s); redrawing the whole Short",
                    errors[:200] or "frame count")
        out.unlink(missing_ok=True)
        return None
    return {"words": [w for _, w in items], "frames_with_person": found, "centre_y": round(centre, 3),
            "covered": round(covered, 3) if covered is not None else None, "scale": scale, "tucked": bool(tuck),
            "colour": colour, "redrawn_s": round(sum(b - a for a, b in spans), 2), "focus": focus or []}


def apply(video: Path, items: list[tuple[float, str]], out: Path, work: Path, *, font: str = "Anton",
          font_file: str = "Anton-Regular.ttf", colour: str = "auto", face_top: float | None = None,
          crf: int = 16, encode: list[str] | None = None, focus: list[tuple] | None = None) -> dict:
    """Draw ``items`` behind the person in ``video``; writes ``out``. ``face_top``: the top of the
    face (share of the height), so the words stay above it: only hair may cover them, never the face.
    ``encode``: the encoder arguments the Short was made with (the processor's); with them only the
    stretches with words are redrawn. Returns what was done."""
    work.mkdir(parents=True, exist_ok=True)
    if encode:
        try:
            done = _in_pieces(video, items, out, work, font=font, font_file=font_file, colour=colour,
                              face_top=face_top, encode=encode, focus=focus)
            if done is not None:
                return done
        except Exception as exc:  # noqa: BLE001 - the whole-Short pass below still makes it
            log.warning("Words behind the speaker in pieces failed (%s); redrawing the whole Short", exc)
    info = ffmpeg_tools.probe(video)
    width, height = info.width or 1080, info.height or 1920
    mask = work / "person_mask.mkv"
    found = person_mask(video, mask)
    centre, covered, scale, colour = _place(video, [mask], face_top, colour)
    ass = write_ass(work / "behind.ass", items, width=width, height=height, font=font, colour=colour, centre_y=centre,
                    font_file=font_file, scale=scale)
    from ..vendor.autoclip import captions as vcaptions
    from ..vendor.autoclip import ffmpeg as vff

    cwd, subtitle_name, _fonts = vff.relative_filter_workspace(ass, vcaptions.FONT_DIR)
    tuck = _tuck(centre, covered, scale, face_top, height)
    ffmpeg_tools.run(["-i", str(video.resolve()), "-i", str(mask.resolve()), "-filter_complex",
                      _graph(subtitle_name, width, height, tuck, focus=focus, with_words=bool(items)),
                      "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
                      "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                      str(out.resolve())], duration_s=info.duration_s, cwd=cwd)
    return {"words": [w for _, w in items], "frames_with_person": found, "centre_y": round(centre, 3),
            "covered": round(covered, 3) if covered is not None else None, "scale": scale, "tucked": bool(tuck),
            "colour": colour}
