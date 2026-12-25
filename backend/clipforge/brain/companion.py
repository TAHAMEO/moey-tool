"""The assistant's character (0.8.4): what it says by itself, and what it knows about itself.

It has a name (Chiku or Mishti, or whatever the owner calls it), greets by the time of day with the day's tasks, says
what is being worked on right now and what it does next, and tells when something is finished, failed or needs the
owner. Everything it says comes from what CLIPFORGE recorded; no AI model is needed for any of it.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import Clip, Job, OutputPackage, Project, Publication, SocialAccount
from ..ingestion.urls import display_name
from ..services import app_settings, daily_report

NAMES = {"chiku": "Chiku", "mishti": "Mishti"}


def name(db: Session) -> str:
    s = app_settings.get_section(db, "companion")
    return s.name.strip() or NAMES[s.character]


def names(db: Session) -> list[str]:
    """What it answers to: the name the owner gave it (0.8.5: only that one), else its character's."""
    return [name(db)]


_NAMING = [re.compile(p, re.IGNORECASE) for p in (
    (r"^(?:ok(?:ay)?,? |now |so )*(?:your (?:new )?name (?:is|will be)(?: now)?|i(?:'ll| will)? (?:call|name) you|i(?:'m| am) (?:calling|naming) you|"
    r"(?:change|set) your name to|rename (?:yourself|you) (?:to|as)|you are called)\s+(?P<n>.+)$"),
    r"^(?:aaj se |ab se |ab )*(?:tum(?:hara|hari|ara)|aap ?ka|ter[ai]|apna) (?:naya )?na+m (?P<n>.+?)(?: (?:hai|he|h|hoga|rakh\w*|kar ?do|karo|ho ?ga))+(?: .{0,12})?$",
    r"^(?:आज से |अब से |अब )*(?:तुम्हारा|आपका|तेरा|अपना) (?:नया )?नाम (?P<n>.+?)(?: (?:है|होगा|रख\S*|कर दो|दो|लो|दिया))+$",
    r"^(?:آج سے |اب سے |اب )*(?:تمہارا|آپ کا|تیرا|اپنا) (?:نیا )?نام (?P<n>.+?)(?: (?:ہے|ہوگا|رکھ\S*|کر دو|دو|لو|دیا))+$")]
_NO_NAME = re.compile(r"^(what|who|kya|kia|kaun|kon|क्या|कौन|کیا|کون|not|nice|good|cute|bad|great|funny|the|a|an|bohat|bahut|acc?ha|mujhe|bata\w*)(?=\s|$)", re.IGNORECASE)


def new_name(text: str) -> str | None:
    """"Your name is Raja now", "tumhara naam Raja hai" -> "Raja"; None when it is no naming."""
    text = " ".join((text or "").split()).strip(" .!।۔")
    if len(text) > 90 or "?" in text or "؟" in text:
        return None
    for form in _NAMING:
        found = form.match(text)
        if found:
            given = re.sub(r"\s+(now|from now on|from today|ab se|aaj se|okay|ok|please)$", "", found["n"].strip(" .!,:;\"“”'‘’"), flags=re.IGNORECASE).strip(" .!,:;\"“”'‘’")
            if 1 < len(given) <= 24 and len(given.split()) <= 3 and re.search(r"[^\W\d_]", given) and not _NO_NAME.match(given) and not re.search(r"[<>{}\n]", given):
                return given if any(c.isupper() for c in given) or not given.isascii() else given.title()
    return None


def gender(db: Session) -> str:
    s = app_settings.get_section(db, "companion")
    return s.voice_gender if s.voice_gender != "character" else "female" if s.character == "mishti" else "male"


def part_of_day(hour: int) -> str:
    return "Good morning" if 5 <= hour < 12 else "Good afternoon" if 12 <= hour < 17 else "Good evening" if 17 <= hour < 22 else "Hello, night owl"


