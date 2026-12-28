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
  Windows): every address CLIPFORGE calls exists on the real YouTube, Instagram, Facebook and TikTok
  and answers a fake sign-in with "refused", and CLIPFORGE turns each real answer into
  *Reconnect the account*. That proves the addresses and the sign-in handling, not that a real video
  is accepted. Deleting a never-finished Facebook Reel is best effort (the Reel is never posted either
  way).

## Platform rules (by design, not bugs)

- **TikTok**: apps that haven't passed TikTok's audit can only post privately (and TikTok may require
  the account itself to be private); *Send to my TikTok inbox* (default) works for every app — you
  finish posting in the TikTok app. Such a draft shows *in your TikTok inbox* until TikTok reports it
  posted; CLIPFORGE asks for a week, so a draft posted later than that keeps that label. TikTok and Instagram offer apps no trending feed, so Full
  automation reads trends from YouTube only.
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
  out, not bypassed, The channel upload limit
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
- **Connecting is free but takes a few minutes per platform**: Google, Meta and TikTok only let registered apps
  post, so you make a small app of your own there once. Meta and TikTok rename their buttons now and then.
- **Facebook**: the app must be switched to *Live*, or only you see its posts. **TikTok**: videos arrive in your
  TikTok inbox, you tap *Post*. **LinkedIn, Threads and Bluesky** have no free automatic way here.
- **The free connections were tested against stand-ins** for Google, Meta and TikTok, not with real accounts.
- **The paid way (Zernio, hidden)** sends finished Shorts through another company's servers.
- **Google's Personal mode** lets only the Google account that made the file sign in. For several
  channels under different Google accounts, set up a Google project (the longer way in the same window).
- **Posting it yourself**: CLIPFORGE can't see such a post, so its statistics aren't read. The phone code
  needs the phone in the same Wi-Fi as the PC.
- **Instagram and Facebook sign-in with your own app need an HTTPS redirect address** (TikTok too, unless
  *Return straight to this computer* is on);
  installations on `http://localhost` use the shared static sign-in page
  (`https://tahameo.github.io/moey-tool/connect.html`, from `deploy/oauth-relay/connect.html`). It
  only works once GitHub Pages is switched on for the repository (see ONE_CLICK_CONNECT.md); until
  then CLIPFORGE sees that the page isn't there and doesn't offer it (it checks again every 10
  minutes), so the set-up asks for your own `https://` address instead. Every platform still needs
  its app registered once with that address. Google Desktop-app clients need
  nothing extra.
- **Google apps in *Testing*** get sign-ins that end after 7 days; CLIPFORGE warns before. A Personal mode
  file doesn't have that limit.
- **YouTube API quota**: 100 uploads and 100 searches a day, and 10,000 units for everything else
  (about 504 per Short with captions and a thumbnail).
- **Instagram** has a rolling 24-hour publishing limit and no caption-file upload (captions are
  always burned in).

- **A TikTok test upload leaves a draft in your TikTok inbox**: TikTok's API has no way to upload
  without either posting or sending it to the inbox. Only you see it; delete it in the TikTok app.
- **A YouTube test upload uses one of the day's 100 uploads** and about 50 quota units. Use *Quick check*
  (1 unit) for routine checks.

## Functional limits

- **0.12.0.** *Look it over* measures; it doesn't know what you meant. It can miss something or name a thing you wanted that way. *Failed tries out* cuts what sounds like the same sentence begun again:
  watch the result once. The free translator makes mistakes, above all with idioms and names. RAW photos: the finished picture the camera stored in the file is used, the sensor data isn't developed. Print PDFs are in CMYK
  without the profile of a certain printer, so colours can differ a little. Photoshop files are saved with pixel layers, not with editable words. HDR videos are read, not written. No pictures from
  words, plug-ins or working on one project as a team. Not tried: real accounts on YouTube, Instagram, Facebook and TikTok with the new free way, RAW files and HDR videos straight from a camera or phone (only made ones).
- **0.11.0.** *Take something out* is clean for small things and quiet backgrounds; a large thing with a shadow, or one that touches another thing, can leave a soft
  smear: select a little more, or do it twice. *Hide faces* found every face people could see in 40 test photos, and covered two things that were no faces; it was tuned
  on the same photos, so look at the result before you post it, above all when somebody's safety depends on it. *Remove background* on a video shows its exact edge in the still picture and in
  the export, not while it plays. *As long as the video* needs a song with a beat; the places where it jumps can be heard in some songs, so listen once. *Translate* needs a connected AI model. Clips can be kept together (*Ctrl + G*), but not opened as a project inside the project. There is no
  picture made out of words (generative fill), no print colours (CMYK), no drawing with vectors and no plug-ins. Without a graphics card, playing several videos at once
  can start late: the last picture stays until the next is there.
