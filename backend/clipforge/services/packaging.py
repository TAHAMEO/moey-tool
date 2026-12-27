"""The last words of a post (0.9.0): which part it is, the link to the whole video, the client's own ending, and that it was paid for."""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from ..db.models import Clip, OutputPackage, Project, Source
from ..media.metadata import YT_DESCRIPTION_MAX
from ..platforms.names import TEXT_MAX, fit_text
from . import adverts, brands

FULL = {"hi": "पूरा वीडियो", "ur": "پوری ویڈیو"}


def _text_field(package: OutputPackage) -> tuple[str, int]:
    return ("description", YT_DESCRIPTION_MAX) if package.platform == "youtube" else ("caption", TEXT_MAX.get(package.platform, 2200))


def _add(package: OutputPackage, line: str) -> None:
    """``line`` under the text, once; the text is shortened when both don't fit."""
    name, most = _text_field(package)
    text = getattr(package, name) or ""
    if not line or line in text:
        return
    room = most - len(line) - 2
    setattr(package, name, f"{fit_text(text, room) if room > 20 else ''}\n\n{line}".strip()[:most])


def part_title(title: str, label: str, most: int = 100) -> str:
    """"How I lost it all (Part 2 of 5)": the label always fits, the title gives way."""
    if not label or label.lower() in title.lower():
        return title
    tag = " #shorts" if title.lower().endswith("#shorts") else ""
    bare = title[:len(title) - len(tag)].rstrip() if tag else title.rstrip()
    ending = f" ({label})"
    room = most - len(ending) - len(tag)
    if len(bare) > room:
        bare = re.sub(r"\s+\S*$", "", bare[:room - 1]).rstrip(" ,;:-–—") + "…"
    return f"{bare}{ending}{tag}"


def _whole(db: Session, project: Project, clip: Clip, package: OutputPackage) -> None:
    """The whole recording is a video of its own: no "#shorts", and chapters where the parts are after the cuts."""
    from ..db.models import Render
    from ..editorial.service import load_chapters
    from . import longvideo

    package.title = re.sub(r"\s*#shorts\b", "", package.title or "", flags=re.IGNORECASE)
    if package.platform != "youtube":
        return
    render = db.get(Render, package.render_id) if package.render_id else None
    keep = [(float(a), float(b)) for a, b in ((render.edit_decisions or {}).get("kept_intervals") or [])] if render is not None else []
    if not keep or not clip.source_id:
        return
    out, at = [], 0.0
    chapters = load_chapters(clip.source_id)
    for a, b in keep:
        out += [{**c, "start_s": at + max(0.0, float(c["start_s"]) - a)} for c in chapters if a - 1.0 <= float(c["start_s"]) < b]
        at += b - a
    lines = longvideo.chapter_lines(out, at)
    if lines and lines[0] not in (package.description or ""):
        package.description = f"{(package.description or '').strip()}\n\n" + "\n".join(lines)
        package.description = re.sub(r"\s*#shorts\b", "", package.description, flags=re.IGNORECASE)[:YT_DESCRIPTION_MAX].strip()


def finish(db: Session, project: Project, clip: Clip, package: OutputPackage) -> None:
    """Safe to call again: nothing is added twice."""
    result = (clip.features or {}).get("result") or {}
    label = str(((clip.features or {}).get("adjust") or {}).get("label") or "") if result.get("kind") == "part" else ""
    if label:
        if package.title:
            package.title = part_title(package.title, label)
        if package.platform not in ("youtube",) and package.caption and label.lower() not in package.caption.lower():
            first, _, rest = package.caption.partition("\n")
            package.caption = (part_title(first, label, 150) + ("\n" + rest if rest else ""))[:_text_field(package)[1]]
    if result.get("kind") == "whole":
        _whole(db, project, clip, package)
    source = db.get(Source, project.source_id) if project.source_id else None
    owned = source is not None and bool((source.access_detail or {}).get("owned"))
    if owned and source.normalized_url and package.platform in ("youtube", "facebook"):
        language = ((project.request or {}).get("languages") or ["en"])[0][:2]
        _add(package, f"{FULL.get(language, 'Full video')}: {source.normalized_url}")
    kit = brands.of(db, project, clip)
    if kit is not None and kit.post_ending.strip():
        _add(package, kit.post_ending.strip())
    if adverts.paid(clip, project) and not re.search(r"(?i)#ad\b|#sponsored\b|paid (partnership|promotion)", getattr(package, _text_field(package)[0]) or ""):
        _add(package, "#ad")
    if package.account_id is None:
        decided, account = brands.account(db, package)
        if decided and account is not None:
            package.account_id = account