# ------------------------------------------------------------------ work going on
#: (what it is doing, what comes next) by a job's or project's label
STEPS: tuple[tuple[str, str, str], ...] = (
    ("access", "checking that I can open the video", "downloading it"),
    ("download", "downloading the video", "listening to every word"),
    ("fetching", "fetching the video", "listening to every word"),
    ("preparing", "preparing the video", "listening to every word"),
    ("transcrib", "listening and writing down every word", "picking the best moments"),
    ("analy", "watching the picture: faces, scenes and movement", "picking the best moments"),
    ("highlight", "picking the strongest moments", "editing them"),
    ("render", "editing the Shorts: framing, captions and sound", "the quality check"),
    ("quality", "checking the finished Shorts", "showing them to you"),
    ("live", "watching the live stream", "cutting its best moments"),
    ("upload", "uploading the video", "waiting for the platform to confirm"),
    ("publish", "posting your Shorts", "waiting for the platform to confirm"),
)


def step_words(label: str) -> tuple[str, str]:
    low = (label or "").lower()
    for key, now, then in STEPS:
        if key in low:
            return now, then
    return (low or "working on it"), ""


def working_on(db: Session, limit: int = 3) -> list[dict]:
    rows = db.execute(select(Job).where(Job.parent_id.is_(None), Job.status.in_(("running", "waiting", "queued")),
                                        Job.type.in_(("workflow.video", "workflow.publish", "media.render", "live.process")))
                      .order_by(Job.created_at).limit(20)).scalars().all()
    out = []
    for job in rows:
        waiting = ((job.checkpoint or {}).get("waiting") or {}).get("type")
        if waiting in ("approval", "live_wait") or (job.status == "queued" and job.run_after > utcnow() + timedelta(minutes=1)):
            continue
        project = db.get(Project, job.project_id) if job.project_id else None
        label = (project.status_label if project is not None and job.type == "workflow.video" else None) or job.status_label
        now, then = step_words("publish" if job.type == "workflow.publish" else "render" if job.type == "media.render" else label)
        if job.status == "queued":
            now, then = "waiting for its turn", "starting"
        out.append({"job_id": str(job.id), "project_id": str(job.project_id) if job.project_id else None,
                    "title": daily_report.cut(project.title or "your video", 60) if project else "your video",
                    "now": now, "next": then, "progress": round(float(job.progress or 0), 3), "queued": job.status == "queued"})
    out.sort(key=lambda w: w["queued"])
    return out[:limit]


def minutes(seconds: float) -> str:
    m = max(1, round(seconds / 60))
    return "about a minute" if m == 1 else f"about {m} minutes" if m < 100 else f"about {round(m / 60, 1):g} hours"


def time_left(db: Session) -> str:
    """How long the running work still takes, from the same estimate as the time bar."""
    from ..jobs import eta

    items = working_on(db, 20)
    if not items:
        return "Nothing is running right now. How long a video takes depends on its length: you see the estimate as soon as I start."
    lines = []
    for w in [i for i in items if not i["queued"]][:3]:
        job = db.get(Job, uuid.UUID(w["job_id"]))
        left = eta.estimate(db, job) if job is not None else None
        lines.append(f"“{w['title']}” should be ready in {minutes(left['remaining_s'])}." if left and left.get("remaining_s") else
                     f"“{w['title']}”: I'm {w['now']}. I can't tell the time yet.")
    waiting = sum(i["queued"] for i in items)
    if waiting:
        lines.append(f"{'One more video is' if waiting == 1 else f'{waiting} more videos are'} waiting for {'its' if waiting == 1 else 'their'} turn after that.")
    return "\n".join(lines) + "\nIt's an estimate; I'll tell you when it's done."


def work_text(items: list[dict]) -> str:
    if not items:
        return "Nothing is running right now, so I'm free."
    lines = []
    for w in items:
        done = f" ({round(w['progress'] * 100)}%)" if w["progress"] >= 0.01 else ""
        lines.append(f"“{w['title']}”: I'm {w['now']}{done}." + (f" Next: {w['next']}." if w["next"] else ""))
    return "\n".join(lines)


