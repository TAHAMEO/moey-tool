"""0.9.0: the kit for a long video, what viewers replayed, Kick links, and an AI model's choice of lines that is checked."""

from __future__ import annotations

import subprocess
import uuid
from types import SimpleNamespace

import pytest

from clipforge.db.models import Analysis, Clip, Job, OutputPackage, Project, Render, Source, Transcript
from clipforge.handlers import result_jobs
from clipforge.ingestion import public_download, urls
from clipforge.jobs.registry import JobContext
from clipforge.media import highlights
from clipforge.services import longvideo, packaging, results
from clipforge.storage import get_storage
from tests.test_v0900_results import TALK, _video, say


# ------------------------------------------------------------------ chapters as YouTube wants them
def test_chapters_follow_youtubes_rules():
    rows = [{"start_s": 3.0, "title": "How it began"}, {"start_s": 8.0, "title": "Too soon"}, {"start_s": 65.5, "title": "The mistake"}, {"start_s": 3700, "title": "The end"}, {"start_s": 3795, "title": "Too late"}]
    assert longvideo.chapter_lines(rows, 3800.0) == ["0:00 How it began", "1:05 The mistake", "1:01:40 The end"]
    assert longvideo.chapter_lines(rows[:3], 200.0) == [], "fewer than three: none at all"


def _heat(peak: tuple[int, int], *, flat: bool = False) -> list[list[float]]:
    return [[k * 1.0, k + 1.0, 1.0 if k < 2 else (0.3 if flat else 0.9 if peak[0] <= k < peak[1] else 0.3)] for k in range(100)]


def test_only_a_clear_peak_counts_as_replayed():
    seen = longvideo.replayed({"replayed": _heat((60, 64))})
    assert [round(a) for a, *_ in seen] == [60, 61, 62, 63] and all(v > 0.9 for *_, v in seen), "the first seconds don't count"
    assert longvideo.replayed({"replayed": _heat((0, 0), flat=True)}) == [] and longvideo.replayed({}) == []


def test_the_part_viewers_replayed_wins_and_says_so():
    words = say(TALK)
    sigs = lambda heat: highlights.SourceSignals(duration=words[-1]["end"], has_video=False, replayed=heat)
    req = highlights.SelectionRequest(count=1, min_s=8, max_s=20, llm_rerank=False)
    plain = highlights.select(words, sigs([]), req)[0][0]
    far = words[-1]["end"] * (0.8 if plain.start < words[-1]["end"] / 2 else 0.15)
    liked = highlights.select(words, sigs([(far, far + 5, 1.0)]), req)[0][0]
    assert liked.start <= far + 5 and liked.end >= far and "replayed" in liked.reasons[0] and not any("replayed" in r for r in plain.reasons)


def test_the_download_keeps_youtubes_curve(monkeypatch, tmp_path):
    class Fake:
        def __init__(self, options): self.options = options
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def extract_info(self, url, download=True):
            f = tmp_path / "download.mp4"
            f.write_bytes(b"x" * 100)
            return {"id": "a", "title": "T", "heatmap": [{"start_time": 0.0, "end_time": 1.5, "value": 0.123456}, {"broken": 1}], "requested_downloads": [{"filepath": str(f)}]}

    import yt_dlp

    monkeypatch.setattr(yt_dlp, "YoutubeDL", Fake)
    got = public_download.download("https://www.youtube.com/watch?v=x", tmp_path, max_bytes=10**9, max_seconds=100)
    assert got.info["heatmap"] == [[0.0, 1.5, 0.123]]


# ------------------------------------------------------------------ Kick
@pytest.mark.parametrize(("url", "kind", "normal"), [
    ("https://kick.com/omar/videos/e74614f4-5270-4319-90ad-32179f19a45c", "video", "https://kick.com/omar/videos/e74614f4-5270-4319-90ad-32179f19a45c"),
    ("https://kick.com/omar?clip=clip_01GYXVB5Y8PWAPWCWMSBCFB05X", "clip", "https://kick.com/omar/clips/clip_01GYXVB5Y8PWAPWCWMSBCFB05X"),
    ("https://www.kick.com/omar/clips/clip_01GYXVB5Y8", "clip", "https://kick.com/omar/clips/clip_01GYXVB5Y8")])
