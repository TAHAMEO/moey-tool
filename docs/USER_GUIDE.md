# User guide

CLIPFORGE's pages: **Brain Chat**, **Dashboard**, **What happened today**, **My Videos**, **Schedule**,
**Full automation**, **AI Connections**, **Skills**, **Learning Center**, **Customize theme**,
**Settings** and **About** — plus **Get started** while you set up. Almost everything can be done from Brain Chat; the other pages show
the details and let you fine-tune.

## First steps: Get started

The first time you open CLIPFORGE (on a server, after creating the owner account), Brain Chat and the
Dashboard show **Get started**: five steps from install to your first post. Each step ticks itself
when it really happens, wherever you do it — you never tick anything by hand:

1. **Add a video** — paste a YouTube link, or attach a video file, in Brain Chat.
2. **Make Shorts** — say what you want, for example *Make 3 Shorts from this*. While they're made the
   step shows *In progress* with a **Follow it** button; if the video could not be made it shows
   *Needs you* with the reason and **Open the video**.
3. **Connect YouTube** — *Settings → Accounts*. Any platform counts (the step then says *Connect an
   account*); an account that needs signing in again shows *Needs you* with **Reconnect**.
4. **Press Test** — *Settings → Accounts → Test* (see *Testing an account*): **Quick check** uploads
   nothing. If the last test failed, the step says what it found. A Short that already went out also
   counts.
5. **Publish your first Short** — press Publish in My Videos, or say *publish clip 1*. The step shows
   Shorts waiting for your OK, a scheduled first post (*In progress*), or a failed one (*Needs you*,
   linking to *What happened today*). On YouTube, new posts are private (only you can see them) until
   you change it in *Settings → Publishing*.

**Worth doing too** (optional): turn on AI (*AI Connections*) and rate 10 clips with 👍 or 👎.

The menu shows *Get started 2 of 5* with a bar; it opens the **Get started** page with every step,
its details and its button. The **×** on the card hides the guide from Brain Chat and the Dashboard —
for you only (on a server each person decides for themselves) and it is remembered on every device;
*Get started guide* at the bottom of the menu brings it back. When all five are done the card says
*You're all set*. If everything was already done when you updated CLIPFORGE, it doesn't show at all.
When the speech model isn't installed yet, a note says the first video takes longer (it is downloaded
once, about 1.6 GB); on a server with automatic downloads switched off, admins get an extra first step
with the command to install it.

## Brain Chat

Type what you want in plain language. Examples:

| You say | What happens |
|---|---|
| `Make 3 Shorts under 40 seconds from https://youtu.be/…` | checks access, then finds, edits and packages 3 clips |
| `Turn this livestream into Reels https://www.youtube.com/live/…` | waits for an authorised live feed or the replay (see *Live streams*) |
| `Clips about pricing from https://www.instagram.com/reel/…` | focuses the selection on that topic |
| *attach a file* + `make 2 clips from this` | uses your upload (optional fallback) |
| `How's it going?` | status of running work |
| `How much have we spent?` | AI spend today and this month against your budgets |
| `How did my last videos do?` | performance from real platform analytics |
| `What happened today?` / `what did you post yesterday?` | the day in short: what went out, what didn't and why, what needs you — with a link to the full report (see *What happened today*) |
| `What have you learned?` | findings and running experiments |
| `Remember that my audience is mostly small business owners` | saved permanently; used in future work |
| `Forget that I like boxed captions` | shows matching memories to delete |
| `Approve clip 1 and 2` / `publish the best one to YouTube` | approval and publishing |
| `Publish clip 2 tomorrow at 6pm` / `post them every day at 18:00 starting Friday` | schedules posts for exact times (your browser's time zone) |
| `Make 3 Shorts from https://youtu.be/… and post them tomorrow at 9am` | makes the clips and, once approved, schedules them |
| `Process all videos in the Podcast folder: 2 shorts each, post one a day at 6pm` | watches that inbox folder with this recipe (see *Processing a whole folder*) |
| `Hold off posting for now` / `resume publishing` | switches publishing off/on (processing continues) |
| `Pause everything` / `resume everything` / `emergency stop` | automation controls (admins) |
| `Stop this video` / `pause this video` / `resume this video` | the video this chat is working on (see *Stop, pause and change running work*); Stop asks first |
| `Make 6 clips instead` | changes that video's clip count, reusing its transcript and analysis; asks first |
| `Give me a tip for Shorts titles` | answered by your AI connection and saved as knowledge |
| `Make clip 2 5 seconds shorter` / `cut the first 3 seconds of clip 1` | changes the clip and renders it again |
| `Use karaoke captions on all clips` / `remove the captions from clip 3` | new caption style (or none), re-rendered |
| `Rename clip 1 to "Stop undercharging"` | new title on the clip and its unpublished posts |
| `Clip 2 starts too slow, fix it` / `how can I improve these clips?` | the **assistant** (needs an AI model, see *Local AI*) decides the change, or explains each clip's weak points |

Every reply shows **What I did** (the steps taken) and cards: a production card with live
progress (*Checking access → Fetching source → Transcribing → Finding highlights → Rendering →
Ready*), approval cards with checkboxes, suggestions you can apply as defaults, and links. Under
the steps, the card shows the step running now with its own bar: while a video downloads, how much
has arrived, the speed and the time left (*120 MB of 260 MB · 5.2 MB/s · 35 s left*); while clips
render, how many are done.

**Attaching a video from your computer:** the paperclip uploads it in pieces of 8 MB with a
percentage (*45% · 820 MB of 1.8 GB*); the × cancels. A dropped connection resumes where it
stopped. Uploads of several GB work, up to the limit in `CLIPFORGE_MAX_UPLOAD_MB` (4 GB by default).

**The assistant.** Ask for changes to the clips of the project you're working on — shorter,
longer, a later start, another caption style, a new title, render again — or for feedback on
them. With an AI model connected (a free local one is enough, see *Local AI*), it reads your
request together with each clip's scores, length, captions and quality checks, decides what to
change and does it through the same steps as the buttons in My Videos; the reply says what it
changed and *What I did* shows which model understood it. Without a model, specific requests
(clip numbers, seconds, caption styles, quoted titles) still work, and *how can I improve…* lists
each clip's weakest scores. Settings it suggests for future videos are shown as a card for you
to apply. Viewers can ask; changing clips needs the editor role, pausing needs admin.

If a link can't be fully accessed, the card says exactly why and offers the simplest
alternatives (connect your account, add the original file, upload it, …). CLIPFORGE never
pretends: if it only had the transcript, the project says so and no video is rendered. See
[SOURCE_ACCESS.md](SOURCE_ACCESS.md).

## What happened today

One page for the day (in the menu; *Today so far* on the Dashboard shows the numbers and the most
urgent thing):

- **Needs you** (today only) — what to do now, most urgent first: emergency stop or pause switched
  on, publishing on hold, CLIPFORGE's background worker not running (so nothing is made or posted),
  accounts to reconnect, missed posts, Shorts waiting for your OK, less than 2 GB of free disk space.
  Each has a button that takes you there.
- **Didn't work** — every post or video that failed, with **Why** (the platform's or CLIPFORGE's own
  reason) and **What to do**, a button for it (*Reconnect*, *Open Accounts*, *Open the video*, …) and
  **Retry** where trying again makes sense. A post that failed several times is one line (*failed 3
  times*), and so is the same video tried more than once. **Retry** runs it again from where it
  stopped: the line leaves the list while it runs and comes back only if it fails again. If it worked
  another way (the post went out later, or another try of the same video was made), it stays in the
  list marked *Fixed*, so you can still see what happened.
