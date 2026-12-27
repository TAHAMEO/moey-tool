"""Full automation runs (scheduled every ``automation.run_every_hours``, or "Run now")."""

from __future__ import annotations

import uuid

from ..jobs.registry import JobContext, PermanentError, handler


@handler("automation.run", queue="default", needs_secrets=True)
def automation_run(ctx: JobContext) -> dict:
    from .. import automation

    ctx.progress(0.05, label="Looking for trends", stage="automation")
    user = ctx.payload.get("user_id")
    result = automation.run(trigger=ctx.payload.get("trigger", "schedule"), user_id=uuid.UUID(user) if user else None)
    if result.get("status") == "skipped":
        return {"_label": "Not due", **result}
    if result.get("status") == "failed":
        return {"_label": "Failed", **result}
    started = len(result.get("projects") or [])
    return {"_label": f"Started {started} video(s)" if started else "Nothing new to make", "run_id": result.get("run_id"),
            "projects": result.get("projects"), "topics": [t["name"] for t in result.get("topics", [])[:5]]}


@handler("automation.own_channel", queue="default", needs_secrets=True)
def own_channel(ctx: JobContext) -> dict:
    """0.9.0: new videos on the owner's own channel become clips by themselves."""
    from .. import automation

    ctx.progress(0.1, label="Looking for your new videos", stage="automation")
    user = ctx.payload.get("user_id")
    result = automation.own_channel(user_id=uuid.UUID(user) if user else None)
    if result["status"] == "failed":
        raise PermanentError(result["error"], code="own_channel", label="Your channel could not be read")
    return result


@handler("channels.look", queue="default")
def look_at_channels(ctx: JobContext) -> dict:
    """0.9.0: which videos of other channels did far better than usual, and what they share."""
    from ..services import channels

    report = channels.look(list(ctx.payload.get("links") or []), progress=lambda f, what: ctx.progress(f, label=what, stage="channels"))
    return {"strong": sum(len(report[t]["strong"]) for t in ("videos", "shorts"))}
