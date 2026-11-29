# CLIPFORGE 2.0 — where development continues

State at the end of the session of 2026-11-29 (branch `claude/funny-mccarthy-lqw6tx`). Stages 1, 2 and 3
of the roadmap are done; Stage 4 is next. Read [CLIPFORGE_2_AUDIT_AND_ROADMAP.md](CLIPFORGE_2_AUDIT_AND_ROADMAP.md)
for the architecture and [CLIPFORGE_2_IMPLEMENTATION_REPORT.md](CLIPFORGE_2_IMPLEMENTATION_REPORT.md) for what
exists and how it was tested.

## 0. Before anything else: verify with real models (blocked in the build environment)

Hugging Face and the Ollama registry were unreachable while this was built, so these have **not**
been run with real weights. Do this first on a machine with access:

1. `clipforge download-models --faster-whisper` → expect `large-v3-turbo` in `var/models/faster-whisper`.
   Transcribe an English, an Urdu, a Hindi and a code-switched file; check `transcripts/*.json`:
   `language`, `stats.hesitations`, `cleanup`. Measure the real-time factor and peak memory on the
   Windows target PC (CPU int8); if too slow, set `CLIPFORGE_FASTER_WHISPER_MODEL=medium` or
   `small` and record the numbers in `docs/TEST_RESULTS.md`.
2. `ollama pull qwen3.5:9b` and `qwen2.5:7b`; connect in AI Connections. Run a Perfect 30 project
   and check the job events for "decided by qwen3.5:9b", `llm_problems`, latency. Confirm the
   Ollama version accepts `think: false` (the adapter retries without it if not).
3. `pytest tests/test_pipeline_e2e.py` with a real ASR model installed (currently skipped:
   "BLOCKED: no local ASR model installed").

4. The Windows installer was rebuilt as **0.4.1** (`dist/windows/ClipForge-Setup-0.4.1.exe`) from the
   Stage 1–3 code. The *Windows installer* workflow installed it on Windows Server 2022/2025 and rendered
   motion, B-roll and split-screen clips with its FFmpeg 6.0 (all passed). Still to try by hand: a
   Windows 10/11 PC, and the first real 1.6 GB speech-model download.

## 0b. Owner feedback round of 2026-11-29 (done) — verify on a real PC

Built after the owner's review of the first Shorts (all contract/unit tested; nothing run against
the real platforms or a real local model here):

- Render quality ([../RENDER_QUALITY.md](../RENDER_QUALITY.md)): waveform-checked cuts, tidy short
  pieces, calm openings (punch-in rules), steady eased auto-framing, sub-pixel zooms centred on the
  focus point, source/30/60/90 fps, square-video framing, no console windows on Windows, vertical
  Full HD edit copies.
- Local AI and assistant ([../LOCAL_AI_AND_SKILLS.md](../LOCAL_AI_AND_SKILLS.md)): thinking on with
  its own budget, 15-minute local time limit, full-access assistant over every setting (undo,
  always-ask list), routing fixes; 42 editing skills used by every AI decision; Skills page.
- Platforms ([../ONE_CLICK_CONNECT.md](../ONE_CLICK_CONNECT.md)): TikTok (inbox drafts / direct
  posts), Facebook Page Reels, Pinterest video Pins; one relay page for every HTTPS-only sign-in;
  downloads from TikTok, Facebook, Twitch, Pinterest, X, Vimeo, Reddit, Dailymotion.
- Full automation and several accounts ([../AUTOMATION.md](../AUTOMATION.md)); since 0.5.1 also
  the trending videos and Shorts themselves as a source (credited; each Short waits for the owner's
  OK on the Full automation page; creators who allow clipping can post by themselves).

To verify with real accounts: register each app (Settings → Accounts walks through it), post one
Short per platform, check the TikTok draft arrives in the inbox, the Facebook Reel and the Pin
appear; run Full automation once with a YouTube API key and your niche (and once with *Trending
videos & Shorts* on: check the picks, the skipped music/short videos and the Approve button); render
a 60 fps and a square clip on the Windows PC and check that no console window appears.

Open for the trending source: YouTube's API has no Shorts chart (the week's most viewed #shorts
search stands in); a per-creator "already clipped by many channels" signal (saturation) and asking a
creator for permission from the page are not built.

