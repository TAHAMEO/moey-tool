# Installation

Two supported ways: **Docker Compose** (recommended, one command) or a **bare-metal** install on
Ubuntu 24.04 with systemd. Both run the same code.

## Requirements

| | Minimum | Recommended |
|---|---|---|
| CPU | 4 cores (x86-64) | 8 cores; an NVIDIA GPU only if you add WhisperX or local LLMs |
| Memory | 8 GB | 16 GB (a media worker uses ~5.5 GB while the speech model transcribes; it is freed afterwards) |
| Disk | 30 GB + your media | SSD; long sources need ~2× their size while processing |
| OS | Linux with Docker Engine 24+ and Compose v2 | Ubuntu 24.04 LTS |

Outbound access needed: your AI providers, `*.googleapis.com` / `oauth2.googleapis.com`,
`graph.instagram.com` / `rupload.facebook.com` (publishing), `storage.googleapis.com` (vision/audio
models, first run), `alphacephei.com` (speech model, first run), and — for public video
downloads — `www.youtube.com`, `*.googlevideo.com`, `www.instagram.com` and `*.cdninstagram.com`.

## Docker Compose

```bash
./scripts/install.sh
```

What it does:

1. creates `.env` from `.env.example` with a random database password and master key
   (an existing `.env` is never overwritten);
2. builds the images and starts the stack: PostgreSQL + pgvector, Valkey (Redis-compatible), a one-shot migration,
   the API, the main worker, the media worker, the web app and Caddy;
3. waits until the API reports ready;
4. downloads and verifies the models: four MediaPipe models (~15 MB, SHA-256 pinned) and the
   English speech model (~1.8 GB download, every file checked against a pinned manifest);
5. runs `clipforge doctor` and prints the address, with the setup code that creating the owner
   account asks for (it is also in `.env` as `CLIPFORGE_SETUP_TOKEN`).

Options:

