"""The central Brain — conversational entry point (Part 7).

LangGraph graph per conversation (thread ``chat:<conversation_id>``,
checkpointed in PostgreSQL): understand -> recall -> act -> respond.

* understand: local deterministic parser; a model is consulted only when the
  parser is unsure (and only if one is connected and within budget).
* recall:     Mem0 memories + current settings + active work.
* act:        performs the plan through tools (projects, jobs, approvals,
              settings, memory, knowledge) under the caller's permissions.
* respond:    concise execution summary; operational replies are templated
              (instant, zero cost), open questions go through the knowledge
              engine. Hidden reasoning is never exposed.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import timedelta
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..db.base import session_scope, utcnow
from ..db.models import (
    AIUsage,
    Clip,
    Conversation,
    Job,
    LearningRecord,
    Message,
    MetricSnapshot,
    OutputPackage,
    Project,
    Publication,
    Source,
    Strategy,
    User,
)
from ..ingestion.urls import detect, display_name
from ..jobs import queue
from ..platforms.names import Platform
from ..providers.base import ChatMessage, NoProviderAvailable
from ..providers.hub import TaskSpec, hub
from ..publishing import best_time, schedule, when
from ..security.untrusted import GUARD_INSTRUCTION
from ..services import app_settings, auth, control
from . import desi, intents
from .runtime import get_checkpointer, thread_config

log = logging.getLogger(__name__)

MAX_TURNS = 12


def _keep_recent(existing: list[dict] | None, new: list[dict] | None) -> list[dict]:
    return ((existing or []) + (new or []))[-MAX_TURNS:]


class ChatState(TypedDict, total=False):
    conversation_id: str
    user_id: str
    user_role: str
    text: str
    #: 0.8.4: the same message as a plain English order when it was Hindi, Urdu or Hinglish (brain/desi.py)
    command: str
    #: 0.8.4: a time was named that could not be read: ask, never post right away
    time_unread: bool
    timezone: str  # the browser's IANA zone, for "tomorrow at 6pm"
    #: 0.8.5: the language to answer in ("en" | "hi"), and whether this was said in a call (short answers)
    lang: str
    spoken: bool
    talk: dict  # what the character said last (brain/smalltalk.py)
    attachments: list[str]
    #: 0.8.0: the template picked next to the message box ("" = the one in Settings)
    template: str
    parsed: dict
    memories: list[dict]
    context: dict
    plan: list[str]
    # Per-turn outputs: replaced every turn (an append reducer on a persistent
    # conversation thread would re-surface earlier turns' cards).
    actions: list[dict]
    cards: list[dict]
    facts: dict
    reply: str
    turns: Annotated[list[dict], _keep_recent]


class LLMIntent(BaseModel):
    intent: Literal["process_source", "publish", "approve", "status", "analytics", "learning", "remember",
                    "forget", "costs", "connect", "help", "question", "chat", "need_source", "edit", "today"]
    count: int | None = Field(None, ge=1, le=30)
    platforms: list[Platform] = Field(default_factory=list)
    publish: bool = False
    focus: str | None = None


# --------------------------------------------------------------------- nodes
def understand(state: ChatState) -> ChatState:
    from . import knows, smalltalk

    command, time_unread = desi.to_english(state["text"])
    parsed = intents.parse(command, has_attachments=bool(state.get("attachments")))
    data = parsed.to_dict()
    data["understood_by"] = "local_parser"
    if parsed.intent in ("control", "edit", "publish", "approve", "process_folder", "connect") and knows.only_asks(state["text"]):
        data["intent"] = "control_info" if parsed.intent == "control" else "question"  # "is posting on hold?", "can I go higher than 60 fps?": told how it is, and nothing is changed
    if parsed.confidence < 0.6 and parsed.intent in ("chat",) and smalltalk.about_work(state["text"]):  # plain talk goes straight to its answer
        try:
            refined, result = hub.complete_json(
                TaskSpec("intent", quality=1, temperature=0.0, max_tokens=200, cache_ttl_s=7 * 24 * 3600, timeout_s=25, max_providers=1, waiting=True),
                [ChatMessage("system", "Classify the user's request for a video-production assistant. "
                                       "Return JSON only. " + GUARD_INSTRUCTION),
                 ChatMessage("user", state["text"][:2000])],
                LLMIntent,
            )
            if refined.intent not in ("process_source", "need_source") or not parsed.urls:
                data.update({k: v for k, v in refined.model_dump().items() if v not in (None, [], False)})
                data["understood_by"] = f"model:{result.model}"
        except NoProviderAvailable:
            pass
    return {"parsed": data, "command": command, "time_unread": time_unread}


def _order(state: ChatState) -> str:
    """What was asked, in the words the parsers read (English); the owner's own words stay in state["text"]."""
    return state.get("command") or state["text"]


def recall(state: ChatState) -> ChatState:
    memories: list[dict] = []
    try:
        from ..memory.service import get_memory

        memories = [
            {"memory": m["memory"], "similarity": m.get("similarity")}
            for m in get_memory().recall(state["text"], user_id=state["user_id"], limit=4, min_score=0.45)
        ]
    except Exception as exc:  # noqa: BLE001 - memory is helpful, never blocking
        log.warning("Memory recall failed: %s", exc)
    with session_scope() as db:
        clips = app_settings.get_section(db, "clips")
        publishing = app_settings.get_section(db, "publishing")
        active = db.execute(
            select(Job).where(Job.status.in_(queue.ACTIVE), Job.parent_id.is_(None)).order_by(Job.created_at.desc()).limit(10)
        ).scalars().all()
        strategy = db.execute(select(Strategy).where(Strategy.status == "active").order_by(Strategy.version.desc())).scalars().first()
        context = {
            "clips": clips.model_dump(),
            "publishing_policy": publishing.policy,
            "active_jobs": [queue.job_summary(j) for j in active],
            "strategy": {"version": strategy.version, "name": strategy.name} if strategy else None,
            "paused": control.is_paused(db),
        }
        from ..learning import habits

        how_you_work = habits.for_chat(db)
        if how_you_work:
            context["how_the_owner_works"] = how_you_work  # learned from their actions (learning/habits.py)
    return {"memories": memories, "context": context}


def act(state: ChatState) -> ChatState:
    intent = state["parsed"]["intent"]
    if intent in ("chat", "question") and _about_my_clips(_order(state)):
        intent = state["parsed"]["intent"] = "edit"  # the assistant answers with the project's clips at hand
    handler = _ACTIONS.get(intent, _act_conversation)
    try:
        return handler(state)
    except PermissionError as exc:
        return {"facts": {"error": str(exc)}, "actions": [{"step": "Not permitted", "detail": str(exc)}]}


def _hindi_reply(state: ChatState, intent: str, f: dict) -> str | None:
    """0.8.5: what came of the everyday orders, in Hindi. None: the English answer (it says more)."""
    from . import companion, smalltalk

    def when_text(plan: dict) -> str:
        return plan["text"] + (" (टाइम आपने नहीं बताया, इसलिए सुबह 9 बजे रखा)" if plan.get("assumed_time") else "")
    line = None
    if intent == "process_source" and f.get("started"):
        params, n = f.get("params") or {}, len(f["started"])
        line = f"ठीक है, काम शुरू! {f'{n} वीडियो से ' if n > 1 else ''}{params.get('count') or 'कुछ'} शॉर्ट्स बना {{रहा|रही}} हूँ। तैयार होते ही बता {{दूँगा|दूँगी}}।"
    elif intent in ("publish", "approve"):
        if f.get("time_problem") or f.get("schedule_error"):
            line = "ये टाइम ठीक नहीं बैठा। आगे का कोई टाइम बताइए, जैसे “कल शाम 6 बजे”।" if f.get("time_problem") else None
        elif f.get("scheduled"):
            line = f"हो गया! {f['scheduled']['count']} पोस्ट शेड्यूल कर दी: {when_text(f['scheduled'])}। उस वक़्त कंप्यूटर चालू रखिएगा।"
        elif f.get("nothing_waiting"):
            line = "अभी मंज़ूरी के लिए कुछ बाक़ी नहीं है।"
        elif f.get("no_packages"):
            line = "पोस्ट करने के लिए अभी कोई तैयार क्लिप नहीं है। पहले एक वीडियो दीजिए।"
        elif f.get("policy") != "draft_only" and not f.get("forced"):
            n = f.get("approved", f.get("published_jobs"))
            line = f"ठीक है, {n} पोस्ट भेज {{रहा|रही}} हूँ। लाइव होते ही बता {{दूँगा|दूँगी}}।" if n else None
    elif intent == "control":
        line = {"pause": "सब कुछ रोक दिया। चालू करना हो तो बोलिए “सब चालू करो”।", "resume": "सब फिर से चालू!", "hold_publishing": "पोस्टिंग रोक दी। बाक़ी काम चलता रहेगा।",
                "resume_publishing": "पोस्टिंग फिर से चालू!"}.get(f.get("control", ""))
    elif intent == "status" and not f.get("active"):
        line = "अभी कोई काम नहीं चल रहा, मैं फ़्री हूँ।"
    elif intent == "status":
        with session_scope() as db:
            line = companion.hindi_work(companion.working_on(db))
    elif intent == "remember" and not f.get("suggestion"):
        line = "ठीक है, याद रख {लिया|लिया}।" if f.get("stored") else "ये मुझे पहले से याद है।"
    if line is None:
        return None
    with session_scope() as db:
        return smalltalk.voiced(line, companion.gender(db) == "female")


def respond(state: ChatState) -> ChatState:
    intent = state["parsed"]["intent"]
    facts = state.get("facts") or {}
    if facts.get("error"):
        reply = facts["error"]
    elif state.get("lang") == "hi" and (own := _hindi_reply(state, intent, facts)):
        reply = own
    else:
        reply = _REPLIES.get(intent, lambda s: s.get("facts", {}).get("answer", ""))(state)
    turns = [{"role": "user", "text": state["text"][:500]}, {"role": "assistant", "text": reply[:500]}]
    return {"reply": reply, "turns": turns}


