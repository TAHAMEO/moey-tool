"""0.8 A: speed and efficiency — speech threads, priority, one core for the app, long-video coverage."""

from __future__ import annotations

import itertools
import os
import subprocess
import sys
from pathlib import Path

import pytest

from clipforge.media import cpu, highlights


# ------------------------------------------------------------------ speech threads
@pytest.mark.parametrize(("physical", "logical", "threads"), [
    (8, 16, 7),  # a big PC: every physical core but one
    (6, 5, 5),   # one core kept for the app: no more threads than the cores left
    (4, 4, 4),   # measured: 3 threads were 30% slower than faster-whisper's own 4 here, so never fewer
    (2, 2, 2),
    (1, 1, 1),
])
def test_auto_speech_threads(monkeypatch, physical, logical, threads):
    monkeypatch.setattr(cpu, "physical_cores", lambda: physical)
    monkeypatch.setattr(cpu, "logical_cores", lambda: logical)
    assert cpu.speech_threads("auto") == threads


def test_a_chosen_thread_count_is_kept_within_the_cores(monkeypatch):
    monkeypatch.setattr(cpu, "logical_cores", lambda: 4)
    assert cpu.speech_threads(2) == 2
    assert cpu.speech_threads("3") == 3
    assert cpu.speech_threads(32) == 4


def test_the_speech_model_is_loaded_with_the_thread_count(monkeypatch):
    """faster-whisper would use 4 threads on any PC; the setting decides now."""
    import faster_whisper

    from clipforge.media import transcription

    made: list[int] = []

    class FakeModel:
        def __init__(self, *_args, cpu_threads: int = 0, **_kwargs):
            made.append(cpu_threads)

    monkeypatch.setattr(faster_whisper, "WhisperModel", FakeModel)
    monkeypatch.setattr(transcription, "speech_threads", lambda: 3)
    transcription.FasterWhisperEngine._models.clear()
    engine = transcription.FasterWhisperEngine()
    engine._load("fake-model", ("cpu", "int8"))
    engine._load("fake-model", ("cpu", "int8"))  # cached: not loaded twice
    monkeypatch.setattr(transcription, "speech_threads", lambda: 5)
    engine._load("fake-model", ("cpu", "int8"))  # the setting changed: loaded again with the new count
    transcription.FasterWhisperEngine._models.clear()
    assert made == [3, 5]


def test_the_environment_setting_still_wins(monkeypatch):
    from clipforge.media import transcription

    monkeypatch.setattr(transcription, "get_settings", lambda: type("S", (), {"faster_whisper_cpu_threads": 6})())
    assert transcription.speech_threads() == 6


# ------------------------------------------------------------------ priority and cores
@pytest.mark.skipif(sys.platform == "win32", reason="nice and sched_setaffinity are the Linux path")
def test_the_media_worker_runs_below_normal_on_all_but_one_core():
    """In a separate process: the test run itself keeps its priority and cores."""
    script = ("import os; from clipforge.media import cpu; print(cpu.lower_priority()); "
              "kept = cpu.leave_one_core(minimum=2); print(os.nice(0)); print(len(os.sched_getaffinity(0)), kept is not None)")
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True).stdout.split()
    assert out[0:2] == ["nice", "10"] and int(out[2]) >= 10
    cores = len(os.sched_getaffinity(0))
    if cores >= 2:
        assert out[3] == str(cores - 1) and out[4] == "True"
    else:
        assert out[4] == "False"


def test_small_pcs_keep_every_core_for_the_work():
    """Below 6 cores a whole core is too large a share to give up (the lower priority keeps the app quick)."""
    if len(os.sched_getaffinity(0)) >= cpu.LEAVE_ONE_CORE_MIN:
        pytest.skip("this machine has enough cores to keep one free")
    assert cpu.leave_one_core() is None


