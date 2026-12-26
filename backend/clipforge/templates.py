"""Ready-made templates (0.8.0): the layout, captions, colours, camera, sound and length of a Short in
one choice. A template is data (this file, or a ``.cftemplate`` JSON file the owner imports).

A template never touches how sharply a Short is encoded: only the settings in ``ALLOWED`` can be set,
and frame rate, resolution and encoder quality are not among them."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from .styles import StyleSpec, slug

#: "card": the picture as a rounded card on a page; "title": full screen with the headline staying on top (0.8.5)
Layout = Literal["auto", "fill", "fit", "split", "headline", "stack", "card", "title", "explain"]
Category = Literal["podcast", "education", "business", "story", "motivation", "entertainment", "news", "minimal", "meme", "animated", "viral", "mine"]

#: ClipSettings a template may set. Picture and sound quality are the owner's, never a template's.
ALLOWED = frozenset({
    "remove_silences", "min_silence_to_cut_s", "remove_filler_words", "punch_in_zoom", "sound_effects", "transitions",
    "keyword_icons", "animations", "text_behind", "bottom_blur", "bottom_fade", "camera_moves", "color_look",
    "color_look_strength", "explainer_cards", "focus_blur", "focus_look", "focus_span", "progress_bar", "burn_captions",
    # 0.8.2
    "eye_focus", "word_zoom", "reactions", "reaction_look", "memes", "meme_kinds", "meme_sounds", "animated_scenes", "scene_palette",
    "decoration", "frame", "background_swap",
    # 0.8.5
    "scene_layout", "sound_leads", "screen_focus", "use_licensed_music"})
#: The owner's own caption look; a chosen template replaces it (that is what choosing one means).
LOOK_FIELDS = {"caption_animation": "style", "caption_font": "", "caption_text_color": "", "caption_highlight_color": "",
               "caption_keyword_color": "", "caption_effect": "style", "caption_size": "style", "caption_case": "style", "caption_place": "style"}
#: Media-library tags that mark a video as the lower half of the "stack" layout.
STACK_TAGS = ("gameplay", "satisfying", "background", "loop")
#: 0.8.5: the videos drawn for CLIPFORGE that run below the speaker when the owner has none (scripts/make_loops.py)
LOOPS = {"run": "Ball run on a neon road", "pendulum": "Pendulum wave", "arcs": "Bouncing arcs"}


def loop_file(name: str = "") -> Path:
    return Path(__file__).parent / "assets" / "loops" / f"{name if name in LOOPS else 'run'}.mp4"


_HEX = re.compile(r"#[0-9A-Fa-f]{6}")


class Template(BaseModel):
    id: str = Field("", max_length=60)
    name: str = Field(..., min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    category: Category = "mine"
    best_for: str = Field("", max_length=160)
    layout: Layout = "auto"
    #: "blur" (the picture itself, blurred), a colour, or two colours with a comma ("headline" and "card" layouts)
    background: str = "blur"
    #: the headline: words in a box, or plain words
    title: Literal["box", "plain", "question", "post"] = "box"
    title_color: str = "#111111"
    title_box: str = "#FFFFFF"
    #: 0.8.5 ("stack"): the video below when the media library has none: a key of LOOPS
    second: Literal["", "run", "pendulum", "arcs"] = ""
    #: how long the clips are when the request does not say
    length: Literal["", "auto", "20", "30", "45", "60"] = ""
    style: StyleSpec
    settings: dict[str, Any] = Field(default_factory=dict)

    @field_validator("background")
    @classmethod
    def _background(cls, value: str) -> str:
        colours = value.replace(" ", "").split(",")
        if value != "blur" and not (len(colours) <= 2 and all(_HEX.fullmatch(c) for c in colours)):
            raise ValueError('background is "blur", a colour like #101820 or two like #101820,#4A2FBD')
        return ",".join(colours)

    @field_validator("title_color", "title_box")
    @classmethod
    def _colour(cls, value: str) -> str:
        if not _HEX.fullmatch(value):
            raise ValueError("colours are written like #FFE500")
        return value.upper()

    @field_validator("settings")
    @classmethod
    def _settings(cls, value: dict) -> dict:
        from .services.app_settings import ClipSettings

        unknown = set(value) - ALLOWED
        if unknown:
            raise ValueError(f"a template cannot set {', '.join(sorted(unknown))}")
        checked = ClipSettings(**value)
        return {k: getattr(checked, k) for k in value}


def _t(id: str, name: str, category: Category, description: str, best_for: str, style: dict, *, layout: Layout = "auto",
       settings: dict | None = None, **more) -> Template:
    return Template(id=id, name=name, category=category, description=description, best_for=best_for, layout=layout,
                    style=StyleSpec(name=name, **style), settings=settings or {}, **more)


_YELLOW, _GREEN, _RED, _WHITE, _BLACK = "#FFE500", "#3CF07A", "#FF3B30", "#FFFFFF", "#111111"

BUILTIN: tuple[Template, ...] = (
    # ---------------------------------------------------------------- 0.8.5: the formats that travel now, each a whole edit (docs/STYLE_GUIDE.md)
    _t("green_explainer", "Picture explains, you talk", "viral",
       "The upper part changes to a new animated picture every few seconds, you stay underneath and explain it.",
       "News, facts, how things work", {"caption_style": "word_box", "font": "montserrat", "highlight_color": "#7C3AED", "keyword_color": _YELLOW,
       "motion": "off", "sfx": "soft"}, layout="explain", settings={"explainer_cards": "off", "text_behind": "off", "keyword_icons": "off", "animations": "off"}, length="30"),
    _t("double_screen", "Double screen", "viral",
       "You on top, a ball run below that keeps the eyes busy, single words in the middle.",
       "Stories, opinions, Reddit-style clips", {"caption_style": "word_pop", "font": "montserrat", "highlight_color": _YELLOW, "keyword_color": _GREEN,
       "motion": "off", "pacing": True, "sfx": "soft"}, layout="stack", second="run", length="30"),
    _t("satisfying_split", "Satisfying split", "viral",
       "You on top, a calm pendulum wave below.", "Advice, calm stories, study talk",
       {"caption_style": "lyrics", "font": "outfit", "case": "sentence", "highlight_color": _WHITE, "keyword_color": "#8BE9FD", "effect": "shadow",
        "motion": "off", "sfx": "none"}, layout="stack", second="pendulum", length="45"),
    _t("question_card", "Question card", "viral",
       "The question stays on a card at the top until the end, you answer it full screen.",
       "Q&A, advice, replies to your viewers", {"caption_style": "bold_pop", "font": "poppins", "highlight_color": "#FF5CA8", "keyword_color": _YELLOW,
       "motion": "subtle", "sfx": "soft"}, layout="title", title="question", title_color=_BLACK, title_box="#8B3DFF",
       settings={"text_behind": "off", "keyword_icons": "on"}, length="45"),
    _t("post_video", "Post with a video", "viral",
       "White page, your line written like a post, the video as a round card under it.",
       "Opinions, quotes, funny moments", {"caption_style": "word_pop", "font": "inter", "case": "sentence", "text_color": _BLACK, "highlight_color": "#1D6FFF",
       "keyword_color": "#1D6FFF", "motion": "off", "sfx": "none"}, layout="card", background="#FFFFFF", title="post", title_color="#0F1419", length="30"),
    _t("post_video_dark", "Post with a video, dark", "viral",
       "The same on black: your line on top, the video as a round card.",
       "Opinions, sport, tech", {"caption_style": "word_pop", "font": "inter", "case": "sentence", "highlight_color": _YELLOW, "motion": "off", "sfx": "soft"},
       layout="card", background="#000000", title="post", title_color=_WHITE, length="30"),
    _t("colour_card", "Colour card", "viral",
       "The video as a round card on two colours that flow into each other, a big headline above.",
       "Podcast moments, brands, tips", {"caption_style": "bold_pop", "font": "gabarito", "highlight_color": _YELLOW, "keyword_color": _WHITE,
       "motion": "off", "sfx": "soft", "progress_bar": True}, layout="card", background="#FF4D8D,#5B2BE0", title="plain", title_color=_WHITE, length="30"),
    _t("wait_for_it", "Wait for it", "viral",
       "The promise stays on top until the end, a bar shows how close the ending is, the camera creeps in.",
       "Reveals, stories with an ending, before and after", {"caption_style": "bold_pop", "font": "poppins", "highlight_color": _YELLOW, "keyword_color": _RED,
       "motion": "subtle", "camera": "drift", "sfx": "full", "progress_bar": True, "bottom_fade": True}, layout="title", title="box",
       title_color=_BLACK, title_box=_WHITE, settings={"progress_bar": True, "reactions": "on", "text_behind": "off"}, length="30"),
    _t("top_ranking", "Ranking", "viral",
       "A yellow title that stays, a badge for each place, a sound and a zoom on every number.",
       "Top 3, top 5, best and worst", {"caption_style": "bold_pop", "font": "anton", "highlight_color": _YELLOW, "keyword_color": _GREEN, "motion": "normal",
       "pacing": True, "icons": True, "sfx": "full", "transition": "flash", "progress_bar": True}, layout="title", title="plain", title_color=_YELLOW,
       settings={"animations": "more", "progress_bar": True, "word_zoom": "on", "text_behind": "off"}, length="45"),
    _t("video_essay", "Video essay", "viral",
       "Paper-coloured charts and maps cut in while you talk, one clean typeface, film colours.",
       "History, money, politics, science", {"caption_style": "clean_lower", "font": "roboto", "case": "sentence", "motion": "off", "camera": "drift",
       "look": "film", "sfx": "soft"}, settings={"animated_scenes": "busy", "scene_layout": "full", "scene_palette": "paper", "explainer_cards": "off"}, length="60"),
    _t("faceless_facts", "Faceless facts", "viral",
       "No face needed: dark animated scenes, big numbers and icons for the whole Short.",
       "Fact channels, voice-over, audio", {"caption_style": "one_word", "font": "bebas", "highlight_color": _WHITE, "keyword_color": _YELLOW, "effect": "shadow",
       "motion": "off", "sfx": "full"}, settings={"animated_scenes": "full", "scene_palette": "midnight", "animations": "off", "keyword_icons": "off",
       "text_behind": "off", "focus_blur": "off"}, length="30"),
    _t("fast_cuts", "Fast cuts", "viral",
       "Every pause goes, the picture moves every second or two, white flashes, hard sounds.",
       "Hustle, sport, hype, quick tips", {"caption_style": "one_word", "font": "anton", "size": "large", "highlight_color": _WHITE, "keyword_color": _YELLOW,
       "effect": "shadow", "motion": "strong", "pacing": True, "punch_in": True, "sfx": "full", "transition": "flash", "look": "vivid"},
       settings={"min_silence_to_cut_s": 0.3, "word_zoom": "on", "remove_silences": True, "remove_filler_words": True, "explainer_cards": "off"}, length="20"),
    _t("one_take", "One take", "viral",
       "One camera, no zooms, no effects, small plain words: it looks filmed and posted.",
       "Honest talk, confessions, advice", {"caption_style": "word_pop", "font": "tiktok_sans", "size": "small", "case": "sentence", "highlight_color": _WHITE,
       "keyword_color": _WHITE, "effect": "shadow", "motion": "off", "camera": "still", "punch_in": False, "sfx": "none", "transition": "none"},
       settings={"animations": "off", "keyword_icons": "off", "explainer_cards": "off", "text_behind": "off", "focus_blur": "off", "camera_moves": "still",
                 "animated_scenes": "off", "memes": "off", "word_zoom": "off", "eye_focus": "off", "reactions": "off", "progress_bar": False}, length="45"),
    _t("phone_cinema", "Phone cinema", "viral",
       "Film colours, black bars, dust in the light, a slow camera: a phone video like a film.",
       "Travel, craft, places, portraits", {"caption_style": "smooth", "font": "instrument_serif", "case": "sentence", "effect": "shadow", "highlight_color": _WHITE,
       "keyword_color": "#F5C451", "look": "cinematic", "motion": "off", "camera": "drift", "sfx": "none"},
       settings={"frame": "cinema", "decoration": "dust", "color_look_strength": 0.8, "explainer_cards": "off", "keyword_icons": "off"}, length="45"),
    _t("cozy_diary", "Cozy diary", "viral",
       "Warm light leaks, an instant-photo edge and handwriting.",
       "Day in the life, food, home, study", {"caption_style": "signature", "font": "caveat_brush", "size": "large", "case": "sentence", "highlight_color": "#FFD9A0", "effect": "shadow",
       "look": "warm", "motion": "subtle", "camera": "drift", "sfx": "none"}, settings={"decoration": "light_leak", "frame": "photo", "explainer_cards": "off"}, length="30"),
    _t("hot_take", "Hot take", "viral",
       "The opinion in a red bar on top, zooms to the eyes, an alarm on the wildest line.",
       "Strong opinions, rants, debates", {"caption_style": "bold_pop", "font": "archivo", "highlight_color": _WHITE, "keyword_color": _RED, "motion": "normal",
       "pacing": True, "sfx": "full"}, layout="title", title="box", title_color=_WHITE, title_box="#E11D2E",
       settings={"reactions": "on", "reaction_look": "alarm", "eye_focus": "on", "word_zoom": "on", "text_behind": "off"}, length="30"),
    # ---------------------------------------------------------------- podcast / interview
    # 0.8.7: ideas from the open-source collections the owner chose (OpenEffect, React Bits, OpenTV), made with CLIPFORGE's own means
    _t("red_carpet", "Red carpet", "viral",
       "Photographers flash around you as you start and on your strong words, with the sound of their cameras.",
       "Fashion, launches, big announcements", {"caption_style": "shine", "font": "poppins", "case": "upper", "highlight_color": "#FFD166",
       "keyword_color": _WHITE, "look": "vivid", "motion": "normal", "punch_in": True, "sfx": "soft", "transition": "paparazzi"}, length="30"),
    _t("shiny_words", "Shiny words", "business",
       "A light runs through every spoken word, on a clean picture.",
       "Brands, offers, product talk", {"caption_style": "shine", "font": "outfit", "case": "sentence", "highlight_color": "#7DD3FC",
       "keyword_color": "#FDE68A", "motion": "subtle", "sfx": "soft"}, length="30"),
    _t("rolling_words", "Rolling words", "motivation",
       "One big word at a time rolls into the same place, like a counter wheel.",
       "Quick lines, lists, energy", {"caption_style": "roll", "font": "montserrat", "highlight_color": _WHITE, "keyword_color": _YELLOW,
       "motion": "normal", "pacing": True, "sfx": "soft"}, length="30"),
    _t("neon_drama", "Neon drama", "story",
       "Cold film colours, cinema bars, soft lights in the air and quiet words: a scene from a night film.",
       "Short dramas, confessions, night stories", {"caption_style": "editorial", "font": "dm_serif", "case": "sentence", "highlight_color": _WHITE,
       "keyword_color": "#FF5CA8", "effect": "shadow", "look": "cinematic", "camera": "drift", "motion": "off", "decoration": "bokeh", "frame": "cinema",
       "transition": "dip", "sfx": "soft"}, length="45"),
    _t("podcast_split", "Podcast split", "podcast", "Both people on screen, one above the other, captions on the line between them.",
       "Interviews and two-person podcasts", {"caption_style": "bold_pop", "font": "montserrat", "highlight_color": _YELLOW,
       "keyword_color": _GREEN, "motion": "off", "sfx": "soft"}, layout="split", length="60"),
    _t("podcast_headline", "Podcast headline", "podcast", "A headline box on top, the speaker in the middle, captions underneath.",
       "Podcast quotes that need context", {"caption_style": "word_box", "font": "gabarito", "highlight_color": "#7C3AED",
       "keyword_color": _YELLOW, "case": "sentence", "motion": "off"}, layout="headline", length="45"),
    _t("podcast_cinema", "Podcast cinema", "podcast", "Warm film colours, a slow push-in and calm captions.",
       "Long, thoughtful conversations", {"caption_style": "smooth", "font": "jakarta", "case": "sentence", "effect": "shadow",
       "highlight_color": _WHITE, "keyword_color": "#FFD166", "camera": "drift", "motion": "off", "look": "cinematic", "bottom_fade": True},
       settings={"camera_moves": "podcast"}, length="60"),
    _t("clean_interview", "Clean interview", "podcast", "White words, one accent colour, no effects in the way.",
       "Experts and guests", {"caption_style": "lyrics", "font": "inter", "case": "sentence", "effect": "shadow", "highlight_color": _WHITE,
       "keyword_color": "#5AC8FA", "motion": "subtle", "sfx": "none"}, length="45"),
    # ---------------------------------------------------------------- education
    _t("hook_teach", "Hook and teach", "education", "Big bold captions, icons and counters for what is explained.",
       "Tips, how-to and lessons", {"caption_style": "bold_pop", "font": "montserrat", "highlight_color": _YELLOW,
       "keyword_color": _GREEN, "motion": "normal", "pacing": True, "icons": True, "sfx": "soft", "progress_bar": True},
       settings={"animations": "more", "keyword_icons": "on"}, length="45"),
    _t("list_countdown", "List countdown", "education", "Step badges, ticks and a headline that stays: people wait for the last point.",
       "“5 ways to…”, rankings, mistakes", {"caption_style": "boxed", "font": "poppins", "text_color": _BLACK, "box_color": _WHITE,
       "highlight_color": "#FF2D78", "motion": "off", "icons": True, "sfx": "full", "progress_bar": True}, layout="headline",
       settings={"animations": "more", "progress_bar": True}, title_box="#FFE500", length="45"),
    _t("whiteboard", "Notebook", "education", "Highlighter-pen key words on friendly rounded type.",
       "Study tips and explainers", {"caption_style": "highlight", "font": "nunito", "case": "sentence", "highlight_color": _YELLOW,
       "keyword_color": _YELLOW, "motion": "subtle", "icons": True}, length="45"),
    _t("screen_demo", "Whole frame demo", "education", "The whole picture is kept, nothing on the screen is cut off.",
       "Tutorials, screens, slides", {"caption_style": "clean_lower", "font": "roboto", "motion": "off", "sfx": "none"}, layout="fit",
       settings={"text_behind": "off", "focus_blur": "off"}, length="60"),
    # ---------------------------------------------------------------- business
    _t("bold_money", "Bold money", "business", "Heavy caps, yellow and green, quick zooms: the business-advice look.",
       "Sales, money and marketing advice", {"caption_style": "bold_pop", "font": "anton", "highlight_color": _YELLOW,
       "keyword_color": _GREEN, "motion": "strong", "pacing": True, "sfx": "full", "transition": "flash"}, length="30"),
    _t("founder_note", "Founder note", "business", "Neat modern type on a quiet picture.",
       "Founders, SaaS, product stories", {"caption_style": "word_box", "font": "bricolage", "case": "sentence",
       "highlight_color": "#2563EB", "keyword_color": "#FFFFFF", "motion": "subtle", "sfx": "none"}, length="45"),
    _t("proof_numbers", "Proof in numbers", "business", "Every number counts up and hits with a sound.",
       "Case studies and results", {"caption_style": "kinetic", "font": "league_spartan", "highlight_color": _GREEN,
       "keyword_color": _GREEN, "motion": "normal", "sfx": "full", "cards": True}, settings={"animations": "more"}, length="30"),
    # ---------------------------------------------------------------- story
    _t("storytime", "Storytime", "story", "Hand-written captions and a warm picture.",
       "Personal stories", {"caption_style": "signature", "font": "permanent_marker", "highlight_color": "#FF7A59", "motion": "subtle",
       "look": "warm", "camera": "drift"}, length="60"),
    _t("typewriter_case", "Case file", "story", "Typewriter words, cold colours, dark edges.",
       "True crime, mystery, history", {"caption_style": "typewriter", "font": "courier", "case": "sentence", "highlight_color": _WHITE,
       "keyword_color": _RED, "effect": "shadow", "look": "moody", "bottom_fade": True, "camera": "drift", "sfx": "soft"}, length="60"),
    _t("documentary", "Documentary", "story", "Elegant serif captions, slow camera, film colours.",
       "Biographies and deep stories", {"caption_style": "editorial", "font": "instrument_serif", "case": "sentence", "effect": "shadow",
       "highlight_color": _WHITE, "keyword_color": "#FFD166", "look": "film", "camera": "drift", "motion": "off", "sfx": "none"}, length="60"),
    # ---------------------------------------------------------------- motivation
    _t("motivation_dark", "Dark motivation", "motivation", "Black and white, one huge word at a time.",
       "Speeches and discipline clips", {"caption_style": "one_word", "font": "bebas", "highlight_color": _WHITE, "keyword_color": _RED,
       "effect": "shadow", "look": "bw", "motion": "normal", "sfx": "soft", "transition": "dip"}, length="30"),
    _t("words_behind", "Words behind you", "motivation", "Giant key words stand behind the speaker.",
       "One person facing the camera", {"caption_style": "signature", "font": "anton", "highlight_color": _YELLOW, "effect": "shadow",
       "text_behind": True, "motion": "subtle", "sfx": "soft"}, settings={"text_behind": "on"}, length="30"),
    _t("golden_quote", "Golden quote", "motivation", "A calm serif line with a golden key word.",
       "Quotes, faith and reflection", {"caption_style": "editorial", "font": "dm_serif", "case": "sentence", "effect": "shadow",
       "highlight_color": _WHITE, "keyword_color": "#F5C451", "look": "warm", "motion": "off", "camera": "drift", "sfx": "none", "focus_blur": True},
       length="30"),
    # ---------------------------------------------------------------- entertainment
    _t("gameplay_stack", "Gameplay below", "entertainment",
       "You on top, a second video looping below: your own (B-roll with the tag “gameplay”) or bouncing arcs.",
       "Stories, opinions, Reddit-style clips", {"caption_style": "word_pop", "font": "luckiest", "highlight_color": _YELLOW,
       "keyword_color": _RED, "motion": "off", "sfx": "soft"}, layout="stack", second="arcs", length="45"),
    _t("comic_react", "Comic reaction", "entertainment", "Comic lettering, bounces and full sound effects.",
       "Funny moments and reactions", {"caption_style": "bounce", "font": "bangers", "size": "large", "highlight_color": _YELLOW, "keyword_color": _RED,
       "motion": "strong", "pacing": True, "sfx": "full", "transition": "flash", "look": "vivid"}, length="20"),
    _t("neon_gamer", "Neon gamer", "entertainment", "Glowing words on deep colours.",
       "Gaming, tech and music", {"caption_style": "glow_word", "font": "russo", "highlight_color": "#22D3EE", "keyword_color": "#F472B6",
       "effect": "glow", "glow_color": "#22D3EE", "motion": "normal", "sfx": "full", "look": "cool"}, length="30"),
    _t("lyric_flow", "Lyric flow", "entertainment", "Words light up in time, like a lyric video.",
       "Music, poetry and singing", {"caption_style": "lyrics", "font": "outfit", "case": "sentence", "highlight_color": _WHITE,
       "keyword_color": "#F9A8D4", "effect": "shadow", "look": "film", "motion": "off", "sfx": "none"},
       settings={"remove_silences": False, "remove_filler_words": False}, length="30"),
    # ---------------------------------------------------------------- 0.8.2: memes
    _t("meme_reaction", "Meme reaction", "meme", "Snap zooms on the eyes, funny stickers and alerts, a sound for every joke.",
       "Funny talk, reactions, storytime", {"caption_style": "bounce", "font": "luckiest", "size": "large", "highlight_color": _YELLOW,
       "keyword_color": _RED, "effect": "shadow", "motion": "normal", "pacing": True, "sfx": "full", "transition": "flash", "look": "vivid"},
       settings={"memes": "more", "reactions": "on", "word_zoom": "on", "explainer_cards": "off"}, length="30"),
    _t("meme_classic", "Classic meme", "meme", "Heavy white capitals on a black page, a headline on top, stickers on the punchline.",
       "Jokes and relatable moments", {"caption_style": "bold_pop", "font": "passion", "highlight_color": _WHITE, "keyword_color": _YELLOW,
       "motion": "off", "sfx": "full"}, layout="headline", background="#000000", title="plain", title_color=_WHITE,
       settings={"memes": "on", "meme_kinds": ["sticker", "confetti", "own"], "explainer_cards": "off"}, length="20"),
    _t("alert_overload", "Alert overload", "meme", "Phone notifications, error boxes and breaking news about what is said.",
       "Commentary, rants, money stories", {"caption_style": "word_pop", "font": "tiktok_sans", "highlight_color": _YELLOW,
       "keyword_color": _RED, "motion": "normal", "sfx": "full"},
       settings={"memes": "more", "meme_kinds": ["alert", "own"], "reactions": "on", "reaction_look": "alarm", "explainer_cards": "off"}, length="30"),
    _t("boss_moment", "Boss moment", "meme", "Pixel sunglasses land on the speaker, a slow move to the eyes, one huge word at a time.",
       "Clever answers and wins", {"caption_style": "one_word", "font": "passion", "highlight_color": _WHITE, "keyword_color": _YELLOW,
       "effect": "shadow", "motion": "subtle", "sfx": "full", "transition": "dip"},
       settings={"memes": "on", "meme_kinds": ["shades", "confetti"], "eye_focus": "on"}, length="20"),
    _t("manga_shock", "Manga shock", "meme", "Comic speed lines and a snap zoom when something unbelievable is said.",
       "Plot twists, anime and gaming talk", {"caption_style": "bounce", "font": "bangers", "highlight_color": _YELLOW, "keyword_color": _RED,
       "motion": "strong", "pacing": True, "sfx": "full", "look": "vivid"},
       settings={"reactions": "on", "reaction_look": "manga", "word_zoom": "on"}, length="30"),
    # ---------------------------------------------------------------- 0.8.2: animated
    _t("animated_story", "Fully animated", "animated", "The whole Short is animation: numbers, charts, icons and moving type follow the voice.",
       "Facts, lessons, faceless channels, audio only", {"caption_style": "clean_lower", "font": "poppins", "motion": "off", "sfx": "soft"},
       settings={"animated_scenes": "full", "animations": "off", "keyword_icons": "off", "text_behind": "off", "focus_blur": "off"}, length="45"),
    _t("animated_explainer", "Animated explainer", "animated", "The speaker, with full-screen animated scenes where something needs explaining.",
       "Teaching, money, science", {"caption_style": "bold_pop", "font": "figtree", "highlight_color": _YELLOW, "keyword_color": _GREEN,
       "motion": "subtle", "icons": True, "sfx": "soft"}, settings={"animated_scenes": "mix", "word_zoom": "on"}, length="45"),
    # ---------------------------------------------------------------- 0.8.2: camera, background, decoration
    _t("eye_lock", "Eye lock", "motivation", "The camera moves to the eyes and follows them; strong words get a zoom.",
       "One person talking straight to you", {"caption_style": "smooth", "font": "sora", "case": "sentence", "effect": "shadow",
       "highlight_color": _WHITE, "keyword_color": "#FFD166", "look": "cinematic", "motion": "off", "camera": "drift", "sfx": "soft"},
       settings={"eye_focus": "on", "word_zoom": "on"}, length="30"),
    _t("plot_twist", "Plot twist", "story", "Black and white, cinema bars and a black screen on the twist.",
       "Mystery and true stories", {"caption_style": "typewriter", "font": "courier", "case": "sentence", "effect": "shadow",
       "highlight_color": _WHITE, "keyword_color": _RED, "look": "moody", "bottom_fade": True, "motion": "off", "sfx": "full"},
       settings={"reactions": "on", "reaction_look": "dramatic", "eye_focus": "on", "decoration": "dust"}, length="60"),
    _t("studio_swap", "New studio", "business", "Your room disappears: you sit in a podcast studio.",
       "Talking heads filmed at home", {"caption_style": "word_box", "font": "sora", "case": "sentence", "highlight_color": "#2563EB",
       "keyword_color": _WHITE, "motion": "subtle", "sfx": "none"}, settings={"background_swap": "studio", "eye_focus": "on"}, length="45"),
    _t("dusty_film", "Dusty film", "story", "Grain, scratches and film holes along the edge.",
       "Memories, history, old stories", {"caption_style": "editorial", "font": "dm_serif", "case": "sentence", "effect": "shadow",
       "highlight_color": _WHITE, "keyword_color": "#F5C451", "look": "film", "motion": "off", "camera": "drift", "sfx": "none"},
       settings={"decoration": "film", "frame": "film_strip"}, length="45"),
    _t("retro_vhs", "Retro VHS", "entertainment", "A camcorder display, tape lines and colour glitches.",
       "Nostalgia, music, gaming", {"caption_style": "typewriter", "font": "vt323", "size": "large", "highlight_color": _GREEN,
       "keyword_color": "#F472B6", "effect": "shadow", "look": "vintage", "motion": "subtle", "sfx": "full"},
       settings={"decoration": "vhs", "frame": "camcorder", "reactions": "on", "reaction_look": "glitch"}, length="30"),
    # ---------------------------------------------------------------- 0.8.4: the new caption looks
    _t("glass_talk", "Clear glass", "minimal", "Words on a rounded pane of glass, the spoken one in yellow.",
       "Tech, design and calm advice", {"caption_style": "glass", "font": "jakarta", "highlight_color": _YELLOW, "motion": "subtle",
       "camera": "drift", "sfx": "none"}, length="45"),
    _t("stacked_punch", "Stacked punch", "business", "Words build up line by line around one huge word.",
       "Strong opinions and business advice", {"caption_style": "stack", "font": "montserrat", "highlight_color": _YELLOW,
       "motion": "normal", "pacing": True, "sfx": "soft"}, length="30"),
    _t("paper_sticker", "Paper sticker", "entertainment", "Cut-out words stuck on a little crooked.",
       "Vlogs, food, lifestyle", {"caption_style": "sticker", "font": "gabarito", "highlight_color": "#FF3B6B", "motion": "normal",
       "sfx": "full", "look": "vivid"}, length="30"),
    _t("chat_bubble", "Speech bubble", "podcast", "Every line in a round blue bubble, like a message.",
       "Conversations, dating, Q&A", {"caption_style": "bubble", "font": "figtree", "highlight_color": "#2F7BFF", "motion": "subtle",
       "sfx": "soft"}, length="45"),
    _t("wave_fun", "Letter wave", "entertainment", "A wave runs through every spoken word.",
       "Music, kids, happy topics", {"caption_style": "wave", "font": "lilita", "highlight_color": "#38E1FF", "keyword_color": "#FF8AD8",
       "motion": "normal", "sfx": "soft", "look": "vivid"}, length="30"),
    _t("code_breaker", "Code breaker", "education", "Letters scramble like a code and lock into the word.",
       "AI, coding, hacking, crypto", {"caption_style": "decode", "font": "space_grotesk", "highlight_color": _GREEN, "keyword_color": "#38E1FF",
       "motion": "subtle", "look": "cool", "sfx": "soft"}, length="45"),
    _t("soft_focus", "Soft focus", "story", "Only the spoken word is sharp, the rest waits out of focus.",
       "Emotional and quiet stories", {"caption_style": "focus", "font": "manrope", "highlight_color": _WHITE, "keyword_color": "#FFD166",
       "motion": "off", "camera": "drift", "look": "cinematic", "sfx": "none"}, length="60"),
    _t("gold_letters", "Gold letters", "motivation", "Heavy capitals filled with gold.",
       "Success, luxury, big wins", {"caption_style": "signature", "font": "anton", "highlight_color": _WHITE, "effect": "gold",
       "motion": "normal", "sfx": "full", "look": "moody"}, length="30"),
    _t("chrome_drive", "Chrome", "motivation", "Shiny metal letters, fast cuts, cold colours.",
       "Cars, gym, sport", {"caption_style": "bounce", "font": "kanit", "highlight_color": "#FF3B30", "effect": "chrome",
       "motion": "strong", "pacing": True, "sfx": "full", "transition": "flash", "look": "cool"}, length="20"),
    _t("sunset_vibe", "Sunset", "story", "Pink to orange letters on warm pictures.",
       "Travel, summer, romance", {"caption_style": "word_pop", "font": "outfit", "case": "sentence", "highlight_color": _WHITE,
       "effect": "sunset", "motion": "subtle", "look": "warm", "camera": "drift", "sfx": "soft"}, length="30"),
    _t("ice_cold", "Ice cold", "entertainment", "Frozen blue capitals, one big word at a time.",
       "Gaming, winter, cold facts", {"caption_style": "one_word", "font": "bebas", "highlight_color": _WHITE, "effect": "ice",
       "motion": "normal", "sfx": "full", "look": "cool"}, length="20"),
    _t("yellow_classic", "Yellow classic", "business", "Plain, big and yellow on black: the look everybody can read.",
       "Any topic, any age", {"caption_style": "bold_pop", "font": "montserrat", "text_color": _YELLOW, "highlight_color": _WHITE,
       "keyword_color": _YELLOW, "effect": "shadow", "motion": "subtle", "sfx": "soft"}, length="45"),
    # ---------------------------------------------------------------- news / minimal
    _t("breaking_news", "News headline", "news", "A red headline bar, the picture on black, clean captions.",
       "News, sport and commentary", {"caption_style": "clean_lower", "font": "barlow", "motion": "off", "sfx": "none"}, layout="headline",
       background="#0B0B0F", title_color="#FFFFFF", title_box="#E11D2E", length="30"),
    _t("white_card", "White card", "minimal", "The picture on a clean white page with a plain black headline.",
       "Quotes, brands and design", {"caption_style": "boxed", "font": "jakarta", "case": "sentence", "text_color": _WHITE,
       "box_color": _BLACK, "highlight_color": _YELLOW, "motion": "off", "sfx": "none"}, layout="headline", background="#FFFFFF",
       title="plain", title_color=_BLACK, length="30"),
    _t("native_clean", "Platform native", "minimal", "Looks typed inside the app: simple type, full screen, no effects.",
       "Vlogs, day-in-the-life, casual talking", {"caption_style": "word_pop", "font": "tiktok_sans", "case": "sentence",
       "highlight_color": _WHITE, "keyword_color": _YELLOW, "motion": "subtle", "sfx": "none"}, layout="fill",
       settings={"animations": "off", "keyword_icons": "off", "explainer_cards": "off", "progress_bar": False}, length="30"),
)
PRESETS: dict[str, Template] = {t.id: t for t in BUILTIN}


def all_templates(custom: list[dict] | None = None) -> dict[str, Template]:
    """Built-in templates, then the owner's (keys ``custom:<id>``). One broken file never hides the rest."""
    out = dict(PRESETS)
    for raw in custom or []:
        try:
            t = Template(**raw)
        except (ValueError, TypeError):
            continue
        out[f"custom:{t.id or slug(t.name)}"] = t
    return out


