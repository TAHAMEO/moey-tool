"""0.8.6: the assistant by voice alone: its own off word, coming back, control without a model, and where the owner left off."""
import pytest

from clipforge.brain import companion, controls
from clipforge.db.base import session_scope
from clipforge.services import app_settings


def _settings(**values):
    with session_scope() as db:
        app_settings.update_section(db, "companion", values)


def _companion():
    with session_scope() as db:
        return app_settings.get_section(db, "companion")


def _say(client, text, lang=None):
    chat = client.post("/api/chat/conversations", json={"title": "t"}).json()["id"]
    return client.post(f"/api/chat/conversations/{chat}/messages", json={"text": text, "attachments": [], "timezone": "Asia/Karachi"}).json()


# ------------------------------------------------------------------ on and off
@pytest.mark.parametrize("text", ["so jao", "band ho jao", "switch off", "go to sleep", "turn yourself off", "सो जाओ", "बंद हो जाओ", "سو جاؤ"])
def test_words_that_switch_it_off(text):
    assert controls.power(text) == "off"


@pytest.mark.parametrize("text", ["jaag jao", "wake up", "uth jao", "जाग जाओ"])
def test_words_that_bring_it_back(text):
    assert controls.power(text) in ("on", "back")


@pytest.mark.parametrize("text", ["I love the zoom effects", "mera kaam khatam ho gaya", "music band karo", "captions off", "make 3 shorts from this video", "schedule band karo",
                                  "how do I turn off captions", "stop the publishing", "zoom band kar do"])
def test_what_is_not_about_the_assistant_never_switches_it(text):
    assert controls.power(text) == ""


def test_the_owner_may_choose_the_off_words():
    assert controls.power("khuda hafiz dost", off_words="khuda hafiz dost, bas kar") == "off"
    assert controls.power("bas kar", off_words="khuda hafiz dost, bas kar") == "off"


def test_off_closes_the_microphone_and_coming_back_opens_it_again(owner_client):
    _settings(wake_word=True, voice=True, name="Chiku")
    reply = _say(owner_client, "Chiku, so jao")
    assert reply["meta"]["power"] == "off"
    s = _companion()
    assert s.asleep and not s.wake_word and s.listen_again and s.voice
    assert owner_client.post("/api/companion/switch", json={"what": "back", "lang": "en"}).json()["text"]
    s = _companion()
    assert not s.asleep and s.wake_word


def test_back_leaves_the_microphone_closed_when_it_was_closed_before():
    _settings(wake_word=False)
    with session_scope() as db:
        companion.switch(db, "off")
        companion.switch(db, "off")
        companion.switch(db, "back")
    s = _companion()
    assert not s.asleep and not s.wake_word


def test_the_switch_takes_only_what_it_knows(owner_client):
    assert owner_client.post("/api/companion/switch", json={"what": "explode"}).status_code == 422


# ------------------------------------------------------------------ control without a model
@pytest.mark.parametrize("text,key,value", [
    ("captions bade karo", "caption_size", "large"), ("make the captions bigger", "caption_size", "large"),
    ("subtitles neeche karo", "caption_place", "low"), ("captions upar karo", "caption_place", "high"), ("put the captions in the middle", "caption_place", "middle"), ("zoom band karo", "punch_in_zoom", False), ("कैप्शन बड़े करो", "caption_size", "large"),
])
def test_a_setting_by_voice(text, key, value):
    found, _ = controls.wishes(text)
    assert found, text
    assert any(k.split(".")[-1] == key and v == value for w in found for k, v in w.values.items()), [w.values for w in found]


@pytest.mark.parametrize("text,href", [("open pictures", "/pictures"), ("tasveeron wala page kholo", "/pictures"), ("तस्वीरों वाला पेज खोलो", "/pictures"),
                                       ("settings kholo", "/settings"), ("open the schedule", "/schedule")])
def test_a_page_by_voice(text, href):
    found = controls.page(text)
    assert found and found[0].startswith(href)


@pytest.mark.parametrize("text", ["I love the zoom effects", "mera kaam khatam ho gaya", "the music was nice yesterday", "aaj mausam acha hai"])
def test_talk_changes_nothing(text):
    assert controls.wishes(text)[0] == []


def test_a_setting_by_voice_is_really_changed(owner_client):
    reply = _say(owner_client, "captions bade karo")
    assert any(c["type"] == "settings_changed" for c in reply["meta"]["cards"])
    assert owner_client.get("/api/settings").json()["clips"]["caption_size"] == "large"


# ------------------------------------------------------------------ where they left off
def test_it_tells_where_they_left_off(owner_client):
    from datetime import timedelta

    from sqlalchemy import select

    from clipforge.db.base import utcnow
    from clipforge.db.models import Project, User

    with session_scope() as db:
        user = db.execute(select(User)).scalars().first()
        db.add(Project(title="Podcast with Ali", status="ready", user_id=user.id, request={}, created_at=utcnow() - timedelta(hours=9)))
    for ask in ("where did we leave off", "hum kahan the", "pichli baar kya kar rahe the"):
        assert "Podcast with Ali" in _say(owner_client, ask)["content"], ask


def test_it_says_nothing_of_the_past_when_that_is_switched_off(owner_client):
    _settings(left_off=False)
    assert not owner_client.get("/api/companion?full=true").json().get("left_off")
