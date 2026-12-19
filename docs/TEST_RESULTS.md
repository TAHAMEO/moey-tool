# Test results and acceptance report

Date: 2026-11-18. Environment: Ubuntu 24.04, 4 vCPU, 15 GiB RAM, no GPU (details in the
[integration report](REPOSITORY_INTEGRATION_REPORT.md#1-build-environment-inventory-phase-1)).


## Picture and sound quality (2026-12-13, 0.8.1, part D)

Measured on the same 4 vCPU build machine, no GPU, with the FFmpeg 6.1 of Ubuntu 24.04. The Windows app's
FFmpeg (gyan.dev 6.0 *essentials*, from `ffmpeg-binaries` 1.1.0) was checked for the same filters: it has
`zscale`, `tonemap`, vid.stab, `deesser`, `loudnorm`, `hqdn3d`, `lutyuv` and `unsharp` (not `flite`,
FFmpeg's text-to-speech, which only the tests use); the Windows render check
(`installer/windows/tests/render_check.py`) now runs the checks below with it. An FFmpeg without one of the
finishing filters leaves that step out and says so; the clip is still made.

**Standard colour (D1).** HDR phone videos used to make grey, washed-out Shorts: the edit copy kept HLG or PQ
pixel values in 8 bits under HDR tags. Two SDR phone videos (a 1080×1920 concert and a 1280×720 kitchen video,
6 s each) were turned into HLG and PQ (white at 203 cd/m², as ITU-R BT.2408 asks), then made into edit copies
the 0.8.0 way and the 0.8.1 way, and compared with the SDR original:

| Video | 0.8.0: SSIM, brightness, colour | 0.8.1: SSIM, brightness, colour | The original |
|---|---|---|---|
| Concert, HLG | 0.984, 76.1, 14.2 | **0.990, 82.9, 20.6** | 83.4, 20.7 |
| Concert, PQ | 0.963, 78.9, 8.8 | **0.989, 82.9, 20.7** | |
| Kitchen, HLG | 0.988, 126.7, 6.8 | **0.994, 141.8, 10.6** | 141.8, 10.7 |
| Kitchen, PQ | 0.962, 112.9, 3.7 | **0.993, 141.8, 10.6** | |

Brightness is the mean of Y in 8-bit steps, colour the mean saturation (FFmpeg `signalstats`). Every Short is
now tagged BT.709 (also its 60 fps upload copy); an HDR edit copy made by 0.8.0 is converted while rendering,
and so are HDR B-roll files. The conversion costs time only for videos that need it: the concert's edit copy
took 17–19 s instead of 10–13 s, the kitchen video's 3.3–4.0 s instead of 1.8–2.4 s (each twice, while the
test suite used the machine). `tests/test_colour.py`: 8 passed (an HLG test video's edit copy against its SDR
original, a failing conversion falling back to the 0.8.0 edit copy, the tags of every Short).

**Steady picture (D2).** The shake is measured first, on the small frames the one read of the clip already
decodes: the move from frame to frame (phase correlation in 9 squares, the median of those that agree), added
up into the camera path; the path minus its own half-second average is the shake, given as RMS in % of the
picture's short side. Measured:

| Video | Shake | Stabilizing would leave | Stabilized? |
|---|---|---|---|
| Tripod shot (a presenter at a desk); a presenter moving their arms; tripod shots with a hard cut | 0.02–0.04% | | no (steady) |
| Hand-held phone video, 640×360 | 0.11–0.13% | as much: its jitter is under a pixel (vid.stab: 0.131% → 0.130%) | no |
| Hand-held concert video, 1080×1920 at 60 fps, steady parts | 0.10–0.14% | | no |
| The same, its two fast pans | 1.26% and 1.60% | vid.stab took away only 18% and 13%, zooming 10.7% | no (a pan is not shake) |
| A tripod shot shaken by hand-like movement (12 s, 1200×660) | 2.10% | 0.11% | **yes** |
| The same, mildly shaken | 0.65% | 0.11% | **yes** |
| Two shaken shots with a hard cut | 1.84% | 0.19% | **yes**, not across the cut |

A clip is stabilized when its shake is at least 0.25% and stabilizing is predicted to take away at least half
of it; the prediction smooths the measured path the way vid.stab does, within the margin it may use. vid.stab's
real result, measured on the same crop: 2.39% → 0.10% and 0.68% → 0.11% (SSIM against the unshaken shot 0.920
→ 0.989 and 0.948 → 0.989), 2.05% → 0.19% with the cut. FFmpeg's `deshake` was measured too (2.41% → 2.09%,
0.75% → 0.79%) and is not used.

Rendered as Shorts (12 s, smooth camera on, balanced quality, standard colour), shake measured again on the
Short:

| Short | Stabilizing off | On | Render time off / on |
|---|---|---|---|
| Shaken tripod shot, 9:16 | 0.764% | **0.041%** | 14.2 s / 19.4 s |
| Tripod shot (not shaken) | 0.034% | 0.034% (left as it is) | 14.2 s / 13.0 s |
| Two shaken shots with a cut, 9:16 | 2.425% | **0.505%** | |

In the last one, the first shot went from 0.973% to 0.089%. The second follows a face: 3.53% → 0.65–0.81%, of
which 0.45% is the presenter's own movement (the same Short made from the unshaken video measures 0.451%).
The picture comes 5–12% closer (one crop: the Short's window is made that much smaller, never cropped twice), and
the edges were checked for black on every frame between the fades.

- **Cost.** Measuring adds 0.2–1.1 s to the one read of a clip (a 36 s concert clip 7.3 → 7.6 s, a 50 s
  kitchen clip 4.5 → 5.6 s, a 12 s clip 1.1 → 1.3 s). Only a shaky clip pays more: vid.stab's first pass read
  20 s of 1080×1920 at 60 fps in 19.1 s.
- **Cuts.** vid.stab reads a hard cut as a huge camera move: on a tripod clip with a cut it slid the picture up
  to 17 pixels for a second either side. With the frames at the cut emptied in its motion data, at most 4
  pixels, on the cut frames themselves.
- **Found while testing.** (1) Low-contrast video (fog, a dark room): vid.stab found nothing to follow, and the
  clip was still marked as stabilized, with a crop for nothing. Now a clip whose motion vid.stab found in under
  90% of its frames is not stabilized (real videos: 99.3–99.9%, every frame but the first). (2) On a frame
  whose squares are 45 rows high, OpenCV's phase correlation read a still picture as half a pixel's move every
  frame (0.11% "shake"). Real videos' small frames (256×144 and the like) were not affected; the meter now
  picks sizes that can't be.
- `tests/test_stabilize.py`: 16 passed (the meter on a steady, shaky, panning and cut picture; vid.stab's motion
  data; one crop; renders of a shaken test video: 16:9 Short 1.931% → 0.080%, 9:16 3.120% → 0.124%, a steady one
  left alone, a failing stabilization rendered without it). The render check: shaken 9:16 Short 3.120% →
  0.124%, darkest edge 99 (black: 16).

**Cleaner speech (D3).** Noise is taken out from under the speech by DeepFilterNet3 (MIT or Apache-2.0; the
publisher's ONNX export, 8 MB, downloaded with the other models), run on onnxruntime with CLIPFORGE's own
numpy version of its signal processing (libDF), checked against the original: the analysis and synthesis
give the sound back to 1.2·10⁻⁷, and 30 s of speech is cleaned in 0.83 s on the 4 vCPUs (0.03× real time).
A long clip is cleaned in 30 s pieces that overlap by 3 s (75 s: 15.69 dB against 15.67 dB in one piece).
Speech quality is SI-SDR against the clean speech, in dB (higher is better), before → after cleaning, with
the noise lowered by at most 20 dB:

| Noise added | English (LibriSpeech) | Urdu (FLEURS) | A robotic voice (flite) |
|---|---|---|---|
| None | 41.6 after (noise measured 33.0 dB under) | 24.4 after (23.4 dB under) | 32.5 after (30.7 dB under) |
| White, 5 dB under | 5.0 → 15.8 | 5.0 → 15.2 | 5.0 → 15.0 |
| Pink, 10 dB under | 10.6 → 13.9 | 10.0 → 12.6 | 10.2 → 15.1 |
| Pink, 20 dB under | 20.1 → 21.3 | 20.0 → 20.3 | **20.3 → 18.1** |
| Hum and a fan, 10 dB under | 10 → 18.3 | 10 → 17.3 | 10 → 19.4 |
| Other people talking, 10 dB under | 10 → 11.4 | 10 → 14.5 | **10 → 8.0** |

So a clip is cleaned only when the noise the model finds is less than 20 dB under the speech (a clean
English talk measured 30.5 dB and was left alone; a phone video 1.2 dB, the speech of a kitchen video 15.3
and 22.1 dB). Music is not noise: a clip keeps its own sound when the video's sound analysis (YAMNet) heard
music in at least 10% of it, or laughter, applause, cheering or a crowd (the kitchen video's music: 48% of a
clip); the model would take them away.

**De-esser and exact loudness (D3).** FFmpeg's `deesser` reacts to the level of the sound, so on quiet speech
it did nothing; CLIPFORGE now brings the speech to the target level for it and back. Set at intensity 0.35,
the "s" sounds became 3.8 dB (English), 2.7 dB (Urdu) and 2.1 dB (a phone video) softer, voiced sounds at the
same pitch 0.1–0.6 dB, and the rest of the voice at most 0.24 dB (0.5 took 6–11 dB off the "s" sounds:
lisping). Loudness used to be set in one pass while the sound plays; now the finished sound is measured first
and set in a second pass (`loudnorm` with the measured values). Nine clips (speech, cooking with music, a
concert, loud and quiet copies), target −14 LUFS:

| | Ended at (LUFS) | Loudness range of a cooking clip (it was 7.7 LU) |
|---|---|---|
| One pass (0.8.0) | −15.1 to −13.5 | 17.1 LU: quiet moments pumped up |
| Two passes (0.8.1) | −14.2 to −13.8 | 7.6 LU (one fixed gain: its peaks left room) |

The real render, a 9:16 Short of 30 s, sound measured on the Short (off → on):

| Clip | Loudness (LUFS) | Speech (SI-SDR, dB) | What was done |
|---|---|---|---|
| English talk with pink noise and hum, 10 dB under | −14.5 → −14.1 | 9.7 → **14.0** | cleaned (noise 12.6 dB under) |
| The same talk, clean | −14.5 → −14.0 | 24.5 → 20.2 | left alone (30.5 dB); de-esser only |
| Urdu talk with white noise, 10 dB under | −15.1 → −14.2 | 10.4 → **14.1** | cleaned (10.7 dB) |
| Phone video | −13.5 → −14.0 | | cleaned (1.2 dB) |
| Kitchen video with music | −15.4 → −13.7 | | kept its own sound (music in 48% of it), no de-esser |

Cleaning took 1.1–2.1 s per clip, the measuring passes a second or two (render times on this busy machine
moved by −11 to +4 s, within the noise). **Speech recognition** was also run on cleaned speech (CLIPFORGE's
own Whisper decoding), word error rate as it is → cleaned:

| Speech | English (8 minutes of LibriSpeech) | Urdu (4 minutes of FLEURS, 24 sentences) |
|---|---|---|
| Clean | 3.91% → 4.00% | 18.99% → 19.67% |
| Pink noise 5 dB under | 7.74% → 8.78% | 23.91% → 23.77% |
| White noise 10 dB under | not measured (the run reached its time limit) | 21.31% → 21.31% |

Cleaning never helped recognition and sometimes hurt it, so the app transcribes the original sound and cleans
only what the Short plays; the ASR benchmarks below are unchanged by this. `tests/test_denoise.py`: 12 passed
(the libDF settings and transforms; noisy speech cleaned by more than 15 dB in its pauses and clean speech left
alone; music and laughter keeping their sound, and a clip whose sound was not analysed or whose analysis is
damaged keeping it too; a failure, a failed measurement and an FFmpeg without `deesser` falling back to the
0.8.0 sound; *Stop* ending an hour-long loudness measurement within 2 s; a render with all of it on: −14 LUFS
within 0.5 LU, true peak under −1 dB). The render check, with made-up vowels (the Windows FFmpeg has no
text-to-speech): speech over the hiss 7.0 → 23.1 dB, −14.3 LUFS, true peak −1.4 dB.

**Picture finishing (D3).** Six frames of the clip are measured after its colour is set (0.65 s for the render
check's clip, 1.0–4.0 s for the test videos below): brightness, the white point (the 99.5th
percentile of Y) and the grain (Immerkær's estimate on the flatter half of each frame). Then:

- **Dark** (mean under 85 and white under 170, in 8-bit steps): brightened with one gain that brings the white
  point to 220, at most 2×, only when it is at least 1.1×. The three test videos made darker (×0.55 and ×0.4) and
  brightened back, compared with the original (SSIM, PSNR in dB):

| Video (left alone as it is) | Made ×0.55 darker → brightened | ×0.4 darker → brightened (the gain stops at 2×) |
|---|---|---|
| Kitchen, 1280×720 (mean 133, white 235) | 0.898 → **0.987**, 14.6 → 30.2 dB (gain 1.70) | 0.813 → 0.971, 12.1 → 21.4 dB |
| Concert, 1080×1920 at 60 fps (mean 84, white 234) | 0.925 → **0.989**, 18.3 → 34.0 dB (1.71) | 0.863 → 0.977, 15.9 → 25.1 dB |
| Phone, 640×360 (mean 110, white 223) | 0.878 → **0.986**, 16.3 → 40.3 dB (1.81) | 0.780 → 0.964, 13.8 → 23.1 dB |

- **Grain** (estimate 2.5 or more): cleaned with FFmpeg's `hqdn3d` at its standard strengths (`4:3:6:4.5`).
  Grain was added to the same videos (σ 6 and 12) and kept by a high-quality copy (CRF 10), the way a
  camera file keeps it; then the Short's own encode (CRF 18). SSIM and PSNR against the clean original, and
  the size, for the clip as it is, and cleaned lightly, medium and at the standard strength:

| Video, grain (estimate) | As it is | Light | Medium | Standard (used) |
|---|---|---|---|---|
| Kitchen, σ 6 (3.02) | 0.943, 41.2 dB, 23.3 MB | 0.959, 42.5, 16.7 MB | 0.973, 44.0, 10.3 MB | **0.981, 45.2, 6.4 MB** |
| Kitchen, σ 12 (6.52) | 0.761, 33.5, 68.1 MB | 0.770, 33.6, 65.5 MB | 0.789, 34.1, 58.8 MB | **0.811, 34.7, 53.7 MB** |
| Concert, σ 6 (2.96) | 0.965, 43.3, 46.9 MB | 0.980, 44.9, 29.8 MB | 0.987, 45.9, 19.7 MB | **0.989**, 45.8, 15.7 MB |
| Concert, σ 12 (6.45) | 0.755, 33.8, 211.5 MB | 0.762, 34.0, 205.7 MB | 0.775, 34.3, 195.6 MB | **0.798, 34.9, 176.2 MB** |
| Phone, σ 6 (2.96) | 0.962, 41.0, 4.2 MB | 0.969, 41.7, 3.4 MB | 0.977, 42.4, 2.6 MB | **0.982, 42.8, 2.1 MB** |
| Phone, σ 12 (6.44) | 0.835, 33.7, 12.2 MB | 0.843, 33.9, 11.8 MB | 0.855, 34.2, 11.1 MB | **0.871, 34.7, 10.1 MB** |

  The clean originals measure 0.06–0.43, so they are left alone. The Short came out a sixth to three quarters
  smaller.
- **Sharpening** when the picture is enlarged 1.3× or more (a 9:16 crop of a 1080p video is enlarged 1.78×,
  of a 720p one 2.67×): an unsharp mask on the brightness only, after the enlargement, 3×3 at 0.6 below 1.7×
  and 5×5 at 0.7 from it. Single frames of the three videos (5 each, lossless) were made smaller and enlarged
  back as the render does (lanczos). SSIM (Y) to the original frame, and detail (the mean Laplacian) as a share
  of the original's, for concert, kitchen and phone:

| Enlarged | Not sharpened | Sharpened (used) | Sharpened before enlarging (3×3 at 0.5) | FFmpeg's CAS at 0.2 |
|---|---|---|---|---|
| 1.3× | 0.9967, 0.9942, 0.9890; detail 0.81, 0.78, 0.72 | 0.9959, 0.9937, **0.9912**; **0.99, 0.97, 0.91** | 0.9960, 0.9940, 0.9915; 0.98, 0.97, 0.92 | 0.9917, 0.9902, 0.9882; 1.46, 1.22, 0.93 |
| 1.78× | 0.9946, 0.9883, 0.9762; 0.74, 0.68, 0.60 | 0.9934, 0.9879, **0.9802**; **0.97, 0.93, 0.84** | 0.9937, 0.9885, 0.9806; 0.90, 0.86, 0.79 | 0.9890, 0.9842, 0.9757; 1.38, 1.11, 0.79 |
| 2.67× | 0.9894, 0.9705, 0.9325; 0.65, 0.53, 0.41 | 0.9894, 0.9716, **0.9386**; **0.82, 0.70, 0.54** | 0.9886, 0.9703, 0.9385; 0.80, 0.68, 0.55 | 0.9836, 0.9662, 0.9315; 1.33, 0.96, 0.59 |

  Stronger masks were measured too (5×5 at 0.9 and 1.2): at 1.3× they gave more than the original's detail
  (1.10–1.50: halos), and at 1.2 the SSIM was lower than with the mask used at every size. Sharpening before
  the enlargement would cost less (fewer pixels), and at 1.3× it is as good; at 1.78× and 2.67× it gave back
  less detail at about the same SSIM (3×3 at 0.5), or more detail only at a lower SSIM (3×3 at 0.8: 0.9928,
  0.9863, 0.9772 at 1.78×), so it is done after. FFmpeg's `cas` (Contrast Adaptive Sharpen) gave about the
  same strong effect at every strength from 0.05 to 0.6 (measured on one frame; 1.0 broke the picture: SSIM
  0.40), went past the original's detail on the concert video at every size, had the lowest SSIM in the
  table, and was the slowest. Filter time for 300 frames of 1080×1920: nothing 0.53 s; the 3×3 mask +1.75 s,
  the 5×5 +3.2 s, CAS +7.1 s.
- **fps.** The output frame rate was already a setting: *Same as the video* (24–60 fps, so a 25 fps video
  stays at 25), 30, 60 (with *Create in-between frames* as an option) or 90 fps with a 60 fps copy for
  uploads; the render check makes 60 and 90 fps Shorts. Nothing was changed.

Render time of a 10 s 9:16 Short (balanced quality) from the kitchen video (so the crop is enlarged 2.67×),
twice each, while other tests used the machine:

| Clip | Picture finishing off | On | What was done | Size off → on |
|---|---|---|---|---|
| As it is | 17.4 / 15.9 s | 21.2 / 22.2 s | sharpened | 4.7 → 4.8 MB |
| Made ×0.55 darker | 15.9 / 14.7 s | 20.8 / 21.8 s | brightened 1.7×, sharpened | 3.6 → 5.2 MB |
| Grain σ 6, at 78 Mbit/s | 35.1 / 38.1 s | 52.2 / 51.6 s | grain cleaned, sharpened | 29.4 → 19.2 MB |

Measuring took 1.7–2.0 s for the clip as it is and 11 s for the grainy one: there each frame takes 2 s to
decode (0.4 s for the same frame of the normal file) and the grain estimate itself 0.1–0.2 s; seeking to the
nearest key frame instead did not help (2.09 → 1.92 s). That file is the grainy copy above (CRF 10, so that
its grain survived).

- **Found while testing.** (1) A full-range video in `yuvj420p` or 10 bits is turned to the standard range
  on its way into the render (an 8-bit `yuv420p` one is not), but the brightening counted its black at 0
  instead of 16, and would have lifted it. It now reads the range the picture has at that point (tested with
  a full-range video in each of the three). (2) The grain estimate found no flat parts in a
  picture that is mostly one colour (a wall); it now takes every part up to the median, and such a picture
  measures about 0 (tested). (3) The render check's test picture has detail at its edges, so the render showed
  it whole (fit) instead of cropping, and nothing was enlarged; the check (and the test) now use a dark box in
  the middle of a frame.
- `tests/test_finish.py`: 12 passed (frames spread over the kept parts; a dark clip brightened and a normal one
  left alone; a grainy one cleaned; the full-range cases; a flat picture; an FFmpeg without `lutyuv` and
  `unsharp` leaving those steps out; a picture that cannot be read left as it is; a render of a dark, cropped
  clip: brightened by more than 20 steps, sharpened, 4.0 s long). The render check: brightened 2.0×,
  sharpened, mean level 55 → 110, measured in 0.65 s.

**Automatic check (D4).** Settings → Clips → "Check and fix every Short" (on). Each Short is checked for a black
or frozen picture, silence, clipping, text under the apps' own buttons and captions, and a face cut by the edge of
the picture; each problem is compared with the video at the same moments, fixed by making the Short again where it
can be, and the second Short is kept only when its problems weigh less and its quality check passes.

- *The safe area.* Published templates disagree: YouTube Shorts ads 288 px top / 192 right / 672 bottom / 48 left
  of 1080×1920 ([adwave](https://adwave.com/tools/safe-zones)); TikTok about 108 top, 320 bottom, 120 right, 60
  left ([reap](https://reap.video/blog/short-form-video-safe-zones)); Meta Reels ads 14% top, 35% bottom, 6% sides
  ([billo](https://billo.app/blog/meta-ads-safe-zones)); organic posts about 20% at the bottom
  ([adaptlypost](https://adaptlypost.com/blog/social-media-safe-zones-2026-complete-guide),
  [inro](https://www.inro.social/tools/instagram-reels-safe-zone-checker)). The check uses one zone for organic
  posts on all three apps: 220 top, 420 bottom, 60 left, 120 right (8 px of outline may reach into it).
- *Where the 7 caption styles fall* (libass draws them on a grey canvas at half size, 4 times a second; 14.5 s of
  captions): bold_pop reaches 1028 px across (11% of frames over the right line), karaoke_fill 932 (inside),
  clean_lower 1018 and its bottom at 1728 (in the bottom zone in every frame; 48% over the right line), kinetic
  1024 (18%), word_pop 992 (7%), highlight 1010 (14%), boxed 952 (inside). The text hook was inside in every style.
  Drawing them takes 0.15–0.2 s.
- *Real videos* (balanced quality, every new 0.8.1 step on, 9:16): a kitchen video with bold_pop: right +16 px in
  4 of 37 frames → wrapped, inside after; no other problem (checked in 0.07 s, faces checked). A phone video with
  clean_lower: right +50 and bottom +228 px in 32 of 32 frames → wrapped and moved up 236 px, inside after. A
  concert video with kinetic: right +46 px in 5 of 36 frames → wrapped, inside after. No false problem on any of
  them. The caption check took 0.23–0.28 s per Short.
- *Deliberately broken clips* (`tests/test_qc.py`, real renders): 2 s of black in the video with no one speaking
  → found as the video's, cut out, the Short made again 8.0 s long with no black and kept; a second loudness pass
  broken to drop 1.5 s of sound → found at 2.0–3.5 s with the video having sound there, made again with the 0.8.0
  sound, no silence left; a still picture in the video → reported as the video's, not "fixed", not blocking; a
  framing that cut a face (62% in) → the window moved 44 px, made again, no face cut; clean_lower captions moved
  inside the zone.
- *Clipping in the video itself is reported, not repaired.* FFmpeg's `adeclip` was measured on English and Urdu
  speech clipped by +3, +6 and +12 dB: measured against the unclipped speech (dB, higher is better), on raw sound it helps (English 38.9 → 48.9, 25.1 → 33.9, 12.9 →
  19.8 dB), but on AAC sound, which is what phones record, it makes it worse (English 38.9 → 33.2, 25.1 → 23.6,
  12.9 → 12.7; Urdu 50.8 → 43.4, 36.9 → 32.8, 19.6 → 18.9), and after AAC the flat tops that would show where
  sound clipped are gone (a clean clip measured 0.00011 of samples flat, a clipped one 0.00020–0.00025). Clipping
  the render makes (samples at full level in the Short) is fixed with a lower ceiling, -3 dBTP.
- *Faces are checked from the clip's one read, not on the Short.* The face finder (BlazeFace, short range) found a
  face cut by the edge only when 60% or more of it was in the picture, not at 50% or less, so a cut face cannot be
  found reliably on the finished Short; the check uses the faces found in the video and the crop window the
  render used (with its zooms).
- `tests/test_qc.py`: 33 passed (5 of them real renders, 76 s). The render check: captions outside
  {right 50, bottom 228} → wrapped and moved up 236 px, inside after (0.23 s); the broken clip: black found as the
  video's, cut, 10.0 → 8.0 s, no black after (checked in 0.24 s, then 0.11 s).

## Small things that save time (2026-12-13, 0.8.0, part L)

Measured on the same 4 vCPU build machine, no GPU: the web app built for production (`next build`, `next
start`), the API with a seeded database, headless Chromium at 1360×900. A time "on screen" is taken in the page
from the key press or click until the next frame after the change is drawn (two animation frames), so it
includes up to one frame of waiting (16.7 ms).

**Speed** (median and slowest of the runs; the budget is 100 ms for a key or click, 200 ms for a page change):

| What | Before the fixes below | Now |
|---|---|---|
| Ctrl+K: key press → command bar on screen, its box focused (20 runs) | 108 ms (slowest 170) | **44 ms** (46) |
| Typing in the command bar: a letter → the list on screen (36) | 128 ms (214) | **33 ms** (34) |
| Settings search: a letter of "captions" → 68 settings filtered and marked (40) | | **33 ms** (34) |
| Clearing the Settings search (5) | | 33 ms (33) |
| Page change, side bar click → the page's title on screen (5 each) | | My Videos 76, Settings 110, Schedule 103, Learning 52, Dashboard 56 ms |
| My Videos with 211 videos (200 listed): the list from the API (4) | 547 ms (558) | **57 ms** (60) |
| My Videos: click → first cards on screen (4) | 719 ms for all 200 at once | **237 ms** (247); all 200 by 427 ms |
| My Videos: scrolling to the end at 100 and 300 px a frame (6.0 and 18 thousand px/s) | | median frame 16.7 ms; **0 of 824** and **0 of 276** frames over 33 ms |
| My Videos open for 20 s (two list refreshes) | | no long task (none over 50 ms) |
| Brain Chat opening a conversation with 60 finished videos' job cards (4) | 633 ms to the last message, 130 API requests, quiet after 2.7 s | **468 ms**, **17–18 requests**, quiet after 1.2 s |

- **The command bar was slow because of its glass.** The whole page behind it was blurred, and so was the bar,
  and on a PC that draws without a graphics card that blur is drawn again on every key. Measured with the blur
  turned off in the page: page blur off 84–97 ms to open and 54–57 ms a key; both off 57 ms and 33 ms. The bar is
  now solid on a dimmed page. The confirmation dialogs keep their glass: *Delete this project?* opens in
  76 ms (slowest 84) with it and 28 ms without, measured while the speech benchmark used the machine.
- **My Videos' list asked the database four times per video** (its source, clip count, cover and latest run):
  about 800 queries for 200 videos, every 8 seconds while the page is open. It now asks four times for the whole
  list (`tests/test_project_list.py`: the same number of queries for 3 videos as for 15; the 0.7 code took 15
  and 63, and the same test of what each row says passes on both).
- **Drawing My Videos.** All 200 cards took 147 ms to draw after the list arrived. Now the first 24 are drawn at
  once and the rest 48 a frame. First tried: letting the browser skip cards off the screen (`content-visibility`).
  It drew the list 37 ms sooner without thumbnails and 11 ms sooner with them, but made fast scrolling stutter
  (44 of 276 frames over 33 ms instead of 9 without thumbnails; 4 of 1,100 instead of 0 with them), so it was
  taken out.
  Thumbnails load as they come near: 26 of 190 at the top, all 190 after scrolling to the end.
- **Brain Chat with a long history.** *Before* is every job card loading at once (the page's IntersectionObserver
  replaced with one that says every card is in view, as 0.7 drew them). Each card asks for its job and, once
  finished, its video. Lazy cards alone still loaded 35–41 of the 60: the smooth scroll down to the newest message
  passed every card. The conversation now opens at its end, and loads the 4 cards in view.

**What each piece does**, checked in the browser:

| What | Result |
|---|---|
| *Undo* in a change toast (Settings → *Show technical details*), in every Look, light and dark | 12 of 12: the setting went on, *Undo* put it back off (read back from the API), the switch shows off |
| An error with *What to do* (Learning → Knowledge → Ask with no AI model: 503 `no_provider`) | 12 of 12: the toast opens the steps and *Open AI Connections* |
| A failed video's page (code `acquire`) | *This video couldn't be finished*, the message, and *What to do* with *Open Brain Chat* |
| *Clip this?* with a YouTube link on the clipboard, in every Look | 12 of 12 shown. *Make Shorts* opens Brain Chat and sends it: the message is on screen and stored (61 of 61) |
| Command bar: paste a link, Enter | Brain Chat sends it; on screen and stored: 62 of 62 |
| **Command bar: what Enter runs** (found while checking the installer: *Ask Brain Chat* was listed before every page, setting and video, so *sett* and Enter asked Brain Chat) | *Ask Brain Chat* and *Search Settings for …* now come last, under *Ask or search*. In the web app packed in the installer: *sett* → *Settings* (Enter opens it), *dark* → *Switch to dark mode*, a YouTube link → *Make Shorts from this link*, *why did my video fail* → *Ask Brain Chat*. *pau* and *sett* in every Look, light and dark: 24 screenshots, the right first choice in each, no errors |
| **A sent link could vanish from the chat** (found here) | Sending into a conversation that was still loading: the loaded list replaced the message just sent. Before the fix 2 of 3 and 3 of 4 messages showed; after it every one, also into a new conversation (1 of 1) |
| *Tell me when work finishes*, CLIPFORGE in front: a running video set to finished in the database | *Your Shorts are ready: Weekly Q&A: pricing and hiring* with *Open*, **0.85 s** later |
| The same in the background (the page told it is not in front; the browser's notifications stubbed) | One notification *A video couldn't be finished — Weekly Q&A: pricing and hiring: Rendering stopped.*, **0.88 s** later, no toast |
| *Offer to clip a video link I copy* in a browser that can't read the clipboard (simulated: the permission query fails, as in Firefox; Firefox itself was not run) | the switch is off and greyed, *This browser doesn't let web pages read the clipboard. Microsoft Edge and Google Chrome do.*; in Chromium it works |
| Time bar | *Estimate* on a video being made. *Based on your PC* shown in every Look with the API's answer changed in the browser to say learned (learning itself needs three finished videos; that is 0.7.0's, unchanged) |
| Version check and downloader update, against the real GitHub and PyPI | check 0.6 s. The app's version gave 404 (no `latest.json` on `main` yet). yt-dlp 2026.10.26 → **2026.12.12 in 1.1 s** (checksum checked, plus yt-dlp-ejs 0.9.0; 15 MB), and CLIPFORGE then imports the new copy |
| Settings search for *captions* | 5 sections left, 11 places marked; only the two caption switches left in Publishing |

| What | Result |
|---|---|
| Undo and update tests (`test_undo_08.py`, `test_updates.py`), memory refine (`test_memory_refine.py`), the list (`test_project_list.py`) | 20, 5 and 2 passed |
| English speech recognition (`scripts/speech_benchmark.py --set en --threads 4`) | **4.43%** WER, unchanged (288.3 s for 481 s of audio) |
| Urdu speech recognition (`--set ur --threads 4`, the same 47 sentences, 483.5 s of audio) | standard model **19.83%** (201.0 s), Urdu Whisper turbo **13.55%** (203.1 s): both unchanged. Part L changes no speech code |
| Render check (`installer/windows/tests/render_check.py`) | every render and the live check OK (250 s); the console-window check fails on Linux, as before (it is for Windows) |
| Updating a 0.7.0 database: made and filled by 0.7.0's code (a finished video, 3 clips, a cover, its run, a changed setting), then `clipforge migrate` of 0.8.0 | backed up first (*before-update-0012-to-0013*), then 0012 → 0013 (the new index on jobs). Every row read back the same; 0.8.0's My Videos list shows the video with 3 clips, its cover and *succeeded*; the old setting kept, the new *updates* section at its default |
| Screenshots: command bar, Settings search, Settings → Advanced (versions, *On this computer*), Settings → Sources (downloader), a failed video, the time bar both ways, the undo and error toasts, *Clip this?* | 120 (10 views × 6 Looks × light and dark), no errors in the browser |
| Ruff, TypeScript | clean |
| Full backend suite, slow video tests included, on the code as committed | **780 passed, 6 skipped** (21 min 6 s) |

## Choosing the clips (2026-12-13, 0.8.0, part C)

Measured on the same 4 vCPU build machine, no GPU.

**Evaluation set** (`backend/eval/clips/`, `scripts/clip_eval.py`): 26 English and 19 Urdu talks from
YODAS2.1 (CC BY 4.0), of which 25 English and 14 Urdu are usable (the other 5 Urdu ones are screen-recorded
Excel tutorials). Their good moments (178 English, 133 Urdu; start, end, strength 3–5, kind, reason) were
marked by Claude reading each transcript by `RUBRIC.md` before the clip finder was changed, then frozen.
The talks are subtitles of real videos, so this measures choosing, not speech recognition. Each version
picks 5 clips per talk from the subtitles' words (no sound signals). A pick counts as a hit when it overlaps a
marked moment by at least half of the shorter one, and each moment counts once. **P@5** = hits / 5. *Strong* counts only
strength 4–5. *Best found* is how often a strength-5 moment is among the 5. *Random* is the expected P@5 of 5
random stretches of the same lengths. 0.7 is measured from a checkout of commit `d3a7136` on the same talks
and marks.

| Set | 0.7 P@5 | 0.8 P@5 | Strong 0.7 → 0.8 | Best found 0.7 → 0.8 | Random | Best possible |
|---|---|---|---|---|---|---|
| English, 25 talks | 0.568 | **0.608** (+7.0%) | 0.264 → 0.296 | 0.40 → 0.48 | 0.444 | 0.872 |
| English, 13 development talks | 0.569 | 0.631 | | | | |
| English, 12 held-out talks | 0.567 | 0.583 | | | | |
| Urdu, 14 talks | 0.286 | **0.614** | 0.20 → 0.40 | 0.21 → 0.50 | 0.579 | 0.843 |

- **The English target (0.8 ≥ 0.7 + 15%, i.e. ≥ 0.653) is not met**: +7.0% on all 25 talks. The tuning
  looked only at the development half (every other usable talk by id). The held-out half was run twice, for the
  screen-talk rule (kept) and for a question-opening bonus (0.631 → 0.662 on development but 0.583 → 0.533
  held out, so it was removed).
- **Urdu**: 0.7 returned only 2.3 of the 5 clips asked for. Its text vectors counted only Latin letters,
  and the English sentence model sees any two Urdu passages as 99.8% alike, so most Urdu clips after the
  first were taken for duplicates (fixed in 0.8: Arabic-script and Devanagari words count). 81% of what
  it did return was good. 0.8 returns all 5, with 3.1 good ones per talk instead of 1.4 (61%), only a little above
  random (0.579).
- **AI review by rubric** (hook, stands alone, payoff, emotion, novelty, quotable; 13 English development
  talks, the top 10 reviewed by Qwen3-4B-Instruct-2507 Q4_K_M through llama.cpp on the 4 cores):
  P@5 0.615 with and without it, strong 0.231 vs 0.277, best found 0.538 vs 0.462. It took 3,563 s (4.6
  minutes per talk; 25–36 tokens a second read, 3–4.5 written). The 0.7 AI second look was not measured
  (too slow on this machine).
- **Asking for a kind of clip** (text only, English, P@5 against the marks of that kind; talks without such
  a mark skipped):

| Kind asked for | Without asking | Asking | *Only …* (share of what is returned, clips returned) |
|---|---|---|---|
| Stories | 0.30 | **0.38** | *only the best stories*: 0.66 (2.7 clips) |
| Facts | 0.22 | **0.29** | |
| Funny moments | 0.07 | 0.11 | *only funny*: 0.21 (3.9 clips) |
| Advice | 0.17 | 0.17 | 0.17 |
| Insight | 0.22 | 0.19 | |
| Opinion | 0.20 | 0.20 | |
| Emotion (4 talks) | 0.10 | 0.10 | |

**Speech model for Urdu** (`scripts/speech_benchmark.py --set ur --threads 4 --model …`, the same 47
FLEURS ur_pk sentences, 483.5 s of audio, run one after the other with nothing else on the machine). *Urdu
script* is the share of the written letters that are Urdu (Arabic) script.

| Model | Word errors | Time | Urdu script |
|---|---|---|---|
| Standard (large-v3-turbo) | 19.83% | 273.6 s (1.77× faster than real time) | 100% |
| **Urdu Whisper turbo** (the new Urdu default) | **13.55%** | 253.4 s (1.91×) | 100% |

- The spec's bar was 0.7.0's 24.3%. That figure came from 0.7.0's script, which scored the recordings
  differently: today's script gives the same standard model 19.83%. The Urdu model beats both, so it is the
  default for Urdu (Settings → Clips → *Speech model for Urdu*), and only for Urdu. It was trained partly
  on FLEURS-style read speech, which flatters it here (docs/KNOWN_LIMITATIONS.md).
- **Converting it** (`media/whisper_convert.py`, numpy only, no PyTorch): on Whisper tiny, our conversion and
  the published faster-whisper build give the same `config.json`, encoder outputs that are equal to the
  last bit, and the same words for all 34 test recordings (25 English, 9 Urdu; greedy decoding). The real
  3.2 GB model converted in 4.6 s with its file already in memory, with at most 1.7 GB of the program's own
  memory, plus up to 3.1 GB of the file read from disk, which the system can drop. Three conversions gave
  the same bytes.
- **Downloading it** (the real host, `clipforge download-models --whisper-model urdu-whisper-turbo`):
  stopped at 55% (1.8 GB), then started again. It carried on from 1,721 MB with a byte-range request,
  checked each file's SHA-256 and converted it. The installed model is the same, to the byte, as the
  one benchmarked above. About 65 MB/s on this machine's connection, about 50 s in all.

**Cold open** (Settings → Shorts → *Cold open*, off by default): a real render of a test video that is
blue for 6 s, then red. With the red line at 6.5–7.5 s as the cold open, the Short is 9.000 s long (8 s
+ the 1 s line, video and sound alike, 1080×1920). It is red at 0.3 s, blue at 2.0 s and 6.0 s, and red at
8.6 s: the line comes first, then the clip from its start. Whether viewers watch longer with it was not
measured.

**Cutting filler words said on their own** (*matlab*, *yaani*, *acha*, *you know*, …). It works only with
*Cut um and uh*, which is off by default; once that is on, this is on too unless turned off. Tests on timed
words: an Urdu اچھا after a full stop is cut, and مطلب inside a sentence
is kept. *you know,* between pauses is cut as one piece. The first and last word are never cut. Nothing is
cut when the setting is off.

| What | Result |
|---|---|
| English speech recognition (`scripts/speech_benchmark.py --set en --threads 4`) | **4.43%** WER, unchanged (307.1 s for 481 s of audio) |
| Stop and Pause while the Urdu model downloads (the download simulated: Stop is seen between 1 MB pieces; pressed at a random moment, 12 runs each) | the job ended **0.12–0.23 s** after the press on a fast line, **0.55–0.75 s** with 1-second pieces (about 1 MB/s): it does not wait for a slow piece. A plain Stop removed what had arrived in 24 of 24 runs; Pause kept it. Add up to 1 s for the worker to see the press |
| Video page of a video stopped before its first step | crashed (*This page ran into a problem*: it read an access check that was not there yet); now opens. Fixed in the page and the API |
| Render check (`installer/windows/tests/render_check.py`) | every render and the live check OK; the console-window check fails on Linux, as before (it is for Windows) |
| Screenshots: a clip with *Why this clip* and its cold open, Settings → Clips (*Lengths*, filler words, speech model for Urdu), Settings → Shorts (cold open) | 60 (5 views × 6 Looks × light and dark), no errors in the browser |
| Ruff, TypeScript | clean |
| Full backend suite, slow video tests included | **757 passed, 6 skipped** (20 min 47 s). The download code changed once more while it ran, so its two test files ran again afterwards: 30 passed |

## Stop, pause and change running work (2026-12-12, 0.8.0, part B)

Measured on the same 4 vCPU build machine, no GPU, with the real worker, Postgres, yt-dlp and FFmpeg;
the slow downloads come from a local server that sends 512 KB a second and answers byte ranges.

| What | Result |
|---|---|
| Stop a running yt-dlp download (`tests/test_job_control.py`, 5 runs) | stopped in **0.28–0.39 s**; the job is *cancelled* (not failed), labelled *Stopped*; its download folder is removed; no FFmpeg or yt-dlp process is left |
| Stop a running direct-link download (5 runs) | **0.38–0.49 s**; no `.part` file left |
| *Keep what's downloaded*, then *Start again* | 1,114,112 bytes kept; the download continued with a byte range from exactly that byte and finished |
| Pause a job between its saved steps, then Resume | paused in **0.50 s**; nothing ran while paused; every one of its 20 steps ran exactly once |
| Pause a whole video while a clip renders (`tests/test_job_change_e2e.py`) | the video and its running render paused in **1.33 s**, FFmpeg gone within 2 s; after Resume it finished; the download, preparation and speech-to-text ran once each |
| *Change… 3 clips → 6 clips* on a finished video (same file) | **6 clips, without transcribing again**: one transcript, the speech engine was not asked for one more word; preparation, transcript and analysis reused; the 3 clips chosen again kept their rendered videos (same render rows); only 3 new clips were rendered. The changed run took 53.8 s |
| Speech recognition after the stop checks (`scripts/speech_benchmark.py`, 4 threads) | Urdu **19.83%**, English **4.43%** WER: unchanged from part A. The times (Urdu 302.2 s, English 402.8 s) are not compared with part A's: those were measured on 11 December, before the cloud machine was restarted, and the Urdu run shared the machine with the screenshots. The stop check itself costs 0.06–0.28 µs each time it is asked (once per 30-second window of speech) |
| yt-dlp reads fixed at 64 KB (so Stop is seen many times a second) vs. yt-dlp's own reads (0.7.0), which grow to about a second of data; a 152.5 MB file from a local server, modes alternated, 5 rounds (3 for CPU) | at 5 MB/s **30.56 s both** (median), Stop seen at least every 0.06 s vs. every 0.84 s; at 20 MB/s **7.7 s both**, 0.75 s of CPU vs. 0.21 s (256 KB reads: 0.40 s); with no limit (local only) 229 vs. 798 MB/s, both above a gigabit line |

64 KB was kept rather than 256 KB: Stop is seen only between reads, and the worker looks for it once a second, so a read may take at most a second to keep Stop within 2 s: 64 KB does on a line of 64 KB/s or faster, 256 KB only from 256 KB/s. The cost is about 0.5 s of CPU per 150 MB downloaded.

**Stop** (`jobs/queue.py`, `jobs/worker.py`): the worker asks the database once a second, in one small
query for all its running jobs, whether Stop or Pause was pressed (leases are still renewed every
10 seconds). A stopped download or FFmpeg run raises its own error; the worker records the job as
*cancelled* or *paused* when that was asked for, never as *failed*. yt-dlp is stopped from its progress
hook (and before merging video and sound); direct links from the download loop; FFmpeg is killed; speech
recognition stops between segments (faster-whisper), blocks (Vosk) or replies (WhisperX); scene, frame and
sound analysis per frame or block. Half-made files are removed: the download folder, the edit copy,
proxy and speech audio, a half-rendered Short and its work folder. *Keep what's downloaded* keeps yt-dlp's
`.part` file, or for direct links the part with the server's ETag or Last-Modified date; Start again sends
a byte range with `If-Range`, so a changed file is downloaded again from the start.

**Pause / Resume**: a running step stops at its next check and is *paused*; a video waiting for its steps
pauses with them; Resume continues from the saved checkpoint (finished steps are not run again). A video
waiting for approval can't be paused (nothing runs). **Start again** is Retry for a stopped job; a run
replaced by *Change…* can't be started again (its newer run can).

**Change…** (`services/job_change.py`): clip count, shortest/longest clip, captions, B-roll, spoken
language. A count or length change re-chooses the clips (a clip whose moment overlaps a new one by 90% or
more is kept with its videos, the others are removed with their files), captions or B-roll render again,
a new language transcribes again (a transcript in that language is reused if there is one). Before the
video has clips, the change only updates its settings. Refused once any of its posts is approved,
scheduled or posted, and for the moment its workflow itself is running (*try again in a few seconds*).

**Job card and tray** (frontend): × with *Stop this? Download 45%* (*Stop* / *Keep going*, Esc closes,
the safe button has the focus), *Keep what's downloaded to resume later* while downloading, *Stopped* with
*Start again*, *Pause*/*Resume*, *Change…* (one click on **6**), *Details* (each step's time, the log, the
files and their sizes, *Open folder* in the Windows app), *In line: #2* while another video is ahead, and a
*Running work* tray in the sidebar with Stop all. The live job stream sends the videos waiting in line
again whenever a media step finishes, stops or pauses, so their number moves up (a test fails without
this). In chat, *stop / pause / resume this video* and *make 6 clips instead* act on the video of that
chat; Stop and Change show a question card first.

Screenshots: the chat with the Stop question open, and the Running work tray, in all six Looks, light and
dark (12 pairs, no page errors, Esc closed the question each time); the Change dialog, Details, a stopped,
a paused card and the chat's change question in light and dark.

Tests added: `tests/test_job_control.py` (4, real downloads and worker), `tests/test_job_change_e2e.py` (2,
slow: whole videos), `tests/test_job_control_api.py` (14: Stop all leaves scheduled posts, housekeeping and
approvals alone; In line; Details; Open folder; Change refusals; chat phrases and cards; the stream).

Checks: the full backend suite, slow video tests included: **670 passed, 6 skipped** (20 min 53 s); ruff and `tsc --noEmit` clean; the installer's render check: every render OK (its hidden-console-window check is for Windows and fails on Linux, as before).


## Speed and efficiency (2026-12-12, 0.8.0, part A)

Quality first: nothing here was allowed to make a Short look or sound worse for the sake of speed.
Each new behaviour is a setting in *Settings → Clips & editing*; off (or a number) gives back 0.7.0's
way. Measured on this repository's 4 vCPU build machine, no GPU. The cloud machine was replaced twice during this
work and the replacements run at different speeds, so each comparison below was measured in one sitting on
one machine; numbers from different rows don't compare.

| What | 0.7.0 | 0.8.0 | Difference |
|---|---|---|---|
| Render time per clip: 4 clips of 45 s from a 5-minute 1280×720 29.97 fps H.264 cooking video, 9:16, each rendered twice per mode, order swapped per round (`scripts/render_benchmark.py`) | 65.2 s mean, 66.2 s median | 54.8 s mean, 53.7 s median | **16% less (mean), 19% (median): the 20–40% target is not reached.** Per clip 18%, 19%, 20% and 8% less; clip 4 is framed differently (below) |
| Framing decisions right, 13 hand-labelled shots of the same video | 12 of 13 | 13 of 13 | 0.7.0 cropped around a "face" in a cut-away of hands (104.1 s) |
| API requests per minute, Brain Chat with 20 finished job cards (Playwright, same server and data; `GET /jobs/…` 600 a minute before) | 632 in the first minute, 609 in the second (2.5 MB each) | 53 in the first (each card loaded once), 9 in the second (20 KB), none of them from a job card | 98.5% fewer in the second minute; the 9 left are the sidebar's settings and guide |
| Reading the stored analysis one clip needs, 3-hour video (median of 7) | 84 ms, 3.6 MB | 21 ms, 0.36 MB | 4× faster, a tenth of the data, for every render |
| Speech recognition on 4 cores, English 8 min / Urdu 8 min | 290.8 s / 249.8–260.6 s (4 threads) | the same: *Automatic* keeps 4 threads here | 3 threads took 379.8 s / 325.8 s (30% longer) |
| Word error rate, the same runs | 4.43% / 19.83% | 4.43% / 19.83% | unchanged (3 threads too) |

**Read each clip once** (`media/clipscan.py`, `tests/test_clipscan.py`, 16 tests): one FFmpeg decode of
the clip's stretch gives the face tracker its frames (every 7th frame of a 29.97 fps video, ~4.3 a
second, 960 px), the shot-change detector a small copy of every frame, and the cover picker its
candidates; the result is kept for the clip's other shapes and re-renders. Checked against the 0.7.0
path frame by frame:
- *Timing*: every frame read is given the exact time it is shown (checked with a video that writes its
  own frame number, at 23.976, 25, 29.97, 30, 50 and 59.94 fps, in four windows; three of the rates are
  a test). FFmpeg's `fps` filter, tried first, labelled frames about 0.12 s early.
- *Shot changes*: the same cuts as PySceneDetect on the test video. On a 1080×1920 concert video it finds
  three fewer: all three were camera pans that 0.7.0 counted as cuts, because its downscale aliased (mean
  detector score 6.58 vs 5.33); checked by eye.
- *Faces*: the same face model, tiles and threshold as 0.7.0; on the test video each face is found in at
  least 80% of the frames read, at the place 0.7.0 finds it (within 3% of the width).
- *Framing*: a face now decides a shot's framing only when it is seen at least 4 times in it (half the
  frames of a shot too short for 4) and in at least 20% of its frames. Real people were seen in 40–100% of their
  shots' frames; stray "faces" (a hand, food, the badge on a butter pack) in at most 16%, or in 3 frames
  of a 2-second shot. And a face gone for under 2 s that comes back in the same place stays the same
  person: on the cooking video 0.7.0 made "two people" of one speaker who looked away for 0.9 s, whose
  boxes then spread 1 px wider than the rule allows, and showed the whole 16:9 frame small; in another
  run of the same video the same shot came out cropped, so 0.7.0 was on a knife-edge there. The talk
  test video (two speakers) and the concert video are framed exactly as by 0.7.0.
- *Cover*: the face detector that picks the cover must now be 60% sure (was 35%): real faces scored
  0.74–0.97, text on slides, logos and badges 0.20–0.43, and at 35% a slide's text won the cover of the
  test video. This also applies when *Read each clip once* is off.
- *Fallback*: if the read fails (a damaged file), the clip is made the 0.7.0 way; a cancel stops FFmpeg
  at once and leaves no process behind (a test).
Pictures of the two modes differ only where the framing differs: SSIM 0.965 and 0.985 for clips 1 and 3;
0.920 for clip 2, whose cut-away of hands (from 104.1 s) 0.7.0 cropped around a "face" and 0.8.0 shows
whole; 0.899 for clip 4, whose speaker 0.7.0 showed as the whole frame, small (the knife-edge above), and
0.8.0 follows, which costs that clip most of its saving (73.4 s → 67.7 s). All 16 renders passed the
quality check.

**Where the rest of the time goes** (one render profiled, clip 1 with one read): the video encode is 31.4 s
of 39.4 s (80%), the one read 4.7 s, the quality check 2.9 s (its black/frozen-frame scan of the finished
clip is 2.6 s of it). The read replaced three passes that took about 10 s; what is left is mostly x264 at
the quality the settings ask for, which this work was not allowed to lower.

**Stored analysis** — a render reads only the part of the video's analysis around its clip (±5 minutes)
instead of all of it. A test caught that the first version of this query failed on every render
(`case()` with a type argument, which SQLAlchemy 2 refuses) before it shipped.

**Speech threads** (`media/cpu.py`): *Automatic* is the physical cores less one, but never fewer than
faster-whisper's own 4: on this 4-core machine 3 threads took 30% longer for the same words, so "cores less
one" alone would have slowed every 4-core PC. PCs with 6 or more cores get more threads than before;
that gain was not measured here. **Lower priority / one core free**: the media worker runs at below-normal
priority (nice 10 on Linux) and, from 6 cores, on every core but the first; the programs it starts
inherit both (tests).

**Long videos** (`media/highlights.py`): the window budget is shared per 10 minutes of video; on a 3-hour
test transcript candidates now come from every 10 minutes, the last 30 minutes too (a test); 0.7.0 scored
windows in order until its budget of 8,000 ran out, 92.2 minutes in, and the selection notes when the cap was reached. Videos short enough to score every window are
scored exactly as before (a test).

**Job cards** (`frontend/lib/jobStream.ts`, `api/routes/jobs.py`, `tests/test_job_stream.py`): one live
connection per tab (Server-Sent Events) carries every job change; a card asks the server itself only while
that connection can't get through, never stacks requests, waits longer after each failure, refreshes when
the tab is shown again and stops for good once its job has finished. The job log is read from a cursor
(`?after=`), and cards that show no log don't download it. Progress is written to the database at most once
a second or per 1% of progress (a download repeats its label with every update; that no longer counts as
news).

**Disk, data and safety**: the free space is checked before a download, an upload or preparation (about
2.5× the video; the message says how much is missing, with no folder names); the database is backed up
before an update changes it; WhisperX loads its models once per job instead of once per part; when the
original picture is kept, the sound is kept too when it is already stereo AAC at 44.1 or 48 kHz, and an
MP4 with one picture and one sound stream becomes the edit copy itself, as a second name for the file
(no second copy on disk) where the drive allows it; on Windows the media worker,
which runs yt-dlp on downloaded pages, no longer gets the master key or the database password in its
environment; error messages shown in the app never carry a traceback or a folder name (the error report
keeps them); `qwen2.5:3b` (Qwen Research licence, not for commercial use) is no longer offered or used by
default — *Qwen 3 4B* (Apache-2.0) is recommended instead.

Checks: backend suite 650 passed, 6 skipped (656 tests; one test that still expected the removed `qwen2.5:3b` was updated); frontend type check (`tsc --noEmit`) and Ruff passed. The Windows render check (`installer/windows/tests/render_check.py`, run here on Linux): every render passed (bold-pop and kinetic captions, motion, B-roll, split screen, 60 and 90 fps, square, live). Its console-window check only applies on Windows and reports "NOT hidden" on Linux, so the script exits 1 here.


## Sharper Shorts, smooth camera and the time bar (2026-12-11, 0.7.0)

Quality first: nothing here was allowed to make the picture or the words worse. Every change is a
switch in *Settings → Clips & editing*; off gives back 0.6.0's behaviour. Measured on 4 vCPU, no GPU.

| What | 0.6.0 | 0.7.0 | Difference |
|---|---|---|---|
| Picture kept in a Short (SSIM vs the original; Sintel clip, 1080p H.264) | 0.99405 | 0.99614 (keep original) / 0.99668 (+ best quality) | 35% / 44% less detail lost (1−SSIM) |
| Same, on a noisy/grainy video | 0.8925 | 0.9329 | 38% less detail lost |
| PSNR, Sintel Short | 48.4 dB | 51.0 dB | +2.6 dB |
| Preparing a 52 s 1080p H.264 video | 17.3 s | 4.2 s | 4.1× faster |
| Making the edit copy (stream copy vs encode, measured alone) | 19.3 s | 0.1 s | — |
| Edit copy + Short encode on the processor (20 s 1080×1920) | 47.0 s | 39.4 s (original kept, medium CRF 18) | 16% faster *and* sharper |
| Speaker-following pan: size of each step (px, std / max) | 1.38 / 3.77, 80% of frames standing still | 0.04 / 0.8, 0% standing still | smooth glide |
| Render time with smooth camera | 2.3 s | 2.6 s | +0.3 s |

**Keep the original picture** (`media/smart_source.py`, `tests/test_smart_source.py`, 7 tests): the
copied picture is bit-identical (framemd5); MPEG-4, 4:4:4, 1440p and variable-frame-rate videos are
re-encoded as before, each with its reason in the job log; a damaged file is caught from the
decoder's messages and re-encoded. Downloads choose H.264 when it comes in the same size.
**Smooth camera** (`media/smooth_camera.py`, `tests/test_smooth_camera.py`, 4 tests): a real render
of a slow pan over a striped picture, measured to a hundredth of a pixel per frame; a self-test at
start checks FFmpeg's frame numbering and falls back to the old crop if it is unexpected.
**Speech in batches** — measured with CLIPFORGE's own decoding options (large-v3-turbo, int8):

| Speech | One part after another | In batches |
|---|---|---|
| Urdu (FLEURS ur_pk, 8 min) | 245 s, 24.3% WER | 127 s, 35.4% WER |
| English (LibriSpeech, 8.6 min) | 98 s, 3.57% WER | 94 s, 3.30% WER |

Batches make about 45% more word mistakes on Urdu, so the switch ships **off**.
**Time bar** (`jobs/eta.py`, `tests/test_eta.py`, 6 tests): starting figures with a ±35% range, the
computer's own history taking over (±15%), the pace of the running step, renders counted per clip,
none while waiting for an approval; the jobs API carries it.
Backend suite: 586 passed, 6 skipped before the last changes; the new and touched tests pass after them. The *Windows installer* workflow on real Windows Server 2022 and 2025 ([run 48800061033](https://github.com/TAHAMEO/moey-tool/actions/runs/48800061033)) passed every check: install, start, update, uninstall, the Edge click-through, the real-platform check and the spoken-video pipeline.

## New look, Customize theme and About (2026-12-10, 0.6.0)

Only the look changed; nothing that worked before was removed. Checked on the web app packed in
`ClipForge-Setup-0.6.0.exe`: every page in the menu opens without an error; every look, mood, icon
style (10), font (3) and motion (3) applies; a picture becomes the background; choices survive a
reload and *Back to default* resets them; About shows 0.6.0 and both founders' pictures, which are
bundled with the app (they show on a fresh install with no internet), while each person's own name
and picture (*Edit profile*) stay in that browser only; no file is missing. Frontend type check and
production build pass; backend suite: 572 passed, 1 skipped. *Windows installer* workflow on real
Windows Server 2022 and 2025 ([run 48667310857](https://github.com/TAHAMEO/moey-tool/actions/runs/48667310857)):
every check passed — install, start, update, uninstall, the Edge click-through (now also *Customize
theme* and *About*), the real-platform check, the spoken-video pipeline and the account test.
YouTube refused GitHub's servers again ("confirm you're not a bot").

## Get started and What happened today (2026-12-06, 0.5.9)

Two new features; nothing that worked before was removed. The Dashboard's old *Get set up* card is
replaced by **Get started** (it showed a Docker command to Windows users and only knew whether
something was connected, not whether it worked); closing the old card on a device hides the new
guide once.

**Backend** (`backend/tests/test_guide_and_report.py`, 21 tests): a fresh install shows the five steps;
each step ticks from what really happened (a video, a Short made, an account, a test, a post);
*In progress* and *Needs you* states (a failed video, an account to reconnect, a failed test, and
reconnecting clears it); Shorts waiting for an OK; hiding is per person and saved; someone who did
everything before updating never sees it; two first requests at the same moment don't fail; the
speech-model note and the admin step; a test result is kept on the account. The report: a quiet day;
posted / failed / made with the exact headline; the same post failing twice is one line, the same
video failing the same way three times is one line, and a post that went out later is marked fixed;
days follow the viewer's time zone (including a daylight-saving day of 23 hours) and the API rejects a
bad or future date; *Needs you* order; coming up and Full automation; long reasons cut on a whole word;
Brain Chat answers "what happened today / yesterday" with short lines and a link to the full report.

The whole backend suite passes (541 passed, 6 environment-only skips). The test for two first requests
at once was added after that run; with the other guide and report tests it passes (21 passed), and it fails
(duplicate key) with the old save code.

**In a browser** (Chromium, the production build against a real database and worker, time zone
Asia/Karachi), 27 checks passed with no page errors:

- *As the database was* (3 videos that failed: no speech model can be downloaded here): Brain Chat
  shows Get started (2 of 5) with *Next: Make Shorts* and the reason; the menu shows *Get started 2 of
  5* and *What happened today*; the report lists the failures with why, what to do and **Retry**;
  ◀ opens yesterday and ▶ is off on today; **Retry** restarts the video and the guide switches to *In
  progress* at once; the Dashboard shows the guide and *Today so far* (the old card is gone);
  *Settings → Accounts → Test → Quick check* on a TikTok account (TikTok can't be reached from this
  machine) shows *Last test failed* on the account and *Needs you* with TikTok's answer in Press Test;
  Brain Chat answers "what happened today?" with a link to the report; hiding the guide removes it from
  Brain Chat and the menu at once, it stays hidden after a reload and comes back from *Get started*.
- *A busy day* (two posts, a failed Instagram post, a scheduled post, an account to reconnect): the
  guide says *You're all set*; the report shows Needs you (*Reconnect Instagram*), Didn't work (with
  *Reconnect* and *Retry*), Posted (views, the TikTok inbox note), Videos and Shorts, and Coming up —
  and it also picked up, by itself, a real failure the worker produced meanwhile (it refused to upload
  the seeded Short, which has no video file). Phone size: no sideways scrolling.
- *A brand-new install* (empty database), with the updated Edge test run in Chromium: Brain Chat shows
  *Get started 0 of 5 · Next: Add a video*; "what happened today?" answers with the link; Dashboard
  (*Today so far*), What happened today and Get started open. (Making Shorts there failed only because
  this machine can't download the speech model; the Windows run below does it.)

**On real Windows** (the *Windows installer* workflow, [run 47638996369](https://github.com/TAHAMEO/moey-tool/actions/runs/47638996369), Windows Server
2022 and 2025, all 6 jobs passed): the installed app in Microsoft Edge showed *Get started 0 of 5 done ·
Next: Add a video* on a fresh install; after a spoken video attached in Brain Chat made 2 Shorts (in about
3 minutes), Get started had ticked *Add a video* and *Make Shorts* by itself and the menu said *Get started
2 of 5*; *What happened today* listed "talk.mp4 · Added · 2 Shorts made"; Brain Chat answered "what
happened today?" with a link to /today; /dashboard (with *Today so far*), /today and /start opened with
no errors. Then *Test* on a TikTok account with a fake sign-in, against the real TikTok: the account showed
*Last test failed just now*, *Press Test* said *Needs you — The last test of TikTok said: The sign-in no
longer works. Reconnect the account (Settings → Accounts).*, and *What happened today* showed *Reconnect
TikTok* under *Needs you*. Everything from 0.5.8 passed again: the real-platform check, a Dailymotion link
made 2 Shorts in 226 s, a spoken video made 2 Shorts in 181 s without AI and 263 s with Ollama, and
install, stop, start, update and uninstall on both Windows versions. YouTube links were refused to
GitHub's servers again ("confirm you're not a bot"), so a YouTube link still needs trying on your own PC.
Not covered: a real post to your own accounts and a real graphics card.

**Found and fixed while testing:** a long error was cut in the middle of a word (now on a whole word,
with "…"); the same video failing three times showed three identical cards (now one, *failed 3 times*);
the headline said "4 videos added" when every added video had failed (now only videos still being made
count); the report said *Try again* while the video page says *Retry* (now *Retry* everywhere); Brain
Chat's answer repeated the whole technical error (now one short line each); "from 0 new videos" under
Shorts made from an older video; and the first visit asked for the guide twice at the same moment,
which could fail one of the two requests (the first save now keeps whatever the other request stored).

## Real platforms without an account, real Windows (2026-12-06, 0.5.8)

Posting a real video needs the owner's own YouTube, Instagram, Facebook, TikTok and Pinterest
accounts, and a test computer has none. So the real services were checked as far as possible without
one, and every problem found was fixed.

**New check: `installer/windows/tests/platform_check.py`** (runs on real Windows in the *Windows
installer* workflow, with the installed app's own Python and database)

1. Every address CLIPFORGE calls to post — read the account, start an upload, post or publish, upload
   status, captions, playlist, statistics, delete — is sent to the **real** platform with a fake
   sign-in. It must answer "sign-in refused" (a wrong address would answer "not found"), and CLIPFORGE
   must turn the real answer into *Reconnect the account*. Nothing can be posted with a fake sign-in.
2. *Settings → Accounts → Test* (quick check) on an account whose sign-in the platform refuses, and on
   one whose sign-in expired and has to be renewed at the platform: the result must say *Reconnect the
   account* and the account must be marked *reauth required*.
3. Then Microsoft Edge clicks *Test* on that TikTok account on the real TikTok (below).

**Bugs found and fixed**

1. **A refused sign-in still showed "Connected".** Found on the real YouTube: when a platform refused
   the saved sign-in (access removed by the owner, or a token that stopped working before it expired),
   every post failed with "reconnect the account", but Settings and the dashboard kept saying
   *Connected*. Posting, the account test and statistics now mark the account *reauth required*
   (shown in Settings, *Reconnect* on the dashboard); reconnecting or a working test clears it. A
   missing permission (403) does not mark it. One rule for all: `platforms.http.sign_in_refused`.
2. **Disconnecting a TikTok account could fail with a server error** when the TikTok sign-in app
   wasn't set up (for example removed first): the app was looked up before the "best effort" part of
   the revoke. Disconnecting now always works on the PC; telling TikTok is best effort.
3. **Statistics hid a refused sign-in.** Found on the real Facebook and Pinterest (and the same code
   for Instagram): Reel insights and Pin analytics quietly returned nothing, so every number was saved
   as "not returned by Facebook/Pinterest" and nobody was told to reconnect. A sign-in refusal (Meta
   code 190, Pinterest 401 code 2) is now reported and marks the account; other answers (no numbers
   yet, a metric not available) still mean "nothing yet".

Not a bug, now covered by a test: the real TikTok answers a refused token renewal with HTTP **200** and
the error in the body (`{"error":"invalid_client","error_description":"Client key or secret is
incorrect."}`). CLIPFORGE already treated that as a refused sign-in (no new token in the answer).

**Results on the real platforms** (from GitHub's Windows servers; [run
47615752086](https://github.com/TAHAMEO/moey-tool/actions/runs/47615752086), the source of installer
0.5.8):

| Platform | Addresses checked | Real answer to the fake sign-in | CLIPFORGE said | *Test* window |
|---|---|---|---|---|
| YouTube | 9 (Data API, upload, analytics) | 401 `authError` | Reconnect | refused and expired (Google's token server: 401) → *reauth required* |
| Instagram | 7 | 400, code 190 "Invalid OAuth access token" | Reconnect | refused → *reauth required* |
| Facebook | 7 | 400, code 190 | Reconnect (deleting the test upload: best effort, as designed) | refused → *reauth required* |
| TikTok | 6 (draft and direct post) | 401 `access_token_invalid` | Reconnect | refused, and expired (token server: 200 with `invalid_client`) → *reauth required* |
| Pinterest | 5 | 401, code 2 "Authentication failed." | Reconnect | refused and expired (token server: 401) → *reauth required* |

No address answered "not found": every address CLIPFORGE uses exists on the real platforms.

**Microsoft Edge on real Windows** (new steps in `installer/windows/tests/ui_check.cjs`, all passed):
*Like* on a clip and *Great start* (saved); *Learning Center → What you like* counts it; *Settings*
shows "Now used — making Shorts: Processor (x264) · speech to text: Processor"; and *Settings →
Accounts → Test → Quick check* on the TikTok account with the fake sign-in: the real TikTok refused it,
the window said "Not working: The sign-in no longer works. Reconnect the account", showed the
*Reconnect* button, and the account then showed *reauth required*. The earlier steps (a video attached
in Brain Chat made 2 Shorts, Force publish, every page) passed as before.

**Checks**

- New tests: `test_publishing.py::test_a_refused_sign_in_marks_the_account_for_reconnecting` (YouTube's
  real 401 answer), `test_account_test.py` (a refused sign-in is marked and a working test clears it; a
  missing permission is not marked), `test_social_platforms.py` (statistics with the real Facebook,
  Instagram and Pinterest answers; the analytics job marks the account; TikTok's 200-with-error
  renewal; disconnecting TikTok without its sign-in app).
- Full backend suite on the final code: **521 passed, 0 failed, 6 skipped** (the same
  environment-only skips).
- Locally in Chromium before the Windows run: the new Edge steps (against a local copy of TikTok's
  documented API) and the YouTube part of the platform check against the real YouTube.
- *Windows installer* workflow: [run 47613345330](https://github.com/TAHAMEO/moey-tool/actions/runs/47613345330)
  found the statistics problem (and a crash of the new check itself on the Windows console);
  [run 47614602753](https://github.com/TAHAMEO/moey-tool/actions/runs/47614602753) showed TikTok's
  200 answer; [run 47615752086](https://github.com/TAHAMEO/moey-tool/actions/runs/47615752086) on
  the final code: every job passed (the real-platform check, Edge, the spoken video with and without AI, and
  install, run, stop, start, update and uninstall on Windows Server 2022 and 2025).
  - A real Dailymotion link made 2 Shorts in 186 s; the spoken video made 2 Shorts in 181 s without
    AI and in 274 s with Ollama (3 AI calls, all answered, average 35 s). YouTube links were refused
    by YouTube on GitHub's servers again (bot check), reported as a warning.

Not covered: a real video posted to a real account (needs your accounts — please try *Test → Test
upload* on each of yours), and a real graphics card.


## Clip ratings, faster Shorts, account tests (2026-12-05, 0.5.7)

Three new features. Nothing that worked before was removed; each new part can be switched off or is
only used when asked for.

**1. 👍 / 👎 on clips, and CLIPFORGE learns from them** (`learning/taste.py`, `PUT /clips/{id}/rating`,
`GET /learning/taste`, migration `0011_clip_rating`)

- Each clip on a video's page has *Like* / *Not for me* and optional reasons (*Great start*, *Weak
  start*, *Too long*, *Not my topic*…). The server checks a reason matches the rating.
- When new clips are picked: a score that liked clips clearly have more of than disliked ones (at least
  3 of each, a mean difference of 0.08 or more) is weighted up to 1.5× (down to 0.67×); a reason given
  twice nudges its score by 1.15×; the median length of liked clips becomes the preferred length
  (10% shorter / longer per net "too long" / "too short"); recent liked clips' words count as interests;
  "not my topic" clips' words lower the relevance of similar moments. A strategy test's own length is
  kept; clip boundaries and quality checks are unchanged.
- *Learning Center → Insights → What you like* explains it in plain sentences; *Settings → Clips &
  editing → Learn from my 👍 / 👎* turns it off.
- Tests: `test_clip_ratings.py` (10). The migration was also run on an existing database with data.

**2. Faster Shorts** (`media/hardware.py`, `render.py`, `ffmpeg_tools.make_mezzanine`, `transcription.py`)

- Shorts and the edit copy are encoded on an NVIDIA (NVENC), Intel (Quick Sync) or AMD (AMF) card
  only after a real 1-second test encode with the render's own settings works. If a render fails on the
  card, it is redone on the processor at once (the card is blamed — and not used again until restart —
  only if the processor redo works; cancelling is never redone).
- Speech-to-text runs on an NVIDIA card (CUDA, `int8_float16`) only after a one-time test **in a
  separate process** (load the model on the card, recognise one second): a missing NVIDIA library such
  as cuDNN can end a process instead of raising an error, and that must not take a worker down. Any
  failure later moves speech to the processor and redoes the same piece.
- Without a working card: the x264 `faster` preset for Shorts instead of `medium`. Measured here on a
  20-second 1080×1920 30 fps clip with motion, detail and light grain (CRF 20, 2 runs each, 4 cores):
  `medium` 16.7 s and 16.8 s, `faster` 14.1 s and 14.4 s — **about 15% less encoding time**; SSIM
  0.9619 vs 0.9614; the file is 3% larger. (On a heavily grainy clip, which is not typical, `faster`
  took about half the time; the earlier commit message's "about 23%" is replaced by these numbers.)
  Only the encoding step gets faster; framing, captions and sound take as long as before.
- *Settings → Clips & editing → Use the graphics card* (on) shows what is used now; `GET
  /settings/hardware`; the diagnostics and error report include it; each Short records its encoder.
- Tests: `test_hardware.py` (14), including a real render and a real edit copy where the card "passes"
  its test but fails in the real encode (FFmpeg can't load the driver here): the Short and the edit copy
  are still made, on the processor.

**3. Test a connected account** (`publishing/account_test.py`, `POST /connections/{id}/test`, job
`account.test`)

- *Settings → Accounts → Test*: **Quick check** (the sign-in works and posting is allowed; nothing
  uploaded; 1 YouTube quota unit) or **Test upload** (a 6-second test video sent like a Short, never
  posted: YouTube private then deleted — refused below ~1,650 quota units, Studio link if it can't be
  deleted; Instagram processed, never published; Facebook Reel never finished, then deleted; Pinterest
  media without a Pin; TikTok inbox draft only the owner sees).
- Every problem is explained with what to do (reconnect, limits, missing permission, professional
  Instagram account, Pinterest board, a channel's own upload limit). A lost sign-in marks the account
  *reauth required*; a working test clears it.
- Tests: `test_account_test.py` (15 contract tests against the local fakes of the platforms'
  documented APIs — they check that nothing is published on any platform).

**Checks**

- Full backend suite on the final code: **514 passed, 0 failed, 6 skipped** (the same
  environment-only skips).
- `npm run typecheck` and `npm run build`: pass.
- In Chromium on the built app (local API, worker and the test suite's fake TikTok server): clicking
  *Like* and *Great start* saved the rating through the API; *What you like* showed what was learned;
  the graphics-card switch showed "Processor (x264)" and "Processor"; the account *Test* window ran a
  quick check and a test upload to the end (5 steps ✓, "nothing was posted", the inbox-draft note). No
  page errors or server errors.

**Results on real Windows** (*Windows installer* workflow, Windows Server 2022 and 2025). Every job
passed in both runs:

- [Run 47579348752](https://github.com/TAHAMEO/moey-tool/actions/runs/47579348752): ratings and faster
  Shorts.
- [Run 47582616556](https://github.com/TAHAMEO/moey-tool/actions/runs/47582616556): the final code, the
  same source as the 0.5.7 installer:
  - Graphics card check: the bundled FFmpeg 6.0 has all three card encoders and accepts the render's
    settings for them. GitHub's servers have no graphics card, so each test encode failed for the
    expected reason (`h264_nvenc`: "Cannot load nvcuda.dll"; `h264_qsv`: "Error creating a MFX session";
    `h264_amf`: "DLL amfrt64.dll failed to open"), CLIPFORGE logged "encoding on the processor", and
    *Settings* reported "Shorts on Processor (x264); speech on Processor (no NVIDIA card found)".
  - Every render check passed on the processor (two caption styles, motion, B-roll, split screen, 60
    and 90 fps, a square source), each Short recording "Processor (x264)" as its encoder.
  - The new database step (`0010 -> 0011`, clip ratings) ran during the install, and running setup
    again over the installed app (the update check) kept the data. (Updating a database that
    already holds videos and clips was checked here.)
  - Edge: every step passed, with no console errors and no server errors (a video attached in Brain
    Chat made 2 Shorts; Force publish; every page opens; the four connect buttons are there). This
    click-through does not yet click the new *Like*, *Test* or graphics-card buttons; those were checked
    in Chromium here (above).
  - YouTube: all 3 links refused GitHub's server ("Sign in to confirm you're not a bot"), reported as a
    warning, as before.
  - Dailymotion link (x5kesuj): downloaded in 2 s, prepared in 11 s, transcribed in 68 s, clips found
    in 8 s, rendered in 39 s and 46 s — **2 Shorts in 185 s**, both passed the quality checks.
  - The spoken video without AI: 2 Shorts in 176 s. With Ollama and qwen2.5:3b: 3 AI calls, all
    answered (average 32 s, no timeouts), 2 Shorts in 264 s.
  - Setup checks (silent install, run, stop, start, update, uninstall) passed on Windows Server 2022
    and 2025.
  - Times on these shared servers change a lot from run to run (the Dailymotion speech step alone
    took 49 s in the 0.5.6 run and 68 s in this one), so they cannot show the ~15% encoding
    speed-up; that was measured here on the encoding step alone (above).

Not covered: a real graphics card (GitHub's Windows servers have none; the card is used only after it
passes a real test encode, and a failure falls back to the processor, which is tested), real test
uploads to YouTube, Instagram, TikTok, Facebook and Pinterest (needs your accounts; the account tests
were checked against local copies of each platform's documented API), and a YouTube link on a home PC.


## New look, real Windows in Microsoft Edge (2026-12-05, 0.5.6)

A new design for the whole web app. Every page, button, label and feature works as before (the Edge
click-through test finds them by the same names); only the look changed. Four small problems found
while checking it were fixed, plus one server problem found while testing.

**What changed** (`frontend/`)

- Colours and shapes (`app/globals.css`): an indigo → violet → magenta brand gradient for the main
  buttons, switches, progress bars, the logo and the app icon; a soft colour wash behind the pages;
  new light and dark colours; softer shadows.
- App frame (`app/(app)/layout.tsx`): a dark "ink" sidebar in light and dark mode, with the pages in
  two groups, *Studio* and *AI & setup* (same pages, same order); a gradient marker on the open page; a
  card with your initials, the theme switch, *Sign out* and *About CLIPFORGE*. On a phone: a see-through
  top bar with the logo and a menu that slides in.
- Brain Chat: a new welcome (a glowing logo, a gradient title, suggestion cards with icons), gradient
  chat bubbles, and a floating message box.
- Shared parts (`components/ui.tsx`, `status.tsx`, `toast.tsx`): larger page titles with an accent bar,
  rounder fields with a soft focus ring, drop-downs with a matching arrow, tabs with count pills, stat
  cards with icon tiles, a blurred backdrop behind pop-ups, messages with icon chips, and video cards
  with a colour placeholder that lift on hover.
- Sign-in and set-up pages (`components/AuthCard.tsx`): a split layout with a short CLIPFORGE intro on
  large screens.

**Fixed along the way**

1. A focused text field showed two outlines (a page-wide focus outline drawn on top of the field's
   own focus style; the message box in Brain Chat showed a box inside a box). Now one ring.
2. On a phone, a new chat opened scrolled to the bottom, so the welcome title was cut off. An empty
   chat now opens at the top.
3. Settings on a phone: the section menu slid under the top bar when you scrolled. It now stays
   visible under it.
4. Small grey text (hints, times) was hard to read: about 3.4:1 against white in light mode and 4.1:1 in
   dark mode (4.5:1 is the usual minimum). Now 4.5:1 or more on the page and on cards in both modes.
5. Server: rarely, a request that the web app passes on to the API came back as "500" ("Failed to proxy
   … ECONNRESET" in the web server's log) although the API answered every request it got. Seen once in
   a local click-through. The web server (Node.js) keeps connections to the API for 5 seconds when
   idle, and the API (uvicorn) also closed idle connections after 5 seconds; when both happened at the
   same moment, a request went out on a connection the API was closing. The API now keeps idle
   connections for 75 seconds, so the web server always closes them first (`clipforge api`, which the
   Windows app, Docker and systemd all use). Checked on a real connection left idle for 10 seconds: the
   old setting closed it, the new one answered the next request. This race could not be made to
   happen on purpose (230 requests sent 5 seconds apart all passed), so the check is on the cause.

**Checks**

- `npm run typecheck` and `npm run build`: pass.
- Screenshots in Chromium 158 of 10 pages in light mode and 6 in dark mode at 1440×900, and 6 pages at
  iPhone 13 size; also the phone menu, a pop-up (*Force publish now?*), keyboard focus, and the sign-in
  page on desktop and phone in both modes. No page errors, console errors, server errors or sideways
  scrolling; the pop-up is on top of everything else.
- Contrast: white text on the gradient 4.7:1 to 6.1:1; sidebar text 5.7:1 or more; small grey text 4.5:1
  or more (light) and 4.8:1 or more (dark) on the page and on cards.
- The Edge click-through (`installer/windows/tests/ui_check.cjs`) run locally in Chromium on the final
  build: every check passed except the video step, which needs the background worker that this test
  machine does not run (the Windows run below makes the Shorts).
- New test: `test_reliability.py::test_api_keeps_idle_connections_longer_than_the_web_server`.
- Full backend suite on the final code: **475 passed, 0 failed, 6 skipped** (the same environment-only
  skips).

**Results on real Windows** (*Windows installer* workflow, Windows Server 2022 and 2025). Every job
passed in all three runs:

- [Run 47538458751](https://github.com/TAHAMEO/moey-tool/actions/runs/47538458751): the new look.
- [Run 47539110923](https://github.com/TAHAMEO/moey-tool/actions/runs/47539110923): the readable grey
  text and the 0.5.6 installer.
- [Run 47540063710](https://github.com/TAHAMEO/moey-tool/actions/runs/47540063710): the final code, the
  same source as the 0.5.6 installer:
  - Edge 158 with the new look: every step passed, with no console errors and no server errors. Brain
    Chat opened with no sign-in; a video attached in Brain Chat made 2 Shorts; the video page showed the
    clips and the Force publish bar; *Force publish selected* asked first, then said "Nothing was
    started. 2 skipped: Connect your YouTube channel in Settings → Connections first."; My Videos'
    *Force publish* button and select mode worked; "turn off force publish" switched it off; every page
    opened; the Instagram, Facebook, TikTok and Pinterest connect buttons were in Settings.
  - YouTube: all 3 links refused GitHub's server ("Sign in to confirm you're not a bot"), reported as a
    warning.
  - Dailymotion link (x5kesuj): downloaded in 2 s, prepared in 9 s, transcribed in 49 s, clips found
    in 6 s, rendered in 41 s and 35 s — **2 Shorts in 155 s**, both passed the quality checks.
  - The spoken video without AI: 2 Shorts in 186 s. With Ollama and qwen2.5:3b: 3 AI calls, all
    answered (average 34 s, no timeouts), 2 Shorts in 274 s.
  - Setup checks (silent install, run, stop, start, update, uninstall) passed on Windows Server 2022
    and 2025.

Not covered: a YouTube link on a home PC (YouTube refuses GitHub's servers; please try one on your own
PC), and real posting to YouTube, Instagram, TikTok, Facebook and Pinterest (needs your accounts).


## Bug check, real Windows in Microsoft Edge, real video links (2026-12-05, 0.5.5)

Full backend suite on the final code: **474 passed, 0 failed, 6 skipped** (the same environment-only
skips). New tests:

| File | Tests | What |
|---|---|---|
| `test_ffmpeg_pipes.py` | 4 (new) | a stand-in ffmpeg prints 300 KB of decode errors, far more than a pipe holds: with and without progress, `ffmpeg.run` finishes and keeps the last lines for the error message (both hang without the fix); an ffmpeg that freezes is stopped with a message to press Retry; Cancel works while ffmpeg prints nothing |
| `test_force_publish.py` | 11 (new) | 9 wordings: "publish clip 2 but don't force it" and "no need to force it" are a normal publish; "is force publish on?" and "did you turn force publish off?" are questions; "can you turn on force publish?", "switch force publish off" and "disable force publishing" only change the setting; "force publish clip 2 and turn off the music" forces clip 2 and switches nothing off. In a chat, "force publish all clips" forces the latest video's clips only. With no account connected, Force publish starts nothing and says "Connect your YouTube channel in Settings → Connections first."; once the channel is connected, the same press starts it |
| `test_jobs_runtime.py` | 1 (new) | a step's own message ("No speech model is installed. Check the internet connection and press Retry.") is shown as written, without "RetryableError:" in front; an unexpected crash still names its kind ("KeyError: 'missing'") |
| `test_social_platforms.py` | 2 (new) | the shared sign-in page is offered only while it answers (a page that is there: offered; a 404 or nothing answering: not offered); a video downloaded from a Dailymotion link gets its real title in place of the stand-in "Dailymotion video x5kesuj", and a blank title keeps the stand-in |

**Code review** (6 findings, all fixed, each with a test above):

1. "publish clip 2 but don't force it" still forced the post: Brain Chat looked for the words "force publish" again after the parser had said no.
2. "force publish clip 2 and turn off the music" switched Force publish off, and so did a question such as "did you turn force publish off?". Now only an on/off about Force publish itself changes it, and questions change nothing.
3. "no need to force it" was read as an order to force.
4. "force publish all clips" forced the clips of every video, not of the latest video.
5. Set-up offered the shared sign-in page while it was not online (it isn't until GitHub Pages is switched on), so the sign-in ended on a 404. CLIPFORGE now opens the page first (again every 10 minutes while it is down, every hour while it is up) and otherwise asks for your own https address; `CLIPFORGE_SHARED_RELAY_CHECK=false` skips the check.
6. Editors saw Force publish buttons (My Videos, Schedule *Now*, the video page) that the server refused with 403. They now show for admins, and for editors once an admin has switched Force publish on.

**The installed app in real Microsoft Edge** (new step in the `windows-real` job,
`installer/windows/tests/ui_check.cjs`): the setup.exe is installed on Windows Server 2022 and the app
is clicked through in Edge the way the owner uses it. Brain Chat opens with no sign-in; a spoken video
is attached and Brain Chat is asked for "2 vertical shorts"; the Shorts are made; the video page shows
the clips; *Force publish selected* asks first and then says what happened; My Videos' *Force
publish* button selects videos; Brain Chat "turn off force publish" switches it off; and every page
opens (Dashboard, Schedule, Autopilot, Connections, Skills, Learning, Settings with About). A page
crash, a server error (5xx), a *please sign in* (401) or a failed check fails the test; console
errors and missing files are listed. Nothing is ever posted.

**Real video links** (new steps in `windows-real`, `pipeline_check.py --url`): a real link is pasted
in Brain Chat and must end in rendered Shorts. YouTube refuses GitHub's servers ("Sign in to confirm
you're not a bot") for every video tried, so the test reports that as a warning and goes on; then
Dailymotion and Vimeo links are tried in turn until one works.

**Found and fixed on real Windows:**

- **Force publish with no account connected** said "Force publishing 2 videos." and the posts then
  failed. Now nothing starts and it says "Nothing was started. 2 skipped: Connect your YouTube channel
  in Settings → Connections first." (before: [run 47477348969](https://github.com/TAHAMEO/moey-tool/actions/runs/47477348969);
  after: [run 47477896250](https://github.com/TAHAMEO/moey-tool/actions/runs/47477896250)).
- **A downloaded video stopped at *Preparing media* (19%) for 40 minutes**
  ([run 47478822872](https://github.com/TAHAMEO/moey-tool/actions/runs/47478822872)). ffmpeg wrote its
  decode errors to a pipe that CLIPFORGE read only at the end. The pipe filled up (about 4 KB on
  Windows), so ffmpeg waited to write and CLIPFORGE waited for ffmpeg, for ever. Any step that runs
  ffmpeg could hang this way, rendering included. Now ffmpeg's messages are read while it runs, and an
  ffmpeg that makes no progress for 10 minutes is stopped with a message to press Retry
  (`vendor/autoclip/ffmpeg.py`). Every other place that starts a program was checked: its output is
  read or goes to a file.
- **The video kept the stand-in name "Dailymotion video x5kesuj"**: the real title is now used once
  the video is downloaded (`handlers/video_workflow.py`).
- **"RetryableError:" at the start of messages** shown to the owner: messages are now shown as written
  (`jobs/worker.py`).
- **No icon in the browser tab** (`/favicon.ico` 404 in Edge's console): the CLIPFORGE mark is now the
  tab icon (`frontend/app/icon.svg`).

**Results on real Windows:**

- [Run 47483558549](https://github.com/TAHAMEO/moey-tool/actions/runs/47483558549) (the ffmpeg fix),
  every job passed:
  - Edge: every step passed, no console errors.
  - Dailymotion link (x5kesuj): downloaded in 2 s, prepared in 8 s, transcribed in 47 s, clips found
    in 6 s, rendered in 42 s and 34 s — **2 Shorts in 155 s**, both passed the quality checks.
  - The spoken video without AI: 2 Shorts in 181 s. With Ollama and qwen2.5:3b, connected by itself:
    3 AI calls, all answered (average 25 s, no timeouts), 2 Shorts in 243 s.
  - Setup checks (silent install, no sign-in, renders, live stream, update, uninstall) passed on
    Windows Server 2022 and 2025.
- [Run 47484510248](https://github.com/TAHAMEO/moey-tool/actions/runs/47484510248) (the final code,
  the same source as the 0.5.5 installer), every job passed:
  - Edge 158: every step passed, no console errors. Force publish with nothing connected said
    "Nothing was started. 2 skipped: Connect your YouTube channel in Settings → Connections first."
  - YouTube: all 3 links refused GitHub's server ("Sign in to confirm you're not a bot"), reported as a
    warning.
  - Dailymotion link (x5kesuj): downloaded in 2 s, prepared in 10 s, transcribed in 69 s, clips found
    in 9 s, rendered in 47 s and 53 s — **2 Shorts in 206 s**, both passed the quality checks. The
    project took the video's real title ("Office Christmas Party Review …") in place of "Dailymotion
    video x5kesuj".
  - The spoken video without AI: 2 Shorts in 115 s. With Ollama and qwen2.5:3b, connected by itself:
    3 AI calls, all answered (average 14 s, no timeouts), 2 Shorts in 153 s.
  - Setup checks passed on Windows Server 2022 and 2025.

Not covered: a YouTube link on a home PC (YouTube refuses GitHub's servers; please try one on your own
PC), and real posting to YouTube, Instagram, TikTok, Facebook and Pinterest (needs your accounts).


## Force publish everywhere, easier sign-in, About, real Windows video test (2026-12-04, 0.5.4)

Full backend suite on the final code: **456 passed, 0 failed, 6 skipped** (the same environment-only
skips). New and changed tests:

| File | Tests | What |
|---|---|---|
| `test_force_publish.py` | 8 (2 new) | whole videos from My Videos (`project_ids`): every clip goes out, and pressing the button switches Force publish on (admins only; an editor gets 403); Brain Chat "force publish all my videos" switches it on and publishes; "turn force publish off" / "switch force publish on" change the setting without an AI model; "turn on force publish" and "what is force publish?" are not orders to publish |
| `test_assistant.py` | 1 new | with nothing connected and an Ollama with a model running, an ordinary AI job (not Brain Chat) connects it by itself and uses it; with auto-connect off, nothing is connected (fails without the fix) |
| `test_commit_before_answer.py` | 2 (new) | at the moment the answer to *create the owner* starts, the user and the session are already saved (seen from another database connection), so the cookie works on the very next request; no route uses the old late-commit form (both fail without the fix) |
| `test_about.py` | 2 (new) | `GET /api/about` gives the version and the creators Abdul Ahad and Taha Amin; it needs a sign-in |
| `test_connect.py`, `test_social_platforms.py` | changed | Instagram, TikTok, Facebook and Pinterest use the shared sign-in page by default on `http://localhost`; `CLIPFORGE_SHARED_RELAY_URL=off` refuses as before; an `https://` address returns straight to CLIPFORGE |

**A real spoken video on real Windows** (new `windows-pipeline` job in the *Windows installer*
workflow, `installer/windows/tests/pipeline_check.py`): the setup.exe is installed silently **with the
speech model** on Windows Server 2022, Windows' own voice reads a script into a video, and the video
goes through the app the way the owner uses it — uploaded in pieces, Brain Chat asked for Shorts, then
prepare, transcribe (real faster-whisper model), find the clips and render — once without any AI
service and once with Ollama and a small local model (qwen2.5:3b). The script prints every step,
every error a step had and, if anything fails, the failed job's events.

**Found and fixed on real Windows:** with Ollama running and a model pulled, the first run made and
rendered the Shorts but **without the AI** ("AI used: none"): only Brain Chat connected a running
Ollama by itself, so clip choice, titles and chapters never used it until it was connected by hand
in AI Connections. The model hub now connects it for every AI job (`providers/hub.py`).

**Found and fixed on real Windows (2):** the next run signed in (new session and cookie) and its very
next request was refused with *Please sign in*. FastAPI runs a dependency's clean-up — here the
database commit — only **after the answer has been sent**, so a quick next request could miss what the
previous one saved: a new session, an uploaded video, a new conversation. It also meant a failed commit
could follow an answer that already said OK. Every route now commits before it answers
(`Depends(get_db, scope="function")`).

**Result** ([run 47452363827](https://github.com/TAHAMEO/moey-tool/actions/runs/47452363827), every job
passed). Without AI: the 87 MB spoken video was uploaded, transcribed (43 s), analysed (7 s) and both
clips were rendered (about 50 s each) — 181 s in all, both clips passed the quality checks. With
Ollama started while CLIPFORGE was running (no restart, nothing clicked): before the video, CLIPFORGE
saw Ollama running with qwen2.5:3b but not connected; the video's first AI job connected it, and the
small model re-ranked the clips (46.8 s) and wrote the titles and captions (59.7 s and 19.8 s, for
example *The Myth of Motivation*) — 2 clips rendered in 298 s, 3 AI calls, no timeouts. The setup
checks (silent install, no sign-in, renders, live stream, update, uninstall) passed on Windows Server
2022 and 2025 in the same run. Earlier runs of this test found the two defects above
([47432187340](https://github.com/TAHAMEO/moey-tool/actions/runs/47432187340),
[47438741386](https://github.com/TAHAMEO/moey-tool/actions/runs/47438741386)); one lost its connection
while downloading Ollama, so the download now retries and resumes.

The new screens (My Videos selection, the video page switch, Schedule *Now*, the Dashboard switch, the
sign-in set-up with the shared address, Settings → About) were built (`next build`) and rendered in
Chromium against sample data at desktop and phone width: no console errors, no sideways scrolling.
Not run here: a real Instagram/TikTok/Facebook/Pinterest sign-in (needs a registered app and a person
at the consent screen) and the published sign-in page itself (needs GitHub Pages switched on).

## Force publish, quota saver, error report, fast local AI (2026-12-03, 0.5.3)

Full backend suite: **449 passed, 0 failed, 6 skipped** (the same environment-only skips). New tests:

| File | Tests | What |
|---|---|---|
| `test_force_publish.py` | 6 | switch off → refused, *Drafts only* → refused, nothing chosen → refused; a forced video skips CLIPFORGE's daily limit and runs before a normal post asked for earlier (priority 5, 10 tries); re-forcing skips the published one; YouTube "quota exceeded" → waits until 00:10 Pacific, the page shows what it waits for, then it posts by itself; YouTube channel upload limit → waits about 4 hours; emergency stop ends force; clips that failed the quality checks are not forced |
| `test_quota_saver.py` | 4 | what used the quota (per operation), how many Shorts still fit, warning when the Shorts waiting today don't fit, YouTube's own "quota exceeded" trusted over CLIPFORGE's count, a raised daily quota, trend searches stop early to keep room for waiting uploads |
| `test_error_report.py` | 3 | private values removed from settings, the zip holds the report, checks, failed jobs, settings and the end of each log with no keys/tokens, admin only |
| `test_fast_local_ai.py` | 4 | picking the small model, easy jobs (titles, tags, chapter names, understanding a message) use it without thinking while clip choice keeps the big model, the switch, the status shows the model |

Also fixed while testing: a publish job that had to wait (quota, daily limit) was not re-queued with
its wait time because its de-duplication key matched the job still running, so it was retried only by
the 5-minute check. It now gets its own key and waits until the right time.

The video page (tick clips, *Force publish selected*, confirm box, waiting banner), the dashboard quota
warning and Settings → Publishing were built (`next build`) and rendered in Chromium against sample
data at desktop and phone width: no console errors, no sideways scrolling. Not run here: real YouTube
uploads and a real small model in Ollama (the tests use local fakes of their documented APIs).

## Trending videos as a Full automation source (2026-11-29, 0.5.1)

Full backend suite: **430 passed, 0 failed, 6 skipped** (the same environment-only skips). The last two
small changes (skip age-restricted videos; the owner's own channel in the trending chart counts as
theirs) came after that run started; they touch only `clipforge/automation`, which only
`test_automation.py` imports, and that file passes on the final code (**15 passed**, 5 new):

| Test | What |
|---|---|
| `test_trending_videos_and_shorts_are_used_credited_and_wait_for_your_ok` | a run with the trending chart and the week's most viewed Shorts (one `search.list` with `videoDuration=short`, "pricing #shorts"): music, under-a-minute and age-restricted videos skipped with notes; #shorts/#viral not topics; another creator's video credited, asked to publish but never by itself and never `rights_cleared`; a creator who allows clipping posting by itself with both switches on; no reuse in the next run |
| `test_other_creators_videos_need_public_downloads` | with *Download public videos* off, other creators' videos are not picked and the run says why |
| `test_without_a_niche_the_hottest_trending_videos_win` | ranking by views per hour without a niche; Creative Commons kept as `cc_by`; length and age-restriction filters; the owner's own trending video counted as theirs |
| `test_gate_always_holds_shorts_made_from_other_creators_trending_videos` | the publish gate holds them even with auto-publish everywhere and an access check that looks like the owner's file |
| `test_shorts_waiting_for_your_ok_are_listed_and_approved_in_one_click` | the page's *Waiting for your OK* list (job, credit, reasons) and approving through `POST /jobs/{id}/approve` |

The Full automation page was built (`next build`) and rendered in Chromium against sample data at
desktop and phone width (no console errors, no sideways scrolling on a phone). Not run here: real
trending data (needs the owner's YouTube API key) and real downloads/posting.

## Owner feedback round (2026-11-29)

Full backend suite: **424 passed, 0 failed, 6 skipped** (the same environment-only skips: no speech
model can be downloaded here, PostgreSQL refuses to run as root for one test). The relay-page test
added afterwards passes in a run of its file (25 passed). New tests:

| File | Tests | What |
|---|---|---|
| `test_shorts_quality.py` | 19 | cuts checked on a synthetic waveform, short-piece tidying, punch-in rules, steady eased framing, square framing (rendered and checked for the blurred bands), 60/90 fps renders + QC + 60 fps upload copy, motion interpolation, 50 fps edit copy, hidden console windows (stand-in `Popen`) |
| `test_local_ai_agent.py` | 12 | thinking with its own budget and the retry without it, local time limit, activity list, settings catalog, full-access changes with undo, always-ask list, routing of settings requests, extra settings round, no-model fallback |
| `test_skills.py` | 8 | library, picking, budget and counting, owner changes, API, AI-drafted skill, skills in the title prompt, skill saved from Brain Chat |
| `test_social_platforms.py` | 25 | TikTok/Facebook/Pinterest sign-in (contract, local fake), TikTok inbox drafts and direct posts, privacy/duration refusals, posting limits, token refresh, Facebook Page Reels, Pinterest Pins, copy per platform, 9 new download sites, TikTok numbers for learning, relay page download |
| `test_automation.py` | 10 | topics, trend scan with quota reserve, own videos preferred, licence check and credit, a full run, run timing, different Shorts per account, per-account daily limits, learning, always-ask |

Measured on the fixes (old code → new): zoom effect frame-to-frame acceleration 0.92 → 0.27 px and
now centred on the focus point (it zoomed towards the top-left corner); auto-framing movement in the
opening second 81 → 0 px, peak acceleration 1,040 → 410 px/s²; vertical 1080×1920 edit copy 608×1080
→ 1080×1920. The relay page was checked in Chromium (forwards a TikTok sign-in to the local callback,
refuses anything else, no CSP errors). Not run here: real TikTok/Facebook/Pinterest posting, real
trends (needs the owner's API key/accounts), real Qwen 3.5 thinking on a laptop CPU.

## CLIPFORGE 2.0, Stage 3 (2026-11-28)

Full backend suite: **347 passed, 0 failed, 6 skipped** (same environment skips). New: visual
editing (12 — incl. a dot-tracking jitter measurement of the eased zoom, a split-screen render checked
with the face detector on each half, a B-roll render checked by frame colour), captions (10 — incl.
libass renders of the new presets) and an end-to-end run with motion, pacing and library B-roll
switched on in Settings. Details: [plans/CLIPFORGE_2_IMPLEMENTATION_REPORT.md](plans/CLIPFORGE_2_IMPLEMENTATION_REPORT.md).

## CLIPFORGE 2.0, Stages 1–2 (2026-11-28)

Full backend suite: **322 passed, 0 failed, 6 skipped** (all skips: no speech model can be downloaded
in the build environment, or PostgreSQL refuses to run as root). New: speech upgrade (24 tests),
local LLM integration (9, contract), AI second look v2 (5, contract), editorial intelligence (10; two more
added afterwards pass in the follow-up run of the affected files, 104 passed) and
one end-to-end run — chat link → Perfect 30 clips rendered with real FFmpeg, YAMNet and MediaPipe;
speech recognition replaced by a labelled reference-script stand-in. Real faster-whisper
`large-v3-turbo` and Qwen 3.5 9B / 2.5 7B were **not** run (Hugging Face and the Ollama registry were
unreachable). Details: [plans/CLIPFORGE_2_IMPLEMENTATION_REPORT.md](plans/CLIPFORGE_2_IMPLEMENTATION_REPORT.md).

## How to read this report

| Status | Meaning |
|---|---|
| **PASS** | Exercised with real software end to end — no mocks or fakes — in the automated suite or in a recorded run described below |
| **CONTRACT** | CLIPFORGE's side is implemented against the official API documentation and verified against a local fake of that API. The real service could not be used here. **This is not a pass of the real integration.** |
| **BLOCKED** | Could not be verified: credentials were not supplied, the host is unreachable from the build environment, or a download was not possible. Requirements to unblock are listed at the end |

Nothing in this report was produced with mocked success or invented metrics. Fakes are used only
where marked CONTRACT, and they reproduce documented request/response shapes and error codes.

## Automated test suite

**198 tests, all passing.** Full run on 2026-11-21 (`pytest -m "slow or not slow"`): 197 passed, 0 failed
in 12 min 59 s on 4 vCPU; the chat folder test added afterwards passed with its file and the Brain
Chat and scheduling suites (65 passed). 6 tests are marked `slow` (real media, real live stream,
full speech-model install); the rest run in about 4 minutes.

| File | Tests | What it covers |
|---|---|---|
| `test_analytics_learning.py` | 6 | analytics collection (real metrics only), comparison statistics, learning loop with experiments and versioned strategies |
| `test_auth_api.py` | 8 | first-run setup, sessions, CSRF, lockout, roles, cookie flags, security headers, audit log, forged forwarded headers |
| `test_batches.py` | 11 | folder batches: recipe, path safety (incl. symlinks), watched folders (stable files, duplicates, moving to Processed, changed files), browser uploads, pause/resume/cancel, posting slots, auto-publish vs draft-only, chat command |
| `test_brain_chat.py` | 19 | Brain Chat intents and actions, memory survives restart, knowledge reuse/consensus/disputes, controls, uploads |
| `test_connect.py` | 7 | one-click connect (CONTRACT): app sources and precedence, encrypted storage, credential check, Desktop-app loopback sign-in, Instagram relay, strict loopback origins, refresh with the issuing app |
| `test_jobs_runtime.py` | 7 | durable jobs: LangGraph checkpoints, child jobs, approvals, retries, stale leases, dedupe, pause, cancel |
| `test_library.py` | 2 | media library rights gate, type checks, master files |
| `test_live.py` | 2 | **real** SRT live stream: authentication, disconnect/reconnect, live transcription, replay, retention |
| `test_memory_env.py` | 1 | permanent memory without a writable home directory (containers) |
| `test_memory_refine.py` | 4 | instant remember with background LLM refinement |
| `test_metadata.py` | 2 | title/description sanitising |
| `test_model_hub.py` | 13 | providers, discovery, routing, fallback, budgets, caching, structured output, adapters (CONTRACT for cloud APIs) |
| `test_models.py` | 3 | verified speech-model installation, tampered archive and zip-slip refusal |
| `test_pipeline_e2e.py` | 3 | **real** media pipeline: link → download → transcription → analysis → selection → face-tracked render → captions → packages; reuse of expensive work; resumable transcription |
| `test_public_download.py` | 19 | public downloads with yt-dlp against a local server: download, size limit, extractor allow-list, no sign-in/geo-bypass options, honest error states, media-worker job, sign-in wall → `LOGIN_REQUIRED` project |
| `test_publishing.py` | 7 | YouTube/Instagram publishing (CONTRACT): resumable upload, interruption, duplicates, quota, captions, policies |
| `test_render_still.py` | 3 | caption-free covers, cover text fitting, brand caption colour |
| `test_resolver.py` | 16 | source access resolver: all access states, ownership, live states, CDN guard, expired links, public downloads and their limits (CONTRACT for platforms) |
| `test_scheduling.py` | 35 | scheduled publishing: time phrases, YouTube's scheduler hand-off and confirmation, moving/editing/holding/cancelling waiting videos, publishing at the exact minute, missed posts, daily limits, emergency stop, quota reset, approvals, chat (CONTRACT for platform calls) |
| `test_retention.py` | 2 | storage clean-up of old clips without touching uploads in progress; live buffer default |
| `test_security.py` | 23 | encryption, key rotation, media worker without key, passwords, SSRF, untrusted-text fencing |
| `test_settings_api.py` | 5 | settings validation, controls, integration switches, worker diagnostics |

The slowest tests (2026-11-21 run):

- 168 s — `test_live_stream_end_to_end`
- 143 s — `test_duplicate_link_reuses_expensive_work`
- 113 s — `test_link_to_rendered_clips`
- 31 s — `test_transcription_resumes_failed_chunk`
- 19 s — `test_interrupted_upload_resumes_without_duplicate`
- 12 s — `test_workflow_children_approval_and_completion`
- 12 s — `test_resumes_do_not_consume_retry_budget`
- 9 s — `test_render_writes_caption_free_still`

Run it yourself (PostgreSQL with pgvector and Redis/Valkey on localhost):

```bash
cd backend && uv run pytest -m "not slow"
```

```bash
cd backend && uv run pytest -m slow
```

The slow suite uses real media: a synthetic 76-second talk (text-to-speech with four visual
scenes and a real face image), real FFmpeg, real Vosk speech recognition, real MediaPipe face
tracking, and a real SRT live stream pushed by FFmpeg.

## Recorded end-to-end runs

These were run against the running application and are reproducible with the commands given.

1. **Browser, development stack** — owner setup, link → clips through Brain Chat
   (`Make 2 vertical shorts from http://…/talk.mp4`), pipeline completed (prepare → transcribe →
   analyse → render), project page with players, scores, QC, caption review, packages; every page
   on desktop and on an iPhone 13 viewport with no page errors, no HTTP 5xx and no sideways
   scrolling. The rendered clip loads in the browser player: 1080×1920, 29.1 s. Re-rendering a clip
   from *Adjust* worked. (`frontend/e2e/smoke.mjs`)
2. **Docker installation** — `./scripts/install.sh` on a clean Docker host: secrets generated,
   seven services started, migrations applied, API ready, MediaPipe models downloaded and verified
   *inside* the containers, `clipforge doctor` all essential checks OK. A video uploaded in the
   browser was processed by the media-worker container (prepare 28 s, Vosk transcription 58 s,
   analysis 4 s, render 43 s) and played through Caddy (1080×1920, 29.1 s).
3. **Real local AI models** (Ollama 0.40.16 with Llama 3.2 1B Q4_0 and Qwen 2.5 3B Q4_K_M,
   CPU only) added through the API as two connections — *Ollama (native)* and
   *OpenAI-compatible* — both passed the connection test (model discovery + live reply).
   Observed in the AI usage ledger:
   - routing by quality tier: knowledge answers and clip re-ranking (balanced tier) → Qwen 3B;
     memory extraction (fast tier) → Llama 1B; the 4k-context endpoint's failure on the long
     extraction prompt fell over to the native Ollama connection, which sizes the context;
   - failover: with the first connection pointed at a dead port, the question was answered by the
     other connection (6.3 s) and the broken one was marked *degraded* with a cooldown;
   - memory: "Remember that…" answered in 1.9 s; the background refinement replaced the verbatim
     note with the extracted fact ("User stated their brand colors are teal and warm orange");
   - knowledge: an important question got a second opinion from the *other model*, was marked
     *disputed* (similarity 0.57) with the reason shown;
   - video: clip re-ranking by Qwen 3B (`local_heuristic+llm:qwen2.5:3b`) and LLM-written titles;
     cached transcription/analysis reused for the repeated upload (130 s total).
4. **Backup and restore** — `scripts/backup.sh` (database, memory export and history), a setting
   changed afterwards, `scripts/restore.sh`: the change was rolled back, sign-in worked, the
   project was intact; restored row counts matched the source for every table checked (users,
   projects, clips, jobs, secrets, LangGraph checkpoints, audit log). File ownership after restore
   verified.
5. **Security checks on the containers** — a forged `X-Forwarded-For: 6.6.6.6` sent through
   Caddy was ignored (the real address was recorded); the media-worker container has no master
   key or platform secrets in its environment, the main worker has the key; containers run as
   uid 10001.
6. **Dependency audits** — `pip-audit` on the 123 PyPI runtime packages of `backend/uv.lock`: no
   known vulnerabilities. `npm audit` (production and dev): none. The optional WhisperX
   environment: 14 advisories in torch 2.8.0 / transformers 4.57.6, which WhisperX 3.8.6 pins (no
   fixed WhisperX release yet; it runs as a separate optional process, see SECURITY.md).

## Improvements of 2026-11-21

The five requested improvements, and how each was verified (same status meanings as above):

| Request | What was built | Status | Evidence |
|---|---|---|---|
| 1. Exact posting date and time | Schedule on any package, while approving (one per hour/day/week), from chat ("tomorrow at 6pm", in the browser's time zone) and per batch (daily time slots). Public YouTube videos use YouTube's own scheduler (`publishAt`), so they go out with the PC off; Instagram and unlisted/private YouTube posts are prepared 10 minutes early and published at the minute. Move, cancel, publish now, edit while waiting, hold, emergency stop, late-post limit, daily limits for the chosen day, Upcoming posts on the Dashboard | **PASS** (scheduling logic, queue, UI, chat) / **CONTRACT** (YouTube and Instagram calls) | `test_scheduling.py` (35 tests: time phrases, YouTube scheduler hand-off and confirmation, moving/editing/holding/cancelling a waiting video, unlisted video switched at the minute, Instagram published at the exact second, missed posts, holds, daily limits, emergency stop, quota reset, approvals, chat); browser walk-through below |
| 2. Download from YouTube and Instagram | yt-dlp downloads of videos anyone can watch, in the media worker, with no cookies/logins/geo-bypass/impersonation; private, members-only, age-restricted, paid, DRM and sign-in-walled videos get the honest access state; owner switch in Settings → Sources; clips of other creators' videos never auto-publish | **PASS** (download pipeline against a local server, honest states, routing) / **BLOCKED** (real YouTube and Instagram: unreachable from this environment) | `test_public_download.py` (19 tests incl. the media-worker job and a sign-in wall turning the project into `LOGIN_REQUIRED`), `test_resolver.py` (4 new); in the running stack `/api/diagnostics` reports yt-dlp 2026.10.26 with Deno and the challenge solver ready |
| 3. One-click account connection | Popup sign-in that closes itself; the Google/Instagram app found automatically (saved in-app encrypted, built in via `config/oauth-apps.json`, or `.env`); guided one-time set-up with credential check; Google Desktop-app loopback sign-in (no redirect registration); Instagram HTTPS relay page that only forwards to this computer | **CONTRACT** (OAuth exchanges) / **PASS** (relay page in Chromium; credential check against the **real** Google token endpoint) / **BLOCKED** (a real sign-in: needs a registered app and a person at the consent screen) | `test_connect.py` (7), `frontend/e2e/relay.mjs` (11 checks in Chromium, including refusal of foreign destinations); `google.check_app` with a made-up client against `oauth2.googleapis.com` returned "doesn't recognise this client" |
| 4. Windows 10/11 installer | `ClipForge-Setup-<version>.exe` (NSIS, 0.3.0): installs CLIPFORGE as an ordinary Windows app — no Docker, Linux, WSL or administrator rights; Python, PostgreSQL 16 + pgvector, FFmpeg and Node.js from checksum-pinned packages (uv from PyPI, SHA-256 pinned); progress per step; Start menu/desktop shortcuts; start at sign-in; launcher with a progress window; update in place; uninstaller that can keep data; no sign-in (local single-person mode) | **PASS** (full silent install on real Windows Server 2022 and 2025) / **BLOCKED** (Windows 10/11 desktop run of 0.3.0 by the owner; the 1.8 GB speech-model download) | GitHub Actions run [44980699387](https://github.com/TAHAMEO/moey-tool/actions/runs/44980699387) on both machines: `setup.exe /S` exited 0 (56 s on Server 2025), `/api/auth/me` gave the owner with no sign-in, diagnostics database/ffmpeg/workers/memory/downloader all OK, `/`, `/schedule`, `/videos`, `/settings` answered 200, ports 3000/38100/38101 listened on 127.0.0.1 only, the launcher stopped and started CLIPFORGE, running setup again updated it keeping the data, and the uninstaller removed the runtime and kept the data. Three Windows-only problems were found by that test and fixed: PostgreSQL's missing time-zone data, `localhost` trying IPv6 first (2-second stalls), Redis connection attempts. The same run: the install script started as 32-bit PowerShell with an input that never ends switches to 64-bit and never waits on a program. Linux: `clipforge desktop` init/run/stop with the bundled PostgreSQL (`tests/test_desktop.py`), installer helper tests. The earlier WSL-based installer (0.2.x) worked on the owner's Windows 11 PC once Windows could run virtual machines |
| 5. Folder batches | Pick a folder in the browser (each video uploaded and started as it arrives), watch an inbox folder (on Windows `Videos\ClipForge`), or say it in Brain Chat; one recipe per batch; files taken once they stop changing; duplicates skipped; owner files untouched unless moved to `Processed`; posting slots shared across the batch; pause/resume/cancel | **PASS** | `test_batches.py` (11 tests: path safety incl. symlinks, stability, duplicates, moving, browser uploads, posting slots, auto-publish vs draft-only, the chat command "process all videos in the Podcast folder…"); browser walk-through: a real talk video copied into the watched `Podcast` folder was picked up and went through the full real pipeline to *Waiting for your approval* |

**Browser walk-through** (`frontend/e2e/features.mjs`, Docker stack, real pipeline): the downloader is
ready in the container; Settings shows the public-downloads switch; Connect opens the guided
Google set-up; a watched folder took in a real video and produced clips; a clip was scheduled for
tomorrow 18:00 and appeared under *Upcoming posts*; chat answered "publish clip 1 tomorrow at
6pm" with *Scheduled 2 post(s): tomorrow (Sun 22 Nov) at 18:00 UTC*. It found three interface
bugs that were then fixed: dialogs could render behind page content (they now render at the top
level of the page), *Clips per video* defaulted to 5 and overrode "make 2 shorts" in the
instruction, and routine background jobs were listed under *Working on now*.

## Acceptance tests (Part 26)

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Brain Chat works | **PASS** | Recorded runs 1–3; `test_brain_chat.py` (link → project, intents, memory, knowledge, controls, per-turn cards) |
| 2 | At least two AI providers connect where credentials are available | **PASS** (local) / **BLOCKED** (cloud) | Two real connections with real local models (run 3). OpenAI, Gemini, Anthropic: no API keys supplied (OpenAI's host is also unreachable) — adapters CONTRACT-tested in `test_model_hub.py` |
| 3 | Automatic model routing works | **PASS** | Run 3 (tier-based routing visible in the usage ledger); `test_local_first_routing_and_quality_escalation`, `test_budget_blocks_paid_models` |
| 4 | Provider fallback works | **PASS** | Run 3 (dead connection → other connection, cooldown recorded); `test_fallback_on_rate_limit_sets_cooldown`, `test_invalid_credentials_marked` |
| 5 | Permanent memory survives restart | **PASS** | `test_memory_survives_process_restart` (new process), container restarts, backup/restore (run 4), `test_memory_works_without_a_writable_home` |
| 6 | Cross-model knowledge can be saved | **PASS** | Run 3 (two different local models, dispute recorded); `test_knowledge_saved_then_reused`, `test_second_opinion_needs_a_different_model`, `test_dispute_is_always_explained` |
| 7 | A real video can be uploaded (optional workflow) | **PASS** | Runs 1–2; `test_upload_validation_and_dedupe` |
| 8 | Transcription works | **PASS** | Vosk on real audio: 9.2 % word error rate over the whole test talk (development measurement); every clip's captions asserted below 25 % WER in `test_link_to_rendered_clips`; chunked and resumable (`test_transcription_resumes_failed_chunk`). WhisperX/faster-whisper: BLOCKED (weights) |
| 9 | Scene detection works | **PASS** | PySceneDetect on the four-scene test video (`test_pipeline_e2e.py`) |
| 10 | Clip selection works | **PASS** | `test_link_to_rendered_clips` (top clip contains the planted strongest moment, durations within limits, 10 scores and reasons) |
| 11 | FFmpeg renders a real MP4 | **PASS** | H.264/AAC 1080×1920 verified with ffprobe, QC passed, plays in the browser (runs 1–2) |
| 12 | Captions are accurate | **PASS** | Per-clip caption WER < 25 % against the known script in the e2e test; uncertain/sensitive words flagged for review (run 1 flagged one misrecognised word) |
| 13 | YouTube OAuth works when credentials are available | **BLOCKED** | No Google OAuth client supplied. CONTRACT: PKCE start/finish, token refresh |
| 14 | YouTube video upload works when authorised | **BLOCKED** | CONTRACT: resumable upload incl. interruption and resume without duplicates (`test_interrupted_upload_resumes_without_duplicate`) |
| 15 | YouTube subtitle upload is verified where authorised | **BLOCKED** | CONTRACT: caption insert followed by list verification (`test_youtube_publish_captions_thumbnail_and_analytics_schedule`) |
| 16 | Instagram authorisation works when eligible | **BLOCKED** | No Meta app supplied; `graph.instagram.com` unreachable. CONTRACT: OAuth code exchange, long-lived token |
| 17 | Instagram Reel publishing works when authorised | **BLOCKED** | CONTRACT: resumable upload, container polling, publish, permalink verification (`test_instagram_reel_resumable_publish`) |
| 18 | Captions and hashtags are included | **PASS** (generation) / **BLOCKED** (delivery) | Packages carry YouTube title/description/tags with #shorts, caption track, Instagram caption + hashtags; burned-in captions enforced for Reels (`test_instagram_requires_burned_in_captions`). Delivery depends on 14/17 |
| 19 | Publishing records are saved | **CONTRACT** | Publication rows with status, external id, URL, attempts and errors are written and verified in `test_publishing.py`; no real publication could be made |
| 20 | Analytics can be collected | **BLOCKED** | CONTRACT: real-metrics-only collection with unavailable metrics recorded (`test_youtube_metrics_collected_without_inventing`, `test_instagram_insights_marks_unsupported_metrics`) |
| 21 | Videos can be compared | **CONTRACT** | Median-normalised comparison and permutation tests verified on fixture data (`test_permutation_test_sanity`, `test_learning_loop_…`); no real analytics existed |
| 22 | Learning records can be created | **CONTRACT** | `test_learning_loop_correlation_experiment_and_promotion` (correlation → experiment → promotion, versioned); `test_no_data_means_no_findings` |
| 23 | Later videos can use saved strategies | **PASS** | Every clip records the strategy in force (`test_link_to_rendered_clips`); after an experiment promotes a strategy, new projects are assigned it (`test_learning_loop_correlation_experiment_and_promotion`) — promotion itself driven by fixture analytics |
| 24 | Failed tasks can be inspected and retried | **PASS** | Job events and timeline in the UI; `test_resume_from_checkpoint_after_failure`, `test_stale_lease_is_recovered`, `test_jobs_api_cancel_and_inspect`, `test_resumes_do_not_consume_retry_budget` |
| 25 | Duplicate publishing is prevented | **PASS** (CLIPFORGE side) | Idempotency key per platform/account/file and duplicate refusal happen before any platform call (`test_duplicate_publication_is_prevented`); resumed uploads don't duplicate (contract) |
| 26 | API secrets remain protected | **PASS** | AES-256-GCM bound to rows, rotation, keys never returned, media worker can't decrypt (`test_security.py`, `test_api_key_is_never_returned`); verified in containers (run 5) |
| 27 | The application is easy to use | **PASS** (evidence; final judgement is the owner's) | Chat-first, six pages, setup checklist, plain-language errors with alternatives, desktop and phone layouts (run 1) |
| 28 | A YouTube long-form link can be submitted | **PASS** (submission) / **CONTRACT** (access) | Link accepted, normalised, de-duplicated and resolved (`test_link_creates_project_and_job`, `test_same_source_in_any_url_form_is_deduplicated`); YouTube itself unreachable here |
| 29 | A YouTube livestream link can be submitted | **PASS** / **CONTRACT** | `test_livestream_states`, `test_live_without_feed_waits_for_live_source` |
| 30 | An Instagram Reel link can be submitted | **PASS** / **CONTRACT** | `test_instagram_states_and_cdn_guard` |
| 31 | An Instagram video post link can be submitted | **PASS** / **CONTRACT** | `/p/` and `/tv/` links detected; `test_instagram_video_post_and_image_post` |
| 32 | The resolver identifies available access methods | **CONTRACT** (platforms) / **PASS** (direct links, uploads, live ingest) | `test_resolver.py` (12 states, checks recorded per method) |
| 33 | Metadata-only, transcript-only and full-media are distinguished | **CONTRACT** / **PASS** | `test_youtube_third_party_video_is_metadata_only`, `test_owned_video_with_captions_is_transcript_only`, `test_owned_video_with_master_file_is_full_media`, full media in the e2e test |
| 34 | Never falsely claims full analysis with only metadata/transcript | **PASS** | Workflow behaviour verified: `test_transcript_only_workflow_never_claims_visual_analysis`, `test_metadata_only_workflow_reports_access_required` (platform responses faked, the honesty logic is real) |
| 35 | Link processing needs no manual download/upload when authorised access exists | **PASS** (direct links, live ingest) / **CONTRACT** (YouTube master files, Drive, Instagram) | e2e from a link without upload; `test_owned_video_with_master_file_is_full_media`, `test_expired_instagram_media_link_is_renewed` |
| 36 | Live processing resumes after temporary interruptions | **PASS** | `test_live_stream_end_to_end`: real SRT stream, encoder disconnects and reconnects, processing continues, replay built |
| 37 | Duplicate link submissions don't repeat expensive processing | **PASS** | `test_duplicate_link_reuses_expensive_work`; run 3 reused transcription and analysis |
| 38 | API usage and processing costs are recorded | **PASS** | AI usage ledger with tokens, latency, cost (estimated vs. known prices flagged) — real local calls in run 3; per-job budgets; job timings |

## Link ingestion tests (31.11)

| # | Case | Status | Evidence |
|---|---|---|---|
| 1 | Valid YouTube long-form URL | **PASS** (detection) / **CONTRACT** (access) | URL forms normalised and de-duplicated; resolver tests |
| 2 | Invalid YouTube URL | **PASS** | `test_invalid_link_explains_limitation` |
| 3 | Transcript available, media not | **CONTRACT** | `test_owned_video_with_captions_is_transcript_only` + workflow honesty test |
| 4 | Authorised full-media access | **CONTRACT** | `test_owned_video_with_master_file_is_full_media` (name **and** length must match) |
| 5 | Scheduled livestream | **CONTRACT** | `test_livestream_states` |
| 6 | Currently live livestream | **CONTRACT** / **PASS** (authorised feed) | `test_livestream_states`; real SRT feed in `test_live_stream_end_to_end` |
| 7 | Ended livestream with replay | **CONTRACT** | `test_owned_video_with_master_file_is_full_media` (replay case) |
| 8 | Livestream without authorised feed | **PASS** (behaviour) | `test_live_without_feed_waits_for_live_source` — waits, never claims monitoring |
| 9 | Instagram Reel URL | **CONTRACT** | `test_instagram_states_and_cdn_guard` |
| 10 | Instagram video post URL | **CONTRACT** | `test_instagram_video_post_and_image_post` |
| 11 | Instagram content requiring authorisation | **CONTRACT** | LOGIN_REQUIRED and PERMISSION_REQUIRED cases in `test_instagram_states_and_cdn_guard` |
| 12 | Private or inaccessible source | **CONTRACT** / **PASS** (direct links) | `test_youtube_without_credentials_uses_oembed_and_detects_private`, `test_direct_link_states` (404/403) |
| 13 | Duplicate source URL | **PASS** | `test_same_source_in_any_url_form_is_deduplicated`, `test_duplicate_link_reuses_expensive_work` |
| 14 | Interrupted processing job | **PASS** | `test_stale_lease_is_recovered`, `test_resume_from_checkpoint_after_failure` |
| 15 | Resumed long-video processing | **PASS** (mechanism) | `test_transcription_resumes_failed_chunk` — chunked transcription resumes at the failed chunk (small chunks forced; multi-hour sources were not run) |
| 16 | Source access that expires during processing | **CONTRACT** | `test_expired_instagram_media_link_is_renewed` (signed media URL refused → fresh URL from the API); OAuth tokens refresh automatically; expired direct links explain what to do |
| 17 | Metadata-only response | **CONTRACT** / **PASS** (behaviour) | `test_metadata_only_workflow_reports_access_required` |
| 18 | Transcript-only response | **CONTRACT** / **PASS** (behaviour) | `test_transcript_only_workflow_never_claims_visual_analysis` |
| 19 | Full-media processing | **PASS** | `test_link_to_rendered_clips`, runs 1–2 |
| 20 | Honest reporting of unsupported or blocked access | **PASS** | unsupported links, SSRF-blocked links, switched-off integrations (`test_integration_switches_are_enforced`), Instagram Stories explanation |

## Defects found and fixed during verification

Real-world testing found problems that unit tests had not:

- Resumed workflows consumed retry attempts, making late transient failures fatal.
- Thumbnails stacked the title text on top of burned-in captions; cover text could end mid-phrase.
- Client IP could be forged with `X-Forwarded-For` (login throttling, audit log).
- Permanent memory failed silently in containers (unwritable home directory).
- Restored memory history was left owned by root.
- Ollama's 4k default context rejected memory-extraction prompts; "remember" blocked the chat
  for ~90 s on CPU and held the memory lock.
- A "second opinion" could come from the same model through another connection; disputes were
  shown without a reason.
- Advice questions ("give me a tip for a Shorts title") were treated as production requests.
- Generated titles could contain newlines and characters the YouTube API rejects.
- Expired Instagram media links were retried instead of renewed.
- Upload endpoints did blocking I/O on the event loop; master files were read fully into memory.
- The integration kill-switch API ignored the integration name.
- Local master files were matched by name only (risk of clipping the wrong video).
- Five settings were stored but never applied: *keep finished clips* and *live stream buffer* are
  now enforced, *show technical details* now controls the diagnostics on project pages, and the
  *cloud transcription* and *cloud vision* switches were removed because no such features exist
  (audio and frames never leave the server).
- Test infrastructure: one test reused a database session after closing it, leaving a transaction
  open until garbage collection; under load this blocked the next test's table reset. The test was
  fixed, and the reset now ends leaked transactions and fails fast instead of waiting.

Each product fix has a regression test.

## What is needed to unblock the remaining tests

| To verify | Needed |
|---|---|
| YouTube OAuth, upload, captions, analytics (13–15, 18, 20 real) | A Google Cloud OAuth client (and optionally an API key), a YouTube channel, a server reachable over HTTPS — see [API_SETUP.md](API_SETUP.md) |
| Instagram authorisation and Reels (16–18, 20 real) | A Meta app with Instagram Login, an Instagram Business/Creator account added as tester |
| Cloud AI providers (2) | API keys for OpenAI, Google Gemini and/or Anthropic |
| WhisperX / faster-whisper transcription | Access to huggingface.co (and ideally a GPU) |
| Comparison and learning on real data (21–22) | Published videos with a few days of analytics |
| Real YouTube/Instagram downloads | A network that can reach youtube.com, googlevideo.com and instagram.com (any normal internet connection) |
| A real one-click sign-in | A registered Google client / Meta app (see [ONE_CLICK_CONNECT.md](ONE_CLICK_CONNECT.md)) and a person at the consent screen |
| The Windows app (0.3.0) on a Windows 10/11 desktop PC, including the speech-model download | A Windows 10 (1809+) or 11 PC; run `ClipForge-Setup-0.3.0.exe` |
