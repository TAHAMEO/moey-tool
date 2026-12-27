"""0.9.0: captions in another language, music made by the tool, a look per client, adverts, the timeline's pictures and sound."""

from __future__ import annotations

import itertools
import json
import subprocess
import uuid
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from clipforge.db.base import utcnow
from clipforge.db.models import (
    Clip,
    LibraryItem,
    MediaAsset,
    MetricSnapshot,
    OutputPackage,
    Project,
    Publication,
    Render,
    SocialAccount,
    Source,
)
from clipforge.media import adverts as art
from clipforge.media import ffmpeg_tools, music, render, speech
from clipforge.services import adverts, app_settings, brands, packaging, studio
from clipforge.speech import caption_language, narration
from clipforge.storage import get_storage


def say(text: str, start: float = 0.0) -> list[dict]:
    out, t = [], start
    for w in text.split():
        out.append({"text": w, "start": round(t, 2), "end": round(t + 0.28, 2)})
        t += 0.34 + (0.3 if w[-1] in ".?!" else 0)
    return out


def translator(monkeypatch, answer) -> list[str]:
    from clipforge.providers.hub import hub

    asked: list[str] = []

    def complete(spec, messages, model, **_):
        asked.append(messages[0].content)
        lines = [x.split(". ", 1)[1] for x in messages[1].content.splitlines() if x[:1].isdigit() and ". " in x]
        return model(lines=answer(lines)), SimpleNamespace(model="test-model")

    monkeypatch.setattr(hub, "complete_json", complete)
    return asked


# ------------------------------------------------------------------ captions in another language
def test_translated_captions_stay_with_the_voice(monkeypatch):
    asked = translator(monkeypatch, lambda lines: {2: ["Perdí cuarenta mil dólares en un año.", "Nadie me dijo la verdad sobre el negocio de mi padre."]}[len(lines)])
    said = say("I lost forty thousand dollars in one year. Nobody told me the truth.")
    shown, note = caption_language.captions(said, said[-1]["end"] + 2.0, "es", names=["Omar"])
    assert "Spanish" in note and "Omar" in asked[0] and "Spanish" in asked[0]
    second = next(w for w in shown if w["text"] == "Nadie")
    assert second["start"] == pytest.approx(next(w for w in said if w["text"] == "Nobody")["start"], abs=0.02)
    assert all(a["end"] <= b["start"] + 0.011 for a, b in itertools.pairwise(shown)) and shown[-1]["end"] <= said[-1]["end"] + 2.0


def test_an_answer_that_is_no_translation_is_refused(monkeypatch):
    translator(monkeypatch, lambda lines: lines)  # the model just says it again
    with pytest.raises(narration.CantTranslate, match="Hindi"):
        caption_language.captions(say("I lost forty thousand dollars."), 5.0, "hi")
    with pytest.raises(narration.CantTranslate, match="Spanish"):
        caption_language.captions(say("I lost forty thousand dollars."), 5.0, "es")


def test_every_language_has_a_font_with_its_letters():
    words = {"hi": "नमस्ते", "mr": "माझे", "ne": "नेपाली", "ur": "ٹھیک", "ar": "مرحبا", "fa": "گچپژ", "bn": "বাংলা", "pa": "ਪੰਜਾਬੀ", "gu": "ગુજરાતી", "ta": "தமிழ்", "te": "తెలుగు",
             "kn": "ಕನ್ನಡ", "ml": "മലയാളം", "ru": "Привет", "uk": "їжак", "el": "Καλημέρα", "tr": "İşığğ", "pl": "Zażółć", "vi": "Tiếng Việt", "cs": "příště", "ro": "știință", "hu": "őű"}
    assert set(caption_language.SCRIPTS) <= set(words)
    for code, text in words.items():
        assert speech.script_of(text) == caption_language.SCRIPTS.get(code, "latin"), code
        for chosen in ("Anton-Regular.ttf", "LuckiestGuy-Regular.ttf", "BebasNeue-Regular.ttf"):
            file = (speech.font_for(text, chosen) or ("", chosen))[1]
            assert speech._has(file, "".join(c for c in text if c.isalpha())), (code, chosen, file)
    assert speech.font_for("Hello friend", "BebasNeue-Regular.ttf") is None


def test_the_language_is_checked_by_the_app(owner_client):
    from pydantic import ValidationError

    from clipforge.api.routes.projects import ClipAdjust

    assert ClipAdjust(caption_language="ta").caption_language == "ta" and ClipAdjust(caption_language="").caption_language == ""
    with pytest.raises(ValidationError, match="Captions can be in"):
        ClipAdjust(caption_language="xx")
    options = owner_client.get("/api/studio/options").json()
    assert len(options["caption_languages"]) >= 30 and {m["key"] for m in options["moods"]} == set(music.MOODS)


