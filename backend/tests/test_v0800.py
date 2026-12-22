"""0.8.0: templates, new caption fonts, edit by the words, undo, find a moment, the guard that keeps the
Windows app running, the door for other PCs at home, and a time bar that learns from whole projects."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from clipforge import desktop, share, styles, templates
from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Job, MediaAsset, OutputPackage, Project, Render, Source
from clipforge.jobs import eta
from clipforge.media import caption_styles, render
from clipforge.services import app_settings, clip_edits
from clipforge.vendor.autoclip import captions


# ------------------------------------------------------------------ templates
def test_every_template_is_valid_and_names_real_things():
    assert len(templates.PRESETS) >= 20
    for key, t in templates.PRESETS.items():
        assert t.style.caption_style is None or t.style.caption_style in caption_styles.CAPTION_STYLES, key
        look = styles.look_of(t.style)
        assert not look.get("font") or look["font"] in captions.FONTS, key
        app_settings.ClipSettings.model_validate({**app_settings.ClipSettings().model_dump(), **templates.settings_over(t)})


def test_a_template_may_not_carry_other_settings():
    t = next(iter(templates.PRESETS.values())).model_dump()
    t["settings"] = {**t["settings"], "caption_font_path": "C:/x"}
    with pytest.raises(ValueError, match="caption_font_path"):
        templates.Template.model_validate(t)


def test_template_choice_none_auto_and_unknown():
    assert templates.resolve("", {}, text="x", speakers=1) is None
    assert templates.resolve("none", {}, text="x", speakers=1) is None
    assert templates.resolve("no_such_template", {}, text="x", speakers=1) is None  # deleted since: plain editing
    key, _t, reason = templates.resolve("auto", {}, text="Here are 3 tips you need to know", speakers=1)
    assert key in templates.PRESETS and reason


@pytest.mark.parametrize("key", ["podcast_headline", "gameplay_stack", "white_card"])
def test_panel_layouts_stay_inside_the_picture(key):
    panel = render.panel_for(templates.PRESETS[key], "One title for the clip", [])
    assert panel is None or 0 <= panel["y"] < panel["y"] + panel["h"] <= 1


def test_templates_are_listed_and_a_chosen_one_is_kept(owner_client):
    listed = owner_client.get("/api/settings/templates").json()
    assert {t["key"] for t in listed["templates"]} >= set(templates.PRESETS)
    assert owner_client.patch("/api/settings/clips", json={"template": "podcast_split"}).status_code == 200
    assert owner_client.get("/api/settings").json()["clips"]["template"] == "podcast_split"


# ------------------------------------------------------------------ fonts and captions
def test_every_font_file_is_there_and_every_animation_draws():
    from pathlib import Path

    folder = Path(captions.__file__).resolve().parents[2] / "assets" / "fonts"
    for name, font in captions.FONTS.items():
        file = font["file"] if isinstance(font, dict) else font[1] if isinstance(font, tuple) else font
        assert (folder / file).exists(), name
    for style in ("word_box", "lyrics", "glow_word", "flip", "zoom_line", "editorial"):
        assert style in caption_styles.CAPTION_STYLES


# ------------------------------------------------------------------ edit by the words, undo, find
def _clip(tmp: str = "") -> tuple[uuid.UUID, uuid.UUID]:
    with session_scope() as db:
        key = uuid.uuid4().hex[:10]
        source = Source(platform="upload", source_type="file", external_id=key, original_url=f"upload://{key}",
                        normalized_url=f"upload://{key}")
        db.add(source)
        db.flush()
        project = Project(title="Talk", source_id=source.id, request={}, status="completed")
        db.add(project)
        db.flush()
        db.add(MediaAsset(kind="mezzanine", storage_key=f"sources/{source.id}/mezzanine.mp4", source_id=source.id,
                          mime="video/mp4", size_bytes=1, duration_s=120, width=1920, height=1080, info={}))
        clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=10, end_s=40, title="First", hook="h",
                    transcript_text="old", scores={}, total_score=0.5, reasons=[], features={}, scoring_method="t",
                    status="rendered")
        db.add(clip)
        db.flush()
        for n in (1, 2):
            db.add(MediaAsset(id=uuid.uuid4(), kind="render", storage_key=f"r/{key}/{n}.mp4", mime="video/mp4", size_bytes=1, info={}))
        db.flush()
        first = db.query(MediaAsset).filter_by(storage_key=f"r/{key}/1.mp4").one()
        r = Render(clip_id=clip.id, aspect="9:16", status="done", video_asset_id=first.id, quality_report={}, subtitle_report={},
                   edit_decisions={})
        db.add(r)
        db.flush()
        db.add(OutputPackage(clip_id=clip.id, platform="youtube", title="First", render_id=r.id, status="ready"))
        return clip.id, project.id


SAID = ("We moved to the city in spring. The weather was mild and calm. My grandfather built the old bridge with his own "
        "hands. He carried every stone from the river. Later we opened a small bakery. Bread was cheap in those days.")


def _words() -> list[dict]:
    return [{"text": w, "start": round(5 + i * 0.5, 2), "end": round(5 + i * 0.5 + 0.4, 2)} for i, w in enumerate(SAID.split())]


@pytest.fixture
def studio(monkeypatch):
    from clipforge.handlers import media_jobs

    monkeypatch.setattr(media_jobs, "load_words", lambda _s: _words())
    monkeypatch.setattr(clip_edits, "asset_present", lambda a: a is not None)


def test_a_clip_is_cut_by_its_words(owner_client, studio):
    clip_id, _ = _clip()
    r = owner_client.patch(f"/api/clips/{clip_id}", json={"pieces": [[20, 23], [5, 8.4], [8.41, 10], [30, 30.1]]})
    assert r.status_code == 200 and r.json()["render_job_id"]
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        kept = [(s["start_s"], s["end_s"]) for s in clip.editorial["segments"]]
        assert kept == [(20.0, 23.0), (5.0, 10.0)]  # play order kept, touching pieces joined, a crumb dropped
        assert (clip.start_s, clip.end_s) == (5.0, 23.0)
        assert clip.editorial["segments"][1]["text"].startswith("We moved")
    assert owner_client.patch(f"/api/clips/{clip_id}", json={"pieces": [[5, 6]]}).status_code == 400


def test_undo_shows_the_earlier_video_at_once_and_redo_brings_the_change_back(owner_client, studio):
    clip_id, _ = _clip()
    owner_client.patch(f"/api/clips/{clip_id}", json={"start_s": 12, "end_s": 30})
    with session_scope() as db:  # the new video is finished
        for job in db.query(Job).filter_by(type="media.render"):
            job.status = "completed"
        second = db.query(MediaAsset).filter(MediaAsset.storage_key.like("r/%/2.mp4")).one()
        db.add(Render(clip_id=clip_id, aspect="9:16", status="done", video_asset_id=second.id, quality_report={}, subtitle_report={},
                      edit_decisions={}))
    r = owner_client.post(f"/api/clips/{clip_id}/undo")
    assert r.status_code == 200 and r.json()["render_job_id"] is None  # nothing had to be made
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        assert (clip.start_s, clip.end_s) == (10, 40)
        live = db.query(Render).filter_by(clip_id=clip_id, status="done").one()
        assert db.get(MediaAsset, live.video_asset_id).storage_key.endswith("/1.mp4")
        assert db.query(OutputPackage).filter_by(clip_id=clip_id).one().render_id == live.id
    assert owner_client.post(f"/api/clips/{clip_id}/undo").status_code == 409
    assert owner_client.post(f"/api/clips/{clip_id}/redo").status_code == 200
    with session_scope() as db:
        assert db.get(Clip, clip_id).start_s == 12
        live = db.query(Render).filter_by(clip_id=clip_id, status="done").one()
        assert db.get(MediaAsset, live.video_asset_id).storage_key.endswith("/2.mp4")


def test_undo_waits_for_a_clip_being_made(owner_client, studio):
    clip_id, _ = _clip()
    owner_client.patch(f"/api/clips/{clip_id}", json={"start_s": 12, "end_s": 30})
    assert owner_client.post(f"/api/clips/{clip_id}/undo").json()["error"]["code"] == "busy"


def test_a_moment_is_found_by_what_was_said(owner_client, studio):
    _, project_id = _clip()
    found = owner_client.post(f"/api/projects/{project_id}/find", json={"query": "grandfather built the bridge"}).json()["moments"]
    assert "grandfather built the old bridge" in found[0]["match"]
    assert found[0]["start_s"] < found[0]["end_s"]


# ------------------------------------------------------------------ the time bar
def test_newer_jobs_count_more():
    assert eta.recent_median([2.0] * 6 + [1.0] * 8) == 2.0  # a plain median says 1.0
    assert eta.recent_median([1.0, 3.0]) == pytest.approx(1.0)
    assert eta.recent_median([5.0]) == 5.0


def test_the_estimate_learns_from_whole_projects():
    """Steps of 100 + 27 + 5 + 45 ... s that really took half as long again: the next estimate is longer."""
    eta._cache.clear()
    now = datetime.now(UTC)

    def job(db, parent, kind, start, seconds, payload, **kw):
        db.add(Job(type=kind, status="completed", parent_id=parent, queue="media", payload=payload, result=kw,
                   started_at=now + timedelta(seconds=start - 9000), finished_at=now + timedelta(seconds=start + seconds - 9000)))

    with session_scope() as db:
        for n in range(4):
            source = Source(platform="upload", source_type="file", external_id=f"s{n}", original_url=f"upload://{n}",
                            normalized_url=f"upload://{n}")
            db.add(source)
            db.flush()
            db.add(MediaAsset(kind="mezzanine", storage_key=f"m{n}", source_id=source.id, mime="video/mp4", size_bytes=1,
                              duration_s=600, info={}))
            project = Project(title="t", source_id=source.id, request={}, status="completed")
            db.add(project)
            db.flush()
            clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=0, end_s=30, title="", hook="", scores={},
                        transcript_text="", total_score=0, reasons=[], features={}, scoring_method="t", status="rendered")
            wf = Job(type="workflow.video", status="completed", project_id=project.id, queue="default", payload={},
                     started_at=now, finished_at=now)
            db.add_all([clip, wf])
            db.flush()
            src = {"source_id": str(source.id)}
            job(db, wf.id, "media.prepare", 0, 100, src, prepared_by="encode")
            job(db, wf.id, "media.transcribe", 160, 100, src)  # a minute of waiting between the steps
            job(db, wf.id, "media.render", 380, 60, {"clip_id": str(clip.id)})
        db.flush()
        factor, spread = eta.calibration(db)
    eta._cache.clear()
    assert 1.1 < factor < 1.8
    assert spread is not None and 0.08 <= spread <= 0.4


# ------------------------------------------------------------------ the guard of the Windows app
class _Part:
    def __init__(self, name, age=1000.0):
        self.name, self.starts, self.alive, self.stopped = name, [time.monotonic() - age], True, 0

    def running(self):
        return self.alive

    def stop(self):
        self.alive, self.stopped = False, self.stopped + 1


def _guard(tmp_path, monkeypatch, parts, *, db=True, answers=True):
    layout = desktop.Layout(tmp_path)
    config = desktop.ensure_config(layout)
    layout.logs.mkdir(parents=True, exist_ok=True)
    state = {"db": db, "answers": answers, "started": 0}

    def start(*_):
        state["started"] += 1
        state["db"] = True

    monkeypatch.setattr(desktop, "database_running", lambda _l: state["db"])
    monkeypatch.setattr(desktop, "start_database", start)
    monkeypatch.setattr(desktop, "_answers", lambda _u: state["answers"])
    guard = desktop.Guard(layout, config, parts)
    check = guard.check

    def now():
        guard._last = 0.0  # its turn has come
        check()

    guard.check = now
    return guard, state


def test_a_stopped_database_is_started_again(tmp_path, monkeypatch):
    guard, state = _guard(tmp_path, monkeypatch, [])
    guard.check()
    assert state["started"] == 0
    state["db"] = False
    guard.check()
    assert state["started"] == 1 and state["db"]


def test_a_silent_web_app_is_restarted_but_not_at_once(tmp_path, monkeypatch):
    web, worker = _Part("web"), _Part("media-worker")
    guard, state = _guard(tmp_path, monkeypatch, [web, worker])
    guard.check()
    state["answers"] = False
    guard.check()
    assert not web.stopped  # silent for a moment only
    guard._answered["web"] = time.monotonic() - 500
    guard.check()
    assert web.stopped == 1 and not worker.stopped


def test_a_part_that_keeps_crashing_is_tried_again_later_not_given_up(tmp_path):
    part = desktop.Part.__new__(desktop.Part)
    now = time.monotonic()
    part.starts = [now - 1]
    assert part.may_restart()
    part.starts = [now - 5] * 8
    assert not part.may_restart()
    part.starts = [now - 400] * 8
    assert part.may_restart()


def test_a_huge_log_keeps_its_newest_half(tmp_path):
    layout = desktop.Layout(tmp_path)
    layout.logs.mkdir(parents=True)
    log = layout.logs / "api.log"
    log.write_text("".join(f"line {n}\n" for n in range(20000)))
    assert desktop.trim_logs(layout, limit=50_000) == 1
    text = log.read_text()
    assert len(text) < 30_000 and text.endswith("line 19999\n") and text.startswith("(older lines")
    assert desktop.trim_logs(layout, limit=50_000) == 0


def test_a_worker_waits_for_a_database_that_is_starting():
    from sqlalchemy.exc import OperationalError

    from clipforge.jobs.worker import Worker

    tries = []

    def action():
        tries.append(1)
        if len(tries) < 3:
            raise OperationalError("x", {}, Exception("starting up"))

    worker = Worker(["default"])
    worker._stop.wait = lambda _s: False  # no real waiting
    worker._when_database_answers(action)
    assert len(tries) == 3


# ------------------------------------------------------------------ the door for other PCs
def test_only_private_addresses_count_as_home():
    assert share.private("192.168.1.20") and share.private("10.0.0.4") and share.private("fe80::1") and share.private("::ffff:192.168.0.9")
    assert not share.private("8.8.8.8") and not share.private("0.0.0.0") and not share.private("example.com")


def test_old_browsers_get_the_simple_page():
    win7 = "Mozilla/5.0 (Windows NT 6.1; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/109.0.0.0 Safari/537.36"
    assert share.old_browser(win7) and share.old_browser("Mozilla/5.0 (Windows NT 6.1; Trident/7.0; rv:11.0) like Gecko")
    assert not share.old_browser(win7.replace("109", "140"))


def test_the_door_lets_nobody_in_without_the_code(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer

    seen: list[dict] = []

    async def inside(request):
        seen.append(dict(request.headers))
        return web.json_response({"path": request.path_qs})

    async def scenario():
        real = web.Application()
        real.router.add_route("*", "/{p:.*}", inside)
        async with TestServer(real) as app_server:
            state = share.save(tmp_path, enabled=True)
            async with TestClient(TestServer(share.make_app(tmp_path, app_server.port))) as client:
                r = await client.get("/api/projects?x=1")
                assert r.status == 401 and not seen
                assert "Connect to CLIPFORGE" in await (await client.get("/")).text()
                assert (await client.post("/pair", data={"code": "WRONG"})).status == 403
                # another website cannot pair, nor use a name of its own for this PC
                assert (await client.post("/pair", data={"code": state["code"]}, headers={"Origin": "http://evil.example"})).status == 403
                assert (await client.get("/", headers={"Host": "evil.example"})).status == 403
                spaced = state["code"][:4].lower() + " " + state["code"][4:]
                assert (await client.post("/pair", data={"code": spaced})).status == 200
                client.session.cookie_jar.update_cookies({"cf_session": "abc"})
                r = await client.get("/api/projects?x=1", headers={"X-Forwarded-Host": "evil.example", "X-Forwarded-For": "1.2.3.4"})
                assert r.status == 200 and (await r.json())["path"] == "/api/projects?x=1"
                head = {k.lower(): v for k, v in seen[-1].items()}
                assert head["host"] == f"localhost:{app_server.port}" and "x-forwarded-host" not in head and "x-forwarded-for" not in head
                assert "cf_session=abc" in head["cookie"] and share.COOKIE not in head["cookie"]
                # a changed code signs everyone out; switching off closes the door
                share.save(tmp_path, enabled=True, new_code=True)
                assert (await client.get("/api/projects")).status == 401
                for _ in range(share.TRIES):
                    await client.post("/pair", data={"code": "WRONG"})
                assert (await client.post("/pair", data={"code": share.load(tmp_path)["code"]})).status == 429
                share.save(tmp_path, enabled=False)
                assert (await client.get("/")).status == 403

    asyncio.run(scenario())


def test_sharing_is_for_the_windows_app_only(owner_client):
    assert owner_client.get("/api/share").json()["available"] is False
    assert owner_client.put("/api/share", json={"enabled": True}).status_code == 400


def test_the_share_file_is_private(tmp_path):
    import os

    share.save(tmp_path, enabled=True)
    assert json.loads(share.state_file(tmp_path).read_text())["enabled"] is True
    if os.name != "nt":
        assert share.state_file(tmp_path).stat().st_mode & 0o077 == 0