## 1. Stage 3 — visual editing (done) and what it left open

Built: motion effects, pacing engine, split-screen, library B-roll, word-pop and highlighter captions
([../VISUAL.md](../VISUAL.md)). Open items, in order of value:

| Item | Plan | Hooks in the code |
|---|---|---|
| Small faces in the general analysis | move `split.sample_faces`' tile grid (960 px, half-height tiles) into `media/analysis.visual_features` and the reframer, re-baseline highlight visual scores | `media/analysis.py`, `vendor/autoclip/reframe/faces.py` |
| Stock B-roll | implement `visual.broll.StockSource` for one provider behind an integration switch + API key, licence recorded per placement, downloads through `ingestion` SSRF-safe code | `visual/broll.py` |
| Model-chosen B-roll concepts | optional validated JSON (line → visual query) when a model is connected | `visual/broll.py::plan` |
| Active-speaker highlight in split-screen | per-face mouth activity (Face Landmarker MAR, already used by the reframer) per half → accent border on the speaking half | `visual/split.py`, `vendor/autoclip/reframe/speaker.py` |
| Beat-synced cuts | onset/beat detection on the music track; snap pacing cuts within ±120 ms | `visual/motion.py::_pace` |
| Motion graphics (animated numbers, icons, charts, lower thirds) | ASS/drawtext templates triggered by numbers and names in the transcript | `media/render.py`, `vendor/autoclip/captions.py` |

## 2. Stage 4 — audio & finishing (next)

Dialogue chain (FFmpeg only: `highpass`, `afftdn`/`arnndn` with a bundled RNNoise model, `deesser`,
`dynaudnorm` limited), presets in `clips` settings; ducking already exists (`sidechaincompress`).
Colour: `eq`/`colorlevels` auto-exposure from the analysis brightness stats, optional LUT from the
library. Export presets per platform + an extended `quality_check` (pixel format, SAR, A/V start
offset, stream durations).

## 3. Stage 5 — self-evaluation and feedback (the learning loop)

- **Evaluation report** per render: reuse `check_timeline` + `shorts.hook.score_opening` on the
  output timeline + QC + caption report → `Render.quality_report["editorial"]`.
- **Weaknesses → suggestions**: each rule failure maps to a concrete, applicable change on the
  timeline (drop/extend a segment, move the hook, extend the tail); store as `suggestions[]` with
  `apply` payloads; the UI shows approve/reject per suggestion.
- **Feedback**: new table `editorial_feedback(clip_id, suggestion_key, decision, scope project|global,
  created_by)`; aggregate per rule/role/mode; promote to a preference only after repeated,
  consistent decisions (e.g. ≥ 3 of 4) — never from one rejection; store promoted preferences in Mem0
  (brain scope) and as explicit parameters (e.g. `allow_cold_open`, tolerance), viewable and
  resettable in Learning → Memory.
- **Before/after**: keep superseded renders (already the case) and show both; claim "better" only
  with owner ratings or retention data (`analytics/retention.py`).

## 4. Stage 6 — platform

Editable multitrack timeline UI over `Clip.editorial` (segment drag/trim with sentence snapping, role
edit, re-render of that clip only); saved recipes (named `Recipe` rows, reusing `batches/recipe.py`);
translation (subtitle translation through the Model Hub, validated per cue, original kept);
searchable library (index sentence embeddings per source — the `SentenceTable` vectors — into
pgvector; "find where the speaker talks about AI"); API/MCP per the design in the audit §9.

## 5. Known gaps in what was built (fix when touching the area)

- Funny mode needs laughter in the audio; a text-only joke finder (model over chapter text) is not
  built.
- With a cold open, the Shorts hook score is computed on the source span start, not on the line
  that actually plays first.
- Manual trims turn an editorial clip into a plain clip (by design for now); the assistant's
  "cut the first 3 s" therefore applies to the span, not to the timeline.
- The chapter cache is keyed by source and sentence count, not by transcript id.
- Rule thresholds (hook ≥ 0.6 for cold opens, 2.2 × target payoff reach, laughter 0.3, B-roll match
  0.65, pacing 2.5/3.5/5 s) were tuned on synthetic and TTS recordings only — revisit with the Phase 15
  footage set.
