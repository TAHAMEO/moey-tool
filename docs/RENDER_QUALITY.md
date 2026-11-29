# Render quality: cuts, smooth motion, frame rate, framing

What changed after the first real Shorts were reviewed (2026-11-29), why, and how each fix was
checked. The settings are in **Settings → Clips & editing**; the code is in
`backend/clipforge/media/render.py`, `media/cutpoints.py`,
`vendor/autoclip/reframe/smoothing.py`, `visual/motion.py` and `winconsole.py`.

| Problem seen | Cause found in the code | Fix |
|---|---|---|
| Poor cuts: word endings clipped, choppy edits | Pauses were found in half-second loudness windows and words from the speech engine's timestamps — both can be off by 100–300 ms. Pieces shorter than 0.25 s were simply dropped (with any word in them) | Every cut is checked on the waveform at 10 ms (below); short pieces are tidied without ever dropping speech |
| The video "pushes" at the start and is not smooth | (1) the jump-cut punch-in (12 %) went on every second piece — including a cut 1 s in, and framing changes *inside* a kept stretch where nothing was cut; (2) the auto-framing started from the first face detection and drifted from there; (3) the motion-effect zoom zoomed towards the top-left corner, not the person (the `crop` filter reads the frame size once, while the zoom changes it every frame), in whole-pixel steps | Punch-ins only on real jump cuts, never in the first 2 s, never on short pieces, 8 %; framing starts from the median of the first second and eases every move; zooms drawn with sub-pixel precision about the focus point |
| Wanted 60/90 fps | Every video was converted to 30 fps when it was imported and rendered at 30 (a 25 or 24 fps video juddered) | The edit copy keeps the video's own rate (up to 60); output: same as the video, 30, 60 or 90 fps |
| The person is too zoomed in square videos | A 9:16 crop of a square video is a 56 %-wide slice of it blown up 1.8× | "Auto" framing shows square videos and close-ups through a wider 4:5 window over a blurred fill |
| Black windows flash up during editing (Windows) | The workers run without a console; Windows gives every console program they start (FFmpeg, yt-dlp's helpers) a new console window | Every program CLIPFORGE starts gets `CREATE_NO_WINDOW` |

## Cuts checked on the waveform (`media/cutpoints.py`)

Before a cut is made, it is checked on the source's speech audio (`asr.wav`, 16 kHz) at 10 ms
resolution. "Speech" is measured relative to the stretch's own noise floor (the 10th percentile of
loudness) and peak, so it works in quiet and noisy rooms.

- **A pause cut** shrinks to the real quiet inside it, keeping 60 ms of quiet next to the speech on
  both sides (consonant tails and breaths stay).
- **A filler cut** ("um", "let me check my notes") moves each end to the nearest quiet point within
  150 ms — the gaps around the words it removes.
- Each end then snaps to the quietest 10 ms frame within 40 ms, so the join is silent.
- A cut with no clean place to land is **skipped**: better a pause kept than a word clipped. The
  clip's notes say how many cuts were moved and skipped.

Then **short pieces are tidied** (`tidy_pieces`, *Shortest piece between cuts*, default 0.8 s): a
sliver with no words in it (a breath, a click) is removed; a short piece with words is joined to its
neighbour across the shorter of its two cuts (that pause is given back — speech is never dropped).

Switch: *Check every cut on the audio* (on by default). Without the audio file (an old source whose
work files were cleaned up), cuts are made as before.

## Calm openings and honest punch-ins

`render.punch_flags` decides which pieces get the jump-cut punch-in (*Subtle zoom on cuts*):

- only at a **real jump cut** (the start of a new kept stretch), never at a framing change inside a
  kept stretch;
- never in the first **2 s** (the opening must be calm) and never on a stretch shorter than **1.2 s**
  (a zoom in and straight back out reads as a glitch);
- an eligible cut zooms in when the previous stretch was not zoomed, and back out after it;
- 8 % (was 12 %). The Shorts re-hook zoom (a deliberate pattern interrupt) keeps 12 %.

