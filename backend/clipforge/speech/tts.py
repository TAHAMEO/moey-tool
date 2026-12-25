"""Text to speech on this computer: no key, no cost, nothing sent anywhere (0.8.4).

* English and Hindi: Kokoro-82M (Apache-2.0), one 177 MB model with many voices (0.8.5; the smaller 92 MB one of 0.8.4
  still works until then).
* Urdu: two Piper voices (MIT), female and male, 63 MB each.

The models are downloaded the first time a voice is used (checksum verified). They run with ONNX Runtime, which
CLIPFORGE already has for speech recognition; a sentence takes well under its own length without a graphics card.
The pronunciation comes from eSpeak NG in a program of its own (phonemes_helper.py).
"""

from __future__ import annotations

import io
import json
import logging
import re
import subprocess
import sys
import threading
import time
import unicodedata
import wave
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..media import models

log = logging.getLogger(__name__)
KOKORO_RATE = 24000


class SpeechUnavailable(RuntimeError):
    """Speech can't be made right now, with a reason the owner can act on."""


@dataclass(frozen=True)
class Voice:
    key: str
    label: str
    language: str  # en, hi, ur
    gender: str
    engine: str
    name: str  # Kokoro voice, or the Piper model's key
    espeak: str
    about: str = ""


VOICES: dict[str, Voice] = {v.key: v for v in (
    Voice("en_female", "Emma (English)", "en", "female", "kokoro", "af_heart", "en-us"),
    Voice("en_male", "Michael (English)", "en", "male", "kokoro", "am_michael", "en-us"),
    Voice("hi_female", "Asha (Hindi)", "hi", "female", "kokoro", "hf_alpha", "hi"),
    Voice("hi_male", "Om (Hindi)", "hi", "male", "kokoro", "hm_omega", "hi"),
    Voice("ur_female", "Sana (Urdu)", "ur", "female", "piper", "voice_ur_female", "ur"),
    Voice("ur_male", "Fasih (Urdu)", "ur", "male", "piper", "voice_ur_male", "ur"),
    # 0.8.5: more of Kokoro's voices for the assistant
    Voice("en_bella", "Bella (English)", "en", "female", "kokoro", "af_bella", "en-us", "bright and lively"),
    Voice("en_sarah", "Sarah (English)", "en", "female", "kokoro", "af_sarah", "en-us", "calm"),
    Voice("en_nova", "Nova (English)", "en", "female", "kokoro", "af_nova", "en-us", "clear"),
    Voice("en_british_f", "Olivia (British)", "en", "female", "kokoro", "bf_emma", "en-gb-x-rp", "British"),
    Voice("en_puck", "Leo (English)", "en", "male", "kokoro", "am_puck", "en-us", "playful"),
    Voice("en_fenrir", "Max (English)", "en", "male", "kokoro", "am_fenrir", "en-us", "deep"),
    Voice("en_british_m", "George (British)", "en", "male", "kokoro", "bm_george", "en-gb-x-rp", "British"),
    Voice("hi_beta", "Meera (Hindi)", "hi", "female", "kokoro", "hf_beta", "hi", "soft"),
    Voice("hi_psi", "Arjun (Hindi)", "hi", "male", "kokoro", "hm_psi", "hi", "deep"),
)}
#: how somebody sounds in a mood: speed, pitch
MOODS = {"happy": (1.05, 1.03), "worried": (0.93, 0.98), "thinking": (0.96, 1.0), "sleepy": (0.9, 0.97)}
MODELS_OF = {"voice_ur_female": ("voice_ur_female", "voice_ur_female_config"),
             "voice_ur_male": ("voice_ur_male", "voice_ur_male_config")}
_lock = threading.Lock()
_sessions: dict[str, tuple[object, float]] = {}
IDLE_S = 600


def voice_for(language: str, gender: str = "female") -> Voice:
    language = language if language in ("en", "hi", "ur") else "en"
    return VOICES[f"{language}_{'male' if gender == 'male' else 'female'}"]


def _kokoro_model() -> str:
    """The clearer model, or the smaller one of 0.8.4 while only that is on this computer."""
    return "voice_kokoro" if models.is_available("voice_kokoro") and not models.is_available("voice_kokoro_hq") else "voice_kokoro_hq"


def _files(voice: Voice) -> tuple[str, str]:
    if voice.engine == "kokoro":
        return _kokoro_model(), "voice_kokoro_styles"
    return MODELS_OF[voice.name]


def ready(voice: Voice) -> bool:
    return all(models.is_available(k) for k in _files(voice))


def clearer_mb() -> int:
    """How much the clearer model still has to download (0: it is here)."""
    return 0 if models.is_available("voice_kokoro_hq") else round(models.MODELS["voice_kokoro_hq"].size / 1e6)


def get_clearer() -> None:
    try:
        models.ensure("voice_kokoro_hq")
    except models.ModelUnavailable:
        if not models.is_available("voice_kokoro"):  # else the one that is here goes on speaking
            raise