# ------------------------------------------------------------------ tasks and greeting
def tasks(db: Session, zone, now: datetime | None = None) -> list[dict]:
    """Today's list: what needs the owner, then what I do by myself."""
    now = now or utcnow()
    out = [{"who": "you", "text": n["title"], "detail": n["detail"], "href": (n.get("action") or {}).get("href")}
           for n in daily_report._needs_you(db, now)][:5]
    if not db.execute(select(SocialAccount.id).where(SocialAccount.status == "connected").limit(1)).first():
        out.append({"who": "you", "text": "Connect YouTube or Instagram", "detail": "Then I can post for you.", "href": "/settings#connections"})
    for w in working_on(db):
        out.append({"who": "me", "text": f"{w['now'][:1].upper()}{w['now'][1:]}: “{w['title']}”", "detail": f"Next: {w['next']}" if w["next"] else "",
                    "href": f"/videos/{w['project_id']}" if w["project_id"] else None})
    end = daily_report.bounds(now.astimezone(zone).date(), zone)[1]
    due = db.execute(select(OutputPackage, Clip).join(Clip, Clip.id == OutputPackage.clip_id)
                     .where(OutputPackage.status == "scheduled", OutputPackage.scheduled_at >= now, OutputPackage.scheduled_at < end)
                     .order_by(OutputPackage.scheduled_at).limit(5)).all()
    for package, clip in due:
        at = package.scheduled_at.astimezone(zone)
        out.append({"who": "me", "text": f"Post “{daily_report.cut(clip.title or 'a Short', 50)}” to {display_name(package.platform)} at {at:%H:%M}",
                    "detail": "", "href": "/schedule"})
    if not db.execute(select(Project.id).limit(1)).first():
        out.append({"who": "you", "text": "Give me your first video", "detail": "Paste a link or attach a file in Brain Chat.", "href": "/"})
    return out


def tasks_text(items: list[dict]) -> str:
    yours, mine = [t for t in items if t["who"] == "you"], [t for t in items if t["who"] == "me"]
    parts = []
    if yours:
        parts.append("For you:\n" + "\n".join(f"• {t['text']}" for t in yours))
    if mine:
        parts.append("I'm taking care of:\n" + "\n".join(f"• {t['text']}" for t in mine))
    return "\n\n".join(parts) or "Your list is empty. Send me a video and I'll make Shorts from it."


def greeting(db: Session, *, zone, person: str = "", now: datetime | None = None) -> str:
    local = (now or utcnow()).astimezone(zone)
    who = f", {person}" if person else ""
    items = tasks(db, zone, now)
    yours = sum(t["who"] == "you" for t in items)
    text = f"{part_of_day(local.hour)}{who}! I'm {name(db)}."
    mine = working_on(db, 1)
    if mine:
        text += f" I'm {mine[0]['now']} for “{mine[0]['title']}”."
    if yours:
        text += f" {'One thing needs' if yours == 1 else f'{yours} things need'} you: {next(t['text'] for t in items if t['who'] == 'you')}."
    elif not mine:
        text += " Everything is done. Send me a video whenever you like."
    return text


