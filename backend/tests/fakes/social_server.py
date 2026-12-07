"""Local fake of the documented TikTok (Content Posting API v2), Facebook Graph (Pages, Reels) and
Pinterest (API v5) behaviour, for CONTRACT tests only.

It checks the request shapes CLIPFORGE sends — tokens, chunked uploads with Content-Range, the Reels
start/upload/finish phases, Pinterest's media registration and form upload — and answers with the
documented response shapes. It is never reported as real platform integration.
"""

from __future__ import annotations

import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Self
from urllib.parse import parse_qs, urlsplit


class FakeSocial:
    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.tiktok_code = "tt-good-code"
        self.tiktok_privacy_options = ["SELF_ONLY", "FOLLOWER_OF_CREATOR", "PUBLIC_TO_EVERYONE"]
        self.tiktok_max_duration = 180
        self.tiktok_uploads: dict[str, dict] = {}
        self.tiktok_status_sequence = ["PROCESSING_UPLOAD", "PUBLISH_COMPLETE"]
        self.tiktok_spam_limit = False
        self.facebook_code = "fb-good-code"
        self.facebook_reels: dict[str, dict] = {}
        self.facebook_pages = {"111": "Moey Clips", "222": "Moey Gaming"}
        self.facebook_deleted: list[str] = []
        self.pinterest_code = "pin-good-code"
        self.pinterest_media: dict[str, dict] = {}
        self.pins: list[dict] = []
        self.pinterest_lose_pin_answer = False  # the next Pin is made, but its answer is a 504
        self.pinterest_hide_pins = 0  # this many reads of a Pin answer 404, as if Pinterest were slow to show it
        self.counter = 0
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status: int, payload=None):
                body = json.dumps(payload).encode() if payload is not None else b""
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _read(self) -> tuple[str, dict, bytes]:
                parts = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(parts.query).items()}
                body = self.rfile.read(int(self.headers.get("Content-Length", "0") or 0))
                server.requests.append({"method": self.command, "path": parts.path, "query": query,
                                        "headers": dict(self.headers), "size": len(body)})
                return parts.path, query, body

            def _form(self, body: bytes) -> dict:
                return {k: v[0] for k, v in parse_qs(body.decode()).items()}

            def _next(self) -> str:
                server.counter += 1
                return str(1000 + server.counter)

            # ------------------------------------------------------------ TikTok
            def _tiktok(self, path: str, query: dict, body: bytes) -> bool:
                bearer = self.headers.get("Authorization", "")
                if path == "/v2/oauth/token/":
                    form = self._form(body)
                    good = form.get("client_key") == "ttkey12345" and form.get("client_secret") == "tt-secret-value-1"
                    if form.get("grant_type") == "authorization_code" and good and form.get("code") == server.tiktok_code \
                            and form.get("redirect_uri", "").startswith("https://"):
                        self._send(200, {"access_token": "tt-access", "refresh_token": "tt-refresh", "open_id": "tt-open-1",
                                         "expires_in": 86400, "refresh_expires_in": 31536000,
                                         "scope": "user.info.basic,video.publish,video.upload,video.list"})
                    elif form.get("grant_type") == "refresh_token" and good and form.get("refresh_token") == "tt-refresh":
                        self._send(200, {"access_token": "tt-access-2", "refresh_token": "tt-refresh", "open_id": "tt-open-1",
                                         "expires_in": 86400, "refresh_expires_in": 31536000, "scope": "video.publish"})
                    else:
                        self._send(400, {"error": "invalid_grant", "error_description": "Authorization code is invalid"})
                    return True
                if not path.startswith("/v2/") or path.startswith("/upload/"):
                    return False
                if not bearer.startswith("Bearer tt-access"):
                    self._send(401, {"error": {"code": "access_token_invalid", "message": "The access token is invalid"}})
                    return True
                ok = {"code": "ok", "message": "", "log_id": "x"}
                if path == "/v2/user/info/":
                    self._send(200, {"data": {"user": {"open_id": "tt-open-1", "display_name": "Moey", "username": "moey"}},
                                     "error": ok})
                elif path == "/v2/post/publish/creator_info/query/":
                    self._send(200, {"data": {"creator_username": "moey", "creator_nickname": "Moey",
                                              "privacy_level_options": server.tiktok_privacy_options,
                                              "comment_disabled": False, "duet_disabled": False, "stitch_disabled": True,
                                              "max_video_post_duration_sec": server.tiktok_max_duration}, "error": ok})
                elif path in ("/v2/post/publish/video/init/", "/v2/post/publish/inbox/video/init/"):
                    if server.tiktok_spam_limit:
                        self._send(403, {"error": {"code": "spam_risk_too_many_posts", "message": "Too many posts"}})
                        return True
                    data = json.loads(body or b"{}")
                    source = data.get("source_info") or {}
                    if source.get("source") != "FILE_UPLOAD" or not source.get("video_size"):
                        self._send(400, {"error": {"code": "invalid_params", "message": "bad source_info"}})
                        return True
                    publish_id = f"v_pub_file~{self._next()}"
                    server.tiktok_uploads[publish_id] = {"direct": path.endswith("/video/init/") and "/inbox/" not in path,
                                                         "post_info": data.get("post_info"), "source": source,
                                                         "received": 0, "ranges": [], "polls": 0}
                    self._send(200, {"data": {"publish_id": publish_id,
                                              "upload_url": f"http://127.0.0.1:{server.port}/upload/tiktok/{publish_id}"},
                                     "error": ok})
                elif path == "/v2/post/publish/status/fetch/":
                    publish_id = json.loads(body or b"{}").get("publish_id")
                    item = server.tiktok_uploads.get(publish_id)
                    if item is None:
                        self._send(400, {"error": {"code": "invalid_publish_id", "message": "unknown"}})
                        return True
                    complete = item["received"] == item["source"]["video_size"]
                    sequence = server.tiktok_status_sequence if item["direct"] else ["PROCESSING_UPLOAD", "SEND_TO_USER_INBOX"]
                    status = sequence[min(item["polls"], len(sequence) - 1)] if complete else "PROCESSING_UPLOAD"
                    if item.get("posted_from_inbox"):  # the creator finished the draft in the TikTok app
                        status = "PUBLISH_COMPLETE"
                    item["polls"] += 1
                    data = {"status": status, "uploaded_bytes": item["received"]}
                    if status == "PUBLISH_COMPLETE":
                        data["publicaly_available_post_id"] = [7400000000000000001]
                    self._send(200, {"data": data, "error": ok})
                elif path == "/v2/video/query/":
                    self._send(200, {"data": {"videos": [{"id": "7400000000000000001", "view_count": 1200, "like_count": 80,
                                                          "comment_count": 4, "share_count": 9}]}, "error": ok})
                else:
                    self._send(404, {"error": {"code": "not_found", "message": path}})
                return True

            def _tiktok_upload(self, path: str, body: bytes) -> bool:
                match = re.match(r"^/upload/tiktok/(.+)$", path)
                if not match:
                    return False
                item = server.tiktok_uploads.get(match.group(1))
                rng = re.match(r"bytes (\d+)-(\d+)/(\d+)", self.headers.get("Content-Range", ""))
                if item is None or not rng or int(rng.group(2)) - int(rng.group(1)) + 1 != len(body) \
                        or int(rng.group(1)) != item["received"]:
                    self._send(400, {"error": {"code": "invalid_range", "message": "bad Content-Range"}})
                    return True
                item["received"] += len(body)
                item["ranges"].append(rng.group(0))
                self._send(201 if item["received"] == int(rng.group(3)) else 206)
                return True

            # ------------------------------------------------------------ Facebook
            def _facebook(self, path: str, query: dict, body: bytes) -> bool:
                m = re.match(r"^/v[\d.]+(/.*)$", path)
                if not m:
                    return False
                sub = m.group(1)
                token = query.get("access_token", "")
                if sub == "/oauth/access_token":
                    if query.get("code") == server.facebook_code and query.get("client_secret") == "fb-secret-value-1":
                        self._send(200, {"access_token": "fb-user-short", "token_type": "bearer", "expires_in": 3600})
                    elif query.get("grant_type") == "fb_exchange_token" and query.get("fb_exchange_token") == "fb-user-short":
                        self._send(200, {"access_token": "fb-user-long", "token_type": "bearer", "expires_in": 5184000})
                    else:
                        self._send(400, {"error": {"code": 100, "message": "Invalid verification code format."}})
                    return True
                if sub == "/me/accounts":
                    if token != "fb-user-long":
                        self._send(400, {"error": {"code": 190, "message": "Invalid OAuth access token."}})
                    else:
                        self._send(200, {"data": [{"id": "111", "name": "Moey Clips", "access_token": "fb-page-111",
                                                   "tasks": ["CREATE_CONTENT"]},
                                                  {"id": "222", "name": "Moey Gaming", "access_token": "fb-page-222",
                                                   "tasks": ["CREATE_CONTENT"]}]})
                    return True
                reels = re.match(r"^/(\d+)/video_reels$", sub)
                if reels:
                    if not token.startswith("fb-page-"):
                        self._send(400, {"error": {"code": 190, "message": "Invalid OAuth access token."}})
                        return True
                    phase = query.get("upload_phase")
                    if phase == "start":
                        video_id = self._next()
                        server.facebook_reels[video_id] = {"page": reels.group(1), "uploaded": 0, "finished": False,
                                                           "polls": 0}
                        self._send(200, {"video_id": video_id,
                                         "upload_url": f"http://127.0.0.1:{server.port}/video-upload/v24.0/{video_id}"})
                    elif phase == "finish":
                        reel = server.facebook_reels.get(query.get("video_id", ""))
                        if reel is None or not reel["uploaded"] or query.get("video_state") != "PUBLISHED":
                            self._send(400, {"error": {"code": 100, "message": "Upload the video first."}})
                        else:
                            reel.update(finished=True, description=query.get("description"))
                            self._send(200, {"success": True})
                    else:
                        self._send(400, {"error": {"code": 100, "message": "upload_phase missing"}})
                    return True
                video = re.match(r"^/(\d+)$", sub)
                if video and self.command == "DELETE":
                    reel = server.facebook_reels.pop(video.group(1), None)
                    if reel is None or not token.startswith("fb-page-"):
                        self._send(400, {"error": {"code": 100, "message": "Unsupported delete request."}})
                    else:
                        server.facebook_deleted.append(video.group(1))
                        self._send(200, {"success": True})
                    return True
                if video and video.group(1) in server.facebook_pages:
                    if token != f"fb-page-{video.group(1)}":
                        self._send(400, {"error": {"code": 190, "message": "Invalid OAuth access token."}})
                    else:
                        self._send(200, {"id": video.group(1), "name": server.facebook_pages[video.group(1)]})
                    return True
                if video and video.group(1) in server.facebook_reels:
                    reel = server.facebook_reels[video.group(1)]
                    reel["polls"] += 1
                    publishing = "complete" if reel["finished"] and reel["polls"] > 1 else "in_progress"
                    self._send(200, {"id": video.group(1), "permalink_url": f"/reel/{video.group(1)}",
                                     "status": {"video_status": "ready" if publishing == "complete" else "processing",
                                                "publishing_phase": {"status": publishing}}})
                    return True
                return False

            def _facebook_upload(self, path: str, body: bytes) -> bool:
                match = re.match(r"^/video-upload/v[\d.]+/(\d+)$", path)
                if not match:
                    return False
                reel = server.facebook_reels.get(match.group(1))
                auth = self.headers.get("Authorization", "")
                if reel is None or not auth.startswith("OAuth fb-page-") or self.headers.get("offset") != "0" \
                        or int(self.headers.get("file_size", "-1")) != len(body):
                    self._send(400, {"error": {"code": 100, "message": "bad upload headers"}})
                    return True
                reel["uploaded"] = len(body)
                self._send(200, {"success": True})
                return True

            # ------------------------------------------------------------ Pinterest
            def _pinterest(self, path: str, query: dict, body: bytes) -> bool:
                if path == "/v5/oauth/token":
                    import base64

                    auth = self.headers.get("Authorization", "")
                    expected = "Basic " + base64.b64encode(b"1234567:pin-secret-value-1").decode()
                    form = self._form(body)
                    if auth != expected:
                        self._send(401, {"code": 2, "message": "Authentication failed."})
                    elif form.get("grant_type") == "authorization_code" and form.get("code") == server.pinterest_code:
                        self._send(200, {"access_token": "pin-access", "refresh_token": "pin-refresh", "expires_in": 2592000,
                                         "refresh_token_expires_in": 31536000, "scope": "boards:read,pins:read,pins:write",
                                         "token_type": "bearer"})
                    elif form.get("grant_type") == "refresh_token" and form.get("refresh_token") == "pin-refresh":
                        self._send(200, {"access_token": "pin-access-2", "expires_in": 2592000, "scope": "pins:write",
                                         "token_type": "bearer"})
                    else:
                        self._send(400, {"code": 1, "message": "Invalid code"})
                    return True
                if not path.startswith("/v5/"):
                    return False
                if not self.headers.get("Authorization", "").startswith("Bearer pin-access"):
                    self._send(401, {"code": 2, "message": "Authentication failed."})
                    return True
                if path == "/v5/user_account":
                    self._send(200, {"username": "moeyclips", "account_type": "BUSINESS"})
                elif path == "/v5/boards":
                    self._send(200, {"items": [{"id": "b-1", "name": "Shorts", "privacy": "PUBLIC"},
                                               {"id": "b-2", "name": "Tips", "privacy": "PUBLIC"}], "bookmark": None})
                elif path == "/v5/media" and self.command == "POST":
                    media_id = self._next()
                    server.pinterest_media[media_id] = {"uploaded": False, "polls": 0}
                    self._send(201, {"media_id": media_id, "media_type": "video",
                                     "upload_url": f"http://127.0.0.1:{server.port}/pinterest-upload/{media_id}",
                                     "upload_parameters": {"key": f"uploads/{media_id}", "policy": "abc", "x-amz-signature": "sig"}})
                elif re.match(r"^/v5/media/\d+$", path):
                    media = server.pinterest_media.get(path.rsplit("/", 1)[1])
                    media["polls"] += 1
                    status = "succeeded" if media["uploaded"] and media["polls"] > 1 else "processing"
                    self._send(200, {"media_id": path.rsplit("/", 1)[1], "media_type": "video", "status": status})
                elif path == "/v5/pins" and self.command == "POST":
                    data = json.loads(body or b"{}")
                    source = data.get("media_source") or {}
                    media = server.pinterest_media.get(str(source.get("media_id")))
                    if source.get("source_type") != "video_id" or media is None or not data.get("board_id"):
                        self._send(400, {"code": 1, "message": "Invalid parameters."})
                        return True
                    pin = {"id": f"98{self._next()}", **data,
                           "created_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())}
                    server.pins.append(pin)
                    if server.pinterest_lose_pin_answer:  # pinned, but the answer never arrives
                        server.pinterest_lose_pin_answer = False
                        self._send(504, {"code": 504, "message": "Gateway timeout"})
                        return True
                    self._send(201, {"id": pin["id"], "board_id": data["board_id"], "title": data.get("title")})
                elif (m := re.match(r"^/v5/pins/(\d+)$", path)) and self.command == "GET":
                    pin = next((p for p in server.pins if p["id"] == m.group(1)), None)
                    if pin is None or server.pinterest_hide_pins > 0:
                        server.pinterest_hide_pins = max(0, server.pinterest_hide_pins - 1)
                        self._send(404, {"code": 50, "message": "Pin not found."})
                        return True
                    self._send(200, pin)
                elif m := re.match(r"^/v5/boards/([\w-]+)/pins$", path):
                    items = [p for p in reversed(server.pins) if p["board_id"] == m.group(1)]
                    self._send(200, {"items": items[:int(query.get("page_size", 25))], "bookmark": None})
                else:
                    self._send(404, {"code": 404, "message": path})
                return True

            def _pinterest_upload(self, path: str, body: bytes) -> bool:
                match = re.match(r"^/pinterest-upload/(\d+)$", path)
                if not match:
                    return False
                media = server.pinterest_media.get(match.group(1))
                ctype = self.headers.get("Content-Type", "")
                # A browser-style form upload: the signed fields first, then the file.
                if media is None or "multipart/form-data" not in ctype or b'name="key"' not in body \
                        or b'name="file"' not in body:
                    self._send(400, {"code": 1, "message": "bad form upload"})
                    return True
                media["uploaded"] = True
                self._send(204)
                return True

            def _route(self):
                path, query, body = self._read()
                for handler in (self._tiktok_upload, self._facebook_upload, self._pinterest_upload):
                    if handler(path, body):
                        return
                for handler in (self._tiktok, self._pinterest, self._facebook):
                    if handler(path, query, body):
                        return
                self._send(404, {"error": {"message": f"no route {path}"}})

            def do_GET(self):
                self._route()

            def do_POST(self):
                self._route()

            def do_PUT(self):
                self._route()

            def do_DELETE(self):
                self._route()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> Self:
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