# ------------------------------------------------------------------- helpers
def _require(state: ChatState, role: str) -> None:
    if not auth.role_at_least(state.get("user_role", "viewer"), role):
        raise PermissionError(f"Your account role ({state.get('user_role')}) cannot do that. Ask the owner for {role} access.")


def _request_params(parsed: dict, clips) -> dict[str, Any]:
    platforms = parsed.get("platforms") or []
    aspects = parsed.get("aspects") or list(clips.aspects)
    if platforms and not parsed.get("aspects"):
        aspects = ["9:16"]
    return {
        "count": parsed.get("count") or clips.default_count,
        "platforms": platforms or ["youtube", "instagram"],
        "aspects": aspects,
        **app_settings.length_request(clips, platforms or ["youtube", "instagram"], min_s=parsed.get("min_seconds"),
                         max_s=parsed.get("max_seconds")),
        "publish_requested": bool(parsed.get("publish")),
        "focus": parsed.get("focus"),
        **({"caption_style": parsed["caption_style"]} if parsed.get("caption_style") else app_settings.caption_request(clips)),
        "burn_captions": clips.burn_captions if parsed.get("burn_captions") is None else parsed["burn_captions"],
        "languages": parsed.get("languages") or clips.languages,
        **({"language_named": True} if parsed.get("languages") else {}),
        "live_hint": bool(parsed.get("live_hint")),
        **({"mode": parsed["mode"]} if parsed.get("mode") else {}),
        **({"target_seconds": parsed["target_seconds"]} if parsed.get("target_seconds") else {}),
        **({"visual": parsed["visual"]} if parsed.get("visual") else {}),
    }


# -------------------------------------------------------------- act handlers
def _act_process(state: ChatState) -> ChatState:
    _require(state, "editor")
    parsed = state["parsed"]
    actions: list[dict] = []
    cards: list[dict] = []
    started: list[dict] = []
    problems: list[dict] = []
    user_id = uuid.UUID(state["user_id"])
    wanted, tzname, time_problem = _wanted_time(state) if parsed.get("publish") else (None, "", None)
    with session_scope() as db:
        clips = app_settings.get_section(db, "clips")
        if clips.full_auto:  # 0.8.5; and what this message asks for goes over it
            clips = app_settings.in_force(clips).model_copy(update={"full_auto": False})
        elif clips.adapt_to_habits:
            from ..learning import habits

            clips = habits.adapt_clip_settings(db, clips)
        from .. import templates

        chosen = state.get("template") or templates.named_in(state["text"], clips.custom_templates)
        found = templates.resolve(chosen or clips.template, clips.custom_templates)
        if found and chosen != "auto" and found[1].length:
            clips = clips.model_copy(update={"length_mode": found[1].length})
        if chosen and chosen != "none":
            clips = clips.model_copy(update={"template": chosen})
        params = _request_params(parsed, clips)
        if chosen:
            params["template"] = chosen
        from ..services import brands

        client = brands.said_in(db, state["text"])  # 0.9.0: "… for Nova Coffee": that client's look and accounts
        if client is not None:
            params["brand"] = client.id
        if wanted is not None:
            params["schedule"] = {**wanted.to_dict(), "timezone": tzname}
        sources: list[tuple[str, dict]] = []
        for url in parsed.get("urls", [])[:5]:
            detected = detect(url)
            if not detected.valid:
                problems.append({"url": url, "error": detected.error, "hint": detected.hint})
                actions.append({"step": "Checked link", "detail": f"{detected.error}"})
                continue
            sources.append(("url", detected.to_dict()))
        for asset_id in state.get("attachments", [])[:5]:
            sources.append(("upload", {"asset_id": asset_id}))
        for kind, info in sources:
            placeholder_title = False  # True when the title is a stand-in until the platform's metadata arrives
            if kind == "url":
                source = db.execute(select(Source).where(Source.platform == info["platform"],
                                                         Source.external_id == info["external_id"])).scalar_one_or_none()
                reused = source is not None
                if source is None:
                    source = Source(original_url=info["original_url"], normalized_url=info["normalized_url"],
                                    platform=info["platform"], source_type=info["source_type"],
                                    external_id=info["external_id"], owner_user_id=user_id)
                    db.add(source)
                    db.flush()
                if info["platform"] == "direct":
                    from pathlib import PurePosixPath
                    from urllib.parse import unquote, urlsplit

                    stem = PurePosixPath(unquote(urlsplit(info["normalized_url"]).path)).stem.replace("_", " ").replace("-", " ")
                    title = stem.strip().title()[:120] or "Linked video"
                else:
                    title = f"{display_name(info['platform'])} {info['source_type']} {info['external_id'][:11]}"
                    placeholder_title = True
            else:
                from ..db.models import MediaAsset

                asset = db.get(MediaAsset, uuid.UUID(info["asset_id"]))
                if asset is None:
                    problems.append({"url": "upload", "error": "Uploaded file not found"})
                    continue
                source = db.execute(select(Source).where(Source.platform == "upload",
                                                         Source.external_id == (asset.sha256 or str(asset.id)))).scalar_one_or_none()
                reused = source is not None
                if source is None:
                    source = Source(platform="upload", source_type="file", external_id=asset.sha256 or str(asset.id),
                                    owner_user_id=user_id, media_asset_id=asset.id, media_status="available",
                                    access_status="FULL_MEDIA_ACCESS", content_sha256=asset.sha256,
                                    source_metadata={"filename": asset.info.get("filename")})
                    db.add(source)
                    db.flush()
                    asset.source_id = source.id
                title = asset.info.get("filename") or "Uploaded video"
            known_title = source.source_metadata.get("title")
            project = Project(user_id=user_id, source_id=source.id, conversation_id=uuid.UUID(state["conversation_id"]),
                              title=known_title or title, instruction=state["text"][:4000],
                              request={**params, "placeholder_title": placeholder_title and not known_title},
                              status="queued", status_label="Checking link")
            db.add(project)
            db.flush()
            job = queue.enqueue(db, "workflow.video", {"project_id": str(project.id), "source_id": str(source.id)},
                                project_id=project.id, user_id=user_id, dedupe_key=f"project:{project.id}",
                                status_label="Checking link", max_attempts=4)
            started.append({"project_id": str(project.id), "job_id": str(job.id), "title": project.title,
                            "platform": source.platform, "reused_source": reused})
            cards.append({"type": "job", "job_id": str(job.id), "project_id": str(project.id), "title": project.title})
            actions.append({"step": "Created project", "detail": project.title + (" (known source — cached analysis will be reused)" if reused else "")})
        if started:
            actions.append({"step": "Started production", "detail": f"{params['count']} clip(s), {', '.join(params['aspects'])}, "
                                                                   f"for {', '.join(display_name(p) for p in params['platforms'])}"})
        paused = control.is_paused(db)
    facts = {"started": started, "problems": problems, "params": params, "paused": paused}
    if wanted is not None:
        facts["schedule"] = {"text": when.describe(wanted.at, tzname), "every_minutes": wanted.every_minutes,
                             "assumed_time": wanted.assumed_time}
    if time_problem:
        facts["time_problem"] = time_problem
    return {"actions": actions, "cards": cards, "facts": facts}


def _act_status(state: ChatState) -> ChatState:
    from . import companion

    with session_scope() as db:
        active = db.execute(select(Job).where(Job.status.in_(queue.ACTIVE), Job.parent_id.is_(None))
                            .order_by(Job.created_at.desc()).limit(8)).scalars().all()
        recent = db.execute(select(Project).order_by(Project.updated_at.desc()).limit(5)).scalars().all()
        facts = {
            "active": [{"title": (db.get(Project, j.project_id).title if j.project_id else j.type), "label": j.status_label,
                        "progress": j.progress, "status": j.status} for j in active],
            "working": companion.work_text(doing) if (doing := companion.working_on(db)) else "",
            "recent": [{"title": p.title, "status": p.status_label} for p in recent],
        }
    cards = [{"type": "job", "job_id": str(j.id), "project_id": str(j.project_id) if j.project_id else None} for j in active[:3]]
    return {"facts": facts, "cards": cards, "actions": [{"step": "Checked active work", "detail": f"{len(facts['active'])} running"}]}


def _act_today(state: ChatState) -> ChatState:
    if state.get("lang") == "hi" and (own := _companion(state)) is not None:
        state["parsed"]["intent"] = "chat"
        return {**own, "parsed": {**state["parsed"], "intent": "chat"}}
    return _today(state)


def _today(state: ChatState) -> ChatState:
    """“What happened today?” — the day's report (services/daily_report.py), in short, with a link to it."""
    from ..services import daily_report

    with session_scope() as db:
        zone = daily_report.zone_for(db, state.get("timezone") or None)
        today = utcnow().astimezone(zone).date()
        day = today - timedelta(days=max(0, min(int(state["parsed"].get("days_ago") or 0), 30)))
        report = daily_report.build(db, day=day, zone=zone)

    def where(item: dict) -> str:
        return f" on {item['platform_name']}" if item.get("platform_name") else ""

    def times(item: dict) -> str:
        return f" (failed {item['times']} times)" if item.get("times", 1) > 1 else ""

    facts = {"label": report["label"], "headline": report["headline"], "is_today": report["is_today"],
             "needs_you": [f"{n['title']}: {n['detail']}" for n in report["needs_you"]][:4],
             "failed": [f"“{f['title']}”{where(f)}{times(f)}: {daily_report.sentence(daily_report.cut(f['why'], 160))} "
                        f"{f['fix']['what']}"
                        for f in report["failed"] if not f["resolved"]][:3],
             "posted": [f"“{p['title']}”{where(p)}" + (f" ({p['tag']})" if p.get("tag") else "")
                        for p in report["posted"]][:5],
             "more_posted": max(0, len(report["posted"]) - 5)}
    href = "/today" if report["is_today"] else f"/today?date={report['date']}"
    return {"facts": facts, "cards": [{"type": "link", "href": href, "label": "Open the full report"}],
            "actions": [{"step": "Read the day's report", "detail": f"{report['label']}: {report['headline']}"}]}


