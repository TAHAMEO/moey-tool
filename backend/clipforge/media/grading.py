"""Colour grading (0.7.50): correct first, then the look — the order colourists work in.

1. **Correction** (Auto, only what the picture needs): the clip's frames are measured (brightness
   percentiles, the colour cast on near-neutral pixels, saturation, how much is in deep shadow) and
   each fix is applied only past a threshold, and only part of the way (a correction should not be
   noticed): exposure, black and white points (levels), white balance, a lift of dark shadows
   (badly lit scenes), saturation.
2. **Look** (creative, optional): Cinematic (teal shadows, warm highlights), Warm, Cool, Moody,
   Vivid, Film, Black & white, Vintage — or the owner's own ``.cube`` LUT — at a chosen strength.
3. **Manual**: exposure, contrast, saturation, temperature and tint over the top.

Everything is FFmpeg filters inside the render graph (no extra encode). Measured, not guessed:
``analyze`` reads a few frames of the clip; ``correction`` returns the filters and why.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

#: Creative looks: name -> (label, filters at strength ``s`` 0-1). Mild at 1.0: a look supports the
#: picture, it doesn't replace it.
LOOKS: dict[str, tuple[str, object]] = {
    "cinematic": ("Cinematic", lambda s: f"colorbalance=rs={-0.08 * s:.3f}:bs={0.10 * s:.3f}:rh={0.08 * s:.3f}:gh={0.02 * s:.3f}:"
                                          f"bh={-0.08 * s:.3f},eq=contrast={1 + 0.06 * s:.3f}"),
    "warm": ("Warm", lambda s: f"colortemperature=temperature=5200:mix={0.6 * s:.2f},eq=saturation={1 + 0.06 * s:.3f}"),
    "cool": ("Cool", lambda s: f"colortemperature=temperature=7600:mix={0.6 * s:.2f}"),
    "moody": ("Moody", lambda s: f"eq=contrast={1 + 0.12 * s:.3f}:saturation={1 - 0.18 * s:.3f}:gamma={1 - 0.04 * s:.3f},"
                                  f"colorbalance=bs={0.05 * s:.3f}:bm={0.03 * s:.3f}"),
    "vivid": ("Vivid", lambda s: f"vibrance=intensity={0.25 * s:.3f},eq=contrast={1 + 0.05 * s:.3f}"),
    "film": ("Film", lambda s: f"colorbalance=rs={0.03 * s:.3f}:bs={-0.02 * s:.3f}:rh={0.02 * s:.3f},"
                                f"eq=contrast={1 + 0.08 * s:.3f}:saturation={1 - 0.06 * s:.3f}"),
    "bw": ("Black & white", lambda s: f"hue=s={1 - s:.2f},eq=contrast={1 + 0.12 * s:.3f}"),
    "vintage": ("Vintage", lambda s: f"curves=preset=vintage,eq=saturation={1 - 0.15 * s:.3f}"),
}
LUT_DIR_NAME = "luts"


@dataclass
class Stats:
    p2: float
    p50: float
    p98: float
    dark_share: float          # share of pixels below 30 (of 255)
    cast_r: float              # mean R / mean G on near-neutral pixels (1 = neutral)
    cast_b: float              # mean B / mean G
    saturation: float          # mean HSV saturation (0-1)
    sharpness: float           # variance of the Laplacian (higher = sharper)


@dataclass
class Grade:
    filters: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    def chain(self) -> str | None:
        return ",".join(self.filters) if self.filters else None


def analyze(video: Path, start: float, end: float, *, samples: int = 8) -> Stats | None:
    """Measure a few frames of ``video`` between ``start`` and ``end`` (small, fast)."""
    frames = []
    for k in range(samples):
        t = start + (end - start) * (k + 0.5) / samples
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf",
                              "scale=160:-2", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True,
                             check=False, timeout=60).stdout
        if raw:
            h = len(raw) // (160 * 3)
            if h:
                frames.append(np.frombuffer(raw[: 160 * 3 * h], np.uint8).reshape(h, 160, 3))
    if not frames:
        return None
    rgb = np.concatenate([f.reshape(-1, 3) for f in frames]).astype(np.float32)
    luma = 0.299 * rgb[:, 0] + 0.587 * rgb[:, 1] + 0.114 * rgb[:, 2]
    mx, mn = rgb.max(axis=1), rgb.min(axis=1)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1), 0)
    neutral = (sat < 0.25) & (luma > 40) & (luma < 220)
    pick = rgb[neutral] if neutral.sum() > 200 else rgb
    g = max(1.0, float(pick[:, 1].mean()))
    sharp = []
    for f in frames:
        gray = f.mean(axis=2)
        lap = gray[1:-1, 1:-1] * 4 - gray[:-2, 1:-1] - gray[2:, 1:-1] - gray[1:-1, :-2] - gray[1:-1, 2:]
        sharp.append(float(lap.var()))
    return Stats(p2=float(np.percentile(luma, 2)), p50=float(np.percentile(luma, 50)), p98=float(np.percentile(luma, 98)),
                 dark_share=float((luma < 30).mean()), cast_r=float(pick[:, 0].mean()) / g, cast_b=float(pick[:, 2].mean()) / g,
                 saturation=float(sat.mean()), sharpness=float(np.median(sharp)))


def correction(stats: Stats | None) -> Grade:
    """Only the fixes the picture needs, each part of the way."""
    grade = Grade()
    if stats is None:
        return grade
    # black and white points: stretch a washed-out or dim range (blacks half, whites 40 % of the way)
    lo = stats.p2 * 0.5 if stats.p2 > 18 else 0.0
    hi = 255 - (255 - stats.p98) * 0.4 if stats.p98 < 215 else 255.0
    if lo > 0 or hi < 255:
        # 0.7.60: a lookup table, not ``colorlevels``: the same stretch, but colorlevels crashed FFmpeg
        # (6.1 and 7.0: "free(): invalid size") in some full renders, failing every clip of a video.
        level = f"clip((val-{lo:.3f})*{255 / (hi - lo):.5f}\\,0\\,255)"
        grade.filters.append(f"lutrgb=r='{level}':g='{level}':b='{level}'")
        grade.reasons.append(f"levels: blacks at {stats.p2:.0f}, whites at {stats.p98:.0f} (of 255) stretched")
    # exposure: a dark or bright picture moves part of the way toward a mid-grey middle
    if stats.p50 < 95:
        gamma = min(1.35, 1 + (95 - stats.p50) / 160)
        grade.filters.append(f"eq=gamma={gamma:.3f}")
        grade.reasons.append(f"exposure: the middle of the picture is dark ({stats.p50:.0f}); brightened")
    elif stats.p50 > 175:
        gamma = max(0.85, 1 - (stats.p50 - 175) / 300)
        grade.filters.append(f"eq=gamma={gamma:.3f}")
        grade.reasons.append(f"exposure: the picture is bright ({stats.p50:.0f}); brought down")
    # badly lit: many deep shadows -> lift the shadows (the face out of the dark), keep the blacks
    if stats.dark_share > 0.22 and stats.p50 < 120:
        grade.filters.append("curves=all='0/0 0.12/0.17 0.35/0.40 1/1'")
        grade.reasons.append(f"lighting: {stats.dark_share:.0%} of the picture in deep shadow; shadows lifted")
    # white balance: neutral things should be neutral (gray world on near-neutral pixels), 60 % of the way
    r_gain, b_gain = 1 / max(0.5, stats.cast_r), 1 / max(0.5, stats.cast_b)
    if abs(r_gain - 1) > 0.04 or abs(b_gain - 1) > 0.04:
        r = 1 + (r_gain - 1) * 0.6
        b = 1 + (b_gain - 1) * 0.6
        grade.filters.append(f"colorchannelmixer=rr={min(1.25, max(0.8, r)):.3f}:bb={min(1.25, max(0.8, b)):.3f}")
        cast = "warm (orange)" if stats.cast_r > stats.cast_b else "cool (blue)"
        grade.reasons.append(f"white balance: a {cast} cast on neutral colours; corrected")
    # saturation: flat footage gets a little life, over-saturated a little less
    if stats.saturation < 0.16:
        grade.filters.append("eq=saturation=1.12")
        grade.reasons.append("saturation: flat colours; lifted a little")
    elif stats.saturation > 0.5:
        grade.filters.append("eq=saturation=0.92")
        grade.reasons.append("saturation: very strong colours; calmed a little")
    return grade


def look(name: str | None, strength: float = 1.0, lut: Path | None = None) -> Grade:
    """The creative look (or a .cube LUT) at ``strength`` (0-1)."""
    grade = Grade()
    strength = max(0.0, min(1.0, strength))
    if strength <= 0:
        return grade
    if lut is not None and lut.exists():
        grade.filters.append(f"lut3d=file={lut.name}")  # by name: baked with cwd = its folder (see bake)
        grade.reasons.append(f"look: your LUT {lut.name}")
    elif name and name in LOOKS:
        label, make = LOOKS[name]
        grade.filters.append(make(strength))
        grade.reasons.append(f"look: {label} at {strength:.0%}")
    return grade


def manual(exposure: float = 0.0, contrast: float = 0.0, saturation: float = 0.0, temperature: float = 0.0,
           tint: float = 0.0) -> Grade:
    """The owner's own sliders (each -1..1; 0 = untouched)."""
    grade = Grade()
    eq = []
    if exposure:
        eq.append(f"brightness={exposure * 0.12:.3f}")
    if contrast:
        eq.append(f"contrast={1 + contrast * 0.3:.3f}")
    if saturation:
        eq.append(f"saturation={1 + saturation * 0.5:.3f}")
    if eq:
        grade.filters.append("eq=" + ":".join(eq))
    if temperature:
        grade.filters.append(f"colortemperature=temperature={6500 - temperature * 2500:.0f}:mix=0.7")
    if tint:
        grade.filters.append(f"colorbalance=gm={-tint * 0.15:.3f}:gs={-tint * 0.1:.3f}")
    if grade.filters:
        grade.reasons.append("your own adjustments")
    return grade


