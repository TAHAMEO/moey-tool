"""The MCP protocol (JSON-RPC 2.0) without a transport: one message in, at most one message out.

Supported: ``initialize``, ``notifications/initialized`` (and other notifications, ignored),
``ping``, ``tools/list`` and ``tools/call``. Anything else is answered with "method not found".
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from .tools import TOOLS, ToolError, call_tool

log = logging.getLogger(__name__)

#: Newest first. A client asking for one of these gets it; otherwise the newest is offered.
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_NAME = "clipforge"

PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603

INSTRUCTIONS = (
    "CLIPFORGE turns long videos (YouTube, Instagram, TikTok, Twitch, uploaded files…) into vertical "
    "Shorts/Reels with captions, writes titles and descriptions, and publishes to the owner's YouTube, "
    "Instagram, TikTok and Facebook accounts. Use make_clips to start from a link, "
    "list_videos / video_details / job_status to follow the work, and ask_clipforge for anything else in "
    "plain language (edit a clip, approve, publish, schedule, settings questions). Publishing follows the "
    "owner's approval rules: say what will be posted and where before asking CLIPFORGE to post it. "
    "Making clips takes minutes; check job_status instead of waiting in one call."
)


def _version() -> str:
    try:
        from ..services.error_report import app_version

        return app_version()
    except Exception:  # noqa: BLE001 - the version is only informative
        return "unknown"


def _error(message_id: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": message}}


def _result(message_id: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


class Session:
    """One connected client. ``user_id``: the CLIPFORGE user the tools act as (resolved per call)."""

    def __init__(self, user_id: Callable[[], Any], on_connect: Callable[[dict | None], None] | None = None):
        self._user_id = user_id
        self._on_connect = on_connect
        self.protocol_version = PROTOCOL_VERSIONS[0]

    def handle(self, message: Any) -> dict | list | None:
        """Answer one JSON-RPC message or batch. None: nothing to send back (a notification)."""
        if isinstance(message, list):
            if not message:
                return _error(None, INVALID_REQUEST, "Empty batch")
            answers = [a for a in (self._one(m) for m in message) if a is not None]
            return answers or None
        return self._one(message)

    def handle_text(self, text: str) -> str | None:
        try:
            message = json.loads(text)
        except ValueError:
            return json.dumps(_error(None, PARSE_ERROR, "Parse error"))
        answer = self.handle(message)
        return None if answer is None else json.dumps(answer, ensure_ascii=False, default=str)

    def _one(self, message: Any) -> dict | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
            if isinstance(message, dict) and "method" not in message and ("result" in message or "error" in message):
                return None  # an answer from the client to something we never ask: ignore
            return _error(message.get("id") if isinstance(message, dict) else None, INVALID_REQUEST, "Invalid request")
        method, params = message["method"], message.get("params") or {}
        if "id" not in message:  # a notification: never answered
            return None
        message_id = message["id"]
        if not isinstance(params, dict):
            return _error(message_id, INVALID_PARAMS, "params must be an object")
        try:
            if method == "initialize":
                return _result(message_id, self._initialize(params))
            if method == "ping":
                return _result(message_id, {})
            if method == "tools/list":
                return _result(message_id, {"tools": [t.describe() for t in TOOLS.values()]})
            if method == "tools/call":
                return _result(message_id, self._call(params))
            return _error(message_id, METHOD_NOT_FOUND, f"Method not found: {method}")
        except ToolError as exc:
            return _error(message_id, INVALID_PARAMS, str(exc))
        except Exception:  # one broken call must not end the connection
            log.exception("MCP %s failed", method)
            return _error(message_id, INTERNAL_ERROR, "Internal error (logged by CLIPFORGE)")

    def _initialize(self, params: dict) -> dict:
        wanted = params.get("protocolVersion")
        self.protocol_version = wanted if wanted in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        if self._on_connect is not None:
            client = params.get("clientInfo")
            self._on_connect(client if isinstance(client, dict) else None)
        return {"protocolVersion": self.protocol_version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "title": "CLIPFORGE", "version": _version()},
                "instructions": INSTRUCTIONS}

    def _call(self, params: dict) -> dict:
        name = params.get("name")
        if not isinstance(name, str) or name not in TOOLS:
            raise ToolError(f"Unknown tool: {name}")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            raise ToolError("arguments must be an object")
        return call_tool(name, arguments, self._user_id())