def _act_remember(state: ChatState) -> ChatState:
    _require(state, "editor")
    from ..memory.tasks import remember_then_refine

    events = remember_then_refine(intents.memory_text(state["text"]), user_id=state["user_id"], category="preference")
    suggestion: dict[str, Any] = intents.extract_preferences(_order(state))
    cards = [{"type": "settings_suggestion", "section": "clips", "patch": suggestion}] if suggestion else []
    stored = [e.get("memory") for e in events if e.get("event") in ("ADD", "UPDATE")]
    return {"facts": {"stored": stored, "suggestion": suggestion}, "cards": cards,
            "actions": [{"step": "Saved to permanent memory", "detail": "; ".join(s[:80] for s in stored) or "no change"}]}


def _act_forget(state: ChatState) -> ChatState:
    _require(state, "editor")
    from ..memory.service import get_memory

    query = state["text"].lower().replace("forget", "").strip() or state["text"]
    matches = get_memory().recall(query, user_id=state["user_id"], limit=5, min_score=0.3)
    cards = [{"type": "memory_matches", "items": [{"id": m["id"], "memory": m["memory"]} for m in matches]}]
    return {"facts": {"matches": len(matches)}, "cards": cards,
            "actions": [{"step": "Searched memory", "detail": f"{len(matches)} possible match(es) — confirm deletion below"}]}


def _latest_project_with_packages(db) -> Project | None:
    return db.execute(
        select(Project)
        .join(Clip, Clip.project_id == Project.id)
        .join(OutputPackage, OutputPackage.clip_id == Clip.id)
        .where(OutputPackage.status.in_(("ready", "approved", "failed")))
        .order_by(Project.updated_at.desc()).limit(1)
    ).scalars().first()


def _act_publish(state: ChatState, *, approve_only: bool = False) -> ChatState:
    _require(state, "editor")
    parsed = state["parsed"]
    wanted, tzname, time_problem = _wanted_time(state)
    if time_problem:
        return {"facts": {"time_problem": time_problem}, "actions": [{"step": "Read the time", "detail": time_problem}]}
    with session_scope() as db:
        policy = app_settings.get_section(db, "publishing").policy
        if policy == "draft_only":
            return {"facts": {"policy": policy}, "actions": [{"step": "Checked publishing policy", "detail": "draft only"}]}
        # Only when the parser said so: it already left out "don't force it" and questions.
        if not approve_only and parsed.get("force"):
            return _force_publish(state, db)
        waiting = db.execute(select(Job).where(Job.type == "workflow.video", Job.status == "waiting")
                             .order_by(Job.updated_at.desc())).scalars().all()
        waiting = [j for j in waiting if (j.checkpoint or {}).get("waiting", {}).get("type") == "approval"]
        if waiting:
            job = waiting[0]
            info = job.checkpoint["waiting"]
            packages = info.get("packages", [])
            chosen = [p for p in packages if not parsed.get("clip_refs") or p.get("rank") in parsed["clip_refs"]]
            if parsed.get("platforms"):
                chosen = [p for p in chosen if p.get("platform") in parsed["platforms"]]
            times: dict = {}
            if wanted is not None and chosen:
                entries = [(db.get(OutputPackage, uuid.UUID(p["package_id"])), int(p.get("rank") or 0)) for p in chosen]
                try:
                    times = _place(db, [(pkg, r) for pkg, r in entries if pkg], wanted)
                except schedule.ScheduleError as exc:
                    return {"facts": {"schedule_error": str(exc)}, "actions": [{"step": "Checked the schedule", "detail": str(exc)}]}
            queue.resume_with(db, job.id, {"approved": [p["package_id"] for p in chosen], "by": state["user_id"],
                                           "scheduled": {k: v.isoformat() for k, v in times.items()}},
                              label="Scheduling approved clips" if times else "Publishing approved clips")
            facts = {"approved": len(chosen), "project_id": str(job.project_id)}
            if times:
                facts["scheduled"] = {"count": len(times), "text": _describe_plan(list(times.values()), tzname),
                                      "modes": sorted({schedule.mode(db.get(OutputPackage, uuid.UUID(k))) for k in times})}
            return {"facts": facts,
                    "cards": [{"type": "job", "job_id": str(job.id), "project_id": str(job.project_id)}],
                    "actions": [{"step": "Approved publishing", "detail": f"{len(chosen)} package(s)"
                                 + (f", scheduled {facts['scheduled']['text']}" if times else "")}]}
        if approve_only:
            return {"facts": {"approved": 0, "nothing_waiting": True}, "actions": [{"step": "Checked approvals", "detail": "none pending"}]}
        project = _latest_project_with_packages(db)
        if project is None:
            return {"facts": {"no_packages": True}, "actions": [{"step": "Looked for ready clips", "detail": "none ready"}]}
        rows = db.execute(select(OutputPackage, Clip).join(Clip, Clip.id == OutputPackage.clip_id)
                          .where(Clip.project_id == project.id, OutputPackage.status.in_(("ready", "approved", "failed")))
                          ).all()
        chosen = [(pkg, clip) for pkg, clip in rows
                  if (not parsed.get("clip_refs") or clip.rank in parsed["clip_refs"])
                  and (not parsed.get("platforms") or pkg.platform in parsed["platforms"])]
        user_id = uuid.UUID(state["user_id"])
        if wanted is not None and chosen:
            try:
                times = _place(db, [(pkg, clip.rank) for pkg, clip in chosen], wanted)
            except schedule.ScheduleError as exc:
                return {"facts": {"schedule_error": str(exc)}, "actions": [{"step": "Checked the schedule", "detail": str(exc)}]}
            for pkg, _clip in chosen:
                schedule.ensure_job(db, pkg, user_id=user_id)
            schedule.refresh_project_status(db, project.id)
            text = _describe_plan(list(times.values()), tzname)
            return {"facts": {"scheduled": {"count": len(times), "text": text, "project_title": project.title,
                                            "modes": sorted({schedule.mode(pkg) for pkg, _clip in chosen}),
                                            "assumed_time": wanted.assumed_time}},
                    "cards": [{"type": "link", "href": f"/videos/{project.id}", "label": "Open the scheduled clips"}],
                    "actions": [{"step": "Scheduled publishing", "detail": f"{len(times)} package(s): {text}"}]}
        jobs = []
        for pkg, _clip in chosen:
            pkg.scheduled_at = None
            pkg.status = "approved"
            job = schedule.ensure_job(db, pkg, user_id=user_id)
            if job is not None:
                jobs.append(job)
        return {"facts": {"published_jobs": len(jobs), "project_title": project.title},
                "cards": [{"type": "job", "job_id": str(j.id), "project_id": str(project.id)} for j in jobs[:4]],
                "actions": [{"step": "Queued publishing", "detail": f"{len(jobs)} package(s) from {project.title}"}]}


def _force_publish(state: ChatState, db) -> ChatState:
    """ "Force publish …": the latest video's clips (or clip N), or every video's ("force publish all my
    videos"), out now — no schedule, no daily limit; platform limits are waited out (schedule.force_publish)."""
    parsed = state["parsed"]
    lower = _order(state).lower()
    # "all my videos" / "everything": every video. "all clips" / "all shorts": the latest video's clips.
    everything = bool(re.search(r"\beverything\b|\ball\b.{0,30}\b(videos|projects)\b", lower)) \
        and not parsed.get("clip_refs")
    query = (select(OutputPackage, Clip).join(Clip, Clip.id == OutputPackage.clip_id)
             .where(OutputPackage.status.in_(("ready", "approved", "failed", "scheduled"))))
    project = None
    if not everything:
        project = _latest_project_with_packages(db)
        if project is None:
            return {"facts": {"no_packages": True}, "actions": [{"step": "Looked for clips to publish", "detail": "none"}]}
        query = query.where(Clip.project_id == project.id)
    chosen = [pkg for pkg, clip in db.execute(query.order_by(OutputPackage.created_at)).all()
              if (not parsed.get("clip_refs") or clip.rank in parsed["clip_refs"])
              and (not parsed.get("platforms") or pkg.platform in parsed["platforms"])]
    if not chosen:
        return {"facts": {"no_packages": True}, "actions": [{"step": "Looked for clips to publish", "detail": "none"}]}
    turned_on = False
    if not app_settings.get_section(db, "publishing").force_publish:
        _require(state, "admin")
        app_settings.update_section(db, "publishing", {"force_publish": True}, user_id=uuid.UUID(state["user_id"]))
        turned_on = True
    try:
        result = schedule.force_publish(db, chosen, user_id=uuid.UUID(state["user_id"]))
    except schedule.ScheduleError as exc:
        return {"facts": {"schedule_error": str(exc)}, "actions": [{"step": "Force publish", "detail": str(exc)}]}
    reasons = sorted({s["reason"] for s in result["skipped"]})
    facts = {"forced": {"started": len(result["started"]), "skipped": len(result["skipped"]), "reasons": reasons,
                        "turned_on": turned_on, "scope": "all videos" if everything else f"“{project.title}”"}}
    cards = ([{"type": "link", "href": f"/videos/{project.id}", "label": "Open the video"}] if project
             else [{"type": "link", "href": "/schedule", "label": "Open Schedule"}])
    return {"facts": facts, "cards": cards,
            "actions": [{"step": "Force publish", "detail": f"{len(result['started'])} started, {len(result['skipped'])} skipped"}]}


def _act_approve(state: ChatState) -> ChatState:
    return _act_publish(state, approve_only=True)


_BEST_TIME = re.compile(r"\b(?:best|right|perfect|ideal|good|peak)\s+(?:posting\s+)?(?:times?|hours?|slots?)\b", re.IGNORECASE)


def _wanted_time(state: ChatState) -> tuple[when.When | None, str, str | None]:
    """A publish time named in the message, read in the owner's time zone: (time, zone name, problem)."""
    with session_scope() as db:
        tzname = state.get("timezone") or schedule.zone(db).key
    if _BEST_TIME.search(_order(state)):
        return when.When(utcnow(), best=True), tzname, None
    found = when.parse(_order(state), now=utcnow(), zone=tzname)
    if found is None:
        if state.get("time_unread") or when.names_a_time(_order(state)):
            return None, tzname, "I couldn't read the time you named, so nothing was posted or scheduled"
        return None, tzname, None
    if found.at < utcnow() - timedelta(minutes=1):
        return None, tzname, f"{when.describe(found.at, tzname)} has already passed"
    return found, tzname, None


