"""Clean speech: background noise taken out from under a clip's speech, when it has some (0.8.1).

**Measure first.** A clip whose sounds belong to it is left exactly as it is: music (in at least
``MUSIC_SHARE`` of the clip, as the video's sound analysis heard it: YAMNet), laughter, applause or a
cheering crowd. Any other clip's speech goes through the noise remover, and what it would take away is
measured against what it keeps: less than ``MAX_SNR_DB`` below it (noise you clearly hear) and the
cleaned sound is used; otherwise the clip is clean enough and keeps its own.

**How.** DeepFilterNet3 (H. Schröter et al., "DeepFilterNet: Perceptually Motivated Real-Time Speech
Enhancement", 2023; code and weights MIT or Apache-2.0), run here without PyTorch: its three ONNX
networks (the publisher's own export) on onnxruntime, with the signal processing around them ported to
numpy from its libDF (Rust) and its offline ``enhance`` (Copyright (c) 2021 Hendrik Schröter, used under the
MIT licence: LICENSE-DeepFilterNet, next to this file): a 960-point STFT with a Vorbis window at 48 kHz,
32 ERB bands and 96 complex bins as features (both normalised over about a second), an ERB gain mask
for the whole band, and a 5-frame deep filter (two frames back, two ahead) for the lowest 96 bins (up to
4.8 kHz). The noise is lowered by at most ``ATTEN_LIM_DB``: measured, as clean as no limit, and kinder
to voices it should not touch. Long clips are cleaned in parts of ``CHUNK_S`` (with a few seconds run
in before each, so it does not start cold).

Measured (docs/TEST_RESULTS.md, 0.8.1), on 30 s of LibriSpeech speech, SI-SDR against the clean speech,
noisy -> cleaned (limit 20 dB): white noise at 5 dB 5.0 -> 15.9, pink noise at 5 dB 5.4 -> 10.2, a hum
with a fan at 10 dB 10.0 -> 21.1; clean speech comes out as it went in (41.6 dB). It cannot take other
voices away (babble at 5 dB: 5.0 -> 5.2), it would take music away, and it can take a little of a robotic
synthetic voice with the noise: hence the rules above. 0.8 s for 30 s of sound on 4 threads.

**De-esser.** Harsh "s" sounds are softened by FFmpeg's deesser (``DEESSER``), on the same clips (not
those with music, laughter or applause), clean or not. It acts on the absolute level, so the speech is
brought to the loudness target just for it and back after (``voice_filter``): measured, it then treats a
quiet and a loud copy of the same speech alike, takes 2-4 dB off "s" bursts and moves the voice band by at
most 0.25 dB.

Settings → Clips → "Clean up speech" (``clean_speech``, on) switches it, and the de-esser, off. Anything
that goes wrong means the clip keeps its own sound, and the job log says why.
"""

from __future__ import annotations

import hashlib
import logging
import math
import subprocess
import tarfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..vendor.autoclip import ffmpeg as vff

log = logging.getLogger(__name__)

MODEL_KEY = "deepfilternet3"
#: The networks inside the publisher's archive.
_MEMBERS = {"enc": "tmp/export/enc.onnx", "erb_dec": "tmp/export/erb_dec.onnx", "df_dec": "tmp/export/df_dec.onnx"}

# DeepFilterNet3's own settings (the archive's config.ini).
SR = 48000
FFT = 960
HOP = 480
NB_ERB = 32
NB_DF = 96
DF_ORDER = 5
LOOKAHEAD = 2
MIN_NB_ERB_FREQS = 2
NORM_TAU_S = 1.0

