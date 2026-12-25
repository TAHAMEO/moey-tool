"""0.8.5: Auto chooses among several looks per kind of clip and varies them; everything on Auto; the assistant's own name."""
import itertools
import uuid

import pytest

from clipforge import director, styles, templates
from clipforge.brain import companion
from clipforge.media import picture
from clipforge.media.picture import Picture
from clipforge.services import app_settings
from clipforge.speech import hear, tts

TALK = "this is the thing nobody tells you about living alone in a big city for the first time ever"
MONEY = "make money in business with marketing tips and sales strategy for clients"


def _pick(text, recent=(), seconds=None, **kw):
    return styles.resolve("auto", [], text=text, duration_s=seconds or len(text.split()) / 2.6, recent=list(recent), **kw)


def test_every_look_of_every_kind_exists():
    looks = {*styles.PRESETS, *styles._template_looks()}
    for kind, family in director.FAMILIES.items():
        assert set(family) <= looks and len(family) == len(set(family)) >= 4, kind
    for family in director.TEMPLATES.values():
        assert set(family) <= set(templates.PRESETS)


@pytest.mark.parametrize("text", [TALK, MONEY])
def test_twelve_clips_alike_never_get_the_same_look_twice_in_a_row(text):
    seen = []
    for _ in range(12):
        seen.insert(0, _pick(text, seen).key)
    assert all(a != b for a, b in itertools.pairwise(seen)) and len(set(seen)) >= 5


def test_the_kind_decides_and_the_picture_steers():
    assert _pick(MONEY).kind == "money" and _pick(TALK).kind == "talk"
    assert _pick("he died in the war and the death of his family was a tragedy for all").key in director.FAMILIES["serious"]
    call = Picture("speaker", 1.0, 3, 110, 0, 1.0)
    assert _pick(TALK, picture=call).kind == "conversation"
    bright, dark = Picture("speaker", 0.9, 5, 190, 0), Picture("speaker", 0.9, 5, 30, 0)
    assert _pick(TALK, ["signature"], picture=bright).key in director.BOXED
    assert _pick(TALK, ["signature"], picture=dark).key in director.LIT
    nobody = director.choose(director.Scene("conversation", "", face_share=0.1), recent=["podcast_cinema", "clean_podcast", "t:chat_bubble", "t:glass_talk"])
    assert nobody.key != "behind_speaker"
    hindi = _pick("एक दिन बचपन में मेरी माँ ने कहानी सुनाई और मैं रो पड़ा", ["storytime"])
    assert hindi.kind == "story" and hindi.key not in director.LETTERWISE
    assert _pick(TALK, mood="sad").kind == "serious" and _pick(TALK, mood="funny").kind == "funny"


def test_a_clip_keeps_its_look_until_another_is_asked_for():
    assert _pick(TALK, ["pill_box"] * 5, kept="pill_box").key == "pill_box"
    assert _pick(TALK, kept="signature", avoid="signature").key != "signature"
    assert styles.resolve("pill_box", [], text=TALK, recent=["pill_box"]).key == "pill_box"  # chosen by the owner: always


def test_templates_on_auto_vary_too():
    first = templates.resolve("auto", [], text=TALK)
    second = templates.resolve("auto", [], text=TALK, recent=[first[0]])
    assert first[0] != second[0] and second[2].startswith("Auto")


def test_two_people_and_false_faces():
    def looks(*areas):
        return [{"t": t / 2, "motion": 3, "brightness": 100, "faces": [{"area": a, "cx": 0.2 + 0.3 * n + t / 500, "cy": 0.5} for n, a in enumerate(areas)]} for t in range(20)]
    assert picture.read(looks(0.04, 0.05), [(0, 10)]).pair_share == 1
    assert picture.read(looks(0.05, 0.005), [(0, 10)]).pair_share == 0
    assert picture.read(looks(0.05, 0.05, 0.011, 0.011), [(0, 10)]).pair_share == 0


