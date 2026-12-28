"""Brain Chat: conversations, messages and optional media uploads."""

from __future__ import annotations

import shutil
import tempfile
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...brain.chat import handle_message
from ...config import get_settings
from ...db.base import get_db
from ...db.models import Conversation, MediaAsset, Message
from ...media.raw_photo import ENDINGS as RAW_PHOTOS
from ...media.raw_photo import NoPicture, to_jpg
from ...security.audit import audit
from ...services.pictures import readable
from ...storage import get_storage, looks_like_media, sha256_file
from ..deps import Principal, client_ip, editor, viewer

router = APIRouter(prefix="/chat", tags=["chat"])

ALLOWED_UPLOAD_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg"}
#: 0.8.6: photos to write on, and your own caption fonts
ALLOWED_PICTURES, ALLOWED_FONTS = {".png", ".jpg", ".jpeg", ".webp"}, {".ttf", ".otf", ".woff", ".zip"}
#: 0.10.0: an own colour look for the editor
ALLOWED_LOOKS = {".cube"}
ALLOWED_UPLOAD_EXT |= ALLOWED_PICTURES | ALLOWED_FONTS | ALLOWED_LOOKS | RAW_PHOTOS


class NewConversation(BaseModel):
    title: str | None = Field(None, max_length=200)


class NewMessage(BaseModel):
    text: str = Field("", max_length=8000)
    attachments: list[uuid.UUID] = Field(default_factory=list, max_length=5)
    #: 0.8.0: a ready-made template for the clips this message asks for (clipforge/templates.py)
    template: str | None = Field(None, max_length=80)
    #: The browser's IANA time zone, so "tomorrow at 6pm" means the owner's 6pm.
    timezone: str | None = Field(None, max_length=64)
    #: 0.8.5: said in a call with the assistant, and the language that was heard
    spoken: bool = False
    heard: str = Field("", max_length=8)

    @field_validator("timezone")
    @classmethod
    def _zone(cls, value: str | None) -> str | None:
        if not value:
            return None
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            return None  # unknown zone: fall back to the time zone in Settings
        return value


def _own(db: Session, conversation_id: uuid.UUID, principal: Principal) -> Conversation:
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or conversation.user_id != principal.id:
        raise HTTPException(404, {"code": "not_found", "message": "Conversation not found."})
    return conversation


def _message(m: Message) -> dict:
    return {"id": str(m.id), "role": m.role, "content": m.content, "meta": m.meta, "created_at": m.created_at}


@router.get("/conversations")
def list_conversations(db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(viewer)) -> list[dict]:
    rows = db.execute(select(Conversation).where(Conversation.user_id == principal.id)
                      .order_by(Conversation.updated_at.desc()).limit(100)).scalars()
    return [{"id": str(c.id), "title": c.title, "updated_at": c.updated_at} for c in rows]


@router.post("/conversations")
def create_conversation(body: NewConversation, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(viewer)) -> dict:
    conversation = Conversation(user_id=principal.id, title=body.title or "New conversation")
    db.add(conversation)
    db.flush()
    return {"id": str(conversation.id), "title": conversation.title, "updated_at": conversation.updated_at}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(viewer)) -> dict:
    db.delete(_own(db, conversation_id, principal))
    return {"ok": True}


@router.get("/conversations/{conversation_id}/messages")
def list_messages(conversation_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(viewer)) -> list[dict]:
    _own(db, conversation_id, principal)
    rows = db.execute(select(Message).where(Message.conversation_id == conversation_id)
                      .order_by(Message.created_at).limit(500)).scalars()
    return [_message(m) for m in rows]


@router.post("/conversations/{conversation_id}/messages")
def send_message(conversation_id: uuid.UUID, body: NewMessage, db: Session = Depends(get_db, scope="function"),
                 principal: Principal = Depends(viewer)) -> dict:
    _own(db, conversation_id, principal)
    if not body.text.strip() and not body.attachments:
        raise HTTPException(400, {"code": "empty", "message": "Type a message or attach a file."})
    for asset_id in body.attachments:
        asset = db.get(MediaAsset, asset_id)
        if asset is None or asset.kind != "upload":
            raise HTTPException(400, {"code": "attachment", "message": "Attachment not found."})
    db.commit()  # the Brain opens its own transactions
    try:
        return handle_message(conversation_id, principal.user, body.text, [str(a) for a in body.attachments],
                              timezone=body.timezone, template=body.template, spoken=body.spoken, heard=body.heard)
    except LookupError as exc:
        raise HTTPException(404, {"code": "not_found", "message": str(exc)}) from exc


