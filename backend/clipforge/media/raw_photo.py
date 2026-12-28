"""Photos as a camera stores them (0.12.0): CR2, CR3, NEF, ARW, DNG, ORF, RW2, RAF, PEF, SRW.

Every camera puts a finished picture of its own into these files. The largest one is taken out, in full size for most cameras. The raw
sensor data itself isn't developed: that would need a large extra program, and is said where the file is opened."""

from __future__ import annotations

import io
import mmap
import struct
from pathlib import Path

ENDINGS = {".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".orf", ".rw2", ".raf", ".pef", ".srw", ".rwl", ".3fr", ".erf", ".kdc", ".mrw", ".x3f"}
LEAST_SIDE = 900


class NoPicture(ValueError):
    pass


def _turn(head: bytes) -> int:
    """Which way up the camera was held (the EXIF number 1-8), from the first directory of a TIFF-like file."""
    order = {b"II": "<", b"MM": ">"}.get(head[:2])
    if order is None or len(head) < 16:
        return 1
    try:
        at = struct.unpack_from(f"{order}I", head, 4)[0]
        for n in range(min(200, struct.unpack_from(f"{order}H", head, at)[0])):
            tag, _kind, _count, value = struct.unpack_from(f"{order}HHIH", head, at + 2 + 12 * n)
            if tag == 0x0112:
                return value if 1 <= value <= 8 else 1
    except struct.error:
        pass
    return 1


def to_jpg(src: Path, dest: Path) -> tuple[int, int]:
    """Write the largest finished picture of ``src`` to ``dest`` (JPG); its size."""
    from PIL import Image, ImageOps

    if src.stat().st_size < 1000:
        raise NoPicture("This photo file is empty.")
    with src.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        turn = _turn(data[: 1 << 20])
        starts, at = [], data.find(b"\xff\xd8\xff")
        while at >= 0 and len(starts) < 400:
            starts.append(at)
            at = data.find(b"\xff\xd8\xff", at + 3)
        sizes = []
        for at in starts:
            try:
                with Image.open(io.BytesIO(data[at:at + (1 << 20)])) as im:  # only its first lines: how large it is
                    if im.format in ("JPEG", "MPO"):
                        sizes.append((im.size[0] * im.size[1], at))
            except Exception:  # noqa: BLE001, S112 - bytes that only look like the beginning of a picture, or the sensor's own data
                continue
        for _size, at in sorted(sizes, reverse=True)[:8]:
            try:
                with Image.open(io.BytesIO(data[at:])) as im:
                    if max(im.size) < LEAST_SIDE:
                        break
                    im.load()
                    own = im.getexif().get(0x0112)
                    right = ImageOps.exif_transpose(im).convert("RGB")
                    if own is None and turn in (3, 6, 8):
                        right = right.transpose({3: Image.Transpose.ROTATE_180, 6: Image.Transpose.ROTATE_270, 8: Image.Transpose.ROTATE_90}[turn])
                    right.save(dest, "JPEG", quality=97, subsampling=0, icc_profile=im.info.get("icc_profile"))
                    return right.size
            except Exception:  # noqa: BLE001, S112 - try the next smaller one
                continue
    raise NoPicture("There is no finished picture inside this RAW file. Save it as JPG or DNG with a full-size preview in your camera's program and add it again.")


__all__ = ["ENDINGS", "NoPicture", "to_jpg"]
