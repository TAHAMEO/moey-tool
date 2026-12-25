"""Which PC is this? Three facts Windows knows about it, each kept only as a short hash.

The mainboard's own number decides: it survives a new disk and a fresh Windows, and a copied disk does not
carry it along. Where a board has no usable number (some makers leave a placeholder), the Windows
installation and the system drive must both be the same instead.

The *request code* is what a buyer sends to the seller: the three hashes with a checksum, so a typing
mistake is noticed. It says nothing about the person or the files on the PC.
"""

from __future__ import annotations

import base64
import binascii
import functools
import hashlib
import os
import re
from pathlib import Path

VERSION = 1
SIZE = 5  # bytes kept of each hash
BOARD, SYSTEM, DRIVE = 0, 1, 2
KINDS = ("board", "system", "drive")
_UNKNOWN = b"\0" * SIZE
#: Numbers mainboard makers leave in when they never set a real one.
_PLACEHOLDER_BOARDS = {"00000000000000000000000000000000", "ffffffffffffffffffffffffffffffff",
                       "00020003000400050006000700080009", "03000200040005000006000700080009",
                       "12345678123456781234567812345678"}

Pc = tuple[bytes | None, bytes | None, bytes | None]


class RequestCodeError(ValueError):
    pass


# ------------------------------------------------------------------ this PC
@functools.lru_cache(maxsize=1)
def this_pc() -> Pc:
    values = (_board(), _system(), _drive())
    return tuple(_digest(kind, value) for kind, value in zip(KINDS, values, strict=True))  # type: ignore[return-value]


def _digest(kind: str, value: str | None) -> bytes | None:
    value = (value or "").strip().lower()
    if not value:
        return None
    return hashlib.sha256(f"clipforge-pc:{kind}:{value}".encode()).digest()[:SIZE]


def same_pc(licensed: Pc, actual: Pc) -> bool:
    if licensed[BOARD] is not None:
        return licensed[BOARD] == actual[BOARD]
    others = [(a, b) for a, b in zip(licensed[1:], actual[1:], strict=True) if a is not None]
    return bool(others) and all(a == b for a, b in others)


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="ascii", errors="ignore").strip() or None
    except OSError:
        return None


def _board() -> str | None:
    raw = _windows_smbios() if os.name == "nt" else None
    if raw is not None:
        return board_number(raw)
    text = (_read("/sys/class/dmi/id/product_uuid") or "").replace("-", "").lower()
    return text if len(text) == 32 and text not in _PLACEHOLDER_BOARDS else None


def board_number(raw: bytes) -> str | None:
    """The mainboard's UUID from Windows' raw SMBIOS table (structure type 1, bytes 8 to 24)."""
    data = raw[8:]  # RawSMBIOSData: four version bytes, then the length of what follows
    position = 0
    while position + 4 <= len(data):
        kind, length = data[position], data[position + 1]
        if length < 4 or kind == 127:
            return None
        if kind == 1 and length >= 24:
            number = data[position + 8:position + 24].hex()
            return number if len(number) == 32 and number not in _PLACEHOLDER_BOARDS else None
        end = data.find(b"\0\0", position + length)  # the structure's texts end with two zero bytes
        if end < 0:
            return None
        position = end + 2
    return None


def _windows_smbios() -> bytes | None:
    try:
        import ctypes

        get = ctypes.windll.kernel32.GetSystemFirmwareTable  # type: ignore[attr-defined]
        provider = 0x52534D42  # "RSMB"
        size = get(provider, 0, None, 0)
        if not size:
            return None
        buffer = ctypes.create_string_buffer(size)
        return buffer.raw[:size] if get(provider, 0, buffer, size) == size else None
    except (OSError, AttributeError):
        return None


def _system() -> str | None:
    if os.name != "nt":
        return _read("/etc/machine-id")
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return str(winreg.QueryValueEx(key, "MachineGuid")[0])
    except OSError:
        return None


def _drive() -> str | None:
    if os.name != "nt":
        return None
    try:
        import ctypes

        serial = ctypes.c_uint32(0)
        root = os.environ.get("SystemDrive", "C:") + "\\"
        ok = ctypes.windll.kernel32.GetVolumeInformationW(  # type: ignore[attr-defined]
            ctypes.c_wchar_p(root), None, 0, ctypes.byref(serial), None, None, None, 0)
        return f"{serial.value:08x}" if ok and serial.value else None
    except (OSError, AttributeError):
        return None


# ------------------------------------------------------------------ the request code
def request_code(pc: Pc | None = None) -> str:
    body = bytes([VERSION]) + b"".join(part or _UNKNOWN for part in (pc or this_pc()))
    text = base64.b32encode(body + hashlib.sha256(body).digest()[:4]).decode()
    return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


def read_request_code(text: str) -> Pc:
    clean = re.sub(r"[^A-Z0-9]", "", text.upper()).translate(str.maketrans("018", "OIB"))
    try:
        raw = base64.b32decode(clean)
    except (binascii.Error, ValueError):
        raw = b""
    body, check = raw[:-4], raw[-4:]
    if len(raw) != 1 + 3 * SIZE + 4 or hashlib.sha256(body).digest()[:4] != check:
        raise RequestCodeError("That request code isn't complete or has a typing mistake. Ask for it to be copied again.")
    if body[0] != VERSION:
        raise RequestCodeError("That request code comes from another version of CLIPFORGE.")
    parts = [body[1 + i * SIZE:1 + (i + 1) * SIZE] for i in range(3)]
    pc: Pc = tuple(None if part == _UNKNOWN else part for part in parts)  # type: ignore[assignment]
    if not any(pc):
        raise RequestCodeError("That request code doesn't identify a PC.")
    return pc