def clean_custom(value: list[dict]) -> list[dict]:
    out, seen = [], set()
    for raw in value:
        t = Template(**raw)
        t.id, t.category = t.id or slug(t.name), "mine"
        if t.id in seen:
            raise ValueError(f"two templates share the id {t.id!r}")
        seen.add(t.id)
        out.append(t.model_dump(exclude_none=True))
    return out


_LIST = re.compile(r"\b(number (one|two|three|\d)|first(ly)?|second(ly)?|third(ly)?|\d+ (ways|tips|things|mistakes|reasons|steps))\b", re.IGNORECASE)
_MONEY = re.compile(r"(\$\s?\d|\b(money|sales|clients?|revenue|business|marketing|profit|customers?|million)\b)", re.IGNORECASE)
_STORY = re.compile(r"\b(when i was|one day|i remember|my (mother|father|mom|dad)|years ago|that night|suddenly)\b", re.IGNORECASE)
_DRIVE = re.compile(r"\b(discipline|dream|never give up|hard work|success|believe|pain|fear|winner|champion)\b", re.IGNORECASE)


def auto_pick(text: str, *, speakers: int = 1, recent: list[str] | None = None, avoid: str | None = None, scene=None) -> tuple[str, str]:
    """(template id, why) for one clip. 0.8.5: several templates suit each kind; the last clips' ones step back."""
    from . import director

    found = {"list": len(_LIST.findall(text)), "money": len(_MONEY.findall(text)),
             "story": len(_STORY.findall(text)), "motivation": len(_DRIVE.findall(text))}
    kind = max(found, key=lambda k: found[k])
    if speakers >= 2:
        kind, why = "conversation", "two people talking"
    elif found[kind] >= 2:
        why = {"list": "a list of points", "money": "money and business", "story": "a personal story", "motivation": "a motivating speech"}[kind]
    else:
        kind, why = "talk", "one person explaining"
    scene = scene or director.Scene(kind, why)
    scene.kind, scene.why = kind, why
    pick = director.choose(scene, recent=recent, avoid=avoid, only=set(PRESETS), table=director.TEMPLATES)
    return pick.key, why + (f"; {'; '.join(pick.because)}" if pick.because else "")


