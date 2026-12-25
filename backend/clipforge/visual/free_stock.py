"""Free pictures for B-roll without any account or key (0.8.3).

Until now B-roll needed the owner's own clips or a Pexels key; without them a Short had none. This looks up
the *things* a clip names (coffee, a bridge, Lahore, Mars) in open collections and films the photo: a slow
move over it, drawn here.

* **Wikimedia Commons** (everything), **NASA** (space, earth, rockets) and **Openverse** (when the others have
  nothing; it allows 10 searches a day without an account).
* Only pictures free for any use without conditions: public domain or CC0 (NASA's own pictures are public
  domain). Where each one came from is kept beside it and listed on the clip.
* Strict about what fits: only words for things that can be photographed (``THINGS``, places), the thing must
  be in the picture's own title, large enough for a Short, and never pictures of people, logos, maps, scans or
  diagrams: a wrong picture is worse than none.

Only the searched word leaves this computer. Found pictures are kept in a cache, so a word is looked up once.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..media import textutils as tu
from .broll import LibraryClip

log = logging.getLogger(__name__)
COMMONS, NASA, OPENVERSE = "https://commons.wikimedia.org/w/api.php", "https://images-api.nasa.gov/search", "https://api.openverse.org/v1/images/"
AGENT = "video-editor/1.0 (desktop application; free picture search)"
HOSTS = {"upload.wikimedia.org", "images-assets.nasa.gov", "live.staticflickr.com"}
SHOW_S = 6.0             # how long each photo's film is (a placement uses 1.5-3.5 s of it)
MIN_SIDE = 900           # pixels on the short side
CACHE_DAYS, MISS_DAYS = 90, 3

#: things a camera can show: said word (or its plural) -> what to search
THINGS = {w: w for w in ["coffee", "tea", "bread", "rice", "pizza", "burger", "cake", "chocolate", "fruit", "apple", "banana", "mango", "lemon", "tomato", "potato", "onion", "vegetable", "honey", "milk", "cheese", "fish", "meat", "chicken", "egg", "soup", "salad", "spice", "kitchen", "restaurant", "bakery", "market", "farm", "garden", "flower", "rose", "tree", "forest", "jungle", "leaf", "grass", "mountain", "hill", "valley", "desert", "beach", "ocean", "sea", "river", "lake", "waterfall", "island", "sunset", "sunrise", "rain", "snow", "storm", "lightning", "cloud", "rainbow", "volcano", "glacier", "cave", "bridge", "road", "highway", "street", "city", "village", "town", "skyline", "skyscraper", "tower", "castle", "palace", "temple", "mosque", "church", "cathedral", "museum", "library", "school", "university", "classroom", "hospital", "office", "factory", "warehouse", "airport", "station", "harbour", "harbor", "port", "stadium", "gym", "prison", "courthouse", "house", "apartment", "roof", "window", "door", "stairs", "car", "truck", "bus", "taxi", "motorcycle", "bicycle", "train", "subway", "tram", "ship", "boat", "ferry", "submarine", "airplane", "plane", "helicopter", "drone", "rocket", "satellite", "astronaut", "telescope", "moon", "mars", "jupiter", "saturn", "neptune", "venus", "mercury", "earth", "sun", "galaxy", "planet", "star", "comet", "computer", "laptop", "keyboard", "smartphone", "phone", "telephone", "camera", "television", "radio", "microphone", "headphones", "guitar", "piano", "violin", "drum", "robot", "server", "battery", "engine", "clock", "watch", "calendar", "book", "newspaper", "letter", "pen", "pencil", "typewriter", "map", "globe", "compass", "lamp", "candle", "lightbulb", "mirror", "umbrella", "money", "coin", "banknote", "gold", "silver", "diamond", "bank", "wallet", "safe", "horse", "cow", "goat", "sheep", "dog", "cat", "bird", "eagle", "owl", "parrot", "lion", "tiger", "elephant", "bear", "wolf", "fox", "deer", "rabbit", "monkey", "snake", "turtle", "whale", "dolphin", "shark", "bee", "butterfly", "spider", "brain", "heart", "skeleton", "microscope", "laboratory", "medicine", "pill", "syringe", "football", "basketball", "cricket", "tennis", "chess", "trophy", "medal", "swimming", "skateboard", "fire", "campfire", "firework", "smoke", "ice", "wood", "steel", "concrete", "brick", "cotton", "leather", "paint", "palette", "brush", "sculpture", "statue", "tractor", "wheat", "corn", "windmill", "dam", "pipeline", "solar", "mine", "coal", "oil", "refugee-camp", "parliament", "courtroom", "ballot", "flag", "tent", "suitcase", "passport", "backpack", "hammer", "saw", "drill", "wrench"]}
THINGS |= {"subway": "subway train", "mercury": "planet mercury", "mars": "planet mars", "server": "server room", "drill": "power drill",
           "mine": "coal mine", "solar": "solar panels", "watch": "", "port": "container port", "safe": "", "star": "", "saw": "", "letter": "",
           "station": "", "bear": "bear animal", "earth": "earth from space", "sun": "sun solar corona", "phone": "smartphone", "plane": "airplane"}
THINGS = {k.replace("-", " "): v.replace("-", " ") for k, v in THINGS.items() if v}
#: the same things in Hindi, Urdu and Roman Urdu
SOUTH_ASIA = {"chai": "tea", "चाय": "tea", "چائے": "tea", "कॉफी": "coffee", "roti": "bread", "रोटी": "bread", "चावल": "rice", "chawal": "rice",
              "पहाड़": "mountain", "pahar": "mountain", "नदी": "river", "darya": "river", "समुद्र": "ocean", "samandar": "ocean",
              "शहर": "city", "shehar": "city", "गाँव": "village", "gaon": "village", "गांव": "village", "घर": "house", "ghar": "house", "गाड़ी": "car",
              "gaari": "car", "gaadi": "car", "ट्रेन": "train", "हवाई": "airplane", "jahaz": "airplane", "किताब": "book", "kitab": "book", "کتاب": "book",
              "पैसा": "money", "पैसे": "money", "paisa": "money", "paise": "money", "پیسہ": "money", "स्कूल": "school", "अस्पताल": "hospital",
              "चाँद": "moon", "चांद": "moon", "chaand": "moon", "सूरज": "sun", "suraj": "sun", "बारिश": "rain", "barish": "rain", "घोड़ा": "horse",
              "शेर": "lion", "हाथी": "elephant", "फोन": "phone", "मंदिर": "temple", "मस्जिद": "mosque", "masjid": "mosque", "किसान": "farm", "खेत": "farm"}
SPACE = {"rocket", "satellite", "astronaut", "telescope", "moon", "mars", "jupiter", "saturn", "neptune", "venus", "mercury", "earth", "sun",
         "galaxy", "planet", "comet", "glacier", "volcano"}
_NOT = re.compile(r"\b(logo|icon|map|diagram|chart|graph|drawing|sketch|painting|engraving|illustration|stamp|coat of arms|flag of|seal of|"
                  r"poster|advert\w*|book cover|page|scan|text|document|screenshot|plaque|sign|sculpture|statue|portrait|man|men|woman|women|"
                  r"girl|boy|child|children|baby|people|person|family|president|minister|soldier|crew|staff|employee|team|naked|nude|dead|"
                  r"corpse|wound|surgery|weapon|gun|artist.?s? (concept|impression)|artwork|operations|concept|simulation|rendering|animation|sem|micrograph|18\d\d|19[0-6]\d)s?\b", re.IGNORECASE)
_FREE = re.compile(r"^(cc0|cc-zero|public domain|pd\b|pdm|no restrictions)", re.IGNORECASE)


@dataclass
class Photo:
    word: str
    title: str
    url: str
    page: str
    licence: str
    author: str
    width: int
    height: int
    source: str


def things_in(words: list[dict], *, most: int = 4) -> list[tuple[str, str]]:
    """(word as said, search) for the things a clip names, the ones said most first."""
    from ..media.scenes import _PLACES

    found: dict[str, list] = {}
    for w in words:
        said = str(w["text"]).strip().strip(".,!?;:\"'()।؟۔").removesuffix("'s").removesuffix("’s")
        low = said.lower()
        stem = next((x for x in (low, low.removesuffix("s"), low.removesuffix("es"), low.removesuffix("ies") + "y") if x in THINGS), None)
        if stem is None and low in SOUTH_ASIA:
            stem = SOUTH_ASIA[low]
        if stem is not None:
            found.setdefault(stem, [0, said, THINGS.get(stem, stem)])[0] += 1
        elif said.isascii() and said[:1].isupper() and _PLACES.match(said):
            found.setdefault(low, [0, said, f"{low} landscape" if len(low) > 3 else low])[0] += 1
    ranked = sorted(found.values(), key=lambda x: -x[0])
    return [(said, query) for _n, said, query in ranked[:most]]


def _fits(photo: Photo, query: str) -> bool:
    title = photo.title.lower()
    key = next((k for k in query.split() if k not in ("planet", "container", "power", "landscape")), query)
    short = min(photo.width, photo.height)
    return (re.search(rf"\b{re.escape(key.removesuffix('s'))}", title) is not None and not _NOT.search(title)
            and (short >= MIN_SIDE or not photo.width) and max(photo.width, photo.height) < 4 * max(1, short) and bool(_FREE.match(photo.licence)))


def _extra(title: str, query: str) -> int:
    """How many words a title has beside the thing itself."""
    known = {*query.split(), "nasa", "the", "from", "over"}
    return len([w for w in re.findall(r"[^\W\d_]+", title.lower()) if len(w) > 2 and w not in known])


class FreePictures:
    """Looks a word up in the collections, one after the other, and films the best picture."""

    def __init__(self, cache: Path, *, client: httpx.Client | None = None, download=None, clock=time.time):
        self.cache, self.clock, self._download = cache, clock, download
        self.client = client or httpx.Client(timeout=12.0, trust_env=True, headers={"User-Agent": AGENT}, follow_redirects=False)
        self.off: set[str] = set()  # a collection that said "too many requests" is left alone for this clip

    def _get(self, name: str, url: str, params: dict) -> dict:
        if name in self.off:
            return {}
        try:
            r = self.client.get(url, params=params)
            if r.status_code == 429 or r.status_code >= 500:
                self.off.add(name)
                return {}
            r.raise_for_status()
            return r.json()
        except Exception as exc:  # noqa: BLE001 - no picture is not a failed render
            self.off.add(name)
            log.info("%s could not be searched: %s", name, exc)
            return {}

    def commons(self, query: str) -> list[Photo]:
        data = self._get("Wikimedia Commons", COMMONS, {
            "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrlimit": 20,
            "gsrsearch": f"{query} filetype:bitmap haslicense:unrestricted", "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
            "iiurlwidth": 1920, "iiextmetadatafilter": "LicenseShortName|Artist|Restrictions"})
        if "error" in data:
            self.off.add("Wikimedia Commons")
            return []
        pages = sorted(((data.get("query") or {}).get("pages") or {}).values(), key=lambda p: p.get("index", 99))
        out = []
        for p in pages:
            info = (p.get("imageinfo") or [{}])[0]
            meta = {k: str((v or {}).get("value") or "") for k, v in (info.get("extmetadata") or {}).items()}
            if info.get("mime") not in ("image/jpeg", "image/png") or meta.get("Restrictions"):
                continue
            title = re.sub(r"\.\w+$", "", str(p.get("title", "")).removeprefix("File:")).replace("_", " ")
            out.append(Photo(query, title, info.get("thumburl") or info.get("url") or "", info.get("descriptionurl") or "",
                             meta.get("LicenseShortName", ""), re.sub(r"<[^>]+>", "", meta.get("Artist", ""))[:80],
                             int(info.get("width") or 0), int(info.get("height") or 0), "Wikimedia Commons"))
        return out

    def nasa(self, query: str) -> list[Photo]:
        data = self._get("NASA", NASA, {"q": query, "media_type": "image", "page_size": 20})
        out = []
        for item in (data.get("collection") or {}).get("items") or []:
            d = (item.get("data") or [{}])[0]
            if str(d.get("secondary_creator") or "NASA").upper()[:4] != "NASA" or d.get("photographer"):
                continue  # only NASA's own: others may keep rights
            links = [x for x in item.get("links") or [] if x.get("render") == "image" and x.get("width")]
            big = [x for x in links if min(x["width"], x.get("height") or 0) >= MIN_SIDE] or links
            if not big:
                continue
            best = min(big, key=lambda x: abs(min(x["width"], x.get("height") or 0) - 1400))
            out.append(Photo(query, str(d.get("title") or ""), best["href"].replace("http://", "https://"),
                             f"https://images.nasa.gov/details/{d.get('nasa_id', '')}", "Public domain", "NASA", int(best["width"]),
                             int(best.get("height") or 0), "NASA"))
        return out

    def openverse(self, query: str) -> list[Photo]:
        data = self._get("Openverse", OPENVERSE, {"q": query, "license": "cc0,pdm", "category": "photograph", "page_size": 20, "size": "large"})
        return [Photo(query, str(r.get("title") or ""), str(r.get("url") or ""), str(r.get("foreign_landing_url") or ""),
                      {"cc0": "CC0", "pdm": "Public domain"}.get(str(r.get("license")), ""), str(r.get("creator") or "")[:80],
                      int(r.get("width") or 0), int(r.get("height") or 0), "Openverse") for r in data.get("results") or []]

    def find(self, query: str) -> list[Photo]:
        """The pictures that fit, best first: the ones whose title is little more than the thing itself."""
        order = [self.nasa, self.commons, self.openverse] if set(query.split()) & SPACE else [self.commons, self.openverse]
        for source in order:
            good = [p for p in source(query) if p.url.startswith("https://") and _fits(p, query)]
            if good:
                # NASA's titles name the event or the instrument: only the plain ones show the thing itself
                good = sorted((p for p in good if p.source != "NASA" or _extra(p.title, query) <= 1), key=lambda p: _extra(p.title, query))
            if good:
                return good
        return []

    def film(self, said: str, query: str, *, width: int = 1080, height: int = 1920, fps: int = 30) -> LibraryClip | None:
        """The word's picture as a short film (from the cache when it was looked up before)."""
        key = hashlib.sha256(f"{query}|{width}x{height}@{fps}".encode()).hexdigest()[:16]
        clip, note, miss = (self.cache / f"{key}{x}" for x in (".mp4", ".json", ".none"))
        now = self.clock()
        if clip.exists() and note.exists() and now - clip.stat().st_mtime < CACHE_DAYS * 86400:
            meta = json.loads(note.read_text(encoding="utf-8"))
        else:
            if miss.exists() and now - miss.stat().st_mtime < MISS_DAYS * 86400:
                return None
            self.cache.mkdir(parents=True, exist_ok=True)
            photos = self.find(query)[:4]
            if not photos:
                if not self.off:
                    miss.touch()  # nothing fits; ask again in a few days (not when a collection was busy)
                return None
            picture, photo = self.cache / f"{key}.img", None
            for one in photos:
                try:
                    self._fetch(one.url, picture)
                    move_over(picture, clip, width=width, height=height, fps=fps, turn=int(key[:2], 16) % 4)
                    photo = one
                    break
                except Exception as exc:  # noqa: BLE001
                    log.info("The picture %r for %r could not be used: %s", one.title, query, exc)
                    clip.unlink(missing_ok=True)
                finally:
                    picture.unlink(missing_ok=True)
            if photo is None:
                return None
            meta = {"source": photo.source, "page": photo.page, "author": photo.author, "licence": photo.licence, "title": photo.title}
            note.write_text(json.dumps(meta), encoding="utf-8")
        return LibraryClip(id=f"free:{key}", title=said.lower(), tags=tu.content_words(query), path=str(clip), duration=SHOW_S,
                           credit=meta, word=said)

    def _fetch(self, url: str, dest: Path) -> None:
        if self._download is not None:
            self._download(url, dest)
            return
        from ..security.ssrf import safe_download

        safe_download(url, dest, max_bytes=40 * 1024 * 1024, timeout_s=40, allowed_content_types=("image/jpeg", "image/png"),
                      allowed_redirect_hosts=HOSTS, extra_headers={"User-Agent": AGENT})


