"""0.9.0: how loud a finished file is (EBU R128, the way the platforms measure it)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path


def integrated(path: Path) -> float | None:
    """Loudness of the whole file in LUFS, or None without sound (or when FFmpeg can't say)."""
    try:
        said = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(path), "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, check=False).stderr
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = re.findall(r"\bI:\s+(-?\d+(?:\.\d+)?) LUFS", said)
    level = float(found[-1]) if found else None
    return level if level is not None and level > -60 else None


def is_silent(path: Path, start_s: float, end_s: float) -> bool:
    """Nothing at all is to be heard there (digital silence)."""
    try:
        said = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-ss", f"{max(0.0, start_s):.3f}", "-t", f"{max(0.1, end_s - start_s):.3f}", "-i", str(path), "-vn",
                               "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, check=False).stderr
    except (OSError, subprocess.TimeoutExpired):
        return False
    found = re.findall(r"max_volume:\s+(-?(?:inf|\d+(?:\.\d+)?)) dB", said)
    return bool(found) and (found[-1] == "-inf" or float(found[-1]) < -85)
