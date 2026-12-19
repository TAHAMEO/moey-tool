"""Stock B-roll from Pexels (0.7.50): footage found on the internet for what is said.

With the owner's free Pexels API key (pexels.com/api), the key words of a clip are searched in
Pexels' video library and the best portrait (or landscape) clips are downloaded once into a cache;
they join the B-roll the clip can cut away to, matched to the lines like the owner's own B-roll.
Pexels' licence allows free use in videos without attribution (pexels.com/license); each clip's
Pexels page and author are kept with it all the same.

Downloads go through the SSRF-safe downloader (size, type and host limits).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import httpx

from ..media import textutils as tu
from .broll import LibraryClip

log = logging.getLogger(__name__)
API = "https://api.pexels.com/videos/search"
VIDEO_HOSTS = {"videos.pexels.com", "player.vimeo.com", "vod-progressive.akamaized.net"}


class PexelsSource:
    """A ``visual.broll.StockSource`` backed by the Pexels video API."""

    def __init__(self, api_key: str, cache_dir: Path, *, orientation: str = "portrait",
                 client: httpx.Client | None = None, download=None):
        self.key, self.cache, self.orientation = api_key, cache_dir, orientation
        self.client = client or httpx.Client(timeout=20.0, trust_env=True)
        self._download = download

    def search(self, query: str, *, limit: int = 3) -> list[LibraryClip]:
        resp = self.client.get(API, params={"query": query, "orientation": self.orientation, "size": "medium",
                                            "per_page": max(1, min(10, limit * 2))},
                               headers={"Authorization": self.key})
        resp.raise_for_status()
        clips: list[LibraryClip] = []
        for video in resp.json().get("videos", []):
            pick = _best_file(video.get("video_files") or [], self.orientation)
            if pick is None or not (4 <= float(video.get("duration") or 0) <= 40):
                continue
            path = self._fetch(video, pick)
            if path is None:
                continue
            author = (video.get("user") or {}).get("name") or ""
            clips.append(LibraryClip(id=f"pexels:{video['id']}", title=query,
                                     tags=[*tu.content_words(query), "pexels", f"by {author}".strip()],
                                     path=str(path), duration=float(video.get("duration") or 0)))
            if len(clips) >= limit:
                break
        return clips

    def _fetch(self, video: dict, file: dict) -> Path | None:
        dest = self.cache / f"pexels-{video['id']}-{file.get('id', 'f')}.mp4"
        if dest.exists() and dest.stat().st_size > 0:
            return dest
        try:
            if self._download is not None:
                self._download(file["link"], dest)
            else:
                from ..security.ssrf import safe_download

                safe_download(file["link"], dest, max_bytes=200 * 1024 * 1024, timeout_s=180,
                              allowed_redirect_hosts=VIDEO_HOSTS)
            meta = {"source": "pexels", "page": video.get("url"), "author": (video.get("user") or {}).get("name"),
                    "licence": "Pexels License (free to use, no attribution required)"}
            dest.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")
            return dest
        except Exception as exc:  # noqa: BLE001 - one clip failing to download is not a failed render
            log.warning("Pexels clip %s could not be downloaded: %s", video.get("id"), exc)
            return None


def _best_file(files: list[dict], orientation: str) -> dict | None:
    """The file nearest 1080 px on its short side (enough for 1080x1920, small to download)."""
    good = [f for f in files if f.get("file_type") == "video/mp4" and f.get("width") and f.get("height")
            and ((f["height"] >= f["width"]) == (orientation == "portrait"))]
    if not good:
        good = [f for f in files if f.get("file_type") == "video/mp4" and f.get("width") and f.get("height")]
    if not good:
        return None
    return min(good, key=lambda f: abs(min(f["width"], f["height"]) - 1080))


def queries(text: str, *, most: int = 3) -> list[str]:
    """What to search for: the clip's strongest concrete key words (things that can be filmed)."""
    words = [w for w in tu.keywords(text, top_k=12) if len(w) > 3 and w not in tu.STOPWORDS]
    return words[:most]


def fetch_for_clip(text: str, api_key: str, cache_dir: Path, *, orientation: str = "portrait",
                   per_query: int = 2, source: PexelsSource | None = None) -> list[LibraryClip]:
    src = source or PexelsSource(api_key, cache_dir, orientation=orientation)
    found: list[LibraryClip] = []
    for q in queries(text):
        try:
            found += src.search(q, limit=per_query)
        except Exception as exc:  # noqa: BLE001 - stock B-roll is optional; the clip is made without it
            log.warning("Pexels search %r failed: %s", q, exc)
    return found
