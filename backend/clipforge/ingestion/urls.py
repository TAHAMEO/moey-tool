"""Platform detection and URL normalisation (no network access).

Normalised URLs and stable external ids make duplicate submissions of the same
source — in any of its URL forms — map to one ``Source`` row, so transcripts and
analyses are reused instead of recomputed (acceptance test 37).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from urllib.parse import parse_qs, urlsplit, urlunsplit

YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
IG_CODE = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
DRIVE_ID = re.compile(r"^[A-Za-z0-9_-]{20,80}$")
MEDIA_EXT = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".ts")
YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com",
            "www.youtube-nocookie.com"}
IG_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}


PLATFORM_NAMES = {"youtube": "YouTube", "instagram": "Instagram", "gdrive": "Google Drive", "google_drive": "Google Drive",
                  "direct": "Direct link", "upload": "Upload", "live_ingest": "Live stream", "tiktok": "TikTok",
                  "facebook": "Facebook", "twitch": "Twitch", "pinterest": "Pinterest", "x": "X", "vimeo": "Vimeo",
                  "reddit": "Reddit", "dailymotion": "Dailymotion", "kick": "Kick", "linkedin": "LinkedIn", "threads": "Threads", "bluesky": "Bluesky", "assembled": "Several videos"}


def display_name(platform: str) -> str:
    """Human spelling of a platform key (``youtube`` -> ``YouTube``)."""
    return PLATFORM_NAMES.get(platform, platform.replace("_", " ").title())


@dataclass
class DetectedSource:
    original_url: str
    platform: str  # youtube | instagram | gdrive | direct | tiktok | facebook | twitch | pinterest | x | vimeo | reddit | dailymotion | unknown
    source_type: str  # video | short | livestream | reel | post | tv | file | stream | unsupported
    external_id: str | None
    normalized_url: str | None
    valid: bool
    error: str | None = None
    hint: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _invalid(url: str, platform: str, error: str, hint: str | None = None) -> DetectedSource:
    return DetectedSource(url, platform, "unsupported", None, None, False, error, hint)


def _youtube(url: str, host: str, path: str, query: dict[str, list[str]]) -> DetectedSource:
    parts = [p for p in path.split("/") if p]
    video_id, kind = None, "video"
    if host == "youtu.be" and parts:
        video_id = parts[0]
    elif parts[:1] == ["watch"]:
        video_id = (query.get("v") or [None])[0]
    elif parts and parts[0] in ("shorts", "live", "embed", "v", "e") and len(parts) > 1:
        video_id = parts[1]
        kind = {"shorts": "short", "live": "livestream"}.get(parts[0], "video")
    elif parts and (parts[0].startswith("@") or parts[0] in ("channel", "c", "user", "playlist", "results", "feed")):
        return _invalid(url, "youtube", "This is a channel, playlist or page link, not a single video.",
                        "Paste the link of the specific video or livestream you want me to work on.")
    if not video_id or not YT_ID.match(video_id):
        return _invalid(url, "youtube", "This YouTube link does not contain a valid video id.",
                        "Copy the link from the video's Share button and paste it here.")
    return DetectedSource(url, "youtube", kind, video_id, f"https://www.youtube.com/watch?v={video_id}", True)


def _instagram(url: str, path: str) -> DetectedSource:
    parts = [p for p in path.split("/") if p]
    if parts and parts[0] == "stories":
        return _invalid(url, "instagram", "Instagram Stories are temporary and not available through the official API.",
                        "Share the Reel or video post link instead.")
    # Optional leading username: /{user}/reel/{code}/
    if len(parts) >= 3 and parts[1] in ("reel", "reels", "p", "tv"):
        parts = parts[1:]
    if len(parts) >= 2 and parts[0] in ("reel", "reels", "p", "tv") and IG_CODE.match(parts[1]):
        kind = {"reel": "reel", "reels": "reel", "p": "post", "tv": "tv"}[parts[0]]
        segment = "reel" if kind == "reel" else ("tv" if kind == "tv" else "p")
        return DetectedSource(url, "instagram", kind, parts[1], f"https://www.instagram.com/{segment}/{parts[1]}/", True)
    return _invalid(url, "instagram", "This Instagram link is not a Reel or video post link.",
                    "Open the Reel or post, tap Share → Copy link, and paste it here.")


def _drive(url: str, host: str, path: str, query: dict[str, list[str]]) -> DetectedSource:
    file_id = None
    match = re.search(r"/(?:file/d|uc|open)/([A-Za-z0-9_-]+)", path)
    if match and match.group(1) not in ("uc", "open"):
        file_id = match.group(1)
    file_id = file_id or (query.get("id") or [None])[0]
    if not file_id or not DRIVE_ID.match(file_id):
        return _invalid(url, "gdrive", "This Google Drive link does not identify a single file.")
    return DetectedSource(url, "gdrive", "file", file_id, f"https://drive.google.com/file/d/{file_id}/view", True)


def _social(raw: str, host: str, path: str, query: dict[str, list[str]]) -> DetectedSource | None:
    """TikTok, Facebook, Twitch, Pinterest, X, Vimeo, Reddit and Dailymotion links: one video each
    (downloaded with yt-dlp when public downloads are on). None: not one of these hosts."""
    parts = [p for p in path.split("/") if p]

    def ok(platform: str, kind: str, ext_id: str, normalized: str) -> DetectedSource:
        return DetectedSource(raw, platform, kind, ext_id[:120], normalized, True)

    def bad(platform: str, error: str, hint: str) -> DetectedSource:
        return _invalid(raw, platform, error, hint)

    if host.endswith("tiktok.com"):
        if host.startswith(("vm.", "vt.")) and parts:
            return ok("tiktok", "short", f"s:{parts[0]}", f"https://{host}/{parts[0]}/")
        if parts[:1] == ["t"] and len(parts) > 1:
            return ok("tiktok", "short", f"s:{parts[1]}", f"https://www.tiktok.com/t/{parts[1]}/")
        if len(parts) >= 3 and parts[0].startswith("@") and parts[1] == "video" and parts[2].isdigit():
            return ok("tiktok", "short", parts[2], f"https://www.tiktok.com/{parts[0]}/video/{parts[2]}")
        return bad("tiktok", "This TikTok link is not a single video.", "Open the video, tap Share → Copy link, and paste it.")
    if host.endswith("facebook.com") or host == "fb.watch":
        if host == "fb.watch" and parts:
            return ok("facebook", "video", f"s:{parts[0]}", f"https://fb.watch/{parts[0]}/")
        video = (query.get("v") or [None])[0] if parts[:1] == ["watch"] else None
        if not video and "videos" in parts and parts.index("videos") + 1 < len(parts):
            video = parts[parts.index("videos") + 1]
        if not video and parts[:1] in (["reel"], ["reels"]) and len(parts) > 1:
            video = parts[1]
        if video and video.isdigit():
            return ok("facebook", "video", video, f"https://www.facebook.com/watch/?v={video}")
        return bad("facebook", "This Facebook link is not a single video or Reel.", "Open the video, use Share → Copy link.")
    if host.endswith("twitch.tv"):
        if host.startswith("clips.") and parts:
            return ok("twitch", "clip", f"clip:{parts[0]}", f"https://clips.twitch.tv/{parts[0]}")
        if parts[:1] == ["videos"] and len(parts) > 1 and parts[1].isdigit():
            return ok("twitch", "video", parts[1], f"https://www.twitch.tv/videos/{parts[1]}")
        if len(parts) >= 3 and parts[1] == "clip":
            return ok("twitch", "clip", f"clip:{parts[2]}", f"https://clips.twitch.tv/{parts[2]}")
        if len(parts) == 1:
            return bad("twitch", "This is a Twitch channel. Live streams can't be downloaded while they run.",
                       "When the stream ends, paste the link of its past broadcast (twitch.tv/videos/…) or a clip.")
        return bad("twitch", "This Twitch link is not a past broadcast or clip.", "Paste a twitch.tv/videos/… or clip link.")
    if host in ("kick.com", "www.kick.com"):
        clip = (query.get("clip") or [None])[0] or (parts[2] if len(parts) >= 3 and parts[1] == "clips" else None)
        if clip and re.fullmatch(r"clip_[\w-]+", clip) and parts:
            return ok("kick", "clip", clip, f"https://kick.com/{parts[0]}/clips/{clip}")
        if len(parts) >= 3 and parts[1] == "videos" and re.fullmatch(r"[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}", parts[2]):
            return ok("kick", "video", parts[2], f"https://kick.com/{parts[0]}/videos/{parts[2]}")
        return bad("kick", "This Kick link is not a past broadcast or clip.", "Open the channel's Videos or Clips, open one, and copy its link.")
    if host.endswith("pinterest.com") or host == "pin.it" or ".pinterest." in host:
        if host == "pin.it" and parts:
            return ok("pinterest", "pin", f"s:{parts[0]}", f"https://pin.it/{parts[0]}")
        if parts[:1] == ["pin"] and len(parts) > 1 and parts[1].isdigit():
            return ok("pinterest", "pin", parts[1], f"https://www.pinterest.com/pin/{parts[1]}/")
        return bad("pinterest", "This Pinterest link is not a single Pin.", "Open the video Pin and copy its link.")
    if host in ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"):
        if len(parts) >= 3 and parts[1] == "status" and parts[2].isdigit():
            return ok("x", "post", parts[2], f"https://x.com/{parts[0]}/status/{parts[2]}")
        return bad("x", "This X link is not a single post.", "Open the post with the video and copy its link.")
    if host.endswith("vimeo.com"):
        number = next((part for part in parts if part.isdigit()), None)
        if number:
            return ok("vimeo", "video", number, f"https://vimeo.com/{number}")
        return bad("vimeo", "This Vimeo link is not a single video.", "Copy the link of the video page.")
    if host.endswith("reddit.com") or host == "v.redd.it" or host == "redd.it":
        if host == "v.redd.it" and parts:
            return ok("reddit", "post", f"v:{parts[0]}", f"https://v.redd.it/{parts[0]}")
        if "comments" in parts and parts.index("comments") + 1 < len(parts):
            post = parts[parts.index("comments") + 1]
            return ok("reddit", "post", post, f"https://www.reddit.com/comments/{post}/")
        return bad("reddit", "This Reddit link is not a single post.", "Open the post with the video and copy its link.")
    if host.endswith("dailymotion.com") or host == "dai.ly":
        video = parts[0] if host == "dai.ly" and parts else (parts[1] if parts[:1] == ["video"] and len(parts) > 1 else None)
        if video:
            return ok("dailymotion", "video", video, f"https://www.dailymotion.com/video/{video}")
        return bad("dailymotion", "This Dailymotion link is not a single video.", "Copy the link of the video page.")
    return None


#: Platforms downloaded with yt-dlp only (no official API to fetch the media).
SOCIAL_SOURCES = ("tiktok", "facebook", "twitch", "pinterest", "x", "vimeo", "reddit", "dailymotion", "kick")


def detect(url: str) -> DetectedSource:
    raw = (url or "").strip()
    if not raw:
        return _invalid(raw, "unknown", "No link provided.")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", raw, re.IGNORECASE):
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
    except ValueError:
        return _invalid(raw, "unknown", "That link could not be read.")
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    if scheme in ("rtmp", "rtmps", "srt"):
        return _invalid(raw, "live_ingest", "Stream ingest addresses are configured in Connections → Live, not pasted as sources.")
    if scheme not in ("http", "https") or not host:
        return _invalid(raw, "unknown", "Only web links (http/https) are supported.")
    query = parse_qs(parts.query)
    if host in YT_HOSTS or host == "youtu.be":
        return _youtube(raw, host, parts.path, query)
    if host in IG_HOSTS or host == "instagr.am":
        return _instagram(raw, parts.path)
    if host in ("drive.google.com", "docs.google.com"):
        return _drive(raw, host, parts.path, query)
    if (found := _social(raw, host, parts.path, query)) is not None:
        return found
    path_lower = parts.path.lower()
    normalized = urlunsplit((scheme, parts.netloc.lower(), parts.path, parts.query, ""))
    digest = hashlib.sha256(normalized.encode()).hexdigest()[:32]
    if path_lower.endswith(".m3u8"):
        return DetectedSource(raw, "direct", "stream", digest, normalized, True)
    if path_lower.endswith(MEDIA_EXT):
        return DetectedSource(raw, "direct", "file", digest, normalized, True)
    return DetectedSource(raw, "direct", "unknown", digest, normalized, True,
                          hint="I'll check whether this link points to a media file you can share with me.")
