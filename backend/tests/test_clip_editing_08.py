"""(0.8) Editing rules around the chosen clips: cutting "matlab / yaani / acha / you know" said on their
own, the three formats in chat, and the "Why this clip" data on each clip."""

from __future__ import annotations

import uuid

from clipforge.brain import intents
from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Project, Source
from clipforge.media import render, speech
from clipforge.services import app_settings


def _timed(tokens: list[tuple[str, float]]) -> list[dict]:
    """Words from (text, pause before it) pairs, 0.3 s each."""
    out, t = [], 0.0
    for text, pause in tokens:
        t += pause
        out.append({"text": text, "start": round(t, 3), "end": round(t + 0.3, 3), "conf": 1.0})
        t += 0.3 + 0.04
    return out


def test_urdu_acha_said_on_its_own_is_cut_but_matlab_inside_a_sentence_stays():
    words = speech.tag_fillers(_timed([("یہ", 0), ("بات", 0), ("ہے۔", 0), ("اچھا،", 0.2), ("تو", 0), ("اس", 0),
                                       ("کا", 0), ("مطلب", 0), ("یہ", 0), ("ہے", 0), ("کہ", 0), ("سب", 0),
                                       ("ٹھیک", 0), ("ہے۔", 0)]), "ur")
    cuts = render._discourse_cuts(words, 0.0, words[-1]["end"])
    acha = next(w for w in words if w["text"] == "اچھا،")
    assert len(cuts) == 1 and cuts[0][0] <= acha["start"] + 0.04 and cuts[0][1] >= acha["end"] - 0.04
    matlab = next(w for w in words if w["text"] == "مطلب")
    assert all(not (a <= matlab["start"] and b >= matlab["end"]) for a, b in cuts)  # it means something here


def test_english_you_know_between_pauses_is_cut_as_one_piece():
    words = speech.tag_fillers(_timed([("It", 0), ("was", 0), ("cold.", 0), ("You", 0.25), ("know,", 0),
                                       ("we", 0.1), ("walked", 0), ("home", 0), ("anyway.", 0)]), "en")
    cuts = render._discourse_cuts(words, 0.0, words[-1]["end"])
    you, know = words[3], words[4]
    assert cuts == [(round(max(words[2]["end"] + 0.01, you["start"] - 0.03), 3),
                     round(min(words[5]["start"] - 0.01, know["end"] + 0.03), 3))]


def test_never_the_first_or_last_word_and_only_when_asked():
    words = speech.tag_fillers(_timed([("Matlab,", 0), ("sab", 0.2), ("theek", 0), ("hai.", 0), ("Acha.", 0.3)]), "ur")
    assert render._discourse_cuts(words, 0.0, words[-1]["end"]) == []  # first and last word
    middle = speech.tag_fillers(_timed([("Sab", 0), ("theek", 0), ("hai.", 0), ("Acha,", 0.3), ("chalo", 0.2),
                                        ("chalte", 0), ("hain.", 0)]), "ur")
    end = middle[-1]["end"] + 0.1
    plain = render.plan_edits(0.0, end, [], middle, remove_silences=False, remove_hesitations=True)
    cut = render.plan_edits(0.0, end, [], middle, remove_silences=False, remove_hesitations=True,
                            remove_discourse=True)
    without = render.plan_edits(0.0, end, [], middle, remove_silences=False, remove_hesitations=False,
                                remove_discourse=True)
    assert len(plain.keep) == 1 and len(without.keep) == 1  # off, or "Cut um and uh" off: nothing cut
    assert len(cut.keep) == 2 and sum(b - a for a, b in cut.keep) < end - 0.25


def test_the_setting_is_on_by_default():
    with session_scope() as db:
        assert app_settings.get_section(db, "clips").cut_discourse_fillers is True


def test_formats_in_chat():
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    cases = {
        f"make extended cuts from {url}": (180.0, 300.0),
        f"one-minute clips from {url}": (60.0, 90.0),
        f"make longer clips from {url}": (60.0, 90.0),
        f"quick clips from {url} please": (15.0, 30.0),
        f"short clips from {url}": (None, None),  # a common way to say "clips": no length is forced
        f"quick clips under 40 seconds from {url}": (None, 40.0),  # an explicit length wins
    }
    for text, (low, high) in cases.items():
        parsed = intents.parse(text)
        assert (parsed.min_seconds, parsed.max_seconds) == (low, high), text


def test_why_this_clip_is_on_each_clip(owner_client):
    with session_scope() as db:
        source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
        db.add(source)
        db.flush()
        project = Project(source_id=source.id, title="p", request={})
        db.add(project)
        db.flush()
        review = {"hook": 8, "standalone": 7, "payoff": 9, "emotion": 5, "novelty": 6, "quotable": 7,
                  "reason": "A clear story with a twist", "score": 7.45}
        db.add(Clip(project_id=project.id, source_id=source.id, rank=1, start_s=0, end_s=30, hook="h",
                    transcript_text="t", scores={"hook": 0.7},
                    features={"duration": 30.0, "wps": 2.6, "ai_review": review, "prompt_kind": "story",
                              "prompt_fit": 0.8, "internal_only": 1, "energy_z": None}))
        project_id = str(project.id)
    detail = owner_client.get(f"/api/projects/{project_id}").json()
    assert detail["access"] is None  # stopped before its access check ({}): the page shows nothing about it
    clip = detail["clips"][0]
    assert clip["why"] == {"ai_review": review, "prompt_kind": "story", "prompt_fit": 0.8, "duration": 30.0,
                           "wps": 2.6}
