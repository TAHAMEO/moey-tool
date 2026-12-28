"""Captions in another language than the one spoken (0.9.0): the voice stays, the words on the picture are translated.

Each sentence is translated as a whole by the connected AI model and shown while it is said, so the words appear with the
voice though their order differs. With a dub, the language spoken in the video can be chosen too: the new voice, the
original words.
"""

from __future__ import annotations

import re

#: code -> English name. All of them can be drawn with the fonts inside the tool.
LANGUAGES: dict[str, str] = {
    "en": "English", "hi": "Hindi", "ur": "Urdu", "ar": "Arabic", "bn": "Bengali", "cs": "Czech", "da": "Danish", "de": "German",
    "el": "Greek", "es": "Spanish", "fa": "Persian", "fi": "Finnish", "fil": "Filipino", "fr": "French", "gu": "Gujarati",
    "hu": "Hungarian", "id": "Indonesian", "it": "Italian", "kn": "Kannada", "ml": "Malayalam", "mr": "Marathi", "ms": "Malay",
    "ne": "Nepali", "nl": "Dutch", "pa": "Punjabi (Gurmukhi script)", "pl": "Polish", "pt": "Portuguese (Brazil)", "ro": "Romanian", "ru": "Russian",
    "sv": "Swedish", "sw": "Swahili", "ta": "Tamil", "te": "Telugu", "tr": "Turkish", "uk": "Ukrainian", "vi": "Vietnamese"}
#: The script each is written in, where it isn't Latin: an answer in another script is no translation.
SCRIPTS = {"hi": "devanagari", "mr": "devanagari", "ne": "devanagari", "ur": "arabic", "ar": "arabic", "fa": "arabic", "bn": "bengali", "pa": "gurmukhi",
           "gu": "gujarati", "ta": "tamil", "te": "telugu", "kn": "kannada", "ml": "malayalam", "ru": "cyrillic", "uk": "cyrillic", "el": "greek"}


def short(language: str | None) -> str:
    return (language or "").split("-")[0].lower()


def plain_name(code: str) -> str:
    return LANGUAGES[code].split(" (")[0]


def translate(said: list, language: str, *, names: list[str] | None = None, job_id=None, project_id=None, source: str = "", say=None, check=None) -> str:
    """Fill in ``translated`` of each line; returns the model that did it. Without a connected model the free translator on this computer
    does it (0.12.0); ``say`` and ``check`` are for its one download."""
    from ..media.speech import script_of
    from ..providers.base import ChatMessage, NoProviderAvailable
    from ..providers.hub import TaskSpec, hub
    from ..security.untrusted import GUARD_INSTRUCTION, fence
    from .narration import CantTranslate, _Translated

    model, wanted = "", SCRIPTS.get(language, "latin")
    keep = f" Keep these names as they are said, written the way this language writes them: {', '.join(names[:30])}." if names else ""
    for first in range(0, len(said), 24):
        part = said[first:first + 24]
        numbered = "\n".join(f"{n}. {x.text}" for n, x in enumerate(part, 1))
        messages = [ChatMessage("system", (
            f"You translate the captions of a short video into {LANGUAGES[language]}. Keep the meaning, the tone and the jokes; write it "
            "the way people of that language really say it, not word for word, and no longer than the original. Keep the sentence marks. "
            f"A line may be half a sentence: translate just that half.{keep} "
            f'Answer with JSON only: {{"lines": [exactly {len(part)} strings, in the same order]}}. {GUARD_INSTRUCTION}')),
            ChatMessage("user", fence("lines", numbered, 9000))]
        try:
            for attempt in range(2):
                parsed, result = hub.complete_json(TaskSpec(
                    "caption_translate", quality=3, temperature=0.2 + 0.2 * attempt, max_tokens=3000, job_id=job_id, project_id=project_id,
                    timeout_s=240, cache_ttl_s=0 if attempt else 7 * 24 * 3600), messages, _Translated)
                got = [re.sub(r"^\s*(\d+[.)]\s+)", "", " ".join(x.split())) for x in parsed.lines]
                right = len(got) == len(part) and all(got) and script_of(" ".join(got)) == wanted
                if right and (language == "en" or got != [x.text for x in part]):
                    break
            else:
                raise CantTranslate(f"The AI model ({result.model}) didn't translate the captions into {plain_name(language)}. Try a stronger model (Connections).")
        except NoProviderAvailable as exc:
            from . import offline_translate

            try:
                for line, text in zip(said[first:], offline_translate.translate([x.text for x in said[first:]], language, source=source, say=say, check=check), strict=True):
                    line.translated = text
            except offline_translate.NotPossible as why:
                raise CantTranslate(str(why)) from exc
            return offline_translate.NAME
        for line, text in zip(part, got, strict=True):
            line.translated = text
        model = result.model
    return model


def captions(spoken: list[dict], total: float, language: str, *, names: list[str] | None = None, job_id=None, project_id=None, source: str = "", say=None, check=None) -> tuple[list[dict], str]:
    """The words to show (on the clip's time) for the words that are ``spoken``, and a note for the report."""
    from .narration import _timed, lines

    said = lines(spoken, total)
    if not said:
        return [], ""
    model = translate(said, language, names=names, job_id=job_id, project_id=project_id, source=source, say=say, check=check)
    out: list[dict] = []
    for n, line in enumerate(said):
        inside = [w for w in spoken if line.start - 0.001 <= w["start"] < line.end - 0.001]
        until = inside[-1]["end"] if inside else line.end
        nxt = said[n + 1].start if n + 1 < len(said) else total
        # a longer translation may stay until the next line starts, so it can be read
        need = len(line.translated) / 17.0
        end = min(nxt - 0.04, max(until, min(line.start + need, until + 1.2)), total)
        out += _timed(line.translated, line.start, max(0.3, end - line.start))
    from . import offline_translate

    look = [line.translated for line in said if model == offline_translate.NAME and offline_translate.doubtful(line.text, line.translated)]
    note = f"captions in {plain_name(language)} (translated by {model}" + ("; read them once before you post" if model == offline_translate.NAME else "") + ")"
    return out, note + (f". Look at the numbers in: “{'”, “'.join(look[:3])}”" if look else "")
