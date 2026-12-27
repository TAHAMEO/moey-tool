"""Caption generation — word timings to burned-in ASS subtitles.

Word grouping decides readability; ASS styling decides whether it looks like a
real short or like a subtitle track. Four presets cover the range from
attention-grabbing to professional.

Per-word animation (Bold Pop, Boxed) is done by emitting one Dialogue event per
word, each showing the whole caption group with the active word overridden.
That's how libass does word highlighting — there's no per-glyph timeline — and
it's why event counts look high relative to word counts.
"""

from __future__ import annotations

import functools
import json

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import pysubs2

from .transcript import Word

log = logging.getLogger(__name__)

FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"  # CLIPFORGE: shared font dir

#: Words are grouped into caption events; more than this is hard to read at a
#: glance on a phone.
DEFAULT_MAX_WORDS = 4
#: A pause longer than this ends a caption group regardless of word count.
DEFAULT_MAX_GAP_S = 0.4

#: Reference canvas. Styles are authored against this and scaled to the real
#: output size, so a preset looks identical at 9:16, 1:1, and 16:9.
REFERENCE_HEIGHT = 1920


def hex_to_ass(colour: str, alpha: int = 0) -> pysubs2.Color:
    """Convert ``#RRGGBB`` to a pysubs2 colour.

    ASS stores colours as ``&HAABBGGRR`` — alpha first, then reversed RGB.
    pysubs2 handles the byte order; we only translate from hex.
    """
    r, g, b = _rgb(colour)
    return pysubs2.Color(r, g, b, alpha)


def _rgb(colour: str) -> tuple[int, int, int]:
    value = colour.lstrip("#")
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB, got {colour!r}")
    return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def ass_colour_override(colour: str) -> str:
    r"""Format ``#RRGGBB`` as an inline ASS colour value, e.g. ``&H00E5FF&``.

    Inline ``\c`` overrides take the raw ``&HBBGGRR&`` form — reversed byte
    order and no alpha component, unlike the style-level colour fields.
    """
    r, g, b = _rgb(colour)
    return f"&H{b:02X}{g:02X}{r:02X}&"


@dataclass
class CaptionStyle:
    """A caption preset."""

    key: str
    label: str
    description: str

    font: str = "Anton"
    font_file: str = "Anton-Regular.ttf"
    #: Font size as a fraction of frame height, so presets scale across ratios.
    size_ratio: float = 0.058
    primary: str = "#FFFFFF"
    #: Colour of the currently-spoken word. None disables per-word highlighting.
    accent: str | None = "#FFE500"
    outline: str = "#000000"
    outline_width: float = 4.0
    shadow: float = 0.0
    bold: bool = True
    all_caps: bool = True
    #: Distance from the bottom of the frame, as a fraction of height.
    margin_v_ratio: float = 0.24
    max_words: int = DEFAULT_MAX_WORDS
    #: "none" | "scale" | "karaoke"
    animation: str = "scale"
    #: Percentage the active word grows to. Only used when animation is "scale".
    scale_percent: int = 118
    #: Opaque background box behind the text (ASS BorderStyle 3).
    boxed: bool = False
    box_colour: str = "#000000"
    box_alpha: int = 40
    #: CLIPFORGE 0.7.15: colour of the clip's power words while they are not being spoken
    #: ("signature" style). None keeps them white.
    emphasis_colour: str | None = None
    #: CLIPFORGE 0.7.20: "none" | "shadow" | "glow" | "neon" | "lightning" (see FONT_EFFECTS).
    effect: str = "none"
    #: Colour of the glow ("glow", "neon", "lightning"); None picks one from the effect.
    glow_colour: str | None = None

    @property
    def font_path(self) -> Path:
        return font_path(self.font_file)


#: CLIPFORGE 0.7.20: caption fonts bundled in assets/fonts (all SIL OFL 1.1, Luckiest Guy Apache 2.0):
#: key -> (family name, file, what it suits).
FONTS: dict[str, tuple[str, str, str]] = {
    "anton": ("Anton", "Anton-Regular.ttf", "Tall and bold: the CLIPFORGE Signature look"),
    "bebas": ("Bebas Neue", "BebasNeue-Regular.ttf", "Tall, clean capitals: news and documentary"),
    "poppins_black": ("Poppins Black", "Poppins-Black.ttf", "Heavy and round: business and education creators"),
    "poppins": ("Poppins ExtraBold", "Poppins-ExtraBold.ttf", "Friendly and bold: podcasts and vlogs"),
    # one bold file under a name of its own: libass draws a variable font in its default (thin) weight, and an Inter
    # installed on the computer would be another size
    "inter": ("ClipForge Inter", "Inter-Bold.ttf", "Apple-style clean sans: minimal and aesthetic"),
    "luckiest": ("Luckiest Guy", "LuckiestGuy-Regular.ttf", "Playful cartoon: gaming and high energy"),
    "bangers": ("Bangers", "Bangers-Regular.ttf", "Comic-book: reactions and funny moments"),
    "archivo": ("Archivo Black", "ArchivoBlack-Regular.ttf", "Wide and strong: statements and quotes"),
    "lilita": ("Lilita One", "LilitaOne-Regular.ttf", "Soft and round: lifestyle and kids-friendly"),
    "righteous": ("Righteous", "Righteous-Regular.ttf", "Retro-futuristic: neon and glow looks"),
    # 0.7.20, second set (static weights made from the Google Fonts originals)
    "montserrat": ("Montserrat ExtraBold", "Montserrat-ExtraBold.ttf", "The most used Shorts caption font: clean and heavy"),
    "roboto": ("Roboto Black", "Roboto-Black.ttf", "Neutral and very readable: any topic"),
    "manrope": ("Manrope ExtraBold", "Manrope-ExtraBold.ttf", "Modern and smooth: Apple-like clean motion"),
    "outfit": ("Outfit Bold", "Outfit-Bold.ttf", "Geometric and friendly: lifestyle and tech"),
    "oswald": ("Oswald Bold", "Oswald-Bold.ttf", "Condensed and strong: sports and news"),
    "space_grotesk": ("Space Grotesk Bold", "SpaceGrotesk-Bold.ttf", "Techy and editorial: AI, startups, design"),
    "permanent_marker": ("Permanent Marker", "PermanentMarker-Regular.ttf", "Hand-written marker: personal and fun"),
    "caveat_brush": ("Caveat Brush", "CaveatBrush-Regular.ttf", "Brush hand-writing: vlogs and storytime"),
    "bowlby": ("Bowlby One", "BowlbyOne-Regular.ttf", "Extra heavy: big statements and memes"),
    "titan": ("Titan One", "TitanOne-Regular.ttf", "Bubbly and round: kids, food and fun"),
    # 0.8.0, third set: what Shorts, Reels and TikTok captions are set in now (docs/STYLE_GUIDE.md)
    "tiktok_sans": ("TikTok Sans Black", "TikTokSans-Black.ttf", "TikTok's own typeface: looks native in the feed"),
    "gabarito": ("Gabarito Black", "Gabarito-Black.ttf", "Rounded and punchy: today's creator captions"),
    "rubik": ("Rubik Black", "Rubik-Black.ttf", "Soft corners, very heavy: business and hype clips"),
    "kanit": ("Kanit Black", "Kanit-Black.ttf", "Loud and sporty: money, cars, motivation"),
    "barlow": ("Barlow Condensed Black", "BarlowCondensed-Black.ttf", "Condensed and strong: long words stay big"),
    "league_spartan": ("League Spartan Black", "LeagueSpartan-Black.ttf", "Geometric poster letters: statements"),
    "unbounded": ("Unbounded ExtraBold", "Unbounded-ExtraBold.ttf", "Wide and futuristic: tech, AI, crypto"),
    "bricolage": ("Bricolage Grotesque ExtraBold", "BricolageGrotesque-ExtraBold.ttf", "Editorial with character: design and culture"),
    "jakarta": ("Plus Jakarta Sans ExtraBold", "PlusJakartaSans-ExtraBold.ttf", "Clean start-up look: SaaS and education"),
    "instrument_serif": ("Instrument Serif", "InstrumentSerif-Regular.ttf", "Elegant thin serif: calm, luxury, aesthetic"),
    "dm_serif": ("DM Serif Display", "DMSerifDisplay-Regular.ttf", "Magazine serif: quotes, stories, luxury"),
    "fredoka": ("Fredoka Bold", "Fredoka-Bold.ttf", "Round and happy: family, food, pets"),
    "baloo": ("Baloo 2 ExtraBold", "Baloo2-ExtraBold.ttf", "Friendly and heavy: vlogs and comedy"),
    "alfa_slab": ("Alfa Slab One", "AlfaSlabOne-Regular.ttf", "Heavy slab: news, crime, history"),
    "russo": ("Russo One", "RussoOne-Regular.ttf", "Square and technical: gaming and cars"),
    "teko": ("Teko Bold", "Teko-Bold.ttf", "Very tall and narrow: sport and fight clips"),
    "bungee": ("Bungee", "Bungee-Regular.ttf", "Street-sign capitals: food, travel, events"),
    "nunito": ("Nunito Black", "Nunito-Black.ttf", "Soft and warm: wellness and parenting"),
    "courier": ("Courier Prime Bold", "CourierPrime-Bold.ttf", "Typewriter: confessions, true crime, scripts"),
    # 0.8.2, fourth set: memes, animation, retro and the newer creator look
    "sora": ("Sora ExtraBold", "Sora-ExtraBold.ttf", "Wide and modern: tech, AI, finance"),
    "figtree": ("Figtree Black", "Figtree-Black.ttf", "Clean and friendly: today's app and start-up look"),
    "syne": ("Syne ExtraBold", "Syne-ExtraBold.ttf", "Very wide art-gallery letters: fashion, music, design"),
    "lexend": ("Lexend ExtraBold", "Lexend-ExtraBold.ttf", "Made to be read fast: lessons and long captions"),
    "passion": ("Passion One", "PassionOne-Bold.ttf", "Heavy meme capitals: the free answer to Impact"),
    "pixel": ("Press Start 2P", "PressStart2P-Regular.ttf", "8-bit pixels: gaming and retro jokes"),
    "comic": ("Comic Neue Bold", "ComicNeue-Bold.ttf", "Comic hand-writing: memes and silly stories"),
    "black_ops": ("Black Ops One", "BlackOpsOne-Regular.ttf", "Stencil: army, action games, challenges"),
    "shrikhand": ("Shrikhand", "Shrikhand-Regular.ttf", "Fat retro italics: food, travel, 70s mood"),
    "rammetto": ("Rammetto One", "RammettoOne-Regular.ttf", "Thick cartoon letters: comedy and animation"),
    "rubik_mono": ("Rubik Mono One", "RubikMonoOne-Regular.ttf", "Huge square capitals: one-word punches"),
    "chango": ("Chango", "Chango-Regular.ttf", "Very fat and bubbly: kids, candy, jokes"),
    "vt323": ("VT323", "VT323-Regular.ttf", "Old computer screen: hacking, tech stories, VHS"),
}
#: CLIPFORGE 0.8.6: keys and files of the owner's own fonts (media/own_fonts.py) start with this.
OWN = "own_"


