"""Local fake of the documented Google (YouTube Data/Analytics, Drive, OAuth) and
Instagram Graph API behaviour, for CONTRACT tests only.

It checks request shapes CLIPFORGE sends (auth headers, resumable-upload
Content-Range semantics, container lifecycle) and returns documented response
shapes. It is never reported as real platform integration.
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Self
from urllib.parse import parse_qs, urlsplit


def _iso_seconds(value: str) -> float:
    """ISO 8601 duration (PT1H2M3S) in seconds, as YouTube's videoDuration filter reads it."""
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", value or "")
    return float(int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)) if m else 0.0

class FakePlatforms:
    def __init__(self) -> None:
        self.videos: dict[str, dict] = {}
        self.channel_id = "UC_OWNER"
        self.captions: dict[str, list[dict]] = {}
        self.caption_text: dict[str, str] = {}
        self.ig_media: list[dict] = []
        self.fresh_media_url: str | None = None
        self.ig_user_id = "17841400000000001"
        self.uploads: dict[str, dict] = {}
        self.uploaded_videos: dict[str, dict] = {}
        self.inserted_captions: list[dict] = []
        self.containers: dict[str, dict] = {}
        self.published: dict[str, dict] = {}
        self.fail_next_chunk = False
        self.quota_exceeded = False
        #: Another reason YouTube refuses an upload with 403 (e.g. "uploadLimitExceeded" for the channel's limit).
        self.insert_error: str | None = None
        #: Answer uploads like YouTube answers a revoked or invalid sign-in (401 authError, the real body).
        self.auth_error = False
        #: Why YouTube refuses videos.delete (e.g. "insufficientPermissions"), if it should.
        self.delete_error: str | None = None
        self.deleted_videos: list[str] = []
        self.requests: list[dict] = []
        self.analytics_rows: dict[str, list] = {}
        #: video id -> [[elapsedVideoTimeRatio, audienceWatchRatio, relativeRetentionPerformance], ...]
        self.retention_curves: dict[str, list] = {}
        self.engaged_views: dict[str, float] = {}
        #: views per day of one video: {video id: {"2026-11-20": 12}} (dimensions=day)
        self.views_by_day: dict[str, dict[str, float]] = {}
        self.ig_insights: dict[str, dict] = {}
        self.video_updates: list[dict] = []
        self.google_clients = {("cid", "csecret")}
        self.google_code = "4/good-code"
        self.instagram_code = "AQ-good-code"
        #: Answer Instagram Login like Meta's documentation shows it: the token and the profile wrapped in
        #: {"data": [...]}, permissions as one comma-separated string, the account type as "Business".
        self.ig_too_young = self.ig_personal = self.ig_may_not_post = False
        self.ig_dead_keys: set[str] = set()
        self.ig_wrapped = False
        self.token_requests: list[dict] = []
        self.thumbnails: dict[str, bytes] = {}
        self.publish_calls: list[float] = []  # time.time() of each Instagram media_publish
        self.lose_publish_answer = False  # the next media_publish works, but its answer is a 502
        #: Full automation: trending chart per region, videos search can find, the owner's channel uploads.
        self.trending: dict[str, list[dict]] = {}
        self.searchable: list[dict] = []
        self.searches: list[dict] = []
        self.channel_uploads: list[dict] = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, status, payload=None, headers=None, raw: bytes | None = None, ctype="application/json"):
                body = raw if raw is not None else (json.dumps(payload).encode() if payload is not None else b"")
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _body(self) -> bytes:
                return self.rfile.read(int(self.headers.get("Content-Length", "0") or 0))

            def _route(self, method: str):
                parts = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(parts.query).items()}
                body = self._body() if method in ("POST", "PUT") else b""
                server.requests.append({"method": method, "path": parts.path, "query": query, "headers": dict(self.headers),
                                        "size": len(body)})
                return parts.path, query, body

            # ---------------------------------------------------------------- GET
            def do_GET(self):
                path, q, _ = self._route("GET")
                if path == "/oembed":
                    vid = re.search(r"v=([\w-]{11})", q.get("url", ""))
                    item = server.videos.get(vid.group(1)) if vid else None
                    if item and item["status"]["privacyStatus"] == "public":
                        return self._send(200, {"title": item["snippet"]["title"], "author_name": item["snippet"]["channelTitle"],
                                                "thumbnail_url": "https://i.ytimg.com/vi/x/hq.jpg"})
                    return self._send(401 if item else 404, {})
                if path == "/youtube/v3/videos" and q.get("chart") == "mostPopular":
                    return self._send(200, {"items": server.trending.get(q.get("regionCode", "US"), [])})
                if path == "/youtube/v3/search":
                    server.searches.append(q)
                    items = [v for v in server.searchable
                             if all(w in (v["snippet"]["title"] + " " + v["snippet"].get("description", "")).lower()
                                    for w in q.get("q", "").lower().split())
                             and (q.get("videoLicense") != "creativeCommon" or v["status"]["license"] == "creativeCommon")
                             and (not q.get("channelId") or v["snippet"]["channelId"] == q["channelId"])
                             and (q.get("videoDuration") != "short" or _iso_seconds(v["contentDetails"]["duration"]) < 240)]
                    return self._send(200, {"items": [{"id": {"kind": "youtube#video", "videoId": v["id"]},
                                                       "snippet": v["snippet"]} for v in items]})
                if path == "/youtube/v3/playlistItems":
                    return self._send(200, {"items": [{"snippet": {**v["snippet"], "resourceId": {"videoId": v["id"]}}}
                                                      for v in server.channel_uploads]})
                if path == "/youtube/v3/videos":
                    if server.quota_exceeded:
                        return self._send(403, {"error": {"code": 403, "message": "quota", "errors": [{"reason": "quotaExceeded"}]}})
                    ids = q.get("id", "").split(",")
                    items = [server.videos[i] for i in ids if i in server.videos]
                    items += [server.uploaded_videos[i] for i in ids if i in server.uploaded_videos]
                    items += [v for v in server.searchable if v["id"] in ids and v["id"] not in server.videos]
                    return self._send(200, {"items": items})
                if path == "/youtube/v3/channels":
                    return self._send(200, {"items": [{"id": server.channel_id, "snippet": {"title": "Owner Channel"},
                                                       "contentDetails": {"relatedPlaylists": {"uploads": "UU_OWNER"}}}]})
                if path == "/youtube/v3/captions":
                    return self._send(200, {"items": server.captions.get(q.get("videoId"), [])})
                if m := re.fullmatch(r"/youtube/v3/captions/([\w-]+)", path):
                    return self._send(200, raw=server.caption_text.get(m.group(1), "").encode(), ctype="text/plain")
                if path == "/v2/reports":
                    vid = q.get("filters", "").split("==")[-1]
                    if q.get("dimensions") == "elapsedVideoTimeRatio":
                        # Documented shape: one video filter is required for the retention report.
                        if not q.get("filters", "").startswith("video=="):
                            return self._send(400, {"error": {"message": "filters must name one video"}})
                        names = ["elapsedVideoTimeRatio", *q.get("metrics", "").split(",")]
                        return self._send(200, {"columnHeaders": [{"name": n} for n in names],
                                                "rows": server.retention_curves.get(vid, [])})
                    if q.get("dimensions") == "day":
                        days = sorted(d for d in server.views_by_day.get(vid, {}) if q["startDate"] <= d <= q["endDate"])
                        return self._send(200, {"columnHeaders": [{"name": "day"}, {"name": "views"}],
                                                "rows": [[d, server.views_by_day[vid][d]] for d in days]})
                    if q.get("metrics") == "engagedViews":
                        value = server.engaged_views.get(vid)
                        return self._send(200, {"columnHeaders": [{"name": "video"}, {"name": "engagedViews"}],
                                                "rows": [[vid, value]] if value is not None else []})
                    rows = server.analytics_rows.get(vid)
                    headers = [{"name": "video"}] + [{"name": n} for n in q.get("metrics", "").split(",")]
                    return self._send(200, {"columnHeaders": headers, "rows": [[vid, *rows]] if rows else []})
                if path == "/drive/v3/files":
                    return self._send(200, {"files": []})
                # ------------------------------------------------- Instagram
                if m := re.fullmatch(r"/v[\d.]+/(\d+)/media", path):
                    posted = list(reversed(server.published.values()))  # newest first, like the real edge
                    return self._send(200, {"data": [*posted, *server.ig_media], "paging": {"cursors": {"after": None}}})
                if path == "/access_token" and q.get("grant_type") == "ig_exchange_token":
                    return self._send(200, {"access_token": "IGQlong", "token_type": "bearer", "expires_in": 5183944})
                if path == "/refresh_access_token" and q.get("grant_type") == "ig_refresh_token":
                    if server.ig_too_young:
                        return self._send(400, {"error": {"code": 100, "message": "Access token must be at least 24 hours old"}})
                    return self._send(200, {"access_token": "IGQrenewed", "token_type": "bearer", "expires_in": 5184000})
                if path.endswith("/me") and q.get("access_token") in server.ig_dead_keys:
                    return self._send(400, {"error": {"code": 190, "message": "Invalid OAuth access token - Cannot parse access token"}})
                if path.endswith("/me") and server.ig_personal:
                    return self._send(200, {"user_id": server.ig_user_id, "username": "owner_reels", "account_type": "PERSONAL"})
                if path.endswith("/me"):
                    if server.ig_wrapped:
                        return self._send(200, {"data": [{"user_id": server.ig_user_id, "id": server.ig_user_id,
                                                          "username": "owner_reels", "account_type": "Business"}]})
                    return self._send(200, {"user_id": server.ig_user_id, "username": "owner_reels", "account_type": "BUSINESS"})
                if m := re.fullmatch(r"/v[\d.]+/(\d+)/content_publishing_limit", path):
                    if server.ig_may_not_post:
                        return self._send(400, {"error": {"code": 10, "message": "Application does not have permission for this action"}})
                    return self._send(200, {"data": [{"quota_usage": 1, "config": {"quota_total": 50}}]})
                if m := re.fullmatch(r"/v[\d.]+/(\d+)/insights", path):
                    metrics = q.get("metric", "").split(",")
                    data = server.ig_insights.get(m.group(1), {})
                    unsupported = [x for x in metrics if x not in data]
                    if unsupported and len(metrics) > 1:
                        return self._send(400, {"error": {"code": 100, "message": f"metric {unsupported[0]} not supported"}})
                    if unsupported:
                        return self._send(400, {"error": {"code": 100, "message": f"metric {unsupported[0]} not supported"}})
                    return self._send(200, {"data": [{"name": x, "values": [{"value": data[x]}]} for x in metrics]})
                if m := re.fullmatch(r"/v[\d.]+/(\d+)", path):
                    obj_id = m.group(1)
                    if obj_id in server.containers:
                        c = server.containers[obj_id]
                        c["polls"] = c.get("polls", 0) + 1
                        status = "FINISHED" if c["polls"] >= 2 and c.get("uploaded") else "IN_PROGRESS"
                        status = "PUBLISHED" if c.get("published") else status
                        return self._send(200, {"id": obj_id, "status_code": status, "status": status})
                    if obj_id in server.published:
                        return self._send(200, server.published[obj_id])
                    media = next((m for m in server.ig_media if m["id"] == obj_id), None)
                    if media is not None:  # the owner's media: a freshly signed URL each time
                        return self._send(200, {"id": obj_id, "media_url": server.fresh_media_url or media.get("media_url")})
                if path == "/cdn/expired.mp4":
                    return self._send(403, {"error": "URL signature expired"})
                if path == "/cdn/fresh.mp4":
                    return self._send(200, raw=b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 200, ctype="video/mp4")
                return self._send(404, {"error": {"message": f"no route {path}"}})

            # --------------------------------------------------------------- POST
            def do_POST(self):
                path, q, body = self._route("POST")
                form = {k: v[0] for k, v in parse_qs(body.decode(errors="ignore")).items()} if body and b"=" in body[:200] else {}
                if path == "/token":
                    if form.get("client_id") and (form.get("client_id"), form.get("client_secret")) not in server.google_clients:
                        return self._send(401, {"error": "invalid_client", "error_description": "Unauthorized"})
                    if form.get("grant_type") == "authorization_code":
                        if form.get("code") != server.google_code:
                            return self._send(400, {"error": "invalid_grant", "error_description": "Malformed auth code."})
                        server.token_requests.append(form)
                        return self._send(200, {"access_token": "ya29.new", "refresh_token": "1//refresh", "expires_in": 3599,
                                                "scope": "https://www.googleapis.com/auth/youtube.upload", "token_type": "Bearer"})
                    return self._send(200, {"access_token": "ya29.refreshed", "expires_in": 3600, "token_type": "Bearer"})
                if path == "/oauth/access_token":  # Instagram Login: code -> short-lived token
                    server.token_requests.append(form)
                    if form.get("code") != server.instagram_code:
                        return self._send(400, {"error_type": "OAuthException", "code": 400, "error_message": "Invalid code"})
                    if server.ig_wrapped:
                        return self._send(200, {"data": [{"access_token": "IGQshort", "user_id": server.ig_user_id,
                                                          "permissions": "instagram_business_basic,"
                                                                         "instagram_business_content_publish"}]})
                    return self._send(200, {"access_token": "IGQshort", "user_id": int(server.ig_user_id),
                                            "permissions": ["instagram_business_basic", "instagram_business_content_publish"]})
                if path == "/upload/youtube/v3/videos" and q.get("uploadType") == "resumable":
                    if server.auth_error:
                        return self._send(401, {"error": {
                            "code": 401, "status": "UNAUTHENTICATED",
                            "message": "Request had invalid authentication credentials. Expected OAuth 2 access token, "
                                       "login cookie or other valid authentication credential.",
                            "errors": [{"message": "Invalid Credentials", "domain": "global", "reason": "authError",
                                        "location": "Authorization", "locationType": "header"}]}})
                    if server.quota_exceeded:
                        return self._send(403, {"error": {"code": 403, "message": "quota", "errors": [{"reason": "quotaExceeded"}]}})
                    if server.insert_error:
                        return self._send(403, {"error": {"code": 403, "message": server.insert_error,
                                                          "errors": [{"reason": server.insert_error}]}})
                    sid = uuid.uuid4().hex
                    meta = json.loads(body or b"{}")
                    server.uploads[sid] = {"received": 0, "total": int(self.headers["X-Upload-Content-Length"]), "meta": meta}
                    host = self.headers.get("Host")
                    return self._send(200, {}, headers={"Location": f"http://{host}/upload-session/{sid}"})
                if path == "/upload/youtube/v3/captions":
                    match = re.search(rb'\{"snippet".*?\}\}', body)
                    snippet = json.loads(match.group(0))["snippet"] if match else {}
                    cid = "cap_" + uuid.uuid4().hex[:8]
                    server.inserted_captions.append({"id": cid, **snippet, "bytes": len(body)})
                    server.captions.setdefault(snippet.get("videoId"), []).append(
                        {"id": cid, "snippet": {**snippet, "status": "serving", "trackKind": "standard"}})
                    return self._send(200, {"id": cid, "snippet": {**snippet, "status": "serving"}})
                if path == "/upload/youtube/v3/thumbnails/set":
                    server.thumbnails[q.get("videoId")] = body
                    return self._send(200, {"items": [{"default": {"url": "https://i.ytimg.com/x.jpg"}}]})
                if path == "/youtube/v3/playlistItems":
                    return self._send(200, {"id": "pli_1"})
                if m := re.fullmatch(r"/v[\d.]+/(\d+)/media", path):
                    cid = str(18000000000000000 + len(server.containers) + 1)
                    params = {**q, **form}
                    server.containers[cid] = {"params": params, "uploaded": "video_url" in params}
                    host = self.headers.get("Host")
                    resp = {"id": cid}
                    if params.get("upload_type") == "resumable":
                        resp["uri"] = f"http://{host}/rupload/{cid}"
                    return self._send(200, resp)
                if m := re.fullmatch(r"/rupload/(\d+)", path):
                    if not self.headers.get("Authorization", "").startswith("OAuth "):
                        return self._send(401, {"error": {"code": 190, "message": "bad auth"}})
                    server.containers[m.group(1)]["uploaded"] = len(body) == int(self.headers.get("file_size", -1))
                    return self._send(200, {"success": True})
                if m := re.fullmatch(r"/v[\d.]+/(\d+)/media_publish", path):
                    import time as _time

                    server.publish_calls.append(_time.time())
                    cid = {**q, **form}["creation_id"]
                    mid = str(17900000000000000 + len(server.published) + 1)
                    now = _time.strftime("%Y-%m-%dT%H:%M:%S+0000", _time.gmtime())
                    server.published[mid] = {"id": mid, "permalink": f"https://www.instagram.com/reel/FAKE{mid[-4:]}/",
                                             "media_type": "VIDEO", "media_product_type": "REELS", "timestamp": now,
                                             "caption": server.containers[cid]["params"].get("caption")}
                    server.containers[cid]["published"] = mid
                    if server.lose_publish_answer:  # live on Instagram, but the answer never arrives
                        server.lose_publish_answer = False
                        return self._send(502, raw=b"<html>502 Bad Gateway</html>", ctype="text/html")
                    return self._send(200, {"id": mid})
                return self._send(404, {"error": {"message": f"no route {path}"}})

            # ---------------------------------------------------------------- DELETE
            def do_DELETE(self):
                path, q, _body = self._route("DELETE")
                if path == "/youtube/v3/videos":  # videos.delete
                    vid = q.get("id")
                    if server.delete_error:
                        return self._send(403, {"error": {"code": 403, "message": server.delete_error,
                                                          "errors": [{"reason": server.delete_error}]}})
                    if vid not in server.uploaded_videos and vid not in server.videos:
                        return self._send(404, {"error": {"code": 404, "message": "videoNotFound",
                                                          "errors": [{"reason": "videoNotFound"}]}})
                    server.uploaded_videos.pop(vid, None)
                    server.videos.pop(vid, None)
                    server.deleted_videos.append(vid)
                    return self._send(204)
                return self._send(404, {"error": {"message": f"no route {path}"}})

            # ---------------------------------------------------------------- PUT
            def do_PUT(self):
                path, q, body = self._route("PUT")
                if path == "/youtube/v3/videos":  # videos.update (part=status or part=snippet)
                    data = json.loads(body or b"{}")
                    video = server.uploaded_videos.get(data.get("id")) or server.videos.get(data.get("id"))
                    if video is None:
                        return self._send(404, {"error": {"code": 404, "message": "videoNotFound",
                                                          "errors": [{"reason": "videoNotFound"}]}})
                    part = q.get("part")
                    server.video_updates.append({"id": data["id"], "part": part, "body": data.get(part)})
                    if part == "status":
                        keep = {k: v for k, v in video["status"].items() if k in ("uploadStatus",)}
                        video["status"] = {**keep, **data["status"]}
                    elif part == "snippet":
                        if not data["snippet"].get("title") or not data["snippet"].get("categoryId"):
                            return self._send(400, {"error": {"code": 400, "message": "title and categoryId are required"}})
                        video["snippet"] = data["snippet"]
                    return self._send(200, {"id": data["id"], part: video.get(part)})
                m = re.fullmatch(r"/upload-session/(\w+)", path)
                if not m or m.group(1) not in server.uploads:
                    return self._send(404, {})
                up = server.uploads[m.group(1)]
                rng = self.headers.get("Content-Range", "")
                if rng.startswith("bytes */"):
                    if up["received"] >= up["total"]:
                        return self._send(200, up["resource"])
                    return self._send(308, {}, headers={"Range": f"bytes=0-{up['received'] - 1}"} if up["received"] else {})
                start, end = (int(x) for x in rng.split(" ")[1].split("/")[0].split("-"))
                if start != up["received"]:
                    return self._send(308, {}, headers={"Range": f"bytes=0-{up['received'] - 1}"})
                if server.fail_next_chunk:
                    server.fail_next_chunk = False
                    up["received"] += len(body) // 2  # server stored only part of the chunk
                    return self._send(503, {"error": {"message": "backend error"}})
                up["received"] = end + 1
                if up["received"] >= up["total"]:
                    vid = "VID" + uuid.uuid4().hex[:8]
                    up["resource"] = {"id": vid, "snippet": up["meta"].get("snippet"), "status": up["meta"].get("status")}
                    server.uploaded_videos[vid] = {"id": vid, "snippet": up["meta"].get("snippet", {}),
                                                   "status": {**up["meta"].get("status", {}), "uploadStatus": "processed"},
                                                   "processingDetails": {"processingStatus": "succeeded"},
                                                   "statistics": {"viewCount": "120", "likeCount": "9", "commentCount": "2"}}
                    return self._send(200, up["resource"])
                return self._send(308, {}, headers={"Range": f"bytes=0-{up['received'] - 1}"})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def add_video(self, video_id: str, *, title: str, channel_id: str | None = None, privacy: str = "public",
                  live: str = "none", ended: bool = False, duration: str = "PT1M16S", captions: bool = False):
        details = {}
        if live == "live":
            details = {"actualStartTime": "2026-11-18T10:00:00Z"}
        if live == "upcoming":
            details = {"scheduledStartTime": "2026-11-19T10:00:00Z"}
        if ended:
            details = {"actualStartTime": "2026-11-18T08:00:00Z", "actualEndTime": "2026-11-18T09:00:00Z"}
        self.videos[video_id] = {
            "id": video_id,
            "snippet": {"title": title, "channelId": channel_id or self.channel_id, "channelTitle": "Some Channel",
                        "liveBroadcastContent": live, "publishedAt": "2026-11-01T00:00:00Z", "description": "desc"},
            "contentDetails": {"duration": duration, "caption": "true" if captions else "false"},
            "status": {"privacyStatus": privacy},
            "liveStreamingDetails": details or None,
        }
        if not details:
            del self.videos[video_id]["liveStreamingDetails"]

    def go_live(self, video_id: str) -> None:
        """What YouTube's scheduler does at publishAt: the private video becomes public."""
        status = self.uploaded_videos[video_id]["status"]
        status.pop("publishAt", None)
        status["privacyStatus"] = "public"

    def __enter__(self) -> Self:
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