# ------------------------------------------------------------------ news since the last look
def news(db: Session, since: datetime, *, limit: int = 6) -> list[dict]:
    """What finished, was posted, failed or began to wait for the owner after ``since``, oldest first."""
    out = []
    # A little overlap covers a transaction that committed after the last look; the ids stop anything being said twice.
    since = max(since, utcnow() - timedelta(hours=12)) - timedelta(seconds=20)
    jobs = db.execute(select(Job).where(Job.type.in_(("workflow.video", "media.render", "live.process")), Job.parent_id.is_(None),
                                        Job.updated_at > since, Job.status.in_(("completed", "failed", "waiting")))
                      .order_by(Job.updated_at).limit(30)).scalars().all()
    for job in jobs:
        project = db.get(Project, job.project_id) if job.project_id else None
        title = daily_report.cut(project.title or "your video", 60) if project else "your video"
        href = f"/videos/{job.project_id}" if job.project_id else "/videos"
        waiting = ((job.checkpoint or {}).get("waiting") or {})
        base = {"id": f"{job.id}:{job.status}:{waiting.get('type', '')}", "at": job.updated_at.isoformat(), "href": href,
                "project_id": str(job.project_id) if job.project_id else None}
        if job.status == "waiting":
            if waiting.get("type") == "approval":
                n = len({p.get("rank") for p in waiting.get("packages") or []})
                out.append({**base, "kind": "ready", "text": f"{'Your Short is' if n == 1 else f'{n} Shorts are' if n else 'Your Shorts are'} "
                                                             f"ready from “{title}”. Have a look and tell me to post them."})
        elif job.status == "failed":
            why = daily_report.cut(str((job.error or {}).get("message") or "something went wrong"), 160)
            out.append({**base, "kind": "problem", "text": f"“{title}” didn't work: {daily_report.sentence(why)}"})
        elif job.type == "media.render":
            out.append({**base, "kind": "done", "text": f"I've re-made the clip from “{title}”."})
        elif project is not None and project.status in ("ready", "completed"):
            out.append({**base, "kind": "ready", "text": f"“{title}” is finished. Your clips are ready."})
    posts = db.execute(select(Publication, OutputPackage, Clip).join(OutputPackage, OutputPackage.id == Publication.package_id)
                       .join(Clip, Clip.id == OutputPackage.clip_id)
                       .where(Publication.updated_at > since, Publication.status.in_(("published", "failed")))
                       .order_by(Publication.updated_at).limit(20)).all()
    for publication, _package, clip in posts:
        title, where = daily_report.cut(clip.title or "your Short", 60), display_name(publication.platform)
        moment = publication.published_at if publication.status == "published" else publication.updated_at
        if moment is None or moment <= since:
            continue  # only its numbers were refreshed
        base = {"id": f"{publication.id}:{publication.status}:{publication.attempts}", "at": moment.isoformat(), "project_id": str(clip.project_id)}
        if publication.status == "published":
            out.append({**base, "kind": "posted", "href": publication.external_url or f"/videos/{clip.project_id}",
                        "text": f"“{title}” is live on {where}!"})
        else:
            why = daily_report.sentence(daily_report.cut(publication.last_error or "the platform refused it", 160))
            out.append({**base, "kind": "problem", "href": "/today", "text": f"“{title}” didn't go out on {where}: {why}"})
    out.sort(key=lambda n: n["at"])
    return out[-limit:]


