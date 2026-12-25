"""Auto's director (0.8.5): what a clip is, which looks suit it, and which of them it gets.

Until 0.8.4 Auto knew one style for each kind of clip, so ten talks in a row looked the same. Now:

1. **what it is** (``styles.kind_of``): from the words, the speed and energy of the speech, the number of speakers, the
   picture (media/picture.py) and, with a connected model that can see, its mood (visual/watch.py);
2. **which looks suit that kind**: four to seven, best first (``FAMILIES``): editing styles and the caption looks of the
   ready-made templates;
3. **which one here**: light letters on a dark picture and boxed ones on a bright picture, big single words only for fast
   speech, words behind the speaker only when there is one, and not the look the last clips already had.

The choice is kept on the clip, so making the clip again (a new cut, a corrected word) never changes its look by itself.
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: For each kind, the looks that suit it, best first. ``t:`` = the caption look of a ready-made template.
FAMILIES: dict[str, tuple[str, ...]] = {
    "funny": ("high_energy", "comic_pop", "t:paper_sticker", "hollow_pop", "punch_word", "t:wave_fun"),
    "lively": ("high_energy", "punch_word", "hollow_pop", "bold_creator", "t:stacked_punch", "comic_pop"),
    "serious": ("documentary", "typewriter_story", "t:soft_focus", "clean_podcast"),
    "action": ("high_energy", "t:ice_cold", "lightning_neon", "t:chrome_drive", "punch_word"),
    "knowledge": ("documentary", "dynamic_minimal", "typewriter_story", "apple_motion", "t:glass_talk"),
    "money": ("bold_creator", "dynamic_minimal", "t:stacked_punch", "rise_up", "t:yellow_classic", "t:gold_letters"),
    "conversation": ("podcast_cinema", "clean_podcast", "t:chat_bubble", "behind_speaker", "t:glass_talk", "dynamic_minimal"),
    "scenery": ("documentary", "apple_motion", "t:sunset_vibe", "apple_glass", "typewriter_story"),
    "calm": ("clean_podcast", "podcast_cinema", "t:soft_focus", "apple_glow", "typewriter_story", "t:glass_talk"),
    "tech": ("apple_motion", "t:code_breaker", "apple_glass", "apple_glow", "dynamic_minimal", "t:glass_talk"),
    "story": ("storytime", "typewriter_story", "t:sunset_vibe", "pill_box", "t:soft_focus", "podcast_cinema"),
    "motivation": ("rise_up", "t:gold_letters", "karaoke_sweep", "punch_word", "t:chrome_drive", "behind_speaker"),
    "lifestyle": ("pill_box", "t:paper_sticker", "hollow_pop", "dynamic_minimal", "storytime", "t:sunset_vibe"),
    "screen": ("dynamic_minimal", "apple_motion", "t:glass_talk", "apple_glass", "t:code_breaker", "signature"),
    "talk": ("signature", "dynamic_minimal", "pill_box", "behind_speaker", "apple_glow", "hollow_pop", "t:glass_talk", "karaoke_sweep"),
    "silent": ("signature", "apple_motion", "t:sunset_vibe", "documentary"),
}
#: The same for templates ("Auto" on the Templates page): these also set the layout, headline and length.
TEMPLATES: dict[str, tuple[str, ...]] = {
    "conversation": ("podcast_split", "podcast_headline", "podcast_cinema", "chat_bubble", "colour_card"),
    "list": ("list_countdown", "top_ranking", "hook_teach", "green_explainer", "stacked_punch"),
    "money": ("bold_money", "green_explainer", "stacked_punch", "fast_cuts", "yellow_classic"),
    "story": ("storytime", "wait_for_it", "soft_focus", "cozy_diary", "sunset_vibe", "phone_cinema"),
    "motivation": ("motivation_dark", "phone_cinema", "gold_letters", "video_essay", "chrome_drive"),
    "talk": ("hook_teach", "question_card", "glass_talk", "green_explainer", "native_clean", "colour_card", "hot_take", "stacked_punch", "one_take"),
}
#: Letters with their own light, for dark pictures; words on a box or a pane, readable on a bright or restless one.
LIT = {"apple_glow", "lightning_neon", "t:gold_letters", "t:ice_cold", "t:chrome_drive", "gold_letters", "chrome_drive"}
BOXED = {"pill_box", "apple_glass", "t:glass_talk", "t:chat_bubble", "t:paper_sticker", "glass_talk", "chat_bubble"}
#: One or two words at a time: slow speech leaves them standing alone on the screen.
FAST = {"punch_word", "t:ice_cold", "t:chrome_drive", "dynamic_minimal"}
#: Letters that move one by one: Devanagari and Arabic letters belong together.
LETTERWISE = {"t:code_breaker", "t:wave_fun", "typewriter_story"}
STEP, AGAIN, FADE, MEMORY = 0.05, 0.34, 0.9, 24
DARK, BRIGHT, RESTLESS = 65.0, 150.0, 9.0


@dataclass
class Scene:
    """What the director looks at."""

    kind: str
    why: str
    rate: float = 2.5                 # words per second
    brightness: float = 0.0           # 0-255; 0 = not measured
    motion: float = 0.0
    face_share: float | None = None   # None = not measured
    latin: bool = True                # the captions' letters
    pair: bool = False                # two people in the picture: one above the other in 9:16


@dataclass
class Pick:
    key: str
    kind: str
    why: str
    because: list[str] = field(default_factory=list)      # what in this clip decided
    considered: list[tuple[str, float]] = field(default_factory=list)


def _fit(key: str, place: int, scene: Scene) -> tuple[float, str]:
    """How well a look suits this clip, and the strongest reason for it."""
    score, reason = 1.0 - place * STEP, ""
    if scene.brightness:
        if scene.brightness < DARK and key in LIT:
            score, reason = score + 0.16, "a dark picture lets lit letters shine"
        elif scene.brightness < DARK and key in BOXED:
            score -= 0.06
        elif scene.brightness > BRIGHT and key in BOXED:
            score, reason = score + 0.16, "words on a pane stay readable on a bright picture"
        elif scene.brightness > BRIGHT and key in LIT:
            score -= 0.2
    if scene.motion > RESTLESS and key in BOXED and not reason:
        score, reason = score + 0.08, "words on a pane stay readable while the picture moves"
    if key in FAST:
        if scene.rate >= 3.0:
            score, reason = score + 0.1, reason or "quick speech carries single words"
        elif scene.rate < 1.9:
            score -= 0.3
    if key == "behind_speaker" and scene.face_share is not None:
        if scene.face_share < 0.6 or scene.pair:
            score -= 1.0                                   # nobody, or no room, to stand behind
        elif scene.motion < 4:
            score, reason = score + 0.05, reason or "one calm speaker to put the words behind"
    if key in LETTERWISE and not scene.latin:
        score -= 1.0
    return score, reason


def choose(scene: Scene, *, recent: list[str] | None = None, avoid: str | None = None, only: set[str] | None = None,
           table: dict[str, tuple[str, ...]] | None = None) -> Pick:
    """The look for this clip. ``recent``: the looks of the latest clips, newest first; ``avoid``: the one the owner just
    sent back ("another style"); ``only``: the looks that exist."""
    table = table or FAMILIES
    family = [k for k in table.get(scene.kind) or table["talk"] if only is None or k in only]
    ranked = []
    for place, key in enumerate(family):
        score, reason = _fit(key, place, scene)
        worn = sum(AGAIN * FADE ** n for n, k in enumerate((recent or [])[:MEMORY]) if k == key)
        ranked.append((score - worn - (2.0 if key == avoid else 0.0), score, key, reason))
    first = max(ranked, key=lambda r: r[1])
    best = max(ranked, key=lambda r: r[0])
    because = [best[3]] if best[3] else []
    if best[2] != first[2]:
        because.append("so the last clips' look is not repeated" if first[2] != avoid else "you asked for another one")
    return Pick(best[2], scene.kind, scene.why, because,
                [(k, round(s, 2)) for s, _raw, k, _why in sorted(ranked, key=lambda r: -r[0])])
