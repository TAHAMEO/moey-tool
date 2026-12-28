# CLIPFORGE AI

A self-hosted AI video production and publishing platform. You paste a YouTube or Instagram
link into one chat and say what you want; CLIPFORGE checks what access it legitimately has to
that source, finds the strongest moments, edits them into vertical clips with accurate captions,
writes titles and descriptions, and — when you allow it — publishes to your own YouTube and
Instagram accounts, then learns from the results.

```
"Make 3 Shorts under 40 seconds from https://www.youtube.com/watch?v=…"
        │
        ▼
 Brain (LangGraph) ──► Source Access Resolver ──► acquire media / transcript (authorised methods only)
        │                                              │
        │              local pipeline: FFmpeg · Vosk/faster-whisper/WhisperX · PySceneDetect · MediaPipe
        │                                              │
        ├──► highlight scoring (10 criteria) ──► face-aware 9:16 render, captions, loudness, QC
        ├──► titles, descriptions, hashtags, covers (Model Hub: local first, paid only within budget)
        ├──► approval ──► YouTube (resumable upload, caption track) / Instagram Reels (official API)
        └──► analytics (only what platforms report) ──► learning engine (tested strategies, versioned)
```

## What it does

- **One chat, one Brain.** Plain-language requests, status, costs, memory and controls all go
  through Brain Chat. Everything the Brain does is shown as cards you can open, retry or approve.
- **Editorial modes (CLIPFORGE 2.0).** Every recording is split into chapters first. *Perfect
  30-second* clips are built line by line — hook, context, development, payoff, clean ending — and
  *Funny* clips run setup → punchline → laugh, only where real laughter follows a line. A local
  model (Qwen 3.5 9B preferred) may decide; every decision is checked against editing rules and the
  clip shows how it was made. See [docs/EDITORIAL.md](docs/EDITORIAL.md).
- **Visual editing (CLIPFORGE 2.0).** Smooth push-ins and punch-ins with a reason each, content-aware
  pacing, split-screen for two-person interviews, B-roll from your own licensed library that matches
  what is said, and word-pop / highlighter captions. All optional — see [docs/VISUAL.md](docs/VISUAL.md).
- **English, Urdu and Hindi.** faster-whisper large-v3-turbo (medium fallback), language
  detection, filler detection, Hindi/Urdu caption fonts and right-to-left Urdu captions.
- **An assistant that edits your clips.** "Make clip 2 punchier", "cut the first 3 seconds",
  "karaoke captions on all clips", "why is clip 1 weak?" — with a free **local AI** model on your
  own PC (Ollama; set up in one card with download progress) the assistant reads each clip's scores
  and quality checks, decides the change and re-renders. Specific edits work without any model.
- **A small character that talks with you.** It sits anywhere on the screen, has the name you give it, comes when called and
  talks back and forth like on a phone call, in English, Hindi and Hinglish, and says what is done and what is running. It can
  also write to your phone over WhatsApp or Telegram.
- **Everybody in the picture (0.8.6).** Four, five or six people at a table show in rows, all of them; a gamer's or a reactor's face
  goes on top and the game or the film under it; captions sit on the line between, off the faces.
- **Your own fonts, and pictures with words (0.8.6).** Give a TTF, an OTF or a font site's ZIP. Put words on a photo in eight looks, for a
  Story, a post or a thumbnail.
- **An assistant you can switch by word (0.8.6).** "Chup raho", "bolkar jawab do", "so jao": quiet, aloud, off. It reaches every
  setting by its everyday name and tells you where you left off.
- **Finished in one go, and looked over (0.12.0).** *Finish it for me* cuts, cleans, colours, zooms and writes captions; *Look it over* finds mistakes and repairs them.
  35 ready-made videos, 55 picture designs, 78 effects, 60 transitions. Write several wishes in one line.
- **Free connections (0.12.0).** YouTube, Instagram, Facebook and TikTok, step by step, with nothing to pay.
- **An editor anybody can use (0.11.0).** Click a thing, press one big button: background gone, something taken out, faces hidden, pauses and "um"s cut,
  voice cleaned, captions written, a whole video made out of your files and a song. A search box finds every tool; *Full* shows every slider.
- **A full editor for videos and pictures (0.10.0).** Layers, keyframes, masks, green screen, colour grading, slow motion, retouching, ready-made
  designs. It saves by itself, exports have no watermark, and your version goes out with the clip's posts.
