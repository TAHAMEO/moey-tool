"""Local, deterministic request understanding (no model required).

Covers the operational vocabulary of the product — links, counts, platforms,
durations, aspect ratios, publishing, status, memory, controls — so the Brain
works fully offline. An LLM is consulted only when this parser is unsure.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from ..media.caption_styles import STYLE_PATTERNS

URL_RE = re.compile(
    r"(https?://[^\s<>\"'`]+|(?<![\w/])(?:www\.|m\.)?(?:youtube\.com|youtu\.be|instagram\.com|drive\.google\.com)/[^\s<>\"'`]+)",
    re.IGNORECASE,
)
NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "a couple of": 2, "a couple": 2,
    "a few": 3, "several": 5, "a dozen": 12,
}
_NUM = r"(\d{1,2}|" + "|".join(sorted(map(re.escape, NUMBER_WORDS), key=len, reverse=True)) + r")"
COUNT_RE = re.compile(_NUM + r"\s+(?:\w+\s+){0,3}?(shorts?|clips?|reels?|videos?|highlights?|moments?|cuts?)\b", re.IGNORECASE)
DURATION_MAX_RE = re.compile(r"(?:under|less than|max(?:imum)?|at most|no longer than|up to|<)\s*(\d{1,3})\s*(s|sec|secs|seconds|m|min|mins|minutes)\b", re.IGNORECASE)
DURATION_RANGE_RE = re.compile(r"(\d{1,3})\s*(?:-|to|–)\s*(\d{1,3})\s*(s|sec|secs|seconds|m|min|mins|minutes)\b", re.IGNORECASE)
DURATION_MIN_RE = re.compile(r"(?:at least|over|more than|min(?:imum)?)\s*(\d{1,3})\s*(s|sec|secs|seconds|m|min|mins|minutes)\b", re.IGNORECASE)
FOCUS_RE = re.compile(r"\b(?:about|on|focus(?:ing)? on|related to|where (?:he|she|they) talks? about)\s+(?:the\s+)?([\w\s'-]{3,60}?)(?:[.,;!?]|$|\s+(?:from|in|for|and|with)\b)", re.IGNORECASE)


# "all videos in the Podcast folder", "the folder called Gaming", "my 'Interviews' folder", "watch the Vlog folder"
_FOLDER_NAMED = re.compile(r"\bfolder\s+(?:called|named)\s+[\"'“‘]?(?P<name>[\w][\w .&-]{0,58}?)[\"'”’]?(?=$|[\s,.;:!?])",
                           re.IGNORECASE)
_FOLDER_QUOTED = re.compile(r"\bfolder\s+[\"'“‘](?P<name>[^\"'”’]{1,60})[\"'”’]", re.IGNORECASE)
_FOLDER_BEFORE = re.compile(
    r"\b(?:in|from|of|watch|process|use)\s+(?:all\s+(?:the\s+)?(?:videos?\s+)?(?:in\s+)?)?(?:the\s+|my\s+)?"
    r"[\"'“‘]?(?P<name>[\w][\w .&-]{0,58}?)[\"'”’]?\s+folder\b", re.IGNORECASE)
_NOT_A_NAME = {"the", "my", "a", "this", "that", "your", "inbox", "watched", "same", "new", "whole", "every", "each"}


def folder_name(text: str) -> str | None:
    """The folder a chat message names, if any ("process all videos in the Podcast folder" → Podcast)."""
    for pattern in (_FOLDER_NAMED, _FOLDER_QUOTED, _FOLDER_BEFORE):
        for match in pattern.finditer(text or ""):
            name = match.group("name").strip().strip(".")
            if name and name.lower() not in _NOT_A_NAME:
                return name
    return None


# --- references to existing clips -------------------------------------------
_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
             "ninth": 9, "tenth": 10}


def clip_refs(text: str) -> list[int]:
    """Clip numbers named in a request; [0] for every clip."""
    lower = text.lower()
    if re.search(r"\b(all|every|each)\s+(?:of\s+)?(?:the\s+|my\s+)?(clips?|shorts?|reels?|videos?)\b|\ball of them\b", lower):
        return [0]
    refs = [int(n) for n in re.findall(r"\b(?:clip|short|reel|video|#)\s*#?(\d{1,2})\b", lower)]
    refs += [_ORDINALS[w] for w in re.findall(r"\b(" + "|".join(_ORDINALS) + r")\s+(?:clip|short|reel|one)\b", lower)]
    if re.search(r"\b(last|final)\s+(?:clip|short|reel|one)\b", lower):
        refs.append(-1)
    return list(dict.fromkeys(refs))


def wants_edit(text: str) -> bool:
    """Does this message ask to change or judge existing clips (rather than make new ones)?"""
    lower = text.lower()
    signal = re.search(
        r"\b(shorter|longer|trim|extend|re-?render|render (it|them|again)|rename|retitle|title|captions?|subtitles?"
        r"|start (later|earlier)|end (later|earlier|sooner)|cut (the )?(first|last|opening|ending|beginning|end)"
        r"|improve|better|feedback|review|weak(est)?|what('?s| is) wrong)\b", lower)
    reference = clip_refs(text) or re.search(
        r"\b(the|this|that|these|those|my)\s+(clips?|shorts?|reels?)\b|\b(it|them)\b", lower)
    return bool(signal and reference)


#: Every platform CLIPFORGE can publish to.
PUBLISH_PLATFORMS = ("youtube", "instagram", "tiktok", "facebook", "pinterest")

#: Words that only make sense as settings ("60 fps", "framing", "watermark", "thinking"…).
_SETTING_WORDS = re.compile(
    r"\b(\d{2,3}\s?fps|fps|frame ?rate|framing|thinking|think (longer|more|before)|time limit|timeout|watermark"
    r"|channel name|accent colou?r|brand colou?r|loudness|music volume|privacy|time ?zone|budget|paid (ai|apis?)"
    r"|local first|kinetic captions?|caption style|captions? (style|font|size)|punch[- ]?ins?|zooms?|b-?roll"
    r"|split[- ]?screen|motion effects?|re-?hooks?|loop(s|ing)?|filler words?|um and uh|dead air|pauses|silences?"
    r"|hook (score|scoring|fix)|daily limit|posts? per day|approval|auto[- ]?publish|default|settings?"
    r"|full automation|automation|autopilot|niche|trending topics?)\b")
_CHANGE_WORDS = re.compile(
    r"\b(make|set|change|use|turn|switch|enable|disable|call|name|rename|render|increase|decrease|raise|lower|add"
    r"|remove|stop|start|always|keep|put|give|allow|let|want|prefer|more|less|faster|slower|bigger|smaller|higher"
    r"|on|off)\b")


def wants_settings(text: str) -> bool:
    """A change to how CLIPFORGE works ("make my clips 60 fps", "turn on thinking", "call my channel X"),
    not a request to produce clips from a video."""
    lower = URL_RE.sub(" ", text).lower()
    if COUNT_RE.search(lower):  # "make 3 shorts with kinetic captions" asks for clips
        return False
    named = re.search(r"\b(call|name|rename)\s+(my\s+)?(channel|brand)\b", lower)
    skill = re.search(r"\b(skills?|house rules?)\b", lower)  # "make a skill: always end on the punchline"
    return bool(named or skill or (_SETTING_WORDS.search(lower) and _CHANGE_WORDS.search(lower)))


#: "force publish", "force post", "publish … forcefully", "force upload".
FORCE_RE = re.compile(r"\bforce[ -]?(publish|post|upload)|\b(publish|post|upload)\w*\b.{0,60}\bforce(fully|d)?\b")
_FORCE_NAME = r"(the\s+)?force[ -]?(publish|post|upload)\w*(\s+(option|setting|switch|mode))?"
#: Switching the setting: "turn on force publish", "switch force publish off", "enable force publishing".
FORCE_TOGGLE_RE = re.compile(rf"\b(turn|switch|set)\s+(on|off)\s+{_FORCE_NAME}|\b(turn|switch|set)\s+{_FORCE_NAME}\s+(on|off)\b"
                             rf"|\b(enable|disable|activate|deactivate)\s+{_FORCE_NAME}")
#: "don't force it", "no need to force", "without forcing", "not forced", "stop force publishing".
FORCE_NEGATED_RE = re.compile(r"\b(don'?t|do not|doesn'?t|never|stop|no need( to)?|not|without|no)\b[^.!?]{0,20}\bforc")


@dataclass
class ParsedRequest:
    intent: str
    text: str
    urls: list[str] = field(default_factory=list)
    count: int | None = None
    platforms: list[str] = field(default_factory=list)
    aspects: list[str] = field(default_factory=list)
    min_seconds: float | None = None
    max_seconds: float | None = None
    publish: bool = False
    live_hint: bool = False
    focus: str | None = None
    #: 0.8 prompt clipping: the owner's own words when they say what kind of clips to make ("funny moments",
    #: "only the money clips", "sirf kahaniyan"); read again by media/clip_prompt.py when clips are chosen.
    prompt: str | None = None
    caption_style: str | None = None
    burn_captions: bool | None = None
    languages: list[str] = field(default_factory=list)
    control_action: str | None = None
    #: For "job_control": what to do with the video this chat is about ("stop", "pause", "resume",
    #: "change"; "change" carries ``count``, ``min_seconds`` and ``max_seconds``, or ``retranscribe``).
    job_action: str | None = None
    retranscribe: bool = False
    #: For "control_info": how the message named the control without ordering it
    #: ("question", "negated" or "mention").
    control_mode: str | None = None
    folder: str | None = None
    clip_refs: list[int] = field(default_factory=list)
    #: CLIPFORGE 2.0 editorial mode ("perfect30", "funny"; None = the owner's default) and the
    #: Perfect-mode target length.
    mode: str | None = None
    target_seconds: float | None = None
    #: Stage 3 visual features asked for in this request ({"broll", "split", "motion", "pacing"}).
    visual: dict = field(default_factory=dict)
    #: "force publish …": out now, no schedule, no daily limit (Settings → Publishing → Force publish).
    force: bool = False
    #: "turn force publish on/off": switch the setting itself (True/False), no AI model needed.
    force_switch: bool | None = None
    #: "what happened today / yesterday": which day's report (0 = today, 1 = yesterday).
    days_ago: int = 0
    confidence: float = 0.9

    def to_dict(self) -> dict:
        return asdict(self)


#: "What happened today?", "what did you post yesterday?", "daily report": the day's report (services/daily_report.py).
TODAY_RE = re.compile(
    r"\b(what('?s| has| have)?\s+(happened|been happening|gone on|went on|been done)"
    r"|what (did|have) (you|clipforge|it) (do|done|post|posted|publish|published|make|made)"
    r"|what (was|got|went|has been|have been|were) (posted|published|made|out|done)"
    r"|what (failed|went wrong|didn'?t work|broke)|anything (fail|failed|go wrong|went wrong))\b.*\b(today|yesterday|so far)\b"
    r"|\b(daily|today'?s|yesterday'?s|day'?s|end of (the )?day) (report|summary|recap|update)\b"
    r"|\b(report|summary|recap|rundown) (for|of|on) (today|yesterday|the day)\b",
    re.IGNORECASE)


def report_days_ago(lower: str) -> int:
    """0 for today, 1 for yesterday."""
    return 1 if re.search(r"\byesterday\b", lower) else 0


PERFECT_RE = re.compile(r"\bperfect\b(?:\s+(\d{2})(?:[- ]?(?:s|sec|secs|second|seconds))?)?|\b(\d{2})[- ]?(?:s|sec|second)s?\s+"
                        r"(?:story|stories|edit|edits)\b|\bpolished\s+(?:short|clip|reel)s?\b", re.IGNORECASE)
FUNNY_RE = re.compile(r"\b(funny|funniest|hilarious|comedy|comedic|jokes?|laughs?|laughing|lol)\b", re.IGNORECASE)


VISUAL_PHRASES = {
    "broll": r"\bb[- ]?roll\b|\bcutaways?\b",
    "split": r"\bsplit[- ]?screen\b",
    "motion": r"\bzoom(s| effects?)\b|\bpunch[- ]ins?\b|\bmotion effects?\b|\bdynamic (edit|zooms?)\b",
    "pacing": r"\bfast[- ]pac(ed|ing)\b|\bkeep it moving\b|\bpacing\b",
}


def visual_features(lower: str) -> dict:
    """{"broll": True, …} for the Stage 3 features a request names ("with b-roll and split screen");
    "no b-roll" switches one off for this request."""
    found: dict = {}
    for key, pattern in VISUAL_PHRASES.items():
        if m := re.search(pattern, lower):
            negated = re.search(r"\b(no|without|don'?t (add|use))\s+(any\s+)?$", lower[:m.start()])
            found[key] = not negated
    return found


def editorial_mode(lower: str) -> tuple[str | None, float | None]:
    """("perfect30", 30.0) for "a perfect 30 second short", ("funny", None) for "the funniest moments"."""
    if m := PERFECT_RE.search(lower):
        number = next((g for g in m.groups() if g), None)
        target = float(number) if number and 10 <= int(number) <= 90 else None
        return "perfect30", target
    if FUNNY_RE.search(lower) and re.search(r"\b(clip|short|reel|moment|part|bit|highlight|video)s?\b", lower):
        return "funny", None
    return None, None


def extract_urls(text: str) -> list[str]:
    urls = []
    for match in URL_RE.findall(text or ""):
        url = match.rstrip(").,;!?]'\"")
        if not url.lower().startswith(("http://", "https://")):
            url = "https://" + url
        if url not in urls:
            urls.append(url)
    return urls


def _seconds(value: str, unit: str) -> float:
    return float(value) * (60 if unit.lower().startswith("m") else 1)


def _count(text: str) -> int | None:
    match = COUNT_RE.search(text)
    if not match:
        return None
    raw = match.group(1).lower()
    value = NUMBER_WORDS.get(raw) or (int(raw) if raw.isdigit() else None)
    return max(1, min(30, value)) if value else None


def _platforms(lower: str) -> list[str]:
    platforms = []
    if re.search(r"\b(shorts?|youtube|yt)\b", lower):
        platforms.append("youtube")
    if re.search(r"\b(reels?|instagram|insta|ig)\b", lower):
        platforms.append("instagram")
    if re.search(r"\b(tik ?tok|tiktoks?)\b", lower):
        platforms.append("tiktok")
    if re.search(r"\b(facebook|fb)\b", lower):
        platforms.append("facebook")
    if re.search(r"\bpinterest\b", lower):
        platforms.append("pinterest")
    if re.search(r"\b(all platforms|everywhere)\b", lower):
        platforms = list(PUBLISH_PLATFORMS)
    elif re.search(r"\b(both|both platforms)\b", lower) and not platforms:
        platforms = ["youtube", "instagram"]
    return platforms


def _aspects(lower: str) -> list[str]:
    aspects = []
    if re.search(r"\b(9:16|vertical|portrait|shorts?|reels?|tiktok)\b", lower):
        aspects.append("9:16")
    if re.search(r"\b(1:1|square)\b", lower):
        aspects.append("1:1")
    if re.search(r"\b(16:9|landscape|horizontal|widescreen)\b", lower):
        aspects.append("16:9")
    return aspects


#: 0.8 clip formats by name (the same three as Settings → Clips → Formats): "an extended cut" is 3-5 minutes,
#: "long clips" 60-90 seconds, "quick clips" 15-30 seconds. Numbers the owner gives win.
FORMAT_PHRASES = (
    (re.compile(r"\bextended (?:cuts?|clips?|versions?|edits?)\b", re.IGNORECASE), (180.0, 300.0)),
    (re.compile(r"\b(?:long(?:er)?|minute[- ]long|one[- ]minute) (?:clips?|shorts?|cuts?)\b", re.IGNORECASE), (60.0, 90.0)),
    (re.compile(r"\b(?:quick|bite[- ]sized|snackable) (?:clips?|shorts?|cuts?)\b", re.IGNORECASE), (15.0, 30.0)),
)


def _durations(text: str) -> tuple[float | None, float | None]:
    if m := DURATION_RANGE_RE.search(text):
        return _seconds(m.group(1), m.group(3)), _seconds(m.group(2), m.group(3))
    if not (DURATION_MAX_RE.search(text) or DURATION_MIN_RE.search(text)):
        for pattern, (low, high) in FORMAT_PHRASES:
            if pattern.search(text):
                return low, high
    low = high = None
    if m := DURATION_MAX_RE.search(text):
        high = _seconds(m.group(1), m.group(2))
    if m := DURATION_MIN_RE.search(text):
        low = _seconds(m.group(1), m.group(2))
    return low, high


# --- global controls ------------------------------------------------------------------------
#: (action, phrase, is_noun). A noun names the control ("emergency stop"); a verb phrase is the order.
_CONTROL_PHRASES = (
    ("emergency_stop", r"emergency stop|kill switch", True),
    ("emergency_stop", r"stop everything|stop all (?:jobs|automation)", False),
    # Publishing only (processing continues): "let's hold off posting for now", "pause publishing".
    ("hold_publishing", (r"(?:hold off(?: on)?|stop|pause|halt|no more)\s+(?:all\s+)?(?:posting|publishing|uploading)"
                         r"|(?:don'?t|do not)\s+(?:post|publish|upload)\s+anything\s+(?:for now|yet|until)"), False),
    ("resume_publishing", (r"(?:resume|restart|start|continue)\s+(?:posting|publishing|uploading)"
                           r"|(?:posting|publishing) again"), False),
    ("pause", r"(?:pause|halt|freeze)\s+(?:all|everything|automation|jobs|work)", False),
    ("resume", r"(?:resume|unpause|continue)\s+(?:all|everything|automation|jobs|work)", False),
)
_FILLER = (r"(?:(?:ok(?:ay)?|alright|all right|hey|hmm+|um+|uh+|so|well|yes|yeah|now|right now|quick(?:ly)?"
           r"|urgent(?:ly)?|asap|please|pls|plz|kindly|just|then|maybe|perhaps|actually|i think|clipforge"
           r"|go ahead and)\b[\s,!:.-]*)*")
#: Ways of asking for the order itself: "can you …", "I want you to …", "let's …", "we should …".
_ASKING = (r"(?:(?:can|could|would|will)\s+(?:you|we)\s+|(?:i|we)\s+(?:need|want|would like)\s+(?:you\s+)?to\s+"
           r"|let'?s\s+|lets\s+|let\s+us\s+|(?:you|we)\s+(?:should|must|need to|have to)\s+|time to\s+)?")
#: Switching the control on by name: "hit the emergency stop", "turn on the kill switch".
_SWITCH_ON = r"(?:hit|press|push|use|activate|trigger|engage|pull|do|turn on|switch on)\s+(?:the\s+|an?\s+)?"
_NOUN_TAIL = r"[\s,!.]*(?:(?:now|please|asap|immediately|right now|right away)\b[\s,!.]*)*"
_NEGATED = re.compile(r"\b(?:don'?t|do not|never|no need to|not|didn'?t|won'?t|wouldn'?t|shouldn'?t|can'?t|cannot)"
                      r"\b(?:\s+\w+){0,3}\s*$")
_ASKS_ABOUT = re.compile(r"^(?:what|when|why|how|which|who|where|whose|should|is|are|was|were|does|do|did|has|have"
                         r"|had|can i|could i|may i)\b")


def _clauses(lower: str) -> list[tuple[str, str]]:
    """The message's sentences and comma-separated parts, each with the mark that ended it."""
    return [(m.group(1).strip(), m.group(2)) for m in re.finditer(r"([^.!?;:\n,]+)([.!?;:\n,]*)", lower)
            if m.group(1).strip()]


