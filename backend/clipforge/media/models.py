"""Registry of local model files with integrity pinning.

Models are fetched only from their publishers' official hosts and verified by
size and SHA-256 before use. Hashes were recorded from the official files on
first retrieval (Google does not publish digests for these bundles), so any
later substitution is detected.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)

_BASE = "https://storage.googleapis.com/mediapipe-models"


_SPLEETER_DIR = "sherpa-onnx-spleeter-2stems-fp16"
_SPLEETER = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/source-separation-models/{_SPLEETER_DIR}.tar.bz2"
_SPLEETER_SHA = "d54561979bd2e08a51e7dbd99ac36bb47564e089eefd403636dbca93e811bba2"


@dataclass(frozen=True)
class ModelSpec:
    key: str
    filename: str
    url: str
    sha256: str
    size: int
    description: str
    license: str = "Apache-2.0"
    #: 0.11.0: a file inside an archive: (its name in there, the archive's sha256, the archive's size)
    packed: tuple[str, str, int] | None = None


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
    "selfie_segmenter": ModelSpec(
        "selfie_segmenter", "selfie_segmenter.tflite",
        f"{_BASE}/image_segmenter/selfie_segmenter/float16/1/selfie_segmenter.tflite",
        "191ac9529ae506ee0beefa6b2c945a172dab9d07d1e802a290a4e4038226658b", 249537,
        "MediaPipe selfie segmenter (the person mask for text behind the speaker)",
    ),
    "yamnet": ModelSpec(
        "yamnet", "yamnet.tflite",
        f"{_BASE}/audio_classifier/yamnet/float32/1/yamnet.tflite",
        "4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf", 4126810,
        "YAMNet audio events (laughter, applause, music) for highlight scoring",
    ),
    # 0.8.4: spoken voices (speech/tts.py), downloaded the first time one is used
    "voice_kokoro": ModelSpec(
        "voice_kokoro", "kokoro-v1.0.int8.onnx",
        "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx",
        "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb", 92361271,
        "Kokoro-82M text to speech (English and Hindi voices)", "Apache-2.0",
    ),
    "voice_kokoro_hq": ModelSpec(
        "voice_kokoro_hq", "kokoro-v1.0.fp16.onnx",
        "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.fp16.onnx",
        "c1610a859f3bdea01107e73e50100685af38fff88f5cd8e5c56df109ec880204", 177464787,
        "Kokoro-82M text to speech, the clearer model (0.8.5)", "Apache-2.0",
    ),
    "voice_kokoro_styles": ModelSpec(
        "voice_kokoro_styles", "voices-v1.0.bin",
        "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d", 28214398,
        "Kokoro-82M voices", "Apache-2.0",
    ),
    "voice_ur_female": ModelSpec(
        "voice_ur_female", "ur_PK-aegis_female-medium.onnx",
        "https://huggingface.co/rhasspy/piper-voices/resolve/6f75de497640247e030d7607ac2a5fe335b6f8e9/ur/ur_PK/aegis_female/medium/ur_PK-aegis_female-medium.onnx",
        "3ec306035cfd0bbc22342fee5890450708a16dd231809522731678aa583c961f", 63515589,
        "Piper text to speech: Urdu, female", "MIT",
    ),
    "voice_ur_female_config": ModelSpec(
        "voice_ur_female_config", "ur_PK-aegis_female-medium.onnx.json",
        "https://huggingface.co/rhasspy/piper-voices/resolve/6f75de497640247e030d7607ac2a5fe335b6f8e9/ur/ur_PK/aegis_female/medium/ur_PK-aegis_female-medium.onnx.json",
        "a8385c217a7e276acf5234bf01dbd0adb007a57c32ffbcc57d2db7eac3979bb6", 5236,
        "Piper Urdu female voice settings", "MIT",
    ),
    "voice_ur_male": ModelSpec(
        "voice_ur_male", "ur_PK-fasih-medium.onnx",
        "https://huggingface.co/rhasspy/piper-voices/resolve/6f75de497640247e030d7607ac2a5fe335b6f8e9/ur/ur_PK/fasih/medium/ur_PK-fasih-medium.onnx",
        "dd90575d8729222b1a90b3fc7137118588f7e3c89c41e4b88dfc8e4194313522", 64832023,
        "Piper text to speech: Urdu, male", "MIT",
    ),
    "voice_ur_male_config": ModelSpec(
        "voice_ur_male_config", "ur_PK-fasih-medium.onnx.json",
        "https://huggingface.co/rhasspy/piper-voices/resolve/6f75de497640247e030d7607ac2a5fe335b6f8e9/ur/ur_PK/fasih/medium/ur_PK-fasih-medium.onnx.json",
        "05709bd87f1b619e4d359a7d731246d09686dc11c3adce23b09ea9faa4fd4a62", 3237,
        "Piper Urdu male voice settings", "MIT",
    ),
    # 0.11.0: the one-click tools of the editor (studio/smart.py, studio/ears.py), downloaded the first time one is used
    "smart_cutout": ModelSpec(
        "smart_cutout", "isnet-general-use.onnx",
        "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx",
        "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a", 178648008,
        "IS-Net: cuts out whatever a photo is about, not only people",
    ),
    "smart_eraser": ModelSpec(
        "smart_eraser", "inpainting_lama_2025jan.onnx",
        "https://huggingface.co/opencv/inpainting_lama/resolve/aee6d22f0a13e5e35af1c9a1c3afd62841fc6f3f/inpainting_lama_2025jan.onnx",
        "7df918ac3921d3daf0aae1d219776cf0dc4e4935f035af81841b40adcf74fdf2", 92591623,
        "LaMa: takes an object out of a photo and fills in what is behind it",
    ),
    "smart_larger": ModelSpec(
        "smart_larger", "realesr-general-x4v3.onnx",
        "https://huggingface.co/vlad-grig/realesr-general-x4v3-onnx/resolve/0e95d93e454cf6b5de9bdf5a1c9e7ec340d38231/onnx/model.onnx",
        "7b10e80021ec3e0ff35017ae5022791879d93a799b2e201e1010a37510202266", 4866420,
        "Real-ESRGAN: larger and sharper photos", "BSD-3-Clause",
    ),
    "smart_select": ModelSpec(
        "smart_select", "magic_touch.tflite",
        f"{_BASE}/interactive_segmenter/magic_touch/float32/1/magic_touch.tflite",
        "e24338a717c1b7ad8d159666677ef400babb7f33b8ad60c4d96db4ecf694cd25", 6227884,
        "MediaPipe Magic Touch: selects the thing somebody clicks on",
    ),
    "smart_voice": ModelSpec(
        "smart_voice", "spleeter-vocals.fp16.onnx", _SPLEETER, "24cef84aedcd1fe87c0b743ef3370ad34dc1fabf6c9014d6128a75a538c7b668", 19681017,
        "Spleeter: the voice out of a sound", "MIT", (f"{_SPLEETER_DIR}/vocals.fp16.onnx", _SPLEETER_SHA, 35271738),
    ),
    "smart_music": ModelSpec(
        "smart_music", "spleeter-accompaniment.fp16.onnx", _SPLEETER, "d14cea55793cc531a5875f5f4da08207d1c5ab9292e8e0099a104eecb014fcc0", 19681024,
        "Spleeter: everything but the voice", "MIT", (f"{_SPLEETER_DIR}/accompaniment.fp16.onnx", _SPLEETER_SHA, 35271738),
    ),
}

_lock = threading.Lock()


class ModelUnavailable(RuntimeError):
    pass


def model_path(key: str) -> Path:
    spec = MODELS[key]
    return get_settings().models_dir / ("speech" if key.startswith("voice_") else "smart" if key.startswith("smart_") else "mediapipe") / spec.filename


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


def _unpack(archive: Path, spec: ModelSpec) -> None:
    """Only the one wanted file is read out of the archive, never written where the archive says."""
    import tarfile

    name, sha, size = spec.packed
    if archive.stat().st_size != size or hashlib.sha256(archive.read_bytes()).hexdigest() != sha:
        raise ModelUnavailable(f"Integrity check failed for {spec.key}; file discarded")
    with tarfile.open(archive) as pack:
        inside = pack.extractfile(name)
        data = inside.read(spec.size + 1) if inside else b""
    archive.write_bytes(data)


def ensure(key: str, on_progress: Callable[[float], None] | None = None) -> Path:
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
                total, done = spec.packed[2] if spec.packed else spec.size, 0
                with open(tmp, "wb") as handle:
                    for chunk in response.iter_bytes(1 << 20):
                        handle.write(chunk)
                        done += len(chunk)
                        if on_progress:
                            on_progress(min(1.0, done / total))
            if spec.packed:
                _unpack(tmp, spec)
        except httpx.HTTPError as exc:
            tmp.unlink(missing_ok=True)
            raise ModelUnavailable(f"Could not download {key}: {exc}") from exc
        except BaseException:  # stopped half-way
            tmp.unlink(missing_ok=True)
            raise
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

    def update(self, done: int) -> None:
        now = self._time()
        percent = int(100 * done / self.total) if self.total else 0
        if percent < self.next_percent and now - self.last_log < 30:
            return
        self.last_log = now
        self.next_percent = percent + 5
        speed = done / max(now - self.started, 0.001)
        if self.total:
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


def whisper_chain() -> list[str]:
    """Models to use, best first: the preferred one, its fallback, then any other installed model
    (an older installation's ``small`` keeps working until a better model is downloaded)."""
    settings = get_settings()
    chain: list[str] = []
    for name in (settings.faster_whisper_model, settings.faster_whisper_fallback_model,
                 *sorted(installed_whisper_models(), key=lambda n: -WHISPER_RANK.get(n, 0))):
        if name and name not in chain:
            chain.append(name)
    return chain


def installed_whisper_models() -> list[str]:
    root = get_settings().models_dir / "faster-whisper"
    if not root.is_dir():
        return []
    return [child.name for child in root.iterdir()
            if child.is_dir() and not child.name.endswith(".download") and faster_whisper_installed(child.name)]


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


def install_faster_whisper(size: str | None = None, on_progress=None) -> Path:
    """Download a faster-whisper (CTranslate2 Whisper) model from its publisher on Hugging Face.

    It is fetched into a staging folder and moved into place only when complete, so an
    interrupted download is never mistaken for a model. ``on_progress(done_bytes, total_bytes)``
    is called about once a second while it downloads (``total_bytes`` may be 0 when unknown).
    """
    import shutil

    size = size or get_settings().faster_whisper_model
    target = faster_whisper_dir(size)
    if faster_whisper_installed(size):
        return target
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