def _place(db, entries: list, wanted: when.When) -> dict:
    if wanted.best:  # 0.8.4: "post them at the best time"
        return best_time.plan(db, entries)
    return schedule.apply_plan(db, entries, wanted.at, wanted.every_minutes)


def _describe_plan(times: list, tzname: str) -> str:
    ordered = sorted(set(times))
    if not ordered:
        return ""
    first = when.describe(ordered[0], tzname)
    if len(ordered) == 1:
        return first
    return f"{first}, the last one {when.describe(ordered[-1], tzname)}"


def _folder_schedule(found: when.When, zone) -> dict:
    """Batch posting times from a chat phrase: "every day at 6pm" → 18:00; "every 3 hours from 9am" → 09:00, 12:00, …"""
    first = found.at.astimezone(zone)
    times = [first.strftime("%H:%M")]
    step = found.every_minutes or 0
    if 0 < step < 1440:
        minutes = first.hour * 60 + first.minute + step
        while minutes < 1440 and len(times) < 8:
            times.append(f"{minutes // 60:02d}:{minutes % 60:02d}")
            minutes += step
    return {"mode": "slots", "times": times, "start_date": first.date().isoformat()}


def _act_process_folder(state: ChatState) -> ChatState:
    """ "Process all videos in the Podcast folder…": watch that inbox folder with a recipe read from the message."""
    import re

    from ..batches import service as batches
    from ..batches.recipe import Recipe
    from ..db.models import Batch, WatchFolder

    _require(state, "editor")
    parsed = state["parsed"]
    name = (parsed.get("folder") or "").strip()
    wanted, _tzname, time_problem = _wanted_time(state) if parsed.get("publish") else (None, "", None)
    with session_scope() as db:
        try:
            listing = batches.browse("")
        except batches.BatchError as exc:
            return {"facts": {"folder_error": str(exc)}}
        folders = listing["folders"]
        match = next((f for f in folders if f["name"].lower() == name.lower()), None) or \
            next((f for f in folders if f["name"].lower().startswith(name.lower())), None)
        if match is None:
            return {"facts": {"folder_missing": name, "available": [f["name"] for f in folders], "root": listing["root"]},
                    "actions": [{"step": "Looked for the folder", "detail": f"no folder called {name} in the inbox"}]}
        watched = db.execute(select(WatchFolder).where(WatchFolder.path == match["path"])).scalar_one_or_none()
        if watched is not None:
            batch = db.get(Batch, watched.batch_id) if watched.batch_id else None
            return {"facts": {"already": match["name"], "enabled": watched.enabled,
                              "counts": batches.summary(db, batch)["counts"] if batch else None},
                    "cards": [{"type": "link", "href": "/videos", "label": "Open My Videos"}],
                    "actions": [{"step": "Checked the folder", "detail": "already watched"}]}
        lower = _order(state).lower()
        publish = "drafts"
        if parsed.get("publish"):
            publish = "auto" if re.search(r"\b(automatic(ally)?|auto[- ]?(post|publish)|without (asking|approval)|don'?t ask)\b",
                                          lower) else "approve"
        plan = _folder_schedule(wanted, schedule.zone(db)) if wanted is not None and publish != "drafts" else {"mode": "now"}
        publishing = app_settings.get_section(db, "publishing")
        recipe = Recipe(instruction=state["text"][:2000], platforms=parsed.get("platforms") or list(publishing.platforms),
                        publish=publish, schedule=plan)
        try:
            folder = batches.create_watch_folder(db, path=match["path"], recipe=recipe, name=None,
                                                 user_id=uuid.UUID(state["user_id"]))
        except batches.BatchError as exc:
            return {"facts": {"folder_error": str(exc)}}
        queue.enqueue(db, "folders.scan", {}, dedupe_key="folders-scan-now", priority=60)
        root = listing["root"]
        sep = "\\" if "\\" in root else "/"  # show the path the way the owner's computer writes it
        where = root.rstrip("/\\") + sep + match["path"].replace("/", sep)
        facts = {"watching": match["name"], "where": where,
                 "videos": match["videos"], "summary": recipe.summary(), "publish": publish,
                 "assumed_time": bool(wanted and wanted.assumed_time), "batch_id": str(folder.batch_id)}
        if time_problem:
            facts["time_problem"] = time_problem
    return {"facts": facts, "cards": [{"type": "link", "href": "/videos", "label": "Follow it in My Videos"}],
            "actions": [{"step": "Started watching a folder", "detail": f"{match['name']}: {recipe.summary()}"}]}


def _act_control(state: ChatState) -> ChatState:
    _require(state, "admin")
    action = state["parsed"]["control_action"]
    user = uuid.UUID(state["user_id"])
    with session_scope() as db:
        if action in ("hold_publishing", "resume_publishing"):
            switch = "disable_integration" if action == "hold_publishing" else "enable_integration"
            for platform in intents.PUBLISH_PLATFORMS:
                result = control.apply(db, switch, user_id=user, integration=f"publish:{platform}")
        else:
            result = control.apply(db, action, user_id=user)
    return {"facts": {"control": action, "cancelled": result.get("cancelled_jobs", 0),
                      "unscheduled": result.get("unscheduled_posts", 0)},
            "actions": [{"step": "Applied control", "detail": action.replace("_", " ")}]}


def _act_control_info(state: ChatState) -> ChatState:
    """A control was asked about, refused or only mentioned: report its state and change nothing."""
    with session_scope() as db:
        control = app_settings.get_section(db, "control")
    held = [p for p in intents.PUBLISH_PLATFORMS if f"publish:{p}" in control.disabled_integrations]
    return {"facts": {"control": state["parsed"]["control_action"], "how": state["parsed"].get("control_mode"),
                      "emergency_stop": control.emergency_stop, "paused": control.paused, "held": held}}


def _act_costs(state: ChatState) -> ChatState:
    from ..providers.hub import ModelHub

    with session_scope() as db:
        day, month = ModelHub._period_starts()
        ai = app_settings.get_section(db, "ai")
        cached = db.execute(select(func.count()).where(AIUsage.cached.is_(True), AIUsage.created_at >= month)).scalar_one()
        calls = db.execute(select(func.count()).where(AIUsage.created_at >= month, AIUsage.cached.is_(False))).scalar_one()
        facts = {"today": ModelHub.spend(db, since=day), "month": ModelHub.spend(db, since=month),
                 "daily_budget": ai.daily_budget_usd, "monthly_budget": ai.monthly_budget_usd,
                 "cached": cached, "calls": calls, "local_first": ai.local_first}
    return {"facts": facts, "actions": [{"step": "Read cost ledger", "detail": f"${facts['month']:.4f} this month"}]}


def _act_analytics(state: ChatState) -> ChatState:
    with session_scope() as db:
        published = db.execute(select(func.count()).select_from(Publication).where(Publication.status == "published")).scalar_one()
        snapshots = db.execute(select(func.count()).select_from(MetricSnapshot)).scalar_one()
        facts: dict[str, Any] = {"published": published, "snapshots": snapshots}
        if published:
            from ..analytics.compare import summary

            facts["summary"] = summary(db, platform=(state["parsed"].get("platforms") or [None])[0])
    return {"facts": facts, "cards": [{"type": "link", "href": "/learning", "label": "Open Learning Center"}],
            "actions": [{"step": "Read analytics", "detail": f"{published} published video(s), {snapshots} metric snapshot(s)"}]}


def _act_learning(state: ChatState) -> ChatState:
    with session_scope() as db:
        records = db.execute(select(LearningRecord).where(LearningRecord.status == "active")
                             .order_by(LearningRecord.created_at.desc()).limit(5)).scalars().all()
        strategy = db.execute(select(Strategy).where(Strategy.status == "active").order_by(Strategy.version.desc())).scalars().first()
        facts = {"records": [{"finding": r.finding, "confidence": r.confidence, "platform": r.platform,
                              "causal": r.causal_claim} for r in records],
                 "strategy": {"version": strategy.version, "name": strategy.name} if strategy else None}
    return {"facts": facts, "cards": [{"type": "link", "href": "/learning", "label": "Open Learning Center"}],
            "actions": [{"step": "Reviewed learning records", "detail": f"{len(facts['records'])} active finding(s)"}]}


_MY_CLIPS = re.compile(r"\b(my|the|these|this|those|our)\s+(clips?|shorts?|reels?|titles?|captions?|hooks?|edits?)\b"
                       r"|\b(clip|short|reel)\s*#?\d{1,2}\b", re.IGNORECASE)


def _about_my_clips(text: str) -> bool:
    return bool(_MY_CLIPS.search(text or ""))


def _act_edit(state: ChatState) -> ChatState:
    """Change or judge existing clips, or control the app, through the assistant (brain/assistant.py)."""
    from ..providers import local_ai
    from . import assistant

    if state["parsed"].get("force_switch") is not None:
        return _switch_force_publish(state, bool(state["parsed"]["force_switch"]))
    result = assistant.make_plan(_order(state), conversation_id=state.get("conversation_id"),
                                 memories=state.get("memories") or [], turns=state.get("turns") or [])
    plan, facts, via = result["plan"], result["facts"], result["via"]
    asks_advice = bool(re.search(r"\b(improve|better|feedback|review|weak|wrong|suggest|tips?|advice)\b", _order(state),
                                 re.IGNORECASE))
    info: dict[str, Any] = {"via": via, "project": facts.get("project"), "clip_count": len(facts.get("clips") or [])}
    actions: list[dict] = []
    cards: list[dict] = []
    if plan is not None:
        outcome = assistant.execute(plan, facts, user_id=state["user_id"], role=state["user_role"],
                                    from_model=via is not None)
        info.update(reply=plan.reply.strip(), done=outcome["done"], problems=outcome["problems"])
        actions, cards = list(outcome["done"]), outcome["cards"]
    if via is None:
        with session_scope() as db:
            info["no_model"], info["slow"] = not local_ai.chat_model_ready(db), local_ai.chat_model_ready(db)
        if asks_advice:
            info["advice"] = assistant.advice(facts)
        elif not actions and not cards and not info.get("problems") and not info.get("reply"):  # 0.8.8: nothing it can do about it, but it knows how it's done
            from . import companion, knows

            hindi = state.get("lang") == "hi"
            with session_scope() as db:
                female = companion.gender(db) == "female"
            known = knows.answer(state["text"], hindi=hindi, female=female, spoken=bool(state.get("spoken")), anyway=True) or knows.guess(state["text"], hindi=hindi)
            if known:
                return {"facts": {"companion": known["text"], "knows": {"topic": known["topic"], "left": known["left"]}}, "cards": known["cards"], "actions": []}
    else:
        actions.append({"step": "Understood by", "detail": via})
    return {"facts": {"assistant": info}, "actions": actions, "cards": cards}


