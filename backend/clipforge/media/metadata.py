"""Titles, descriptions, tags, captions and hashtags per platform (Part 16).

Local generation is always available (key phrases + extractive summary).
When a model is connected and budget allows, it drafts platform-specific copy
from the clip transcript (fenced as untrusted data); the result is validated
against platform limits and falls back to the local version if invalid.
Copy must describe what the clip actually contains — no invented claims.
"""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field

from pydantic import BaseModel, Field

from ..providers.base import ChatMessage, NoProviderAvailable
from ..providers.hub import TaskSpec, hub
from ..security.untrusted import GUARD_INSTRUCTION, fence
from . import textutils as tu

log = logging.getLogger(__name__)

YT_TITLE_MAX = 100
YT_DESCRIPTION_MAX = 5000
YT_TAGS_MAX_CHARS = 450
IG_CAPTION_MAX = 2200
IG_HASHTAGS_MAX = 30
TIKTOK_CAPTION_MAX = 2200


@dataclass
class PlatformCopy:
    youtube_title: str
    youtube_description: str
    youtube_tags: list[str]
    instagram_caption: str
    instagram_hashtags: list[str]
    thumbnail_text: str
    method: str = "local_template"
    keywords: list[str] = field(default_factory=list)
    #: TikTok caption (hook line + a few hashtags).
    tiktok_caption: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def for_platform(self, platform: str) -> dict:
        """The package fields for one platform (title, description, caption, hashtags, tags)."""
        title = self.youtube_title.replace(" #shorts", "").strip()
        if platform == "youtube":
            return {"title": self.youtube_title, "description": self.youtube_description, "tags": self.youtube_tags}
        if platform == "tiktok":
            tags = self.instagram_hashtags[:4]
            caption = self.tiktok_caption or (title + "\n\n" + " ".join(tags)).strip()
            return {"title": title, "caption": caption[:TIKTOK_CAPTION_MAX], "hashtags": tags}
        if platform == "facebook":
            tags = self.instagram_hashtags[:3]
            body = self.instagram_caption.split("\n\n#")[0].strip()
            return {"title": title, "caption": (body + ("\n\n" + " ".join(tags) if tags else ""))[:IG_CAPTION_MAX],
                    "hashtags": tags}
        if platform in ("linkedin", "threads", "bluesky"):  # 0.9.0: words first, few hashtags
            from ..platforms.names import TEXT_MAX, fit_text

            tags = self.instagram_hashtags[:{"linkedin": 3, "threads": 1, "bluesky": 2}[platform]]
            body = self.instagram_caption.split("\n\n#")[0].strip() if platform != "bluesky" else title
            return {"title": title, "caption": fit_text(body + ("\n\n" + " ".join(tags) if tags else ""), TEXT_MAX[platform]), "hashtags": tags}
        return {"caption": self.instagram_caption, "hashtags": self.instagram_hashtags}


