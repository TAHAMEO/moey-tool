"""The real platforms, without a real account: CLIPFORGE's own requests go to the real YouTube, Instagram,
Facebook, TikTok and Pinterest APIs with a sign-in the platform must refuse.

What it proves, for every address CLIPFORGE calls (reading an account, starting an upload, posting,
statistics, deleting):

- the address exists on the real platform (it answers "sign-in refused", not "not found"), and
- CLIPFORGE understands the real answer: Settings -> Accounts -> Test says "Reconnect the account" and
  marks the account "reconnect needed", for a refused sign-in and for an expired one the platform won't renew.

Nothing can be posted: the sign-in is fake. Run with the installed app's Python while the app runs (it
uses the app's own database), or from backend/ with the development settings (--here):

    <install dir>\\runtime\\venv\\Scripts\\python.exe platform_check.py [--keep-tiktok]
    python platform_check.py --here [--only youtube]

Only rows this check creates are touched (and deleted again). A sign-in app is saved only for a platform
that has none, and forgotten again. --keep-tiktok leaves one fake TikTok account for the Edge check
(ui_check.cjs). Exit code 0 only if every call was refused for the sign-in and explained as such.
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback
import uuid
from datetime import timedelta
from pathlib import Path

FAKE = "clipforge-real-platform-check-not-a-real-token"
NAME = "CLIPFORGE real-platform check"
PLATFORMS = ("youtube", "instagram", "facebook", "tiktok", "pinterest")
#: Calls that answer quietly by design: only the address is checked (it must refuse the sign-in, not 404).
#: Deleting the never-finished Facebook test upload is best effort (True/False); the test upload before it
#: already used the same sign-in.
QUIET = {("facebook", "delete a video")}
# Words in a platform's answer that mean "this sign-in is not valid" (on top of HTTP 401).
SIGN_IN_WORDS = ("oauthexception", "access_token_invalid", "invalid_token", "invalid oauth", "authentication",
                 "authorization", "access token", "unauthorized", "credentials", "authError", "invalid_client",
                 "invalid_grant")


def use_installed_app() -> None:
    from clipforge import desktop

    root = Path(os.environ.get("CLIPFORGE_DIR") or Path(sys.executable).resolve().parents[3])
    layout = desktop.Layout(root)
    os.environ.update(desktop.environment(layout, desktop.read_config(layout.config)))


class Recorder:
    """Every HTTP answer the platform modules get, so a wrong address (404) can't hide behind an error."""

    def __init__(self):
        self.calls: list[dict] = []

    def install(self) -> None:
        from clipforge.platforms import facebook, google, http, instagram, pinterest, tiktok, youtube

        original = http.request

        def recording(platform, method, url, **kwargs):
            kwargs["max_attempts"] = min(kwargs.get("max_attempts", 2), 2)
            response = original(platform, method, url, **kwargs)
            self.calls.append({"method": method, "url": url.split("?")[0], "status": response.status_code,
                               "body": response.text[:400]})
            return response

        for module in (facebook, google, instagram, pinterest, tiktok, youtube):
            module.request = recording

    def take(self) -> list[dict]:
        calls, self.calls = self.calls, []
        return calls


def refused_for_sign_in(call: dict) -> bool:
    if call["status"] == 401:
        return True
    body = call["body"].lower()
    if call["status"] == 200:  # TikTok's token endpoint answers a refused renewal with 200 and an error in the body
        return '"error"' in body and "access_token" not in body and any(w.lower() in body for w in SIGN_IN_WORDS)
    return call["status"] in (400, 403) and any(word.lower() in body for word in SIGN_IN_WORDS)


