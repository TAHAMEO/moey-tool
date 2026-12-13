"""In-app updates (0.8): the daily look for a newer CLIPFORGE and yt-dlp, and updating yt-dlp.

The update runs in the media worker, like every download: the new yt-dlp is checked in a separate
Python there, and that worker holds no keys or passwords (services/updates.py)."""

from __future__ import annotations

from ..db.base import session_scope
from ..jobs.registry import JobContext, PermanentError, handler
from ..services import app_settings, updates


@handler("tools.check_updates", queue="default")
def check_updates(ctx: JobContext) -> dict:
    with session_scope() as db:
        enabled = app_settings.get_section(db, "updates").check_for_updates
    if not enabled:
        return {"_label": "Not checked (switched off)"}
    state = updates.check()
    app = state.get("app") or {}
    return {"_label": "Checked", "app": app.get("latest"), "downloader": (state.get("downloader") or {}).get("latest")}


@handler(updates.UPDATE_JOB, queue="media", parallel=True)  # a 3 MB download: never waits behind a render
def update_downloader(ctx: JobContext) -> dict:
    ctx.progress(0.02, label="Updating the downloader", stage="update")

    def report(fraction: float, label: str) -> None:
        ctx.check()  # Stop pressed: stops here
        ctx.progress(fraction, label=label)

    try:
        result = updates.update_downloader(on_progress=report, should_stop=ctx.stopping)
    except updates.UpdateError as exc:
        if exc.code == "stopped":
            ctx.check()
        raise PermanentError(str(exc), code=f"update_{exc.code}", label="Downloader not updated") from exc
    if not result.get("changed"):
        return {**result, "_label": f"Already the newest yt-dlp ({result['in_use']})"}
    return {**result, "_label": f"yt-dlp {result['in_use']} is ready"}
