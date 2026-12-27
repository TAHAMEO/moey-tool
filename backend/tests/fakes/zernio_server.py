"""Local fake of Zernio's documented OAuth server and API v2 (docs.zernio.com), for CONTRACT tests only.

It checks what CLIPFORGE sends (PKCE, scopes, strict bodies: an unknown field is refused as Zernio does) and
answers in the documented shapes: rotating refresh tokens, a card needed for the third account, Facebook's list
of Pages, idempotency keys, posts that take a while. It is never reported as real platform integration."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Self
from urllib.parse import parse_qs, urlencode, urlsplit

POST_FIELDS = {"content", "title", "mediaItems", "platforms", "publishNow", "scheduledFor", "isDraft", "visibility", "tags",
               "externalId", "profileId"}
OPTIONS = {
    "youtube": {"title", "visibility", "madeForKids", "categoryId", "playlistId", "tags", "thumbnailUrl", "defaultLanguage",
                "defaultAudioLanguage", "notifySubscribers"},
    "instagram": {"shareToFeed", "thumbOffset", "thumbnailUrl", "contentType"},
    "facebook": {"contentType", "title"},
    "tiktok": {"draft", "privacyLevel", "allowComment", "allowDuet", "allowStitch", "videoCoverTimestampMs",
               "contentPreviewConfirmed", "expressConsentGiven"},
    "linkedin": {"organizationUrn", "firstComment"},
    "threads": {"topicTag", "firstComment"},
    "bluesky": {"langs"},
}
CONNECTION_FIELDS = {"platform", "profileId", "redirectUrl", "reconnectAccountId", "hostedSelection", "singleSelection",
                     "phoneHandoff", "welcome", "brandName"}


class FakeZernio:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.codes: dict[str, dict] = {}
        self.clients: dict[str, dict] = {}
        self.access: set[str] = set()
        self.refresh: str | None = None
        self.refresh_calls = 0
        self.refuse_refresh = False
        self.down = False  # every answer is a 503
        self.card = False  # no payment card: two accounts
        self.profiles: list[dict] = []
        self.profile_limit = False
        self.accounts: dict[str, dict] = {}
        self.connections: dict[str, dict] = {}
        self.media: dict[str, dict] = {}
        self.posts: dict[str, dict] = {}
        self.keys: dict[str, tuple[str, dict]] = {}
        self.lose_post_answer = False  # the post is made, the answer never arrives
        self.post_steps = ["processing", "published"]
        self.leg: dict = {}  # laid over the destination of every post read
        self.post_error: tuple[int, str, str] | None = None
        self.counter = 0
        self.scope = "posts:read posts:write accounts:read accounts:write"
        self.session: dict | None = None  # the phone on WhatsApp's test number
        self.chat: list[dict] = []
        self.sent: dict[str, dict] = {}
        self.invitations = 0
        self.window_closed = False
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def send(self, status: int, payload=None, headers: dict | None = None):
                body = json.dumps(payload).encode() if payload is not None else b""
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

            def fail(self, status: int, code: str, message: str = ""):
                self.send(status, {"error": {"code": code, "type": "error", "message": message or code, "requestId": "r1",
                                             "retryable": status >= 500}})

            def go(self):
                parts = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(parts.query).items()}
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                fake.requests.append({"method": self.command, "path": parts.path, "query": query, "size": len(raw),
                                      "headers": dict(self.headers), "body": raw if len(raw) < 100_000 else b""})
                if fake.down:
                    return self.fail(503, "unavailable")
                if parts.path.startswith("/api/oauth/"):
                    return fake.oauth(self, parts.path.rsplit("/", 1)[-1], raw)
                if parts.path == "/oauth/authorize" or parts.path.startswith("/auth/"):  # a browser: "Allow" is pressed at once
                    page = f"{fake.base}{self.path}"
                    there = fake.allow(page) if parts.path == "/oauth/authorize" else fake.approve(page)
                    return self.send(302, headers={"Location": there})
                if parts.path.startswith("/storage/"):
                    fake.media[parts.path.split("/")[-1]]["bytes"] = len(raw)
                    return self.send(200, {})
                if self.headers.get("Authorization", "").removeprefix("Bearer ") not in fake.access:
                    return self.fail(401, "invalid_token", "The access token expired")
                body = json.loads(raw) if raw else {}
                return fake.api(self, self.command, parts.path.removeprefix("/v2").strip("/").split("/"), query, body)

            do_GET = do_POST = do_PUT = do_DELETE = go

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self) -> Self:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()

    def new(self, prefix: str) -> str:
        self.counter += 1
        return f"{prefix}{self.counter:04d}"

    def count(self, method: str, path: str) -> int:
        return sum(1 for r in self.requests if r["method"] == method and r["path"] == path)

    # ------------------------------------------------------------- the owner's browser
    def allow(self, auth_url: str) -> str:
        """The owner presses "Allow" on Zernio's page: where the browser goes next."""
        q = {k: v[0] for k, v in parse_qs(urlsplit(auth_url).query).items()}
        client = self.clients[q["client_id"]]
        port_free = [urlsplit(u)._replace(netloc="127.0.0.1").geturl() for u in client["redirect_uris"]]
        assert urlsplit(q["redirect_uri"])._replace(netloc="127.0.0.1").geturl() in port_free
        assert q["code_challenge_method"] == "S256" and q["response_type"] == "code"
        code = self.new("code")
        self.codes[code] = q
        return f"{q['redirect_uri']}?" + urlencode({"code": code, "state": q["state"], "iss": self.base})

    def approve(self, auth_url: str, *, username: str | None = None, cancel: bool = False) -> str:
        """The owner presses "Allow" (or cancels) on a platform's page."""
        connection = self.connections[auth_url.rsplit("/", 1)[-1]]
        back = connection["redirectUrl"]
        joint = "&" if "?" in back else "?"
        if cancel:
            connection["status"] = "failed"
            return back + joint + urlencode({"connectionId": connection["id"], "error": "access_denied",
                                             "error_message": "You did not allow it"})
        account = self.connect(connection["platform"], username or f"{connection['platform']}_owner",
                               again=connection.get("reconnectAccountId"))
        connection.update(status="connected", accountIds=[account["id"]])
        return back + joint + urlencode({"connectionId": connection["id"], "connected": connection["platform"],
                                         "accountId": account["id"], "username": account["username"]})

    def connect(self, platform: str, username: str, *, again: str | None = None) -> dict:
        if again:
            self.accounts[again].update(status="connected", needsReconnection=False)
            return self.accounts[again]
        account = {"id": self.new("acc"), "platform": platform, "profileId": self.profiles[0]["id"], "username": username,
                   "platformUserId": f"{platform}:{username}", "displayName": username.title(), "profilePicture": None,
                   "profileUrl": f"https://example.test/{username}", "status": "connected", "needsReconnection": False}
        self.accounts[account["id"]] = account
        return account

    # ------------------------------------------------------------- OAuth
    def tokens(self, handler) -> None:
        access = self.new("access-")
        self.access = {access}
        self.refresh = self.new("refresh-")
        handler.send(200, {"access_token": access, "refresh_token": self.refresh, "token_type": "Bearer", "expires_in": 3600,
                           "scope": self.scope})

    def oauth(self, handler, what: str, raw: bytes) -> None:
        if what == "register":
            body = json.loads(raw)
            assert body["token_endpoint_auth_method"] == "none"
            client = self.new("client")
            self.clients[client] = body
            return handler.send(201, {"client_id": client, "registration_access_token": "reg"})
        form = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
        if what == "revoke":
            self.refresh = None
            self.access = set()
            return handler.send(200, {})
        if form["grant_type"] == "authorization_code":
            asked = self.codes.pop(form.get("code", ""), None)
            digest = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest()).decode().rstrip("=")
            if asked is None or asked["code_challenge"] != digest or asked["redirect_uri"] != form["redirect_uri"]:
                return handler.send(400, {"error": "invalid_grant", "error_description": "bad code"})
            assert set(asked["scope"].split()) <= set(self.clients[asked["client_id"]]["scope"].split())
            self.scope = asked["scope"]
            return self.tokens(handler)
        self.refresh_calls += 1
        if self.refuse_refresh or form.get("refresh_token") != self.refresh:
            return handler.send(400, {"error": "invalid_grant", "error_description": "The refresh token was used or expired"})
        return self.tokens(handler)

    # ------------------------------------------------------------- API v2
    def api(self, handler, method: str, path: list[str], query: dict, body: dict) -> None:
        def listed(rows):
            handler.send(200, {"data": rows, "pagination": {"nextCursor": None, "hasMore": False}})

        if path == ["profiles"]:
            if method == "GET":
                return listed(self.profiles)
            if self.profile_limit:
                return handler.fail(403, "usage_limit_reached", "No more profiles")
            self.profiles.append({"id": self.new("prof"), "name": body["name"]})
            return handler.send(201, self.profiles[-1])
        if path == ["accounts"]:
            return listed([a for a in self.accounts.values() if a["profileId"] == query.get("profileId", a["profileId"])])
        if path[0] == "accounts" and method == "DELETE":
            if self.accounts.pop(path[1], None) is None:
                return handler.fail(404, "account_not_found")
            return handler.send(202, {"id": "job1", "status": "queued"})
        if path == ["connections"]:
            if unknown := set(body) - CONNECTION_FIELDS:
                return handler.fail(400, "invalid_request", f"unknown field {unknown}")
            if body["profileId"] not in [p["id"] for p in self.profiles]:
                return handler.fail(404, "profile_not_found")
            if not self.card and len(self.accounts) >= 2 and not body.get("reconnectAccountId"):
                return handler.fail(402, "payment_method_required", "Add a card to connect more than 2 accounts")
            key = self.new("conn")
            self.connections[key] = {**body, "id": key, "status": "awaiting_authorization", "accountIds": []}
            phone = {"url": f"{self.base}/c/{key}", "openedAt": None} if body.get("phoneHandoff") else None
            self.connections[key]["phone"] = phone
            return handler.send(201, self.view(key))
        if path[0] == "connections":
            if path[1] not in self.connections:
                return handler.fail(404, "connection_not_found")
            if method == "POST":
                found = self.connections[path[1]]
                found["accountIds"] = [self.connect(found["platform"], o)["id"] for o in body["optionIds"]]
                found["status"] = "connected"
            return handler.send(200, self.view(path[1]))
        if path == ["media", "uploads"]:
            key = self.new("media")
            self.media[key] = {**body, "bytes": 0, "done": False}
            return handler.send(201, {"id": key, "uploadUrl": f"{self.base}/storage/{key}", "url": f"https://media.test/{key}",
                                      "expiresIn": 3600})
        if path[:2] == ["media", "uploads"]:
            item = self.media[path[2]]
            if item["bytes"] != item["size"]:
                return handler.fail(400, "upload_incomplete")
            item["done"] = True
            return handler.send(200, {"url": f"https://media.test/{path[2]}", "status": "ready"})
        if path[:1] in (["channels"], ["conversations"], ["messages"]):
            return self.whatsapp_api(handler, method, path, query, body)
        if path == ["posts", "validations"]:
            return handler.send(200, {"valid": True, "issues": [], "destinations": []})
        if path[0] == "posts":
            return self.post_api(handler, method, path, query, body)
        return handler.fail(404, "not_found")

    # ------------------------------------------------------------- WhatsApp's test number
    def answer_on_phone(self, text: str, at: str) -> None:
        """The owner writes on the phone."""
        self.session.update(status="active", activatedAt=self.session["activatedAt"] or at)
        self.chat.append({"id": self.new("wamid"), "conversationId": "conv1", "direction": "incoming", "message": text, "createdAt": at, "sentVia": None})

    def whatsapp_api(self, handler, method: str, path: list[str], query: dict, body: dict) -> None:
        if "messaging:write" not in self.scope.split():
            return handler.fail(403, "insufficient_scope", "This token may not send messages")
        if path[0] == "channels":
            if method == "POST":
                assert set(body) == {"phone"}
                if self.session and self.session["phoneE164"] != body["phone"]:
                    return handler.fail(400, "session_exists", "Another phone is connected")
                self.session = self.session or {"id": "s1", "phoneE164": body["phone"], "status": "pending", "expiresAt": "2030-01-01T00:00:00Z", "activatedAt": None, "createdAt": "2026-01-01T00:00:00Z"}
                self.invitations += 1
                return handler.send(201, {"session": self.session, "sandboxNumber": "+15550001111"})
            if method == "DELETE":
                self.session = None
                return handler.send(200, {"id": path[-1], "deleted": True})
            return handler.send(200, {"data": [self.session] if self.session else [], "sandboxNumber": "+15550001111"})
        if path == ["conversations"]:
            rows = [{"id": "other", "participantId": "447700900000", "platform": "whatsapp"}]
            if self.chat:
                rows.append({"id": "conv1", "participantId": self.session["phoneE164"].lstrip("+"), "platform": "whatsapp"})
            return handler.send(200, {"data": rows, "pagination": {"nextCursor": None, "hasMore": False}})
        if path[0] == "conversations":
            assert path[1] == "conv1", "somebody else's conversation was read"
            return handler.send(200, {"data": self.chat[::-1][: int(query["limit"])], "pagination": {}})
        key = handler.headers.get("Idempotency-Key")
        if not key:
            return handler.fail(400, "idempotency_key_required")
        if self.window_closed:
            return handler.fail(400, "platform_api_error", "(#131047) Re-engagement message: more than 24 hours have passed")
        if key not in self.sent:
            self.sent[key] = body
            self.chat.append({"id": self.new("wamid"), "conversationId": "conv1", "direction": "outgoing", "message": body.get("message"), "createdAt": "2030-01-01T00:00:00Z", "sentVia": "api"})
        return handler.send(200, {"conversationId": "conv1", "messageId": "m1"})

    def view(self, key: str) -> dict:
        c = self.connections[key]
        return {"id": key, "status": c["status"], "accountIds": c["accountIds"], "options": c.get("options", []),
                "error": c.get("error"), "authUrl": f"{self.base}/auth/{key}", "phoneHandoff": c["phone"],
                "expiresAt": "2030-01-01T00:00:00Z"}

    def post_api(self, handler, method: str, path: list[str], query: dict, body: dict) -> None:
        if method == "GET" and len(path) == 1:
            return handler.send(200, {"data": [p for p in self.posts.values() if p["externalId"] == query.get("externalId")],
                                      "pagination": {"nextCursor": None, "hasMore": False}})
        if method == "GET":
            post = self.posts[path[1]]
            step = post["steps"].pop(0) if len(post["steps"]) > 1 else post["steps"][0]
            leg = post["platforms"][0]
            leg.update(status=step, **self.leg)
            if step == "published":
                leg.update(platformPostId=f"P-{path[1]}", platformPostUrl=f"https://example.test/{path[1]}")
            return handler.send(200, {k: v for k, v in post.items() if k != "steps"})
        if self.post_error:
            return handler.fail(*self.post_error)
        if unknown := set(body) - POST_FIELDS:
            return handler.fail(400, "invalid_request", f"unknown field {unknown}")
        for leg in body["platforms"]:
            if unknown := set(leg["platformOptions"]) - OPTIONS[leg["platform"]]:
                return handler.fail(400, "invalid_request", f"unknown option {unknown}")
            if leg["accountId"] not in self.accounts:
                return handler.fail(404, "account_not_found")
        key, wanted = self.headers_key(handler), json.dumps(body, sort_keys=True)
        if key in self.keys:
            if self.keys[key][0] != wanted:
                return handler.fail(422, "idempotency_key_reused")
            return handler.send(202, self.keys[key][1])
        post = {"id": self.new("post"), "externalId": body["externalId"], "steps": list(self.post_steps), "request": body,
                "platforms": [{"platform": leg["platform"], "accountId": leg["accountId"], "status": "pending", "hold": None,
                               "deferral": None, "error": None} for leg in body["platforms"]]}
        self.posts[post["id"]] = post
        answer = {k: v for k, v in post.items() if k != "steps"}
        self.keys[key] = (wanted, answer)
        if self.lose_post_answer:
            self.lose_post_answer = False
            handler.close_connection = True
            handler.connection.close()
            return None
        return handler.send(202, answer)

    @staticmethod
    def headers_key(handler) -> str:
        key = handler.headers.get("Idempotency-Key")
        assert key, "posts are always sent with an idempotency key"
        return key
