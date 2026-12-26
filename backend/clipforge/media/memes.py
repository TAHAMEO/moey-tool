"""The meme section (0.8.2): funny things that land on what is said.

* ``sticker``  a big emoji sticker that suits the line drops, spins or shakes in beside the head;
* ``alert``    a funny alert: a phone notification, a computer error box, an achievement, breaking news;
* ``shades``   pixel sunglasses come down onto the speaker's eyes and stay on them;
* ``confused`` question marks float up around the head;
* ``confetti`` two confetti cannons on a win;
* ``own``      your own memes from the media library (kind "meme"): one whose tags are said pops in.

Everything is drawn here or comes from Noto Emoji (open licence); the jokes and the sounds were made for
CLIPFORGE. No film stills, no famous meme pictures, no ripped sounds: those belong to someone and get
Shorts muted or taken down. Add your own, with the rights confirmed, in the media library.

One meme at a time, never on the hook text, a reaction, a card or an animation, never over the face
(except the glasses), each with its own sound well under the voice.
"""

from __future__ import annotations

import hashlib
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from . import sprites
from .moments import Eyes, OutMap, _clear, _core, _line, find_eyes

log = logging.getLogger(__name__)

KINDS = ("sticker", "alert", "shades", "confused", "confetti", "own")
#: most per clip, least seconds apart
LEVELS = {"on": (3, 5.5), "more": (6, 3.4)}
SECONDS = {"sticker": 1.7, "alert": 2.4, "shades": 2.6, "confused": 1.9, "confetti": 2.4, "own": 2.0}
MEME_DIR = sprites.ASSETS / "memes"

