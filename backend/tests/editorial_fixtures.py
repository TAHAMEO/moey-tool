"""Synthetic recordings for the editorial tests: word timings plus measured audio events.

Three topics (saving money, sleep, a cooking story with a joke), each a run of sentences with
natural pauses, an intro and a call to action — enough structure for chapters, hooks, payoffs
and laughter, with known right answers.
"""

from __future__ import annotations

from clipforge.media import highlights

INTRO = [
    "Hey guys, welcome back to the channel.",
    "Today I want to talk about a few things.",
]
MONEY = [
    "Why do most people never manage to save any money?",
    "Because they save whatever is left at the end of the month.",
    "And there is never anything left at the end of the month.",
    "Rent comes out, groceries come out, subscriptions come out.",
    "Then a friend has a birthday and the rest is gone.",
    "I did this for six years and saved almost nothing.",
    "The fix is simple and it works for almost everyone.",
    "Pay yourself first, on the same day your salary arrives.",
    "Move ten percent into a separate account before you spend anything.",
    "Make it automatic so you never have to decide again.",
    "After one year I had saved more than in the six years before.",
    "That is the whole trick, and it is why paying yourself first works.",
]
SLEEP = [
    "Now let's talk about sleep, which most people get wrong.",
    "The biggest sleep mistake is checking your phone in bed.",
    "Bright screens tell your brain it is still daytime.",
    "Melatonin, the sleep hormone, gets delayed by up to an hour.",
    "So you fall asleep later even when you feel tired.",
    "A study with two hundred students found the same result.",
    "The students who read paper books slept forty minutes longer.",
    "Put the phone in another room and buy a cheap alarm clock.",
    "Within a week your sleep will feel completely different.",
    "That is the lesson: the bedroom is for sleeping, not scrolling.",
]
COOKING = [
    "Moving on, I have to tell you about my first time cooking for my in-laws.",
    "I wanted to impress them with my famous lasagna.",
    "I had watched exactly one video about lasagna.",
    "I put it in the oven and went to get changed.",
    "When I came back the smoke alarm was singing louder than my mother-in-law at church.",
    "My father-in-law just looked at me and asked if we were having charcoal tonight.",
    "We ordered pizza and they still talk about it every Christmas.",
]
OUTRO = ["If you liked this video, subscribe and hit the bell."]


def build(*, laugh_after: tuple[int, ...] = (), stray_laugh_at: float | None = None, pause_s: float = 0.7,
          topic_pause_s: float = 2.6) -> tuple[list[dict], highlights.SourceSignals, list[str]]:
    """(words, signals, sentences). ``laugh_after`` = indexes (into the full sentence list) of
    lines followed by 2.5 s of laughter; ``stray_laugh_at`` adds laughter with no line before it."""
    blocks = [INTRO, MONEY, SLEEP, COOKING, OUTRO]
    sentences = [s for block in blocks for s in block]
    words: list[dict] = []
    events: list[dict] = []
    silences: list[tuple[float, float]] = []
    t, k = 0.5, 0
    for b, block in enumerate(blocks):
        for s_i, sentence in enumerate(block):
            for token in sentence.split():
                dur = 0.18 + 0.03 * min(len(token), 8)
                words.append({"text": token, "start": round(t, 3), "end": round(t + dur, 3), "conf": 0.93})
                t += dur + 0.08
            end = words[-1]["end"]
            gap = pause_s
            if k in laugh_after:
                for n in range(5):  # 2.5 s of laughter starting 0.3 s after the line
                    events.append({"t": round(end + 0.3 + 0.5 * n + 0.25, 2), "laughter": 0.82, "speech": 0.2})
                gap = 3.2
            if s_i == len(block) - 1 and b < len(blocks) - 1:
                gap = topic_pause_s
            silences.append((round(end + 0.05, 3), round(end + gap - 0.05, 3)))
            t = end + gap
            k += 1
    # Like YAMNet's output: a speech reading for every second of talk.
    for second in range(int(t)):
        if any(w["start"] <= second + 0.5 <= w["end"] + 0.1 for w in words):
            events.append({"t": second + 0.5, "speech": 0.9})
    if stray_laugh_at is not None:
        for n in range(4):
            events.append({"t": round(stray_laugh_at + 0.5 * n, 2), "laughter": 0.7})
    duration = round(t + 1.0, 3)
    # Speech around -20 dB with natural variation, -60 dB in the pauses.
    levels = []
    for n in range(int(duration / 0.5 + 1)):
        t0 = n * 0.5
        silent = any(a <= t0 <= b for a, b in silences)
        levels.append(-60.0 if silent else -20.0 + 3.0 * ((n * 7) % 5 - 2) / 2)
    sigs = highlights.SourceSignals(duration=duration, levels_db=levels, silences=silences, events=events,
                                    has_video=False)
    return words, sigs, sentences


def index_of(sentences: list[str], startswith: str) -> int:
    return next(i for i, s in enumerate(sentences) if s.startswith(startswith))
