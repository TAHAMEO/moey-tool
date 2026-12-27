"""Correcting what a video's captions say (0.9.0): one word, everywhere it is said, and remembered for the next video."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Clip, OutputPackage, Source
from ..media import wordcare
from . import app_settings

#: Below this the speech model was guessing.
UNSURE = 0.5
#: Posts that are out are never changed.
_OUT = ("published", "in_inbox", "publishing")


class WordError(ValueError):
    def __init__(self, message: str, *, code: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


def view(source_id: uuid.UUID) -> dict:
    """The words for the editor: [start, end, text], and which ones were corrected or guessed."""
    from ..handlers.media_jobs import load_words

    words = load_words(source_id)
    return {"words": [[round(w["start"], 2), round(w["end"], 2), w["text"]] for w in words],
            "fixed": [i for i, w in enumerate(words) if w.get("fixed")],
            "unsure": [i for i, w in enumerate(words) if not w.get("fixed") and float(w.get("conf", 1.0)) < UNSURE and any(c.isalnum() for c in w["text"])]}


def spans(clip: Clip) -> list[tuple[float, float]]:
    """The stretches of the source a clip shows."""
    segments = (clip.editorial or {}).get("segments") or []
    return [(float(s["start_s"]), float(s["end_s"])) for s in segments] or [(clip.start_s, clip.end_s)]


def shows(clip: Clip, at: float) -> bool:
    return any(a - 0.05 <= at < b for a, b in spans(clip))


def correct(db: Session, source: Source, changes: list[dict], *, everywhere: bool = False, remember: bool = False,
            user_id: uuid.UUID | None = None) -> dict:
    """``changes``: {"at": when the word starts, "now": its right spelling ("" = not in the captions, None = as it was
    heard again)}. Returns how many words changed and which clips say them."""
    from ..handlers.media_jobs import load_words

    db.flush()
    words = load_words(source.id, clean="off", fixes=list(source.word_fixes or []))
    if not words:
        raise WordError("This video has no transcript yet.", code="no_transcript", status=409)
    fixes = {round(float(f["at"]), 2): dict(f) for f in source.word_fixes or []}
    touched: list[tuple[float, str, str]] = []
    learnt: list[dict] = []
    for change in changes:
        at = float(change["at"])
        i = min(range(len(words)), key=lambda k: abs(words[k]["start"] - at))
        if abs(words[i]["start"] - at) > 0.12:
            raise WordError("That word isn't there any more. Open the words again.", code="moved", status=409)
        now = change.get("now")
        shown = words[i]["text"]
        same = wordcare.same_words(words, shown) if everywhere and now is not None else [i]
        for k in same:
            w = words[k]
            spot, heard = round(float(w["start"]), 2), str(w.get("heard") or w["text"])
            if now is None:
                fixes.pop(next((s for s in fixes if abs(s - spot) <= 0.06), spot), None)
                touched.append((w["start"], w["text"], heard))
                continue
            text = " ".join(str(now).split())[:80]
            text = wordcare.with_edges(w["text"], text) if text else ""
            for old in [s for s in fixes if abs(s - spot) <= 0.06]:
                fixes.pop(old)
            fixes[spot] = {"at": spot, "was": heard, "now": text}
            touched.append((w["start"], w["text"], text))
        name = wordcare.core(str(now or ""))[1]
        if remember and name:
            was = wordcare.core(shown)[1]
            safe = was and wordcare.key(was) != wordcare.key(name) and not wordcare.is_common(was)
            learnt.append({"word": name, "heard": [was] if safe else []})
    source.word_fixes = [fixes[k] for k in sorted(fixes)]
    if learnt:
        cfg = app_settings.get_section(db, "words")
        app_settings.update_section(db, "words", {"names": [*cfg.names, *learnt]}, user_id=user_id)
    db.flush()
    clips = follow(db, source, touched)
    return {"changed": len(touched), "clips": [str(c.id) for c in clips], "remembered": [x["word"] for x in learnt]}


def follow(db: Session, source: Source, touched: list[tuple[float, str, str]]) -> list[Clip]:
    """The clips that say a changed word: their text, title and the posts that aren't out yet follow."""
    from ..handlers.media_jobs import load_words

    after = load_words(source.id, fixes=list(source.word_fixes or []), names=app_settings.get_section(db, "words").names)
    out = []
    for clip in db.execute(select(Clip).where(Clip.source_id == source.id).order_by(Clip.rank)).scalars():
        mine = [(was, now) for at, was, now in touched if shows(clip, at)]
        if not mine:
            continue
        out.append(clip)
        parts = spans(clip)
        said = [" ".join(w["text"] for w in after if a <= (w["start"] + w["end"]) / 2 < b) for a, b in parts]
        if any(said):
            clip.transcript_text = " ".join(said).strip()
        editorial = clip.editorial
        if editorial and editorial.get("segments"):
            clip.editorial = {**editorial, "segments": [{**s, "text": t} for s, t in zip(editorial["segments"], said, strict=True)]}
        pairs = [(was, now) for was, now in dict.fromkeys(mine) if wordcare.core(now)[1]]
        for was, now in pairs:
            clip.title = wordcare.replace_in_text(clip.title or "", was, now)[:300]
            clip.hook = wordcare.replace_in_text(clip.hook or "", was, now)
        for package in db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id)).scalars():
            if package.status in _OUT:
                continue
            for was, now in pairs:
                package.title = wordcare.replace_in_text(package.title or "", was, now)[:100]
                package.description = wordcare.replace_in_text(package.description or "", was, now)[:5000]
                package.caption = wordcare.replace_in_text(package.caption or "", was, now)[:2200]
    db.flush()
    return out