#: what is said -> stickers (Noto Emoji), their sound, and jokes for an alert: (card, title, text) in
#: English and in Roman Urdu/Hindi.
TOPICS: dict[str, dict] = {
    "shock": {"words": r"wow|insane|crazy|unbelievable|mind ?blow\w*|shocking|no way|impossible|incredible|hairan|pagal|हैरान|पागल",
              "stickers": ("1f92f", "1f631", "1f632", "1f633"), "sound": "boing",
              "en": [("news", "Breaking news", "Local jaw hits the floor"), ("window", "Brain.exe", "Brain has stopped responding.")],
              "roman": [("news", "Breaking news", "Awaam ke hosh ud gaye"), ("window", "Dimagh.exe", "Dimagh ne kaam karna band kar diya.")]},
    "money": {"words": r"money|rich|dollars?|million(?:s|aire)?|billion(?:s|aire)?|cash|salary|expensive|profit|paisa|paise|पैसा|पैसे|پیسہ|پیسے",
              "stickers": ("1f911", "1f451"), "sound": "win",
              "en": [("phone", "Your bank", "We would like to be friends again"), ("game", "Achievement unlocked", "Rich (in theory)")],
              "roman": [("phone", "Aapka bank", "Sir, chai peenge?"), ("game", "Achievement unlocked", "Ameer (sirf sochne mein)")]},
    "broke": {"words": r"broke|poor|debt|bills?|bankrupt|lost everything|afford|kangal|gareeb|गरीब",
              "stickers": ("1f62d", "1f480", "1f979"), "sound": "fail",
              "en": [("phone", "Your bank", "Your balance made us sad too"), ("window", "Wallet", "File not found: money")],
              "roman": [("phone", "Aapka bank", "Balance dekh kar hum bhi ro diye"), ("window", "Batwa", "Paisa: file nahi mili")]},
    "win": {"words": r"won|winner|win|champion|success(?:ful)?|we did it|finally|congratulations|celebrat\w*|jeet(?:a|i|e)?|kamyab\w*|जीत|कामयाब",
            "stickers": ("1f389", "1f57a", "1f44f", "1f451"), "sound": "win",
            "en": [("game", "Achievement unlocked", "Main character energy")], "roman": [("game", "Achievement unlocked", "Hero entry")]},
    "fail": {"words": r"fail(?:ed|ure)?|mistakes?|wrong|embarrass\w*|disaster|rejected|fired|ruined|terrible|worst|ghalti|galti|गलती",
             "stickers": ("1f926", "1f480", "1f62d"), "sound": "fail",
             "en": [("window", "Error", "Plan A not found. Plan B is also missing."), ("phone", "Reality", "Hi, it's me again")],
             "roman": [("window", "Error", "Plan A nahi mila. Plan B bhi gayab hai."), ("phone", "Haqeeqat", "Salam, main phir aa gayi")]},
    "funny": {"words": r"funny|joke|jokes|laugh(?:ed|ing)?|hilarious|kidding|ridiculous|mazaq|mazak|मज़ाक|हँस\w*",
              "stickers": ("1f602", "1f480", "1f921"), "sound": "rimshot",
              "en": [("phone", "Your stomach", "Please stop, I can't laugh any more")], "roman": [("phone", "Aapka pait", "Bas karo, ab hansa nahi jata")]},
    "lie": {"words": r"lies?|lied|lying|liar|fake|scam|fraud|trust me bro|jhoot|jhooth|झूठ|جھوٹ",
            "stickers": ("1f9e2", "1f921", "1f978"), "sound": "error",
            "en": [("window", "Fact check", "This sentence could not be verified.")], "roman": [("window", "Fact check", "Is baat ki tasdeeq nahi ho saki.")]},
    "smart": {"words": r"genius|smart|brilliant|clever|big brain|figured (?:it )?out|science|study|hoshiyar|होशियार",
              "stickers": ("1f913", "1f92f"), "sound": "ding",
              "en": [("game", "Achievement unlocked", "Used brain: 1 time")], "roman": [("game", "Achievement unlocked", "Dimagh istemal kiya: 1 dafa")]},
    "danger": {"words": r"danger(?:ous)?|warning|careful|illegal|police|emergency|risky?|never do|khatra|खतरा|خطرہ",
               "stickers": ("1f6a8", "1f4a3"), "sound": "alert",
               "en": [("phone", "Your mother", "Whatever this is, no.")], "roman": [("phone", "Ammi", "Jo bhi kar rahe ho, mat karo.")]},
    "secret": {"words": r"secrets?|nobody knows|don'?t tell|between us|hidden|raaz|राज़|راز",
               "stickers": ("1f92b", "1f440"), "sound": "suspense",
               "en": [("news", "Leaked", "Secret now known by everyone")], "roman": [("news", "Leak ho gaya", "Raaz ab sab ko pata hai")]},
    "boss": {"words": r"boss|legend|too easy|easy|nailed it|like a pro|cool|respect|i quit|sher|शेर",
             "stickers": ("1f60e", "1f5ff", "1f4af"), "sound": "horn",
             "en": [("game", "Achievement unlocked", "Walked away in slow motion")], "roman": [("game", "Achievement unlocked", "Slow motion mein chal diye")]},
    "slow": {"words": r"slow(?:ly)?|waiting|waited|boring|bored|forever|sleep(?:ing|y)?|tired|lazy|hours and hours|neend|नींद",
             "stickers": ("1f40c", "1f4a4"), "sound": "crickets",
             "en": [("window", "Loading", "Please wait: 3 to 5 business days")], "roman": [("window", "Loading", "Bas 5 minute (jhoot)")]},
    "gross": {"words": r"gross|disgusting|disgusted|eww?|nasty|smell(?:ed|y|s)?|ganda|गंदा",
              "stickers": ("1f92e", "1f974"), "sound": "boing", "en": [("window", "Stomach", "Lunch wants to leave.")], "roman": [("window", "Pait", "Khana wapas ja raha hai.")]},
    "angry": {"words": r"angry|mad|furious|hate|hated|annoying|annoyed|yell(?:ed|ing)?|gussa|गुस्सा|غصہ",
              "stickers": ("1f624", "1f4a5"), "sound": "error", "en": [("phone", "Patience", "I am leaving. Do not call me.")], "roman": [("phone", "Sabr", "Main ja raha hoon, phone mat karna.")]},
    "cold": {"words": r"freezing|cold|savage|roast(?:ed)?|ice|harsh|brutal", "stickers": ("1f976",), "sound": "boom",
             "en": [("news", "Weather", "That answer was minus 40 degrees")], "roman": [("news", "Mausam", "Jawab minus 40 degree ka tha")]},
    "drama": {"words": r"drama|gossip|story time|listen to this|guess what|and then she|and then he|kahani|कहानी",
              "stickers": ("1f37f", "1f440"), "sound": "suspense", "en": [("phone", "Popcorn", "I am ready, continue")], "roman": [("phone", "Popcorn", "Main tayyar hoon, aage batao")]},
}
_TOPIC = [(k, re.compile(rf"^(?:{v['words']})\b", re.IGNORECASE)) for k, v in TOPICS.items()]
_CONFUSED = re.compile(r"^(?:confus\w*|why|weird|strange|don'?t understand|don'?t know|no idea|what do you mean|makes no sense|kyun|kyu|kaise|क्यों|कैसे|کیوں)\b", re.IGNORECASE)
_SHADES = {"boss", "smart", "money"}


