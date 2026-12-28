"""Owner-configurable application settings with validated defaults.

Settings are grouped into sections, each validated by a Pydantic model and
stored as one JSON row. Unknown keys are rejected so a typo cannot silently
disable a safety control.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from sqlalchemy.orm import Session

from ..db.models import AppSetting
from ..media.caption_styles import CaptionStyleName
from ..platforms.names import Platform
from ..security.audit import audit

#: Platforms CLIPFORGE no longer supports (0.7.72: Pinterest). Saved lists that still name one are
#: read without it, so the rest of a saved section is kept.
REMOVED_PLATFORMS = ("pinterest",)


def without_removed(value):
    if isinstance(value, list | tuple):
        return [v for v in value if v not in REMOVED_PLATFORMS]
    return value


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AISettings(_Section):
    local_first: bool = True
    allow_paid_apis: bool = True
    daily_budget_usd: float = Field(2.0, ge=0)
    monthly_budget_usd: float = Field(20.0, ge=0)
    per_job_budget_usd: float = Field(0.5, ge=0)
    consensus_max_providers: int = Field(2, ge=1, le=5)
    llm_rerank_clips: bool = True
    #: Local models that can reason (Qwen 3.5, DeepSeek-R1…) think before answering: slower on a
    #: CPU, usually better decisions.
    local_thinking: bool = True
    #: Most tokens a local model may spend thinking per answer (on top of the answer itself).
    thinking_budget_tokens: int = Field(2048, ge=256, le=16384)
    #: How long one answer from a model on this PC may take. A 9B model on a laptop CPU needs
    #: minutes; a shorter limit made it give up and leave the work to the rules.
    local_timeout_s: int = Field(900, ge=60, le=3600)
    #: What the assistant may do in Brain Chat: "full" — change any setting and run actions
    #: (logged, undoable; spending money and publishing automatically still ask first);
    #: "ask" — propose every change for you to confirm.
    agent_access: Literal["full", "ask"] = "full"
    #: Easy jobs (titles, tags, captions, chapter names, understanding a chat message) go to a small,
    #: fast model on this PC without thinking; the big model is kept for choosing and editing clips.
    fast_easy_jobs: bool = True
    #: The small model for easy jobs; empty = automatic (the best installed 2–4B model, e.g. qwen2.5:3b).
    fast_model: str = Field("", max_length=120)


class PublishingSettings(_Section):
    policy: Literal["approval_required", "auto_publish", "draft_only"] = "approval_required"
    platforms: list[Platform] = Field(
        default_factory=lambda: ["youtube", "instagram"])
    default_privacy: Literal["private", "unlisted", "public"] = "private"
    max_per_day_youtube: int = Field(3, ge=0, le=50)
    max_per_day_instagram: int = Field(3, ge=0, le=25)
    max_per_day_tiktok: int = Field(3, ge=0, le=15)
    max_per_day_facebook: int = Field(3, ge=0, le=25)
    #: 0.9.0: posted through Zernio, the paid way (paid_service)
    max_per_day_linkedin: int = Field(2, ge=0, le=25)
    max_per_day_threads: int = Field(3, ge=0, le=50)
    max_per_day_bluesky: int = Field(3, ge=0, le=50)
    #: TikTok: "draft" sends the video to your TikTok inbox to finish posting in the app (works for every
    #: TikTok app); "direct" posts it (public posts need a TikTok app that passed TikTok's audit).
    tiktok_mode: Literal["draft", "direct"] = "draft"
    #: Who can watch direct TikTok posts (unaudited TikTok apps can only post privately).
    tiktok_privacy: Literal["SELF_ONLY", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "PUBLIC_TO_EVERYONE"] = "SELF_ONLY"
    tiktok_allow_comments: bool = True
    tiktok_allow_duet: bool = True
    tiktok_allow_stitch: bool = True
    upload_youtube_captions: bool = True
    instagram_share_to_feed: bool = True
    youtube_category_id: str = "22"
    youtube_playlist_id: str | None = None
    made_for_kids: bool = False
    #: IANA time zone used for schedules, "tomorrow at 6pm" and daily limits.
    timezone: str = "UTC"
    #: A held post whose time passed while CLIPFORGE was not running is still
    #: published if it is at most this late; otherwise it waits for the owner.
    late_grace_minutes: int = Field(180, ge=5, le=10080)
    #: Your Google project's daily YouTube API quota (10,000 unless Google granted you more). Uploads are not
    #: part of it any more: since June 2026 they have a daily limit of their own.
    youtube_daily_quota: int = Field(10_000, ge=1_000, le=10_000_000)
    #: Uploads a day your Google project may make (100 unless Google granted you more).
    youtube_daily_uploads: int = Field(100, ge=1, le=100_000)
    #: 0.12.0: also offer the paid way to connect (one sign-in through Zernio, which costs money from the third
    #: account on). Off unless the owner wants it: the free way is each platform's own. Accounts already
    #: connected through it keep working either way.
    paid_service: bool = False
    #: Force publish: lets you pick videos that go out right away, ahead of everything else, ignoring
    #: CLIPFORGE's daily limits and schedules. Platform limits (YouTube quota, upload limits) can't be
    #: skipped: a forced video waits for the reset and then goes out by itself.
    force_publish: bool = False

    @field_validator("platforms", mode="before")
    @classmethod
    def _without_removed(cls, value):
        return without_removed(value)

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown time zone {value!r}") from exc
        return value
    #: 0.8.4: post at the hours studies found best for each platform and weekday, until your own Shorts show better ones
    #: (off: 12:00, 18:00 and 21:00).
    best_times: bool = True


class SourceSettings(_Section):
    #: Download videos anyone can watch from YouTube/Instagram links with yt-dlp (never private,
    #: members-only, age-restricted, paid or DRM videos; never with a login). The owner must have
    #: the rights to reuse what is downloaded.
    public_downloads: bool = True


class ControlSettings(_Section):
    paused: bool = False
    emergency_stop: bool = False
    disabled_integrations: list[str] = Field(default_factory=list)


def check_background(value: str) -> str:
    """A background's key, checked (Settings, a template, one clip)."""
    from ..media import background

    if not background.valid(value):
        raise ValueError(f"background_swap is \"off\", one of {', '.join([*background.OWN_PICTURE, *background.BUILTIN])}, or custom:<library item>")
    return value or "off"


