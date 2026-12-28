"""The finished video (0.10.0): every frame from ``compose``, the sound mixed by FFmpeg, both put together.

Frames are made in short parts on several cores at once and written in order. Nothing is ever held back: no watermark, no limit,
no "pay to export"."""

from __future__ import annotations

import itertools
import logging
import math
import os
import subprocess
import tempfile
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from threading import Event, local
from typing import Any

import cv2
import numpy as np

from . import document
from .compose import Composer, Missing, Sources

log = logging.getLogger(__name__)
#: Quality: (label, share of the project's size, CRF)
QUALITIES = {"draft": ("Quick look", 0.5, 27), "good": ("Good", 1.0, 20), "best": ("Best", 1.0, 16)}
#: What an export can be (0.11.0): (label, ending, MIME, has a picture)
FORMATS = {"mp4": ("Video (MP4), plays everywhere", "mp4", "video/mp4", True), "hevc": ("Video, half the size (H.265)", "mp4", "video/mp4", True), "mov": ("For another editing program (ProRes MOV)", "mov", "video/quicktime", True),
           "gif": ("Moving picture (GIF), without sound", "gif", "image/gif", True), "mp3": ("Only the sound (MP3)", "mp3", "audio/mpeg", False), "wav": ("Only the sound, best quality (WAV)", "wav", "audio/wav", False)}
SHORT_SIDES = {0: "As the project", 480: "480p", 720: "720p", 1080: "1080p (Full HD)", 1440: "1440p (2K)", 2160: "2160p (4K)"}
GIF_SECONDS, GIF_SIDE = 60.0, 720
RATE = 48000


class Stopped(RuntimeError):
    pass


def _workers(w: int, h: int) -> int:
    """Cores left for the rest of the computer, and memory for what every part holds."""
    from ..providers.local_ai import total_memory_gb

    cores = os.cpu_count() or 2
    memory = total_memory_gb() or 8
    return max(1, min(4, cores - 1, int((memory - 3) / (1.0 if w * h < 2.5e6 else 2.0))))


