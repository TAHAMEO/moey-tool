"""What the editor hears (0.11.0): voice and music apart, the beat of a song, how two recordings of the same moment lie to each other."""

from __future__ import annotations

import math
import subprocess
from collections.abc import Callable, Iterator
from itertools import pairwise
from pathlib import Path

import numpy as np

RATE = 44100
_N, _HOP, _BINS, _FRAMES = 4096, 1024, 1024, 512


def read(path: Path, rate: int, *, channels: int = 1, start: float = 0.0, seconds: float | None = None) -> np.ndarray:
    """(samples, channels) as float; empty when there is no sound."""
    p = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{max(0.0, start):.4f}", *(["-t", f"{seconds:.4f}"] if seconds else []), "-i", str(path), "-map", "0:a:0?", "-ac", str(channels), "-ar", str(rate), "-f", "f32le", "-"],
                       capture_output=True, check=False)
    a = np.frombuffer(p.stdout[: len(p.stdout) // (4 * channels) * 4 * channels], "<f4")
    return a.reshape(-1, channels)


# ------------------------------------------------------------------ voice and music apart
def _pieces(path: Path, start: float, seconds: float, size: int, lap: int) -> Iterator[tuple[np.ndarray, bool]]:
    """The sound in overlapping pieces, so an hour of it needn't be in memory at once."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{max(0.0, start):.4f}", "-t", f"{seconds:.4f}", "-i", str(path), "-map", "0:a:0?", "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        kept = np.zeros((0, 2), np.float32)
        while True:
            want = (size - len(kept)) * 8
            raw = p.stdout.read(want)
            got = np.frombuffer(raw[: len(raw) // 8 * 8], "<f4").reshape(-1, 2)
            whole = np.concatenate([kept, got])
            last = len(raw) < want
            if len(whole):
                yield whole, last
            if last:
                return
            kept = whole[-lap:]
    finally:
        p.kill()
        p.stdout.close()
        p.wait()


def _apart(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(voice, everything else) of one piece."""
    from .smart import session

    n = len(x)
    pad = _N // 2
    frames = 1 + math.ceil(n / _HOP)
    splits = math.ceil(frames / _FRAMES)
    y = np.pad(x, ((pad, _N + splits * _FRAMES * _HOP - n), (0, 0)))
    window = np.hanning(_N + 1)[:-1].astype(np.float32)
    at = np.arange(splits * _FRAMES)[:, None] * _HOP + np.arange(_N)[None]
    out = []
    spec = np.stack([np.fft.rfft(y[:, c][at] * window, axis=1).astype(np.complex64) for c in range(2)])  # 2, frames, bins
    loud = np.abs(spec[..., :_BINS]).reshape(2, splits, _FRAMES, _BINS).astype(np.float32)
    parts = []
    for key in ("smart_voice", "smart_music"):
        s = session(key)
        parts.append(s.run(None, {s.get_inputs()[0].name: loud})[0].reshape(2, splits * _FRAMES, _BINS))
    v, m = parts[0] ** 2, parts[1] ** 2
    share = (v + 5e-11) / (v + m + 1e-10)
    # the model hears up to 11 kHz; above that a voice is mostly breath and "s": it goes with what is just below
    top = share[..., -160:].mean(2, keepdims=True)
    mask = np.concatenate([share, np.repeat(top, spec.shape[2] - _BINS, axis=2)], axis=2)
    norm = np.zeros(len(y), np.float32)
    for f in range(splits * _FRAMES):
        norm[f * _HOP:f * _HOP + _N] += window ** 2
    for k in (mask, 1 - mask):
        back = np.zeros((len(y), 2), np.float32)
        for c in range(2):
            waves = np.fft.irfft(spec[c] * k[c], n=_N, axis=1).astype(np.float32) * window
            for f in range(len(waves)):
                back[f * _HOP:f * _HOP + _N, c] += waves[f]
        out.append((back / np.maximum(norm, 1e-3)[:, None])[pad:pad + n])
    return out[0], out[1]


def separate(path: Path, start: float, seconds: float, voice: Path, music: Path, say: Callable[[float], None] | None = None) -> bool:
    """Write the voice and the rest into two files (FLAC or whatever their ending says). False when there is no sound."""
    size, lap = RATE * 30, RATE
    writers = [subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "-", str(p)], stdin=subprocess.PIPE, stderr=subprocess.DEVNULL) for p in (voice, music)]
    done, tails = 0, [None, None]
    try:
        for x, last in _pieces(path, start, seconds, size, lap):
            both = _apart(x)
            for i, part in enumerate(both):
                part = part.copy()
                if tails[i] is not None:  # the seam is faded over a second
                    n = min(lap, len(part))
                    k = np.linspace(0, 1, n, dtype=np.float32)[:, None]
                    part[:n] = tails[i][:n] * (1 - k) + part[:n] * k
                tails[i] = part[-lap:].copy()
                writers[i].stdin.write((part if last else part[:-lap]).astype("<f4").tobytes())
            done += len(x) if last else len(x) - lap
            if say:
                say(min(1.0, done / RATE / max(0.1, seconds)))
        for w in writers:
            w.stdin.close()
            if w.wait(timeout=600):
                raise RuntimeError("The separated sound couldn't be written.")
    except BaseException:
        for w in writers:
            w.kill()
            w.wait()
        raise
    return done > 0