@dataclass
class OwnMeme:
    """A meme from the owner's media library."""
    path: str
    title: str = ""
    tags: list[str] = field(default_factory=list)


@dataclass
class Meme:
    at: float
    kind: str
    topic: str
    word: str
    seconds: float
    picture: str = ""                                   # sticker / own
    card: tuple[str, str, str] | None = None            # alert: (card, title, text)
    move: str = "pop"
    sound: str = ""
    eyes: list[Eyes] = field(default_factory=list)
    #: a headline stays above this height (0.8.5); 0: none
    top: float = 0.0


@dataclass
class Overlay:
    """A sprite on the Short: ``x``/``y`` are FFmpeg overlay expressions."""
    path: str
    at: float
    seconds: float
    x: str
    y: str
    scale: str = ""                                      # e.g. "1080:1920" for a full-frame sprite


def _seed(*parts) -> int:
    return int(hashlib.md5("|".join(map(str, parts)).encode(), usedforsecurity=False).hexdigest()[:8], 16)


def _own_for(word: str, following: str, own: list[OwnMeme]) -> OwnMeme | None:
    for m in own:
        for tag in m.tags or [m.title]:
            tag = tag.strip().lower()
            if len(tag) >= 2 and (tag == word or (" " in tag and following.startswith(tag))):
                return m
    return None


def tag_spots(tag: str, words: list) -> list[float]:
    """0.8.5: when a word or a few words are said, in any spelling: "paisa" also where the captions have पैसा."""
    from ..brain.smalltalk import keys

    wanted = keys(tag).split()
    if not wanted or len("".join(wanted)) < 2:
        return []
    said = [keys(w.text) for w in words]
    return [round(float(words[i].start), 3) for i in range(len(words) - len(wanted) + 1) if said[i:i + len(wanted)] == wanted]


def plan(words: list, total_s: float, *, level: str = "on", kinds: list[str] | None = None, language: str = "en",
         own: list[OwnMeme] | None = None, busy: list[tuple[float, float]] | None = None, salt: str = "") -> list[Meme]:
    """Which words get a meme and which one: the clearest moments first, a new kind every time."""
    if level not in LEVELS:
        return []
    most, spacing = LEVELS[level]
    allowed = [k for k in KINDS if k in (kinds or KINDS)]
    found: list[tuple[float, float, int, str, OwnMeme | None]] = []
    for i, w in enumerate(words):
        at = round(float(w.start), 3)
        if at < 1.0:
            continue
        core = _core(w.text)
        following = " ".join(_core(x.text) for x in words[i:i + 4])
        mine = _own_for(core, following, own or []) if "own" in allowed else None
        topic = next((k for k, rx in _TOPIC if rx.match(following)), None)
        if mine is not None:
            found.append((3.0, at, i, "own", mine))
        elif topic:
            found.append((1.2 + 0.3 * w.text.strip().endswith("!"), at, i, topic, None))
        elif _CONFUSED.match(following) and "confused" in allowed:
            found.append((0.8 + 0.4 * ("?" in _line(words, i, 0, 5)), at, i, "confused", None))
    chosen: list[Meme] = []
    used_kinds: list[str] = []
    used_topics: set[str] = set()
    for score, at, i, topic, mine in sorted(found, key=lambda f: (-f[0], f[1])):
        if len(chosen) >= most:
            break
        if topic in used_topics and topic != "own":
            continue
        options = _options(topic, allowed, language)
        # a new kind each time, the order shuffled by the clip so clips differ
        options.sort(key=lambda k: (used_kinds.count(k), _seed(salt, topic, k)))
        kind = "own" if mine else next((k for k in options if at + SECONDS[k] <= total_s - 0.3), None)
        if kind is None or at + SECONDS[kind] > total_s - 0.3:
            continue
        if any(abs(at - c.at) < spacing for c in chosen) or not _clear(at, at + SECONDS[kind], busy or []):
            continue
        chosen.append(_make(at, kind, topic, words[i].text.strip(), language, mine, _seed(salt, topic, i)))
        used_kinds.append(kind)
        used_topics.add(topic)
    return sorted(chosen, key=lambda m: m.at)


