# CLIPFORGE for Windows — installer

`ClipForge-Setup-0.7.50.exe` (latest) installs CLIPFORGE on Windows 10 (1809 or later) and Windows 11 as an
ordinary Windows app: **no Docker, no Linux, no WSL, no administrator rights, no sign-in**. Download
it, double-click it and follow the steps — see [docs/WINDOWS.md](../../docs/WINDOWS.md).

- SHA-256: see `ClipForge-Setup-0.7.50.exe.sha256`. The previous installers, `ClipForge-Setup-0.7.40.exe`, `ClipForge-Setup-0.7.30.exe`, `ClipForge-Setup-0.7.20.exe`, `ClipForge-Setup-0.7.15.exe`,
  `ClipForge-Setup-0.7.0.exe` and `ClipForge-Setup-0.6.0.exe`, are kept next to it (installing 0.7.50 over them keeps
  your videos and settings); older ones remain in the git history.
- Not code-signed: Windows SmartScreen may show "Windows protected your PC" — choose
  *More info → Run anyway*. Signing it needs a code-signing certificate from the publisher.
- Rebuild after changing CLIPFORGE: `installer/windows/build.sh` (on Linux with `nsis` and Node.js 22).

## Tested

**0.7.50** was built with `installer/windows/build.sh 0.7.50` from commit 94e74c2 (SHA-256
4696119ec99d7e70161840e13fd24ca958dff9b4a76c5e057789c06336bf4750). Plan, review, then edit (shown on each clip);
colour grading (Auto correction measured per clip, looks, your .cube LUTs, sliders); the person cut out on every
frame with mood backgrounds (blur, black-and-white world, dim, dreamy, warm, cool); stock B-roll from Pexels with
your key; a better timeline (handles, sentence snap, zoom, words under the player, keys); About: how a Short is
made, our promise, open-source credits. Checked end to end on this machine with the real app (API + worker): an
uploaded video became 2 clips (both passed QC) with their plans, reviews and colour corrections, and one clip was
made again from Adjust in another style. Backend suite: 660 passed, 6 skipped. **Not yet run on real Windows**:
this build was not pushed.