- **Clips that make sense (0.10.0).** Adverts, half sentences and talk that needs the rest of the video are left out. Every clip gets a thumbnail by
  itself, and on clips of someone else's video *Original enough?* says what is still missing.
- **Your drive, your folder (0.10.0).** Choose where the videos are kept, move them, and go on in a second place when the first is full.
- **Everything by hand, when you want it (0.9.0).** Correct a caption word, type the opening line, add name strips, drag the picture, cut
  and reorder on a real timeline with the sound drawn on it. Your own word list keeps names right; swear words get stars or a beep.
- **More from one video (0.9.0).** The whole video in parts, a summary, a trailer, the whole recording cleaned up, several clips joined, and
  titles, chapters and thumbnails for the long video. Music made on your own computer, captions in 35 languages.
- **For people who work for clients (0.9.0).** A look and accounts for each client, paid adverts with a record of where they ran, a month
  calendar, LinkedIn, Threads and Bluesky, new videos of your own channel clipped by themselves, cuts for Premiere Pro and DaVinci Resolve.
- **Clip Doctor: dead Shorts get a second chance (0.8.8).** It finds the Shorts of your YouTube channel that got stuck, reads YouTube's own graph
  of the second people left, says why (a long greeting, a filler line, a silence, the best line too late), and makes a better cut of the
  same clip. You decide whether it is posted; later it shows old against new. Runs on an ordinary laptop, without a graphics card.
- **An assistant that knows the whole app (0.8.8).** Ask it anything about CLIPFORGE in English, Hindi or Hinglish: more than 220 subjects,
  answered at once, without internet or an AI model. It listens to the words to know when you have finished speaking, so it answers sooner
  and cuts you off less.
- **Templates shown on people (0.8.7).** Every template card plays its real edit on a talking person in a real-looking place (made by AI,
  nobody real). Four new ones: Red carpet, Shiny words, Rolling words, Neon drama. Two new caption motions, camera flashes, and twelve
  sounds that play when their word is said. Headlines, joke cards and icons keep off the speaker's face.
- **68 templates that are whole edits (0.8.5)**, with sixteen formats that do well now; make your own from a sentence, a finished
  Short or a file.
- **An assistant that remembers (0.8.5).** Call it by the name you gave it and talk back and forth. It keeps what you tell it about
  yourself on your computer, and asks how the exam went.
- **Voices and dubbing (0.8.4).** A voice-over for videos without speech, or the speaker's words in English, Hindi or Urdu, made
  on your computer. In a video call the picture follows who talks. Hindi speech can have Hinglish captions.
- **Links in, clips out.** YouTube long-form videos, YouTube livestreams, Instagram Reels and
  Instagram video posts, plus TikTok, Facebook, Twitch (past broadcasts and clips), Pinterest, X,
  Vimeo, Reddit and Dailymotion — up to Full HD. Public videos are downloaded with yt-dlp when your own copy isn't
  available (owner switch; never behind a login, paywall or DRM). Uploading files is an optional
  fallback.
- **Whole folders.** Pick a folder in the browser, or let CLIPFORGE watch one (on Windows
  `Videos\ClipForge`): every video in it is turned into clips with one recipe and, if you want,
  posted on a timetable such as one clip a day at 18:00.
- **Exact posting times.** Schedule any post for a date and time. Public YouTube videos are
  handed to YouTube's own scheduler (they go out even if your PC is off); Instagram Reels are
  prepared early and published at the minute.
- **Honest source access.** Every link is classified into one of 12 access states
  (full media, transcript only, metadata only, live feed, login/permission required, private,
  unavailable, …). CLIPFORGE never bypasses DRM, logins, paywalls or platform protections, and
  never claims to have analysed video it could not access. See [docs/SOURCE_ACCESS.md](docs/SOURCE_ACCESS.md).
- **Local-first media pipeline.** Transcription, scene detection, face tracking, audio events,
  rendering, captions and covers run on your server with open-source tools. No per-minute fees.
- **AI Model Hub.** Connect OpenAI, Google Gemini, Anthropic, any OpenAI-compatible endpoint or a
  local Ollama server. Tasks are routed automatically by capability and cost, with fallback,
  caching and daily/monthly/per-video spending limits.
