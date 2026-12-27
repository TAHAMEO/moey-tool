"""0.8.8: the assistant knows the whole tool, and knows when it is its turn to speak."""
import re
from pathlib import Path

import pytest

from clipforge.brain import controls, heard, knows, orders
from clipforge.db.base import session_scope
from clipforge.db.models import Job
from clipforge.services import app_settings
from clipforge.speech.turn import finished

ROOT = Path(__file__).resolve().parents[2]


def _say(client, text, chat=None):
    chat = chat or client.post("/api/chat/conversations", json={"title": "t"}).json()["id"]
    return client.post(f"/api/chat/conversations/{chat}/messages", json={"text": text, "attachments": [], "timezone": "Asia/Karachi"}).json(), chat


# ------------------------------------------------------------------ what it knows
@pytest.mark.parametrize(("text", "about"), [
    ("What is Clip Doctor?", "doctor"), ("क्लिप डॉक्टर क्या होता है?", "doctor"), ("clip doctor kya karta hai", "doctor"),
    ("why do my shorts get so few views", "doctor"), ("मेरी वीडियो पर व्यूज क्यों नहीं आ रहे?", "doctor"),
    ("can i put a competitor's short in the clip doctor", "doctor_own"),
    ("does it work without internet", "offline"), ("how much does it cost", "cost"), ("kitne paise lagenge", "cost"), ("इसके पैसे लगते हैं क्या?", "cost"),
    ("how do i add my own font", "fonts"), ("apna font kaise lagau", "fonts"), ("अपना फ़ॉन्ट कैसे लगाऊँ?", "fonts"),
    ("how do i connect my instagram", "instagram connect"), ("यूट्यूब चैनल कैसे जोड़ूँ?", "connect youtube"),
    ("can it dub my video into hindi", "dub"), ("is there a way back to how the clip was before", "undo"),
    ("do my scheduled posts go out if i shut the laptop at night", "pcoff missed"), ("which laptop do i need", "pc"),
    ("how do i give my template to a friend", "template_share"), ("can it keep making shorts but not post anything while i am away", "hold_post"),
    ("how do i get rid of the whoosh sounds", "sfx_off"), ("why do you answer before i finish talking", "turns"), ("are my videos uploaded to your servers", "privacy"),
    ("what files can i give you for a font", "file_kinds fonts"), ("how many shorts can i get from one hour", "count length make"),
])
def test_it_answers_questions_about_the_tool(text, about):
    said = knows.answer(text, hindi=False)
    assert said, knows.find(text)
    assert said["topic"].removeprefix("knows:").split("|")[0] in about.split(), said["topic"]


@pytest.mark.parametrize("text", [
    "how are you", "what is the capital of france", "who won the match yesterday", "are you a robot", "tell me a story", "is it going to rain tomorrow", "i am sad today",
    "aaj mausam kaisa hai", "मुझे भूख लगी है", "mujhe neend aa rahi hai", "how do i learn to swim", "what's my name", "is my video done", "how long will it take", "where did we leave off"])
def test_other_talk_is_left_alone(text):
    assert knows.answer(text, hindi=False) is None


def test_a_question_is_answered_and_an_order_is_carried_out(owner_client):
    assert "choose my name" in _say(owner_client, "can i change your name")[0]["content"]
    assert "Hold off posting" in _say(owner_client, "what's the difference between hold publishing and the emergency stop?")[0]["content"]
    assert "couldn't find a folder called" in _say(owner_client, "watch the Interviews folder and make reels")[0]["content"]


@pytest.mark.parametrize("text", [
    "bhai pc band rahega to insta wali reel post hogi kya", "got two people on a zoom call, will it only show one of them", "hindi me baat krne ke liye konsa ai model download karna chahiye",
    "can it delete my old videos if i ask by voice", "when i talk to the little character, does my voice go on internet", "is 90 fps actually going to show on youtube shorts or is that pointless",
    "वीडियो में टन टन, हूश जैसी आवाज़ें आती हैं, मुझे नहीं चाहिए, कहाँ से हटेंगी?", "how do i turn off the captions", "kya posting band hai", "where do i switch the music off",
])
def test_a_question_changes_nothing(owner_client, text):
    before = owner_client.get("/api/settings").json()
    _say(owner_client, text)
    assert owner_client.get("/api/settings").json() == before