def test_everything_on_auto(owner_client):
    from clipforge.db.base import session_scope

    def clips():
        return owner_client.get("/api/settings").json()["clips"]

    def patch(**body):
        r = owner_client.patch("/api/settings/clips", json=body)
        assert r.status_code == 200, r.text
    assert clips()["full_auto"] is True
    patch(caption_effect="neon")                       # one choice: only that is the owner's
    assert clips()["full_auto"] is False and clips()["color_look"] == "auto"
    patch(color_look="warm")
    patch(full_auto=True)                              # the choices rest, and are not lost
    with session_scope() as db:
        saved = app_settings.get_section(db, "clips")
        used = app_settings.in_force(saved)
    assert (saved.caption_effect, used.caption_effect, used.color_look) == ("neon", "style", "auto")
    patch(full_auto=False)
    assert clips()["caption_effect"] == "neon"
    patch(full_auto=True)
    patch(memes="off")                                 # leaving Auto by one choice does not bring old ones back
    assert (clips()["full_auto"], clips()["memes"], clips()["caption_effect"]) == (False, "off", "style")
    patch(**{k: v for k, v in owner_client.get("/api/settings/auto").json()["memes"].items()})
    assert clips()["memes"] == "auto"


def test_settings_saved_before_keep_the_owners_choices():
    assert app_settings.ClipSettings(edit_style="pill_box").full_auto is False
    assert app_settings.ClipSettings(edit_style="auto", burn_captions=False).full_auto is True


@pytest.mark.parametrize("said, given", [
    ("your name is Raja now", "Raja"), ("tumhara naam Bablu hai", "Bablu"), ("aaj se tumhara naam Guddu hai", "Guddu"),
    ("तुम्हारा नाम राजू है", "राजू"), ("آج سے تمہارا نام گڈو ہے", "گڈو"), ("I'll call you Captain Jack", "Captain Jack"),
    ("tumhara naam kya hai", None), ("तुम्हारा नाम क्या है", None), ("what is your name?", None), ("your name is nice", None), ("make 3 shorts", None)])
def test_giving_it_a_name_in_words(said, given):
    assert companion.new_name(said) == given


def test_only_a_name_at_the_front_is_a_call():
    assert companion.without_name("Raja, make 3 shorts", ["Raja"]) == "make 3 shorts"
    assert companion.without_name("arre raja", ["Raja"]) == ""
    assert companion.without_name("make a short about Raja the king", ["Raja"]) == "make a short about Raja the king"
    assert companion.without_name("Captain Jack post clip 2", ["Captain Jack"]) == "post clip 2"


def test_it_takes_the_name_and_answers_to_it(owner_client):
    chat = owner_client.post("/api/chat/conversations", json={"title": "t"}).json()["id"]

    def say(text):
        return owner_client.post(f"/api/chat/conversations/{chat}/messages", json={"text": text}).json()
    told = say("tumhara naam Bablu hai")
    assert told["meta"]["renamed"] == "Bablu" and "Bablu" in told["content"]
    assert owner_client.get("/api/companion").json()["names"] == ["Bablu"]
    assert say("Bablu")["meta"]["intent"] == "called"
    assert "Main Bablu hoon" in say("Bablu, tumhara naam kya hai")["content"]


def test_names_in_any_letters_are_heard_and_said():
    assert hear.after_name("Raja, stop", ["राजा"]) == "stop"
    assert hear.after_name("Иван stop", ["Иван"]) == "stop"
    assert "Raju" in tts.for_english("I'm राजू now") and tts.for_english("Plain text") == "Plain text"


def test_the_looks_of_the_last_clips_and_another_look(owner_client):
    """The look is kept on the clip; "another look" sends it back; other clips see it."""
    from clipforge.db.base import session_scope
    from clipforge.db.models import Clip, Project
    from clipforge.handlers.media_jobs import recent_looks
    from clipforge.services import clip_edits

    with session_scope() as db:
        project = Project(title="looks", request={})
        db.add(project)
        db.flush()
        a, b = (Clip(project_id=project.id, rank=n, start_s=0, end_s=20, features={"auto_look": {"style": k, "at": f"2026-12-2{n}"}})
                for n, k in ((1, "pill_box"), (2, "rise_up")))
        db.add_all([a, b])
        db.flush()
        assert recent_looks(db, uuid.uuid4(), "style")[:2] == ["rise_up", "pill_box"] and "rise_up" not in recent_looks(db, b.id, "style")[:1]
        clip_edits.edit_clip(db, a, adjust={"another_look": True}, rerender=False)
        assert a.features["look_sent_back"] == "pill_box" and "auto_look" not in a.features and a.features["adjust"] == {"edit_style": "auto"}
        db.rollback()
