"""Hearing the owner speak to the assistant, on this computer (0.8.4). Nothing said is sent anywhere or kept.

Two Whisper models (MIT) share the work, so the assistant answers quickly and still gets orders right:

* ``base`` (145 MB) only has to notice the assistant's name; it needs about a second;
* ``small`` (484 MB) then writes down the order itself: English, Hindi, Urdu or a mix.

Both are downloaded when the microphone is first switched on.
"""

from __future__ import annotations

import io
import logging
import re
import threading
import time
import unicodedata
import wave

import numpy as np

from ..config import get_settings
from .tts import SpeechUnavailable

log = logging.getLogger(__name__)
RATE = 16000
MAX_S = 30.0
IDLE_S = 900
_lock = threading.Lock()
_models: dict[str, tuple[object, float]] = {}
SIZES_MB = {"base": 145, "small": 484}


def _folder():
    return get_settings().models_dir / "hearing"


def ready(name: str) -> bool:
    # is_file() follows the link the downloader makes: a half-finished download is not "ready"
    return any(p.is_file() for p in _folder().glob(f"models--Systran--faster-whisper-{name}/snapshots/*/model.bin"))


def download_mb() -> int:
    return sum(mb for name, mb in SIZES_MB.items() if not ready(name))


def _model(name: str):
    from faster_whisper import WhisperModel

    from ..media.transcription import _speech_threads

    with _lock:
        now = time.monotonic()
        for other in [n for n, (_m, used) in _models.items() if n != name and now - used > IDLE_S]:
            del _models[other]
        if name not in _models:
            _folder().mkdir(parents=True, exist_ok=True)
            try:
                model = WhisperModel(name, device="cpu", compute_type="int8", download_root=str(_folder()),
                                     cpu_threads=min(4, _speech_threads() or 4), local_files_only=ready(name))
            except Exception as exc:
                raise SpeechUnavailable("The part that hears you is not on this computer yet and could not be downloaded. "
                                        f"Check the internet connection and try again. ({str(exc)[:160]})") from exc
            _models[name] = (model, now)
        model = _models[name][0]
        _models[name] = (model, now)
        return model


def prepare() -> None:
    """Load both models, downloading them when needed."""
    _model("base")
    _model("small")


def read_wav(data: bytes) -> np.ndarray:
    """16-bit mono WAV (as the browser sends it) as 16 kHz samples."""
    try:
        with wave.open(io.BytesIO(data)) as f:
            if f.getsampwidth() != 2 or f.getnchannels() not in (1, 2) or not 8000 <= f.getframerate() <= 96000:
                raise ValueError("unsupported sound")
            rate, channels = f.getframerate(), f.getnchannels()
            audio = np.frombuffer(f.readframes(int(rate * MAX_S)), "<i2").astype(np.float32) / 32768
    except (wave.Error, EOFError) as exc:
        raise ValueError("unsupported sound") from exc
    if channels == 2:
        audio = audio[: len(audio) // 2 * 2].reshape(-1, 2).mean(1)
    if rate != RATE and len(audio):
        audio = np.interp(np.arange(0, len(audio), rate / RATE), np.arange(len(audio)), audio).astype(np.float32)
    return audio


def _write(audio: np.ndarray, model: str, prompt: str) -> tuple[str, str]:
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if len(audio) < RATE * 0.25 or peak < 0.01:
        return "", ""
    audio = audio * min(8.0, 0.7 / peak)
    segments, info = _model(model).transcribe(audio, beam_size=1 if model == "base" else 3, condition_on_previous_text=False,
                                              # not five tries at noise: that takes seconds, and a retry invents words
                                              temperature=[0.0] if model == "base" else [0.0, 0.4], max_new_tokens=40 if model == "base" else 160,
                                              without_timestamps=True, initial_prompt=prompt, no_speech_threshold=0.6)
    kept = [s.text.strip() for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8) and s.compression_ratio < 2.4]
    text = " ".join(kept).strip()
    if text.strip(" .").lower() == prompt.strip(" .").lower():  # the hint itself, "heard" in noise
        return "", info.language
    return text, info.language


