#!/usr/bin/env python3
"""The seller's licence desk: makes the two secret keys, and signs a licence file for each PC of a buyer.

Never part of what is sold: installer/windows/build.sh doesn't pack this folder. Run it on a PC that stays
offline, with the Python environment of the backend (README.md next to this file):

    python tools/licences/licence_desk.py keygen --desk E:\\clipforge-desk
    python tools/licences/licence_desk.py issue  --desk E:\\clipforge-desk --customer "Name" --request XXXX-...
    python tools/licences/licence_desk.py issue  --desk E:\\clipforge-desk --licence CF-2026-000001 --request XXXX-...
    python tools/licences/licence_desk.py move   --desk E:\\clipforge-desk --licence CF-2026-000001 --pc 1 --request XXXX-...
    python tools/licences/licence_desk.py list   --desk E:\\clipforge-desk

One licence covers two PCs, each with its own key. The desk refuses a third PC.
"""

from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

from clipforge.licensing.licence import Licence, pack, read, signed_bytes
from clipforge.licensing.pc import RequestCodeError, read_request_code, same_pc

SEATS = 2
YEARS = 1
SECRET_FILES = {"ed25519": "secret-ed25519.pem", "ml_dsa_65": "secret-ml-dsa-65.pem"}
PUBLIC_FILE = "public-keys.json"
LEDGER = "ledger.json"
MIN_PASSPHRASE = 14


class DeskError(RuntimeError):
    pass


# ------------------------------------------------------------------ files
def _write(path: Path, data: bytes, *, new: bool = False) -> None:
    """Whole or not at all, and readable only by this user (on Windows: whoever may open the folder)."""
    if new and path.exists():
        raise DeskError(f"{path} already exists. It is never overwritten: licences already sold depend on it.")
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def _outside_git(folder: Path) -> None:
    for parent in (folder, *folder.parents):
        if (parent / ".git").exists():
            raise DeskError(f"{folder} is inside a Git project ({parent}). Secret keys must never be where they could be "
                            "uploaded: choose a folder on an offline PC or an encrypted USB drive.")


# ------------------------------------------------------------------ keys
def keygen(desk: Path, passphrase: str) -> dict[str, str]:
    desk = desk.resolve()
    _outside_git(desk)
    if len(passphrase) < MIN_PASSPHRASE:
        raise DeskError(f"Use a passphrase of at least {MIN_PASSPHRASE} characters, for example four random words.")
    for name in (*SECRET_FILES.values(), PUBLIC_FILE):
        if (desk / name).exists():
            raise DeskError(f"{desk / name} already exists. New keys would make every licence already sold useless.")
    desk.mkdir(parents=True, exist_ok=True)
    pair = {"ed25519": Ed25519PrivateKey.generate(), "ml_dsa_65": MLDSA65PrivateKey.generate()}
    lock = serialization.BestAvailableEncryption(passphrase.encode())
    for name, key in pair.items():
        _write(desk / SECRET_FILES[name],
               key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, lock), new=True)
    public = {name: base64.b64encode(key.public_key().public_bytes_raw()).decode() for name, key in pair.items()}
    _write(desk / PUBLIC_FILE, json.dumps(public, indent=1).encode(), new=True)
    return public


def _secret_keys(desk: Path, passphrase: str):
    try:
        ed, ml = (serialization.load_pem_private_key((desk / SECRET_FILES[name]).read_bytes(), passphrase.encode())
                  for name in ("ed25519", "ml_dsa_65"))
    except FileNotFoundError as exc:
        raise DeskError(f"There are no keys in {desk} yet: run keygen first.") from exc
    except ValueError as exc:
        raise DeskError("That passphrase doesn't open the secret keys.") from exc
    if not isinstance(ed, Ed25519PrivateKey) or not isinstance(ml, MLDSA65PrivateKey):
        raise DeskError(f"The secret keys in {desk} are not the ones keygen made.")
    return ed, ml


# ------------------------------------------------------------------ the record of what was sold
def ledger(desk: Path) -> dict:
    try:
        return json.loads((desk / LEDGER).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"licences": {}}


def _entry(book: dict, number: str) -> dict:
    try:
        return book["licences"][number]
    except KeyError:
        raise DeskError(f"There is no licence {number} in the record.") from None


def _next_number(book: dict, today: date) -> str:
    used = [int(n.rsplit("-", 1)[1]) for n in book["licences"]]
    return f"CF-{today.year}-{max(used, default=0) + 1:06d}"


def _expiry(today: date, years: int | None) -> date | None:
    if years is None:
        return None
    if not 1 <= years <= 50:
        raise DeskError("A licence lasts 1 to 50 years, or use --forever.")
    try:
        return today.replace(year=today.year + years)
    except ValueError:  # 29 February
        return today.replace(year=today.year + years, day=28)


def _sign(desk: Path, passphrase: str, number: str, entry: dict, pc_number: int, request: str, today: date) -> Path:
    ed, ml = _secret_keys(desk, passphrase)
    licence = Licence(number=number, customer=entry["customer"], seat=pc_number, seats=SEATS, pc=read_request_code(request),
                      issued=today, expires=date.fromisoformat(entry["expires"]) if entry["expires"] else None)
    payload = licence.payload()
    text = pack(payload, ed.sign(signed_bytes(payload)), ml.sign(signed_bytes(payload)))
    public = json.loads((desk / PUBLIC_FILE).read_text(encoding="utf-8"))
    if read(text, public["ed25519"], public["ml_dsa_65"]) != licence:  # what the app will do, before it is sent
        raise DeskError("The new licence didn't pass its own check. Nothing was issued.")
    folder = desk / "issued"
    folder.mkdir(exist_ok=True)
    path = folder / f"{number}-pc{pc_number}.licence"
    _write(path, text.encode())
    return path