# ------------------------------------------------------------------ music
@pytest.mark.parametrize("mood", list(music.MOODS))
def test_each_mood_is_music_of_the_right_length(mood):
    for seconds in (5.0, 21.3):
        a = music.compose(mood, seconds, 3)
        assert a.shape == (int(seconds * music.RATE), 2) and np.abs(a).max() < 1.0 and np.isfinite(a).all()
        assert 0.08 < np.sqrt((a ** 2).mean()) < 0.25 and np.abs(a[-200:]).max() < 0.02, "it is loud enough and ends quietly"
    assert np.array_equal(music.compose(mood, 6.0, 3), music.compose(mood, 6.0, 3)) and not np.array_equal(music.compose(mood, 6.0, 3), music.compose(mood, 6.0, 4))


def test_the_mood_follows_the_words():
    assert music.mood_for("The police never found who killed him, it is still a secret") == "tense"
    assert music.mood_for("मैंने बहुत मेहनत की और मेरा सपना पूरा हुआ") == "inspiring"
    assert music.mood_for("well here is a thing") == "calm" and music.mood_for("well here is a thing", pace=3.6) == "lofi"


def test_a_mood_can_be_listened_to(owner_client):
    r = owner_client.get("/api/music/lofi")
    assert r.status_code == 200 and r.content[:4] == b"RIFF" and len(r.content) > 1_000_000
    assert owner_client.get("/api/music/nothing").status_code == 404


# ------------------------------------------------------------------ files for the rest
def _library(db, tmp_path, kind: str, *, video: bool = False, size=(900, 300)) -> LibraryItem:
    ext = ".mp4" if video else ".png"
    path = get_storage().path_for_write(f"library/{kind}/{uuid.uuid4().hex}{ext}")
    if video:
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x00FF00:s=640x360:r=25:d=2", "-pix_fmt", "yuv420p", str(path)], check=True)
    else:
        Image.new("RGB", size, (255, 0, 0)).save(path)
    asset = MediaAsset(kind="library", storage_key=str(path.relative_to(get_storage().local_path("library").parent)), mime="image/png", size_bytes=path.stat().st_size)
    db.add(asset)
    db.flush()
    item = LibraryItem(kind=kind, title="Shoes", asset_id=asset.id, rights_confirmed=True)
    db.add(item)
    db.commit()
    return item


def _clip(db, *, request=None, adjust=None, features=None) -> tuple[Project, Clip]:
    source = Source(platform="youtube", source_type="video", external_id=uuid.uuid4().hex[:11], normalized_url="https://www.youtube.com/watch?v=abcdefghijk", access_detail={"owned": True})
    db.add(source)
    db.flush()
    project = Project(source_id=source.id, title="Talk", request={"platforms": ["youtube"], **(request or {})}, status="ready")
    db.add(project)
    db.flush()
    clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=0, end_s=8, title="How I lost it all", transcript_text="words", features={**(features or {}), **({"adjust": adjust} if adjust else {})})
    db.add(clip)
    db.commit()
    return project, clip


# ------------------------------------------------------------------ a client's look
def _kit(db, **more):
    kit = {"id": "omar-gym", "name": "Omar Gym", "accent_color": "#00FF88", "caption_font": "bangers", "music": "energetic", "post_ending": "Join: omargym.example #gym", "names": ["Omar"], **more}
    app_settings.update_section(db, "brand", {"kits": [kit], "accent_color": "#FFD400"})
    db.commit()
    return kit