def resolve(choice: str | None, custom: list[dict] | None = None, *, text: str = "", speakers: int = 1, recent: list[str] | None = None,
            kept: str | None = None, avoid: str | None = None, scene=None) -> tuple[str, Template, str] | None:
    """(key, template, why), or None when no template is chosen (or it was deleted)."""
    if not choice or choice == "none":
        return None
    templates = all_templates(custom)
    if choice == "auto":
        if kept in PRESETS and kept != avoid:
            return kept, templates[kept], "Auto: the look this clip already has"
        key, why = auto_pick(text, speakers=speakers, recent=recent, avoid=avoid, scene=scene)
        return key, templates[key], f"Auto: {why}"
    return (choice, templates[choice], "chosen") if choice in templates else None


_PACE = {"off": "The camera holds still", "subtle": "Gentle zooms", "normal": "Zooms on strong words", "strong": "Strong zooms, always moving"}
_SCREEN = {"auto": "Full screen, on the speaker", "fill": "Full screen, on the speaker", "fit": "The whole picture, nothing cut off",
           "split": "Two speakers, one above the other", "headline": "Headline, video, words under it", "stack": "You on top, a second video below",
           "card": "Video as a round card on a page", "title": "Full screen, headline stays on top", "explain": "Moving pictures above, you underneath"}