def api_calls(token: str) -> dict[str, list[tuple[str, object]]]:
    """Every platform address CLIPFORGE uses for posting, with the fake sign-in."""
    from clipforge.platforms import facebook, instagram, pinterest, tiktok, youtube

    auth = youtube.Auth(access_token=token)
    ig, page, video = "17841400000000000", "100000000000000", "1000000000000000"
    return {
        "youtube": [
            ("read the channel", lambda: youtube.my_channel(auth)),
            ("start an upload", lambda: youtube.start_upload(auth, 3_000_000, {"title": "check", "categoryId": "22"},
                                                              {"privacyStatus": "private"})),
            ("read a video's status", lambda: youtube.video_status(auth, "dQw4w9WgXcQ")),
            ("statistics", lambda: youtube.statistics(auth, ["dQw4w9WgXcQ"])),
            ("add captions", lambda: youtube.insert_caption(auth, "dQw4w9WgXcQ", "en", "English", "1\n00:00:00,000 --> 00:00:01,000\nhi\n")),
            ("add to a playlist", lambda: youtube.add_to_playlist(auth, "PL0000000000000000", "dQw4w9WgXcQ")),
            ("list captions", lambda: youtube.captions_list(auth, "dQw4w9WgXcQ")),
            ("delete a video", lambda: youtube.delete_video(auth, "dQw4w9WgXcQ")),
            ("analytics", lambda: youtube.analytics_report(auth, "dQw4w9WgXcQ", "2026-01-01", "2026-01-31", ["views"])),
        ],
        "instagram": [
            ("read the account", lambda: instagram.me(token)),
            ("posting limit", lambda: instagram.publishing_limit(token, ig)),
            ("start a Reel upload", lambda: instagram.create_reel_container(token, ig, caption="check", share_to_feed=False)),
            ("upload status", lambda: instagram.container_status(token, video)),
            ("publish", lambda: instagram.publish_container(token, ig, video)),
            ("read a post", lambda: instagram.media_info(token, video)),
            ("statistics", lambda: instagram.reel_insights(token, video)),
        ],
        "facebook": [
            ("list Pages", lambda: facebook.pages(token)),
            ("read the Page", lambda: facebook.page_info(token, page)),
            ("start a Reel upload", lambda: facebook.start_reel(token, page)),
            ("finish (post) a Reel", lambda: facebook.finish_reel(token, page, video, description="check")),
            ("Reel status", lambda: facebook.reel_status(token, video)),
            ("statistics", lambda: facebook.reel_insights(token, video)),
            ("delete a video", lambda: facebook.delete_video(token, video)),
        ],
        "tiktok": [
            ("read the creator", lambda: tiktok.creator_info(token)),
            ("read the user", lambda: tiktok.me(token)),
            ("start a draft upload", lambda: tiktok.init_upload(token, 3_000_000, mode="draft")),
            ("start a direct post", lambda: tiktok.init_upload(token, 3_000_000, mode="direct", caption="check")),
            ("post status", lambda: tiktok.status(token, "v_pub_file~v2-1.0000000000000000000")),
            ("statistics", lambda: tiktok.video_stats(token, ["7000000000000000000"])),
        ],
        "pinterest": [
            ("read the account", lambda: pinterest.me(token)),
            ("list boards", lambda: pinterest.boards(token)),
            ("start a video upload", lambda: pinterest.register_media(token)),
            ("make a Pin", lambda: pinterest.create_pin(token, board_id="1", media_id="1", title="check",
                                                        description="check", link=None)),
            ("statistics", lambda: pinterest.pin_metrics(token, "1", "2026-01-01", "2026-01-31")),
        ],
    }


def check_addresses(recorder: Recorder, only: set[str]) -> list[str]:
    from clipforge.platforms.http import PlatformError
    from clipforge.publishing import account_test

    problems = []
    for platform, calls in api_calls(FAKE).items():
        if platform not in only:
            continue
        for label, call in calls:
            outcome = "no error"
            try:
                call()
            except PlatformError as exc:
                message, reconnect = account_test.explain(exc)
                outcome = f"CLIPFORGE says: {'reconnect' if reconnect else message[:90]}"
            except Exception as exc:  # noqa: BLE001 - a crash on a real answer is exactly what this looks for
                outcome = f"CRASH {exc.__class__.__name__}: {exc}"
            answers = recorder.take()
            refused = bool(answers) and all(refused_for_sign_in(a) for a in answers)
            shown = "; ".join(f"{a['method']} {a['url']} -> {a['status']}" for a in answers) or "no request"
            quiet = (platform, label) in QUIET
            ok = refused and (outcome == "CLIPFORGE says: reconnect" or (quiet and outcome == "no error"))
            if quiet and ok:
                outcome += " (best effort by design)"
            print(f"{'ok  ' if ok else 'FAIL'} {platform:9} {label:24} {shown} | {outcome}")
            if not ok:
                for a in answers:
                    print(f"       answer: {a['status']} {a['body'][:300]!r}")
                problems.append(f"{platform}: {label}")
    return problems


def _store_account(platform: str, tokens: dict, meta: dict, external_id: str) -> uuid.UUID:
    from clipforge.db.base import session_scope
    from clipforge.db.models import SocialAccount
    from clipforge.security.crypto import store_secret

    with session_scope() as db:
        account = SocialAccount(platform=platform, external_account_id=external_id, display_name=NAME, meta=meta,
                                status="connected")
        db.add(account)
        db.flush()
        account.secret_id = store_secret(db, f"oauth:{platform}:{account.id}", tokens).id
        return account.id


EXTERNAL = {"youtube": ("UC0000000000000000000000", {}), "instagram": ("17841400000000000", {"account_type": "BUSINESS"}),
            "facebook": ("100000000000000", {"page_name": NAME}), "tiktok": ("clipforge-check", {"username": "check"}),
            "pinterest": ("clipforge-check", {"board_id": "1"})}


def _fake_apps(only: set[str]) -> list[str]:
    """Sign-in apps (fake) so an expired sign-in is really sent to the platform to be renewed."""
    from clipforge.db.base import session_scope
    from clipforge.platforms import apps

    saved = []
    with session_scope() as db:
        if "youtube" in only and apps.google_app(db) is None:
            apps.save_google(db, client_id="000000000000-clipforgecheck.apps.googleusercontent.com",
                             client_secret="clipforge-check-secret", kind="web")
            saved.append("google")
        for provider, client_id in (("tiktok", "clipforgecheck00"), ("pinterest", "1000000")):
            if provider in only and apps.oauth_app(db, provider) is None:
                apps.save_oauth_app(db, provider, client_id=client_id, client_secret="clipforge-check-secret",
                                    relay_url=None)
                saved.append(provider)
    return saved


