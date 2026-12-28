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
  see *Scheduling* below). A video is marked *published* only after the platform confirms it;
  uploading the same file twice is
  blocked. A TikTok draft sent to your TikTok inbox shows *in your TikTok inbox*, not published:
  open TikTok to finish posting it. CLIPFORGE asks TikTok about it for a week and marks it
  published (and starts collecting its views) once TikTok says it's posted. When the answer to "post it" is lost on the way back
  (a timeout, a server error), CLIPFORGE looks on Instagram for the post before it
  tries again, so a bad connection can't post a clip twice.
- **Results** — views, likes, comments and more as the platform reports them. Metrics a platform
  doesn't provide are listed as unavailable, never shown as zero.
- **Advanced diagnostics** — every access check and the job's timeline, shown when *Settings →
  Advanced → Show technical details* is on. Errors and the *Retry* button (which resumes from the
  last completed step) are always shown.

### Edit by words, undo, find a moment (0.8.0)

- **Edit by words** (on a clip): drag over words and press *Cut* to take them out, or select crossed-out words around
  the clip and press *Keep* to add them. *Play the cut* shows the result at once; *Make the clip with this cut* makes it.
- **Undo / Redo** bring earlier versions of a clip back, up to twenty steps. A version whose file still exists is
  there immediately.
- **Find a moment** (under the timeline): write what the part is about; the closest passages are listed to play or
  turn into a clip.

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

### Post it yourself (no connection needed)

Every finished clip's package has **Post it myself**: copy the title and text, save the video, and open the
platform's upload page. **Send to my phone** shows a QR code: scan it and the phone gets this one video and
its text, ready to post in the app (same Wi-Fi, 30 minutes). Press **I posted it** afterwards, with the link
if you like, so CLIPFORGE doesn't post it a second time. **Not posted after all** takes that back.

### YouTube quota

This applies to your own Google sign-in, not to accounts connected through Zernio. Google allows **100 uploads**
and 100 searches a day; captions, thumbnails and checks share **10,000 units** (about 504 per Short). If Google
granted you more, set it in Settings → Publishing. The Dashboard and Settings → Accounts show what is left,
**about how many more Shorts fit today**, and a warning when the Shorts waiting to go out today don't fit.
Uploads that don't fit wait for the reset and then go out by themselves. Full automation's trend searches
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

## New in 0.10.0

### Choose where the videos are kept (*Settings → Storage and safety → Storage*)

- **Keep videos in**: any drive or folder. *Move them now* takes the older files along; each is removed from the old place only when its copy is complete.
- **When that drive is full**: a second folder where CLIPFORGE goes on by itself.
- **Also put finished clips here**: every clip under its own title in a folder of yours. CLIPFORGE never deletes these.
- The page shows how much is free on each drive and how much of it is CLIPFORGE's.

### Which moments become clips

- A clip has to make sense by itself: adverts, half sentences, answers without their question and promises of a list are left out. You may get
  fewer clips than you asked for, but better ones. Each says why it was chosen.
- With a connected AI model, that model reads every candidate before you see it. This makes the choice clearly better (numbers in
  [the test results](TEST_RESULTS.md)).

### Several people, reactions, a reaction over a vlog

- The picture goes to the person who is talking, found from lips and sound together.
- Two people who stand far apart are shown one above the other; a face-cam over a game or a vlog keeps its own part of the picture.
- When somebody leaves the picture, the row for them ends too.

### The Editor, the easy way (*Simple*, 0.11.0)

The Editor opens in *Simple*: click something in the picture or on the timeline, and the big buttons on the right show what can be done with it. *Full*, at the
top, shows every slider. The first time, three short steps show where things are (the **?** shows them again). Can't find something? Type it into the search
box at the top (or press Ctrl + K): "blur", "music", "remove".

**One click on a video:** *Remove background*, *Cut out by clicking* (any thing, all through the video), *Blur the background*, *Make it look good*, *Smooth skin*, *Hide faces*,
*Clean the voice*, *Cut the pauses out*, *Take the "um"s out*, *Failed tries out*, *Voice and music apart*, *Zooms by themselves*, *Slow motion*, *Hold it still*, *Still picture here*,
*Split at every scene*. The four shapes (9:16, 16:9, 1:1, 4:5) keep the people in the picture.

