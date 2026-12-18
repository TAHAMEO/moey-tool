"""Use the graphics card when it really works — never required, never trusted blindly.

**Video.** A Short is encoded on the graphics card (NVIDIA NVENC, Intel Quick Sync or AMD AMF)
only after a real test encode with exactly the settings a render uses has worked on this PC. If a
render on the card still fails, it is redone on the processor at once and the card is not used
again until CLIPFORGE restarts. Without a working card, the processor encodes with x264 — the
"faster" preset for Shorts (measured on a 20 s 1080x1920 clip with motion and light grain: about
15% less encoding time than "medium", SSIM 0.9614 vs 0.9619, file 3% larger; see docs/TEST_RESULTS.md).

**Speech.** faster-whisper runs on an NVIDIA card (CUDA) when one is found and its libraries
load; otherwise — or if anything goes wrong on the card — on the processor, as before.

Settings → Clips → "Use the graphics card" turns both off.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

from ..vendor.autoclip import ffmpeg as vff

log = logging.getLogger(__name__)

#: How long a test encode may take before the card counts as not working.
PROBE_TIMEOUT_S = 25.0


@dataclass(frozen=True)
class Encoder:
    name: str           # FFmpeg encoder
    label: str          # what the owner sees
    pix_fmt: str        # pixel format the encoder takes from system memory
    quality: tuple[str, ...]  # rate control for a quality close to x264 CRF 20 (Shorts)
    mezzanine: tuple[str, ...]  # …and close to CRF 18 (the edit copy every Short is cut from)

    def args(self, kind: str) -> list[str]:
        return ["-c:v", self.name, *(self.mezzanine if kind == "mezzanine" else self.quality), "-pix_fmt", self.pix_fmt]


#: In order of preference. Each is tried with a real encode before it is used.
HARDWARE: tuple[Encoder, ...] = (
    Encoder("h264_nvenc", "NVIDIA graphics card (NVENC)", "yuv420p",
            ("-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", "21", "-b:v", "0", "-profile:v", "high"),
            ("-preset", "p4", "-rc", "vbr", "-cq", "18", "-b:v", "0", "-profile:v", "high")),
    Encoder("h264_qsv", "Intel graphics (Quick Sync)", "nv12",
            ("-preset", "slow", "-global_quality", "21", "-profile:v", "high"),
            ("-preset", "medium", "-global_quality", "18", "-profile:v", "high")),
    Encoder("h264_amf", "AMD graphics card (AMF)", "nv12",
            ("-quality", "quality", "-rc", "cqp", "-qp_i", "20", "-qp_p", "22", "-qp_b", "24", "-profile:v", "high"),
            ("-quality", "balanced", "-rc", "cqp", "-qp_i", "17", "-qp_p", "19", "-qp_b", "21", "-profile:v", "high")),
)

#: The processor (libx264): always works.
CPU_SHORT = ["-c:v", "libx264", "-preset", "faster", "-crf", "20", "-profile:v", "high", "-pix_fmt", "yuv420p"]
CPU_MEZZANINE = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
#: Shorts with Settings → Clips → Shorts quality "best" (0.7.0): measured on a 1080p clip, 44% less
#: distortion (1 − SSIM) than the edit copy + "faster" path before 0.7.0, 25% larger files, and with
#: the original picture kept still 16% faster in total (docs/TEST_RESULTS.md).
CPU_SHORT_BEST = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high", "-pix_fmt", "yuv420p"]


def cpu_args(kind: str) -> list[str]:
    """The processor's encoder arguments for a kind of encode (public: the words-behind pass matches them)."""
    return _cpu(kind)


def _cpu(kind: str) -> list[str]:
    """The processor's encoder arguments for a kind of encode ("short", "short_best", "mezzanine")."""
    return list({"mezzanine": CPU_MEZZANINE, "short_best": CPU_SHORT_BEST}.get(kind, CPU_SHORT))


@dataclass
class _State:
    probed: bool = False
    encoder: Encoder | None = None
    tried: dict[str, str] = field(default_factory=dict)  # encoder -> "ok" or why it doesn't work
    broken: set[str] = field(default_factory=set)        # failed in a real render since start-up
    cuda: bool | None = None
    cuda_detail: str = ""
    cuda_failed: bool = False  # speech failed on the card since start-up
    speech_probe: dict[str, bool] = field(default_factory=dict)  # model -> the card passed the speech test


