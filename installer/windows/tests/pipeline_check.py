"""End to end through the running app, the way the owner uses it: a spoken video is uploaded in pieces,
Brain Chat is asked for Shorts, and the app's own workers prepare, transcribe (with the real speech
model, downloaded the first time like on the owner's PC), find the clips and render them.

Only the standard library: it runs with the installed app's Python against http://127.0.0.1:3000.

    python pipeline_check.py VIDEO [--base http://127.0.0.1:3000] [--minutes 45] [--shorts 2]

Prints every step as it happens, and on any failure the failed job's error and its last events, so a
problem *before the render* shows what broke. Exit code 0 only when the clips were rendered.
"""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

TERMINAL = {"completed", "failed", "cancelled"}


class Api:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.csrf = ""

    def call(self, method: str, path: str, body=None, *, raw: bytes | None = None, timeout: float = 120):
        data, headers = None, {"x-csrf-token": self.csrf} if self.csrf else {}
        if raw is not None:
            data, headers["content-type"] = raw, "application/octet-stream"
        elif body is not None:
            data, headers["content-type"] = json.dumps(body).encode(), "application/json"
        request = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                text = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:2000]
            raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {detail}") from exc
        return json.loads(text) if text else None


def upload(api: Api, video: Path) -> str:
    data = video.read_bytes()
    start = api.call("POST", "/api/uploads", {"filename": video.name, "size": len(data), "mime": "video/mp4"})
    offset, size = 0, int(start["chunk_size"])
    while offset < len(data):
        sent = api.call("PUT", f"/api/uploads/{start['upload_id']}?offset={offset}", raw=data[offset:offset + size])
        offset = int(sent["received"])
    done = api.call("POST", "/api/chat/upload/complete", {"upload_id": start["upload_id"]})
    print(f"upload: {len(data):,} bytes -> asset {done['asset_id']}", flush=True)
    return done["asset_id"]


def show_failure(api: Api, job_id: str, depth: int = 0) -> None:
    """The job's error and its last steps, then the same for each child that failed or is retrying."""
    job = api.call("GET", f"/api/jobs/{job_id}")
    pad = "  " * depth
    print(f"{pad}== {job['type']} [{job['status']}] attempts {job['attempts']}/{job['max_attempts']}: {job.get('label')}")
    if job.get("error"):
        print(f"{pad}   error: {json.dumps(job['error'], ensure_ascii=False)[:3000]}")
    for event in job.get("events", [])[-25:]:
        print(f"{pad}   {event['at'][11:19]} {event['level']:<7} {event.get('stage') or '':<10} {event['message'][:400]}")
    for child in job.get("children", []):
        if child["status"] == "failed" or child.get("error"):
            show_failure(api, child["id"], depth + 1)