def frames(doc: dict[str, Any], make_sources: Callable[[], Sources], size: tuple[int, int], *, lut=None, stop: Callable[[], bool] | None = None, start: float = 0.0, end: float | None = None):
    """All pictures in order, made in parts of a second side by side."""
    fps = doc["fps"]
    first, last = round(start * fps), max(1, round((document.duration(doc) if end is None else end) * fps))
    n, part = _workers(*size), fps
    mine, halt, opened = local(), Event(), []

    def work(a: int, b: int) -> list[np.ndarray]:
        if not hasattr(mine, "made"):
            sources = make_sources()
            opened.append(sources)
            mine.made = Composer(doc, sources, size, lut=lut)
        out = []
        for i in range(a, b):
            if halt.is_set():
                break
            out.append(mine.made.frame((i + 0.5) / fps - 0.5 / fps))
        return out

    before = cv2.getNumThreads()
    cv2.setNumThreads(max(1, min(2, (os.cpu_count() or 2) // n)))  # measured: a few parts with two threads each beat everything else
    pool = ThreadPoolExecutor(n, thread_name_prefix="frames")
    waiting: list[Future] = []
    try:
        at = first
        while at < last or waiting:
            while at < last and len(waiting) < n + 1:
                waiting.append(pool.submit(work, at, min(last, at + part)))
                at += part
            if stop and stop():
                raise Stopped()
            yield from waiting.pop(0).result()
    finally:
        halt.set()
        pool.shutdown(wait=True, cancel_futures=True)
        for s in opened:
            s.close()
        cv2.setNumThreads(before)


# ------------------------------------------------------------------ sound
def _tempo(speed: float) -> str:
    out = []
    while speed > 2:
        out.append("atempo=2.0")
        speed /= 2
    while speed < 0.5:
        out.append("atempo=0.5")
        speed /= 0.5
    return ",".join([*out, f"atempo={speed:.5f}"])


_VOICES = {"deep": ("pitch", -4), "chipmunk": ("pitch", 7), "monster": ("pitch", -8), "robot": ("af", "afftfilt=real='hypot(re,im)*sin(0)':imag='hypot(re,im)*cos(0)':win_size=512:overlap=0.75,volume=1.6"),
           "phone": ("af", "highpass=f=400,lowpass=f=3000,acompressor=ratio=6:threshold=0.1,volume=1.5"), "radio": ("af", "highpass=f=500,lowpass=f=2600,acrusher=bits=10:mix=0.35,volume=1.6"),
           "megaphone": ("af", "highpass=f=600,lowpass=f=3800,acrusher=bits=8:mix=0.4,aecho=0.8:0.6:25:0.3,volume=1.5"), "cave": ("af", "aecho=0.8:0.75:90|180|320:0.45|0.3|0.2"),
           "underwater": ("af", "lowpass=f=600,vibrato=f=4:d=0.35,volume=1.5")}


def _pitch(semitones: float) -> str:
    k = 2 ** (semitones / 12)
    return f"asetrate={RATE * k:.1f},aresample={RATE},{_tempo(1 / k)}"


def sound_chain(it: dict[str, Any]) -> list[str]:
    """What happens to one item's sound, in the order a sound engineer would do it."""
    s, out = it.get("sound") or {}, []
    if s.get("denoise"):
        out.append(f"afftdn=nr={4 + s['denoise'] * 0.26:.1f}:nf={-55 + s['denoise'] * 0.2:.1f}:tn=1")
    if s.get("enhance"):  # a voice as from a studio: no rumble, less mud, more presence, even loudness
        out.append("highpass=f=80,equalizer=f=250:t=q:w=1.1:g=-2.5,equalizer=f=3200:t=q:w=1.2:g=3,equalizer=f=9000:t=q:w=1:g=2,acompressor=threshold=0.09:ratio=3:attack=8:release=140:makeup=2")
    for name, f, w in (("bass", 110, 0.9), ("mid", 1000, 0.8), ("treble", 7500, 0.8)):
        if s.get(name):
            out.append(f"equalizer=f={f}:t=q:w={w}:g={s[name] * 0.15:.2f}")
    if s.get("compress"):
        out.append(f"acompressor=threshold={0.25 - 0.0019 * s['compress']:.4f}:ratio={1.5 + s['compress'] * 0.06:.2f}:attack=10:release=180:makeup={1 + s['compress'] * 0.014:.2f}")
    if s.get("pitch"):
        out.append(_pitch(s["pitch"]))
    if v := _VOICES.get(s.get("voice", "")):
        out.append(_pitch(v[1]) if v[0] == "pitch" else v[1])
    if s.get("echo"):
        out.append(f"aecho=0.85:0.8:{220}|{440}:{0.15 + s['echo'] * 0.004:.2f}|{0.05 + s['echo'] * 0.0025:.2f}")
    if s.get("reverb"):
        k = s["reverb"] / 100
        out.append(f"aecho=0.9:0.85:23|37|53|71|97:{0.32 * k:.2f}|{0.28 * k:.2f}|{0.24 * k:.2f}|{0.2 * k:.2f}|{0.16 * k:.2f}")
    if s.get("pan"):
        p = s["pan"] / 100
        out.append(f"pan=stereo|c0={min(1, 1 - p):.3f}*c0|c1={min(1, 1 + p):.3f}*c1")
    return out


def _volume(it: dict[str, Any], track_volume: float) -> list[str]:
    frames_, out = (it.get("keyframes") or {}).get("volume"), []
    if frames_:
        # steps of a twentieth of a second follow every curve closely enough for the ear
        points = sorted({0.0, it["duration"], *(f["t"] for f in frames_), *(round(x * 0.05, 3) for x in range(min(4000, int(it["duration"] / 0.05) + 1)) if frames_[0]["t"] <= x * 0.05 <= frames_[-1]["t"])})
        if len(points) > 90:
            points = points[::math.ceil(len(points) / 90)] + [points[-1]]
        expr = f"{document.value(it, 'volume', points[-1]):.4f}"
        for a, b in reversed(list(itertools.pairwise(points))):
            if b > a:
                va, vb = document.value(it, "volume", a), document.value(it, "volume", b)
                expr = f"if(lt(t\\,{b:.3f})\\,{va:.4f}+({vb - va:.4f})*(t-{a:.3f})/{b - a:.4f}\\,{expr})"
        out.append(f"volume='{expr}':eval=frame")
        if track_volume != 1:
            out.append(f"volume={track_volume:.4f}")
    elif (v := it.get("volume", 1.0) * track_volume) != 1:
        out.append(f"volume={v:.4f}")
    if it.get("fade_in"):
        out.append(f"afade=t=in:d={min(it['fade_in'], it['duration']):.3f}")
    if it.get("fade_out"):
        d = min(it["fade_out"], it["duration"])
        out.append(f"afade=t=out:st={it['duration'] - d:.3f}:d={d:.3f}")
    return out


def _speed_parts(it: dict[str, Any]) -> list[tuple[float, float, float]]:
    """(from, to in the source, seconds it lasts): a speed curve is cut into short steady parts."""
    length = it["duration"]
    curve = it.get("speed_curve")
    n = 1 if not curve else max(6, min(48, math.ceil(length / 0.25)))
    out = []
    for i in range(n):
        a, b = length * i / n, length * (i + 1) / n
        out.append((it["in"] + document.played(it, a), it["in"] + document.played(it, b), b - a))
    return out


def heard(doc: dict[str, Any], sources: Sources) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    from ..media import ffmpeg_tools

    known: dict[str, bool] = {}
    out = []
    for track in doc["tracks"]:
        if track.get("muted") or (track.get("hidden") and track["type"] == "visual"):
            continue
        for it in track["items"]:
            if it["type"] not in ("video", "audio") or it.get("muted") or it.get("hidden") or it.get("freeze") or (it.get("volume", 1) <= 0 and "volume" not in (it.get("keyframes") or {})):
                continue
            if it["asset"] not in known:
                known[it["asset"]] = bool(ffmpeg_tools.probe(sources.path(it["asset"])).has_audio)
            if known[it["asset"]]:
                out.append((track, it))
    return out


def mix(doc: dict[str, Any], sources: Sources, dest: Path, *, run: Callable[[list[str]], None], start: float = 0.0, end: float | None = None) -> bool:
    """All sound of the project in one WAV file. False when there is none."""
    items = heard(doc, sources)
    total = document.duration(doc)
    if not items:
        return False
    parts: list[Path] = []
    voices, ducked = [], []
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="sound-") as tmp:
        for n, (_track, it) in enumerate(items):  # one at a time: a project with 300 pieces would need 300 open files
            out = Path(tmp) / f"{n}.wav"
            spans = _speed_parts(it)
            inputs, graph = [], []
            whole = it.get("reverse")
            for k, (a, b, lasts) in enumerate(spans):
                inputs += ["-ss", f"{a:.4f}", "-t", f"{max(0.02, b - a):.4f}", "-i", str(sources.path(it["asset"]))]
                speed = (b - a) / max(1e-6, lasts)
                chain = [f"aresample={RATE}:async=1", "aformat=channel_layouts=stereo:sample_fmts=fltp"]
                if abs(speed - 1) > 0.002:
                    keep = (it.get("sound") or {}).get("keep_pitch", True) or not (0.5 <= speed <= 2)
                    chain.append(_tempo(speed) if keep else f"asetrate={RATE * speed:.1f},aresample={RATE}")
                chain += [f"apad=whole_dur={lasts:.4f}", f"atrim=0:{lasts:.4f}", "asetpts=PTS-STARTPTS"]
                graph.append(f"[{k}:a]{','.join(chain)}[p{k}]")
            tail = [f"concat=n={len(spans)}:v=0:a=1"] if len(spans) > 1 else []
            after = [*(["areverse"] if whole else []), *sound_chain(it), f"apad=whole_dur={it['duration']:.4f}", f"atrim=0:{it['duration']:.4f}", *_volume(it, 1.0)]
            graph.append("".join(f"[p{k}]" for k in range(len(spans))) + ",".join([*tail, *after]) + "[out]")
            run([*inputs, "-filter_complex", ";".join(graph), "-map", "[out]", "-ar", str(RATE), "-ac", "2", "-c:a", "pcm_s16le", str(out)])
            parts.append(out)
            (ducked if (it.get("sound") or {}).get("duck") else voices).append(n)

        def group(which: list[int], name: str) -> str:
            made = [f"[{i}:a]adelay={round(items[n][1]['start'] * 1000)}:all=1[{name}{i}]" for i, n in enumerate(order) if n in which]
            labels = [f"[{name}{i}]" for i, n in enumerate(order) if n in which]
            return ";".join(made) + f";{''.join(labels)}amix=inputs={len(labels)}:normalize=0:duration=longest,apad=whole_dur={total:.4f},atrim=0:{total:.4f}[{name}]"

        order = [*voices, *ducked]
        graph = []
        if voices:
            graph.append(group(voices, "v"))
        if ducked:
            graph.append(group(ducked, "m"))
        if voices and ducked:  # music steps back while somebody talks
            graph.append("[v]asplit[v1][v2];[m][v2]sidechaincompress=threshold=0.03:ratio=9:attack=25:release=420[mm];[v1][mm]amix=inputs=2:normalize=0[all]")
        else:
            graph.append(f"[{'v' if voices else 'm'}]anull[all]")
        master, tail = doc["master"], []
        if master["volume"] != 1:
            tail.append(f"volume={master['volume']:.3f}")
        if master["even"]:
            tail.append("loudnorm=I=-14:TP=-1.5:LRA=11")  # what YouTube, TikTok and Instagram play at
        tail += [f"aresample={RATE}", "alimiter=limit=0.97"]
        if start or end is not None:
            tail.append(f"atrim={start:.3f}:{(total if end is None else end):.3f},asetpts=PTS-STARTPTS")
        graph.append(f"[all]{','.join(tail)}[out]")
        inputs = [x for n in order for x in ("-i", str(parts[n]))]
        run([*inputs, "-filter_complex", ";".join(graph), "-map", "[out]", "-ar", str(RATE), "-c:a", "pcm_s16le", str(dest)])
    return True


# ------------------------------------------------------------------ all together
def video(doc: dict[str, Any], make_sources: Callable[[], Sources], dest: Path, *, quality: str = "good", lut=None, progress: Callable[[float, str], None] | None = None,
          stop: Callable[[], bool] | None = None, start: float = 0.0, end: float | None = None, encoder: list[str] | None = None, kind: str = "mp4", short: int = 0, fps: int = 0) -> dict[str, Any]:
    """Write the project as a file of one of the FORMATS. ``start``/``end``: only this part of it; ``short``: how many pixels the short side has; ``fps``: another number of pictures a second."""
    total = document.duration(doc)
    if total <= 0:
        raise ValueError("There is nothing on the timeline yet.")
    end = min(total, end) if end else None
    share, crf = QUALITIES.get(quality, QUALITIES["good"])[1:]
    if short:
        share = short / min(doc["w"], doc["h"])
    if kind == "gif":
        if (end or total) - start > GIF_SECONDS:
            raise ValueError("A GIF can be a minute long at most. Choose a shorter part, or a video.")
        share, fps = min(share, GIF_SIDE / max(doc["w"], doc["h"])), min(fps or 15, 25)
    share = min(share, 4320 / max(doc["w"], doc["h"]) if max(doc["w"], doc["h"]) < 4320 else 1.0)
    size = (max(2, round(doc["w"] * share / 2) * 2), max(2, round(doc["h"] * share / 2) * 2))
    if fps and fps != doc["fps"]:
        doc = {**doc, "fps": fps}
    say = progress or (lambda _p, _label: None)
    dest.parent.mkdir(parents=True, exist_ok=True)

    def run(args: list[str]) -> None:
        if stop and stop():
            raise Stopped()
        done = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args], capture_output=True, text=True, timeout=3600, check=False)
        if done.returncode:
            raise RuntimeError(f"The sound couldn't be mixed: {done.stderr.strip()[-400:]}")

    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="export-") as tmp:
        say(0.01, "Mixing the sound")
        wav = Path(tmp) / "sound.wav"
        with make_sources() as sources:
            sound = kind != "gif" and mix(doc, sources, wav, run=run, start=start, end=end)
        if not FORMATS[kind][3]:
            if not sound:
                raise ValueError("This project has no sound.")
            run(["-i", str(wav), *(["-c:a", "libmp3lame", "-b:a", "256k"] if kind == "mp3" else ["-c:a", "pcm_s16le"]), str(Path(tmp) / f"out.{kind}")])
            (Path(tmp) / f"out.{kind}").replace(dest)
            say(1.0, "Done")
            return {"width": None, "height": None, "duration": round((end or total) - start, 3), "frames": 0, "sound": True}
        count = max(1, round(((end or total) - start) * doc["fps"]))
        out = Path(tmp) / f"out.{FORMATS[kind][1]}"
        colours = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
        light = ["-c:v", "libx264", "-preset", "veryfast" if quality == "draft" else "fast", "-crf", str(crf)]
        way = {"mp4": ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", *colours, *(encoder or light), "-g", str(doc["fps"] * 2), "-movflags", "+faststart"],
               "hevc": ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", *colours, "-c:v", "libx265", "-preset", "fast", "-crf", str(crf + 4), "-tag:v", "hvc1", "-x265-params", "log-level=error", "-g", str(doc["fps"] * 2), "-movflags", "+faststart"],
               "mov": ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv422p10le", *colours, "-c:v", "prores_ks", "-profile:v", "2", "-vendor", "apl0"],
               "gif": ["-filter_complex", "[0:v]split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle", "-loop", "0"]}[kind]
        command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", str(doc["fps"]), "-i", "-",
                   *(["-i", str(wav)] if sound else []), *([] if kind == "gif" else ["-map", "0:v"]), *(["-map", "1:a", *(["-c:a", "pcm_s16le"] if kind == "mov" else ["-c:a", "aac", "-b:a", "192k"])] if sound else []),
                   *way, str(out)]
        errors = Path(tmp) / "errors.txt"
        with errors.open("wb") as err:
            p = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=err)
            try:
                n = 0
                for im in frames(doc, make_sources, size, lut=lut, stop=stop, start=start, end=end):
                    p.stdin.write(im.tobytes())
                    n += 1
                    if n % 10 == 0:
                        say(0.05 + 0.93 * n / count, f"Making the video: {n * 100 // count} %")
                p.stdin.close()
                p.wait(timeout=600)
            except BrokenPipeError:
                p.wait(timeout=30)
            except BaseException:
                p.kill()
                p.wait()
                raise
        if p.returncode:
            raise RuntimeError(f"The video couldn't be written: {errors.read_text(errors='ignore').strip()[-400:]}")
        out.replace(dest)
    say(1.0, "Done")
    return {"width": size[0], "height": size[1], "duration": round((end or total) - start, 3), "frames": n, "sound": sound}


__all__ = ["FORMATS", "QUALITIES", "SHORT_SIDES", "Missing", "Stopped", "frames", "mix", "sound_chain", "video"]
