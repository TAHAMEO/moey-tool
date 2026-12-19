# Known limitations

Honest list of what CLIPFORGE does not do (yet), what could not be verified, and the platform
rules that shape it. See [TEST_RESULTS.md](TEST_RESULTS.md) for how each feature was tested.

## Not verified against the real services

The build environment had no credentials for YouTube, Instagram or cloud AI providers, and could
not reach `youtube.com`, `graph.instagram.com`, `graph.facebook.com`, `api.openai.com` or
`huggingface.co`. Therefore:

- **YouTube** (OAuth, resumable upload, caption track, thumbnail, playlist, processing checks,
  analytics) and **Instagram** (OAuth, Reels container, resumable upload, publishing, insights)
  are implemented against the official API documentation and verified with *contract tests*
  against local fakes of those APIs — **not** against the real platforms. Expect to find small
  differences on first real use (field names, error codes, timing); the error handling surfaces
  them clearly rather than failing silently.
- **Public video downloads** (yt-dlp) were verified end to end against a local web server (download,
  limits, storage, media-worker job, honest error states, workflow routing), but **not** against
  YouTube or Instagram, which were unreachable. YouTube changes its player regularly; keep yt-dlp
  and its challenge-solver package (`yt-dlp-ejs`) current — rebuilding the images picks up the
  pinned versions, and newer ones are a one-line change in `backend/pyproject.toml`.
- **Scheduled publishing** — YouTube's `publishAt` flow, moving/cancelling/holding a waiting
  video, and Instagram's publish-at-the-minute flow — is verified with contract tests against
  the local fakes, for the same reason.
- **One-click connect** (Desktop-app loopback sign-in, the Instagram relay page, in-app app set-up)
  is verified against local fakes of Google's and Instagram's OAuth endpoints and, for the relay
  page, in a real Chromium browser. A real sign-in needs a registered app and a person at the
  consent screen.
- **The Windows app** (0.3.0, no Docker or Linux) was installed silently and checked end to end on
  real Windows Server 2022 and 2025 machines in GitHub Actions; a Windows 10/11 desktop run and the
  1.8 GB speech-model download on Windows are not yet verified. Its PostgreSQL comes from the
  `pgserver` package: version 16.2 (February 2024) with pgvector 0.6.2 — older than current
  releases, so it misses later PostgreSQL bug and security fixes; it only listens on 127.0.0.1 with
  a random password. It has no sign-in by design (one person, one PC): anyone who can use this
  Windows account can use CLIPFORGE. The installer is not code-signed, so SmartScreen asks once.
- **Cloud AI providers** (OpenAI, Gemini, Anthropic) are verified with contract tests only. Real
  model calls were verified with local models (Llama 3.2 1B and Qwen 2.5 3B through Ollama).
- **WhisperX**: its isolated environment installs from the hashed lock file and imports
  correctly, but its model weights (Hugging Face) could not be downloaded, so WhisperX
  transcription itself was not run. The same applies to faster-whisper models. Real transcription
  was verified with Vosk.