# ------------------------------------------------------------------ what it knows about itself
YES, NO, PARTLY = "Yes", "No", "Partly"
#: (words asked about, answer, explanation)
ABILITIES: tuple[tuple[str, str, str], ...] = (
    (r"whats\s?app", YES, ("I can write to you on WhatsApp when Shorts are ready, posted or need you, and you can answer me there. "
     "Set it up in Settings → Assistant and phone. It needs one reply from you, and WhatsApp lets me write freely for 24 hours after each message of yours.")),
    (r"telegram", YES, "I can write to you on Telegram and take orders there. Set it up in Settings → Assistant and phone."),
    (r"voice[- ]?over|narrat|read .*(aloud|out)|speak over", YES, ("I can speak a text over a clip with a voice made on this computer, in English, Hindi or Urdu. "
     "Open a clip → Voice & dubbing.")),
    (r"\bdub|translate .*(voice|audio|video|clip)|another language", YES, ("I can dub a clip into English, Hindi or Urdu: I translate what is said and speak it in "
     "that language, fitted to the original timing. It is a new voice, not the speaker's own, and lips are not changed. Translating needs a local or connected AI model.")),
    (r"eye[- ]?contact|look(ing)? (at|into) the camera|gaze", NO, ("I can't change where somebody looks: that redraws a real person's eyes, and it often looks wrong. "
     "What I do instead is keep the speaker's eyes at the height viewers look at (Eye focus).")),
    (r"clone|(my|his|her|their|speaker'?s) own voice|same voice|deep ?fake|face swap|lip[- ]?sync", NO, ("I don't copy anybody's voice or face. I use voices made for "
     "reading, and I say so.")),
    (r"private|password|login wall|members?[- ]only|bypass|captcha", NO, "I only use videos that are public, yours or shared with you. I don't get around a login or a block."),
    (r"tik ?tok", YES, "I can post to TikTok, or put the video in your TikTok inbox as a draft. Connect it in Settings → Accounts."),
    (r"guarantee|go viral|make .* viral|million views", NO, ("nobody can promise views. I pick the strongest moments, start on the hook, keep the pace up and "
     "post at good hours, then learn from your own numbers.")),
    (r"split[- ]?screen|two (people|speakers)|podcast|interview", YES, "with two people in the picture I show whoever is talking, large, and both when they talk together."),
    (r"silent|no (sound|speech|voice|audio)|without (sound|voice|speech|audio|talking)", YES, ("for a video without speech I pick the liveliest part from the picture, "
     "and can add music, words on screen or a voice-over.")),
    (r"\b(4k|2160|ultra hd)\b", PARTLY, "I read 4K videos in full and use the extra detail when I zoom in. The finished Shorts are 1080 × 1920, which is what YouTube and Instagram play."),
    (r"live ?stream|\blive\b", YES, "give me the link of a public live stream and I cut its best moments while it runs."),
    (r"captions?|subtitles?", YES, "I write captions word by word in many styles. Look at Templates to see each one."),
    (r"thumbnails?|cover", YES, "every Short gets a cover from its best frame, and you can change it."),
    (r"music|songs?", YES, "I can put your own music under a clip and lower it while somebody talks. I don't take copyrighted songs from the internet."),
    (r"(meme|sticker|emoji)s?", YES, "I add memes, stickers and funny sounds where they fit. See Video editing → Memes."),
    (r"schedul|post|publish|upload", YES, ("I post to YouTube and Instagram, and to TikTok, Facebook and others once connected, now or at a time you choose. "
     "Say “post clip 2 tomorrow at 6 pm” or “post them at the best time”.")),
    (r"hindi|urdu|hinglish|language", YES, "write or talk to me in English, Hindi, Urdu or Hinglish; I answer in English. Captions work in all of them."),
    (r"offline|without internet|internet", PARTLY, "finding moments, editing, captions and voices run on this computer. Downloading a link and posting need the internet."),
    (r"free|cost|paid|money|price", YES, "everything I do on this computer is free. Paid AI services are only used if you connect one and allow it."),
    (r"edit|cut|trim|zoom|crop|shorts?|reels?|clips?", YES, ("send me a long video and I find the best moments, cut them to 9:16, follow the speaker, add captions, "
     "clean the sound and check the result.")),
)
_CAN = re.compile(r"\b(can|could|are|will|do|does|is it possible|able)\b.{0,12}\b(you|u|i|it|clipforge|we|to)\b", re.IGNORECASE)


#: what is asked about, when it was written in Hindi or Urdu letters
_TOPICS = (("व्हाट्स|वॉट्स|واٹس", "whatsapp"), ("टेलीग्राम|ٹیلی ?گرام", "telegram"), ("आई ?कॉन्टैक्ट|आई ?कांटेक्ट|आँख|آئی ?کانٹیکٹ|آنکھ", "eye contact"),
           ("डबिंग|डब |ڈبنگ|ڈب ", "dubbing"), ("वॉइस ?ओवर|وائس ?اوور", "voice-over"), ("टिकटॉक|ٹک ?ٹاک", "tiktok"), ("वायरल|وائرل", "go viral"),
           ("कैप्शन|کیپشن", "captions"), ("म्यूजिक|गाना|میوزک|گانا", "music"), ("पोस्ट|پوسٹ", "post"))


def ability(text: str, *, asked: bool = False) -> str | None:
    """"Can you …?" answered straight, yes or no, without an AI model. ``asked``: it is known to be such a question."""
    if not asked and not _CAN.search(text or ""):
        return None
    text += "".join(f" {topic}" for words, topic in _TOPICS if re.search(words, text))
    for pattern, verdict, why in ABILITIES:
        if re.search(pattern, text, re.IGNORECASE):
            return f"{verdict}. {why[:1].upper()}{why[1:]}"
    return None