- **Posted** — each Short that went out: where, when, *private* / *unlisted* / *draft in your TikTok
  inbox* (open TikTok to finish posting), views so far and a link to it. Drafts in your TikTok
  inbox are counted apart from posted Shorts until you post them.
- **Videos and Shorts** — videos added and Shorts made that day.
- **Coming up** (today only) — posts scheduled for the next 24 hours.
- **Full automation** — how often it ran, what it picked and why, and any run that failed.

**◀** and **▶** open earlier days (*Today* comes back). Days and times follow your browser's time
zone, and the page updates by itself. Routine background tasks (statistics, clean-up) are left out.
Anyone can read it; *Retry* needs the editor role. In Brain Chat, ask *what happened today?* or *what
did you post yesterday?*.

## My Videos

Every source you've sent, newest first, filterable by *In progress*, *Ready*, *Published* and
*Needs attention*. Open one to see:

- **Access** — the access state, reasons and alternatives.
- **Clips** — a player per format (9:16, 1:1, 16:9), the potential score with ten criteria
  (hook, clarity, emotion, novelty, information, completeness, visual, audio, relevance, platform
  fit) and the reasons it was chosen. Scores estimate potential from content signals; they are not
  view predictions.
- **Quality** — the automatic checks (format and codecs, resolution, frame rate, duration, file
  size, loudness and true peak, black frames) and
  captions to review: words the recogniser was unsure about or that are sensitive are listed with
  their time, so you can check before publishing.
- **Downloads** — MP4, SRT and VTT.
- **Do you like this clip?** — 👍 *Like* or 👎 *Not for me*, and optionally why (*Great start*,
  *Useful*, *Funny or emotional*; *Weak start*, *Cut off / no ending*, *Boring*, *Too long*,
  *Too short*, *Not my topic*, *Bad picture or framing*). New clips are then picked with what you
  like — see *What you like* below. Click the same button again to take a rating back.
- **Adjust** — change the start/end or the caption style and re-render.
- **Packages** — the YouTube title, description, tags and visibility, and the Instagram caption
  and hashtags. Edit, save, then **Publish…** (now) or **Schedule…** (an exact date and time —
  see *Scheduling* below). A video is marked *published* only after the platform confirms it
  (a new Pinterest Pin is read back from Pinterest first); uploading the same file twice is
  blocked. A TikTok draft sent to your TikTok inbox shows *in your TikTok inbox*, not published:
  open TikTok to finish posting it. CLIPFORGE asks TikTok about it for a week and marks it
  published (and starts collecting its views) once TikTok says it's posted. When the answer to "post it" is lost on the way back
  (a timeout, a server error), CLIPFORGE looks on Instagram or Pinterest for the post before it
  tries again, so a bad connection can't post a clip twice.
- **Results** — views, likes, comments and more as the platform reports them. Metrics a platform
  doesn't provide are listed as unavailable, never shown as zero.
- **Advanced diagnostics** — every access check and the job's timeline, shown when *Settings →
  Advanced → Show technical details* is on. Errors and the *Retry* button (which resumes from the
  last completed step) are always shown.

### Scheduling posts

Open **Schedule** in the menu. It has everything in one place:

- **Ready to schedule** — every finished clip. Press **Schedule…** and pick the date and time (or
  a quick pick such as *Tomorrow 18:00*), or tick several clips, press **Schedule selected** and
  space them out (*one every hour/day/week*).
- **Upcoming posts** — what goes out when, grouped by day, with **Change** and cancel.
- **Recently posted** — what went out in the last two weeks.

You can also schedule from a clip's package in My Videos (**Schedule…**), while approving, or in
chat ("publish clip 1 tomorrow at 6pm"). Times are in your own time zone.

- **Public YouTube videos** scheduled at least 15 minutes ahead are uploaded right away as
  *private* with that publish time, and **YouTube itself** makes them public — even if your
  computer is off by then. CLIPFORGE checks afterwards and only then marks them published.
- **Instagram** (its API cannot schedule) and **unlisted/private YouTube** videos are prepared
  about 10 minutes early and published by CLIPFORGE at the exact minute, so CLIPFORGE must be
  running then. If it wasn't (PC off), a post that would be more than 3 hours late (Settings →
  Publishing) waits for you instead: it shows *Missed its time* with **Pick a new time** and
  **Publish now**.
- **Change time**, **Publish now** and **Cancel schedule** are on the package. Edits saved before
  the time are used, also for videos already waiting on YouTube.
- Approvals can spread several clips out (*one per hour/day/week*); both platforms of one clip go
  out together. Daily limits are checked for the day you choose.
- **Schedule** and **Dashboard → Upcoming posts** list everything scheduled, and how each one goes out.
- *Hold publishing* keeps the times but nothing goes out (videos waiting on YouTube are switched
  back to private meanwhile); *emergency stop* cancels every schedule. *Pause* only stops
  CLIPFORGE's own work — posts already handed to YouTube still go live.

### Force publish (publish now, no matter what)

There's no setting to find first — using it switches **Force publish** on (an admin's OK is needed for
that; the switch is also on the **Dashboard**, on every video page and in Settings → Publishing):

- **My Videos → Force publish**, tap the videos (or **Select all**) and press **Force publish N** —
  every clip of those videos goes out;
- **on a video**: tick the clips you want (or **Select all**), press **Force publish selected**, choose
  the platforms and confirm — or press **Force publish** on one clip's package;
