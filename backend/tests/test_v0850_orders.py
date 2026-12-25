"""0.8.5: the app by plain orders in four spellings, without an AI model, and the steps a model may ask for."""

from __future__ import annotations

import uuid

import pytest

from clipforge.brain import assistant, orders
from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Project, Source
from clipforge.providers import local_ai
from clipforge.services import clip_edits


@pytest.mark.parametrize(("said", "kind", "clips", "values"), [
    ("sab kuch auto kar do", "auto", [], {"full_auto": True}), ("सब कुछ ऑटो कर दो", "auto", [], {"full_auto": True}), ("سب کچھ آٹو کر دو", "auto", [], {"full_auto": True}),
    ("set everything to auto", "auto", [], {"full_auto": True}), ("memes band karo", "look", [], {"memes": "off"}), ("मीम्स बंद करो", "look", [], {"memes": "off"}),
    ("turn off memes", "look", [], {"memes": "off"}), ("memes mat lagao", "look", [], {"memes": "off"}), ("clip 2 mein stickers zyada lagao", "look", [2], {"memes": "more"}),
    ("clip 1 par breaking news template lagao", "look", [1], {"template": "breaking_news"}), ("video ko cinematic bana do", "look", [], {"color_look": "cinematic"}),
    ("clip 1 ko documentary style mein banao", "look", [1], {"edit_style": "documentary"}), ("captions hatao clip 2 se", "look", [2], {"burn_captions": False}), ("duo clip 1 ke captions hatao", "look", [1], {"burn_captions": False}),
    ("clip 1 ka look badlo", "another_look", [1], {}), ("try another look for clip 2", "another_look", [2], {}), ("clip 1 ko wapas pehle jaisa karo", "undo", [1], {}),
    ("isi video se 2 aur shorts banao", "more_clips", [], {}), ("settings kholo", "open", [], {}), ("open templates", "open", [], {}),
    ("ollama connect karo", "connect_ai", [], {}), ("ओलामा कनेक्ट करो", "connect_ai", [], {}), ("ye video cancel karo", "cancel", [], {}), ("panda ban jao", "character", [], {"character": "panda"}),
])
def test_clear_orders_are_read(said, kind, clips, values):
    order = orders.read(said)
    assert order is not None
    assert (order.kind, order.clips, order.values) == (kind, clips, values)


@pytest.mark.parametrize("said", ["band karo", "clip 2 kal 6 baje post karo", "memes kya hote hain", "make 3 shorts from this", "clip 1 ko 5 second chhota karo", "kya tum zoom kar sakte ho?", "sab roko",
                                  "mujhe memes pasand hain", "how do I turn off memes?", "memes band mat karo", "ek aur joke sunao", "yaad rakhna mujhe chai pasand hai", "resume everything",
                                  "sab kuch bhool jao", "you are cool", "make me a video about dogs", "clip 1 delete kar do", "remember that my audience likes fast zooms, use captions", "yaad rakhna memes band karo"])
def test_anything_else_is_left_alone(said):
    assert orders.read(said) is None


@pytest.mark.parametrize(("said", "want", "complete"), [
    ("clip 1 ke memes hata do aur rang garam kar do", [([1], {"memes": "off", "color_look": "warm"})], True),
    ("turn off memes and sound effects", [([], {"memes": "off", "sound_effects": "off"})], True),
    ("clip 2 mein zoom band karo aur captions hatao", [([2], {"word_zoom": "off", "camera_moves": "still", "burn_captions": False})], True),
    ("clip 1 ko warm karo aur clip 2 ko cinematic karo", [([1], {"color_look": "warm"}), ([2], {"color_look": "cinematic"})], True),
    ("clip 1 ke memes hata do, phir title bhi mazedaar rakho", [([1], {"memes": "off"})], False),
    ("ek aur joke sunao", [], False), ("make 3 funny clips from this", [], False), ("clip 1 ka title mazedaar rakho", [], False),
    ("stage clip 1 ke colours bahut dull hain, kuch karo", [([1], {"color_look": "vivid"})], True),
    ("make clip 1 of the kitchen video feel calmer and less busy", [([1], orders._CALM_LOOK)], True),
    ("kitchen clip 1 thodi boring lag rahi hai, isko mazedaar bana do", [([1], orders._LIVELY_LOOK)], True),
])
def test_several_orders_in_one_message(said, want, complete):
    found, all_of_it = orders.read_all(said)
    assert [(o.clips, o.values) for o in found] == want
    assert all_of_it is complete


