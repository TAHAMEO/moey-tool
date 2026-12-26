"""The caption style names, in one place (the renderer's presets live in vendor/autoclip/captions.py;
tests check both lists agree)."""

from __future__ import annotations

from typing import Literal

CaptionStyleName = Literal["signature", "bold_pop", "karaoke_fill", "clean_lower", "boxed", "kinetic", "word_pop", "highlight",
                           "smooth", "rise", "bounce", "typewriter", "one_word", "hollow",
                           "word_box", "lyrics", "glow_word", "flip", "zoom_line", "editorial",
                           "stack", "sticker", "wave", "decode", "focus", "bubble", "glass", "shine", "roll"]
CAPTION_STYLES: tuple[str, ...] = CaptionStyleName.__args__
#: Plain-language names (Brain Chat, assistant).
STYLE_NAMES = {"signature": "signature", "bold_pop": "bold pop", "karaoke_fill": "karaoke", "clean_lower": "clean lower-third", "boxed": "boxed",
               "kinetic": "kinetic", "word_pop": "word pop", "highlight": "highlighter",
               "smooth": "smooth (Apple-style)", "rise": "rise", "bounce": "bounce", "typewriter": "typewriter",
               "one_word": "one word", "hollow": "hollow fill", "word_box": "word box", "lyrics": "lyrics",
               "glow_word": "glow word", "flip": "flip", "zoom_line": "zoom line", "editorial": "editorial serif",
               "stack": "stack", "sticker": "sticker", "wave": "wave", "decode": "decode", "focus": "focus", "bubble": "speech bubble", "glass": "glass", "shine": "shine", "roll": "rolling words"}
#: Chat phrases -> style, most specific first.
STYLE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("signature", r"\bsignature\b|house style|clipforge style"),
    ("word_box", r"word[- ]box|box (on|behind|around) (each|every|the) word"),
    ("lyrics", r"\blyrics?\b"),
    ("glow_word", r"\bglow(ing)?\b"),
    ("flip", r"\bflip(ping)?\b"),
    ("zoom_line", r"zoom[- ]line|\btrailer\b"),
    ("editorial", r"\beditorial\b|\bserif\b|\belegant\b"),
    ("stack", r"\bstack(ed)?\b"),
    ("sticker", r"\bstickers? (captions?|words?|style|text)\b|paper cut"),
    ("wave", r"\bwav(e|y)\b"),
    ("shine", r"\bshin(y|e|ing)\b"),
    ("roll", r"\b(roll|rotat)(s|e|ing)?\b"),
    ("decode", r"\bdecod(e|ing)\b|\bhacker\b|scrambl"),
    ("focus", r"\bfocus (captions?|words?|style|text)\b"),
    ("bubble", r"\bbubble\b"),
    ("glass", r"\bglass\b"),
    ("smooth", r"\bsmooth\b|apple|clean motion"),
    ("word_pop", r"word[- ]by[- ]word|word[- ]pop|pop[- ]in"),
    ("highlight", r"\bhighlighter\b|\bmarker\b|\bhighlight(ed)? (words?|captions?|style)\b"),
    ("kinetic", r"kinetic|animated captions"),
    ("karaoke_fill", r"karaoke"),
    ("boxed", r"\bbox(ed)?\b"),
    ("clean_lower", r"\bclean\b|minimal|lower[- ]third"),
    ("bold_pop", r"\bbold\b|\bpop\b|big captions"),
)