def move_over(picture: Path, dest: Path, *, width: int, height: int, fps: int, turn: int = 0) -> None:
    """A slow, smooth move over a photo (in, out, or across), like a camera on a rail. Sub-pixel, so it does not shake
    the way FFmpeg's zoompan does."""
    import cv2
    import numpy as np

    image = cv2.imdecode(np.fromfile(str(picture), np.uint8), cv2.IMREAD_COLOR)
    if image is None or min(image.shape[:2]) < 300:
        raise ValueError("not a usable picture")
    h, w = image.shape[:2]
    small = cv2.cvtColor(cv2.resize(image, (64, 64), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV).astype(np.float32)
    lit = small[..., 2] > 25
    if float(small[..., 2].std()) < 12 or lit.mean() < 0.35:
        raise ValueError("an almost empty picture")
    if float(small[..., 1][lit].mean()) < 18:
        raise ValueError("a grey picture (a scan or an instrument's image)")
    base = max(width / w, height / h)
    if base < 0.5:  # shrink once, well, so the move itself never flickers
        image = cv2.resize(image, None, fx=base * 1.3, fy=base * 1.3, interpolation=cv2.INTER_AREA)
        h, w = image.shape[:2]
        base = max(width / w, height / h)
    frames = round(SHOW_S * fps)
    slack = (w * base - width) / 2  # how far it can travel sideways without a zoom
    side = min(slack, width * 0.16) * (1 if turn % 2 else -1)
    tmp = dest.with_suffix(".part.mp4")
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}", "-r", str(fps), "-i", "-",
                             "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-threads", "2", "-pix_fmt", "yuv420p", str(tmp)],
                            stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        for k in range(frames):
            p = k / (frames - 1)
            zoom = base * (1.02 + 0.13 * (p if turn < 2 else 1 - p))
            x = w / 2 + side * (2 * p - 1) * 0.8 / zoom
            m = np.array([[zoom, 0, width / 2 - x * zoom], [0, zoom, height / 2 - h / 2 * zoom]], np.float32)
            proc.stdin.write(cv2.warpAffine(image, m, (width, height), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT).tobytes())
        proc.stdin.close()
        if proc.wait(timeout=120):
            raise RuntimeError("the picture could not be filmed")
        tmp.replace(dest)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        tmp.unlink(missing_ok=True)


def for_clip(words: list[dict], cache: Path, *, aspect: tuple[int, int], fps: float, most: int = 4,
             source: FreePictures | None = None) -> list[LibraryClip]:
    """Films for the things one clip names (none is fine)."""
    src = source or FreePictures(cache)
    out = []
    for said, query in things_in(words, most=most):
        clip = src.film(said, query, width=aspect[0], height=aspect[1], fps=max(24, min(60, math.ceil(fps))))
        if clip is not None:
            out.append(clip)
    return out