- **Schedule**: **Now** on any waiting or ready post, or tick several and press **Force publish N**;
- **Brain Chat**: *"force publish all my videos"*, *"force publish clip 2 to YouTube"*
  (*"turn force publish off"* switches it off);
- they go out **right away, ahead of everything else**: no schedule, no best hour, and CLIPFORGE's own
  daily limits (Settings → Publishing → *uploads per day*) don't apply to them;
- a **platform's own limit can't be skipped** — YouTube's daily API quota, your channel's upload
  limit, Instagram's 24-hour limit, TikTok's rate limits. A forced video then shows *Waiting for the
  platform's limit to reset* with the time of the next try, and **goes out by itself** after the
  reset (YouTube's quota resets at midnight Pacific Time; the channel upload limit is checked again
  every 4 hours). **Try again now** retries at once; **Stop** ends the force publish;
- forced videos still pass the quality checks first. *Emergency stop*, *Hold publishing* and *Drafts
  only* still stop them (the emergency stop also ends force publishing);
- a platform that isn't connected yet is skipped, and CLIPFORGE says so right away (*Connect your
  YouTube channel in Settings → Connections first*) instead of starting posts that can't go out;
- only an admin can switch Force publish on, so editors see the Force publish buttons once an admin
  has switched it on;
- Brain Chat only force publishes when you ask it to: *"publish them, don't force it"* or *"no need
  to force it"* publishes normally, a question (*"is force publish on?"*) changes nothing, and *"force
  publish all clips"* means the clips of your latest video (say *"all my videos"* for everything).

Posting many videos a day can get a channel reviewed for spam by the platform — force publish is for
when you've decided that a video must go out now.

### YouTube quota

Every YouTube upload uses about **2,100 units** of your Google project's daily API quota (10,000 unless
Google granted you more — set yours in Settings → Publishing). The Dashboard and Settings → Accounts
show the units left, **about how many more Shorts fit today**, what used the quota (uploads, caption
tracks, trend searches…), and a warning when the Shorts waiting to go out today don't fit. Uploads
that don't fit wait for the reset and then go out by themselves. Full automation's trend searches
stop early to keep room for the Shorts waiting today. When YouTube itself says the quota is used up,
CLIPFORGE believes it (its own count can differ, e.g. when another app uses the same Google project)
and tries nothing more until the reset.

### Processing a whole folder

**My Videos → Process a folder** runs one recipe over many videos:

- **A folder on this device** — choose a folder; every video in it is uploaded and processed as
  soon as it arrives (keep the tab open while it uploads).
- **Watch a CLIPFORGE folder** — choose a folder in CLIPFORGE's inbox (on Windows
  `Videos\ClipForge`; on a server the `inbox` folder next to `docker-compose.yml`). Videos
  already in it (optional) and every video you put there later are processed automatically. A
  file is taken only once it has stopped changing, so copying a large file in is safe. Your files
  are never changed unless you ask CLIPFORGE to move finished ones into a `Processed` sub-folder.

The recipe: what to make (plain language, like a chat message), clips per video, platforms,
what happens when clips are ready (*Keep as drafts*, *Ask me first*, *Post automatically*),
YouTube visibility and **posting times** — e.g. one clip at 09:00 and one at 18:00 every day,
lined up across all videos of the batch and skipping days that already reach your daily limit.
Duplicate videos are skipped. Each batch shows its progress on My Videos, with *Show its videos*,
*Pause*, *Resume*, *Stop watching* and *Cancel*.

You can also just tell Brain Chat: *"Process all videos in the Podcast folder: make 2 shorts each
and post one every day at 6pm"* (add *automatically* to post without asking). If the folder doesn't
exist yet, it tells you where the inbox is and which folders are there.

### Links from other creators

With **Settings → Sources → Download public YouTube and Instagram videos** on (the default),
CLIPFORGE downloads videos anyone can watch without signing in (with yt-dlp) when it can't get
your own original file. It never signs in, uses cookies or fakes its location: private,
members-only, age-restricted, paid and DRM-protected videos are reported, not worked around, and
Instagram posts that need a sign-in say so. **Only use videos you own or have permission to
reuse.** Clips from another creator's video are never published automatically — you confirm
them, with a reminder about rights.

## AI Connections

Add OpenAI, Google Gemini, Anthropic, any OpenAI-compatible endpoint or a local Ollama server.
Each connection is tested when added (it lists the models and asks for a one-word reply).

### Local AI on this PC

The card at the top of AI Connections sets up a free AI model that runs on your own computer, so
Brain Chat can understand anything you ask and the assistant can improve your clips — no API key,
no cost, nothing leaves the PC.

1. **Get Ollama** (free, for Windows, macOS and Linux) and open it; it runs in the background.
2. **Check again**: the card shows *Ollama is running* and its models.
3. **Download** a model: *Qwen 3 4B* (2.5 GB, about 5 GB of memory) is recommended for most PCs;
   *Qwen 2.5 7B* answers better but needs about 8 GB of free memory. The card shows the download's
   progress (size, speed, time left); when it finishes the model is connected by itself.

Once a model is connected, the card also sets how it works:

- **Think before answering** (on): models that can reason work the problem through first —
  better decisions, longer answers on a CPU. **Thinking length** sets how far.
- **Time limit per answer** (15 minutes): a model on a laptop CPU needs minutes, not seconds.
- **What Brain Chat may do**: *Full access* (change any setting and act; every change has
  **Undo**) or *Ask me first*. Spending money, publishing without asking, public or extra posts and
  deleting files sooner always ask first. Changes an AI model suggests apply at once only for how
  clips are made; anything about posting, sources, AI services or automation waits for your OK.
- **What it did lately**: each answer, how long it took, and whether it ran out of time.

LM Studio, Jan and a llama.cpp server are found too (*Use it*). On the Windows app a running
Ollama that already has a model is connected automatically the first time CLIPFORGE needs AI —
choosing clips, writing titles and chapters, or Brain Chat — with no restart.
Docker installs: start the optional server with `docker compose --profile local-ai up -d`
(`CLIPFORGE_OLLAMA_URL` points elsewhere if you run Ollama yourself).

- **On/Off** per connection; **Test** re-checks it; **Advanced settings** per model: use it or
  not, its role (*Best quality*, *Balanced*, *Fast & cheap*), exact prices, measured speed and
  reliability.
- **Routing & spending:** prefer local models, allow paid services, AI second look at clip
  choices, daily/monthly/per-video limits, and how many models give second opinions on important
  questions. Audio and video frames never leave your server; only text (your messages, relevant
  memories, transcript excerpts, titles) is sent to the AI services you connect.
