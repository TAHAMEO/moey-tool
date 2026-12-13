"""Clean cut points, placed on the waveform.

Pauses are found from a loudness curve in half-second windows and words from the speech engine's
timestamps — both can be off by a few hundred milliseconds, and a cut that lands 100 ms early
clips the end of a word (the "poor cut" viewers hear). Before cutting, every cut is re-checked on
the actual audio at 10 ms resolution:

* the cut is shrunk until both of its ends sit in quiet audio with at least ``guard_s`` of quiet
  between the cut and the nearest speech (consonant tails and breaths are kept);
* each end is snapped to the quietest 10 ms frame nearby, so the join is silent;
* a cut that becomes too short is not worth a jump cut and is dropped.

"Speech" is relative to the clip's own audio (above the local noise floor), so it works for quiet
rooms and noisy ones alike.

After cutting, :func:`tidy_pieces` removes the other source of choppy edits: slivers of picture
between two cuts. A sliver without words (a breath, a click) goes; a short piece with words is
joined to its neighbour across the shorter of its two cuts, so speech is never dropped.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

from . import ffmpeg_tools

FRAME_S = 0.01


def _frames_db(samples: np.ndarray, rate: int) -> np.ndarray:
    hop = max(1, int(rate * FRAME_S))
    n = len(samples) // hop
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    frames = samples[: n * hop].astype(np.float32).reshape(n, hop) / 32768.0
    rms = np.sqrt((frames ** 2).mean(axis=1)) + 1e-7
    return (20 * np.log10(rms)).astype(np.float32)


def _quiet(speech: np.ndarray, i: int, guard: int) -> bool:
    return 0 <= i < len(speech) and not speech[max(0, i - guard):i + guard + 1].any()


def _nearest_quiet(speech: np.ndarray, i: int, guard: int, shift: int) -> int | None:
    for d in range(shift + 1):
        for j in (i - d, i + d):
            if _quiet(speech, j, guard):
                return j
    return None


def _snap(speech: np.ndarray, db: np.ndarray, i: int, guard: int) -> int:
    """The quietest frame within ±40 ms that keeps the guard."""
    window = [j for j in range(i - 4, i + 5) if _quiet(speech, j, guard)]
    return min(window, key=lambda j: db[j]) if window else i


#: A hesitation cut removes at most this much sound (an "um" is short; more is probably a word).
MAX_HESITATION_SOUND_S = 1.2


def _hesitation_span(speech: np.ndarray, ia: int, ib: int, guard: int) -> tuple[int, int] | None:
    """0.7.15: the "um" itself, found on the waveform. ``ia``/``ib`` are the end of the word before
    and the start of the word after, as speech recognition gives them - often ~0.2 s off, so
    moving the cut's ends a little was not enough and the "um" stayed. Here the sound that reaches
    the start of the gap is the word before, the sound that reaches its end is the word after,
    and the sound in between is the hesitation; the cut runs from the middle of the quiet before
    it to the middle of the quiet after it (half of each pause stays). None when there is no such
    sound, it is too long, or the quiet around it is too short: better an "um" than a clipped word."""
    edge = 2
    blobs, start = [], None
    for i in range(len(speech)):
        if speech[i] and start is None:
            start = i
        if (not speech[i] or i == len(speech) - 1) and start is not None:
            blobs.append((start, i if speech[i] else i - 1))
            start = None
    previous = [e for s, e in blobs if s <= ia + edge]
    following = [s for s, e in blobs if e >= ib - edge]
    before = max(previous) if previous else ia - 1  # the previous word's sound ends here
    after = min(following) if following else ib + 1  # the next word's sound starts here
    inner = [(s, e) for s, e in blobs if s > before and e < after]
    if not inner or sum(e - s + 1 for s, e in inner) * FRAME_S > MAX_HESITATION_SOUND_S:
        return None
    first, last = inner[0][0], inner[-1][1]
    # The cut sits in the MIDDLE of each quiet, so half the usual guard on each side is enough
    # (a 0.08 s breath between "um" and the next word leaves 40 ms of quiet on both sides).
    half = max(2, guard // 2)
    if first - before - 1 < 2 * half + 1 or after - last - 1 < 2 * half + 1:
        return None
    return (before + first) // 2, (last + after) // 2


def fine_pauses(wav: Path | None, start_s: float, end_s: float, *, min_s: float) -> list[tuple[float, float]]:
    """0.7.15: pauses inside a clip at 10 ms resolution (quiet relative to this clip's own speech,
    as :func:`refine` judges it). The source's pause list is on a 0.5 s grid, so a 0.5-0.9 s pause
    was usually seen as 0.5 s and never cut. Returns (start, end) source seconds of quiet runs of at
    least ``min_s``."""
    if wav is None or not Path(wav).exists() or end_s - start_s < min_s:
        return []
    with wave.open(str(wav), "rb") as handle:
        rate = handle.getframerate()
    db = _frames_db(ffmpeg_tools.read_wav(wav, start_s, end_s), rate)
    if db.size < 10:
        return []
    floor, peak = float(np.percentile(db, 10)), float(np.percentile(db, 95))
    quiet = db <= max(floor + 0.35 * (peak - floor), floor + 8.0)
    spans, run = [], None
    for i, q in enumerate(np.append(quiet, False)):
        if q and run is None:
            run = i
        elif not q and run is not None:
            if (i - run) * FRAME_S >= min_s:
                spans.append((round(start_s + run * FRAME_S, 3), round(start_s + i * FRAME_S, 3)))
            run = None
    return spans


def refine(wav: Path | None, cuts: list[tuple[float, float]], *, kinds: list[str] | None = None,
           guard_s: float = 0.06, max_shift_s: float = 0.15, min_pause_cut_s: float = 0.25,
           min_speech_cut_s: float = 0.1, context_s: float = 1.5) -> tuple[list[tuple[float, float]], dict]:
    """Return (refined cuts, report). ``kinds[i]`` is "pause" (silence removed), "speech" (a filler
    aside removed) or "hesitation" (one "um"/"uh", see :func:`_hesitation_span`). A pause cut shrinks to the real quiet inside it (``guard_s`` of quiet
    kept next to the speech on both sides); a speech cut's ends move to the nearest quiet point
    within ``max_shift_s`` (the gaps around the words it removes). Ends then snap to the quietest
    10 ms frame nearby. A cut with no clean end, or that gets too short, is dropped (better a
    pause kept than a word clipped). Without audio the cuts are returned unchanged."""
    kinds = kinds or ["pause"] * len(cuts)
    report = {"checked": len(cuts), "moved": 0, "dropped": 0}
    if wav is None or not Path(wav).exists() or not cuts:
        return list(cuts), report
    with wave.open(str(wav), "rb") as handle:
        rate = handle.getframerate()
    out: list[tuple[float, float]] = []
    for (a, b), kind in zip(cuts, kinds, strict=True):
        lo = max(0.0, a - context_s)
        db = _frames_db(ffmpeg_tools.read_wav(wav, lo, b + context_s), rate)
        if db.size < 4:
            out.append((a, b))
            continue
        floor = float(np.percentile(db, 10))
        peak = float(np.percentile(db, 95))
        # Speech: well above this stretch's own noise floor (works in quiet and noisy rooms).
        speech = db > max(floor + 0.35 * (peak - floor), floor + 8.0)
        guard = round(guard_s / FRAME_S)
        shift = round(max_shift_s / FRAME_S)
        ia, ib = int((a - lo) / FRAME_S), min(len(db) - 1, int((b - lo) / FRAME_S))
        if kind == "hesitation":
            span = _hesitation_span(speech, ia, ib, guard)
            if span is None:
                report["dropped"] += 1
                continue
            start, end = span
        elif kind == "speech":
            start, end = _nearest_quiet(speech, ia, guard, shift), _nearest_quiet(speech, ib, guard, shift)
        else:
            start = next((i for i in range(ia, ib + 1) if _quiet(speech, i, guard)), None)
            end = None if start is None else next((i for i in range(ib, start - 1, -1) if _quiet(speech, i, guard)), None)
        minimum = min_speech_cut_s if kind == "speech" else min_pause_cut_s
        if start is None or end is None or (end - start) * FRAME_S < minimum:
            report["dropped"] += 1
            continue
        start, end = _snap(speech, db, start, guard), _snap(speech, db, end, guard)
        if end <= start:
            report["dropped"] += 1
            continue
        if (start, end) != (ia, ib):
            report["moved"] += 1
        out.append((round(lo + start * FRAME_S, 3), round(lo + end * FRAME_S, 3)))
    return out, report


def _has_words(piece: tuple[float, float], words: list[dict]) -> bool:
    a, b = piece
    return any(min(b, w["end"]) - max(a, w["start"]) > 0.5 * max(0.01, w["end"] - w["start"]) for w in words)


def tidy_pieces(keep: list[tuple[float, float]], words: list[dict], *,
                min_piece_s: float = 0.8) -> tuple[list[tuple[float, float]], dict]:
    """Kept pieces shorter than ``min_piece_s`` between cuts make the picture stutter. A short
    piece with no words in it is removed (its two cuts become one); a short piece with words is
    joined to the neighbour across the shorter cut (that pause is given back — never speech)."""
    pieces = [list(p) for p in keep]
    report = {"joined": 0, "dropped": 0}
    for _ in range(4 * len(pieces) + 1):  # bounded: every pass removes one piece boundary
        if len(pieces) < 2:
            break
        short = next((i for i, (a, b) in enumerate(pieces) if b - a < min_piece_s), None)
        if short is None:
            break
        a, b = pieces[short]
        if not _has_words((a, b), words):
            del pieces[short]
            report["dropped"] += 1
            continue
        gap_before = a - pieces[short - 1][1] if short > 0 else float("inf")
        gap_after = pieces[short + 1][0] - b if short + 1 < len(pieces) else float("inf")
        if gap_before <= gap_after:
            pieces[short - 1][1] = b
        else:
            pieces[short + 1][0] = a
        del pieces[short]
        report["joined"] += 1
    return [(round(a, 3), round(b, 3)) for a, b in pieces], report
