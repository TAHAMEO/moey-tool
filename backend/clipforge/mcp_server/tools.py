"""The tools Claude sees. Each acts as one CLIPFORGE user, through the same code the web app uses.

Read tools answer from the database. ``ask_clipforge`` and ``make_clips`` go through the Brain (the
same as typing in Brain Chat), so roles, approval-before-publishing and spending limits apply.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

#: The most text one answer carries (Claude reads it all; long lists are cut, and say so).
MAX_TEXT = 24_000
CONVERSATION_TITLE = "Claude (MCP)"


class ToolError(Exception):
    """Bad arguments: answered as a JSON-RPC error."""


class ToolFailed(Exception):
    """The tool ran but couldn't do it: answered as a tool result with isError, for Claude to read."""


@dataclass
class Tool:
    name: str
    title: str
    description: str
    run: Callable[[dict, Any], Any]
    properties: dict = field(default_factory=dict)
    required: tuple[str, ...] = ()
    read_only: bool = True

    def describe(self) -> dict:
        return {"name": self.name, "title": self.title, "description": self.description,
                "inputSchema": {"type": "object", "properties": self.properties, "required": list(self.required),
                                "additionalProperties": False},
                "annotations": {"title": self.title, "readOnlyHint": self.read_only, "destructiveHint": False,
                                "idempotentHint": self.read_only, "openWorldHint": not self.read_only}}


# ------------------------------------------------------------------ helpers
def _absolute(url: str | None) -> str | None:
    if not url or url.startswith(("http://", "https://")):
        return url
    from ..config import get_settings

    return get_settings().public_base_url.rstrip("/") + url


