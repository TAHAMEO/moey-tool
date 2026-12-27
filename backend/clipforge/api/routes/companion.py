"""The assistant's character: what it has to say, its voice and its ears (0.8.4)."""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...brain import companion, controls, heard, leftoff, notes, smalltalk, warm
from ...db.base import get_db, session_scope, utcnow
from ...db.models import User
from ...providers import local_ai
from ...publishing import best_time
from ...services import app_settings, daily_report
from ...speech import hear, tts, turn
from ..deps import Principal, admin, editor, viewer

log = logging.getLogger(__name__)
router = APIRouter(tags=["companion"])
MAX_SOUND = 6_000_000  # 30 s of 96 kHz 16-bit mono

_spoken: OrderedDict[tuple, bytes] = OrderedDict()
_getting: dict[str, str] = {}
_lock = threading.Lock()


@router.get("/companion")
def state(since: datetime | None = None, tz: str | None = None, full: bool = False, db: Session = Depends(get_db, scope="function"),
          principal: Principal = Depends(viewer)) -> dict:
    """Its settings, what is being worked on and what is new; with ``full`` the greeting and today's tasks too."""
    zone = daily_report.zone_for(db, tz)
    s = app_settings.get_section(db, "companion")
    out = {"now": utcnow().isoformat(), "name": companion.name(db), "names": companion.names(db), "settings": s.model_dump(),
           "working": companion.working_on(db), "news": companion.news(db, since) if since and s.talk_while_working else []}
    if full:
        items = companion.tasks(db, zone)
        out |= {"greeting": companion.greeting(db, zone=zone, person=companion.person_name(db.get(User, principal.id))), "tasks": items}
        # 0.8.6: where they left off, once, when they come back after a while (a character that is switched off says nothing)
        if s.enabled and s.left_off and not s.asleep and (was := leftoff.welcomes(db, principal.id, zone=zone)):
            out["left_off"] = {"text": was["hi" if s.language == "hindi" else "en"], "href": was["href"]}
            db.commit()
    return out


class Switch(BaseModel):
    what: Literal["on", "off", "back", "quiet", "aloud"]
    lang: str = Field("", max_length=4)


@router.post("/companion/switch")
def switch(body: Switch, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(admin)) -> dict:
    """0.8.6: on, off or only its voice, by hand or by word; what it says to that."""
    companion.switch(db, body.what)
    s = app_settings.get_section(db, "companion")
    hindi = {"english": False, "hindi": True}.get(s.language, body.lang == "hi")
    line = companion.switch_line(db, body.what, hindi)
    db.commit()
    return {"text": smalltalk.shown(line, ""), "speak": line, "settings": s.model_dump()}