_TITLES = {"box": "in a box", "plain": "plain words", "question": "a question card", "post": "written like a post"}


def parts(t: Template) -> list[dict]:
    """0.8.5: everything this template decides, in words: [{what, how}], for the page that shows it."""
    s, x = t.style, t.settings
    out = [{"what": "Screen", "how": _SCREEN[t.layout]}]
    if t.layout in ("headline", "card", "title"):
        out.append({"what": "Headline", "how": f"Written from the clip, {_TITLES[t.title]}"})
    if t.layout == "stack":
        out.append({"what": "Second video", "how": f"Yours from the media library, or “{LOOPS[t.second or 'run']}”"})
    names = {"word_pop": "one word pops in after the other", "one_word": "one huge word at a time", "bold_pop": "heavy words, the spoken one grows"}
    from .media.caption_styles import STYLE_NAMES
    from .vendor.autoclip.captions import FONTS

    font = FONTS[s.font][0] if s.font else ""
    out.append({"what": "Captions", "how": ", ".join(v for v in (names.get(s.caption_style or "") or STYLE_NAMES.get(s.caption_style or "signature", ""), font) if v)})
    cuts = ["pauses go"] if x.get("remove_silences", True) else ["pauses stay"]
    cuts += ["something changes every few seconds"] if s.pacing else []
    cuts += {"flash": ["white flashes"], "dip": ["dips to black"], "blur": ["soft blurs"], "paparazzi": ["camera flashes"]}.get(s.transition or "", [])
    out.append({"what": "Cuts", "how": ", ".join(cuts).capitalize()})
    camera = "A slow push in" if s.camera == "drift" or x.get("camera_moves") == "podcast" else _PACE.get(s.motion or "", "Decided for each clip")
    camera += ", moves to the eyes" if x.get("eye_focus") == "on" else ""
    out.append({"what": "Camera", "how": camera})
    drawn = []
    scenes = x.get("animated_scenes", "auto")
    drawn += {"full": ["the whole Short is animation"], "busy": ["a new animated scene every few seconds"], "mix": ["animated scenes where they explain something"]}.get(scenes, [])
    drawn += ["an animated picture for every thought"] if t.layout == "explain" else []
    drawn += ["icons"] if s.icons or x.get("keyword_icons") == "on" else []
    drawn += ["counters, ticks and badges"] if x.get("animations") == "more" else []
    drawn += ["big words behind you"] if s.text_behind or x.get("text_behind") == "on" else []
    drawn += ["memes"] if x.get("memes") in ("on", "more") else []
    drawn += ["effects on shocking lines"] if x.get("reactions") == "on" else []
    drawn += [{"film": "film scratches", "dust": "dust in the light", "light_leak": "light leaks", "vhs": "tape lines"}[x["decoration"]]] if x.get("decoration") in ("film", "dust", "light_leak", "vhs") else []
    drawn += [{"rounded": "round corners", "photo": "instant-photo edge", "neon": "neon frame", "film_strip": "film holes", "camcorder": "camcorder display", "cinema": "cinema bars"}[x["frame"]]] if x.get("frame") not in (None, "auto", "off") else []
    drawn += ["another background"] if x.get("background_swap", "off") != "off" else []
    drawn += ["a progress bar"] if s.progress_bar and x.get("progress_bar", True) else []
    out.append({"what": "On screen", "how": (", ".join(drawn) or "Nothing extra").capitalize()})
    colours = {"bw": "Black and white", "cinematic": "Cinema colours", "film": "Film colours", "warm": "Warm", "cool": "Cool", "moody": "Dark and moody", "vivid": "Strong colours", "vintage": "Old tape"}
    out.append({"what": "Colour", "how": colours.get(s.look or "", "Corrected, natural")})
    out.append({"what": "Sound", "how": {"full": "Sound effects on cuts, zooms and jokes", "soft": "Soft whooshes and pops"}.get(s.sfx or "none", "Only the voice")})
    out.append({"what": "Length", "how": f"About {t.length} seconds" if t.length.isdigit() else "As long as the moment"})
    return out


def settings_over(t: Template) -> dict[str, Any]:
    """The ClipSettings changes that put a template in charge of the look."""
    framing = {"fill": "fill", "fit": "fit"}.get(t.layout)
    return {**LOOK_FIELDS, **t.settings, **({"framing": framing} if framing else {})}


def named_in(text: str, custom: list[dict] | None = None) -> str | None:
    """The template a chat message asks for by name ("with the Podcast split template")."""
    low = text.lower()
    if "template" not in low and "टेम्पलेट" not in low:
        return None
    hits = [(len(t.name), key) for key, t in all_templates(custom).items() if t.name.lower() in low]
    return max(hits)[1] if hits else ("auto" if re.search(r"\b(auto|best|suitable) template", low) else None)
