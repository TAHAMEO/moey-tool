# CLIPFORGE 2.0 — Architecture audit, competitive benchmark and roadmap

Phase 0 (read-only audit), Phase 2 (benchmark), Phase 12 (API/MCP design only), Phase 13
(capability coverage), Phase 14 (worker map) and the staged roadmap. Written before and during
implementation on 2026-11-28; what was then built is in
[CLIPFORGE_2_IMPLEMENTATION_REPORT.md](CLIPFORGE_2_IMPLEMENTATION_REPORT.md), and where to continue is in
[CLIPFORGE_2_CONTINUATION.md](CLIPFORGE_2_CONTINUATION.md).

Method: every module named below was read (core media pipeline in full; API, chat, memory,
learning, DB and frontend through a read-only sweep). Status words are literal: **present** = code
exists and is exercised by tests; **partial** = exists with stated gaps; **absent** = not in the code.

---

## 1. System at a glance

| Layer | Where | Notes |
|---|---|---|
| API | `backend/clipforge/api` (FastAPI, `/api/*`) | cookie sessions + CSRF, roles viewer < editor < admin < owner; `local_mode` (Windows) = owner without sign-in |
| Brain | `brain/chat.py` (LangGraph: understand → recall → act → respond), `brain/intents.py` (regex parser, LLM only for free chat), `brain/assistant.py` (clip edits as validated `Plan`/`Step`) | works without an LLM for every regex intent |
| Jobs | `jobs/queue.py`, `jobs/worker.py` (Postgres queue, leases, checkpoints), `handlers/*` | queues `default` and `media`; the video workflow is a checkpointed LangGraph (`handlers/video_workflow.py`) |
| Media | `media/*` (ffmpeg_tools, transcription, analysis, highlights, render, subtitles, thumbnails, live) + `vendor/autoclip` (MIT: reframe, captions, export) + `shorts/*` (hook, loop, re-hook, packaging, originality, A/B) | all local, CPU |
| AI | `providers/hub.py` (routing by capability/cost/budget, cache, fallback, JSON validation), `providers/adapters.py` (OpenAI-compatible, Ollama native, Gemini, Anthropic), `providers/local_ai.py` (detect/connect/pull Ollama) | local-first |
| Memory / learning | Mem0 on pgvector (`memory/`), `knowledge/`, `learning/engine.py` (permutation-tested correlations → strategies → experiments), `analytics/retention.py`, `shorts/abtest.py` | |
| Data | PostgreSQL 16 + pgvector; files in `storage/` (local or S3) | migrations 0001–0006 (+0007 this work) |
| Frontend | Next.js (`frontend/app/(app)/*`) | My Videos (ClipCard, Adjust = numeric start/end + caption style + re-render), Brain Chat, Settings, Learning |
| Delivery | Docker Compose; Windows NSIS installer (`installer/windows`, no Docker) | |

## 2. The video pipeline end to end (before this work)

```
chat link / upload / watched folder
  └─ workflow.video (LangGraph, checkpointed)
       resolve (12 access states) ─► acquire (direct URL, yt-dlp public, upload) ─► media.prepare
         (mezzanine, 16 kHz mono asr.wav, low-res proxy)
       ─► media.transcribe ∥ media.analyze
            transcribe: engine = WhisperX → faster-whisper(small) → Vosk; 5-min chunks cut at quiet
                        points, each a checkpoint; Vosk output gets pause-based punctuation
            analyze: PySceneDetect scenes, visual features (sharpness, motion, BlazeFace faces,
                     tiled), YAMNet events (laughter/applause/music/…), loudness curve + silences
       ─► select: highlights.generate (every sentence-aligned window in [min,max]) → 10 local
                  scores × strategy weights → shortlist → optional LLM re-rank ("AI second look",
                  35 % blend) → overlap/semantic dedupe → validate_context (pull in previous
                  sentence for dangling openers) → padded bounds → Clip rows
       ─► media.render per clip × aspect: shorts_stage (hook score/rebuild, loop seam, adaptive
            length, kinetic power words, packaging variants, A/B arm) → plan_edits (cut pauses >
            0.7 s and filler asides) → AutoClip crop path (faces, speaker, One-Euro smoothing, no
            interpolation across cuts) → one FFmpeg filtergraph (trim/crop/punch-in/zoom windows/
            fades/watermark/ASS captions/music ducking/loudnorm) → QC (ffprobe codec, size,
            duration, fps, loudness, true peak, black frames) → SRT/VTT, thumbnails
       ─► package (metadata, variants) ─► publish_gate (approval/originality/hook gate) ─► publish ─► finalize
```