def own_font_dir() -> Path:
    from ...config import get_settings

    return get_settings().data_dir / "fonts"


def font_path(file: str) -> Path:
    """Where a caption font's file is: with the app, or with the owner's own."""
    return (own_font_dir() if file.startswith(OWN) else FONT_DIR) / file


def load_own_fonts() -> dict[str, tuple[str, str, str]]:
    """``FONTS`` with the owner's own fonts as they are now: the web app, the workers and the voice each run on their own, so
    whoever needs the list reads the folder again (a few small files)."""
    now: dict[str, tuple[str, str, str]] = {}
    for entry in sorted(own_font_dir().glob(f"{OWN}*.json")):
        try:
            e = json.loads(entry.read_text("utf-8"))
            if (entry.parent / e["file"]).is_file():
                now[e["key"]] = (e["family"], e["file"], e["note"])
        except (OSError, ValueError, KeyError):
            continue
    for key in [k for k in FONTS if k.startswith(OWN) and k not in now]:
        FONTS.pop(key, None)
    FONTS.update(now)
    return FONTS


#: Fonts drawn with bold on (the others are already as heavy as they should be: faux-bold would smear them).
BOLD_FONTS = {"anton", "poppins_black", "poppins", "inter"}

#: CLIPFORGE 0.7.20: caption effects. Glow-type effects draw a blurred, coloured copy of each line
#: under it (a second layer), so the words stay sharp and readable on top.
FONT_EFFECTS = {
    "none": "Outline only",
    "shadow": "Soft drop shadow",
    "glow": "Soft white glow",
    "neon": "Neon glow in the highlight colour",
    "lightning": "Electric blue glow that flickers in with each line",
    "glass": "A pane of glass behind the words (Apple style)",
    # CLIPFORGE 0.8.4: letters filled with a gradient from top to bottom
    "gold": "Gold letters",
    "chrome": "Chrome letters",
    "sunset": "Pink to orange letters",
    "ice": "White to ice-blue letters",
}
#: Gradient fills: colours from the top of the letters to the bottom.
GRADIENTS = {
    "gold": ("#FFF6C8", "#FFD84A", "#E79A12", "#FFE27A"),
    "chrome": ("#FFFFFF", "#C9D3E0", "#7F8CA0", "#F2F6FB"),
    "sunset": ("#FF4FA3", "#FF7A59", "#FFC247"),
    "ice": ("#FFFFFF", "#B9ECFF", "#4FC3F7"),
}
#: Glow colour when the style sets none.
EFFECT_GLOW = {"glow": "#FFFFFF", "lightning": "#38BDF8"}