| Option | |
|---|---|
| `--domain clips.example.com` | public install with automatic HTTPS (Let's Encrypt). Point the domain's DNS at the server and open ports 80 and 443 first |
| `--skip-speech-model` | install the speech model later (`docker compose exec worker clipforge download-models --vosk`) |
| `--no-build` | use images you built or pulled already |
| `--build-ca FILE` | trust a TLS-inspecting proxy's CA while building (never copied into the images) |

Then open the link it printed (`…/setup?code=…`), create the owner account and follow the setup
checklist on the dashboard. Until the owner account exists, creating it needs that code, so nobody
else who reaches the server while the models download can claim it. Lost the link? Run
`docker compose exec api clipforge setup-code`. Without `CLIPFORGE_SETUP_TOKEN` (a `.env` written
by hand) the server makes a code itself in `<data>/setup-code.txt`; the same command prints it.

### Models without internet access on the server

Download `vosk-model-en-us-0.22.zip` from alphacephei.com on another machine, copy it to the
server and install it — it is still verified file by file:

```bash
docker compose cp vosk-model-en-us-0.22.zip worker:/tmp/model.zip
```

```bash
docker compose exec worker clipforge download-models --vosk-from /tmp/model.zip
```

### Optional engines

- **faster-whisper** (multilingual — English, Urdu, Hindi and ~95 more — punctuated; CPU or GPU):
  `docker compose exec worker clipforge download-models --faster-whisper` downloads the model set in
  `CLIPFORGE_FASTER_WHISPER_MODEL` (default `large-v3-turbo`, about 1.6 GB) from Hugging Face, or its
  fallback `CLIPFORGE_FASTER_WHISPER_FALLBACK_MODEL` (default `medium`) if that fails. Any other
  installed model (an older installation's `small`) is still used when neither is installed.
  `--whisper-model NAME` downloads a specific one. CPU tuning: `CLIPFORGE_FASTER_WHISPER_CPU_THREADS`,
  `CLIPFORGE_FASTER_WHISPER_COMPUTE_TYPE` (`int8` default), `CLIPFORGE_FASTER_WHISPER_BEAM_SIZE`;
  mixed Urdu/Hindi–English recordings: `CLIPFORGE_ASR_MULTILINGUAL=true`. See
  [EDITORIAL.md](EDITORIAL.md#speech-recognition).
- **WhisperX** (most accurate, word-aligned; GPU recommended) runs in its own virtual environment
  with PyTorch, outside the Docker images — see [workers/whisperx/requirements.in](../workers/whisperx/requirements.in).
  Set `CLIPFORGE_WHISPERX_PYTHON` to that environment's interpreter.
- **Local language models**: `docker compose --profile local-ai up -d` starts Ollama; see
  [API_SETUP.md](API_SETUP.md#3-ai-providers).

CLIPFORGE picks the best available engine automatically: WhisperX → faster-whisper → Vosk.

## Windows

Use the installer: **ClipForge-Setup-&lt;version&gt;.exe** installs CLIPFORGE as an ordinary Windows
app — Python, its own PostgreSQL, FFmpeg and Node.js, all from checksum-pinned packages; no Docker,
no Linux, no WSL, no administrator rights — with a progress window, Start menu shortcuts and no
sign-in (one person, one PC). Everything is in **[WINDOWS.md](WINDOWS.md)**.

To run the server version on Windows instead (several users, sign-in), use Docker Desktop with its
WSL 2 engine: clone this repository inside Ubuntu (`~/clipforge`, not a `C:\` folder) and follow the
Linux steps above.

## Bare metal (Ubuntu 24.04, systemd)

```bash
sudo apt-get install -y python3.12-venv ffmpeg postgresql-16 postgresql-16-pgvector redis-server libegl1 libgles2 libgl1 nodejs npm caddy
```

`libegl1 libgles2 libgl1` are the graphics libraries MediaPipe needs (face detection, text
meaning). Without them CLIPFORGE still runs, but finds no faces for framing and matches memory by
words only: `clipforge doctor` shows it as *mediapipe runtime*, and *Settings → Advanced → System
diagnostics* as *text understanding: words only*.

1. Accounts and directories — the media worker runs as its own user without access to secrets:

   ```bash
   sudo groupadd --system clipforge && sudo useradd --system -g clipforge clipforge && sudo useradd --system -g clipforge clipforge-media
   ```

   ```bash
   sudo install -d -o clipforge -g clipforge -m 2770 /var/lib/clipforge && sudo install -d -m 750 /etc/clipforge
   ```

2. Database:

   ```bash
   sudo -u postgres psql -c "CREATE ROLE clipforge LOGIN PASSWORD 'choose-a-password'" -c "CREATE DATABASE clipforge OWNER clipforge"
   ```

   ```bash
   sudo -u postgres psql -d clipforge -c "CREATE EXTENSION IF NOT EXISTS vector"
   ```

3. Code (into `/opt/clipforge`) and dependencies with [uv](https://docs.astral.sh/uv/):

   ```bash
   cd /opt/clipforge/backend && uv sync --frozen --no-dev
   ```

   ```bash
   cd /opt/clipforge/frontend && npm ci && npm run build && cp -r .next/static .next/standalone/.next/static
   ```

4. Configuration — `/etc/clipforge/clipforge.env` (mode 600) for the API and main worker:

   ```
   CLIPFORGE_ENV=production
   CLIPFORGE_DATABASE_URL=postgresql+psycopg://clipforge:choose-a-password@127.0.0.1:5432/clipforge
   CLIPFORGE_REDIS_URL=redis://127.0.0.1:6379/0
   CLIPFORGE_DATA_DIR=/var/lib/clipforge
   CLIPFORGE_PUBLIC_BASE_URL=https://clips.example.com
   CLIPFORGE_MASTER_KEY=<output of: /opt/clipforge/backend/.venv/bin/clipforge gen-key>
   CLIPFORGE_TRUSTED_PROXY_HOPS=1
   ```

   and `/etc/clipforge/media.env` (group-readable) with the same values **except** the master key
   and any platform secrets.

5. Services and front door: copy `deploy/systemd/*.service` to `/etc/systemd/system/`, put your
   domain into `deploy/systemd/Caddyfile` and install it as `/etc/caddy/Caddyfile`, then

   ```bash
   sudo systemctl daemon-reload && sudo systemctl enable --now clipforge-api clipforge-worker clipforge-media-worker clipforge-web && sudo systemctl reload caddy
   ```

6. Models and check:

   ```bash
   sudo -u clipforge env $(sudo cat /etc/clipforge/clipforge.env | xargs) /opt/clipforge/backend/.venv/bin/clipforge download-models --vosk
   ```

   ```bash
   sudo -u clipforge env $(sudo cat /etc/clipforge/clipforge.env | xargs) /opt/clipforge/backend/.venv/bin/clipforge doctor
   ```

   A `warn` on *mediapipe runtime* means the graphics libraries above are missing.

## Upgrading

```bash
git pull && docker compose build && docker compose up -d
```

Migrations run automatically (the `migrate` service; `ExecStartPre` on bare metal). Take a backup
first: `./scripts/backup.sh`.

## Uninstalling

`docker compose down` stops everything and keeps your data. `docker compose down -v` **deletes**
the database, media and models volumes.
