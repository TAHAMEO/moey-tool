"""Claude (MCP): the HTTP endpoint Claude connects to, and its set-up for the owner.

``POST /api/mcp`` is MCP's Streamable HTTP transport in its simplest form: one JSON-RPC message (or
batch) per request, answered with JSON; no server-sent events and no session to keep, because every
tool answers in one go. It needs ``Authorization: Bearer <token>`` (Settings → Claude (MCP)).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session as DbSession

from ...config import get_settings
from ...db.base import get_db, session_scope
from ...mcp_server import claude_desktop, tokens
from ...mcp_server.protocol import Session
from ...security.audit import audit
from ...security.local_guard import is_loopback_host
from ..deps import Principal, client_ip, owner

router = APIRouter(tags=["mcp"])

MAX_BODY = 1_000_000


def _refuse(status: int, message: str) -> JSONResponse:
    headers = {"WWW-Authenticate": 'Bearer realm="clipforge"'} if status == 401 else None
    return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32001, "message": message}},
                        status_code=status, headers=headers)


def _origin_allowed(origin: str | None) -> bool:
    """MCP's rule against DNS rebinding: a browser page from another site may not call the endpoint."""
    if origin is None:
        return True  # Claude Desktop / Claude Code send none
    from urllib.parse import urlsplit

    netloc = urlsplit(origin).netloc
    return bool(netloc) and (is_loopback_host(netloc) or origin.rstrip("/") in get_settings().allowed_origins)


@router.post("/mcp")
async def mcp_endpoint(request: Request):
    if not _origin_allowed(request.headers.get("origin")):
        return _refuse(403, "Requests from other websites are not accepted.")
    header = request.headers.get("authorization", "")
    token = header[7:].strip() if header.lower().startswith("bearer ") else None
    with session_scope() as db:
        user_id = tokens.check(db, token)
    if user_id is None:
        return _refuse(401, "Missing or wrong CLIPFORGE access token. Make one in CLIPFORGE → Settings → Claude (MCP).")
    body = await request.body()
    if len(body) > MAX_BODY:
        return _refuse(413, "Message too large.")
    from starlette.concurrency import run_in_threadpool

    # The tools are ordinary (blocking) code, like the rest of the API: run them off the event loop.
    session = Session(lambda: user_id, on_connect=lambda client: tokens.record_connection(client, "http"))
    answer = await run_in_threadpool(session.handle_text, body.decode("utf-8", "replace"))
    if answer is None:
        return Response(status_code=202)
    return Response(answer, media_type="application/json")


@router.get("/mcp")
def mcp_stream_not_offered():
    # No server-initiated messages: the spec's answer for "no SSE stream here".
    return Response(status_code=405, headers={"Allow": "POST"})


# ------------------------------------------------------------------ set-up (owner)
def _desktop_root() -> Path | None:
    """The Windows app's installation folder (it holds config.env), when this is that app."""
    if not get_settings().local_mode:
        return None
    root = Path(__file__).resolve().parents[5]  # <root>/app/backend/clipforge/api/routes/mcp.py
    return root if (root / "config.env").is_file() else None


def stdio_command() -> dict:
    """What Claude Desktop / Claude Code start to talk to this installation over stdio."""
    root = _desktop_root()
    if root is not None:
        python = root / "runtime" / "venv" / "Scripts" / "python.exe"
        if not python.is_file():
            python = Path(sys.executable)
        return {"kind": "desktop", "command": str(python),
                "args": ["-m", "clipforge.cli", "desktop", "mcp", "--root", str(root)]}
    if Path("/.dockerenv").exists() or os.environ.get("CLIPFORGE_IN_DOCKER"):
        return {"kind": "docker", "command": "docker",
                "args": ["compose", "--project-name", "clipforge", "exec", "-T", "api", "clipforge", "mcp"],
                "note": "Run Claude on the server CLIPFORGE runs on, or use the HTTP connection."}
    return {"kind": "server", "command": "clipforge", "args": ["mcp"],
            "note": "Needs the same CLIPFORGE_* settings as the API (run it where `clipforge api` runs)."}


def _desktop_entry(stdio: dict) -> dict:
    return {"command": stdio["command"], "args": stdio["args"]}


