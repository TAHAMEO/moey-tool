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

import itertools
import json
import logging
import re
import subprocess
import threading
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


#: 0.9.0: names from the owner's word list, given to the speech model as a hint (set by the job before it starts).
_listen_for = ""


def listen_for(names: str) -> None:
    global _listen_for
    _listen_for = names.strip()


@dataclass
class WordOut:
    text: str
    start: float
    end: float
    conf: float = 1.0

    def to_dict(self) -> dict:
        return {"text": self.text, "start": round(self.start, 3), "end": round(self.end, 3), "conf": round(self.conf, 3)}


# --------------------------------------------------------------------------- engines
class Engine:
    name = "base"
    quality = 1
    punctuated = False
    languages: tuple[str, ...] = ()

    def availability(self) -> tuple[bool, str]:
        raise NotImplementedError

    def transcribe(self, wav: Path, start_s: float, end_s: float, language: str | None) -> list[WordOut]:
        raise NotImplementedError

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
            if recognizer.AcceptWaveform(data[offset:offset + step]):
                words.extend(self._words(json.loads(recognizer.Result()), start_s))
        words.extend(self._words(json.loads(recognizer.FinalResult()), start_s))
        return words

    @staticmethod
    def _words(result: dict, offset: float) -> list[WordOut]:
        return [WordOut(w["word"], offset + float(w["start"]), offset + float(w["end"]), float(w.get("conf", 1.0)))
                for w in result.get("result", []) if w.get("word")]


#: Windows recognised together by the batched pipeline (faster-whisper's own benchmark uses 8).
BATCH_SIZE = 8


def own_letters(word: str) -> str:
    """0.8.3: the recogniser sometimes starts a Hindi or Urdu word with a Greek or Cyrillic letter ("λोग" for
    "लोग"); no caption font has the two together, so it showed as a box."""
    word = word.replace("\ufffd", "")  # half a letter, cut in two between two pieces of text
    if not (any("\u0900" <= ch <= "\u097f" or "\u0600" <= ch <= "\u06ff" for ch in word)):
        return word
    if any("\u0900" <= ch <= "\u097f" for ch in word):
        word = word.replace("λ", "ल").replace("Λ", "ल")
    return "".join(ch for ch in word if not "\u0370" <= ch <= "\u052f")


#: First bytes of the letters a language is never written in: Greek and Cyrillic (CE-D3), Arabic script (D8-DB),
#: the Indian scripts (E0). Whisper mixes Hindi and Urdu, one language in two scripts: "اور" inside a Hindi line.
_NEVER = {"hi": {*range(0xCE, 0xD4), *range(0xD8, 0xDC)}, "ur": {*range(0xCE, 0xD4), 0xE0}}
_foreign: dict[tuple[int, str], list[int]] = {}