#: 0.8.5: what "Auto" means in each section of Video editing: these settings at their defaults.
AUTO_FIELDS: dict[str, tuple[str, ...]] = {
    "style": ("edit_style", "template"),
    "captions": ("caption_style", "caption_font", "caption_text_color", "caption_highlight_color", "caption_keyword_color", "caption_effect",
                 "caption_size", "caption_case", "caption_place"),
    "motion": ("caption_animation",),
    "background": ("text_behind", "behind_text_color", "bottom_blur", "bottom_fade", "camera_moves", "focus_blur", "focus_look", "focus_span"),
    "swap": ("background_swap",),
    "decoration": ("decoration", "frame"),
    "color": ("color_correct", "color_look", "color_look_strength", "color_lut", "color_exposure", "color_contrast", "color_saturation",
              "color_temperature", "color_tint", "color_per_shot", "color_boost", "auto_sharpen"),
    "animations": ("animations", "animation_kinds", "keyword_icons", "explainer_cards"),
    "scenes": ("animated_scenes", "scene_layout", "scene_palette"),
    "sound": ("sound_effects", "sfx_volume_db", "transitions"),
    "memes": ("memes", "meme_kinds", "meme_sounds"),
    "moments": ("eye_focus", "word_zoom", "reactions", "reaction_look"),
    "clips": ("length_mode",),
}


def auto_values(model: Any = None) -> dict[str, Any]:
    """Every setting of ``AUTO_FIELDS`` with the value that means Auto."""
    fields = (model or ClipSettings).model_fields
    return {k: fields[k].get_default(call_default_factory=True) for names in AUTO_FIELDS.values() for k in names}


#: 0.8.8: a finished Short that is only cut again (Clip Doctor): nothing is put on top of what is already in the picture
AS_IT_IS: dict[str, dict[str, Any]] = {
    "clips": {"template": "", "full_auto": False, "auto_thumbnail": False, "edit_style": "clean_podcast", "punch_in_zoom": False, "word_zoom": "off", "camera_moves": "still", "eye_focus": "off",
              "sound_effects": "off", "transitions": "off", "keyword_icons": "off", "animations": "off", "text_behind": "off", "bottom_blur": "off", "bottom_fade": "off",
              "explainer_cards": "off", "focus_blur": "off", "reactions": "off", "memes": "off", "animated_scenes": "off", "decoration": "off", "frame": "off",
              "background_swap": "off", "color_correct": False, "color_boost": False, "color_look": "none", "color_lut": "", "auto_sharpen": False, "color_per_shot": False,
              "screen_focus": False, "hide_source_subtitles": False, "text_card_audiogram": False, "close_framing": False, "voice_cleanup": False, "progress_bar": False,
              "remove_silences": False, "remove_filler_words": False, "remove_retakes": False, "use_licensed_music": False, "music": "off", "caption_language": "", "watch_video": False, "sound_leads": False, "framing": "fill"},
    "shorts": {"text_hook": False, "rehook": False, "loop_seam": False, "hook_reconstruct": False, "alternate_hooks": False, "alternate_hooks_apply": False,
               "adaptive_length": False, "complete_moments": False, "kinetic_captions": False, "tension_first": False},
    "visual": {"motion_effects": False, "camera_drift": False, "pacing": False, "split_screen": "off", "broll": False, "broll_stock": False, "broll_free": False},
}


def in_force(clips: ClipSettings) -> ClipSettings:
    """The clip settings an edit is made with: with everything on Auto, the owner's saved choices rest."""
    return clips.model_copy(update=auto_values()) if clips.full_auto else clips