def _say(client, text):
    conv = client.post("/api/chat/conversations", json={}).json()["id"]
    answer = client.post(f"/api/chat/conversations/{conv}/messages", json={"text": text, "timezone": "Asia/Karachi"})
    assert answer.status_code == 200, answer.text
    return answer.json()


def test_settings_by_word_and_back(owner_client):
    said = _say(owner_client, "memes band karo")
    assert said["meta"]["intent"] == "order"
    assert "हो गया" in said["meta"]["speak"]
    with session_scope() as db:
        from clipforge.services import app_settings
        assert app_settings.get_section(db, "clips").memes == "off"
        assert app_settings.get_section(db, "clips").full_auto is False
    _say(owner_client, "wapas karo")
    with session_scope() as db:
        assert app_settings.get_section(db, "clips").memes == "auto"
    _say(owner_client, "sab kuch auto kar do")
    with session_scope() as db:
        assert app_settings.get_section(db, "clips").full_auto is True


def _project(user=None):
    with session_scope() as db:
        source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
        db.add(source)
        db.flush()
        project = Project(title="Talk", source_id=source.id, status="ready")
        db.add(project)
        db.flush()
        for rank in (1, 2):
            db.add(Clip(project_id=project.id, source_id=source.id, rank=rank, start_s=10.0 * rank, end_s=10.0 * rank + 8, title=f"C{rank}"))
        db.flush()
        return project.id


def test_one_clip_is_changed_and_a_missing_one_is_said(owner_client, monkeypatch):
    calls = []
    monkeypatch.setattr(clip_edits, "edit_clip", lambda db, clip, **kw: calls.append((clip.rank, kw.get("adjust"))))
    _project()
    assert "clip 2" in _say(owner_client, "turn off memes in clip 2")["content"]
    assert calls == [(2, {"memes": "off"})]
    assert "There is no clip 7" in _say(owner_client, "turn off memes in clip 7")["content"]
    assert "Which one?" in _say(owner_client, "try another look")["content"]
    assert len(calls) == 1


def test_open_takes_you_there(owner_client):
    card = _say(owner_client, "settings kholo")["meta"]["cards"][0]
    assert card["href"] == "/settings"
    assert card["go"] is True


def test_a_model_may_use_the_same_steps(owner_client, monkeypatch):
    calls = []
    monkeypatch.setattr(clip_edits, "edit_clip", lambda db, clip, **kw: calls.append((clip.rank, kw.get("adjust"))))
    project = _project()
    with session_scope() as db:
        facts = assistant.project_facts(db, db.get(Project, project))
    me = owner_client.get("/api/auth/me").json()
    user = (me.get("user") or me)["id"]
    plan = assistant.Plan(steps=[{"action": "clip_look", "clip": 1, "look": {"memes": "off", "color_look": "warm", "delete": "yes"}}, {"action": "clip_look", "clip": 2, "look": {"memes": "lots"}}, {"action": "open_page", "page": "templates"}])
    out = assistant.execute(plan, facts, user_id=user, role="owner", from_model=True)
    assert calls == [(1, {"memes": "off", "color_look": "warm"})]
    assert any(c.get("href") == "/templates" for c in out["cards"])
    assert len(out["problems"]) == 2


def test_ollama_by_word(owner_client, monkeypatch):
    monkeypatch.setattr(local_ai, "_probe", lambda entry, timeout: {"running": False, "models": [], "label": "Ollama", "url": entry["url"]})
    assert "ollama.com" in _say(owner_client, "connect ollama")["content"]


def test_a_slow_model_is_said_and_not_asked_twice(owner_client, monkeypatch):
    from clipforge.brain import chat
    from clipforge.providers.hub import NoProviderAvailable

    asked = []

    def slow(*_a, **_k):
        asked.append(1)
        raise NoProviderAvailable("timed out")
    monkeypatch.setattr(chat.hub, "complete", slow)
    monkeypatch.setattr(local_ai, "chat_model_ready", lambda _db: True)
    said = _say(owner_client, "tell me what you think about old trains")["content"]
    assert "slow right now" in said
    assert len(asked) <= 2


