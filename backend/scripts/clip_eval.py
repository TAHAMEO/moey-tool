"""Clip-selection evaluation: how many of the clips CLIPFORGE picks from a talk are moments a viewer
would want (marked by hand beforehand, see eval/clips/RUBRIC.md).

For every talk: its subtitle lines become timed words (each line's time shared out over its words by
length), the clip finder of the code at ``--code`` picks ``--count`` clips, and a clip counts as a hit
when it overlaps a marked moment by at least half of the shorter of the two (each moment counts once).
Reported per talk and as means: P@5 (marks of strength 3+), P@5 strong (strength 4+), and how often a
strength-5 moment was among the picks. Text only unless ``--signals`` gives audio signals; the talks are
subtitles of real videos, so this measures choosing, not speech recognition.

    uv run python scripts/clip_eval.py --set en [--code ../other/backend] [--llm] [--json out.json]

``--code`` points at another checkout's backend folder (e.g. a ``git worktree`` of an older version), so
two versions are measured on the same talks and marks.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
SOUND_LABEL = re.compile(r"[\[(][^\])]{0,40}[\])]")  # [laughter], (applause), [Music], [inaudible]
SPEAKER = re.compile(r"^(?:>>\s*)?(?:[A-Z][\w.'’-]*(?: [A-Z][\w.'’-]*){0,3}|\[[^\]]+\]):\s+")


def clean(text: str) -> str:
    text = text.replace(">>", " ").replace("&gt;", " ")
    text = SPEAKER.sub("", text.strip())
    text = SOUND_LABEL.sub(" ", text)
    text = re.sub(r"\s*--\s*", " ", text)
    return re.sub(r"\s+", " ", text).strip(" -")


def words_of(talk: dict) -> list[dict]:
    words: list[dict] = []
    floor = 0.0
    for seg in talk["segments"]:
        text = clean(seg["text"])
        tokens = text.split()
        start, end = max(seg["start"], floor), seg["end"]
        if not tokens or end - start < 0.05:
            continue
        total = sum(len(t) + 1 for t in tokens)
        at = start
        for tok in tokens:
            span = (end - start) * (len(tok) + 1) / total
            words.append({"text": tok, "start": round(at, 3), "end": round(at + span * 0.92, 3), "conf": 1.0})
            at += span
        floor = end
    return words


def overlap(a: tuple[float, float], b: tuple[float, float]) -> float:
    inter = max(0.0, min(a[1], b[1]) - max(a[0], b[0]))
    return inter / max(1e-6, min(a[1] - a[0], b[1] - b[0]))


def score(picks: list[tuple[float, float]], moments: list[dict], count: int) -> dict:
    """Each pick, best first, takes the strongest still unmatched moment it overlaps by half or more (two
    picks of the same moment count once)."""
    hits3 = hits4 = 0
    found5 = False
    matched: list[int | None] = []
    free = list(range(len(moments)))
    for clip in picks[:count]:
        fits = [i for i in free if overlap(clip, (moments[i]["start"], moments[i]["end"])) >= 0.5]
        best = max(fits, key=lambda i: (moments[i]["strength"], overlap(clip, (moments[i]["start"], moments[i]["end"]))),
                   default=None)
        matched.append(moments[best]["strength"] if best is not None else None)
        if best is not None:
            free.remove(best)
            hits3 += 1
            hits4 += moments[best]["strength"] >= 4
            found5 = found5 or moments[best]["strength"] == 5
    returned = len(picks[:count])
    return {"p3": hits3 / count, "p4": hits4 / count, "found5": found5, "matched": matched,
            "returned": returned, "precision": hits3 / returned if returned else 0.0}


def random_picks(duration: float, args, seed: int) -> list[tuple[float, float]]:
    """``count`` random clips that don't overlap, each ``--min`` to ``--max`` long (the chance level)."""
    import random

    rng = random.Random(seed)
    picks: list[tuple[float, float]] = []
    for _ in range(args.count * 50):
        length = rng.uniform(args.min, args.max)
        if duration <= length:
            break
        start = rng.uniform(0, duration - length)
        clip = (start, start + length)
        if all(overlap(clip, other) < 0.3 for other in picks):
            picks.append(clip)
        if len(picks) == args.count:
            break
    return picks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--set", choices=("en", "ur"), required=True)
    parser.add_argument("--code", default=str(HERE.parents[1]), help="backend folder whose clip finder is tested")
    parser.add_argument("--data", default=str(HERE.parents[1] / "eval" / "clips"))
    parser.add_argument("--count", type=int, default=5)
    parser.add_argument("--min", type=float, default=15.0)
    parser.add_argument("--max", type=float, default=59.0)
    parser.add_argument("--llm", action="store_true", help="let the connected AI model take its second look")
    parser.add_argument("--signals", default=None, help="folder of <id>.json audio signals (levels, silences, events)")
    parser.add_argument("--only", default=None, help="comma-separated talk ids")
    parser.add_argument("--random", type=int, default=0, metavar="N",
                        help="also score N sets of random clips per talk (the chance level for these marks)")
    parser.add_argument("--rules", default=None, choices=("0.7", "0.8"),
                        help="the clip finder's rules (0.8 code and later; default: that code's own default)")
    parser.add_argument("--review-top", type=int, default=None, help="candidates the AI review rates (0.8 and later)")
    parser.add_argument("--prompt", default=None,
                        help="the owner's words for what to clip, e.g. 'funny moments' (0.8 and later; older code: ignored)")
    parser.add_argument("--kind", default=None,
                        help="score against the marked moments of this kind only (story, advice, humor, ...); talks "
                             "without one are skipped")
    parser.add_argument("--json", default=None)
    args = parser.parse_args()
    sys.path.insert(0, args.code)
    import dataclasses

    from clipforge.media import highlights

    fields = {f.name for f in dataclasses.fields(highlights.SelectionRequest)}
    data = Path(args.data)
    talks = sorted((data / "talks" / args.set).glob("*.json"))
    only = set(args.only.split(",")) if args.only else None
    rows = []
    began = time.monotonic()
    for path in talks:
        talk = json.loads(path.read_text(encoding="utf-8"))
        if only and talk["id"] not in only:
            continue
        marks_path = data / "marks" / args.set / path.name
        if not marks_path.exists():
            rows.append({"id": talk["id"], "skipped": "not marked yet"})
            continue
        marks = json.loads(marks_path.read_text(encoding="utf-8"))
        if not marks.get("usable", True) or not marks.get("moments"):
            rows.append({"id": talk["id"], "skipped": marks.get("note") or "no marked moments"})
            continue
        if args.kind:
            marks = {**marks, "moments": [m for m in marks["moments"] if m.get("kind") == args.kind]}
            if not marks["moments"]:
                rows.append({"id": talk["id"], "skipped": f"no {args.kind} moment marked"})
                continue
        words = words_of(talk)
        sig = {}
        if args.signals and (Path(args.signals) / path.name).exists():
            sig = json.loads((Path(args.signals) / path.name).read_text())
        sigs = highlights.SourceSignals(duration=talk["duration"], levels_db=sig.get("levels_db", []),
                                        silences=[tuple(s) for s in sig.get("silences", [])],
                                        events=sig.get("events", []), has_video=False)
        extra = {"language": talk["language"]} if "language" in fields else {}  # 0.8+: the talk's language
        if args.rules and "rules" in fields:
            extra["rules"] = args.rules
        if args.review_top and "review_top" in fields:
            extra["review_top"] = args.review_top
        if args.prompt and "prompt" in fields:
            extra["prompt"] = args.prompt
        req = highlights.SelectionRequest(count=args.count, min_s=args.min, max_s=args.max, llm_rerank=args.llm, **extra)
        t0 = time.monotonic()
        chosen, stats = highlights.select(words, sigs, req)
        took = time.monotonic() - t0
        ranked = sorted(chosen, key=lambda c: c.total, reverse=True)
        picks = [highlights.padded_bounds(c, words, talk["duration"]) for c in ranked]
        result = score(picks, marks["moments"], args.count)
        if args.random:
            result["random_p3"] = round(statistics.mean(
                score(random_picks(talk["duration"], args, seed), marks["moments"], args.count)["p3"]
                for seed in range(args.random)), 4)
        rows.append({"id": talk["id"], "picks": [[round(a, 1), round(b, 1)] for a, b in picks],
                     "moments": len(marks["moments"]), "seconds": round(took, 2), "llm": stats.get("llm_model"),
                     "reviewed": stats.get("reviewed"), **result})
        print(f"{talk['id']}: P@{args.count} {result['p3']:.2f} (strong {result['p4']:.2f}) "
              f"{'5 found' if result['found5'] else ''} {result['matched']}", flush=True)
    scored = [r for r in rows if "p3" in r]
    summary = {"set": args.set, "code": str(Path(highlights.__file__).resolve()), "talks": len(scored),
               "skipped": len(rows) - len(scored),
               "count": args.count, "llm": args.llm, "rules": args.rules, "signals": bool(args.signals),
               "p_at_k": round(statistics.mean(r["p3"] for r in scored), 4) if scored else None,
               "p_at_k_strong": round(statistics.mean(r["p4"] for r in scored), 4) if scored else None,
               "found_best": round(sum(r["found5"] for r in scored) / len(scored), 4) if scored else None,
               "precision": round(statistics.mean(r["precision"] for r in scored), 4) if scored else None,
               "returned": round(statistics.mean(r["returned"] for r in scored), 2) if scored else None,
               "prompt": args.prompt, "kind": args.kind,
               **({"random_p_at_k": round(statistics.mean(r["random_p3"] for r in scored), 4)}
                  if args.random and scored else {}),
               "seconds": round(time.monotonic() - began, 1)}
    print(json.dumps(summary))
    if args.json:
        Path(args.json).write_text(json.dumps({"summary": summary, "talks": rows}, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
