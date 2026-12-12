# Editorial intelligence (CLIPFORGE 2.0)

*AI decides. Code executes. Quality verifies.* CLIPFORGE reads the whole recording, splits it into
chapters, and builds each clip as an **editorial timeline**: source segments in play order, each with
a role. A connected language model may make the decisions; every decision is checked against
explicit editing rules, and a rule-based editor takes over when the model is missing or wrong.

## Modes

| Mode | Ask in Brain Chat | What you get |
|---|---|---|
| Standard | "Make 5 Shorts from …" | the classic clip finder (strongest self-contained moments), unchanged |
| **Perfect 30-second** | "Make 3 perfect 30 second shorts from …", "perfect 45s clips …" | hook → context → development → payoff → clean ending, chosen sentence by sentence, near the target length |
| **Funny** | "Find the funniest moments in this video …" | setup → punchline → reaction → laughter → natural ending, only where real laughter follows a line |

The default mode is in **Settings → Editorial modes** (`editorial.default_mode`). Batch recipes and
watched folders accept `mode` and `target_seconds` too.

## How a Perfect 30-second clip is made

1. **Analyse** the recording: one row per sentence with speech features and *measured* cues —
   laughter/applause after a line (YAMNet), questions, conclusion phrases ("that's why…"), long
   pauses, spoken topic changes, scene cuts, faces, loudness (`editorial/signals.py`).
2. **Chapters**: topic segmentation of sentence embeddings (TextTiling), helped by pauses, "moving
   on…" phrases and scene cuts; titled from key phrases or by the model (`editorial/chapters.py`).
3. **Context**: a clip never crosses a chapter.
4. **Compelling moments**: windows inside each chapter scored with the ten local criteria.
5. **Hooks**: intros, greetings and calls to action are skipped; a clearly stronger line among the
   next two opens instead; with *Cold opens* on, a short strong line from later (often the payoff)
   may open the clip and is then not repeated.
6. **Central message** and 7. **supporting dialogue**: the weakest middle lines are cut until the
   length fits — never a line the next line refers back to ("A designer…" before "She lost…").
8. **Payoff**: the conclusion, answer or audience reaction, searched up to 2.2 × the target ahead.
9. **Ending**: a complete sentence after the payoff; never one ending on "and", "to the", …
10. **Timeline**: segments with roles (`Clip.editorial`).
11. **Render** with the existing renderer (pauses inside segments are tightened as usual).
12. **Evaluate**: rules (`editorial/contracts.py::check_timeline`) and the render's quality checks.
    A clip that still misses the target (for example the topic ends the recording) is delivered
    **with the warning shown on the clip**, never silently.

With a model connected the model makes steps 5–10 for the strongest regions. It answers only with
sentence numbers and roles (`LLMTimeline`); code turns them into times, so it can never cut mid-word
or invent a moment. An answer that breaks a rule (length, overlap, hook too long, dangling ending,
sentences outside the shown region) is sent back once with the exact problems; if it still fails,
the rule-based timeline is used and the clip says so. Hook text the model proposes for the screen
is used only if every word was actually spoken.

## Funny mode

- Laughter spans come from YAMNet (per ~1 s window, merged). If laughter fills more than a quarter of
  the recording (laugh track, constant giggling) the threshold rises to its 75th percentile.
- The **punchline** is the sentence that ends just before the laugh begins (within 3 s). Laughter with
  no line before it, or after an intro/call to action, is rejected and listed — laughter alone is
  never treated as a joke. A "haha"/"yeah" line before the laugh hands the punchline to the line
  before it.
- The **setup** reaches back on the same topic (always at least 6 s, up to 25 s, never across a long
  pause, topic change or call to action).
- The clip ends `funny_tail_s` (1.5 s) after the laughter fades, but before the next words start.
- Punchline and reaction pauses are never tightened — they are the timing of the joke.
- A connected model may veto ("nervous laughter") or start the setup earlier; vetoed moments drop to
  the bottom with a warning.
- No laughter in the audio → Funny mode finds nothing and the project says so; standard clips are
  made instead.

## Speech recognition

