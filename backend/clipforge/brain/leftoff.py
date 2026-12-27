"""0.8.6: where you left off. When you come back the assistant says which video you were on and what is still to do, and it answers
"kal hum kahan ruke the?", "where did we leave off?", "kaunsa kaam baaki hai?" from what CLIPFORGE recorded (projects, clips, posts) and
from the plans you asked it to remember (brain/notes.py). No AI model is needed.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import Clip, Conversation, Message, OutputPackage, Project, Render
from ..services import daily_report
from . import notes

#: away for at least this long: it says where you were when you come back
AWAY = timedelta(hours=3)
#: answers that were only talk don't count as work
_TALK = {"talk", "chat", "called", "rename", "switch", "greeting", "left_off", "question", "help", "tasks"}


# ------------------------------------------------------------------ what was asked
_LAST = r"(?:last|previous|yesterday|before|earlier|pi+ch?h?l[aei]|pehle|pahle|kal|akhri|aakhri|us din|recently|abhi tak|ab tak|so far)"
_DID = r"(?:kya kya (?:tha|thi|the)|kiy[ae]|kiye?|kia|kar rah[aei]|karte|kar chuke|bana ?y[aei]|bana rah[aei]|chal rah[aei]|(?:kaam|video|project|clip|short)\w* (?:kiy[ae]|kia|kar|tha|thi|chal)|doing|working|worked|did|made|making|edit\w*)"
_WE = r"(?:hum|ham|humne|hamne|humare|maine|main|mein|hamara|mera|tum|tumne|aap|aapne|we|i|you|us|our|my)"
_ASK = r"(?:kya|kia|kahan|kaha|kaun\w*|kon\w*|kis\w*|kitna|what|where|which|how far|tell|batao|bata|yaad|remind|show|dikhao)"
_LEFT = (r"\b(?:left|leave) off\b|\bwhere (?:were|was|did|are) (?:we|i|you)\b(?!.*\b(?:born|live|from)\b)|\bwhere .*\b(?:stop|stopped|pause|paused|left)\b|\bpick up where\b|\bcatch me up\b",
         r"\bkaha[nr]? (?:tak )?(?:the|thay|tha|thi|ruk\w*|pah?unch\w*|poh?anch\w*|chho+d\w*|cho+d\w*|chho+r\w*|cho+r\w*|roka|roki|band kiya|tak)\b", r"\bjahan? (?:se |par |pe )?(?:chho+d\w*|cho+d\w*|chho+r\w*|cho+r\w*|ruk\w*|the)\b",
         r"\b(?:kaam|baat|project|video) kahan? (?:tak )?(?:pah?unch\w*|poh?anch\w*|ruk\w*|tha|thi|chho+\w*|cho+\w*)", r"\bcontinue (?:where|from where|our|my|the) \w*")
_TODO = (r"\b(?:baa?ki|baqi|baqaya|pending|unfinished|incomplete|adhur[aei]|adhoor[aei]|remaining|outstanding|reh ga[iy]\w*|rah ga[iy]\w*|rehta hai|rehte hain|still (?:to do|left|open|need\w*|have to)|left to do|left to finish|yet to|not done|haven't (?:done|finished)|still have)\b")
_WHICH = r"\b(?:kaun ?s?[aei]?\w*|kon ?s?[aei]?\w*|kis\w*|which|whose|what)\b"
_THING = r"\b(?:videos?|podcasts?|interviews?|shorts?|clips?|reels?|vlogs?|kaam|projects?|recording)\b"
_NOT = re.compile(r"\b(?:aaj|today|post\w*|publish\w*|upload\w*|schedul\w*|disk|space|storage|budget|credit|quota|battery|exam|interview|birthday|minutes?|seconds?)\b")


def _plain(text: str) -> str:
    line = notes.plain(text).lower()
    return " ".join(re.sub(r"[^\w\s']", " ", line).split())


def asked(text: str) -> str:
    """"left": what were we doing; "todo": what is still open; "" for anything else."""
    if not text or len(text) > 140 or re.search(r"https?:|\bclip \d", text.lower()):
        return ""
    low = _plain(text)
    if len(low.split()) < 2 or re.search(r"\b(?:where|how) (?:do|can|would) i\b|\bis there (?:a|any) way\b|\bkarna kya hoga\b|\bkya karna (?:hoga|padega)\b|\b(?:kitn[aei] (?:time|waqt|samay|der|tym|taim)|how (?:much|long) (?:time|longer)|time left)\b", low):  # how long a video still takes
        return ""
    if any(re.search(p, low) for p in _LEFT):
        return "left"
    if re.search(_WHICH, low) and re.search(_THING, low):  # "kis video ke shorts abhi post nahi kiye?", "whose podcast was I cutting yesterday?"
        if re.search(r"\b(?:shorts?|clips?|reels?)\b", low) and re.search(r"\b(?:unposted|unpublished|taiyar|tayyar|ready|waiting)\b|\b(?:post\w*|publish\w*|upload\w*)\b.*\b(?:nahi|baa?ki|baqi|left|yet|reh|rah|pending|hain?|hone)\b|\b(?:nahi|not|haven't|baa?ki|baqi|left|yet to|still)\b.*\b(?:post\w*|publish\w*|upload\w*)\b", low):
            return "todo"
        if re.search(rf"\b{_LAST}\b", low) and re.search(r"\b(?:tha|thi|the|thay|kiy[aei]|kia|kaat\w*|bana\w*|kaam|work\w*|cut\w*|edit\w*|mak\w*|made|did|do)\b", low) and not re.search(r"\b(?:post\w*|publish\w*|upload\w*|views|chali|best|exam)\b", low):
            return "left"
    question = re.search(rf"\b{_ASK}\b", low) or text.strip().endswith(("?", "؟"))
    if question and re.search(_TODO, low) and not _NOT.search(low):
        return "todo"
    if question and re.search(rf"\b{_LAST}\b", low) and re.search(rf"\b{_DID}\b", low) and (re.search(rf"\b{_WE}\b", low) or re.search(r"^(?:\w+ ){0,3}kya (?:kar|bana|chal) rah\w* (?:the|thay|tha|thi)$", low) or re.search(r"\b(?:kaam|video|project|chal rah\w*|kis (?:par|pe|cheez))\b", low)) and not re.search(r"\bwhat happened\b|\b(?:exam|interview|post\w*|upload\w*|publish\w*|report)\b", low):
        return "left"
    if re.search(r"\b(?:last|previous|pi+ch?h?l[aei]|akhri|aakhri|latest)\b.*\b(?:video|project|kaam|work|short|shorts|clip|clips|task)\b", low) and question and not re.search(r"\b(?:banao|bana do|karo|kar do|post|delete|hatao|make|edit it)\b", low):
        return "left"
    if re.search(r"\b(?:remind|yaad (?:dila\w*|karo|karwao)|batao|bata)\b.*\b(?:working on|doing|kar rah\w*|chal rah\w*|kaam|last time|pi+ch?h?l[aei])\b", low) and re.search(rf"\b(?:{_WE[3:-1]}|{_LAST[3:-1]}|the|thay|tha)\b", low) and not _NOT.search(low):
        return "left"
    return ""


# ------------------------------------------------------------------ what is known
def last_work(db: Session, user_id, before: datetime | None = None) -> dict | None:
    """The video worked on last, and how far it came."""
    mine = select(Project).where(or_(Project.user_id == user_id, Project.user_id.is_(None)))
    if before:
        mine = mine.where(Project.created_at < before)
    project = db.execute(mine.order_by(Project.updated_at.desc()).limit(1)).scalars().first()
    if project is None:
        return None
    clips = db.execute(select(Clip.id).where(Clip.project_id == project.id)).scalars().all()
    ready = db.execute(select(func.count(func.distinct(Render.clip_id))).join(Clip, Clip.id == Render.clip_id).where(Clip.project_id == project.id, Render.status == "done")).scalar_one() if clips else 0
    packages = db.execute(select(OutputPackage.clip_id, OutputPackage.status).join(Clip, Clip.id == OutputPackage.clip_id).where(Clip.project_id == project.id)).all()
    posted = {c for c, s in packages if s in ("published", "in_inbox")}
    planned = {c for c, s in packages if s == "scheduled"} - posted
    return {"id": str(project.id), "title": daily_report.cut(project.title or "your video", 60), "status": project.status, "at": project.updated_at, "clips": len(clips), "ready": ready,
            "posted": len(posted), "planned": len(planned), "open": max(0, ready - len(posted | planned))}


def last_words(db: Session, user_id, before: datetime) -> tuple[str, datetime] | None:
    """The last thing the owner asked for that was work, in an earlier talk."""
    rows = db.execute(select(Message).join(Conversation, Conversation.id == Message.conversation_id).where(Conversation.user_id == user_id, Message.created_at < before)
                      .order_by(Message.created_at.desc()).limit(60)).scalars().all()
    answered: dict[uuid.UUID, Message] = {}
    for m in rows:  # newest first
        if m.role == "assistant":
            answered[m.conversation_id] = m
        elif m.role == "user" and (a := answered.get(m.conversation_id)) is not None and (a.meta or {}).get("intent") not in _TALK and 6 <= len(m.content.strip()) and "http" not in m.content:
            return daily_report.cut(" ".join(m.content.split()), 80), m.created_at
    return None


def _when(at: datetime, now: datetime, zone, hindi: bool) -> str:
    days = (now.astimezone(zone).date() - at.astimezone(zone).date()).days
    if hindi:
        return "आज" if days <= 0 else "कल" if days == 1 else "परसों" if days == 2 else f"{days} दिन पहले"
    return "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago"


def _how_far(work: dict, hindi: bool) -> str:
    n, left = work["ready"], work["open"]
    if work["status"] == "failed":
        return "वो पूरा नहीं हो पाया था।" if hindi else "It didn't work out."
    if not n:
        return "उसके शॉर्ट्स अभी तैयार नहीं हैं।" if hindi else "Its Shorts aren't ready yet."
    if hindi:
        made = f"{n} शॉर्ट्स तैयार हैं" if n > 1 else "एक शॉर्ट तैयार है"
        rest = "सब पोस्ट हो चुके हैं" if not left and work["posted"] else "सब शेड्यूल पर हैं" if not left else "अभी एक भी पोस्ट नहीं हुआ" if left == n else f"{left} अभी पोस्ट नहीं हुए"
        return f"{made}, {rest}।"
    made = f"{n} Shorts are ready" if n > 1 else "One Short is ready"
    rest = "all of them are posted" if not left and work["posted"] else "all of them are scheduled" if not left else "none is posted yet" if left == n else f"{left} not posted yet"
    return f"{made}, {rest}."


def plans(db: Session, user_id, today) -> list[dict]:
    """What the owner asked it to remember and has not happened yet: plans first, by day."""
    kept = [f for f in notes.load(db, user_id)["facts"] if f["kind"] in ("note", "event") and (not f["day"] or f["day"] >= today.isoformat()) and (f["day"] or notes.is_plan(f["value"]))]
    return sorted(kept, key=lambda f: f["day"] or "9999")


def text(db: Session, user_id, *, zone, hindi: bool, female: bool = False, what: str = "left", now: datetime | None = None) -> tuple[str, dict | None]:
    """What to say, and the project it is about."""
    now = now or utcnow()
    work, words, todo = last_work(db, user_id), last_words(db, user_id, now - timedelta(minutes=5)), plans(db, user_id, now.astimezone(zone).date())
    lines = []
    if work and what == "left":
        when = _when(work["at"], now, zone, hindi)
        lines.append(f"{when[:1].upper()}{when[1:]} we were on “{work['title']}”. {_how_far(work, False)}" if not hindi else f"{when} हम “{work['title']}” पर थे। {_how_far(work, True)}")
    elif work and (work["open"] or not work["ready"] and work["status"] != "failed"):
        lines.append(f"“{work['title']}”: {_how_far(work, hindi)}")
    if words and what == "left":
        lines.append(f"आपने आख़िर में कहा था: “{words[0]}”।" if hindi else f"The last thing you asked for: “{words[0]}”.")
    if todo:
        said = "; ".join(notes.line(f, now.astimezone(zone).date(), hindi).rstrip("।.") for f in todo[:3])
        lines.append(f"और याद रखने को कहा था: {said}।" if hindi else f"And you asked me to remember: {said}.")
    if not lines:
        if work is None:
            return ("अभी तक हमने कोई वीडियो नहीं बनाया। एक लिंक या फ़ाइल दीजिए, शुरू करते हैं।" if hindi else "We haven't made a video yet. Give me a link or a file and we'll start."), None
        return (f"कुछ बाक़ी नहीं है। “{work['title']}” पूरा हो चुका है।" if hindi else f"Nothing is left to do. “{work['title']}” is finished."), work
    if work and work["open"]:
        lines.append("वहीं से आगे चलें?" if hindi else "Shall we go on from there?")
    return " ".join(lines), work


def welcome(db: Session, user_id, *, zone, hindi: bool, now: datetime | None = None) -> str:
    """One sentence for somebody who comes back after a while; "" when there is nothing to say, or it was said already."""
    return welcomes(db, user_id, zone=zone, now=now).get("hi" if hindi else "en", "")


def welcomes(db: Session, user_id, *, zone, now: datetime | None = None) -> dict[str, str]:
    """The same in both languages, ``{"en", "hi", "href"}``; empty when there is nothing to say. Said once a day for one piece of work."""
    now = now or utcnow()
    work = last_work(db, user_id)
    if work is None or not (work["open"] or not work["ready"] and work["status"] not in ("failed", "cancelled")):
        return {}
    last = db.execute(select(func.max(Message.created_at)).join(Conversation, Conversation.id == Message.conversation_id).where(Conversation.user_id == user_id, Message.role == "user", Message.created_at < now - timedelta(minutes=2))).scalar()
    since = max([t for t in (last, work["at"]) if t is not None])
    if now - since < AWAY:
        return {}
    kept = notes.load(db, user_id)
    mark = f"{work['id']}:{work['open']}:{now.astimezone(zone).date()}"
    if kept.get("welcomed") == mark:
        return {}
    kept["welcomed"] = mark
    notes.save(db, user_id, kept)
    return {"hi": f"पिछली बार हम “{work['title']}” पर थे। {_how_far(work, True)} वहीं से आगे चलें?",
            "en": f"Last time we were on “{work['title']}”. {_how_far(work, False)} Shall we go on from there?", "href": f"/videos/{work['id']}"}