_state = _State()
_lock = threading.Lock()
_enabled_cache: tuple[float, bool] = (0.0, True)


def gpu_allowed() -> bool:
    """Settings → Clips → "Use the graphics card" (re-read at most every 30 s)."""
    global _enabled_cache
    now = time.monotonic()
    if now - _enabled_cache[0] < 30:
        return _enabled_cache[1]
    try:
        from ..db.base import session_scope
        from ..services import app_settings

        with session_scope() as db:
            allowed = bool(app_settings.get_section(db, "clips").use_gpu)
    except Exception as exc:  # noqa: BLE001 - no settings (tests, first start): the default
        log.debug("Could not read the graphics-card setting: %s", exc)
        allowed = True
    _enabled_cache = (now, allowed)
    return allowed


def _test_encode(encoder: Encoder) -> str:
    """Encode one second of a Short-sized picture with the render's own settings: "ok" or the reason."""
    deadline = time.monotonic() + PROBE_TIMEOUT_S
    try:
        vff.run(["-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30", "-t", "1", *encoder.args("short"),
                 "-g", "60", "-an", "-f", "null", "-"], cancelled=lambda: time.monotonic() > deadline)
        return "ok"
    except vff.Cancelled:
        return f"no answer within {PROBE_TIMEOUT_S:.0f} s"
    except vff.FFmpegError as exc:
        return _reason(str(exc), encoder.name)
    except Exception as exc:  # noqa: BLE001 - any problem means: don't use it
        return str(exc)[:200]


def _reason(stderr: str, encoder: str) -> str:
    """The line of FFmpeg's output that says why an encoder can't be used (e.g. "Cannot load nvcuda.dll")."""
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    for line in lines:  # the encoder's own complaint first
        if f"[{encoder} @" in line:
            return line.split("]", 1)[-1].strip()[:200]
    for line in lines:
        if any(k in line for k in ("Unknown encoder", "Option not found", "Error splitting", "Invalid argument")):
            return line[:200]
    return (lines[-1] if lines else "failed")[:200]


def video_encoder() -> Encoder | None:
    """The graphics-card encoder to use, or None for the processor."""
    if not gpu_allowed():
        return None
    with _lock:
        if not _state.probed:
            for encoder in HARDWARE:
                result = _test_encode(encoder)
                _state.tried[encoder.name] = result
                if result == "ok":
                    _state.encoder = encoder
                    break
            _state.probed = True
            if _state.encoder:
                log.info("Encoding Shorts on the %s", _state.encoder.label)
            else:
                log.info("No graphics-card encoder works here (%s); encoding on the processor",
                         "; ".join(f"{k}: {v}" for k, v in _state.tried.items()))
        encoder = _state.encoder
        return encoder if encoder and encoder.name not in _state.broken else None


def encode_args(kind: str = "short") -> tuple[list[str], Encoder | None]:
    """Video encoder arguments for a Short (``kind="short"``) or the edit copy (``"mezzanine"``),
    and the graphics-card encoder they use (None: the processor)."""
    encoder = video_encoder()
    if encoder:
        return encoder.args(kind), encoder
    return _cpu(kind), None


def mark_broken(encoder: Encoder, reason: str) -> None:
    """A real encode failed on the card: use the processor from now on (until CLIPFORGE restarts)."""
    with _lock:
        _state.broken.add(encoder.name)
        _state.tried[encoder.name] = f"failed in a render: {reason[:200]}"
    log.warning("The %s failed while encoding (%s); using the processor from now on", encoder.label, reason[:300])


def run_encode(build, *, run, **kwargs) -> Encoder | None:
    """Run an FFmpeg encode built by ``build(video_args)``, on the graphics card when it works.

    If the card fails, the same encode is run again on the processor; only when that works is the
    card blamed (and not used again until CLIPFORGE restarts). Returns the card's encoder, or None
    when the processor did the work. Cancelling is never retried."""
    from .ffmpeg_tools import MediaError

    kind = kwargs.pop("kind", "short")
    args, encoder = encode_args(kind)
    cpu = _cpu(kind)
    if encoder is None:
        run(build(cpu), **kwargs)
        return None
    try:
        run(build(args), **kwargs)
        return encoder
    except MediaError as exc:
        error = str(exc)
        log.info("Encoding on the %s failed; trying the processor", encoder.label)
    run(build(cpu), **kwargs)  # if this fails too, the card was not the problem: its error is raised
    mark_broken(encoder, error)
    return None


