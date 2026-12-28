"""Another voice on a clip (0.8.4): a text spoken over it, or what is said dubbed into another language.

The voices are the ones made on this computer (tts.py); they are nobody's copy. A dub is a new voice in the new
language, fitted to when things are said; lips are not changed. The original sound stays faintly beneath a dub, so
music and the room are still there, or is switched off. Captions show the new words.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from . import tts

log = logging.getLogger(__name__)
RATE = 48000
LANGUAGES = {"en": "English", "hi": "Hindi (Devanagari script)", "ur": "Urdu (Urdu script)"}
#: The fastest a voice is made to speak; a little more is squeezed out of the sound, then it hurries.
FASTEST, SQUEEZE = 1.3, 1.2


class ClipSpeech(BaseModel):
    """What the owner asked for on one clip."""

    model_config = ConfigDict(extra="forbid")
    mode: Literal["over", "dub"]
    language: Literal["en", "hi", "ur"] = "en"
    gender: Literal["female", "male"] = "female"
    speed: float = Field(1.0, ge=0.8, le=1.3)
    #: "over": the text to say
    text: str = Field("", max_length=4000)
    #: The clip's own sound: "under" stays quietly beneath, "mute" is off
    original: Literal["under", "mute"] = "under"


@dataclass
class Line:
    start: float
    end: float          # when the next one may start
    text: str
    translated: str = ""


@dataclass
class Narration:
    audio: np.ndarray   # 48 kHz mono, as long as the clip
    words: list[dict] = field(default_factory=list)  # {text, start, end} on the finished clip's time
    notes: list[str] = field(default_factory=list)


class CantTranslate(RuntimeError):
    """No model could translate, with what the owner can do about it."""


def lines(spoken: list[dict], total: float) -> list[Line]:
    """Sentences (or as much of one as fits a breath) with their place on the clip."""
    out: list[Line] = []
    run: list[dict] = []

    def close() -> None:
        if run:
            out.append(Line(run[0]["start"], run[-1]["end"], " ".join(w["text"] for w in run)))
            run.clear()

    for w in spoken:
        if run and (w["start"] - run[-1]["end"] > 0.7 or w["end"] - run[0]["start"] > 12):
            close()
        run.append(w)
        if re.search(r"[.!?।۔؟…][\"')\]]*$", w["text"]) and run[-1]["end"] - run[0]["start"] > 1.2:
            close()
    close()
    for n, line in enumerate(out):
        line.end = out[n + 1].start if n + 1 < len(out) else total
    return out


class _Translated(BaseModel):
    lines: list[str]


def translate(said: list[Line], language: str, *, job_id=None, project_id=None) -> str:
    """Fill in ``translated``; returns the model that did it."""
    from ..providers.base import ChatMessage, NoProviderAvailable
    from ..providers.hub import TaskSpec, hub
    from ..security.untrusted import GUARD_INSTRUCTION, fence

    model = ""
    for first in range(0, len(said), 24):
        part = said[first:first + 24]
        numbered = "\n".join(f"{n}. [{max(2, round((x.end - x.start) * 2.6))} words] {x.text}" for n, x in enumerate(part, 1))
        messages = [ChatMessage("system", (
            f"You translate the lines of a short video for dubbing into {LANGUAGES[language]}. Keep the meaning, the tone and the "
            "names. Write it the way people really speak, not word for word. The number in brackets is about how many words "
            "fit the time: stay near it, shorter is better than longer. Write numbers as words. "
            f'Answer with JSON only: {{"lines": [exactly {len(part)} strings, in the same order]}}. {GUARD_INSTRUCTION}')),
            ChatMessage("user", fence("lines", numbered, 8000))]
        try:
            for attempt in range(2):
                parsed, result = hub.complete_json(TaskSpec(
                    "dub_translate", quality=3, temperature=0.2 + 0.2 * attempt, max_tokens=2400, job_id=job_id, project_id=project_id,
                    timeout_s=240, cache_ttl_s=0 if attempt else 7 * 24 * 3600), messages, _Translated)
                got = [re.sub(r"^\s*(\d+[.)]\s*)?(\[[^\]]*\]\s*)?", "", x).strip() for x in parsed.lines]
                if len(got) == len(part) and all(got):
                    break
            else:
                raise CantTranslate(f"The AI model ({result.model}) didn't translate every line. Try a stronger model (Connections).")
        except NoProviderAvailable as exc:
            from . import offline_translate

            try:
                for line, words in zip(said[first:], offline_translate.translate([x.text for x in said[first:]], language), strict=True):
                    line.translated = words
            except offline_translate.NotPossible as why:
                raise CantTranslate(str(why)) from exc
            return offline_translate.NAME
        for line, words in zip(part, got, strict=True):
            line.translated = words
        model = result.model
    return model


def _sound(text: str, voice: tts.Voice, speed: float, room: float | None) -> np.ndarray:
    """The text as 48 kHz sound that fits ``room`` seconds where that is possible at a human pace."""
    audio, rate = tts.speak(text, voice, speed=speed, pause_s=0.16)
    if room and len(audio) / rate > room:
        faster = min(FASTEST, speed * len(audio) / rate / room * 1.02)
        if faster > speed + 0.03:
            audio, rate = tts.speak(text, voice, speed=faster, pause_s=0.08)
    audio = _resample(audio, rate, RATE)
    if room and len(audio) / RATE > room:
        audio = _squeeze(audio, min(SQUEEZE, len(audio) / RATE / room))
    return audio


def _resample(audio: np.ndarray, rate: int, wanted: int) -> np.ndarray:
    if rate == wanted or not len(audio):
        return audio
    return _filter(audio, rate, f"aresample={wanted}:resampler=swr:filter_size=64", wanted)


def _squeeze(audio: np.ndarray, factor: float) -> np.ndarray:
    return _filter(audio, RATE, f"atempo={factor:.3f}", RATE) if factor > 1.01 else audio


def _filter(audio: np.ndarray, rate: int, what: str, out_rate: int) -> np.ndarray:
    import subprocess

    done = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "f32le", "-ar", str(rate), "-ac", "1",
                           "-i", "pipe:0", "-af", what, "-ar", str(out_rate), "-f", "f32le", "pipe:1"],
                          input=audio.astype("<f4").tobytes(), capture_output=True, timeout=120, check=True)
    return np.frombuffer(done.stdout, "<f4").astype(np.float32)


def _timed(text: str, start: float, seconds: float) -> list[dict]:
    """When each word of a spoken line is heard, by the length of the words and the pauses at the commas."""
    tokens = text.split()
    weight = [len(re.sub(r"\W", "", t)) + 1.6 + (3 if re.search(r"[,;:،]$", t) else 6 if re.search(r"[.!?।۔؟]$", t) else 0) for t in tokens]
    whole, out, at = sum(weight) or 1.0, [], start
    for token, w in zip(tokens, weight, strict=True):
        took = seconds * w / whole
        out.append({"text": token, "start": round(at, 3), "end": round(at + took * 0.96, 3)})
        at += took
    return out


def make(wanted: ClipSpeech, spoken: list[dict], total: float, *, progress=None, job_id=None, project_id=None) -> Narration:
    """The new voice for a clip of ``total`` seconds whose own words (on the clip's time) are ``spoken``."""
    voice = tts.voice_for(wanted.language, wanted.gender)
    track = np.zeros(int(total * RATE) + 1, np.float32)
    out = Narration(track)
    if wanted.mode == "dub":
        said = lines(spoken, total)
        if not said:
            raise tts.SpeechUnavailable("Nobody speaks in this clip, so there is nothing to dub. Use a voice-over instead.")
        model = translate(said, wanted.language, job_id=job_id, project_id=project_id)
        out.notes.append(f"dubbed into {LANGUAGES[wanted.language].split(' (')[0]} (translated by {model}, voice {voice.label})")
    else:
        text = tts.spoken(wanted.text)
        if not text:
            raise tts.SpeechUnavailable("Write what the voice should say.")
        said = [Line(0.0, 0.0, "", s) for s in tts.sentences(text)]
        out.notes.append(f"voice-over in {LANGUAGES[wanted.language].split(' (')[0]} (voice {voice.label})")
    speed, free, late = wanted.speed, 0.0, 0
    sounds: list[np.ndarray] = []
    if wanted.mode == "over":
        for n, line in enumerate(said):
            sounds.append(_sound(line.translated, voice, speed, None))
            if progress:
                progress((n + 1) / len(said))
        gap, room = 0.28, total - 0.5
        need = sum(len(s) for s in sounds) / RATE + gap * (len(sounds) - 1)
        if need > room:
            hurry = min(FASTEST / speed, need / room)
            sounds = [_squeeze(s, hurry) for s in sounds]
            gap = 0.14
            need = sum(len(s) for s in sounds) / RATE + gap * (len(sounds) - 1)
        elif len(sounds) > 1:                       # room to breathe between the sentences, never a long hole
            gap = min(0.8, gap + 0.6 * (room - need) / (len(sounds) - 1))
        free = 0.25
    for n, line in enumerate(said):
        if wanted.mode == "dub":
            begin = max(line.start, free)
            sound = _sound(line.translated, voice, speed, max(0.6, line.end - begin - 0.06))
            if progress:
                progress((n + 1) / len(said))
        else:
            begin, sound = free, sounds[n]
        length = len(sound) / RATE
        if begin + length > total - 0.03:
            if begin > total - 0.8 or (wanted.mode == "over" and begin + 0.6 * length > total):
                late = len(said) - n
                break
            sound = _squeeze(sound, min(1.35, length / max(0.3, total - 0.05 - begin)))
            length = min(len(sound) / RATE, total - 0.03 - begin)
            sound = sound[:int(length * RATE)].copy()
            sound[-int(0.03 * RATE):] *= np.linspace(1, 0, int(0.03 * RATE), dtype=np.float32)
        at = int(begin * RATE)
        track[at:at + len(sound)] += sound[:len(track) - at]
        out.words += _timed(line.translated, begin, length)
        free = begin + length + (0.06 if wanted.mode == "dub" else gap)
    if late:
        out.notes.append(f"the text is longer than the clip: the last {late} sentence(s) didn't fit")
    np.clip(track, -1, 1, out=track)
    return out


def save(narration: Narration, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(tts.wav(narration.audio, RATE))
    return path


def fits(text: str, total: float, speed: float = 1.0) -> bool:
    """Whether a voice-over text is about as long as the clip allows (about 14 characters a second)."""
    return len(tts.spoken(text)) <= 14 * speed * 1.3 * max(1.0, total)
