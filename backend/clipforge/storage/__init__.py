"""Object storage: local filesystem (single host) or any S3-compatible service.

Processing always happens on local files; with S3 the worker downloads into a
local cache, works, and uploads results. Keys are validated so they can never
escape the storage root.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import threading
import uuid
from pathlib import Path
from typing import Protocol

from ..config import get_settings
from . import places

_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,400}$")


class StorageError(RuntimeError):
    pass


def check_key(key: str) -> str:
    if not _KEY_RE.match(key) or ".." in key.split("/") or "//" in key:
        raise StorageError(f"Invalid storage key: {key!r}")
    return key


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Storage(Protocol):
    def put_file(self, src: Path, key: str, *, move: bool = False) -> int: ...
    def local_path(self, key: str) -> Path: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
    def public_url(self, key: str, expires_s: int = 3600) -> str | None: ...


class LocalStorage:
    """Files in one folder; or, with ``data_dir``, in the places the owner chose (storage/places.py): new files go to the
    chosen place, and a file is found in whichever place it lies."""

    def __init__(self, root: Path, *, data_dir: Path | None = None):
        self.root = root
        self.data_dir = data_dir
        root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _under(folder: Path, key: str) -> Path:
        root = folder.resolve()
        path = (root / check_key(key)).resolve()
        # Compared as paths, not text: Windows separates folders with "\\", not "/".
        if path == root or not path.is_relative_to(root):
            raise StorageError("Key escapes storage root")
        return path

    def _folders(self) -> list[Path]:
        return [self.root] if self.data_dir is None else [r / "media" for r in places.roots(self.data_dir)]

    def _new(self, key: str) -> Path:
        """Where a new file of this name goes."""
        if self.data_dir is None:
            return self._under(self.root, key)
        try:
            return self._under(places.root_for(self.data_dir, clip=bool(places.CLIPS_RE.match(check_key(key)))) / "media", key)
        except places.PlaceError as exc:
            raise StorageError(str(exc)) from exc

    def _find(self, key: str) -> Path | None:
        for _ in range(2):  # a file being moved right now is in the other place by the second look
            for folder in self._folders():
                path = self._under(folder, key)
                if path.exists():
                    return path
            if self.data_dir is None:
                break
        return None

    def _drop_others(self, key: str, keep: Path) -> None:
        for folder in self._folders():
            path = self._under(folder, key)
            if path != keep and path.is_file():
                try:
                    path.unlink(missing_ok=True)
                except OSError:  # open on Windows; the new one is found first
                    pass

    def put_file(self, src: Path, key: str, *, move: bool = False) -> int:
        found = self._find(key)
        if found is not None and src.resolve() == found:
            return found.stat().st_size  # written in place
        dest = self._new(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Under another name first: a full disk or a pulled plug never leaves half a video under the real one.
        tmp = dest.with_name(f"{dest.name}.{uuid.uuid4().hex[:8]}.part")
        try:
            if move:
                try:
                    os.replace(src, tmp)
                except OSError:  # another drive
                    shutil.copy2(str(src), str(tmp))
            else:
                shutil.copy2(str(src), str(tmp))
            os.replace(tmp, dest)
            if move:
                src.unlink(missing_ok=True)
        finally:
            tmp.unlink(missing_ok=True)
        self._drop_others(key, dest)
        return dest.stat().st_size

    def local_path(self, key: str) -> Path:
        path = self._find(key)
        if path is None:
            raise StorageError(self._why_missing(key))
        return path

    def _why_missing(self, key: str) -> str:
        if self.data_dir is not None:
            away = [p for p in places.load(self.data_dir).known if not places.there(self.data_dir, Path(p))]
            if away:
                return f"Missing object {key}: the drive with {away[0]} isn't connected"
        return f"Missing object {key}"

    def path_for_write(self, key: str) -> Path:
        path = self._new(key)
        found = self._find(key) if self.data_dir is not None else None
        # Asked for twice while a drive filled up: stay with the file just written, in either chosen place.
        if found not in (None, path) and any(found.is_relative_to((r / "media").resolve()) for r in places.in_use(self.data_dir)):
            return found
        path.parent.mkdir(parents=True, exist_ok=True)
        self._drop_others(key, path)
        return path

    def exists(self, key: str) -> bool:
        return self._find(key) is not None

    def delete(self, key: str) -> None:
        found = False
        for folder in self._folders():
            path = self._under(folder, key)
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
                found = True
            elif path.exists():
                path.unlink(missing_ok=True)
                found = True
        if not found and "isn't connected" in (why := self._why_missing(key)):
            raise places.PlaceError(why)  # try again when the drive is back, instead of forgetting the file there

    def public_url(self, key: str, expires_s: int = 3600) -> str | None:
        base = get_settings().media_public_base_url
        return f"{base.rstrip('/')}/{check_key(key)}" if base else None


class S3Storage:
    def __init__(self) -> None:
        import boto3

        settings = get_settings()
        self.bucket = settings.s3_bucket
        if not self.bucket:
            raise StorageError("CLIPFORGE_S3_BUCKET is required for the s3 storage backend")
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key_id.get_secret_value() if settings.s3_access_key_id else None,
            aws_secret_access_key=settings.s3_secret_access_key.get_secret_value() if settings.s3_secret_access_key else None,
        )
        self.cache = LocalStorage(settings.data_dir / "cache" / "s3")

    def put_file(self, src: Path, key: str, *, move: bool = False) -> int:
        size = src.stat().st_size
        self.client.upload_file(str(src), self.bucket, check_key(key))
        cached = self.cache.path_for_write(key)
        if src.resolve() != cached:
            (shutil.move if move else shutil.copy2)(str(src), str(cached))
        return size

    def local_path(self, key: str) -> Path:
        cached = self.cache.path_for_write(key)
        if not cached.exists():
            tmp = cached.with_suffix(cached.suffix + ".part")
            self.client.download_file(self.bucket, check_key(key), str(tmp))
            tmp.replace(cached)
        return cached

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.client.head_object(Bucket=self.bucket, Key=check_key(key))
            return True
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=check_key(key))
        self.cache.delete(key)

    def public_url(self, key: str, expires_s: int = 3600) -> str | None:
        return self.client.generate_presigned_url("get_object", Params={"Bucket": self.bucket, "Key": check_key(key)},
                                                  ExpiresIn=expires_s)


_storage = None
_lock = threading.Lock()


def get_storage():
    global _storage
    with _lock:
        if _storage is None:
            settings = get_settings()
            _storage = S3Storage() if settings.storage_backend == "s3" else LocalStorage(settings.media_dir, data_dir=settings.data_dir)
        return _storage


def asset_present(asset) -> bool:
    """A media asset whose file is still stored (storage clean-up removes old source files)."""
    if asset is None or (asset.info or {}).get("deleted"):
        return False
    try:
        return get_storage().exists(asset.storage_key)
    except (StorageError, OSError):
        return False


def reset_storage() -> None:
    global _storage
    with _lock:
        _storage = None


# Magic numbers of accepted media containers (cheap pre-check before the
# isolated media worker does full validation with hardened ffprobe).
_SIGNATURES = (
    (4, b"ftyp"),             # MP4/MOV/M4A/3GP
    (0, b"\x1a\x45\xdf\xa3"),  # Matroska/WebM
    (0, b"RIFF"),             # AVI/WAV
    (0, b"ID3"),              # MP3 with tag
    (0, b"\xff\xfb"), (0, b"\xff\xf3"), (0, b"\xff\xf2"),  # MP3 frames
    (0, b"OggS"),
    (0, b"fLaC"),
    (0, b"FLV"),
    (0, b"\x47"),             # MPEG-TS sync byte
    (0, b"\x30\x26\xb2\x75"),  # ASF/WMV
    (0, b"\xff\xf1"), (0, b"\xff\xf9"),  # AAC ADTS
)


def looks_like_media(path: Path) -> bool:
    with open(path, "rb") as handle:
        head = handle.read(64)
    return any(head[offset:offset + len(sig)] == sig for offset, sig in _SIGNATURES)