class ClipSettings(_Section):
    default_count: int = Field(5, ge=1, le=30)
    min_seconds: float = Field(15, ge=3, le=180)
    max_seconds: float = Field(59, ge=5, le=900)
    # 0.7.40: "auto" = each clip is the whole engaging part, however long (up to the platforms' Shorts
    # limit); a number = clips of about that many seconds; "custom" = min_seconds .. max_seconds.
    length_mode: Literal["auto", "20", "30", "45", "60", "custom"] = "auto"
    aspects: list[Literal["9:16", "1:1", "16:9"]] = Field(default_factory=lambda: ["9:16"])
    #: 0.8.4: a connected AI model that can see looks at a few pictures of each clip before it is edited
    watch_video: bool = True
    #: 0.7.15: "signature" is the house style (docs/STYLE_GUIDE.md); a saved choice is kept.
    caption_style: CaptionStyleName = "signature"
    #: 0.7.20: the editing style (clipforge/styles.py): "auto" picks one per clip; a preset key
    #: ("signature", "bold_creator", "high_energy", "clean_podcast", "apple_glow", "lightning_neon")
    #: or "custom:<id>" for an uploaded one.
    edit_style: str = Field("auto", max_length=80)
    #: 0.8.5: everything Auto: every choice in ``AUTO_FIELDS`` is made for each clip by looking at it (director.py).
    #: The owner's own choices stay saved underneath and count again when this is switched off. On when nothing was
    #: chosen yet; choosing one thing ends it, and everything else stays on Auto.
    full_auto: bool = True
    #: 0.7.20: the owner's own caption look over the style ("style" / "" = the style decides).
    caption_animation: Literal["style", "signature", "bold_pop", "karaoke_fill", "clean_lower", "boxed", "kinetic",
                               "word_pop", "highlight", "smooth", "rise", "bounce", "typewriter", "one_word",
                               "hollow", "word_box", "lyrics", "glow_word", "flip", "zoom_line",
                               "editorial", "stack", "sticker", "wave", "decode", "focus", "bubble", "glass", "shine", "roll"] = "style"
    caption_font: str = Field("", max_length=40)
    caption_text_color: str = Field("", max_length=7)
    caption_highlight_color: str = Field("", max_length=7)
    caption_keyword_color: str = Field("", max_length=7)
    caption_effect: Literal["style", "none", "shadow", "glow", "neon", "lightning", "glass", "gold", "chrome", "sunset", "ice"] = "style"
    caption_size: Literal["style", "small", "medium", "large"] = "style"
    caption_case: Literal["style", "upper", "sentence"] = "style"
    #: 0.8.6: where the captions stand; a face is kept clear in every one of them
    caption_place: Literal["style", "low", "middle", "high"] = "style"
    #: 0.8.4: Hindi captions as people type them ("nahi, yeh mushkil hai") instead of in Devanagari
    caption_script: Literal["spoken", "latin"] = "spoken"
    #: 0.7.20: a light contrast and colour lift on every Short (off: the source's own colours).
    color_boost: bool = False
    #: 0.7.20: sound effects (media/sfx.py): "auto" follows the editing style and the video,
    #: "transitions" only a whoosh on transitions, "off" none; and their level.
    sound_effects: Literal["auto", "full", "soft", "transitions", "off"] = "auto"
    sfx_volume_db: float = Field(-16.0, ge=-30, le=-6)
    #: 0.7.20: transitions where a clip skips content: "auto" (the editing style's), "off", or one kind.
    transitions: Literal["auto", "off", "flash", "dip", "blur", "paparazzi"] = "auto"
    #: 0.7.20: keyword icons (media/icons.py): "auto" (the editing style's), "on" or "off".
    keyword_icons: Literal["auto", "on", "off"] = "auto"
    # 0.7.20: 2D animations that follow the dialogue (counters, ticks/crosses, arrows, step badges, bursts)
    animations: Literal["auto", "more", "off"] = "auto"
    animation_kinds: list[Literal["counter", "check", "cross", "arrow_up", "arrow_down", "step", "burst"]] = Field(
        default_factory=lambda: ["counter", "check", "cross", "arrow_up", "arrow_down", "step", "burst"])
    #: 0.7.20: big key words behind the speaker, and a soft blur rising from the bottom of the frame:
    #: "auto" (the editing style's), "on" or "off".
    text_behind: Literal["auto", "on", "off"] = "auto"
    #: the words' colour: "auto" (white on a dark background, near-black on a light one) or #RRGGBB
    behind_text_color: str = Field("auto", max_length=7)
    bottom_blur: Literal["auto", "on", "off"] = "auto"
    bottom_fade: Literal["auto", "on", "off"] = "auto"
    # 0.7.40: the camera. "podcast": it drifts slowly in on the speaker during each shot (and resets on
    # cuts); "still": it holds; "auto": the editing style decides. Focus: the background blurs (the
    # speaker stays sharp) on the strongest lines, a couple per clip.
    camera_moves: Literal["auto", "podcast", "still"] = "auto"
    # 0.7.50: colour. Correction (Auto: exposure, levels, white balance, shadows of badly lit scenes,
    # saturation — only what the clip needs), a creative look ("auto": the editing style's) or your own
    # .cube LUT from the media library, and sliders on top (-1..1, 0 = untouched).
    color_correct: bool = True
    color_look: Literal["auto", "none", "cinematic", "warm", "cool", "moody", "vivid", "film", "bw", "vintage"] = "auto"
    color_look_strength: float = Field(0.6, ge=0, le=1)
    color_lut: str = Field("", max_length=64)          # a library item id (kind "lut"); overrides the look
    color_exposure: float = Field(0.0, ge=-1, le=1)
    color_contrast: float = Field(0.0, ge=-1, le=1)
    color_saturation: float = Field(0.0, ge=-1, le=1)
    color_temperature: float = Field(0.0, ge=-1, le=1)
    color_tint: float = Field(0.0, ge=-1, le=1)
    auto_sharpen: bool = True                          # a soft picture is gently sharpened
    # 0.7.40: generated explainer cards (cut-aways: the frame blurred, a big icon of the concept, the word)
    explainer_cards: Literal["auto", "on", "off"] = "auto"
    focus_blur: Literal["auto", "on", "off"] = "auto"
    # 0.7.50: what the background does then ("auto": blur, or the world turns grey on an emotional
    # story) and when (the strongest moments, or the whole clip)
    focus_look: Literal["auto", "blur", "dim", "mono", "dream", "warm", "cool"] = "auto"
    focus_span: Literal["moments", "whole"] = "moments"
    # 0.8.2: the camera on moments: a slow move to the eyes that follows them, a zoom on a strong word, and
    # a look for a shocked moment (media/moments.py). "auto": the editing style decides.
    eye_focus: Literal["auto", "on", "off"] = "auto"
    word_zoom: Literal["auto", "on", "off"] = "auto"
    reactions: Literal["auto", "on", "off"] = "auto"
    reaction_look: Literal["auto", "shock", "dramatic", "manga", "glitch", "blackout", "alarm"] = "auto"
    # 0.8.2: memes on what is said (media/memes.py): which kinds, their sounds, the language of the jokes
    memes: Literal["auto", "on", "more", "off"] = "auto"
    meme_kinds: list[Literal["sticker", "alert", "shades", "confused", "confetti", "own"]] = Field(
        default_factory=lambda: ["sticker", "alert", "shades", "confused", "confetti", "own"])
    meme_sounds: bool = True
    meme_language: Literal["en", "roman"] = "en"
    # 0.8.2: animated scenes (media/scenes.py): "mix" between the pictures of the speaker, "full" the whole
    # Short; and their colours
    animated_scenes: Literal["auto", "mix", "busy", "full", "off"] = "auto"
    #: 0.8.3: where a scene goes: over the whole picture, above the speaker (who stays in view), or both in turn
    scene_layout: Literal["auto", "share", "full"] = "auto"
    #: 0.8.3: each camera or place in a clip gets its own colour correction
    color_per_shot: bool = True
    #: 0.8.3: where the clip jumps over content, the next words start a moment before their picture (J-cut)
    sound_leads: bool = True
    #: 0.8.3: screen recordings and slides: the camera goes to the part that changes
    screen_focus: bool = True
    scene_palette: Literal["auto", "midnight", "candy", "ocean", "paper", "forest", "grape", "slate"] = "auto"
    # 0.8.2: something in the air and a frame around the picture (media/decoration.py)
    decoration: Literal["auto", "off", "dust", "light_leak", "film", "bokeh", "snow", "sparks", "vhs"] = "auto"
    frame: Literal["auto", "off", "rounded", "photo", "neon", "film_strip", "camcorder", "cinema"] = "auto"
    #: 0.8.2: another background behind the speaker (media/background.py): "off", a built-in one, or
    #: "custom:<library item id>" (kind "background")
    background_swap: str = Field("off", max_length=80)
    #: 0.8.0: the ready-made template new clips use (clipforge/templates.py): "" none, "auto", a key or
    #: "custom:<id>"; and the owner's own templates.
    template: str = Field("", max_length=80)
    custom_templates: list[dict] = Field(default_factory=list, max_length=50)
    #: 0.7.20: editing styles the owner uploaded (styles.StyleSpec fields).
    custom_styles: list[dict] = Field(default_factory=list, max_length=30)

    @model_validator(mode="before")
    @classmethod
    def _was_it_auto(cls, data: Any) -> Any:
        """Settings saved before 0.8.5: whoever chose something keeps it."""
        if isinstance(data, dict) and "full_auto" not in data:
            chosen = any(k in data and data[k] != v for k, v in auto_values(cls).items())
            return {**data, "full_auto": not chosen}
        return data

    @field_validator("caption_font")
    @classmethod
    def _font(cls, value: str) -> str:
        from ..vendor.autoclip.captions import FONTS, OWN, load_own_fonts

        if value.startswith(OWN) and value not in load_own_fonts():
            return ""  # 0.8.6: an own font that was removed: the style's font again, not an error that resets everything
        if value and value not in FONTS:
            raise ValueError(f"caption_font must be one of {', '.join(FONTS)} (or empty for the style's font)")
        return value

    @field_validator("caption_text_color", "caption_highlight_color", "caption_keyword_color")
    @classmethod
    def _colour(cls, value: str) -> str:
        if value and not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise ValueError("colours are written like #FFE500 (or empty for the style's colour)")
        return value.upper()

    @field_validator("behind_text_color")
    @classmethod
    def _behind_colour(cls, value: str) -> str:
        if value in ("", "auto"):
            return "auto"
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise ValueError("the colour is \"auto\" or written like #FFFFFF")
        return value.upper()

    @field_validator("background_swap")
    @classmethod
    def _background(cls, value: str) -> str:
        return check_background(value)

    @field_validator("custom_templates")
    @classmethod
    def _templates(cls, value: list[dict]) -> list[dict]:
        from ..templates import clean_custom

        return clean_custom(value) if value else []

    @field_validator("custom_styles")
    @classmethod
    def _styles(cls, value: list[dict]) -> list[dict]:
        from ..styles import StyleSpec, slug

        out, seen = [], set()
        for raw in value:
            spec = StyleSpec(**raw)
            spec.id = spec.id or slug(spec.name)
            if spec.id in seen:
                raise ValueError(f"two styles share the id {spec.id!r}")
            seen.add(spec.id)
            out.append(spec.model_dump(exclude_none=True))
        return out
    #: 0.7.15: move a caption line off the speaker's face (below the chin, or above the head).
    caption_face_aware: bool = True
    #: 0.7.15: when the source already has subtitles in the picture, frame the Short above them.
    hide_source_subtitles: bool = True
    #: 0.7.60: an audio interview published as text cards (black screen, the words written on it) is
    #: made as an audiogram: a waveform and CLIPFORGE's large captions, not the small cards shrunk.
    text_card_audiogram: bool = True
    #: 0.7.15: bring a small, far-away speaker closer (head and shoulders), within sharpness limits.
    close_framing: bool = True
    #: 0.7.15: a gentle compressor before loudness normalisation (single-pass loudnorm alone left
    #: speech 2-3 LU under the -14 LUFS target, held back by its peaks).
    voice_leveling: bool = True
    #: 0.7.15: light sharpening after a crop is enlarged (a 9:16 crop of a landscape video is 1.8x).
    sharpen_upscale: bool = True
    #: 0.7.15: cut rumble and gently reduce steady background noise in the voice.
    voice_cleanup: bool = True
    #: 0.7.15: a thin bar along the top that fills as the clip plays (motion graphic).
    progress_bar: bool = True
    burn_captions: bool = True
    languages: list[str] = Field(default_factory=lambda: ["en"])
    #: 0.8.3: a video that is clearly in another language than the one set above is written in its own (Hindi speech
    #: set to "en" came out as English nonsense). Not used when the language was named in the request.
    check_language: bool = True
    remove_silences: bool = True
    #: 0.7.15: 0.5 s (was 0.7) - short-form pacing; each side keeps 0.15 s, so a natural breath stays.
    min_silence_to_cut_s: float = Field(0.5, ge=0.2, le=5)
    #: Cut single hesitation words ("um", "uh", Hindi/Urdu equivalents) found by speech recognition.
    remove_filler_words: bool = True  # 0.7.15: on by default
    #: 0.9.0: a sentence begun again, or said twice after a slip: the failed try is cut out (media/retakes.py)
    remove_retakes: bool = True
    punch_in_zoom: bool = True
    loudness_lufs: float = Field(-14.0, ge=-30, le=-8)
    music_volume_db: float = Field(-22.0, ge=-40, le=-6)
    use_licensed_music: bool = False
    #: 0.9.0: music the tool makes itself (media/music.py): off, the mood that fits what is said, or one mood
    music: Literal["off", "auto", "calm", "inspiring", "happy", "lofi", "tense", "epic", "sad", "energetic"] = "off"
    #: 0.9.0: captions in another language than the one spoken ("" = the spoken one; speech/caption_language.py)
    caption_language: str = Field("", max_length=3)
    #: 0.10.0: every finished clip gets a designed thumbnail by itself, and is published with it (services/covers.py)
    auto_thumbnail: bool = True
    #: Check every cut on the waveform so no word is clipped (media/cutpoints.py).
    refine_cuts: bool = True
    #: Kept pieces shorter than this are tidied (joined, or removed when silent) — no choppy edits.
    min_piece_s: float = Field(0.8, ge=0.3, le=3.0)
    #: Output frame rate: "source" keeps the video's own rate (up to 60). Instagram, TikTok and
    #: YouTube Shorts play at most 60 fps; a 90 fps render is uploaded there as a 60 fps copy.
    output_fps: Literal["source", "30", "60", "90"] = "source"
    #: Above the source's frame rate: "off" repeats frames (camera moves and zooms are still drawn
    #: for every frame); "motion" creates in-between frames (much slower, can smear fast motion).
    frame_interpolation: Literal["off", "motion"] = "off"
    #: 9:16 framing of square videos and close-ups: "auto" (wider 4:5 window over a blurred fill),
    #: "fill" (crop to fill the screen) or "fit" (always the whole frame over a blurred fill).
    framing: Literal["auto", "fill", "fit"] = "auto"
    #: Pick new clips with what the owner rated 👍 / 👎 before (learning/taste.py).
    learn_from_ratings: bool = True
    #: 0.7.71: learn how the owner works (styles they pick, how they trim, when they post) and make it
    #: the default for new clips; Brain Chat and Claude know it too (learning/habits.py).
    adapt_to_habits: bool = True
    #: Encode video and recognise speech on the graphics card when it really works (media/hardware.py).
    use_gpu: bool = True
    #: Preparing a video: "smart" keeps the original picture when it is already edit-ready (H.264, constant
    #: frame rate, up to 1080p) instead of re-encoding it — much faster and sharper Shorts; "full" always
    #: re-encodes, as before 0.7.0 (media/smart_source.py).
    prepare_mode: Literal["smart", "full"] = "smart"
    #: 0.7.15: the edit copy's short side at most this; 1440 keeps more of a 1440p/4K source's
    #: detail (sharper Shorts) at the cost of a slower preparation and render.
    edit_copy_max: Literal[1080, 1440] = 1080
    #: Move the 9:16 camera by fractions of a pixel, so slow pans glide instead of stepping (media/smooth_camera.py).
    smooth_camera: bool = True
    #: Encoding of Shorts on the processor: "best" (x264 medium, CRF 18: sharper, a little slower) or
    #: "balanced" (x264 faster, CRF 20, as before 0.7.0). The graphics card keeps its own settings.
    render_quality: Literal["best", "balanced"] = "best"
    #: Recognise speech in batches (several parts of the audio at once). Off by default: measured on
    #: Urdu it made about 45% more word mistakes (English: the same, and only ~4% faster), so CLIPFORGE
    #: recognises one part after another unless you turn this on (docs/TEST_RESULTS.md, 0.7.0).
    batched_speech: bool = False