## 3. The systems named in the brief — verified status

| System | Status | Where | Finding |
|---|---|---|---|
| Faster-Whisper | present | `media/transcription.py` | default model `small`; word timestamps, VAD, beam 5; **no** language detection step, no disfluency handling, no hallucination guard, no model fallback chain |
| Ollama / LLM | present | `providers/adapters.py` (native `/api/chat`, JSON-schema `format`, adaptive `num_ctx`), `providers/local_ai.py`, `providers/hub.py` | recommended models were Qwen 2.5 3B / Llama 3.2 3B / Qwen 2.5 7B; no control of "thinking" for reasoning models; invalid JSON → next provider only (no repair) |
| YAMNet | present | `media/analysis.py::audio_events` (MediaPipe AudioClassifier, pinned model hash) | used only as a 0.25-weight reaction term inside the emotion score |
| MediaPipe | present | BlazeFace (tiled) in analysis/thumbnails; Face Landmarker in vendored reframe; USE text embedder | needs `libEGL`/`libGLES` (Docker image has them; a bare container without them silently degrades USE to lexical vectors — this caused the one baseline test failure here) |
| Speaker detection | partial | `vendor/autoclip/reframe/speaker.py` (mouth-aspect-ratio activity + optional diarisation) | diarisation only from WhisperX; with faster-whisper there are no speaker labels |
| USE memory | present | `providers/embeddings.py` (`local-hybrid-v1` = 100-d USE + 256-d lexical hashing), Mem0 on pgvector | |
| Clip candidate generation | present | `media/highlights.py::generate` | exhaustive sentence windows, 10 interpretable scores; English-only lexicons |
| AI second look | present (limited) | `media/highlights.py::llm_rerank` | rated a pre-cut shortlist; could not change boundaries, saw no context or audio cues |
| FFmpeg rendering | present | `media/render.py` | single pass, robust (UTF-8, channel layout fix for FFmpeg 6.0), verified by QC |
| Caption generation | present | `vendor/autoclip/captions.py` (5 presets), `shorts/captions.py` (kinetic power words), `media/subtitles.py` | fonts Latin-only (Anton, Inter) |
| Zoom / crop | present | punch-in on alternating jump cuts; zoom windows (re-hook); AutoClip crop path; blurred "fit" for text shots | fixed 1.12 punch-in, no eased motion |
| Chat & control | present | `brain/*`, `services/control.py` | |

## 4. Reusable components (kept and built on)

The checkpointed workflow and job queue; the access resolver; transcription chunking/checkpoints;
YAMNet/MediaPipe analysis (cached per source as `Analysis` rows); the highlight index (sentences,
per-sentence features, embeddings) and its ten scores; the renderer and QC; hook/loop/re-hook
modules; the Model Hub (routing, budgets, cache, JSON validation); Mem0 memory; the learning engine.
Nothing was rewritten wholesale; new behaviour is added beside it and switched by settings/requests.

## 5. Bugs, bottlenecks, duplication

**Verified and fixed in this work** (each has a test):

| # | Bug | Effect | Fix |
|---|---|---|---|
| 1 | `textutils.WORD_RE = [a-z0-9']` and sentence ends only on `.!?…` | Urdu/Hindi transcripts became one token-less "sentence": no clip candidates | Unicode tokens incl. Devanagari/Arabic combining marks; `۔ ؟ । ॥` end sentences; long unpunctuated runs split at the longest pause |
| 2 | Chat "urdu captions" stored `languages: ["urdu"]` and passed it to Whisper | faster-whisper rejects non-ISO codes → transcription failed | `speech.normalize_language` at every entry point |
| 3 | Caption/overlay/thumbnail fonts Latin-only | Hindi/Urdu burned captions render as missing glyphs | bundled Noto Sans Devanagari / Noto Naskh Arabic (OFL), chosen by script |
| 4 | ASS styles with default base direction | Urdu caption lines laid out left-to-right (read backwards) | `Encoding -1` (libass auto base direction) for Arabic-script captions |
| 5 | `subtitles.validate(expected_language="auto")` | blocking "language" failure for every clip | "auto" never fails the check; the detected language is used |
| 6 | YouTube `defaultLanguage` from the raw setting | an "auto"/name value would be sent to the API | ISO code from the transcript, omitted when unknown |
| 7 | `_Index.level_std` on a flat loudness curve | NaN → every total score NaN | guarded |

