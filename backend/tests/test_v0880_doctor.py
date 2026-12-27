"""0.8.8, Clip Doctor: which Shorts are stuck, where people left, why, the new cut, and old against new.
YouTube is the local fake of its documented API (contract tests): no proof that a real channel answers the same."""

from __future__ import annotations

import json
import math
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from clipforge.brain import companion
from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import (
    Checkup,
    Clip,
    Job,
    MediaAsset,
    OutputPackage,
    Project,
    Publication,
    Render,
    Source,
    Transcript,
)
from clipforge.doctor import curve as cv
from clipforge.doctor import diagnose as dx
from clipforge.doctor import service
from clipforge.services import app_settings
from clipforge.storage import get_storage
from tests.conftest import connect

TALK = ("Hey guys welcome back to my channel. So um basically today I was thinking about something. When I started my company I had no money at all. "
        "The biggest mistake I made was hiring my friends. I lost forty thousand dollars in one year. Because nobody told me the truth about the business. "
        "So hire people who disagree with you. That is why my second company worked.")


def spoken(text: str, start: float = 0.0, pace: float = 2.8) -> list[dict]:
    """Words with times, as speech recognition gives them; "<1.5>" is a silence."""
    out, t = [], start
    for w in text.split():
        if w.startswith("<"):
            t += float(w[1:-1])
            continue
        out.append({"text": w, "start": round(t, 3), "end": round(t + 0.9 / pace, 3)})
        t += 1 / pace + (0.25 if w[-1] in ".?!।؟۔" else 0)
    return out


def report(seconds: float, drops: list[tuple[float, float, float]], bumps: list[tuple[float, float, float]] = ()) -> list[list]:
    """100 points like YouTube's; (from, to, share of the people who left)."""
    rows = []
    for k in range(1, 101):
        t = k / 100 * seconds
        v = 1.15 * math.exp(-0.012 * t)
        for a, b, lost in drops:
            v *= 1 - lost * min(1.0, max(0.0, (t - a) / (b - a)))
        for a, b, more in bumps:
            v *= 1 + more * (a <= t <= b)
        rows.append([k / 100, round(v, 4), 0.5])
    return rows


def look(text: str, drops=(), bumps=(), *, graph=True, seconds=None):
    words = spoken(text)
    length = words[-1]["end"] + 0.3
    found = dx.look(dx.on_clip(words, [(0.0, length)]), report(length, list(drops), list(bumps)) if graph else None, length, seconds=seconds)
    return found, dx.repair(found)


# ------------------------------------------------------------------ the curve
def test_a_curve_is_read_as_seconds_and_shares_of_those_who_began():
    c = cv.clean(report(20, [(5, 6, 0.3)]), 20)
    assert c[0] == (0.0, 1.0) and c[-1][0] == 20
    assert cv.at(c, 4.8) > 0.93 and cv.at(c, 6.4) < 0.68
    assert cv.clean([[0.1, 1.0]], 20) == [] and cv.clean(report(20, []), 0) == [] and cv.clean([], 20) == []


def test_leaks_are_found_where_they_are_and_nowhere_else():
    for start, lost in ((5.0, 0.25), (9.0, 0.15), (14.0, 0.4)):
        leaks = cv.leaks(cv.clean(report(25, [(start, start + 1.5, lost)]), 25))
        assert len(leaks) == 1, (start, leaks)
        assert start - 0.4 <= leaks[0].start and leaks[0].end <= start + 2.0 and abs(leaks[0].lost - lost) < 0.08
    assert cv.leaks(cv.clean(report(25, []), 25)) == []  # an ordinary clip: people drip away, no leak
    assert cv.leaks(cv.clean(report(25, [(23.8, 25, 0.5)]), 25)) == []  # at the end everybody goes
    assert cv.leaks([]) == []


def test_people_who_jumped_back_are_not_people_who_left():
    assert cv.leaks(cv.clean(report(25, [], [(8, 9.5, 0.25)]), 25)) == []


# ------------------------------------------------------------------ why
def test_a_hello_at_the_start_goes_and_the_strongest_line_opens():
    found, cure = look(TALK, [(1.0, 3.2, 0.35), (5.2, 6.4, 0.18)])
    assert found.basis == "viewers" and found.verdict == "cut" and found.still_at_3s < cv.OPENING_OK
    assert [x["why"] for x in found.leaks] == ["hello", "filler"] and "hello" in found.leaks[0]["en"].lower()
    assert cure.order[0] == 4 and 0 not in cure.order and 1 not in cure.order and cure.after_s < cure.before_s
    assert [c["do"] for c in cure.changes] == ["cut", "cut", "first"]