def test_a_client_has_its_own_look_and_accounts(db):
    mine = SocialAccount(platform="youtube", external_account_id="mine", display_name="Mine", meta={"default": True})
    his = SocialAccount(platform="youtube", external_account_id="his", display_name="Omar")
    db.add_all([mine, his])
    db.flush()
    _kit(db, accounts={"youtube": str(his.id)})
    project, clip = _clip(db, request={"brand": "omar-gym"})
    kit = brands.of(db, project, clip)
    assert brands.look(db, kit).accent_color == "#00FF88" and brands.look(db, kit).channel_name == "Omar Gym" and "Omar" in brands.names(db, kit)
    assert brands.clip_settings(kit) == {"caption_font": "bangers", "music": "energetic"}
    from clipforge.publishing.service import account_for

    package = OutputPackage(clip_id=clip.id, platform="youtube", title="How I lost it all", description="Text")
    tiktok = OutputPackage(clip_id=clip.id, platform="tiktok", caption="Text")
    db.add_all([package, tiktok, SocialAccount(platform="tiktok", external_account_id="t", display_name="My TikTok", meta={"default": True})])
    db.flush()
    assert account_for(db, package).id == his.id
    assert account_for(db, tiktok) is None, "never on somebody else's account"
    packaging.finish(db, project, clip, package)
    packaging.finish(db, project, clip, package)
    assert package.description.count("omargym.example") == 1 and package.description.count("youtube.com/watch") == 1 and package.account_id == his.id
    clip.features = {"adjust": {"brand": "none"}}
    assert brands.of(db, project, clip) is None and account_for(db, OutputPackage(clip_id=clip.id, platform="tiktok")).display_name == "My TikTok"


def test_parts_say_which_part_they_are():
    assert packaging.part_title("How I lost it all #shorts", "Part 2 of 5") == "How I lost it all (Part 2 of 5) #shorts"
    long = packaging.part_title("word " * 30 + "#shorts", "Part 12 of 40")
    assert len(long) <= 100 and long.endswith("(Part 12 of 40) #shorts") and "…" in long
    assert packaging.part_title("Money, part 2 of 5", "Part 2 of 5") == "Money, part 2 of 5"


# ------------------------------------------------------------------ adverts
def test_an_advert_is_in_the_picture_when_and_where_it_should_be(db, tmp_path):
    banner, film = _library(db, tmp_path, "advert"), _library(db, tmp_path, "advert", video=True)
    wanted, gone = adverts.resolve(db, [{"item_id": str(banner.id), "at": 1.0, "seconds": 1.5, "place": "banner", "note": "Ad"}, {"item_id": str(film.id), "at": 3.5, "seconds": 1.5, "place": "full", "note": "Paid promotion"},
                                        {"item_id": str(uuid.uuid4()), "at": 1, "seconds": 2}])
    assert len(wanted) == 2 and len(gone) == 1
    src = tmp_path / "in.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x202080:s=640x360:r=25:d=6", "-f", "lavfi", "-i", "sine=frequency=300:d=6", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src)], check=True)
    plan = render.EditPlan(clip_start=0.0, clip_end=6.0, keep=[(0.0, 6.0)], aspect="9:16", burn_captions=False, fps=25.0)
    plan.adverts = wanted
    made = render.render(src, plan, say("one two three four five six seven eight nine ten"), tmp_path / "out.mp4", tmp_path / "w", has_video=True, has_audio=True)
    assert [(a["at"], a["place"], a["note"]) for a in made["adverts"]] == [(1.0, "banner", "Ad"), (3.5, "full", "Paid promotion")]

    def colour(t: float, x: float, y: float) -> tuple[int, int, int]:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(tmp_path / "out.mp4"), "-frames:v", "1", "-vf", f"crop=8:8:{int(1080 * x)}:{int(1920 * y)},scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             check=True, capture_output=True).stdout
        return tuple(raw[:3])

    red, before, after = colour(1.8, 0.5, 0.12), colour(0.5, 0.5, 0.12), colour(2.8, 0.5, 0.12)
    assert red[0] > 200 and red[2] < 60 and before[0] < 90 and after[0] < 90
    assert colour(1.8, 0.5, 0.5)[0] < 90, "only at the top"
    full = colour(4.2, 0.5, 0.6)
    assert full[1] > 180 and full[0] < 80 and colour(5.4, 0.5, 0.6)[1] < 120


def test_two_adverts_never_lie_on_each_other(tmp_path):
    file = tmp_path / "a.png"
    Image.new("RGBA", (400, 400), (0, 0, 0, 0)).save(file)
    ads = art.place([{"path": str(file), "picture": True, "at": a, "seconds": 5, "place": "badge", "note": "Ad"} for a in (2.0, 3.0, 40.0)], aspect="9:16", width=1080, height=1920, total=20.0, workspace=tmp_path)
    assert all(b.at >= a.at + a.seconds for a, b in itertools.pairwise(ads)) and all(a.at + a.seconds <= 20.01 for a in ads)
    assert all(a.left + a.size[0] <= 1080 and a.top >= 0 for a in ads)


