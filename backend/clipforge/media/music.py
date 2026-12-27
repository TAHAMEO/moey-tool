"""Music made inside the tool (0.9.0): a quiet bed under the voice, written and played by this file.

No track of anybody else is in it, so no platform can claim it. Each piece is made for one clip: as long as the clip, growing
where the clip grows, and its last chord falls where the clip ends. The same mood and seed always give the same piece.
Everything is numpy: about a second for a minute of music, on any computer.
"""

from __future__ import annotations

import functools
import hashlib
import re
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 48000

#: name -> (label, what it is for)
MOODS: dict[str, tuple[str, str]] = {
    "calm": ("Calm", "explaining, health, slow talk"),
    "inspiring": ("Inspiring", "success, stories with a good end, motivation"),
    "happy": ("Happy", "family, food, travel, jokes"),
    "lofi": ("Lo-fi", "study, tech, how-to, podcasts"),
    "tense": ("Tense", "crime, secrets, warnings"),
    "epic": ("Epic", "big moments, history, sport finals"),
    "sad": ("Sad", "loss, regret, serious stories"),
    "energetic": ("Energetic", "sport, gaming, fast lists"),
}


@dataclass(frozen=True)
class _Score:
    bpm: float
    minor: bool
    #: chords as steps of the scale with the notes on top, one per bar
    ways: tuple[tuple[tuple[int, ...], ...], ...]
    keys: str                    # which instrument plays the chords
    figure: tuple[tuple[int, ...], ...]  # eighths in the bar on which it plays (choice by seed)
    pad: float
    bass: tuple[int, ...]        # eighths on which the bass plays
    drums: str = ""
    lead: float = 0.0
    swing: float = 0.0
    bright: float = 9000.0
    #: how loud the chords, and the bass and drums, stand in the whole
    chords: float = 1.0
    beat: float = 1.0


_I, _ii, _iii, _IV, _V, _vi, _VII = (0, 2, 4), (1, 3, 5), (2, 4, 6), (3, 5, 7), (4, 6, 8), (5, 7, 9), (6, 8, 10)
_SCORES: dict[str, _Score] = {
    "calm": _Score(74, False, ((_I, _V, _vi, _IV), (_I, _iii, _IV, _V), (_vi, _IV, _I, _V)), "epiano", ((0, 3, 5), (0, 2, 4, 6)), 0.5, (0,), "", 0.35, 0.0, 6500),
    "inspiring": _Score(98, False, ((_I, _V, _vi, _IV), (_vi, _IV, _I, _V), (_I, _vi, _IV, _V)), "piano", ((0, 1, 2, 3, 4, 5, 6, 7), (0, 2, 3, 4, 6, 7)), 0.45, (0, 4), "soft", 0.45, 0.0, 11000, 1.15, 0.95),
    "happy": _Score(112, False, ((_I, _IV, _V, _IV), (_I, _vi, _IV, _V), (_I, _V, _IV, _V)), "pluck", ((0, 3, 6), (1, 3, 5, 7)), 0.18, (0, 3, 4), "pop", 0.5, 0.0, 12000, 2.1, 0.62),
    "lofi": _Score(80, False, ((_ii + (7,), _V + (10,), _I + (6,), _vi + (11,)), (_I + (6,), _vi + (11,), _ii + (7,), _V + (10,)), (_IV + (9,), _iii + (8,), _ii + (7,), _I + (6,))), "epiano", ((0, 5), (0, 3, 6)), 0.2, (0, 5), "lofi", 0.26, 0.16, 6200, 1.2, 0.8),
    "tense": _Score(92, True, ((_I, _I, _vi, _VII), (_I, _iii, _vi, _I), (_I, _VII, _vi, _VII)), "pluck", ((0, 3, 6), (2, 6)), 0.6, (0, 1, 2, 3, 4, 5, 6, 7), "tick", 0.0, 0.0, 7500, 1.5, 0.8),
    "epic": _Score(86, True, ((_I, _vi, _iii, _VII), (_vi, _VII, _I, _I), (_I, _iii, _VII, _vi)), "strings", ((0, 2, 3, 4, 6, 7), (0, 1, 2, 3, 4, 5, 6, 7)), 0.7, (0, 4), "drumline", 0.3, 0.0, 9000),
    "sad": _Score(68, True, ((_I, _vi, _iii, _VII), (_I, _IV, _vi, _VII), (_vi, _iii, _VII, _I)), "piano", ((0, 2, 4, 6), (0, 3, 4)), 0.45, (0,), "", 0.35, 0.0, 6500),
    "energetic": _Score(124, True, ((_I, _vi, _VII, _I), (_I, _iii, _VII, _vi), (_vi, _VII, _I, _VII)), "stab", ((0, 3, 6), (0, 3, 5)), 0.3, (1, 3, 5, 7), "four", 0.35, 0.0, 12000, 2.6, 0.55),
}
_MAJOR, _MINOR = (0, 2, 4, 5, 7, 9, 11), (0, 2, 3, 5, 7, 8, 10)


