"""Speech recognition benchmark: word error rate (WER) and speed of CLIPFORGE's own Whisper decoding.

Urdu: the first ~8 minutes of FLEURS ur_pk (test); English: LibriSpeech (the 73 utterances of
hf-internal-testing/librispeech_asr_dummy, ~8 minutes). The same recordings as the 0.7.0 benchmark in
docs/TEST_RESULTS.md, but each is decoded on its own (Whisper reads every short file as a full 30-second
window) and compared with a fuller normaliser, so its times and WER compare with each other, not with
0.7.0's table. Every workstream of 0.8 runs this; WER must not get worse.

    cd backend
    uv run --with pyarrow python scripts/speech_benchmark.py --set ur --threads auto
    uv run --with pyarrow python scripts/speech_benchmark.py --set en --threads 4 --json out.json

``--threads N`` sets CLIPFORGE_FASTER_WHISPER_CPU_THREADS (``auto``: Settings → Clips → Speech threads,
i.e. the physical cores less one). ``--batched`` uses the batched pipeline. ``--model`` picks an
installed model (default: the app's choice). The data is downloaded once into var/benchmarks.

WER: lower case, punctuation and diacritics removed, Arabic-script letter variants unified (ي/ى→ی, ك→ک,
ة→ہ), then word-level edit distance over the whole set.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tarfile
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "var" / "benchmarks"


def normalize(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).lower()
    text = text.translate(str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ة": "ہ", "ۃ": "ہ", "ھ": "ہ"}))
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] not in "PSM" or ch.isspace())
    return re.sub(r"\s+", " ", text).strip().split()


def edits(ref: list[str], hyp: list[str]) -> int:
    previous = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        current = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (r != h))
        previous = current
    return previous[-1]


def _download(repo: str, filename: str) -> Path:
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    from huggingface_hub import hf_hub_download

    return Path(hf_hub_download(repo, filename, repo_type="dataset", local_dir=str(CACHE / repo.replace("/", "__"))))


def _pcm(data: bytes, rate: int = 16000):
    import numpy as np

    out = subprocess.run(["ffmpeg", "-v", "error", "-i", "pipe:0", "-ac", "1", "-ar", str(rate), "-f", "s16le", "pipe:1"],
                         input=data, capture_output=True, check=True).stdout
    return np.frombuffer(out, np.int16).astype(np.float32) / 32768.0


def urdu(minutes: float) -> list[tuple[str, object]]:
    tsv = _download("google/fleurs", "data/ur_pk/test.tsv").read_text(encoding="utf-8").splitlines()
    wanted: list[tuple[str, str]] = []
    total = 0.0
    for line in tsv:
        cols = line.split("\t")
        wanted.append((cols[1], cols[3]))  # file name, normalised transcription
        total += int(cols[5]) / 16000
        if total >= minutes * 60:
            break
    names = {name for name, _ in wanted}
    audio: dict[str, bytes] = {}
    with tarfile.open(_download("google/fleurs", "data/ur_pk/audio/test.tar.gz")) as tar:
        for member in tar:
            base = member.name.rsplit("/", 1)[-1]
            if base in names:
                audio[base] = tar.extractfile(member).read()
    return [(ref, _pcm(audio[name])) for name, ref in wanted if name in audio]


def english() -> list[tuple[str, object]]:
    import pyarrow.parquet as pq

    table = pq.read_table(_download("hf-internal-testing/librispeech_asr_dummy", "clean/validation-00000-of-00001.parquet"))
    rows = table.to_pylist()
    return [(row["text"], _pcm(row["audio"]["bytes"])) for row in rows]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--set", choices=("ur", "en"), required=True)
    parser.add_argument("--threads", default="auto", help="auto or a number")
    parser.add_argument("--batched", action="store_true")
    parser.add_argument("--minutes", type=float, default=8.0, help="Urdu: minutes of audio to use")
    parser.add_argument("--model", default=None)
    parser.add_argument("--json", default=None, help="append the result as one JSON line to this file")
    args = parser.parse_args()
    if args.threads != "auto":
        os.environ["CLIPFORGE_FASTER_WHISPER_CPU_THREADS"] = str(int(args.threads))
    if args.model:
        os.environ["CLIPFORGE_FASTER_WHISPER_MODEL"] = args.model

    from clipforge.media import transcription

    transcription._batched_speech = lambda: args.batched  # the setting, without a database
    items = urdu(args.minutes) if args.set == "ur" else english()
    seconds = sum(len(pcm) for _, pcm in items) / 16000
    engine = transcription.FasterWhisperEngine()
    # A model made for one language (0.8, e.g. urdu-whisper-turbo) is never the general model: load it by name.
    model_ref = (engine._model_ref(args.model) if args.model else None) or engine._local_model()
    if model_ref is None:
        print("No faster-whisper model installed: clipforge download-models --faster-whisper", file=sys.stderr)
        return 2
    threads = transcription.speech_threads()
    model = engine._load(model_ref, ("cpu", "int8"))
    language = "ur" if args.set == "ur" else "en"
    errors = words = 0
    scripts = {"arabic": 0, "other": 0}
    started = time.perf_counter()
    for ref, pcm in items:
        hyp = " ".join(w.text for w in engine._transcribe(model, pcm, 0.0, language))
        r, h = normalize(ref), normalize(hyp)
        errors += edits(r, h)
        words += len(r)
        for token in h:
            if any(ch.isalpha() for ch in token):
                scripts["arabic" if any("\u0600" <= ch <= "\u06ff" or "\u0750" <= ch <= "\u077f" for ch in token)
                        else "other"] += 1
    took = time.perf_counter() - started
    result = {"set": args.set, "model": Path(model_ref).name, "threads": threads, "batched": args.batched,
              "audio_s": round(seconds, 1), "utterances": len(items), "seconds": round(took, 1),
              "realtime_x": round(seconds / took, 2), "wer": round(100 * errors / max(1, words), 2),
              "cores": os.cpu_count()}
    if args.set == "ur":  # 0.8: Urdu stays in Urdu script (not Hindi's Devanagari or Latin letters)
        result["urdu_script_pct"] = round(100 * scripts["arabic"] / max(1, sum(scripts.values())), 2)
    print(json.dumps(result))
    if args.json:
        with open(args.json, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
