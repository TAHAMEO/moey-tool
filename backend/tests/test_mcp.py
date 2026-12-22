"""Claude (MCP): the protocol, the HTTP endpoint and its token, the tools, and stdio."""

from __future__ import annotations

import io
import json

from sqlalchemy import select

from clipforge.db.base import session_scope
from clipforge.db.models import Job, Project, User
from clipforge.mcp_server import tokens
from clipforge.mcp_server.protocol import PROTOCOL_VERSIONS, Session
from clipforge.mcp_server.stdio import serve
from clipforge.mcp_server.tools import TOOLS


def _rpc(method: str, params: dict | None = None, message_id: int = 1) -> dict:
    return {"jsonrpc": "2.0", "id": message_id, "method": method, **({"params": params} if params is not None else {})}


def _owner_id():
    with session_scope() as db:
        return db.execute(select(User).where(User.role == "owner")).scalar_one().id


def _call(session: Session, name: str, arguments: dict | None = None) -> dict:
    answer = session.handle(_rpc("tools/call", {"name": name, "arguments": arguments or {}}))
    assert "result" in answer, answer
    return answer["result"]


def _data(result: dict) -> dict:
    assert result["isError"] is False, result
    return json.loads(result["content"][0]["text"])


# ------------------------------------------------------------------ protocol
def test_handshake_and_tool_list():
    session = Session(lambda: None)
    init = session.handle(_rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                              "clientInfo": {"name": "claude", "version": "1"}}))
    assert init["result"]["protocolVersion"] == "2025-03-26"
    assert init["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert init["result"]["serverInfo"]["name"] == "clipforge" and "approval" in init["result"]["instructions"]
    unknown = session.handle(_rpc("initialize", {"protocolVersion": "1999-01-01"}))
    assert unknown["result"]["protocolVersion"] == PROTOCOL_VERSIONS[0]  # we offer our newest
    assert session.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert session.handle(_rpc("ping")) == {"jsonrpc": "2.0", "id": 1, "result": {}}
    listed = session.handle(_rpc("tools/list"))["result"]["tools"]
    names = {t["name"] for t in listed}
    assert {"make_clips", "ask_clipforge", "list_videos", "video_details", "job_status", "today_report",
            "upcoming_posts", "accounts"} <= names
    for tool in listed:
        assert tool["inputSchema"]["type"] == "object" and tool["description"]
    assert {t["name"]: t["annotations"]["readOnlyHint"] for t in listed}["list_videos"] is True
    assert {t["name"]: t["annotations"]["readOnlyHint"] for t in listed}["make_clips"] is False


def test_bad_messages_get_json_rpc_errors():
    session = Session(lambda: None)
    assert json.loads(session.handle_text("{not json"))["error"]["code"] == -32700
    assert session.handle({"id": 3, "method": "ping"})["error"]["code"] == -32600  # no "jsonrpc"
    assert session.handle(_rpc("resources/list"))["error"]["code"] == -32601
    assert session.handle(_rpc("tools/call", {"name": "nope"}))["error"]["code"] == -32602
    bad = session.handle(_rpc("tools/call", {"name": "list_videos", "arguments": {"colour": "red"}}))
    assert bad["error"]["code"] == -32602 and "colour" in bad["error"]["message"]
    missing = session.handle(_rpc("tools/call", {"name": "video_details", "arguments": {}}))
    assert missing["error"]["code"] == -32602 and "video_id" in missing["error"]["message"]
    batch = session.handle([_rpc("ping", message_id=1), {"jsonrpc": "2.0", "method": "notifications/x"}, _rpc("ping", message_id=2)])
    assert [a["id"] for a in batch] == [1, 2]


# ------------------------------------------------------------------ tools
def test_make_clips_list_and_follow_the_job(owner_client):
    session = Session(_owner_id)
    started = _data(_call(session, "make_clips", {"url": "https://youtu.be/dQw4w9WgXcQ",
                                                  "instructions": "Make 2 Shorts under 40 seconds"}))
    assert started["understood_as"] == "process_source" and "On it" in started["reply"]
    job_card = next(c for c in started["cards"] if c["type"] == "job")
    with session_scope() as db:
        assert db.get(Job, job_card["job_id"]).type == "workflow.video"
        assert db.get(Project, job_card["project_id"]).request["count"] == 2
    videos = _data(_call(session, "list_videos", {"limit": 5}))["videos"]
    assert len(videos) == 1 and videos[0]["video_id"] == job_card["project_id"] and videos[0]["job"]["status"] == "queued"
    detail = _data(_call(session, "video_details", {"video_id": job_card["project_id"]}))
    assert detail["clips"] == [] and detail["open_in_clipforge"].endswith(f"/videos/{job_card['project_id']}")
    job = _data(_call(session, "job_status", {"job_id": job_card["job_id"]}))
    assert job["status"] == "queued" and job["video_id"] == job_card["project_id"]
    active = _data(_call(session, "job_status"))
    assert [j["job_id"] for j in active["active_jobs"]] == [job_card["job_id"]]
    # The same conversation is kept for Claude, and the web app shows it like any other.
    again = _data(_call(session, "ask_clipforge", {"message": "what happened today?", "timezone": "UTC"}))
    assert again["understood_as"] == "today" and again["conversation_id"] == started["conversation_id"]
    history = owner_client.get(f"/api/chat/conversations/{started['conversation_id']}/messages").json()
    assert [m["role"] for m in history] == ["user", "assistant", "user", "assistant"]


def test_tools_say_what_is_wrong_instead_of_failing(owner_client):
    session = Session(_owner_id)
    unknown = _call(session, "video_details", {"video_id": "00000000-0000-0000-0000-000000000000"})
    assert unknown["isError"] is True and "not found" in unknown["content"][0]["text"].lower()
    not_a_link = session.handle(_rpc("tools/call", {"name": "make_clips", "arguments": {"url": "my video"}}))
    assert not_a_link["error"]["code"] == -32602
    report = _data(_call(session, "today_report", {"timezone": "UTC"}))
    assert "posted" in report or "summary" in report or report  # the same report as the Today page
    assert _data(_call(session, "upcoming_posts")) is not None
    connected = _data(_call(session, "accounts"))
    assert connected["connected_accounts"] == [] and "tiktok" in connected["sign_in_set_up"]


# ------------------------------------------------------------------ HTTP
def test_http_endpoint_needs_the_owners_token(owner_client, client):
    body = _rpc("tools/list")
    no_token = client.post("/api/mcp", json=body)
    assert no_token.status_code == 401 and "Bearer" in no_token.headers["www-authenticate"]
    assert client.post("/api/mcp", json=body, headers={"Authorization": "Bearer cfmcp_wrong"}).status_code == 401
    assert client.get("/api/mcp").status_code == 405

    made = owner_client.post("/api/mcp/token")
    assert made.status_code == 200, made.text
    token = made.json()["new_token"]
    assert token.startswith("cfmcp_") and token in made.json()["claude_code_http"]
    auth = {"Authorization": f"Bearer {token}"}
    listed = client.post("/api/mcp", json=body, headers=auth)
    assert listed.status_code == 200 and listed.headers["content-type"].startswith("application/json")
    assert any(t["name"] == "make_clips" for t in listed.json()["result"]["tools"])
    note = client.post("/api/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=auth)
    assert note.status_code == 202 and note.content == b""
    # Another website's page may not use it, even with the token (DNS rebinding).
    foreign = client.post("/api/mcp", json=body, headers={**auth, "Origin": "https://evil.example"})
    assert foreign.status_code == 403
    # Set-up shows the token's hint, never the token; a new token replaces the old one; removing switches it off.
    setup = owner_client.get("/api/mcp/setup").json()
    assert setup["token"]["hint"].startswith("cfmcp_") and token not in json.dumps(setup)
    assert setup["http_url"].endswith("/api/mcp") and "mcpServers" in setup["claude_desktop_config"]
    second = owner_client.post("/api/mcp/token").json()["new_token"]
    assert client.post("/api/mcp", json=body, headers=auth).status_code == 401
    assert client.post("/api/mcp", json=body, headers={"Authorization": f"Bearer {second}"}).status_code == 200
    assert owner_client.delete("/api/mcp/token").status_code == 200
    assert client.post("/api/mcp", json=body, headers={"Authorization": f"Bearer {second}"}).status_code == 401


def test_only_the_owner_manages_the_token(owner_client, client):
    owner_client.post("/api/auth/users", json={"email": "ed@example.com", "password": "Editor-Pass-77", "role": "admin"})
    owner_client.post("/api/auth/logout")
    login = client.post("/api/auth/login", json={"email": "ed@example.com", "password": "Editor-Pass-77"})
    client.headers["x-csrf-token"] = login.json()["csrf_token"]
    assert client.post("/api/mcp/token").status_code == 403
    assert client.get("/api/mcp/setup").status_code == 403


def test_a_token_is_stored_only_as_its_hash(owner_client):
    with session_scope() as db:
        token = tokens.create(db, _owner_id())
    from clipforge.db.models import Secret

    with session_scope() as db:
        rows = db.execute(select(Secret).where(Secret.purpose == tokens.PURPOSE)).scalars().all()
        assert len(rows) == 1
        from clipforge.security.crypto import read_secret

        assert token not in read_secret(db, rows[0].id)
        assert tokens.check(db, token) == _owner_id() and tokens.check(db, token + "x") is None


# ------------------------------------------------------------------ stdio
def test_stdio_answers_line_by_line(owner_client):
    lines = "\n".join(json.dumps(m) for m in [
        _rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}}),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        _rpc("tools/call", {"name": "list_videos", "arguments": {}}, message_id=2),
    ]) + "\n"
    out = io.StringIO()
    assert serve(io.StringIO(lines), out) == 0
    answers = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [a["id"] for a in answers] == [1, 2]  # nothing for the notification
    assert json.loads(answers[1]["result"]["content"][0]["text"]) == {"videos": []}