def _hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def _soft(x: np.ndarray, attack: float, release: float) -> np.ndarray:
    a, r = min(len(x), int(attack * RATE)), min(len(x), int(release * RATE))
    if a:
        x[:a] *= np.linspace(0, 1, a, dtype=np.float32) ** 1.5
    if r:
        x[-r:] *= np.linspace(1, 0, r, dtype=np.float32) ** 1.5
    return x


@functools.lru_cache(maxsize=512)
def _note(kind: str, midi: int, seconds: float) -> np.ndarray:
    """One note, mono (the pads: two channels)."""
    f, n = _hz(midi), max(64, int(seconds * RATE))
    t = np.arange(n, dtype=np.float32) / RATE
    two = np.float32(2 * np.pi)
    if kind == "piano":
        out = np.zeros(n, np.float32)
        for h in range(1, 11):
            fh = f * h * (1 + 0.00035 * h * h) ** 0.5
            if fh > 9000:
                break
            out += np.sin(two * fh * t) * np.exp(-t * (1.1 + 0.55 * h + f / 420)) * (0.85 ** h / h ** 0.75)
        out += np.sin(two * f * 1.0015 * t) * np.exp(-t * 1.6) * 0.25
        return _soft(out, 0.004, 0.08)
    if kind == "epiano":
        body = np.sin(two * f * t + 1.1 * np.exp(-t * 3.2) * np.sin(two * f * t)) * np.exp(-t * 1.5)
        tine = np.sin(two * f * 7.0 * t) * np.exp(-t * 14) * 0.07
        return _soft((body + tine) * (1 + 0.10 * np.sin(two * 4.6 * t)), 0.006, 0.12)
    if kind == "pluck":
        out = np.zeros(n, np.float32)
        for h in range(1, 9):
            if f * h > 9000:
                break
            out += np.sin(two * f * h * t + h) * np.exp(-t * (4.5 + 1.6 * h)) / h ** 1.1
        return _soft(out, 0.002, 0.05)
    if kind == "bass":
        out = np.tanh(1.6 * (np.sin(two * f * t) + 0.28 * np.sin(two * 2 * f * t) + 0.10 * np.sin(two * 3 * f * t))) * np.exp(-t * 0.9)
        return _soft(out.astype(np.float32), 0.008, 0.06)
    if kind == "lead":
        shake = 0.004 * np.sin(two * 5.2 * t) * np.minimum(1, t * 3)
        out = np.sin(two * f * t + shake * 40) + 0.22 * np.sin(two * 2 * f * t) * np.exp(-t * 2)
        return _soft(out * np.exp(-t * 0.8), 0.03, 0.2)
    # pads, strings and stabs: a few saw waves next to each other, without anything above the cut-off
    top = {"pad": 1500.0, "strings": 3400.0, "stab": 4200.0}[kind]
    rng = np.random.default_rng(midi * 7 + 1)
    out = np.zeros((n, 2), np.float32)
    for side, off in ((0, -0.0042), (1, 0.0042), (0, 0.0016), (1, -0.0016)):
        g = f * (1 + off)
        for h in range(1, max(2, int(top * 1.6 / g)) + 1):
            gain = 1 / h / (1 + (g * h / top) ** 4)
            if gain < 0.004:
                break
            out[:, side] += np.sin(two * g * h * t + rng.uniform(0, 6.28)).astype(np.float32) * np.float32(gain)
    if kind == "stab":
        out *= np.exp(-t * 7)[:, None]
        return _soft2(out, 0.003, 0.05)
    if kind == "strings":
        out *= (0.55 + 0.45 * np.exp(-t * 5))[:, None]
        return _soft2(out, 0.02, 0.08)
    return _soft2(out, min(0.5, seconds * 0.3), min(0.6, seconds * 0.3))