- **Permanent memory.** Preferences and lessons are stored in PostgreSQL + pgvector (Mem0) and
  survive restarts; you can view, correct, delete and export them.
- **Real publishing.** YouTube Data API (resumable upload, caption track, thumbnail, playlist,
  processing verification, quota tracking) and the Instagram API with Instagram Login (Reels,
  container polling, publishing limits). A video is marked *published* only after the platform
  confirms it; duplicate uploads are blocked. Also TikTok (direct posts, or inbox drafts that count
  as published only once you post them in TikTok), Facebook
  Page Reels, with several accounts per platform. Accounts connect with one
  click (sign-in pop-up); see [ONE_CLICK_CONNECT.md](docs/ONE_CLICK_CONNECT.md).
- **Full automation.** Reads trends (YouTube), makes Shorts from your videos or from
  the trending videos and Shorts themselves (credited; you OK each one), posts different Shorts on
  each account at its best hours and learns from your own numbers — every run explained
  ([AUTOMATION.md](docs/AUTOMATION.md)).
- **Editing skills.** 42 built-in editing skills the AI follows, plus your own
  ([LOCAL_AI_AND_SKILLS.md](docs/LOCAL_AI_AND_SKILLS.md)).
- **Learning without fake numbers.** Only metrics the platforms return are stored; patterns are
  labelled as correlations until a randomised experiment confirms them; strategies are versioned
  and can be rolled back.
