"""What the timeline shows of a source video (0.9.0): small pictures along the time, and how loud it is."""

from __future__ import annotations

import subprocess
import time
import uuid
from pathlib import Path

import numpy as np

from ..storage import get_storage

STRIP_H = 96


def _file(source_id: uuid.UUID, *names: str) -> Path | None:
    for name in names:
        path = get_storage().local_path(f"sources/{source_id}/{name}")
        if path.exists():
            return path
    return None


def strip(source_id: uuid.UUID, start: float, end: float, count: int) -> Path | None:
    """One wide JPG with ``count`` pictures, evenly spread from ``start`` to ``end``; made once, then kept."""
    from ..media import ffmpeg_tools

    src = _file(source_id, "proxy.mp4", "mezzanine.mp4")
    if src is None:
        return None
    out = get_storage().path_for_write(f"sources/{source_id}/strips/{start:.1f}-{end:.1f}-{count}.jpg")
    if out.exists():
        return out
    info = ffmpeg_tools.probe(src)
    if not info.width or not info.duration_s:
        return None
    end = min(end, info.duration_s)
    long = max(0.5, end - start)
    wide = max(2, round(STRIP_H * info.width / info.height / 2) * 2)
    keys = ["-skip_frame", "nokey"] if long / count > 6 else []  # far apart: only whole pictures are read, which is quick for hours
    part = out.with_name(f"{out.stem}.part-{uuid.uuid4().hex[:6]}.jpg")
    cmd = ["ffmpeg", "-y", "-v", "error", *keys, "-ss", f"{start:.2f}", "-t", f"{long:.2f}", "-i", str(src), "-an", "-sn", "-vf",
           f"fps={count / long:.6f}:round=up:start_time=0,scale={wide}:{STRIP_H},tile={count}x1:color=black", "-frames:v", "1", "-q:v", "5", str(part)]
    try:
        subprocess.run(cmd, check=True, timeout=180, capture_output=True, stdin=subprocess.DEVNULL)
        part.replace(out)
    except (subprocess.SubprocessError, OSError):
        _away(part)
        return out if out.exists() else None  # another request made it first, and Windows doesn't replace a file that is being read
    _tidy(out)
    return out


def _away(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass  # Windows: somebody still reads it; it goes the next time


def _tidy(new: Path, keep: int = 40) -> None:
    """The newest strips stay. Other requests make and rename files here at the same moment: one that is gone is no error."""
    seen = []
    for p in new.parent.glob("*.jpg"):
        try:
            seen.append((p.stat().st_mtime, p))
        except OSError:
            continue
    now = time.time()
    for made, p in sorted(seen, key=lambda x: x[0])[:-keep]:
        if p != new and now - made > 60 and (".part-" not in p.name or now - made > 600):  # one just made may be on its way to a page
            _away(p)


def peaks(source_id: uuid.UUID, start: float, end: float, count: int) -> list[int]:
    """How loud each of ``count`` slices is, 0-100."""
    import wave

    src = _file(source_id, "asr.wav")
    if src is None:
        return []
    with wave.open(str(src), "rb") as f:
        rate, width, channels, frames = f.getframerate(), f.getsampwidth(), f.getnchannels(), f.getnframes()
        if width != 2:
            return []
        a, b = min(frames, max(0, int(start * rate))), min(frames, int(end * rate))
        if b - a < count:
            return []
        out = np.zeros(count, np.float32)
        edges = np.linspace(a, b, count + 1).astype(np.int64)
        block = max(1, count // 200)
        for k in range(0, count, block):  # a piece at a time: an hour of sound isn't read at once
            i, j = edges[k], edges[min(count, k + block)]
            f.setpos(int(i))
            data = np.abs(np.frombuffer(f.readframes(int(j - i)), "<i2").astype(np.float32))[::channels]
            for m in range(k, min(count, k + block)):
                piece = data[edges[m] - i:edges[m + 1] - i]
                out[m] = np.sqrt(np.mean(piece ** 2)) if len(piece) else 0.0
    top = float(np.percentile(out, 98)) or 1.0
    return [int(v) for v in np.clip((out / top) ** 0.7 * 100, 0, 100)]
