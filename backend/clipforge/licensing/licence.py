"""The licence file: what it holds and how it is checked. Making one needs the seller's secret keys
(tools/licences/licence_desk.py), which are never part of CLIPFORGE.

A licence is a small JSON file. ``payload`` holds the terms; two signatures cover exactly those bytes and
*both* must be right: Ed25519, and ML-DSA-65 (FIPS 204), which is made to withstand quantum computers.
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from datetime import date, timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PublicKey

from .pc import Pc, same_pc

FORMAT = 1
PRODUCT = "clipforge"
#: Signed in front of the payload, so a signature made for anything else never counts as a licence.
DOMAIN = b"clipforge-licence-v1\0"
MAX_CHARS = 32_000
ED25519_BYTES, ML_DSA_65_BYTES = 32, 1952


class LicenceError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Licence:
    number: str
    customer: str
    seat: int
    seats: int
    pc: Pc
    issued: date
    expires: date | None

    def payload(self) -> bytes:
        return json.dumps({
            "product": PRODUCT, "number": self.number, "customer": self.customer, "seat": self.seat, "seats": self.seats,
            "pc": [part.hex() if part else None for part in self.pc], "issued": self.issued.isoformat(),
            "expires": self.expires.isoformat() if self.expires else None,
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def signed_bytes(payload: bytes) -> bytes:
    return DOMAIN + payload


def pack(payload: bytes, ed25519: bytes, ml_dsa_65: bytes) -> str:
    fields = {"payload": payload, "ed25519": ed25519, "ml_dsa_65": ml_dsa_65}
    return json.dumps({"clipforge_licence": FORMAT, **{k: base64.b64encode(v).decode() for k, v in fields.items()}}, indent=1)


def decode_key(text: str, size: int) -> bytes:
    raw = base64.b64decode(text, validate=True)
    if len(raw) != size:
        raise ValueError(f"a public key has {len(raw)} bytes instead of {size}")
    return raw


def read(text: str, ed25519_public: str, ml_dsa_65_public: str) -> Licence:
    """The licence in ``text`` when both signatures are right. Doesn't look at the PC or the date."""
    damaged = LicenceError("damaged", "This isn't a complete CLIPFORGE licence file. Ask for it to be sent again.")
    if len(text) > MAX_CHARS:
        raise damaged
    try:
        outer = json.loads(text)
        if outer["clipforge_licence"] != FORMAT:
            raise LicenceError("version", "This licence file needs a newer CLIPFORGE. Install the update first.")
        payload, ed, ml = (base64.b64decode(outer[k], validate=True) for k in ("payload", "ed25519", "ml_dsa_65"))
    except (ValueError, KeyError, TypeError, binascii.Error) as exc:
        if isinstance(exc, LicenceError):
            raise
        raise damaged from exc
    message = signed_bytes(payload)
    try:
        Ed25519PublicKey.from_public_bytes(decode_key(ed25519_public, ED25519_BYTES)).verify(ed, message)
        MLDSA65PublicKey.from_public_bytes(decode_key(ml_dsa_65_public, ML_DSA_65_BYTES)).verify(ml, message)
    except (InvalidSignature, ValueError) as exc:
        raise LicenceError("signature", "This licence file was changed or wasn't made by the seller, so it can't be used.") from exc
    try:
        data = json.loads(payload)
        if data["product"] != PRODUCT:
            raise damaged
        board, system, drive = (bytes.fromhex(part) if part else None for part in data["pc"])
        return Licence(number=str(data["number"]), customer=str(data["customer"]), seat=int(data["seat"]),
                       seats=int(data["seats"]), pc=(board, system, drive), issued=date.fromisoformat(data["issued"]),
                       expires=date.fromisoformat(data["expires"]) if data["expires"] else None)
    except LicenceError:
        raise
    except (ValueError, KeyError, TypeError) as exc:
        raise damaged from exc


def check(licence: Licence, pc: Pc, today: date) -> None:
    """Raises when a genuine licence doesn't count here and now."""
    if not same_pc(licence.pc, pc):
        raise LicenceError("other_pc", "This licence belongs to another PC. Each key works on one PC only: send the request "
                                       "code of this PC to get a key for it.")
    if today < licence.issued - timedelta(days=2):  # two days: time zones, and a clock that is a little off
        raise LicenceError("clock", "The date on this PC is earlier than the licence. Set the right date in Windows, then try again.")
    if licence.expires and today > licence.expires:
        raise LicenceError("expired", f"This licence ended on {licence.expires.isoformat()}. Your videos are still in the data "
                                      "folder. Ask for a renewal to go on.")