class ShortsSettings(_Section):
    """First-3-seconds hook and loop stages. All off by
    default: existing projects render and publish exactly as before until switched on."""

    hook_scorer: bool = False          # score the first 0-3 s of every clip
    hook_reconstruct: bool = False     # remove the runway, first line within 1.5 s, frame-one text hook
    hook_gate: bool = False            # a clip whose hook stays weak is held for review, never auto-published
    hook_threshold: float = Field(0.55, ge=0, le=1)
    max_first_line_s: float = Field(1.5, ge=0.3, le=5)
    runway_search_s: float = Field(8.0, ge=1, le=30)
    text_hook: bool = True             # (with hook_reconstruct) a short whole sentence in bold on frame one, middle third (0.9.0: left out when there is none)
    text_hook_seconds: float = Field(1.5, ge=0.5, le=4)
    tension_first: bool = False        # open on the clip's own question when the answer comes first
    loop_seam: bool = False            # score/adjust the end so the replay flows; bridge when it can't
    loop_threshold: float = Field(0.6, ge=0, le=1)
    loop_search_s: float = Field(3.0, ge=0.5, le=10)
    prefer_max_s: float = Field(30, ge=10, le=90)
    max_s: float = Field(58, ge=15, le=180)
    min_s: float = Field(12, ge=3, le=60)
    complete_moments: bool = True      # 0.7.20: end after the payoff (reaction, landing, answer), not mid-moment
    # P1 — retention inside the clip
    rehook: bool = False               # pattern interrupt (zoom + text) where a thought resolves, 20-25 s
    rehook_from_s: float = Field(15, ge=5, le=60)
    rehook_to_s: float = Field(30, ge=10, le=90)
    rehook_min_clip_s: float = Field(20, ge=10, le=120)
    rehook_zoom: bool = True
    rehook_text: bool = True
    rehook_framing: bool = True        # framing line ("NOW THE IMPORTANT PART") when the next line isn't a hook
    kinetic_captions: bool = False     # phrase-by-phrase captions; 1-3 power words per line pop
    seo_transcript: bool = False       # export the clip's full spoken transcript (.txt) next to SRT/VTT
    packaging_variants: bool = False   # 2-3 ranked title / first-frame text variants; the best one is used
    title_min_chars: int = Field(30, ge=10, le=90)
    title_max_chars: int = Field(50, ge=20, le=95)
    first_frame_words: int = Field(2, ge=1, le=5)
    # P2 — guardrails and feedback
    originality_gate: bool = False     # compare with the last posts; repeat -> other title option, else hold
    originality_threshold: float = Field(0.85, ge=0.5, le=1)
    originality_compare_last: int = Field(10, ge=5, le=30)
    originality_streak: int = Field(5, ge=0, le=20)  # same template this many times in a row -> flag (0 = off)
    retention_loop: bool = False       # early-retention metrics, flop flags, ranking of hook/title styles
    flop_viewed_rate: float = Field(0.55, ge=0, le=1)       # "viewed" (vs swiped away) below this
    flop_first_3s_retention: float = Field(0.6, ge=0, le=2)  # audience still there at 3 s below this
    flop_avg_viewed_pct: float = Field(40, ge=0, le=200)    # average percentage viewed below this
    learn_from_retention: bool = False  # nudge title-option ranking by what kept viewers (needs >= 3 posts per style)
    # P3 — later
    adaptive_length: bool = False      # preferred length from the kind of clip (tip, list, story…), platforms and your data
    alternate_hooks: bool = False      # weak opening: find other openings (a stronger line later, a setup line earlier)
    alternate_hooks_apply: bool = False  # …and use the best one automatically when it passes
    ab_test: Literal["off", "title", "first_frame", "hook"] = "off"  # one A/B test at a time, across clips
    ab_min_per_arm: int = Field(5, ge=5, le=50)  # fewer can never show a clear difference