@pytest.mark.parametrize(("text", "about"), [
    ("how do i upload a video", "upload"), ("वीडियो कैसे अपलोड करूँ", "upload"), ("caption ka font kaise badlun", "fonts"), ("म्यूज़िक कैसे लगाऊँ", "music"), ("how do i download a clip", "save_file"),
    ("views kahan dekhu", "results"), ("the app is not working", "problem"), ("ऐप नहीं चल रहा", "problem"), ("kitna time lagta hai", "status"), ("मेरी वीडियो पर व्यूज नहीं आ रहे", "doctor"),
    ("my editor says he doesnt have the force publish button but i do, why", "force_who"), ("व्हाट्सऐप पर पहले बताता था, अब मैसेज आने ही बंद हो गए", "whatsapp_day"),
    ("if i turn my clip into hindi will it still sound like me", "dub_voice"), ("pause kiya tha phir bhi youtube pe video chala gaya", "pause_handed"),
    ("chiku chiku bolta rehta hu, sunta hi nahi", "nothear"), ("can it post to facebook as well or just insta and tiktok", "both_places"), ("bhai apna youtube channel isme kaise jodu", "connect"),
    ("It posted my short but my friends can't see it on youtube??", "private"), ("एक क्लिप मैंने खुद ही यूट्यूब पर डाल दी, अब ये दोबारा तो नहीं डालेगा?", "posted_myself"),
    ("the cuts keep chopping the ends off my words, sounds awful", "clean_cuts"), ("माइक चालू रहता है तो मेरी आवाज़ कहीं बाहर तो नहीं जाती?", "mic"),
])
def test_plain_questions_and_complaints(owner_client, text, about):
    before = owner_client.get("/api/settings").json()
    answer, _ = _say(owner_client, text)
    assert answer["meta"]["talk"]["topic"].removeprefix("knows:").split("|")[0] == about, answer["content"]
    assert owner_client.get("/api/settings").json() == before


def test_stop_orders_still_stop(owner_client):
    assert "Emergency stop is ON" in _say(owner_client, "emergency stop")[0]["content"]


@pytest.mark.parametrize("text", ["make 3 clips from this video", "turn off the memes", "post clip 2 tomorrow at 6 pm", "क्लिप 2 इंस्टाग्राम पर पोस्ट करो", "captions bade karo", "open the settings"])
def test_orders_stay_orders(text):
    assert knows.answer(text, hindi=False) is None


def test_every_topic_is_whole_and_leads_to_a_real_page():
    pages = {"/" + "/".join(p.parent.relative_to(ROOT / "frontend/app/(app)").parts) for p in (ROOT / "frontend/app/(app)").rglob("page.tsx")}
    source = "\n".join(p.read_text(encoding="utf-8") for d in ("app", "components", "lib") for p in (ROOT / "frontend" / d).rglob("*.ts*"))
    keys = [t.key for t in knows.TOPICS]
    assert len(keys) == len(set(keys)) and len(keys) > 200
    for t in knows.TOPICS:
        assert all(t.name) and t.en and re.search("[\u0900-\u097f]", t.hi), t.key
        href, label = t.page
        if href:
            path, _, anchor = href.partition("#")
            assert (path.rstrip("/") or "/") in {p.rstrip("/") or "/" for p in pages}, (t.key, href)
            assert label.startswith("Open "), t.key
            assert not anchor or re.search(rf"[\"'`]{anchor}[\"'`]", source), (t.key, href)


def test_no_word_in_braces_is_left_in_an_answer():
    for t in knows.TOPICS:
        for female in (False, True):
            said = knows._filled(f"{t.hi} {t.more[1]}", female)
            assert not re.search(r"[{}|]", said), (t.key, said)


def test_go_on_open_it_and_or_did_you_mean():
    first = knows.answer("what is clip doctor", hindi=False, spoken=True)
    more = knows.answer("tell me more", hindi=False, spoken=True, last=first)
    assert more and more["topic"] == "knows:doctor" and more["text"] != first["text"]
    opened = knows.answer("open it", hindi=False, last=first)
    assert opened["cards"][0]["href"] == "/doctor" and opened["cards"][0]["go"]
    either = {"topic": "knows:schedule|besttime", "left": ""}
    assert knows.answer("yes, that one", hindi=False, last=either)["topic"] == "knows:besttime"
    assert knows.answer("वो वाला", hindi=True, last=either)["topic"] == "knows:besttime"


def test_it_asks_back_instead_of_guessing_and_takes_the_choice():
    back = {"topic": "knows?fonts,captions,music", "left": ""}
    assert knows.answer("the second one", hindi=False, last=back)["topic"] == "knows:captions"
    assert knows.answer("music", hindi=False, last=back)["topic"] == "knows:music"
    assert "other words" in knows.answer("neither", hindi=False, last=back)["text"]


def test_through_the_chat_and_its_follow_up(owner_client):
    first, chat = _say(owner_client, "what is clip doctor?")
    assert first["meta"]["intent"] == "about_the_tool" and first["meta"]["cards"][0]["href"] == "/doctor"
    more, _ = _say(owner_client, "tell me more", chat)
    assert more["meta"]["intent"] == "about_the_tool" and more["content"] != first["content"]
    hindi, _ = _say(owner_client, "क्या ये बिना इंटरनेट के चलता है?")
    assert re.search("[\u0900-\u097f]", hindi["content"]) and "इंटरनेट" in hindi["content"]


