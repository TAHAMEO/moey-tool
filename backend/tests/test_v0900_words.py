"""0.9.0: correcting words, the owner's names, covered swear words, names and labels on the picture, framing by hand."""

from __future__ import annotations

import subprocess
import wave

import numpy as np
import pytest

from clipforge.db.models import Clip, OutputPackage, Source
from clipforge.media import render, signs, speech, transcription, wordcare
from clipforge.services import app_settings
from clipforge.services import words as word_service
from clipforge.vendor.autoclip import captions as vcaptions
from clipforge.vendor.autoclip.reframe.croppath import centre_crop
from tests.test_v0880_doctor import _made_here


def say(*pairs) -> list[dict]:
    return [{"text": t, "start": round(i * 0.5, 2), "end": round(i * 0.5 + 0.4, 2), "conf": 0.9} for i, t in enumerate(pairs)]


# ------------------------------------------------------------------ the words themselves
@pytest.mark.parametrize(("heard", "shown"), [
    (["$40", ",000", "gone"], ["$40,000", "gone"]), (["3", ".5", "percent"], ["3.5", "percent"]), (["it", "'s", "fine"], ["it's", "fine"]),
    (["10", ",", "then"], ["10,", "then"]), (["I", "said,", "no"], ["I", "said,", "no"])])
def test_a_number_the_model_split_is_one_word_again(heard, shown):
    out = wordcare.join_split(say(*heard))
    assert [w["text"] for w in out] == shown and out[0]["start"] == 0.0


def test_a_correction_holds_only_where_it_was_made_and_an_empty_one_removes_the_word():
    words = say("Con", "said", "Con,", "um")
    out = wordcare.apply_fixes(words, [{"at": 1.0, "was": "Con,", "now": "Khan,"}, {"at": 1.5, "was": "um", "now": ""}])
    assert [w["text"] for w in out] == ["Con", "said", "Khan,"] and out[2]["fixed"] and out[2]["conf"] == 1.0
    assert words[2]["text"] == "Con,", "the stored transcript isn't touched"


def test_own_names_are_found_when_misheard_but_everyday_words_stay():
    names = [{"word": "Waleed", "heard": []}, {"word": "Sara Khan", "heard": ["Sarah Con"]}, {"word": "Reesan", "heard": []}]
    out = wordcare.apply_names(say("Walid", "met", "Sarah", "Con.", "for", "a", "reason"), names)
    assert " ".join(w["text"] for w in out) == "Waleed met Sara Khan. for a reason"


def test_swear_words_are_covered_as_asked_and_a_beep_knows_where():
    words = say("this", "is", "bullshit", "man")
    assert [w["text"] for w in wordcare.cover(words, "off")] == [w["text"] for w in words]
    starred = wordcare.cover(words, "text")
    assert "*" in starred[2]["text"] and not wordcare.beeps(starred, [(0.0, 2.0)])
    beeped = wordcare.cover(words, "beep")
    ((a, b),) = wordcare.beeps(beeped, [(0.5, 2.0)])  # the clip starts half a second later
    assert 0.4 <= a <= 0.55 and 0.85 <= b <= 1.05
    assert wordcare.cover(words, "text", fine=["bullshit"])[2]["text"] == "bullshit"
    assert "*" in wordcare.cover(words, "text", extra=["man"])[3]["text"]


def test_the_speech_model_is_told_the_names(db):
    engine = transcription.FasterWhisperEngine()
    transcription.listen_for(wordcare.hint([{"word": "Zernio", "heard": []}, {"word": "वलीद", "heard": []}]))
    try:
        assert "Zernio" in (engine.decode_options("en").get("hotwords") or "")
    finally:
        transcription.listen_for("")
    assert (engine.decode_options("en").get("hotwords") or "") == (speech.decoding_hints("en") or "")


