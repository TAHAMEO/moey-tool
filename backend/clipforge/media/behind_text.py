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
SPACING_S = 3.5
MAX_WORDS = 8
#: Size of the words (share of the frame height) and where their centre sits.
SIZE_RATIO = 0.21
CENTRE_Y = 0.30  # when no person is found
#: Capital height as a share of the font size (Anton), for placing the words' bottom edge.
CAP = 0.78
#: Never above this (the platforms' top bar).
SAFE_TOP = 0.12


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
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mask), "-vf", "fps=2", "-f", "rawvideo", "-pix_fmt", "gray",
                          "-"], capture_output=True, check=False).stdout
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


def write_ass(path: Path, items: list[tuple[float, str]], *, width: int, height: int, font: str = "Anton",
              colour: str = "#FFFFFF", centre_y: float = CENTRE_Y, font_file: str = "Anton-Regular.ttf") -> Path:
    """The big words as an .ass file: each rises into place with a fade and settles (a small motion
    graphic), then fades out."""
    import pysubs2

    from ..vendor.autoclip import captions as vcaptions

    subs = pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    style = pysubs2.SSAStyle()
    style.fontname = font
    style.fontsize = round(height * SIZE_RATIO)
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
        size = min(style.fontsize, round(width * 0.96 / (max(1, len(word)) * per_char)))
        tags = (f"\\move({x},{y + rise},{x},{y},0,280)\\fs{size}\\fad(180,240)"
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
                if n % 2 == 0 or mask is None:  # every other frame: a talking person moves little in 1/30 s
                    frame = np.frombuffer(raw, np.uint8).reshape(MASK_H, MASK_W, 3)
                    result = segmenter.segment_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=frame),
                                                         round(n * 1000 / fps))
                    conf = (result.confidence_masks[0].numpy_view() if result.confidence_masks
                            else np.zeros((MASK_H, MASK_W)))
                    mask = (np.clip(conf, 0.0, 1.0) * 255).astype(np.uint8)
                found += int(mask.mean() > 8)
                writer.stdin.write(mask.tobytes())
                n += 1
    finally:
        if writer.stdin:
            writer.stdin.close()
        writer.wait(timeout=600)
        reader.wait(timeout=600)
    return found


def apply(video: Path, items: list[tuple[float, str]], out: Path, work: Path, *, font: str = "Anton",
          font_file: str = "Anton-Regular.ttf", colour: str = "auto", face_top: float | None = None,
          crf: int = 16) -> dict:
    """Draw ``items`` behind the person in ``video``; writes ``out``. ``face_top``: the top of the
    face (share of the height), so the words stay above it: only hair may cover them, never the face.
    Returns what was done."""
    info = ffmpeg_tools.probe(video)
    width, height = info.width or 1080, info.height or 1920
    work.mkdir(parents=True, exist_ok=True)
    mask = work / "person_mask.mkv"
    found = person_mask(video, mask)
    cap = SIZE_RATIO * CAP
    if face_top:
        # the words' bottom edge a little above the forehead: they overlap the hair, never the face
        centre = face_top - 0.01 - cap / 2
    else:
        centre = word_centre(mask)
    centre = float(max(SAFE_TOP + cap / 2, min(0.45, centre)))
    if colour == "auto" or not colour:
        colour = word_colour(video, mask, centre)
    ass = write_ass(work / "behind.ass", items, width=width, height=height, font=font, colour=colour, centre_y=centre,
                    font_file=font_file)
    from ..vendor.autoclip import captions as vcaptions
    from ..vendor.autoclip import ffmpeg as vff

    cwd, subtitle_name, _fonts = vff.relative_filter_workspace(ass, vcaptions.FONT_DIR)
    # The mask is made generous (a soft confidence counts as the person, then grown by a few pixels)
    # so no edge of the hair, a shoulder or a hand is ever drawn over: the person always stays whole.
    # The person goes back on top as a cut-out with the mask as its alpha (every colour plane follows
    # it; a grey mask in maskedmerge left the words' colour faintly in the face).
    graph = (f"[0:v]split=2[txt][orig];[txt]ass=filename={subtitle_name}:fontsdir=fonts[withtext];"
             f"[1:v]format=gray,lut=y='if(gt(val,70),255,val*3)',dilation,dilation,dilation,"
             f"scale={width}:{height}:flags=bicubic,gblur=sigma=2[m];"
             f"[orig]format=yuva420p[origa];[origa][m]alphamerge[person];"
             f"[withtext][person]overlay=0:0:format=yuv420,format=yuv420p[v]")
    ffmpeg_tools.run(["-i", str(video.resolve()), "-i", str(mask.resolve()), "-filter_complex", graph,
                      "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
                      "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                      str(out.resolve())], duration_s=info.duration_s, cwd=cwd)
    return {"words": [w for _, w in items], "frames_with_person": found, "centre_y": round(centre, 3),
            "colour": colour}