PRESETS: dict[str, CaptionStyle] = {
    "bold_pop": CaptionStyle(
        key="bold_pop",
        label="Bold Pop",
        description="Chunky white with a heavy outline; the spoken word grows and turns yellow.",
        font="Anton",
        font_file="Anton-Regular.ttf",
        size_ratio=0.062,
        primary="#FFFFFF",
        accent="#FFE500",
        outline_width=5.0,
        all_caps=True,
        animation="scale",
        scale_percent=118,
        max_words=4,
    ),
    "karaoke_fill": CaptionStyle(
        key="karaoke_fill",
        label="Karaoke Fill",
        description="Words fill with colour exactly as they're spoken.",
        font="Anton",
        font_file="Anton-Regular.ttf",
        size_ratio=0.058,
        primary="#FFFFFF",
        accent="#31E981",
        outline_width=4.0,
        all_caps=True,
        animation="karaoke",
        max_words=5,
    ),
    "clean_lower": CaptionStyle(
        key="clean_lower",
        label="Clean Lower",
        description="Minimal lower third, no animation. For talks and professional cuts.",
        font="ClipForge Inter",
        font_file="Inter-Bold.ttf",
        size_ratio=0.034,
        primary="#FFFFFF",
        accent=None,
        outline_width=2.0,
        shadow=1.0,
        bold=False,
        all_caps=False,
        margin_v_ratio=0.10,
        animation="none",
        max_words=8,
    ),
    # CLIPFORGE: phrase-by-phrase Shorts captions; power words (chosen by the caller, see
    # clipforge/shorts/captions.py) are coloured and enlarged, and pop when spoken.
    "kinetic": CaptionStyle(
        key="kinetic",
        label="Kinetic",
        description="Large phrase-by-phrase captions; 1-3 power words per line pop in colour.",
        font="Anton",
        font_file="Anton-Regular.ttf",
        size_ratio=0.074,
        primary="#FFFFFF",
        accent="#FFE500",
        outline_width=7.0,
        shadow=2.0,
        all_caps=True,
        margin_v_ratio=0.22,
        animation="kinetic",
        scale_percent=128,
        max_words=3,
    ),
    # CLIPFORGE 2.0: words appear as they are spoken, each popping in; numbers in the accent colour.
    "word_pop": CaptionStyle(
        key="word_pop",
        label="Word pop",
        description="Words appear one by one as they are spoken, each with a quick pop.",
        font="Anton",
        font_file="Anton-Regular.ttf",
        size_ratio=0.068,
        primary="#FFFFFF",
        accent="#FFE500",
        outline_width=6.0,
        shadow=2.0,
        all_caps=True,
        margin_v_ratio=0.23,
        animation="reveal",
        scale_percent=108,
        max_words=4,
    ),
    # CLIPFORGE 2.0: the clip's power words get a highlighter-pen marker behind them.
    "highlight": CaptionStyle(
        key="highlight",
        label="Highlighter",
        description="Clean captions; the key words of each line are marked like a highlighter pen.",
        font="Anton",
        font_file="Anton-Regular.ttf",
        size_ratio=0.060,
        primary="#FFFFFF",
        accent="#FFE500",
        outline_width=5.0,
        all_caps=True,
        margin_v_ratio=0.24,
        animation="highlight",
        scale_percent=106,
        max_words=4,
    ),
    # CLIPFORGE 0.7.15: the house style, from what the most-watched clips do (bold white capitals on a
    # heavy outline, 1-4 words on ONE line, the spoken word in yellow with a quick pop, the clip's key
    # words in green, each new line popping in). See docs/STYLE_GUIDE.md.
    "signature": CaptionStyle(
        key="signature",
        label="Signature",
        description="The CLIPFORGE look: one bold line at a time, the spoken word pops in yellow, key words in green.",
        font="Anton",
        font_file="Anton-Regular.ttf",
        size_ratio=0.064,
        primary="#FFFFFF",
        accent="#FFE500",
        outline_width=6.5,
        shadow=3.0,
        all_caps=True,
        margin_v_ratio=0.26,
        animation="signature",
        scale_percent=112,
        max_words=4,
        emphasis_colour="#3CF07A",
    ),
    # CLIPFORGE 0.7.20: Apple-style clean motion: sentence case, no heavy outline, each word fades
    # in from a soft blur as it is spoken; the line glides in.
    "smooth": CaptionStyle(
        key="smooth",
        label="Smooth",
        description="Clean words that fade in from a soft blur as they are spoken, like Apple's motion graphics.",
        font="ClipForge Inter",
        font_file="Inter-Bold.ttf",
        size_ratio=0.056,
        primary="#FFFFFF",
        accent="#FFFFFF",
        outline_width=1.6,
        shadow=4.0,
        all_caps=False,
        margin_v_ratio=0.25,
        animation="smooth",
        scale_percent=100,
        max_words=5,
        effect="shadow",
    ),
    # CLIPFORGE 0.7.20: each word rises out of the line as it is spoken (grows up from the baseline).
    "rise": CaptionStyle(
        key="rise",
        label="Rise",
        description="Each word rises up out of the line as it is spoken.",
        font="Montserrat ExtraBold",
        font_file="Montserrat-ExtraBold.ttf",
        size_ratio=0.058,
        primary="#FFFFFF",
        accent="#FFE500",
        outline_width=5.0,
        shadow=2.0,
        bold=False,
        all_caps=True,
        margin_v_ratio=0.25,
        animation="rise",
        scale_percent=100,
        max_words=4,
    ),
    # CLIPFORGE 0.7.30: four more of the looks clippers use most.
    "bounce": CaptionStyle(
        key="bounce", label="Bounce",
        description="The spoken word drops in big and bounces into place in the accent colour.",
        font="Poppins Black", font_file="Poppins-Black.ttf", size_ratio=0.056, primary="#FFFFFF", accent="#FFE500",
        outline_width=5.0, shadow=3.0, bold=False, all_caps=True, margin_v_ratio=0.25, animation="bounce",
        scale_percent=100, max_words=3),
    "typewriter": CaptionStyle(
        key="typewriter", label="Typewriter",
        description="Each word types itself out letter by letter as it is spoken. Stories and calm talk.",
        font="ClipForge Inter", font_file="Inter-Bold.ttf", size_ratio=0.052, primary="#FFFFFF", accent="#FFFFFF",
        outline_width=3.0, shadow=3.0, all_caps=False, margin_v_ratio=0.25, animation="typewriter",
        scale_percent=100, max_words=5),
    "one_word": CaptionStyle(
        key="one_word", label="One word",
        description="One huge word at a time, punched in as it is said. Fast, high-energy clips.",
        font="Anton", font_file="Anton-Regular.ttf", size_ratio=0.085, primary="#FFFFFF", accent="#FFE500",
        outline_width=6.0, shadow=3.0, all_caps=True, margin_v_ratio=0.3, animation="kinetic",
        scale_percent=118, max_words=1),
    "hollow": CaptionStyle(
        key="hollow", label="Hollow fill",
        description="The line shows as outlines; each word fills with colour as it is spoken.",
        font="Montserrat ExtraBold", font_file="Montserrat-ExtraBold.ttf", size_ratio=0.058, primary="#FFFFFF",
        accent="#FFFFFF", outline_width=3.5, shadow=0.0, bold=False, all_caps=True, margin_v_ratio=0.25,
        animation="hollow", scale_percent=100, max_words=4),
    # CLIPFORGE 0.8.0: six more of the caption motions used most on Shorts, Reels and TikTok.
    "word_box": CaptionStyle(
        key="word_box", label="Word box",
        description="A coloured rounded box jumps from word to word as they are spoken.",
        font="Montserrat ExtraBold", font_file="Montserrat-ExtraBold.ttf", size_ratio=0.054, primary="#FFFFFF",
        accent="#7C3AED", outline_width=5.0, shadow=2.0, bold=False, all_caps=True, margin_v_ratio=0.25,
        animation="word_box", scale_percent=106, max_words=3),
    "lyrics": CaptionStyle(
        key="lyrics", label="Lyrics",
        description="The whole line is there, dimmed; each word lights up as it is spoken and stays lit.",
        font="Plus Jakarta Sans ExtraBold", font_file="PlusJakartaSans-ExtraBold.ttf", size_ratio=0.052,
        primary="#FFFFFF", accent="#FFFFFF", outline_width=2.0, shadow=4.0, bold=False, all_caps=False,
        margin_v_ratio=0.25, animation="lyrics", scale_percent=100, max_words=5),
    "glow_word": CaptionStyle(
        key="glow_word", label="Glow word",
        description="The spoken word lights up with a soft glow in the accent colour.",
        font="Gabarito Black", font_file="Gabarito-Black.ttf", size_ratio=0.062, primary="#FFFFFF",
        accent="#FFE500", outline_width=4.0, shadow=2.0, bold=False, all_caps=True, margin_v_ratio=0.25,
        animation="glow_word", scale_percent=108, max_words=4),
    "flip": CaptionStyle(
        key="flip", label="Flip",
        description="Each word flips up into place as it is spoken.",
        font="League Spartan Black", font_file="LeagueSpartan-Black.ttf", size_ratio=0.062, primary="#FFFFFF",
        accent="#FFE500", outline_width=5.0, shadow=2.0, bold=False, all_caps=True, margin_v_ratio=0.25,
        animation="flip", scale_percent=100, max_words=4),
    "zoom_line": CaptionStyle(
        key="zoom_line", label="Zoom line",
        description="Each line lands from a big soft blur, then holds still. Hype and trailers.",
        font="Anton", font_file="Anton-Regular.ttf", size_ratio=0.070, primary="#FFFFFF", accent="#FFE500",
        outline_width=5.0, shadow=3.0, all_caps=True, margin_v_ratio=0.27, animation="zoom_line",
        scale_percent=100, max_words=3),
    "editorial": CaptionStyle(
        key="editorial", label="Editorial",
        description="Quiet serif lines that fade in and out, no word effects. Luxury, stories, aesthetic edits.",
        font="Instrument Serif", font_file="InstrumentSerif-Regular.ttf", size_ratio=0.050, primary="#FFFFFF",
        accent="#FFFFFF", outline_width=1.2, shadow=3.0, bold=False, all_caps=False, margin_v_ratio=0.24,
        animation="editorial", scale_percent=100, max_words=6),
    # CLIPFORGE 0.8.4: seven more, drawn from what the captions people stop for do now.
    "stack": CaptionStyle(
        key="stack", label="Stack",
        description="Words stack up on their own lines; the word that matters is huge.",
        font="Montserrat ExtraBold", font_file="Montserrat-ExtraBold.ttf", size_ratio=0.046, primary="#FFFFFF",
        accent="#FFE500", outline_width=3.5, shadow=4.0, bold=False, all_caps=False, margin_v_ratio=0.24,
        animation="stack", scale_percent=190, max_words=5),
    "sticker": CaptionStyle(
        key="sticker", label="Sticker",
        description="Dark words cut out like a paper sticker, stuck on a little crooked.",
        font="Gabarito Black", font_file="Gabarito-Black.ttf", size_ratio=0.056, primary="#141414",
        accent="#FF3B6B", outline="#FFFFFF", outline_width=13.0, shadow=5.0, bold=False, all_caps=False,
        margin_v_ratio=0.25, animation="sticker", scale_percent=100, max_words=3),
    "wave": CaptionStyle(
        key="wave", label="Wave",
        description="A wave runs through the letters of the spoken word.",
        font="Lilita One", font_file="LilitaOne-Regular.ttf", size_ratio=0.062, primary="#FFFFFF",
        accent="#38E1FF", outline_width=5.0, shadow=3.0, bold=False, all_caps=False, margin_v_ratio=0.25,
        animation="wave", scale_percent=128, max_words=4),
    "shine": CaptionStyle(
        key="shine", label="Shine",
        description="A light runs through the spoken word, letter by letter, like light on metal.",
        font="Poppins ExtraBold", font_file="Poppins-ExtraBold.ttf", size_ratio=0.056, primary="#FFFFFF",
        accent="#FFC93C", outline_width=3.5, shadow=4.0, bold=False, all_caps=False, margin_v_ratio=0.25,
        animation="shine", scale_percent=106, max_words=4),
    "roll": CaptionStyle(
        key="roll", label="Roll",
        description="One word at a time rolls into the same place, like a counter wheel.",
        font="Montserrat ExtraBold", font_file="Montserrat-ExtraBold.ttf", size_ratio=0.082, primary="#FFFFFF",
        accent="#FFFFFF", outline_width=4.0, shadow=4.0, bold=False, all_caps=True, margin_v_ratio=0.25,
        animation="roll", scale_percent=100, max_words=2),
    "decode": CaptionStyle(
        key="decode", label="Decode",
        description="Letters scramble like a code and lock into the word as it is spoken. Tech and mystery.",
        font="Space Grotesk Bold", font_file="SpaceGrotesk-Bold.ttf", size_ratio=0.054, primary="#FFFFFF",
        accent="#3CF07A", outline_width=3.5, shadow=3.0, bold=False, all_caps=True, margin_v_ratio=0.25,
        animation="decode", scale_percent=100, max_words=3),
    "focus": CaptionStyle(
        key="focus", label="Focus",
        description="Only the spoken word is sharp; the others wait out of focus, like a camera pulling focus.",
        font="Manrope ExtraBold", font_file="Manrope-ExtraBold.ttf", size_ratio=0.056, primary="#FFFFFF",
        accent="#FFFFFF", outline_width=1.5, shadow=3.0, bold=False, all_caps=False, margin_v_ratio=0.25,
        animation="focus", scale_percent=106, max_words=4),
    "bubble": CaptionStyle(
        key="bubble", label="Bubble",
        description="The line sits in a rounded speech bubble; words appear in it as they are spoken.",
        font="Figtree Black", font_file="Figtree-Black.ttf", size_ratio=0.048, primary="#FFFFFF",
        accent="#2F7BFF", outline_width=0.0, shadow=0.0, bold=False, all_caps=False, margin_v_ratio=0.25,
        animation="bubble", scale_percent=100, max_words=5),
    "glass": CaptionStyle(
        key="glass", label="Glass",
        description="A rounded pane of clear glass behind the line; the spoken word lights up on it.",
        font="Plus Jakarta Sans ExtraBold", font_file="PlusJakartaSans-ExtraBold.ttf", size_ratio=0.048, primary="#FFFFFF",
        accent="#FFE500", outline_width=0.0, shadow=0.0, bold=False, all_caps=False, margin_v_ratio=0.25,
        animation="glass", scale_percent=100, max_words=4),
    "boxed": CaptionStyle(
        key="boxed",
        label="Boxed",
        description="High-contrast text on a solid block. Readable on any footage.",
        font="Anton",
        font_file="Anton-Regular.ttf",
        size_ratio=0.052,
        primary="#FFFFFF",
        accent="#FF4D4D",
        outline_width=12.0,        # libass draws the band as wide as the outline: with 0 there was none (until 0.8.4)
        all_caps=True,
        animation="scale",
        scale_percent=112,
        max_words=4,
        boxed=True,
        box_colour="#000000",
        box_alpha=30,
    ),
}

DEFAULT_STYLE = "bold_pop"


def get_style(key: str) -> CaptionStyle:
    style = PRESETS.get(key)
    if style is None:
        raise ValueError(f"Unknown caption style {key!r}. Available: {', '.join(PRESETS)}")
    return style


# --------------------------------------------------------------------------
# Grouping
# --------------------------------------------------------------------------


@dataclass
class CaptionGroup:
    words: list[Word] = field(default_factory=list)

    @property
    def start(self) -> float:
        return self.words[0].start if self.words else 0.0

    @property
    def end(self) -> float:
        return self.words[-1].end if self.words else 0.0

    @property
    def text(self) -> str:
        return " ".join(w.text.strip() for w in self.words)


#: CLIPFORGE 0.7.60: words a caption should not end on (it reads as cut off: "the best part of /
#: the video"). A group ending on one gives it to the next group when that still fits.
WEAK_ENDINGS = frozenset(["a", "an", "the", "of", "to", "in", "on", "at", "by", "for", "from", "with", "into", "onto", "about", "as", "and", "or", "but", "nor", "so", "if", "than", "that", "this", "these", "those", "my", "your", "his", "her", "its", "our", "their", "is", "are", "was", "were", "be", "been", "am", "i", "you", "he", "she", "we", "they", "it's", "i'm", "you're", "we're", "they're", "don't", "can't", "won't", "very", "just"])


def _clean(word: Word) -> str:
    return word.text.strip().strip(".,!?;:\"'").lower()


def _chars(words: list[Word]) -> int:
    return len(" ".join(w.text.strip() for w in words))