# ------------------------------------------------------------------ correcting in the app
def test_a_correction_goes_into_the_text_the_title_and_the_posts_that_are_not_out(db):
    clip, posted = _made_here(db)
    waiting = OutputPackage(clip_id=clip.id, render_id=posted.render_id, platform="instagram", title="The mistake", description="Hiring my friends", caption="My friends!", status="ready")
    db.add(waiting)
    db.commit()
    source = db.get(Source, clip.source_id)
    from clipforge.handlers.media_jobs import load_words

    word = next(w for w in load_words(source.id) if w["text"] == "friends.")
    out = word_service.correct(db, source, [{"at": word["start"], "now": "Franz"}], remember=True)
    assert out["changed"] == 1 and out["clips"] == [str(clip.id)] and out["remembered"] == ["Franz"]
    db.commit()
    db.expire_all()
    clip = db.get(Clip, clip.id)
    assert "hiring my Franz." in clip.transcript_text
    assert db.get(OutputPackage, waiting.id).description == "Hiring my Franz" and db.get(OutputPackage, waiting.id).caption == "My Franz!"
    assert db.get(OutputPackage, posted.id).title.startswith("The mistake"), "a post that is out stays as it is"
    names = app_settings.get_section(db, "words").names
    assert names == [{"word": "Franz", "heard": []}], "an everyday word never becomes a wrong spelling of the name"
    # and back
    word_service.correct(db, db.get(Source, source.id), [{"at": word["start"], "now": None}])
    db.commit()
    assert "hiring my friends." in db.get(Clip, clip.id).transcript_text


def test_the_words_route_corrects_everywhere_and_makes_the_clip_again(owner_client, db):
    clip, _ = _made_here(db)
    view = owner_client.get(f"/api/projects/{clip.project_id}/transcript").json()
    spots = [i for i, w in enumerate(view["words"]) if w[2] in ("I", "I'm")]
    assert len(spots) > 2 and view["fixed"] == []
    at = view["words"][spots[0]][0]
    r = owner_client.put(f"/api/projects/{clip.project_id}/words", json={"changes": [{"at": at, "now": "We"}], "everywhere": True, "remake": "all"})
    assert r.status_code == 200, r.text
    assert r.json()["changed"] == len(spots) and len(r.json()["render_job_ids"]) == 1
    view = owner_client.get(f"/api/projects/{clip.project_id}/transcript").json()
    assert len(view["fixed"]) == len(spots) and not any(w[2] == "I" for w in view["words"])
    assert owner_client.put(f"/api/projects/{clip.project_id}/words", json={"changes": [{"at": 9999, "now": "x"}]}).status_code == 409


def test_the_new_choices_are_checked(owner_client, db):
    clip, _ = _made_here(db)
    ok = owner_client.patch(f"/api/clips/{clip.id}", json={"adjust": {"hook_text": "Never hire friends", "names": [{"name": "Sara", "role": "Founder", "at": 2}],
                                                                       "picture": [{"from": 12, "to": 14, "x": 0.2, "y": 0.5, "zoom": 1.5}], "clean_language": "beep"}})
    assert ok.status_code == 200, ok.text
    db.expire_all()
    stored = db.get(Clip, clip.id).features["adjust"]
    assert stored["picture"][0]["from"] == 12 and stored["names"][0]["name"] == "Sara" and stored["caption_style"] == "karaoke"
    for bad in ({"names": [{"name": ""}]}, {"picture": [{"from": 5, "to": 4}]}, {"picture": [{"zoom": 9}]}, {"hook_text": "x" * 200}):
        assert owner_client.patch(f"/api/clips/{clip.id}", json={"adjust": bad}).status_code == 422, bad


# ------------------------------------------------------------------ on the picture
def test_names_never_overlap_and_stay_inside_the_clip():
    out = signs.times([{"name": "B", "at": 2}, {"name": " A  B ", "at": 0, "seconds": 5}, {"name": "late", "at": 11.5}, {"name": "  "}], 12.0)
    assert [s["name"] for s in out] == ["A B", "B"] and out[1]["at"] >= out[0]["at"] + out[0]["seconds"]
    assert all(s["at"] + s["seconds"] <= 12.0 for s in out)


