"""0.7.20: clips whose render failed, editing styles, caption looks, text-aware captions."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Project, Source
from clipforge.handlers import media_jobs


def _clip() -> uuid.UUID:
    with session_scope() as db:
        source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
        db.add(source)
        db.flush()
        project = Project(source_id=source.id, title="p", request={})
        db.add(project)
        db.flush()
        clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=0, end_s=20, hook="h", status="selected")
        db.add(clip)
        db.flush()
        return clip.id


def test_a_failed_render_marks_the_clip_failed_with_the_reason(monkeypatch):
    clip_id = _clip()

    def boom(ctx):
        raise RuntimeError("FFmpeg ran out of memory")

    monkeypatch.setattr(media_jobs, "_render_job", boom)
    with pytest.raises(RuntimeError):
        media_jobs.render_job(SimpleNamespace(payload={"clip_id": str(clip_id)}))
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        assert clip.status == "failed" and "out of memory" in clip.shorts["render_error"]
    # a new attempt puts it back to "selected" while it renders
    seen = {}

    def ok(ctx):
        with session_scope() as db:
            seen["status"] = db.get(Clip, clip_id).status
        return {}

    monkeypatch.setattr(media_jobs, "_render_job", ok)
    media_jobs.render_job(SimpleNamespace(payload={"clip_id": str(clip_id)}))
    assert seen["status"] == "selected"


def test_captions_move_off_on_screen_text_and_hooks_stay_above_captions(tmp_path):
    from clipforge.media import render
    from clipforge.vendor.autoclip import captions as vc
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment
    from clipforge.vendor.autoclip.transcript import Word

    plan = render.EditPlan(clip_start=0.0, clip_end=10.0, keep=[(0.0, 10.0)], aspect="9:16")
    # a 9:16 window of a 1920x1080 video, the face high in the frame
    seg = CropSegment(0.0, 10.0, 608, 1080, keyframes=[CropKeyframe(0.0, 656.0, 0.0)])
    seg.subject_top, seg.subject_bottom = 0.15, 0.35
    path = CropPath(source_width=1920, source_height=1080, segments=[seg])
    # a name strip across the window where the captions sit (about 68-74 % down)
    place = render.caption_placement(plan, path, 0.26, text_regions=[(0.66, 0.76, 0.30, 0.70)])
    margin = place(0.0, 2.0, 0.08)
    assert margin is not None and place.moved == 1
    bottom = 1 - margin
    assert bottom <= 0.66 or bottom - 0.08 >= 0.76  # clear of the strip
    # no text: the line stays where it is
    assert render.caption_placement(plan, path, 0.26)(0.0, 2.0, 0.08) is None

    # a text hook shown with a caption line is placed above it
    ass = vc.write_ass(tmp_path / "c.ass", [Word("hello", 0.0, 0.5), Word("there", 0.5, 1.0)],
                       vc.PRESETS["signature"], width=1080, height=1920,
                       placement=lambda s, e, b: 0.45)  # the line moved up to 55 % down
    render.add_text_hook(ass, "BORN IN 1978", 1.5, width=1080, height=1920, accent="#FFE500", y_ratio=0.5)
    import pysubs2
    subs = pysubs2.load(str(ass))
    hook = next(e for e in subs.events if e.style.startswith(render.HOOK_STYLE))
    y = float(hook.text.split("\\pos(")[1].split(",")[1].split(")")[0])
    caption_top = render.caption_top_during(subs, 0.0, 1.5, 1920)
    half = subs.styles[hook.style].fontsize * 1.2 / 2 * len("BORN IN 1978".split("\\N"))
    assert y + half <= caption_top