**0.7.40** was built with `installer/windows/build.sh 0.7.40` from commit f6c69e5 (SHA-256
6859bed2393d7ddefb21e4257636b858474a2624ce1390130298ccda75e59287). Hook and re-hook text never on a face; clip
length Auto (the whole engaging part, up to the platforms' Shorts limit) or ~20/30/45/60 s; a podcast camera
(slow drift on the speaker) and focus moments (background blurs, speaker sharp); generated explainer cards
(B-roll); Podcast Cinema style; a timeline on the video page (play the source, mark a stretch and clip it, or
Auto); Adjust on a clip changes its style and add-ons only. Memory: all zooms of a clip in one filter (a podcast
clip went from 13 GB to ~1-2 GB). Checked on the app packed in this installer (Linux): version 0.7.40, all pages
open, the timeline plays the source and seeks, a stretch can be marked. Backend suite: 655 passed, 6 skipped; real-
video rounds 14-16 (the last: 5/5 clips passed QC). **Not yet run on real Windows**: this build was not pushed.

**0.7.30** was built with `installer/windows/build.sh 0.7.30` from commit 9c806ed (SHA-256
4d011e88e7080150358e25a0b4af60f47fde8c734c71497802168599bf394f14). Pause, resume and cancel a video from its card
in the chat (a pause stops the download or render at once; resume carries on); four more caption motions (Bounce,
Typewriter, One word, Hollow fill) and three editing styles (Punch Word, Typewriter Story, Hollow Pop); a Sound
section where every built-in sound can be played; words behind the speaker redrawn only where they appear; the
About page tells the story of why CLIPFORGE exists. Checked on the app packed in this installer (Linux): version
0.7.30, all pages open without an error, sounds play from Settings. Backend suite: 648 passed, 6 skipped; 15 rounds
of real-video tests (the last: 6/6 clips passed QC). **Not yet run on real Windows**: this build was not pushed.

**0.7.20** was built with `installer/windows/build.sh 0.7.20` from commit d582b99 (SHA-256
df8573c80a869dc50399c1095b2fd41ae643a023784e59f53a86b24ce74ade4b). Video editing gets its own page (above
Schedule): editing styles with Auto and your own style files, 20 caption fonts with glow / neon / lightning /
glass effects, font motion (Apple smooth, Rise), words behind the speaker (placed where the head hides least,
only the bottom of the letters tucked behind it), bottom blur and dark fade, sound effects (Kenney CC0, or
your own), keyword icons (Noto Emoji), transitions, **Animations** that follow the words (counter, tick,
cross, arrows, step badge, burst) and clips that **end when the moment is over**. New whole-app designs in
Appearance (Glass, Studio, Minimal, macOS-style, Fluent, Terminal). Clips that fail to render show
"Failed" with a Try again button instead of staying on "Rendering…". Checked on the app packed in this
installer (Linux): version 0.7.20, the menu pages open, the Animations section shows and a change survives
a reload. Backend suite: all passed except the 4 tests of "off by default" stages, which were updated for
the new default-on moment step and then passed; 14 rounds of real-video tests (the last: 7/7 clips passed
QC). **Not yet run on real Windows**: this build was not pushed.

**0.7.15** was built with `installer/windows/build.sh 0.7.15` from commit 10cfe75 (SHA-256
ea78cec0f56a0103b71a7b353bc61bf003402bd844b95247ac941f235215acb5). Better-made Shorts (see
`docs/STYLE_GUIDE.md`): the "Signature" caption style (one line, the spoken word in yellow, at most one
green word, never on a face, no "um"/"uh"), the speaker tracked and framed closer, subtitles already in the
video framed out, pauses and "um"s cut on the waveform, an evened-out and cleaned-up voice at −14 LUFS
(AAC 320 kbps), light sharpening of the enlarged picture, a progress bar, and the founders titled
"Founder" on About. New switches in Settings → Clips (*Progress bar*, *Sharpen enlarged picture*,
*Clean up the voice*, *Sharper Shorts from 1440p and 4K videos*, and others). Checked on the app packed
in this installer (Linux): version 0.7.15 and "Founder, CLIPFORGE" on About, "Co-founder" nowhere, all 13
menu pages open without an error, the new switches show with their defaults and a change survives a
reload. Backend suite: 616 passed, 6 skipped; 8 rounds of real-video tests (15/15 clips passed QC in the
last). **Not yet run on real Windows**: the *Windows installer* workflow runs on GitHub after a push,
and this build was not pushed.

**0.7.0** was built with `installer/windows/build.sh 0.7.0` from commit 7e71579 (SHA-256
c7a00dc36c53f9640c9cac5e03a23742d46509dc94b6dc95c7eee9c00745473c). Sharper and faster Shorts, nothing
removed: **Keep the original picture** (H.264 videos are not encoded again: preparing about 4× faster,
a third less detail lost), **Smooth camera** (speaker-following frames glide instead of stepping),
**Best picture quality for Shorts** (x264 medium, CRF 18) and a **time bar** on every video being made
(time left, ready-at time, each step). *Faster speech recognition* is there but off: it lowered
accuracy on Urdu. Figures in `docs/TEST_RESULTS.md`. Checked on the web app packed in this installer:
all 13 menu pages open without an error, the time bar shows on a running video, About shows 0.7.0, a
new switch survives a reload. Backend suite: 586 passed, 6 skipped; frontend type check and production
build pass. The *Windows installer* workflow on real Windows Server 2022 and 2025 ([run 48800061033](https://github.com/TAHAMEO/moey-tool/actions/runs/48800061033)) passed every check: install, start, update, uninstall, the Edge click-through, the real-platform check and the spoken-video pipeline.

**0.6.0** was built with `installer/windows/build.sh 0.6.0` from this source (SHA-256
a970251fe5b2db5bd4d4b8271f772eb642e6f24d979b20c80f913a9303eafe8c). A new look; nothing that worked
before was changed or removed (only the version number and the screens below). **Apple-style
finish:** glass cards, soft light behind each page, smoother motion and colour icon tiles in the menu,
in light and dark mode. **New "C" logo** (menu, browser tab, Windows shortcut and setup). **Your name
and picture** in the menu (*Edit profile*). **About** (below *Settings*): the logo, the version, what
CLIPFORGE does and its founders Abdul Ahad and Taha Amin with their pictures. **Customize theme**
(above *Settings*): looks (*ClipForge*, *Spatial*, *Aurora*), moods (*Hopeful*, *Fired up*,
*Sunshine*), your own two colours, **your own pictures as the background** (up to 6, with *Blur* and
*Fade*), 10 icon styles (including iOS 26's *Liquid glass*, *Tinted* and *Graphite*), 3 fonts and 3
kinds of motion, with *Back to default*; kept in the browser (see `docs/USER_GUIDE.md`). Checked on
the web app packed in this installer: every page in the menu opens without an error; every look,
mood, icon style, font and motion applies, a picture becomes the background, choices survive a
reload and *Back to default* resets them; About shows 0.6.0 and both founders' pictures; no file is
missing. The frontend type check and production build pass; the backend suite passes (572 passed,
1 skipped). The *Windows installer* workflow passed every check on real Windows Server 2022 and 2025
([run 48667310857](https://github.com/TAHAMEO/moey-tool/actions/runs/48667310857)): install, start,
update and uninstall; the Edge click-through now also opens *Customize theme* and *About* (the
founders' names); the real-platform check, the spoken-video pipeline and the account test all passed
again. YouTube again refused GitHub's servers ("confirm you're not a bot"). Details:
`docs/TEST_RESULTS.md`.

**0.5.9** was built with `installer/windows/build.sh 0.5.9` from this source (SHA-256
2870b3ae55fafc1198f1d71823124c3a3dfb368eb6c56e67167e8f726a4fe32e). Two new features; nothing that
worked before was removed. **Get started:** five steps from install to your first post (add a video,
make Shorts, connect an account, press *Test*, publish) on Brain Chat, the Dashboard and its own
page, with a counter in the menu. Each step ticks by itself when it really happens, says when
something is under way or needs you (a video that failed, an account to reconnect, a test that
failed) and has a button for what to do; you can hide it (it stays under *Get started*). It replaces
the Dashboard's old *Get set up* card, which showed a Docker command to Windows users and had no
*Test* step. **What happened today:** one page per day (in the menu; *Today so far* on the Dashboard)
with what was posted, what didn't work, why and what to do — *Reconnect*, *Retry* and the like — plus
the Shorts made, what's coming up and Full automation; ◀ ▶ open earlier days, and Brain Chat answers
"what happened today?". The last account test now stays next to the account. The
backend suite passes (541 passed, 6 environment-only skips; the guide and report tests again after the
last fix: 21 passed). The *Windows installer* workflow passed every check on real Windows Server 2022
and 2025 ([run 47638996369](https://github.com/TAHAMEO/moey-tool/actions/runs/47638996369)): in Microsoft Edge a fresh install showed *Get started 0 of 5* (next:
*Add a video*); a video attached in Brain Chat made 2 Shorts and the guide ticked *Add a video* and *Make
Shorts* by itself (*2 of 5* in the menu); *What happened today* listed the 2 Shorts; Brain Chat answered
"what happened today?" with a link to the report; *Test* on the real TikTok (fake sign-in) showed *Last
test failed* on the account, TikTok's answer in *Press Test* and *Reconnect TikTok* under *Needs you*.
Everything in 0.5.8 passed again: the real-platform check, a Dailymotion link made 2 Shorts in 226 s, a
spoken video made 2 Shorts in 181 s without AI and 263 s with Ollama, and install, update and uninstall.
YouTube again refused GitHub's servers ("confirm you're not a bot"), so please try a YouTube link on your
own PC. Not covered: a real video posted to your accounts and a real graphics card. Details:
`docs/TEST_RESULTS.md`.

**0.5.8** was built with `installer/windows/build.sh 0.5.8` from this source (SHA-256
300428124254ee92484953982f508821cbc634566f684739e3e456010b878b67). Everything in 0.5.7, checked against
the **real** YouTube, Instagram, Facebook, TikTok and Pinterest without a real account: each of the 34
addresses CLIPFORGE uses to post was sent a fake sign-in on real Windows. All of them exist (none
answered "not found"), each platform refused the fake sign-in, and CLIPFORGE said *Reconnect the
account* every time. **Fixed:** a refused sign-in left the account showing *Connected* while every post
failed (it now shows *reauth required* and *Reconnect* on the dashboard); disconnecting a TikTok
account could fail with a server error; Facebook, Instagram and Pinterest statistics hid a refused
sign-in. The backend suite passes (521 passed, 6 environment-only skips). The *Windows installer*
workflow passed every check on real Windows Server 2022 and 2025
([run 47615752086](https://github.com/TAHAMEO/moey-tool/actions/runs/47615752086)): the real-platform
check; Edge rated a clip, saw it in *What you like*, saw the graphics-card note and ran *Test* on the
real TikTok (it said *Reconnect*); a Dailymotion link made 2 Shorts in 186 s; a spoken video made 2
Shorts in 181 s without AI and 274 s with Ollama; install, update and uninstall passed. Not covered:
a real video posted to your accounts (try *Settings → Accounts → Test → Test upload* on yours) and a
real graphics card. Details: `docs/TEST_RESULTS.md`.

**0.5.7** was built with `installer/windows/build.sh 0.5.7` from this source (SHA-256
eda393d6092b669f88f25e6e287f9a28e45b75274ce18651d1a03fef9e931372). Three new features; nothing that
worked before was removed. **Clip ratings:** *Like* / *Not for me* on each clip, with optional reasons;
new clips are picked with what you like (*Learning Center → What you like* explains it; a switch in
*Settings → Clips & editing* turns it off). **Faster Shorts:** an NVIDIA, Intel or AMD graphics card is
used only after a real test encode works (speech on an NVIDIA card only after a test in a separate
process), and a failure goes back to the processor at once; without a card, a faster x264 setting
(about 15% less encoding time, measured, with almost the same picture quality); a switch shows what is
used now. **Account test:** *Settings → Accounts → Test* runs a quick check (nothing uploaded) or one
6-second test upload that is never posted (YouTube private then deleted, about 1,650 quota units;
TikTok leaves a draft in your inbox that only you see), and explains any problem in plain words. The
backend suite passes (514 passed, 6 environment-only skips). The *Windows installer* workflow built a setup.exe from the same
source and passed every check on real Windows Server 2022 and 2025
([run 47582616556](https://github.com/TAHAMEO/moey-tool/actions/runs/47582616556)): the bundled FFmpeg
has all three card encoders and accepts their settings; with no card on those servers, CLIPFORGE
said so and made every test Short on the processor; the new database step ran; the app clicked through
in Microsoft Edge with no errors (a video attached in Brain Chat made 2 Shorts); a real Dailymotion
link made 2 Shorts in 185 s; a spoken video made 2 Shorts in 176 s without AI and in 264 s with Ollama;
install, stop, start, update and uninstall passed. Not covered: a real graphics card (those servers
have none), real test uploads to your accounts (checked against local copies of each platform's
documented API), and a YouTube link on your own PC. Details: `docs/TEST_RESULTS.md`.

**0.5.6** was built with `installer/windows/build.sh 0.5.6` from this source (SHA-256
fca4e38b609cd6d68015996a98c94b3c783fe17c2880579977b3c007e2f7919a). A new look for the whole app; every
page, button and feature works as before: a brand gradient for the main buttons, switches and logo, a
dark sidebar with the pages in two groups (same order), a new Brain Chat welcome, rounder fields and
cards, and a split sign-in page. Fixed along the way: a focused text field showed two outlines; on a
phone a new chat opened scrolled down (the welcome was cut off); the Settings section menu slid under
the phone's top bar; small grey text was hard to read (now 4.5:1 or more); and, rarely, a request passed
from the web app to the API failed with "500" (both closed idle connections after 5 seconds; the API now
keeps them 75 seconds). The payload was checked for the new design and `app/VERSION`. The backend suite
passes (475 passed, 6 environment-only skips). The *Windows installer* workflow built a setup.exe from
the same source and passed every check on real Windows Server 2022 and 2025
([run 47540063710](https://github.com/TAHAMEO/moey-tool/actions/runs/47540063710)): the installed app
clicked through in Microsoft Edge with the new look (a video attached in Brain Chat made 2 Shorts; Force
publish on the video page and in My Videos; every page opens; no console errors), a real Dailymotion
link pasted in Brain Chat made 2 Shorts in 155 s, and a spoken video made 2 Shorts in 186 s without AI
and in 274 s with Ollama. YouTube again refused GitHub's test servers, so please try a YouTube link on
your own PC. Details: `docs/TEST_RESULTS.md`. Not covered: real posting to
YouTube, Instagram, TikTok, Facebook and Pinterest (needs your accounts).

**0.5.5** was built with `installer/windows/build.sh 0.5.5` from this source (SHA-256
0bbdb0e994c7e0f46a08a8a35ad29809990f43660aa3da1d99dfc1dbe8101cee). A bug check, then tests on real
Windows in Microsoft Edge and with real video links. **Fixed:** a video downloaded from a link could
stop at *Preparing media* for ever (found on real Windows: a Dailymotion video stuck at 19% for 40
minutes) — ffmpeg's messages filled a pipe that was read only at the end; now they are read while it
runs, and an ffmpeg that makes no progress for 10 minutes is stopped with a message to press Retry.
*Force publish* with no account connected said "Force publishing 2 videos" and the posts then failed;
now nothing starts and it says what to connect ("Connect your YouTube channel in Settings →
Connections first."). Brain Chat: "don't force it" and "no need to force it" no longer force, a
question such as "did you turn force publish off?" no longer switches it off, "turn off the music" in
a force publish order no longer switches Force publish off, and "force publish all clips" means the
latest video's clips, not every video's. Editors no longer see Force publish buttons that only
work for an admin (until an admin switches it on). The shared sign-in page is offered only while it is
online (until GitHub Pages is switched on, set-up asks for your own https address). Messages no longer
start with "RetryableError:", a downloaded video gets its real title instead of "Dailymotion video
x5kesuj", and the browser tab has the CLIPFORGE icon. The payload was checked for the new code and
`app/VERSION`. The backend suite passes (474 passed, 6 environment-only skips). The *Windows
installer* workflow built a setup.exe from the same source and passed every check on real Windows
Server 2022 and 2025 ([run 47484510248](https://github.com/TAHAMEO/moey-tool/actions/runs/47484510248)),
including the new tests: the installed app clicked through in Microsoft Edge (a video attached in
Brain Chat made 2 Shorts; Force publish on the video page and in My Videos; every page opens), a real
Dailymotion link pasted in Brain Chat made 2 Shorts in 206 s, and a spoken video made 2 Shorts in
115 s without AI and in 153 s with Ollama. YouTube refuses GitHub's test servers ("Sign in to confirm
you're not a bot"), so a YouTube link could not be tried there — please try one on your own PC. Not
covered: real posting to YouTube, Instagram, TikTok, Facebook and Pinterest (needs your accounts).

**0.5.4** was built with `installer/windows/build.sh 0.5.4` from this source (SHA-256
f2cb53865590ff5a702f45ba69bfa3a522bebda3393ca0ab36908324339a80e5). Changes since 0.5.3: *Force publish* is
now easy to find — My Videos → *Force publish* → pick videos; on a video, a switch and ticks on the
clips; *Now* on any post in Schedule; a switch on the Dashboard; and in Brain Chat ("force publish all
my videos", "turn force publish off"). Pressing it switches the setting on (admins only).
Instagram, TikTok, Facebook and Pinterest set-up now shows **one sign-in address to copy**
(`https://tahameo.github.io/moey-tool/connect.html`) — nothing to host. New *Settings → About*:
version, and made by Abdul Ahad and Taha Amin. **Fixed:** a running Ollama is now used for every AI
job — before, only Brain Chat connected it by itself, so clips from a video were chosen without the
AI until it was connected by hand; and every request now saves its changes *before* it answers —
before, a quick next request could miss them (a new sign-in, an uploaded video), which could show as
*Please sign in* or "not found" errors (both found by the new real-Windows video test). The payload was checked for the new code, pages and
`app/VERSION`. The backend suite passes (456 passed, 6 environment-only skips). The *Windows installer* workflow built a setup.exe from the same source and passed every check on real Windows Server 2022 and 2025, including the new test that turns a real spoken video into Shorts with the speech model, once without AI and once with Ollama and a small model ([run 47452363827](https://github.com/TAHAMEO/moey-tool/actions/runs/47452363827)). Not covered: a real Instagram/TikTok/Facebook/Pinterest sign-in, and the shared sign-in page until GitHub Pages is switched on for the repository.

**0.5.3** was built with `installer/windows/build.sh 0.5.3` from this source (SHA-256
dfa1f7200d274766e8591e974c42e7450c00e4b1026db9086b59e35dc7b6a0a6). Changes since 0.5.2:
*Force publish* (Settings → Publishing; then tick clips on a video's page and press *Force publish
selected*): they go out now, ahead of other work, with no schedule and no CLIPFORGE daily limit, and
if YouTube's quota or upload limit is hit they wait for the reset and then go out by themselves.
YouTube quota saver (what used it, how many Shorts still fit, a warning, trend searches keep room for
waiting uploads). *Download error report* (Settings → Your data, and Diagnostics). A small fast local
model for easy AI jobs (titles, tags, chapter names). Also fixed: a post that had to wait now waits
until the right time instead of being retried every 5 minutes. The payload was checked for the new
code, pages and the `app/VERSION` file. The backend suite passes (449 passed, 6 environment-only
skips). The *Windows installer* workflow built a setup.exe from the same source and passed every check on real Windows Server 2022 and 2025 ([run 47086542246](https://github.com/TAHAMEO/moey-tool/actions/runs/47086542246)). Not covered: real YouTube uploads and a real small model in Ollama.

**0.5.2** was built with `installer/windows/build.sh 0.5.2` from this source (SHA-256
4615af36d5264abfd851e2b653732b9e50ff0cdfa2e3b2f4ee26a37901ff585a). Changes since 0.5.1: in Full
automation, with *Trending videos & Shorts* on, trending videos are now used first and your own
videos only fill the places left over (new switch *Use trending videos first*, on). Before this, your
own videos counted 1.5x and won. *Shortest trending video* now defaults to 20 s, so trending Shorts
are used. Previously most of them were skipped as shorter than 60 s. The payload was checked for the
new code and page. The backend suite passes (432 passed, 6 environment-only skips; automation tests: 17 passed). The *Windows installer* workflow built a setup.exe from the same source and passed every check on real Windows Server 2022 and 2025 ([run 46317783206](https://github.com/TAHAMEO/moey-tool/actions/runs/46317783206)). Not covered: real trending data and real posting (they need your YouTube API key and accounts).

**0.5.1** was built with `installer/windows/build.sh 0.5.1` from this source (SHA-256 in
`ClipForge-Setup-0.5.1.exe.sha256`); the payload was checked for the new Full automation code and
page. The backend suite passes (430 passed, 6 environment-only skips; the automation tests on the
final code: 15 passed). The *Windows installer* workflow built a setup.exe from the same source and,
on real Windows Server 2022 and 2025
([run 46305236528](https://github.com/TAHAMEO/moey-tool/actions/runs/46305236528)), ran every check
listed for 0.5.0 below — silent install, no sign-in, hidden console windows, 60/90 fps and square
renders, caption/motion/B-roll/split-screen clips, live stream, `config.env` repair, stop, start,
update and uninstall — all passed. Not covered: Windows 10/11 desktop editions, real trending data
and real posting (they need your YouTube API key and accounts).

**0.5.0** was built with `installer/windows/build.sh 0.5.0` from this source (SHA-256 in
`ClipForge-Setup-0.5.0.exe.sha256`). The *Windows installer* workflow built the same setup.exe and,
on real Windows Server 2022 and 2025
([run 46268266758](https://github.com/TAHAMEO/moey-tool/actions/runs/46268266758)), installed it
silently, answered without sign-in, and with the FFmpeg 6.0 it ships: hid the console window of every
child process, kept a 60 fps video at 60 fps, rendered 60 and 90 fps clips (cuts checked on the
waveform) and made the 60 fps upload copy, showed a square video through the 4:5 window, rendered the
caption, motion, B-roll and split-screen clips, took a live stream, repaired a locked `config.env`,
then stopped, started, updated and uninstalled it. Not covered: Windows 10/11 desktop editions, real
TikTok/Facebook/Pinterest posting, and the first real speech-model download.

**0.4.1** was built with `installer/windows/build.sh 0.4.1` (NSIS 3.09, Node.js 22) from the merged
source: CLIPFORGE 2.0 stages 1–3 **and** the "Permission denied: config.env" setup fix (one installer
for both — the two separate 0.4.1 builds made earlier were replaced by this one). Its contents were
checked (the SID-based lock and repair in `desktop.py` and the launcher, the editorial and visual
modules, migration 0007, the new web app). The backend test suite passes (347 passed before the merge;
the setup fix's own tests pass after it). The *Windows installer* GitHub workflow builds the same
setup.exe from this source and, on real Windows Server 2022 and 2025, installs it silently, answers
without sign-in, uploads a video, renders real clips with the app's FFmpeg 6.0 — including motion
effects, a B-roll cutaway, split-screen and the new caption styles — locks `config.env` the way 0.4.0
did and checks the app and the launcher repair it, then stops, starts, updates and uninstalls it.
Not covered: Windows 10/11 desktop editions, and the first real download of the 1.6 GB speech model.

**0.4.0** was built from this source with `installer/windows/build.sh`, and the same app (backend,
workers and the standalone web server inside the installer) was run in its Windows-app mode
(`clipforge desktop run`) on Linux and driven in a real browser: a 54 MB and a 1.5 GB video
uploaded through the web app with progress (both hung before at 10 MB); a project that had failed at
transcription was retried and went through transcription, highlights, rendering and packaging; a
download showed size, speed and time left; Local AI found a (simulated) Ollama, downloaded a model
with progress and connected it, and the assistant re-cut and re-rendered a clip from a chat request.
The backend test suite passes. The *Windows installer* GitHub workflow installs this setup.exe on
real Windows Server 2022/2025 and now also uploads a 30 MB video in pieces through the web app and
checks the Local AI page; it runs when this change is pushed. Not covered: Windows 10/11 desktop
editions, and real downloads of the speech model and of Ollama models (blocked in the build
environment; both use their publishers' official download APIs).

**0.3.x:** the same kind of `setup.exe` installed silently on real Windows Server 2022 and 2025
machines in GitHub Actions, run
[44980699387](https://github.com/TAHAMEO/moey-tool/actions/runs/44980699387): CLIPFORGE answered on
http://localhost:3000 without a sign-in; database, FFmpeg, workers, memory and downloader all OK;
listening on 127.0.0.1 only; stopped and started again; updated in place keeping its data; and
uninstalled.

## Changes in 0.5.1 (Full automation: trending videos as a source)

- **Full automation can now use the trending videos and Shorts themselves** (switch on *Trending
  videos & Shorts* on the Full automation page): YouTube's trending chart, your niche searches and the
  week's most viewed Shorts. The hottest videos on trending topics go first; music videos and videos
  under a minute are skipped (both are settings), and each run says what it skipped and why.
- **Credited, and you OK each one:** every Short made from another creator's video names the creator
  with a link in its description, and waits under **Waiting for your OK** on the Full automation
  page — one click on **Approve** posts it at each account's best time, **Skip** drops it. Creators you
  add to **Creators who allow clipping** (and Creative Commons videos) can post by themselves once
  you allow that.
- Without *Publish by itself*, automated Shorts now wait for your approval (they were left as drafts).
- Hashtags like #shorts, #viral and #fyp no longer count as trending topics.

## Changes in 0.5.0 (owner feedback round: quality, local AI, skills, platforms, Full automation)

- **No more black windows** while videos are processed: every tool CLIPFORGE starts runs hidden.
- **Cleaner cuts:** every cut is checked on the audio so no word is clipped; very short pieces are
  joined or removed. **Smoother Shorts:** no zoom jump in the first 2 seconds or where nothing was
  cut, a steadier auto-framing start, and zoom effects that stay centred on the person (they used to
  drift to the top-left) with sub-pixel smoothness.
- **Frame rate:** videos keep their own rate (up to 60 fps); renders at 30, 60 or 90 fps (platforms
  get a 60 fps copy of a 90 fps render — they play at most 60). Vertical Full HD videos stay 1080×1920.
- **Square videos and close-ups** are no longer blown up: shown through a wider 4:5 window over a
  blurred background (Settings → Clips & editing → Framing).
- **Local AI that finishes:** thinking mode on, a 15-minute limit per answer on a laptop CPU (was
  90–240 s, which made it give up), and a list of what it did. **Brain Chat can change any setting**
  (with Undo); spending money and publishing without asking still ask first.
- **Editing skills:** 42 built-in skills the AI follows (hooks, story, comedy timing, clean cuts,
  captions, titles, every platform…), a Skills page to switch, rewrite or add your own.
- **TikTok, Facebook Pages and Pinterest** publishing; guided one-time setup with copy-paste steps
  and one relay page for every HTTPS-only sign-in; several accounts per platform.
- **Downloads** from TikTok, Facebook, Twitch (past broadcasts, clips), Pinterest, X, Vimeo, Reddit and
  Dailymotion, up to Full HD.
- **Full automation:** reads trends, makes Shorts from videos you may use, posts different Shorts on
  each account at its best hours and learns what works (docs/AUTOMATION.md).

## Changes in 0.4.1 (CLIPFORGE 2.0, stages 1–3, and the setup fix)

- **Fixed: setup stopped with "Permission denied: …\config.env"** (and CLIPFORGE wouldn't start).
  Setup locked its settings file to the Windows user *name*; on some PCs that lock shut the owner
  out too. It now locks the file to the account's security ID (SID), checks the file can still be
  read, and undoes the lock if not. A file already locked this way is repaired automatically by
  setup, by CLIPFORGE and by the Start menu shortcut: just run `ClipForge-Setup-0.4.1.exe` again
  over the same folder. Nothing is lost (the file keeps its database password and keys).
- **Better speech recognition:** faster-whisper **large-v3-turbo** (about 1.6 GB; setup downloads it,
  falling back to `medium`; an existing `small` model keeps working until then). English, Urdu and
  Hindi, language detection ("auto"), "um/uh" detection with an optional *Cut um and uh*, protection
  against repeated or invented lines in silence. Hindi and Urdu captions now use fonts that have their
  letters, and Urdu reads right to left. Fixed: asking for "Urdu captions" made transcription fail.
- **Editorial modes:** every video is split into **chapters** first. **Perfect 30-second** shorts are
  built line by line (hook, context, development, payoff, clean ending); **Funny** clips run setup →
  punchline → laugh, only where real laughter follows a line. Ask in Brain Chat ("make 3 perfect 30
  second shorts", "find the funniest moments") or choose in *Settings → Editorial modes*. Each clip
  shows how it was built.
- **Local AI:** Qwen 3.5 9B is recommended for editing decisions (Qwen 2.5 7B with less memory); the
  AI's second look can now move a clip's start or end to include the question or payoff.
- **Visual editing (off until you switch it on in *Settings → Visual editing*):** smooth push-ins and
  punch-ins with a reason each, pacing, split-screen for two-person interviews, B-roll from your own
  licensed library, and two caption styles — *Word pop* and *Highlighter*.
- The installer downloads about 2.8 GB in total now (the bigger speech model).

## Changes in 0.4.0

- **Fixed: videos from your PC didn't upload.** The web server keeps only the first 10 MB of a
  request it forwards, so every real video upload hung. Videos (and media-library files) are now
  sent in 8 MB pieces, with a percentage and the size sent so far, a cancel button, and resume
  after a dropped connection. Tested with a 1.5 GB file.
- **Fixed: projects failed before or during rendering.**
  - *Retry from checkpoint* replayed the old failure instead of running the failed step again.
  - With no speech model installed, every video failed at transcription. The speech model is now
    faster-whisper (480 MB, about 1 GB of memory instead of the 1.8 GB / 5.5 GB Vosk model), and if
    setup could not download it, CLIPFORGE downloads it the first time a video needs it, with progress.
  - The speech model's memory is freed after transcribing, so rendering in the same worker has room.
  - A video processed again after storage clean-up "reused" files that were gone: rendering failed
    for every clip. Files are now checked and made again.
  - After *Re-render*, the clip's posts still pointed at the replaced video and were refused for
    publishing. They now use the new render.
  - FFmpeg and other programs' output, and text files, are read and written as UTF-8 (Windows'
    own code page broke on names and titles in other languages).
- **Download progress:** the job card and the Dashboard show the step running now: for a download,
  the size arrived, speed and time left (*120 MB of 260 MB · 5.2 MB/s · 35 s left*); for renders,
  how many clips are done. Direct links no longer stop after 10 minutes.
- **Local AI and the assistant:** *AI Connections → Local AI on this PC* finds Ollama (or LM Studio,
  Jan), connects it and downloads a recommended model with progress. Brain Chat's assistant then
  edits clips from plain language — "make clip 2 punchier", "cut the first 3 seconds", "karaoke
  captions on all clips", "why is clip 1 weak?" — and re-renders them. Specific edits work without
  any model. See [docs/WINDOWS.md](../../docs/WINDOWS.md#local-ai-free-on-this-pc).
- "Create the best Shorts from this upload" no longer reads as a request to publish.
- The live-stream listener stops correctly on Windows.

## Changes in 0.3.5

- **Fixed: rendering failed for every clip** ("Cannot select channel layout … format_out") — the
  Windows build of FFmpeg needed the output audio format spelled out. Every new build now renders a
  real clip on Windows before it is released.
- Shorts P3 (off until you switch it on): length chosen from the kind of clip, other openings for
  weak clips (with one-click Use), A/B tests of titles / first-frame text / text on frame one, and
  cost per clip and per published Short.

## Changes in 0.3.4

- Shorts, guardrails and feedback: a check against your last posts before anything is published
  automatically (another title option, or held for you), and early-retention feedback — viewed vs.
  swiped away, still watching at 3 s, replays — with flop flags, a ranking of what kept viewers, and
  YouTube Studio CSV import in the Learning Center. Off until you switch them on.

## Changes in 0.3.3

- Shorts, keep them watching: a re-hook at 20–25 s (quick zoom and a text line where a thought
  finishes), kinetic captions (big, a few words at a time, 1–3 power words pop), a transcript
  download for each clip, and 2–3 ranked title / first-frame options per clip with one-click "Use".
  All off until you switch them on in Settings → Clips & editing.

## Changes in 0.3.2

- Shorts: first-3-seconds hook score and fix (slow starts removed, first line within 1.5 s, bold text
  hook on frame one from the clip's own words), loop check (ends that flow back into the start, or a
  short blend), and clips with a weak opening held for your review. Switch them on in
  Settings → Clips & editing. Clips no longer fade in from black.

## Changes in 0.3.1

- Fixed: downloading or uploading a video failed with "storage error: key escapes storage root"
  (storage paths were checked as text with "/" — Windows uses "\\").

## Changes in 0.3.0

- Runs as an ordinary Windows app: Python, its own PostgreSQL (with pgvector), FFmpeg and Node.js,
  all from checksum-pinned packages, listening on this PC only. No Docker, Linux or WSL.
- No administrator rights needed; installs into your own folder.
- No sign-in: the browser on this PC is you.
- New **Schedule** page: every finished clip ready to schedule, upcoming posts by day (change or
  cancel), recently posted.
- Setup stops an older Linux-based CLIPFORGE (0.2.x) and offers to remove it.

## Earlier versions

- 0.2.3: the speech-model download shows progress.
- 0.2.2: checks that Windows can run WSL 2's virtual machine.
- 0.2.1: fixed "'wsl.exe' is not recognized" on 64-bit Windows.
