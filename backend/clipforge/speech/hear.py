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
MARGIN = 300  # hundredths of a second of quiet after what was said
LEAST = 8.0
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


def _encoded(model, audio: np.ndarray, least: float = 3.0):
    """The sound as the model sees it, with a second of quiet after it instead of the usual padding to 30 s: what was said
    in two seconds is then worked out about four times as fast."""
    features = model.feature_extractor(audio)[:, :-1]
    frames = int(min(3000, max(least * 100, len(audio) / RATE * 100 + MARGIN)) // 2 * 2)
    features = np.pad(features, ((0, 0), (0, max(0, frames - features.shape[1]))), constant_values=features.min())[:, :frames]
    return model.encode(features)


#: What people say to it, spelled the way brain/controls.py reads it, so the model expects those words and not names of places. Without
#: them "कैप्शन बड़े करो" came out as "कैप्षन बले करो". 0.8.8: half as long as before; every word here is read again for each sentence.
HINTS = {"hi": "{name}, क्लिप डॉक्टर क्या है? व्हाट्सऐप पर मैसेज भेजो। कैप्शन बड़े करो, म्यूज़िक, मीम, ज़ूम बंद करो। इस वीडियो से शॉर्ट्स बनाओ, ठीक करो। "
               "सेटिंग्स खोलो। कोई जोक सुनाओ। हम कहाँ रुके थे? सो जाओ। चुप हो जाओ।",
         "en": "{name}, what is Clip Doctor? Post clip 2 to TikTok, make 5 Shorts. Bigger captions, music, memes, zoom off. Open the settings. "
               "Tell me a joke. Where did we leave off? Go to sleep. Be quiet."}
#: Below this the first, fast try was a guess: it is looked at again, more slowly.
UNSURE = -0.5


def _quick(audio: np.ndarray, language: str, name: str) -> str | None:
    """A sentence of a talk, written down fast. None: not sure of it, take the careful way."""
    from faster_whisper.tokenizer import Tokenizer

    if len(audio) > RATE * 14:
        return None
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if len(audio) < RATE * 0.25 or peak < 0.01:
        return ""
    model = _model("small")
    tokens = Tokenizer(model.hf_tokenizer, model.model.is_multilingual, task="transcribe", language=language)
    prompt = model.get_prompt(tokens, tokens.encode(" " + HINTS[language].format(name=name)), without_timestamps=True)
    sound = _encoded(model, audio * min(8.0, 0.7 / peak), LEAST)
    for beam in (1, 3):
        result = model.model.generate(sound, [prompt], beam_size=beam, max_length=min(448, len(prompt) + 24 + int(len(audio) / RATE * 14)),
                                      return_scores=True, return_no_speech_prob=True, suppress_blank=True)[0]
        if result.scores[0] > UNSURE or result.no_speech_prob > 0.6:
            break
    text = tokens.decode([t for t in result.sequences_ids[0] if t < tokens.eot]).strip()
    words = text.split()
    if result.no_speech_prob > 0.6 and result.scores[0] < -0.8 or re.search(r"\[|♪|\(", text):
        return ""
    half = len(words) // 2
    if len(words) >= 4 and len(words) % 2 == 0 and words[:half] == words[half:]:  # said once, written twice
        words, text = words[:half], " ".join(words[:half])
    if result.scores[0] < -1.1 or len(words) > 6 and len(set(words)) < len(words) / 3:
        return None
    return text


def _spot(audio: np.ndarray, names: list[str]) -> list[str]:
    """What the small model hears, once as English and once as Hindi: a name alone is often clear in only one of them."""
    from faster_whisper.tokenizer import Tokenizer

    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if len(audio) < RATE * 0.25 or peak < 0.01:
        return []
    model = _model("base")
    sound = _encoded(model, audio[: RATE * 12] * min(8.0, 0.7 / peak))
    heard = []
    for language in ("en", "hi"):
        tokens = Tokenizer(model.hf_tokenizer, model.model.is_multilingual, task="transcribe", language=language)
        prompt = model.get_prompt(tokens, tokens.encode(" " + ", ".join(names) + "."), without_timestamps=True)
        got = model.model.generate(sound, [prompt], beam_size=1, max_length=len(prompt) + 40, return_no_speech_prob=True, return_scores=True)[0]
        if not (got.no_speech_prob > 0.6 and got.scores[0] < -0.8):
            heard.append(tokens.decode([t for t in got.sequences_ids[0] if t < tokens.eot]).strip())
    return heard


def language_of(audio: np.ndarray, before: str = "") -> str:
    """"en" or "hi", from the small model: it takes a moment and saves the large one from guessing among a hundred
    languages, which is where short answers ("haan", "theek hai") went wrong. Urdu is written down as Hindi: spoken
    they are one language, and the Brain reads both. ``before``: the language of the talk so far, which a short word follows."""
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if peak < 0.01:
        return before or "en"
    model = _model("base")
    odds = {token[2:-2]: p for token, p in model.model.detect_language(_encoded(model, audio * min(8.0, 0.7 / peak), least=6))[0]}
    desi, english = odds.get("hi", 0) + odds.get("ur", 0) + 0.5 * (odds.get("pa", 0) + odds.get("sd", 0) + odds.get("ne", 0)), odds.get("en", 0)
    if desi + english < 0.3:
        return before or ("hi" if desi > english else "en")  # it sounds like neither: a word or two
    lean = 3.0 if len(audio) < RATE * 2.2 else 1.5
    if before == "hi":
        desi *= lean
    elif before == "en":
        english *= lean
    return "hi" if desi > english else "en"


def _write(audio: np.ndarray, model: str, prompt: str, language: str | None = None) -> tuple[str, str]:
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if len(audio) < RATE * 0.25 or peak < 0.01:
        return "", ""
    audio = audio * min(8.0, 0.7 / peak)
    segments, info = _model(model).transcribe(audio, language=language, beam_size=1 if model == "base" else 3, condition_on_previous_text=False,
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


def listen(data: bytes, *, names: list[str], need_name: bool, before: str = "") -> dict:
    """What was said. With ``need_name`` (always listening) nothing is written down unless the name was called."""
    audio = read_wav(data)
    if need_name:
        orders = [order for spotted in _spot(audio, names) if (order := after_name(spotted, names)) is not None]
        order = max(orders, key=len, default=None)  # 0.8.6: the longer one: "आराम करो" was lost when one of the two heard only the name
        if order is None:
            return {"called": False, "text": "", "language": ""}
        if not order and len(audio) < RATE * 2.6:  # only the name: answer at once
            return {"called": True, "text": "", "language": ""}
    language = language_of(audio, before)
    try:
        text = _quick(audio, language, names[0])
    except (RuntimeError, ValueError) as exc:  # the careful way works with every version of the library
        log.info("quick hearing: %s", exc)
        text = None
    if text is None:
        text, language = _write(audio, "small", f"{names[0]}, clip 2, shorts, post, captions.", language)
    rest = after_name(text, names)
    if need_name and rest is None and len(text.split()) == 1 and len(audio) < RATE * 1.6:
        rest = ""  # the name alone, spelled some other way this time
    return {"called": rest is not None or need_name, "text": text if rest is None else rest, "language": language}