#: Noise is lowered by at most this much (DeepFilterNet's attenuation limit).
ATTEN_LIM_DB = 20.0
#: Cleaned only when what it would take away is less than this far below what it keeps (dB): noise you
#: clearly hear. Measured: clean speech 33 dB (LibriSpeech) and 23 dB (FLEURS Urdu, read at home); pink
#: noise 20 dB under speech 21-24 dB, where cleaning gained only 0.3-1.2 dB SI-SDR and cost a synthetic
#: (text-to-speech) voice 2 dB; at 5-14 dB it gained 2.6-10 dB.
MAX_SNR_DB = 20.0
#: Left as it is when the video's sound analysis heard music (at least this score) in at least this
#: share of the clip's ~1-second windows …
MUSIC_SCORE = 0.3
MUSIC_SHARE = 0.1
#: … or laughter, applause, cheering or a crowd anywhere in it (at least this score).
REACTION_SCORE = 0.4
REACTIONS = ("laughter", "applause", "cheering", "crowd")
#: The analysis's windows are about this long.
WINDOW_S = 0.975
#: Long clips are cleaned in parts this long, each with RUN_IN_S of sound before it run through first.
CHUNK_S = 30.0
RUN_IN_S = 3.0
#: FFmpeg's de-esser, for speech at the loudness target (it acts on the absolute level). Measured at
#: -14 LUFS: intensity 0.35 takes 2-4 dB off "s" bursts; 0.5 took 6-11 dB and dulled voiced sounds too.
DEESSER = "deesser=i=0.35:m=0.5:f=0.5"
#: The de-esser's level change is kept within this (dB) for very quiet or loud speech.
MAX_GAIN_DB = 40.0


class DenoiseFailed(RuntimeError):
    """The sound could not be cleaned; the clip keeps its own."""


# ------------------------------------------------------------------------------- libDF, in numpy
def norm_alpha(sr: int = SR, hop: int = HOP, tau: float = NORM_TAU_S) -> float:
    """The features' normalisation decay, rounded as libDF rounds it (0.99 here)."""
    exact = math.exp(-(hop / sr) / tau)
    precision, alpha = 3, 1.0
    while alpha >= 1.0:
        alpha = round(exact * 10 ** precision) / 10 ** precision
        precision += 1
    return alpha