def sharpen_if_soft(stats: Stats | None) -> Grade:
    """A soft picture (out of focus, compressed) gets a gentle sharpen; a sharp one is left alone."""
    grade = Grade()
    if stats is not None and stats.sharpness < 60:
        grade.filters.append("unsharp=5:5:0.45:3:3:0.0")
        grade.reasons.append(f"sharpness: a soft picture ({stats.sharpness:.0f}); gently sharpened")
    return grade


def combine(*grades: Grade) -> Grade:
    out = Grade()
    for g in grades:
        out.filters += g.filters
        out.reasons += g.reasons
    return out


def valid_cube(path: Path) -> bool:
    """A 3D .cube LUT: a LUT_3D_SIZE line (2-65) and that many cubed rows of three numbers."""
    try:
        text = path.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError):
        return False
    size, rows = 0, 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.upper().startswith("LUT_3D_SIZE"):
            try:
                size = int(line.split()[1])
            except (IndexError, ValueError):
                return False
            continue
        if line[0].isalpha():
            continue  # TITLE, DOMAIN_MIN …
        parts = line.split()
        if len(parts) != 3:
            return False
        try:
            [float(x) for x in parts]
        except ValueError:
            return False
        rows += 1
    return 2 <= size <= 65 and rows == size ** 3