def control_request(lower: str) -> tuple[str, str] | None:
    """The global control a message names, and how: ("emergency_stop", "command"), or "question",
    "negated" or "mention" when it is asked about ("is there an emergency stop?"), refused ("please
    don't stop everything") or only mentioned ("the emergency stop button doesn't work"), which must
    change nothing. An order starts its sentence or part, after at most a few filler words."""
    found: tuple[str, str] | None = None
    for clause, end in _clauses(lower):
        for action, phrase, noun in _CONTROL_PHRASES:
            m = re.search(rf"\b(?:{phrase})\b", clause)
            if not m:
                continue
            head, tail = clause[:m.start()], clause[m.end():]
            if noun:
                ordered = bool(re.fullmatch(_FILLER + _ASKING + _FILLER + _SWITCH_ON, head)
                               or (re.fullmatch(_FILLER + _ASKING + _FILLER, head) and re.fullmatch(_NOUN_TAIL, tail)))
            else:
                ordered = bool(re.fullmatch(_FILLER + _ASKING + _FILLER, head))
            polite = bool(re.search(r"\b(?:can|could|would|will)\s+(?:you|we)\b", head))
            if ordered and ("?" not in end or polite):
                return action, "command"
            if found is None:
                if _NEGATED.search(head):
                    how = "negated"
                elif "?" in end or _ASKS_ABOUT.match(clause):
                    how = "question"
                else:
                    how = "mention"
                found = (action, how)
            break
    return found


