"""Background refinement of memories with an LLM (see clipforge.memory.tasks)."""

from __future__ import annotations

from ..jobs.registry import JobContext, RetryableError, handler
from ..memory.service import get_memory


@handler("memory.refine", queue="default", needs_secrets=True)
def refine_memory(ctx: JobContext) -> dict:
    from mem0.exceptions import LLMError

    p = ctx.payload
    try:
        events = get_memory().refine(p["text"], verbatim_id=p["verbatim_id"], user_id=p["user_id"],
                                     category=p.get("category", "fact"))
    except LLMError as exc:  # model busy, timed out or unavailable: the verbatim memory stays; try later
        raise RetryableError(f"Memory refinement postponed: {exc}") from exc
    return {"events": [{"event": e.get("event"), "memory": (e.get("memory") or "")[:200]} for e in events]}


@handler("learning.habits_memory", queue="default")
def remember_habits(ctx: JobContext) -> dict:
    """Mirror what CLIPFORGE learned about how the owner works into memory (learning/habits.py)."""
    from sqlalchemy import select

    from ..db.base import session_scope
    from ..db.models import User
    from ..learning import habits

    with session_scope() as db:
        owner = db.execute(select(User).where(User.role == "owner").order_by(User.created_at).limit(1)).scalar_one_or_none()
        if owner is None:
            return {"skipped": "no owner yet"}
        return habits.sync_memory(db, str(owner.id))
