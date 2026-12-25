"""0.8.5: the assistant remembers what people tell it about themselves, and asks about it later."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from clipforge.brain import notes

NOW = datetime(2026, 12, 25, 15, 0, tzinfo=UTC)


def _empty():
    return {"facts": [], "pending": None, "asked": {}, "last_question": ""}


def _hear(kept, text, *, at=NOW, hindi=True):
    return notes.hear(kept, text, now=at, hindi=hindi)


@pytest.mark.parametrize(("said", "kind", "about", "value", "day"), [
    ("mujhe cricket bahut pasand hai", "like", "", "cricket", ""),
    ("मुझे क्रिकेट बहुत पसंद है", "like", "", "cricket", ""),
    ("مجھے کرکٹ پسند ہے", "like", "", "cricket", ""),
    ("I really love cricket", "like", "", "cricket", ""),
    ("mujhe karela pasand nahi hai", "dislike", "", "karela", ""),
    ("kal mera maths ka exam hai", "event", "exam", "maths", "2026-12-26"),
    ("कल मेरा एग्ज़ाम है", "event", "exam", "", "2026-12-26"),
    ("کل میرا امتحان ہے", "event", "exam", "", "2026-12-26"),
    ("I have an interview tomorrow", "event", "interview", "", "2026-12-26"),
    ("parso meri behen ki shaadi hai", "event", "shaadi:behen", "", "2026-12-27"),
    ("kal mera exam tha", "event", "exam", "", "2026-12-24"),
    ("mera birthday 5 march ko hai", "birthday", "", "", "2027-03-05"),
    ("मेरा जन्मदिन पाँच मार्च को है", "birthday", "", "", "2027-03-05"),
    ("My birthday is on March 5th", "birthday", "", "", "2027-03-05"),
    ("meri behen ka naam Sara hai", "relation", "behen", "Sara", ""),
    ("My sister's name is Sara", "relation", "behen", "Sara", ""),
    ("mera channel cooking ke baare mein hai", "channel", "", "cooking", ""),
    ("main Karachi mein rehta hoon", "home", "", "Karachi", ""),
    ("My favourite food is biryani", "favourite", "food", "biryani", ""),
])
def test_things_people_say_about_themselves_are_kept(said, kind, about, value, day):
    fact = notes.learn(said, NOW.date(), NOW)
    assert fact is not None
    assert (fact["kind"], fact["about"], fact["value"], fact["day"]) == (kind, about, value, day)


@pytest.mark.parametrize("said", [
    "clip 2 kal shaam 6 baje post kar do", "mujhe ye clip pasand nahi", "make 3 shorts from this", "I like it", "main theek hoon", "kal kya hua", "I'm a bit tired", "joke sunao",
    "mujhe 3 shorts chahiye", "I love you", "mujhe tum pasand ho", "my video is not working", "mera naam Ahmad hai", "pause everything", "kya mujhe cricket pasand hai?", "band karo", "aaj kya hua?"])
def test_orders_and_small_talk_are_not_notes(said):
    kept = _empty()
    assert _hear(kept, said) is None
    assert kept["facts"] == []


def test_it_asks_on_and_keeps_the_answers():
    kept = _empty()
    assert "खिलाड़ी कौन" in _hear(kept, "mujhe cricket pasand hai").text
    assert "Babar Azam" in _hear(kept, "Babar Azam").text
    assert "Babar Azam" in _hear(kept, "mera favourite player kaun hai?").text
    assert "सब्सक्राइबर" in _hear(kept, "mera channel cooking ke baare mein hai").text
    assert "लक्ष्य" in _hear(kept, "5000 hain").text
    assert notes.find(kept, "subscribers")["value"] == "5000"
    # an order in between is an order, not the answer
    assert _hear(kept, "clip 2 kal 6 baje post kar do") is None
    assert notes.find(kept, "goal") is None


def test_it_asks_how_the_exam_went():
    kept = _empty()
    _hear(kept, "kal mera maths ka exam hai")
    assert notes.opener(kept, NOW + timedelta(hours=1), True) == ""  # told today: nothing to say about it yet
    day_after = NOW + timedelta(days=2)
    assert "maths का एग्ज़ाम था ना? कैसा रहा?" in notes.opener(kept, day_after, True)
    assert "मुबारक" in _hear(kept, "bahut achha raha", at=day_after).text
    assert notes.opener(kept, day_after + timedelta(days=1), True) == ""  # once
    assert "achha raha" in _hear(kept, "mera exam kab tha?", at=day_after).text


def test_a_birthday_is_wished_on_its_day_only():
    kept = _empty()
    _hear(kept, "mera birthday 5 march ko hai")
    day = datetime(2027, 3, 5, 9, tzinfo=UTC)
    assert notes.opener(kept, day - timedelta(days=3), False) == ""
    assert "happy birthday" in notes.opener(kept, day, False)
    assert notes.opener(kept, day + timedelta(hours=2), False) == ""


def test_no_to_a_question_is_taken_as_no():
    kept = _empty()
    first = notes.opener(kept, NOW, False, quiet=True)
    assert first.endswith("?")
    assert "No problem" in _hear(kept, "not now", hindi=False).text
    assert notes.opener(kept, NOW, False, quiet=True) == ""  # one a day
    assert notes.opener(kept, NOW + timedelta(days=1), False, quiet=True) != first  # and that one never again


def test_forgetting():
    kept = _empty()
    for said in ("mujhe chai pasand hai", "mera birthday 5 march ko hai", "I'm from Lahore"):
        _hear(kept, said)
        kept["pending"] = None
    assert _hear(kept, "mera birthday bhool jao").kind == "forget"
    assert notes.find(kept, "birthday") is None
    assert "?" in _hear(kept, "sab bhool jao").text
    assert len(kept["facts"]) == 2  # it asks first
    _hear(kept, "haan")
    assert kept["facts"] == []


@pytest.mark.parametrize(("said", "about"), [("कल मेरा अंतरवू है", "interview"), ("kal mera antarvoo hai", "interview"), ("mera barthde 5 march ko hai", ""), ("mujhe krikit pasand hai", "")])
def test_words_the_ears_wrote_differently_are_understood(said, about):
    fact = notes.learn(said, NOW.date(), NOW)
    assert fact is not None and fact["about"] == about


def test_a_name_heard_wrongly_can_be_corrected():
    kept = _empty()
    _hear(kept, "mujhe cricket pasand hai")
    _hear(kept, "Babhir Aajne")
    assert "Babar Azam" in _hear(kept, "nahi, Babar Azam").text
    assert notes.find(kept, "favourite", "player")["value"] == "Babar Azam"


def test_reminders_come_back_on_their_day():
    kept = _empty()
    assert _hear(kept, "yaad rakhna kal doodh lana hai") is not None
    assert "Doodh lana" in _hear(kept, "kal kya karna hai mujhe").text
    assert notes.opener(kept, NOW, True) == ""
    assert "Doodh lana" in notes.opener(kept, NOW + timedelta(days=1), True)
    assert _hear(kept, "remind me to call mum tomorrow", hindi=False).text.startswith("Got it: Call mum")


@pytest.mark.parametrize("said", ["yaad rakhna mera password abc123 hai", "remember my pin is 4432", "remember that my card number is 4111 1111 1111 1111"])
def test_secrets_are_never_kept(said):
    kept = _empty()
    assert "password" in _hear(kept, said, hindi=False).text
    assert kept["facts"] == []


def test_a_changed_mind_replaces_the_old_note():
    kept = _empty()
    for said in ("mujhe chai pasand hai", "mujhe chai pasand nahi hai", "main Karachi mein rehta hoon", "main Lahore mein rehta hoon"):
        _hear(kept, said)
        kept["pending"] = None
    assert [(f["kind"], f["value"]) for f in kept["facts"]] == [("dislike", "chai"), ("home", "Lahore")]


def _say(client, text, conv=None):
    conv = conv or client.post("/api/chat/conversations", json={}).json()["id"]
    answer = client.post(f"/api/chat/conversations/{conv}/messages", json={"text": text, "timezone": "Asia/Karachi"})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_in_the_chat_across_conversations_and_in_settings(owner_client):
    _say(owner_client, "mujhe cricket bahut pasand hai")
    assert "cricket" in _say(owner_client, "mere baare mein kya yaad hai?")["content"].lower()
    items = owner_client.get("/api/companion/notes").json()["items"]
    assert [i["text"] for i in items] == ["You like cricket."]
    items = owner_client.post("/api/companion/notes", json={"text": "My birthday is on March 5th"}).json()["items"]
    assert items[0]["text"] == "Your birthday is on March 5."
    assert owner_client.post("/api/companion/notes", json={"text": "my password is hello"}).status_code == 422
    items = owner_client.delete(f"/api/companion/notes?id={items[0]['id']}").json()["items"]
    assert len(items) == 1
    assert owner_client.delete("/api/companion/notes").json()["items"] == []


def test_a_call_begins_with_what_it_wants_to_know(owner_client):
    yesterday = (datetime.now(UTC) - timedelta(days=2)).strftime("%d %B")
    owner_client.post("/api/companion/notes", json={"text": f"my interview was on {yesterday}"})
    assert "interview" not in owner_client.get("/api/companion/call").json()["en"]["hello"]["text"]
    lines = owner_client.get("/api/companion/call?hello=true").json()
    assert "How did it go?" in lines["en"]["hello"]["text"]
    assert "कैसा रहा?" in lines["hi"]["hello"]["speak"]
    assert "Congratulations" in _say(owner_client, "it went really well")["content"]
    assert "How did it go" not in owner_client.get("/api/companion/call?hello=true").json()["en"]["hello"]["text"]


def test_switched_off_it_keeps_nothing(owner_client):
    owner_client.patch("/api/settings/companion", json={"remember": False})
    _say(owner_client, "mujhe cricket bahut pasand hai")
    assert owner_client.get("/api/companion/notes").json()["items"] == []
    owner_client.patch("/api/settings/companion", json={"remember": True, "ask_back": False})
    assert "?" not in _say(owner_client, "mujhe cricket bahut pasand hai")["content"]
    assert len(owner_client.get("/api/companion/notes").json()["items"]) == 1
