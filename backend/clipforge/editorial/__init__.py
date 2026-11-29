"""Editorial intelligence (CLIPFORGE 2.0, Stage 2).

AI decides, code executes, quality verifies:

* :mod:`.contracts` — validated data contracts shared by every editorial step (chapters,
  timeline segments, timelines) and the JSON schemas a language model must answer in.
* :mod:`.signals` — what each sentence of the recording *measurably* is: speech features plus
  audio events (laughter, applause), pauses, scene cuts and faces — the multimodal table that both
  the deterministic editor and the language model read.
* :mod:`.chapters` — chapter-first understanding of the whole recording (topic segmentation on
  sentence embeddings, pauses and scene cuts; titles/summaries from a model when available).
* :mod:`.perfect30` — the Perfect 30-second mode: hook, context, development, payoff, ending,
  chosen sentence by sentence (by the model when one is connected; by rules otherwise), then
  validated against the target length and editorial rules.
* :mod:`.funny` — the Funny mode: setup → punchline → reaction → laughter → natural ending,
  built from measured laughter and checked so laughter alone is never mistaken for a joke.
* :mod:`.service` — one entry point the workflow calls; chooses the mode and records how each
  decision was made.

Nothing here renders: a timeline is a list of source intervals in play order, which the existing
FFmpeg renderer cuts, reframes and captions.
"""