class EditorialSettings(_Section):
    """CLIPFORGE 2.0 editorial modes (docs/EDITORIAL.md). "standard" keeps the classic clip finder."""

    default_mode: Literal["standard", "perfect30", "funny"] = "standard"
    #: Chapter-first analysis of every recording (topics, with titles; used by all modes).
    chapters: bool = True
    min_chapter_s: float = Field(45, ge=10, le=600)
    #: Let the connected language model make the editorial decisions (validated; rules otherwise).
    use_llm: bool = True
    # Perfect 30-second mode
    perfect_target_s: float = Field(30, ge=10, le=90)
    perfect_tolerance: float = Field(0.2, ge=0.05, le=0.5)
    #: Open on a strong line from later in the moment ("payoff first") when the first line is weak.
    allow_cold_open: bool = True
    max_segments: int = Field(6, ge=1, le=8)
    # Funny mode
    funny_min_laughter: float = Field(0.3, ge=0.1, le=0.95)
    funny_tail_s: float = Field(1.5, ge=0.5, le=3.0)
    funny_max_setup_s: float = Field(25, ge=3, le=90)


class VisualSettings(_Section):
    """CLIPFORGE 2.0 Stage 3 visual editing (docs/VISUAL.md). All off by default: existing clips
    render exactly as before until switched on."""

    #: Eased push-in on the hook, punch-in on the payoff/reaction, one emphasis punch-in.
    motion_effects: bool = False
    motion_intensity: Literal["subtle", "normal", "strong"] = "subtle"
    # 0.7.40: the camera between effects: "drift" eases slowly in on the speaker during each shot
    # (podcast camera); "still" holds.
    camera_drift: bool = False
    #: A visual change every 2.5-5 s where the content calls for it (tighter framing cuts in).
    pacing: bool = False
    #: Two people on screen together -> one above the other in 9:16.
    split_screen: Literal["off", "auto"] = "auto"  # 0.8.3: on (was off): a video call was a thin strip
    #: 0.8.4: in a split-screen, go to the person who talks, show both, come closer, catch reactions
    split_follow: bool = True
    #: Cutaways from the media library (rights-confirmed B-roll) that match what is said.
    broll: bool = False
    broll_max_share: float = Field(0.3, ge=0.05, le=0.6)
    broll_min_match: float = Field(0.65, ge=0.2, le=0.95)
    #: Suggest B-roll prompts for lines that would benefit from a visual nobody supplied.
    broll_prompts: bool = True
    # 0.7.50: B-roll from Pexels' free stock videos for what is said (needs your free Pexels API key,
    # saved encrypted under Settings → Video editing; downloaded once into a cache)
    broll_stock: bool = False
    #: 0.8.3: photos of the things a clip names, from Wikimedia Commons, NASA and Openverse (public domain and
    #: CC0 only; no account, no key). Only the searched word is sent; found pictures are kept in a cache.
    broll_free: bool = False


