"""Makes the pictures of the caption looks (0.8.4): every caption motion, caption effect, editing style and template drawn by
CLIPFORGE's own caption renderer on a plain coloured background, as a still (.webp) and a short loop (.mp4).
No footage and no people: what is shown is the caption itself.

    backend/.venv/bin/python scripts/make_caption_previews.py [name ...]      (needs FFmpeg with libass)
"""
from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from clipforge import styles, templates
from clipforge.media import render
from clipforge.vendor.autoclip import captions as vc

OUT = ROOT / "frontend" / "public" / "caption-previews"
W, H = 1080, 1920
WIDE, TALL = 1080, 810                     # the picture under the captions (4:3); the card shows the part the line fills
MARGIN = 0.46
LINES = {
    "podcast": "The best advice I ever got", "education": "Learn this in ten seconds", "business": "This changed our whole business",
    "story": "Nobody believed what happened next", "motivation": "Never give up on yourself", "entertainment": "Wait for the ending",
    "news": "Here is what we know", "minimal": "Small moments big stories", "meme": "Bro really said that", "animated": "Watch the numbers grow",
}
BACKS = [("#14162B", "#4A3A9E"), ("#0B1F2A", "#1C6E7A"), ("#24121C", "#8E3A5C"), ("#101B30", "#2F5DA0"), ("#1F1712", "#8A5A34"), ("#141E17", "#3F7050")]


def background(n: int, path: Path) -> None:
    a, b = (np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], float) for c in BACKS[n % len(BACKS)])
    y, x = np.mgrid[0:TALL, 0:WIDE] / np.array([TALL, WIDE])[:, None, None]
    lights = sum(s * np.clip((r - np.hypot((x - cx) * 4 / 3, y - cy)) / 0.04, 0, 1)      # so glass has something to show through
                 for cx, cy, r, s in ((0.2, 0.36, 0.16, 0.10), (0.76, 0.6, 0.2, 0.12), (0.55, 0.3, 0.1, 0.08)))[..., None]
    k = np.clip((x * 0.55 + y * 0.75) + 0.22 * np.exp(-((x - 0.8) ** 2 + (y - 0.2) ** 2) / 0.05) - 0.25, 0, 1)[..., None]
    noise = np.random.default_rng(n).normal(0, 1.2, (TALL, WIDE, 1))
    Image.fromarray(np.clip(a * (1 - k) + b * k + lights * 255 + noise, 0, 255).astype(np.uint8)).save(path)


def words(text: str) -> tuple[list, float]:
    out, at = [], 0.15
    for token in text.split():
        length = 0.24 + 0.035 * len(token)
        out.append(vc.Word(text=token, start=round(at, 2), end=round(at + length, 2)))
        at += length + 0.03
    return out, at + 0.35


def make(name: str, style: vc.CaptionStyle, text: str, n: int) -> str:
    said, seconds = words(text)
    style = dataclasses.replace(style, margin_v_ratio=MARGIN)
    groups = vc.group_words(said, max_words=style.max_words, max_chars=vc.line_chars(style, width=W, height=H))
    strongest = max(said, key=lambda w: len(w.text))
    line = next(g for g in groups if strongest in g.words)
    size = H * style.size_ratio
    drawn = max(vc._text_width(g.text.upper() if style.all_caps else g.text, style, size) for g in groups)
    if style.animation == "stack":
        drawn = vc._text_width(strongest.text, style, size) * 1.9
    wide = round(min(W, max(420, drawn * 1.12 + size * 1.7)) / 4) * 4
    tall = wide * 3 // 4
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        background(n, tmp / "bg.png")
        strong = strongest.text.lower()
        subs = vc.build_ass(said, style, width=W, height=H,
                            emphasis=lambda tokens: [i for i, t in enumerate(tokens) if t.lower() == strong])
        subs.save(str(tmp / "c.ass"))
        fonts = tmp / "fonts"
        fonts.symlink_to(vc.FONT_DIR)
        middle = H * (1 - MARGIN) - size * (0.5 if style.animation != "stack" else 1.5)
        top = round(middle - TALL / 2)
        chain = (f"[0:v]pad={W}:{H}:{(W - WIDE) // 2}:{top},ass=filename=c.ass:fontsdir=fonts,crop={wide}:{tall}:{(W - wide) // 2}:{round(middle - tall / 2)},scale=480:360:flags=lanczos,format=yuv420p[v]")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "30", "-t", f"{seconds:.2f}", "-i", "bg.png", "-filter_complex", chain,
                        "-map", "[v]", "-c:v", "libx264", "-crf", "25", "-preset", "slow", "-threads", "1", "-movflags", "+faststart", "-an",
                        str(OUT / f"{name}.mp4")], cwd=tmp, check=True)
        # the still: the line with the strongest word, whole (one word at a time: that word)
        at = min(seconds - 0.1, (line.words[-1] if style.animation not in ("signature", "scale", "word_box", "glow_word", "focus", "highlight") else strongest).end - (0.16 if style.animation == "editorial" else 0.05))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{at:.2f}", "-i", str(OUT / f"{name}.mp4"), "-frames:v", "1", "s.png"], cwd=tmp, check=True)
        Image.open(tmp / "s.png").save(OUT / f"{name}.webp", quality=82, method=6)
    return name


def looks() -> dict[str, tuple[vc.CaptionStyle, str]]:
    out = {f"motion-{key}": (style, "Your words look like this") for key, style in vc.PRESETS.items()}
    for effect in vc.FONT_EFFECTS:
        out[f"effect-{effect}"] = (dataclasses.replace(vc.PRESETS["signature"], effect=effect), "Your words look like this")
    for key, spec in styles.PRESETS.items():
        out[f"style-{key}"] = (render.apply_caption_look(vc.get_style(spec.caption_style or "signature"), styles.look_of(spec)), "Your words look like this")
    for key, t in templates.PRESETS.items():
        style = render.apply_caption_look(vc.get_style(t.style.caption_style or "signature"), styles.look_of(t.style))
        out[f"template-{key}"] = (style, LINES.get(t.category, "Your words look like this"))
    return out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    nothing = Path(tempfile.mkdtemp()) / "fonts.conf"      # only CLIPFORGE's own fonts, not another version installed here
    nothing.write_text("<?xml version=\"1.0\"?><fontconfig></fontconfig>")
    os.environ["FONTCONFIG_FILE"] = str(nothing)
    every = looks()
    wanted = [n for n in every if not sys.argv[1:] or n in sys.argv[1:] or any(n.startswith(a) for a in sys.argv[1:])]
    order = {n: i for i, n in enumerate(every)}
    with ThreadPoolExecutor(4) as pool:
        done = list(pool.map(lambda n: make(n, *every[n], order[n]), wanted))
    print(len(done), "made")