- **CLIPFORGE 2.0 (Stages 1–2)**: faster-whisper `large-v3-turbo`/`medium` and the Qwen 3.5 9B /
  Qwen 2.5 7B editorial models were **not run** in the build environment (Hugging Face and the
  Ollama registry were unreachable). Their integration is covered by tests with stand-ins (a
  recording model object, a fake Ollama server, a reference-script ASR for the end-to-end run). See
  [plans/CLIPFORGE_2_CONTINUATION.md](plans/CLIPFORGE_2_CONTINUATION.md#0-before-anything-else-verify-with-real-models-blocked-in-the-build-environment).
- **Editorial rules** (Perfect 30, Funny, chapters) were tuned on synthetic and text-to-speech
  recordings only; their thresholds need checking on real podcasts, interviews and comedy.

- **Graphics-card encoding and speech (0.5.7)** were tested only where there is no graphics card:
  the test machines and the Windows CI runner have none, so what was checked is the probe (each
  encoder reports why it can't be used, and the Windows run checks the shipped FFmpeg accepts
  CLIPFORGE's settings for each card encoder it has), the fall-back to the processor when a card
  fails mid-render (with real FFmpeg) and the speech fall-back (simulated). Encoding on a real NVIDIA,
  Intel or AMD card, and its speed there, has not been measured.
- **Account tests and posting with a real account** are contract-tested against local fakes of the
  platforms' documented APIs; a real upload needs the owner's own accounts. Since 0.5.8 the real
  services are also checked without an account (`installer/windows/tests/platform_check.py` on real
  Windows): every address CLIPFORGE calls exists on the real YouTube, Instagram, Facebook, TikTok and
  Pinterest and answers a fake sign-in with "refused", and CLIPFORGE turns each real answer into
  *Reconnect the account*. That proves the addresses and the sign-in handling, not that a real video
  is accepted. Deleting a never-finished Facebook Reel is best effort (the Reel is never posted either
  way).

## Platform rules (by design, not bugs)

- **TikTok**: apps that haven't passed TikTok's audit can only post privately (and TikTok may require
  the account itself to be private); *Send to my TikTok inbox* (default) works for every app — you
  finish posting in the TikTok app. Such a draft shows *in your TikTok inbox* until TikTok reports it
  posted; CLIPFORGE asks for a week, so a draft posted later than that keeps that label. TikTok and Instagram offer apps no trending feed, so Full
  automation reads trends from YouTube and Pinterest only.
- **Twitch** has no API for uploading videos: it can't be a publishing target (its past broadcasts and
  clips work as sources).
- **90 fps**: Instagram, TikTok and YouTube Shorts play at most 60 fps (Instagram and TikTok refuse
  more); a 90 fps render is uploaded as a 60 fps copy.
- **Full automation** uses other creators' trending videos only when you switch that source on;
  every Short made from one credits the creator and waits for your OK (YouTube can claim the views,
  block the Short or give a copyright strike for reposts; whether you may reuse a video is your call).
  YouTube's API has no Shorts chart: "trending Shorts" are the week's most viewed short videos tagged
  #shorts. Music videos are skipped by default.
- **Force publish** skips only CLIPFORGE's own limits and schedules. Platform limits (YouTube's daily
  API quota, a channel's upload limit, Instagram's 24-hour limit, TikTok's rate limits) are waited
  out, not bypassed, and unverified Google projects still upload as private. The channel upload limit
  isn't announced by YouTube, so a forced video re-checks it every 4 hours.
- **YouTube quota counts are CLIPFORGE's own estimate** (YouTube's published unit costs). Other apps
  using the same Google project aren't counted; when YouTube answers "quota exceeded" CLIPFORGE stops
  for the day.