def test_who_paid_is_told_and_the_list_shows_where_it_ran(owner_client, db, tmp_path, monkeypatch):
    item = _library(db, tmp_path, "advert")
    project, clip = _clip(db, adjust={"adverts": [{"item_id": str(item.id), "at": 3, "seconds": 5, "place": "banner"}]})
    assert adverts.paid(clip, project) and not adverts.paid(_clip(db)[1])
    package = OutputPackage(clip_id=clip.id, platform="youtube", title="x", description="Text")
    db.add(package)
    db.flush()
    packaging.finish(db, project, clip, package)
    assert "#ad" in package.description
    post = Publication(package_id=package.id, platform="youtube", idempotency_key=uuid.uuid4().hex, status="published", external_url="https://youtube.com/shorts/x", published_at=utcnow())
    db.add(post)
    db.flush()
    db.add(MetricSnapshot(publication_id=post.id, platform="youtube", metrics={"views": 1234}, source="test"))
    db.commit()
    row = next(r for r in owner_client.get("/api/adverts").json() if r["item_id"] == str(item.id))
    assert row["views"] == 1234 and row["posts"] == 1 and row["clips"][0]["posts"][0]["url"].endswith("/x")
    from clipforge.platforms import youtube

    sent = {}
    monkeypatch.setattr(youtube, "request", lambda *a, **k: sent.update(k) or SimpleNamespace(status_code=200, headers={"location": "https://up"}))
    youtube.start_upload(youtube.Auth(access_token="t"), 10, {}, {}, paid=True)
    assert "paidProductPlacementDetails" in sent["params"]["part"] and json.loads(sent["content"])["paidProductPlacementDetails"]["hasPaidProductPlacement"] is True
    youtube.start_upload(youtube.Auth(access_token="t"), 10, {}, {})
    assert sent["params"]["part"] == "snippet,status"


# ------------------------------------------------------------------ the timeline
def test_the_timeline_gets_pictures_and_sound(owner_client, db):
    project, _ = _clip(db)
    base = f"sources/{project.source_id}"
    path = get_storage().path_for_write(f"{base}/proxy.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=12", "-f", "lavfi", "-i", "aevalsrc='if(lt(t,6),0.02,0.7)*sin(2*PI*300*t)':d=12", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(get_storage().path_for_write(f"{base}/asr.wav"))], check=True)
    r = owner_client.get(f"/api/projects/{project.id}/strip?start=0&end=12&count=12")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    from io import BytesIO

    img = Image.open(BytesIO(r.content)).convert("RGB")
    assert img.height == studio.STRIP_H and img.width == 12 * round(studio.STRIP_H * 320 / 180 / 2) * 2
    last = img.crop((img.width - 120, 20, img.width - 20, 80)).getextrema()
    assert max(b - a for a, b in last) > 40, "the last picture is there too"
    peaks = owner_client.get(f"/api/projects/{project.id}/peaks?start=0&end=12&count=100").json()["peaks"]
    assert len(peaks) == 100 and max(peaks[5:45]) < 25 and min(peaks[55:95]) > 80
    assert owner_client.get(f"/api/projects/{project.id}/strip?start=5&end=5").status_code == 400
    assert owner_client.get(f"/api/projects/{uuid.uuid4()}/peaks?end=5").status_code == 404
    assert owner_client.get(f"/api/projects/{project.id}/strip?end=5&source_id={uuid.uuid4()}").status_code == 404
    assert ffmpeg_tools.probe(path).width == 320 and db.get(Render, uuid.uuid4()) is None


@pytest.mark.parametrize(("font", "file", "text"), [("Noto Sans Tamil", "NotoSansTamil-Bold.ttf", "யாரும் எனக்கு உண்மையைச் சொல்லவில்லை நாற்பதாயிரம் டாலர்களை இழந்தேன்"),
                                                    ("Noto Sans Malayalam", "NotoSansMalayalam-Bold.ttf", "ആരും എന്നോട് സത്യം പറഞ്ഞില്ലായിരുന്നു സുഹൃത്തുക്കളേ"),
                                                    ("Montserrat", "Montserrat-ExtraBold.ttf", "Достопримечательности переосвидетельствование сегодня")])
def test_wide_letters_stay_inside_the_picture(font, file, text):
    import dataclasses
    import re

    from clipforge.vendor.autoclip import captions as vcaptions
    from clipforge.vendor.autoclip.transcript import Word

    style = dataclasses.replace(vcaptions.get_style("bold_pop"), font=font, font_file=file, all_caps=False)
    words = [Word(text=t, start=i * 0.5, end=i * 0.5 + 0.45) for i, t in enumerate(text.split())]
    subs = vcaptions.build_ass(words, style, width=1080, height=1920)
    for event in subs.events:
        plain = re.sub(r"\{[^}]*\}", "", event.text).replace("\\N", " ")
        longest = max(plain.split(), key=len)
        assert vcaptions._text_width(longest, style, subs.styles[event.style].fontsize) * 1.18 < 1080 * 0.97, plain