def test_kick_links(url, kind, normal):
    found = urls.detect(url)
    assert (found.platform, found.source_type, found.normalized_url, found.valid) == ("kick", kind, normal, True)
    assert urls.display_name("kick") == "Kick"


def test_a_kick_channel_is_no_video_and_a_refusal_is_told_plainly():
    assert not urls.detect("https://kick.com/omar").valid
    assert "add the file" in str(public_download.explain("[kick:vod] e7: Unable to download JSON metadata: HTTP Error 403: Forbidden"))
    import re

    from yt_dlp.extractor.kick import KickClipIE, KickVODIE

    for ie in (KickVODIE, KickClipIE):
        assert any(re.fullmatch(a, ie.IE_NAME.lower()) for a in public_download.ALLOWED_EXTRACTORS)


# ------------------------------------------------------------------ an AI model's choice
def _model(monkeypatch, pieces):
    from clipforge.providers.hub import hub

    monkeypatch.setattr(hub, "complete_json", lambda spec, messages, model, **_: (model(pieces=pieces), SimpleNamespace(model="test-model")))


def test_the_models_choice_is_used_when_it_keeps_the_rules(monkeypatch):
    words = say(TALK)
    table, _ = results._table(words, {})
    rows = table.rows
    question = next(k for k, r in enumerate(rows) if r.question)
    _model(monkeypatch, [[3, 4], [0, 1], [question, question + 1]])
    out = results.choose_trailer(words, {}, 20.0, ai=True)
    assert "test-model" in out.reasons[0] and out.stretches[0][0] == pytest.approx(rows[3].start, abs=0.6), "play order is the model's"
    text = " ".join(w["text"] for w in words if out.stretches[-1][0] <= w["start"] < out.stretches[-1][1])
    assert text.endswith("?"), "the answer was cut off"
    _model(monkeypatch, [[6, 7], [0, 2], [len(rows) - 3, len(rows) - 1]])
    summary = results.choose_summary(words, {}, 26.0, ai=True)
    assert "test-model" in summary.reasons[0] and summary.stretches == sorted(summary.stretches)


@pytest.mark.parametrize("pieces", [[], [[0, 0]], [[5, 2], [900, 901]], [[0, 20]]])
def test_a_bad_choice_falls_back_to_the_words(monkeypatch, pieces):
    _model(monkeypatch, pieces)
    out = results.choose_summary(say(TALK), {}, 26.0, ai=True)
    assert "chosen by" not in " ".join(out.reasons) and len(out.stretches) >= 2


# ------------------------------------------------------------------ the kit
def _job(job: Job) -> JobContext:
    return JobContext(job_id=job.id, type=job.type, payload=dict(job.payload), attempt=1, checkpoint={}, resume_value=None, project_id=job.project_id, user_id=None)


