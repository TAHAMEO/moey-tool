"""Local-first speech recognition with word-level timestamps.

Engine order (first available wins, configurable):

1. **WhisperX** — isolated venv (PyTorch, alignment, optional diarization),
   invoked as a subprocess so its heavy dependencies never enter this process.
2. **faster-whisper** — CTranslate2 Whisper, CPU int8, no PyTorch.
3. **Vosk** — small Kaldi models, CPU only, very light.
4. **Cloud ASR** (OpenAI-compatible ``/audio/transcriptions``) — only when the
   owner allows paid transcription and no local engine is available.

Long media is split into ~5-minute chunks at quiet points; every chunk is a
checkpoint, so a failure re-runs only the chunks that did not finish.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import logging
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

import numpy as np

from ..config import BACKEND_DIR, REPO_DIR, get_settings
from . import ffmpeg_tools

log = logging.getLogger(__name__)

CHUNK_S = 300.0
SEARCH_S = 20.0


class TranscriptionUnavailable(RuntimeError):
    pass


@dataclass
class WordOut:
    text: str
    start: float
    end: float
    conf: float = 1.0

    def to_dict(self) -> dict:
        return {"text": self.text, "start": round(self.start, 3), "end": round(self.end, 3), "conf": round(self.conf, 3)}


# --------------------------------------------------------------------------- engines
class Stopped(Exception):
    """The owner stopped or paused the job while a part was being recognised (see :func:`stop_when`)."""


_stop = threading.local()


@contextlib.contextmanager
def stop_when(check: Callable[[], bool]):
    """Inside it, speech recognition asks ``check()`` as it goes (each half second of audio for Vosk,
    each 30 s window for faster-whisper, each half second of waiting for WhisperX) and raises
    :class:`Stopped` when it says True: Stop and Pause take effect within a second or two instead of
    at the end of the part (which is then recognised again next time)."""
    previous = getattr(_stop, "check", None)
    _stop.check = check
    try:
        yield
    finally:
        _stop.check = previous


def _check_stop() -> None:
    check = getattr(_stop, "check", None)
    if check is not None and check():
        raise Stopped("Speech recognition stopped")


class Engine:
    name = "base"
    quality = 1
    punctuated = False
    languages: tuple[str, ...] = ()

    def availability(self) -> tuple[bool, str]:
        raise NotImplementedError

    def transcribe(self, wav: Path, start_s: float, end_s: float, language: str | None) -> list[WordOut]:
        raise NotImplementedError

    def session(self):
        """Context for transcribing all the parts of one job: an engine that runs in its own process keeps
        that process (and its loaded models) for every part instead of starting it again for each."""
        return contextlib.nullcontext()

    def detect_file_language(self, wav: Path, *, samples: int = 5, sample_s: float = 30.0) -> dict | None:
        """The spoken language of the whole file, or None when this engine can't tell (see
        :meth:`FasterWhisperEngine.detect_file_language`)."""
        return None

    @property
    def model_label(self) -> str:
        return ""


class VoskEngine(Engine):
    name = "vosk"
    quality = 2
    punctuated = False
    languages = ("en",)
    _model = None
    _lock = threading.Lock()

    def _model_dir(self) -> Path | None:
        settings = get_settings()
        if settings.vosk_model_path and (settings.vosk_model_path / "conf" / "model.conf").exists():
            return settings.vosk_model_path
        root = settings.models_dir / "vosk"
        if root.exists():
            for child in sorted(root.iterdir()):
                if (child / "conf" / "model.conf").exists() or (child / "am").exists():
                    return child
        return None

    @property
    def model_label(self) -> str:
        path = self._model_dir()
        return path.name if path else ""

    def availability(self) -> tuple[bool, str]:
        try:
            import vosk  # noqa: F401
        except ImportError:
            return False, "vosk package not installed"
        path = self._model_dir()
        return (True, f"model {path.name}") if path else (False, "no Vosk model in models/vosk")

    def _load(self):
        with VoskEngine._lock:
            if VoskEngine._model is None:
                import vosk

                vosk.SetLogLevel(-1)
                VoskEngine._model = vosk.Model(str(self._model_dir()))
            return VoskEngine._model

    def transcribe(self, wav: Path, start_s: float, end_s: float, language: str | None) -> list[WordOut]:
        import vosk

        model = self._load()
        recognizer = vosk.KaldiRecognizer(model, ffmpeg_tools.ASR_RATE)
        recognizer.SetWords(True)
        samples = ffmpeg_tools.read_wav(wav, start_s, end_s)
        words: list[WordOut] = []
        block = 8000
        data = samples.tobytes()
        step = block * 2
        for offset in range(0, len(data), step):
            _check_stop()
            if recognizer.AcceptWaveform(data[offset:offset + step]):
                words.extend(self._words(json.loads(recognizer.Result()), start_s))
        words.extend(self._words(json.loads(recognizer.FinalResult()), start_s))
        return words

    @staticmethod
    def _words(result: dict, offset: float) -> list[WordOut]:
        return [WordOut(w["word"], offset + float(w["start"]), offset + float(w["end"]), float(w.get("conf", 1.0)))
                for w in result.get("result", []) if w.get("word")]


def speech_threads() -> int:
    """Processor threads for faster-whisper: ``CLIPFORGE_FASTER_WHISPER_CPU_THREADS`` when set, else Settings →
    Clips → "Speech threads" (``auto``: the physical cores less one, media/cpu.py)."""
    from . import cpu

    explicit = get_settings().faster_whisper_cpu_threads
    if explicit:
        return explicit
    choice: str | int = "auto"
    try:
        from ..db.base import session_scope
        from ..services import app_settings

        with session_scope() as db:
            choice = app_settings.get_section(db, "clips").speech_threads
    except Exception as exc:  # noqa: BLE001 - no database here (tests, first start): auto
        log.debug("Speech threads setting unavailable (%s); using automatic", exc)
    return cpu.speech_threads(choice)


#: Windows recognised together by the batched pipeline (faster-whisper's own benchmark uses 8).
BATCH_SIZE = 8


def _batched_speech() -> bool:
    """Settings → Clips → "batched_speech" (default off); off when settings cannot be read (tests, first start).
    Measured with CLIPFORGE's own decoding options in docs/TEST_RESULTS.md (0.7.0)."""
    try:
        from ..db.base import session_scope
        from ..services import app_settings

        with session_scope() as db:
            return bool(app_settings.get_section(db, "clips").batched_speech)
    except Exception:  # noqa: BLE001 - no database here: the default
        return False