# --- one video's work ("stop this video", "make 6 clips instead") -------------------------------
_THIS_WORK = r"(?:this|that|the|my|current)\s+(?:video|download|job|work|processing|render(?:ing)?|one)"
_JOB_PHRASES = (
    ("stop", rf"(?:stop|cancel|abort|kill|end)\s+{_THIS_WORK}"),
    ("pause", rf"(?:pause|hold)\s+{_THIS_WORK}"),
    ("resume", rf"(?:resume|unpause|continue|carry on with|restart)\s+{_THIS_WORK}"),
)
_INSTEAD_RE = re.compile(r"\b(?:(?:make|do|give me|want|change (?:it )?to|switch to|go for)\s+)?(?:it\s+)?(\d{1,2})"
                         r"\s+(?:clips?|shorts?|reels?|videos?)\s+instead\b")
#: "transcribe it again", "re-transcribe this video": Change… → Transcribe again (0.8).
_RETRANSCRIBE_RE = re.compile(r"\b(?:re-?\s?transcribe|transcribe\s+(?:(?:it|this|that|the\s+video|this\s+video)\s+)?"
                              r"(?:again|once more|from scratch))\b")


def job_request(lower: str) -> tuple[str, dict] | None:
    """An order about the video this chat is about: ("stop", {}), ("pause", {}), ("resume", {}) or
    ("change", {"count": 6}) or ("change", {"retranscribe": True}). Like the global controls, only an order counts: "should I stop this
    video?" or "don't stop the video" are not orders."""
    for clause, end in _clauses(lower):
        found = None
        for action, phrase in _JOB_PHRASES:
            if m := re.search(rf"\b{phrase}\b", clause):
                found = action, {}, m
                break
        if found is None and (m := _INSTEAD_RE.search(clause)):
            found = "change", {"count": int(m.group(1))}, m
        if found is None and (m := _RETRANSCRIBE_RE.search(clause)):
            found = "change", {"retranscribe": True}, m
        if found is None:
            continue
        action, extra, m = found
        head = clause[:m.start()]
        polite = bool(re.search(r"\b(?:can|could|would|will)\s+(?:you|we)\b", head))
        if _NEGATED.search(head) or ("?" in end and not polite) or _ASKS_ABOUT.match(clause) and not polite:
            return None
        if action == "change" or re.fullmatch(_FILLER + _ASKING + _FILLER, head):
            return action, extra
    return None