def erb_widths(sr: int = SR, fft: int = FFT, bands: int = NB_ERB, min_freqs: int = MIN_NB_ERB_FREQS) -> np.ndarray:
    """How many FFT bins each ERB band holds (libDF's erb_fb)."""
    def to_erb(hz: float) -> float:
        return 9.265 * math.log1p(hz / (24.7 * 9.265))

    def to_hz(erb: float) -> float:
        return 24.7 * 9.265 * (math.exp(erb / 9.265) - 1.0)

    low, high = to_erb(0.0), to_erb(sr // 2)
    step = (high - low) / bands
    widths, previous, over = [0] * bands, 0, 0
    for i in range(1, bands + 1):
        top = round(to_hz(low + i * step) / (sr / fft))
        count = top - previous - over
        if count < min_freqs:
            over, count = min_freqs - count, min_freqs
        else:
            over = 0
        widths[i - 1], previous = count, top
    widths[-1] += 1
    widths[-1] -= max(0, sum(widths) - (fft // 2 + 1))
    return np.array(widths)


ALPHA = norm_alpha()
WIDTHS = erb_widths()
#: The ERB band of each of the FFT's 481 bins.
BAND = np.repeat(np.arange(NB_ERB), WIDTHS)
_N = np.arange(FFT)
#: Vorbis window: sin(pi/2 * sin^2(pi * (n + 0.5) / N)).
WINDOW = np.sin(0.5 * np.pi * np.sin(0.5 * np.pi * (_N + 0.5) / (FFT // 2)) ** 2).astype(np.float32)
WNORM = 1.0 / (FFT ** 2 / (2 * HOP))


def analysis(audio: np.ndarray) -> np.ndarray:
    """libDF's STFT: frame k ends at sample (k + 1) * HOP (zeros before the start), normalised."""
    frames = len(audio) // HOP
    padded = np.concatenate([np.zeros(FFT - HOP, np.float32), audio[: frames * HOP]])
    index = np.arange(frames)[:, None] * HOP + _N[None, :]
    return (np.fft.rfft(padded[index] * WINDOW, axis=1) * WNORM).astype(np.complex64)


def synthesis(spec: np.ndarray) -> np.ndarray:
    """libDF's inverse STFT (overlap-add); analysis then synthesis gives the input back, FFT - HOP later."""
    frames = np.fft.irfft(spec, n=FFT, axis=1).astype(np.float32) * FFT * WINDOW
    count = len(frames)
    out = np.zeros((count + 1) * HOP, np.float32)
    out[: count * HOP] += frames[:, :HOP].reshape(-1)
    out[HOP:] += frames[:, HOP:].reshape(-1)
    return out[: count * HOP]


def features(spec: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The networks' inputs: ERB band energies in dB, mean-normalised (/40), and the lowest 96 bins,
    unit-normalised; both with libDF's starting states."""
    power = np.abs(spec) ** 2
    erb = np.zeros((len(spec), NB_ERB), np.float64)
    np.add.at(erb.T, BAND, power.T)
    erb = (10 * np.log10(erb / WIDTHS + 1e-10)).astype(np.float32)
    state = np.linspace(-60.0, -90.0, NB_ERB).astype(np.float32)
    feat_erb = np.empty_like(erb)
    for t in range(len(erb)):
        state = erb[t] * (1 - ALPHA) + state * ALPHA
        feat_erb[t] = (erb[t] - state) / 40.0
    low = spec[:, :NB_DF]
    magnitude = np.abs(low)
    state = np.linspace(0.001, 0.0001, NB_DF).astype(np.float32)
    feat_spec = np.empty_like(low)
    for t in range(len(low)):
        state = magnitude[t] * (1 - ALPHA) + state * ALPHA
        feat_spec[t] = low[t] / np.sqrt(state)
    return feat_erb, feat_spec


class Denoiser:
    """DeepFilterNet3 on onnxruntime, loaded once from the verified archive."""

    _shared: Denoiser | None = None
    _lock = threading.Lock()

    def __init__(self, archive: Path, threads: int):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = max(1, threads)
        options.inter_op_num_threads = 1
        with tarfile.open(archive, "r:gz") as tar:  # read by exact name: nothing is extracted
            blobs = {key: tar.extractfile(name).read() for key, name in _MEMBERS.items()}
        self.sessions = {key: ort.InferenceSession(blob, options, providers=["CPUExecutionProvider"])
                         for key, blob in blobs.items()}

    @classmethod
    def shared(cls) -> Denoiser:
        from . import cpu, models

        with cls._lock:
            if cls._shared is None:
                cls._shared = cls(models.ensure(MODEL_KEY), cpu.speech_threads("auto"))
            return cls._shared

    def enhance(self, audio: np.ndarray, atten_lim_db: float | None = ATTEN_LIM_DB) -> np.ndarray:
        """One channel of 48 kHz sound, cleaned (DeepFilterNet's offline enhance)."""
        length = len(audio)
        spec = analysis(np.concatenate([audio.astype(np.float32), np.zeros(FFT, np.float32)]))
        frames = len(spec)
        feat_erb, feat_spec = features(spec)
        # The networks look LOOKAHEAD frames ahead: their inputs are moved that much earlier.
        feat_erb = np.concatenate([feat_erb[LOOKAHEAD:], np.zeros((LOOKAHEAD, NB_ERB), np.float32)])
        feat_spec = np.concatenate([feat_spec[LOOKAHEAD:], np.zeros((LOOKAHEAD, NB_DF), np.complex64)])
        e0, e1, e2, e3, emb, c0, _lsnr = self.sessions["enc"].run(None, {
            "feat_erb": feat_erb[None, None].astype(np.float32),
            "feat_spec": np.stack([feat_spec.real, feat_spec.imag])[None].astype(np.float32)})
        mask = self.sessions["erb_dec"].run(None, {"emb": emb, "e3": e3, "e2": e2, "e1": e1, "e0": e0})[0][0, 0]
        coefs = self.sessions["df_dec"].run(None, {"emb": emb, "c0": c0})[0][0].reshape(frames, NB_DF, DF_ORDER, 2)
        coefs = coefs[..., 0] + 1j * coefs[..., 1]
        out = spec * mask[:, BAND]
        # Deep filter: each of the lowest bins from its two frames before, itself and two after.
        before = DF_ORDER - 1 - LOOKAHEAD
        padded = np.concatenate([np.zeros((before, NB_DF), np.complex64), spec[:, :NB_DF],
                                 np.zeros((LOOKAHEAD, NB_DF), np.complex64)])
        filtered = np.zeros((frames, NB_DF), np.complex64)
        for k in range(DF_ORDER):
            filtered += padded[k: k + frames] * coefs[:, :, k]
        out[:, :NB_DF] = filtered
        if atten_lim_db:
            limit = 10 ** (-abs(atten_lim_db) / 20)
            out = out * (1 - limit) + spec * limit
        delay = FFT - HOP
        return synthesis(out.astype(np.complex64))[delay: delay + length]

    def clean(self, audio: np.ndarray, cancelled=None) -> np.ndarray:
        """``enhance`` in parts of CHUNK_S, each run in from RUN_IN_S before it (joined where they meet)."""
        chunk, run_in = int(CHUNK_S * SR), int(RUN_IN_S * SR)
        if len(audio) <= chunk + run_in:
            return self.enhance(audio)
        out = np.empty(len(audio), np.float32)
        for start in range(0, len(audio), chunk):
            if cancelled is not None and cancelled():
                raise vff.Cancelled("Cancelled")
            begin = max(0, start - run_in)
            end = min(len(audio), start + chunk)
            out[start:end] = self.enhance(audio[begin: end + HOP * 4])[start - begin: end - begin]
        return out


# ------------------------------------------------------------------------------- the plan for a clip
@dataclass
class Cleaning:
    """What was decided for one clip's sound."""

    applied: bool
    reason: str | None = None
    #: What the noise remover would take away, against what it keeps (dB): the clip's signal-to-noise.
    snr_db: float | None = None
    #: The cleaned sound (48 kHz WAV), starting where the render's own input starts (stabilize.input_args).
    path: Path | None = None
    seconds: float = 0.0

    def to_dict(self) -> dict:
        return {"applied": self.applied, "reason": self.reason,
                "snr_db": None if self.snr_db is None else round(self.snr_db, 1), "threshold_db": MAX_SNR_DB,
                "method": "DeepFilterNet3" if self.applied else None, "limit_db": ATTEN_LIM_DB if self.applied else None,
                "seconds": round(self.seconds, 1)}


def held_back_by(events: list[dict] | None, start: float, end: float) -> str | None:
    """Why the clip's own sounds must stay (music, laughter, applause), from the video's sound analysis.
    ``None``: the sound was not analysed (the analysis failed), so music can't be told from noise."""
    if events is None:
        return "the sound was not analysed"
    try:
        inside = [e for e in events if start - WINDOW_S < float(e.get("t", -1.0)) < end]
        windows = max(1.0, (end - start) / WINDOW_S)
        music = sum(1 for e in inside if float(e.get("music", 0.0)) >= MUSIC_SCORE)
        if music / windows >= MUSIC_SHARE:
            return f"music in the clip ({min(100, round(100 * music / windows))}% of it)"
        for kind in REACTIONS:
            if any(float(e.get(kind, 0.0)) >= REACTION_SCORE for e in inside):
                return f"{kind} in the clip"
    except (AttributeError, TypeError, ValueError):  # a damaged analysis: music can't be told from noise
        return "the sound analysis could not be read"
    return None


def voice_filter(speech_lufs: float, target_lufs: float) -> str:
    """The de-esser, with the speech brought to ``target_lufs`` for it and back to its own level after (so
    everything after it, the music's balance included, is as before)."""
    gain = max(-MAX_GAIN_DB, min(MAX_GAIN_DB, target_lufs - speech_lufs))
    return f"volume={gain:.2f}dB,{DEESSER},volume={-gain:.2f}dB"


def _read(video: Path, args: list[str], cancelled=None) -> np.ndarray:
    """The clip's sound as the render reads it (``args``: stabilize.input_args), 48 kHz, two channels. Each
    sample sits at its own time (a late start or a gap is filled with silence), so the render can cut the
    cleaned sound at the same times as the video."""
    proc = subprocess.run([vff.ffmpeg_path(), "-hide_banner", "-nostats", "-v", "error", "-nostdin", *args,
                           "-map", "0:a:0", "-vn", "-sn", "-dn", "-af", f"aresample={SR}:async=1:first_pts=0",
                           "-ac", "2", "-f", "f32le", "pipe:1"], capture_output=True, check=False, timeout=600)
    if cancelled is not None and cancelled():
        raise vff.Cancelled("Cancelled")
    if proc.returncode != 0 or not proc.stdout:
        raise DenoiseFailed(f"the sound could not be read: {proc.stderr.decode(errors='replace')[-300:]}")
    return np.frombuffer(proc.stdout, np.float32).reshape(-1, 2).T.copy()


def _write(path: Path, audio: np.ndarray) -> None:
    channels = audio.shape[0]
    raw = np.ascontiguousarray(audio.T).astype(np.float32).tobytes()
    tmp = path.with_suffix(".part.wav")
    proc = subprocess.run([vff.ffmpeg_path(), "-hide_banner", "-nostats", "-v", "error", "-nostdin", "-y", "-f", "f32le",
                           "-ar", str(SR), "-ac", str(channels), "-i", "pipe:0", "-c:a", "pcm_f32le", str(tmp)],
                          input=raw, capture_output=True, check=False)
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise DenoiseFailed(f"the cleaned sound could not be written: {proc.stderr.decode(errors='replace')[-300:]}")
    tmp.replace(path)


def _key(video: Path, args: list[str]) -> str:
    stat = video.stat()
    raw = f"{' '.join(args)}|{stat.st_size}|{stat.st_mtime_ns}|{MODEL_KEY}|{ATTEN_LIM_DB}"
    return hashlib.sha1(raw.encode()).hexdigest()[:20]  # a cache name, not security


def prepare(video: Path, *, clip_start: float, clip_end: float, events: list[dict] | None, work_dir: Path,
            cancelled=None) -> Cleaning:
    """Measure the clip's background noise and, when it has some, get the cleaned sound ready. Never
    raises (but for a cancel): anything that goes wrong means the clip keeps its own sound."""
    from .stabilize import input_args

    started = time.perf_counter()
    try:
        reason = held_back_by(events, clip_start, clip_end)
        if reason:
            return Cleaning(False, reason=reason, seconds=time.perf_counter() - started)
        args = input_args(video, clip_start, clip_end)
        cache = work_dir / "denoise"
        key = _key(video, args)
        done, note = cache / f"{key}.wav", cache / f"{key}.snr"
        if note.exists():
            snr = float(note.read_text(encoding="utf-8").strip())
            if snr >= MAX_SNR_DB:
                return Cleaning(False, reason="clean already", snr_db=snr, seconds=time.perf_counter() - started)
            if done.exists():
                return Cleaning(True, snr_db=snr, path=done, seconds=time.perf_counter() - started)
        audio = _read(video, args, cancelled)
        denoiser = Denoiser.shared()
        mono = np.array_equal(audio[0], audio[1])
        cleaned = [denoiser.clean(audio[0], cancelled)]
        cleaned.append(cleaned[0] if mono else denoiser.clean(audio[1], cancelled))
        out = np.stack(cleaned)
        kept = float(np.sum(out.astype(np.float64) ** 2))
        removed = float(np.sum((audio - out).astype(np.float64) ** 2))
        snr = 10 * math.log10(max(kept, 1e-12) / max(removed, 1e-12))
        cache.mkdir(parents=True, exist_ok=True)
        note.write_text(f"{snr:.3f}", encoding="utf-8")
        if snr >= MAX_SNR_DB:
            return Cleaning(False, reason="clean already", snr_db=snr, seconds=time.perf_counter() - started)
        _write(done, out)
        return Cleaning(True, snr_db=snr, path=done, seconds=time.perf_counter() - started)
    except vff.Cancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - a clip that can't be cleaned keeps its own sound
        log.warning("Cleaning the speech of %s failed (%s); it keeps its own sound", video.name, exc)
        return Cleaning(False, reason=f"failed: {str(exc)[:200]}", seconds=time.perf_counter() - started)