def _switch_force_publish(state: ChatState, on: bool) -> ChatState:
    """"Turn force publish on/off": the Settings → Publishing switch, straight away (admins only)."""
    if not auth.role_at_least(state["user_role"], "admin"):
        info = {"problems": ["Only an admin can switch Force publish on or off."]}
        return {"facts": {"assistant": info}, "actions": [], "cards": []}
    with session_scope() as db:
        was = app_settings.get_section(db, "publishing").force_publish
        if was != on:
            app_settings.update_section(db, "publishing", {"force_publish": on}, user_id=uuid.UUID(state["user_id"]))
    if on:
        reply = ("Force publish is on." if was else "Force publish is now on.") + (
            " Say “force publish all my videos” (or clip numbers), or pick videos in My Videos → Force publish — "
            "they go out now, with no schedule and no daily limit.")
    else:
        reply = "Force publish is off." if not was else ("Force publish is now off. Posts already being force published "
                                                         "keep going; Stop on a post ends it.")
    step = {"step": "Force publish", "detail": "on" if on else "off"}
    return {"facts": {"assistant": {"reply": reply}}, "actions": [step], "cards": []}


def _companion(state: ChatState) -> ChatState | None:
    """0.8.4: what the character knows by itself: greetings, tasks, what it is doing, what it can and can't do, best times."""
    from ..services import daily_report
    from . import companion, smalltalk

    with session_scope() as db:
        zone = daily_report.zone_for(db, state.get("timezone") or None)
        user = db.get(User, uuid.UUID(state["user_id"]))
        if state.get("lang") == "hi":
            own = companion.hindi(db, _order(state), state["text"], state["parsed"]["intent"], zone, app_settings.get_section(db, "companion").person or companion.person_name(user), None)
            if own:
                return {"facts": {"companion": smalltalk.voiced(own, companion.gender(db) == "female")}, "cards": [], "actions": []}
        found = companion.answer(db, _order(state), raw=state["text"], intent=state["parsed"]["intent"], zone=zone, person=companion.person_name(user),
                                 platforms=intents._platforms(_order(state).lower()))
    if found is None:
        return None
    return {"facts": {"companion": found["text"]}, "cards": found.get("cards") or [], "actions": []}


#: 0.8.5, tried with the same Hindi questions: these answer in real sentences, those in made-up words
_TALKERS = ("gemma3:4b", "gemma3:12b", "qwen3.5:9b", "qwen2.5:7b")
_NO_HINDI = frozenset({"qwen2.5:3b", "qwen2.5:1.5b", "qwen2.5:0.5b", "llama3.2:1b"})
#: written questions about facts keep the checked answer (knowledge/engine.py); the rest is talk
_FACT = re.compile(r"\b(who (is|was|invented|wrote|won|made)|when (did|was|is)|which (country|city|year|company)|how (many|much|old|tall|far)|what year|capital of|population|founded|invented|define|meaning of|verify|"
                   r"fact ?check|sources?|statistics|algorithm|rules?|policy|limit|laws?)\b", re.IGNORECASE)


def _converse(state: ChatState) -> ChatState | None:
    """0.8.5: open talk with a connected model, as the character: warm, short, in the owner's language. None: not talk, or no model."""
    from ..providers import local_ai
    from . import companion, knows, notes, smalltalk

    hindi = state.get("lang") == "hi"
    if smalltalk.about_work(state["text"]) or not (state.get("spoken") or state["parsed"]["intent"] == "chat" or hindi or not _FACT.search(state["text"])):
        return None
    with session_scope() as db:
        s = app_settings.get_section(db, "companion")
        who, person, female = companion.name(db), s.person, companion.gender(db) == "female"
        doing = companion.work_text(companion.working_on(db))
        kept = notes.known(notes.load(db, state["user_id"]), utcnow().date()) if s.remember else ""
    system = (f"You are {who}, a cheerful {'female' if female else 'male'} assistant who lives in CLIPFORGE, an app that turns long videos into Shorts. You are talking with "
              f"{person or 'the owner'} like a good friend would: warm, curious, a little playful. Answer in one to three short sentences that sound right spoken aloud: no lists, no markdown, no emoji. "
              "Often end with a short question back. You are a program: you have no body, so never say that you eat, play, travel or remember a childhood; say so when asked. Never invent news, prices, weather, numbers or things you did; if you don't know, say so. "
              "You can't do anything by talking here: for work, ask them to say the order plainly. "
              + ("Answer in simple everyday Hindustani written in Devanagari letters only, with 'आप'" + (", and speak of yourself as a woman." if female else ", and speak of yourself as a man.") if hindi else "Answer in simple English.")
              + (f"\nWhat they told you about themselves earlier (use it when it fits, don't recite it):\n{kept}" if kept else "")
              + (f"\nFacts about the app, for questions about it (never make up others):\n{app_facts}" if (app_facts := knows.facts(state["text"], 3)) else "")
              + f"\nRight now: {doing}\n" + GUARD_INSTRUCTION)
    history = [ChatMessage("assistant" if t["role"] != "user" else "user", t["text"][:600]) for t in (state.get("turns") or [])[-8:]]
    while history and history[0].role != "user":
        history.pop(0)
    if history and history[-1].role == "user":
        history.pop()  # this same message
    try:
        result = hub.complete(TaskSpec("chat_reply", quality=1, temperature=0.7, max_tokens=160, timeout_s=40, max_providers=1, waiting=True, prefer_models=_TALKERS if hindi else (),
                                       exclude_models=_NO_HINDI if hindi else frozenset()), [ChatMessage("system", system), *history, ChatMessage("user", state["text"][:2000])])
    except NoProviderAvailable:
        with session_scope() as db:
            if not local_ai.chat_model_ready(db):
                return None
            able = not hindi or local_ai.has_other_model(db, _NO_HINDI)
        if not able:  # honest, rather than an answer in made-up words
            return {"facts": {"companion": "ये वाला मॉडल हिंदी में ठीक से बात नहीं कर पाता। लोकल एआई में gemma3:4b डाउनलोड कर लीजिए, फिर हम किसी भी बारे में बात कर सकते हैं। काम के ऑर्डर तो वैसे भी चलते हैं।"},
                    "cards": [{"type": "link", "href": "/connections#local-ai", "label": "Open Local AI"}], "actions": []}
        # connected, but no answer in time (a small PC that is making a video): say so, rather than ask again and keep them waiting
        return {"facts": {"companion": "वीडियो भी बन रही है और सोचने में देर लग रही है। थोड़ी देर बाद फिर पूछिए, काम के ऑर्डर अभी भी तुरंत होंगे।" if hindi and doing else
                          "सोचने में ज़्यादा देर लग रही है। थोड़ी देर बाद फिर पूछिए।" if hindi else "My thinking part is slow right now. Ask me again in a moment; orders still work at once."}, "cards": [], "actions": []}
    text = re.sub(r"<think>.*?</think>|[*_`#]", "", result.text, flags=re.DOTALL).strip()
    return {"facts": {"companion": text}, "cards": [], "actions": [{"step": "Replied", "detail": f"via {result.connection_name}"}]} if text else None


def _about_the_tool(state: ChatState) -> ChatState | None:
    """0.8.8: a question about the app that knows.answer was not sure of: a connected model answers it from the facts, else "do you mean …?"."""
    from . import knows

    hindi, told = state.get("lang") == "hi", knows.facts(state["text"])
    maybe = knows.guess(state["text"], hindi=hindi)
    if maybe is None or hub.available() and not knows.asks(state["text"]):  # an order: the model reads it
        return None
    if told and hub.available():
        try:
            result = hub.complete(
                TaskSpec("chat_reply", quality=1, temperature=0.2, max_tokens=180, timeout_s=40, max_providers=1, waiting=True, prefer_models=_TALKERS if hindi else (),
                         exclude_models=_NO_HINDI if hindi else frozenset()),
                [ChatMessage("system", "You answer questions about the app CLIPFORGE. Use only these facts. If they don't answer the question, say so and name the page that comes closest. "
                                       "Two or three short sentences that sound right spoken aloud, no lists, no markdown. "
                                       + ("Answer in simple Hindustani in Devanagari letters. " if hindi else "") + f"\nFacts:\n{told}\n" + GUARD_INSTRUCTION),
                 ChatMessage("user", state["text"][:1000])])
            text = re.sub(r"<think>.*?</think>|[*_`#]", "", result.text, flags=re.DOTALL).strip()
            if text:
                return {"facts": {"companion": text}, "cards": knows.cards(state["text"]), "actions": [{"step": "Replied", "detail": f"via {result.connection_name}"}]}
        except NoProviderAvailable:
            pass
    return {"facts": {"companion": maybe["text"], "knows": {"topic": maybe["topic"], "left": ""}}, "cards": [], "actions": []}