class AutomationSettings(_Section):
    """Full automation (docs/AUTOMATION.md): find what's trending, turn matching videos you have the
    rights to into Shorts, publish them across your accounts and learn what works. Off by default."""

    enabled: bool = False
    #: Where trends are read (official APIs, metadata only). TikTok and Instagram offer apps no
    #: trending feed; Facebook and Twitch were left out on purpose.
    scan_platforms: list[Literal["youtube"]] = Field(default_factory=lambda: ["youtube"])
    @field_validator("scan_platforms", mode="before")
    @classmethod
    def _scan_without_removed(cls, value):
        return without_removed(value)

    #: Country for trending charts (ISO 3166 code, e.g. US, GB, PK, IN).
    region: str = Field("US", pattern=r"^[A-Z]{2}$")
    #: Your niche: topics to look for (empty = whatever trends).
    topics: list[str] = Field(default_factory=list, max_length=30)
    #: Where videos come from: your own videos (processed before, your YouTube channel, Drive, library);
    #: Creative Commons (CC BY) YouTube videos, credited; creators who allow clipping (listed below);
    #: trending YouTube videos and Shorts by other creators — credited, and each Short waits for
    #: your OK before it is posted.
    sources: list[Literal["own_videos", "creative_commons", "permission_channels", "trending_videos"]] = Field(
        default_factory=lambda: ["own_videos"])
    #: YouTube channel IDs (UC…) of creators who allow clipping (gave you permission to reuse their videos).
    permission_channels: list[str] = Field(default_factory=list, max_length=50)
    #: Trending videos: skip ones shorter than this (20 s lets trending Shorts in; longer = only full videos).
    trending_min_seconds: int = Field(20, ge=20, le=1200)
    #: With trending videos on: use them first; your own videos only fill the places left over.
    #: Off: the best match wins, and your own videos count 1.5x (the old behaviour).
    prefer_trending: bool = True
    #: Trending videos: skip music videos (labels block or claim clips of them almost always).
    skip_music: bool = True
    run_every_hours: int = Field(6, ge=1, le=72)
    #: New source videos per run, and Shorts made from each.
    videos_per_run: int = Field(2, ge=1, le=10)
    clips_per_video: int = Field(3, ge=1, le=10)
    #: Publish the Shorts by itself (otherwise they wait for your approval). Shorts made from other
    #: creators' trending videos always wait for your OK.
    auto_publish: bool = False
    #: Also publish Shorts from Creative Commons videos and creators who allow clipping by themselves
    #: (always credited).
    auto_publish_licensed: bool = False
    #: 0.9.0: every new long video on the owner's own channel becomes clips by itself (services/channels.py), also when
    #: the search for trends above is off. Empty channel: the connected YouTube channel.
    new_uploads: bool = False
    own_channel: str = Field("", max_length=200)
    new_uploads_min_minutes: int = Field(4, ge=1, le=120)
    #: Use a source again for the same topic only after this many days.
    reuse_after_days: int = Field(30, ge=1, le=365)