def _options(topic: str, allowed: list[str], language: str) -> list[str]:
    if topic == "confused":
        return ["confused"]
    options = [k for k in ("sticker", "alert") if k in allowed]
    if topic in _SHADES and "shades" in allowed:
        options.append("shades")
    if topic == "win" and "confetti" in allowed:
        options.append("confetti")
    return options


def _make(at: float, kind: str, topic: str, word: str, language: str, mine: OwnMeme | None, seed: int) -> Meme:
    info = TOPICS.get(topic, {})
    m = Meme(at, kind, topic, word, SECONDS[kind], sound=info.get("sound", ""))
    if kind == "sticker":
        m.picture = str(MEME_DIR / f"emoji_u{info['stickers'][seed % len(info['stickers'])]}.png")
        m.move = "shake" if topic in ("danger", "angry", "cold", "shock") else sprites.STICKER_MOVES[seed % len(sprites.STICKER_MOVES)]
    elif kind == "alert":
        jokes = info["roman" if language == "roman" else "en"]
        m.card = jokes[seed % len(jokes)]
        m.picture = str(MEME_DIR / f"emoji_u{info['stickers'][0]}.png")
        m.sound = {"phone": "alert", "window": "error", "game": "win", "news": "suspense"}[m.card[0]]
    elif kind == "shades":
        m.sound = "horn"
    elif kind == "confused":
        m.sound = "boing"
    elif kind == "confetti":
        m.sound = "win"
    elif mine:
        m.picture, m.sound = mine.path, "pop"
    return m


# ------------------------------------------------------------------ drawing
def _lerp(points: list[tuple[float, float]]) -> str:
    from ..visual.motion import _along

    return _along(points, "t")


