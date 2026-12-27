"""0.10.0: is this clip original enough? How much of it is the owner's own work, before it is posted.

YouTube has shown Shorts that only cut up somebody else's video to fewer people since 1 October 2026, and Instagram does the same with
accounts that mostly repost. As it was reported then: captions, a crop, a border, a template or a computer's voice reading along don't
make a video yours; an opinion, a reaction, an explanation or a real new edit does. A permission helps against a copyright claim, not here.

So this counts only what a viewer gets here and not in the original: the owner's voice, the owner's pictures, a new order. It is a
reading of public rules, not the platform's own test, and says so."""

from __future__ import annotations

import itertools
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Clip, MediaAsset, Project, Render, Source, StudioProject

#: from here on a clip has a real part of its own; below ``SOME`` it is somebody else's video with captions
ENOUGH, SOME = 35, 15
NOTE = "Our reading of the platforms' public rules, not their own test."


def whose(project: Project, source: Source | None) -> str:
    """"yours", "others" or "file" (an uploaded file: the owner knows best, counted as theirs)."""
    request = project.request or {}
    if isinstance(request.get("mine"), bool):
        return "yours" if request["mine"] else "others"
    rights = (request.get("automation") or {}).get("rights")
    if rights:
        return "yours" if rights == "owned" else "others"
    if source is not None and (source.access_detail or {}).get("owned"):
        return "yours"
    if source is None or source.platform in ("upload", "live_ingest", "gdrive"):
        return "file"
    return "others"


def _covered(spans: list[tuple[float, float]], total: float) -> float:
    """The share of ``total`` seconds that the spans cover together."""
    done, last = 0.0, 0.0
    for a, b in sorted(spans):
        a, b = max(a, last), min(b, total)
        if b > a:
            done += b - a
            last = b
    return done / max(0.1, total)


def _by_hand(db: Session, clip: Clip, render: Render | None) -> dict[str, float]:
    """What the owner put in with the editor, as shares of the clip: only of the version that is the clip now."""
    studio_id = ((render.edit_decisions or {}).get("by_hand") or {}).get("studio_id") if render is not None else None
    row = db.get(StudioProject, uuid.UUID(studio_id)) if studio_id else None
    if row is None:
        return {}
    from ..studio import document

    doc = document.clean(row.doc)
    total = document.duration(doc)
    ours = {str(r) for r in db.execute(select(Render.video_asset_id).where(Render.clip_id == clip.id)).scalars()}
    voice, pictures = [], []
    for track in doc["tracks"]:
        for item in track["items"]:
            asset = str(item.get("asset") or "")
            if not asset or asset in ours or ":" in asset or item.get("hidden") or track.get("hidden"):
                continue
            span = (float(item["start"]), float(item["start"]) + float(item["duration"]))
            if item["type"] == "audio":
                file = db.get(MediaAsset, uuid.UUID(asset))
                if str((file.info or {}).get("filename") if file else "").startswith("My voice"):
                    voice.append(span)
            elif item["type"] in ("video", "image"):
                file = db.get(MediaAsset, uuid.UUID(asset))
                if file is not None and file.kind == "upload":
                    pictures.append(span)
    return {"voice": _covered(voice, total), "pictures": _covered(pictures, total)}


def check(db: Session, clip: Clip, project: Project, source: Source | None, render: Render | None = None) -> dict[str, Any]:
    """``{"whose", "level": "yours"|"enough"|"some"|"little", "points", "has": […], "add": […], "note"}``"""
    owner = whose(project, source)
    if owner != "others":
        return {"whose": owner, "level": "yours", "points": 100, "has": [], "add": [], "note": NOTE}
    has: list[str] = []
    points = 0.0
    hand = _by_hand(db, clip, render)
    if hand.get("voice", 0) > 0.03:
        points += min(55.0, 140 * hand["voice"])
        has.append(f"Your own voice in {round(100 * hand['voice'])} % of it")
    if hand.get("pictures", 0) > 0.03:
        points += min(40.0, 80 * hand["pictures"])
        has.append(f"Pictures or video you added in {round(100 * hand['pictures'])} % of it")
    speech = ((clip.features or {}).get("adjust") or {}).get("speech") or {}
    if speech.get("mode") == "over" and len(str(speech.get("text") or "").split()) >= 20:
        points += 14
        has.append("Your text, read by a computer voice (counts a little)")
    elif speech.get("mode") == "dub":
        points += 8
        has.append("Another language (counts a little)")
    pieces = [s for s in ((clip.editorial or {}).get("segments") or []) if isinstance(s, dict)]
    apart = sum(b.get("start_s", 0) < a.get("end_s", 0) - 0.5 or b.get("start_s", 0) > a.get("end_s", 0) + 8 for a, b in itertools.pairwise(pieces))
    if apart >= 2:
        points += min(16, 6 * apart)
        has.append(f"Put together anew from {apart + 1} places of the video")
    points = round(min(100.0, points))
    level = "enough" if points >= ENOUGH else "some" if points >= SOME else "little"
    add: list[dict[str, str]] = []
    if level != "enough":
        if hand.get("voice", 0) < 0.25:
            add.append({"key": "voice", "text": "Say what you think about it: ten seconds of your own voice over the clip count most."})
        if hand.get("pictures", 0) < 0.3:
            add.append({"key": "pictures", "text": "Show yourself or your own pictures: a reaction, a proof, an example."})
        if apart < 2:
            add.append({"key": "order", "text": "Compare: put two or three moments of the video against each other and say why."})
    return {"whose": owner, "level": level, "points": points, "has": has, "add": add, "note": NOTE}
