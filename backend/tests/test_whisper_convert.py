"""(0.8) The numpy-only Whisper converter (media/whisper_convert.py) and the speech model made for Urdu.

The converter was checked once against the published faster-whisper build of whisper-tiny (the same
encoder output, bit for bit, and the same words for 34 English and Urdu recordings; docs/TEST_RESULTS.md).
These tests need no download: a tiny random Whisper with the real layout."""

from __future__ import annotations

import hashlib
import json
import os
import struct
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar

import numpy as np
import pytest

from clipforge.media import models, transcription, whisper_convert
from clipforge.media.whisper_convert import ConversionError


def _write_safetensors(path: Path, arrays: dict[str, np.ndarray], *, dtype_names: dict[str, str] | None = None) -> None:
    header, blobs, offset = {}, [], 0
    for name, array in arrays.items():
        raw = array.tobytes()
        kind = (dtype_names or {}).get(name) or {np.dtype(np.float32): "F32", np.dtype(np.float16): "F16"}[array.dtype]
        header[name] = {"dtype": kind, "shape": list(array.shape), "data_offsets": [offset, offset + len(raw)]}
        blobs.append(raw)
        offset += len(raw)
    text = json.dumps(header).encode()
    path.write_bytes(struct.pack("<Q", len(text)) + text + b"".join(blobs))


def test_safetensors_are_read_without_torch(tmp_path):
    a = np.arange(6, dtype=np.float32).reshape(2, 3)
    b = np.array([1.5, -2.0], dtype=np.float16)
    bf16 = (np.array([3.0, -0.5], dtype=np.float32).view(np.uint32) >> 16).astype(np.uint16)
    _write_safetensors(tmp_path / "w.safetensors", {"a": a, "b": b, "c": bf16}, dtype_names={"c": "BF16"})
    read = whisper_convert.read_safetensors(tmp_path / "w.safetensors")
    assert np.array_equal(read["a"], a) and np.array_equal(read["b"], b)
    assert read["c"].tolist() == [3.0, -0.5]


@pytest.mark.parametrize("damage", ["header", "offsets", "dtype", "short"])
def test_a_broken_weights_file_is_refused(tmp_path, damage):
    path = tmp_path / "w.safetensors"
    if damage == "short":
        path.write_bytes(b"\x01\x02")
    elif damage == "header":
        path.write_bytes(struct.pack("<Q", 10) + b"not json!!" + b"\x00" * 8)
    else:
        info = {"dtype": "F32" if damage == "offsets" else "Q4", "shape": [4], "data_offsets": [0, 16 if damage != "offsets" else 400]}
        text = json.dumps({"x": info}).encode()
        path.write_bytes(struct.pack("<Q", len(text)) + text + b"\x00" * 16)
    with pytest.raises(ConversionError):
        whisper_convert.read_safetensors(path)


def test_vocabulary_is_ordered_and_filled_with_timestamps():
    tok = {"model": {"vocab": {"a": 0, "b": 1, "c": 2}}, "added_tokens": [{"id": 3, "content": "<|endoftext|>"}]}
    assert whisper_convert.vocabulary(tok, 6) == ["a", "b", "c", "<|endoftext|>", "<|0.00|>", "<|0.02|>"]
    assert whisper_convert.vocabulary(tok, 2) == ["a", "b"]
    with pytest.raises(ConversionError):
        whisper_convert.vocabulary({"model": {"vocab": {"a": 0, "c": 2}}}, 3)


def test_feature_settings_come_from_the_nested_processor_config(tmp_path):
    (tmp_path / "processor_config.json").write_text(json.dumps({"feature_extractor": {"feature_size": 128, "n_fft": 400}}))
    assert whisper_convert.feature_config(tmp_path, {})["feature_size"] == 128
    assert whisper_convert.feature_config(tmp_path / "none", {"num_mel_bins": 80})["feature_size"] == 80


