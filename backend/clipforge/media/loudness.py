"""Exact loudness (0.8.1): a Short's sound is measured first, then brought to the target in a second pass.

One pass (as before 0.8.1) adjusts the level while it plays, from what it has heard so far: measured on 9
clips, it ended 0.1-1.1 LU from the -14 LUFS target, and on one it pushed the loudness range from 7.7 to
17.1 LU (it pumped). Measured first, FFmpeg's loudnorm knows the whole clip: the same 9 clips ended
within 0.2 LU of the target, and a clip whose peaks allow it gets one steady gain, its dynamics untouched
(``linear``); the others are still limited to the true-peak ceiling as before (docs/TEST_RESULTS.md, 0.8.1).

Settings → Clips → "Exact loudness" (``exact_loudness``, on). A measurement that fails (or a silent clip)
means one pass, as before, and the job log says why.
"""

from __future__ import annotations

import json
import math
import subprocess
import time

from ..vendor.autoclip import ffmpeg as vff

#: The ceiling for true peaks (dBTP) and the loudness range (LU) loudnorm aims for: as before 0.8.1.
TRUE_PEAK = -1.5
RANGE = 11
#: loudnorm's measured values, by the names it prints them under.
_FIELDS = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")


class MeasureFailed(RuntimeError):
    """The sound could not be measured; it is normalised in one pass, as before."""


def one_pass(target: float, true_peak: float | None = None) -> str:
    """``true_peak``: a lower ceiling than TRUE_PEAK (the automatic check's fix for a Short that clipped)."""
    return f"loudnorm=I={target}:TP={TRUE_PEAK if true_peak is None else true_peak}:LRA={RANGE}"


def first_pass(target: float, true_peak: float | None = None) -> str:
    """The measuring pass: loudnorm prints what it found (JSON) at the end."""
    return f"{one_pass(target, true_peak)}:print_format=json"


def second_pass(target: float, measured: dict, true_peak: float | None = None) -> str:
    """loudnorm with the measured values: one steady gain when the peaks allow it, else as one pass but
    knowing the whole clip."""
    return (f"{one_pass(target, true_peak)}:measured_I={measured['input_i']:.2f}:"
            f"measured_TP={measured['input_tp']:.2f}:measured_LRA={measured['input_lra']:.2f}:"
            f"measured_thresh={measured['input_thresh']:.2f}:offset={measured['target_offset']:.2f}:linear=true")


def mode(target: float, measured: dict, true_peak: float | None = None) -> str:
    """What loudnorm will do with these values: "linear" (one gain) when the loudest peak stays under the
    ceiling and the range under RANGE at that gain, "dynamic" otherwise."""
    peak_after = measured["input_tp"] + (target - measured["input_i"])
    ceiling = TRUE_PEAK if true_peak is None else true_peak
    return "linear" if peak_after <= ceiling and measured["input_lra"] <= RANGE else "dynamic"


def parse(stderr: str) -> dict | None:
    """loudnorm's measurement from FFmpeg's messages; None for a silent clip (nothing to measure)."""
    start, end = stderr.rfind("{"), stderr.rfind("}")
    if start < 0 or end < start:
        raise MeasureFailed("FFmpeg printed no measurement")
    try:
        data = json.loads(stderr[start: end + 1])
        values = {key: float(data[key]) for key in _FIELDS}
    except (ValueError, KeyError, TypeError) as exc:
        raise MeasureFailed(f"FFmpeg's measurement could not be read: {exc}") from exc
    if not all(math.isfinite(v) for v in values.values()) or values["input_i"] <= -70.0:
        return None
    # loudnorm accepts measured_I and measured_thresh down to -99, measured_TP and offset within +-99.
    values["input_thresh"] = max(-99.0, values["input_thresh"])
    values["input_tp"] = max(-99.0, min(99.0, values["input_tp"]))
    values["target_offset"] = max(-99.0, min(99.0, values["target_offset"]))
    return values


def measure(sources: list[str], graph: str, label: str, *, cancelled=None, timeout: float = 900.0) -> dict | None:
    """Run an audio-only filter graph that ends in ``first_pass`` (output ``label``) and return what it
    measured (None for a silent clip). Raises MeasureFailed, or vff.Cancelled (Stop and Pause are noticed
    within half a second, as in every other FFmpeg step)."""
    command = [vff.ffmpeg_path(), "-hide_banner", "-nostats", "-nostdin", "-v", "info", *sources,
               "-filter_complex", graph, "-map", label, "-vn", "-sn", "-dn", "-f", "null", "-"]
    try:
        proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace")
    except OSError as exc:
        raise MeasureFailed(f"FFmpeg could not be started: {exc}") from exc
    deadline = time.monotonic() + timeout
    while True:
        try:
            _, stderr = proc.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            stop = cancelled is not None and cancelled()
            if stop or time.monotonic() > deadline:
                proc.kill()
                proc.communicate()
                if stop:
                    raise vff.Cancelled("Cancelled") from None
                raise MeasureFailed(f"measuring took longer than {timeout:.0f}s") from None
    if proc.returncode != 0:
        raise MeasureFailed(f"FFmpeg failed: {stderr[-400:]}")
    return parse(stderr)
