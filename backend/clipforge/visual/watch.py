"""Watching the clip the way a person would (0.8.4): a few of its pictures go to a connected AI model that can see,
and what it says steers the edit where the owner left the choice on Auto.

The rest of CLIPFORGE already measures the picture (faces, movement, cuts, brightness). That tells how much
happens, not WHAT happens: a funeral and a wedding measure alike. Without a model that can see, the measurements
decide alone, as before. Only small pictures of the clip itself are sent, and only to the model the owner connected.
"""

from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from ..security.untrusted import GUARD_INSTRUCTION, fence

log = logging.getLogger(__name__)
PICTURES = 6


class Seen(BaseModel):
    what: str = Field("", max_length=400)            # what the clip shows, in one or two sentences
    mood: Literal["calm", "warm", "funny", "exciting", "dramatic", "sad", "serious", "neutral"] = "neutral"
    main: Literal["speaker", "scenery", "screen", "still", "mixed"] = "speaker"  # what carries the picture
    busy: bool = False                               # so much to see that nothing should be drawn over it


def pictures(video: Path, start: float, end: float, count: int = PICTURES, side: int = 512) -> list:
    """``count`` small JPEGs spread over the clip."""
    from PIL import Image

    from ..media import ffmpeg_tools
    from ..providers.base import ImagePart

    out = []
    for n in range(count):
        at = start + (end - start) * (n + 0.5) / count
        frame = next(iter(ffmpeg_tools.sample_frames(video, fps=2, width=side, start_s=at, end_s=min(end, at + 0.9))), None)
        if frame is not None:
            data = io.BytesIO()
            Image.fromarray(frame[1]).save(data, "JPEG", quality=80)
            out.append(ImagePart(data.getvalue()))
    return out


def look(video: Path, start: float, end: float, said: str, *, job_id=None, project_id=None) -> Seen | None:
    """What the clip shows, or None when no connected model can see (or it failed: the edit goes on without)."""
    from ..db.base import session_scope
    from ..providers.base import ChatMessage, NoProviderAvailable
    from ..providers.hub import TaskSpec, hub

    task = TaskSpec("watch_clip", quality=2, needs_vision=True, needs_json=True, temperature=0.1, max_tokens=350, timeout_s=120,
                    max_providers=1, cache_ttl_s=30 * 24 * 3600, job_id=job_id, project_id=project_id)
    try:
        with session_scope() as db:
            if not hub.candidates(db, task, 2000)[0]:
                return None
        shown = pictures(video, start, end)
        if len(shown) < 2:
            return None
        seen, _ = hub.complete_json(task, [
            ChatMessage("system", "You are a video editor watching a short clip before you edit it. You get pictures of it in order, and "
                                  "what is said. Say plainly what it shows; its mood; what carries the picture; and whether it is so full "
                                  f"that nothing should be drawn over it. Never guess who a person is. Return JSON only. {GUARD_INSTRUCTION}"),
            ChatMessage("user", fence("said", said or "(nobody speaks)", 2500), images=shown)], Seen)
        return seen
    except NoProviderAvailable:
        return None
    except Exception as exc:  # noqa: BLE001 - looking is a help, never a reason to fail
        log.warning("Watching the clip failed: %s", exc)
        return None


class _Fits(BaseModel):
    number: int
    fits: int = Field(0, ge=0, le=10)
    what: str = Field("", max_length=120)


class _Found(BaseModel):
    parts: list[_Fits] = Field(default_factory=list, max_length=40)


def find(video: Path, spans: list[tuple[float, float]], wanted: str, *, job_id=None, project_id=None) -> dict[int, tuple[int, str]] | None:
    """Which stretches of a video show ``wanted`` ("the car scene"): number -> (0 to 10, what is seen there). None when no
    connected model can see, or it failed. Every stretch goes as one strip of three small pictures."""
    from PIL import Image

    from ..db.base import session_scope
    from ..providers.base import ChatMessage, ImagePart
    from ..providers.hub import TaskSpec, hub

    task = TaskSpec("find_scene", quality=2, needs_vision=True, needs_json=True, temperature=0.0, max_tokens=60 + 45 * len(spans), timeout_s=180,
                    max_providers=1, cache_ttl_s=30 * 24 * 3600, job_id=job_id, project_id=project_id)
    try:
        with session_scope() as db:
            if not hub.candidates(db, task, 300 * len(spans) + 500)[0]:
                return None
        strips = []
        for start, end in spans:
            shots = [Image.open(io.BytesIO(p.data)) for p in pictures(video, start, end, count=3, side=320)]
            if not shots:
                return None
            strip = Image.new("RGB", (sum(s.width for s in shots), shots[0].height))
            x = 0
            for shot in shots:
                strip.paste(shot, (x, 0))
                x += shot.width
            data = io.BytesIO()
            strip.save(data, "JPEG", quality=78)
            strips.append(ImagePart(data.getvalue()))
        found, _ = hub.complete_json(task, [
            ChatMessage("system", f"You get {len(strips)} numbered picture strips, in order from 1. Each shows one part of a video. The owner looks for a "
                                  "certain scene, named in English, Hindi, Urdu or Hinglish. For every strip say from 0 (not at all) to 10 (exactly) how well it "
                                  "shows that scene, and in a few words what is seen. Judge only by what is visible. Never guess who a person is. "
                                  f"Return JSON only. {GUARD_INSTRUCTION}"),
            ChatMessage("user", fence("scene wanted", wanted, 200), images=strips)], _Found)
    except Exception as exc:  # noqa: BLE001 - then the liveliest parts are used, and the owner is told
        log.warning("Looking for a scene failed: %s", exc)
        return None
    return {p.number - 1: (p.fits, p.what.strip()) for p in found.parts if 1 <= p.number <= len(spans)} or None


def steer(decisions: dict, seen: Seen) -> list[str]:
    """Change the planned edit by what was seen; returns what was changed, for the owner."""
    notes = [f"seen: {seen.what.strip()}"] if seen.what.strip() else []
    if seen.mood in ("sad", "serious"):
        decisions.update(scenes_calm=True, animations=False, explainer_cards=False, no_jokes=True)
        notes.append(f"feeling: it looks {seen.mood}; nothing playful is drawn, no memes")
    elif seen.mood == "dramatic":
        decisions["no_jokes"] = True
    if seen.busy or seen.main == "scenery":
        decisions.update(scenes="off", animations=False)
        notes.append("picture: there is a lot to see; no scenes or drawings over it")
    elif seen.main == "still" and decisions.get("scenes") != "off":
        decisions["scenes"] = "busy"
        notes.append("picture: little happens on screen; animated scenes carry the clip")
    return notes
