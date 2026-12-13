"""(0.8) Cold open: a strong 1-3 s line from later in the clip plays first, then the clip from its
start. Three options are kept on the clip so the owner can pick another or turn it off."""

from __future__ import annotations

import json
import subprocess
import uuid

import numpy as np

from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Project, Source
from clipforge.handlers import media_jobs
from clipforge.handlers.media_jobs import reorder_keep, shorts_stage
from clipforge.media import render
from clipforge.services import app_settings, clip_edits
from clipforge.shorts import hook as shook
from tests.test_shorts import words_for

STORY = ("So I started my first business when I was nineteen. I had no money and no plan. "
         "I rented a tiny office above a bakery and I sold websites door to door. "
         "Then one Tuesday I lost my biggest client, and I had two weeks of cash left. "
         "Why would anyone keep going after that? Because I'd learned one thing that week. "
         "Nobody buys a website, they buy more customers. "
         "So I changed one line on my pitch and the next month we doubled our sales.")


def _story():
    words = words_for(STORY)
    return words, words[-1]["end"] + 0.1


def _cfg(**changes):
    with session_scope() as db:
        app_settings.update_section(db, "shorts", {"cold_open": True, **changes})
        return app_settings.get_section(db, "shorts")


def test_options_are_strong_lines_from_later_in_the_clip():
    words, end = _story()
    options = shook.cold_open_options(words, 0.0, end, has_video=False)
    assert 1 <= len(options) <= 3
    assert options[0]["text"] == "Why would anyone keep going after that?"
    assert [o["score"] for o in options] == sorted((o["score"] for o in options), reverse=True)
    last_sentence = next(w for w in words if w["text"] == "changed")["start"]
    for n, o in enumerate(options):
        assert 0.8 <= o["end"] - o["start"] <= 3.0 + 0.25
        assert o["start"] >= 5.0 - 0.1                       # never one of the first seconds
        assert o["end"] <= last_sentence                     # the payoff stays at the end
        for other in options[n + 1:]:                        # no two options overlap
            assert o["end"] <= other["start"] or o["start"] >= other["end"]


def test_lines_that_give_the_answer_away_rank_low():
    line, reasons = shook._line_strength("That's why it works so well for everyone.")
    question, _ = shook._line_strength("Why would anyone keep going after that?")
    assert "gives the answer away" in reasons and line < question


def test_the_cold_open_plays_first_then_the_clip_from_its_start():
    words, end = _story()
    out = shorts_stage(words, {}, 0.0, end, has_video=False, scores={}, cfg=_cfg())
    record = out["record"]["cold_open"]
    line = record["options"][0]
    assert record["applied"]["start"] == line["start"] and record["choice"] == "auto"
    assert out["reorder"] == [(line["start"], line["end"]), (0.0, end)]
    assert out["plan_options"]["fade_in"] is False
    assert record["opening_score"] >= record["own_opening_score"]

    # The render: the line's pieces come first, then the whole clip (the line is heard again in place).
    plan = render.plan_edits(0.0, end, [], words, remove_silences=False, remove_hesitations=False)
    keep = reorder_keep(plan.keep, out["reorder"])
    assert keep[0][0] == line["start"] and abs(keep[0][1] - line["end"]) < 0.06
    total = sum(b - a for a, b in keep)
    assert abs(total - ((line["end"] - line["start"]) + sum(b - a for a, b in plan.keep))) < 0.1
    heard = [w.text for w in render.remap_words(words, keep)]
    assert heard[:7] == ["Why", "would", "anyone", "keep", "going", "after", "that?"]
    assert heard[7:10] == ["So", "I", "started"]


def test_the_rendered_short_opens_on_the_line_then_plays_the_clip(tmp_path):
    """A real render: blue for 6 s, then red. The cold open (6.5-7.5 s, red) comes first, then the
    clip from 0 s (blue), and the red end again; the Short is 1 s longer."""
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=blue:size=640x360:rate=25:duration=6",
                    "-f", "lavfi", "-i", "color=c=red:size=640x360:rate=25:duration=2",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=8",
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(src)], check=True, timeout=120)
    plan = render.plan_edits(0.0, 8.0, [], [], remove_silences=False, aspect="9:16", burn_captions=False,
                             punch_in=False, fade_in=False)
    plan.keep = reorder_keep(plan.keep, [(6.5, 7.5), (0.0, 8.0)])
    out = tmp_path / "short.mp4"
    render.render(src, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)
    duration = float(json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(out)],
        check=True, capture_output=True).stdout)["format"]["duration"])

    def colour(t: float) -> str:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-vf",
                              "scale=36:64", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True,
                             capture_output=True).stdout
        r, _g, b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).mean(axis=0)
        return "red" if r > b + 60 else "blue" if b > r + 60 else "mixed"

    assert abs(duration - 9.0) < 0.25
    assert [colour(t) for t in (0.3, 2.0, 6.0, 8.6)] == ["red", "blue", "blue", "red"]


def test_off_and_a_picked_line_are_respected():
    words, end = _story()
    cfg = _cfg()
    off = shorts_stage(words, {}, 0.0, end, has_video=False, scores={}, cfg=cfg, cold_open_choice="off")
    assert off["reorder"] is None and off["record"]["cold_open"]["applied"] is None
    assert off["record"]["cold_open"]["options"]  # still offered, to switch back on
    second = off["record"]["cold_open"]["options"][1]
    picked = shorts_stage(words, {}, 0.0, end, has_video=False, scores={}, cfg=cfg,
                          cold_open_choice={"start": second["start"], "end": second["end"]})
    assert picked["record"]["cold_open"]["choice"] == "picked"
    assert picked["reorder"][0] == (second["start"], second["end"])
    # A pick that is no longer inside the clip (its bounds changed): the best line instead, and why.
    gone = shorts_stage(words, {}, 0.0, end, has_video=False, scores={}, cfg=cfg,
                        cold_open_choice={"start": end + 5, "end": end + 7})
    assert gone["reorder"][0][0] == gone["record"]["cold_open"]["options"][0]["start"]
    assert "no longer inside" in gone["record"]["cold_open"]["note"]


