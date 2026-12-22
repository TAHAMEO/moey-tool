# Claude (MCP): let Claude control CLIPFORGE

CLIPFORGE is an [MCP](https://modelcontextprotocol.io) server. Connect it to **Claude Desktop** or
**Claude Code** and ask Claude in plain words:

- "Make 3 funny Shorts under 40 seconds from https://youtu.be/… and post the best one to YouTube tomorrow at 6pm"
- "How far along is it?" · "Show me the clips of my last video" · "Why is clip 2 weak?"
- "Make clip 1 punchier and use karaoke captions" · "What happened today?" · "What's scheduled this week?"

Claude works through CLIPFORGE's own Brain, the same as typing in Brain Chat. Your rules still apply:
CLIPFORGE checks what access it has to every link, never gets around logins or DRM, asks for approval
before publishing when your settings say so, and keeps to your spending limits. Every action shows up
in CLIPFORGE: Claude's messages appear in Brain Chat under the conversation **Claude (MCP)**.

The exact lines for your installation are in **Settings → Claude (MCP)**. Only the owner sees that section.

## Claude Desktop (CLIPFORGE on the same computer)

**One click (Windows app, 0.7.71+):**

1. Install [Claude Desktop](https://claude.ai/download), open it once and sign in.
2. In CLIPFORGE: **Settings → Claude (MCP)** → **Add CLIPFORGE to Claude Desktop**. CLIPFORGE adds its
   entry to Claude Desktop's `claude_desktop_config.json` (it copies the file to
   `claude_desktop_config.json.clipforge-backup` first, keeps every other setting, and never touches a
   file that isn't valid JSON — it tells you instead).
3. **Quit** Claude Desktop completely (right-click its icon by the clock → *Quit*; closing the window
   isn't enough) and open it again.
4. In a new chat, the tools (slider) icon lists **clipforge**. Ask *"Ask CLIPFORGE what's planned for
   today"*; choose *Always allow* when Claude asks. Settings → Claude (MCP) now says **Claude is connected**.

**By hand** (other platforms, or if you prefer): in Claude Desktop **Settings → Developer → Edit Config**,
merge the *Claude Desktop* block from Settings → Claude (MCP) into `mcpServers`, save and restart.
On Windows the block looks like this (your folder may differ):

```json
{
  "mcpServers": {
    "clipforge": {
      "command": "C:\\Users\\you\\AppData\\Local\\ClipForge\\runtime\\venv\\Scripts\\python.exe",
      "args": ["-m", "clipforge.cli", "desktop", "mcp", "--root", "C:\\Users\\you\\AppData\\Local\\ClipForge"]
    }
  }
}
```

Claude starts that program itself; it uses this installation's own settings, so it needs no token.
It reaches CLIPFORGE's database, so CLIPFORGE must be running (Start menu → CLIPFORGE).

## Claude Code

On the computer CLIPFORGE runs on (copy the exact line from Settings → Claude (MCP)):

```bash
claude mcp add clipforge -- "C:\Users\you\AppData\Local\ClipForge\runtime\venv\Scripts\python.exe" -m clipforge.cli desktop mcp --root "C:\Users\you\AppData\Local\ClipForge"
```

Or over HTTP with an access token (any computer that can reach CLIPFORGE's address):

```bash
claude mcp add --transport http clipforge http://localhost:3000/api/mcp --header "Authorization: Bearer cfmcp_…"
```

## Access token (HTTP)

The HTTP endpoint is `POST /api/mcp` (MCP Streamable HTTP; one JSON answer per request). It is **off**
until the owner makes a token in **Settings → Claude (MCP) → Make an access token**. You can also print
one on a server with `clipforge mcp-token` (`docker compose exec api clipforge mcp-token`).

- The token acts as the owner. Keep it private. It is shown once; CLIPFORGE keeps only its fingerprint.
- Making a new token switches the old one off; **Remove token** switches the HTTP connection off.
- Browser pages from other websites are refused even with the token.
- For a server on the internet, use its `https://` address, never plain http.

## Docker and Linux servers

- stdio: `docker compose exec -T api clipforge mcp` (Claude must run on the server), or
  `clipforge mcp` wherever `clipforge api` runs with the same `CLIPFORGE_*` settings.
- HTTP: `https://your.domain/api/mcp` with a token. This is the usual way for a server.

## The tools

| Tool | What it does |
|---|---|
| `make_clips` | Start making Shorts from a link, with your instructions in plain words |
| `ask_clipforge` | Anything you'd type in Brain Chat: edit, approve, publish, schedule, pause, questions |
| `list_videos` | Recent videos with status, number of clips and the running job |
| `video_details` | One video's clips: score, length, title, hook, the finished Short's link, where it was posted |
| `job_status` | Progress and time left of one job, or of everything running |
| `today_report` | What was posted, what didn't work and why, what's coming up (any day) |
| `upcoming_posts` | Scheduled and missed posts |
| `accounts` | Connected YouTube / Instagram / TikTok / Facebook accounts |

Making clips takes minutes. Claude starts the job and then checks `job_status`; it doesn't wait in one call.

## Troubleshooting

- **clipforge isn't listed in Claude.** Claude Desktop wasn't fully quit: quit it from the icon by the
  clock (or end "Claude" in Task Manager) and open it again. After moving or reinstalling CLIPFORGE,
  click *Update CLIPFORGE in Claude Desktop*.
- **Claude Desktop shows the server as failed.** CLIPFORGE isn't running, or the folder in the config
  is wrong. Start CLIPFORGE, check the paths against Settings → Claude (MCP), and restart Claude Desktop.
  Claude Desktop's MCP log (`mcp-server-clipforge.log`) shows CLIPFORGE's own message.
- **HTTP answers 401.** The token is missing, mistyped or was replaced by a newer one. Make a new one.
- **HTTP answers 403.** The request came from a web page on another site. Use Claude Code or Claude Desktop.