def test_the_doctor_by_word(owner_client):
    said, _ = _say(owner_client, "check my dead shorts")
    assert "YouTube" in said["content"]
    with session_scope() as db:
        assert not db.query(Job).filter(Job.type == "doctor.scan").count()  # no channel yet
    opened, _ = _say(owner_client, "open clip doctor")
    assert opened["meta"]["cards"][0] == {"type": "link", "href": "/doctor", "label": "Open Clip Doctor", "go": True} or opened["meta"]["cards"][0]["href"] == "/doctor"


@pytest.mark.parametrize("text", ["check my dead shorts", "mere mare hue shorts theek karo", "क्लिप डॉक्टर चलाओ", "run the clip doctor"])
def test_words_that_send_for_the_doctor(text):
    assert [o.kind for o in orders.read_all(text)[0]] == ["doctor"]


# ------------------------------------------------------------------ hearing
@pytest.mark.parametrize("text", ["मेरी वीडियो पर व्यूज क्यो नहीं आरहे?", "मेरे शॉर्ट्स पर व्यूज़ नहीं आ रहे", "साउंड इफ़ेक्ट क्यों नहीं आ रहे?"])
def test_a_question_is_never_mended_into_an_order(text):
    """It used to hear "व्यूज़ नहीं आ रहे" (no views) as "वूश नहीं" and switched the sound effects off."""
    assert not orders.read_all(heard.mend(text))[0]


@pytest.mark.parametrize("text", ["If my computer is switched off.", "अगर मेरा कंप्यूटर बंद हो", "agar mera laptop band ho", "when i switch off my pc will it still post", "if you are switched off do my posts go out"])
def test_talk_about_switching_off_does_not_switch_it_off(text):
    assert controls.power(text) == ""


def test_misheard_orders_are_still_mended():
    assert heard.mend("शेदिल खलो") == "शेड्यूल खोलो" and heard.mend("सोर हताओ") == "शोर हटाओ"


# ------------------------------------------------------------------ whose turn it is
@pytest.mark.parametrize("text", ["What can you do for me?", "Tell me a joke.", "Stop.", "Make three shorts from this video.", "turn it off", "What is this?", "Post clip two tomorrow at six.", "yes", "how are you",
                                  "क्लिप डॉक्टर क्या है?", "म्यूज़िक बंद करो।", "कोई जोक सुनाओ", "तुम कौन हो", "और बताओ", "हाँ", "clip 2 instagram pe post karo", "मुझे एक क्लिप दो"])
def test_a_whole_sentence_is_answered_at_once(text):
    assert finished(text) == "yes"


@pytest.mark.parametrize("text", ["Make three shorts and", "If the video is long", "If my computer is switched off.", "I want to", "Make the", "Post clip two to", "Remove the music from", "turn off the", "Can you make a", "well,",
                                  "अगर वीडियो लंबी हो", "मेरी वीडियो के", "इस वीडियो से शॉर्ट्स बनाओ और", "क्लिप दो को", "मुझे चाहिए कि"])
def test_a_thought_in_the_middle_is_waited_for(text):
    assert finished(text) == "no"


@pytest.mark.parametrize(("text", "pace"), [("let me finish", "patient"), ("you keep cutting me off", "patient"), ("meri baat poori hone do", "patient"), ("मुझे पूरा बोलने दो", "patient"),
                                            ("answer faster", "quick"), ("jaldi jawab do", "quick"), ("जल्दी जवाब दो", "quick")])
def test_how_long_it_waits_by_word(owner_client, text, pace):
    assert [w.values for w in controls.wishes(text)[0]] == [{"companion.pace": pace}]
    _say(owner_client, text)
    with session_scope() as db:
        assert app_settings.get_section(db, "companion").pace == pace


def test_a_call_brings_the_thinking_sounds(owner_client):
    lines = owner_client.get("/api/companion/call?lang=hi").json()
    for lang in ("en", "hi"):
        assert lines[lang]["hmm"]["speak"] and lines[lang]["hmm2"]["speak"] and "{" not in lines[lang]["hmm"]["speak"]


@pytest.mark.parametrize(("hindi", "latin"), [
    ("फ़ाइल", "file"), ("फाइल", "file"), ("व्यूज़", "views"), ("टाइटल", "title"), ("दबाइए", "dabaiye"), ("लिखिए", "likhiye"), ("दिए", "diye"), ("जाएँगे", "jayenge"), ("आएगा", "aayega"),
    ("खोलकर", "kholkar"), ("देखकर", "dekhkar"), ("चक्कर", "chakkar"), ("नौकर", "naukar"), ("कर", "kar"),
])
def test_hinglish_is_spelt_as_people_write_it(hindi, latin):
    from clipforge.speech import hinglish

    assert hinglish.text(hindi) == latin


def test_nothing_is_reported_to_microsoft():
    """The library behind the voices and the ears reports its use unless this is set before it is loaded."""
    import os

    import clipforge  # noqa: F401

    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