- **Other people's videos** are downloaded only when anyone can watch them without signing in,
  and only while *Settings → Sources → public downloads* is on. Whether you may reuse them is your
  responsibility (YouTube's and Instagram's terms restrict downloading other people's content;
  copyright applies). Age-restricted, members-only, private, paid and DRM videos are never
  downloaded. YouTube sometimes asks data-centre IP addresses to sign in ("confirm you're not a
  bot"); CLIPFORGE reports that rather than working around it — home connections are rarely asked.
  GitHub's test servers are always asked, so the automatic real-Windows test can't download from
  YouTube; it checks that CLIPFORGE says so plainly, and runs a Dailymotion or Vimeo link (the same
  downloader) all the way to rendered Shorts instead.
- **Instagram** shows many posts only to signed-in users; for those the project reports
  `LOGIN_REQUIRED`. Your own Reels always work through the official API once Instagram is connected.
- **YouTube livestreams** have no live media feed for apps. Live clipping needs your encoder to
  send the stream to CLIPFORGE (SRT); otherwise the replay is processed once its file is available.
- **Instagram's API** only gives apps the media of the connected professional account. It may
  withhold the media file of posts with licensed music.
- **Instagram has no scheduling in its API**, so scheduled Reels are published by CLIPFORGE at the
  time: CLIPFORGE must be running then. Public YouTube videos are scheduled with YouTube itself and
  go out even when CLIPFORGE is off.
- **Instagram, TikTok, Facebook and Pinterest sign-in need an HTTPS redirect address**;
  installations on `http://localhost` use the shared static sign-in page
  (`https://tahameo.github.io/moey-tool/connect.html`, from `deploy/oauth-relay/connect.html`). It
  only works once GitHub Pages is switched on for the repository (see ONE_CLICK_CONNECT.md); until
  then CLIPFORGE sees that the page isn't there and doesn't offer it (it checks again every 10
  minutes), so the set-up asks for your own `https://` address instead. Every platform still needs
  its app registered once with that address. Google Desktop-app clients need
  nothing extra.
- **Unverified Google projects** upload to YouTube as private until the project passes YouTube's
  API audit; apps in *Testing* get refresh tokens that expire after 7 days.
- **YouTube API quota**: 10,000 units/day by default ≈ four uploads with captions and thumbnails.
- **Instagram** has a rolling 24-hour publishing limit and no caption-file upload (captions are
  always burned in).

- **A TikTok test upload leaves a draft in your TikTok inbox**: TikTok's API has no way to upload
  without either posting or sending it to the inbox. Only you see it; delete it in the TikTok app.
- **A YouTube test upload costs about 1,650 quota units** (the upload itself is 1,600) — roughly
  three quarters of one Short with captions and a thumbnail. Use *Quick check* (1 unit) for routine
  checks.

## Functional limits

- **Standard colour (0.8.1)** was measured on HLG and PQ videos made from SDR phone videos (so there was a
  reference to compare with), not on footage filmed in HDR by a phone, and Dolby Vision video was not
  tested. An HDR video is re-encoded when it is prepared, so *Keep the original
  picture* does not apply to it, and preparing it takes about 1.5–2 times as long.
- **Steady shaky video (0.8.1) moves the picture, it does not turn it.** Shake is corrected left-right and
  up-down; a camera that rolls (tilts side to side) is not straightened (vid.stab's rotation made no
  measurable difference on our samples and costs a resample of every pixel). Not stabilized: a clip whose
  kept parts lie far apart in the video (an editor's timeline that jumps), a clip with too little contrast
  for vid.stab to follow (fog, a dark room), fast pans and walks (on purpose), and a clip whose shake is
  under 0.25% of the picture. Without vid.stab in the FFmpeg (both builds the app ships have it) nothing is
  stabilized: FFmpeg's `deshake` was measured and did not help. With *Read each clip once* off, the faces the
  crop follows are found on the shaky frames, so a face-following crop can bring back some of the shake;
  with it on (the default) they are moved as the frames are. Stabilizing on the graphics card was not
  measured (vid.stab runs on the processor; only the encode moves to the card). The shake meter was tuned on
  8 videos (2 real hand-held, 3 tripod, 3 made shaky by hand-like movement), not on a large set.
- **Clean up speech (0.8.1) takes out noise, not other voices.** People talking in the background gain
  little (10 dB of babble: +1.4 to +4.5 dB in our tests) and a robotic, synthetic voice can lose quality
  (−2 dB under babble or faint noise), because the model was trained on human speech. That is why a
  recording with its noise 20 dB or more under the speech is left alone: below that, the human voices gained
  in every test, and the synthetic one from hiss and hum. A clip with music,
  laughter or applause keeps its own sound as a whole (the model would take music for noise), and so does
  every clip of a video whose sound analysis failed. The de-esser also touches clean speech a little: on a
  clean English talk the "s" sounds became 2–4 dB softer, as intended, and the speech measured 24.5 → 20.2 dB
  SI-SDR against the original. Speech recognition does slightly worse on cleaned speech (English word error
  rate 3.91% → 4.00% clean, 7.74% → 8.78% with loud pink noise; Urdu 18.99% → 19.67% clean), so CLIPFORGE
  transcribes the original sound and cleans only what is heard in the Short. The model runs on the processor
  (30 s of sound in under a second on 4 cores); the graphics card is not used for it.
- **Finish the picture (0.8.1) brightens, cleans and sharpens; it does not grade.** A dark clip gets one gain
  for the whole clip, at most 2× (a clip darkened to 40% comes back to about 80% of its brightness: SSIM 0.96–0.98
  against the original in our tests); its colours are not balanced and its shadows are not lifted on their own.
  The brightness, grain and sharpness are measured on 6 frames of the whole picture, so a clip that is dark
  only in one part, or that changes from dark to bright, gets the gain its frames add up to. Grain is only
  found when it survives the camera's compression (the threshold was set on grain added to 3 videos, not on
  footage from many cameras), and the same standard strength is used for all of it. Sharpening gives back part
  of the detail an enlarged crop loses (a 720p video in 9:16: about 0.54–0.82 of the original's detail instead
  of 0.41–0.65), not all of it, and a split-screen layout is not sharpened. Finishing adds time to every render
  that needs it: about 5–6 s for a 10 s Short sharpened and brightened, 15 s with grain cleaned, measured on 4
  cores; measuring a very high-bitrate file (78 Mbit/s) took 11 s. An FFmpeg without one of the filters leaves
  that step out (both builds the app ships have them all).
- **The automatic check (0.8.1) fixes by making the Short once more, and checks what it can measure.** The safe
  area is one zone for organic posts on TikTok, Reels and Shorts; ads need more room at the bottom (up to 35%),
  and the apps change their layouts. Clipping that is already in the video is reported, not repaired (repairing
  AAC sound made it worse in our tests). A cut face is checked only when the clip's one read found faces (not for
  a split screen), and from where the face finder saw them, so a face it missed is not checked. Black that is in
  the video is cut only where no one speaks, and at most a quarter of the Short. Each Short is made again at most
  once, which adds one more render when something is fixed; the watermark is not checked.