def test_no_cold_open_when_the_clips_own_opening_is_stronger():
    script = ("Why do ninety percent of startups fail in their first year? Nobody tells you the real reason. "
              "We had a small team. We worked in a small room. We met on Mondays. We sold to small shops. "
              "It was fine for a while and then it ended.")
    words = words_for(script)
    end = words[-1]["end"] + 0.1
    out = shorts_stage(words, {}, 0.0, end, has_video=False, scores={}, cfg=_cfg())
    record = out["record"]["cold_open"]
    assert out["reorder"] is None and record["applied"] is None
    assert "already hooks" in record["note"]


def test_switched_off_by_default_and_never_on_top_of_a_reordered_opening():
    words, end = _story()
    with session_scope() as db:
        cfg = app_settings.get_section(db, "shorts")
    assert cfg.cold_open is False
    plain = shorts_stage(words, {}, 0.0, end, has_video=False, scores={}, cfg=cfg)
    assert plain["reorder"] is None and "cold_open" not in plain["record"]
    out = {"start": 0.0, "end": end, "plan_options": {}, "record": {}, "reorder": [(20.0, 22.0), (0.0, end)]}
    media_jobs.cold_open(out, words, {}, has_video=False, cfg=_cfg())
    assert out["reorder"] == [(20.0, 22.0), (0.0, end)]
    assert "own question" in out["record"]["cold_open"]["note"]


def test_a_failure_never_stops_the_clip(monkeypatch):
    words, end = _story()

    def boom(*a, **k):
        raise RuntimeError("broken")

    monkeypatch.setattr(shook, "cold_open_options", boom)
    out = shorts_stage(words, {}, 0.0, end, has_video=False, scores={}, cfg=_cfg())
    assert out["reorder"] is None and "failed" in out["record"]["cold_open"]["note"]


def test_energy_and_reactions_lift_a_line():
    words, end = _story()
    line = next(w for w in words if w["text"] == "Nobody")
    loud = [-30.0] * int(end / 0.5 + 2)
    for i in range(int(line["start"] / 0.5), int(line["start"] / 0.5) + 6):
        loud[i] = -18.0
    events = [{"t": line["start"] + 3.0, "laughter": 0.8}]
    plain = {o["text"]: o for o in shook.cold_open_options(words, 0.0, end, has_video=False)}
    lifted = {o["text"]: o for o in shook.cold_open_options(words, 0.0, end, has_video=False, levels_db=loud,
                                                            events=events)}
    key = "Nobody buys a website, they buy more customers."
    assert lifted[key]["line_score"] > plain[key]["line_score"]
    assert {"said with energy", "the audience reacts"} <= set(lifted[key]["reasons"])


# ------------------------------------------------------------------ picking another option
def _clip(db, *, shorts=None) -> Clip:
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
    db.add(source)
    db.flush()
    project = Project(source_id=source.id, title="p", request={})
    db.add(project)
    db.flush()
    clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=10.0, end_s=40.0, hook="h",
                transcript_text="t", scores={}, features={}, shorts=shorts or {})
    db.add(clip)
    db.flush()
    return clip


def test_picking_a_cold_open_is_stored_on_the_clip():
    with session_scope() as db:
        app_settings.update_section(db, "shorts", {"cold_open": True})
        clip = _clip(db, shorts={"cold_open": {"options": []}})
        clip_edits.edit_clip(db, clip, cold_open={"start": 20.0, "end": 22.5}, rerender=False)
        assert clip.shorts["cold_open_choice"] == {"start": 20.0, "end": 22.5}
        assert clip.shorts["cold_open"] == {"options": []}  # the stored options stay
        clip_edits.edit_clip(db, clip, cold_open="off", rerender=False)
        assert clip.shorts["cold_open_choice"] == "off"
        clip_edits.edit_clip(db, clip, cold_open="auto", rerender=False)
        assert "cold_open_choice" not in clip.shorts


def test_the_api_checks_the_setting_and_the_range(owner_client):
    with session_scope() as db:
        clip_id = str(_clip(db).id)
    r = owner_client.patch(f"/api/clips/{clip_id}", json={"cold_open": "off", "rerender": False})
    assert r.status_code == 409 and r.json()["error"]["code"] == "cold_open_off"
    with session_scope() as db:
        app_settings.update_section(db, "shorts", {"cold_open": True})
    r = owner_client.patch(f"/api/clips/{clip_id}", json={"cold_open": {"start": 5.0, "end": 7.0}, "rerender": False})
    assert r.status_code == 400 and r.json()["error"]["code"] == "cold_open_range"  # starts before the clip
    r = owner_client.patch(f"/api/clips/{clip_id}", json={"cold_open": {"start": 20.0, "end": 29.0}, "rerender": False})
    assert r.status_code == 400  # longer than 6 s
    r = owner_client.patch(f"/api/clips/{clip_id}", json={"cold_open": "sideways", "rerender": False})
    assert r.status_code == 422
    r = owner_client.patch(f"/api/clips/{clip_id}", json={"cold_open": {"start": 20.0, "end": 22.0}, "rerender": False})
    assert r.status_code == 200, r.text
    with session_scope() as db:
        assert db.get(Clip, uuid.UUID(clip_id)).shorts["cold_open_choice"] == {"start": 20.0, "end": 22.0}