- **Usage this month:** calls, tokens and cost per model.

CLIPFORGE picks a model per task automatically and moves to the next connection if one fails or
runs out of credit; a failing connection is paused briefly and retried later. Without any AI
connection CLIPFORGE still works: transcription, analysis, editing and captions are local, and
titles come from templates.

## Full automation

The **Full automation** page runs CLIPFORGE by itself: every few hours it reads what's trending
(YouTube's trending chart, your niche searches and the week's most viewed Shorts, Pinterest Trends),
finds videos about those topics (your own; if you switch them on: the **trending videos and
Shorts themselves** — used first, before your own — Creative Commons videos and creators who allow
clipping, always credited),
makes Shorts from them, and — if you let it — publishes them across your accounts, giving each
account different Shorts that fit its topics, at its best hours. Shorts made from other creators'
trending videos always wait under **Waiting for your OK**: one click on **Approve** posts them,
**Skip** drops them. It learns from your own numbers which topics and hours work. Every run lists
what it found, chose and skipped, and why. Switching it on (and letting it publish by itself) always
asks first; pause and the emergency stop work as everywhere. Details: [AUTOMATION.md](AUTOMATION.md).

## Skills

The editing know-how the AI applies: 42 shipped skills (hooks, story, comedy timing, clean cuts,
framing, captions, titles, one per platform, posting strategy) plus your own. Switch skills off,
rewrite them, add your own (or describe one and let the AI draft it), and apply a skill's
recommended settings in one click. In Brain Chat: “make a skill: gaming clips always end on the
kill cam”. Details: [LOCAL_AI_AND_SKILLS.md](LOCAL_AI_AND_SKILLS.md).

## Learning Center

- **What you like** (top of *Insights*) — what CLIPFORGE learned from your 👍 / 👎, in plain
  sentences: the kind of moment it now looks harder for (or counts less), your preferred clip length
  and the topics it treats as more (or less) relevant. It needs a few ratings first: at least 3 👍
  and 3 👎 before it changes *what to look for* (or the same reason picked twice), 3 👍 before it
  uses their length. Changes are small and capped (at most 1.5× more or 0.67× less weight on one
  criterion), use only the same ten local scores, never change clip boundaries or quality checks,
  and stop at once when *Settings → Clips & editing → Learn from my 👍 / 👎* is off. A strategy test
  that sets its own length keeps it.
- **Insights** — performance per platform (median views, engagement, best videos), *findings*
  (patterns in your results, labelled *Pattern (correlation)* until tested), and a table of every
  published video's latest numbers. *Analyse now* runs the analysis immediately (it also runs
  every 6 hours). Dismiss findings you disagree with.
- **Strategy & tests** — experiments (a share of new clips uses a candidate strategy chosen at
  random so the comparison is fair) and every strategy version; older versions can be made
  active again.
- **Memory** — everything CLIPFORGE remembers about you and its own notes. Search, correct,
  delete, add, or export everything as JSON.
- **Knowledge** — answers from AI models kept for reuse. Important questions get a second
  opinion from a *different* model; disagreements are shown and both answers can be compared.
  Mark answers correct or wrong.

## Customize theme

How CLIPFORGE looks, in the menu just above *Settings*. Every choice shows at once on every page,
in light and dark mode, and is kept in this browser (another PC or browser keeps its own).
**Back to default** at the top puts everything back as it was.

- **Look** — *ClipForge* (the usual look), *Spatial* (glass, like Apple Vision Pro) and *Aurora*
  (slowly moving colour light).
- **Mood** — *Hopeful* (for a low day: dark blue with a warm sunrise), *Fired up* (red and orange)
  and *Sunshine* (warm yellow and pink).
- **Your own look** — choose a main colour and a glow colour, how strong the glow is, or one of five
  ready-made pairs.
- **Your picture** — *Add a picture* (JPG, PNG or WebP; up to 6) puts your own photo behind every
  page; click one to use it, ✕ to remove it. The app's highlight colour is taken from the picture.
  *Blur* and *Fade* keep text easy to read. Pictures stay in this browser and are never uploaded.
- **Icons** — how the menu's page icons are drawn: *Colour tiles* (Apple's default), the three iOS 26
  looks *Liquid glass*, *Tinted* and *Graphite*, then *Line*, *Bold*, *Light*, *Duotone*, *Gradient*
  and *Classic* (the icons before 0.6.0).
- **Font** — Inter, Geist or Plus Jakarta Sans.
- **Motion** — *Smooth*, *Lively* (a little spring) or *Snappy* (faster). If Windows is set to show
  fewer animations, CLIPFORGE moves less whatever is chosen here.

Your name and picture in the menu (bottom left): click **Edit profile**.

## About

The CLIPFORGE logo, the version, what CLIPFORGE does, its founders **Abdul Ahad** and **Taha Amin**,
and this PC's details.

## Settings

