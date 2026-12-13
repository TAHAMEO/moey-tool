"""Registry of local model files with integrity pinning.

Models are fetched only from their publishers' official hosts and verified by
size and SHA-256 before use. Hashes were recorded from the official files on
first retrieval (Google does not publish digests for these bundles; DeepFilterNet's
archive is fetched at a fixed commit of its publisher's repository), so any
later substitution is detected.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)

_BASE = "https://storage.googleapis.com/mediapipe-models"


@dataclass(frozen=True)
class ModelSpec:
    key: str
    filename: str
    url: str
    sha256: str
    size: int
    description: str
    license: str = "Apache-2.0"
    #: The folder under the models directory it is kept in.
    folder: str = "mediapipe"


MODELS: dict[str, ModelSpec] = {
    "face_landmarker": ModelSpec(
        "face_landmarker", "face_landmarker.task",
        f"{_BASE}/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
        "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff", 3758596,
        "MediaPipe face landmarks (reframing, active-speaker cue)",
    ),
    "face_detector": ModelSpec(
        "face_detector", "blaze_face_short_range.tflite",
        f"{_BASE}/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite",
        "b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f", 229746,
        "MediaPipe BlazeFace short-range detector (thumbnails, visual scoring)",
    ),
    "text_embedder": ModelSpec(
        "text_embedder", "universal_sentence_encoder.tflite",
        f"{_BASE}/text_embedder/universal_sentence_encoder/float32/1/universal_sentence_encoder.tflite",
        "89ad3c74175dd8caa398cc22b657296d94302d20c525c12b58b29420f7249749", 6120274,
        "Universal Sentence Encoder (local semantic embeddings for memory and knowledge)",
    ),
    "yamnet": ModelSpec(
        "yamnet", "yamnet.tflite",
        f"{_BASE}/audio_classifier/yamnet/float32/1/yamnet.tflite",
        "4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf", 4126810,
        "YAMNet audio events (laughter, applause, music) for highlight scoring",
    ),
    # 0.8.1: the publisher's ONNX export of DeepFilterNet3 at a fixed commit (code and weights MIT or
    # Apache-2.0, README "License"), for cleaning noise from under speech (media/denoise.py).
    "deepfilternet3": ModelSpec(
        "deepfilternet3", "DeepFilterNet3_onnx.tar.gz",
        ("https://raw.githubusercontent.com/Rikorose/DeepFilterNet/7b14b895fe7fc42cab72b4a4c1e49c982bd6404b/"
         "models/DeepFilterNet3_onnx.tar.gz"),
        "c94d91f70911001c946e0fabb4aa9adc37045f45a03b56008cb0c8244cb63616", 7983136,
        "DeepFilterNet3 noise removal under speech (Shorts' sound)",
        license="MIT OR Apache-2.0", folder="deepfilternet",
    ),
}

_lock = threading.Lock()


class ModelUnavailable(RuntimeError):
    pass


def model_path(key: str) -> Path:
    spec = MODELS[key]
    return get_settings().models_dir / spec.folder / spec.filename


def _verify(path: Path, spec: ModelSpec) -> bool:
    if not path.exists() or path.stat().st_size != spec.size:
        return False
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest == spec.sha256


_verified: set[str] = set()


def is_available(key: str) -> bool:
    if key in _verified:
        return True
    ok = _verify(model_path(key), MODELS[key])
    if ok:
        _verified.add(key)
    return ok


def ensure(key: str) -> Path:
    """Return a verified local path, downloading from the official host if needed."""
    spec = MODELS[key]
    path = model_path(key)
    with _lock:
        if is_available(key):
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".part")
        log.info("Downloading model %s from %s", key, spec.url)
        try:
            with httpx.stream("GET", spec.url, timeout=120, follow_redirects=True) as response:
                response.raise_for_status()
                with open(tmp, "wb") as handle:
                    handle.writelines(response.iter_bytes(1 << 20))
        except httpx.HTTPError as exc:
            tmp.unlink(missing_ok=True)
            raise ModelUnavailable(f"Could not download {key}: {exc}") from exc
        if not _verify(tmp, spec):
            tmp.unlink(missing_ok=True)
            raise ModelUnavailable(f"Integrity check failed for {key}; file discarded")
        tmp.replace(path)
        _verified.add(key)
        return path


#: What a missing libEGL costs, and the fix (deploy/docker/backend.Dockerfile installs these).
EGL_EFFECT = ("Faces aren't found (framing, split screen, thumbnails) and memory search matches words, "
              "not meaning.")
EGL_FIX = "Install the graphics libraries MediaPipe needs: sudo apt-get install libegl1 libgles2 libgl1"


def mediapipe_runtime_problem() -> str | None:
    """Why MediaPipe (face detection, text meaning) can't run here, or None. On Linux it needs
    libEGL; without it CLIPFORGE carries on with simpler fallbacks, so this makes the gap visible."""
    if not sys.platform.startswith("linux"):
        return None
    import ctypes

    try:
        ctypes.CDLL("libEGL.so.1")
    except OSError as exc:
        return f"{exc}. {EGL_FIX}"
    return None


def status() -> list[dict]:
    return [
        {"key": s.key, "description": s.description, "available": is_available(s.key), "license": s.license}
        for s in MODELS.values()
    ]


# ------------------------------------------------------------------ speech model
VOSK_MODEL = "vosk-model-en-us-0.22"
VOSK_URL = f"https://alphacephei.com/vosk/models/{VOSK_MODEL}.zip"
VOSK_MANIFEST = Path(__file__).with_name("manifests") / f"{VOSK_MODEL}.sha256"
_VOSK_MAX_ZIP = 3 * 1024**3


def _vosk_manifest() -> dict[str, str]:
    entries = {}
    for line in VOSK_MANIFEST.read_text(encoding="utf-8").splitlines():
        digest, _, name = line.partition("  ")
        if digest and name:
            entries[name] = digest
    return entries


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_vosk_dir(root: Path) -> list[str]:
    """Return problems (empty when every file matches the pinned manifest)."""
    problems = []
    for name, digest in _vosk_manifest().items():
        path = root / name
        if not path.is_file():
            problems.append(f"missing {name}")
        elif _sha256_file(path) != digest:
            problems.append(f"checksum mismatch {name}")
    return problems


def _safe_extract(zip_path: Path, dest: Path) -> None:
    import zipfile

    dest = dest.resolve()
    with zipfile.ZipFile(zip_path) as archive:
        for member in archive.infolist():
            target = (dest / member.filename).resolve()
            if not target.is_relative_to(dest):  # zip-slip guard
                raise ModelUnavailable(f"Refusing unsafe path in archive: {member.filename}")
        archive.extractall(dest)


class _Progress:
    """Logs a long download's progress every 5 % (or every 30 s): size, speed and time left."""

    def __init__(self, label: str, total: int) -> None:
        import time

        self.label, self.total, self._time = label, total, time.monotonic
        self.started = self.last_log = self._time()
        self.next_percent = 5
        self.base: int | None = None

    def update(self, done: int) -> None:
        now = self._time()
        if self.base is None:  # a download that carries on starts with what arrived before: not this speed
            self.base, self.started = done, now
        percent = int(100 * done / self.total) if self.total else 0
        if percent < self.next_percent and now - self.last_log < 30:
            return
        self.last_log = now
        self.next_percent = percent + 5
        speed = (done - self.base) / max(now - self.started, 0.001)
        if self.total and not speed:
            log.info("%s: %d%% (%d of %d MB, carrying on)", self.label, percent, done >> 20, self.total >> 20)
        elif self.total:
            left = (self.total - done) / max(speed, 1)
            log.info("%s: %d%% (%d of %d MB, %.1f MB/s, about %d min left)", self.label, percent,
                     done >> 20, self.total >> 20, speed / (1 << 20), int(left // 60) + 1)
        else:
            log.info("%s: %d MB (%.1f MB/s)", self.label, done >> 20, speed / (1 << 20))


def install_vosk(source: str | None = None) -> Path:
    """Install the English Vosk model, verified file-by-file against the pinned manifest.

    ``source`` may be a local .zip or an extracted folder (offline installs);
    otherwise the publisher's official archive is downloaded.
    """
    import shutil
    import tempfile

    root = get_settings().models_dir / "vosk"
    final = root / VOSK_MODEL
    if final.is_dir() and not verify_vosk_dir(final):
        return final
    root.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(dir=root, prefix=".staging-"))
    try:
        if source and Path(source).is_dir():
            candidate = Path(source)
        else:
            zip_path = Path(source) if source else staging / f"{VOSK_MODEL}.zip"
            if not source:
                log.info("Downloading %s (about 1.8 GB)", VOSK_URL)
                size = 0
                try:
                    with httpx.stream("GET", VOSK_URL, timeout=httpx.Timeout(120, connect=20), follow_redirects=True) as response:
                        response.raise_for_status()
                        total = int(response.headers.get("content-length") or 0)
                        progress = _Progress("Speech model", total)
                        with open(zip_path, "wb") as handle:
                            for chunk in response.iter_bytes(1 << 20):
                                size += len(chunk)
                                if size > _VOSK_MAX_ZIP:
                                    raise ModelUnavailable("Download is larger than expected; aborted")
                                handle.write(chunk)
                                progress.update(size)
                except httpx.HTTPError as exc:
                    raise ModelUnavailable(f"Could not download {VOSK_URL}: {exc}") from exc
            _safe_extract(zip_path, staging / "x")
            candidate = staging / "x" / VOSK_MODEL
            if not candidate.is_dir():  # archive without the top-level folder
                candidate = staging / "x"
        problems = verify_vosk_dir(candidate)
        if problems:
            raise ModelUnavailable("Speech model failed verification: " + "; ".join(problems[:5]))
        if final.exists():
            shutil.rmtree(final)
        if candidate.is_relative_to(staging):
            candidate.replace(final)
        else:
            shutil.copytree(candidate, final)
        return final
    finally:
        shutil.rmtree(staging, ignore_errors=True)


# ---------------------------------------------------------- faster-whisper speech model
#: Approximate download sizes (MB), used for progress when the hub does not report sizes.
WHISPER_SIZES_MB = {"tiny": 75, "tiny.en": 75, "base": 145, "base.en": 145, "small": 484, "small.en": 484,
                    "medium": 1530, "medium.en": 1530, "large-v3-turbo": 1620, "turbo": 1620,
                    "distil-large-v3": 1510, "distil-large-v3.5": 1510, "large-v2": 3090, "large-v3": 3090,
                    "large": 3090}
#: Relative accuracy of faster-whisper models (higher is better), used to pick among installed ones.
WHISPER_RANK = {"tiny": 1, "tiny.en": 1, "base": 2, "base.en": 2, "small": 3, "small.en": 3,
                "distil-small.en": 3, "medium": 4, "medium.en": 4, "distil-medium.en": 4, "distil-large-v2": 4,
                "distil-large-v3": 5, "distil-large-v3.5": 5, "large-v1": 5, "large-v2": 6, "large-v3-turbo": 6,
                "turbo": 6, "large-v3": 7, "large": 7}


#: (0.8) Speech models made for one language, published only as Transformers weights: downloaded from
#: their publisher and converted on this PC (media/whisper_convert.py). Used only for their language
#: (Settings → Clips → Speech model for Urdu), never as the general model.
CONVERTED_WHISPER = {
    "urdu-whisper-turbo": {
        "repo": "umairmukati/urdu-whisper-turbo", "revision": "ece8c4584a97390e737898af264a4385978d1564",
        "language": "ur", "licence": "CC BY-SA 4.0",
        #: name -> (bytes, SHA-256) at that revision: each file is checked before it is converted.
        "files": {
            "config.json": (1224, "ca2eda6204e488855842cffaf0151777868d10fbbdeb03c5dcb94fa809aa8452"),
            "generation_config.json": (4512, "88e197ce9eb87b601b380c54ac34fbdcd55e667541bbd8c346abe52ea5d936a9"),
            "tokenizer.json": (3931381, "c159bf5a52b7c83555e5a910db7012ee5601d3276a94a4d96665f493c245da78"),
            "processor_config.json": (410, "8efb801da889b24fc64a28d0af16d376852508aefb97d497a4c6d2200b114a33"),
            "model.safetensors": (3235581408, "9dba8312d86729ef040fa130b4166874d2c65a4c29e3831633f84ca233e937bf"),
        },
    },
}


class DownloadStopped(Exception):
    """A model download was asked to stop (its job was stopped or paused); what arrived is kept to resume."""


def whisper_chain() -> list[str]:
    """Models to use, best first: the preferred one, its fallback, then any other installed model
    (an older installation's ``small`` keeps working until a better model is downloaded). A model made
    for one language is never in it."""
    settings = get_settings()
    chain: list[str] = []
    for name in (settings.faster_whisper_model, settings.faster_whisper_fallback_model,
                 *sorted(installed_whisper_models(), key=lambda n: -WHISPER_RANK.get(n, 0))):
        if name and name not in chain and name not in CONVERTED_WHISPER:
            chain.append(name)
    return chain


def installed_whisper_models() -> list[str]:
    root = get_settings().models_dir / "faster-whisper"
    if not root.is_dir():
        return []
    return [child.name for child in root.iterdir()
            if child.is_dir() and not child.name.endswith((".download", ".partial"))
            and faster_whisper_installed(child.name)]


def whisper_hf_repo(size: str) -> str | None:
    """Hugging Face repository faster-whisper downloads ``size`` from (None for a local path)."""
    try:
        from faster_whisper.utils import _MODELS
    except ImportError:
        return None
    return _MODELS.get(size)


def faster_whisper_dir(size: str | None = None) -> Path:
    return get_settings().models_dir / "faster-whisper" / (size or get_settings().faster_whisper_model)


def faster_whisper_installed(size: str | None = None) -> bool:
    target = faster_whisper_dir(size)
    return (target / "model.bin").is_file() and (target / "config.json").is_file()


def install_faster_whisper(size: str | None = None, on_progress=None, should_stop=None) -> Path:
    """Download a faster-whisper (CTranslate2 Whisper) model from its publisher on Hugging Face.

    It is fetched into a staging folder and moved into place only when complete, so an
    interrupted download is never mistaken for a model. ``on_progress(done_bytes, total_bytes)``
    is called about once a second while it downloads (``total_bytes`` may be 0 when unknown).
    ``should_stop()`` is asked while a converted model downloads (raises :class:`DownloadStopped`).
    """
    import shutil

    size = size or get_settings().faster_whisper_model
    target = faster_whisper_dir(size)
    if faster_whisper_installed(size):
        return target
    if size in CONVERTED_WHISPER:
        return _install_converted(size, on_progress, should_stop)
    try:
        from faster_whisper import download_model
    except ImportError as exc:
        raise ModelUnavailable("faster-whisper is not installed") from exc
    staging = target.with_name(target.name + ".download")
    staging.mkdir(parents=True, exist_ok=True)
    total = WHISPER_SIZES_MB.get(size, 0) << 20
    progress = _Progress(f"Speech model ({size})", total)
    stop = threading.Event()

    def watch() -> None:
        while not stop.wait(1.0):
            done = 0
            for path in staging.rglob("*"):
                with contextlib.suppress(OSError):
                    if path.is_file():
                        done += path.stat().st_size
            progress.update(done)
            if on_progress is not None:
                with contextlib.suppress(Exception):
                    on_progress(done, total)

    watcher = threading.Thread(target=watch, name="whisper-download-progress", daemon=True)
    watcher.start()
    log.info("Downloading the faster-whisper %s speech model (about %d MB)", size, total >> 20)
    try:
        import warnings

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # huggingface_hub: "local_dir_use_symlinks is deprecated"
            download_model(size, output_dir=str(staging))
    except Exception as exc:  # network or hub errors: reported; the partial files are kept to resume
        raise ModelUnavailable(f"Could not download the faster-whisper {size} model: {exc}"[:400]) from exc
    finally:
        stop.set()
        watcher.join(timeout=5)
    if not ((staging / "model.bin").is_file() and (staging / "config.json").is_file()):
        raise ModelUnavailable(f"The faster-whisper {size} download is incomplete")
    shutil.rmtree(staging / ".cache", ignore_errors=True)
    if target.exists():
        shutil.rmtree(target)
    staging.replace(target)
    if on_progress is not None:
        with contextlib.suppress(Exception):
            on_progress(total, total)
    return target


def _fetch(url: str, dest: Path, size: int, sha256: str, *, report, should_stop=None) -> None:
    """Download ``url`` to ``dest`` in 1 MB pieces, carrying on from the ``.part`` an earlier try left.
    It is moved into place only when its size and SHA-256 match. ``report(bytes_so_far)`` follows it;
    ``should_stop()`` is asked after every piece (raises DownloadStopped, keeping the part)."""
    if dest.is_file() and dest.stat().st_size == size:  # checked when it was moved into place
        report(size)
        return
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    if have > size:
        part.unlink()
        have = 0
    report(have)
    if should_stop is not None and should_stop():
        raise DownloadStopped()
    if have < size:
        headers = {"Range": f"bytes={have}-"} if have else {}
        with httpx.stream("GET", url, headers=headers, follow_redirects=True,
                          timeout=httpx.Timeout(60.0, connect=30.0)) as response:
            response.raise_for_status()
            if have and response.status_code != 206:  # the server sent the whole file: start again
                have = 0
            with open(part, "ab" if have else "wb") as handle:
                for chunk in response.iter_bytes(1 << 20):
                    handle.write(chunk)
                    have += len(chunk)
                    report(min(have, size))
                    if have > size:
                        break
                    if should_stop is not None and should_stop():
                        raise DownloadStopped()
    if part.stat().st_size != size or _sha256_file(part) != sha256:
        part.unlink(missing_ok=True)
        raise ModelUnavailable(f"{dest.name} does not match the published file (size or SHA-256), so it was removed")
    part.replace(dest)


def _download_lock(size: str):
    """One download of a converted model at a time, across the app's workers and the command line."""
    from filelock import FileLock

    target = faster_whisper_dir(size)
    target.parent.mkdir(parents=True, exist_ok=True)
    return FileLock(str(target.with_name(target.name + ".lock")))


def discard_download(size: str) -> bool:
    """Remove what a stopped download of a converted model left (unless another download is using it)."""
    import shutil

    from filelock import Timeout

    lock = _download_lock(size)
    try:
        lock.acquire(timeout=0)
    except Timeout:
        return False
    try:
        target = faster_whisper_dir(size)
        shutil.rmtree(target.with_name(target.name + ".download"), ignore_errors=True)
        return True
    finally:
        lock.release()


def _install_converted(size: str, on_progress=None, should_stop=None) -> Path:
    """Download a language model's Transformers weights from its publisher (the pinned revision, each file
    checked against its SHA-256) and convert them for faster-whisper on this PC; the downloaded weights are
    deleted once converted. A stopped or failed download keeps what arrived and continues from there."""
    import shutil

    from filelock import Timeout
    from huggingface_hub import hf_hub_url

    from . import whisper_convert

    entry = CONVERTED_WHISPER[size]
    target = faster_whisper_dir(size)
    source = target.with_name(target.name + ".download")
    total = sum(nbytes for nbytes, _ in entry["files"].values())
    try:
        lock = _download_lock(size)
        while True:  # another video (or the command line) may be downloading it: wait for that one
            try:
                lock.acquire(timeout=1)
                break
            except Timeout:
                if should_stop is not None and should_stop():
                    raise DownloadStopped() from None
    except OSError as exc:
        raise ModelUnavailable(f"Could not prepare the {size} speech model folder: {exc}"[:400]) from exc
    try:
        if faster_whisper_installed(size):  # the other download finished it
            return target
        progress = _Progress(f"Speech model ({size})", total)
        done: dict[str, int] = {}
        told = [float("-inf")]

        def report(name: str, count: int) -> None:
            done[name] = count
            so_far = sum(done.values())
            progress.update(so_far)
            if on_progress is not None and time.monotonic() - told[0] >= 1.0:  # about once a second
                told[0] = time.monotonic()
                with contextlib.suppress(Exception):
                    on_progress(min(so_far, total - 1), total)

        log.info("Downloading the %s speech model from %s (about %d MB, converted on this PC)", size, entry["repo"],
                 total >> 20)
        try:
            source.mkdir(parents=True, exist_ok=True)
            for name, (nbytes, sha256) in entry["files"].items():
                _fetch(hf_hub_url(entry["repo"], name, revision=entry["revision"]), source / name, nbytes, sha256,
                       report=lambda count, name=name: report(name, count), should_stop=should_stop)
        except (DownloadStopped, ModelUnavailable):
            raise
        except Exception as exc:  # network or disk errors: reported; what arrived is kept to resume
            raise ModelUnavailable(f"Could not download the {size} speech model: {exc}"[:400]) from exc
        try:
            whisper_convert.convert(source, target)
        except Exception as exc:  # e.g. too little memory: reported, nothing installed
            shutil.rmtree(target, ignore_errors=True)
            raise ModelUnavailable(f"Could not convert the {size} speech model: {exc}"[:400]) from exc
        shutil.rmtree(source, ignore_errors=True)
        if on_progress is not None:
            with contextlib.suppress(Exception):
                on_progress(total, total)
        return target
    finally:
        lock.release()