def setup_info(db: DbSession) -> dict:
    url = get_settings().public_base_url.rstrip("/") + "/api/mcp"
    stdio = stdio_command()
    desktop_config = {"mcpServers": {"clipforge": _desktop_entry(stdio)}}
    # One-click set-up only where CLIPFORGE runs as the user on their own computer (the Windows app):
    # a server can't (and mustn't) write into someone's Claude Desktop config.
    one_click = (claude_desktop.status(claude_desktop.config_path(), _desktop_entry(stdio))
                 if get_settings().local_mode else None)
    return {
        "http_url": url,
        "token": tokens.info(db),
        "last_connection": tokens.last_connection(db),
        "stdio": stdio,
        "claude_desktop": one_click,
        "claude_desktop_config": json.dumps(desktop_config, indent=2),
        "claude_code_stdio": "claude mcp add clipforge -- " + " ".join(_quote(p) for p in [stdio["command"], *stdio["args"]]),
        "claude_code_http": f'claude mcp add --transport http clipforge {url} --header "Authorization: Bearer <token>"',
    }


def _quote(part: str) -> str:
    return f'"{part}"' if (" " in part or "\\" in part) else part


@router.get("/mcp/setup")
def mcp_setup(db: DbSession = Depends(get_db, scope="function"), _: Principal = Depends(owner)) -> dict:
    return setup_info(db)


@router.post("/mcp/token")
def mcp_new_token(request: Request, db: DbSession = Depends(get_db, scope="function"),
                  principal: Principal = Depends(owner)) -> dict:
    """A new access token (shown once; the previous one stops working)."""
    token = tokens.create(db, principal.id)
    audit(db, "mcp.token_created", user_id=principal.id, target_type="mcp", target_id=None, details={},
          ip=client_ip(request))
    info = setup_info(db)
    return {**info, "new_token": token,
            "claude_code_http": info["claude_code_http"].replace("<token>", token)}


@router.delete("/mcp/token")
def mcp_remove_token(request: Request, db: DbSession = Depends(get_db, scope="function"),
                     principal: Principal = Depends(owner)) -> dict:
    if not tokens.revoke(db):
        raise HTTPException(404, {"code": "not_found", "message": "There is no access token."})
    audit(db, "mcp.token_removed", user_id=principal.id, target_type="mcp", target_id=None, details={},
          ip=client_ip(request))
    return {"ok": True}


@router.post("/mcp/claude-desktop")
def mcp_add_to_claude_desktop(request: Request, db: DbSession = Depends(get_db, scope="function"),
                              principal: Principal = Depends(owner)) -> dict:
    """Merge CLIPFORGE into Claude Desktop's config (backup first; other entries kept)."""
    path = _one_click_path()
    try:
        changed = claude_desktop.install(path, _desktop_entry(stdio_command()))
    except claude_desktop.ConfigProblem as exc:
        raise HTTPException(409, {"code": "config_problem", "message": str(exc)}) from exc
    except OSError as exc:
        raise HTTPException(409, {"code": "config_problem",
                                  "message": f"Couldn't write Claude Desktop's config ({exc.strerror or exc}): {path}"}) from exc
    audit(db, "mcp.claude_desktop_added", user_id=principal.id, target_type="mcp", target_id=None,
          details={"changed": changed}, ip=client_ip(request))
    return {**setup_info(db), "changed": changed}


@router.delete("/mcp/claude-desktop")
def mcp_remove_from_claude_desktop(request: Request, db: DbSession = Depends(get_db, scope="function"),
                                   principal: Principal = Depends(owner)) -> dict:
    path = _one_click_path()
    try:
        changed = claude_desktop.uninstall(path)
    except (claude_desktop.ConfigProblem, OSError) as exc:
        raise HTTPException(409, {"code": "config_problem", "message": str(exc)}) from exc
    audit(db, "mcp.claude_desktop_removed", user_id=principal.id, target_type="mcp", target_id=None,
          details={"changed": changed}, ip=client_ip(request))
    return {**setup_info(db), "changed": changed}


def _one_click_path() -> Path:
    if not get_settings().local_mode:
        raise HTTPException(409, {"code": "not_here", "message": "Only the CLIPFORGE app on your own computer can set up Claude Desktop. "
                                                                 "Copy the settings shown instead."})
    path = claude_desktop.config_path()
    if path is None:
        raise HTTPException(409, {"code": "no_claude", "message": "Claude Desktop isn't installed for this Windows user. "
                                                                 "Install it from claude.ai/download, open it once, then try again."})
    return path