def _uuid(value: Any, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise ToolError(f"{what} must be an id as returned by another CLIPFORGE tool") from exc


def _int(arguments: dict, name: str, default: int, low: int, high: int) -> int:
    value = arguments.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ToolError(f"{name} must be a number")
    return max(low, min(high, int(value)))


def _text(arguments: dict, name: str, *, required: bool = False, limit: int = 8000) -> str:
    value = arguments.get(name, "")
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ToolError(f"{name} must be text")
    value = value.strip()
    if required and not value:
        raise ToolError(f"{name} is required")
    if len(value) > limit:
        raise ToolError(f"{name} is too long (at most {limit} characters)")
    return value


def _http_error(exc: Exception) -> ToolFailed:
    detail = getattr(exc, "detail", None)
    message = detail.get("message") if isinstance(detail, dict) else str(detail or exc)
    return ToolFailed(message or "Not found")


def _user(db, user_id):
    from ..db.models import User

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise ToolFailed("The CLIPFORGE user this connection acts as no longer exists. Create a new access token.")
    return user


# ------------------------------------------------------------------ Brain
def _conversation(user_id: uuid.UUID, fresh: bool) -> uuid.UUID:
    from sqlalchemy import select

    from ..db.base import session_scope
    from ..db.models import Conversation

    with session_scope() as db:
        if not fresh:
            existing = db.execute(select(Conversation).where(Conversation.user_id == user_id,
                                                             Conversation.title == CONVERSATION_TITLE)
                                  .order_by(Conversation.updated_at.desc())).scalars().first()
            if existing is not None:
                return existing.id
        conversation = Conversation(user_id=user_id, title=CONVERSATION_TITLE)
        db.add(conversation)
        db.flush()
        return conversation.id


def _ask(text: str, user_id: uuid.UUID, *, fresh: bool = False, timezone: str | None = None) -> dict:
    from ..brain.chat import handle_message
    from ..db.base import session_scope

    with session_scope() as db:
        user = _user(db, user_id)
        db.expunge(user)
    conversation_id = _conversation(user.id, fresh)
    answer = handle_message(conversation_id, user, text, [], timezone=timezone)
    meta = answer.get("meta") or {}
    return {"reply": answer.get("content", ""), "understood_as": meta.get("intent"),
            "actions": meta.get("actions") or [], "cards": meta.get("cards") or [],
            "conversation_id": str(conversation_id),
            "see_it": _absolute("/")}


def ask_clipforge(arguments: dict, user_id) -> dict:
    message = _text(arguments, "message", required=True)
    fresh = bool(arguments.get("new_conversation", False))
    timezone = _text(arguments, "timezone", limit=64) or None
    return _ask(message, user_id, fresh=fresh, timezone=timezone)


def make_clips(arguments: dict, user_id) -> dict:
    url = _text(arguments, "url", required=True, limit=2000)
    if not url.startswith(("http://", "https://")):
        raise ToolError("url must be a link starting with https://")
    instructions = _text(arguments, "instructions", limit=2000)
    message = f"{instructions} {url}" if instructions else f"Make Shorts from {url}"
    answer = _ask(message, user_id, timezone=_text(arguments, "timezone", limit=64) or None)
    answer["next"] = "Follow it with job_status (or list_videos); making clips usually takes a few minutes."
    return answer


# ------------------------------------------------------------------ reading
def list_videos(arguments: dict, user_id) -> dict:
    from ..api.routes.projects import list_projects
    from ..db.base import session_scope

    limit = _int(arguments, "limit", 10, 1, 50)
    with session_scope() as db:
        _user(db, user_id)
        rows = list_projects(limit=limit, batch_id=None, db=db, _=None)
    return {"videos": [{"video_id": p["id"], "title": p["title"], "status": p["status"], "status_label": p["status_label"],
                        "clips": p["clips"], "source": (p.get("source") or {}).get("url"),
                        "updated_at": p["updated_at"],
                        "job": {"job_id": p["job"]["id"], "status": p["job"]["status"],
                                "progress": p["job"].get("progress")} if p.get("job") else None}
                       for p in rows]}


def video_details(arguments: dict, user_id) -> dict:
    from fastapi import HTTPException

    from ..api.routes.projects import project_detail
    from ..db.base import session_scope

    project_id = _uuid(arguments.get("video_id"), "video_id")
    with session_scope() as db:
        _user(db, user_id)
        try:
            p = project_detail(project_id=project_id, db=db, _=None)
        except HTTPException as exc:
            raise _http_error(exc) from exc
    clips = []
    for c in p["clips"]:
        render = next((r for r in reversed(c["renders"]) if r.get("video_url")), None)
        clips.append({
            "clip_id": c["id"], "rank": c["rank"], "title": c["title"], "hook": c["hook"],
            "start_s": round(c["start_s"], 2), "end_s": round(c["end_s"], 2),
            "length_s": round(c["end_s"] - c["start_s"], 1), "score": c["total_score"], "status": c["status"],
            "reasons": (c["reasons"] or [])[:4] if isinstance(c["reasons"], list) else c["reasons"],
            "video_url": _absolute(render["video_url"]) if render else None,
            "quality_check_passed": render["quality"]["passed"] if render else None,
            "posts": [{"package_id": k["id"], "platform": k["platform"], "status": k["status"], "title": k["title"],
                       "scheduled_at": k["scheduled_at"],
                       "published": [{"status": u["status"], "url": u["url"], "published_at": u["published_at"],
                                      "error": u["last_error"], "metrics": u["metrics"]} for u in k["publications"]]}
                      for k in c["packages"]],
        })
    return {"video_id": p["id"], "title": p["title"], "status": p["status"], "status_label": p["status_label"],
            "instruction": p["instruction"], "source": p.get("source"), "limitations": p["limitations"],
            "errors": p["errors"], "cost": p["cost"], "clips": clips,
            "jobs": [{"job_id": j["id"], "type": j["type"], "status": j["status"]} for j in p["jobs"]][-5:],
            "open_in_clipforge": _absolute(f"/videos/{p['id']}")}


def job_status(arguments: dict, user_id) -> dict:
    from fastapi import HTTPException

    from ..api.routes.jobs import get_job, list_jobs
    from ..db.base import session_scope

    with session_scope() as db:
        _user(db, user_id)
        if not arguments.get("job_id"):
            jobs = list_jobs(active=True, project_id=None, limit=20, db=db, _=None)
            return {"active_jobs": [{"job_id": j["id"], "type": j["type"], "status": j["status"],
                                     "label": j.get("label"), "progress": j.get("progress"),
                                     "video_id": j.get("project_id"), "step": j.get("step"), "eta": j.get("eta")}
                                    for j in jobs],
                    "note": "Nothing is running." if not jobs else None}
        try:
            job = get_job(job_id=_uuid(arguments["job_id"], "job_id"), db=db, _=None)
        except HTTPException as exc:
            raise _http_error(exc) from exc
    return {"job_id": job["id"], "type": job["type"], "status": job["status"], "label": job.get("label"),
            "progress": job.get("progress"), "video_id": job.get("project_id"), "step": job.get("step"),
            "eta": job.get("eta"), "error": job.get("error"),
            "recent_events": [{"at": e["at"], "level": e["level"], "message": e["message"]} for e in job["events"][-12:]]}


def today_report(arguments: dict, user_id) -> dict:
    from fastapi import HTTPException

    from ..api.routes.guide import day_report
    from ..db.base import session_scope

    date = _text(arguments, "date", limit=10) or None
    timezone = _text(arguments, "timezone", limit=64) or None
    with session_scope() as db:
        _user(db, user_id)
        try:
            return day_report(date=date, tz=timezone, db=db, _=None)
        except HTTPException as exc:
            raise _http_error(exc) from exc


def upcoming_posts(arguments: dict, user_id) -> dict:
    from ..api.routes.projects import upcoming_posts as scheduled
    from ..db.base import session_scope

    with session_scope() as db:
        _user(db, user_id)
        return scheduled(db=db, _=None)


def accounts(arguments: dict, user_id) -> dict:
    from sqlalchemy import select

    from ..db.base import session_scope
    from ..db.models import SocialAccount
    from ..platforms import apps

    with session_scope() as db:
        _user(db, user_id)
        rows = db.execute(select(SocialAccount).where(SocialAccount.platform != "zernio").order_by(SocialAccount.connected_at)).scalars().all()
        status = apps.status(db)
        connected = [{"account_id": str(a.id), "platform": a.platform, "name": a.display_name, "status": a.status,
                      "default": bool((a.meta or {}).get("default"))} for a in rows]
    sign_in = {name: bool(info.get("configured")) for name, info in status.items() if isinstance(info, dict)}
    return {"connected_accounts": connected, "sign_in_set_up": sign_in,
            "connect_more": _absolute("/settings#connections")}


# ------------------------------------------------------------------ registry
_TZ = {"type": "string", "description": "Optional IANA time zone (e.g. Asia/Karachi) for times like 'tomorrow 6pm'."}

TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("make_clips", "Make Shorts from a link",
         "Start turning a video link (YouTube, Instagram, TikTok, Facebook, Twitch, X, Vimeo…) into vertical "
         "Shorts/Reels with captions. CLIPFORGE checks what access it has to the link first and never bypasses "
         "logins or DRM. Returns CLIPFORGE's reply and the job it started; follow it with job_status.",
         make_clips, {"url": {"type": "string", "description": "The video link."},
                      "instructions": {"type": "string", "description": "What you want, in plain words, e.g. "
                                       "'Make 3 funny Shorts under 40 seconds, post to YouTube tomorrow 6pm'."},
                      "timezone": _TZ},
         required=("url",), read_only=False),
    Tool("ask_clipforge", "Ask CLIPFORGE (Brain Chat)",
         "Send a message to CLIPFORGE's Brain Chat, exactly as the owner would type it: edit clips ('make clip 2 "
         "punchier', 'karaoke captions on all clips'), approve or publish ('publish clip 1 to YouTube'), schedule, "
         "pause or stop work, remember preferences, or ask questions ('why is clip 1 weak?', 'what happened "
         "today?'). Publishing follows the owner's approval settings.",
         ask_clipforge, {"message": {"type": "string", "description": "The message, in plain language."},
                         "new_conversation": {"type": "boolean", "description": "Start a fresh conversation."},
                         "timezone": _TZ},
         required=("message",), read_only=False),
    Tool("list_videos", "List videos",
         "The most recent videos CLIPFORGE worked on (newest first), with status, number of clips and the running job.",
         list_videos, {"limit": {"type": "integer", "minimum": 1, "maximum": 50, "description": "How many (default 10)."}}),
    Tool("video_details", "Video details and clips",
         "One video: its clips (scores, length, title, hook, link to the finished Short), where each was posted or "
         "scheduled, and any limitations or errors.",
         video_details, {"video_id": {"type": "string", "description": "video_id from list_videos."}},
         required=("video_id",)),
    Tool("job_status", "Job progress",
         "Progress and time left of one job, or, without job_id, of everything running now.",
         job_status, {"job_id": {"type": "string", "description": "Optional job id (from make_clips or list_videos)."}}),
    Tool("today_report", "What happened today",
         "What was posted, what didn't work (why, and what to do), Shorts made and what's coming up — for today or "
         "another day.",
         today_report, {"date": {"type": "string", "description": "Optional day, YYYY-MM-DD (default today)."},
                        "timezone": _TZ}),
    Tool("upcoming_posts", "Scheduled posts",
         "Posts scheduled for later (and missed ones), soonest first, with how each will go out.", upcoming_posts),
    Tool("accounts", "Connected accounts",
         "The YouTube, Instagram, TikTok and Facebook accounts CLIPFORGE can post to, and which sign-ins "
         "are set up.", accounts),
)}


def _render(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str, indent=1)
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + "\n… (cut: ask for less, e.g. a smaller limit or one video)"
    return text


def call_tool(name: str, arguments: dict, user_id) -> dict:
    tool = TOOLS[name]
    unknown = set(arguments) - set(tool.properties)
    if unknown:
        raise ToolError(f"Unknown argument(s) for {name}: {', '.join(sorted(unknown))}")
    missing = [r for r in tool.required if arguments.get(r) in (None, "")]
    if missing:
        raise ToolError(f"Missing argument(s) for {name}: {', '.join(missing)}")
    try:
        value = tool.run(arguments, user_id)
    except ToolFailed as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    return {"content": [{"type": "text", "text": _render(value)}], "isError": False}