def _face(eyes: list[Eyes], faces: list[tuple[float, float, float, float]], a: float, b: float, shape: float = 9 / 16) -> tuple[float, float, float] | None:
    """(x, top, bottom) of the head around then, in shares of the frame. ``shape``: the frame's width over its height
    (0.8.7: the distance of the eyes is a share of the width; read as one of the height, the chin was far too low)."""
    if eyes:
        e = eyes[len(eyes) // 2]
        return e.x, e.y - 2.0 * e.dist * shape, e.y + 1.9 * e.dist * shape
    near = [(t, bt) for s, f, t, bt in faces if s < b and f > a]
    return (0.5, min(t for t, _ in near), max(bt for _, bt in near)) if near else None


def card_place(head: tuple[float, float, float] | None, tall: float, caption_top: float, under: float = 0.0) -> float | None:
    """0.8.7: the top of a card (``tall``: its height) that covers neither the face nor the captions, all in shares of the
    height: over the head, or between chin and captions. None: there is no room. ``under``: a headline that stays."""
    first = max(0.10, under + 0.01 if under else 0.0)
    if head is None or first + tall <= head[1] + 0.03:     # a little hair may go under it
        return first
    low, high = max(first, head[2] + 0.005), caption_top - tall - 0.01
    return low + (high - low) / 2 if high >= low else None


def _corner(head: tuple[float, float, float] | None, size_x: float, size_y: float, caption_top: float, seed: int, top: float = 0.0) -> tuple[float, float]:
    """The centre for a sticker: a corner clear of the face, above the captions, inside the safe zone."""
    lowest = max(0.2, caption_top - size_y / 2 - 0.01)
    first = max(0.13, top + 0.01) + size_y / 2  # under a headline that stays (0.8.5)
    spots = [(x, y) for y in (first, max(first, min(lowest, 0.30)), max(first, lowest) if top else lowest) for x in (0.04 + size_x / 2, 0.96 - size_x / 2)]
    if head is None:
        return spots[seed % 2]

    def gap(s):
        dx = max(0.0, abs(s[0] - head[0]) - size_x / 2 - 0.13)
        dy = max(0.0, head[1] - (s[1] + size_y / 2), (s[1] - size_y / 2) - head[2])
        return dx + dy * 1.6
    best = max(gap(s) for s in spots)
    good = [s for s in spots if gap(s) >= best * 0.85]
    return good[seed % len(good)]


def draw(memes: list[Meme], out: OutMap, video: Path, work: Path, *, fps: float, caption_top,
         faces: list[tuple[float, float, float, float]], look: bool = True) -> list[tuple[Meme, Overlay]]:
    """The sprites of the planned memes and where they go. A meme that cannot be drawn is left out.
    ``look``: find the eyes (not on a split screen, where one crop is two pictures)."""
    if not memes:
        return []
    try:
        spans = [(m.at, m.at + m.seconds) for m in memes] if look else []
        for m, eyes in zip(memes, find_eyes(video, out, spans), strict=False):
            m.eyes = eyes
    except Exception as exc:  # noqa: BLE001 - without the eyes the memes sit in a corner
        log.warning("Finding the eyes for the memes failed: %s", exc)
    for m in memes:
        if m.kind == "shades" and (not m.eyes or abs(m.eyes[0].tilt) > 25 or m.eyes[0].dist < 0.05):
            m.kind, m.seconds = "sticker", SECONDS["sticker"]  # no clear pair of eyes: a sticker says it too
            m.picture, m.move = str(MEME_DIR / "emoji_u1f60e.png"), "drop"

    def one(n: int) -> tuple[Meme, Overlay] | None:
        try:
            return memes[n], _draw_one(memes[n], out, work / f"meme{n}.mkv", fps, caption_top(memes[n]), faces)
        except Exception as exc:  # noqa: BLE001 - a joke must never stop a Short
            log.warning("The %s meme could not be drawn: %s", memes[n].kind, exc)
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        return [r for r in pool.map(one, range(len(memes))) if r]


def _draw_one(m: Meme, out: OutMap, path: Path, fps: float, caption_top: float, faces) -> Overlay:
    w, h = out.out_w, out.out_h
    seed = _seed(m.word, m.at)
    head = _face(m.eyes, faces, m.at, m.at + m.seconds, w / h)
    if m.kind == "alert":
        for size in (1.0, 0.82, 0.66):
            card = sprites.alert_card(*m.card, Path(m.picture), round(min(w * 0.84, h * 0.5) * size))
            top = card_place(head, card.height / h, caption_top, m.top)
            if top is not None:
                _p, sw, sh = sprites.alert(path, card, seconds=m.seconds, fps=fps)
                return Overlay(str(path), m.at, m.seconds, f"{(w - sw) // 2}", f"{max(0, round(top * h - (sh - card.height) / 2))}")
        m.kind, m.card, m.move = "sticker", None, "drop"  # no room for a card: its picture beside the head says it too
    if m.kind == "shades":
        e = m.eyes[0]
        width = round(e.dist * w / 0.46)
        fall = round(max(h * 0.12, e.y * h - h * 0.02))
        _p, sw, sh = sprites.shades(path, width=width, tilt=e.tilt, seconds=m.seconds, fps=fps, fall=fall)
        x = _lerp([(p.t, p.x * w) for p in m.eyes])
        y = _lerp([(p.t, p.y * h) for p in m.eyes])
        return Overlay(str(path), m.at, m.seconds, f"{x}-{sw / 2:.1f}", f"{y}-{sh - sw / 2:.1f}")
    if m.kind == "confused":
        size = round(min(w * 0.9, (m.eyes[0].dist * w * 4.4) if m.eyes else w * 0.62))
        size = max(size, round(w * 0.42))
        _p, sw, sh = sprites.confused(path, size=size, seconds=m.seconds, fps=fps)
        cx, top = (head[0], head[1]) if head else (0.5, 0.3)
        y = max(h * 0.06, top * h - sh * 0.62)
        return Overlay(str(path), m.at, m.seconds, f"{min(max(0, cx * w - sw / 2), w - sw):.0f}", f"{y:.0f}")
    if m.kind == "confetti":
        k = 720 / min(w, h)
        sprites.confetti(path, width=round(w * k / 2) * 2, height=round(h * k / 2) * 2, seconds=m.seconds, fps=fps)
        return Overlay(str(path), m.at, m.seconds, "0", "0", f"{w}:{h}")
    own = m.kind == "own"
    size = round(min(w, h) * (0.42 if own else 0.27))
    if own and Path(m.picture).suffix.lower() in (".mp4", ".mov", ".webm", ".mkv", ".gif"):
        side = _moving(m, path, size, fps)
    else:
        _p, side = sprites.sticker(path, Path(m.picture), size=size, seconds=m.seconds, fps=fps, move=m.move, frame=own and not _cut_out(m.picture))
    cx, cy = _corner(head, size / w, size / h, caption_top, seed, m.top)
    return Overlay(str(path), m.at, m.seconds, f"{cx * w - side / 2:.0f}", f"{cy * h - side / 2:.0f}")


def _cut_out(picture: str) -> bool:
    """A picture with a transparent background needs no photo border."""
    from PIL import Image

    im = Image.open(picture).convert("RGBA")
    return im.getextrema()[3][0] < 16


def _moving(m: Meme, path: Path, size: int, fps: float) -> int:
    """The owner's meme video or GIF, playing inside a white photo border as it pops in."""
    import subprocess

    import cv2
    import numpy as np

    raw = subprocess.run(["ffmpeg", "-v", "error", "-t", f"{m.seconds:.2f}", "-i", m.picture, "-an", "-vf",
                          f"fps={fps:g},scale={size}:{size}:force_original_aspect_ratio=decrease:force_divisible_by=2,format=rgb24",
                          "-f", "rawvideo", "-"], capture_output=True, check=True, timeout=60)
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                            m.picture], capture_output=True, text=True, check=True, timeout=30).stdout.strip().split("\n")[0].split(",")
    sw, sh = int(probe[0]), int(probe[1])
    # the size FFmpeg gave: found from the bytes, so rounding can never shear the picture
    k = size / max(sw, sh)
    w, h = next((a, b) for a in _near(sw * k) for b in _near(sh * k) if a * b and len(raw.stdout) % (a * b * 3) == 0)
    frames = np.frombuffer(raw.stdout, np.uint8).reshape(-1, h, w, 3)
    if not len(frames):
        raise ValueError("the meme has no picture")
    side, b = round(size * 1.5 / 2) * 2, max(4, size // 28)

    def paint(c, t):
        f = frames[min(len(frames) - 1, int(t * fps))]
        card = np.full((h + 2 * b, w + 2 * b, 4), 255, np.float32)
        card[b:b + h, b:b + w, :3] = f
        card = cv2.copyMakeBorder(card, 2, 2, 2, 2, cv2.BORDER_CONSTANT, value=(0, 0, 0, 0))
        gone = 1 - sprites.in_cubic(t - (m.seconds - 0.2), 0.2)
        sprites.place(c, card, side / 2, side / 2, sprites.spring(t, 0.42), 3 * np.sin(2 * t), gone)

    sprites.clip(path, side, side, m.seconds, fps, paint)
    return side


def _near(v: float) -> list[int]:
    base = round(v / 2) * 2
    return [base, base - 2, base + 2]
