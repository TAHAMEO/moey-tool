"""0.10.0: the slow work of the editor: finished videos, small copies to play while editing, words for captions."""

from __future__ import annotations

import time
import uuid

from ..jobs.registry import Cancelled, JobContext, PermanentError, handler
from ..services import editor


def _steady(ctx: JobContext):
    last = {"t": 0.0}

    def progress(share: float, label: str) -> None:
        if time.monotonic() - last["t"] > 0.7 or share >= 1:
            last["t"] = time.monotonic()
            ctx.progress(share, label=label, stage="editor")
    return progress


@handler("editor.export", queue="default")
def export(ctx: JobContext) -> dict:
    from ..studio.compose import Missing
    from ..studio.export import Stopped

    p = ctx.payload
    try:
        return editor.export_video(uuid.UUID(p["studio_id"]), quality=str(p.get("quality") or "good"), start=float(p.get("start") or 0), end=float(p["end"]) if p.get("end") else None,
                                   kind=str(p.get("format") or "mp4"), short=int(p.get("short") or 0), fps=int(p.get("fps") or 0),
                                   progress=_steady(ctx), stop=ctx.cancelled)
    except Stopped as exc:
        ctx.check()
        raise Cancelled() from exc
    except (Missing, ValueError) as exc:
        raise PermanentError(str(exc), code="editor", label="Not exported") from exc


@handler("editor.proxy", queue="default", parallel=True)
def proxy(ctx: JobContext) -> dict:
    ctx.progress(0.0, label="Making a light copy to edit with", stage="editor")
    path = editor.make_proxy(ctx.payload["asset_id"], stop=ctx.cancelled, progress=_steady(ctx))
    ctx.check()
    return {"ready": path is not None}


@handler("editor.words", queue="default")
def words(ctx: JobContext) -> dict:
    """What is said in a video or sound file, word by word."""
    from . import media_jobs

    ctx.progress(0.02, label="Listening", stage="editor")
    try:
        found = editor.hear(ctx.payload["asset_id"], str(ctx.payload.get("language") or "auto"), start=float(ctx.payload.get("start") or 0), end=float(ctx.payload.get("end") or 0) or None,
                            fetch=lambda lang, exc: media_jobs._download_speech_model(ctx, lang, exc), progress=_steady(ctx), check=ctx.check)
    except editor.EditorError as exc:
        raise PermanentError(str(exc), code=exc.code, label="No words") from exc
    return {"words": found}


@handler("editor.thumbnail", queue="default", parallel=True)
def thumbnail(ctx: JobContext) -> dict:
    from ..services import covers

    ctx.progress(0.2, label="Choosing the best picture", stage="editor")
    p = ctx.payload
    try:
        return covers.make(uuid.UUID(p["clip_id"]), design=str(p.get("design") or ""), headline=str(p.get("headline") or ""), choice=int(p.get("choice") or 0), by_hand=bool(p.get("by_hand")))
    except covers.CoverError as exc:
        raise PermanentError(str(exc), code="thumbnail", label="No thumbnail") from exc


@handler("editor.smart", queue="default", parallel=True)
def smart(ctx: JobContext) -> dict:
    """0.11.0: one click: cut out, take away, larger, voice and music apart, follow the faces… (services/editor_smart.py)"""
    from ..media.models import ModelUnavailable
    from ..services import editor_smart
    from ..studio.compose import Missing

    ctx.progress(0.01, label="Starting", stage="editor")
    p = dict(ctx.payload)
    work = editor_smart.JOBS.get(str(p.pop("what", "")))
    if work is None:
        raise PermanentError("There is no such tool.", code="editor", label="Not done")
    try:
        return work(editor_smart.Ctx(_steady(ctx), ctx.check), **p)
    except (editor.EditorError, Missing) as exc:
        raise PermanentError(str(exc), code=getattr(exc, "code", "missing"), label="Not done") from exc
    except ModelUnavailable as exc:
        raise PermanentError("This tool has to be downloaded once and that didn't work. Check the internet connection and try again.", code="download", label="Not done") from exc