@pytest.mark.parametrize(("text", "opening"), [
    (("नमस्ते दोस्तों, मेरे चैनल में आपका स्वागत है। आज हम बात करेंगे पैसे बचाने के बारे में। मैंने अपनी पहली नौकरी में कुछ भी नहीं बचाया था। सबसे बड़ी गलती ये है कि लोग खर्च के बाद बचाते हैं। "
     "पहले बचाओ, फिर खर्च करो। एक साल में मैंने दो लाख रुपये बचा लिए।"), 3),
    ("السلام علیکم دوستو، میرے چینل میں خوش آمدید۔ آج ہم بات کریں گے کرکٹ کے بارے میں۔ سب سے بڑی غلطی یہ ہے کہ لوگ گیند کو دیکھتے نہیں۔ جب گیند آئے تو سر نیچے رکھو۔ پھر بلا سیدھا چلاؤ۔", 2),
    (("Hello dosto mera naam Ali hai aur aaj ki video mein hum baat karenge. Agar tum raat ko phone dekhte ho to ye suno. Neend ki sabse badi dushman neeli roshni hai. "
     "Sone se ek ghanta pehle phone band kar do. Mujhe pehle hafte mein hi farq dikh gaya."), 1),
])
def test_it_understands_hindi_urdu_and_hinglish(text, opening):
    found, cure = look(text, [(1.0, 3.6, 0.42)])
    assert found.leaks[0]["why"] == "hello" and cure.order[0] == opening and 0 not in cure.order
    assert found.leaks[0]["hi"].strip()


def test_each_reason_is_named():
    ad, cure = look("Why do most diets fail after two weeks? Your body thinks it is starving and it slows everything down. Please like and subscribe and hit the bell for more. "
                    "The trick is to eat more protein in the morning. I did this for ninety days and lost twelve kilos. Nobody believed me until they saw the photos.", [(8.6, 11.0, 0.3)])
    assert ad.leaks[0]["why"] == "ask" and cure.order == [0, 1, 3, 4, 5]
    again, cure = look("Coffee does not give you energy at all. It only hides how tired you really are. Your brain collects a chemical called adenosine all day long. "
                       "So coffee does not give you any energy at all. Drink water first and wait one hour. Then the crash in the afternoon goes away.", [(11.8, 13.8, 0.2)])
    assert again.leaks[0]["why"] == "repeat" and 3 not in cure.order
    quiet, cure = look("This knife costs three dollars and it beats the expensive one. Look at how it cuts the tomato. <1.6> And now the same with a piece of bread. "
                       "The secret is the angle of the blade. You can do it at home with a stone.", [(6.3, 8.2, 0.22)])
    assert quiet.leaks[0]["why"] == "pause" and cure.after_s < cure.before_s - 1.0  # the silence is gone, every word is still there
    assert cure.order == [0, 1, 2, 3, 4]
    done, cure = look("I tested five phones for a month in the rain. Only one of them survived every single test. The secret is a cheap rubber ring inside the port. "
                      "That's why it never let any water in. Um so yeah I also have some other videos about it. And I talk about many different things there too sometimes. "
                      "So maybe look at those when you have the time.", [(13.6, 15.5, 0.4)])
    assert done.leaks[0]["why"] == "done" and cure.order == [0, 1, 2, 3]
    swiped, cure = look("Do you want to know why your plants keep dying? Most people water them every single day. The roots cannot breathe and they rot. "
                        "Put your finger in the soil first. If it is dry then give water.", [(0.2, 1.4, 0.28)])
    assert swiped.leaks[0]["why"] == "swipe" and cure.order == [0, 1, 2, 3, 4]  # the words are fine: nothing is cut for the sake of it


def test_when_people_stayed_it_says_the_cut_is_not_the_problem():
    found, cure = look(TALK[TALK.index("The biggest"):])
    assert found.verdict == "keep" and not found.leaks and not cure.changes and cure.order == [0, 1, 2, 3, 4]


