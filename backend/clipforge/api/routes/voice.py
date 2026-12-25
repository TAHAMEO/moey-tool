"""Voices for clips (0.8.4): which there are, a sample to hear, and a voice-over text written for one clip."""

from __future__ import annotations

import uuid
from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db.base import get_db, session_scope
from ...db.models import Clip, MediaAsset
from ...providers.base import ChatMessage, NoProviderAvailable
from ...providers.hub import TaskSpec, hub
from ...security.untrusted import GUARD_INSTRUCTION, fence
from ...speech import narration, tts
from ...storage import asset_present, get_storage
from ..deps import Principal, editor, viewer

router = APIRouter(tags=["voice"])
SAMPLES = {"en": "Hello! This is how I sound on your Shorts.", "hi": "नमस्ते! आपके वीडियो में मेरी आवाज़ ऐसी सुनाई देगी।",
           "ur": "السلام علیکم! آپ کی ویڈیو میں میری آواز ایسی سنائی دے گی۔"}


def _can_translate(db: Session) -> bool:
    return bool(hub.candidates(db, TaskSpec("dub_translate", quality=3, needs_json=True, max_tokens=2400), 4000)[0])


@router.get("/voices")
def voices(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    return {"voices": [{"key": v.key, "label": v.label, "language": v.language, "gender": v.gender, "ready": tts.ready(v),
                        "download_mb": tts.download_mb(v)} for v in tts.VOICES.values()], "can_translate": _can_translate(db)}


@lru_cache(maxsize=8)
def _sample(key: str) -> bytes:
    voice = tts.VOICES[key]
    return tts.wav(*tts.speak(SAMPLES[voice.language], voice))


@router.post("/voices/{key}/sample")
async def sample(key: str, _: Principal = Depends(editor)) -> Response:
    """The voice reading one sentence (the first time it is downloaded)."""
    if key not in tts.VOICES:
        raise HTTPException(404, {"code": "not_found", "message": "There is no such voice."})
    try:
        return Response(await run_in_threadpool(_sample, key), media_type="audio/wav")
    except tts.SpeechUnavailable as exc:
        raise HTTPException(503, {"code": "voice", "message": str(exc)}) from exc


class DraftRequest(BaseModel):
    language: Literal["en", "hi", "ur"] = "en"
    about: str = Field("", max_length=500)


class _Draft(BaseModel):
    text: str


@router.post("/clips/{clip_id}/voice-text")
async def write_text(clip_id: uuid.UUID, body: DraftRequest, _: Principal = Depends(editor)) -> dict:
    """A voice-over for this clip, as long as the clip: from what it shows (when a connected model can see) and what is said."""
    return await run_in_threadpool(_write, clip_id, body)


def _write(clip_id: uuid.UUID, body: DraftRequest) -> dict:
    from ...visual import watch

    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        if clip is None:
            raise HTTPException(404, {"code": "not_found", "message": "Clip not found."})
        said, title, start, end, source_id = clip.transcript_text or "", clip.title or "", clip.start_s, clip.end_s, clip.source_id
        asset = db.execute(select(MediaAsset).where(MediaAsset.source_id == source_id, MediaAsset.kind == "mezzanine")).scalars().first()
        video = get_storage().local_path(asset.storage_key) if asset is not None and asset_present(asset) else None
        task = TaskSpec("voice_text", quality=2, temperature=0.6, max_tokens=700, needs_json=True, timeout_s=150)
        seeing = TaskSpec(**{**task.__dict__, "needs_vision": True})
        sees = bool(video and hub.candidates(db, seeing, 2000)[0])
    seconds = end - start
    images = []
    if sees:
        try:
            images = watch.pictures(video, start, end)
        except Exception:  # noqa: BLE001 - written from the words alone then
            images = []
    if not images and not (said.strip() or body.about.strip()):
        raise HTTPException(409, {"code": "nothing_to_go_on", "message": "Nobody speaks in this clip, and no connected AI model can look at "
                                  "pictures. Say in a few words what it shows, or write the text yourself."})
    asked = f"What the owner says about it: {body.about.strip()}\n" if body.about.strip() else ""
    try:
        draft, result = hub.complete_json(seeing if images else task, [
            ChatMessage("system", (
                f"You write the voice-over of a {seconds:.0f}-second short video, in {narration.LANGUAGES[body.language]}. "
                f"At most {max(12, int(seconds * 2.2))} words. Start with a line that makes people stay, use short spoken sentences, "
                "end on a thought worth sharing. Only what the video shows or says: no invented facts, no names you weren't given. "
                f"No emoji, no headings, no stage directions. Return JSON only: {{\"text\": \"…\"}}. {GUARD_INSTRUCTION}")),
            ChatMessage("user", asked + fence("title", title, 300) + "\n" + fence("said", said or "(nobody speaks)", 3000), images=images)], _Draft)
    except NoProviderAvailable as exc:
        raise HTTPException(409, {"code": "no_model", "message": "Writing the text needs an AI model: connect one in Settings → AI models "
                                  "(a free one on this computer works too), or write it yourself."}) from exc
    return {"text": tts.spoken(draft.text)[:4000], "model": result.model, "seen": bool(images)}