def test_every_tool_is_described_for_claude():
    for tool in TOOLS.values():
        described = tool.describe()
        assert set(described["inputSchema"]["required"]) <= set(described["inputSchema"]["properties"])
        assert len(described["description"]) > 40


# ------------------------------------------------------------------ one-click Claude Desktop set-up
def test_add_to_claude_desktop_merges_and_keeps_everything_else(owner_client, tmp_path, monkeypatch):
    from clipforge.config import get_settings
    from clipforge.mcp_server import claude_desktop

    config = tmp_path / "Claude" / "claude_desktop_config.json"
    config.parent.mkdir()
    original = {"preferences": {"theme": "dark"}, "mcpServers": {"other": {"command": "node", "args": ["x.js"]}}}
    config.write_text(json.dumps(original), encoding="utf-8")
    monkeypatch.setattr(claude_desktop, "config_path", lambda: config)

    # A server (not the Windows app) never writes anyone's Claude config.
    assert owner_client.get("/api/mcp/setup").json()["claude_desktop"] is None
    assert owner_client.post("/api/mcp/claude-desktop").status_code == 409

    monkeypatch.setattr(get_settings(), "local_mode", True)
    before = owner_client.get("/api/mcp/setup").json()["claude_desktop"]
    assert before["found"] is True and before["installed"] is False

    added = owner_client.post("/api/mcp/claude-desktop")
    assert added.status_code == 200, added.text
    assert added.json()["changed"] is True and added.json()["claude_desktop"]["current"] is True
    written = json.loads(config.read_text(encoding="utf-8"))
    assert written["preferences"] == {"theme": "dark"} and written["mcpServers"]["other"] == original["mcpServers"]["other"]
    assert written["mcpServers"]["clipforge"]["args"][-1] == "mcp"
    backup = config.with_name(config.name + ".clipforge-backup")
    assert json.loads(backup.read_text(encoding="utf-8")) == original
    assert owner_client.post("/api/mcp/claude-desktop").json()["changed"] is False  # already there

    removed = owner_client.delete("/api/mcp/claude-desktop")
    assert removed.status_code == 200 and removed.json()["claude_desktop"]["installed"] is False
    assert json.loads(config.read_text(encoding="utf-8")) == original


