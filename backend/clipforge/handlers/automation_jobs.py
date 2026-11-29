"""Full automation runs (scheduled every ``automation.run_every_hours``, or "Run now")."""

from __future__ import annotations

import uuid

from ..jobs.registry import JobContext, handler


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