def _act_conversation(state: ChatState) -> ChatState:
    from . import smalltalk

    intent = state["parsed"]["intent"]
    own = _companion(state) or _about_the_tool(state) or (_converse(state) if intent in ("chat", "question") else None)
    if own is not None:
        return own
    if intent in ("chat", "question") and (state.get("spoken") or state.get("lang") == "hi") and not smalltalk.about_work(state["text"]) and not hub.available():
        return {"facts": {"no_model": True, "unclear": smalltalk.unclear("hi" if state.get("lang") == "hi" else "en", state.get("talk"))}}
    if intent in ("greeting", "help", "need_source", "connect"):
        return {"facts": {}}
    if intent == "chat":
        # The assistant: it knows your projects and settings and can act on them. Its answer is an
        # "edit" answer (the "chat" reply template would drop it).
        state["parsed"]["intent"] = "edit"
        return {**_act_edit(state), "parsed": {**state["parsed"], "intent": "edit"}}
    question = state["text"]
    if intent == "question":
        try:
            from ..knowledge.engine import ask

            result = ask(question)
            return {"facts": {"answer": result.answer, "knowledge": result.as_dict()},
                    "actions": [{"step": "Answered from " + ("stored knowledge" if result.reused else ", ".join(result.providers)),
                                 "detail": f"verification: {result.verification_status}"}]}
        except NoProviderAvailable:
            return {"facts": {"no_model": True}}
    memories = "\n".join(f"- {m['memory']}" for m in state.get("memories", []))
    history = "\n".join(f"{t['role']}: {t['text']}" for t in (state.get("turns") or [])[-6:])
    try:
        result = hub.complete(
            TaskSpec("chat_reply", quality=1, temperature=0.4, max_tokens=400, timeout_s=90, max_providers=1, waiting=True),
            [ChatMessage("system", "You are CLIPFORGE, a concise assistant that turns long videos into Shorts and Reels "
                                   "and publishes them. Be brief and practical. Known owner preferences:\n" + (memories or "- none") +
                                   "\n" + GUARD_INSTRUCTION),
             ChatMessage("user", (f"Recent conversation:\n{history}\n\n" if history else "") + question)],
        )
        return {"facts": {"answer": result.text.strip(), "model": result.model},
                "actions": [{"step": "Replied", "detail": f"via {result.connection_name}"}]}
    except NoProviderAvailable:
        return {"facts": {"no_model": True}}


_ACTIONS = {
    "process_source": _act_process,
    "process_folder": _act_process_folder,
    "status": _act_status,
    "remember": _act_remember,
    "forget": _act_forget,
    "publish": _act_publish,
    "approve": _act_approve,
    "control": _act_control,
    "control_info": _act_control_info,
    "costs": _act_costs,
    "analytics": _act_analytics,
    "learning": _act_learning,
    "edit": _act_edit,
    "today": _act_today,
}


# ------------------------------------------------------------------ replies
def _reply_process(state: ChatState) -> str:
    facts = state["facts"]
    lines: list[str] = []
    started = facts.get("started", [])
    params = facts.get("params", {})
    if started:
        n = len(started)
        lines.append(
            f"On it. I've started {'a project' if n == 1 else f'{n} projects'} and I'm checking the link and what access is "
            f"available. Target: {params.get('count')} clip(s) in {', '.join(params.get('aspects', []))} for "
            f"{' and '.join(display_name(p) for p in params.get('platforms', []))}"
            + (f", focused on “{params['focus']}”" if params.get("focus") else "") + "."
        )
        if any(s["reused_source"] for s in started):
            lines.append("I've seen this source before, so I'll reuse its saved transcript and analysis where valid.")
        if facts.get("schedule"):
            plan = facts["schedule"]
            lines.append(f"You asked me to publish {plan['text']}"
                         + (", then one every " + _every_text(plan["every_minutes"]) if plan.get("every_minutes") else "")
                         + ". I'll prepare the packages and follow your publishing policy before anything is scheduled."
                         + (" (You didn't give a time of day, so I used 09:00 — tell me if you want another time.)"
                            if plan.get("assumed_time") else ""))
        elif params.get("publish_requested"):
            lines.append("You asked me to publish — I'll prepare the packages and follow your publishing policy before anything goes live.")
        if facts.get("time_problem"):
            lines.append(f"⚠️ {facts['time_problem'][:1].upper()}{facts['time_problem'][1:]}, so I won't schedule it — tell me a "
                         "future time, or publish when the clips are ready.")
        if facts.get("paused"):
            lines.append("Note: automation is currently paused, so this will wait until you resume it.")
        lines.append("I'll only promise what the source access allows: if just metadata or a transcript is available I'll say so clearly.")
    for problem in facts.get("problems", []):
        lines.append(f"⚠️ {problem['error']}" + (f" {problem['hint']}" if problem.get("hint") else ""))
    return "\n\n".join(lines) or "I couldn't find a link I can work with. Paste a YouTube or Instagram link (or upload a file)."


def _reply_process_folder(state: ChatState) -> str:
    facts = state["facts"]
    if facts.get("folder_error"):
        return f"I couldn't watch that folder: {facts['folder_error']}"
    if "folder_missing" in facts:
        available = facts.get("available") or []
        listed = ("Folders there now: " + ", ".join(f"“{n}”" for n in available) + ".") if available else "It has no sub-folders yet."
        return (f"I couldn't find a folder called “{facts['folder_missing']}” in CLIPFORGE's inbox ({facts['root']}). {listed} "
                "Create the folder there, put your videos in it, and ask me again — or use My Videos → Process a folder.")
    if "already" in facts:
        counts = facts.get("counts") or {}
        state_text = "I'm already watching" if facts.get("enabled") else "I watched"
        return (f"{state_text} “{facts['already']}”: {counts.get('total', 0)} video(s) so far — {counts.get('processing', 0) + counts.get('waiting', 0)} in "
                f"progress, {counts.get('ready', 0)} ready, {counts.get('scheduled', 0)} scheduled, {counts.get('published', 0)} published. "
                "Change its settings or stop watching in My Videos.")
    lines = [f"I'm now watching “{facts['watching']}” ({facts['where']}). "
             + (f"The {facts['videos']} video(s) already in it start within a minute, and " if facts.get("videos") else "")
             + f"every video you add there is processed automatically: {facts['summary']}."]
    if facts.get("publish") == "approve":
        lines.append("Each video's clips wait for your approval before anything is posted.")
    elif facts.get("publish") == "auto":
        lines.append("Clips that pass every quality check are posted without asking, within your daily limits.")
    if facts.get("assumed_time"):
        lines.append("You didn't give a time of day, so I used 09:00 — change it in My Videos if you like.")
    if facts.get("time_problem"):
        lines.append(f"⚠️ {facts['time_problem'][:1].upper()}{facts['time_problem'][1:]}, so clips go out as soon as they're ready instead.")
    lines.append("Files are taken once they've finished copying; your files themselves are never changed.")
    return "\n\n".join(lines)


def _reply_status(state: ChatState) -> str:
    facts = state["facts"]
    if not facts["active"]:
        recent = facts["recent"]
        if not recent:
            return "Nothing is running right now. Paste a video link to get started."
        return "Nothing is running right now. Recent projects:\n" + "\n".join(f"• {p['title']} — {p['status']}" for p in recent)
    if facts.get("working"):  # 0.8.4: what is happening now and what comes next, in plain words
        return "Here's what I'm working on:\n" + facts["working"]
    return "Here's what I'm working on:\n" + "\n".join(
        f"• {a['title']} — {a['label']} ({round(a['progress'] * 100)}%)" for a in facts["active"])


def _reply_today(state: ChatState) -> str:
    f = state["facts"]
    parts = [f"{f['label']}: {f['headline']}"]
    for title, lines in (("Needs you:", f["needs_you"]), ("Didn't work:", f["failed"]), ("Posted:", f["posted"])):
        if lines:
            more = f"\n• …and {f['more_posted']} more" if title == "Posted:" and f.get("more_posted") else ""
            parts.append(title + "\n\n" + "\n".join(f"• {line}" for line in lines) + more)
    if f["is_today"] and not (f["needs_you"] or f["failed"]):
        parts.append("Nothing needs you right now.")
    return "\n\n".join(parts)


def _reply_remember(state: ChatState) -> str:
    facts = state["facts"]
    text = "Got it — saved to permanent memory. I'll apply this to future work." if facts["stored"] else "I already had that noted."
    if facts.get("suggestion"):
        text += " I can also make it a default setting — use the button below to apply it."
    return text


def _every_text(minutes: int) -> str:
    if minutes % 1440 == 0:
        days = minutes // 1440
        return "day" if days == 1 else f"{days} days"
    if minutes % 60 == 0:
        hours = minutes // 60
        return "hour" if hours == 1 else f"{hours} hours"
    return f"{minutes} minutes"


def _schedule_notes(modes: list[str]) -> str:
    notes = []
    if "youtube" in modes:
        notes.append("YouTube videos upload now as private and YouTube itself makes them public at that time — "
                     "even if this computer is off by then.")
    if "held" in modes:
        notes.append("Instagram posts (and unlisted or private YouTube videos) are prepared shortly before and published "
                     "by CLIPFORGE at that minute, so keep CLIPFORGE running then.")
    return " ".join(notes)


def _reply_publish(state: ChatState) -> str:
    facts = state["facts"]
    if facts.get("time_problem"):
        problem = facts["time_problem"]
        return f"{problem[:1].upper()}{problem[1:]}. Tell me a time in the future (for example “tomorrow at 6pm”)."
    if facts.get("schedule_error"):
        return f"I couldn't schedule that: {facts['schedule_error']}"
    if facts.get("scheduled"):
        plan = facts["scheduled"]
        text = (f"Scheduled {plan['count']} post(s): {plan['text']}. " + _schedule_notes(plan.get("modes", []))
                + " I'll mark each one published only after the platform confirms it.")
        if plan.get("assumed_time"):
            text += " You didn't give a time of day, so I used 09:00 — tell me if you want another time."
        return text
    if facts.get("forced"):
        forced = facts["forced"]
        text = ("Force publish is now on. " if forced["turned_on"] else "")
        if forced["started"]:
            text += (f"Force publishing {forced['started']} post(s) from {forced['scope']} now — ahead of everything else, "
                     "with no schedule and no daily limit. If a platform's own limit is reached (YouTube's daily quota, "
                     "Instagram's 24-hour limit), I wait for the reset and then post them by myself. I'll mark each one "
                     "published only after the platform confirms it.")
        else:
            text += "Nothing was started."
        if forced["skipped"]:
            text += f" Skipped {forced['skipped']}: " + " ".join(forced["reasons"])
        return text
    if facts.get("policy") == "draft_only":
        return "Publishing is set to draft-only, so I won't upload anything. Change the publishing policy in Settings if you want me to publish."
    if facts.get("nothing_waiting"):
        return "There's nothing waiting for approval right now."
    if facts.get("no_packages"):
        return "I don't have finished clips ready to publish yet. Send me a video link first, or check My Videos."
    if not facts.get("approved", facts.get("published_jobs")):
        return ("Nothing was sent: I didn't find a finished clip like that" + (f" in “{facts['project_title']}”" if facts.get("project_title") else "")
                + " that isn't posted already. Look in My Videos for the clip numbers.")
    if "approved" in facts:
        return f"Approved {facts['approved']} package(s). I'm publishing them now and will confirm only after each platform confirms."
    return (f"Queued {facts['published_jobs']} package(s) from “{facts['project_title']}” for publishing. "
            "I'll report each one as published only after the platform API confirms it.")