def _soft2(x: np.ndarray, attack: float, release: float) -> np.ndarray:
    x[:, 0] = _soft(x[:, 0].copy(), attack, release)
    x[:, 1] = _soft(x[:, 1].copy(), attack, release)
    return x


def _band(x: np.ndarray, low: float, high: float) -> np.ndarray:
    spectrum = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    spectrum *= 1 / (1 + (low / np.maximum(f, 1.0)) ** 6) / (1 + (f / high) ** 6)
    return np.fft.irfft(spectrum, len(x)).astype(np.float32)


@functools.lru_cache(maxsize=16)
def _drum(kind: str) -> np.ndarray:
    rng = np.random.default_rng(5)
    if kind in ("kick", "boom"):
        long = 0.35 if kind == "kick" else 1.4
        t = np.arange(int(long * RATE)) / RATE
        low, high, fall = (46, 110, 32) if kind == "kick" else (38, 40, 14)
        out = np.sin(2 * np.pi * (low * t + high / fall * (1 - np.exp(-fall * t)))) * np.exp(-t * (9 if kind == "kick" else 2.8))
        return _soft(np.tanh(1.5 * out).astype(np.float32), 0.001, 0.03)
    if kind == "snare":
        t = np.arange(int(0.22 * RATE)) / RATE
        return _soft((0.75 * _band(rng.standard_normal(len(t)), 1100, 6500) * np.exp(-t * 20) + 0.45 * np.sin(2 * np.pi * 186 * t) * np.exp(-t * 26)).astype(np.float32), 0.001, 0.03)
    if kind == "clap":
        t = np.arange(int(0.24 * RATE)) / RATE
        shape = sum(np.where(t >= d, np.exp(-(t - d) * k), 0) for d, k in ((0, 160), (0.011, 160), (0.023, 22)))
        return _soft((0.5 * _band(rng.standard_normal(len(t)), 900, 5200) * shape).astype(np.float32), 0.001, 0.03)
    if kind == "tom":
        t = np.arange(int(0.5 * RATE)) / RATE
        return _soft(np.tanh(1.4 * np.sin(2 * np.pi * (74 * t + 1.6 * (1 - np.exp(-20 * t)))) * np.exp(-t * 6)).astype(np.float32), 0.001, 0.05)
    long, k = (0.05, 90) if kind == "hat" else (0.03, 160) if kind == "tick" else (0.26, 16)
    t = np.arange(int(long * RATE)) / RATE
    return _soft((_band(rng.standard_normal(len(t)), 6500 if kind != "tick" else 3000, 15000) * np.exp(-t * k)).astype(np.float32), 0.0008, 0.01)


_BEATS: dict[str, list[tuple[str, tuple[float, ...], float]]] = {  # (drum, eighths, how loud)
    "soft": [("kick", (0, 4), 0.5), ("clap", (2, 6), 0.16), ("hat", (1, 3, 5, 7), 0.10)],
    "pop": [("kick", (0, 3, 4), 0.55), ("clap", (2, 6), 0.26), ("hat", (0, 1, 2, 3, 4, 5, 6, 7), 0.10)],
    "lofi": [("kick", (0, 5), 0.6), ("snare", (2, 6), 0.26), ("hat", (0, 1, 2, 3, 4, 5, 6, 7), 0.07)],
    "tick": [("tick", (0, 1, 2, 3, 4, 5, 6, 7), 0.16), ("kick", (0,), 0.45)],
    "drumline": [("tom", (0, 3, 4, 6, 7), 0.42), ("boom", (0,), 0.5)],
    "four": [("kick", (0, 2, 4, 6), 0.62), ("clap", (2, 6), 0.24), ("open", (1, 3, 5, 7), 0.10), ("hat", (0.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5), 0.06)],
}


