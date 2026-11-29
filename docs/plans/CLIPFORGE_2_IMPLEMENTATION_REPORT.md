# CLIPFORGE 2.0 — implementation report (Stages 1, 2 and 3)

Session of 2026-11-28, branch `claude/funny-mccarthy-lqw6tx`. Plan and architecture:
[CLIPFORGE_2_AUDIT_AND_ROADMAP.md](CLIPFORGE_2_AUDIT_AND_ROADMAP.md). Next steps:
[CLIPFORGE_2_CONTINUATION.md](CLIPFORGE_2_CONTINUATION.md). User documentation: [../EDITORIAL.md](../EDITORIAL.md).

## Test environment and honesty notes

- Linux container, 4 CPU cores, 15 GB RAM, PostgreSQL 16 + pgvector, Redis, FFmpeg (with flite).
- **Not reachable:** Hugging Face (Whisper weights), the Ollama registry (Qwen weights), alphacephei
  (Vosk). So **no real speech-recognition model and no real local LLM ran in this session.**
  Whisper is exercised with a recording stand-in model object; Ollama with the repository's fake
  provider server (documented API shapes); the end-to-end run uses a *reference-script* engine that
  returns the text the test speech was synthesised from (labelled `reference_script` in the data).
- MediaPipe models (YAMNet, BlazeFace, Face Landmarker, USE) were downloaded from Google's official
  host and **did** run for real, including in the end-to-end test.
- The container lacked `libEGL`; with it missing, MediaPipe's text embedder silently fell back to
  lexical vectors and one existing test failed. Installing `libegl1 libgles2` (which the Docker image
  already does) fixed it — an environment issue, not a code bug.

## Test results

| Run | Result |
|---|---|
| Baseline before any change (`main` at a95e25f) | 278 passed, 1 failed (`test_memory_survives_process_restart` — the libEGL issue above), 6 skipped (no ASR model: "BLOCKED") |
| After Stage 1 | 310 passed, same 1 failure, 6 skipped — no regressions |
| After Stage 2 (full suite) | **322 passed, 0 failed, 6 skipped** (skips: no ASR model ×5 "BLOCKED", PostgreSQL refuses to run as root ×1), with `libegl1` installed |
| After the last fixes (affected files incl. the end-to-end run) | 104 passed |
| After Stage 3 (full suite) | **347 passed, 0 failed, 6 skipped** (same six environment skips) — 23 new Stage 3 tests incl. two end-to-end runs with real FFmpeg |
| New tests | `test_stage1_speech.py` (24), `test_stage1_llm.py` (9), `test_stage1_second_look.py` (5), `test_stage2_editorial.py` (12), `test_stage2_e2e.py` (1, slow), `test_stage3_visual.py` (12), `test_stage3_captions.py` (10), `test_stage3_e2e.py` (1, slow) |
| Frontend | `tsc --noEmit` clean; browser check (below) |

## Browser check of the new UI

API (local mode) + `next dev` against a separate database seeded by the real editorial code on the
synthetic recording (no renders), driven with Playwright at 1440 px and on an iPhone 13 profile: no
page errors, no HTTP 5xx, no horizontal scrolling. The project page shows the chapter list and, per
clip, the editorial timeline (mode, speech length vs target, who decided, chapter, roles with times
and lines, rationale, warnings); Settings shows *Editorial modes*. Four presentation problems found
this way were fixed: the clip header showed the source span instead of the edited length; Funny
clips used the whole setup as heading; rationale lines were duplicated as badges; quoted lines were
cut mid-word without an ellipsis. Segment rows now stack on phones.

Stage 3 UI (same method): Settings → Visual editing and the clip's *Visual edits* panel (each
effect with its time in the finished clip, size and reason; pacing before/after; B-roll and B-roll
ideas) — no page errors, no 5xx, no horizontal scrolling at 1440 px or on a phone.

## Feature reports

### 1A. Speech recognition upgrade — implemented

- **Architecture:** model chain `large-v3-turbo` → `medium` → any installed model
  (`media/models.py::whisper_chain`), chosen per transcription (`FasterWhisperEngine.chosen_model`);
  decoding options built in one place (`decode_options`): VAD, beam 5, `condition_on_previous_text`
  off, `hallucination_silence_threshold` 2 s, temperature fallback, compression/log-prob thresholds,
  `task="transcribe"`, per-window disfluency hint via `hotwords` (Whisper's `initial_prompt` reaches
  only the first window); language detection *before* decoding for "auto"; post-processing
  (`media/speech.py`): monotonic timings, loop collapse, isolated-hallucination removal, filler
  tagging (hesitation/discourse; English/Hindi/Urdu), stats saved in the transcript file; language
  names normalised to ISO codes everywhere; Unicode-aware tokens/sentences; Noto fonts by script and
  RTL for Urdu; opt-in hesitation cuts.