def test_without_numbers_it_says_so_and_reads_only_the_words():
    found, _ = look(TALK, graph=False)
    assert found.basis == "words" and found.still_at_3s is None and {x["why"] for x in found.leaks} >= {"hello"} and all(x["lost"] == 0 for x in found.leaks)
    told, cure = look("I went to the market yesterday to buy some fruit. The man there told me something very strange. Never buy a mango that has no smell at all. "
                      "It means it was picked too early from the tree.", graph=False, seconds=[3])
    assert told.basis == "you" and told.leaks[0]["at"] == 3 and cure.order[0] == 2


def test_a_line_people_came_back_to_is_never_cut():
    text = "Look at this old clock. It was made in Paris a long time ago. Um so yeah basically it is what it is. You can hear it from the street."
    plain, _ = look(text)
    k = next(x for x in plain.lines if "filler" in x["flags"])
    loved, cure = look(text, [(k["end"], k["end"] + 0.8, 0.2)], [(k["start"] + 0.2, k["end"], 0.4)])
    assert loved.lines[k["i"]]["loved"] and k["i"] in cure.order


def test_the_new_cut_never_gets_too_short_and_cuts_between_words():
    found, cure = look("Hi. Um yeah. Please subscribe. Okay so. Look here.", [(0.4, 1.6, 0.4)])
    assert sum(x["end"] - x["start"] for x in found.lines if x["i"] in cure.order) >= 0.5 * sum(x["end"] - x["start"] for x in found.lines)
    words = spoken(TALK)
    found, cure = look(TALK, [(1.0, 3.2, 0.35), (5.2, 6.4, 0.18)])
    for a, b in dx.pieces([dx.Line(**x) for x in found.lines], cure.order):
        assert not any(w["start"] + 0.01 < t < w["end"] - 0.01 for w in words for t in (a, b)), (a, b)


def test_words_follow_the_posted_cut_not_the_source():
    words = spoken("one two three four five six seven eight", pace=1.0)
    on = dx.on_clip(words, [(4.0, 6.0), (0.0, 2.0)])
    assert [w["text"] for w in on] == ["five", "six", "one", "two"] and on[2]["start"] == 2.0 and on[2]["a"] == 0.0


