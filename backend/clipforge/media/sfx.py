"""Sound effects (0.7.20): a whoosh on a transition, a pop when the text hook lands, a ding on the
re-hook line, a soft impact on the payoff punch-in.

The whoosh, impact and riser are synthesized by FFmpeg (filtered noise and tones); the pop, ding,
click, swish, glitch and question sounds come from Kenney's "Interface Sounds" pack (CC0, bundled in
assets/sfx). The owner can also add their own effects to the media library (kind "sfx", rights confirmed): an item
whose title or tags name an effect ("whoosh", "pop", "ding", "impact", "riser", "click") is used
instead of the synthesized one.

Which effects a Short gets follows the video: they are tied to what happens in the edit
(transitions, the hook text, the re-hook, emphasis zooms), at most one every 2.5 s and six per clip,
never on top of each other, and always well under the voice. They also follow what is said: a pop on
a number or a strong word, a rising tone just before the answer to a question.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

#: Bundled sound files (Kenney Interface Sounds, CC0), used instead of a synthesized recipe.
SFX_DIR = Path(__file__).resolve().parents[1] / "assets" / "sfx"
BUNDLED = {"pop": "pop.wav", "ding": "ding.wav", "click": "click.wav", "swish": "swish.wav", "glitch": "glitch.wav",
           "question": "question.wav", "drop": "drop.wav"}
#: 0.8.2: the sounds of reactions and memes, made for CLIPFORGE (scripts/make_assets_082.py). Only the
#: ones a clip uses are opened.
MEME_SOUNDS = ("boom", "scratch", "fail", "rimshot", "horn", "boing", "alert", "error", "win", "suspense", "crickets", "heartbeat", "snap")
BUNDLED |= {name: f"{name}.wav" for name in MEME_SOUNDS}
#: Level offsets (dB) of the bundled sounds, and where their peak is (seconds).
BUNDLED_LEVEL = {"pop": (-4.0, 0.0), "ding": (-8.0, 0.0), "click": (-8.0, 0.0), "swish": (-4.0, 0.12),
                 "glitch": (-6.0, 0.0), "question": (-9.0, 0.0), "drop": (-5.0, 0.0)}
BUNDLED_LEVEL |= {name: (-3.0, 0.0) for name in MEME_SOUNDS} | {"boom": (0.0, 0.0), "suspense": (-5.0, 0.0), "crickets": (-7.0, 0.0)}
#: 0.8.7: the sound of the thing that is said, for clips with full sound effects. From the Free SFX Library (CC0 and public
#: domain; THIRD_PARTY_NOTICES.md), cut and levelled. Name -> the words, found in every spelling (memes.tag_spots).
TOPIC_SOUNDS: dict[str, tuple[str, ...]] = {
    "cash": ("money", "dollars", "dollar", "rupees", "sales", "profit", "revenue", "paisa", "paise", "rupaye", "kamai"),
    "camera": ("photo", "photos", "picture", "pictures", "camera", "selfie", "tasveer"),
    "typing": ("typing", "typed", "email", "keyboard", "password", "website"),
    "applause": ("applause", "congratulations", "well done", "standing ovation", "mubarak", "taliyan"),
    "phone": ("phone rang", "phone call", "called me", "calling", "phone"),
    "page": ("book", "books", "chapter", "kitab", "kitaab"),
    "rewind": ("go back", "years ago", "back then", "rewind", "saal pehle"),
    "sparkle": ("magic", "beautiful", "perfect", "jadu", "khoobsurat"),
    "glass": ("broke", "broken", "shattered", "smashed", "toot gaya"),
    "thunder": ("storm", "thunder", "lightning", "toofan"),
    "siren": ("police", "emergency", "ambulance", "danger", "khatra"),
    "braam": ("the end", "never again", "everything changed", "sab badal gaya"),
}
BUNDLED |= {name: f"{name}.wav" for name in TOPIC_SOUNDS}
BUNDLED_LEVEL |= {name: (-6.0, 0.0) for name in TOPIC_SOUNDS} | {"braam": (-8.0, 0.0), "applause": (-9.0, 0.0), "thunder": (-8.0, 0.0), "siren": (-10.0, 0.0)}
#: How many of them a clip gets, each at most once, this far apart.
TOPIC_MAX, TOPIC_SPACING_S = 3, 4.0
#: At least this long between two of them.
MEME_SPACING_S = 1.2

#: name -> (FFmpeg lavfi source producing mono 48 kHz, its length in seconds, where its peak is,
#: a level offset in dB). The peak is placed on the moment the effect belongs to.
RECIPES: dict[str, tuple[str, float, float, float]] = {
    # filtered pink noise that swells and fades: the classic transition whoosh
    "whoosh": (("anoisesrc=c=pink:r=48000:a=0.35:d=0.45,highpass=f=350,lowpass=f=5200,"
                "afade=t=in:d=0.2:curve=exp,afade=t=out:st=0.2:d=0.25"), 0.45, 0.22, 0.0),
    # a short rounded blip: text popping in
    "pop": ("aevalsrc='0.9*sin(2*PI*(520+900*exp(-30*t))*t)*exp(-26*t)':s=48000:d=0.16", 0.16, 0.01, -3.0),
    # a soft bell (two partials): a new idea / the re-hook line
    "ding": ("aevalsrc='0.5*sin(2*PI*1320*t)*exp(-5*t)+0.25*sin(2*PI*2640*t)*exp(-7*t)':s=48000:d=0.9",
             0.9, 0.01, -6.0),
    # a low thump with a little air: emphasis
    "impact": ("aevalsrc='0.9*sin(2*PI*(48+60*exp(-18*t))*t)*exp(-7*t)':s=48000:d=0.6", 0.6, 0.01, -1.0),
    # a rising tone: the build-up before a payoff
    "riser": ("aevalsrc='0.35*sin(2*PI*(220+700*t*t)*t)*min(1,t*2)':s=48000:d=0.8,afade=t=out:st=0.7:d=0.1",
              0.8, 0.78, -6.0),
    # a dry tick: a cut or a number
    "click": ("anoisesrc=c=white:r=48000:a=0.6:d=0.04,highpass=f=2000,afade=t=out:d=0.04", 0.04, 0.0, -8.0),
}
NAMES = tuple(RECIPES) + tuple(k for k in BUNDLED if k not in RECIPES)
#: The names that mark an own sound as a replacement; an own sound called "Phone" keeps playing when its words are said.
_REPLACED = tuple(n for n in NAMES if n not in TOPIC_SOUNDS)
#: At most one effect every this many seconds, and this many per clip.
SPACING_S = 2.5
MAX_PER_CLIP = 6
#: At most this many of one kind of moment per clip (a sound that keeps repeating gets annoying).
MAX_PER_MOMENT = {"number": 2, "emphasis": 2, "question": 2, "rehook": 1, "hook": 1}
#: Which moments get an effect, per intensity ("soft": only transitions and the hook text).
LEVELS = {"none": set(), "transitions": {"transition"}, "soft": {"transition", "hook", "number"},
          "full": {"transition", "hook", "rehook", "emphasis", "number", "question"}}
KIND_FOR = {"transition": "whoosh", "hook": "pop", "rehook": "ding", "emphasis": "impact", "number": "drop",
            "question": "riser"}
#: The transition sound per transition kind (a white flash gets a brighter swish).
TRANSITION_SOUND = {"flash": "swish", "dip": "whoosh", "blur": "whoosh", "paparazzi": "camera"}


@dataclass
class Effect:
    at: float          # the moment it belongs to (output seconds)
    name: str          # a RECIPES key
    path: str | None   # the owner's own sound, when one fits


#: a tag: this sound belongs to its words only, also when its name is an effect's ("Paisa ding")
WHEN_SAID = "when said"


def said_sounds(items: list[tuple[str, str, list[str]]], words: list) -> list[tuple[float, str]]:
    """0.8.5: the owner's sounds that play when one of their tags is said ("paisa", "no way"): (when, "own:<path>").
    A sound named after an effect replaces that effect instead (:func:`library_sounds`). Each at most twice a clip."""
    from .memes import tag_spots

    found: list[tuple[float, str]] = []
    for path, title, tags in items:
        tags = list(tags or [])
        if WHEN_SAID not in tags and any(n in f"{title} {' '.join(tags)}".lower() for n in _REPLACED):
            continue
        spots = sorted({at for tag in tags if tag != WHEN_SAID for at in tag_spots(tag, words)})
        last, used = -99.0, 0
        for at in spots:
            if at - last >= 6.0 and used < 2:
                found.append((at, f"own:{path}"))
                last, used = at, used + 1
    return sorted(found)


def topic_sounds(words: list, taken: list[float] | None = None) -> list[tuple[float, str]]:
    """0.8.7: a cash register where money is said, a shutter where a photo is: the first time only, never near ``taken``."""
    from .memes import tag_spots

    first = sorted((spots[0], name) for name, tags in TOPIC_SOUNDS.items() if (spots := sorted({at for tag in tags for at in tag_spots(tag, words)})))
    placed: list[tuple[float, str]] = []
    for at, name in first:
        if len(placed) < TOPIC_MAX and all(abs(at - other) >= TOPIC_SPACING_S for other, _ in placed) \
                and all(abs(at - other) >= MEME_SPACING_S for other in taken or []):
            placed.append((at, name))
    return placed


def plan_effects(*, level: str, total_s: float, transitions: list[float], hook: bool,
                 rehooks: list[float], emphasis: list[float], library: dict[str, str] | None = None,
                 numbers: list[float] | None = None, answers: list[float] | None = None,
                 transition_kind: str = "dip", extra: list[tuple[float, str]] | None = None) -> list[Effect]:
    """The effects of one clip, in time order. ``library``: the owner's sounds by effect name;
    ``numbers``: when a number or a strong word is said; ``answers``: when the answer to a question
    starts (the riser ends there); ``extra``: the sounds of reactions and memes (0.8.2): they belong to
    something on the screen, so they come first and are not counted in the limits."""
    wanted = LEVELS.get(level, set())
    moments: list[tuple[float, str, int]] = []  # (time, moment, priority: lower wins a clash)
    if "hook" in wanted and hook:
        moments.append((0.05, "hook", 1))
    moments += [(t, "transition", 0) for t in transitions if "transition" in wanted]
    moments += [(t, "rehook", 2) for t in rehooks if "rehook" in wanted]
    moments += [(t, "question", 3) for t in (answers or []) if "question" in wanted]
    moments += [(t, "emphasis", 4) for t in emphasis if "emphasis" in wanted]
    moments += [(t, "number", 5) for t in (numbers or []) if "number" in wanted]
    chosen: list[Effect] = []
    counts: dict[str, int] = {}

    def file_of(name: str) -> str | None:
        own = (library or {}).get(name)
        bundled = SFX_DIR / BUNDLED[name] if name in BUNDLED and (SFX_DIR / BUNDLED[name]).exists() else None
        return own or (str(bundled) if bundled else None)

    for at, name in sorted(extra or []) if level != "none" else []:
        if name.startswith("own:") and 0 <= at < total_s - 0.3 and all(abs(at - e.at) >= MEME_SPACING_S for e in chosen):
            chosen.append(Effect(at=round(at, 3), name="own", path=name[4:]))
        elif 0 <= at < total_s - 0.3 and name in NAMES and all(abs(at - e.at) >= MEME_SPACING_S for e in chosen):
            chosen.append(Effect(at=round(at, 3), name=name, path=file_of(name)))
    placed = len(chosen)
    for at, moment, _ in sorted(moments, key=lambda m: (m[2], m[0])):
        if not 0 <= at < total_s - 0.3 or len(chosen) - placed >= MAX_PER_CLIP:
            continue
        if any(abs(at - e.at) < SPACING_S for e in chosen):
            continue
        if counts.get(moment, 0) >= MAX_PER_MOMENT.get(moment, MAX_PER_CLIP):
            continue
        counts[moment] = counts.get(moment, 0) + 1
        name = TRANSITION_SOUND.get(transition_kind, "whoosh") if moment == "transition" else KIND_FOR[moment]
        chosen.append(Effect(at=round(at, 3), name=name, path=file_of(name)))
    return sorted(chosen, key=lambda e: e.at)


def filter_parts(effects: list[Effect], volume_db: float, input_index: dict[str, int]) -> tuple[list[str], list[str]]:
    """FFmpeg filtergraph parts for the effects (one labelled stereo stream each) and their labels.
    ``input_index``: the FFmpeg input number of each owner sound file."""
    parts, labels = [], []
    for n, effect in enumerate(effects):
        if effect.path and effect.path in input_index:
            offset, peak = BUNDLED_LEVEL.get(effect.name, (-4.0, 0.0)) if Path(effect.path).parent == SFX_DIR else (0.0, 0.0)
            source = f"[{input_index[effect.path]}:a]atrim=0:3,asetpts=PTS-STARTPTS"
        elif effect.name in RECIPES:
            source, _length, peak, offset = RECIPES[effect.name]
        else:
            continue
        start_ms = round(max(0.0, effect.at - peak) * 1000)
        parts.append(f"{source},volume={volume_db + offset:.1f}dB,aformat=sample_rates=48000:channel_layouts=stereo,"
                     f"adelay={start_ms}:all=1[fx{n}]")
        labels.append(f"[fx{n}]")
    return parts, labels


def bundled_paths(extra: list[tuple[float, str]] | None = None, transition_kind: str = "") -> list[str]:
    """The bundled sound files (added as inputs when effects are on); a meme sound only when it is used."""
    used = {name for _, name in extra or []} | {TRANSITION_SOUND.get(transition_kind, "")}
    return [str(SFX_DIR / f) for name, f in BUNDLED.items() if (name not in MEME_SOUNDS and name not in TOPIC_SOUNDS or name in used) and (SFX_DIR / f).exists()]


def library_sounds(items: list[tuple[str, str, list[str]]]) -> dict[str, str]:
    """The owner's sounds by effect name, from (path, title, tags) of rights-confirmed sfx items: the
    newest item whose title or tags name an effect."""
    found: dict[str, str] = {}
    for path, title, tags in items:
        if WHEN_SAID in (tags or []):
            continue
        words = f"{title} {' '.join(tags or [])}".lower()
        for name in _REPLACED:
            if name in words and name not in found:
                found[name] = path
    return found


#: What each sound is for (Settings → Video editing → Sound, where each can be played).
USED_FOR = {"whoosh": "a jump in time (transitions)", "swish": "a white-flash transition", "pop": "text popping in",
            "ding": "a new idea, the re-hook line", "impact": "a strong word", "drop": "a number",
            "riser": "a question, before the answer", "click": "a cut", "glitch": "a glitch transition",
            "question": "a question", "boom": "a shocked moment", "scratch": "a sudden stop", "fail": "something went wrong",
            "rimshot": "a joke", "horn": "a boss moment", "boing": "a silly moment", "alert": "a phone alert on screen",
            "error": "an error box on screen", "win": "a win", "suspense": "a secret, a slow reveal", "crickets": "an awkward silence",
            "heartbeat": "a tense moment", "snap": "comic speed lines", "cash": "money is said", "camera": "a photo is said",
            "typing": "an email or a website is said", "applause": "a congratulation", "phone": "a phone call is said", "page": "a book is said",
            "rewind": "going back in time", "sparkle": "something beautiful", "glass": "something breaks", "thunder": "a storm is said",
            "siren": "danger or the police is said", "braam": "everything changes"}


def preview_file(name: str, cache_dir: Path) -> Path | None:
    """A playable file of a built-in sound: the bundled file, or the synthesized one (made once)."""
    if name in BUNDLED and (SFX_DIR / BUNDLED[name]).exists():
        return SFX_DIR / BUNDLED[name]
    if name not in RECIPES:
        return None
    cache_dir.mkdir(parents=True, exist_ok=True)
    out = cache_dir / f"{name}.wav"
    if not out.exists():
        import subprocess

        source, length, _peak, gain = RECIPES[name]
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", source, "-t", f"{length:.3f}",
                        "-af", f"volume={gain}dB", "-ac", "2", str(out)], check=True, timeout=60)
    return out