def parse(text: str, *, has_attachments: bool = False) -> ParsedRequest:
    text = (text or "").strip()
    urls = extract_urls(text)
    # Keyword detection ignores the links themselves (a youtube.com link says
    # where the source is, not where the clips should be published).
    lower = URL_RE.sub(" ", text).lower()
    base = {"text": text, "urls": urls}

    # --- global controls ---------------------------------------------------
    # Only an order switches one ("stop everything", "can you pause publishing?"). A question about
    # it, a "don't" or a passing mention changes nothing: see control_request().
    control = control_request(lower)
    if control and control[1] == "command":
        return ParsedRequest("control", control_action=control[0], **base)
    if not urls and not has_attachments and (job := job_request(lower)):
        action, extra = job
        return ParsedRequest("job_control", job_action=action, **extra, **base)

    clipish = bool(re.search(r"\b(clip|short|reel|highlight|cut|edit|analy[sz]e|process|watch|make|create|turn|find|best|moments?|repurpose)", lower))
    # "this upload" / "the uploaded video" name the file sent, they don't ask to publish it.
    verbs = re.sub(r"\b(this|the|that|my|an?|your)\s+(upload|uploaded( \w+)?)\b|\buploaded\b", " ", lower)
    publish = bool(re.search(r"\b(publish|post|upload|share it|go live with|schedule)\b", verbs)) and not re.search(r"\b(don'?t|do not|never|without)\s+(publish|post|upload)", lower)
    low, high = _durations(text)
    focus = None
    if m := FOCUS_RE.search(text):
        candidate = m.group(1).strip()
        if not re.search(r"(youtube|instagram|http|www\.)", candidate, re.IGNORECASE) and len(candidate.split()) <= 8:
            focus = candidate
    from ..media import clip_prompt

    asked = clip_prompt.parse(URL_RE.sub(" ", text))
    prompt = asked.text if asked or (asked.only and focus) else None
    caption_style = None
    for style, pattern in STYLE_PATTERNS:
        if re.search(pattern, lower) and re.search(r"caption|subtitle", lower):
            caption_style = style
            break
    burn = False if re.search(r"\b(no|without)\s+(burned[- ]in\s+)?(captions|subtitles)\b", lower) else None
    from ..media.speech import normalize_language

    languages = [normalize_language(name) for name in re.findall(
        r"\b(english|spanish|french|german|portuguese|arabic|hindi|urdu|italian|japanese)\s+(?:subtitles|captions)\b", lower)]

    mode, target_seconds = editorial_mode(lower)
    base = {**base, "mode": mode, "target_seconds": target_seconds} if mode else base
    visual = visual_features(lower)
    base = {**base, "visual": visual} if visual else base

    folder = folder_name(URL_RE.sub(" ", text))
    if folder and not urls and not has_attachments and (clipish or publish or re.search(r"\b(watch|process|all videos)\b", lower)):
        return ParsedRequest("process_folder", folder=folder, count=_count(text), platforms=_platforms(lower), aspects=_aspects(lower),
                             min_seconds=low, max_seconds=high, publish=publish, focus=focus, prompt=prompt,
                             caption_style=caption_style, burn_captions=burn, languages=languages, **base)

    if urls or has_attachments:
        return ParsedRequest(
            "process_source", count=_count(text), platforms=_platforms(lower), aspects=_aspects(lower),
            min_seconds=low, max_seconds=high, publish=publish,
            live_hint=bool(re.search(r"\b(live|livestream|live stream|stream)\b", lower)) or any("/live/" in u for u in urls),
            focus=focus, prompt=prompt, caption_style=caption_style, burn_captions=burn, languages=languages,
            confidence=0.95 if clipish or not text.replace(" ".join(urls), "").strip() else 0.75, **base,
        )

    # --- memory ---------------------------------------------------------------
    if re.search(r"\b(forget|delete (the |that |this )?(memory|preference)|remove (that|the) (memory|preference))\b", lower):
        return ParsedRequest("forget", **base)

    # --- the day's report ("what happened today?") ----------------------------------
    if TODAY_RE.search(lower):
        return ParsedRequest("today", days_ago=report_days_ago(lower), **base)

    # --- how CLIPFORGE works: any setting (the assistant changes it; "from now on" included) ----
    if wants_settings(text) and not clip_refs(text):
        return ParsedRequest("edit", caption_style=caption_style, burn_captions=burn, **base)
    if re.search(r"^(please )?(remember|note|keep in mind)\b|\b(from now on|going forward|in (the )?future)\b|^(i prefer|i like|i want my|i don'?t like|always|never|my (brand|channel|audience|niche|style))\b", lower):
        return ParsedRequest("remember", **base)

    # --- changing or judging existing clips ("make clip 2 shorter", "better title for clip 1") --
    if wants_edit(text):
        return ParsedRequest("edit", clip_refs=clip_refs(text), caption_style=caption_style, burn_captions=burn, **base)

    # --- publishing / approvals -----------------------------------------------
    refs = [int(n) for n in re.findall(r"\b(?:clip|short|reel|#)\s*(\d{1,2})\b", lower)]
    if FORCE_RE.search(lower):
        polite = re.match(r"^(please\s+)?(can|could|would|will)\s+you\b", lower)
        asking = (re.match(r"^(what|when|why|how|which|who|is|are|was|were|does|do|did|has|have|can i)\b", lower)
                  or (text.rstrip().endswith("?") and not polite))
        # "turn on force publish" / "switch force publish off" / "disable force publish": the setting itself,
        # not an order to publish. The on/off must be about force publish ("turn off the music" is not).
        toggle = FORCE_TOGGLE_RE.search(lower)
        if toggle and not asking:
            return ParsedRequest("edit", force_switch=not re.search(r"\b(off|disable|deactivate)\b", toggle.group(0)),
                                 **base)
        if not asking and not FORCE_NEGATED_RE.search(lower):
            return ParsedRequest("publish", platforms=_platforms(lower), clip_refs=refs, force=True, **base)
    if re.search(r"^(approve|approved|yes,? (publish|post)|go ahead|looks good,? publish|ship it)\b", lower):
        return ParsedRequest("approve", clip_refs=refs, **base)
    # A question about posting ("what is the best time to post?") is not an order to publish.
    # ("can you publish clip 2?" is a polite order, so it still publishes.)
    polite = re.match(r"^(please\s+)?(can|could|would|will)\s+you\b", lower)
    question = not polite and (text.rstrip().endswith("?")
                               or re.match(r"^(what|when|why|how|which|who|should|is|are|does|do)\b", lower))
    if publish and not question and re.search(r"\b(clips?|shorts?|reels?|it|them|these|those|videos?|all|best|top|#\d)\b",
                                              lower):
        return ParsedRequest("publish", platforms=_platforms(lower), clip_refs=refs, **base)

    # --- information ------------------------------------------------------------
    if re.search(r"\b(status|progress|how('?s| is) it going|what are you (doing|working on)|done yet|still working|eta)\b", lower):
        return ParsedRequest("status", **base)
    if re.search(r"\b(cost|costs|spend|spent|budget|how much (did|have|has)|api usage|bill)\b", lower):
        return ParsedRequest("costs", **base)
    if re.search(r"\b(analytics|performance|perform(ed|ing)?|how did .* do|views|stats|insights|engagement|retention)\b", lower):
        return ParsedRequest("analytics", platforms=_platforms(lower), **base)
    if re.search(r"\b(what (have )?you learn(ed|t)|lessons|what works|strateg(y|ies)|experiments?|learning)\b", lower):
        return ParsedRequest("learning", **base)
    if re.search(r"\b(connect|link|add|set ?up)\b.*\b(youtube|instagram|openai|gemini|claude|anthropic|ollama|api key|google drive|provider|model)\b", lower):
        return ParsedRequest("connect", **base)
    action = re.search(r"\b(make|create|cut|generate|turn|produce|extract|find|give me|edit|repurpose)\b", lower)
    # "Give me a tip for writing a Shorts title" asks for advice, not for production.
    advice = re.search(r"\b(tips?|advice|ideas?|suggestions?|examples?|best practices?|explain|why|how (do|can|should|to|would))\b",
                       lower)
    if action and not advice and re.search(r"\b(clips?|shorts?|reels?|videos?|highlights?)\b", lower):
        return ParsedRequest("need_source", count=_count(text), platforms=_platforms(lower), **base)
    if control:
        return ParsedRequest("control_info", control_action=control[0], control_mode=control[1], **base)
    if re.search(r"^(hi|hello|hey|yo|hiya|good (morning|afternoon|evening))\b", lower) and len(lower) < 40:
        return ParsedRequest("greeting", **base)
    if re.search(r"\b(help|what can you do|how do(es)? (this|it) work|getting started)\b", lower):
        return ParsedRequest("help", **base)
    if text.endswith("?") or re.match(r"^(what|why|how|when|which|who|should|is|are|can|does|do)\b", lower) \
            or re.match(r"^(please )?(give me|tell me|explain|suggest|recommend|list|describe)\b", lower):
        return ParsedRequest("question", confidence=0.7, **base)
    return ParsedRequest("chat", confidence=0.5, **base)