def show_local_ai(api: Api, when: str) -> None:
    """What CLIPFORGE sees of the AI on this PC (AI Connections → Local AI)."""
    local = api.call("GET", "/api/providers/local")
    servers = [f"{s.get('kind')}: running={s.get('running')} models={s.get('models')} "
               f"connection={(s.get('connection') or {}).get('status')}" for s in local.get("servers", [])]
    print(f"local AI {when}: chat_ready={local.get('chat_ready')} | " + " | ".join(servers), flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("video", type=Path)
    parser.add_argument("--base", default="http://127.0.0.1:3000")
    parser.add_argument("--minutes", type=float, default=45)
    parser.add_argument("--shorts", type=int, default=2)
    parser.add_argument("--expect-ai", action="store_true", help="local AI is connected: it must have been used")
    args = parser.parse_args()

    api = Api(args.base)
    me = api.call("GET", "/api/auth/me")
    api.csrf = me.get("csrf_token", "")
    if args.expect_ai:
        show_local_ai(api, "before")
    asset_id = upload(api, args.video)
    conversation = api.call("POST", "/api/chat/conversations", {"title": "pipeline check"})
    reply = api.call("POST", f"/api/chat/conversations/{conversation['id']}/messages",
                     {"text": f"Make {args.shorts} vertical shorts from this video", "attachments": [asset_id]},
                     timeout=600)
    print(f"brain chat: {json.dumps(reply, ensure_ascii=False, default=str)[:600]}", flush=True)

    started = time.monotonic()
    deadline = started + args.minutes * 60
    workflow, seen, reported = None, "", set()
    while time.monotonic() < deadline:
        jobs = api.call("GET", "/api/jobs?limit=20")
        workflow = next((j for j in jobs if j["type"] == "workflow.video"), None)
        if workflow is None:
            time.sleep(3)
            continue
        detail = api.call("GET", f"/api/jobs/{workflow['id']}")
        step = detail.get("step") or {}
        line = f"{detail['status']}: {step.get('label') or detail.get('label')}"
        if step.get("total"):
            line += f" ({step.get('done')}/{step.get('total')}, {int(100 * (step.get('progress') or 0))}%)"
        if line != seen:
            print(f"[{int(time.monotonic() - started):>5} s] {line}", flush=True)
            seen = line
        for child in detail.get("children", []):  # a step that failed once and is retried: show why at once
            if child.get("error") and (child["id"], child["attempts"]) not in reported:
                reported.add((child["id"], child["attempts"]))
                print(f"        ! {child['type']} attempt {child['attempts']}: "
                      f"{(child['error'] or {}).get('message', child['error'])}", flush=True)
        waiting = detail.get("waiting") or {}
        if detail["status"] in TERMINAL or (detail["status"] == "waiting" and waiting.get("type") == "approval"):
            break
        time.sleep(5)
    else:
        print(f"FAILED: still not done after {args.minutes:.0f} minutes")
        if workflow:
            show_failure(api, workflow["id"])
        return 1

    detail = api.call("GET", f"/api/jobs/{workflow['id']}")
    print("steps:")
    for child in detail.get("children", []):
        took = ""
        if child.get("started_at") and child.get("finished_at"):
            from datetime import datetime

            took = f"{(datetime.fromisoformat(child['finished_at']) - datetime.fromisoformat(child['started_at'])).total_seconds():.0f} s"
        print(f"  {child['type']:<20} {child['status']:<10} {took}")
    if detail["status"] in ("failed", "cancelled"):
        print("FAILED: the video workflow ended as", detail["status"])
        show_failure(api, workflow["id"])
        return 1

    project = api.call("GET", f"/api/projects/{workflow['project_id']}")
    clips = project.get("clips", [])
    rendered = [c for c in clips if any(r.get("video_url") and r.get("status") not in ("failed", "expired")
                                        for r in c.get("renders", []))]
    print(f"project {project.get('title')!r}: {len(clips)} clips, {len(rendered)} rendered")
    for clip in clips:
        for render in clip.get("renders", []) or [{}]:
            quality = (render.get("quality") or {}).get("passed")
            print(f"  #{clip.get('rank')} {clip.get('start_s'):.1f}-{clip.get('end_s'):.1f} s  {clip.get('title')!r}  "
                  f"render={render.get('status')} aspect={render.get('aspect')} quality_passed={quality}")
    if project.get("errors"):
        print(f"project errors: {json.dumps(project['errors'], ensure_ascii=False)[:2000]}")
    if not rendered:
        print("FAILED: no clip was rendered")
        print(json.dumps(clips[:2], indent=1, default=str)[:4000])
        return 1
    usage = api.call("GET", "/api/usage/summary")
    calls = [m for m in usage.get("by_model", []) if m.get("calls")]
    print("AI used: " + (", ".join(f"{m['provider_type']}/{m['model']} x{m['calls']}" for m in calls) or "none"))
    for task in usage.get("by_task", []):
        print(f"  task {task['task']}: {task['calls']} calls")
    if usage.get("failed_calls_month"):
        print(f"  failed AI calls: {usage['failed_calls_month']}")
    if args.expect_ai:
        show_local_ai(api, "after")
        activity = api.call("GET", "/api/providers/local/activity?limit=50")
        for call in reversed(activity.get("calls", [])):
            print(f"  local AI: {call.get('task')} {call.get('model')} ok={call.get('ok')} "
                  f"{call.get('seconds')} s {call.get('error') or ''}")
        print(f"  local AI summary: {activity.get('summary')}")
        if not calls:
            print("FAILED: Ollama is running with a model but CLIPFORGE did not use it")
            return 1
    print(f"OK: uploaded, transcribed, found and rendered {len(rendered)} clips in {int(time.monotonic() - started)} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