def _reply_control_info(state: ChatState) -> str:
    facts = state["facts"]
    action = facts["control"]
    if action == "emergency_stop":
        now = ("Emergency stop is ON: nothing runs or posts until you clear it in Settings → Automation & safety."
               if facts["emergency_stop"] else "Emergency stop is off.")
        use = ("It cancels every running job and every scheduled post, and blocks publishing and outside AI services. "
               "To use it, say “stop everything” or press Emergency stop in Settings → Automation & safety.")
    elif action in ("hold_publishing", "resume_publishing"):
        held = facts["held"]
        if not held:
            now = "Publishing is on."
        elif len(held) == len(intents.PUBLISH_PLATFORMS):
            now = "Publishing is on hold: nothing is posted until you say “resume publishing”."
        else:
            now = "Publishing is on hold for " + ", ".join(display_name(p) for p in held) + "."
        use = "Say “pause publishing” to hold every post (processing carries on), or “resume publishing” to switch it back on."
    else:
        now = "Automation is paused." if facts["paused"] else "Automation is running."
        use = "Say “pause everything” to pause all work at its next safe point, or “resume everything” to carry on."
    if facts.get("how") == "negated":
        return f"OK, I haven't changed anything. {now}"
    return f"{now} {use} I haven't changed anything."


def _reply_control(state: ChatState) -> str:
    facts = state["facts"]
    return {
        "emergency_stop": f"Emergency stop is ON. I cancelled {facts['cancelled']} active job(s)"
                          + (f" and {facts['unscheduled']} scheduled post(s) (videos already waiting on YouTube are kept private)"
                             if facts.get("unscheduled") else "")
                          + " and blocked external AI calls and publishing. Clear it in Settings when ready.",
        "pause": "All automation is paused. Running steps will stop at their next safe point.",
        "resume": "Automation resumed.",
        "hold_publishing": ("Publishing is on hold: nothing will be posted to YouTube or Instagram until you say "
                            "“resume publishing” (or switch it back on in Settings → Automation & safety). "
                            "Scheduled posts keep their times (videos waiting on YouTube are switched back to private "
                            "meanwhile); processing and drafts continue as normal."),
        "resume_publishing": "Publishing is back on. Posts still follow your publishing policy and daily limits.",
    }.get(facts["control"], "Done.")


def _reply_costs(state: ChatState) -> str:
    f = state["facts"]
    return (f"AI spend: ${f['today']:.4f} today (budget ${f['daily_budget']:.2f}), ${f['month']:.4f} this month "
            f"(budget ${f['monthly_budget']:.2f}). {f['calls']} paid/local model call(s) and {f['cached']} answered from cache this month. "
            + ("Local-first mode is on: free local tools and models are always tried first." if f["local_first"] else ""))


def _reply_analytics(state: ChatState) -> str:
    f = state["facts"]
    if not f["published"]:
        return "No published videos yet, so there's no performance data. Once clips are published I'll collect the metrics the platforms make available."
    summary = f.get("summary") or {}
    return summary.get("text") or f"{f['published']} published video(s) with {f['snapshots']} metric snapshot(s). Open the Learning Center for comparisons."


def _reply_learning(state: ChatState) -> str:
    f = state["facts"]
    if not f["records"]:
        return ("I haven't recorded any lessons yet — learning needs published videos with enough analytics to compare. "
                "Until then I use my default strategy" + (f" (v{f['strategy']['version']})." if f["strategy"] else "."))
    lines = ["Current findings (correlations unless marked as tested):"]
    for r in f["records"]:
        lines.append(f"• {r['finding']} — confidence {r['confidence']:.0%}{' (tested)' if r['causal'] else ''}")
    return "\n".join(lines)


LOCAL_AI_HINT = ("Turn on local AI for anything I can't do without it: Connections → Local AI on this PC "
                 "(free; runs on your computer with Ollama, nothing leaves your PC).")


def _reply_edit(state: ChatState) -> str:
    a = (state.get("facts") or {}).get("assistant") or {}
    done, problems = a.get("done") or [], a.get("problems") or []
    parts = []
    if a.get("reply"):
        parts.append(a["reply"])
    if done and not a.get("reply"):
        parts.append("Done:\n" + "\n".join(f"• {d['step']}: {d['detail']}" for d in done))
    elif done:
        parts.append("Changes made: " + "; ".join(f"{d['step']} — {d['detail']}" for d in done) + ".")
    if problems:
        parts.append("I couldn't do everything: " + " ".join(problems))
    if a.get("advice"):
        parts.append("From the clip scores:\n" + a["advice"])
    if not parts:
        if not a.get("project"):
            return ("There's no project yet. Paste a YouTube or Instagram link, or attach a video, and I'll make the clips "
                    "first." + ("\n\n" + LOCAL_AI_HINT if a.get("no_model") else ""))
        parts.append("I can change clips without AI when you're specific — for example “make clip 2 5 seconds shorter”, "
                     "“cut the first 3 seconds of clip 1”, “use karaoke captions on all clips” or "
                     "“rename clip 3 to \"My best tip\"”.")
    if a.get("slow") and not done:
        parts.append("The AI on this PC did not answer in time (it is slow while a video is being made). Try again later, or say exactly what to change.")
    if a.get("no_model") and not done:
        parts.append(LOCAL_AI_HINT)
    return "\n\n".join(p for p in parts if p).strip()


def _reply_conversation(state: ChatState) -> str:
    intent = state["parsed"]["intent"]
    f = state.get("facts") or {}
    if f.get("companion"):
        return f["companion"]
    if intent == "greeting":
        return "Hi! Paste a YouTube or Instagram link and tell me what you want — for example “make 5 Shorts from this”."
    if intent in ("help",):
        return ("Send me a link and an instruction — “create 5 Shorts from this video”, “process this Reel”, or “clip this livestream”. "
                "I check what access is available, transcribe, find the strongest moments, edit vertical clips with captions, "
                "write titles and descriptions, and publish to YouTube and Instagram under your publishing policy. "
                "You can also ask about status, costs, analytics and what I've learned, or “what happened today?”. "
                "New here? Get started in the menu walks you from your first video to your first post.")
    if intent == "need_source":
        return ("Sure — which video? Paste a YouTube video or livestream link, an Instagram Reel or video post link, a Google Drive "
                "file link, or a direct link to a media file you have rights to. You can also upload a file.")
    if intent == "connect":
        return "You can connect AI models in Connections and YouTube/Instagram/Google Drive in Settings → Connections. I'll walk you through any step that needs your login."
    if f.get("unclear"):
        return f["unclear"]["text"]
    if f.get("no_model"):
        return ("I don't have an AI model connected to answer open questions right now. Everything in the video pipeline still works "
                "locally. " + LOCAL_AI_HINT)
    answer = f.get("answer", "")
    knowledge = f.get("knowledge")
    if knowledge:
        status = knowledge["verification_status"].replace("_", " ")
        answer += f"\n\n— Source: {', '.join(knowledge['providers'])}{' (from memory)' if knowledge['reused'] else ''}; status: {status}."
        if knowledge.get("disagreements"):
            answer += " Note: the models disagreed on some points."
    return answer or "I'm not sure how to help with that yet."


_REPLIES = {
    "process_source": _reply_process,
    "process_folder": _reply_process_folder,
    "status": _reply_status,
    "remember": _reply_remember,
    "forget": lambda s: "Here are the memories that look related. Choose which to delete." if s["facts"]["matches"] else "I couldn't find a matching memory.",
    "publish": _reply_publish,
    "approve": _reply_publish,
    "control": _reply_control,
    "control_info": _reply_control_info,
    "costs": _reply_costs,
    "analytics": _reply_analytics,
    "learning": _reply_learning,
    "edit": _reply_edit,
    "today": _reply_today,
}
for _name in ("greeting", "help", "need_source", "connect", "question", "chat"):
    _REPLIES[_name] = _reply_conversation


# --------------------------------------------------------------------- graph
_graph = None


def get_graph():
    global _graph
    if _graph is None:
        builder = StateGraph(ChatState)
        builder.add_node("understand", understand)
        builder.add_node("recall", recall)
        builder.add_node("act", act)
        builder.add_node("respond", respond)
        builder.add_edge(START, "understand")
        builder.add_edge("understand", "recall")
        builder.add_edge("recall", "act")
        builder.add_edge("act", "respond")
        builder.add_edge("respond", END)
        _graph = builder.compile(checkpointer=get_checkpointer())
    return _graph