def test_a_video_is_found_by_its_name():
    assert orders._named_in("nasa_doc.mp4", {"nasa_doc", "video", "cancel"})
    assert orders._named_in("duo.mp4", {"duo", "clip"})
    assert not orders._named_in("nasa_doc.mp4", {"nasa", "clip"})
    assert not orders._named_in("video.mp4", {"video", "clip"})


def test_a_small_model_does_not_talk_hindi(owner_client, monkeypatch):
    from clipforge.brain import chat
    from clipforge.providers.hub import NoProviderAvailable

    asked = []

    def none_left(task, *_a, **_k):
        asked.append(task)
        raise NoProviderAvailable("none")
    monkeypatch.setattr(chat.hub, "complete", none_left)
    monkeypatch.setattr(local_ai, "chat_model_ready", lambda _db: True)
    said = _say(owner_client, "purani trainon ke baare mein tum kya sochte ho")
    assert "gemma3:4b" in said["content"]
    assert "qwen2.5:3b" in asked[-1].exclude_models


def test_a_numbered_clip_is_an_edit_not_a_new_video():
    from clipforge.brain.intents import wants_edit

    assert wants_edit("make clip 1 of the kitchen video feel calmer")
    assert not wants_edit("make 3 clips from this video")
    assert not wants_edit("make clip 2 public and post it")


def test_quiet_styles_have_quiet_cards():
    from types import SimpleNamespace

    from clipforge.handlers.media_jobs import _extras_onto
    from clipforge.services.app_settings import ClipSettings
    from clipforge.styles import PRESETS

    for style, wanted in (("documentary", "slate"), ("bold_creator", "auto")):
        plan = SimpleNamespace()
        _extras_onto(plan, ClipSettings(), PRESETS[style], text="", style=style)
        assert plan.scene_palette == wanted


def test_a_chat_timeout_does_not_switch_the_local_ai_off(monkeypatch):
    from clipforge.providers import hub as hub_mod
    from clipforge.providers.base import ChatMessage, ProviderError
    from clipforge.providers.hub import Candidate, NoProviderAvailable, TaskSpec

    with session_scope() as db:
        conn, _ = local_ai.connect(db, "ollama", test=False)
        ident = conn.id
    cand = Candidate.__new__(Candidate)
    cand.__dict__.update(connection_id=ident, connection_name="Ollama", model_id="m", is_local=True, provider_type="ollama", price_in=0, price_out=0, price_estimated=False)
    limits, failed = [], []

    class Slow:
        def chat(self, _messages, _model, params):
            limits.append(params.timeout_s)
            raise ProviderError("timeout", "slow")
    hub = hub_mod.ModelHub() if hasattr(hub_mod, "ModelHub") else type(hub_mod.hub)()
    monkeypatch.setattr(hub, "candidates", lambda *_a, **_k: ([cand], []))
    monkeypatch.setattr(hub, "_record_failure", lambda *_a: failed.append(1))
    monkeypatch.setattr(hub_mod, "build_adapter", lambda *_a, **_k: Slow())
    for waiting in (True, False):
        with pytest.raises(NoProviderAvailable):
            hub.complete(TaskSpec("chat_reply", timeout_s=40, waiting=waiting), [ChatMessage("user", "hi")])
    assert limits[0] == 40
    assert limits[1] >= 60
    assert failed == [1]  # only the job in the background counts


def test_a_model_changes_only_what_was_asked():
    def steps():
        return assistant.Plan(steps=[{"action": "clip_look", "clip": 1, "look": {"sound_effects": "off", "color_look": "cinematic"}}, {"action": "edit_clip", "clip": 1, "caption_style": "clean_lower"}])
    kept = assistant._only_asked(steps(), "clip 1 is too noisy, sort it out").steps
    assert [(s.action, s.look) for s in kept] == [("clip_look", {"sound_effects": "off"})]
    assert len(assistant._only_asked(steps(), "clip 1: new colours and captions").steps) == 2