**Found by the read-only sweep, not reproduced or fixed here** (static reading; listed so they are
not lost — `B/` = `backend/clipforge/`):
- `B/brain/assistant.py:43` `Step.clip` requires ≥ 0 while `intents.clip_refs` returns -1 for "last clip" → ValidationError (500) in `local_plan` without a model.
- `B/brain/assistant.py:321-335` multi-clip step reports earlier clips as changed after a rollback.
- `B/services/clip_edits.py:59-61` per-clip caption style/burn are job options only → a later re-render reverts them.
- `B/api/routes/memory.py:62-80` PATCH/DELETE `/memory/{id}` has no ownership/scope check.
- `B/learning/engine.py:247-250` each learning run re-adds identical brain memories.
- Suggestion cards PATCH `/settings` (admin-only) → 403 for editors.
- GET endpoints that write (`/analytics/retention`, `/analytics/ab-tests`, `/learning/strategies`).
- Duplication: the caption-style list in 6 places; approval logic in chat and jobs; two experiment systems (`Experiment`/`Strategy` vs `ABTest`).

**Bottlenecks**: CPU transcription is the longest step (model-size bound); `highlights.generate`
scores every window (5.8 s for a 49-minute recording here, see the report); USE embeddings ~8 ms per
sentence; rendering is one FFmpeg pass per clip × aspect (face tracking dominates on long clips).

## 6. Competitive benchmark (Phase 2)

Sources were re-checked on 2026-11-28 by web search; vendor pages were partly visible only. Pricing
and limits change often and are not used here.

| Capability | (a) publicly documented | (b) vendor-reported claims | (c) our technical inference | (d) unknown |
|---|---|---|---|---|
| OpusClip ClipAnything | help centre: clips "any moment" using visual, audio and sentiment cues, incl. little-dialogue videos; picked as the "Clip model"; prompt-based selection | accuracy figures on Opus's blog (94 % precision, 97 % speaker ID, 89 % highlights) — inconsistent between posts, no independent benchmark | a multimodal ranker over ASR, frame embeddings and audio events | models, training data, scoring |
| OpusClip virality score | help centre: a 0–99 score on Starter/Pro plans | that it predicts performance | a learned ranking on engagement data | method and validation |
| OpusClip 4.0 / Agent Opus | launch blog (Nov 2026): an agent running research → script → storyboard → motion → voice → edit; Recipes (saved styles); XML export to Premiere/Resolve (listing) | B-roll matched to speech (aggregator summary only) | | reframing details |
| Vizard | official pages: speaker detection/"spotlight", Model v2 blog: score breakdowns and "virality reasons", full-context clips | | | scoring method; split-screen not confirmed by an official page |
| invideo AI clipper / Editor | product page: an agent picks moments from instructions and builds clips on a multitrack timeline; B-roll, music and SFX in one pass; trim, rearrange, reframe, caption and audio edits afterwards | invideo-written comparisons with OpusClip | | limits of the clipper (a stated 5-min/single-speaker limit applies to a different product) |

**What CLIPFORGE takes from this (product direction, not copies):** whole-recording understanding
before clipping (chapters); explanations with every score (already CLIPFORGE's style: reasons,
never "virality probability"); structured, editable timelines instead of one start/end pair;
saved editing recipes; conversational editing over a timeline; transparent decisions (which model
or rule chose each segment). CLIPFORGE's own identity: local-first, honest about access and
evidence, every AI decision validated against explicit editorial rules, and learning only from
measured, explainable feedback.