- **Get started and What happened today.** New installs get five steps from the first video to the
  first post, each ticked by itself when it really happens. One page per day lists what was posted,
  what didn't work, why, and what to do about it — with *Retry* and *Reconnect* buttons; Brain Chat
  answers "what happened today?" ([USER_GUIDE.md](docs/USER_GUIDE.md#what-happened-today)).
- **Claude can drive it (MCP).** Connect CLIPFORGE to Claude Desktop or Claude Code and ask Claude to
  make Shorts from a link, follow the progress, edit clips or schedule posts — through the same Brain
  and approval rules ([MCP.md](docs/MCP.md)).
- **Safety controls.** Approval-first publishing, pause, emergency stop, per-integration switches,
  spending limits, roles, audit log, encrypted secrets, SSRF protection, untrusted-content fencing.

## Windows 10 and 11

Run **ClipForge-Setup-&lt;version&gt;.exe** (the newest: [0.12.0](releases/ClipForge-Setup-0.12.0.exe); before it [0.11.0](releases/ClipForge-Setup-0.11.0.exe), [0.10.0](releases/ClipForge-Setup-0.10.0.exe), [0.9.0](releases/ClipForge-Setup-0.9.0.exe), [0.8.8](releases/ClipForge-Setup-0.8.8.exe) and [0.8.7](releases/ClipForge-Setup-0.8.7.exe); all in [releases](releases/README.md)).
CLIPFORGE installs as an ordinary Windows app — no Docker, no Linux, no administrator rights, no
sign-in — shows its progress, adds Start menu shortcuts and opens in your browser. See
[docs/WINDOWS.md](docs/WINDOWS.md) (including *Local AI*). The installer is built with
`installer/windows/build.sh`.

## Quick start (Docker)

Requirements: a Linux server or VM with Docker Engine + Compose v2, 4 CPU cores, **16 GB RAM**
(8 GB minimum: the bundled speech model uses about 5.5 GB in a media worker while it transcribes) and
30 GB free disk plus room for your videos. macOS/Windows with Docker Desktop work for testing.

```bash
git clone <this repository> clipforge && cd clipforge
```

```bash
./scripts/install.sh
```

Open the link the installer prints at the end (http://localhost:3000/setup?code=…) and create the
owner account: the code in it proves you installed this copy, so nobody who reaches the server
first can claim it (lost it? `docker compose exec api clipforge setup-code`). Then:

1. **AI Connections** — add at least one AI service (or run the optional local model server, below).
2. **Settings → Accounts** — connect YouTube and/or Instagram with one click (the first time,
   a guided set-up registers your Google/Instagram app unless your copy has it built in —
   [docs/ONE_CLICK_CONNECT.md](docs/ONE_CLICK_CONNECT.md)).
3. **Brain Chat** — paste a link and say what you want.

For a public server with HTTPS: `./scripts/install.sh --domain clips.example.com`
(see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)).

Optional local language models (no API costs): `docker compose --profile local-ai up -d`,
then add *Ollama (local)* in AI Connections with `http://ollama:11434/v1`.

## Documentation

| Guide | |
|---|---|
| [User guide](docs/USER_GUIDE.md) | Using Brain Chat, My Videos, AI Connections, Learning Center, Settings |
| [Installation](docs/INSTALL.md) | Docker and bare-metal installation, models, upgrades |
| [Windows](docs/WINDOWS.md) | The Windows 10/11 installer: what it does, everyday use, troubleshooting |
| [One-click connect](docs/ONE_CLICK_CONNECT.md) | Registering the Google, Instagram, TikTok and Facebook apps once, or building them into your copy |
| [Deployment](docs/DEPLOYMENT.md) | Cloud servers, HTTPS, backups and restore, monitoring, scaling |
| [API setup](docs/API_SETUP.md) | Google/YouTube, Meta/Instagram and AI provider credentials |
| [Source access](docs/SOURCE_ACCESS.md) | The 12 access states and what CLIPFORGE will and won't do |
| [Security](docs/SECURITY.md) | Threat model and controls |
| [Visual editing](docs/VISUAL.md) | Motion effects, pacing, split-screen, B-roll, word-pop and highlighter captions |
| [Render quality](docs/RENDER_QUALITY.md) | Clean cuts, smooth motion, frame rate (up to 90 fps), framing of square videos |
| [Local AI and skills](docs/LOCAL_AI_AND_SKILLS.md) | Thinking mode, time limits, the full-access assistant, editing skills |
| [Full automation](docs/AUTOMATION.md) | Trends, rights-safe sources, several accounts, learning |
| [Editorial intelligence](docs/EDITORIAL.md) | Perfect 30-second and Funny modes, chapters, speech and local-model settings |
| [Claude (MCP)](docs/MCP.md) | Let Claude Desktop or Claude Code control CLIPFORGE |
| [Known limitations](docs/KNOWN_LIMITATIONS.md) | What doesn't work yet, and why |
| [Test results](docs/TEST_RESULTS.md) | Acceptance tests: passed, contract-tested and blocked |
| [Repository integration report](docs/REPOSITORY_INTEGRATION_REPORT.md) | Every evaluated open-source project and the decision taken |
| [Third-party notices](THIRD_PARTY_NOTICES.md), [SBOM](sbom/) | Licences and the software bill of materials |

## Repository layout

```
backend/            Python 3.12 API, Brain, workers, media pipeline (FastAPI, LangGraph, Mem0)
  clipforge/        application package          tests/  pytest suite (unit, contract, end-to-end)
  migrations/       Alembic database migrations
frontend/           Next.js 16 web app (React 19, Tailwind 4)
installer/windows/  Windows setup.exe (NSIS) and its PowerShell / WSL scripts
config/             optional built-in Google/Instagram apps (oauth-apps.json)
workers/whisperx/   optional WhisperX engine, run in its own virtual environment
deploy/             Dockerfiles, Caddy, PostgreSQL init
scripts/            install, backup and restore
docs/               guides and reports
```

## Development

```bash
cd backend && uv sync && uv run alembic upgrade head && uv run clipforge api --port 8000
```

```bash
cd backend && uv run clipforge worker
```

```bash
cd frontend && npm ci && npm run dev
```

Tests (PostgreSQL with pgvector and Redis on localhost; see `backend/tests/conftest.py`):

```bash
cd backend && uv run pytest -m "not slow"
```

The slow suite (`-m slow`) runs the real media pipeline and live-stream ingest; it needs the
local speech model (`uv run clipforge download-models --vosk`).

## Status

Implemented and tested end to end with real software: the chat Brain, permanent memory, the
Model Hub with real local models (two connections, routing, failover), link and upload
ingestion, transcription, scene and face analysis, clip selection, rendering with captions,
covers, live-stream ingest, the job system, the web app, the Docker installation, and backup and
restore. YouTube, Instagram and cloud AI providers are implemented against their official APIs
and verified with contract tests only: no credentials were supplied and those services were
unreachable from the build environment. [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md) states,
for each of the 38 acceptance tests and 20 link-ingestion tests, what passed for real, what was
contract-tested and what remains blocked — and what is needed to unblock it.

No licence has been chosen for CLIPFORGE itself yet; included third-party components keep their
own licences (see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).
