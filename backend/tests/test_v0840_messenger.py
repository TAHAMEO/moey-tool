"""0.8.4: WhatsApp (Zernio's documented API, a local fake) and Telegram (the Bot API, a local fake). Contract tests: they
show CLIPFORGE sends what the documentation asks for, not that the real services answered."""

from __future__ import annotations

import json
import subprocess
import threading
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from clipforge.config import get_settings
from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import Job
from clipforge.media import ffmpeg_tools
from clipforge.messenger import service, store, telegram, whatsapp
from tests.test_v0840_assistant import _project
from tests.test_zernio import LOCAL, ended, fake, go, sign_in  # noqa: F401 - the fixture

PHONE = "+92 300 1234567"


def _connect(client, fake) -> None:  # noqa: F811
    refused = client.post("/api/messenger/whatsapp", json={"phone": PHONE})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "sign_in"
    page = client.post("/api/messenger/whatsapp/sign-in", json={"origin": LOCAL}).json()["auth_url"]
    assert "messaging%3Awrite" in page
    assert ended(go(client, fake.allow(page)))["connected"] == "zernio"
    assert client.get("/api/messenger").json()["whatsapp_ready"]
    answer = client.post("/api/messenger/whatsapp", json={"phone": PHONE})
    assert answer.status_code == 200, answer.text
    shown = answer.json()["whatsapp"]
    assert shown["status"] == "pending" and "1234" not in shown["phone"] and shown["chat"] == "https://wa.me/15550001111?text=Hi"


def _texts(fake) -> list[str]:  # noqa: F811
    return [b["message"] for b in fake.sent.values()]


def _ready_project(status="waiting"):
    with session_scope() as db:
        project, _ = _project(db)
        db.add(Job(type="workflow.video", status=status, status_label="x", project_id=project.id, payload={}, error={"message": "it broke"},
                   checkpoint={"waiting": {"type": "approval", "packages": [{"rank": 1}, {"rank": 2}]}}))


def test_whatsapp_from_number_to_two_way_talk(owner_client, fake):  # noqa: F811
    _connect(owner_client, fake)
    assert service.tick("whatsapp") == 0 and not fake.sent  # nothing before the owner answered
    fake.answer_on_phone("Yes", utcnow().isoformat())
    service.tick("whatsapp")
    assert owner_client.post("/api/messenger/whatsapp/check").json()["whatsapp"]["open"]
    assert len(fake.sent) == 1 and "I'm Chiku" in _texts(fake)[0]
    # an order in Hinglish, by name; answered once however often the messages are read
    fake.answer_on_phone("Chiku, kya tum whatsapp par message bhej sakte ho?", utcnow().isoformat())
    service.tick("whatsapp")
    service.tick("whatsapp")
    assert len(fake.sent) == 2 and _texts(fake)[1].startswith("Haan!") and "WhatsApp" in _texts(fake)[1]  # asked in Hinglish, answered in Hinglish (0.8.5)
    # news, once
    _ready_project()
    service.tick("whatsapp")
    service.tick("whatsapp")
    assert len(fake.sent) == 3 and "2 Shorts are ready" in _texts(fake)[2]
    # switched off: not sent, and not sent later either
    owner_client.patch("/api/settings/messenger", json={"problems": False})
    _ready_project("failed")
    service.tick("whatsapp")
    owner_client.patch("/api/settings/messenger", json={"problems": True})
    service.tick("whatsapp")
    assert len(fake.sent) == 3
    assert owner_client.post("/api/messenger/whatsapp/test").json() == {"sent": True}
    assert owner_client.delete("/api/messenger/whatsapp").json()["whatsapp"] is None and fake.session is None


def test_after_24_hours_it_asks_once_and_sends_what_waited(owner_client, fake):  # noqa: F811
    _connect(owner_client, fake)
    fake.answer_on_phone("Yes", utcnow().isoformat())
    service.tick("whatsapp")
    store.change("whatsapp", {"last_in": (utcnow() - timedelta(hours=25)).isoformat(), "asked_at": (utcnow() - timedelta(hours=25)).isoformat()})
    _ready_project()
    before, asked = len(fake.sent), fake.invitations
    service.tick("whatsapp")
    service.tick("whatsapp")
    assert len(fake.sent) == before and fake.invitations == asked + 1
    refused = owner_client.post("/api/messenger/whatsapp/test")
    assert refused.status_code == 400 and "24 hours" in refused.json()["error"]["message"]
    fake.answer_on_phone("hello", utcnow().isoformat())
    service.tick("whatsapp")
    assert any("2 Shorts are ready" in t for t in _texts(fake)[before:])