_MEMORY_COMMAND = re.compile(r"^\s*(please\s+)?(remember|note(\s+down)?|keep in mind|don'?t forget)(\s+that)?\s*[:,-]?\s*",
                             re.IGNORECASE)


def memory_text(text: str) -> str:
    """The fact itself, without the command: "Remember that my audience…" -> "My audience…"."""
    cleaned = _MEMORY_COMMAND.sub("", text or "").strip()
    return (cleaned[:1].upper() + cleaned[1:]) if cleaned else (text or "").strip()


def extract_preferences(text: str) -> dict:
    """Structured settings implied by a preference statement (for a confirm-to-apply card)."""
    lower = URL_RE.sub(" ", text or "").lower()
    prefs: dict = {}
    low, high = _durations(text or "")
    if high:
        prefs["max_seconds"] = high
    if low:
        prefs["min_seconds"] = low
    count = _count(text or "")
    if count:
        prefs["default_count"] = count
    for style, pattern in STYLE_PATTERNS:
        if re.search(pattern, lower) and re.search(r"caption|subtitle", lower):
            prefs["caption_style"] = style
            break
    aspects = _aspects(lower)
    if aspects and re.search(r"\b(always|default|prefer|from now on)\b", lower):
        prefs["aspects"] = aspects
    return prefs