# ------------------------------------------------------------------ the beat
def _onsets(x: np.ndarray, rate: int, hop: int) -> np.ndarray:
    """How strongly something begins (a drum, a chord, a syllable) at every step."""
    n = 1024
    if len(x) < 2 * n:
        return np.zeros(1, np.float32)
    frames = 1 + (len(x) - n) // hop
    window = np.hanning(n).astype(np.float32)
    bands = np.unique(np.geomspace(2, n // 2, 25).astype(int))
    out, last = np.zeros(frames, np.float32), None
    for a in range(0, frames, 4000):
        at = np.arange(a, min(frames, a + 4000))[:, None] * hop + np.arange(n)[None]
        s = np.abs(np.fft.rfft(x[at] * window, axis=1)).astype(np.float32)
        e = np.log1p(20 * np.add.reduceat(s, bands[:-1], axis=1))
        before = np.concatenate([e[:1] if last is None else last[None], e[:-1]])
        out[a:a + len(e)] = np.maximum(0, e - before).mean(1)
        last = e[-1]
    return out


def beats(path: Path, start: float = 0.0, seconds: float | None = None) -> dict[str, object]:
    """{"bpm", "beats": [seconds], "strong": [every beat that begins a bar], "sure": 0-1}: where a foot would tap."""
    rate, hop = 22050, 256
    x = read(path, rate, start=start, seconds=min(seconds or 1800, 1800))[:, 0]
    o = _onsets(x, rate, hop)
    per = rate / hop
    if len(o) < 4 * per or float(o.max()) <= 1e-6:
        return {"bpm": 0, "beats": [], "strong": [], "sure": 0.0}
    around = np.convolve(o, np.ones(int(per)) / int(per), "same")
    o = np.maximum(0, o - around)
    o /= float(o.std()) + 1e-6
    # tempo: how well the pattern fits itself moved by one beat, a little in favour of 120 a minute
    n = 2 ** math.ceil(math.log2(2 * len(o)))
    f = np.fft.rfft(o, n)
    self_ = np.fft.irfft(f * np.conj(f), n)[: int(2.2 * per)]
    self_ = self_ / max(1e-6, float(self_[0]))
    lags = np.arange(int(per * 60 / 190), int(per * 60 / 62))
    def fit(lag: np.ndarray) -> np.ndarray:
        return np.interp(lag, np.arange(len(self_)), self_)
    score = (fit(lags) + 0.5 * fit(lags * 2.0) + 0.25 * fit(np.minimum(lags * 3.0, len(self_) - 1))) * np.exp(-0.5 * (np.log2(lags / (per * 0.5)) / 0.8) ** 2)
    best = int(score.argmax())
    lag = float(lags[best])
    if 0 < best < len(lags) - 1:
        a, b, c = score[best - 1], score[best], score[best + 1]
        lag += float(0.5 * (a - c) / (a - 2 * b + c + 1e-9))
    # the row of beats that hits the most while it stays even (dynamic programming)
    soft = np.convolve(o, np.exp(-0.5 * (np.arange(-3, 4) / 1.5) ** 2), "same")
    total, back = soft.copy(), np.full(len(o), -1)
    reach = np.arange(-round(2 * lag), -round(lag / 2))
    cost = -100 * np.log(-reach / lag) ** 2
    for i in range(len(o)):
        prev = i + reach
        ok = prev >= 0
        if ok.any():
            v = total[prev[ok]] + cost[ok]
            j = int(v.argmax())
            if v[j] > 0:
                total[i] += v[j]
                back[i] = prev[ok][j]
    i = int(max(0, len(o) - int(1.2 * lag)) + total[-int(1.2 * lag):].argmax())
    row = []
    while i >= 0:
        row.append(i)
        i = back[i]
    row = np.array(row[::-1])
    # the picture of the sound is half a window late
    times = (row * hop + 512) / rate
    force = soft[row]
    bar = max(range(4), key=lambda k: float(force[k::4].mean()) if len(force[k::4]) else 0.0)
    level = float(self_[round(lag)])
    keep = [round(float(t) + start, 3) for t in times]
    bpm = 60 * (len(times) - 1) / float(times[-1] - times[0]) if len(times) > 3 else 60 * per / lag
    return {"bpm": round(bpm, 1), "beats": keep, "strong": keep[bar::4], "sure": round(max(0.0, min(1.0, level * 1.6)), 2)}


# ------------------------------------------------------------------ a song as long as the video
def _looks(x: np.ndarray, rate: int, at: np.ndarray) -> np.ndarray:
    """What is heard from each beat to the next: which notes, how bright, how loud. One row per beat."""
    n, rows = 4096, []
    f = np.fft.rfftfreq(n, 1 / rate)
    notes = np.round(12 * np.log2(np.maximum(f, 1) / 440)).astype(int) % 12
    heard = (f > 65) & (f < 2100)
    edges = np.unique(np.searchsorted(f, np.geomspace(60, rate * 0.45, 13)))
    window = np.hanning(n).astype(np.float32)
    for a, b in pairwise(at):
        got = np.zeros(len(f), np.float32)
        for c in np.linspace(a, max(a + 1, b - n // 2), 3).astype(int):
            part = x[c:c + n]
            got += np.abs(np.fft.rfft(np.pad(part, (0, n - len(part))) * window))
        pitch = np.bincount(notes[heard], got[heard] ** 2, 12)
        rows.append(np.concatenate([1.5 * np.sqrt(pitch / (pitch.sum() + 1e-9)), 0.25 * np.log1p(np.add.reduceat(got, edges[:-1]))]))
    return np.array(rows, np.float32)


def fit(path: Path, seconds: float, out: Path) -> dict[str, object]:
    """Write the song so that it lasts ``seconds``: it jumps from one beat to another place that sounds alike, and keeps its real end.
    {"seconds", "jumps": [(from, to)], "alike": 0-1}. Where no beat is found it only ends earlier, softly."""
    rate = 22050
    x = read(path, rate, seconds=1200)[:, 0]
    long = len(x) / rate
    if long < 0.5:
        raise ValueError("no sound")
    pieces, alike = [(0.0, min(long, seconds))], 0.0
    found = beats(path, 0, 1200)
    row = np.array(found["beats"])
    more = seconds - long
    if abs(more) > 0.4 and len(row) >= 16 and float(found["sure"]) >= 0.15:
        at = np.clip((row * rate).astype(int), 0, len(x) - 1)
        look = _looks(x, rate, at)
        look = (look - look.mean(0)) / (look.std(0).mean() + 1e-6)
        m, near = len(look), {-2: 0.5, -1: 1.0, 0: 1.0, 1: 1.0, 2: 0.7, 3: 0.5}
        # far[i, j]: how different it sounds to go on at beat j where beat i would have come
        gap = np.sqrt(np.maximum(0, (look ** 2).sum(1)[:, None] + (look ** 2).sum(1)[None] - 2 * look @ look.T))
        far, weight = np.zeros((m, m), np.float32), np.zeros((m, m), np.float32)
        for k, w in near.items():
            a, b = max(0, -k), min(m, m - k)
            far[a:b, a:b] += w * gap[a + k:b + k, a + k:b + k]
            weight[a:b, a:b] += w
        far /= np.maximum(weight, 1e-6)
        usual = float(np.median(far)) + 1e-6
        i, j = np.meshgrid(np.arange(m), np.arange(m), indexing="ij")
        adds = row[i] - row[j]  # leaving at i for j makes the song this much longer (or shorter)
        uneven = ((i - j) % 4 != 0) * 0.5 * usual  # a bar stays a bar
        hard = far + uneven
        first, final = min(4.0, seconds * 0.3), min(4.0, seconds * 0.3)
        hard = np.where((row[i] < first) | (long - row[j] < final) | (np.abs(adds) < 1.5), np.inf, hard)

        def late(off: np.ndarray) -> np.ndarray:
            return usual * np.where(off < 0, 0.9, 0.35) * np.maximum(0, np.abs(off) - 0.25)  # silence at the end is worse than a soft end
        best: tuple[float, list[tuple[int, int]]] | None = None
        # one jump, made as often as it takes
        for times in range(1, 2 if more < 0 else min(40, 2 + int(more / 4))):
            cost = np.where(adds * more <= 0, np.inf, hard + late(times * adds - more) + usual * 0.02 * (times - 1))
            k = int(cost.argmin())
            if np.isfinite(cost.flat[k]) and (best is None or cost.flat[k] < best[0]):
                u, v = np.unravel_index(k, cost.shape)
                best = (float(cost.flat[k]), [(int(u), int(v))] * times)
        # or two different ones after each other: often each of them is heard less than a single long one
        some = np.argsort(hard, axis=None)[:1500]
        some = some[np.isfinite(hard.flat[some])]
        if len(some):
            u, v = np.unravel_index(some, hard.shape)
            c, d = hard[u, v], adds[u, v]
            cost = np.maximum(c[:, None], c[None]) + 0.25 * np.minimum(c[:, None], c[None]) + late(d[:, None] + d[None] - more)
            cost = np.where(v[:, None] + 4 > u[None], np.inf, cost)  # the second leaves a bar or more after the first has landed
            k = int(cost.argmin())
            if np.isfinite(cost.flat[k]) and (best is None or cost.flat[k] < best[0]):
                a, b = np.unravel_index(k, cost.shape)
                best = (float(cost.flat[k]), [(int(u[a]), int(v[a])), (int(u[b]), int(v[b]))])
        if best is not None and abs(sum(float(adds[q]) for q in best[1]) - more) < max(2.0, 0.05 * seconds):
            pieces, begin = [], 0.0
            for q in best[1]:
                pieces.append((begin, float(row[q[0]])))
                begin = float(row[q[1]])
            pieces.append((begin, long))
            alike = max(0.0, min(1.0, 1 - max(float(far[q]) for q in best[1]) / usual))
    y = read(path, RATE, channels=2, seconds=long)
    lap = int(0.03 * RATE)
    done = y[: int(pieces[0][1] * RATE)].copy()
    for a, b in pieces[1:]:
        begin = int(a * RATE)
        # a few milliseconds to and fro, so that the waves of both sides lie on each other
        tail = done[-lap:].mean(1)
        room = min(int(0.008 * RATE), begin - lap)
        tries = [float(np.dot(tail, y[begin - lap + d: begin + d].mean(1)[: len(tail)])) if begin + d <= len(y) else -1e9 for d in range(-room, room + 1, 4)] if room > 0 else [0.0]
        begin += (int(np.argmax(tries)) * 4 - room) if room > 0 else 0
        k = np.sin(np.linspace(0, np.pi / 2, lap, dtype=np.float32))[:, None] ** 2
        done[-lap:] = done[-lap:] * (1 - k) + y[begin - lap: begin] * k
        done = np.concatenate([done, y[begin: int(b * RATE)]])
    if len(done) > seconds * RATE:
        done = done[: int(seconds * RATE)]
        n = min(len(done), int(min(1.5, seconds / 4) * RATE)) if len(pieces) == 1 or len(done) / RATE < sum(b - a for a, b in pieces) - 0.3 else min(len(done), RATE // 4)
        done[-n:] *= np.linspace(1, 0, n, dtype=np.float32)[:, None]
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", "2", "-i", "-", "-b:a", "256k", str(out)], input=done.astype("<f4").tobytes(), check=True)
    return {"seconds": round(len(done) / RATE, 3), "jumps": [(round(a[1], 3), round(b[0], 3)) for a, b in pairwise(pieces)], "alike": round(alike, 2)}


# ------------------------------------------------------------------ two recordings of the same moment
def lag(one: Path, two: Path, *, most: float = 3600.0) -> tuple[float, float]:
    """(seconds, how sure 0-1): what happens at t in ``one`` happens at t - seconds in ``two``. By the sound, as with a clap."""
    rate, hop = 11025, 110
    a, b = (_onsets(read(p, rate, seconds=most)[:, 0], rate, hop) for p in (one, two))
    per = rate / hop
    if min(len(a), len(b)) < per:
        return 0.0, 0.0
    a, b = ((v - v.mean()) / (v.std() + 1e-6) for v in (a, b))
    n = 2 ** math.ceil(math.log2(len(a) + len(b)))
    c = np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n)
    c = np.concatenate([c[-(len(b) - 1):], c[: len(a)]])
    shift = np.arange(-(len(b) - 1), len(a))
    together = np.minimum(len(a), shift + len(b)) - np.maximum(0, shift)
    c = np.where(together > 3 * per, c / np.sqrt(np.maximum(together, 1)), 0)
    i = int(c.argmax())
    peak, spread = float(c[i]), float(c.std()) + 1e-6
    rest = np.concatenate([c[: max(0, i - int(per))], c[i + int(per):]])
    second = float(rest.max()) if len(rest) else 0.0
    rough = shift[i] / per
    # to a few samples: the waves themselves around that place
    long = 20.0
    begin = max(0.0, rough)
    span = min(len(a) / per - begin, len(b) / per - (begin - rough), 120.0)
    begin += max(0.0, (span - long) / 2)
    x = read(one, rate, start=begin, seconds=min(long, span))[:, 0]
    y = read(two, rate, start=begin - rough, seconds=min(long, span))[:, 0]
    m = min(len(x), len(y))
    fine = 0.0
    if m > rate:
        n = 2 ** math.ceil(math.log2(2 * m))
        w = np.fft.irfft(np.fft.rfft(x[:m], n) * np.conj(np.fft.rfft(y[:m], n)), n)
        room = int(0.04 * rate)
        near = np.concatenate([w[-room:], w[: room + 1]])
        fine = (int(np.abs(near).argmax()) - room) / rate
    return round(float(rough + fine), 4), round(max(0.0, min(1.0, (peak / spread - 6) / 14)) * max(0.0, min(1.0, 2.2 * (1 - second / max(1e-6, peak)))), 2)