# ----------------------------------------------------------------------------- speech
#: How long loading the speech model on the card and recognising one second may take in the test.
SPEECH_PROBE_TIMEOUT_S = 240.0
#: Runs in a separate Python process (one line: a safe command line on every system).
_SPEECH_PROBE = ("import sys, numpy as np; from faster_whisper import WhisperModel; "
                 "m = WhisperModel(sys.argv[1], device='cuda', compute_type=sys.argv[2]); "
                 "s, _ = m.transcribe(np.zeros(16000, dtype=np.float32), language='en', beam_size=1, vad_filter=False); "
                 "list(s)")


def _run_speech_probe(model_ref: str, compute: str) -> tuple[bool, str]:
    import subprocess
    import sys

    try:
        proc = subprocess.run([sys.executable, "-c", _SPEECH_PROBE, model_ref, compute], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=SPEECH_PROBE_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        return False, f"no answer within {SPEECH_PROBE_TIMEOUT_S:.0f} s"
    except OSError as exc:
        return False, str(exc)[:200]
    if proc.returncode == 0:
        return True, "ok"
    lines = [line.strip() for line in (proc.stderr + proc.stdout).splitlines() if line.strip()]
    return False, (lines[-1] if lines else f"stopped with exit code {proc.returncode}")[:200]


def speech_on_gpu_works(model_ref: str, compute: str) -> bool:
    """Load the speech model on the card and recognise one second of silence, once per model, in a
    separate process: a missing NVIDIA library (cuDNN, cuBLAS) can end the whole process instead of
    raising an error, and that must never take a worker down. A failure moves speech to the processor
    until CLIPFORGE restarts."""
    with _lock:
        known = _state.speech_probe.get(model_ref)
    if known is not None:
        return known
    ok, reason = _run_speech_probe(model_ref, compute)
    with _lock:
        _state.speech_probe[model_ref] = ok
    if ok:
        log.info("Speech recognition runs on the NVIDIA graphics card")
    else:
        speech_on_gpu_failed(f"the test on the card failed: {reason}")
    return ok


def cuda_failed() -> bool:
    return _state.cuda_failed


def cuda_available() -> tuple[bool, str]:
    """Is there an NVIDIA card faster-whisper can use? (Checked once.)"""
    with _lock:
        if _state.cuda is None:
            try:
                import ctranslate2

                count = int(ctranslate2.get_cuda_device_count())
                _state.cuda = count > 0
                _state.cuda_detail = f"{count} NVIDIA card(s) found" if count else "no NVIDIA card found"
            except Exception as exc:  # noqa: BLE001 - no CUDA support at all
                _state.cuda, _state.cuda_detail = False, f"CUDA not available ({str(exc)[:120]})"
        return bool(_state.cuda), _state.cuda_detail


def speech_on_gpu_failed(reason: str) -> None:
    """Speech recognition failed on the card: use the processor from now on (until CLIPFORGE restarts)."""
    with _lock:
        _state.cuda, _state.cuda_failed = False, True
        _state.cuda_detail = f"the graphics card failed for speech: {reason[:200]}"
    log.warning("Speech recognition failed on the graphics card (%s); using the processor from now on", reason[:300])


def status() -> dict:
    """For Settings and the error report: what is used, and why."""
    from .transcription import FasterWhisperEngine

    global _enabled_cache
    _enabled_cache = (0.0, True)  # read the setting now (it may have just been changed)
    encoder = video_encoder()
    _cuda, cuda_detail = cuda_available()
    speech_device = FasterWhisperEngine.device()[0]
    return {
        "allowed": gpu_allowed(),
        "video": {"device": "gpu" if encoder else "cpu",
                  "label": encoder.label if encoder else "Processor (x264)",
                  "tried": dict(_state.tried)},
        "speech": {"device": "gpu" if speech_device == "cuda" else "cpu",
                   "label": "NVIDIA graphics card (CUDA)" if speech_device == "cuda" else "Processor",
                   "detail": cuda_detail},
        # 0.7.60: this PC and how the work is sized to it (media/machine.py)
        "machine": _machine(),
    }


def _machine() -> dict:
    from . import machine

    m = machine.profile()
    return {**m.to_dict(), "summary": m.summary()}


def reset_for_tests() -> None:
    global _state, _enabled_cache
    with _lock:
        _state = _State()
    _enabled_cache = (0.0, True)