| Setting (environment) | Default | Meaning |
|---|---|---|
| `CLIPFORGE_FASTER_WHISPER_MODEL` | `large-v3-turbo` | preferred model (~1.6 GB) |
| `CLIPFORGE_FASTER_WHISPER_FALLBACK_MODEL` | `medium` | used when the preferred one is not installed; any other installed model (e.g. `small`) is the last resort |
| `CLIPFORGE_FASTER_WHISPER_COMPUTE_TYPE` | `int8` | CPU: `int8`, `int8_float32`, `float32`; GPU: `float16`, `int8_float16` (`int8` becomes `int8_float16` on the card) |
| `CLIPFORGE_FASTER_WHISPER_DEVICE` | `auto` | `auto` (an NVIDIA card when *Use the graphics card* is on and CUDA works, else the processor; any failure on the card moves speech to the processor), `cpu`, `cuda` |
| `CLIPFORGE_FASTER_WHISPER_CPU_THREADS` | `0` | 0 = all cores |
| `CLIPFORGE_FASTER_WHISPER_BEAM_SIZE` | `5` | |
| `CLIPFORGE_ASR_KEEP_FILLERS` | `true` | per-window hint so "um/uh" (and Hindi/Urdu hesitations) are transcribed |
| `CLIPFORGE_ASR_MULTILINGUAL` | `false` | per-window language detection for Urdu/Hindi–English code-switching |
| `CLIPFORGE_ASR_VAD_MIN_SILENCE_MS` | `500` | voice-activity split |
| `CLIPFORGE_ASR_CONDITION_ON_PREVIOUS_TEXT` | `false` | off avoids repetition loops on noisy audio |

Download: `clipforge download-models --faster-whisper` (preferred, then fallback) or
`--whisper-model medium`. The spoken language is set in **Settings → Clips** (`en`, `ur`, `hi`, or
`auto` to detect it — detection runs before decoding so the filler hint matches the language).

After recognition every transcript is cleaned (`media/speech.py`): timestamps made monotonic and
non-overlapping (captions never run backwards), repetition loops collapsed, isolated low-confidence
stock phrases ("Thanks for watching" in silence) removed, fillers tagged as *hesitation* or
*discourse*. **Settings → Clips → Cut um and uh** removes single hesitation words (never discourse
fillers such as "you know", never the first or last word). Hindi and Urdu captions use the bundled
Noto Sans Devanagari / Noto Naskh Arabic fonts; Urdu lines are laid out right to left.

## Local language model

| Setting (environment) | Default | Meaning |
|---|---|---|
| `CLIPFORGE_EDITORIAL_MODELS` | `qwen3.5:9b,qwen2.5:7b` | preferred models for editorial decisions, best first (used when installed and connected) |
| `CLIPFORGE_OLLAMA_THINK` | `false` | let reasoning models think before structured answers |
| `CLIPFORGE_OLLAMA_KEEP_ALIVE` | `10m` | how long Ollama keeps the model loaded |

**AI Connections → Local AI on this PC** lists Qwen 3.5 9B (about 10 GB free memory), Qwen 2.5 7B
(about 8 GB), and two small models (Qwen 3 4B and Llama 3.2 3B) with each one's licence, and marks the
ones probably too large for this PC. Invalid JSON from
a model gets one repair attempt on the same model with the validation error before another provider
(or the rule-based path) is used.

## AI second look (standard mode)

With **AI Connections → Routing → AI second look** on, the model sees each shortlisted clip sentence
by sentence with two sentences of context each side and the measured cues, rates hook / standalone /
value / payoff / overall, and may move the start or end inside that context (to include the question
a clip answers, or the payoff it stops before). Moves are validated (range, order, requested length)
and re-scored locally; refused moves are noted on the clip.

## Data contracts

`Clip.editorial` (JSONB, migration 0007) holds an `EditorialTimeline`: `mode`, `target_s`,
`segments[] {role, first, last, start_s, end_s, text}` in play order, `scores`, `total`, `rationale`,
`warnings`, `method` (`local` or `llm:<model>`), `steps`, `chapter`, `chapter_title`. Changing a clip's
start/end by hand turns it into a plain clip (`{"superseded": <timeline>, "reason": …}`); the decision
stays inspectable. Chapters: `Analysis(kind="chapters", version="chapters-1")` and `GET
/api/projects/{id}` → `chapters`.

## Settings reference (`editorial` section)

`default_mode` (standard), `chapters` (on), `min_chapter_s` (45), `use_llm` (on), `perfect_target_s`
(30), `perfect_tolerance` (0.2), `allow_cold_open` (on), `max_segments` (6), `funny_min_laughter`
(0.3), `funny_tail_s` (1.5), `funny_max_setup_s` (25).
