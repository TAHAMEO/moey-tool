"""Where a clip can be posted. The first four can be connected directly or through Zernio; the last three (0.9.0) only through Zernio."""

from __future__ import annotations

from typing import Literal

Platform = Literal["youtube", "instagram", "tiktok", "facebook", "linkedin", "threads", "bluesky"]
MAIN = ("youtube", "instagram", "tiktok", "facebook")
VIA_ONLY = ("linkedin", "threads", "bluesky")
PUBLISH = (*MAIN, *VIA_ONLY)
#: the longest text under a post
TEXT_MAX = {"youtube": 5000, "instagram": 2200, "tiktok": 2200, "facebook": 2200, "linkedin": 3000, "threads": 500, "bluesky": 300}


def fit_text(text: str, most: int) -> str:
    """Shortened at a word, with "…"; the hashtags at the end stay when they fit."""
    text = (text or "").strip()
    if len(text) <= most:
        return text
    body, _, tags = text.rpartition("\n\n")
    if body and tags.startswith("#") and len(tags) < most // 2:
        return f"{fit_text(body, most - len(tags) - 2)}\n\n{tags}"
    return text[:most - 1].rsplit(" ", 1)[0].rstrip(" ,.;:-") + "…"
