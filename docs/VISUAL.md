# Visual editing (CLIPFORGE 2.0, Stage 3)

Motion effects, pacing, split-screen, B-roll and two new caption styles. **Off by default, except split-screen (0.8.3)** —
switch them on in **Settings → Visual editing**, or per video in Brain Chat ("make 3 shorts with
b-roll and split screen", "perfect 30 second short with zoom effects, no b-roll"). Every effect has
a reason, shown on the clip under *Visual edits*.

## Motion effects

| Effect | When | Look |
|---|---|---|
| Push-in | the hook (first line, at most 3 s) | slow ease in-out zoom about the speaker's face |
| Punch-in | the payoff / conclusion line; the reaction after a punchline (Funny mode); the single loudest, most emotional development line | quick ease-out (0.15–0.18 s), hold |

Intensity: **subtle** 4–8 %, **normal** 6–12 %, **strong** 8–16 %. Restraint rules: at most 10
effects, never overlapping or closer than 0.5 s, covering at most half of the clip; an effect that
does not end on a cut eases back (0.35 s) instead of snapping. Effects avoid B-roll windows and the
Shorts re-hook zoom. Split-screen clips get no motion effects.

**How it is rendered**: the zoom is an analytic curve (smoothstep / ease-out) driving FFmpeg's
`perspective` filter per frame: the window of the frame that fills the output (1/zoom of it, placed
at the focus point — horizontal centre of the reframed shot, vertical = the speaker's face height
from the face analysis) is mapped onto the frame with sub-pixel precision. Measured on a tracked
dot: it ends where a zoom about the focus point puts it (±1 px), no backward movement, frame-to-frame
acceleration 0.27 px. (Until 2026-11-29 the zoom was `scale … eval=frame` + `crop` at 2× size: it
zoomed towards the top-left corner, because `crop` reads the frame size only once, with 0.92 px
steps — see [RENDER_QUALITY.md](RENDER_QUALITY.md).) If the installed FFmpeg cannot evaluate
`perspective` per frame, motion effects are skipped and the clip says so.

## Pacing

Where nothing changes on screen for longer than the content allows, a tighter framing (6/10/13 %)
cuts in at the start of a word and holds to the end of that phrase. The allowed shot length is
content-aware: **2.5 s** for energetic speech (≥ 3.3 words/s), **3.5 s** normally, **5 s** for slow
speech (≤ 2 words/s), emotional lines and payoffs/punchlines/reactions. Cuts, scene changes, the
alternating punch-ins on jump cuts, re-hook zooms, motion effects and B-roll all count as changes.
The clip records the longest unchanged shot before and after.

Not done: beat-synced cuts (no beat detection yet).

## Split-screen

For two-person recordings (interviews, podcasts) in 9:16: when two people are visible together in
at least 60 % of the clip's frames, at least a quarter of the frame width apart and of similar size,
each person gets half of the frame — the left person on top — cropped to a face-safe 9:8 box sized
from their face, eyes in the upper part of their half, with a thin divider. Captions move onto the
divider so they cover neither face. Faces for this decision are sampled at 960 px on a dense grid of
overlapping tiles (the general analysis uses a 640 px proxy, which misses faces smaller than about a
tenth of the frame width).

**Following the speaker (0.8.4, on by default)**: the movement of each mouth, six times a second, shows who talks (one mouth must
move clearly more than the other). The Short then changes between the speaker alone, both halves, a closer view, the
speaker large with the listener small, and the listener's reaction, changing at a pause or a word. When both or neither talk,
both are shown. Captions stand on the divider while there is one, else in their usual place, and no line runs across a
change. *Follow who is talking* off keeps both halves all the time.

Limits: boxes are static (medians over the clip) — right for fixed interview cameras, not for people
walking around; no active-speaker highlight (needs per-face voice activity, roadmap Stage 7).

## B-roll

1. The clip's lines (after cuts) are the candidates — but never the hook (first 3 s), the payoff,
   punchline, reaction or ending; those keep the speaker on screen. Lines shorter than 1.8 s are
   skipped.
2. Each line is matched against your **media library's B-roll** (Settings → Media library, kind
   *B-roll*, rights confirmed) by meaning and words: hybrid sentence embeddings of the line vs. the
   clip's title and tags, plus 0.15 per shared content word (max 2). A match needs **0.65** (unrelated
   pairs score about 0.53 with the local embedder; a line naming what the clip shows scores 0.7–1.0).
3. Placement: inside the line, 1.5–3.5 s, at least 3 s between cutaways, at most 30 % of the clip,
   each library clip once. The voice and captions continue underneath — sync is never touched.
4. With B-roll on, lines that would benefit from a visual you don't have get a **B-roll idea**: a short prompt for a
   stock search or an external video generator. Nothing is generated or downloaded.

### Free photos (0.8.3)

*Video editing → B-roll from free photo collections* (off by default). When a clip names a thing that can be photographed
(coffee, a bridge, a city, the moon; also in Hindi, Urdu and Roman Urdu), its photo is looked up on Wikimedia Commons,
NASA and Openverse, filmed with a slow camera move and shown from the moment the word is said. Only pictures marked
public domain or CC0 are taken, and the clip keeps their source, author and licence. Only the searched word is sent.
A search can pick a wrong picture, and a collection can be busy: look at the clip before posting it.

Stock-footage search is a defined interface (`visual.broll.StockSource`) with no provider
configured — adding one needs an API key, a licence check and the SSRF-safe downloader.

## Captions

Two new presets (Settings → Clips & editing, the clip's *Adjust* menu, or "word by word captions" /
"highlighter captions" in chat):

- **Word pop** — words appear as they are spoken, each popping in (70 % → 108 % → 100 % in 150 ms);
  numbers stay in the accent colour. Unspoken words are drawn transparent, so the line never jumps.
- **Highlighter** — the line's power words (the kinetic scorer) and numbers get a highlighter-pen
  marker (dark text on a thick accent outline).

The caption style names now live in one place (`backend/clipforge/media/caption_styles.py`).

## Settings reference (`visual` section)

`motion_effects` (off), `motion_intensity` (subtle), `pacing` (off), `split_screen` (off | auto),
`broll` (off), `broll_max_share` (0.3), `broll_min_match` (0.65), `broll_prompts` (on). Per-project
overrides: `request.visual = {"motion"|"pacing"|"split"|"broll": true|false}` (from chat or a batch
recipe's `visual`).

## Where it is recorded

`Render.edit_decisions`: `motion[]` (kind, times, scale, focus, reason), `layout` (split boxes and
reason), `broll[]` (times, library item, match, reason), `visual.pacing`, `visual.notes`,
`visual.broll_suggestions`. `GET /api/projects/{id}` returns them under each render's `edits`.