- **Files:** `config.py`, `media/transcription.py`, `media/models.py`, `media/speech.py` (new),
  `media/textutils.py`, `media/render.py`, `media/thumbnails.py`, `media/subtitles.py`,
  `handlers/media_jobs.py`, `handlers/video_workflow.py`, `brain/intents.py`, `publishing/service.py`,
  `services/app_settings.py`, `cli.py`, `desktop.py`, `assets/fonts/*` (+2 Noto, OFL), frontend
  settings/types, installer strings, docs.
- **Dependencies:** none new (faster-whisper 1.2.1 already knows `large-v3-turbo`).
- **Tests:** chain selection incl. legacy `small`; decoding options; auto-language path with a stand-in
  model; fallback download order; Unicode tokens/sentences; filler tagging in 3 languages; clean-up
  (timings, loops, hallucinations); language normalisation incl. chat intents; "auto" subtitle check;
  libass font selection verified from FFmpeg's own `fontselect` log for Urdu, Hindi, English;
  hesitation cuts.
- **Results:** all pass. Rendered Urdu frame inspected: glyphs shaped and joined; before the RTL fix
  the word order was reversed, after it correct.
- **Limitations:** real accuracy (WER), speed and memory of `large-v3-turbo` on CPU **not measured**
  (weights unreachable). Mixed-language output script (Urdu script vs romanised) is whatever Whisper
  produces. No diarisation added.
- **Performance impact:** turbo is ~3× the download of `small` (1.6 GB vs 0.48 GB) and needs more
  memory while transcribing; expected slower than `small` on CPU — to be measured (continuation §0).
  Post-processing is linear and negligible.

### 1B. Local LLM integration — implemented

- **Architecture:** `TaskSpec.prefer_models` + `CLIPFORGE_EDITORIAL_MODELS` (`qwen3.5:9b`, `qwen2.5:7b`)
  rank a connected preferred model first; Ollama `think: false` for thinking-capable models (from
  `/api/show` capabilities, family name otherwise), retried without the flag when refused;
  `keep_alive`; `extract_json` ignores `<think>` blocks; `complete_json` makes one repair attempt on
  the same model with the pydantic error before falling back; recommended local models with a
  memory-fit flag from the PC's RAM.
- **Files:** `providers/hub.py`, `providers/adapters.py`, `providers/local_ai.py`,
  `api/routes/local_ai.py`, `config.py`, `frontend/components/LocalAICard.tsx`, `frontend/lib/types.ts`,
  `tests/fakes/provider_server.py` (fake `/api/show`, think refusal).
- **Dependencies:** none.
- **Tests:** preference picks qwen3.5 then qwen2.5; `think` sent only to thinking models and dropped on
  refusal (remembered); switch to allow thinking; `<think>` stripping; repair success and disabled
  repair; recommended models + memory fit. One existing assertion changed on purpose
  (`test_assistant.py`: first recommended model is now `qwen3.5:9b`, as requested).
- **Results:** all pass (contract tests).
- **Limitations:** no real Qwen run; quality of Qwen 3.5 9B vs 2.5 7B decisions not benchmarked.
- **Performance impact:** `think: false` avoids hidden reasoning tokens; actual latency unmeasured.

### 1C. AI second look v2 — implemented

- **Architecture:** shortlisted candidates shown sentence by sentence with ±2 sentences of context and
  measured cues; the model rates hook/standalone/value/payoff/overall and may set `start`/`end`
  sentence numbers; `apply_boundaries` validates range, order and requested length, re-scores the
  moved window locally and records the change; the transcript index is built once per selection.
- **Files:** `media/highlights.py`, `handlers/video_workflow.py`.
- **Tests:** valid move (question pulled in, payoff kept), out-of-range and too-long moves refused,
  `select` end to end with a model, local-only fallback.
- **Limitations:** the model still sees at most 12 shortlisted windows (unchanged budget).

### 2. Editorial intelligence — implemented (rule-based + model-validated)