def issue(desk: Path, passphrase: str, request: str, *, customer: str | None = None, number: str | None = None,
          years: int | None = YEARS, today: date | None = None) -> Path:
    """The first key of a new buyer (``customer``), or the next one of a licence (``number``)."""
    today = today or date.today()
    pc = read_request_code(request)
    book = ledger(desk)
    if number is None:
        customer = (customer or "").strip()
        if not customer:
            raise DeskError("Give the buyer's name (--customer), or the number of an existing licence (--licence).")
        number = _next_number(book, today)
        expires = _expiry(today, years)
        entry = book["licences"][number] = {"customer": customer, "sold": today.isoformat(),
                                            "expires": expires.isoformat() if expires else None, "pcs": [], "moved": []}
    else:
        entry = _entry(book, number)
    same = next((p for p in entry["pcs"] if same_pc(read_request_code(p["request"]), pc)), None)
    if same is None:
        if len(entry["pcs"]) >= SEATS:
            raise DeskError(f"{number} ({entry['customer']}) already has its {SEATS} PCs. Sell another licence, or use "
                            "`move` when a PC was replaced.")
        same = {"pc": len(entry["pcs"]) + 1, "issued": today.isoformat()}
        entry["pcs"].append(same)
    same["request"] = request
    path = _sign(desk, passphrase, number, entry, same["pc"], request, today)
    _write(desk / LEDGER, json.dumps(book, indent=1, ensure_ascii=False).encode())
    return path


def move(desk: Path, passphrase: str, number: str, pc_number: int, request: str, *, today: date | None = None) -> Path:
    """A buyer replaced a PC: its key goes to the new one. The record keeps the old one."""
    today = today or date.today()
    pc = read_request_code(request)
    book = ledger(desk)
    entry = _entry(book, number)
    old = next((p for p in entry["pcs"] if p["pc"] == pc_number), None)
    if old is None:
        raise DeskError(f"{number} has no PC {pc_number}.")
    if any(same_pc(read_request_code(p["request"]), pc) for p in entry["pcs"]):
        raise DeskError(f"That PC already has a key of {number}.")
    entry["moved"].append({**old, "until": today.isoformat()})
    old.update(request=request, issued=today.isoformat())
    path = _sign(desk, passphrase, number, entry, pc_number, request, today)
    _write(desk / LEDGER, json.dumps(book, indent=1, ensure_ascii=False).encode())
    return path


def renew(desk: Path, passphrase: str, number: str, *, years: int | None = YEARS, today: date | None = None) -> list[Path]:
    """New files, with a later end, for the PCs a licence already has."""
    today = today or date.today()
    book = ledger(desk)
    entry = _entry(book, number)
    start = max(today, date.fromisoformat(entry["expires"])) if entry["expires"] else today
    expires = _expiry(start, years)
    entry["expires"] = expires.isoformat() if expires else None
    paths = [_sign(desk, passphrase, number, entry, p["pc"], p["request"], today) for p in entry["pcs"]]
    _write(desk / LEDGER, json.dumps(book, indent=1, ensure_ascii=False).encode())
    return paths


# ------------------------------------------------------------------ command line
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="CLIPFORGE licence desk (for the seller only)")
    sub = parser.add_subparsers(dest="command", required=True)
    commands = {name: sub.add_parser(name, help=text) for name, text in (
        ("keygen", "make the two secret keys (once)"), ("issue", "a key for a buyer's PC"),
        ("move", "a buyer replaced a PC"), ("renew", "a later end date"), ("list", "what was sold"))}
    for command in commands.values():
        command.add_argument("--desk", type=Path, required=True, help="the folder with the keys and the record")
    for name in ("issue", "move"):
        commands[name].add_argument("--request", required=True, help="the request code the buyer sent")
    commands["issue"].add_argument("--customer", help="the buyer's name (a new licence)")
    for name in ("issue", "move", "renew"):
        commands[name].add_argument("--licence", required=name != "issue", help="an existing licence, CF-…")
    commands["move"].add_argument("--pc", type=int, required=True, choices=range(1, SEATS + 1), help="which PC is replaced")
    for name in ("issue", "renew"):
        group = commands[name].add_mutually_exclusive_group()
        group.add_argument("--years", type=int, default=YEARS)
        group.add_argument("--forever", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            for number, entry in ledger(args.desk)["licences"].items():
                print(f"{number}  {entry['customer']}  PCs {len(entry['pcs'])} of {SEATS}  "
                      f"until {entry['expires'] or 'forever'}  moved {len(entry['moved'])} times")
            return 0
        passphrase = getpass.getpass("Passphrase of the secret keys: ")
        years = None if getattr(args, "forever", False) else getattr(args, "years", YEARS)
        if args.command == "keygen":
            if getpass.getpass("The same passphrase again: ") != passphrase:
                raise DeskError("The two passphrases are different.")
            keygen(args.desk, passphrase)
            print(f"Keys made in {args.desk}. Copy the folder to two encrypted USB drives now.\n"
                  f"Build the app with CLIPFORGE_LICENCE_PUBLIC_KEYS={args.desk / PUBLIC_FILE}")
            return 0
        if args.command == "issue":
            paths = [issue(args.desk, passphrase, args.request, customer=args.customer, number=args.licence, years=years)]
        elif args.command == "move":
            paths = [move(args.desk, passphrase, args.licence, args.pc, args.request)]
        else:
            paths = renew(args.desk, passphrase, args.licence, years=years)
        for path in paths:
            print(f"Send this file to the buyer: {path}")
        return 0
    except (DeskError, RequestCodeError) as exc:
        print(f"Not done: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