@router.get("/companion/call")
def call(lang: str = "", hello: bool = False, tz: str | None = None, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """What it says when a call begins, waits and ends (0.8.5)."""
    person = companion.person_name(db.get(User, principal.id))
    if hello:
        local_ai.wake(db)
    asks = {"en": "", "hi": ""}
    s = app_settings.get_section(db, "companion")
    warm.call(companion.voice(s, "hi" if lang == "hi" else "en")[0], "hi" if lang == "hi" else "en")  # 0.8.8
    if hello and s.left_off and (was := leftoff.welcomes(db, principal.id, zone=daily_report.zone_for(db, tz))):  # 0.8.6
        asks = {"en": was["en"], "hi": was["hi"]}
        db.commit()
    elif hello and s.remember and s.ask_back:  # "yesterday was your exam, how did it go?"
        now, kept = utcnow().astimezone(daily_report.zone_for(db, tz)), {}
        for key in asks:
            kept = notes.load(db, principal.id)
            asks[key] = notes.opener(kept, now, key == "hi")
        if asks["en"]:
            notes.save(db, principal.id, kept)
            db.commit()
    return {"en": companion.call_lines(db, "en", person, asks["en"]), "hi": companion.call_lines(db, "hi", person, asks["hi"]), "first": lang if lang == "hi" else "en"}


class NoteBody(BaseModel):
    text: str = Field(min_length=2, max_length=200)


@router.get("/companion/notes")
def remembered(tz: str | None = None, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(viewer)) -> dict:
    """What it remembers about the person who asks (their own list only)."""
    return {"items": notes.listed(notes.load(db, principal.id), utcnow().astimezone(daily_report.zone_for(db, tz)).date())}


@router.post("/companion/notes")
def remember(body: NoteBody, tz: str | None = None, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    now, kept = utcnow().astimezone(daily_report.zone_for(db, tz)), notes.load(db, principal.id)
    try:
        notes.add(kept, body.text, now)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    notes.save(db, principal.id, kept)
    db.commit()
    return {"items": notes.listed(kept, now.date())}


@router.delete("/companion/notes")
def forget(id: str = "", tz: str | None = None, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """One note, or with no ``id`` all of them."""
    kept = notes.load(db, principal.id)
    kept = {**kept, "facts": [f for f in kept["facts"] if f["id"] != id]} if id else {"facts": [], "pending": None, "asked": {}, "last_question": ""}
    notes.save(db, principal.id, kept)
    db.commit()
    return {"items": notes.listed(kept, utcnow().astimezone(daily_report.zone_for(db, tz)).date())}


@router.get("/companion/speech")
def speech(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """What is on this computer already, and how much a first download is."""
    voice = companion.voice(app_settings.get_section(db, "companion"), "en")[0]
    return {"voice": {"ready": tts.ready(voice), "download_mb": tts.download_mb(voice), "label": voice.label, "clearer": tts.clearer_mb()},
            "ears": {"ready": all(hear.ready(n) for n in hear.SIZES_MB), "download_mb": hear.download_mb()}, "getting": dict(_getting),
            "voices": [{"key": v.key, "label": v.label, "language": v.language, "about": v.about} for v in tts.VOICES.values() if v.language != "ur"]}


def _fetch(what: str) -> None:
    try:
        if what == "voice":
            tts.get_clearer()
            tts.speak("Hello!", tts.VOICES["en_female"])
        else:
            hear.prepare()
        _getting.pop(what, None)
    except Exception as exc:  # noqa: BLE001 - told to the page
        log.warning("could not get %s ready: %s", what, exc)
        _getting[what] = f"failed: {exc}"[:300]


@router.post("/companion/speech/{what}")
def get_ready(what: str, _: Principal = Depends(editor)) -> dict:
    """Download (once) and load the voice or the ears, in the background."""
    if what not in ("voice", "ears"):
        raise HTTPException(404, {"code": "not_found", "message": "Unknown part."})
    with _lock:
        if _getting.get(what) != "running":
            _getting[what] = "running"
            threading.Thread(target=_fetch, args=(what,), name=f"speech-{what}", daemon=True).start()
    return {"getting": dict(_getting)}


class Say(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    #: 0.8.5: how it feels about it (tts.MOODS); a voice to try before choosing it
    mood: str = Field("", max_length=12)
    voice: str = Field("", max_length=24)
    character: str = Field("", max_length=12)


@router.post("/companion/speak")
def speak(body: Say, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> Response:
    s = app_settings.get_section(db, "companion")
    if body.character in companion.VOICE_OF:
        s = s.model_copy(update={"character": body.character, "voice_gender": "character", "voice_en": "", "voice_hi": ""})
    lang = tts.script(body.text)
    voice, pitch = (tts.VOICES[body.voice], 1.0) if body.voice in tts.VOICES else companion.voice(s, lang)
    db.rollback()  # nothing is held while the voice is being made
    key = (voice.key, pitch, s.voice_speed, body.mood, body.text)
    sound = _spoken.get(key)
    if sound is None:
        try:
            audio, rate = tts.character(tts.for_english(body.text) if voice.language == "en" else body.text, voice, speed=s.voice_speed, pitch=pitch, mood=body.mood)
        except tts.SpeechUnavailable as exc:
            raise HTTPException(503, {"code": "voice_unavailable", "message": str(exc)}) from exc
        if not len(audio):
            return Response(status_code=204)
        sound = tts.wav(audio, rate)
        with _lock:
            _spoken[key] = sound
            while len(_spoken) > 60:
                _spoken.popitem(last=False)
    return Response(sound, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.post("/companion/listen")
async def listen(request: Request, wake: bool = False, before: str = "", _: Principal = Depends(editor)) -> dict:
    """What was said (a WAV body). With ``wake`` only something said to the character by name is written down."""
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > MAX_SOUND:
            raise HTTPException(413, {"code": "too_long", "message": "That was too long. Say it in under 30 seconds."})

    def work() -> dict:
        with session_scope() as db:
            names, own = companion.names(db), app_settings.get_section(db, "companion").off_words
        said = hear.listen(bytes(data), names=names, need_name=wake, before=before)
        said["text"] = heard.mend(said["text"])  # 0.8.6: "शेदिल खलो" was "शेड्यूल खोलो"
        # "power": it is told to switch itself on or off; "ends": the talk is over; "shown": the words in letters anybody reads
        plain = controls.unnamed(said["text"], names)  # "ruk jao Chiku", "Chiku, bas"
        power = controls.power(plain, off_words=own) if plain else ""
        ends = smalltalk.ends_call(said["text"]) or bool(plain) and smalltalk.ends_call(plain)
        # 0.8.8 "turn": whether the sentence is over ("yes"), or stopped in the middle ("no": wait for the rest)
        return {**said, "power": power, "ends": ends, "turn": "yes" if power or ends else turn.finished(said["text"]), "shown": smalltalk.shown(said["text"], "")}

    try:
        return await run_in_threadpool(work)
    except tts.SpeechUnavailable as exc:
        raise HTTPException(503, {"code": "ears_unavailable", "message": str(exc)}) from exc
    except ValueError as exc:
        raise HTTPException(400, {"code": "bad_sound", "message": "That sound could not be read."}) from exc


@router.get("/best-times")
def best_times(tz: str | None = None, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> list[dict]:
    """Good posting times for the platforms in use (publishing/best_time.py)."""
    zone = daily_report.zone_for(db, tz)
    chosen = [p for p in app_settings.get_section(db, "publishing").platforms if p in best_time.STUDIES] or ["youtube", "instagram"]
    return [best_time.table(db, p, zone) for p in dict.fromkeys([*chosen])]