- **Architecture:** `clipforge/editorial/` — `contracts.py` (Chapter, Segment, EditorialTimeline, model
  answer schemas with sentence numbers only, `check_timeline` rules), `signals.py` (multimodal sentence
  table), `chapters.py` (TextTiling + cues, optional model titles, cached `Analysis(kind="chapters")`),
  `perfect30.py` (12-step workflow; rules editor; model editor with validation, one correction round,
  rules fallback), `funny.py` (laughter spans, punchline/setup/reaction/ending, rejection of laughter
  without a line, optional model veto), `service.py` (entry point, clip rows). Rendering:
  `render.plan_timeline` cuts segments in play order and never tightens punchline/reaction pauses;
  the Shorts stages keep the editor's opening and ending. Requests carry `mode`/`target_seconds` from
  chat, batch recipes or Settings → Editorial modes. `Clip.editorial` (migration 0007). Manual trims
  supersede a timeline (kept for inspection). UI: editorial panel per clip, chapter list, settings.
- **Files:** `editorial/*` (new), `media/render.py`, `media/highlights.py`, `handlers/media_jobs.py`,
  `handlers/video_workflow.py`, `brain/intents.py`, `brain/chat.py`, `batches/recipe.py`,
  `services/app_settings.py`, `services/clip_edits.py`, `api/routes/projects.py`, `db/models.py`,
  `migrations/versions/0007_clip_editorial.py`, frontend `EditorialPanel.tsx`,
  `settings/EditorialSection.tsx`, `ClipCard.tsx`, `videos/[id]/page.tsx`, `types.ts`.
- **Dependencies:** none.
- **Tests:** sentence cues; chapters on a 3-topic recording (boundaries within ±3 sentences of the true
  topic changes, contiguous, titled); Perfect 30 rules (3 timelines, 24–36 s, hook first, never an
  intro, the money story runs question → … → "That is the whole trick"); timeline rules (overlap, length,
  long hook, dangling ending); model timeline accepted with grounded hook text; broken model timeline
  → one correction round → rules fallback with the reason on the clip; Funny mode (punchline found,
  story kept as setup, ends after the laugh before the next line, giggle during a greeting rejected);
  no laughter → explanation; model veto; plan_timeline play order and comedic timing; **end to end**:
  chat "Make 2 perfect 30 second shorts from <link>" → download → real YAMNet/MediaPipe/scene
  analysis → chapters → editorial clips → real face-aware render with captions → QC (dimensions,
  codec, duration) → the render opens on the chosen hook.
- **Actual results (end-to-end run, TTS test video, 95 s):** clip 1, 33.6 s of speech, rule-based:
  "Here is the biggest mistake…" → "They charge too little…" → "A designer I worked with doubled her
  rates…" → "She lost two clients…" → "That is the power of charging what you are worth." → "So here is
  my number one tip." → "Never compete on price." → "Compete on value." → "If you remember one thing…,
  remember that." (filler aside "Um, okay, so, let me just check my notes" and two weaker lines cut).
  Clip 2, 21 s, delivered **with the warning** "21.0s is outside the target 30s ±20%" (its topic ends
  the recording; the only earlier line is a call to action).
  Three rule weaknesses surfaced by this run were fixed and are covered by tests: "…remember that."
  was flagged as a dangling ending; a conclusion line was cut as "weak"; a line referred to by the
  next one ("A designer…" before "She lost…") was cut.
- **Performance (measured, synthetic 49-minute recording, 590 sentences, this container):** sentence
  table 4.6 s (USE embeddings), chapters 0.02 s, Perfect 30 rules 0.9 s, Funny < 0.01 s, the existing
  standard selection 5.8 s for comparison. End-to-end test (95 s video, 2 clips, everything local)
  ~100 s wall time. Model-path latency not measured (no real model).
- **Limitations:** listed in [KNOWN_LIMITATIONS.md](../KNOWN_LIMITATIONS.md) and continuation §5 —
  thresholds tuned on synthetic/TTS data only; Funny needs audible laughter; cold-open hook score
  measured on the span start; manual trims flatten a timeline.

### 3. Visual editing — implemented (all switches off by default)