**One click on a photo:** *Remove background* (then choose what is *Behind it*), *Take something out*, *Larger and sharper*, *Straighten*, *Take red eyes away*, *Make a sticker*, *Hide faces*,
*Black and white*. *Choose a part* picks a thing by a click, by painting, by a line around it, a box or its colour; then take it out, keep only it, blur it or the rest,
give it a new colour, or put it on a layer of its own.

**Without choosing anything:** *Make a video out of my files* (photos, videos and a song in, a finished cut out), *Captions* in eight looks with the spoken word standing out,
*Cut to the beat* (and on a song: *As long as the video*, which makes it shorter or longer and keeps its real end), *Several cameras* (lined up by their sound; press 1 to 4 while it plays), *Voice that reads for you*, *Record screen, camera or voice*.

**Cut by deleting words** (*Captions*): the speech is written down; mark words and press Delete, and the video is cut there. Captions can be opened and saved as `.srt`.

**Keys:** J, K, L back, stop, forward; S cuts; pull the **+** between two clips to move the cut; Alt + pull a clip shows another part of it. All of them: search for "keys".

**Export:** MP4, H.265, ProRes MOV, GIF, MP3, WAV, up to 4K and 60 pictures a second; pictures as JPG, PNG (see-through), WebP or a Photoshop file with its layers. Photoshop files can be opened too.

The first time a button needs a model, it is downloaded once (5 to 180 MB). After that it works without internet.

### New in the Editor (0.12.0)

- **Finish it for me** (video): tick what you want (failed tries, "um"s and pauses out, clean voice, good colours, zooms, captions, quiet music) and it is done in one go. One *Undo* takes all of it back.
- **Look it over**: finds words that are cut off, hard to read or lie under the buttons of TikTok and Reels, holes, music that is too loud, blurry pictures, missing captions. *Repair* mends one, *Repair all* the rest.
  It is offered in the Export window too.