- **0.10.0.** *Which moments become clips* is better, not perfect: in a blind test without a connected AI model, 14 of 100 clips were still weak, and
  6 of 100 with one. The first seconds are the weakest point. *Original enough?* is an estimate; YouTube, Instagram and TikTok decide for themselves, and
  TikTok's rules were not checked. *Hinglish captions* spell about 88 of 100 English words right (list not seen before); rare words and names are
  written by sound, and words that the speech recognition misheard stay wrong. *Remove* in the Editor can leave a slight smear on a busy background.
  *Follow* stops at a cut and says so. A simple Full HD project takes a little longer to export than it lasts (4 processor cores), one with many layers much longer. A project open in two windows can only be saved from one of them; the other
  one is told.
- **0.7.15 production fixes have limits.** *Hide subtitles that are already in the video* finds
  centred subtitles in the lower part of the picture. A "text on black" interview card (the spoken
  words shown in the middle of a still card) is recognised and CLIPFORGE's captions are left out, but
  the card is shown whole, so its text stays as small as in the source; slides and other text in the
  middle of a moving picture are not recognised, so CLIPFORGE's captions then repeat them: turn
  *Burn captions into the video* off for such videos. *Frame far-away speakers closer* enlarges at
  most 1.43x (the picture would get soft beyond that), so a speaker who sits very far away is shown
  from the waist up rather than head and shoulders; it works on one tracked speaker, not on wide
  shots of several people. A square video is widened to 4:5 over a blurred fill only when its
  speaker is large; a small speaker is cropped to 9:16 instead. An "um" that runs straight into the
  next word is kept rather than cut (cutting it would clip the word); with *Remove filler words* on,
  it is still left out of the captions. Pauses shorter than *Shorten pauses longer than* (0.5 s by
  default) are kept: a fast speaker may have few pauses to remove. *Sharpen enlarged picture* cannot
  bring back detail that is not in the source: a 1080p landscape video still gives a softer 9:16
  Short than a 4K one, and the edit copy is at most 1080 on the short side, so a 4K source is also
  enlarged after cropping. *Motion effects* with *Pacing* add about 30 % to the render time.
  *Clean up the voice* reduces steady noise (hiss, hum, air conditioning), not music or other voices.

- **0.8.4 speaker split-screen** reads mouths, not voices: a hand before the mouth, a laugh or chewing can be taken for
  talking, and people facing away are not followed. Two people must be visible in at least 60 % of the clip.
- **0.8.4 dubbing** is a new voice, without voice cloning or lip-sync, in English, Hindi and Urdu. The translation is as good as
  the connected AI model; a much longer translation is spoken faster, and what still doesn't fit is reported on the clip.
- **0.8.4 Hinglish** follows common spelling rules and a word list; rare names can come out differently from how you type them.
- **0.8.4 looking at the clip**, and finding a named scene in a video without speech, need a connected model that accepts
  pictures. Without one the clip is only measured and the liveliest parts are used; the project says so. Tested with recorded
  answers, not with a live model.
- **Assistant** (0.8.5): it hears its name only while CLIPFORGE is open in a tab, and noise can hide it. Calls were tested with
  computer voices played into the browser, not in a real room. Short words are sometimes misheard; it then asks again. Without
  an AI model it knows small talk and CLIPFORGE's own tasks, nothing more.
- **0.9.0 LinkedIn, Threads, Bluesky; new videos of your own channel; what works for others; Kick; what viewers replayed**: tested against
  local copies of what these services document, **not against the real sites**. Kick often refuses downloads by programs; then download the
  video yourself and attach the file. YouTube shows what was replayed only for videos with enough views.
- **0.9.0 captions in another language, better titles, summary and trailer** need a connected AI model. Without one the captions stay in the
  spoken language (the clip says so), and titles and descriptions are made of the video's own sentences, which are plainer. No captions yet
  in Chinese, Japanese, Korean, Thai and Hebrew.
- **0.9.0 cuts for Premiere Pro and DaVinci Resolve**: checked against the file format, not opened in the two programs. The moving frame, effects and
  music don't come along.
- **0.9.0 music made by the tool** is simple background music, not songs. There are no tracks by other musicians.
- **0.9.0 big words that belong to the video itself** (a meme text over a person) can be cut at the side when the picture follows the person.
  Use *Adjust → The part of the picture → whole* for that clip.
- **0.9.0 failed tries** are found by their words. A try with quite different words stays; use *Edit by words* for it.
- **Not in the tool**: a version in the browser without installing, a phone app, several people in one account, made-up presenters who speak,
  a copy of your own voice, lips that follow another language, eye correction, whole film scenes made by AI.
