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
SIZE_RATIO = 0.18
CENTRE_Y = 0.30  # when no person is found


def pick_words(words: list, power: dict | None, total_s: float) -> list[tuple[float, str]]:
    """(time, WORD) for the big words: the strongest word of each stretch, spaced out."""
    chosen: list[tuple[float, str]] = []
    for w in words:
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
              colour: str = "#FFFFFF", centre_y: float = CENTRE_Y) -> Path:
    """The big words as an .ass file (one event each, fading and settling in)."""
    import pysubs2

    from ..vendor.autoclip import captions as vcaptions

    subs = pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    style = pysubs2.SSAStyle()
    style.fontname = font
    style.fontsize = round(height * SIZE_RATIO)
    style.primarycolor = vcaptions.hex_to_ass(colour, alpha=20)
    style.outline = 0
    style.shadow = 0
    style.bold = True
    style.alignment = pysubs2.Alignment.MIDDLE_CENTER
    subs.styles["Behind"] = style
    for at, word in items:
        longest = max(1, len(word))
        size = min(style.fontsize, round(width * 0.92 / (longest * 0.5)))
        tags = (f"\\pos({width // 2},{round(height * centre_y)})\\fs{size}\\fad(160,220)"
                f"\\fscx108\\fscy108\\t(0,260,\\fscx100\\fscy100)")
        subs.events.append(pysubs2.SSAEvent(start=pysubs2.make_time(s=at), end=pysubs2.make_time(s=at + SHOW_S),
                                            style="Behind", text="{" + tags + "}" + word))
    subs.save(str(path), encoding="utf-8")
    return path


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
          colour: str = "#FFFFFF", crf: int = 16) -> dict:
    """Draw ``items`` behind the person in ``video``; writes ``out``. Returns what was done."""
    info = ffmpeg_tools.probe(video)
    width, height = info.width or 1080, info.height or 1920
    work.mkdir(parents=True, exist_ok=True)
    mask = work / "person_mask.mkv"
    found = person_mask(video, mask)
    centre = word_centre(mask)
    ass = write_ass(work / "behind.ass", items, width=width, height=height, font=font, colour=colour, centre_y=centre)
    from ..vendor.autoclip import captions as vcaptions
    from ..vendor.autoclip import ffmpeg as vff

    cwd, subtitle_name, _fonts = vff.relative_filter_workspace(ass, vcaptions.FONT_DIR)
    graph = (f"[0:v]split=2[txt][orig];[txt]ass=filename={subtitle_name}:fontsdir=fonts[withtext];"
             f"[1:v]scale={width}:{height}:flags=bicubic,format=gray,gblur=sigma=3,"
             f"lut=y='clip((val-40)*1.6,0,255)'[m];"
             f"[withtext][orig][m]maskedmerge,format=yuv420p[v]")
    ffmpeg_tools.run(["-i", str(video.resolve()), "-i", str(mask.resolve()), "-filter_complex", graph,
                      "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
                      "-profile:v", "high", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
                      str(out.resolve())], duration_s=info.duration_s, cwd=cwd)
    return {"words": [w for _, w in items], "frames_with_person": found, "centre_y": round(centre, 3)}