- **Exact loudness (0.8.1) changes the level gently over most clips.** FFmpeg's loudness filter keeps one
  fixed gain only when the clip's peaks leave room for it (true peak under −1.5 dB after the gain); most
  clips we measured did not, and are set in its "dynamic" mode, which follows the level slowly. Every Short
  still ended within 0.2 LU of the target in our 9-clip test, within 0.3 LU in the render tests.
- **Stop, Pause and Change… (0.8.0) act at the next check.** Downloads, FFmpeg, speech recognition and
  scene/frame/sound analysis check for Stop and Pause as they go (measured: a running download stopped
  in under 2 seconds, a render paused in 1.3 seconds). A download from a server that has stopped sending
  anything is only noticed when its 30-second read timeout runs out. Steps that wait on an AI model
  (choosing clips with a language model, writing titles) stop when that answer arrives. *Keep what's
  downloaded* works for links fetched with yt-dlp and for direct links whose server says it can resume
  (byte ranges, with an ETag or a date to check the file is unchanged); otherwise Start again downloads
  from the beginning. Change… is refused once any of the video's posts is approved, scheduled or posted,
  and for a moment while the video is between two steps ("try again in a few seconds"). After a change of
  clip count or length, the clips are chosen again with the same rules, so a clip that was chosen before
  can be replaced by a better one; clips chosen again (the same moment, at least 90% overlap) keep their
  videos. *In line: #N* counts the videos ahead of this one in the media worker's line; it is updated
  when one of them finishes, stops or pauses.

- **Choosing clips (0.8.0) is better, not yet at the goal.** On our evaluation set (25 English and 14 Urdu
  talks, docs/TEST_RESULTS.md) the 0.8 finder put 7% more good moments in its top 5 for English
  (0.568 → 0.608), short of the +15% planned; on the English half that was not looked at while tuning,
  the gain was smaller (0.567 → 0.583). For Urdu, 0.7 made only 2.3 of the 5 clips asked for (most of
  them good); 0.8 makes all 5 and has 3.1 good ones per talk instead of 1.4 (0.286 → 0.614), but that is
  only a little better than 5 random stretches of the same lengths would be (0.579). The good
  moments were marked by Claude reading the transcripts by a written rubric, not by human viewers;
  marks of your own can replace them. The AI review by rubric was measured only with a small local
  model (Qwen3-4B on a 4-core processor): it found the single best moment more often (0.538 vs 0.462)
  but did not raise the top-5 score (0.615 both), put fewer strong moments in it (0.231 vs 0.277) and
  took about 4.6 minutes per talk; larger models were not measured. *Ask for what you want* recognises a kind of clip from its words: it helped for stories
  (0.30 → 0.38 of the top 5 were stories) and facts (0.22 → 0.29), not for advice, insight, emotion or
  opinion, and humour depends on laughter in the sound (the text alone rarely shows a joke). Not done in
  0.8.0: face-emotion signals, a multilingual sentence model (Urdu and Hindi use word lists and the
  sentence model they had), and learning clip choice from posts' analytics (👍/👎 on clips is still
  learned, as before; analytics teach topics and posting hours).