- **0.8.8 Clip Doctor**: YouTube only, and only your own Shorts. Tested against a local copy of YouTube's documented API with real videos,
  speech recognition and rendering, **not on a real channel**. YouTube gives no graph for Shorts with very few views; then only the words are
  judged. A finished Short from elsewhere is cut as it is, so its burnt-in captions stay, and the cuts are heard in its music. Whether a new version gets
  more views is YouTube's and the viewers' decision; two posts on different days can't prove a cause.
- **0.8.8 questions about the app**: without an AI model it answers by matching words and sounds. Four sets of questions were written by
  somebody who had not seen its answers, and after each set it was taught what it had missed. At the first try it answered 47 of 100, 35 of
  60, 15 of 40 (harder ones, mostly complaints) and in the last set 35 of 50 right at once; in the last set 5 more were offered ("do you
  mean …?"), 7 got a wrong answer and 3 none. So about three of ten new questions still miss: ask in other words. Hinglish goes wrong most
  often.
- **0.8.8 when it speaks**: it judges by the words whether you have finished. A pause of about a second after something that already sounds like a
  whole question is taken as the end; go on talking and it stops. Measured with computer voices in a browser, not in a real room.
- **0.8.7 template pictures**: the people are made by AI and their lips do not follow the words exactly; your own video keeps yours.
- **0.8.6 commands by voice**: English is heard best, then Hindi. Urdu sentences spoken by the computer voice we test with were mostly
  heard wrongly; how well a person's Urdu is heard was not tested. A misheard Hindi command is compared by its sound with what the
  assistant can do; when that fails, say it another way or type it.
- **0.8.6 people in rows**: the same person can show in two rows for a moment when two rows need them both. More than six people are shown
  as before. In a walking video, where people come and go, faces can still leave the picture. A facecam without a clear edge can be missed;
  the video is then shown whole.
- **0.8.6 pictures**: made by rules, not by a model that understands the photo. WOFF2 fonts and font collections (TTC) can't be read.
- **0.8.5 orders to the assistant**: clear orders are understood without a model; a sentence it cannot read goes to the connected
  model, and a small one (3 billion parameters) can misread long orders. On a PC without a graphics card an answer in open talk takes
  many seconds, longer while a video is being made; orders stay immediate. The assistant deletes nothing.
- **0.8.5 memory of the assistant**: without an AI model it understands clear sentences about birthdays, dates, family, likes, home,
  work, channel and goals, and "remember …"; other things said in passing are not noticed. In a call a name can be written down
  the way it was heard. Reminders are mentioned when you talk to it, they do not ring.
- **0.8.5 templates**: files of CapCut and other apps can't be opened. A template measured from a video gets its layout, caption
  colours, pace and colours; the font is not recognised, and a caption box can be missed. Your own font files can be added since 0.8.6.
- **0.8.4 WhatsApp and Telegram** were tested against recorded answers, not with a real phone. WhatsApp: 24 hours after your
  last message, 50 messages a day, videos up to 16 MB on the free connection.
- **Not built: eye contact correction** (moving the eyes in a video so they look at the camera).
- **0.8.3 decides by rules.** The kind of picture (speaker, screen, scenery, still) comes from two looks a second; an
  unusual video can be read wrong, and *Editing style* then has to be chosen by hand. Scene texts are words that were said:
  a misheard word is drawn as it was heard.
- **0.8.3 language check**: Hindi and Urdu sound alike to the recogniser, so what Settings say is kept between those two. A
  video that switches languages keeps the language in Settings. Name the language in the request to be sure.
- **0.8.3 videos without speech** are cut by movement, shots and loudness, not by meaning: check the clip before you post it.
- **0.8.3 free photos** were tested live only with NASA; Wikimedia Commons and Openverse with recorded answers.
- **0.7.20 styles and on-screen text have limits.** *Auto* picks a style from simple signals (speech
  speed and energy, words about money or tech, a funny moment); it can pick a calmer or livelier style
  than you would, and you can always choose one yourself. On-screen text is found when it stays put
  through the clip (a name strip, a title); text that moves or changes (a scrolling ticker, a slide
  show) is not, and a caption may still cover it. Designs and Looks (Customize theme) change the app's design
  through its shared parts (sidebar, cards, buttons, fields, headings); a few small elements keep
  their original shape. A clip whose render failed now says so with the reason and a *Try again*
  button; the cause itself (memory, a damaged source) still has to be fixed or retried. The macOS-style
  and Windows 11 designs imitate those systems' look with CLIPFORGE's own logo (no company logos are
  used). Transitions only appear where a clip skips content, so a clip cut from one continuous
  stretch of speech has none.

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
- **Visual editing** (off by default, except split-screen): B-roll from your own media library, Pexels (your key) or free photo
  collections (photos, not videos; the free search can pick a wrong picture); split-screen boxes are static (no following a person who moves) and there is no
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
- **B-roll and logos** come only from the owner's own library (rights confirmed). Music: from there, or made by the tool (0.9.0). There is
  no stock music library.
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