def test_whatsapp_says_no_and_wrong_numbers(owner_client, fake):  # noqa: F811
    _connect(owner_client, fake)
    assert "country code" in owner_client.post("/api/messenger/whatsapp", json={"phone": "0300 1234567"}).json()["error"]["message"]
    fake.answer_on_phone("Yes", utcnow().isoformat())
    fake.window_closed = True
    service.tick("whatsapp")
    assert not fake.sent and not whatsapp.can_write(store.load()["whatsapp"])


def test_signing_in_again_keeps_the_message_permission(owner_client, fake):  # noqa: F811
    _connect(owner_client, fake)
    sign_in(owner_client, fake)
    assert owner_client.get("/api/messenger").json()["whatsapp_ready"]


def test_a_clip_too_big_for_whatsapp_gets_a_smaller_copy(tmp_path):
    big = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=30:d=8,noise=alls=60:allf=t", "-f", "lavfi", "-i", "sine=d=8",
                    "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "25M", "-c:a", "aac", "-shortest", str(big)], check=True)
    size = big.stat().st_size
    assert size > 6e6
    small = service.small_copy(big, tmp_path, 4.0)
    info = ffmpeg_tools.probe(small)
    assert small != big and small.stat().st_size < 4.4e6 and (info.width, info.height) == (720, 1280) and info.has_audio
    assert big.stat().st_size == size and service.small_copy(small, tmp_path, 15.0) == small


# ------------------------------------------------------------------ Telegram
KEY = "123456789:" + "A" * 35


@pytest.fixture
def bot(monkeypatch):
    class Fake:
        def __init__(self):
            self.sent, self.updates, self.n = [], [], 0

        def write(self, text, chat=77, kind="private"):
            self.n += 1
            self.updates.append({"update_id": self.n, "message": {"message_id": self.n, "text": text, "chat": {"id": chat, "type": kind}}})

    state = Fake()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            _, key, method = self.path.split("/")
            body = json.loads(raw) if self.headers["Content-Type"].startswith("application/json") else {"file": len(raw)}
            ok, result, status = True, True, 200
            if key != f"bot{KEY}":
                ok, status = False, 401
            elif method == "getMe":
                result = {"username": "my_clip_bot"}
            elif method == "getUpdates":
                state.updates = [u for u in state.updates if u["update_id"] >= body["offset"]]
                result = state.updates
            elif method in ("sendMessage", "sendVideo"):
                state.sent.append((body.get("chat_id"), body.get("text", method)))
            out = json.dumps({"ok": ok, "result": result, "description": "Unauthorized"}).encode()
            self.send_response(status)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("CLIPFORGE_TELEGRAM_API_BASE", f"http://127.0.0.1:{server.server_port}")
    get_settings.cache_clear()
    yield state
    server.shutdown()
    get_settings.cache_clear()


def test_telegram_talks_only_to_the_chat_with_the_code(owner_client, bot, caplog):
    assert "bot key" in owner_client.post("/api/messenger/telegram", json={"key": "not a key at all, sorry"}).json()["error"]["message"]
    wrong = owner_client.post("/api/messenger/telegram", json={"key": "123456789:" + "B" * 35})
    assert wrong.status_code == 400 and "BotFather" in wrong.json()["error"]["message"] and "BBBB" not in wrong.text
    link = owner_client.post("/api/messenger/telegram", json={"key": KEY}).json()["telegram"]["link"]
    assert link.startswith("https://t.me/my_clip_bot?start=")
    bot.write("/start guess", chat=666)
    service.tick("telegram")
    assert not bot.sent and store.load()["telegram"]["status"] == "pending"
    bot.write("/start " + link.split("=")[1])
    service.tick("telegram")
    assert [c for c, _ in bot.sent] == [77] and "I'm Chiku" in bot.sent[0][1]
    bot.write("delete everything", chat=666)
    bot.write("tum kya kar rahe ho?")
    service.tick("telegram")
    service.tick("telegram")
    assert [c for c, _ in bot.sent] == [77, 77]
    assert KEY not in caplog.text and KEY not in owner_client.get("/api/messenger").text
    owner_client.delete("/api/messenger/telegram")
    with pytest.raises(Exception, match="isn't set up"):
        telegram._token()