def check_account_test(recorder: Recorder, only: set[str], created: list[uuid.UUID]) -> list[str]:
    """Settings -> Accounts -> Test with a refused sign-in, and with an expired one that can't be renewed."""
    from clipforge.db.base import session_scope, utcnow
    from clipforge.db.models import SocialAccount
    from clipforge.publishing import account_test

    problems = []
    later, gone = (utcnow() + timedelta(days=30)).isoformat(), (utcnow() - timedelta(hours=1)).isoformat()
    for platform in PLATFORMS:
        if platform not in only:
            continue
        external_id, meta = EXTERNAL[platform]
        cases = [("refused sign-in", {"access_token": FAKE, "refresh_token": FAKE, "expires_at": later})]
        if platform in ("youtube", "tiktok", "pinterest"):  # these renew an expired sign-in at the platform
            cases.append(("expired sign-in", {"access_token": FAKE, "refresh_token": FAKE, "expires_at": gone}))
        for number, (case, tokens) in enumerate(cases):
            account_id = _store_account(platform, tokens, dict(meta), f"{external_id}-{number}")
            created.append(account_id)
            recorder.take()
            result = account_test.run(account_id, "check")
            answers = recorder.take()
            with session_scope() as db:
                status = db.get(SocialAccount, account_id).status
            failed = next((s for s in result["steps"] if not s["ok"]), None)
            ok = (not result["ok"] and result["reconnect"] and "Reconnect the account" in result["summary"]
                  and status == "reauth_required" and bool(answers) and all(refused_for_sign_in(a) for a in answers))
            where = failed["label"] if failed else "-"
            print(f"{'ok  ' if ok else 'FAIL'} {platform:9} Test, {case:16} stops at '{where}', "
                  f"account now '{status}': {result['summary'][:110]}")
            print("       asked: " + ("; ".join(f"{a['method']} {a['url']} -> {a['status']}" for a in answers)
                                       or "nothing (no request was sent)"))
            for a in answers:
                if a["status"] not in (400, 401) or not ok:  # an unusual answer: show what the platform said
                    print(f"       answer: {a['status']} {a['body'][:300]!r}")
            if not ok:
                print(f"       steps: {result['steps']}")
                problems.append(f"{platform}: Test with a {case}")
    return problems


def clean_up(created: list[uuid.UUID], saved_apps: list[str], keep: uuid.UUID | None) -> None:
    from clipforge.db.base import session_scope
    from clipforge.db.models import Secret, SocialAccount
    from clipforge.platforms import apps

    with session_scope() as db:
        for account_id in created:
            account = db.get(SocialAccount, account_id)
            if account is None or account_id == keep:
                continue
            secret = db.get(Secret, account.secret_id) if account.secret_id else None
            db.delete(account)
            if secret is not None:
                db.delete(secret)
        for provider in saved_apps:
            if provider == "google":
                apps.forget(db, "google")
            elif keep is None or provider != "tiktok":
                apps.forget_oauth_app(db, provider)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252; CLIPFORGE's messages use "→"
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--here", action="store_true", help="use this environment's settings, not the installed app")
    parser.add_argument("--only", action="append", choices=PLATFORMS)
    parser.add_argument("--keep-tiktok", action="store_true", help="leave a fake TikTok account for the Edge check")
    args = parser.parse_args()
    if not args.here:
        use_installed_app()
    only = set(args.only or PLATFORMS)

    recorder = Recorder()
    recorder.install()
    problems: list[str] = []
    created: list[uuid.UUID] = []
    saved_apps: list[str] = []
    keep = None
    try:
        print("1. Every address CLIPFORGE calls, with a sign-in the platform must refuse")
        problems += check_addresses(recorder, only)
        print("2. Settings -> Accounts -> Test")
        saved_apps = _fake_apps(only)
        problems += check_account_test(recorder, only, created)
        recorder.take()
        if args.keep_tiktok:
            from clipforge.db.base import utcnow

            later = (utcnow() + timedelta(days=30)).isoformat()
            keep = _store_account("tiktok", {"access_token": FAKE, "refresh_token": FAKE, "expires_at": later},
                                  {"username": "realplatformcheck"}, "clipforge-edge-check")
            created.append(keep)
            print(f"kept a fake TikTok account for the Edge check: {keep}")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        problems.append("the check itself crashed")
    finally:
        clean_up(created, saved_apps, keep)
    if problems:
        print(f"FAILED: {len(problems)} problem(s): " + ", ".join(problems))
        return 1
    print("OK: every platform refused the fake sign-in at every address, and CLIPFORGE said 'Reconnect the account'")
    return 0


if __name__ == "__main__":
    sys.exit(main())