def _tiny_whisper(folder: Path, *, d: int = 8, heads: int = 2, vocab: int = 12, mels: int = 4) -> None:
    rng = np.random.default_rng(0)
    w: dict[str, np.ndarray] = {}

    def lin(name: str, out: int, inp: int, bias: bool = True) -> None:
        w[name + ".weight"] = rng.standard_normal((out, inp)).astype(np.float32)
        if bias:
            w[name + ".bias"] = rng.standard_normal(out).astype(np.float32)

    def norm(name: str) -> None:
        w[name + ".weight"], w[name + ".bias"] = np.ones(d, np.float32), np.zeros(d, np.float32)

    def attn(prefix: str) -> None:
        lin(prefix + ".q_proj", d, d)
        lin(prefix + ".k_proj", d, d, bias=False)
        lin(prefix + ".v_proj", d, d)
        lin(prefix + ".out_proj", d, d)

    w["model.encoder.conv1.weight"] = rng.standard_normal((d, mels, 3)).astype(np.float32)
    w["model.encoder.conv1.bias"] = np.zeros(d, np.float32)
    w["model.encoder.conv2.weight"] = rng.standard_normal((d, d, 3)).astype(np.float32)
    w["model.encoder.conv2.bias"] = np.zeros(d, np.float32)
    w["model.encoder.embed_positions.weight"] = rng.standard_normal((10, d)).astype(np.float32)
    norm("model.encoder.layer_norm")
    attn("model.encoder.layers.0.self_attn")
    norm("model.encoder.layers.0.self_attn_layer_norm")
    lin("model.encoder.layers.0.fc1", 2 * d, d)
    lin("model.encoder.layers.0.fc2", d, 2 * d)
    norm("model.encoder.layers.0.final_layer_norm")
    w["model.decoder.embed_tokens.weight"] = rng.standard_normal((vocab, d)).astype(np.float32)
    w["model.decoder.embed_positions.weight"] = rng.standard_normal((6, d)).astype(np.float32)
    norm("model.decoder.layer_norm")
    attn("model.decoder.layers.0.self_attn")
    norm("model.decoder.layers.0.self_attn_layer_norm")
    attn("model.decoder.layers.0.encoder_attn")
    norm("model.decoder.layers.0.encoder_attn_layer_norm")
    lin("model.decoder.layers.0.fc1", 2 * d, d)
    lin("model.decoder.layers.0.fc2", d, 2 * d)
    norm("model.decoder.layers.0.final_layer_norm")
    folder.mkdir(parents=True, exist_ok=True)
    _write_safetensors(folder / "model.safetensors", w)
    (folder / "config.json").write_text(json.dumps({
        "architectures": ["WhisperForConditionalGeneration"], "encoder_layers": 1, "decoder_layers": 1,
        "encoder_attention_heads": heads, "decoder_attention_heads": heads, "vocab_size": vocab, "num_mel_bins": mels}))
    (folder / "generation_config.json").write_text(json.dumps({
        "suppress_tokens": [1, 2], "begin_suppress_tokens": [3], "lang_to_id": {"<|en|>": 5, "<|ur|>": 6},
        "alignment_heads": [[0, 1]]}))
    specials = ["<|endoftext|>", "<|startoftranscript|>", "<|en|>", "<|ur|>"]
    (folder / "tokenizer.json").write_text(json.dumps({
        "model": {"vocab": {t: i for i, t in enumerate("abcd")}},
        "added_tokens": [{"id": 4 + i, "content": c} for i, c in enumerate(specials)]}))


def test_a_whisper_checkpoint_converts_and_loads_in_ctranslate2(tmp_path):
    import ctranslate2

    _tiny_whisper(tmp_path / "hf")
    out = whisper_convert.convert(tmp_path / "hf", tmp_path / "ct2")
    assert {p.name for p in out.iterdir()} >= {"model.bin", "config.json", "tokenizer.json", "preprocessor_config.json"}
    config = json.loads((out / "config.json").read_text())
    assert config["suppress_ids"] == [1, 2] and config["suppress_ids_begin"] == [3]
    assert config["lang_ids"] == [5, 6] and config["alignment_heads"] == [[0, 1]]
    assert json.loads((out / "preprocessor_config.json").read_text())["feature_size"] == 4
    vocab = json.loads((out / "vocabulary.json").read_text())
    assert len(vocab) == 12 and vocab[4:8] == ["<|endoftext|>", "<|startoftranscript|>", "<|en|>", "<|ur|>"]
    assert vocab[8:] == ["<|0.00|>", "<|0.02|>", "<|0.04|>", "<|0.06|>"]
    model = ctranslate2.models.Whisper(str(out), device="cpu", compute_type="int8")
    assert model.n_mels == 4  # loads, with the audio feature size of the checkpoint
    assert not (tmp_path / "ct2.partial").exists()


def test_a_checkpoint_that_is_not_whisper_is_refused(tmp_path):
    _tiny_whisper(tmp_path / "hf")
    (tmp_path / "hf" / "config.json").write_text(json.dumps({"architectures": ["BertModel"]}))
    with pytest.raises(ConversionError):
        whisper_convert.convert(tmp_path / "hf", tmp_path / "ct2")