def test_children_inherit_the_lower_priority():
    if sys.platform == "win32":
        pytest.skip("Linux path")
    script = ("import os, subprocess, sys; from clipforge.media import cpu; cpu.lower_priority(); "
              "print(subprocess.run([sys.executable, '-c', 'import os; print(os.nice(0))'], capture_output=True, "
              "text=True).stdout.strip())")
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=True).stdout.strip()
    assert int(out) >= 10  # FFmpeg, yt-dlp and the rest start below normal too


# ------------------------------------------------------------------ long videos
def _long_transcript(hours: float) -> list[dict]:
    topics = ["money", "family", "school", "cricket", "business", "health", "travel", "food", "music", "phones"]
    words, t, n = [], 0.3, 0
    while t < hours * 3600:
        topic = topics[n % len(topics)]
        sentence = f"Here is point {n} about {topic} that really matters to every listener today.".split()
        for token in sentence:
            words.append({"text": token, "start": round(t, 3), "end": round(t + 0.3, 3), "conf": 0.95})
            t += 0.38
        t += 0.6
        n += 1
    return words


def test_a_three_hour_video_is_searched_to_the_end():
    """Before 0.8 the window budget ran out early (about 92 minutes into a long talk): nothing after it could
    become a clip. Now the budget is shared per 10 minutes."""
    words = _long_transcript(3)
    sigs = highlights.SourceSignals(duration=words[-1]["end"] + 1, has_video=False)
    req = highlights.SelectionRequest(count=5, min_s=15, max_s=59)
    stats: dict = {}
    cands = highlights.generate(words, sigs, req, max_windows=900, stats=stats)
    assert len(cands) == 900
    assert stats["window_cap_reached"] is True and "Long video" in stats["window_note"]
    last_half_hour = [c for c in cands if c.start >= 150 * 60]
    assert last_half_hour, "no candidate in the last 30 minutes"
    buckets = {int(c.start // 600) for c in cands}
    assert buckets == set(range(18))  # every 10 minutes of the 3 hours has candidates


def test_short_videos_score_every_window_as_before():
    words = _long_transcript(0.1)
    sigs = highlights.SourceSignals(duration=words[-1]["end"] + 1, has_video=False)
    req = highlights.SelectionRequest(count=2, min_s=15, max_s=30)
    stats: dict = {}
    cands = highlights.generate(words, sigs, req, stats=stats)
    assert "window_cap_reached" not in stats
    assert len(cands) == len(highlights._spans(highlights.prepare(words, sigs, req).idx.sents, req))


def test_an_hour_of_unpunctuated_speech_is_split_without_failing():
    """Vosk and some Urdu transcripts have no punctuation: splitting an hour of it used to recurse once per
    sentence and fail with RecursionError."""
    from clipforge.media import textutils

    words, t = [], 0.0
    for n in range(9000):  # about an hour, a short pause after every 12th word
        words.append({"text": f"word{n}", "start": round(t, 3), "end": round(t + 0.3, 3)})
        t += 0.38 + (0.6 if n % 12 == 11 else 0.0)
    sents = textutils.sentences(words)
    assert sents[0].first == 0 and sents[-1].last == len(words) - 1
    assert all(b.first == a.last + 1 for a, b in itertools.pairwise(sents))  # in order, nothing lost
    assert max(s.last - s.first + 1 for s in sents) <= textutils.MAX_SENTENCE_WORDS


# ------------------------------------------------------------------ progress writes
def test_progress_is_saved_at_most_once_a_second_or_per_percent(monkeypatch):
    from clipforge.db.base import session_scope
    from clipforge.db.models import Job
    from clipforge.jobs import queue

    clock = [1000.0]
    monkeypatch.setattr(queue, "_clock", lambda: clock[0])
    with session_scope() as db:
        job_id = queue.enqueue(db, "test.progress", {}).id

    def saved() -> float:
        with session_scope() as db:
            return db.get(Job, job_id).progress

    queue.set_progress(job_id, progress=0.10)
    assert saved() == pytest.approx(0.10)
    queue.set_progress(job_id, progress=0.104)  # moments later and under 1% more: not written
    assert saved() == pytest.approx(0.10)
    queue.set_progress(job_id, progress=0.104, label="Downloading")  # a new label is always written
    assert saved() == pytest.approx(0.104)
    queue.set_progress(job_id, progress=0.106, label="Downloading")  # the same label again is no news
    assert saved() == pytest.approx(0.104)
    queue.set_progress(job_id, progress=0.12)  # 1.6% more: written at once
    assert saved() == pytest.approx(0.12)
    clock[0] += 1.2
    queue.set_progress(job_id, progress=0.121)  # a second later: written
    assert saved() == pytest.approx(0.121)
    queue.set_progress(job_id, progress=1.0)  # the end is always written
    assert saved() == pytest.approx(1.0)


# ------------------------------------------------------------------ free disk space
def test_work_that_cannot_fit_on_the_disk_stops_with_a_clear_message(monkeypatch):
    from clipforge.storage import space

    gb = 1024 ** 3
    monkeypatch.setattr(space, "_drive", lambda _path: (1, 4 * gb))  # one drive, 4 GB free
    assert space.problem(1 * gb) is None  # 2.5 GB + a margin fits
    short = space.problem(2 * gb)  # 5 GB + a margin does not
    assert short is not None and short.free == 4 * gb and short.needed > 5 * gb
    text = str(short)
    assert "5.5 GB" in text and "4.0 GB is free" in text and "/" not in text and "\\" not in text  # no folder names
    assert space.problem(2 * gb, stored=True) is None  # already on the drive: 1.5× more is enough
    with pytest.raises(space.NotEnoughSpace):
        space.check(3 * gb, stored=True)
    monkeypatch.setattr(space, "_drive", lambda _path: (None, None))
    assert space.problem(500 * gb) is None  # unknown free space: the work goes ahead as before


def test_an_upload_too_big_for_the_disk_is_refused_before_it_starts(owner_client, monkeypatch):
    from clipforge.storage import space

    monkeypatch.setattr(space, "_drive", lambda _path: (1, 10 * 1024 ** 3))
    refused = owner_client.post("/api/uploads", json={"filename": "talk.mp4", "size": 5 * 1024 ** 3})
    assert refused.status_code == 507 and refused.json()["error"]["code"] == "disk_space"
    fine = owner_client.post("/api/uploads", json={"filename": "talk.mp4", "size": 50 * 1024 ** 2})
    assert fine.status_code == 200 and fine.json()["upload_id"]


def test_a_download_announces_its_size_before_it_starts():
    from clipforge.ingestion.public_download import expected_bytes

    assert expected_bytes({"requested_formats": [{"filesize": 700}, {"filesize_approx": 300.4}]}) == 1000
    assert expected_bytes({"filesize": 1234}) == 1234 and expected_bytes({}) == 0


# ------------------------------------------------------------------ a backup before the database is updated
def _data_dir(monkeypatch, path):
    from clipforge.config import get_settings

    monkeypatch.setenv("CLIPFORGE_DATA_DIR", str(path))
    get_settings.cache_clear()


def test_the_database_is_backed_up_before_an_update(monkeypatch, tmp_path, capsys):
    from alembic.config import Config

    from clipforge import cli
    from clipforge.config import get_settings

    _data_dir(monkeypatch, tmp_path)
    try:
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        current, head = cli.pending_migration(config)
        assert current == head and head  # the test database is current: nothing to back up
        assert cli.backup_before_migration(current, head) is None
        assert cli.backup_before_migration(None, head) is None  # an empty database: nothing to keep
        manifest = cli.backup_before_migration("0012", "0013")
        assert manifest and manifest["label"] == "before-update-0012-to-0013" and "memory_export" not in manifest
        dump = tmp_path / "backups" / manifest["name"] / "database.dump"
        listed = subprocess.run(["pg_restore", "--list", str(dump)], capture_output=True, text=True, check=True).stdout
        assert "TABLE public jobs" in listed  # a real, restorable dump
        assert "backed up before the update" in capsys.readouterr().out
    finally:
        get_settings.cache_clear()


def test_without_pg_dump_the_update_still_runs(monkeypatch, tmp_path, capsys):
    from clipforge import cli
    from clipforge.config import get_settings
    from clipforge.handlers import maintenance_jobs

    _data_dir(monkeypatch, tmp_path)

    def missing(*_a, **_kw):
        raise FileNotFoundError("pg_dump")

    monkeypatch.setattr(maintenance_jobs.subprocess, "run", missing)
    try:
        assert cli.backup_before_migration("0012", "0013") is None
        assert "could not back up" in capsys.readouterr().err
        assert not any((tmp_path / "backups").glob("*"))  # no half-made backup left behind
    finally:
        get_settings.cache_clear()


# ------------------------------------------------------------------ WhisperX: models loaded once per job
FAKE_WHISPERX = r'''
import json, sys
from pathlib import Path
args = sys.argv[1:]
loads = Path(args[args.index("--models-dir") + 1]) / "loads.txt"
def load():
    with loads.open("a") as f:
        f.write("load\n")
def words(start):
    return {"language": "en", "words": [{"text": "hello", "start": 0.5, "end": 0.9, "conf": 0.9}]}
if "--serve" in args:
    loaded = False
    print("a library talking on stdout")  # not a reply: ignored
    sys.stdout.flush()
    for line in sys.stdin:
        req = json.loads(line)
        if req["start"] == 666:
            print("CLIPFORGE-REPLY " + json.dumps({"ok": False, "error": "ValueError: bad part"}), flush=True)
            continue
        if req["start"] == 999:
            print("about to crash", file=sys.stderr, flush=True)
            sys.exit(3)
        if not loaded:
            load()
            loaded = True
        Path(req["out"]).write_text(json.dumps(words(req["start"])))
        print("CLIPFORGE-REPLY " + json.dumps({"ok": True}), flush=True)
else:
    load()
    Path(args[args.index("--out") + 1]).write_text(json.dumps(words(0)))
'''


def _fake_whisperx(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from clipforge.media import transcription

    script = tmp_path / "fake_whisperx.py"
    script.write_text(FAKE_WHISPERX)
    engine = transcription.WhisperXEngine()
    monkeypatch.setattr(engine, "_script", lambda: script)
    monkeypatch.setattr(transcription, "get_settings", lambda: SimpleNamespace(
        whisperx_python=sys.executable, models_dir=tmp_path, faster_whisper_model="small"))
    wav = tmp_path / "asr.wav"
    wav.write_bytes(b"")
    return engine, wav, tmp_path / "loads.txt"


def test_whisperx_loads_its_models_once_for_every_part_of_a_job(monkeypatch, tmp_path):
    engine, wav, loads = _fake_whisperx(monkeypatch, tmp_path)
    with engine.session():
        parts = [engine.transcribe(wav, start, start + 300, "en") for start in (0, 300, 600)]
    assert [p[0].start for p in parts] == [0.5, 300.5, 600.5]
    assert loads.read_text().count("load") == 1  # one process, one load, three parts
    engine.transcribe(wav, 0, 300, "en")  # outside a job's session: a process for the part, as before
    assert loads.read_text().count("load") == 2


def test_a_failing_whisperx_part_is_reported_not_hung(monkeypatch, tmp_path):
    from clipforge.media.transcription import TranscriptionUnavailable

    engine, wav, _ = _fake_whisperx(monkeypatch, tmp_path)
    with engine.session():
        with pytest.raises(TranscriptionUnavailable, match="bad part"):
            engine.transcribe(wav, 666, 700, "en")
        assert engine.transcribe(wav, 0, 300, "en")[0].text == "hello"  # the next part still works
        with pytest.raises(TranscriptionUnavailable, match="about to crash"):
            engine.transcribe(wav, 999, 1000, "en")