def foreign_tokens(tokenizer, language: str | None) -> list[int]:
    """0.8.3: the pieces of text Whisper may not write for this language, because they are in another script.
    English words stay allowed: people mix them in."""
    lang = (language or "").split("-")[0].lower()
    never = _NEVER.get(lang)
    if not never:
        return []
    size = tokenizer.get_vocab_size()
    if (size, lang) not in _foreign:
        plain = [*range(33, 127), *range(161, 173), *range(174, 256)]
        byte = {chr(b): b for b in plain}  # GPT-2's way of writing bytes as letters
        byte.update({chr(256 + n): b for n, b in enumerate(b for b in range(256) if b not in plain)})
        out = []
        for i in range(size):
            piece = tokenizer.id_to_token(i) or ""
            if not piece.startswith("<|") and any(byte.get(ch) in never for ch in piece):
                out.append(i)
        _foreign[size, lang] = out
    return _foreign[size, lang]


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

    @property
    def model_label(self) -> str:
        return self.chosen_model() or get_settings().faster_whisper_model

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
        settings = get_settings()
        device_name, compute = device or self.device()
        with FasterWhisperEngine._lock:
            key = f"{model_ref}|{device_name}"
            model = FasterWhisperEngine._models.get(key)
            if model is None:
                from faster_whisper import WhisperModel

                model = FasterWhisperEngine._models[key] = WhisperModel(
                    model_ref, device=device_name, compute_type=compute,
                    # 0.7.60: 0 = sized to this PC (machine.py: one thread per real core, one
                    # fewer on a light PC so the desktop stays responsive)
                    cpu_threads=settings.faster_whisper_cpu_threads or _speech_threads())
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
        hint = " ".join(x for x in (hint, _listen_for) if x) or None
        if hint:
            options["hotwords"] = hint  # applied to every 30 s window (initial_prompt only to the first)
        return options

    def transcribe(self, wav: Path, start_s: float, end_s: float, language: str | None) -> list[WordOut]:
        model_ref = self._local_model()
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

    def hear_language(self, wav: Path, expected: str) -> str:
        """The language spoken in ``wav``: ``expected`` unless another one is heard clearly. The start is enough when it
        is in the expected language; otherwise two more places are listened to and all three must agree on average."""
        model_ref = self._local_model()
        total = ffmpeg_tools.wav_duration(wav)
        if model_ref is None or total < 3:
            return expected
        model = self._load(model_ref, None if self.device()[0] != "cuda" else ("cpu", "int8"))
        #: Close pairs that are easily mixed up: what the owner chose stays.
        alike = {frozenset(p) for p in (("hi", "ur"), ("no", "nn"), ("no", "da"), ("ms", "id"), ("hr", "sr"), ("hr", "bs"), ("sr", "bs"))}
        found: dict[str, float] = {}
        starts = [0.0] if total <= 40 else [total * 0.12, total * 0.45, total * 0.78]
        for n, at in enumerate(starts, 1):
            audio = ffmpeg_tools.read_wav(wav, at, min(total, at + 30.0)).astype(np.float32) / 32768.0
            _name, _p, everything = model.detect_language(audio, vad_filter=True)
            for name, p in everything:
                found[name] = found.get(name, 0.0) + float(p)
            if found.get(expected, 0.0) / n >= 0.6:
                return expected
        best = max(found, key=found.get, default=expected)
        # Hindi 0.58 and Urdu 0.16 are one spoken language heard at 0.74
        sure = sum(p for name, p in found.items() if name == best or frozenset((name, best)) in alike) / len(starts)
        if frozenset((best, expected)) in alike or sure < 0.6 or sure < 2.5 * found.get(expected, 0.0) / len(starts):
            return expected
        FasterWhisperEngine.last_detection = {"language": best, "probability": round(found[best] / len(starts), 3)}
        return best

    def _transcribe(self, model, audio, start_s: float, language: str | None) -> list[WordOut]:
        lang = language if language and language != "auto" else None
        if lang is None and audio.size >= ffmpeg_tools.ASR_RATE:
            # Detect first, so the disfluency hint matches the language (an English hint would
            # pull an Urdu recording towards English).
            detected, probability, _all = model.detect_language(audio, vad_filter=True)
            FasterWhisperEngine.last_detection = {"language": detected, "probability": round(float(probability), 3)}
            lang = detected if probability >= 0.5 else None
        options = self.decode_options(lang)
        try:
            options["suppress_tokens"] = [-1, *foreign_tokens(model.hf_tokenizer, lang)]  # -1 = Whisper's own list as before
        except Exception as exc:  # noqa: BLE001 - another tokenizer: recognise as before
            log.info("Letters of other scripts are not held back (%s)", type(exc).__name__)
        segments = None
        if _batched_speech():
            try:  # Settings → Clips → batched speech (0.7.0): several 30 s windows at once
                segments = list(self._pipeline(model).transcribe(audio, batch_size=BATCH_SIZE, **options)[0])
            except Exception as exc:  # noqa: BLE001 - out of memory, an old faster-whisper…: one by one instead
                log.warning("Batched speech recognition failed (%s); recognising one part after another",
                            f"{type(exc).__name__}: {exc}"[:300])
                segments = None
        if segments is None:
            segments, _info = model.transcribe(audio, **options)
        words: list[WordOut] = []
        for segment in segments:
            for w in segment.words or []:
                text = w.word.strip()
                text = own_letters(text)
                if not text:
                    continue
                said = words[-1] if words else None
                if said and len(text) > 1 and text[0] == "-" and text[1].isalnum() and start_s + w.start - said.end < 0.4:
                    # 0.8.3: "E" "-Tank" is one word: a caption showed "E" and then "-Tank"
                    words[-1] = WordOut(said.text + text, said.start, start_s + w.end, min(said.conf, float(w.probability)))
                    continue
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

    def transcribe(self, wav: Path, start_s: float, end_s: float, language: str | None) -> list[WordOut]:
        python = get_settings().whisperx_python
        out_path = wav.parent / f"whisperx_{int(start_s)}_{int(end_s)}.json"
        proc = subprocess.run([str(python), str(self._script()), "--wav", str(wav), "--start", str(start_s),
                               "--end", str(end_s), "--language", language or "auto", "--model", self.model_label,
                               "--models-dir", str(get_settings().models_dir), "--out", str(out_path)],
                              check=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=max(600, int((end_s - start_s) * 6)))
        if proc.returncode != 0:
            raise TranscriptionUnavailable(f"WhisperX failed: {(proc.stderr or proc.stdout)[-500:]}")
        data = json.loads(out_path.read_text(encoding="utf-8"))
        out_path.unlink(missing_ok=True)
        return [WordOut(w["text"], start_s + w["start"], start_s + w["end"], w.get("conf", 1.0)) for w in data["words"]]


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


def _speech_threads() -> int:
    from . import machine

    return machine.profile().speech_threads