@router.post("/upload")
def upload(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db, scope="function"),
           principal: Principal = Depends(editor)) -> dict:
    """Optional fallback input: upload a media file you have rights to, in one request.

    The web app sends files in pieces instead (``/uploads`` then ``/chat/upload/complete``): the
    Windows app's web server keeps only the first 10 MB of a forwarded request. This one-request
    form stays for scripts and small files.

    A plain (sync) endpoint on purpose: FastAPI runs it in its threadpool, so
    copying a multi-gigabyte file never blocks the event loop.
    """
    settings = get_settings()
    name = Path(file.filename or "upload").name[:200]
    ext = _check_ext(name)
    limit = settings.max_upload_mb * 1024 * 1024
    size = 0
    tmp_dir = Path(tempfile.mkdtemp(dir=settings.work_dir, prefix="upload-"))
    tmp = tmp_dir / f"incoming{ext}"
    try:
        with open(tmp, "wb") as handle:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, {"code": "too_large", "message": f"Files up to {settings.max_upload_mb} MB are accepted."})
                handle.write(chunk)
        return _store_upload(db, request, principal, tmp, name, file.content_type)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


class CompleteUpload(BaseModel):
    upload_id: str = Field(..., min_length=32, max_length=32)


@router.post("/upload/complete")
def complete_upload(body: CompleteUpload, request: Request, db: Session = Depends(get_db, scope="function"),
                    principal: Principal = Depends(editor)) -> dict:
    """Turn an upload sent in pieces (``/uploads``) into a video or audio file for the Brain."""
    from ...services import chunked_uploads as cu
    from .uploads import http_error

    try:
        session, data = cu.take(body.upload_id, str(principal.id))
    except cu.UploadError as exc:
        raise http_error(exc) from exc
    try:
        _check_ext(session.filename)
        return _store_upload(db, request, principal, data, session.filename, session.mime)
    finally:
        shutil.rmtree(data.parent, ignore_errors=True)


def _check_ext(name: str) -> str:
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_UPLOAD_EXT:
        raise HTTPException(400, {"code": "type", "message": "Upload a video, an audio file, a picture or a font (mp4, mov, mkv, mp3, wav, jpg, png, ttf, otf…)."})
    return ext


def _store_upload(db: Session, request: Request, principal: Principal, path: Path, name: str, mime: str | None) -> dict:
    """Check a received file, keep it once (by content) and record it as an upload."""
    ext = _check_ext(name)
    if ext in RAW_PHOTOS:  # 0.12.0: the finished picture the camera put into it
        try:
            to_jpg(path, made := path.with_name(f"{path.name}.jpg"))
        except NoPicture as exc:
            raise HTTPException(400, {"code": "not_media", "message": str(exc)}) from exc
        path, ext, name = made, ".jpg", f"{Path(name).stem}.jpg"
    size = path.stat().st_size
    if ext in ALLOWED_PICTURES:
        if not readable(path):
            raise HTTPException(400, {"code": "not_media", "message": "That picture can't be read. Save it as PNG or JPG and add it again."})
        mime = {".png": "image/png", ".webp": "image/webp"}.get(ext, "image/jpeg")
    elif ext in ALLOWED_LOOKS:
        from ...studio.colour import read_cube
        if size > 20 * 1024**2 or read_cube(path) is None:
            raise HTTPException(400, {"code": "not_media", "message": "That colour look can't be read. It has to be a 3D .cube file."})
        mime = "text/plain"
    elif size == 0 or ext not in ALLOWED_FONTS and not looks_like_media(path):  # a font is looked at when it is added (media/own_fonts.py)
        raise HTTPException(400, {"code": "not_media", "message": "That file doesn't look like a video or audio file."})
    sha = sha256_file(path)
    existing = db.execute(select(MediaAsset).where(MediaAsset.sha256 == sha, MediaAsset.kind == "upload")).scalars().first()
    if existing is not None and not (existing.info or {}).get("deleted") and get_storage().exists(existing.storage_key):
        return {"asset_id": str(existing.id), "filename": existing.info.get("filename"), "size": existing.size_bytes,
                "duplicate": True}
    key = f"uploads/{sha[:2]}/{sha}{ext}"
    stored = get_storage().put_file(path, key, move=True)
    if existing is not None:  # the same file again after its stored copy expired: store it anew
        existing.storage_key, existing.size_bytes = key, stored
        existing.info = {**{k: v for k, v in (existing.info or {}).items() if k != "deleted"}, "filename": name}
        return {"asset_id": str(existing.id), "filename": name, "size": stored, "duplicate": False}
    asset = MediaAsset(kind="upload", storage_key=key, mime=mime or "application/octet-stream",
                       size_bytes=stored, sha256=sha, info={"filename": name, "validated": False})
    db.add(asset)
    db.flush()
    audit(db, "media.upload", user_id=principal.id, target_type="media_asset", target_id=asset.id,
          details={"size": stored, "filename": name}, ip=client_ip(request))
    return {"asset_id": str(asset.id), "filename": name, "size": stored, "duplicate": False}