# ------------------------------------------------------------------ the channel (contract tests)
def _short(fake, video_id: str, title: str, *, views: float, days: float, seconds: int = 26, size=(405, 720), privacy="public") -> None:
    item = {"id": video_id, "snippet": {"title": title, "channelId": fake.channel_id, "publishedAt": (utcnow() - timedelta(days=days)).isoformat().replace("+00:00", "Z"),
                                        "liveBroadcastContent": "none", "thumbnails": {"medium": {"url": f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"}}},
            "contentDetails": {"duration": f"PT{seconds}S"}, "status": {"privacyStatus": privacy}, "statistics": {"viewCount": str(int(views)), "likeCount": "3"},
            "player": {"embedWidth": size[0], "embedHeight": size[1]}}
    fake.videos[video_id] = item
    fake.channel_uploads.append(item)


def _channel(fake):
    connect("youtube", fake.channel_id)
    for n, views in enumerate((5200, 4800, 6100, 5000, 7400)):
        _short(fake, f"good{n}", f"Good one {n}", views=views, days=30 + n)
    _short(fake, "stuck1", "The mistake that cost me 40,000", views=212, days=12)
    _short(fake, "fresh1", "Posted yesterday", views=20, days=1)
    _short(fake, "long1", "A whole podcast", views=40, days=20, seconds=1900)
    _short(fake, "wide1", "A trailer", views=40, days=20, size=(1280, 720))
    _short(fake, "hidden1", "Private one", views=0, days=20, privacy="private")
    fake.retention_curves["stuck1"] = report(26, [(1.0, 3.2, 0.35), (5.2, 6.4, 0.18)])


@pytest.mark.contract
def test_the_daily_look_finds_only_the_stuck_shorts(platforms, db):
    _channel(platforms)
    result = service.scan(db)
    assert (result["stuck"], result["new"], result["graphs"], result["usual_views"]) == (1, 1, 1, 5100.0)
    row = db.execute(select(Checkup)).scalar_one()
    assert row.external_id == "stuck1" and row.numbers["views"] == 212 and row.numbers["usual_views"] == 5100 and len(row.curve) == 100 and row.state == "found"
    seen = service.view(db, row, full=True)
    assert seen["has_graph"] and 0.5 < seen["leaks"][0]["start"] < 3 and "why" not in seen["leaks"][0]  # where, but not yet why: nobody listened
    again = service.scan(db)  # the next day: the same one, once
    assert again["new"] == 0 and again["graphs"] == 0 and db.execute(select(Checkup)).scalars().all() == [row]
    platforms.videos["stuck1"]["statistics"]["viewCount"] = "9000"
    service.scan(db)
    assert row.numbers["stuck"] is False and row.numbers["views"] == 9000


@pytest.mark.contract
def test_a_small_channel_is_measured_by_itself(platforms, db):
    connect("youtube", platforms.channel_id)
    for n, views in enumerate((90, 110, 100, 400, 30)):
        _short(platforms, f"s{n}", f"Short {n}", views=views, days=10 + n)
    service.scan(db)
    assert {r.external_id for r in db.execute(select(Checkup)).scalars()} == {"s0", "s1", "s2", "s4"}  # 400 is far above the usual 100


@pytest.mark.contract
def test_too_few_views_for_a_graph_is_said(platforms, db):
    _channel(platforms)
    platforms.retention_curves.clear()
    service.scan(db)
    row = db.execute(select(Checkup)).scalar_one()
    assert row.numbers["graph_problem"] == "none" and not service.view(db, row)["has_graph"]


def test_the_assistant_tells_only_about_new_ones(db):
    db.add(Job(type="doctor.scan", status="completed", result={"new": 2}, payload={}))
    db.add(Job(type="doctor.scan", status="completed", result={"new": 0}, payload={}))
    db.flush()
    news = [n for n in companion.news(db, utcnow() - timedelta(minutes=5)) if n["href"] == "/doctor"]
    assert len(news) == 1 and news[0]["text"].startswith("2 of your Shorts got stuck")
    app_settings.update_section(db, "doctor", {"tell_me": False})
    assert not [n for n in companion.news(db, utcnow() - timedelta(minutes=5)) if n["href"] == "/doctor"]


# ------------------------------------------------------------------ one made here
def _store(key: str, data: bytes) -> None:
    get_storage().path_for_write(key).write_bytes(data)


def _made_here(db, video_id="stuck1", *, stored=True) -> tuple[Clip, OutputPackage]:
    """A Short cut from the middle of a longer video, posted as ``video_id``."""
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex, media_status="available")
    db.add(source)
    db.flush()
    words = spoken("This part before is not in the Short. " + TALK + " And this comes after it.")
    _store(f"sources/{source.id}/words.json", json.dumps({"words": words}).encode())
    db.add(Transcript(source_id=source.id, origin="asr", engine="test", status="completed", word_level=True, language="en", storage_key=f"sources/{source.id}/words.json"))
    if stored:
        _store(f"sources/{source.id}/mez.mp4", b"video")
        db.add(MediaAsset(kind="mezzanine", storage_key=f"sources/{source.id}/mez.mp4", source_id=source.id, mime="video/mp4", size_bytes=5, width=1920, duration_s=60.0))
    first = next(w["start"] for w in words if w["text"] == "Hey")
    last = next(w["end"] for w in words if w["text"] == "worked.")
    project = Project(source_id=source.id, title="Business talk", request={"platforms": ["youtube", "instagram"]}, status="published")
    db.add(project)
    db.flush()
    clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=first, end_s=last, title="The mistake", hook="Hey guys", transcript_text=TALK, status="rendered",
                features={"adjust": {"caption_style": "karaoke"}}, scores={}, total_score=0.5)
    db.add(clip)
    db.flush()
    render = Render(clip_id=clip.id, aspect="9:16", status="done", captions_burned=True, edit_decisions={"kept_intervals": [[first, last]]})
    db.add(render)
    db.flush()
    package = OutputPackage(clip_id=clip.id, render_id=render.id, platform="youtube", title="The mistake that cost me 40,000 #shorts", status="published")
    db.add(package)
    db.flush()
    db.add(Publication(package_id=package.id, platform="youtube", idempotency_key=uuid.uuid4().hex, status="published", external_id=video_id,
                       published_at=utcnow() - timedelta(days=12), external_url=f"https://www.youtube.com/shorts/{video_id}"))
    db.commit()  # the words are read in a session of their own
    return clip, package


@pytest.mark.contract
def test_a_short_made_here_is_read_at_once_and_cut_again_from_its_source(platforms, db):
    _channel(platforms)
    old, _ = _made_here(db)
    service.scan(db)
    row = db.execute(select(Checkup)).scalar_one()
    assert row.state == "read" and row.clip_id == old.id and row.finding["leaks"][0]["why"] == "hello"
    new, job = service.make(db, row)
    assert new.id != old.id and new.project_id == old.project_id and job.type == "media.render" and job.payload["options"]["burn_captions"] is True
    assert new.features["adjust"] == {"caption_style": "karaoke"} and not new.features.get("as_it_is") and new.features["platforms"] == ["youtube"]
    text = " ".join(s["text"] for s in new.editorial["segments"])
    assert text.startswith("I lost forty thousand") and "welcome back" not in text and "This part before" not in text
    assert old.status == "rendered" and old.editorial == {} or old.editorial is None  # the old one is as it was
    assert not any(p.clip_id == new.id for p in db.execute(select(OutputPackage)).scalars())  # and nothing is posted
    same, _ = service.make(db, row, order=[3, 4, 5])  # the owner's own choice of lines: the same new clip, changed
    assert same.id == new.id and row.cure["by_hand"] and " ".join(s["text"] for s in same.editorial["segments"]).startswith("The biggest mistake")
    for bad in ([], [99], [-1]):
        with pytest.raises(service.DoctorError):
            service.make(db, row, order=bad)


def test_people_left_but_the_words_are_fine_then_no_better_cut_is_claimed():
    from types import SimpleNamespace

    words = spoken("Everybody told me art is not a real job, so I posted one picture every day. After ninety days, my phone did not stop. Start today, even if it is ugly.")
    length = words[-1]["end"] + 0.3
    row = SimpleNamespace(curve=report(length, [(0.1, 1.4, 0.34)]), duration_s=length, seconds=[])
    service._settle(row, dx.on_clip(words, [(0.0, length)]))
    assert row.finding["leaks"] and row.cure["changes"] == [] and row.finding["verdict"] == "same"


def test_a_short_whose_source_is_gone_is_fetched_instead(platforms, db):
    _made_here(db, stored=False)
    row = service.add(db, url="https://youtube.com/shorts/stuck1aaaaa")
    row.external_id = "stuck1"
    assert service.home(db, row) is None
    job = service.read(db, row)
    project = db.get(Project, row.project_id)
    assert job.type == "workflow.video" and project.request["doctor"] == str(row.id) and row.state == "reading"
    assert service.read(db, row).id == job.id  # pressed twice: once


@pytest.mark.contract
def test_old_and_new_are_compared_over_the_same_first_days(platforms, db):
    _channel(platforms)
    _made_here(db)
    service.scan(db)
    row = db.execute(select(Checkup)).scalar_one()
    assert service.compare(db, row) is None
    new, _ = service.make(db, row)
    package = OutputPackage(clip_id=new.id, platform="youtube", title="x", status="published")
    db.add(package)
    db.flush()
    now = datetime(2026, 12, 20, 12, tzinfo=UTC)
    row.posted_at = datetime(2026, 11, 1, 9, tzinfo=UTC)
    db.add(Publication(package_id=package.id, platform="youtube", idempotency_key="n", status="published", external_id="newone", published_at=datetime(2026, 12, 13, 9, tzinfo=UTC)))
    db.flush()
    early = service.compare(db, row, now=datetime(2026, 12, 15, tzinfo=UTC))
    assert early["state"] == "early" and early["ready_on"] == "2026-12-17"
    platforms.views_by_day["stuck1"] = {"2026-11-01": 80, "2026-11-02": 60, "2026-11-03": 20, "2026-11-20": 900}  # the last one is long after
    platforms.views_by_day["newone"] = {"2026-12-13": 300, "2026-12-14": 200, "2026-12-16": 120, "2026-12-19": 999}  # 19 December isn't counted yet
    platforms.analytics_rows["stuck1"], platforms.analytics_rows["newone"] = [41.0], [68.5]
    done = service.compare(db, row, now=now)
    assert done["state"] == "done" and done["days"] == 6 and done["better"] and done["times"] == 3.9
    assert (done["old"]["views"], done["new"]["views"], done["old"]["average_share"], done["new"]["average_share"]) == (160, 620, 41.0, 68.5)
    with pytest.raises(service.DoctorError):
        service.make(db, row)  # it is posted: no silent change any more
    _short(platforms, "newone", "x", views=50, days=5)
    assert service.scan(db)["new"] == 0  # a new version doesn't become a patient


@pytest.mark.contract
def test_the_old_one_is_hidden_only_on_request_and_after_the_new_one(platforms, db):
    _channel(platforms)
    _made_here(db)
    service.scan(db)
    row = db.execute(select(Checkup)).scalar_one()
    with pytest.raises(service.DoctorError):
        service.hide_old(db, row)
    new, _ = service.make(db, row)
    package = OutputPackage(clip_id=new.id, platform="youtube", title="x", status="published")
    db.add(package)
    db.flush()
    db.add(Publication(package_id=package.id, platform="youtube", idempotency_key="n", status="published", external_id="newone", published_at=utcnow()))
    db.flush()
    platforms.uploaded_videos["stuck1"] = platforms.videos.pop("stuck1")
    service.hide_old(db, row)
    assert platforms.uploaded_videos["stuck1"]["status"]["privacyStatus"] == "private" and row.numbers["hidden_at"]


# ------------------------------------------------------------------ without a channel, and over the web
def test_the_studio_file_is_read():
    out = service.curve_from_csv(b"Video position (%),Absolute audience retention (%),Relative audience retention (%)\n"
                                 + "\n".join(f"{k},{120 - k},50" for k in range(0, 101, 5)).encode())
    assert len(out) == 21 and out[0] == [0.0, 1.2, None] and out[-1][0] == 1.0
    assert service.curve_from_csv(b"Position;Absolute retention\n" + "\n".join(f"{k / 10};{1 - k / 20}".replace(".", ",") for k in range(11)).encode())[5][:2] == [0.5, 0.75]
    for bad in (b"a,b\n1,2", b"Video position (%),Absolute audience retention (%)\n1,2"):
        with pytest.raises(service.DoctorError):
            service.curve_from_csv(bad)


@pytest.mark.contract
def test_the_page_over_http(owner_client, platforms):
    c = owner_client
    empty = c.get("/api/doctor").json()
    assert empty == {**empty, "connected": False, "checkups": [], "looking": False}
    assert c.post("/api/doctor/scan", json={}).status_code == 409
    assert c.post("/api/doctor", json={"url": "https://www.tiktok.com/@a/video/7234567890123456789"}).status_code == 422
    assert c.post("/api/doctor", json={"url": "not a link"}).status_code == 422
    _channel(platforms)
    with session_scope() as db:
        _made_here(db)
        service.scan(db)
    page = c.get("/api/doctor").json()
    one = page["checkups"][0]
    assert page["connected"] and one["made_here"] and one["state"] == "read" and one["numbers"]["views"] == 212
    full = c.get(f"/api/doctor/{one['id']}").json()
    assert full["lines"][0]["text"].startswith("Hey guys") and full["graph"][0] == [0.0, 1.0] and full["leaks"][0]["hi"]
    made = c.post(f"/api/doctor/{one['id']}/make", json={"order": [4, 2, 3, 5, 6, 7]}).json()
    assert made["new"]["state"] == "making" and made["new"]["package_id"] is None
    assert c.post(f"/api/doctor/{one['id']}/hide-old", json={}).status_code == 409
    assert c.post(f"/api/doctor/{one['id']}/compare", json={}).status_code == 409
    assert c.post(f"/api/doctor/{one['id']}/dismiss", json={}).json() == {"ok": True}
    assert c.get("/api/doctor").json()["checkups"] == []
    assert c.get(f"/api/doctor/{uuid.uuid4()}").status_code == 404


def test_a_link_with_seconds_typed_by_hand(owner_client, platforms):
    platforms.add_video("dQw4w9WgXcQ", title="A Short")
    r = owner_client.post("/api/doctor", json={"url": "https://youtube.com/shorts/dQw4w9WgXcQ", "seconds": [3, 11.5]})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "reading" and r.json()["seconds"] == [3.0, 11.5]
    with session_scope() as db:
        project = db.execute(select(Project)).scalar_one()
        project.status, project.errors = "failed", [{"message": "The video is private."}]
    shown = owner_client.get(f"/api/doctor/{r.json()['id']}").json()
    assert shown["state"] == "failed" and "private" in shown["error"] and "add the video file" in shown["error"]