class BrandKit(_Section):
    """0.9.0: the look of one client or channel (services/brands.py). An empty value: as in the owner's own settings."""

    id: str = Field(..., min_length=1, max_length=60, pattern=r"^[a-z0-9-]+$")
    name: str = Field(..., min_length=1, max_length=80)
    accent_color: str = Field("", pattern=r"^(#[0-9A-Fa-f]{6})?$")
    channel_name: str = Field("", max_length=120)
    watermark_library_item_id: str | None = None
    watermark_position: Literal["top_left", "top_right", "bottom_left", "bottom_right"] = "top_right"
    caption_font: str = Field("", max_length=80)
    caption_text_color: str = Field("", pattern=r"^(#[0-9A-Fa-f]{6})?$")
    caption_highlight_color: str = Field("", pattern=r"^(#[0-9A-Fa-f]{6})?$")
    template: str = Field("", max_length=80)
    edit_style: str = Field("", max_length=80)
    music: Literal["", "off", "auto", "calm", "inspiring", "happy", "lofi", "tense", "epic", "sad", "energetic"] = ""
    caption_language: str = Field("", max_length=3)
    #: names said in this client's videos, spelled right (as in Settings → Words)
    names: list[str] = Field(default_factory=list, max_length=100)
    #: put under every post: a link, hashtags, a line about the client
    post_ending: str = Field("", max_length=1000)
    #: platform -> the account these clips go out on; with any of them set, never on another one
    accounts: dict[str, str] = Field(default_factory=dict)


class BrandSettings(_Section):
    accent_color: str = Field("#FFD400", pattern=r"^#[0-9A-Fa-f]{6}$")
    watermark_library_item_id: str | None = None
    watermark_position: Literal["top_left", "top_right", "bottom_left", "bottom_right"] = "top_right"
    channel_name: str = ""
    #: 0.9.0: a look of its own for each client or channel
    kits: list[BrandKit] = Field(default_factory=list, max_length=60)


class AnalyticsSettings(_Section):
    collection_offsets_hours: list[float] = Field(default_factory=lambda: [1, 24, 72, 168, 672])


class DoctorSettings(_Section):
    """0.8.8, Clip Doctor (doctor/): Shorts that got stuck, why, and a better cut of them."""

    #: Look once a day which Shorts of the connected YouTube channel got stuck (it only reads; nothing is changed).
    look_daily: bool = True
    #: A Short counts as stuck below this many views…
    stuck_views: int = Field(1000, ge=10, le=10_000_000)
    #: …or below this share of the channel's usual (median) views.
    stuck_share: float = Field(0.4, ge=0.05, le=0.9)
    #: Not before it had this many days to be shown around.
    min_days: int = Field(3, ge=1, le=60)
    #: The assistant tells you when it found new ones.
    tell_me: bool = True


class RetentionSettings(_Section):
    source_media_days: int = Field(30, ge=1, le=3650)
    work_files_days: int = Field(7, ge=1, le=365)
    live_buffer_minutes: int = Field(120, ge=5, le=1440)
    keep_renders_days: int = Field(365, ge=1, le=3650)


def _clean_list(value: Any, longest: int = 60) -> list[str]:
    return list(dict.fromkeys(" ".join(str(v).split())[:longest] for v in value or [] if str(v).strip()))


class WordsSettings(_Section):
    """0.9.0: how words are written and heard (media/wordcare.py)."""

    #: Your own word list: names, brands and special words, spelled your way in every video
    #: ({"word": "Khan", "heard": ["Con"]}; "heard" are the wrong spellings it was given before).
    names: list[dict] = Field(default_factory=list, max_length=400)
    #: Swear words: "off" leaves them, "text" writes them with stars, "beep" also puts a tone over the sound.
    clean_language: Literal["off", "text", "beep"] = "off"
    #: More words to cover, and words that are never covered.
    also_rude: list[str] = Field(default_factory=list, max_length=200)
    not_rude: list[str] = Field(default_factory=list, max_length=200)

    @field_validator("names", mode="before")
    @classmethod
    def _names(cls, value: Any) -> list[dict]:
        out: dict[str, dict] = {}
        for raw in value or []:
            raw = {"word": raw} if isinstance(raw, str) else dict(raw)
            word = " ".join(str(raw.get("word", "")).split())[:60]
            if not word:
                continue
            entry = out.setdefault(word.casefold(), {"word": word, "heard": []})
            entry["word"] = word
            entry["heard"] = [h for h in _clean_list([*entry["heard"], *(raw.get("heard") or [])]) if h != word][-12:]
        return list(out.values())

    @field_validator("also_rude", "not_rude", mode="before")
    @classmethod
    def _lists(cls, value: Any) -> list[str]:
        return _clean_list(value)


class UISettings(_Section):
    show_diagnostics: bool = False