def handle_message(conversation_id: uuid.UUID, user, text: str, attachments: list[str] | None = None,
                   timezone: str | None = None, template: str | None = None, *, spoken: bool = False, heard: str = "") -> dict[str, Any]:
    """Persist the user message, run the Brain, persist and return the reply."""
    text = (text or "").strip()[:8000]
    with session_scope() as db:
        conversation = db.get(Conversation, conversation_id)
        if conversation is None or conversation.user_id != user.id:
            raise LookupError("Conversation not found")
        db.add(Message(conversation_id=conversation_id, role="user", content=text,
                       meta={"attachments": attachments or []}))
        if conversation.title == "New conversation" and text:
            conversation.title = text[:60] + ("…" if len(text) > 60 else "")
        conversation.updated_at = utcnow()
    from ..providers import local_ai
    from ..services import daily_report
    from . import attached, companion, knows, notes, orders, smalltalk

    with session_scope() as db:
        before = db.execute(select(Message.meta).where(Message.conversation_id == conversation_id, Message.role == "assistant").order_by(Message.created_at.desc()).limit(1)).scalar() or {}
        lang = smalltalk.language(text, heard=heard, setting=app_settings.get_section(db, "companion").language, before=before.get("lang", ""))
    kept = {"lang": lang, "talk": {"topic": "", "said": (before.get("talk") or {}).get("said") or []}, "asked": "" if spoken else text}
    if not attachments and len(text) <= 120:  # 0.8.6: its own switch comes before everything else
        with session_scope() as db:
            turned = companion.switched(db, user.role, text, lang)
        if turned:
            meta = {"intent": turned["intent"], "understood_by": "local_parser", "actions": [], "cards": [], "memories_used": 0, "renamed": turned.get("renamed"), "power": turned.get("power"), **kept}
            return _keep_reply(conversation_id, turned["text"], meta)
    left_out = 0
    if attachments or (before.get("picture") or {}).get("asset"):  # 0.8.6: words for a picture, or a font of their own
        with session_scope() as db:
            about = attached.answer(db, user, companion.without_name(text, companion.names(db)) or text, attachments or [], before, lang)
            if about is None and attachments:
                photos, fonts, videos = attached.sort_out(db, attachments)
                left_out, attachments = len(photos) + len(fonts), videos
        if about is not None:
            meta = {"intent": "picture" if "picture" in about else "attached", "understood_by": "local_parser", "actions": about["actions"], "cards": about["cards"], "memories_used": 0,
                    **({"picture": about["picture"]} if about.get("picture") else {}), **kept}
            return _keep_reply(conversation_id, about["text"], meta)
    short = companion.called(user.role, text, lang) if len(text) <= 90 and not attachments else None
    if short:
        meta = {"intent": short["intent"], "understood_by": "local_parser", "actions": [], "cards": [], "memories_used": 0, "renamed": short.get("renamed"), **kept}
        return _keep_reply(conversation_id, short["text"], meta)
    if not attachments and len(text) <= 160 and (thanked := re.match(r"\s*(?:(?:bahut|bohot|thank|many)\s+)*(?:shukriya|thanks|thank you|dhanyava?a?d|शुक्रिया|धन्यवाद|थैंक्स|شکریہ)\b[^?؟]*$", text, re.IGNORECASE)) and "," in text and not orders.read_all(text)[0]:
        text = thanked[0].split(",")[0]  # "shukriya yaar, tumne to mera kaam aasan kar diya": thanks, not a question about work
    if not attachments:
        with session_scope() as db:  # 0.8.5: a clear order is done at once, with or without a model
            text = companion.without_name(text, companion.names(db)) or text
            clips = app_settings.get_section(db, "clips")
            found, complete = orders.read_all(text, custom_templates=clips.custom_templates, custom_styles=clips.custom_styles)
            if found and not complete and local_ai.chat_model_ready(db):
                found = []  # part of it needs the model: it reads the whole order
            question = knows.only_asks(text)
            if question:  # 0.8.8: "will the reel go out when the PC is off?" switches nothing off; a page may still be opened
                found = [o for o in found if o.kind == "open"] if complete and knows.answer(text, hindi=lang == "hi") is None else []
            results = [orders.carry_out(db, o, user_id=user.id, role=user.role, conversation_id=str(conversation_id), hindi=lang == "hi", female=companion.gender(db) == "female") for o in found]
        if results:
            did = {"text": " ".join(r["text"] for r in results), "actions": [a for r in results for a in r["actions"]],
                   "cards": [c for i, c in enumerate(c for r in results for c in r["cards"]) if c not in [c for r in results for c in r["cards"]][:i]]}
            if not complete:
                did["text"] += " बाक़ी बात समझ नहीं आई, उसे अलग से बोलिए।" if lang == "hi" else " I didn't get the rest; please say it on its own."
            return _keep_reply(conversation_id, did["text"], {"intent": "order", "understood_by": "local_parser", "actions": did["actions"], "cards": did["cards"], "memories_used": 0, "mood": "happy", "renamed": any(o.kind in ("character", "voice", "set") for o in found) or None, **kept})
        with session_scope() as db:  # 0.8.8: a question about the tool: answered at once, without a model
            female = companion.gender(db) == "female"
            order = intents.parse(text if lang != "hi" else desi.to_english(text)[0]).intent
            stands = order == "control_info" and not knows.bothers(text) and not re.search(r"\bdifference\b|\bwhat (does|do|happens)\b|\bfar[ak]k?\b|\bmatlab\b", text, re.IGNORECASE)  # how it stands now is told there
            an_order = stands or not question and (order == "control" or not knows.asks(text) and order not in ("chat", "question", "edit", "analytics"))
            itself = companion.about_itself(text) and not (question and knows.plainly(text))
            known = None if itself or an_order else knows.answer(text, hindi=lang == "hi", female=female, spoken=spoken, last=before.get("talk"))
            if known is None and (order == "edit" and knows.asks(text) or question and order in ("control", "costs", "need_source", "publish", "schedule", "approve")) and not companion.about_itself(text):
                known = knows.guess(text, hindi=lang == "hi")  # none of these carries out a question: better to ask back
            if known and known["topic"] == "knows:besttime":  # with the hours themselves
                zone, wanted = daily_report.zone_for(db, timezone), intents._platforms(desi.to_english(text)[0].lower())
                known["text"], known["left"] = (smalltalk.voiced(companion.best_hindi(db, zone, wanted), female), "") if lang == "hi" else (companion.answer(db, "what is the best time to post?", intent="question", zone=zone, platforms=wanted)["text"], "")
        if known:
            return _keep_reply(conversation_id, known["text"], {"intent": known["intent"], "understood_by": "local_parser", "actions": [], "cards": known["cards"], "memories_used": 0, "mood": "happy",
                                                                **kept, "talk": {**kept["talk"], "topic": known["topic"], "left": known["left"]}})
    with session_scope() as db:
        text = companion.without_name(text, companion.names(db)) or text
        about_clips = notes.told(text)
        chat = companion.talk(db, text, user=db.get(User, user.id), meta=before, zone=daily_report.zone_for(db, timezone), heard=heard) if not attachments else None
        if chat and chat.get("person") and auth.role_at_least(user.role, "admin"):
            app_settings.update_section(db, "companion", {"person": chat["person"][:24]})
        if chat and (before.get("talk") or {}).get("topic") == "tasks" and chat["topic"] in ("ok", "fine") or (before.get("talk") or {}).get("topic") == "tasks" and smalltalk.keys(text).split(" ")[0] in ("haan", "sunao", "bolo"):
            text, chat = "aaj ke kaam batao", None  # "shall I tell you?" "haan"
    if about_clips and not chat and not attachments:  # "yaad rakhna meri audience teenagers hai": the editing memory reads English orders
        text = f"Remember that {about_clips}"
    if chat:
        meta = {"intent": chat.get("intent") or "talk", "understood_by": "local_parser", "actions": [], "cards": chat.get("cards") or [], "memories_used": 0, "mood": chat["mood"],
                "lang": chat["lang"], "talk": {"topic": chat["topic"], "said": chat["said"]}, "asked": kept["asked"]}
        return _keep_reply(conversation_id, chat["text"], meta)
    with session_scope() as db:
        local_ai.auto_connect(db)  # Ollama running on this PC: connected by itself, for talk too
    state = get_graph().invoke(
        {"conversation_id": str(conversation_id), "user_id": str(user.id), "user_role": user.role, "text": text,
         "timezone": timezone or "", "template": template or "", "lang": lang, "spoken": spoken, "talk": before.get("talk") or {}, "attachments": attachments or [], "actions": [], "cards": [], "facts": {}, "plan": []},
        thread_config(f"chat:{conversation_id}"),
    )
    meta = {"intent": state["parsed"]["intent"], "understood_by": state["parsed"].get("understood_by"),
            "actions": state.get("actions", []), "cards": state.get("cards", []),
            "memories_used": len(state.get("memories", [])), **kept}
    if asked_back := (state.get("facts") or {}).get("knows"):
        meta["talk"] = {**meta["talk"], **asked_back}
    elif unclear := (state.get("facts") or {}).get("unclear"):
        meta["talk"] = {"topic": unclear["topic"], "said": unclear["said"]}
    elif intent_offer := state["parsed"]["intent"] == "greeting" and "सुनाऊँ?" in state["reply"]:
        meta["talk"] = {**meta["talk"], "topic": "tasks" if intent_offer else ""}
    if state["parsed"]["intent"] == "greeting":
        with session_scope() as db:
            if more := companion.brings_up(db, user.id, lang, daily_report.zone_for(db, timezone)):
                state["reply"] = f"{state['reply']} {more}"
                meta["talk"]["topic"] = "notes"
    if left_out:
        state["reply"] += " तस्वीर या फ़ॉन्ट अलग से भेजिए, वह इस वीडियो में नहीं गई।" if lang == "hi" else " I left the picture or font out of this one; send it on its own."
    return _keep_reply(conversation_id, state["reply"], meta)


def _keep_reply(conversation_id: uuid.UUID, reply: str, meta: dict) -> dict[str, Any]:
    from . import smalltalk

    asked = meta.pop("asked", "")
    if re.search(r"[\u0900-\u097f]", reply):  # the voice reads Devanagari; the person reads the letters they write in
        meta["speak"], reply = reply, smalltalk.shown(reply, asked)
    with session_scope() as db:
        message = Message(conversation_id=conversation_id, role="assistant", content=reply, meta=meta)
        db.add(message)
        db.flush()
        message_id = message.id
    return {"id": str(message_id), "role": "assistant", "content": reply, "meta": meta}