def _hashtag(phrase: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", phrase)
    return "#" + "".join(w[:1].upper() + w[1:] for w in words)[:40] if words else ""


def one_line(text: str) -> str:
    """First meaningful line of model output, without markdown, labels or wrapping quotes."""
    for line in (text or "").splitlines():
        line = re.sub(r"^\s*(#+\s*|[-*]\s+|\*\*)?(youtube\s+)?(title|caption)\s*:\s*", "", line, flags=re.IGNORECASE)
        line = re.sub(r"\s+", " ", line.replace("**", "")).strip().strip('"“”\'').strip()
        if line:
            return line
    return ""


def youtube_safe(text: str) -> str:
    """The YouTube API rejects titles and descriptions containing < or >."""
    return (text or "").replace("<", "‹").replace(">", "›")


def _clean_sentence(text: str) -> str:
    text = tu.strip_discourse(text).strip()
    text = re.sub(r"\s+", " ", text)
    return text[:1].upper() + text[1:] if text else text


def _full_stop(text: str) -> str:
    """The full stop of the script the text is written in."""
    return "।" if re.search(r"[\u0900-\u097F]", text) else "۔" if re.search(r"[\u0600-\u06FF]", text) else "."


#: Words a title can't end with: something has to come after them.
_HANGING_TEXT = ("a an the and or but so because that which who how what when where why if as of to in on at for with from by about into than then is are was were be been "
                 "am has have had do does did can could will would should may might must not no very really just my your his her its our their this these those i you he she it "
                 "we they i'm you're he's she's it's we're they're there's that's potentially probably most more every each some any "
                 "और या लेकिन पर कि क्योंकि तो का की के को से ने जो ये यह वो वह मैं हम तुम आप एक इस उस बिना बहुत अपना अपने अपनी हर कोई aur ya bina bahut apna har koi lekin ki ka ke ko se ne jo kyunki")
_HANGING = frozenset(_HANGING_TEXT.split())


def whole_words(text: str, most: int = 8) -> str:
    """0.9.0: the start of a long sentence that can stand alone: up to a comma if there is one, and never ending on "and" or "how"."""
    words = text.split()
    if len(words) <= most:
        return text.strip()
    cut = words[:most]
    stop = max((i for i, w in enumerate(cut) if i >= 3 and w.endswith((",", ";", ":", "،"))), default=None)
    if stop is not None:
        cut = cut[:stop + 1]
    while len(cut) > 2 and cut[-1].strip(".,;:!?،।…\"“”()- ").lower().replace("’", "'") in _HANGING:
        cut.pop()
    return " ".join(cut).rstrip(",;:،- ")


def _name_of(source_title: str | None) -> str:
    """0.9.0: a clip in which nobody speaks is called like its video, when that has a real name (not "VID_20260114")."""
    name = re.sub(r"\.(mp4|mov|mkv|webm|avi|m4v)$", "", (source_title or "").strip(), flags=re.IGNORECASE)
    name = " ".join(re.sub(r"[_\-]+", " ", name).split())
    camera = re.match(r"^(vid|img|dsc|mvi|gopro|gh\d|gx\d|pxl|screen ?record\w*|video|clip|untitled|whatsapp|snapchat|final|new|download\w*|upload\w*)\b", name, re.IGNORECASE)
    letters = sum(c.isalpha() for c in name)
    return "" if camera or letters < 4 or letters < 0.6 * len(name.replace(" ", "")) else (name[:1].upper() + name[1:])[:70].strip()


def title_line(clip_text: str, hook: str, keywords: list[str]) -> str:
    """0.9.0: the line of the clip that says best what it is about, as it was said. The first sentence was always taken, so titles
    read "Quest?", "I'm Mika Burton" or "Finally, number three, and potentially most importantly"."""
    lines = [s.strip() for s in re.split(r"(?<=[.!?।۔؟])\s+", clip_text) if s.strip()]
    named = {t for k in keywords[:4] for t in tu.tokens(k)}
    best, most = "", 0.0
    options = []
    for i, said in enumerate(lines):
        options.append((i, said, 0.0))
        if len(said) > 88:  # a long sentence: up to a comma, when that part stands alone
            stop = max((m.start() for m in re.finditer(r"[,;:]\s", said[:80]) if m.start() >= 24), default=0)
            if stop and not re.match(r"(?:and |but |so |now )*(?:if|when|while|because|although|since|after|before|as|that|now that|whether|considering)\b", said, re.IGNORECASE):
                options.append((i, said[:stop], 0.4))
    for i, said, less in options:
        line = _clean_sentence(re.sub(r"^(?:(?:and|so|but|well)?,?\s*(?:uh+|um+|er+m*),?\s+)+", "", said, flags=re.IGNORECASE)).rstrip(".।۔ ")
        toks = tu.tokens(line)
        plain = said.strip()
        if not (14 <= len(line) <= 88) or len(toks) < 4 or tu.is_stub(plain) or tu.SELF_INTRO.match(plain) or tu.REPLY_START.match(plain) or tu.CTA_RE.search(line):
            continue
        content = tu.content_words(line)
        if len(content) < 2 or toks[-1] in _HANGING and not line.endswith(("?", "؟")):
            continue
        worth = 1.0 + 1.3 * bool(tu.HOOK_OPENERS.search(line)) + 0.9 * line.endswith(("?", "؟")) + 0.35 * min(2, sum(t in tu.HOOK_WORDS for t in toks)) \
            + 0.5 * bool(re.search(r"\d", line)) + 0.4 * min(3, len(set(toks) & named)) + 0.5 * max([tu.EMOTION.get(t, 0.0) for t in toks] or [0.0]) \
            - 1.0 * (toks[0] == "if" and len(toks) < 8) - 1.2 * (toks[0] in tu.DANGLING_START) - 0.8 * (toks[0] in tu.START_FILLERS) - 0.5 * bool(tu.CALLBACK_RE.search(line)) - 0.5 * i / max(1, len(lines)) + 0.25 * (i == 0) - less - 0.4 * (toks[0] in ("it's", "that's", "he's", "she's", "they're"))
        if worth > most + 1e-9:
            best, most = line, worth
    opening = hook.strip()
    says_nothing = tu.is_stub(opening) or bool(tu.SELF_INTRO.match(opening)) or bool(tu.LIST_LEAD.match(opening))
    return best if most >= (0.7 if says_nothing else 1.2) else ""


_CALLS_OUT = re.compile(r"^(?:(?:and|so|but)\b,?\s+)*(?:oh|wow|whoa|alright|all right|okay|ok|hey|hi|hello|yeah|yep|guys|right|look at (?:this|that|it))\b", re.IGNORECASE)
_DOES = re.compile(r"\b(?:is|are|was|were|am|do|does|did|have|has|had|can|can't|will|won't|would|should|could|must|get|gets|got|make|makes|made|need|needs|want|wants|know|think|go|goes|"
                   r"went|take|takes|took|say|says|said|never|always|why|how|what|who|when|where|\w{2,}(?:ed|ing|n't|'s|'re|'ve|'ll|'m))\b", re.IGNORECASE)


def says_something(line: str) -> bool:
    """0.9.0: whether a line can be the title of a video: it tells or asks something. "Oh, wow, look at this" and "A quarter in,
    West Ham" don't. Lines in other scripts are let through."""
    line = line.strip()
    if not line.isascii() and not re.search(r"[A-Za-z]{3}", line):
        return True
    return (not _CALLS_OUT.match(line) and bool(_DOES.search(line.replace("’", "'"))) and len(tu.content_words(line)) >= 2
            and not re.search(r"\b(?:in|to|at|of|the|a|and|or|incredibly|really|very|like)[.!]?$", line, re.IGNORECASE)
            and not (tu.is_stub(line) or tu.SELF_INTRO.match(line) or tu.REPLY_START.match(line) or tu.LIST_LEAD.match(line)))


def local_copy(clip_text: str, hook: str, *, channel: str = "", source_title: str | None = None,
               source_url: str | None = None, owned_source: bool = True, llm_title: str | None = None,
               credit_text: str | None = None) -> PlatformCopy:
    keywords = tu.keywords(clip_text, top_k=8)
    sents = [s.strip() for s in re.split(r"(?<=[.!?।۔؟])\s+", clip_text) if len(s.split()) >= 4]
    hook_clean = _clean_sentence(hook).rstrip(".।۔ ")
    first = hook_clean if hook_clean.endswith(("?", "!", "؟", "…")) else hook_clean + _full_stop(hook_clean)
    if llm_title:
        title = llm_title.strip().rstrip(".")
    elif line := title_line(clip_text, hook, keywords):
        title = line
    elif 12 <= len(hook_clean) <= 70 and not tu.is_stub(hook) and not tu.SELF_INTRO.match(hook.strip()):
        title = hook_clean
    else:
        lead = tu.title_case(keywords[0]) if keywords else _name_of(source_title) or "Watch This"
        fragment = whole_words(hook_clean)
        if fragment and lead.lower() in fragment.lower():
            title = fragment  # 0.9.0: "Excuse: Excuse me?"
        else:
            title = f"{lead}: {fragment}" if fragment and fragment.lower() not in lead.lower() else lead
    title = youtube_safe(one_line(title))
    title = title[:YT_TITLE_MAX - 9].rstrip() + " #shorts" if "#shorts" not in title.lower() else title[:YT_TITLE_MAX]
    summary = " ".join(_clean_sentence(s) for s in sents[1:3])
    about = f"{first}\n\n{summary}" if summary else first       # never the same sentence twice
    tags = []
    for kw in keywords:
        if sum(len(t) + 1 for t in tags) + len(kw) > YT_TAGS_MAX_CHARS:
            break
        tags.append(kw)
    if channel:
        tags.append(channel)
    hashtags = [h for h in (_hashtag(k) for k in keywords[:5]) if len(h) > 2]
    credit = ""
    if credit_text:
        credit = f"\n\n{credit_text}"  # a licence or permission attribution (Full automation)
    elif not owned_source and source_url:
        credit = f"\n\nSource: {source_title or 'original video'} — {source_url}"
    yt_description = f"{about}{credit}\n\n#shorts " + " ".join(hashtags[:3])
    ig_caption = about + (f"\n\nFollow {channel} for more." if channel else "\n\nFollow for more.")
    if credit_text:
        ig_caption += credit  # licensed / permission videos credit their creator on every platform
    ig_tags = list(dict.fromkeys(hashtags + ["#reels"]))[:IG_HASHTAGS_MAX]
    thumb = whole_words(hook_clean, 7)
    return PlatformCopy(
        youtube_title=title, youtube_description=youtube_safe(yt_description)[:YT_DESCRIPTION_MAX], youtube_tags=tags,
        instagram_caption=(ig_caption + "\n\n" + " ".join(ig_tags))[:IG_CAPTION_MAX], instagram_hashtags=ig_tags,
        thumbnail_text=thumb, keywords=keywords,
        tiktok_caption=(f"{hook_clean}" + (credit if credit_text else "")
                        + ("\n\n" + " ".join(hashtags[:4]) if hashtags else ""))[:TIKTOK_CAPTION_MAX],
    )


class LLMCopy(BaseModel):
    youtube_title: str = Field(max_length=95)
    youtube_description: str = Field(max_length=1500)
    youtube_tags: list[str] = Field(default_factory=list, max_length=15)
    instagram_caption: str = Field(max_length=1800)
    instagram_hashtags: list[str] = Field(default_factory=list, max_length=12)
    thumbnail_text: str = Field(max_length=60)
    tiktok_caption: str = Field("", max_length=600)


def generate(clip_text: str, hook: str, *, channel: str = "", source_title: str | None = None,
             source_url: str | None = None, owned_source: bool = True, llm_title: str | None = None,
             preferences: list[str] | None = None, job_id=None, project_id=None, allow_llm: bool = True,
             credit_text: str | None = None) -> PlatformCopy:
    base = local_copy(clip_text, hook, channel=channel, source_title=source_title, source_url=source_url,
                      owned_source=owned_source, llm_title=llm_title, credit_text=credit_text)
    if not allow_llm:
        return base
    prefs = "\n".join(f"- {p}" for p in (preferences or [])[:6]) or "- none recorded"
    from .. import skills

    house_rules = skills.prompt_block(f"youtube shorts instagram reels tiktok facebook title hashtags "
                                      f"{clip_text[:1500]}", task="copy", k=4)
    messages = [
        ChatMessage("system", "You write platform-native copy for short vertical videos. YouTube Shorts: title under 70 "
                              "characters, description with 2-3 hashtags including #shorts, up to 10 tags. Instagram "
                              "Reels: an engaging caption (hook line first) and 3-8 relevant hashtags. TikTok: a short "
                              "caption (hook line plus 3-5 hashtags, under 300 characters). Describe only what "
                              "the clip actually says; no false promises or invented facts. Owner preferences:\n" + prefs
                              + house_rules + "\nReturn JSON only. " + GUARD_INSTRUCTION),
        ChatMessage("user", fence("clip_transcript", clip_text, 4000)),
    ]
    try:
        parsed, result = hub.complete_json(
            TaskSpec("metadata", quality=2, temperature=0.5, max_tokens=900, cache_ttl_s=30 * 24 * 3600,
                     job_id=job_id, project_id=project_id, max_providers=2), messages, LLMCopy)
    except NoProviderAvailable:
        return base
    skills.used(house_rules)
    title = youtube_safe(one_line(parsed.youtube_title)) or base.youtube_title
    if "#shorts" not in title.lower() and len(title) <= YT_TITLE_MAX - 8:
        title += " #shorts"
    hashtags = [h if h.startswith("#") else "#" + h for h in (re.sub(r"\s+", "", t) for t in parsed.instagram_hashtags) if len(h) > 1]
    credit = f"\n\n{credit_text}" if credit_text else \
        (f"\n\nSource: {source_title or 'original video'} — {source_url}" if (not owned_source and source_url) else "")
    return PlatformCopy(
        youtube_title=title[:YT_TITLE_MAX],
        youtube_description=youtube_safe(parsed.youtube_description.strip() + credit)[:YT_DESCRIPTION_MAX],
        youtube_tags=[t[:60] for t in parsed.youtube_tags][:15] or base.youtube_tags,
        instagram_caption=(parsed.instagram_caption.strip() + credit + "\n\n" + " ".join(hashtags))[:IG_CAPTION_MAX]
        if credit_text else (parsed.instagram_caption.strip() + "\n\n" + " ".join(hashtags))[:IG_CAPTION_MAX],
        instagram_hashtags=hashtags[:IG_HASHTAGS_MAX] or base.instagram_hashtags,
        thumbnail_text=one_line(parsed.thumbnail_text) or base.thumbnail_text,
        method=f"llm:{result.model}",
        keywords=base.keywords,
        tiktok_caption=parsed.tiktok_caption.strip()[:TIKTOK_CAPTION_MAX] or base.tiktok_caption,
    )