# ------------------------------------------------------------------ the Urdu model in the app
def test_the_urdu_model_is_never_the_general_model(monkeypatch):
    monkeypatch.setattr(models, "installed_whisper_models", lambda: ["urdu-whisper-turbo", "small"])
    chain = models.whisper_chain()
    assert "urdu-whisper-turbo" not in chain and "small" in chain


def test_urdu_uses_its_own_model_by_default():
    """It beat 0.7.0's 24.3% word errors on our Urdu benchmark (13.55%; the standard model 19.83%)."""
    from clipforge.db.base import session_scope
    from clipforge.services import app_settings

    with session_scope() as db:
        assert app_settings.get_section(db, "clips").urdu_speech_model == "urdu-whisper-turbo"
    assert transcription.language_model_choice("ur") == "urdu-whisper-turbo"
    assert transcription.language_model_choice("en") is None


def test_no_test_downloads_the_real_model(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "faster_whisper_dir", lambda size=None: tmp_path / (size or "general"))
    with pytest.raises(models.ModelUnavailable, match="Could not download"):
        models.install_faster_whisper("urdu-whisper-turbo")


def test_settings_choose_the_urdu_model_only_for_urdu():
    from clipforge.db.base import session_scope
    from clipforge.services import app_settings

    with session_scope() as db:
        app_settings.update_section(db, "clips", {"urdu_speech_model": "urdu-whisper-turbo"})
    assert transcription.language_model_choice("ur") == "urdu-whisper-turbo"
    assert transcription.language_model_choice("en") is None
    assert transcription.language_model_choice(None) is None
    with session_scope() as db:
        app_settings.update_section(db, "clips", {"urdu_speech_model": "standard"})
    assert transcription.language_model_choice("ur") is None


def test_naming_a_model_on_the_command_line_downloads_it(monkeypatch, capsys):
    """`clipforge download-models --whisper-model urdu-whisper-turbo` (the hint a job gives) downloads it,
    without --faster-whisper as well."""
    from clipforge import cli

    asked: list[str] = []
    monkeypatch.setattr(models, "install_faster_whisper", lambda size: asked.append(size) or Path(f"/models/{size}"))
    monkeypatch.setattr(models, "MODELS", {})
    monkeypatch.setattr(transcription, "engines_status",
                        lambda: [{"engine": "faster-whisper", "available": True, "detail": "ready"}])
    assert cli.main(["download-models", "--whisper-model", "urdu-whisper-turbo"]) == 0
    assert asked == ["urdu-whisper-turbo"]
    assert "ok    faster-whisper   urdu-whisper-turbo" in capsys.readouterr().out


def _engine(monkeypatch, *, installed: set[str]):
    from clipforge.db.base import session_scope
    from clipforge.services import app_settings

    with session_scope() as db:
        app_settings.update_section(db, "clips", {"urdu_speech_model": "urdu-whisper-turbo"})
    monkeypatch.setattr(transcription.FasterWhisperEngine, "_model_ref",
                        staticmethod(lambda size: f"/models/{size}" if size in installed else None))
    monkeypatch.setattr(transcription.FasterWhisperEngine, "chosen_model", lambda self: "large-v3-turbo")
    return transcription.FasterWhisperEngine().for_job()


def test_the_engine_uses_the_urdu_model_for_urdu_only(monkeypatch):
    engine = _engine(monkeypatch, installed={"large-v3-turbo", "urdu-whisper-turbo"})
    assert engine.model_label == "large-v3-turbo"
    engine.use_language("ur")
    assert engine.model_label == "urdu-whisper-turbo" and engine.label_for("en") == "large-v3-turbo"
    assert engine.labels() == {"large-v3-turbo", "urdu-whisper-turbo"}
    engine.use_language("en")
    assert engine.model_label == "large-v3-turbo"
    engine.pin("urdu-whisper-turbo")  # a transcript begun with it carries on with it
    assert engine.model_label == "urdu-whisper-turbo"
    shared = transcription.FasterWhisperEngine()
    assert shared._language is None and shared._pinned is None  # the shared engine is untouched
    missing = _engine(monkeypatch, installed={"large-v3-turbo"})
    assert missing.language_model("ur") is None and missing.language_model_missing("ur") == "urdu-whisper-turbo"
    missing.use_language("ur")
    assert missing.model_label == "large-v3-turbo"  # not downloaded: the standard model