def script(text: str) -> str:
    """The language a text is read in, by its letters."""
    hindi, urdu, latin = (len(re.findall(p, text)) for p in (r"[\u0900-\u097f]", r"[\u0600-\u06ff]", r"[A-Za-z]"))
    return "hi" if hindi > urdu and hindi * 2 > latin else "ur" if urdu * 2 > latin and urdu else "en"


def download_mb(voice: Voice) -> int:
    return round(sum(models.MODELS[k].size for k in _files(voice) if not models.is_available(k)) / 1e6)


# ------------------------------------------------------------- pronunciation
class _Helper:
    """phonemes_helper.py, started once and asked line by line."""

    def __init__(self) -> None:
        self.process: subprocess.Popen | None = None
        self.lock = threading.Lock()

    def ask(self, text: str, language: str) -> str:
        with self.lock:
            for attempt in range(2):
                if self.process is None or self.process.poll() is not None:
                    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
                    self.process = subprocess.Popen(
                        [sys.executable, "-I", str(Path(__file__).with_name("phonemes_helper.py"))], stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", **flags)
                try:
                    self.process.stdin.write(json.dumps({"lang": language, "text": text}, ensure_ascii=False) + "\n")
                    self.process.stdin.flush()
                    line = self.process.stdout.readline()
                except (OSError, ValueError):
                    line = ""
                if line:
                    answer = json.loads(line)
                    if "error" in answer:
                        raise SpeechUnavailable(f"The words could not be pronounced: {answer['error']}")
                    return answer["phonemes"]
                self.close()
                if attempt:
                    raise SpeechUnavailable("The pronunciation helper (eSpeak NG) did not start. Run setup again to repair CLIPFORGE.")
        return ""

    def close(self) -> None:
        if self.process is not None:
            self.process.kill()
            self.process.wait(timeout=5)
            self.process = None


_helper = _Helper()


@lru_cache(maxsize=1)
def _vocab() -> dict[str, int]:
    return json.loads((Path(__file__).parent.parent / "assets" / "speech" / "kokoro_vocab.json").read_text(encoding="utf-8"))


def _session(key: str):
    import onnxruntime as ort

    with _lock:
        now = time.monotonic()
        for name in [n for n, (_s, used) in _sessions.items() if n != key and now - used > IDLE_S]:
            del _sessions[name]
        if key not in _sessions:
            options = ort.SessionOptions()
            options.intra_op_num_threads = max(1, min(4, (__import__("os").cpu_count() or 2) - 1))
            options.log_severity_level = 3
            _sessions[key] = (ort.InferenceSession(str(models.ensure(key)), options, providers=["CPUExecutionProvider"]), now)
        session, _ = _sessions[key]
        _sessions[key] = (session, now)
        return session


# ------------------------------------------------------------- sentences
_NOT_SPOKEN = re.compile(r"[*_`#>|]|[\U0001F000-\U0001FAFF\u2600-\u27BF\ufe0f]")


def spoken(text: str) -> str:
    """The text as somebody would read it out: no markdown, no emoji, no addresses."""
    text = re.sub(r"https?://\S+", " link ", text or "")
    text = _NOT_SPOKEN.sub(" ", text).replace("•", ". ").replace("→", " to ").replace("&", " and ")
    text = re.sub(r"(\d)\s?%", r"\1 percent", text)
    return re.sub(r"\s+", " ", re.sub(r"\s*\n+\s*", ". ", text)).replace(". .", ".").strip()


def for_english(text: str) -> str:
    """An English voice reads a name written in Hindi or Urdu letters as nothing, or letter by letter: say it by its sound."""
    from . import hinglish
    from .hear import _LATIN

    def sound(m: re.Match) -> str:
        w = m.group()
        return hinglish.text(w) if any("\u0900" <= c <= "\u097f" for c in w) else re.sub(r"(?<=[bcdfghjklmnpqrstvz])(?=[bcdfghjklmnpqrstvz])", "a", "".join(_LATIN.get(c, c) for c in w))
    return re.sub(r"[\u0900-\u097f\u0600-\u06ff]+", sound, text)


def sentences(text: str, longest: int = 220) -> list[str]:
    out: list[str] = []
    for part in re.split(r"(?<=[.!?।۔؟…])\s+", text):
        while len(part) > longest:
            cut = max(part.rfind(c, 40, longest) for c in ",;:،؛ ")
            cut = longest if cut <= 0 else cut + 1
            out.append(part[:cut].strip())
            part = part[cut:].strip()
        if re.search(r"\w", part):
            out.append(part.strip())
    return out


def _kokoro(sentence: str, voice: Voice, speed: float) -> np.ndarray:
    session = _session(_kokoro_model())
    ids = [i for i in map(_vocab().get, _helper.ask(sentence, voice.espeak)) if i is not None][:509]
    if not ids:
        return np.zeros(0, np.float32)
    with np.load(models.ensure("voice_kokoro_styles")) as styles:
        style = styles[voice.name][min(len(ids), 509)]
    inputs = {i.name: i.type for i in session.get_inputs()}
    tokens = "input_ids" if "input_ids" in inputs else "tokens"
    rate = np.array([speed], np.float32) if "float" in inputs["speed"] else np.array([max(1, round(speed))], np.int64)
    audio = session.run(None, {tokens: np.array([[0, *ids, 0]], np.int64), "style": np.asarray(style, np.float32).reshape(1, -1), "speed": rate})[0]
    return np.asarray(audio, np.float32).reshape(-1)


def _piper(sentence: str, voice: Voice, speed: float) -> tuple[np.ndarray, int]:
    config = json.loads(models.ensure(f"{voice.name}_config").read_text(encoding="utf-8"))
    table, settings = config["phoneme_id_map"], config.get("inference", {})
    ids = list(table["^"]) + list(table["_"])
    for sound in unicodedata.normalize("NFD", _helper.ask(sentence, voice.espeak)):
        if sound in table:
            ids += [*table[sound], *table["_"]]
    ids += table["$"]
    scales = np.array([settings.get("noise_scale", 0.667), settings.get("length_scale", 1.0) / speed, settings.get("noise_w", 0.8)], np.float32)
    audio = _session(voice.name).run(None, {"input": np.array([ids], np.int64), "input_lengths": np.array([len(ids)], np.int64), "scales": scales})[0]
    return np.asarray(audio, np.float32).reshape(-1), int(config["audio"]["sample_rate"])


def _trim(audio: np.ndarray, rate: int) -> np.ndarray:
    loud = np.flatnonzero(np.abs(audio) > 0.012)
    return audio[max(0, loud[0] - rate // 50): loud[-1] + rate // 20] if len(loud) else audio[:0]


def _pause(sentence: str, usual: float) -> float:
    """People wait a little longer after a question or a thought than after a plain sentence."""
    return usual * {"?": 1.35, "؟": 1.35, "…": 1.6, "!": 0.85}.get(sentence[-1:], 1.0)


def polish(audio: np.ndarray, rate: int) -> np.ndarray:
    """A voice for a computer's speakers: no rumble, a little more presence, an even loudness, soft peaks."""
    n = len(audio)
    if n < 512:
        return audio
    spectrum, hz = np.fft.rfft(audio), np.fft.rfftfreq(n, 1 / rate)
    shape = 1 / (1 + (75 / np.maximum(hz, 1.0)) ** 4)  # rumble
    shape *= 1 + 0.26 * np.exp(-((np.log2(np.maximum(hz, 1.0) / 3600)) ** 2) / 0.9)  # +2 dB where words are told apart
    shape *= 1 - 0.18 * np.exp(-((np.log2(np.maximum(hz, 1.0) / 320)) ** 2) / 0.6)  # less box
    audio = np.fft.irfft(spectrum * shape, n)
    loud = np.abs(audio) > 0.02
    level = float(np.sqrt((audio[loud] ** 2).mean())) if loud.any() else 0.0
    if level:
        audio = audio * min(6.0, 0.17 / level)
    over = np.abs(audio) > 0.7
    audio[over] = np.sign(audio[over]) * (0.7 + 0.25 * np.tanh((np.abs(audio[over]) - 0.7) / 0.25))
    return audio.astype(np.float32)


def speak(text: str, voice: Voice, *, speed: float = 1.0, pause_s: float = 0.22) -> tuple[np.ndarray, int]:
    """(samples -1..1, sample rate) of the text read aloud."""
    rate, pieces = KOKORO_RATE, []
    try:
        for sentence in sentences(spoken(text)):
            if voice.engine == "kokoro":
                audio = _kokoro(sentence, voice, speed)
            else:
                audio, rate = _piper(sentence, voice, speed)
            audio = _trim(audio, rate)
            if len(audio):
                pieces += [audio, np.zeros(int(rate * _pause(sentence, pause_s)), np.float32)]
    except models.ModelUnavailable as exc:
        raise SpeechUnavailable(f"The voice is not on this computer yet and could not be downloaded. Check the internet connection and try again. ({exc})") from exc
    if not pieces:
        return np.zeros(0, np.float32), rate
    audio = np.concatenate(pieces[:-1])
    peak = float(np.abs(audio).max()) or 1.0
    return audio * min(3.0, 0.89 / peak), rate


def character(text: str, voice: Voice, *, speed: float = 1.0, pitch: float = 1.0, mood: str = "") -> tuple[np.ndarray, int]:
    """The assistant's voice: a character's own pitch, a little of its mood, and an even, clear sound (0.8.5)."""
    faster, higher = MOODS.get(mood, (1.0, 1.0))
    pitch = float(np.clip(pitch * higher, 0.8, 1.3))
    audio, rate = speak(text, voice, speed=float(np.clip(speed * faster / pitch, 0.6, 1.6)))  # played faster, so read slower
    return (polish(audio, rate), round(rate * pitch)) if len(audio) else (audio, rate)


def wav(audio: np.ndarray, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()