- **Architecture:** `clipforge/visual/` — `contracts.py` (MotionEffect with a required reason,
  SplitLayout, BrollPlacement, VisualPlan), `motion.py` (role-based effects, pacing engine, FFmpeg
  expressions, capability probe), `split.py` (960 px tile-grid face sampling, two-person detection,
  face-safe 9:8 boxes), `broll.py` (eligible lines, library matching, placement, prompt ideas),
  `plan.py` (output-timeline mapping of keeps, cuts and editorial roles; one plan per render). The
  renderer gained `motion_chain` (per-frame `scale` + fixed `crop` about the face, 2× supersampled),
  `split_piece_chain` (two crops `vstack`ed with a divider; captions on the divider) and
  `broll_chain` (cover-scaled library clips overlaid in their windows; audio untouched). Settings
  section `visual`; per-project overrides from chat ("with b-roll", "split screen", "zoom effects",
  "no b-roll") and batch recipes. Caption presets `word_pop` and `highlight`; the caption style
  names moved into `media/caption_styles.py` (previously duplicated in 7 places).
- **Files:** `visual/*` (new), `media/render.py`, `media/caption_styles.py` (new),
  `vendor/autoclip/captions.py`, `handlers/media_jobs.py`, `services/app_settings.py`,
  `services/clip_edits.py`, `brain/intents.py`, `brain/chat.py`, `brain/assistant.py`,
  `batches/recipe.py`, `api/routes/projects.py`, frontend `VisualSection.tsx`, `EditorialPanel.tsx`
  (`VisualPanel`), `ClipCard.tsx`, `ClipsSection.tsx`, settings page, `types.ts`; docs `VISUAL.md`.
- **Dependencies:** none.
- **Tests:** `test_stage3_visual.py` (12): role-based effects, ease-back rule, pacing fills long shots
  at word boundaries within caps, content-aware intervals, smooth bounded zoom curve, **dot-tracking
  render** (no backward steps, acceleration < 1.2 px), render with motion passes QC, split
  detection rules, **split render checked with the face detector: one face in each half**, B-roll
  matching/protection, **B-roll render checked by frame colour** (only inside its window; audio and
  duration intact), output-timeline mapping, everything-off = unchanged. `test_stage3_captions.py`
  (10): one style list, word-pop markup, highlighter markup, chat names, libass renders.
  `test_stage3_e2e.py` (1): settings + library upload API + chat link → Perfect 30 clip rendered with
  motion, pacing and B-roll.
- **Actual results (end-to-end, TTS test video):** push-in 0–3 s on "Here is the biggest mistake
  most small…", two pacing cuts where a shot had held 9.1 s and 9.6 s, payoff punch-in on "If you
  remember one thing from this video…"; the library clip "Designer at her desk with clients" placed at
  9.5–12.2 s on "A designer I worked with doubled her rates last year." (match 0.98). QC passed.
- **Found and fixed while testing:** the per-source face analysis (640 px proxy) missed two 140 px
  faces in a 1080p interview — split-screen samples at 960 px on a tile grid (both faces found at 0.96
  confidence, ~40 ms per frame); the off-screen-content guard switched two-person shots to the blurred
  "fit" layout before the split layout could apply — the layout now takes priority; captions covered
  the lower person — moved to the divider; pacing punches eased back (so their end was no visual
  change) and gave up after one blocked word; the B-roll threshold 0.5 accepted a weakly related line
  (0.58) — calibrated to 0.65 (unrelated ≈ 0.53 with the local embedder); "highlights" in a chat
  message could have selected the highlighter caption style.
- **Limitations:** see [../VISUAL.md](../VISUAL.md) and continuation §1 — no stock search, static split
  boxes, no active-speaker highlight, no beat sync, no motion graphics. On Windows (Server 2022/2025, the
  app's FFmpeg 6.0) the CI render check confirmed per-frame zoom support and rendered motion, B-roll and
  split-screen clips that passed QC (run 46191412830).
- **Performance (measured here):** 2× supersampled zoom ≈ 2.8× the cost of 1× inside effect windows
  only (90 frames 1080×1920: 4.8 s vs 1.7 s incl. PNG writes); split face sampling ≈ 40 ms per sampled
  frame (1 per second, at most 90); B-roll matching is one embedding batch per clip. Stage 3
  end-to-end test (95 s source, one clip, all features on) ≈ 91 s wall time vs ≈ 100 s for the Stage 2
  run with two clips.

## Not implemented (by design of the staged plan)

Stages 4–7: dialogue enhancement, sound design, colour, export presets, self-evaluation/feedback
learning/editorial memory UI, editable multitrack timeline, recipes library, translation/dubbing, media
search, API/MCP (designed only), TalkNet; from Stage 3: stock B-roll, motion graphics, beat sync,
active-speaker highlight. See the roadmap.