class CompanionSettings(_Section):
    """0.8.4: the assistant's character that lives on the screen."""

    #: Show the character on every page (it can be dragged anywhere, and sent away for now).
    enabled: bool = True
    character: Literal["chiku", "mishti", "bolt", "momo", "sheru", "bhootu", "chai", "panda", "mirchi", "dino"] = "chiku"
    #: What you call it. Empty: Chiku or Mishti.
    name: str = Field("", max_length=24, pattern=r"^[^\n<>{}]*$")
    #: Speak answers aloud with a voice on this computer (downloaded the first time).
    voice: bool = False
    voice_gender: Literal["character", "female", "male"] = "character"
    #: 0.8.5: one exact voice for English and for Hindi (speech/tts.py VOICES); empty: the character's own.
    voice_en: str = Field("", max_length=24, pattern=r"^[a-z_]*$")
    voice_hi: str = Field("", max_length=24, pattern=r"^[a-z_]*$")
    #: The language it answers in: the one you use, or always one.
    language: Literal["same", "english", "hindi"] = "same"
    #: What it calls you ("my name is Ali").
    person: str = Field("", max_length=24, pattern=r"^[^\n<>{}]*$")
    #: Its name starts a call: you talk back and forth until you say bye. Off: it answers once and waits for its name again.
    call_by_name: bool = True
    #: In a call you can cut in while it speaks.
    interrupt: bool = True
    #: 0.8.8: how long it waits when you stop speaking: "quick", "normal", or "patient" for people who think while they talk.
    pace: Literal["quick", "normal", "patient"] = "normal"
    #: 0.8.5: keep what you tell it about yourself (on this computer, brain/notes.py), and ask about it later.
    remember: bool = True
    ask_back: bool = True
    voice_speed: float = Field(1.0, ge=0.7, le=1.4)
    #: Listen for its name while CLIPFORGE is open. What is said is heard on this computer only and not kept.
    wake_word: bool = False
    #: 0.8.6: switched off by word ("so jao", "switch off") or by its switch: no microphone, no voice and no messages until it is
    #: called back by hand. ``listen_again``: it was listening for its name before, and does so again when it is switched on.
    asleep: bool = False
    listen_again: bool = False
    #: Your own words that switch it off, besides the built-in ones ("khatam tata, chai break").
    off_words: str = Field("", max_length=80, pattern=r"^[^\n<>{}]*$")
    #: Say where you left off when you come back.
    left_off: bool = True
    #: Tell you by itself when something finishes, fails or needs you.
    talk_while_working: bool = True


class MessengerSettings(_Section):
    """0.8.4: messages to your phone (WhatsApp, Telegram)."""

    shorts_ready: bool = True
    posted: bool = True
    problems: bool = True
    #: Once a day, the day's report at this hour (local time); -1 = off.
    daily_hour: int = Field(21, ge=-1, le=23)
    #: Send the finished Shorts themselves along (WhatsApp up to 16 MB, Telegram up to 50 MB: larger ones are made smaller
    #: for the message only; what gets posted keeps its full quality).
    send_videos: bool = True
    #: Answer and carry out what you write there, like in Brain Chat.
    two_way: bool = True


SECTIONS: dict[str, type[_Section]] = {
    "ai": AISettings,
    "publishing": PublishingSettings,
    "sources": SourceSettings,
    "control": ControlSettings,
    "clips": ClipSettings,
    "shorts": ShortsSettings,
    "editorial": EditorialSettings,
    "visual": VisualSettings,
    "brand": BrandSettings,
    "automation": AutomationSettings,
    "analytics": AnalyticsSettings,
    "retention": RetentionSettings,
    "doctor": DoctorSettings,
    "words": WordsSettings,
    "ui": UISettings,
    "companion": CompanionSettings,
    "messenger": MessengerSettings,
}


class SettingsError(ValueError):
    pass


def get_section(db: Session, name: str) -> Any:
    model = SECTIONS[name]
    row = db.get(AppSetting, name)
    stored = row.value if row is not None and isinstance(row.value, dict) else {}
    known = {k: v for k, v in stored.items() if k in model.model_fields}
    try:
        return model(**known)
    except ValidationError:
        return model()


def get_all(db: Session) -> dict[str, dict[str, Any]]:
    return {name: get_section(db, name).model_dump() for name in SECTIONS}


def update_section(db: Session, name: str, patch: dict[str, Any], *, user_id: uuid.UUID | None = None,
                   ip: str | None = None) -> Any:
    if name not in SECTIONS:
        raise SettingsError(f"Unknown settings section {name!r}")
    current = get_section(db, name).model_dump()
    merged = {**current, **patch}
    if name == "clips" and "full_auto" not in patch:  # choosing something yourself ends "everything on Auto"
        auto = auto_values()
        if current["full_auto"] and any(k in auto and v != auto[k] for k, v in patch.items()):
            merged = {**current, **auto, **patch, "full_auto": False}  # only this changes, the rest stays on Auto
    try:
        validated = SECTIONS[name](**merged)
    except ValidationError as exc:
        raise SettingsError(exc.errors(include_url=False)[0].get("msg", "Invalid value")) from exc
    row = db.get(AppSetting, name)
    if row is None:
        row = AppSetting(key=name, value=validated.model_dump(), updated_by=user_id)
        db.add(row)
    else:
        row.value = validated.model_dump()
        row.updated_by = user_id
    changed = {k: v for k, v in validated.model_dump().items() if current.get(k) != v}
    audit(db, "settings.update", user_id=user_id, target_type="settings", target_id=name, details=changed, ip=ip)
    db.flush()
    return validated


#: The longest Short the platforms take as one (YouTube Shorts: up to 3 minutes; Instagram Reels: 90 s).
SHORTS_LIMIT_S = {"youtube": 179.0, "instagram": 90.0, "facebook": 90.0, "tiktok": 179.0, "bluesky": 175.0}


def caption_request(clips: ClipSettings) -> dict:
    """0.8.0: the caption style a new project asks for: only one the owner chose. (The default was
    written into every project before, so the editing style's own captions were never used.)"""
    clips = in_force(clips)
    default = ClipSettings.model_fields["caption_style"].default
    chosen = clips.caption_style != default and clips.caption_animation == "style" and not clips.template
    return {"caption_style": clips.caption_style} if chosen else {}


def length_request(clips: ClipSettings, platforms: list[str] | None = None, *, min_s: float | None = None,
                   max_s: float | None = None) -> dict:
    """0.7.40: the clip-length part of a project's request. Asked lengths (from the chat) win."""
    if min_s or max_s:
        return {"min_seconds": min_s or clips.min_seconds, "max_seconds": max_s or clips.max_seconds, "length_mode": "custom"}
    mode = in_force(clips).length_mode
    if mode == "auto":
        limit = min((SHORTS_LIMIT_S.get(p, 179.0) for p in (platforms or ["youtube"])), default=179.0)
        return {"min_seconds": 20.0, "max_seconds": limit, "length_mode": "auto"}
    if mode == "custom":
        return {"min_seconds": clips.min_seconds, "max_seconds": clips.max_seconds, "length_mode": "custom"}
    n = float(mode)
    return {"min_seconds": max(10.0, n - 8), "max_seconds": n + 6, "target_seconds": n, "length_mode": mode}