def language_model_choice(language: str | None) -> str | None:
    """(0.8) The speech model Settings → Clips choose for ``language`` (only Urdu has one): its name, or
    None for the standard model. The default when settings cannot be read (tests, first start)."""
    from . import models as model_files

    size = next((name for name, entry in model_files.CONVERTED_WHISPER.items()
                 if entry["language"] == (language or "")), None)
    if size is None:
        return None
    try:
        from ..db.base import session_scope
        from ..services import app_settings

        with session_scope() as db:
            choice = app_settings.get_section(db, "clips").urdu_speech_model
    except Exception:  # noqa: BLE001 - no database here: the default
        from ..services.app_settings import ClipSettings

        choice = ClipSettings().urdu_speech_model
    return size if choice == size else None


class FasterWhisperEngine(Engine):
    """CTranslate2 Whisper. Uses the best installed model of the chain preferred → fallback →
    anything else installed (see ``models.whisper_chain``), with decoding tuned for noisy audio:
    no conditioning on its own previous text (stops repetition loops), silence-hallucination
    guard, temperature fallback, and a per-window disfluency hint so fillers are kept."""

    name = "faster_whisper"
    quality = 3
    punctuated = True
    languages = ("*",)
    _models: ClassVar[dict[str, object]] = {}  # shared across instances: one loaded model per size
    _lock = threading.Lock()
    #: Language detected by the last ``transcribe`` call with language "auto" (per chunk).
    last_detection: ClassVar[dict] = {}

    #: The language the next parts are in (``use_language``) and a model kept for a transcript begun with it.
    _language: str | None = None
    _pinned: str | None = None

    @property
    def model_label(self) -> str:
        return (self._pinned or self.language_model(self._language) or self.chosen_model()
                or get_settings().faster_whisper_model)

    def language_model(self, language: str | None) -> str | None:
        """The model made for ``language`` when Settings choose it and it is installed, else None."""
        size = language_model_choice(language)
        return size if size and self._model_ref(size) else None

    def language_model_missing(self, language: str | None) -> str | None:
        """The model Settings choose for ``language`` when it is not installed yet (to download), else None."""
        size = language_model_choice(language)
        return size if size and not self._model_ref(size) else None

    def label_for(self, language: str | None) -> str:
        """The model a transcript in ``language`` is made with now."""
        return self.language_model(language) or self.chosen_model() or get_settings().faster_whisper_model

    def labels(self) -> set[str]:
        """Every model this engine may make a transcript with (the general one and the language ones)."""
        from . import models as model_files

        return {self.chosen_model() or get_settings().faster_whisper_model,
                *(size for size in model_files.CONVERTED_WHISPER if self._model_ref(size))}

    def for_job(self) -> FasterWhisperEngine:
        """A copy for one transcription (the engines are shared; loaded models stay shared)."""
        import copy

        job = copy.copy(self)
        job._language = job._pinned = None
        return job

    def use_language(self, language: str | None) -> None:
        """The parts to come are in ``language`` (asked, or detected once for the file): its own model is used."""
        self._language = language if language and language != "auto" else None

    def pin(self, size: str | None) -> None:
        """Carry on with ``size`` (a paused transcript begun with it), when it is still installed."""
        self._pinned = size if size and self._model_ref(size) else None

    def detect_file_language(self, wav: Path, *, samples: int = 5, sample_s: float = 30.0) -> dict | None:
        """Detect the language once for the whole file (0.8): ``samples`` stretches of ``sample_s`` spread
        evenly over it (the speech in each, without silence), their language probabilities averaged.
        One stretch, as before, could be the intro music or a guest's English sentence in an Urdu talk.
        Returns ``{"language", "probability", "samples": [{"at", "language", "probability"}]}``, or None
        when no stretch had speech."""
        model_ref = self._local_model()
        if model_ref is None:
            return None
        duration = ffmpeg_tools.wav_duration(wav)
        if duration <= 0:
            return None
        model = self._load(model_ref)
        count = max(1, min(samples, int(duration // max(1.0, sample_s)) or 1))
        totals: dict[str, float] = {}
        used: list[dict] = []
        for k in range(count):
            _check_stop()
            centre = duration * (k + 0.5) / count
            start = max(0.0, min(duration - sample_s, centre - sample_s / 2))
            audio = ffmpeg_tools.read_wav(wav, start, min(duration, start + sample_s)).astype(np.float32) / 32768.0
            if audio.size < ffmpeg_tools.ASR_RATE:
                continue
            try:
                language, probability, every = model.detect_language(audio, vad_filter=True)
            except Exception as exc:  # noqa: BLE001 - no speech in this stretch (nothing to join), a bad read
                log.debug("Language sample at %.0f s skipped: %s", start, exc)
                continue
            if not every:
                continue
            used.append({"at": round(start, 1), "language": language, "probability": round(float(probability), 3)})
            for code, value in every:
                totals[code] = totals.get(code, 0.0) + float(value)
        if not used:
            return None
        best = max(totals, key=totals.get)
        return {"language": best, "probability": round(totals[best] / len(used), 3), "samples": used}

    @staticmethod
    def _model_ref(size: str) -> str | None:
        from . import models as model_files

        local = model_files.faster_whisper_dir(size)
        if (local / "model.bin").exists():
            return str(local)
        repo = model_files.whisper_hf_repo(size)
        if repo:
            hub = Path.home() / ".cache" / "huggingface" / "hub"
            if any(hub.glob(f"models--{repo.replace('/', '--')}/snapshots/*/model.bin")):
                return size
        return None

    def chosen_model(self) -> str | None:
        """The first model of the chain that is installed."""
        from . import models as model_files

        for size in model_files.whisper_chain():
            if self._model_ref(size):
                return size
        return None

    def _local_model(self) -> str | None:
        size = self.chosen_model()
        return self._model_ref(size) if size else None

    def availability(self) -> tuple[bool, str]:
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            return False, "faster-whisper not installed"
        settings = get_settings()
        size = self.chosen_model()
        if size == settings.faster_whisper_model:
            return True, f"model {size}"
        if size:
            return True, (f"model {size} (the preferred {settings.faster_whisper_model} is not installed: run "
                          f"`clipforge download-models --faster-whisper`)")
        return False, ("model not downloaded (run `clipforge download-models --faster-whisper`; "
                       "needs access to huggingface.co)")

    @staticmethod
    def device() -> tuple[str, str]:
        """(device, compute type) for the next model load.

        ``CLIPFORGE_FASTER_WHISPER_DEVICE`` "auto" (the default): an NVIDIA card when Settings →
        Clips → "Use the graphics card" is on and CUDA works, else the processor. "cpu" and "cuda"
        force one. On the card the processor's ``int8`` becomes ``int8_float16`` (same model, faster)."""
        from . import hardware

        settings = get_settings()
        wanted = (settings.faster_whisper_device or "cpu").lower()
        compute = settings.faster_whisper_compute_type
        if wanted == "auto":
            wanted = "cuda" if hardware.gpu_allowed() and hardware.cuda_available()[0] else "cpu"
        elif wanted == "cuda" and hardware.cuda_failed():
            wanted = "cpu"  # failed on the card earlier in this run: don't try again
        if wanted == "cuda":
            return "cuda", ("int8_float16" if compute == "int8" else compute)
        return "cpu", ("int8" if compute in ("float16", "int8_float16", "bfloat16", "int8_bfloat16") else compute)

    def _load(self, model_ref: str, device: tuple[str, str] | None = None):
        device_name, compute = device or self.device()
        threads = speech_threads() if device_name == "cpu" else 0
        with FasterWhisperEngine._lock:
            key = f"{model_ref}|{device_name}"
            model = FasterWhisperEngine._models.get(key)
            if model is not None and device_name == "cpu" and getattr(model, "_clipforge_threads", threads) != threads:
                model = None  # Settings → Clips → Speech threads changed: load it again with the new count
            if model is None:
                from faster_whisper import WhisperModel

                model = FasterWhisperEngine._models[key] = WhisperModel(
                    model_ref, device=device_name, compute_type=compute, cpu_threads=threads)
                model._clipforge_threads = threads
                if device_name == "cpu":
                    log.info("Speech model %s on the processor with %d threads", model_ref, threads)
            return model

    def decode_options(self, language: str | None) -> dict:
        """faster-whisper ``transcribe`` keyword arguments (also used by tests)."""
        from . import speech

        settings = get_settings()
        options: dict = {
            "language": language,
            "task": "transcribe",  # never translate: captions must match what was said
            "word_timestamps": True,
            "vad_filter": True,
            "vad_parameters": {"min_silence_duration_ms": settings.asr_vad_min_silence_ms, "speech_pad_ms": 200},
            "beam_size": settings.faster_whisper_beam_size,
            "condition_on_previous_text": settings.asr_condition_on_previous_text,
            "temperature": (0.0, 0.2, 0.4, 0.6, 0.8, 1.0),
            "compression_ratio_threshold": 2.4,
            "log_prob_threshold": -1.0,
            "no_speech_threshold": 0.6,
            # Skip silent stretches longer than 2 s around a suspected hallucination.
            "hallucination_silence_threshold": 2.0,
            "multilingual": settings.asr_multilingual,
        }
        hint = speech.decoding_hints(language) if settings.asr_keep_fillers else None
        if hint:
            options["hotwords"] = hint  # applied to every 30 s window (initial_prompt only to the first)
        return options

    def transcribe(self, wav: Path, start_s: float, end_s: float, language: str | None) -> list[WordOut]:
        size = self._pinned or self.language_model(language)
        model_ref = self._model_ref(size) if size else self._local_model()
        if model_ref is None:
            raise TranscriptionUnavailable("faster-whisper model not available")
        audio = ffmpeg_tools.read_wav(wav, start_s, end_s).astype(np.float32) / 32768.0
        device, compute = self.device()
        if device == "cuda":
            from . import hardware

            hardware.speech_on_gpu_works(model_ref, compute)  # tested once in a separate process
        if self.device()[0] != "cuda":
            return self._transcribe(self._load(model_ref), audio, start_s, language)
        try:
            return self._transcribe(self._load(model_ref), audio, start_s, language)
        except Stopped:
            raise
        except Exception as exc:  # noqa: BLE001 - missing CUDA libraries, out of memory…: use the processor
            from . import hardware

            hardware.speech_on_gpu_failed(f"{type(exc).__name__}: {exc}")
            with FasterWhisperEngine._lock:
                FasterWhisperEngine._models.pop(f"{model_ref}|cuda", None)  # free the card's memory
            return self._transcribe(self._load(model_ref), audio, start_s, language)  # now on the processor

    @staticmethod
    def _pipeline(model):
        """faster-whisper's batched pipeline around an already loaded model (shares its memory, and is
        kept on the model, so freeing the model frees it too)."""
        from faster_whisper import BatchedInferencePipeline

        with FasterWhisperEngine._lock:
            pipeline = getattr(model, "_clipforge_batched", None)
            if pipeline is None:
                pipeline = BatchedInferencePipeline(model=model)
                model._clipforge_batched = pipeline
            return pipeline

    def _transcribe(self, model, audio, start_s: float, language: str | None) -> list[WordOut]:
        lang = language if language and language != "auto" else None
        if lang is None and audio.size >= ffmpeg_tools.ASR_RATE:
            # Detect first, so the disfluency hint matches the language (an English hint would
            # pull an Urdu recording towards English).
            detected, probability, _all = model.detect_language(audio, vad_filter=True)
            FasterWhisperEngine.last_detection = {"language": detected, "probability": round(float(probability), 3)}
            lang = detected if probability >= 0.5 else None
        options = self.decode_options(lang)
        segments = None
        if _batched_speech():
            try:  # Settings → Clips → batched speech (0.7.0): several 30 s windows at once
                segments = []
                for segment in self._pipeline(model).transcribe(audio, batch_size=BATCH_SIZE, **options)[0]:
                    _check_stop()
                    segments.append(segment)
            except Stopped:
                raise
            except Exception as exc:  # noqa: BLE001 - out of memory, an old faster-whisper…: one by one instead
                log.warning("Batched speech recognition failed (%s); recognising one part after another",
                            f"{type(exc).__name__}: {exc}"[:300])
                segments = None
        if segments is None:
            segments, _info = model.transcribe(audio, **options)
        words: list[WordOut] = []
        for segment in segments:  # recognised one 30 s window at a time, as they are asked for
            _check_stop()
            for w in segment.words or []:
                text = w.word.strip()
                if text:
                    words.append(WordOut(text, start_s + w.start, start_s + w.end, float(w.probability)))
        return words


class WhisperXEngine(Engine):
    """Runs ``workers/whisperx/transcribe.py`` in its own virtual environment."""

    name = "whisperx"
    quality = 3
    punctuated = True
    languages = ("*",)

    @property
    def model_label(self) -> str:
        return get_settings().faster_whisper_model

    def _script(self) -> Path:
        for base in (REPO_DIR, BACKEND_DIR.parent, Path("/app")):
            candidate = base / "workers" / "whisperx" / "transcribe.py"
            if candidate.exists():
                return candidate
        return REPO_DIR / "workers" / "whisperx" / "transcribe.py"

    def availability(self) -> tuple[bool, str]:
        python = get_settings().whisperx_python
        if not python or not Path(python).exists():
            return False, "isolated WhisperX environment not configured (CLIPFORGE_WHISPERX_PYTHON)"
        try:
            proc = subprocess.run([str(python), str(self._script()), "--check", "--model", self.model_label,
                                   "--models-dir", str(get_settings().models_dir)],
                                  check=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, f"WhisperX check failed: {exc}"
        if proc.returncode == 0:
            return True, proc.stdout.strip()[:200] or "ready"
        return False, (proc.stdout + proc.stderr).strip().splitlines()[-1][:300] if (proc.stdout + proc.stderr).strip() else "not ready"

    def __init__(self) -> None:
        self._local = threading.local()  # the running server of this thread's job (session())

    @contextlib.contextmanager
    def session(self):
        """One WhisperX process for every part of a job (``transcribe.py --serve``): the speech and
        alignment models and the audio load once instead of once per part (0.8)."""
        if getattr(self._local, "server", None) is not None:
            yield  # already inside a session on this thread
            return
        server = _WhisperXServer([str(get_settings().whisperx_python), str(self._script()), "--serve",
                                  "--model", self.model_label, "--models-dir", str(get_settings().models_dir)])
        self._local.server = server
        try:
            yield
        finally:
            self._local.server = None
            server.close()

    def transcribe(self, wav: Path, start_s: float, end_s: float, language: str | None) -> list[WordOut]:
        out_path = wav.parent / f"whisperx_{int(start_s)}_{int(end_s)}.json"
        timeout = max(600, int((end_s - start_s) * 6))
        server = getattr(self._local, "server", None)
        if server is not None:
            server.ask({"wav": str(wav), "start": start_s, "end": end_s, "language": language or "auto",
                        "out": str(out_path)}, timeout=timeout)
        else:  # a single part: the process (and its models) for this part only, as before 0.8
            python = get_settings().whisperx_python
            proc = subprocess.run([str(python), str(self._script()), "--wav", str(wav), "--start", str(start_s),
                                   "--end", str(end_s), "--language", language or "auto", "--model", self.model_label,
                                   "--models-dir", str(get_settings().models_dir), "--out", str(out_path)],
                                  check=False, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=timeout)
            if proc.returncode != 0:
                raise TranscriptionUnavailable(f"WhisperX failed: {(proc.stderr or proc.stdout)[-500:]}")
        data = json.loads(out_path.read_text(encoding="utf-8"))
        out_path.unlink(missing_ok=True)
        return [WordOut(w["text"], start_s + w["start"], start_s + w["end"], w.get("conf", 1.0)) for w in data["words"]]


class _WhisperXServer:
    """``transcribe.py --serve`` running for one job: requests go in on stdin, one answer line each comes
    back on stdout (marked, so anything else the libraries print there is ignored)."""

    REPLY = "CLIPFORGE-REPLY "

    def __init__(self, command: list[str]):
        import queue as queue_module
        import tempfile

        # Kept open for the whole job and closed in close(): the server's messages, read when it fails.
        self._errors = tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace")  # noqa: SIM115
        self._proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._errors,
                                      text=True, encoding="utf-8", errors="replace", bufsize=1)
        self._replies: queue_module.Queue[str | None] = queue_module.Queue()
        threading.Thread(target=self._read, daemon=True, name="whisperx-replies").start()

    def _read(self) -> None:
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            if line.startswith(self.REPLY):
                self._replies.put(line[len(self.REPLY):])
        self._replies.put(None)  # the process ended

    def _stderr_tail(self) -> str:
        try:
            self._errors.seek(0)
            return self._errors.read()[-500:]
        except (OSError, ValueError):
            return ""

    def ask(self, request: dict, *, timeout: float) -> None:
        import queue as queue_module

        try:
            assert self._proc.stdin is not None
            self._proc.stdin.write(json.dumps(request) + "\n")
            self._proc.stdin.flush()
        except (OSError, ValueError) as exc:
            raise TranscriptionUnavailable(f"WhisperX stopped: {self._stderr_tail() or exc}") from exc
        deadline = time.monotonic() + timeout
        while True:
            try:
                line = self._replies.get(timeout=0.5)
                break
            except queue_module.Empty as exc:
                try:
                    _check_stop()
                except Stopped:
                    self._proc.kill()  # the part is recognised again next time
                    raise
                if time.monotonic() > deadline:
                    self._proc.kill()
                    raise TranscriptionUnavailable(f"WhisperX took longer than {timeout:.0f} s for one part") from exc
        if line is None:
            raise TranscriptionUnavailable(f"WhisperX failed: {self._stderr_tail() or 'the process ended'}")
        reply = json.loads(line)
        if not reply.get("ok"):
            raise TranscriptionUnavailable(f"WhisperX failed: {reply.get('error', 'unknown error')}")

    def close(self) -> None:
        try:
            if self._proc.stdin is not None:
                self._proc.stdin.close()  # the end of the requests: the server exits by itself
            self._proc.wait(timeout=30)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            self._proc.kill()
            self._proc.wait()
        finally:
            self._errors.close()


ENGINES: dict[str, Engine] = {"whisperx": WhisperXEngine(), "faster_whisper": FasterWhisperEngine(), "vosk": VoskEngine()}
ORDER = ("whisperx", "faster_whisper", "vosk")


def release_models() -> None:
    """Free the speech models loaded in this process (the large Vosk model alone holds about
    5.5 GB) so rendering, which runs in the same media worker, has the memory it needs."""
    import gc

    with VoskEngine._lock:
        VoskEngine._model = None
    with FasterWhisperEngine._lock:
        FasterWhisperEngine._models.clear()
    gc.collect()


def engines_status() -> list[dict]:
    statuses = []
    for name in ORDER:
        ok, reason = ENGINES[name].availability()
        statuses.append({"engine": name, "available": ok, "detail": reason, "quality": ENGINES[name].quality,
                         "punctuated": ENGINES[name].punctuated})
    return statuses


def select_engine(language: str | None, preference: str = "auto") -> Engine:
    names = [preference] if preference != "auto" and preference in ENGINES else list(ORDER)
    reasons = []
    for name in names:
        engine = ENGINES[name]
        ok, reason = engine.availability()
        if ok and (engine.languages == ("*",) or not language or language in engine.languages or language == "auto"):
            return engine
        reasons.append(f"{name}: {reason if not ok else 'language ' + str(language) + ' not supported'}")
    raise TranscriptionUnavailable("No local transcription engine is available (" + "; ".join(reasons) + ")")


# --------------------------------------------------------------------- chunking
def plan_chunks(wav: Path, *, chunk_s: float | None = None, search_s: float | None = None) -> list[tuple[float, float]]:
    """Split long audio near the quietest point around each nominal boundary."""
    chunk_s = chunk_s or CHUNK_S
    search_s = search_s or SEARCH_S
    duration = ffmpeg_tools.wav_duration(wav)
    if duration <= chunk_s * 1.2:
        return [(0.0, round(duration, 3))]
    levels = ffmpeg_tools.loudness_curve(wav, 0.25)
    bounds = [0.0]
    target = chunk_s
    while target < duration - chunk_s * 0.3:
        lo, hi = int((target - search_s) / 0.25), int((target + search_s) / 0.25)
        window = levels[max(lo, 0):min(hi, len(levels))]
        cut = (max(lo, 0) + int(np.argmin(window))) * 0.25 if window else target
        bounds.append(round(cut + 0.125, 3))
        target = cut + chunk_s
    bounds.append(round(duration, 3))
    return list(itertools.pairwise(bounds))


# ------------------------------------------------------------- punctuation
_QUESTION_START = re.compile(r"^(what|why|how|when|where|who|which|do|does|did|is|are|was|were|can|could|would|should|will|have|has|isn't|aren't|don't|didn't)$")
_PROPER = {"i": "I", "i'm": "I'm", "i've": "I've", "i'll": "I'll", "i'd": "I'd", "youtube": "YouTube", "instagram": "Instagram",
           "monday": "Monday", "tuesday": "Tuesday", "wednesday": "Wednesday", "thursday": "Thursday", "friday": "Friday",
           "saturday": "Saturday", "sunday": "Sunday", "january": "January", "america": "America", "google": "Google",
           "ai": "AI", "tv": "TV", "ok": "OK"}


def restore_punctuation(words: list[dict], *, long_pause: float = 0.6, short_pause: float = 0.35) -> list[dict]:
    """Sentence boundaries and casing for engines that output bare lowercase words.

    Boundaries come from pauses (the strongest prosodic cue available without a
    punctuation model); sentences that open with an interrogative get "?".
    """
    if not words:
        return words
    out = [dict(w) for w in words]
    sentence_start = 0
    for i, word in enumerate(out):
        token = word["text"].strip()
        word["text"] = _PROPER.get(token.lower(), token)
        is_last = i == len(out) - 1
        gap = (out[i + 1]["start"] - word["end"]) if not is_last else 99.0
        length = i - sentence_start + 1
        boundary = gap >= long_pause or (gap >= short_pause and length >= 8) or length >= 40 or is_last
        if boundary:
            first = out[sentence_start]
            first["text"] = first["text"][:1].upper() + first["text"][1:]
            mark = "?" if _QUESTION_START.match(out[sentence_start]["text"].lower()) else "."
            if not re.search(r"[.!?…]$", word["text"]):
                word["text"] += mark
            sentence_start = i + 1
        elif gap >= 0.25 and length >= 6 and not re.search(r"[,.!?]$", word["text"]):
            word["text"] += ","
    return out


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None