def test_a_whole_video_is_given_to_a_client(owner_client, db):
    from clipforge.db.models import Clip, Project, Source
    from clipforge.services import app_settings, brands

    app_settings.update_section(db, "brand", {"kits": [{"id": "nova", "name": "Nova Coffee"}, {"id": "nova-tea", "name": "Nova Coffee and Tea"}]})
    source = Source(platform="upload", source_type="file", external_id="client-video")
    db.add(source)
    db.flush()
    project = Project(source_id=source.id, title="Talk", request={"platforms": ["youtube"]}, status="ready")
    db.add(project)
    db.flush()
    clip = Clip(project_id=project.id, source_id=source.id, start_s=0, end_s=10)
    db.add(clip)
    db.commit()
    assert owner_client.patch(f"/api/projects/{project.id}", json={"brand": "nobody"}).status_code == 422
    assert owner_client.patch(f"/api/projects/{project.id}", json={"brand": "nova"}).json() == {"ok": True, "remaking": 0}
    db.expire_all()
    assert brands.of(db, project, clip).name == "Nova Coffee" and project.request["platforms"] == ["youtube"]
    assert owner_client.patch(f"/api/projects/{project.id}", json={"brand": "nova", "remake": True}).status_code == 409  # its video is gone: said, not hung
    assert owner_client.patch(f"/api/projects/{project.id}", json={"brand": None}).status_code == 200
    db.expire_all()
    assert brands.of(db, project, clip) is None
    assert brands.said_in(db, "make 5 clips for Nova Coffee, please").id == "nova"
    assert brands.said_in(db, "make 5 clips for nova coffee and tea").id == "nova-tea"
    assert brands.said_in(db, "make 5 clips about innova coffee") is None


def test_strips_made_at_the_same_moment_do_not_break_each_other(tmp_path, monkeypatch):
    """Found on Windows: one request tidied up while another renamed its new picture, and the page got an error."""
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path
    from types import SimpleNamespace

    from clipforge.media import ffmpeg_tools
    from clipforge.services import studio

    video = tmp_path / "proxy.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(studio, "_file", lambda *_a: video)
    monkeypatch.setattr(studio, "get_storage", lambda: SimpleNamespace(path_for_write=lambda key: (tmp_path / Path(key).name)))
    monkeypatch.setattr(ffmpeg_tools, "probe", lambda _p: SimpleNamespace(width=160, height=90, duration_s=1000.0))
    monkeypatch.setattr(studio.subprocess, "run", lambda cmd, **_k: Path(cmd[-1]).write_bytes(b"jpg"))
    with ThreadPoolExecutor(12) as pool:
        made = list(pool.map(lambda i: studio.strip("s", float(i % 150), 200.0 + i % 150, 5), range(900)))
    assert all(made), "every request gets its picture"
    assert not list(tmp_path.glob("*.part-*"))
    import os
    for p in tmp_path.glob("*.jpg"):
        os.utime(p, (1.0, 1.0))
    new = studio.strip("s", 500.0, 600.0, 5)
    assert new.exists() and len(list(tmp_path.glob("*.jpg"))) == 40, "old ones go, the newest stay"


def test_a_strip_that_is_being_shown_is_not_made_again_over_it(tmp_path, monkeypatch):
    """Windows doesn't replace a file somebody reads: the one that is there is just as good."""
    from pathlib import Path
    from types import SimpleNamespace

    from clipforge.media import ffmpeg_tools
    from clipforge.services import studio

    out = tmp_path / "0.0-10.0-5.jpg"
    monkeypatch.setattr(studio, "_file", lambda *_a: tmp_path / "proxy.mp4")
    monkeypatch.setattr(studio, "get_storage", lambda: SimpleNamespace(path_for_write=lambda _k: out))
    monkeypatch.setattr(ffmpeg_tools, "probe", lambda _p: SimpleNamespace(width=160, height=90, duration_s=100.0))

    def other_was_first(cmd, **_k):
        Path(cmd[-1]).write_bytes(b"jpg")
        out.write_bytes(b"jpg")

    def held(self, _target):
        raise PermissionError("in use")
    monkeypatch.setattr(studio.subprocess, "run", other_was_first)
    monkeypatch.setattr(Path, "replace", held)
    assert studio.strip("s", 0.0, 10.0, 5) == out and not list(tmp_path.glob("*.part-*"))