def _split_phrase(words: list[Word], max_words: int, max_chars: int) -> list[list[Word]]:
    """One phrase (no sentence end or pause inside) into caption groups, the breaks chosen together
    (CLIPFORGE 0.7.60): groups of nearly equal size (5 words with a limit of 4 are 3 + 2, not 4 + a
    lone word), and a group does not end on "the", "and", "of", "that" when another split avoids it."""
    n = len(words)
    if n <= max_words and (max_chars <= 0 or _chars(words) <= max_chars):
        return [words]
    limit = max(1, max_words)
    groups_needed = -(-n // limit)
    ideal = n / groups_needed
    weak = [_clean(w) in WEAK_ENDINGS for w in words]
    inf = float("inf")
    best: list[float] = [0.0] + [inf] * n
    back = [0] * (n + 1)
    for end in range(1, n + 1):
        for begin in range(end - 1, max(0, end - limit) - 1, -1):  # ties: the longer group first
            if best[begin] == inf:
                continue
            group = words[begin:end]
            size = end - begin
            if max_chars > 0 and size > 1 and _chars(group) > max_chars:
                continue
            cost = best[begin] + 1.0 + (size - ideal) ** 2
            if end < n and weak[end - 1]:
                cost += 6.0
            if size == 1 and n > 1:
                cost += 4.0
            if cost < best[end]:
                best[end], back[end] = cost, begin
    out: list[list[Word]] = []
    end = n
    while end > 0:
        out.append(words[back[end]:end])
        end = back[end]
    return out[::-1]


def group_words(
    words: list[Word],
    *,
    max_words: int = DEFAULT_MAX_WORDS,
    max_gap_s: float = DEFAULT_MAX_GAP_S,
    max_chars: int = 0,
) -> list[CaptionGroup]:
    """Split words into caption-sized groups.

    Breaks on three signals, in priority order: sentence-ending punctuation, a
    pause longer than ``max_gap_s``, and the size limits (``max_words``, and
    ``max_chars`` so every caption stays on ONE line: a line that wrapped to two
    made the caption jump up and back down, CLIPFORGE 0.7.15). Punctuation first
    means a caption rarely spans two sentences, which reads badly even when the
    timing is correct. CLIPFORGE 0.7.60: within a phrase the groups are balanced
    (no lone last word) and never end on a word like "the" or "of".
    """
    phrases: list[list[Word]] = []
    current: list[Word] = []
    for index, word in enumerate(words):
        if current and word.start - current[-1].end > max_gap_s:
            phrases.append(current)
            current = []
        current.append(word)
        if word.ends_sentence and index != len(words) - 1:
            phrases.append(current)
            current = []
    if current:
        phrases.append(current)
    groups: list[CaptionGroup] = []
    for phrase in phrases:
        groups += [CaptionGroup(words=g) for g in _split_phrase(phrase, max_words, max_chars)]
    return [g for g in groups if g.words]


# --------------------------------------------------------------------------
# ASS generation
# --------------------------------------------------------------------------

STYLE_NAME = "AutoClip"


def build_ass(
    words: list[Word],
    style: CaptionStyle,
    *,
    width: int,
    height: int,
    time_offset_s: float = 0.0,
    emphasis=None,
    placement=None,
) -> pysubs2.SSAFile:
    """Build an ASS subtitle file for a clip.

    ``placement`` (CLIPFORGE 0.7.15): ``f(start_s, end_s, block_ratio) -> margin ratio | None`` moves a
    caption line up or down (distance from the bottom, share of the height) so it stays off faces.

    ``emphasis`` (kinetic style): ``f(tokens) -> indices`` of the power words of one line.

    ``time_offset_s`` is subtracted from every timestamp, so absolute transcript
    times become clip-relative ones.

    Preconditions:
        words are in chronological order and carry start/end timings.
    """
    subs = pysubs2.SSAFile()
    subs.info["PlayResX"] = str(width)
    subs.info["PlayResY"] = str(height)
    subs.info["ScaledBorderAndShadow"] = "yes"
    # CLIPFORGE 0.7.15: never wrap (WrapStyle 2); lines are grouped to fit one line instead, and a
    # single word too wide for the frame is drawn with a smaller copy of the style.
    subs.info["WrapStyle"] = "2"

    scale = height / REFERENCE_HEIGHT
    subs.styles[STYLE_NAME] = _build_ass_style(style, height=height, scale=scale)
    max_chars = line_chars(style, width=width, height=height)

    # CLIPFORGE 0.8.4: a line never runs over a change of layout (split-screen): its place would be wrong after it
    groups, start = [], 0
    for cut in [*getattr(placement, "breaks", ()), float("inf")]:
        end = next((i for i in range(start, len(words)) if words[i].start - time_offset_s >= cut - 0.12), len(words))
        groups += group_words(words[start:end], max_words=style.max_words, max_chars=max_chars)
        start = end

    for group in groups:
        first = len(subs.events)
        if style.animation == "kinetic":
            power = emphasis([w.text for w in group.words]) if emphasis else []
            subs.events.extend(_kinetic_events(group, style, time_offset_s, set(power)))
        elif style.animation == "reveal":
            subs.events.extend(_reveal_events(group, style, time_offset_s))
        elif style.animation == "rise":
            power = emphasis([w.text for w in group.words]) if emphasis else []
            subs.events.extend(_rise_events(group, style, time_offset_s, set(power)))
        elif style.animation in _WORD_MAKERS:
            power = emphasis([w.text for w in group.words]) if emphasis else []
            maker = _WORD_MAKERS[style.animation]
            subs.events.extend(maker(group, style, time_offset_s, set(power)))
        elif style.animation == "smooth":
            power = emphasis([w.text for w in group.words]) if emphasis else []
            subs.events.extend(_smooth_events(group, style, time_offset_s, set(power)))
        elif style.animation == "highlight":
            power = emphasis([w.text for w in group.words]) if emphasis else []
            subs.events.extend(_highlight_events(group, style, time_offset_s, set(power)))
        elif style.animation == "karaoke":
            subs.events.append(_karaoke_event(group, style, time_offset_s))
        elif style.animation == "scale" and style.accent:
            subs.events.extend(_per_word_events(group, style, time_offset_s))
        elif style.animation == "signature":
            power = emphasis([w.text for w in group.words]) if emphasis else []
            subs.events.extend(_signature_events(group, style, time_offset_s, set(power)))
        else:
            subs.events.append(_static_event(group, style, time_offset_s))
        events = subs.events[first:]
        chars = len(group.text)
        if max_chars and chars > max_chars:
            # One word wider than the frame: a smaller copy of the style, so it still fits one line.
            factor = max_chars / chars
            name = f"{STYLE_NAME}{round(factor * 100)}"
            if name not in subs.styles:
                small = subs.styles[STYLE_NAME].copy()
                small.fontsize = max(8, round(small.fontsize * factor))
                subs.styles[name] = small
            for event in events:
                event.style = name
        if placement is not None:
            margin = placement(group.start - time_offset_s, group.end - time_offset_s, style.size_ratio * 1.3)
            if margin is not None:
                for event in events:
                    event.marginv = round(height * margin)
        if style.effect in ("glow", "neon", "lightning"):
            _add_glow(subs, events, style, scale)
        elif style.animation in ("bubble", "glass") or style.effect == "glass":
            _add_panel(subs, group, events, style, width=width, height=height, glass=style.animation != "bubble")
        elif style.effect in GRADIENTS and style.animation not in _NO_GRADIENT and not style.boxed:
            _add_gradient(subs, events, style, width, height)

    return subs


def fill_colour(a: tuple[int, int, int], b: tuple[int, int, int], share: float) -> str:
    """The colour between two, written the ASS way (blue, green, red)."""
    r, g, bl = (round(x + (y - x) * share) for x, y in zip(a, b, strict=True))
    return f"{bl:02X}{g:02X}{r:02X}"


def _add_gradient(subs: pysubs2.SSAFile, events: list[pysubs2.SSAEvent], style: CaptionStyle, width: int, height: int,
                  slices: int = 10) -> None:
    """CLIPFORGE 0.8.4: the line again on top without its outline, once per horizontal slice, each slice in its
    colour of the gradient. The spoken and the key words keep their own colours."""
    stops = GRADIENTS[style.effect]
    for event in events:
        base = subs.styles[event.style]
        rows = event.text.count("\\N") + 1
        size = base.fontsize
        bottom = height - (event.marginv or base.marginv) - 0.16 * size
        top = bottom - 0.74 * size - (rows - 1) * size * (style.scale_percent / 100 if style.animation == "stack" else 1.0)
        # 0.8.7: every slice is pinned to the line's own place: libass moved lines of one layer out of each other's way, so the
        # slices stood above one another as stripes, over the face
        placed = "\\pos(" in event.text or "\\move(" in event.text
        pin = "" if placed else f"\\an2\\pos({width // 2},{height - (event.marginv or base.marginv)})"
        for k in range(slices):
            at = k / (slices - 1) * (len(stops) - 1)
            i = min(int(at), len(stops) - 2)
            a, b = _rgb(stops[i]), _rgb(stops[i + 1])
            name = f"{event.style}Fill{k}"
            if name not in subs.styles:
                fill = base.copy()
                fill.primarycolor = pysubs2.Color(*(round(x + (y - x) * (at - i)) for x, y in zip(a, b, strict=True)))
                fill.outline = fill.shadow = 0
                subs.styles[name] = fill
            y0 = 0 if k == 0 else round(top + (bottom - top) * k / slices)
            y1 = height if k == slices - 1 else round(top + (bottom - top) * (k + 1) / slices)
            copy = event.copy()
            copy.style, copy.layer = name, 2
            # white words are filled too; a spoken or key word in a colour of its own keeps it
            colour = f"&H{fill_colour(a, b, at - i)}&"
            copy.text = f"{{{pin}\\clip(0,{y0},{width},{y1})}}" + event.text.replace("\\c&HFFFFFF&", f"\\c{colour}").replace("\\1c&HFFFFFF&", f"\\1c{colour}")
            subs.events.append(copy)


def _add_glow(subs: pysubs2.SSAFile, events: list[pysubs2.SSAEvent], style: CaptionStyle, scale: float) -> None:
    """CLIPFORGE 0.7.20: a blurred copy of each caption event under it (layer 0): its fill is
    transparent and its wide outline is the glow colour, so only the glow shows around the words.
    "lightning" flickers in on the first event of each line."""
    colour = style.glow_colour or (style.accent if style.effect == "neon" else EFFECT_GLOW.get(style.effect, "#FFFFFF"))
    blur = round(10 * scale, 1)
    for index, event in enumerate(events):
        name = f"{event.style}Glow"
        if name not in subs.styles:
            glow = subs.styles[event.style].copy()
            glow.primarycolor = hex_to_ass(style.primary, alpha=255)
            glow.secondarycolor = hex_to_ass(style.primary, alpha=255)
            glow.outlinecolor = hex_to_ass(colour, alpha=60)
            glow.outline = style.outline_width * scale + 9 * scale
            glow.shadow = 0
            glow.borderstyle = 1
            subs.styles[name] = glow
        tags = f"\\blur{blur}"
        if style.effect == "lightning" and index == 0:
            tags += "\\3a&HFF&\\t(0,60,\\3a&H20&)\\t(60,110,\\3a&HC0&)\\t(110,170,\\3a&H30&)\\t(170,260,\\3a&H50&)"
        copy = event.copy()
        copy.style, copy.layer = name, 0
        copy.text = "{" + tags + "}" + event.text.replace("{\\r}", "{\\r\\blur" + str(blur) + "}")
        event.layer = 1
        subs.events.append(copy)


#: Average width of a character as a share of the font size (capitals of the condensed display
#: fonts the presets use; wider for the plain fonts).
_CHAR_WIDTH = {"Anton": 0.47, "ClipForge Inter": 0.56}


@functools.lru_cache(maxsize=32)
def char_width(font_file: str, caps: bool) -> float | None:
    """CLIPFORGE 0.7.20: the average advance of a letter as a share of the font size, measured on the
    bundled font file (capitals, or mixed case), so lines fit with every font."""
    try:
        from PIL import ImageFont

        font = ImageFont.truetype(str(font_path(font_file)), 200)
        sample = "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if caps else "the quick brown fox jumps over lazy dog THE"
        return font.getlength(sample) / len(sample) / 200
    except Exception:
        return None


@functools.lru_cache(maxsize=32)
def cap_height(font_file: str) -> float | None:
    """CLIPFORGE 0.7.20: the height of a capital letter as a share of the font size (Anton 0.86,
    Poppins 0.71), so a caption keeps the same visible size whichever font is picked."""
    try:
        from PIL import ImageFont

        top, bottom = ImageFont.truetype(str(font_path(font_file)), 1000).getbbox("H")[1::2]
        return (bottom - top) / 1000
    except Exception:
        return None


@functools.lru_cache(maxsize=64)
def win_scale(font_file: str) -> float:
    """CLIPFORGE 0.8.0: libass makes a font's Windows line height (usWinAscent + usWinDescent) equal to
    the font size, so letters are drawn this many times smaller than a renderer that uses the em size."""
    try:
        from fontTools.ttLib import TTFont

        with TTFont(str(font_path(font_file)), lazy=True) as font:
            return max(1.0, (font["OS/2"].usWinAscent + font["OS/2"].usWinDescent) / font["head"].unitsPerEm)
    except Exception:
        return 1.0


#: Fonts added in 0.8.0: their line length is worked out from the size they are really drawn at. (The
#: older fonts keep the wider estimate their looks were tuned with.)
DRAWN_SIZE_FONTS = frozenset({
    "tiktok_sans", "gabarito", "rubik", "kanit", "barlow", "league_spartan", "unbounded", "bricolage", "jakarta",
    "instrument_serif", "dm_serif", "fredoka", "baloo", "alfa_slab", "russo", "teko", "bungee", "nunito", "courier"})


def _drawn_width(font_file: str) -> float:
    """How much narrower than ``char_width`` the letters are drawn (with 8 % kept in hand)."""
    if font_file.startswith(OWN) or font_file in {FONTS[k][1] for k in DRAWN_SIZE_FONTS}:
        return max(1.0, win_scale(font_file) * 0.92)
    return 1.0


def line_chars(style: CaptionStyle, *, width: int, height: int) -> int:
    """CLIPFORGE 0.7.15: how many characters fit on one caption line, the spoken word's pop included."""
    fontsize = height * style.size_ratio
    usable = width - 2 * round(height * 0.03) - 2 * style.outline_width * height / REFERENCE_HEIGHT
    grow = max(100, style.scale_percent) / 100
    measured = char_width(style.font_file, style.all_caps) if style.font not in _CHAR_WIDTH else None
    measured = measured / _drawn_width(style.font_file) if measured else None
    per_char = fontsize * (measured or _CHAR_WIDTH.get(style.font, 0.52)) * (
        1.0 if measured or style.all_caps or style.font in _CHAR_WIDTH else 0.95)
    return max(6, int(usable / (per_char * (1 + (grow - 1) / 2))))


def _build_ass_style(style: CaptionStyle, *, height: int, scale: float) -> pysubs2.SSAStyle:
    ass_style = pysubs2.SSAStyle()
    ass_style.fontname = style.font
    ass_style.fontsize = round(height * style.size_ratio)
    ass_style.primarycolor = hex_to_ass(style.primary)
    ass_style.secondarycolor = hex_to_ass(style.accent or style.primary)
    ass_style.outlinecolor = hex_to_ass(style.outline)
    ass_style.backcolor = hex_to_ass(style.box_colour, alpha=style.box_alpha)
    ass_style.bold = style.bold
    ass_style.outline = style.outline_width * scale
    ass_style.shadow = (max(style.shadow, 5.0) if style.effect == "shadow" else style.shadow) * scale
    # BorderStyle 3 draws an opaque box using backcolor instead of an outline.
    ass_style.borderstyle = 3 if style.boxed else 1
    if style.effect == "glass" or style.animation in ("bubble", "glass"):
        # CLIPFORGE 0.8.4: a rounded pane is drawn behind the line (_add_panel); before, every word had a
        # square grey box of its own and white words were hard to read on it
        ass_style.borderstyle = 1
        ass_style.outline = min(style.outline_width, 1.0) * scale
        ass_style.shadow = 0
    ass_style.alignment = pysubs2.Alignment.BOTTOM_CENTER
    ass_style.marginv = round(height * style.margin_v_ratio)
    ass_style.marginl = ass_style.marginr = round(height * 0.03)
    return ass_style


def _text_of(word: Word, style: CaptionStyle) -> str:
    text = word.text.strip()
    return text.upper() if style.all_caps else text


def _event(start_s: float, end_s: float, text: str, offset: float) -> pysubs2.SSAEvent:
    return pysubs2.SSAEvent(
        start=pysubs2.make_time(s=max(0.0, start_s - offset)),
        end=pysubs2.make_time(s=max(0.0, end_s - offset)),
        text=text,
        style=STYLE_NAME,
    )


def _static_event(group: CaptionGroup, style: CaptionStyle, offset: float) -> pysubs2.SSAEvent:
    text = " ".join(_text_of(w, style) for w in group.words)
    return _event(group.start, group.end, text, offset)


def _karaoke_event(group: CaptionGroup, style: CaptionStyle, offset: float) -> pysubs2.SSAEvent:
    r"""Build a ``\kf`` karaoke line.

    ``\kf`` sweeps the fill across each word over its own duration; durations
    are in centiseconds, which is the unit ASS karaoke tags use.
    """
    parts: list[str] = []
    for index, word in enumerate(group.words):
        duration_cs = max(1, round(word.duration * 100))
        # Roll the inter-word gap into the preceding word so the sweep stays
        # locked to the audio instead of drifting late across the line.
        if index + 1 < len(group.words):
            gap = group.words[index + 1].start - word.end
            if 0 < gap < 0.5:
                duration_cs += round(gap * 100)
        parts.append(f"{{\\kf{duration_cs}}}{_text_of(word, style)}")

    return _event(group.start, group.end, " ".join(parts), offset)


def _per_word_events(
    group: CaptionGroup, style: CaptionStyle, offset: float
) -> list[pysubs2.SSAEvent]:
    """Emit one event per word, highlighting the active one.

    Every event renders the full group so the line stays stable on screen; only
    the emphasised word changes between them.
    """
    accent_tag = f"\\c{ass_colour_override(style.accent or style.primary)}"
    # 0.8.0: on a solid block only the colour changes: a bigger word also made its part of the block
    # taller, so the block had a bump that travelled along with the voice.
    scale = 100 if style.boxed else style.scale_percent
    events: list[pysubs2.SSAEvent] = []

    for active, word in enumerate(group.words):
        rendered: list[str] = []
        for index, other in enumerate(group.words):
            text = _text_of(other, style)
            if index == active:
                rendered.append(f"{{{accent_tag}\\fscx{scale}\\fscy{scale}}}{text}{{\\r}}")
            else:
                rendered.append(text)

        # Hold the last word until the group ends so the caption doesn't blink
        # out early when a word's measured end precedes the next word's start.
        end = word.end if active + 1 < len(group.words) else group.end
        next_start = group.words[active + 1].start if active + 1 < len(group.words) else end
        events.append(_event(word.start, max(end, next_start), " ".join(rendered), offset))

    return events


def _kinetic_events(
    group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]
) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE: one event per word. Power words stay in the accent colour, slightly larger,
    for the whole line, and pop to full size while they are spoken."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    rest = (style.scale_percent + 100) // 2
    events: list[pysubs2.SSAEvent] = []
    for active, word in enumerate(group.words):
        rendered: list[str] = []
        for index, other in enumerate(group.words):
            text = _text_of(other, style)
            if index in power and index == active:
                tags = f"{accent}\\fscx{rest}\\fscy{rest}\\t(0,90,\\fscx{style.scale_percent}\\fscy{style.scale_percent})"
                rendered.append(f"{{{tags}}}{text}{{\\r}}")
            elif index in power:
                rendered.append(f"{{{accent}\\fscx{rest}\\fscy{rest}}}{text}{{\\r}}")
            else:
                rendered.append(text)
        end = word.end if active + 1 < len(group.words) else group.end
        next_start = group.words[active + 1].start if active + 1 < len(group.words) else end
        events.append(_event(word.start, max(end, next_start), " ".join(rendered), offset))
    return events


