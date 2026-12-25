"""Editing styles (0.7.20): one click sets how a Short looks and moves.

A style bundles what video editors change together for a kind of Short: the caption animation,
font, colours and effect, the zooms and pacing, the progress bar. They are drawn from what is
common in Shorts now (see docs/STYLE_GUIDE.md):

* **Signature**: the CLIPFORGE house look (bold one-line captions, spoken word in yellow).
* **Bold Creator**: heavy rounded capitals, yellow and green key words, a punch-in every few
  seconds: the business / education creator look.
* **High Energy**: playful cartoon font popping in word by word, strong zooms and fast pacing:
  gaming, challenges, reactions.
* **Clean Podcast**: calm sentence-case captions with a soft shadow, subtle zooms only:
  interviews and podcasts.
* **Apple Glow**: Apple-style clean font with a soft white glow and gentle push-ins: minimal,
  aesthetic, tech.
* **Lightning Neon**: retro-futuristic font with an electric blue glow that flickers in: hype,
  tech, night-time energy.

``auto`` looks at each clip (how fast and how loud it is spoken, whether it is funny, a
conversation, or about money and how-to) and picks one of them; the reason is kept on the clip.
Owners can also upload their own style (a JSON file with the same fields, see ``StyleSpec``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .vendor.autoclip import captions as vcaptions

Intensity = Literal["subtle", "normal", "strong"]
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")


class StyleSpec(BaseModel):
    """One editing style. Every field except ``name`` is optional: what is left out keeps the
    owner's settings. Also the format of an uploaded style file."""

    id: str = Field("", max_length=60)
    name: str = Field(..., min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    caption_style: str | None = None
    font: str | None = None
    text_color: str | None = None
    highlight_color: str | None = None
    keyword_color: str | None = None
    glow_color: str | None = None
    effect: str | None = None
    size: Literal["small", "medium", "large"] | None = None
    case: Literal["upper", "sentence"] | None = None
    punch_in: bool | None = None
    motion: Intensity | Literal["off"] | None = None
    pacing: bool | None = None
    progress_bar: bool | None = None
    #: 0.7.20: what happens where the clip jumps over skipped content: a white flash, a quick dip to
    #: black, a soft blur, or nothing (jump cuts on removed pauses always stay plain cuts).
    transition: Literal["none", "flash", "dip", "blur"] | None = None
    #: 0.7.20: a soft whoosh under each transition.
    transition_sound: bool | None = None
    #: 0.7.20: sound effects with "auto": "none", "soft" (whoosh on transitions, pop on the hook text)
    #: or "full" (also a ding on the re-hook and an impact on emphasis zooms).
    sfx: Literal["none", "soft", "full"] | None = None
    #: 0.7.20: keyword icons (motion graphics that explain what is said) with "auto".
    icons: bool | None = None
    #: 0.7.20: big key words behind the speaker, and a soft blur rising from the bottom (with "auto").
    text_behind: bool | None = None
    bottom_blur: bool | None = None
    #: 0.7.20: a soft dark fade rising from the bottom (with "auto").
    bottom_fade: bool | None = None
    #: 0.7.40: the camera drifts slowly in on the speaker ("drift") or holds ("still"); focus pulls.
    camera: Literal["drift", "still"] | None = None
    cards: bool | None = None
    #: 0.7.50: the colour look (media/grading.py LOOKS key) and its strength.
    look: str | None = None
    focus_blur: bool | None = None
    #: 0.8.2 (with "auto"): the camera moves to the eyes, zooms on strong words, looks for shocked moments,
    #: memes, animated scenes, something in the air, a frame around the picture.
    eye_focus: bool | None = None
    word_zoom: bool | None = None
    reactions: bool | None = None
    reaction_look: Literal["auto", "shock", "dramatic", "manga", "glitch", "blackout", "alarm"] | None = None
    memes: Literal["off", "on", "more"] | None = None
    scenes: Literal["off", "mix", "busy", "full"] | None = None
    decoration: Literal["off", "dust", "light_leak", "film", "bokeh", "snow", "sparks", "vhs"] | None = None
    frame: Literal["off", "rounded", "photo", "neon", "film_strip", "camcorder", "cinema"] | None = None
    #: 0.7.20: the colour of the box behind the words ("boxed" captions; e.g. white for black text).
    box_color: str | None = None

    @field_validator("caption_style")
    @classmethod
    def _known_style(cls, value: str | None) -> str | None:
        if value is not None and value not in vcaptions.PRESETS:
            raise ValueError(f"caption_style must be one of {', '.join(vcaptions.PRESETS)}")
        return value

    @field_validator("font")
    @classmethod
    def _known_font(cls, value: str | None) -> str | None:
        if value is not None and value not in vcaptions.FONTS:
            raise ValueError(f"font must be one of {', '.join(vcaptions.FONTS)}")
        return value

    @field_validator("effect")
    @classmethod
    def _known_effect(cls, value: str | None) -> str | None:
        if value is not None and value not in vcaptions.FONT_EFFECTS:
            raise ValueError(f"effect must be one of {', '.join(vcaptions.FONT_EFFECTS)}")
        return value

    @field_validator("text_color", "highlight_color", "keyword_color", "glow_color", "box_color")
    @classmethod
    def _hex(cls, value: str | None) -> str | None:
        if value is not None and not _HEX.fullmatch(value):
            raise ValueError("colours are written like #FFE500")
        return value.upper() if value else value


PRESETS: dict[str, StyleSpec] = {
    "signature": StyleSpec(
        id="signature", name="Signature",
        description="The CLIPFORGE look: one bold line at a time, the spoken word pops in yellow, key words in green.",
        caption_style="signature", font="anton", effect="none", case="upper",
        punch_in=True, motion="off", pacing=False, progress_bar=True, sfx="none", camera="drift"),
    "bold_creator": StyleSpec(
        id="bold_creator", name="Bold Creator",
        description="Heavy rounded capitals, yellow spoken word, green key words, a punch-in every few seconds. "
                    "Business, money and education creators.",
        caption_style="signature", font="poppins_black", highlight_color="#FFE500", keyword_color="#22C55E",
        effect="shadow", size="medium", case="upper", punch_in=True, motion="normal", pacing=True, progress_bar=True, sfx="soft", transition="dip", icons=True, cards=True, look="vivid", word_zoom=True),
    "high_energy": StyleSpec(
        id="high_energy", name="High Energy",
        description="Playful cartoon font, words pop in one by one, strong zooms and fast pacing. "
                    "Gaming, challenges and reactions.",
        caption_style="word_pop", font="luckiest", highlight_color="#FFE500", keyword_color="#FF3B30",
        effect="shadow", size="large", case="upper", punch_in=True, motion="strong", pacing=True, progress_bar=True, sfx="full", transition="flash", icons=True, look="vivid", word_zoom=True, reactions=True, memes="on"),
    "clean_podcast": StyleSpec(
        id="clean_podcast", name="Clean Podcast",
        description="Calm sentence-case captions with a soft shadow; the spoken word in warm yellow; subtle zooms only. "
                    "Interviews and podcasts.",
        caption_style="signature", font="poppins", text_color="#FFFFFF", highlight_color="#FFD60A",
        keyword_color="#FFD60A", effect="shadow", size="medium", case="sentence", punch_in=True, motion="subtle",
        pacing=False, progress_bar=False, sfx="none", bottom_blur=True, camera="drift", focus_blur=True),
    "apple_glow": StyleSpec(
        id="apple_glow", name="Apple Glow",
        description="Apple-style clean font with a soft white glow; the spoken word in sky blue; gentle push-ins. "
                    "Minimal, aesthetic and tech.",
        caption_style="signature", font="inter", text_color="#FFFFFF", highlight_color="#5AC8FA",
        keyword_color="#FFD60A", effect="glow", size="medium", case="sentence", punch_in=True, motion="subtle",
        pacing=False, progress_bar=True, sfx="soft"),
    "lightning_neon": StyleSpec(
        id="lightning_neon", name="Lightning Neon",
        description="Retro-futuristic font with an electric blue glow that flickers in with each line. "
                    "Hype, tech and night-time energy.",
        caption_style="signature", font="righteous", text_color="#FFFFFF", highlight_color="#38BDF8",
        keyword_color="#F472B6", effect="lightning", size="medium", case="upper", punch_in=True, motion="normal",
        pacing=True, progress_bar=True, sfx="full", transition="flash"),
    # 0.7.20, second set: what is trending in Shorts now (research notes in docs/STYLE_GUIDE.md)
    "apple_motion": StyleSpec(
        id="apple_motion", name="Apple Motion",
        description="Clean Apple-style motion graphics: sentence-case words fade in from a soft blur, key words in soft "
                    "blue, gentle push-ins and blurred transitions. Premium, calm, product and tech.",
        caption_style="smooth", font="inter", text_color="#FFFFFF", highlight_color="#FFFFFF", keyword_color="#64D2FF",
        effect="shadow", size="medium", case="sentence", punch_in=False, motion="subtle", pacing=False,
        progress_bar=False, transition="blur", transition_sound=True, sfx="soft", bottom_blur=True, camera="drift", cards=True, look="cool"),
    "dynamic_minimal": StyleSpec(
        id="dynamic_minimal", name="Dynamic Minimal",
        description="The 2026 successor of the bold yellow look: small clean words that appear one by one, white with "
                    "one lime key word, quick pacing. Modern creators, education, commentary.",
        caption_style="word_pop", font="montserrat", text_color="#FFFFFF", highlight_color="#FFFFFF",
        keyword_color="#A3E635", effect="shadow", size="small", case="sentence", punch_in=True, motion="subtle",
        pacing=True, progress_bar=True, transition="none", sfx="soft", icons=True),
    "pill_box": StyleSpec(
        id="pill_box", name="Pill Box",
        description="Black words on a white box, like TikTok's text style; the spoken word in pink. Lifestyle, "
                    "storytime, beauty and food.",
        caption_style="boxed", font="poppins", text_color="#111111", highlight_color="#FF2D78", box_color="#FFFFFF",
        effect="none", size="small", case="sentence", punch_in=True, motion="subtle", pacing=False, progress_bar=True,
        transition="none", sfx="soft", icons=True),
    "documentary": StyleSpec(
        id="documentary", name="Documentary",
        description="Understated condensed captions low in the frame, no zooms, quick dips to black between moments. "
                    "Interviews, history and serious topics.",
        caption_style="signature", font="oswald", text_color="#F5F5F5", highlight_color="#FFFFFF", keyword_color="#F5F5F5",
        effect="shadow", size="small", case="upper", punch_in=False, motion="off", pacing=False, progress_bar=False,
        transition="dip", sfx="none", bottom_blur=True, camera="drift", focus_blur=True, cards=True, look="film"),
    "comic_pop": StyleSpec(
        id="comic_pop", name="Comic Pop",
        description="Comic-book captions with big pops, yellow and red, a white flash between moments and strong zooms. "
                    "Memes, reactions and funny moments.",
        caption_style="kinetic", font="bangers", text_color="#FFE500", highlight_color="#FF3B30", keyword_color="#FFFFFF",
        effect="shadow", size="large", case="upper", punch_in=True, motion="strong", pacing=True, progress_bar=True,
        transition="flash", transition_sound=True, sfx="full", icons=True, reactions=True, reaction_look="manga", memes="on"),
    "karaoke_sweep": StyleSpec(
        id="karaoke_sweep", name="Karaoke Sweep",
        description="Each word fills with green exactly as it is spoken, in heavy Montserrat. Music, quotes and "
                    "motivational clips.",
        caption_style="karaoke_fill", font="montserrat", text_color="#FFFFFF", highlight_color="#22C55E",
        effect="shadow", size="medium", case="upper", punch_in=True, motion="normal", pacing=False, progress_bar=True,
        transition="none", sfx="none"),
    "storytime": StyleSpec(
        id="storytime", name="Storytime Marker",
        description="Hand-written marker captions in sentence case, the spoken word in coral. Vlogs, personal stories "
                    "and day-in-the-life.",
        caption_style="signature", font="permanent_marker", text_color="#FFFFFF", highlight_color="#FF7A59",
        keyword_color="#FFD60A", effect="shadow", size="medium", case="sentence", punch_in=True, motion="subtle",
        pacing=False, progress_bar=True, transition="none", sfx="soft", icons=True, camera="drift", focus_blur=True, look="warm"),
    "apple_glass": StyleSpec(
        id="apple_glass", name="Apple Glass",
        description="Clean Apple-style words on a frosted glass panel, fading in smoothly; soft blue key words, a soft "
                    "blur at the bottom, gentle push-ins. Product, tech and lifestyle.",
        caption_style="smooth", font="inter", text_color="#0B0B0F", highlight_color="#0B0B0F", keyword_color="#0A84FF",
        effect="glass", size="medium", case="sentence", punch_in=False, motion="subtle", pacing=False,
        progress_bar=False, transition="blur", sfx="soft", bottom_blur=True, camera="drift", focus_blur=True, look="cool"),
    "rise_up": StyleSpec(
        id="rise_up", name="Rise Up",
        description="Heavy Montserrat words that rise up out of the line as they are spoken, yellow then white, a "
                    "soft dark fade at the bottom. Motivation, education, storytelling.",
        caption_style="rise", font="montserrat", highlight_color="#FFE500", keyword_color="#FFE500", effect="shadow",
        size="medium", case="upper", punch_in=True, motion="normal", pacing=True, progress_bar=True,
        transition="none", sfx="soft", bottom_fade=True, look="vivid"),
    "behind_speaker": StyleSpec(
        id="behind_speaker", name="Behind the Speaker",
        description="The strongest words appear huge BEHIND the person (they are cut out and put back in front), "
                    "bold captions below, a soft blur rising from the bottom. Podcasts, interviews, talking heads.",
        caption_style="signature", font="anton", highlight_color="#FFE500", keyword_color="#FFFFFF", effect="shadow",
        size="medium", case="upper", punch_in=True, motion="subtle", pacing=False, progress_bar=True,
        transition="none", sfx="soft", text_behind=True, bottom_blur=True, camera="drift", look="cinematic"),
    # 0.7.30: three more of the most-used clipping looks.
    "punch_word": StyleSpec(
        id="punch_word", name="Punch Word",
        description="One huge word at a time, punched in as it is said, with quick zooms and pops. Fast talkers, "
                    "hot takes, hype clips.",
        caption_style="one_word", font="anton", highlight_color="#FFE500", keyword_color="#FF3B30", effect="shadow",
        size="large", case="upper", punch_in=True, motion="strong", pacing=True, progress_bar=True,
        transition="flash", sfx="full", icons=False, word_zoom=True, reactions=True),
    "typewriter_story": StyleSpec(
        id="typewriter_story", name="Typewriter Story",
        description="Clean words that type themselves out, a calm dark fade at the bottom, soft sounds. Stories, "
                    "confessions, documentary moments.",
        caption_style="typewriter", font="inter", highlight_color="#FFFFFF", keyword_color="#FFD166", effect="shadow",
        size="medium", case="sentence", punch_in=False, motion="subtle", pacing=False, progress_bar=True,
        transition="dip", sfx="soft", bottom_fade=True, camera="drift", focus_blur=True, cards=True, look="warm", reactions=True, reaction_look="dramatic"),
    "hollow_pop": StyleSpec(
        id="hollow_pop", name="Hollow Pop",
        description="Outlined capitals that fill with colour word by word, bouncy zooms and icons. Lifestyle, "
                    "fitness, trends.",
        caption_style="hollow", font="montserrat", highlight_color="#FFFFFF", keyword_color="#3CF07A", effect="none",
        size="medium", case="upper", punch_in=True, motion="normal", pacing=True, progress_bar=True,
        transition="blur", sfx="soft", icons=True),
    "podcast_cinema": StyleSpec(
        id="podcast_cinema", name="Podcast Cinema",
        description="Like a filmed podcast: the camera eases slowly in on whoever speaks, the background softly "
                    "blurs on the big lines, clean words fade in. Podcasts, interviews, conversations.",
        caption_style="smooth", font="inter", highlight_color="#FFFFFF", keyword_color="#FFD166", effect="shadow",
        size="medium", case="sentence", punch_in=True, motion="subtle", pacing=False, progress_bar=True,
        transition="none", sfx="soft", camera="drift", focus_blur=True, bottom_fade=True, cards=True, look="cinematic", eye_focus=True),
}

#: Words that mark a money / how-to / education clip (the Bold Creator look).
_CREATOR_WORDS = re.compile(r"\b(money|business|sales?|clients?|income|profit|revenue|marketing|tips?|steps?|"
                            r"mistakes?|strategy|how to|secret|framework|invest(?:s|ed|ing|ors?|ments?)?\b|million|\$\d)", re.IGNORECASE)
_TECH_WORDS = re.compile(r"\b(ai|app|iphone|apple|tech|software|code|design|setup|productivity|aesthetic)\b",
                         re.IGNORECASE)


_MOTIVATION_WORDS = re.compile(r"\b(never give up|keep going|discipline|mindset|dream(?:s)?|believe|hard work|"
                               r"success|motivat\w*|push yourself|you can|goals?|grind|consistency)\b", re.IGNORECASE)
_STORY_WORDS = re.compile(r"\b(i remember|when i was|my (mom|mother|dad|father|family|friend|wife|husband)|"
                          r"growing up|one day|story|i grew up|as a kid)\b", re.IGNORECASE)


#: 0.8.3: things explained over pictures (a science, nature or history film).
_KNOWLEDGE_WORDS = re.compile(r"\b(scien\w+|experiments?|research\w*|astronauts?|nasa|telescope|planets?|species|fossils?|galax\w+|century|centuries|"
                              r"ancient|empire|history|historical|biolog\w+|physics|chemistry|volcano\w*|ocean|climate|vigyan|itihaas)\b|"
                              r"विज्ञान|वैज्ञानिक|इतिहास|سائنس|تاریخ", re.IGNORECASE)


@dataclass
class StyleChoice:
    """The style a clip is made with: its spec, and why it was chosen."""

    key: str
    spec: StyleSpec
    reason: str
    look: dict = field(default_factory=dict)


def all_styles(custom: list[dict] | None = None) -> dict[str, StyleSpec]:
    """The built-in styles, then the owner's uploaded ones (keys ``custom:<id>``)."""
    styles = dict(PRESETS)
    for raw in custom or []:
        try:
            spec = StyleSpec(**raw)
        except Exception:  # noqa: BLE001, S112 - a broken saved style is skipped, never fatal
            continue
        styles[f"custom:{spec.id or slug(spec.name)}"] = spec
    return styles


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "style"


_SERIOUS_WORDS = re.compile(r"\b(died|dead|death|killed|suicide|funeral|cancer|war|prison|jail|victims?|grief|mourn\w*|tragedy|afraid|"
                            r"scared|fear|oppression|nazis?|hitler|genocide|holocaust|slavery|racis[mt]|prejudice|massacre|bombing|threat\w*|abuse\w*|refugees?|hunger|poverty|crying|cried|maut|jung|dard)\b|"
                            r"मौत|युद्ध|दर्द|मर गय", re.IGNORECASE)
#: 0.8.3: the same in Hindi and Urdu, so Auto understands those clips too.
_MONEY_SOUTH_ASIA = re.compile(r"\b(paisa|paise|kamai|kamao|karobar|munafa|bachat|tarika|tareeqa|lakh|crore)\b|पैस|कमाई|कारोबार|मुनाफ|तरीक|लाख|करोड़|پیس|کاروبار|طریق", re.IGNORECASE)
_DRIVE_SOUTH_ASIA = re.compile(r"\b(mehnat|kamyab\w*|himmat|hausla|khwab|sapn\w*)\b|मेहनत|कामयाब|सफल|हिम्मत|हौसल|सपन|محنت|کامیاب|خواب", re.IGNORECASE)
_STORY_SOUTH_ASIA = re.compile(r"\b(ek din|bachpan|meri maa|mere abbu|mere papa|kahani)\b|एक दिन|बचपन|मेरी माँ|मेरे पिता|कहानी|ایک دن|بچپن", re.IGNORECASE)


def _enough(count: int, words: int, *, least: int, per_100: float) -> bool:
    """0.8.3: enough words of a kind to say what a text is about: at least ``least``, and that many in every
    100 words. (Counting alone called any long talk "money, business or how-to", because in ten minutes
    somebody says "steps" and "business" once each.)"""
    return count >= least and count / max(1, words) * 100 >= per_100


def about_serious(text: str) -> bool:
    return _enough(len(_SERIOUS_WORDS.findall(text)), len(text.split()), least=2, per_100=1.4)


def auto_pick(text: str, *, duration_s: float, scores: dict | None = None, mode: str = "standard",
              speakers: int = 1, picture=None) -> tuple[str, str]:
    """The style for a clip when the owner chose Auto, and why. Rules (in order): a funny moment or
    fast, excited speech -> High Energy; a serious subject -> Documentary; money / how-to / education talk ->
    Bold Creator; a conversation or calm, slow speech -> Clean Podcast; tech or design talk -> Apple Glow; else
    the Signature look. ``picture`` (0.8.3, media/picture.py): pictures that speak for themselves (a
    documentary, a tour) get the quiet Documentary style, fast ones without a speaker (a game) High Energy."""
    scores = scores or {}
    words = len(text.split())
    rate = words / max(1.0, duration_s)
    energy = float(scores.get("energy", scores.get("emotion", 0.5)) or 0.5)

    def about(*patterns, least: int, per_100: float) -> bool:
        return _enough(sum(len(p.findall(text)) for p in patterns), words, least=least, per_100=per_100)

    shows = picture is not None and picture.kind == "scenery"
    if mode == "funny" or (rate >= 3.3 and energy >= 0.6):
        return "high_energy", f"fast, lively speech ({rate:.1f} words/s)" if mode != "funny" else "a funny moment"
    if about_serious(text):
        return "documentary", "a serious subject: calm captions, no jokes, no zooms"
    if shows and picture.motion >= 14 and rate >= 1.5 and speakers < 2:
        return "high_energy", "fast-moving pictures without a speaker (a game, sport, action)"
    if picture is not None and (shows or picture.cuts_per_min >= 5) and speakers < 2 and about(_KNOWLEDGE_WORDS, least=2, per_100=1.0):
        return "documentary", "science, nature or history told over many pictures"
    if about(_CREATOR_WORDS, _MONEY_SOUTH_ASIA, least=2, per_100=1.0):
        return "bold_creator", "money, business or how-to talk"
    if speakers >= 2:
        return "podcast_cinema", "a conversation (filmed-podcast camera: eases in, focus pulls on the big lines)"
    if shows:
        return "documentary", "pictures that tell the story themselves (few faces, many shots)"
    if rate <= 2.2 and energy < 0.5:
        return "clean_podcast", f"calm, unhurried speech ({rate:.1f} words/s)"
    if about(_TECH_WORDS, least=2, per_100=1.0):
        return "apple_motion", "tech or design talk"
    if about(_STORY_WORDS, _STORY_SOUTH_ASIA, least=3, per_100=0.8) or about(_STORY_SOUTH_ASIA, least=2, per_100=1.0):
        return "storytime", "a personal story"
    if about(_MOTIVATION_WORDS, _DRIVE_SOUTH_ASIA, least=2, per_100=1.0):
        return "rise_up", "motivation and mindset"
    return "signature", "a typical talking clip" if words >= 5 else "a clip without speech"


def video_pick(text: str, *, duration_s: float, speakers: int = 1) -> tuple[str, str] | None:
    """0.7.40: what the whole video is (a podcast, a lesson, a story …), for clips whose own words
    don't say: the clip is edited the way the video as a whole calls for. None for a typical talk."""
    key, why = auto_pick(text, duration_s=duration_s, speakers=speakers)
    return None if key == "signature" else (key, f"the whole video: {why}")


def resolve(choice: str, custom: list[dict] | None, *, text: str = "", duration_s: float = 30.0,
            scores: dict | None = None, mode: str = "standard", speakers: int = 1,
            video: tuple[str, str] | None = None, picture=None) -> StyleChoice:
    """The style a clip is made with (``choice`` is "auto", a preset key or "custom:<id>")."""
    styles = all_styles(custom)
    if choice == "auto" or choice not in styles:
        key, why = auto_pick(text, duration_s=duration_s, scores=scores, mode=mode, speakers=speakers, picture=picture)
        if key == "signature" and video is not None:
            key, why = video
        reason = f"Auto: {styles[key].name} for {why}" if choice == "auto" else f"{styles[key].name} (style {choice!r} not found)"
    else:
        key, reason = choice, f"{styles[choice].name} (chosen in Settings)"
    spec = styles[key]
    return StyleChoice(key=key, spec=spec, reason=reason, look=look_of(spec))


def look_of(spec: StyleSpec) -> dict:
    """The caption look (font, colours, effect, size, case) a style asks for."""
    return {k: v for k, v in {"font": spec.font, "text_color": spec.text_color, "highlight_color": spec.highlight_color,
                              "keyword_color": spec.keyword_color, "glow_color": spec.glow_color, "effect": spec.effect,
                              "size": spec.size, "case": spec.case, "box_color": spec.box_color}.items() if v}


def merge_look(style_look: dict, owner: dict) -> dict:
    """The owner's own caption choices (Settings > Captions) win over the style's."""
    return {**style_look, **{k: v for k, v in owner.items() if v not in (None, "", "style")}}