def test_a_name_stands_clear_of_the_face_and_the_captions(tmp_path):
    import pysubs2

    subs = pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = "1080", "1920"
    subs.styles[vcaptions.STYLE_NAME] = pysubs2.SSAStyle(fontsize=80, marginv=520, alignment=pysubs2.Alignment.BOTTOM_CENTER)
    subs.events.append(pysubs2.SSAEvent(start=0, end=9000, style=vcaptions.STYLE_NAME, text="hello there"))
    subs.save(str(tmp_path / "c.ass"))
    path, placed = signs.add_names(tmp_path / "c.ass", [{"name": "सारा खान", "role": "शिक्षक", "at": 1.0, "seconds": 4.0}], width=1080, height=1920,
                                   accent="#FFE500", faces=lambda a, b: [(0.2, 0.5)])
    assert 0.5 < placed[0]["y"] < 0.64  # the caption's top is at 0.68
    made = pysubs2.load(str(path))
    assert any("सारा खान" in e.text for e in made.events) and made.styles["SignName0"].fontname == "Noto Sans Devanagari"


def test_the_picture_goes_where_the_owner_put_it():
    path = centre_crop(1920, 1080, 20.0)
    done = signs.apply_hand(path, [{"from": 105, "to": 110, "x": 0.0, "y": 0.5, "zoom": 1.0}, {"from": 112, "to": 114, "whole": True}], clip_start=100.0, ratio=9 / 16)
    assert done == [(5.0, 10.0), (12.0, 14.0)]
    assert [(s.start_s, s.end_s) for s in path.segments] == [(0.0, 5.0), (5.0, 10.0), (10.0, 12.0), (12.0, 14.0), (14.0, 20.0)]
    left, whole = path.segments[1], path.segments[3]
    assert left.keyframes[0].x == 0.0 and left.width == path.segments[0].width
    assert whole.fit and (whole.width, whole.height) == (1920, 1080)


@pytest.fixture(scope="module")
def talk(tmp_path_factory):
    out = tmp_path_factory.mktemp("w") / "talk.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=4", "-f", "lavfi", "-i", "sine=frequency=300:d=4",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


def _tone(path, tmp_path, hz: int) -> np.ndarray:
    """How strong a tone is in every tenth of a second."""
    wav = tmp_path / "t.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000", str(wav)], check=True)
    with wave.open(str(wav)) as f:
        x = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(float) / 32768
    n = 1600
    x = x[:len(x) // n * n].reshape(-1, n)
    return np.abs((x * np.exp(-2j * np.pi * hz * np.arange(n) / 16000)).mean(axis=1)) * 2


def test_the_word_is_really_not_heard_and_the_beep_is(talk, tmp_path):
    plan = render.EditPlan(clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)], aspect="9:16", caption_style="none")
    plan.beeps, plan.names, plan.label = [(1.0, 1.5), (2.6, 2.9)], [{"name": "Sara", "role": "", "at": 0.5}], "Part 1 of 2"
    plan.hand_frames = [{"x": 0.1, "y": 0.5, "zoom": 1.5}]
    out = tmp_path / "o.mp4"
    made = render.render(talk, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)
    assert made["beeps"] == 2 and made["names"][0]["name"] == "Sara" and made["hand_frames"] == 1
    voice, beep = _tone(out, tmp_path, 300), _tone(out, tmp_path, 1000)
    assert beep[11:14].min() > 0.05 and beep[27] > 0.05, beep.round(3)
    assert voice[11:14].max() < 0.02 * voice[5], voice.round(3)
    assert beep[[3, 6, 18, 22, 33]].max() < 0.005 and voice[[3, 6, 18, 22, 33]].min() > 0.05