def test_the_kit_has_titles_chapters_and_pictures(owner_client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(longvideo, "_known_chapters", lambda _id: [{"start_s": s, "end_s": s + 30, "title": t, "summary": ""} for s, t in ((0.4, "No money at all"), (30.0, "My health"), (50.0, "Family"))])
    project = _video(db, tmp_path, "My talk about money", "640x360", say(TALK), 95.0, 300)
    assert owner_client.get(f"/api/projects/{project.id}").json()["long_kit"] is None
    r = owner_client.post(f"/api/projects/{project.id}/long-kit")
    assert r.status_code == 200, r.text
    assert owner_client.post(f"/api/projects/{project.id}/long-kit").json() == r.json(), "asked twice, made once"
    db.expire_all()
    made = result_jobs.long_kit_job(_job(db.get(Job, uuid.UUID(r.json()["job_id"]))))
    kit = owner_client.get(f"/api/projects/{project.id}").json()["long_kit"]
    assert kit["titles"][0] == "My talk about money" and len(kit["titles"]) >= 3 and all(len(t) <= 100 for t in kit["titles"])
    assert kit["chapters"][0].startswith("0:00 ") and "\n0:00 " in kit["description"] and len(kit["tags"]) >= 3
    assert made["thumbnails"] == len(kit["thumbnails"]) >= 2
    from io import BytesIO

    from PIL import Image

    picture = owner_client.get(kit["thumbnails"][0]["url"])
    assert Image.open(BytesIO(picture.content)).size == (1280, 720) and len(picture.content) < 2_000_000
    old = kit["thumbnails"][0]["url"]
    longvideo.make(project.id)
    assert owner_client.get(old).status_code == 404, "the old pictures are tidied away"
    assert db.query(Analysis).filter_by(source_id=project.source_id, kind="long_kit").count() == 1


# ------------------------------------------------------------------ the texts of parts and of the whole
def test_the_texts_of_a_part_and_of_the_whole(db, monkeypatch):
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
    db.add(source)
    db.flush()
    project = Project(source_id=source.id, title="Talk", request={}, status="ready")
    db.add(project)
    db.flush()
    part = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=0, end_s=60, title="x", features={"result": {"kind": "part", "n": 2, "of": 5}, "adjust": {"label": "Part 2 of 5"}})
    whole = Clip(project_id=project.id, source_id=source.id, rank=2, start_s=0, end_s=600, title="x", features={"result": {"kind": "whole"}})
    db.add_all([part, whole])
    db.flush()
    a, b = OutputPackage(clip_id=part.id, platform="youtube", title="How I lost it all #shorts"), OutputPackage(clip_id=part.id, platform="tiktok", caption="How I lost it all\n\n#money")
    packaging.finish(db, project, part, a)
    packaging.finish(db, project, part, b)
    assert a.title == "How I lost it all (Part 2 of 5) #shorts" and b.caption == "How I lost it all (Part 2 of 5)\n\n#money"
    render = Render(clip_id=whole.id, aspect="16:9", status="done", edit_decisions={"kept_intervals": [[10.0, 100.0], [130.0, 400.0]]})
    db.add(render)
    db.flush()
    from clipforge.editorial import service

    monkeypatch.setattr(service, "load_chapters", lambda _id: [{"start_s": 10, "title": "Start"}, {"start_s": 110, "title": "Cut away"}, {"start_s": 140, "title": "Middle"}, {"start_s": 300, "title": "End"}])
    c = OutputPackage(clip_id=whole.id, platform="youtube", title="My talk #shorts", description="About it.\n\n#Shorts", render_id=render.id)
    packaging.finish(db, project, whole, c)
    assert c.title == "My talk" and c.description.split("\n\n")[-1] == "0:00 Start\n1:40 Middle\n4:20 End" and "#Shorts" not in c.description
    assert get_storage() and Transcript and subprocess


def test_the_intro_has_whole_sentences_and_none_twice():
    from types import SimpleNamespace as Row

    from clipforge.services.longvideo import _intro

    def row(text, **k):
        return Row(text=text, runway=False, cta=False, dangling=False, **k)

    said = _intro([row("Patriarchy, am I right?"), row("Patriarchy, am I right?"), row("We had ten seasons."), row("x" * 300 + " end."), row("y" * 200 + " end.")])
    assert said.startswith("Patriarchy, am I right? We had ten seasons.") and said.endswith("end.") and "y" not in said.split("seasons.")[1]


@pytest.mark.parametrize("said,title", [
    ("Because he's on the radio every morning, and he has all these other shows", "Because he's on the radio every morning"),
    ("We asked a hundred people about it and how they", "We asked a hundred people"),
    ("मैंने अपना पूरा काम एक साल में बिना पैसे के खड़ा किया", "मैंने अपना पूरा काम एक साल में"),
    ("Short enough and whole", "Short enough and whole")])
def test_a_title_ends_where_a_thought_ends(said, title):
    from clipforge.media.metadata import whole_words

    assert whole_words(said) == title