- **Cold open and the Urdu speech model (0.8.0).** The cold open judges lines by English cue words
  (questions, claims, strong words), loudness and audience reactions; in Urdu and Hindi only question
  marks, whole sentences, numbers, loudness and reactions count. It is off by default and was not
  measured on real viewers.
  *Urdu Whisper turbo*, now the default for Urdu, was trained partly on the same kind of read speech as our
  Urdu test (FLEURS), which flatters it on that test; its author reports it also does better on conversational
  Urdu (CSaLT: 11.7% vs 19.6% word errors), a number we did not measure. Our test has few English words: its
  author says it writes English words in Latin letters (all of its output on our test was Urdu script). The
  first Urdu video waits for a one-time 3.2 GB download (about 50 s on the build machine's connection; much
  longer on a slow one) and needs about 4.8 GB of free disk while it is converted (1.6 GB kept). The
  standard model's own first download (only when setup could not fetch it) still cannot be stopped midway.

- **0.8.0 speed changes have limits.** *Speech threads* on *Automatic* changes nothing on a 4-core PC: it
  keeps all four cores, as 0.7.0 did, because leaving one free made speech recognition about 30% slower
  there; the gain on PCs with 6 or more cores was not measured. *Read each clip once* looks at about four
  frames a second (every 7th frame of a 29.97 fps video), as the face tracker always did; if that read fails,
  the clip is framed the 0.7.0 way. It made a clip's render 16% quicker on average (19% median) on a 4-core
  PC, short of the 20–40% planned: about 80% of a render is the video encode itself, which was left as it
  is so the picture stays as good (docs/TEST_RESULTS.md, 0.8.0). The disk check before a download or preparation is an estimate
  (about 2.5 times the video's size) and can't know what other programs will write meanwhile.

- **The 0.8.0 helpers live in the browser.** *Tell me when work finishes* uses the browser's own
  notifications, so it needs CLIPFORGE open in a window or tab (minimised is fine) and the browser's
  permission; closed, nothing tells you. It follows the same live connection as the job cards, so work
  that finishes while that connection is down is not announced. *Clip this?* needs a browser that lets
  pages read the clipboard after asking (Edge and Chrome do; Firefox doesn't, so there the switch says
  it isn't available); it looks only when CLIPFORGE comes into view. Both switches belong to the browser
  they were turned on in, not to the account. **Undo** lasts as long as its message (9 seconds, longer
  while you point at it) and puts back what the page knew before the change: a change made at the same
  time somewhere else (another tab, Brain Chat, Full automation) is overwritten by it. Not undoable:
  deleting, *Publish now* / *Force publish*, rendering again, *Change…*, the emergency stop,
  disconnecting an account, changing a password and *Forget* on a memory of the brain; undoing a
  deleted memory of yours adds it again as a new memory. Undo of the active strategy and of a knowledge
  review use their own API calls (`POST /learning/strategies/restore`, `POST /knowledge/{id}/undo`); a
  knowledge review can be undone once, and only the latest. Undoing *Use this title* restores each
  platform's previous title and description but not a post that already went out with the new one.
- **Updates are checked, not installed.** The new-version notice reads `dist/windows/latest.json` on
  GitHub's `main` branch; until a release puts it there, Settings → Advanced says *The last check didn't
  work: raw.githubusercontent.com answered 404*. Installing still means downloading and running the installer. *Update the
  downloader* needs this PC online and installs yt-dlp's newest release from PyPI next to the
  CLIPFORGE copy, which stays as the fallback; it isn't used if its checksum doesn't match, if it doesn't
  start or if it needs a newer Python than CLIPFORGE's. Sites can break a yt-dlp release before the next
  one is out; then *Use the built-in version* or waiting for the next release are the only choices.
- **Glass costs time on a PC that draws without a graphics card** (some virtual machines and remote
  desktops). The blur behind dialogs and side panels is then drawn by the processor: on our test machine a
  confirmation dialog opened in 76 ms with it and 28 ms without. The command bar (0.8.0) is solid on a dimmed
  page for this reason: with the blur each key took 135 ms to show. With a graphics card the blur was not
  measured.
- **Settings search sees what Settings shows.** It searches the words on the page (labels and
  descriptions) plus a few keywords per section, so it finds a setting only by words that appear there
  (*retention*, not *how long files are kept*, unless the description says it), and settings that only
  appear after another one is turned on aren't found until then.

- **0.7.0 speed-ups apply only when they are safe.** *Keep the original picture* only works for H.264
  videos up to 1080p with a steady frame rate (most YouTube and phone videos); HEVC, VP9, AV1, 4K,
  10-bit and variable-frame-rate videos are encoded as before. *Smooth camera* applies to single-crop
  framing (not the split layout, not with motion frame interpolation). *Best picture quality* adds a
  little encode time on the processor and does nothing when the graphics card encodes. The time bar is
  a rough estimate (±35%) for the first videos; after about three it learns this computer's speed
  (±15%). *Faster speech recognition* stays off: it lowered accuracy on Urdu.

- **Get started and What happened today (0.5.9) only know what CLIPFORGE did.** The steps tick from
  what CLIPFORGE recorded (videos, Shorts made, accounts, tests, posts): a Short you upload yourself in
  YouTube Studio doesn't count. On a server with several people the steps are the whole studio's —
  only hiding the card is per person. The report lists what CLIPFORGE ran; a post a platform removed
  later still shows as posted, and views are the latest numbers CLIPFORGE collected (on a schedule),
  not live counts. Days follow the browser's time zone; if the server doesn't know that zone, the one
  in *Settings → Publishing* (or UTC) is used.
- **Customize theme (0.6.0) is kept per browser.** Looks, icons, font, motion and your pictures are
  saved in the browser, not on the server: another browser or PC starts with the default look, and
  clearing the browser's site data removes them. Pictures are resized (longest side 1920 px) and up
  to 6 are kept; if the browser's storage for the site is full, adding one says so.
- **Shorts stages work from the transcript.** Re-hook points, power words, titles and first-frame
  text are chosen by rules over what the speech recogniser heard; a misheard word can end up in a
  title option (the options list is there so you can pick another). Frame-one text is burned into
  the video: switching to another option changes the title and description, not frame one, until
  the clip is re-rendered.
- **Early retention is only as early as the platforms allow.** The YouTube Analytics API usually has
  nothing for 24–72 hours, and YouTube Studio's "viewed vs. swiped away" is not in the API at all —
  import it from a Studio CSV. The retention report and `engagedViews` calls are written to Google's
  documentation and tested against a local fake of it, not yet against a real channel. Style rankings
  need 3+ posts per style and are correlations, not proof.
- **A/B tests split clips, not viewers.** YouTube and Instagram don't let an app show two titles of
  the same Short, so two different clips are compared; clip content differs too, which needs more
  clips per side before a difference means anything. Cost covers metered AI calls and processing
  time — not electricity, storage or your time.
- **No cloud speech or vision services**: audio and frames are always processed on your server
  (only text is sent to AI providers), so transcription quality is bounded by the local engines.
- **Speech recognition**: the bundled Vosk model is English-only, adds no punctuation (CLIPFORGE
  restores basic punctuation heuristically) and needs ~5.5 GB of RAM per media worker. Other
  languages need faster-whisper or WhisperX models (Urdu, Hindi and code-switching are handled
  in text processing and captions; see [EDITORIAL.md](EDITORIAL.md#speech-recognition)). No speaker
  diarisation with faster-whisper or Vosk.
- **Editorial modes**: Funny mode needs audible laughter after a line (no text-only joke finder yet).
  A Perfect 30 clip that cannot reach the target inside its topic is delivered with a visible warning.
  Changing an editorial clip's start/end by hand turns it into a plain clip. No motion graphics,
  colour correction, dialogue enhancement or self-evaluation yet (roadmap Stages 4–5).
- **Visual editing** (all off by default): B-roll only from your own media library (no stock search,
  nothing generated); split-screen boxes are static (no following a person who moves) and there is no
  active-speaker highlight; no beat-synced cuts; motion needs an FFmpeg that evaluates `scale` per
  frame (checked at run time; skipped otherwise — verified with FFmpeg 6.1 on Linux and the Windows app's FFmpeg 6.0
  on Windows Server 2022/2025).
  The general face analysis (640 px proxy) misses faces smaller than about a tenth of the frame width;
  split-screen samples at 960 px for that reason, the single-subject reframer does not yet.
- **Caption accuracy** is automatic. Uncertain and sensitive words are flagged for review, but
  nothing is corrected automatically; check flagged words before publishing. No translation.
- **Local language models on a CPU are slow** (1–3B models: seconds for short answers, ~1 minute
  for memory extraction) and noticeably weaker than cloud models: titles can be generic and
  second opinions often disagree. Long AI tasks run in the background, but a busy main worker
  delays other background work (posts due at their time, live streams and model downloads run
  beside it); add a GPU, use a cloud model, or run more workers. Easy jobs go to a
  small model without thinking (on by default); the speed-up was checked against a fake model server,
  not timed with real models on a real PC.
- **Error report**: it holds log *files* (the Windows app writes one per part) and the last lines the
  API process logged. In a Docker install the workers log to the container output, so their lines are
  only in the report as job errors and job steps (`docker compose logs` has the rest).
- **Analytics and learning need time and data**: platform analytics arrive with a delay
  (YouTube Analytics typically 1–3 days), Instagram no longer reports impressions for Reels, and
  an experiment needs at least 8 published videos per arm before it concludes. Until then the
  Learning Center shows only correlations, labelled as such.
- **Learning from 👍 / 👎 is deliberately small**: it re-weights the same ten local scores within
  fixed limits, sets a preferred length and adds topic hints. It can't teach CLIPFORGE something none
  of the scores measure, and it needs at least 3 👍 and 3 👎 before it changes what to look for.
- **Scores are heuristics**: the 10 "potential" scores rank moments within a video; they are not
  view predictions.
- **Music, B-roll and logos** come only from the owner's own library (rights confirmed). There is
  no stock media library.
- **Live ingest**: SRT only (RTMP isn't offered because FFmpeg's RTMP listener does not check
  stream keys), 4 concurrent sessions per main worker, OBS or another SRT-capable encoder. On
  Windows, WSL forwards TCP but not UDP to `localhost`, so SRT ingest from the same PC needs WSL's
  mirrored networking (Windows 11 22H2+) or a server.
- **Watched folders** are checked every minute (no instant file-system events), take a file once
  it has stopped changing, and on Windows read `Videos\ClipForge` through WSL's file sharing,
  which is slower than a Linux disk for very large files.
- **Chat time phrases** cover the common forms ("tomorrow at 6pm", "Friday 9:30", "on 25 November
  at 18:00", "in 2 hours", "every day at 6pm"); unusual wordings are not understood — use the
  date picker. Bare hours 1–7 are read as afternoon/evening. CLIPFORGE always repeats the exact
  time it understood.
- **Backups** cover the database and memory, not rendered media files (snapshot the data volume
  or use S3 with versioning). Local-volume storage can't be shared between servers; multi-server
  setups need S3 storage.
- **One organisation per installation**, English interface, no native mobile app (the web app
  works on phones).
- **WhisperX is not in the Docker images** (it brings PyTorch and GPU libraries); run it in its own
  environment on the host.
- **Frontend tests** are a browser smoke test (`frontend/e2e/smoke.mjs`) rather than a full UI
  test suite; the API behind every page is covered by the backend tests.

## Environment notes from the build

- Building llama.cpp from source was not permitted in the build environment, so local models were
  served with the official Ollama image instead (supported in `docker-compose.yml` as the
  `local-ai` profile).
- Docker Hub rate-limited anonymous pulls during the build; images were pulled through Google's
  Docker Hub mirror (`mirror.gcr.io`). This affects only how the build machine fetched base images.