_NUMBER = re.compile(r"^[$€£₹]?\d[\d,.:%]*[kKmMbB%]?$|^(one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|million|billion|percent)$",
                     re.IGNORECASE)


def _is_number(text: str) -> bool:
    return bool(_NUMBER.match(text.strip(".,!?;:\"'")))


def _reveal_events(group: CaptionGroup, style: CaptionStyle, offset: float) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE: words appear as they are spoken. Words not yet spoken are drawn fully
    transparent (so the line never reflows); the new word pops 70 % -> scale -> 100 %; numbers
    stay in the accent colour."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    events: list[pysubs2.SSAEvent] = []
    for active, word in enumerate(group.words):
        rendered: list[str] = []
        for index, other in enumerate(group.words):
            text = _text_of(other, style)
            if index > active:
                rendered.append(f"{{\\alpha&HFF&}}{text}{{\\r}}")
            elif index == active:
                pop = (f"\\fscx70\\fscy70\\t(0,90,\\fscx{style.scale_percent}\\fscy{style.scale_percent})"
                       f"\\t(90,150,\\fscx100\\fscy100)")
                rendered.append(f"{{{accent}{pop}}}{text}{{\\r}}")
            elif _is_number(other.text):
                rendered.append(f"{{{accent}}}{text}{{\\r}}")
            else:
                rendered.append(text)
        end = word.end if active + 1 < len(group.words) else group.end
        next_start = group.words[active + 1].start if active + 1 < len(group.words) else end
        events.append(_event(word.start, max(end, next_start), " ".join(rendered), offset))
    return events