#: Filters that change pixels by their neighbours (not by colour alone): they can't go into a LUT.
SPATIAL = ("unsharp", "vignette", "gblur", "boxblur")


def bake(chain: str, dest: Path, *, level: int = 6, cwd: Path | None = None) -> str:
    """0.7.50: the colour part of ``chain`` baked into one 3D LUT (a .cube file at ``dest``): one
    ``lut3d`` lookup per pixel instead of a chain of filters, each converting the whole frame (a
    grade cost 40 s on a 36 s 1080x1920 clip; the LUT a fraction of it). Spatial filters (sharpen,
    vignette) stay as they are. Returns the chain to use."""
    parts = [p for p in chain.split(",") if p]
    colour = [p for p in parts if not p.startswith(SPATIAL)]
    spatial = [p for p in parts if p.startswith(SPATIAL)]
    if not colour:
        return chain
    size = level * level
    raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"haldclutsrc={level}", "-vf",
                          ",".join(colour) + ",format=rgb24", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True, timeout=60, cwd=cwd).stdout
    side = level ** 3
    px = np.frombuffer(raw[: side * side * 3], np.uint8).reshape(-1, 3).astype(np.float32) / 255.0
    lines = [f"LUT_3D_SIZE {size}"]
    # the Hald image runs red fastest, then green, then blue: the same order as .cube rows
    lines += [f"{r:.5f} {g:.5f} {b:.5f}" for r, g, b in px[: size ** 3]]
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    # referenced by its bare name: the render copies it next to the encode (its working folder), so
    # no drive letter or backslash of a Windows path ever goes through FFmpeg's filter escaping
    return ",".join([f"lut3d=file={dest.name}:interp=tetrahedral", *spatial])