**Auto-framing** (`reframe/smoothing.py`): the camera starts from the median face position of the
first second instead of the first detection, and every move is eased (a Gaussian over time,
σ = 0.25 s): moves become S-curves while held positions stay exactly still. Measured on a test
path with a bad first detection (old code → new): movement in the opening second 81 px → 0 px;
peak acceleration 1,040 → 410 px/s² (the old path jumped from 0 to 260 px/s in one step); the speed
never exceeds the 260 px/s clamp.

**Motion-effect zooms** (Settings → Visual): drawn with FFmpeg's `perspective` filter — the window
of the frame that fills the output (1/zoom of it, placed at the focus point) is mapped onto the
frame per frame with sub-pixel precision. Measured on a tracked dot (1.06 push-in over 3 s at
1080×1920): the dot ends where a zoom about the focus point puts it (±1 px); frame-to-frame
acceleration 0.27 px (the old `scale` + `crop` version: 0.92 px, and it zoomed towards the top-left
corner); 2× faster to render.

## Frame rate

| *Frame rate* | Result |
|---|---|
| Same as the video (default) | the video's own rate, 24–60 fps (a 25 fps video stays 25, 59.94 stays 59.94) |
| 30 fps | as before |
| 60 fps | smoothest on phones; camera moves and zooms are drawn for every one of the 60 frames |
| 90 fps | for your own high-refresh screens; see below |

- Imported videos keep their own frame rate up to 60 fps in the edit copy (above 60, frames are
  dropped). Videos imported before this change keep their 30 fps edit copy; import again to get
  the full rate.
- Above the video's own rate, frames are repeated, but crops and zooms are computed for every output
  frame (so camera motion is smoother). With *Create in-between frames* on, new frames are made from
  the motion (FFmpeg `minterpolate`, per piece so nothing is blended across a cut) — much slower,
  and very fast movement can smear.
- **Honest limit:** Instagram, TikTok and YouTube Shorts play at most 60 fps (Instagram and TikTok
  refuse uploads above 60). A 90 fps render keeps its 90 fps file for download; when it is
  published, a 60 fps copy is made and uploaded (`publishing.service.platform_video`). Its quality
  report carries a note saying so.
- The quality check now expects the chosen frame rate (it used to accept 23–60 only).

## Framing of square videos and close-ups (9:16)

*Framing*:

- **Auto** (default) — a square or near-square video (width/height ≤ 1.3), or a close-up whose face
  would fill more than 60 % of the 9:16 frame width, is shown through a **4:5 window** (the shape
  Instagram shows feed posts in Reels) over a blurred fill. The person keeps their place in the
  window; tracking still follows them. Wide videos with normal framing are cropped as before.
- **Fill** — always crop to fill the screen (the old behaviour).
- **Fit** — always the whole frame over a blurred fill.

The clip's notes say which shots were widened.

## No console windows on Windows (`winconsole.py`)

Importing `clipforge` patches `subprocess.Popen` once per process (Windows only): every child
process gets `CREATE_NO_WINDOW` unless the caller asked for a console (`CREATE_NEW_CONSOLE`) or a
detached process. It covers FFmpeg, ffprobe, yt-dlp and anything a library starts through
`subprocess` or `asyncio`. Output capture is unchanged.

## How it was tested

`backend/tests/test_shorts_quality.py` (19 tests, real FFmpeg): cut refinement on a synthetic
waveform (a pause cut 150 ms inside a word moves out of it; a filler cut inside continuous speech is
skipped; a clean cut stays put; `plan_edits` with and without the waveform), piece tidying, punch-in
rules, the steady start and eased moves of the framing path, framing decisions and a square render
checked for the blurred bands, frame-rate choice, 60 and 90 fps renders with their quality checks
and the 60 fps upload copy, motion interpolation, a 50 fps edit copy, and the console-window patch
on a stand-in `Popen`. The Windows installer check (`installer/windows/tests/render_check.py`)
repeats the render cases with the FFmpeg the app ships and confirms the patch is active there.

Not yet verified with real footage: the thresholds (60 ms guard, 150 ms search, 0.8 s pieces,
1.3 square ratio, 60 % close-up share) were set on synthetic audio and test patterns.