| Section | |
|---|---|
| Publishing | Ask me first / Publish automatically / Drafts only; **Force publish** (see above); your YouTube API quota; platforms (YouTube Shorts, Instagram Reels, TikTok, Facebook Reels, Pinterest); time zone; late-post limit; daily limits per platform; YouTube visibility, playlist, caption track; Instagram feed sharing; TikTok inbox drafts or direct posts (privacy, comments, Duet, Stitch); Pinterest link to the full video; made-for-kids |
| Accounts | Connect or disconnect YouTube, Instagram, TikTok, Facebook Pages, Pinterest and Google Drive with one click (sign-in on the platform's own page in a pop-up); several accounts per platform with a default; the Pinterest board; **Test** on each account (see *Testing an account* below); a guided one-time set-up (copy-paste steps) if this copy doesn't have the platform's app built in — see [ONE_CLICK_CONNECT.md](ONE_CLICK_CONNECT.md) |
| Sources | Download public videos (on/off): YouTube, Instagram, TikTok, Facebook, Twitch past broadcasts and clips, Pinterest, X, Vimeo, Reddit, Dailymotion — up to Full HD |
| Clips & editing | Clips per video, length range, formats, caption style and languages, burned-in captions, silence removal, cuts checked on the audio, shortest piece between cuts, zoom, frame rate (same as the video / 30 / 60 / 90), framing of square videos and close-ups, loudness, licensed music; **Shorts** switches (all off until you turn them on); **Learn from my 👍 / 👎** (on); **Use the graphics card** (on — see *Faster Shorts* below); **Keep the original picture**, **Smooth camera**, **Best picture quality for Shorts** (on), **Faster speech recognition** (off) — see *Sharper Shorts* below; **Read each clip once**, **Speech threads**, **Keep the app quick while videos are made**, **Keep one processor core free** — see *A quicker app* below; score and fix the first 3 seconds, hold weak openings for review, make clips loop, re-hook at 20–25 s, kinetic captions, save each clip's transcript, 2–3 title and first-frame options, check against my last posts, early-retention feedback, length by kind of clip, other openings, A/B tests |
| Brand | Channel name, accent colour (highlighted caption word), watermark and its position |
| Live streams | Create live sessions and get the SRT address for OBS |
| Media library | Music, sound effects, B-roll, logos and original masters — only files you confirm you have the rights to |
| Automation & safety | Pause, emergency stop, per-integration switches, storage clean-up |
| Account & security | Password, people and roles (owner), activity log (admins) |
| Your data | Export everything, export memory, back up now, **download error report**, delete all content (owner) |
| Advanced | Technical details, system diagnostics and the error report |

### Testing an account

*Settings → Accounts → Test* next to a YouTube, Instagram, TikTok, Facebook or Pinterest account:

- **Quick check** — makes sure the saved sign-in still works and the platform still lets
  CLIPFORGE post (it reads the channel, Page, board, Instagram account type and 24-hour limit, or
  TikTok's privacy options). Nothing is uploaded; it costs 1 YouTube quota unit.
- **Test upload** — sends one 6-second test video the same way a Short is sent, but nobody else
  ever sees it: YouTube uploads it as *private*, checks it, then deletes it again (about 1,650 of the
  day's quota units; refused when fewer are left, and if YouTube won't delete it you get the link to
  delete it in YouTube Studio); Instagram processes it but it is never published; the Facebook Reel
  is never finished (so never posted) and is then deleted; Pinterest processes it but no Pin is made;
  TikTok puts it in your TikTok inbox as a draft that only you see (delete it there — TikTok has no
  way to upload without that).

The result lists each step with ✓ or ✗ and says what to do about a problem (for example
*Reconnect the account*, *Pick the board*, or *switch the Instagram account to professional*). A
lost sign-in marks the account *reauth required*; a working test clears that mark.

The last result stays next to the account (*Test passed 2h ago* or *Last test failed just now*; point
at it for the details) and in *Get started*. Reconnecting the account clears a failed result.

The same happens without a test: when a platform refuses the saved sign-in while posting or reading a
video's numbers (for example after you removed CLIPFORGE's access in the platform's settings), the
account shows *reauth required* in Settings and *Reconnect* on the dashboard, instead of *Connected*.
Click **Reconnect** next to the platform. A missing permission is reported in the post's error but
doesn't change the mark. Disconnecting an account always works, even if the platform can't be reached.

### Faster Shorts (graphics card)

With *Settings → Clips & editing → Use the graphics card* on (the default), CLIPFORGE encodes
Shorts and the edit copy on an NVIDIA (NVENC), Intel (Quick Sync) or AMD (AMF) graphics card and
runs speech-to-text on an NVIDIA card (CUDA) — but only after a real test on your PC works. If
anything fails on the card, that video is redone on the processor at once and the card is not used
again until CLIPFORGE restarts, so a Short is never lost to a driver problem. The line under the
switch shows what is used right now; the error report includes it too. Without a working card the
processor encodes Shorts with x264: with *Best picture quality for Shorts* on (the default, 0.7.0)
the careful *medium* preset at CRF 18, otherwise the *faster* preset (about 15% less time for the
encoding step).

### Sharper Shorts, smoother camera, and a time bar (0.7.0)

Four switches in *Settings → Clips & editing*; the first three are on by default, and turning one
off brings back the way 0.6.0 worked. Measured figures are in [TEST_RESULTS.md](TEST_RESULTS.md).

- **Keep the original picture** — when a video is already H.264 (most YouTube, phone and screen
  recordings), its picture is kept as it is instead of being encoded again: preparing takes about
  a quarter of the time, and Shorts lose a third less detail. The file is checked first (format,
  size up to 1080p, steady frame rate, no damage); any other video is encoded as before. Downloads
  pick H.264 when it comes in the same size.
- **Smooth camera** — when the frame follows a speaker, it glides at sub-pixel steps instead of
  jumping a few pixels at a time.
- **Best picture quality for Shorts** — the processor encodes Shorts with more care (a little
  more time, clearly sharper picture). No effect when the graphics card encodes.
- **Faster speech recognition** (off) — the Whisper engine recognises several parts of the speech at
  once. Measured: about twice as fast on Urdu but with about 45% more word mistakes; on English as
  accurate but only ~4% faster. Kept off so accuracy never drops; if it fails, the usual way is used.

While a video is being made, its card shows **how long is left** and **when it will be ready**, with
a bar for each step (download, prepare, speech, picking clips, rendering, titles). The first estimate
is a rough one; after a few videos it is learned from how fast your computer really was.

### A quicker app while videos are made (0.8.0)

Four settings in *Settings → Clips & editing*, all on (or *Automatic*) by default; turning one off
brings back the way 0.7.0 worked. Measured figures are in [TEST_RESULTS.md](TEST_RESULTS.md).

- **Read each clip once** — faces, shot changes and the cover picture come from one read of the clip's
  video instead of three, and the read is kept for the clip's other shapes and re-renders. Shorts are
  framed the same way or better: faces on slides, logos and badges no longer count, and a speaker who
  looks away for a moment stays framed instead of the whole frame being shown small. If the read
  fails, the clip is made the older way.
- **Speech threads** — how many processor cores recognise speech. *Automatic* uses the cores less one,
  but never fewer than 4 (on a 4-core PC that is all four, as before: leaving one free made speech
  recognition about 30% slower there).
- **Keep the app quick while videos are made** — video work runs at a lower priority, so clicks and
  typing answer at once; it still uses the whole processor when you are not using the app.
- **Keep one processor core free** — on PCs with 6 or more cores, video work leaves one core for the
  app and your other programs. The last two take effect the next time CLIPFORGE starts.

Also new, with nothing to set:

- Job cards in Brain Chat stop asking the server once their video is finished; running ones get their
  updates over one live connection per browser tab instead of asking every 2 seconds each.
- Before a download or preparation starts, CLIPFORGE checks there is room on the disk (about 2.5 times
  the video's size) and says how much is missing instead of failing half-way.
- Before an update changes the database, a backup is made (listed in *Settings → Data* with
  `before-update` in its name).
- Error messages never show program internals or folder names; the full details stay in the error
  report (*Settings → Data → download error report*).
- Long videos: the search for clips covers the whole video, every 10 minutes of it alike (before, on a
  3-hour talk it could stop around the 90-minute mark).

### Better picture and sound (0.8.1)

Five switches in *Settings → Clips & editing*, all on; turning one off brings back the way 0.8.0 worked.
Each one measures the clip first and does nothing to a clip that doesn't need it. Measured figures are in
[TEST_RESULTS.md](TEST_RESULTS.md).

- **Standard colour for every Short** — videos from phones that film in HDR (HLG or HDR10) no longer make
  grey, washed-out Shorts: their colours and brightness are converted to the standard every app and
  phone shows (BT.709), and so are wide-colour, older TV-standard and full-range videos. Every Short
  says it is BT.709, so phones and players show it as it was made. Only videos that need converting
  take longer to prepare. If a conversion fails, the video is prepared as in 0.8.0 and the job log
  says so.
- **Steady shaky video** — each clip's camera shake is measured first. A shaky handheld clip is
  stabilized, and its picture comes a little closer (5–12% in our tests): it is cropped once, never
  twice, so it loses no more detail than that. Steady clips, fast pans and walks are left exactly as
  they are (stabilizing a pan would fight it and still leave most of it). Only shaky clips take longer
  to render (12 seconds of video: about 5 seconds more). The job's details say what was measured and
  done (*Stabilized: shake 2.10% of the picture, about 0.11% left*); a clip that can't be stabilized is
  rendered without it.
- **Clean up speech** — background noise under the speech (hiss, hum, fans, traffic, a room's rumble) is
  taken out on this computer, by a small noise-removal model (DeepFilterNet3), and harsh "s" sounds are
  softened. Each clip is measured first: a recording that is already clean (the noise 20 dB or more under
  the speech) keeps its own sound, and so does a clip with music, laughter or applause, which the noise
  remover would take for noise. It takes about a second per clip. The job's details say what was done
  (*Speech cleaned: background noise 13 dB under it, lowered by up to 20 dB*). Speech recognition still
  listens to the original sound.
- **Exact loudness** — each Short's finished sound is measured first and then set to the loudness target
  in a second pass (−14 LUFS unless you changed it: what YouTube, TikTok and Instagram play at), so every
  Short ends within a few tenths of a decibel of it and loud and quiet moments keep their balance. Adds a
  second or two per Short.
- **Finish the picture** — a dark clip (dark overall and with nothing bright in it) is brightened, as a
  longer exposure would, by up to 2 times; a night scene or a stage with bright lights is dark on purpose
  and is left as it is. A grainy clip is cleaned of its grain, and a picture that is enlarged for the Short
  (a vertical crop of a 1080p or smaller landscape video is) is sharpened a little. Measuring takes 1–4
  seconds per clip (longer for a very high-bitrate camera file); the finishing adds about 5 seconds to a
  10-second Short, 15 when grain is cleaned. The job's details say what was done (*Picture: brightened
  1.70x (it was dark)*).
- **Check and fix every Short** (on) — every Short is checked when it is made for a black or frozen picture,
  missing or clipped sound, captions or text under the apps' own buttons and captions, and a face cut by the edge
  of the picture. Captions are moved inside the safe area before the Short is made; the rest is fixed by making
  the Short again (black in the video with no one speaking is cut out, sound that dropped out or a picture that
  went black is made the 0.8.0 way, a cut face is framed again), and the new Short is kept only when it is
  better. The clip's quality checks show the result and the job's details say
  what was found and done. A problem that is in the video itself (a still slide, a fade to black) is shown, not
  "fixed".

### Stop, pause and change running work (0.8.0)

Every video's card in Brain Chat has its own buttons, and the chat box is never blocked by running
work: paste the next link while the first video is still being made. CLIPFORGE works on one video at
a time, so the new card shows **In line: #2** until the one before it is done.

- **× (Stop)** in the card's corner asks first: *Stop this? Download 45%*, with **Stop** and **Keep
  going** (Esc or a click elsewhere means Keep going). Stop ends the download or the processing within
  about 2 seconds and removes the half-made files; the card then shows *Stopped* with **Start again**.
  While a video downloads you can tick **Keep what's downloaded to resume later**: Start again then
  continues the download from where it stopped instead of starting over.
- **Pause / Resume** — Pause stops the running step and keeps everything finished so far; Resume
  continues from there (a download from what it has, speech recognition from its next part, rendering
  from the clip it was on). A video waiting for your approval has nothing running, so it has no Pause.
- **Change…** — the clip count, the shortest and longest clip, captions on or off, B-roll and the spoken
  language. CLIPFORGE reuses what is already done: a new count or length only chooses the clips again
  (clips that are still chosen keep their videos; only the new ones are rendered), captions or B-roll
  render the clips again, and a new language recognises the speech again. *3 clips → 6 clips* is one
  click on **6**. While the video is still being downloaded or prepared, the change is simply used when
  it gets to the clips. Once any of its posts is approved, scheduled or posted, Change… is refused:
  change single clips in My Videos instead.
- **Details** — how long each step took, the log, which files were made and how much space they take,
  and (in the Windows app) **Open folder**, which shows the video's Shorts in Explorer.
- **Running work** at the top of the sidebar lists every video and job still going, with its progress,
  Pause or Resume, its ×, and **Stop all** (which asks first). Posts waiting for their scheduled time,
  housekeeping and videos waiting for your approval are not in it, and Stop all leaves them alone.
- In chat, *stop this video*, *pause this video*, *resume this video* and *make 6 clips instead* do the
  same for the video this chat is working on. Pause and Resume happen at once; Stop and a change show
  the same question as the buttons first. Asking (*should I stop this video?*) or saying *don't stop
  the video* changes nothing.

### Choosing the clips (0.8.0)

- **Spoken language** — *Auto* is the default. CLIPFORGE listens to 5 short parts spread over the video,
  decides its language once and recognises all of it in that language (Settings → Clips → *Detect the
  spoken language once per video*). A saved transcript is reused only when it was made in the same
  language with the same speech model. **Change… → Transcribe again** (or *transcribe this video
  again* in chat) makes a new one. YouTube posts get the real language: title and description
  language, audio language and the caption track.
- **Speech model for Urdu** (Settings → Clips) — Urdu speech is recognised by *Urdu Whisper turbo*, a
  Whisper model trained for Urdu: on our Urdu test it got 13.6% of words wrong where the standard model
  got 19.8% (0.7.0: 24.3%), at the same speed (details in [TEST_RESULTS.md](TEST_RESULTS.md)). It is
  downloaded once (3.2 GB) the first time an Urdu video needs it, and the video's card shows the download.
  **Stop** and **Pause** work during it. A download that stops carries on from where it was next time,
  unless you stop the video without keeping what was downloaded. Each file is checked, then converted on
  your PC (4.6 s on our build machine, using about 1.7 GB of memory), and 1.6 GB is kept. It is used only
  for Urdu. If the download fails, the standard model is used and the card says so. To download it ahead
  of time: `clipforge download-models --whisper-model urdu-whisper-turbo`. Choose *Standard* to never
  download it.
- **Ask for what you want** — say it in chat with the link: *only the money clips*, *funny moments*,
  *the stories*, *advice*, *only the best*. CLIPFORGE favours clips of that kind (*Looking for what you
  asked: funny moments* in the card). With *only*, it makes only the clips that fit, and says so when
  nothing in the video does (*Nothing in this video clearly fits “funny moments”, so these are the
  closest clips*). *Only the best* keeps just the strongest few.
- **Formats** — *quick clips* means 15–30 s, *one-minute clips* 60–90 s, *an extended cut* 3–5 minutes
  (over 3 minutes is posted as a regular YouTube video, not a Short). The same three are the *Lengths*
  buttons under the length fields in Change… and in Settings → Clips.
- **Smarter clip finder** (on) — scores every stretch of the talk on its own words in English, Urdu,
  Hindi and Roman Urdu (stories, advice, opinions, facts, humour, screen talk that makes no sense
  without the screen). With an AI model connected, the best **30** (*Candidates the AI reviews*,
  5–60) are rated by a written rubric: hook, makes sense on its own, payoff, emotion, novelty,
  quotable. The rating also moves a clip's start or end to a whole sentence when needed. Off: the
  0.7 finder.
- **Why this clip** — on each clip in My Videos, the button under the video shows the score bars, the
  AI's rubric scores with its one-line reason, how well the clip fits what you asked for, its
  length, speaking pace and audience reactions.
- **Trim fillers** — with *Cut um and uh* on, *Also cut “matlab”, “yaani”, “acha”, “you know”* removes
  those words too, but only where they stand alone between pauses or commas (*matlab* inside a
  sentence, where it means something, stays).
- **Clean starts and ends** — clips start where a thought starts and end at the end of a sentence; with
  *Make clips loop* (Shorts) the ending also flows back into the opening.

### Small things that save time (0.8.0)

- **Ctrl+K** (⌘K on a Mac), or *Search or jump to…* at the top of the side bar (the magnifier on a
  phone), opens the command bar on every page. Type a page, a setting, one of your videos or an action
  (*pause automation*, *dark mode*, *check for a new version*, *update the downloader*, …) and press
  Enter: the first match is chosen. Paste a video link and the first choice is *Make Shorts from this
  link*: Brain Chat opens and sends it. Under *Ask or search*, last, what you typed can go to Brain Chat
  as a question or to the Settings search; when nothing else matches, Enter asks Brain Chat.
- **Search in Settings** — the box at the top of Settings. It hides every setting that doesn't mention
  all the words you type and marks the words in the rest; the list on the left shows only the sections
  left. Esc or the ✕ clears it.
- **What to do** — when work fails (a video's card in Brain Chat, the video's own page, a message in the
  corner), *What to do* says what to try and has a button to the right place, for example *Open
  Sources* when the downloader needs an update.
- **Undo** — a message after a change (a setting, a model, a skill, a schedule, a title you picked, a
  memory, a review, the active strategy, …) has *Undo* for 9 seconds; pointing at the message keeps it
  open. Undo puts back what was there before. These can't be undone: deleting, *Publish now*,
  rendering again, *Change…*, the emergency stop, disconnecting an account, changing your password,
  and *Forget* on a memory of the brain (one that isn't yours). Deleting a video, removing a file from
  the media library and the emergency stop ask first.
- **Tell me when work finishes** (Settings → Advanced → *On this computer*; off until you turn it on) —
  a Windows notification when a video's Shorts are ready or need your review, when a video fails, when
  an AI model has downloaded and when the downloader is updated, while CLIPFORGE is in the
  background. With CLIPFORGE in front, a message in the corner says it instead (in Brain Chat the
  video's card shows it). Turning it on asks the browser's permission. It works while CLIPFORGE is open
  in a window or tab.
- **Clip this?** (same place; off until you turn it on) — come back to CLIPFORGE with a YouTube,
  TikTok, Instagram (or other supported) video link copied and a *Clip this?* button appears;
  *Make Shorts* sends it to Brain Chat. The browser asks once whether CLIPFORGE may read the clipboard.
  It is read only when CLIPFORGE comes into view, only checked against video addresses, offered once for
  each link, and nothing is kept or sent unless you press the button.
- **New version** — Settings → Advanced shows your version and the newest one, with its notes, a
  download button and its SHA-256. Owners and admins see a bar at the top when a newer CLIPFORGE is out
  (*Not now* hides it until the next one). To install: download, close CLIPFORGE and run the installer
  over it; your videos, settings and accounts stay. CLIPFORGE looks once a day (*Look for a new
  version once a day*, on): it asks GitHub for the newest version number and PyPI for yt-dlp's.
  Nothing about you or your videos is sent (the request only says it comes from CLIPFORGE's update
  check), and nothing is installed by itself.
- **Downloader** (Settings → Sources) — sites change how their videos load, and a newer yt-dlp usually
  fixes a link that plays in your browser but fails in CLIPFORGE (the error says so). *Update the
  downloader* gets the newest yt-dlp from PyPI, checks it against its published checksum and tries it
  before using it. The copy that came with CLIPFORGE stays: *Use the built-in version* goes back to it.
- **Time bar** — *Estimate* until this PC has finished a video, then *Based on your PC*.
- **Long lists stay quick** — thumbnails load as they come into view and a clip's video only when it is
  near the screen. My Videos draws its first cards at once and the rest right after (with 200 videos the
  first ones show in about a quarter of a second on our test PC). A long conversation opens at its newest
  message and loads each job card when you scroll to it.
- **Empty pages say what to do next** — for example *Make Shorts from a link* on an empty My Videos, *Run
  now* on Full automation and *New skill* on Skills.

### Clean cuts, smooth motion, frame rate and framing

- **Check every cut on the audio** (on) — every cut is moved off words into real silence, so no word
  is clipped; a cut with no clean place to land is skipped. **Shortest piece between cuts** (0.8 s):
  a shorter piece with words is joined to its neighbour, one without words is removed.
- **Subtle zoom on cuts** — an 8 % punch-in hides jump cuts; never in the first 2 seconds, never on
  very short pieces, and never where nothing was cut.
- **Frame rate** — *Same as the video* keeps its own rate up to 60 fps (videos imported before
  2026-11-29 were stored at 30 fps: import them again for the full rate). 60 fps is the smoothest the
  platforms play. 90 fps is for your own screens: Instagram, TikTok and YouTube Shorts get a 60 fps
  copy when you publish. *Create in-between frames* makes new frames from the motion (slow).
- **Framing** — *Auto* shows square videos and close-ups through a wider 4:5 window over a blurred
  background, so the person isn't blown up; *Fill* always crops; *Fit* always shows the whole frame.
- On Windows, the editing tools run hidden: no black windows pop up while a video is processed.

Details: [RENDER_QUALITY.md](RENDER_QUALITY.md).

### Shorts: what each switch does

- **Score the first 3 seconds / Fix weak openings / Hold for review** — cuts greetings and slow
  starts, lands the first line within 1.5 s, puts bold text from the clip's own words on frame one;
  a clip whose opening stays weak is never published automatically.
- **Make clips loop** — ends on a sentence that flows back into the start, or blends the last
  frames into the first.
- **Re-hook at 20–25 seconds** — where a thought finishes (the moment people swipe away), a quick
  zoom and a text line: a preview of the speaker's next line, or a neutral line such as "Now the
  important part". Nothing is moved and nothing is claimed that wasn't said.
- **Kinetic captions** — big captions a few words at a time; the strongest 1–3 words of each line
  (numbers, the topic, strong words) light up in your accent colour and pop as they're said.
- **Save each clip's transcript** — a "Transcript" (.txt) download on each clip, kept with it.
- **Make 2–3 title and first-frame options** — each clip lists its options, best first (title
  30–50 characters, keyword first; 1–2 big words on frame one; description; hashtags). The best is
  used; press **Use** on another to switch the title, description and hashtags of posts that
  haven't gone out yet. The words on frame one are part of the video, so they change only when the
  clip is re-rendered.
- **Check against my last posts before publishing** — if a clip is made the same way as your recent
  posts (same kind of opening, structure, captions and title shape — five times in a row — or nearly
  the same title), another title option is used when that fixes it; otherwise it waits for you.
- **Early-retention feedback** — each posted clip shows how many viewers stayed (viewed vs. swiped
  away, still watching at 3 s, share watched, replays) and a flag with a suggestion when it flopped.
  YouTube's numbers arrive after 1–3 days; "viewed vs. swiped away" only exists in YouTube Studio:
  export it there (Analytics → Content → Shorts → Export) and use **Import CSV** under Learning
  Center → Insights → Early retention. Nothing is deleted or re-edited for you.
- **Rank title options by what kept viewers** — title styles that held viewers better on your earlier
  posts move up a little (after 3+ posts of a style).
- **Pick the length from the kind of clip** — a quick tip aims for about 25 s, a list or story gets
  more room; your own retention numbers can move it. A clip still ends only at a finished thought.
- **Find other openings for weak clips** — lists better starting points (a stronger line a little
  later, or a setup line just before); press **Use** on the clip to re-render from there, or let the
  best one be used automatically.
- **Cold open** (0.8.0) — a strong 1–3 second line from later in the clip plays first, then the clip
  runs from its start (that line is heard again in its place). Used only when it makes the first
  seconds stronger than the clip's own opening, never the clip's last sentence (the payoff stays at the
  end), never a line that gives the answer away. Each clip lists three options: **Use** re-renders with
  another, **No cold open** without one, **Automatic** lets CLIPFORGE choose again. Clips made by the
  editor (*Perfect 30 s*) follow the editor's own *Cold opens* switch instead.
- **A/B test** — titles, first-frame text, or text on frame one vs none. New clips alternate between
  the two; after enough clips with retention numbers on each side (5 by default), the Learning Center
  shows which kept viewers better — or that there's no clear difference yet.
- **Cost** — each clip shows what its AI calls cost (local models are free) and how long it took to
  make; the Learning Center shows the cost per published Short.

## Live streams

Platforms don't let apps watch a livestream, so CLIPFORGE receives the stream from your encoder:

1. Settings → Live streams → **New live session** (optionally paste your YouTube live link).
2. Copy the stream address (`srt://…`). It contains a secret passphrase — treat it like a password.
3. In OBS: *Settings → Stream → Service: Custom…*, paste the address as *Server*, leave
   *Stream Key* empty. To stream to YouTube at the same time, add CLIPFORGE as a second output.
4. Start streaming. CLIPFORGE transcribes and scores the stream as it arrives, survives short
   disconnections, and builds the replay when you stop.

## Roles

| Role | Can |
|---|---|
| Viewer | see everything, change nothing |
| Editor | process videos, edit clips and packages, publish, manage memory and the media library |
| Admin | also AI connections, accounts, settings, budgets and automation controls |
| Owner | also add people and delete all content |

## Questions

**Why does a YouTube link only show "Details only"?** Downloading public videos is switched off in
Settings → Sources, or the video isn't public (private, age-restricted, members-only). For your
own videos you can also add the original file to the media library or connect Google Drive.

**Why did an Instagram link say "sign-in required"?** Instagram shows many posts only to signed-in
users, and CLIPFORGE doesn't sign in to see other accounts' posts. If it's your Reel, connect your
Instagram account; otherwise upload the file.

**Do I have to keep my PC on for scheduled posts?** For public YouTube videos, no: YouTube
publishes them. For Instagram (and unlisted/private YouTube), yes — CLIPFORGE publishes those at
the time. On Windows, choose *Start CLIPFORGE when I sign in* in setup.

**Why are my uploads private on YouTube?** CLIPFORGE uploads as private by default, and Google keeps
uploads from unverified API projects private until the project passes YouTube's API audit
([API_SETUP.md](API_SETUP.md#limits-you-should-know)).

**Can I undo a strategy change?** Yes: Learning Center → Strategy & tests → *Make active* on any
earlier version.

**Something isn't working — what do I send?** Settings → Your data → **Download error report** (or
Settings → Advanced). It is one zip with the version, the system checks, what failed in the last 7 days
and the end of the logs. Keys, passwords, account tokens and e-mail addresses are removed, and no
videos or transcripts are in it.

**How do I stop everything immediately?** Say `emergency stop` in Brain Chat or use the button on
the Dashboard. It cancels running jobs and blocks publishing and external AI until you clear it.