# ------------------------------------------------------------------ the name
_LATIN = dict(zip("कखगघचछजझटठडढणनतथदधपफबभमयरलवशषसह", ["k", "k", "g", "g", "j", "j", "j", "j", "t", "t", "d", "d", "n", "n", "t", "t", "d", "d", "p", "p", "b", "b", "m", "y", "r", "l", "v", "s", "s", "s", "h"], strict=True))
_LATIN |= dict(zip("अआइईउऊएऐओऔािीुूेैोौंँ", ["a", "a", "i", "i", "u", "u", "i", "i", "u", "u", "a", "i", "i", "u", "u", "i", "i", "u", "u", "n", "n"], strict=True))
_LATIN |= dict(zip("بپتٹثجچحخدڈذرڑزژسشصضطظعغفقکگلمنںوہھءیےاآأئ", ["b", "p", "t", "t", "s", "j", "j", "h", "k", "d", "d", "z", "r", "r", "z", "z", "s", "s", "s", "z", "t", "z", "a", "g", "f", "k", "k", "g", "l", "m", "n", "n", "u", "h", "h", "", "i", "i", "a", "a", "a", "i"], strict=True))
_LATIN |= {"़": "", "्": "", "ॉ": "u"}


def _sound(word: str) -> str:
    """A word by its sound, whichever script it was written in: Chiku, Cheeku, चीकू, जीकू and چیکو are one."""
    word = "".join(_LATIN.get(c, c) for c in unicodedata.normalize("NFD", word.lower()))
    word = re.sub(r"[^a-z]", "", word)
    for a, b in (("sch", "s"), ("sh", "s"), ("ch", "j"), ("th", "t"), ("ph", "f"), ("ck", "k"), ("ee", "i"), ("ea", "i"), ("oo", "u"), ("ou", "u"),
                 ("c", "k"), ("q", "k"), ("y", "i"), ("e", "i"), ("o", "u"), ("z", "j"), ("w", "v")):
        word = word.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", word)


def _is_name(word: str, names: list[str]) -> bool:
    heard = _sound(word)
    if any(word.casefold() == name.replace(" ", "").casefold() for name in names):  # also a name in letters this module can't sound out
        return True
    urdu = any("\u0600" <= c <= "\u06ff" for c in word)
    for name in names:
        wanted = _sound(name)
        if not wanted or not heard:
            continue
        if heard == wanted:
            return True
        # one sound misheard, in names long enough that this doesn't make another word
        if len(wanted) >= 5 and len(heard) == len(wanted) and sum(x != y for x, y in zip(heard, wanted, strict=True)) == 1:
            return True
        # Urdu leaves out short vowels: مشٹی is m-sh-t-i
        bones = re.sub("[aiu]", "", wanted)
        if urdu and len(bones) >= 3 and re.sub("[aiu]", "", heard) == bones:
            return True
    return False


def after_name(text: str, names: list[str]) -> str | None:
    """What was said after the name ("" when only the name), or None when the name was not said near the start."""
    words = list(re.finditer(r"[^\s,.!?।؟،۔:;\"“”-]+", text or ""))
    for i, m in enumerate(words[:5]):
        if _is_name(m.group(), names):
            return text[m.end():].lstrip(" ,.!?।؟،۔:;-").strip()
        if i + 1 < len(words) and _is_name(m.group() + words[i + 1].group(), names):  # "Chi ku"
            return text[words[i + 1].end():].lstrip(" ,.!?।؟،۔:;-").strip()
    return None


def listen(data: bytes, *, names: list[str], need_name: bool) -> dict:
    """What was said. With ``need_name`` (always listening) nothing is written down unless the name was called."""
    audio = read_wav(data)
    if need_name:
        spotted, _ = _write(audio, "base", ", ".join(names) + ".")
        order = after_name(spotted, names)
        if order is None:
            return {"called": False, "text": "", "language": ""}
        if not order and len(audio) < RATE * 2.6:  # only the name: answer at once
            return {"called": True, "text": "", "language": ""}
    text, language = _write(audio, "small", f"{names[0]}, clip 2, shorts, post, captions.")
    rest = after_name(text, names)
    return {"called": rest is not None or need_name, "text": text if rest is None else rest, "language": language}