def _rise_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.7.20 ("rise"): words not yet spoken are invisible; the spoken word grows up out of
    the baseline (its height 0 -> 108 -> 100 % with the line anchored at the bottom) in the accent
    colour; the clip's key words keep the emphasis colour."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""
    events: list[pysubs2.SSAEvent] = []
    for active, word in enumerate(group.words):
        rendered: list[str] = []
        for index, other in enumerate(group.words):
            text = _text_of(other, style)
            if index > active:
                rendered.append(f"{{\\alpha&HFF&}}{text}{{\\r}}")
            elif index == active:
                grow = "\\fscy0\\t(0,140,\\fscy108)\\t(140,220,\\fscy100)"
                rendered.append(f"{{{accent}{grow}}}{text}{{\\r}}")
            else:
                rendered.append(f"{{{emphasis}}}{text}{{\\r}}" if index in power and emphasis else text)
        end = word.end if active + 1 < len(group.words) else group.end
        next_start = group.words[active + 1].start if active + 1 < len(group.words) else end
        events.append(_event(word.start, max(end, next_start), " ".join(rendered), offset))
    return events


def _word_events(group: CaptionGroup, style: CaptionStyle, offset: float, render) -> list[pysubs2.SSAEvent]:
    """One event per spoken word; ``render(index, active, text)`` draws each word of the whole line."""
    events: list[pysubs2.SSAEvent] = []
    for active, word in enumerate(group.words):
        line = " ".join(render(index, active, _text_of(other, style)) for index, other in enumerate(group.words))
        end = word.end if active + 1 < len(group.words) else group.end
        next_start = group.words[active + 1].start if active + 1 < len(group.words) else end
        events.append(_event(word.start, max(end, next_start), line, offset))
    return events


def _bounce_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.7.30 ("bounce"): unspoken words wait invisible; the spoken word lands big (135 %),
    dips (92 %) and settles (100 %) in 260 ms, in the accent colour; key words keep the emphasis colour."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""

    def render(index: int, active: int, text: str) -> str:
        if index > active:
            return f"{{\\alpha&HFF&}}{text}{{\\r}}"
        if index == active:
            bounce = "\\fscx135\\fscy135\\t(0,120,\\fscx92\\fscy92)\\t(120,260,\\fscx100\\fscy100)"
            return f"{{{accent}{bounce}}}{text}{{\\r}}"
        return f"{{{emphasis}}}{text}{{\\r}}" if index in power and emphasis else text

    return _word_events(group, style, offset, render)


def _typewriter_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.7.30 ("typewriter"): the spoken word types itself out letter by letter (spread over
    its first 70 %, at most 45 ms a letter); words not yet spoken wait invisible (no reflow)."""
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""

    def render(index: int, active: int, text: str) -> str:
        if index > active:
            return f"{{\\alpha&HFF&}}{text}{{\\r}}"
        colour = emphasis if index in power else ""
        if index < active:
            return f"{{{colour}}}{text}{{\\r}}" if colour else text
        word = group.words[active]
        step = max(10, min(45, round((word.end - word.start) * 700 / max(1, len(text)))))
        letters = "".join(f"{{\\alpha&HFF&\\t({k * step},{k * step + 1},\\alpha&H00&)}}{ch}" for k, ch in enumerate(text))
        return f"{{{colour}}}{letters}{{\\r}}"

    return _word_events(group, style, offset, render)


def _hollow_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.7.30 ("hollow"): the line is drawn as outlines only; the spoken word fills in (the
    accent or, for key words, the emphasis colour) over 120 ms and stays filled."""
    accent = ass_colour_override(style.accent or style.primary)
    emphasis = ass_colour_override(style.emphasis_colour) if style.emphasis_colour else accent
    outline = f"\\3c{ass_colour_override(style.primary)}\\shad0"

    def render(index: int, active: int, text: str) -> str:
        fill = f"\\c{emphasis if index in power else accent}"
        if index > active:
            return f"{{{outline}\\1a&HFF&}}{text}{{\\r}}"
        if index == active:
            return f"{{{outline}{fill}\\1a&HFF&\\t(0,120,\\1a&H00&\\3c&H101010&)}}{text}{{\\r}}"
        return f"{{{fill}\\3c&H101010&}}{text}{{\\r}}"

    return _word_events(group, style, offset, render)


def _word_box_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.0 ("word_box"): the spoken word sits on a rounded box in the accent colour (a thick
    outline, drawn under every letter) that pops in; the letters turn dark on a light box."""
    accent = style.accent or "#7C3AED"
    r, g, b = _rgb(accent)
    ink = "#101010" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#FFFFFF"
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""
    wide = round(max(9.0, style.outline_width * 2.6), 1)
    box = (f"\\c{ass_colour_override(ink)}\\3c{ass_colour_override(accent)}\\shad0\\bord{round(wide * 0.5, 1)}"
           f"\\t(0,80,\\bord{wide}\\fscx{style.scale_percent}\\fscy{style.scale_percent})")

    def render(index: int, active: int, text: str) -> str:
        if index == active:
            return f"{{{box}}}{text}{{\\r}}"
        return f"{{{emphasis}}}{text}{{\\r}}" if index in power and emphasis else text

    return _word_events(group, style, offset, render)


def _lyrics_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.0 ("lyrics"): the whole line shows dimmed from the start; each word lights up over
    180 ms as it is spoken and stays lit."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else accent

    def render(index: int, active: int, text: str) -> str:
        if index > active:
            return f"{{\\1a&H60&\\3a&H40&\\4a&H80&}}{text}{{\\r}}"
        colour = emphasis if index in power else accent
        if index == active:
            return f"{{{colour}\\1a&H60&\\t(0,180,\\1a&H00&)}}{text}{{\\r}}"
        return f"{{{colour}}}{text}{{\\r}}"

    return _word_events(group, style, offset, render)


def _glow_word_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.0 ("glow_word"): under the sharp line, a second layer draws only the spoken word as
    a blurred outline in the accent colour, so it glows; the word itself takes the accent colour."""
    accent = ass_colour_override(style.accent or style.primary)
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""
    grow = f"\\t(0,90,\\fscx{style.scale_percent}\\fscy{style.scale_percent})"

    def render(index: int, active: int, text: str) -> str:
        if index == active:
            return f"{{\\c{accent}{grow}}}{text}{{\\r}}"
        return f"{{{emphasis}}}{text}{{\\r}}" if index in power and emphasis else text

    def glow(index: int, active: int, text: str) -> str:
        if index != active:
            return f"{{\\alpha&HFF&}}{text}{{\\r}}"
        return (f"{{\\1a&HFF&\\4a&HFF&\\3c{accent}\\3a&HFF&\\bord{round(style.outline_width * 3, 1)}\\blur9{grow}"
                f"\\t(0,110,\\3a&H30&)}}{text}{{\\r}}")

    under, over = _word_events(group, style, offset, glow), _word_events(group, style, offset, render)
    for event in over:
        event.layer = 1
    return [event for pair in zip(under, over, strict=True) for event in pair]


def _flip_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.0 ("flip"): words not yet spoken wait invisible; the spoken word turns up from flat
    (90 -> -12 -> 0 degrees around the baseline) in the accent colour."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""

    def render(index: int, active: int, text: str) -> str:
        if index > active:
            return f"{{\\alpha&HFF&}}{text}{{\\r}}"
        if index == active:
            return f"{{{accent}\\frx90\\t(0,130,\\frx-12)\\t(130,210,\\frx0)}}{text}{{\\r}}"
        return f"{{{emphasis}}}{text}{{\\r}}" if index in power and emphasis else text

    return _word_events(group, style, offset, render)


def _line_text(group: CaptionGroup, style: CaptionStyle, power: set[int], colour: str) -> str:
    return " ".join(f"{{\\c{colour}}}{_text_of(w, style)}{{\\c{ass_colour_override(style.primary)}}}"
                    if i in power and colour else _text_of(w, style) for i, w in enumerate(group.words))


def _zoom_line_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.0 ("zoom_line"): the line lands from 145 % and a soft blur in 160 ms, then creeps in
    a little until it ends; key words in the emphasis (or accent) colour."""
    colour = ass_colour_override(style.emphasis_colour or style.accent or style.primary)
    ms = max(200, round((group.end - group.start) * 1000))
    tags = f"\\fad(50,0)\\blur8\\fscx145\\fscy145\\t(0,160,\\blur0\\fscx100\\fscy100)\\t(160,{ms},\\fscx104\\fscy104)"
    return [_event(group.start, group.end, f"{{{tags}}}" + _line_text(group, style, power, colour), offset)]


def _editorial_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.0 ("editorial"): the line fades in (180 ms) and out (120 ms) and holds still."""
    colour = ass_colour_override(style.emphasis_colour) if style.emphasis_colour else ""
    return [_event(group.start, group.end, "{\\fad(180,120)}" + _line_text(group, style, power, colour), offset)]


