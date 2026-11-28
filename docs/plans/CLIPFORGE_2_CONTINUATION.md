# CLIPFORGE 2.0 — where development continues

State at the end of the session of 2026-11-28 (branch `claude/funny-mccarthy-lqw6tx`). Stages 1 and 2
of the roadmap are done; Stage 3 is next. Read [CLIPFORGE_2_AUDIT_AND_ROADMAP.md](CLIPFORGE_2_AUDIT_AND_ROADMAP.md)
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

4. The Windows installer in `dist/windows/` (0.4.0) was **not rebuilt**: it still contains the code
   before this work. Its texts were updated (1.6 GB speech model). Rebuild with
   `installer/windows/build.sh` and choose a version number (2.0.0 suggested) when releasing.

## 1. Stage 3 — visual editing (next)

| Item | Plan | Hooks in the code |
|---|---|---|
| Motion effects | eased punch-in/out (`zoompan`-free: animated `crop` with expressions over the existing per-piece crop), decided per segment role (hook punch-in, payoff emphasis) with an editorial justification string; anti-jitter = reuse One-Euro smoothing | `media/render.py::build_filtergraph` (`zoom_windows`), `EditPlan.overlays` |
| Pacing engine | target a visual change every 2–4 s where content allows: alternate punch-in on cuts already exists; add cut-on-sentence-boundary variety and slower holds for high-emotion rows (`SentenceRow.emotion`) | `editorial/signals.py`, `render.plan_timeline` |
| Split-screen | two tracked faces → top/bottom 9:16 layout; requires per-face crop paths from `vendor/autoclip/reframe` tracks and a `vstack` branch | `render.crop_path_for`, `vendor/autoclip/reframe/__init__.py` |
| B-roll | concepts from the transcript (`textutils.keywords` + model), owner library first (`LibraryItem.kind == "broll"`, rights confirmed), optional stock search behind an integration switch; insert as overlay segments that keep the dialogue audio | `LibraryItem`, `Segment` (add role `broll` with `asset_id`) |
| Dynamic captions | active-word highlight exists; add phrase highlight and emphasis colour from power words | `vendor/autoclip/captions.py`, `shorts/captions.py` |

## 2. Stage 4 — audio & finishing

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
- Rule thresholds (hook ≥ 0.6 for cold opens, 2.2 × target payoff reach, laughter 0.3) were tuned on
  synthetic and TTS recordings only — revisit with the Phase 15 footage set.