class _Ctx:
    from clipforge.jobs.registry import JobContext

    cancelled, stopping, check = JobContext.cancelled, JobContext.stopping, JobContext.check

    def __init__(self):
        self.events, self.progresses = [], []
        self.flags = {"cancel": False, "pause": False, "lost": False, "keep": False}

    def event(self, message, **kw):
        self.events.append(message)

    def progress(self, *a, **kw):
        self.progresses.append(kw.get("message"))


def _transcript():
    from clipforge.db.base import session_scope
    from clipforge.db.models import Source, Transcript

    with session_scope() as db:
        source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
        db.add(source)
        db.flush()
        t = Transcript(source_id=source.id, origin="asr", engine="faster_whisper", model="large-v3-turbo",
                       language="auto", status="running", word_level=True)
        db.add(t)
        db.flush()
        return t.id


def _model_of(transcript_id):
    from clipforge.db.base import session_scope
    from clipforge.db.models import Transcript

    with session_scope() as db:
        return db.get(Transcript, transcript_id).model


def test_the_job_downloads_the_urdu_model_once_and_records_it(monkeypatch):
    from clipforge.handlers import media_jobs

    installed = {"large-v3-turbo"}
    engine = _engine(monkeypatch, installed=installed)

    def install(size, on_progress=None, should_stop=None):
        on_progress(1 << 20, 2 << 20)
        installed.add(size)
        return Path("/models") / size

    monkeypatch.setattr(models, "install_faster_whisper", install)
    monkeypatch.setattr(media_jobs, "get_settings", lambda: SimpleNamespace(auto_download_speech_model=True))
    tid, ctx = _transcript(), _Ctx()
    media_jobs._language_model(ctx, engine, tid, "large-v3-turbo", "ur", begun=False)
    assert engine.model_label == "urdu-whisper-turbo" and _model_of(tid) == "urdu-whisper-turbo"
    assert any("Downloaded the urdu-whisper-turbo" in e for e in ctx.events)
    assert any("1 of 2 MB" in (m or "") for m in ctx.progresses)


def test_a_failed_download_keeps_the_standard_model(monkeypatch):
    from clipforge.handlers import media_jobs

    engine = _engine(monkeypatch, installed={"large-v3-turbo"})

    def fail(size, on_progress=None, should_stop=None):
        raise models.ModelUnavailable("no network")

    monkeypatch.setattr(models, "install_faster_whisper", fail)
    monkeypatch.setattr(media_jobs, "get_settings", lambda: SimpleNamespace(auto_download_speech_model=True))
    tid, ctx = _transcript(), _Ctx()
    media_jobs._language_model(ctx, engine, tid, "large-v3-turbo", "ur", begun=False)
    assert engine.model_label == "large-v3-turbo" and _model_of(tid) == "large-v3-turbo"
    assert any("standard model is used" in e for e in ctx.events)


def test_a_begun_transcript_carries_on_with_its_model(monkeypatch):
    from clipforge.handlers import media_jobs

    engine = _engine(monkeypatch, installed={"large-v3-turbo", "urdu-whisper-turbo"})
    tid, ctx = _transcript(), _Ctx()
    media_jobs._language_model(ctx, engine, tid, "large-v3-turbo", "ur", begun=True)
    assert engine.model_label == "large-v3-turbo" and _model_of(tid) == "large-v3-turbo"


# ------------------------------------------------------------------ downloading the model
@pytest.fixture
def file_server():
    """A local web server for files, with byte ranges (as the model host serves them)."""

    class Files(BaseHTTPRequestHandler):
        files: ClassVar[dict[str, bytes]] = {}
        asked: ClassVar[list[tuple[str, str | None]]] = []

        def do_GET(self):
            name = self.path.rsplit("/", 1)[-1]
            self.asked.append((name, self.headers.get("Range")))
            data = self.files.get(name)
            if data is None:
                self.send_error(404)
                return
            start = int(self.headers["Range"][6:].split("-")[0]) if self.headers.get("Range") else 0
            self.send_response(206 if start else 200)
            if start:
                self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
            self.send_header("Content-Length", str(len(data) - start))
            self.end_headers()
            try:
                self.wfile.write(data[start:])
            except (BrokenPipeError, ConnectionResetError):
                pass  # the client stopped reading

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", Files
    finally:
        server.shutdown()
        server.server_close()