- **Say several things at once** in the search box: "remove background and make it black and white", or "background hatao aur text likho", then Enter.
- **Templates**: 35 ready-made videos and 55 picture designs. Put in your files, change the words, done. Any project of your own can be kept as a template.
- **78 effects, 60 transitions, 43 looks.**
- **Right-click** in the picture lists everything that lies there, so you can choose what is underneath.
- **Make one of these** puts several things together so they move, turn and get effects as one; *Take it apart* undoes it.
- **Draw your own shape** with a pen, move its points, or open an SVG drawing. Any shape or word can hold a photo.
- **The same for many**: one design, many photos or names, one ZIP with all pictures.
- **For printing** (Export of a picture): a PDF in print colours on A4, A5, postcard and other papers, with 3 mm edge for cutting.
- **Files**: RAW photos (the camera's own finished picture inside them), HDR videos of phones in right colours, large Photoshop files; their words can be edited.
- **Captions in another language** work without an AI model: a free translator (1.25 GB, downloaded once) runs on your PC. Read the lines before posting; lines whose numbers look doubtful are named.

### Edit by hand (*Full* view of the *Editor*, or *Edit by hand* on a clip)

- **Video**: tracks for pictures, words, shapes, stickers and sound; split, trim, speed, slow motion, freeze, reverse, transitions, keyframes, masks,
  green screen, cut out a person, follow something that moves, hold a shaky video still, captions from the speech, *Cut the pauses out*, record your voice.
- **Picture**: ready-made designs, layers, brush, crop, corners, retouching, writing in many styles.
- **Colours**: light, contrast, white balance, curves, single colours, ready looks, your own `.cube` files. *Make it look good* sets them by what is in the
  picture and says what it changed.
- Everything saves by itself. If the window or the PC goes off in the middle, the last changes come back. The clock at the top holds older versions.
- **Export** has no watermark and no limit. *Use it for the clip* makes your version the clip, and it goes out with its planned posts.

### Thumbnails

- Every finished clip gets one by itself: the best picture, a short headline, a design that suits the video. It is attached to the post.
- *Thumbnail* on the clip: another picture, other words, another design, or *Change it by hand* in the Editor.
- YouTube, Instagram and Facebook get the picture. TikTok only takes a picture out of the video, so there it stands at the end of the clip for a moment.

### Original enough?

- On clips of someone else's video: what is yours in it, what is missing, and *Add my voice*. YouTube and Instagram show clips that only repeat a video to fewer
  people; captions, a crop or a permission don't change that. It is an estimate from public rules, not the platforms' decision.
- *This video is mine* switches it to your own video.

### Hinglish captions

English words in Hindi speech are written in English ("satellite", "office", "CEO"), Hindi words stay as people type them.

## New in 0.9.0

### Fix a word, a name, a swear word

- **Fix words** (on every clip in *My Videos*): all words of the clip stand there, the ones the tool was not sure about are yellow. Click a
  word, type it right, press *Make this clip*. Tick a box to change it everywhere in this video, or to remember it for later videos.
- **Your own word list** (*Video editing → Words*): names and brands, spelled your way in every caption, title and post.
- **Swear words** (same place): leave them, put stars in the captions, or stars and a beep over the sound.

### Change one clip by hand (*Adjust* and *Timeline*)

- **Text on the picture**: type the opening line yourself or switch it off, a small label ("Part 2 of 5"), and name strips for who is speaking.
- **The part of the picture**: drag the frame where you want it, closer or whole, and another part from any moment on.
- **Shape and cuts**: upright, square or wide; failed tries, pauses and "um" cut out or not.
- **Music, language and client**: music that CLIPFORGE makes itself on your computer (calm, inspiring, happy, lofi, tense, epic, sad, energetic;
  *Listen* first), captions in 35 languages (this needs a connected AI model; the voice stays as it is), and the client's look.
- **Adverts**: a picture or video from your Library (type *Advert*), where and when it shows. *Somebody paid for this clip* puts "#ad" under
  the post. *Settings → Publishing* shows where each advert ran and how often it was seen.
- **Timeline**: the pictures and the sound of the clip. Split it, take a piece out, copy it, move it, pull its ends. Keys: S, Delete, Space, ← →.
- **Other files → For Premiere Pro or DaVinci**: a ZIP with the cuts, the video and the captions.

### More from one video (on the page of the video)

| Button | What you get |
|---|---|
| All of it in parts | "Part 1 of 5" …, each ends where a sentence ends; planned one a day if you like |
| Summary | the most important sentences in one clip |
| Trailer | strong moments that make people want more |
| The whole video, edited | pauses, ums and failed tries out, even sound, captions in; up to 20 minutes |
| Join clips into one | clips of one or of several videos, in your order, as a new video |
| Titles, chapters, thumbnails | six titles, a description with chapters, tags and thumbnails for the long video on YouTube |

For public YouTube videos with enough views, the parts people watched again are orange on the timeline and count when clips are chosen.

### Every clip, without doing anything

- **It begins where something is said.** Starts like "Quest?", "I'm Mika Burton." or "And finally, number three" are avoided, and a word that stood
  alone seconds before its sentence no longer makes the clip begin in silence.
- **The title and the opening line are whole sentences from the clip.** When no short one is good enough, the clip has no opening line.
- **Slides and titles in the video are shown whole**, and no stickers are put on them.
- **Streets, markets and landscapes** filmed while walking fill the whole screen. Games keep soft edges above and below, so more of the game stays visible.
- **Videos without any sound** become clips too: the liveliest part of the picture is chosen.
- **Every clip is measured when it is finished**, and made louder when one loud moment had kept it quiet.
- **Many cuts need far less memory**, so long edits also run on a small laptop.

### Clients, posting and your own channel

- **Looks for clients** (*Settings → Publishing*): colours, logo, captions, music, a last line for posts, and accounts of their own. Say
  "5 clips for Nova Coffee"; those clips never go to somebody else's account.
- **LinkedIn, Threads and Bluesky**: free with *Post it myself*; by itself only through the paid way (*Settings → Publishing*).
- **Schedule → Month**: every planned and posted clip; drag one to another day and the hour stays.
- **Full automation → My new videos become clips by themselves**: every half hour CLIPFORGE looks at your channel. Older videos are left alone.
- **Full automation → What works for others**: up to six channels like yours, which of their videos did far better than usual, and why.
- **Kick**: paste the link of a video or a clip, like any other link.

## Clip Doctor (0.8.8)

Some Shorts get stuck at a few hundred views. *Clip Doctor* (in the menu) finds the second where people left, says why, and makes a
better cut of the same Short. Nothing is posted without your yes.

1. **Find them.** Connect your YouTube channel once (*Settings → Connections*) and press **Look through my channel**. A Short counts as
   stuck when it is at least 3 days old and far below what your channel usually gets. After that it looks once a day by itself.
   Without a connected channel: **Check one Short**, paste the link of your own Short or add its video file.
2. **See why.** It reads YouTube's own graph of how many people were still watching at each moment, listens to what was said at the
   seconds where many left, and names the reason: a greeting, a filler line, a silence, something said twice, or the strongest line
   coming too late.
3. **Make the new version.** The weak parts are cut and the strongest line comes first. You see old and new next to each other, and what
   was taken out; click any line to keep it or take it out, or change the order. Then press **Make the new version**.
4. **Post it** when you like it, and choose who can see it: everybody, only people with the link, or only you. The old one stays until you
   hide it yourself (it becomes private, it isn't deleted).
5. **Compare.** After about five days it shows both over the same number of first days, and says honestly when the new one did not do better.

You can also say it: "check my dead shorts", "mere mare hue shorts theek karo", "क्लिप डॉक्टर चलाओ".

Good to know:

- YouTube only for now, and only your own Shorts: YouTube shows that graph to nobody else.
- With very few views YouTube has no graph yet. Then you can type the seconds from YouTube Studio, or let it judge by the words alone; it
  says that this is a guess.
- When people who started watching mostly stayed, the cut is not the problem. It says so instead of making a new one: a new title,
  another hour or another topic helps more.
- A better cut is a better chance, not a promise of views.
- If the Short was made here, it is cut from the original video. Otherwise the finished Short is cut, so its burnt-in captions stay as they are.
- It works on an ordinary laptop, without a graphics card and without a paid service.

## Templates

*Templates* has 68 ready-made looks; each card shows its captions, moving under the pointer. A template sets the layout, captions, font, colours, pacing and sound together.
Click one and every new Short uses it; *Auto* chooses the best one for each clip. For one video, choose it under the
message box in Brain Chat; for one clip, under *Adjust*. The copy button makes your own version, the download button
saves it as a `.cftemplate` file that *Add from a file* reads on another PC.
"Gameplay stack" needs a second video: add one to the media library with the tag `gameplay`.

## Your own files: which file to give (0.8.6)

*Settings → Videos and media → Media library*, or *Add your own …* next to the choice it belongs to. Only give files you may use.

| You want to add | Give this file | Good to know |
|---|---|---|
| **A font** for captions and pictures | `.ttf`, `.otf` or `.woff`, or the `.zip` a font site gives (up to 40 MB) | From a ZIP the heavy weights are taken, up to 6 families. It must have English, Hindi or Urdu letters; the app says which it found. `.woff2` can't be read: take the TTF. You can also drop the file into Brain Chat |
| **A meme** | `.png`, `.jpg`, `.webp`, `.gif`, `.mp4`, `.mov`, `.webm` | Write tags: it pops in when one of these words is said. A PNG with a see-through background looks best |
| **A background** behind the person | `.png`, `.jpg`, `.webp`, `.mp4`, `.mov`, `.webm` | Upright, 1080 × 1920 |
| **Music** | `.mp3`, `.m4a`, `.wav`, `.aac`, `.flac`, `.ogg` | |
| **A sound effect** | `.mp3`, `.m4a`, `.wav`, `.ogg` | Under *Animations and sound* you say where it plays |
| **B-roll** (cut-in clips) or **gameplay** | `.mp4`, `.mov`, `.webm`, `.mkv` | Tags are the words it is shown at; `gameplay` for the "Gameplay stack" template |
| **Your logo** | `.png` | With a see-through background |
| **Colours** | `.cube` (a 3D LUT from Resolve, Premiere, …) | |
| **A template** or an editing style | `.cftemplate`, or a finished Short to copy the layout, colours and pace from | *Templates → Add* |
| **A photo** to put words on | `.jpg`, `.png`, `.webp` (up to 50 megapixels) | *Pictures*, or Brain Chat |

## Pictures (0.8.6)

*Pictures* puts words on a photo, for example one from [pexels.com](https://www.pexels.com). Choose the photo, write the words, and
four different looks come back: Poster, Magazine, Clean, Film title, Behind the person, Labels, Card, Quote. The words go where the photo is calm, never on
a face; the colour comes from the photo; white or dark letters follow what is behind them. Shape: as the photo is, Story, Instagram post, square or YouTube
thumbnail. English, Hindi and Urdu, and your own fonts. In Brain Chat: attach the photo and write the words, then
"peela rang", "poster style", "aur dikhao".

## Another voice and dubbing (0.8.4)

*My Videos* → a clip → **Voice & dubbing**:

- **Dub it** says what was said in another language (English, Hindi, Urdu), each part when the speaker said it. It needs an AI
  model for the translation (*AI Connections*; a free one on your PC works, a small one makes more mistakes).
- **Voice-over** speaks your own text over the clip; an AI model can write a first version.
- Choose a woman's or a man's voice, the speed, and whether the original sound stays quietly underneath or goes away.

The captions follow the new voice. It is a new voice, not a copy of the speaker's, and the lips do not follow it: say in the
post that the clip is dubbed. The voices run on your PC and are downloaded once.

## Memes, reactions, animation, backgrounds (0.8.2)

All in *Video editing*; for one clip, under *Adjust → More choices for this clip*. On **Auto** the editing style decides;
funny styles use memes, calm ones don't, and a sad story never gets a joke by itself.

- **Memes** tab — how many, which kinds, English or Roman Urdu/Hindi jokes, sounds on or off. *Add a meme* takes your
  own picture, GIF or short video; it pops in when a word from its tags is said. Below it: moves to the eyes, zooms on
  strong words, and how a shocked moment looks.
- **Animations and sound** tab → *Animated scenes* — up to 4 in a Short, many, or the whole Short; above the speaker or
  over the whole picture (0.8.3).
- **Picture** tab → *New background* and *Decoration*. A new background works best with one person and good light, and
  takes noticeably longer to render: every frame is cut out.

Use only memes and backgrounds you may use: famous meme pictures and film clips can get a Short muted or removed.

## Your assistant (0.8.4, calls in 0.8.5)

A small character lives on every page. Drag it anywhere; it stays where you put it.

- **Talk to it**: click it and type or press the microphone, in English, Hindi, Urdu or Hinglish. It answers in your
  language (or always in English or Hindi, as you set it), aloud if you like. With *Come when I say “Chiku”* on, say its name and then what you want; after its answer you can go on
  without the name.
- **Call it (0.8.5)**: say its name, or press the phone button. Then just talk: it listens, answers, and listens again. You can
  cut in while it talks. "Band karo", "bye", "khuda hafiz" or "hang up" ends the call. Typing and voice messages work as before.
- **Ask it anything about CLIPFORGE (0.8.8)**: "what is Clip Doctor?", "apna font kaise lagau?", "क्या ये बिना इंटरनेट के चलता है?". It knows this
  whole guide (more than 220 subjects) in English and Hindi, answers at once, without internet and without an AI model, and offers to open the right page.
  "Tell me more" goes on; "open it" opens the page. When it isn't sure what you mean it asks instead of guessing. With an AI model connected,
  that model answers the harder questions from the same facts.
- **When it speaks (0.8.8)**: it writes down what you say while you are still speaking, and listens to the words. After a whole sentence it answers right
  away; after "and …" or "agar …" it waits for the rest. "Let me finish" ("meri baat poori hone do") makes it wait longer, "answer faster"
  ("jaldi jawab do") shorter; the same is in *Settings → Assistant and phone → When I stop speaking*. If you still get cut off, just go on
  talking: it stops, and learns to wait a little longer.
- **Small talk** (how are you, jokes, stories, riddles, the time, sums) works without anything connected. To talk about
  anything at all it needs an AI model: *Connections → Local AI on this PC* is free.
- **On, quiet, off, by word (0.8.6)**, typed or said, in English, Hindi, Urdu or Hinglish. The same switches are in *Settings → Assistant and phone*:

  | Say | What happens |
  |---|---|
  | its name ("Chiku …") | the talk starts (*Come when I say “Chiku”* has to be on) |
  | "stop", "ruk jao", "bas karo", "bye" | the talk ends; it waits for its name again |
  | "chup raho", "be quiet" | it only writes, and still does what you ask |
  | "bolkar jawab do", "speak" | it speaks again |
  | "so jao", "band ho jao", "switch off", "mic band karo" | **off**: no microphone, no voice, no messages, until you click it |
  | "mic on karo", "listen for your name" | it listens for its name again |

  Your own word for switching it off can be written in the settings ("khatam tata").
- **Where we left off (0.8.6)**: when you come back it says what you were doing last and what is still open. Ask any time: "hum kahan the?",
  "pichli baar kya kar rahe the?", "kya kaam baaki hai?".
- **It remembers (0.8.5)**: tell it "mera birthday 5 march ko hai", "mujhe cricket pasand hai", "kal mera exam hai", "meri behen ka
  naam Sara hai" or "my channel is about travel", written or said, in any chat. It asks on ("who is your favourite player?"),
  and after the exam it asks how it went. "Yaad rakhna kal doodh lana hai" comes back the next day when you greet or call it (it is
  no alarm: it does not ring by itself). "Mere baare mein kya yaad hai?" reads it out, "mera birthday bhool jao" deletes one,
  "sab bhool jao" everything. A name heard wrongly: "nahi, Babar Azam".
  The list is in *Settings → Assistant and phone*: read, add, delete, or switch it off. It stays on your PC, separately for each
  user; passwords, codes and card numbers are not kept. A connected AI model is told these notes when you just talk with it.
- **It does things in the app (0.8.5)**, at once and without an AI model, in English, Hindi, Urdu or Hinglish:

  | Say | What happens |
  |---|---|
  | "sab kuch auto kar do", "set everything to auto" | Auto looks after the whole edit |
  | "memes band karo", "turn off sound effects and zoom" | for the videos to come |
  | "clip 1 ke memes hata do aur rang garam kar do" | that clip is made again |
  | "kitchen clip 1 par breaking news template lagao" | the clip of the video with that name |
  | "clip 1 ka look badlo", "undo clip 1" | another look, or the one before |
  | "isi video se 2 aur shorts banao" | more clips from the same video |
  | "video cancel karo", "sab roko", "phir se shuru" | stops, pauses or goes on |
  | "captions neeche karo", "captions bade karo", "zoom band karo" | (0.8.6) any switch of *Video editing* by its everyday name |
  | "poster style, story ke liye" (with a photo) | (0.8.6) words on a picture, see *Pictures* |
  | "check my dead shorts", "clip doctor chalao" | (0.8.8) *Clip Doctor* looks through your channel |
  | "settings kholo", "panda ban jao", "wapas karo" | opens a page, changes the character, takes back its last change of a setting |
  | "ollama connect karo" | connects the free AI on this PC |

  Longer or unusual orders go to a connected AI model. Deleting a clip or a video stays yours, by hand; posting, sources and money ask first.
- **Any name**: write one in the settings, or tell it: "tumhara naam Sheru hai".
- **It works while you do something else**: it says what it is going to do, keeps a list of the running work and tells you
  when a Short is ready.
- **Its name, look and voice** are in *Settings → Assistant and phone*. Listening happens on your PC; no sound is sent out.
- Your browser asks for the microphone the first time. The name is only heard while CLIPFORGE is open in a browser tab.

### When it hears you wrong (0.8.6)

A spoken Hindi word is often written down a little differently ("चोप हो जाओ" for "चुप हो जाओ"). A sentence that means nothing as it was
written is compared by its sound with everything the assistant can do. Say it again in other words when that is not enough; the
microphone in a quiet room, close to your mouth, helps most. Urdu is heard less well than Hindi and English.

### A scene, asked for in words

“Make 2 Shorts of the car scene”, “car wala scene nikalo”. In a video where people talk, CLIPFORGE looks for what is said about it. In
a video without speech, a connected AI model that can see pictures looks through it (up to 16 parts, three small pictures
each).

### All connections in one place (0.8.5)

*Connections* lists YouTube, Instagram, TikTok, Facebook, WhatsApp, Telegram, the AI model and the Claude app, each with its state
and one button. *Connect all accounts* takes you through the four accounts, one after the other; *Check all* asks every connected one whether it works.

### Messages on your phone

*Settings → Assistant and phone*:

- **Telegram**: make a bot with @BotFather (it gives you a key), paste the key, scan the QR code, press Start. Free.
- **WhatsApp**: through Zernio's official WhatsApp connection: type your number, a message arrives, answer it once. WhatsApp
  lets a business write freely only for 24 hours after your last message, so answer now and then.
- Linking your own WhatsApp by scanning a WhatsApp Web code is not offered: tools that do this are against WhatsApp's terms and
  can get your number blocked.

### The best time to post

*Schedule* shows the best next times for YouTube, Instagram, TikTok and Facebook. They start from published studies of
millions of posts; once your own posts have enough numbers, your own best hours win. Neither YouTube nor Instagram
publishes a best hour, so treat them as a good start. Switch it off in *Settings → Publishing*.

## AI Connections

Add OpenAI, Google Gemini, Anthropic, any OpenAI-compatible endpoint or a local Ollama server.
Each connection is tested when added (it lists the models and asks for a one-word reply).

### Local AI on this PC

The card at the top of AI Connections sets up a free AI model that runs on your own computer, so
Brain Chat can understand anything you ask and the assistant can improve your clips — no API key,
no cost, nothing leaves the PC.

1. **Get Ollama** (free, for Windows, macOS and Linux) and open it; it runs in the background.
2. **Check again**: the card shows *Ollama is running* and its models.
3. **Download** a model: *Qwen 2.5 3B* (1.9 GB, about 4 GB of memory) is recommended for most PCs;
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

For talking in Hindi, Urdu or Hinglish take **gemma3:4b** (3.3 GB): the 3B models make up words in Hindi.

LM Studio, Jan and a llama.cpp server are found too (*Use it*). On the Windows app a running
Ollama that already has a model is connected automatically the first time CLIPFORGE needs AI —
choosing clips, writing titles and chapters, Brain Chat, a talk or a call with the assistant — with no restart.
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
(YouTube's trending chart, your niche searches and the week's most viewed Shorts),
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
| Publishing | Ask me first / Publish automatically / Drafts only; **Force publish** (see above); your YouTube API quota; platforms (YouTube Shorts, Instagram Reels, TikTok, Facebook Reels); time zone; late-post limit; daily limits per platform; YouTube visibility, playlist, caption track; Instagram feed sharing; TikTok inbox drafts or direct posts (privacy, comments, Duet, Stitch); made-for-kids |
| Accounts | Connect or disconnect YouTube, Instagram, TikTok, Facebook Pages and Google Drive with one click (sign-in on the platform's own page in a pop-up); several accounts per platform with a default; **Test** on each account (see *Testing an account* below); a guided one-time set-up (copy-paste steps) if this copy doesn't have the platform's app built in — see [ONE_CLICK_CONNECT.md](ONE_CLICK_CONNECT.md) |
| Sources | Download public videos (on/off): YouTube, Instagram, TikTok, Facebook, Twitch past broadcasts and clips, Pinterest, X, Vimeo, Reddit, Dailymotion — up to Full HD |
| Clips & editing | Clips per video, length range, formats, caption style and languages, burned-in captions, silence removal, cuts checked on the audio, shortest piece between cuts, zoom, frame rate (same as the video / 30 / 60 / 90), framing of square videos and close-ups, loudness, licensed music; **Shorts** switches (all off until you turn them on); **Learn from my 👍 / 👎** (on); **Use the graphics card** (on — see *Faster Shorts* below); **Keep the original picture**, **Smooth camera**, **Best picture quality for Shorts** (on), **Faster speech recognition** (off) — see *Sharper Shorts* below; score and fix the first 3 seconds, hold weak openings for review, make clips loop, re-hook at 20–25 s, kinetic captions, save each clip's transcript, 2–3 title and first-frame options, check against my last posts, early-retention feedback, length by kind of clip, other openings, A/B tests |
| Brand | Channel name, accent colour (highlighted caption word), watermark and its position |
| Live streams | Create live sessions and get the SRT address for OBS |
| Media library | Music, sound effects, B-roll, logos and original masters — only files you confirm you have the rights to |
| Automation & safety | Pause, emergency stop, per-integration switches, storage clean-up |
| Account & security | Password, people and roles (owner), activity log (admins) |
| Your data | Export everything, export memory, back up now, **download error report**, delete all content (owner) |
| Advanced | Technical details, system diagnostics and the error report |

### Connecting your accounts, free (0.12.0)

*Settings → Accounts*: press a platform, or **Connect all, one after the other**. A window goes through it in
small steps. Each step opens the right page, shows the buttons to press there, and gives you what has to be
copied. Close it and come back: it goes on where you were.

| Platform | Steps | What you do |
|---|---|---|
| YouTube | 2 | Download a small file from Google and give it to CLIPFORGE |
| Instagram | 4 | Make a free Meta app, press *Generate token*, paste the key |
| Facebook Page | 6 | The same, press *Extend* so that the key lasts, paste it, then switch the app to *Live* |
| TikTok | 6 | Make a free TikTok app in the *Sandbox*, paste its two keys, sign in |

- **Facebook hides posts of an app that isn't Live** from everyone but you. The window says so at the end.
- **TikTok** puts the video in your TikTok inbox; you tap *Post*. That is its rule for apps it hasn't reviewed.
- **No set-up at all**: open a finished Short and press **Post it myself**.
- When a sign-in is about to end, the account shows the date and a **Reconnect** button.

A paid way (one sign-in at a company called Zernio: two accounts free, each further one $6 a month) is hidden.
Who wants it switches it on in *Settings → Publishing*. More in [ONE_CLICK_CONNECT.md](ONE_CLICK_CONNECT.md).

### Testing an account

*Settings → Accounts → Test* next to a YouTube, Instagram, TikTok or Facebook account:

- **Quick check** — makes sure the saved sign-in still works and the platform still lets
  CLIPFORGE post (it reads the channel, Page, Instagram account type and 24-hour limit, or
  TikTok's privacy options). Nothing is uploaded; it costs 1 YouTube quota unit.
- **Test upload** — sends one 6-second test video the same way a Short is sent, but nobody else
  ever sees it: YouTube uploads it as *private*, checks it, then deletes it again (one of the day's
  100 uploads; refused when none is left, and if YouTube won't delete it you get the link to
  delete it in YouTube Studio); Instagram processes it but it is never published; the Facebook Reel
  is never finished (so never posted) and is then deleted;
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

**Why are my uploads private on YouTube?** CLIPFORGE uploads as private until you choose *Public* in
Settings → Publishing. (Google's own rule that kept uploads of unverified projects private ended on
2 November 2026.)

**Can I undo a strategy change?** Yes: Learning Center → Strategy & tests → *Make active* on any
earlier version.

**Something isn't working — what do I send?** Settings → Your data → **Download error report** (or
Settings → Advanced). It is one zip with the version, the system checks, what failed in the last 7 days
and the end of the logs. Keys, passwords, account tokens and e-mail addresses are removed, and no
videos or transcripts are in it.

**How do I stop everything immediately?** Say `emergency stop` in Brain Chat or use the button on
the Dashboard. It cancels running jobs and blocks publishing and external AI until you clear it.
