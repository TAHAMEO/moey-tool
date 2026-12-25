"""Crop-path smoothing.

Raw per-frame face positions are far too noisy to drive a crop directly —
detection jitter of a few pixels reads as a shaking camera. The chain here is
deliberately three stages:

1. **One Euro Filter** — adaptive low-pass. At low speed it filters hard (kills
   jitter); at high speed it filters lightly (keeps up with a real pan). A plain
   EMA has to choose one or the other, so it either shakes or lags.
2. **Dead zone** — below a movement threshold, don't move at all. A locked frame
   reads as intentional; a frame that micro-corrects reads as broken.
3. **Velocity clamp** — cap how fast the crop can travel, so a detection glitch
   can never whip the frame across the shot.

Two details keep the start and every move calm:

* the chain starts from the *median* position of the first second, not the first
  detection — one noisy first sample used to send the frame drifting in the
  opening second (the "push at the start");
* each move is eased (:func:`ease_moves`): the clamped path changes speed
  abruptly where a move starts and stops; a short Gaussian blur over time turns
  every move into a smooth S-curve while held positions stay exactly still.

Reference: Casiez, Roussel & Vogel, "1€ Filter" (CHI 2012).
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass

import numpy as np

#: Lower cutoff filters harder at rest. Tuned for face tracking at 5-10 Hz
#: sampling, where detection noise dominates below ~1 Hz.
DEFAULT_MIN_CUTOFF = 0.6
#: How aggressively the cutoff opens up with speed. Higher means less lag on
#: fast movement, at the cost of letting more jitter through.
DEFAULT_BETA = 0.02
DEFAULT_DERIVATIVE_CUTOFF = 1.0


def _alpha(cutoff: float, dt: float) -> float:
    tau = 1.0 / (2.0 * math.pi * cutoff)
    return 1.0 / (1.0 + tau / dt)


class LowPass:
    """First-order low-pass filter with a settable per-sample alpha."""

    def __init__(self) -> None:
        self.value: float | None = None

    def __call__(self, sample: float, alpha: float) -> float:
        if self.value is None:
            self.value = sample
        else:
            self.value = alpha * sample + (1.0 - alpha) * self.value
        return self.value


class OneEuroFilter:
    """Adaptive low-pass filter trading jitter against lag by signal speed."""

    def __init__(
        self,
        *,
        min_cutoff: float = DEFAULT_MIN_CUTOFF,
        beta: float = DEFAULT_BETA,
        derivative_cutoff: float = DEFAULT_DERIVATIVE_CUTOFF,
    ) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.derivative_cutoff = derivative_cutoff
        self._value = LowPass()
        self._derivative = LowPass()
        self._last_sample: float | None = None
        self._last_time: float | None = None

    def prime(self, value: float, timestamp: float) -> None:
        """Start from a known position (instead of the first sample)."""
        self._value.value = value
        self._last_sample = value
        self._last_time = timestamp

    def __call__(self, sample: float, timestamp: float) -> float:
        if self._last_time is None or timestamp <= self._last_time:
            self._last_time = timestamp
            self._last_sample = sample
            return self._value(sample, 1.0)

        dt = timestamp - self._last_time
        derivative = (sample - (self._last_sample or sample)) / dt
        smoothed_derivative = self._derivative(derivative, _alpha(self.derivative_cutoff, dt))

        cutoff = self.min_cutoff + self.beta * abs(smoothed_derivative)
        result = self._value(sample, _alpha(cutoff, dt))

        self._last_time = timestamp
        self._last_sample = sample
        return result


@dataclass
class SmoothingConfig:
    min_cutoff: float = DEFAULT_MIN_CUTOFF
    beta: float = DEFAULT_BETA
    #: Movement smaller than this (pixels) is ignored entirely.
    dead_zone_px: float = 12.0
    #: Ceiling on crop travel, in pixels per second.
    max_velocity_px_s: float = 260.0
    #: The start position is the median of this many seconds of samples.
    settle_s: float = 1.0
    #: Moves are eased with a Gaussian of this width (seconds); 0 keeps the raw ramps.
    ease_sigma_s: float = 0.25


def smooth_series(
    samples: list[tuple[float, float]], config: SmoothingConfig | None = None
) -> list[tuple[float, float]]:
    """Smooth ``(timestamp, value)`` samples through the full chain.

    Preconditions:
        samples are sorted by timestamp.
    """
    config = config or SmoothingConfig()
    if len(samples) <= 1:
        return list(samples)

    one_euro = OneEuroFilter(min_cutoff=config.min_cutoff, beta=config.beta)
    t0 = samples[0][0]
    start = statistics.median(v for t, v in samples if t <= t0 + config.settle_s)
    one_euro.prime(start, t0 - 1e-3)

    output: list[tuple[float, float]] = []
    held: float = start
    previous_time: float | None = None

    for timestamp, raw in samples:
        filtered = one_euro(raw, timestamp)
        # Dead zone: hold position until the target has moved meaningfully.
        if abs(filtered - held) >= config.dead_zone_px:
            target = filtered
            dt = max(1e-6, timestamp - (previous_time if previous_time is not None else t0))
            max_step = config.max_velocity_px_s * dt
            delta = target - held
            if abs(delta) > max_step:
                target = held + math.copysign(max_step, delta)
            held = target

        output.append((timestamp, held))
        previous_time = timestamp

    return ease_moves(output, config.ease_sigma_s)


def keep_in_view(series: list[tuple[float, float]], targets: list[tuple[float, float]], reach: float) -> list[tuple[float, float]]:
    """CLIPFORGE 0.8.6: the calm camera of :func:`smooth_series`, but never further than ``reach`` from where it should
    be: somebody who walks out of the picture faster than the camera's top speed was cut in half until it caught up.
    ``targets`` are the raw places; between them the camera eases."""
    if len(series) < 2 or not targets:
        return series
    ts, vs = [t for t, _ in targets], [v for _, v in targets]
    moved = [(t, min(max(v, float(np.interp(t, ts, vs)) - reach), float(np.interp(t, ts, vs)) + reach)) for t, v in series]
    return moved if moved == series else ease_moves(moved, 0.12)


def ease_moves(series: list[tuple[float, float]], sigma_s: float, *, step_s: float = 0.1) -> list[tuple[float, float]]:
    """Resample to ``step_s`` and blur over time with a Gaussian of ``sigma_s``: moves become
    S-curves (no sudden start or stop), still stretches stay still, the ends are held."""
    if sigma_s <= 0 or len(series) < 2:
        return list(series)
    times = np.array([t for t, _ in series], dtype=np.float64)
    values = np.array([v for _, v in series], dtype=np.float64)
    grid = np.arange(times[0], times[-1] + step_s / 2, step_s)
    if grid.size < 3:
        return list(series)
    on_grid = np.interp(grid, times, values)
    radius = max(1, round(3 * sigma_s / step_s))
    offsets = np.arange(-radius, radius + 1) * step_s
    kernel = np.exp(-0.5 * (offsets / sigma_s) ** 2)
    kernel /= kernel.sum()
    padded = np.concatenate([np.full(radius, on_grid[0]), on_grid, np.full(radius, on_grid[-1])])
    eased = np.convolve(padded, kernel, mode="valid")
    return [(round(float(t), 4), float(v)) for t, v in zip(grid, eased, strict=True)]
