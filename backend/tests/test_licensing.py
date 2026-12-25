"""Licences: two PCs per buyer, each key for one PC only, checked without the internet."""

from __future__ import annotations

import base64
import importlib.util
import json
import struct
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from clipforge import licensing
from clipforge.licensing import keys, pc
from clipforge.licensing import licence as files

ROOT = Path(__file__).resolve().parents[2]
PASS = "four random words here"
OFFICE = (b"brd-A", b"sys-A", b"drv-A")
HOME = (b"brd-B", b"sys-B", b"drv-B")
FRIEND = (b"brd-C", b"sys-C", b"drv-C")


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / "licences" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


desk_tool = _load("licence_desk")


@pytest.fixture
def desk(tmp_path):
    desk_tool.keygen(tmp_path / "desk", PASS)
    return tmp_path / "desk"


@pytest.fixture
def sold(desk, monkeypatch, tmp_path):
    """A copy that is sold: it knows the public keys and runs on the office PC."""
    from clipforge.config import get_settings

    public = json.loads((desk / "public-keys.json").read_text())
    monkeypatch.setattr(keys, "ED25519_PUBLIC", public["ed25519"])
    monkeypatch.setattr(keys, "ML_DSA_65_PUBLIC", public["ml_dsa_65"])
    monkeypatch.setenv("CLIPFORGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(licensing, "_last", None)
    use_pc(monkeypatch, OFFICE)
    get_settings.cache_clear()
    yield desk
    monkeypatch.undo()
    get_settings.cache_clear()
    licensing._last = None


def use_pc(monkeypatch, which):
    monkeypatch.setattr(licensing, "this_pc", lambda: which)
    monkeypatch.setattr(licensing, "request_code", lambda: pc.request_code(which))
    monkeypatch.setattr(licensing, "_last", None)


def refused(text: str) -> str:
    with pytest.raises(licensing.LicenceError) as caught:
        licensing.install(text)
    return caught.value.code


# ------------------------------------------------------------------ one key, one PC
def test_a_key_works_on_its_pc_and_on_no_other(sold, monkeypatch):
    text = desk_tool.issue(sold, PASS, pc.request_code(OFFICE), customer="Buyer One").read_text()
    assert licensing.status()["code"] == "missing" and not licensing.allowed()
    assert licensing.install(text).customer == "Buyer One"
    assert licensing.allowed()
    # The same installation folder copied to another PC, and the same key typed in there: both refused.
    use_pc(monkeypatch, FRIEND)
    assert not licensing.allowed() and licensing.status()["code"] == "other_pc"
    assert refused(text) == "other_pc"


def test_two_pcs_per_buyer_and_no_third(sold, monkeypatch):
    first = desk_tool.issue(sold, PASS, pc.request_code(OFFICE), customer="Buyer One")
    second = desk_tool.issue(sold, PASS, pc.request_code(HOME), number="CF-" + first.name.split("-", 1)[1].rsplit("-", 1)[0])
    assert licensing.install(first.read_text()).seat == 1
    assert refused(second.read_text()) == "other_pc"
    use_pc(monkeypatch, HOME)
    assert licensing.install(second.read_text()).seat == 2
    number = licensing.current().number
    with pytest.raises(desk_tool.DeskError, match="already has its 2 PCs"):
        desk_tool.issue(sold, PASS, pc.request_code(FRIEND), number=number)
    # Asking again for a PC that already has a key uses no further place.
    again = desk_tool.issue(sold, PASS, pc.request_code(HOME), number=number)
    assert again == second and len(desk_tool.ledger(sold)["licences"][number]["pcs"]) == 2


def test_a_replaced_pc_and_a_renewal(sold, monkeypatch):
    first = desk_tool.issue(sold, PASS, pc.request_code(OFFICE), customer="Buyer One")
    number = next(iter(desk_tool.ledger(sold)["licences"]))
    moved = desk_tool.move(sold, PASS, number, 1, pc.request_code(HOME))
    use_pc(monkeypatch, HOME)
    before = licensing.install(moved.read_text())
    assert before.seat == 1 and moved == first
    [renewed] = desk_tool.renew(sold, PASS, number, years=1)
    assert licensing.install(renewed.read_text()).expires > before.expires
    entry = desk_tool.ledger(sold)["licences"][number]
    assert len(entry["pcs"]) == 1 and len(entry["moved"]) == 1


# ------------------------------------------------------------------ changed and forged files
def test_changed_terms_are_refused(sold):
    outer = json.loads(desk_tool.issue(sold, PASS, pc.request_code(FRIEND), customer="Buyer One").read_text())
    terms = json.loads(base64.b64decode(outer["payload"]))
    terms["pc"] = [part.hex() for part in OFFICE]
    outer["payload"] = base64.b64encode(json.dumps(terms).encode()).decode()
    assert refused(json.dumps(outer)) == "signature"


def test_both_signatures_are_needed(sold, tmp_path):
    good = json.loads(desk_tool.issue(sold, PASS, pc.request_code(OFFICE), customer="Buyer One").read_text())
    desk_tool.keygen(tmp_path / "forger", PASS)
    forged = json.loads(desk_tool.issue(tmp_path / "forger", PASS, pc.request_code(OFFICE), customer="Buyer One").read_text())
    assert refused(json.dumps(forged)) == "signature"
    if forged["payload"] == good["payload"]:  # same terms, so one genuine signature fits: still not enough
        for one in ("ed25519", "ml_dsa_65"):
            assert refused(json.dumps({**good, one: forged[one]})) == "signature"


@pytest.mark.parametrize("text", ["", "hello", "{}", "[]", "null", '{"clipforge_licence": 1}', "x" * 40_000,
                                  '{"clipforge_licence": 1, "payload": 5, "ed25519": "", "ml_dsa_65": ""}'])
def test_other_files_are_refused_and_the_licence_stays(sold, text):
    licensing.install(desk_tool.issue(sold, PASS, pc.request_code(OFFICE), customer="Buyer One").read_text())
    assert refused(text) == "damaged"
    assert licensing.allowed()


# ------------------------------------------------------------------ dates
def test_dates():
    today = date(2026, 12, 25)
    licence = files.Licence("CF-2026-000001", "Buyer", 1, 2, OFFICE, today, today + timedelta(days=365))
    files.check(licence, OFFICE, today)
    files.check(licence, OFFICE, licence.expires)
    for day, code in ((licence.expires + timedelta(days=1), "expired"), (today - timedelta(days=30), "clock")):
        with pytest.raises(licensing.LicenceError) as caught:
            files.check(licence, OFFICE, day)
        assert caught.value.code == code
    assert desk_tool._expiry(date(2028, 2, 29), 1) == date(2029, 2, 28)
    assert desk_tool._expiry(today, None) is None


# ------------------------------------------------------------------ which PC
def test_same_pc():
    a, b, c = OFFICE
    assert pc.same_pc(OFFICE, (a, b"other", b"other"))      # Windows installed again, a new disk
    assert not pc.same_pc(OFFICE, (b"other", b, c))         # the disk copied into another PC
    assert not pc.same_pc(OFFICE, (None, b, c))
    assert pc.same_pc((None, b, c), (a, b, c)) and not pc.same_pc((None, b, c), (a, b, b"other"))
    assert not pc.same_pc((None, None, None), (None, None, None))


def test_request_codes():
    for which in (OFFICE, (None, b"sys-B", None)):
        code = pc.request_code(which)
        assert len(code) == 39 and pc.read_request_code(f" {code.lower()} \n") == which
    code = pc.request_code(OFFICE)
    wrong = ("B" if code[7] != "B" else "C").join((code[:7], code[8:]))
    for bad in (wrong, code[:-5], "", "hello", pc.request_code((None, None, None))):
        with pytest.raises(pc.RequestCodeError):
            pc.read_request_code(bad)


def test_the_mainboard_number_is_found():
    def table(number: bytes) -> bytes:
        bios = bytes([0, 24]) + b"\0" * 22 + b"Maker\0Version\0\0"
        system = bytes([1, 27]) + b"\0" * 6 + number + b"\0" * 3 + b"\0\0"
        body = bios + system + bytes([127, 4, 0, 0, 0, 0])
        return b"\0\3\0\0" + struct.pack("<I", len(body)) + body

    number = bytes(range(100, 116))
    assert pc.board_number(table(number)) == number.hex()
    assert pc.board_number(table(b"\xff" * 16)) is None  # a placeholder
    assert pc.board_number(b"") is None and pc.board_number(table(number)[:30]) is None


# ------------------------------------------------------------------ the app
@pytest.fixture
def sold_app(sold, monkeypatch):
    from clipforge.api.app import create_app
    from clipforge.config import get_settings

    monkeypatch.setenv("CLIPFORGE_LOCAL_MODE", "true")
    get_settings.cache_clear()
    with TestClient(create_app(), base_url="http://127.0.0.1:38100", headers={"x-forwarded-host": "localhost:3000"}) as client:
        yield sold, client


def test_the_app_asks_for_the_key_and_then_opens(sold_app):
    desk, client = sold_app
    assert client.get("/api/health").status_code == 200
    locked = client.get("/api/auth/me")
    assert locked.status_code == 402 and locked.json()["error"]["code"] == "licence" and "set-cookie" not in locked.headers
    for path in ("/api/projects", "/api/licences", "/api/healthy", "/api/settings"):
        assert client.get(path).status_code == 402, path
    state = client.get("/api/licence").json()
    assert state["required"] and not state["ok"] and state["code"] == "missing"
    wrong = desk_tool.issue(desk, PASS, pc.request_code(FRIEND), customer="Somebody else").read_text()
    answer = client.post("/api/licence", json={"licence": wrong})
    assert answer.status_code == 400 and answer.json()["error"]["code"] == "licence_other_pc"
    right = desk_tool.issue(desk, PASS, state["request_code"], customer="Buyer One").read_text()
    answer = client.post("/api/licence", json={"licence": right})
    assert answer.status_code == 200 and answer.json()["ok"] and answer.json()["pcs"] == 2
    assert client.get("/api/auth/me").status_code == 200
    assert client.get("/api/projects").status_code == 200


def test_other_websites_cannot_ask(sold_app):
    _, client = sold_app
    assert client.get("/api/licence", headers={"x-forwarded-host": "attacker.example"}).status_code == 403


def test_workers_and_claude_wait_for_the_key(sold, monkeypatch):
    from clipforge.jobs import queue
    from clipforge.jobs.worker import Worker
    from clipforge.mcp_server import stdio

    with pytest.raises(RuntimeError, match="licence"):
        stdio.owner_id()
    worker = Worker(["default"])
    monkeypatch.setattr(queue, "claim", lambda *a, **k: pytest.fail("a job was started without a licence"))
    monkeypatch.setattr(worker._stop, "wait", lambda seconds=None: worker._stop.set())
    assert worker.run() == 0


def test_a_copy_that_is_not_sold_needs_no_key(owner_client):
    assert keys.ED25519_PUBLIC == "" and keys.ML_DSA_65_PUBLIC == ""
    assert not licensing.required() and licensing.allowed()
    assert owner_client.get("/api/licence").json() == {"required": False, "ok": True}
    assert owner_client.post("/api/licence", json={"licence": "x"}).status_code == 409


# ------------------------------------------------------------------ the seller's side
def test_secret_keys_stay_out_of_projects_and_are_never_replaced(desk, tmp_path):
    with pytest.raises(desk_tool.DeskError, match="inside a Git project"):
        desk_tool.keygen(ROOT / "var" / "desk", PASS)
    with pytest.raises(desk_tool.DeskError, match="already exists"):
        desk_tool.keygen(desk, PASS)
    with pytest.raises(desk_tool.DeskError, match="at least"):
        desk_tool.keygen(tmp_path / "short", "short")
    assert b"ENCRYPTED" in (desk / "secret-ml-dsa-65.pem").read_bytes()
    with pytest.raises(desk_tool.DeskError, match="passphrase"):
        desk_tool.issue(desk, "a wrong passphrase", pc.request_code(OFFICE), customer="Buyer")
    assert desk_tool.ledger(desk) == {"licences": {}}  # nothing was sold, so nothing is written down


def test_only_the_installer_build_puts_the_keys_in(desk, tmp_path):
    target = tmp_path / "keys.py"
    target.write_text((ROOT / "backend/clipforge/licensing/keys.py").read_text())
    _load("bake_keys").main(str(desk / "public-keys.json"), str(target))
    spec = importlib.util.spec_from_file_location("baked_keys", target)
    baked = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(baked)
    public = json.loads((desk / "public-keys.json").read_text())
    assert baked.ED25519_PUBLIC == public["ed25519"] and baked.ML_DSA_65_PUBLIC == public["ml_dsa_65"]
    # The seller's tool is not in the folders the installer packs.
    packed = (ROOT / "installer/windows/build.sh").read_text().split("--exclude-standard -- ", 1)[1].split("|", 1)[0]
    assert "tools" not in packed


def test_compiling_never_touches_the_real_source():
    spec = importlib.util.spec_from_file_location("compile_backend", ROOT / "tools/protect/compile_backend.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    package = ROOT / "backend/clipforge"
    chosen = {path.relative_to(package).as_posix() for path in tool.files(package)}  # stops if a listed file has moved
    assert {"licensing/licence.py", "licensing/keys.py", "api/app.py", "jobs/worker.py"} <= chosen
    assert all((package / item).is_file() for item in tool.NOT) and not chosen & set(tool.NOT)
    run = subprocess.run([sys.executable, str(ROOT / "tools/protect/compile_backend.py"), str(ROOT / "backend")],
                         capture_output=True, text=True, check=False)
    assert run.returncode != 0 and "Git project" in run.stderr
    assert (package / "licensing/licence.py").is_file()