def _stack_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.4 ("stack"): the strongest word of the line on a line of its own, huge and in the accent
    colour, the words before it above and the ones after it below; each appears as it is spoken."""
    texts = [_text_of(w, style) for w in group.words]
    small = {i for i, t in enumerate(texts) if t.lower().strip(".,!?;:\"'") in WEAK_ENDINGS}
    big = max(range(len(texts)), key=lambda i: (i in power, i not in small, len(texts[i]), i))
    accent = ass_colour_override(style.emphasis_colour or style.accent or style.primary)
    # a long word stays on the screen: about 15 letters fit across at the style's size
    grow = max(100, min(style.scale_percent, round(1500 / max(1, len(texts[big])))))

    def render(index: int, active: int, text: str) -> str:
        if index == big:
            if index > active:
                return f"{{\\alpha&HFF&\\fscx{grow}\\fscy{grow}}}{text}{{\\r}}"
            pop = f"\\fscx{round(grow * 1.18)}\\fscy{round(grow * 1.18)}\\t(0,130,\\fscx{grow}\\fscy{grow})" if index == active else f"\\fscx{grow}\\fscy{grow}"
            return f"{{\\c{accent}{pop}}}{text}{{\\r}}"
        return f"{{\\alpha&HFF&}}{text}{{\\r}}" if index > active else f"{{\\alpha&HFF&\\t(0,90,\\alpha&H00&)}}{text}{{\\r}}" if index == active else text

    events = []
    for active, word in enumerate(group.words):
        drawn = [render(i, active, t) for i, t in enumerate(texts)]
        rows = [" ".join(r) for r in (drawn[:big], drawn[big:big + 1], drawn[big + 1:]) if r]
        until = group.words[active + 1].start if active + 1 < len(group.words) else group.end
        events.append(_event(word.start, max(word.end if active + 1 == len(group.words) else 0.0, until), "\\N".join(rows), offset))
    return events


def _sticker_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.4 ("sticker"): the white outline is so thick that it is the paper; the line is slapped on
    a little crooked (one way, then the other) and the spoken word takes the accent colour."""
    accent = ass_colour_override(style.accent or style.primary)
    lean = (-2.6, 2.2, -1.4, 2.8)[int(group.start * 10) % 4]
    out = []
    for n, event in enumerate(_word_events(group, style, offset, lambda i, a, t: f"{{\\c{accent}}}{t}{{\\c{ass_colour_override(style.primary)}}}" if i == a else t)):
        slap = f"\\frz{lean * 3}\\fscx130\\fscy130\\t(0,110,\\frz{lean}\\fscx100\\fscy100)" if n == 0 else f"\\frz{lean}"
        event.text = f"{{{slap}}}{event.text}"
        out.append(event)
    return out


def _wave_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.4 ("wave"): the letters of the spoken word grow one after the other and settle."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""

    def render(index: int, active: int, text: str) -> str:
        if index != active:
            return f"{{{emphasis}}}{text}{{\\r}}" if index in power and emphasis else text
        if not text.isascii():  # joined scripts are drawn whole
            return f"{{{accent}\\fscy{style.scale_percent}\\t(0,200,\\fscy100)}}{text}{{\\r}}"
        word = group.words[active]
        step = max(18, min(55, round((word.end - word.start) * 600 / max(1, len(text)))))
        return "".join(f"{{{accent}\\fscy100\\t({k * step},{k * step + 80},\\fscy{style.scale_percent})\\t({k * step + 80},{k * step + 190},\\fscy100)}}{ch}"
                       for k, ch in enumerate(text)) + "{\\r}"

    return _word_events(group, style, offset, render)


def _shine_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.7 ("shine"): a light runs once through the spoken word, letter by letter; what was said keeps the colour."""
    accent = ass_colour_override(style.accent or style.primary)
    emphasis = ass_colour_override(style.emphasis_colour) if style.emphasis_colour else accent

    def render(index: int, active: int, text: str) -> str:
        if index > active:
            return text
        colour = emphasis if index in power else accent
        if index < active:
            return f"{{\\c{colour}}}{text}{{\\r}}"
        grow = f"\\fscx{style.scale_percent}\\fscy{style.scale_percent}"
        if not text.isascii():  # joined scripts are drawn whole
            return f"{{{grow}\\c&HFFFFFF&\\blur4\\t(0,260,\\c{colour}\\blur0)}}{text}{{\\r}}"
        word = group.words[active]
        step = max(14, min(45, round((word.end - word.start) * 500 / max(1, len(text)))))
        return "".join(f"{{{grow}\\c{colour}\\t({k * step},{k * step + 60},\\c&HFFFFFF&\\blur3)\\t({k * step + 60},{k * step + 200},\\c{colour}\\blur0)}}{ch}"
                       for k, ch in enumerate(text)) + "{\\r}"

    return _word_events(group, style, offset, render)


def _roll_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.7 ("roll"): one word at a time in the same place, turning in from below like a counter wheel."""
    accent = ass_colour_override(style.accent or style.primary)
    emphasis = ass_colour_override(style.emphasis_colour) if style.emphasis_colour else accent
    events = []
    for index, word in enumerate(group.words):
        until = max(group.words[index + 1].start if index + 1 < len(group.words) else group.end, word.start + 0.05)
        ms = round((until - word.start) * 1000)
        away = f"\\t({ms - 70},{ms},\\frx70\\alpha&H90&)" if ms > 320 and index + 1 < len(group.words) else ""
        events.append(_event(word.start, until, f"{{\\c{emphasis if index in power else accent}\\frx-85\\fscy60\\alpha&H60&"
                             f"\\t(0,130,0.6,\\frx0\\fscy100\\alpha&H00&){away}}}{_text_of(word, style)}", offset))
    return events


def _decode_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.4 ("decode"): the spoken word starts as other signs and locks in from the left within
    240 ms; the words to come are not there yet."""
    signs = "#%&@$?/<>*+="
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""

    def line(active: int, stage: int, stages: int) -> str:
        parts = []
        for i, w in enumerate(group.words):
            text = _text_of(w, style)
            if i > active:
                parts.append(f"{{\\alpha&HFF&}}{text}{{\\r}}")
            elif i == active and stage < stages and text.isascii():
                known = len(text) * stage // stages
                coded = "".join(signs[(k * 7 + stage * 5 + active) % len(signs)] for k in range(known, len(text)))
                parts.append(f"{text[:known]}{{{accent}}}{coded}{{\\r}}")
            elif i == active:
                parts.append(f"{{{accent}}}{text}{{\\r}}")
            else:
                parts.append(f"{{{emphasis}}}{text}{{\\r}}" if i in power and emphasis else text)
        return " ".join(parts)

    events = []
    for active, word in enumerate(group.words):
        until = group.words[active + 1].start if active + 1 < len(group.words) else group.end
        until = max(until, word.start + 0.05)
        stages = 4 if until - word.start > 0.3 else 2 if until - word.start > 0.16 else 0
        at = word.start
        for stage in range(stages):
            events.append(_event(at, at + 0.06, line(active, stage, stages), offset))
            at += 0.06
        events.append(_event(at, until, line(active, stages, stages), offset))
    return events


def _focus_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.4 ("focus"): the spoken word comes into focus in 120 ms; the others are soft and pale."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else accent

    def render(index: int, active: int, text: str) -> str:
        if index == active:
            colour = emphasis if index in power else accent
            return (f"{{{colour}\\blur7\\1a&H50&\\t(0,120,\\blur0\\1a&H00&\\fscx{style.scale_percent}\\fscy{style.scale_percent})}}"
                    f"{text}{{\\r}}")
        return f"{{\\bord0\\shad0\\blur5\\1a&H38&}}{text}{{\\r}}"  # (an outline would keep the letters sharp)

    return _word_events(group, style, offset, render)


def _bubble_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.8.4 ("bubble", "glass"): the words of a line that sits on a panel (drawn by ``_add_panel``):
    the ones to come are pale, the spoken one is in the accent colour on glass."""
    accent = ass_colour_override((style.accent if style.animation == "glass" else None) or style.primary)
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""

    def render(index: int, active: int, text: str) -> str:
        if index > active:
            return f"{{\\1a&H78&}}{text}{{\\r}}"
        if index == active:
            return f"{{\\c{accent}\\1a&H78&\\t(0,90,\\1a&H00&)}}{text}{{\\r}}"
        return f"{{{emphasis}}}{text}{{\\r}}" if index in power and emphasis else text

    return _word_events(group, style, offset, render)


