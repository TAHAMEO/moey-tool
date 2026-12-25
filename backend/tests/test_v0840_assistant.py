"""0.8.4: the assistant understands Hindi, Urdu and Hinglish, knows itself, speaks and hears."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from clipforge.brain import companion, desi, intents
from clipforge.db.base import session_scope, utcnow
from clipforge.db.models import Clip, Job, OutputPackage, Project, SocialAccount, Source
from clipforge.publishing import best_time, when
from clipforge.speech import hear, tts

NOW = datetime(2026, 12, 25, 7, 0, tzinfo=UTC)
ZONE = "Asia/Karachi"


def _say(client, text, **extra):
    conv = client.post("/api/chat/conversations", json={}).json()["id"]
    response = client.post(f"/api/chat/conversations/{conv}/messages", json={"text": text, "timezone": ZONE, **extra})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(("said", "intent", "refs", "at"), [
    ("clip 2 kal shaam 6 baje post kar do", "publish", [2], "2026-12-26T18:00"),
    ("क्लिप 2 कल शाम 6 बजे पोस्ट कर दो", "publish", [2], "2026-12-26T18:00"),
    ("کلپ 2 کل شام 6 بجے پوسٹ کر دو", "publish", [2], "2026-12-26T18:00"),
    ("post clip 2 tomorrow at 6pm", "publish", [2], "2026-12-26T18:00"),
    ("aaj kya hua?", "today", [], None),
    ("आज क्या हुआ?", "today", [], None),
    ("آج کیا ہوا؟", "today", [], None),
    ("sab kuch roko", "control", [], None),
    ("सब कुछ रोक दो", "control", [], None),
    ("kaam kahan tak pohancha?", "status", [], None),
    ("Post the reel in the evening, main point first", "publish", [], None),
])
def test_orders_in_four_ways_of_writing(said, intent, refs, at):
    order, _ = desi.to_english(said)
    parsed = intents.parse(order)
    assert parsed.intent == intent, order
    assert parsed.clip_refs == refs
    if at:
        assert when.parse(order, now=NOW, zone=ZONE).at.astimezone(ZoneInfo(ZONE)).isoformat()[:16] == at


def test_dont_post_never_posts():
    for said in ("post mat karo", "clip 2 post mat karna", "पोस्ट मत करो", "پوسٹ مت کرو", "abhi kuch post nahi karna"):
        assert intents.parse(desi.to_english(said)[0]).intent not in ("publish", "approve"), said


def test_half_a_spoken_question_is_not_an_order_to_post():
    for heard in ("best time to post on YouTube", "the best time to post reels", "time to post shorts"):
        assert intents.parse(heard).intent != "publish", heard
    assert intents.parse("post clip 2 at the best time").intent == "publish"


def test_a_link_ending_in_digits_is_not_a_count():
    assert intents.parse("make 3 shorts https://youtu.be/aBcDeFgHi12").count == 3
    assert intents.parse("make shorts https://youtu.be/aBcDeFgHi12").count is None


def test_a_time_it_cannot_read_posts_nothing(owner_client):
    reply = _say(owner_client, "clip 1 ko zohar ke baad wale waqt baje post kar do")
    with session_scope() as db:
        assert not db.query(Job).filter(Job.type == "workflow.publish").count()
    assert "time theek nahi baitha" in reply["content"]  # 0.8.5: in the language it was asked in


# ------------------------------------------------------------------ itself
def test_it_has_its_own_name_and_greets_by_the_clock(owner_client):
    assert "Chiku" in _say(owner_client, "what is your name?")["content"]
    owner_client.patch("/api/settings/companion", json={"character": "mishti"})
    assert "Mishti" in _say(owner_client, "tum kaun ho?")["content"] or "Mishti" in _say(owner_client, "who are you?")["content"]
    owner_client.patch("/api/settings/companion", json={"name": "Golu"})
    with session_scope() as db:
        assert companion.names(db) == ["Golu"]
        zone = ZoneInfo(ZONE)
        for hour, words in ((8, "Good morning"), (14, "Good afternoon"), (19, "Good evening"), (1, "night owl")):
            text = companion.greeting(db, zone=zone, now=datetime(2026, 12, 25, hour, 0, tzinfo=zone))
            assert words in text and "Golu" in text
    page = owner_client.get("/api/companion", params={"full": True, "tz": ZONE}).json()
    assert page["name"] == "Golu" and "Golu" in page["greeting"] and any(t["who"] == "you" for t in page["tasks"])


@pytest.mark.parametrize(("asked", "verdict"), [
    ("can you message me on whatsapp?", "Yes."), ("can you fix my eye contact?", "No."), ("can you clone my own voice?", "No."),
    ("can you dub this into hindi?", "Yes."), ("can you make 4k videos?", "Partly."), ("can you download private videos?", "No."),
    ("do you guarantee views?", "No."), ("what is the capital of France?", None),
])
def test_can_and_cannot_are_answered_straight(asked, verdict):
    known = companion.ability(asked)
    assert (known is None) if verdict is None else known.startswith(verdict)


def test_can_you_asked_in_hindi_is_about_the_same_thing(owner_client):
    for asked in ("kya tum whatsapp par message bhej sakte ho?", "क्या तुम व्हाट्सएप पर मैसेज भेज सकते हो?"):
        assert _say(owner_client, asked)["content"].startswith(("Haan!", "हाँ!")) and "Assistant and phone" in _say(owner_client, asked)["content"], asked
    assert _say(owner_client, "tum kya kya kar sakte ho?")["content"].startswith("Main lambi video se")


def _project(db, *, status="running", label="Rendering", packages=0):
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
    db.add(source)
    db.flush()
    project = Project(source_id=source.id, title="My talk", status=status, status_label=label, request={})
    db.add(project)
    db.flush()
    made = []
    for i in range(packages):
        clip = Clip(project_id=project.id, rank=i + 1, start_s=0, end_s=30, title=f"Clip {i + 1}")
        db.add(clip)
        db.flush()
        package = OutputPackage(clip_id=clip.id, platform="youtube", title=clip.title, status="ready")
        db.add(package)
        db.flush()
        made.append(package)
    return project, made


def test_it_says_what_it_is_doing_and_what_is_new(owner_client):
    since = utcnow()
    with session_scope() as db:
        project, _ = _project(db)
        db.add(Job(type="workflow.video", status="running", status_label="Rendering clips", progress=0.6, project_id=project.id, payload={}))
        db.add(Job(type="workflow.video", status="failed", status_label="Failed", project_id=project.id, payload={}, error={"message": "the video is private"}))
        db.add(Job(type="workflow.video", status="waiting", status_label="Waiting", project_id=project.id, payload={},
                   checkpoint={"waiting": {"type": "approval", "packages": [{"rank": 1, "platform": "youtube"}, {"rank": 1, "platform": "instagram"}, {"rank": 2}]}}))
    said = _say(owner_client, "what are you doing?")["content"]
    assert "My talk" in said and "editing" in said and "60%" in said and "Next:" in said
    page = owner_client.get("/api/companion", params={"since": since.isoformat()}).json()
    texts = {n["kind"]: n["text"] for n in page["news"]}
    assert "2 Shorts are ready" in texts["ready"] and "the video is private" in texts["problem"]
    assert len({n["id"] for n in page["news"]}) == len(page["news"])
    owner_client.patch("/api/settings/companion", json={"talk_while_working": False})
    assert owner_client.get("/api/companion", params={"since": since.isoformat()}).json()["news"] == []


# ------------------------------------------------------------------ best times
def test_best_time_answer_names_hours_and_where_they_come_from(owner_client):
    said = _say(owner_client, "what is the best time to post on youtube?")["content"]
    assert "Friday 4 pm" in said and "Buffer" in said and "not a rule" in said and "Instagram" not in said.split("These are")[0]
    both = _say(owner_client, "kis time post karna acha hai?")["content"]
    assert "YouTube" in both and "Instagram" in both
    tables = owner_client.get("/api/best-times", params={"tz": ZONE}).json()
    assert tables and all(len(t["week"]) == 7 and len(t["next"]) == 4 for t in tables)


def test_posting_at_the_best_time_uses_each_days_hours(owner_client):
    with session_scope() as db:
        account = SocialAccount(platform="youtube", external_account_id="a", display_name="Mine", status="connected")
        db.add(account)
        db.flush()
        _, packages = _project(db, status="ready", label="Clips ready", packages=4)
        for p in packages:
            p.account_id = account.id
        account_id = account.id
    said = _say(owner_client, "post all clips at the best time")["content"]
    assert "Scheduled 4 post(s)" in said
    with session_scope() as db:
        from clipforge.publishing import schedule

        tz = schedule.zone(db)
        times = sorted(p.scheduled_at for p in db.query(OutputPackage))
        assert len(set(times)) == 4 and times[0] > utcnow()
        for t in times:
            local = t.astimezone(tz)
            assert local.hour in best_time.STUDIES["youtube"][local.weekday()]
        # the account's own best hours win over any study
        assert best_time.hours(db, "youtube", NOW.date(), account_id=account_id, learned={"hours": {str(account_id): [10, 11]}}) == (10, 11)
    owner_client.patch("/api/settings/publishing", json={"best_times": False})
    with session_scope() as db:
        assert best_time.hours(db, "youtube", NOW.date()) == best_time.SIMPLE


# ------------------------------------------------------------------ voice and ears
def test_the_name_is_recognised_in_any_script():
    names = ["Chiku", "Mishti"]
    for heard in ("Chiku, stop", "Hey Cheeku stop", "चीकू stop", "چیکو stop", "Mishty, stop", "मिष्टी, stop", "مشٹی، stop", "Chi ku stop"):
        assert hear.after_name(heard, names) == "stop", heard
    for heard in ("the weather is nice", "one ticket please", "Mister Khan", "I like chicken", "", "so I told them that Chiku came"):
        assert hear.after_name(heard, names) is None, heard


def test_what_is_read_aloud_has_no_markdown_or_links():
    assert tts.spoken("**Done!** 🎉 See https://x.y/z\n• 60% ready") == "Done! See link. 60 percent ready"
    assert tts.sentences("One. Two! " + "word " * 80)[0:2] == ["One.", "Two!"] and max(map(len, tts.sentences("word " * 200))) <= 221


needs_voice = pytest.mark.skipif(not tts.ready(tts.VOICES["en_male"]), reason="BLOCKED: the voice model is not on this machine")
needs_ears = pytest.mark.skipif(not (hear.ready("base") and hear.ready("small")), reason="BLOCKED: the speech models are not on this machine")


@needs_voice
def test_speaks_every_language_and_the_page_gets_a_wav(owner_client):
    texts = {"en": "Your Shorts are ready.", "hi": "आपके शॉर्ट्स तैयार हैं।", "ur": "آپ کے شارٹس تیار ہیں۔"}
    for voice in tts.VOICES.values():
        if tts.ready(voice):
            audio, rate = tts.speak(texts[voice.language], voice)
            assert 0.8 < len(audio) / rate < 5 and 0.5 < abs(audio).max() <= 0.9
    answer = owner_client.post("/api/companion/speak", json={"text": "Hello there!"})
    assert answer.status_code == 200 and answer.content[:4] == b"RIFF"


@needs_voice
@needs_ears
def test_hears_its_name_and_the_order_after_it(owner_client):
    def send(text, voice, wake=True):
        audio, rate = tts.speak(text, tts.VOICES[voice])
        return owner_client.post("/api/companion/listen", params={"wake": wake}, content=tts.wav(audio, rate)).json()

    called = send("Chiku, make three shorts from this video.", "en_female")
    assert called["called"] and "three shorts" in called["text"].lower().replace("3", "three")
    ignored = send("The weather is nice in the city today.", "en_male")
    assert not ignored["called"] and not ignored["text"]
    assert "shorts" in send("Make two shorts for me.", "en_male", wake=False)["text"].lower()
    assert owner_client.post("/api/companion/listen", content=b"not a sound").status_code == 400


def test_old_work_is_not_news(owner_client):
    with session_scope() as db:
        project, _ = _project(db, status="ready", label="Clips ready")
        db.add(Job(type="workflow.video", status="completed", status_label="Clips ready", project_id=project.id, payload={},
                   updated_at=utcnow() - timedelta(hours=3)))
    assert owner_client.get("/api/companion", params={"since": utcnow().isoformat()}).json()["news"] == []


@pytest.mark.parametrize("said", ["tumhara naam kya hai?", "तुम्हारा नाम क्या है?", "تمہارا نام کیا ہے؟", "what's your name?", "aap kaun ho?"])
def test_it_knows_its_name_in_every_language(owner_client, said):
    assert any(w in _say(owner_client, said)["content"] for w in ("I'm Chiku", "Main Chiku hoon", "मैं Chiku हूँ"))


@pytest.mark.parametrize("said", ["kitni der lagegi?", "कितनी देर लगेगी?", "کتنی دیر لگے گی؟", "how long will it take?", "video kab tak ready hogi?"])
def test_it_says_how_long_the_work_takes(owner_client, said):
    assert any(w in _say(owner_client, said)["content"] for w in ("Nothing is running", "nahi chal raha", "chal nahi raha", "चल नहीं रहा"))


def test_minutes_are_plain_words():
    assert [companion.minutes(s) for s in (20, 400, 9000)] == ["about a minute", "about 7 minutes", "about 2.5 hours"]


def test_a_name_that_cannot_be_saved_is_refused(owner_client):
    answer = owner_client.patch("/api/settings/companion", json={"name": "a\x00b"})
    assert answer.status_code == 422 and "can't be saved" in answer.json()["error"]["message"]