def ability_list() -> str:
    return ("Here is what I do:\n• Find the best moments of a long video, live stream or silent video and cut them into Shorts\n"
            "• Follow whoever is talking, add captions, zooms, B-roll, memes, music and sound effects\n"
            "• Speak a text over a clip, or dub it into English, Hindi or Urdu\n"
            "• Post to YouTube, Instagram and more, now, later or at the best time\n"
            "• Tell you on WhatsApp or Telegram when something is ready\n\n"
            "What I don't do: copy a real person's voice or face, change where somebody looks, open private videos, or promise views.\n\n"
            "Talk to me in English, Hindi, Urdu or Hinglish. For example: “make 5 Shorts from this link”, “post clip 2 tomorrow at 6 pm”, "
            "“what are you doing?”, “what are my tasks?”.")


_TASKS = re.compile(r"\b(my|the|today'?s|our) (tasks?|to-?dos?|work|list|plan|schedule)\b|\bwhat (should|do) i (do|have to do)\b|\bwhat'?s (next|the plan)\b", re.IGNORECASE)
_DOING = re.compile(r"\bwhat (are|r) (you|u) (doing|working on|up to)\b|\bhow far\b|\bwhat'?s running\b", re.IGNORECASE)
_WHO = re.compile(r"\b(who are you|your name|what are you called|introduce yourself)\b|\b(tum(hara|hari|ara)?|aap(ka)?|tera|apna) (ka )?(naam|kaun|kon)\b|"
                  r"(तुम्हारा|आपका|तेरा|अपना) नाम|(तुम|आप) कौन|(تمہارا|آپ کا|اپنا) نام|(تم|آپ) کون", re.IGNORECASE)
#: how long the running work still takes, in English, Hinglish, Hindi and Urdu letters
_LONG = re.compile(r"\bhow (long|much (longer|time))\b|\bwhen (will|is|are)\b.{0,40}\b(ready|done|finish(ed)?|complete)\b|"
                   r"\bkitn[aie] (der|dair|time|waqt|samay|minute?)\b|\bkab (tak )?.{0,20}(ready|taiy?ar|tayy?ar|khatam|complete|ban(e|i|a)|ho(ga|gi|ge|nge))|"
                   r"कितनी देर|कितना (टाइम|समय|वक्त|वक़्त)|कब (तक )?.{0,20}(रेडी|तैयार|खत्म|ख़त्म|बने|होगा|होगी|होंगे)|کتنی دیر|کتنا (ٹائم|وقت)|کب (تک )?.{0,20}(ریڈی|تیار|ختم|بنے|ہوگا|ہوگی|ہو جائے)", re.IGNORECASE)
_HOW_DESI = re.compile(r"\b(kaise|kaisi|kese|kesi) (ho|hain|hai)\b|\bkya haal\b|(कैसे|कैसी) (हो|हैं)|क्या हाल|(کیسے|کیسی) (ہو|ہیں)|کیا حال", re.IGNORECASE)
_HOW = re.compile(r"\bhow (are|r) (you|u)\b|\bhow'?s it going\b|\bhow do you feel\b", re.IGNORECASE)
_THANKS = re.compile(r"^\W*(thanks?|thank you|shukriya|dhanyavaa?d|great job|good job|well done|nice|awesome|love it|perfect)\b", re.IGNORECASE)
_BYE = re.compile(r"\b(good night|bye|goodbye|see you|talk later)\b", re.IGNORECASE)
_BEST = re.compile(r"\b(best|right|good|perfect|peak)\s+(posting\s+)?(times?|hours?)\b|\bwhen (should|to|do|can|is it best)\b.{0,20}\bpost", re.IGNORECASE)