def test_a_download_is_checked_continued_and_stoppable(tmp_path, file_server):
    base, served = file_server
    data = os.urandom(3 << 20)
    served.files["weights.bin"] = data
    sha256, seen = hashlib.sha256(data).hexdigest(), []
    answers = iter([False, False] + [True] * 5)  # stop after the second MB
    with pytest.raises(models.DownloadStopped):
        models._fetch(f"{base}/weights.bin", tmp_path / "weights.bin", len(data), sha256, report=seen.append,
                      should_stop=lambda: next(answers))
    part = tmp_path / "weights.bin.part"
    assert part.stat().st_size == 2 << 20 and not (tmp_path / "weights.bin").exists()  # kept, not used
    models._fetch(f"{base}/weights.bin", tmp_path / "weights.bin", len(data), sha256, report=seen.append)
    assert served.asked[-1] == ("weights.bin", f"bytes={2 << 20}-")  # carried on from the part
    assert (tmp_path / "weights.bin").read_bytes() == data and not part.exists() and seen[-1] == len(data)
    with pytest.raises(models.ModelUnavailable, match="SHA-256"):  # not the published file: removed
        models._fetch(f"{base}/weights.bin", tmp_path / "other.bin", len(data), "0" * 64, report=seen.append)
    assert not (tmp_path / "other.bin").exists() and not (tmp_path / "other.bin.part").exists()


def test_the_urdu_model_is_downloaded_checked_and_converted(tmp_path, monkeypatch, file_server):
    import huggingface_hub

    base, served = file_server
    _tiny_whisper(tmp_path / "hf")
    files = {path.name: path.read_bytes() for path in (tmp_path / "hf").iterdir()}
    served.files.update(files)
    monkeypatch.setitem(models.CONVERTED_WHISPER, "urdu-whisper-turbo", {
        "repo": "someone/urdu", "revision": "abc123", "language": "ur", "licence": "CC BY-SA 4.0",
        "files": {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in files.items()}})
    monkeypatch.setattr(huggingface_hub, "hf_hub_url",
                        lambda repo, name, revision=None: f"{base}/{repo}/resolve/{revision}/{name}")
    monkeypatch.setattr(models, "faster_whisper_dir", lambda size=None: tmp_path / "models" / (size or "general"))
    progress: list[tuple[int, int]] = []
    path = models.install_faster_whisper("urdu-whisper-turbo", on_progress=lambda done, total: progress.append((done, total)))
    assert path == tmp_path / "models" / "urdu-whisper-turbo" and models.faster_whisper_installed("urdu-whisper-turbo")
    assert not (tmp_path / "models" / "urdu-whisper-turbo.download").exists()  # the weights go once converted
    assert progress[-1] == (sum(map(len, files.values())),) * 2
    assert models.install_faster_whisper("urdu-whisper-turbo") == path  # installed: nothing downloaded again
    assert len(served.asked) == len(files)


def test_one_download_at_a_time(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "faster_whisper_dir", lambda size=None: tmp_path / (size or "general"))
    (tmp_path / "urdu-whisper-turbo.download").mkdir()
    other = models._download_lock("urdu-whisper-turbo")
    other.acquire()  # another video is downloading it
    try:
        began = time.monotonic()
        with pytest.raises(models.DownloadStopped):  # waits for it, and stops when asked
            models.install_faster_whisper("urdu-whisper-turbo", should_stop=lambda: time.monotonic() - began > 1.2)
        assert models.discard_download("urdu-whisper-turbo") is False  # in use: left alone
        assert (tmp_path / "urdu-whisper-turbo.download").is_dir()
    finally:
        other.release()
    assert models.discard_download("urdu-whisper-turbo") is True
    assert not (tmp_path / "urdu-whisper-turbo.download").exists()


@pytest.mark.parametrize("flag", ["cancel", "pause", "keep"])
def test_stop_and_pause_work_while_the_model_downloads(monkeypatch, flag):
    from clipforge.handlers import media_jobs
    from clipforge.jobs.registry import Cancelled, PauseRequested

    def install(size, on_progress=None, should_stop=None):
        while not should_stop():
            time.sleep(0.02)
        raise models.DownloadStopped()

    discarded: list[str] = []
    monkeypatch.setattr(models, "install_faster_whisper", install)
    monkeypatch.setattr(models, "discard_download", lambda size: discarded.append(size) or True)
    ctx = _Ctx()
    flags = {"cancel": {"cancel": True}, "pause": {"pause": True}, "keep": {"cancel": True, "keep": True}}[flag]
    threading.Timer(0.3, lambda: ctx.flags.update(flags)).start()
    began = time.monotonic()
    with pytest.raises(PauseRequested if flag == "pause" else Cancelled):
        media_jobs._model_download(ctx, "urdu-whisper-turbo", lambda done, total: None)
    assert time.monotonic() - began < 2.0
    assert discarded == (["urdu-whisper-turbo"] if flag == "cancel" else [])  # Pause or Keep: kept for next time