Sources: [OpusClip ClipAnything help](https://help.opus.pro/docs/article/how-to-use-clipanything),
[OpusClip virality score help](https://help.opus.pro/docs/article/virality-score),
[OpusClip 4.0 blog](https://www.opus.pro/blog/opusclip-4-0),
[Vizard Model v2 blog](https://vizard.ai/blog/meet-vizard-model-v2-full-context-clips-that-the-algorithm-actually-rewards),
[Vizard AI video editor page](https://www.vizard.ai/tools/ai-video-editor),
[invideo AI video clipper](https://invideo.io/make/ai-video-clipper/),
[Fast Company on ClipAnything](https://fastcompany.com/91178960/opusclip-ai-videos-social-media).

## 7. Model choices (Phase 1)

- **Speech:** faster-whisper `large-v3-turbo` (CTranslate2 conversion `mobiuslabsgmbh/faster-whisper-large-v3-turbo`, a name faster-whisper 1.2.1 knows) preferred, `medium` fallback, any installed model last. Not benchmarked here: Hugging Face is unreachable from this build environment.
- **LLM:** `qwen3.5:9b` exists in the Ollama library (6.6 GB Q4_K_M; capabilities: vision, tools, thinking) and is preferred; `qwen2.5:7b` is the fallback. Thinking is switched off for structured decisions (`think: false`, Ollama's documented top-level field), with a retry without the flag for servers that refuse it. Not run here: the Ollama registry is unreachable from this environment.
- **Kept without change:** USE (memory), YAMNet (audio events), MediaPipe (faces). AST and TalkNet: not adopted — no benchmark data in this environment to justify the extra weight (TalkNet stays the documented Stage 7 option in `vendor/autoclip/reframe/speaker.py`).

## 8. Roadmap (Phase 16 order) and status

| Stage | Scope | Status after this session |
|---|---|---|
| 1 | Speech upgrade, LLM integration, AI second look, config | **done** (tested; real-model runs blocked here — see report) |
| 2 | Chapter-first analysis, multimodal sentence signals, Perfect 30, Funny, hook/payoff/ending rules | **done** for the rule-based and model-validated paths (tested end to end with real media and a stand-in ASR) |
| 3 | Motion effects (eased punch-ins), face-following refinements, split-screen, B-roll engine, dynamic captions, content-aware pacing | **done** (motion, pacing, split-screen, library B-roll, word-pop/highlighter captions; tested with real FFmpeg renders) — stock B-roll search, beat sync and active-speaker highlight not done |
| 4 | Dialogue enhancement, ducking presets, sound design, colour correction, export presets + extended ffprobe verification | not started (loudnorm, ducking, QC already exist) |
| 5 | Self-evaluation report, weakness detection, improvement suggestions, approve/reject feedback, editorial memory, before/after | not started (the editorial timeline already records rules/warnings per clip — the evaluation input) |
| 6 | Editable multitrack timeline UI, recipes library, translation/dubbing, searchable media library, API/MCP | not started (design in §9) |
| 7 | TalkNet, advanced speaker tracking, more styles, NLE features | not started |

## 9. External API and MCP — design only (Phase 12)

Not implemented. Requirements: authentication, explicit permissions, safe file handling, no shell or
arbitrary filesystem access.

- **Identity:** personal API tokens (hashed, prefixed `cfk_`) created by the owner, each bound to a
  user and a role ceiling plus scopes; revocable; last-used time and IP recorded; every call audited
  (`audit_logs`). `local_mode` never applies to tokens.
- **Scopes:** `projects:read`, `projects:create` (link/upload/folder → workflow), `clips:edit` (bounds,
  captions, titles, timeline segments), `clips:render`, `publish:request` (creates a package in
  *approval required* state — an external agent can never publish without the owner's approval unless
  the owner sets `publish:auto` explicitly), `memory:read`, `settings:read`. No scope grants settings
  writes, user management, secrets or deletion.
- **Files:** inputs only as URLs through the existing resolver/SSRF guard, or via the chunked upload
  API; outputs only as signed, expiring media URLs. No paths are ever accepted or returned.
- **MCP server (stdio and streamable HTTP):** a thin client of the same REST API using a token; tools
  map one-to-one to scoped endpoints (`create_project`, `get_project`, `list_clips`, `edit_clip`,
  `set_timeline`, `rerender_clip`, `request_publish`, `search_recordings`), each with a JSON schema
  validated server-side; responses fence user content as untrusted data (existing
  `security/untrusted.py`).
- **Automation:** outbound webhooks (`project.ready`, `clip.rendered`, `publish.needs_approval`) signed
  with HMAC; rate limits per token; idempotency keys on create calls.

## 10. Capability coverage (Phase 13, 100 skills)

Legend: ✅ implemented · 🟡 partial · ⬜ not yet · 👤 needs user control or an external integration
by nature (documented, not automated).

| # | Skill | | Where / note |
|---|---|---|---|
| 1 | Story structure | ✅ | Perfect 30 roles hook→context→development→payoff→resolution |
| 2 | Pacing | ✅ | content-aware pacing engine (2.5/3.5/5 s), pause/filler removal; no beat sync |
| 3 | Emotional arc | 🟡 | emotion signal per sentence; no arc model |
| 4 | Selects | ✅ | candidate windows, chapters, editorial timelines |
| 5 | Narrative economy | ✅ | lowest-value middle lines dropped without breaking references |
| 6 | Tone | 🟡 | LLM reads context; no tone controls |
| 7 | Music to emotion | ⬜ | licensed music is a single library track |
| 8 | Sound design | ⬜ | Stage 4 |
| 9 | B-roll / montage | 🟡 | library B-roll matched to the dialogue + prompt ideas; no stock search, no montage |
| 10 | J/L cuts | 🟡 | B-roll cutaways keep the dialogue running (L-cut style); speaker cuts still cut both |
| 11 | Match cuts | ⬜ | |
| 12 | Cutaways / reactions | ✅ | Funny reactions + reaction punch-in; B-roll cutaways |
| 13 | Purposeful transitions | 🟡 | eased push/punch-ins with reasons, pacing cuts; no transition library |
| 14 | Scene reconstruction | ✅ | cold open (payoff first), re-ordered segments |
| 15 | Interview editing | ✅ | Q→A pairing, two-person split-screen |
| 16 | Documentary structure | ⬜ | |
| 17 | Commercial storytelling | ⬜ | |
| 18 | Social-first | ✅ | Shorts hook/loop/re-hook, 9:16 reframing |
| 19 | Trailer / teaser | ⬜ | multi-moment assembly across chapters not yet |
| 20 | Comedy timing | ✅ | Funny mode: setup/punchline/laugh, pauses kept |
| 21–40 | NLE mastery (advanced ops, shortcuts, macros, timeline org, nesting, compound clips, adjustment layers, multicam, trimming, sync mapping, proxies, mixed frame rates, timecode, VFR, relinking, templates, sequence/export presets, plugins, troubleshooting) | 🟡/⬜/👤 | proxies (✅ low-res proxy), VFR→CFR (✅ mezzanine at 30 fps), export presets (🟡 9:16/1:1/16:9), templates/recipes (🟡 batch recipes), multicam/nesting/compound/adjustment layers/plugins (⬜), shortcuts/macros/relinking/troubleshooting (👤 — UI/NLE skills, partly answered by docs and diagnostics) |
| 41 | Dialogue cleanup | 🟡 | pause/filler cuts, hesitation cuts (opt-in) |
| 42 | Noise reduction | ⬜ | Stage 4 |
| 43 | De-essing | ⬜ | |
| 44 | Room tone | ⬜ | |
| 45 | Sync drift | ⬜ | |
| 46 | Dialogue mixing | 🟡 | loudnorm per clip |
| 47 | Ducking | ✅ | sidechain compression under speech |
| 48 | SFX layering | ⬜ | |
| 49 | LUFS | ✅ | -14 LUFS default, true peak checked |
| 50 | Stems | ⬜ | |
| 51 | Channel layout | ✅ | explicit stereo layout (FFmpeg 6.0 fix) |
| 52 | Licensing | 👤 | rights confirmation required for library items |
| 53–64 | Colour & finishing (correction, shot matching, scopes, colour management, LUTs, log/RAW, skin tones, masking/tracking, qualifiers, HDR/SDR, banding/noise QC, broadcast levels) | ⬜ | Stage 4/9; black-frame/freeze QC exists |
| 65 | Titling | 🟡 | text hooks, re-hook lines |
| 66 | Typography | ✅ | 5 caption presets + Noto for Hindi/Urdu |
| 67 | Lower thirds | 🟡 | `clean_lower` caption style |
| 68 | Motion graphics | ⬜ | Stage 3 |
| 69 | Keyframing / easing | ✅ | eased zoom curves (smoothstep/ease-out), smoothed crop paths |
| 70 | Green screen | ⬜ | |
| 71 | Spill suppression | ⬜ | |
| 72 | Tracking | 🟡 | face tracking for reframing |
| 73 | Screen replacement | ⬜ | |
| 74 | Captions | ✅ | word-synced, kinetic, word-pop, highlighter, multilingual fonts, RTL |
| 75 | Caption timing | ✅ | monotonic word timings, CPS checks |
| 76 | Social ratios | ✅ | 9:16, 1:1, 16:9 |
| 77 | Vertical/square reframing | ✅ | face/speaker-aware crop paths |
| 78–87 | Delivery & codecs (codecs, compression, bitrate, resolution/fps specs, platform specs, broadcast QC, slates/bars/tone, safe areas, colour-space export, audio layout) | 🟡 | H.264/AAC MP4 yuv420p +faststart, ffprobe QC, platform size limits; slates/bars and colour-space tagging ⬜ |
| 88–98 | Workflow & assets (ingest/naming, folders, metadata, 3-2-1 backup, archive, asset management, version control, review, revision consolidation, handoff/conform, documentation) | 🟡/👤 | ingest + watched folders ✅, metadata ✅, backups ✅ (DB; media excluded), renders superseded not overwritten ✅, review via approvals 🟡, XML/EDL handoff ⬜, 3-2-1 offsite 👤 |
| 99 | Client communication / feedback translation | 🟡 | Brain Chat turns plain-language requests into edits |
| 100 | Scoping / estimating / revisions | 👤 | cost per clip ✅; estimates and deadlines are the owner's |

## 11. Logical worker map (Phase 14)

Responsibilities map onto existing processes (`default` and `media` queues); new code is modules
with typed contracts, not new processes.

| Responsibility | Module | Contract |
|---|---|---|
| Video ingestion | `ingestion/*`, `handlers/media_jobs.py::acquire/download/prepare` | `Source`, `MediaAsset` |
| Media analysis | `media/analysis.py` | `Analysis(kind=scenes|visual|audio_events|audio_profile)` |
| Chapter detection | `editorial/chapters.py` | `Chapter`, `Analysis(kind=chapters)` |
| Speech recognition | `media/transcription.py`, `media/speech.py` | words `{text,start,end,conf,filler?}` |
| Audio intelligence | `media/analysis.py::audio_events/audio_profile` | events `{t, laughter, applause, …}` |
| Speaker detection | `vendor/autoclip/reframe/speaker.py` | crop path strategies |
| Visual analysis | `media/analysis.py::visual_features` | per-sample faces/sharpness/motion |
| Context understanding | `editorial/signals.py` | `SentenceTable` |
| Clip discovery | `media/highlights.py`, `editorial/perfect30.py`, `editorial/funny.py` | `Candidate`, `EditorialTimeline` |
| Virality (potential) scoring | `media/highlights.py` scores, editorial scores | explained 0–1 sub-scores, never view predictions |
| Storytelling / hook / funny | `editorial/*`, `shorts/hook.py` | roles, `LLMTimeline`, `LLMJokeVerdict` |
| Editorial decision | `editorial/service.py` | `check_timeline` rules |
| Pacing | `media/render.py::plan_edits/plan_timeline` | `EditPlan.keep` |
| Reframing / split-screen | `media/render.py::crop_path_for` + AutoClip, `visual/split.py` | `CropPath`, `SplitLayout` |
| B-roll / motion / pacing | `visual/broll.py`, `visual/motion.py`, `visual/plan.py` | `BrollPlacement`, `MotionEffect`, `VisualPlan` |
| Colour / sound design | — | Stage 4 |
| Caption generation / translation | `vendor/autoclip/captions.py`, `media/subtitles.py` | ASS/SRT/VTT (translation ⬜) |
| Audio enhancement | `media/render.py` (loudnorm, ducking) | |
| Timeline management | `Clip.editorial` | `EditorialTimeline` JSON |
| FFmpeg rendering | `media/render.py::render` | one filtergraph |
| Quality assurance | `media/render.py::quality_check`, `media/subtitles.py::validate` | `quality_report`, `subtitle_report` |
| Self-evaluation / feedback learning / editorial memory / reporting | `learning/*`, `memory/*` (+ Stage 5) | |
| Export | `media/render.py` aspects, packages | `Render`, `OutputPackage` |

## 12. Test and benchmark plan (Phase 15)

Footage matrix to collect (owner-supplied, rights cleared): podcast (2 speakers, 60 min), interview,
lecture, noisy outdoor vlog, Urdu, Hindi, Urdu–English code-switching, music-heavy, stand-up/comedy
with audience, gaming, portrait phone video. Metrics: WER/CER against a hand transcript (per
language), word-timestamp error (forced-alignment reference), hook/ending/coherence ratings by the
owner (blind A/B of standard vs Perfect 30 clips), caption error rate, crop jitter (frame-to-frame
crop centre variance), integrated LUFS/true peak, render real-time factor, peak RSS, approval and
revision rates from the clip history. Baseline = `main` before this work on the same files. None of
these were run here (no real footage or models reachable); measured numbers from this environment
are in the implementation report and are labelled as synthetic.