def answer(db: Session, text: str, *, raw: str = "", intent: str, zone, person: str = "", platforms: list[str] | None = None,
           now: datetime | None = None) -> dict | None:
    """The character's own answer: ``{"text", "cards"}``, or None when this is not for it."""
    from ..publishing import best_time

    text = (text or "").strip()
    short = len(text) < 90
    if intent in ("question", "chat", "need_source") and _BEST.search(text):
        wanted = [p for p in platforms or [] if p in best_time.STUDIES] or ["youtube", "instagram"]
        return {"text": best_time.answer(db, wanted, zone, now=now), "cards": [{"type": "link", "href": "/schedule", "label": "Open Schedule"}]}
    if len(raw or text) < 90 and _LONG.search(raw or text) and intent not in ("publish", "schedule"):
        return {"text": time_left(db)}
    if len(raw) < 60 and _WHO.search(raw):
        text = "who are you"
    elif len(raw) < 60 and _HOW_DESI.search(raw):
        text = "how are you"
    if short and _WHO.search(text):
        return {"text": f"I'm {name(db)}, your video assistant. I live in this app and on your computer. Give me a long video and I'll turn it into Shorts, "
                        "keep an eye on everything, and tell you when it's ready."}
    if short and _TASKS.search(text):
        return {"text": tasks_text(tasks(db, zone, now)), "cards": [{"type": "link", "href": "/today", "label": "Open today"}]}
    if short and _DOING.search(text):
        return {"text": work_text(working_on(db))}
    if short and _HOW.search(text):
        w = working_on(db, 1)
        return {"text": "I'm great, thanks for asking! " + (f"Busy {w[0]['now']} for “{w[0]['title']}”." if w else "Ready for your next video. How about you?")}
    if short and _THANKS.search(text) and intent in ("chat", "greeting"):
        return {"text": "Happy to help! What shall we make next?"}
    if short and _BYE.search(text):
        w = working_on(db, 1)
        return {"text": ("Good night! I'll keep working" if "night" in text.lower() else "See you soon! I'll keep working") + (f" on “{w[0]['title']}”." if w else " on anything you've scheduled, as long as this computer stays on.")}
    if intent == "greeting":
        return {"text": greeting(db, zone=zone, person=person, now=now)}
    if raw and raw != text and text == "what can you do?":  # "kya tum WhatsApp par message bhej sakte ho?"
        known = ability(raw, asked=True)
        if known:
            return {"text": known}
    if intent == "help" or re.search(r"\bwhat (all )?(can|can't|cannot) you\b", text, re.IGNORECASE):
        return {"text": ability_list()}
    if intent in ("question", "chat"):
        known = ability(text)
        if known:
            return {"text": known}
    return None


def person_name(user) -> str:
    """The owner's first name when they gave one (never a made-up one)."""
    given = (getattr(user, "display_name", "") or getattr(user, "name", "") or "").strip().split(" ")[0]
    return given if re.fullmatch(r"[^\W\d_]{2,20}", given) and given.lower() not in ("owner", "admin", "user", "me", "you", "local") else ""


_CALL = {"hey", "hi", "hello", "ok", "okay", "oh", "oye", "oy", "o", "are", "arre", "arey", "suno", "sun", "salam", "namaste", "yaar", "dear", "yo",
         "अरे", "ओए", "सुनो", "हाय", "हेलो", "नमस्ते", "ارے", "اوئے", "سنو", "سلام", "ہیلو"}


def without_name(text: str, names: list[str]) -> str:
    """"Chiku, what are you doing?" -> "what are you doing?"; only the name -> "". A name inside a sentence stays
    ("make a Short about Raja")."""
    from ..speech.hear import after_name

    rest = after_name(text, names)
    if rest is None:
        return text
    before = re.findall(r"[^\s,.!?।؟،۔:;-]+", text[:len(text) - len(rest)] if rest else text)
    longest = max(len(n.split()) for n in names) + 1  # "Chi ku" is one name in two words
    return rest if any(all(w.lower() in _CALL for w in before[:len(before) - k]) for k in range(1, longest + 1)) else text


def called(user_role: str, text: str) -> dict | None:
    """0.8.5: what needs no understanding: a new name for it, or only its name."""
    from ..db.base import session_scope
    from ..services import auth

    with session_scope() as db:
        said = without_name(text, names(db))
        given = new_name(said)
        if given:
            if not auth.role_at_least(user_role, "admin"):
                return {"text": "Only an admin of this CLIPFORGE can change my name.", "intent": "rename"}
            app_settings.update_section(db, "companion", {"name": given})
            return {"text": f"I like it! I'm {given} now. Write or say “{given}” and I'll come.", "intent": "rename", "renamed": given}
        if text and not said:
            return {"text": "Yes? I'm here. What shall we do?", "intent": "called"}
    return None