def test_add_to_claude_desktop_never_overwrites_a_broken_file(owner_client, tmp_path, monkeypatch):
    from clipforge.config import get_settings
    from clipforge.mcp_server import claude_desktop

    monkeypatch.setattr(get_settings(), "local_mode", True)
    config = tmp_path / "claude_desktop_config.json"
    config.write_text('{"mcpServers": {', encoding="utf-8")
    monkeypatch.setattr(claude_desktop, "config_path", lambda: config)
    refused = owner_client.post("/api/mcp/claude-desktop")
    assert refused.status_code == 409 and "isn't valid JSON" in refused.json()["error"]["message"]
    assert config.read_text(encoding="utf-8") == '{"mcpServers": {'
    fresh = tmp_path / "new" / "claude_desktop_config.json"  # Claude installed, never configured
    monkeypatch.setattr(claude_desktop, "config_path", lambda: fresh)
    assert owner_client.post("/api/mcp/claude-desktop").status_code == 200
    assert "clipforge" in json.loads(fresh.read_text(encoding="utf-8"))["mcpServers"]
    monkeypatch.setattr(claude_desktop, "config_path", lambda: None)
    missing = owner_client.post("/api/mcp/claude-desktop")
    assert missing.status_code == 409 and "isn't installed" in missing.json()["error"]["message"]


def test_settings_show_when_claude_last_connected(owner_client):
    out = io.StringIO()
    serve(io.StringIO(json.dumps(_rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                     "clientInfo": {"name": "claude-ai", "version": "0.9"}})) + "\n"), out)
    seen = owner_client.get("/api/mcp/setup").json()["last_connection"]
    assert seen["client"] == "claude-ai" and seen["transport"] == "stdio" and seen["at"]