def _rounded(w: int, h: int, r: int) -> str:
    """A rounded rectangle as an ASS drawing."""
    r = min(r, h // 2, w // 2)
    k = round(r * 0.45)  # where the curves' handles are
    return (f"m {r} 0 l {w - r} 0 b {w - k} 0 {w} {k} {w} {r} l {w} {h - r} b {w} {h - k} {w - k} {h} {w - r} {h} "
            f"l {r} {h} b {k} {h} 0 {h - k} 0 {h - r} l 0 {r} b 0 {k} {k} 0 {r} 0")


def line_width(text: str, font_file: str) -> float:
    """CLIPFORGE 0.8.5: the drawn width of a line as a share of its ASS font size, measured on the font."""
    try:
        from PIL import ImageFont

        return max(0.5, ImageFont.truetype(str(font_path(font_file)), 200).getlength(text) / 200 / win_scale(font_file))
    except (OSError, ValueError):
        return max(0.5, len(text) * 0.58)


def _text_width(text: str, style: CaptionStyle, size: float) -> float:
    """The drawn width of a line in pixels at an ASS font size."""
    try:
        from PIL import ImageFont

        return ImageFont.truetype(str(style.font_path), 200).getlength(text) / 200 * size / win_scale(style.font_file)
    except (OSError, ValueError):
        return len(text) * size * 0.5


def _add_panel(subs: pysubs2.SSAFile, group: CaptionGroup, events: list[pysubs2.SSAEvent], style: CaptionStyle, *, width: int,
               height: int, glass: bool) -> None:
    """CLIPFORGE 0.8.4: one rounded panel behind a whole line: a solid bubble, or a pane of glass (see-through,
    dark behind light words and light behind dark ones so they stay readable, a sheen on its upper half, a bright rim, a soft shadow)."""
    if not events:
        return
    base = subs.styles[events[0].style]
    size = base.fontsize
    text = " ".join(_text_of(w, style) for w in group.words)
    grow = max(1.0, style.scale_percent / 100) if style.animation in ("signature", "scale", "kinetic", "word_box", "glow_word") else 1.0
    w = min(round(width * 0.97), round(_text_width(text, style, size) * (1 + (grow - 1) * 0.5) + size * 1.1))
    rows = 1 + max(e.text.count("\\N") for e in events)
    h = round(size * (1.42 + (rows - 1) * 1.1))
    x, y = (width - w) // 2, round(height - (events[0].marginv or base.marginv) - (0.5 + (rows - 1) * 0.5) * size - h / 2)
    r = round(size * (0.46 if glass else 0.62))
    if "Panel" not in subs.styles:
        flat = base.copy()
        flat.borderstyle, flat.outline, flat.shadow, flat.bold = 1, 0, 0, False
        flat.alignment = pysubs2.Alignment.TOP_LEFT
        subs.styles["Panel"] = flat
    start, end = min(e.start for e in events), max(e.end for e in events)

    def draw(tags: str, path: str, dx: int = 0, dy: int = 0) -> None:
        subs.events.append(pysubs2.SSAEvent(start=start, end=end, style="Panel", layer=0,
                                            text=f"{{\\pos({x + dx},{y + dy})\\fad(70,50){tags}\\p1}}{path}{{\\p0}}"))

    shape = _rounded(w, h, r)
    if glass:
        draw(f"\\c&H000000&\\1a&H98&\\blur{round(size * 0.16)}", shape, 0, round(size * 0.10))
        red, green, blue = (int(style.primary.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        dark_words = 0.299 * red + 0.587 * green + 0.114 * blue < 110
        draw("\\c&HFAF6F2&\\1a&H3C&" if dark_words else "\\c&H30241C&\\1a&H70&", shape)
        inset = max(2, round(size * 0.05))
        draw(f"\\c&HFFFFFF&\\1a&HD4&\\blur{max(1, round(size * 0.03))}", _rounded(w - 2 * inset, h // 2 - inset, r), inset, inset)
        draw(f"\\1a&HFF&\\bord{max(1.5, size * 0.022):.1f}\\3c&HFFFFFF&\\3a&H68&", shape)
    else:
        draw(f"\\c&H000000&\\1a&HA8&\\blur{round(size * 0.14)}", shape, 0, round(size * 0.10))
        draw(f"\\c{ass_colour_override(style.accent or '#2F7BFF')}", shape)
    for event in events:
        event.layer = max(1, event.layer)


#: Animations that draw one group of words with ``maker(group, style, offset, power)``.
_WORD_MAKERS = {"bounce": _bounce_events, "typewriter": _typewriter_events, "hollow": _hollow_events,
                "word_box": _word_box_events, "lyrics": _lyrics_events, "glow_word": _glow_word_events,
                "flip": _flip_events, "zoom_line": _zoom_line_events, "editorial": _editorial_events,
                "stack": _stack_events, "sticker": _sticker_events, "wave": _wave_events, "decode": _decode_events,
                "shine": _shine_events, "roll": _roll_events, "focus": _focus_events, "bubble": _bubble_events, "glass": _bubble_events}
#: Animations whose own look a gradient would spoil (paper, panels, soft words, a filled or drawn word).
_NO_GRADIENT = frozenset({"shine", "roll", "sticker", "bubble", "glass", "focus", "karaoke", "hollow", "word_box", "highlight"})


def _smooth_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.7.20 ("smooth", Apple-style motion): words not yet spoken are invisible (the line
    never reflows); the spoken word fades in from a soft blur over 220 ms while growing 94 -> 100 %;
    the clip's key words keep the emphasis colour; the first word glides the whole line in."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}" if style.accent and style.accent != style.primary else ""
    emphasis = f"\\c{ass_colour_override(style.emphasis_colour)}" if style.emphasis_colour else ""
    # on a glass panel only the letters fade (\\1a): the panel holds the whole line from the start
    hide, show = (("\\1a&HFF&", "\\1a&H00&") if style.effect == "glass" else ("\\alpha&HFF&", "\\alpha&H00&"))
    events: list[pysubs2.SSAEvent] = []
    for active, word in enumerate(group.words):
        rendered: list[str] = []
        for index, other in enumerate(group.words):
            text = _text_of(other, style)
            keyword = emphasis if index in power else ""
            if index > active:
                rendered.append(f"{{{hide}}}{text}{{\\r}}")
            elif index == active:
                fade = f"{hide}\\blur6\\fscx94\\fscy94\\t(0,220,{show}\\blur0\\fscx100\\fscy100)"
                rendered.append(f"{{{keyword or accent}{fade}}}{text}{{\\r}}")
            else:
                rendered.append(f"{{{keyword}}}{text}{{\\r}}" if keyword else text)
        end = word.end if active + 1 < len(group.words) else group.end
        next_start = group.words[active + 1].start if active + 1 < len(group.words) else end
        events.append(_event(word.start, max(end, next_start), " ".join(rendered), offset))
    return events


def _highlight_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]
                      ) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE: power words (and numbers) are dark text on a thick accent outline — a
    highlighter-pen marker; the spoken word grows slightly."""
    marker = f"\\c&H101010&\\3c{ass_colour_override(style.accent or '#FFE500')}\\bord{round(style.outline_width * 2.6, 1)}\\shad0"
    events: list[pysubs2.SSAEvent] = []
    for active, word in enumerate(group.words):
        rendered: list[str] = []
        for index, other in enumerate(group.words):
            text = _text_of(other, style)
            tags = marker if (index in power or _is_number(other.text)) else ""
            if index == active:
                tags += f"\\fscx{style.scale_percent}\\fscy{style.scale_percent}"
            rendered.append(f"{{{tags}}}{text}{{\\r}}" if tags else text)
        end = word.end if active + 1 < len(group.words) else group.end
        next_start = group.words[active + 1].start if active + 1 < len(group.words) else end
        events.append(_event(word.start, max(end, next_start), " ".join(rendered), offset))
    return events


def _signature_events(group: CaptionGroup, style: CaptionStyle, offset: float, power: set[int]
                      ) -> list[pysubs2.SSAEvent]:
    """CLIPFORGE 0.7.15 house style. A new line pops in (88 % -> 100 % in 90 ms, with a 60 ms fade);
    the spoken word turns yellow and grows to ``scale_percent`` in 70 ms; the clip's power words and
    numbers stay green. The line never reflows: every event draws the whole line."""
    accent = f"\\c{ass_colour_override(style.accent or style.primary)}"
    green = f"\\c{ass_colour_override(style.emphasis_colour or style.primary)}"
    big = style.scale_percent
    events: list[pysubs2.SSAEvent] = []
    for active, word in enumerate(group.words):
        rendered: list[str] = []
        for index, other in enumerate(group.words):
            text = _text_of(other, style)
            target = big if index == active else 100
            if active == 0:  # the line pops in
                size = f"\\fscx88\\fscy88\\t(0,90,\\fscx{target}\\fscy{target})"
            elif index == active:
                size = f"\\t(0,70,\\fscx{big}\\fscy{big})"
            else:
                size = ""
            colour = accent if index == active else green if (index in power or _is_number(other.text)) else ""
            tags = colour + size
            rendered.append(f"{{{tags}}}{text}{{\\r}}" if tags else text)
        end = word.end if active + 1 < len(group.words) else group.end
        next_start = group.words[active + 1].start if active + 1 < len(group.words) else end
        line = " ".join(rendered)
        if active == 0:
            line = "{\\fad(60,0)}" + line
        events.append(_event(word.start, max(end, next_start), line, offset))
    return events


def keep_inside(subs: pysubs2.SSAFile, style: CaptionStyle, *, width: int) -> int:
    """CLIPFORGE 0.9.0: one word too long for the picture (Tamil, German, a web address) is drawn smaller, just that one, so
    that it stays inside while it pops. Lines of several words are kept short enough when they are made."""
    import copy
    import re

    changed = 0
    for event in subs.events:
        look = subs.styles.get(event.style)
        if look is None or "\\p1" in event.text:
            continue
        widest = max((re.sub(r"\{[^}]*\}", "", line).strip() for line in event.text.split("\\N")), key=len, default="")
        if len(widest) < 9 or " " in widest:
            continue
        pop = min(118, max([100, *(int(v) for v in re.findall(r"\\fscx(\d+)", event.text))])) / 100
        wide = _text_width(widest, style, look.fontsize) * pop + 2 * look.outline
        if wide <= width * 0.93:
            continue
        smaller = max(0.45, width * 0.93 / wide)
        name = f"{event.style}-{round(smaller * 100)}"
        if name not in subs.styles:
            subs.styles[name] = copy.copy(look)
            subs.styles[name].fontsize = round(look.fontsize * smaller)
        event.style = name
        changed += 1
    return changed


def write_ass(
    path: Path,
    words: list[Word],
    style: CaptionStyle,
    *,
    width: int,
    height: int,
    time_offset_s: float = 0.0,
    emphasis=None,
    placement=None,
) -> Path:
    """Render captions to an .ass file and return its path."""
    subs = build_ass(words, style, width=width, height=height, time_offset_s=time_offset_s, emphasis=emphasis,
                     placement=placement)
    keep_inside(subs, style, width=width)
    path.parent.mkdir(parents=True, exist_ok=True)
    subs.save(str(path), encoding="utf-8")
    return path


def write_srt(path: Path, words: list[Word], *, time_offset_s: float = 0.0) -> Path:
    """Write a plain .srt sidecar — for platforms that want an upload-time file."""
    subs = pysubs2.SSAFile()
    for group in group_words(words, max_words=8):
        subs.events.append(
            pysubs2.SSAEvent(
                start=pysubs2.make_time(s=max(0.0, group.start - time_offset_s)),
                end=pysubs2.make_time(s=max(0.0, group.end - time_offset_s)),
                text=group.text,
            )
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    subs.save(str(path), encoding="utf-8", format_="srt")
    return path