def compose(mood: str, seconds: float, seed: int = 0) -> np.ndarray:
    """The piece: samples x 2, at most ±1, exactly ``seconds`` long."""
    score = _SCORES[mood]
    seconds = max(4.0, float(seconds))
    rng = np.random.default_rng(int(hashlib.md5(f"{mood}|{seed}".encode(), usedforsecurity=False).hexdigest()[:8], 16))
    scale = _MINOR if score.minor else _MAJOR
    root = 57 + int(rng.integers(-4, 4))  # around A3
    way = score.ways[int(rng.integers(len(score.ways)))]
    figure = score.figure[int(rng.integers(len(score.figure)))]
    # the tempo gives a little, so that the last bar begins 2-3 s before the end
    tail = min(3.2, seconds * 0.22)
    bar = 240.0 / score.bpm
    bars = max(1, round((seconds - tail) / bar))
    bar = min(240.0 / score.bpm * 1.12, max(240.0 / score.bpm * 0.88, (seconds - tail) / bars))
    eighth = bar / 8
    n = int(seconds * RATE) + RATE * 3
    dry, wet, low = np.zeros((n, 2), np.float32), np.zeros((n, 2), np.float32), np.zeros((n, 2), np.float32)

    def put(bus: np.ndarray, sound: np.ndarray, at: float, gain: float, pan: float = 0.0) -> None:
        i = int(max(0.0, at) * RATE)
        j = min(n, i + len(sound))
        if j <= i:
            return
        if sound.ndim == 1:
            bus[i:j, 0] += sound[:j - i] * gain * (1 - max(0.0, pan))
            bus[i:j, 1] += sound[:j - i] * gain * (1 + min(0.0, pan))
        else:
            bus[i:j] += sound[:j - i] * gain

    def pitch(step: int, up: int = 0) -> int:
        return root + 12 * (step // 7 + up) + scale[step % 7]

    motif = [int(rng.integers(0, 5)) for _ in range(4)]
    when = sorted(rng.choice([0, 2, 3, 4, 6], size=3, replace=False).tolist())
    in_bass, in_drums = (1 if bars < 6 else 2), (2 if bars < 6 else 4)
    rest = round(bars * 0.72) if bars >= 10 else -1  # one bar of air before the last part
    keys = score.keys
    grow = np.linspace(0.78, 1.0, bars)
    for b in range(bars):
        at, chord = b * bar, way[b % len(way)]
        full = b >= in_drums and b != rest
        if score.pad:
            for step in chord:
                put(wet, _note("pad", pitch(step), round(bar * 1.12, 3)), at, 0.10 * score.pad * grow[b])
        notes = [pitch(s) for s in chord]
        for k, e in enumerate(figure):
            if b == rest and e > 0:
                continue
            swing = score.swing * eighth if e % 2 else 0.0
            human = float(rng.uniform(-0.006, 0.006))
            strong = (1.0 if e in (0, 4) else 0.72) * float(rng.uniform(0.88, 1.0)) * grow[b] * score.chords
            if keys in ("epiano", "stab") or (keys == "strings" and e == 0):  # whole chords
                long = {"epiano": bar * 0.55, "stab": 0.35, "strings": bar * 0.5}[keys]
                for m, note in enumerate(notes):
                    put(wet if keys != "stab" else dry, _note(keys, note, round(long, 3)), at + e * eighth + swing + human + (0.008 * m if keys == "epiano" else 0), {"epiano": 0.15, "stab": 0.07, "strings": 0.06}[keys] * strong, 0.2 * (m - 1))
            else:  # one after another
                order = [0, 1, 2, 1, 0 + 3, 1, 2, 1]
                m = order[k % len(order)]
                note = notes[m % len(notes)] + (12 if m >= len(notes) else 0) + (12 if keys == "pluck" else 0)
                put(wet, _note(keys, note, round({"piano": bar * 0.7, "pluck": 0.7, "strings": eighth * 1.1}[keys], 3)), at + e * eighth + swing + human, {"piano": 0.21, "pluck": 0.19, "strings": 0.05}[keys] * strong, 0.35 * (m - 1) / 2)
                if keys == "piano" and e == 0:
                    put(wet, _note("piano", notes[0] - 12, round(bar, 3)), at + human, 0.17 * strong)
        if b >= in_bass and b != rest:
            for e in score.bass:
                long = bar * 0.9 if len(score.bass) == 1 else eighth * (0.8 if len(score.bass) > 3 else 1.8)
                put(low, _note("bass", pitch(chord[0]) - 24 + (12 if pitch(chord[0]) - 24 < 31 else 0), round(long, 3)), at + e * eighth + (score.swing * eighth if e % 2 else 0), 0.24 * grow[b] * score.beat)
        if full and score.drums:
            for drum, places, loud in _BEATS[score.drums]:
                for e in places:
                    late = score.swing * eighth if e % 2 == 1 else 0.0
                    put(dry if drum not in ("clap", "tom", "boom", "snare") else wet, _drum(drum), at + e * eighth + late, loud * (score.beat if drum in ("kick", "boom", "tom") else 1.7 if drum in ("hat", "open", "tick") else 1.1) * (1.0 if e % 4 == 0 else 0.85) * float(rng.uniform(0.85, 1.0)) * (0.8 if b < bars * 0.4 else 1.0),
                        0.0 if drum in ("kick", "boom", "snare") else 0.25)
        if score.lead and b >= in_bass and b != rest and b % 2 == (0 if bars < 8 else 1):
            for e, m in zip(when, motif, strict=False):
                step = (chord[0], chord[1], chord[2], chord[1] + 7 - 7 * (chord[1] >= 5), chord[0] + 7)[m]
                put(wet, _note("lead", pitch(step, 1), round(eighth * 2.6, 3)), at + e * eighth, 0.055 * score.lead / 0.35 * grow[b], -0.2)
    # the last chord, held until the clip is over
    at = bars * bar
    home = way[0] if way[0][0] == 0 else _I
    long = max(1.0, seconds - at + 0.4)
    for m, step in enumerate(home):
        put(wet, _note("pad", pitch(step), round(long, 3)), at, 0.09 * max(0.3, score.pad))
        put(wet, _note(keys if keys != "stab" else "epiano", pitch(step), round(long, 3)), at + 0.02 * m, {"strings": 0.07, "stab": 0.15}.get(keys, 0.19), 0.2 * (m - 1))
    put(low, _note("bass", pitch(home[0]) - 24 + (12 if pitch(home[0]) - 24 < 31 else 0), round(long, 3)), at, 0.24)
    if score.drums in ("drumline", "four", "soft"):
        put(wet, _drum("boom"), at, 0.35)
    if score.drums == "four":  # the music breathes with the kick
        pump = np.ones(n, np.float32)
        shape = 1 - 0.55 * np.exp(-np.arange(int(0.3 * RATE)) / RATE * 11).astype(np.float32)
        for b in range(in_drums, bars):
            for e in (0, 2, 4, 6):
                i = int((b * bar + e * eighth) * RATE)
                pump[i:i + len(shape)] = np.minimum(pump[i:i + len(shape)], shape[:max(0, n - i)])
        wet *= pump[:, None]
        low *= pump[:, None]
    # a room around it
    room = np.random.default_rng(11).standard_normal((int(1.7 * RATE), 2)).astype(np.float32) * np.exp(-np.arange(int(1.7 * RATE)) / RATE * 3.4).astype(np.float32)[:, None]
    size = 1 << int(np.ceil(np.log2(n + len(room))))
    out = dry + low + wet
    for side in (0, 1):
        tone = np.fft.rfft(_band(room[:, side], 220, 5200), size)
        out[:, side] += 0.016 * np.fft.irfft(np.fft.rfft(wet[:, side], size) * tone, size)[:n].astype(np.float32)
        out[:, side] = _band(out[:, side], 32, score.bright)
    out = out[:int(seconds * RATE)]
    if score.drums == "lofi":
        crackle = np.random.default_rng(3)
        hiss = _band(crackle.standard_normal(len(out)).astype(np.float32), 900, 5000) * 0.004
        for i in crackle.integers(0, max(1, len(out) - 200), int(seconds * 5)):
            hiss[i:i + 60] += crackle.uniform(-0.05, 0.05) * np.exp(-np.arange(60) / 14)
        out += hiss[:, None]
    loud = float(np.sqrt(np.mean(out ** 2))) or 1.0
    out = np.tanh(out * (0.15 / loud) * 1.05) / 1.05
    fade = int(min(0.9, tail * 0.4) * RATE)
    out[-fade:] *= (np.cos(np.linspace(0, np.pi, fade)) * 0.5 + 0.5).astype(np.float32)[:, None]
    begin = int(0.02 * RATE)
    out[:begin] *= np.linspace(0, 1, begin, dtype=np.float32)[:, None]
    return np.clip(out, -0.99, 0.99).astype(np.float32)


def write(mood: str, seconds: float, path: Path, seed: int = 0) -> Path:
    data = (compose(mood, seconds, seed) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with wave.open(str(part), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(data.tobytes())
    part.replace(path)
    return path


def preview(mood: str, cache: Path) -> Path:
    path = cache / f"music-1-{mood}.wav"
    return path if path.exists() else write(mood, 14.0, path, seed=1)


_ABOUT: dict[str, str] = {
    "tense": r"murder|killed|crime|police|secret|scam|fraud|danger|warning|prison|dead|attack|victim|stolen|missing|khatra|qatal|खतरा|हत्या|अपराध|पुलिस|धोखा|राज़|خطرہ|قتل|جرم|پولیس|دھوکہ|راز",
    "sad": r"died|death|lost my|cancer|alone|crying|cried|regret|depress|divorce|funeral|pain|broke my heart|मौत|रोया|रोई|अकेला|दर्द|पछतावा|مر گ|رویا|روئی|اکیل|درد|پچھتاو",
    "energetic": r"goal|match|race|gym|workout|game|gaming|level|boss|speed|knockout|win the|मैच|गोल|जिम|गेम|میچ|گول|جم|گیم",
    "epic": r"empire|war|king|battle|history|army|greatest|legend|champion|world record|युद्ध|राजा|इतिहास|सेना|جنگ|بادشاہ|تاریخ|فوج",
    "inspiring": r"success|dream|never give up|million|business|company|money|achieve|goal in life|believe|hard work|grow|journey|सफल|सपना|मेहनत|पैसा|कंपनी|बिज़नेस|کامیاب|خواب|محنت|پیس|کمپنی|بزنس",
    "happy": r"funny|laugh|joke|food|recipe|travel|beach|birthday|kids|family|delicious|मज़ा|हँस|खाना|बच्चे|परिवार|مزہ|ہنس|کھانا|بچے|خاندان",
    "lofi": r"code|coding|software|app|computer|tutorial|how to|step|tool|ai\b|study|learn|settings|कोड|सीख|पढ़ाई|कंप्यूटर|کوڈ|سیکھ|پڑھائی|کمپیوٹر",
}


def mood_for(text: str, *, pace: float = 2.6) -> str:
    """The mood that fits what is said; without a clear sign, calm (or lo-fi when it is said fast)."""
    text = (text or "").lower()
    many = max(1.0, len(text.split()) / 100)
    scores = {mood: len(re.findall(rf"(?<!\w)(?:{words})", text)) / many for mood, words in _ABOUT.items()}
    best = max(scores, key=scores.get)
    if scores[best] >= 1.0 or (scores[best] > 0 and len(text.split()) < 120):
        return best
    return "lofi" if pace > 3.0 else "calm"
