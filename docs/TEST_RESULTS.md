# Test results and acceptance report

Date: 2026-11-18. Environment: Ubuntu 24.04, 4 vCPU, 15 GiB RAM, no GPU (details in the
[integration report](REPOSITORY_INTEGRATION_REPORT.md#1-build-environment-inventory-phase-1)).


## Finished in one go, templates, free connections (2026-12-28, 0.12.0)

Whole backend suite, slow media tests included: **2179 passed, 0 failed, 6 skipped**. After it only the version number, documents and what the assistant knows were changed; the tests of
those (and all of 0.12.0) were run again: 437 passed. Frontend type check passes. The buttons below were pressed in a real browser, in the running app (4 CPU cores, no graphics card).

| What | Result |
|---|---|
| Finish it for me | 10 s of speech in 22 s; one *Undo* takes all of it back |
| Look it over | 180 combinations of our own templates, designs and shapes: five had weak spots, repaired; one false alarm left (a countdown number). Repairs words under the buttons of the apps |
| Several wishes in one line | English and Hindi or Urdu in Latin letters; four sentences understood as meant |
| Several things as one | 33 s instead of 73 s for the same clip |
| Pen, SVG, right-click list, one design for many photos (ZIP), print PDF | work and look right |
| Photoshop file of 64 MB | opens (before 0.12.0, files over 32 MB failed) |
| Free translator | five languages; every number was right, or the line was named as doubtful |

**Found by these tests and repaired:** forty thousand became four thousand in Urdu; large Photoshop files were refused; words of three templates lay under the buttons of TikTok on upright video.

Not tried: the installer on Windows; the free connections with real accounts (tested with stand-ins); RAW files and HDR videos straight from a camera or phone; an old laptop.

## An editor anybody can use (2026-12-28, 0.11.0)

Whole backend suite, slow media tests included: **1899 passed, 0 failed, 6 skipped**. Frontend type check passes. The buttons below were pressed in a real browser, in the
running app (4 CPU cores, no graphics card), and the result looked at.

| Button | Measured |
|---|---|
| Remove background: person in a video, a photo | 1.6 s until it shows; 2.4 to 8 s |
| Take something out of a photo | 2.4 to 6.1 s |
| Larger and sharper | 4 s for 512 x 512; 16 s for a whole photo |
| Hide faces | 11 s of video in 8 s; in 40 test photos every face people could see was found, and 2 things that were no faces. Tuned on the same photos |
| Captions | 11 s of speech in 25 s, the first time |
| Voice and music apart | 14.7 s of sound in 0.95 s; voice from -1.5 to +12.1 dB, music from 1.5 to 13.6 dB (SDR) |
| Several cameras | lined up to 1 ms in the test, 1.30 s offset found exactly in the app |
| Cut to the beat | every cut within 12 ms of a beat |
| As long as the video | 10 songs, three lengths each: within 1.6 s of the length asked for, most within 0.3 s; 88 s made 26 s in 3.4 s. Where it jumps the sound changes 0.6 to 3.1 times as much as it does by itself in that song |
| Make a video out of my files | 15 s cut out of photos, videos and a song in 3 to 15 s |
| Voice that reads | 4.8 s |
| Screen, camera, voice recording | put on the timeline with its real length |
| Export | MP4, H.265, MOV, GIF, MP3, WAV; JPG, PNG, WebP, Photoshop file |

**Things to press or set on the screen with a clip chosen:** 138 in 0.10.0, 101 in the *Simple* view; buttons with a picture and no word: 42 and 21.

**Memory:** the one-click tools kept up to 1.8 GB; now 0.8 GB, given back after three minutes without use.

**Found by these tests and repaired:** a hidden face showed again when words were put behind the person, and pieces of a cut video weren't covered; the preview went
black while several clips played; the camera was blocked by the app's own rules; recordings had no length; see-through pictures were saved with a black background; music went on
after the last picture.

Not tried: the installer on Windows, translation with a real AI model (tested with a stand-in), playing on an old laptop.

## Clips that make sense, a full editor, thumbnails, storage (2026-12-28, 0.10.0)

Whole backend suite, slow media tests included: **1858 passed, 0 failed, 6 skipped**. Frontend type check passes.

**What people complain about in clipping tools, tried on CLIPFORGE** (4 CPU cores, no graphics card):

| Complaint | What was done | Measured or tried | Solved? |
|---|---|---|---|
| Clips that make no sense, or bore | clips must stand by themselves; adverts and half sentences are out | 109 clips from talks never used before, two AI readers who didn't know which was which: weak clips 33 % before, **14 %** now, **6 %** with a connected AI model; good ones 17 %, 22 %, **39 %** | mostly; the first seconds are the weakest point |
| The wrong person in the picture | lips and sound together decide who talks | a real talk of two people: right 94 % of the time before, **98 %** now; framing looked at in 11 kinds of video | yes, small rest |
| Wrong Hinglish captions | English words are found by their sound and written in English | 117 English words the tool had not seen: **103 right (88 %)**; before, about 1 in 10 on similar lists. 357 everyday Hindi words: 5 turned English at first, corrected, now none | spelling yes |
| Words heard wrong | the default speech model was measured | clear read Hindi and Urdu, about 400 words each: 27 and 19 of 100 words differ from the reference, spelling variants counted as wrong. *Fix words* and the word list correct them | no, only easier to correct |
| Too little of your own in it (fewer views) | *Original enough?* on every clip of someone else's video | in the browser: "Too little", own voice recorded, "Enough of you in it", undone, "Too little" again | in part: it is advice, the platforms decide |
| Drive C is full | choose the drive, move, go on elsewhere | tests for each; page used in a browser | yes |
| A weak editor | the *Editor* for videos and pictures | used in a browser on a computer and at phone width: cut, layers, masks, follow, looks, retouching, export | yes |
| Paying or a watermark at export | nothing to pay, no limit | exports checked: no watermark | yes |
| Lost projects | saves by itself, a safety copy in the browser, older versions | window closed 0.1 s after a change: change there. App killed, changed, closed, started again: change there | yes |

**Found by these tests and repaired:** a dark picture came out hardly lighter with *Make it look good* (now 39 of 255 becomes 61); 5 of 12 clips opened
on a nearly black picture; a clip edited by hand was not the one that was posted; changes made in the last moment before the window closed were lost.

**Speed of the Editor's export:** 6 s of Full HD, one video and one text: about 7 s in *Best*.

Not tried: a real upload with a thumbnail to YouTube, Instagram, Facebook or TikTok (needs real accounts; tested against copies of their interfaces).

## By hand, more from one video, clients, more networks (2026-12-27, 0.9.0)

Whole backend suite, slow media tests included: **1629 passed, 0 failed, 6 skipped**. Frontend type check passes. On real Windows
(Server 2022 and 2025) the *Windows installer* workflow installed, started, updated and removed the app from this version's code ([run
52154242324](https://github.com/TAHAMEO/moey-tool/actions/runs/52154242324)). The file in `dist/windows` was built from the same program code;
only these documents are newer in it.

**Used in a real browser, through the running app** (4 CPU cores, no graphics card, no AI model connected), with a real 2:40 minute talk of three
people:

| What was done | What came out |
|---|---|
| Opening line typed, a name strip, the frame dragged, "Happy" music, all in one save | the clip with exactly these; 36 s |
| A word corrected in *Fix words*, then a piece taken out and the rest swapped on the *Timeline* | 23.8 s clip in the new order |
| All of it in parts | 3 parts (65, 35 and 56 s) in one look, each ends with a sentence, "Part 1 of 3" on the picture |
| The whole video, edited | 160 s became 155.5 s, wide, with captions and without the added effects |
| Trailer | 31.6 s; made in 112 s, before the change below in 227 s |
| Two clips joined | 68.7 s, a video of its own with its own captions |
| Titles, chapters, thumbnails | 5 titles, 5 chapters, 6 thumbnails in 13 s |
| A post planned and dragged to another day in the month | moved, same hour |
| A client added and chosen for the video | new clips in the client's colour |
| *For Premiere Pro or DaVinci (ZIP)* | 5 files: the cuts, the recording, captions, the finished clip, a read-me; the cut list is valid XML |
| A joined video deleted | gone; the clips it was made of are still there |
| The app stopped and started again in the middle of a render | it went on by itself |

Sound of all these clips: -13.4 to -14.5 LUFS, peaks at or under -1.4 dBFS, no silence longer than 0.8 s. The new pages were also opened in the
width of a phone (nothing sticks out) and the calendar in the dark look.

**Faults this found, fixed before release**: unsaved cuts on the timeline and in *Edit by words* (there since 0.8.0) were lost when the page read the clip again;
a video being joined said "no clips were produced"; thumbnails were made of title cards although people were to be seen; descriptions said a
sentence twice and stopped in the middle; titles ended on "and" or "how"; the parts of one video each had another look and an opening line out of
half a sentence; a trailer looked through all the seconds between its sentences; a list card ran over the end of a sentence; clips that are not
scored showed "0"; the assistant took "old trains" for a question about trailers.

**Thirteen real videos, 0.8.8 against 0.9.0.** Talks on a sofa, podcasts with five people, a talk show, hosts of a game news show, game scenes, a
game with a face in the corner, a reaction, two travel and car vlogs, three memes. Each was given to both versions with the same sentence ("Make 1
Short of 30 to 45 seconds"), every finished clip was looked at in pictures spread over its length and measured.

| | 0.8.8 | 0.9.0 |
|---|---|---|
| Videos that gave a finished clip | 11 of 13 | **13 of 13** |
| Loudness within 1 LU of -14 LUFS (clips that have sound) | 8 of 11 | **12 of 12** |
| Time for the 11 videos both can do, together (4 CPU cores, two videos at a time) | 50 min 14 s | **40 min 4 s (20 % less)** |
| Shots of a clip in which a face is seen, average of the same 11 | 87 % | 90 % |
| Faces cut off at the side | 0 % | 0 % |
| Subtitles that are part of the video found (7 videos, with and without) | 4 of 7, 3 false alarms | **7 of 7, no false alarm** |
| Most memory FFmpeg took for a video of three minutes edited whole | - | 1.8 GB (7.2 GB before the fix below) |

One video (the reaction) took 4 % longer than before, all others less. The time is one run each; it depends on what else the computer does.
Summary, trailer, parts, whole video and the titles were made from eight of these videos; all finished. A game video without
speech has no summary or trailer, and the app says so.

**Faults these videos found, fixed**: a game video ran out of memory; a meme without any sound failed; a step that broke left the project on
"working" for ever; a scene card late in a long clip kept every picture before it in memory; memes were cut from 7 to 3 seconds; title slides were cut
at the side or zoomed; people in a row were shown twice; a stage with five people was a thin strip; streets were shown between two wide bars;
captions in thin letters could not be read on a bright picture; "Quest 3" became a card with the number 3; clips began with "And finally, number three".

**Known and left as it is**: words can stand on writing that is on somebody's shirt or on a name strip that is there for a second or two; game scenes with
their numbers around the edge are shown whole, with a soft background above and below.

**Not tested**: posting to LinkedIn, Threads and Bluesky, a real channel, Kick and YouTube's replay curve with the real services; captions in another
language and the AI model's choice for titles, summary and trailer with a real model (only with recorded answers); opening the ZIP in Premiere Pro or
DaVinci Resolve. The music was measured, not judged by a musician.


## Clip Doctor; the assistant answers sooner and knows the app (2026-12-27, 0.8.8)

Whole backend suite, slow media tests included: **1479 passed, 0 failed, 6 skipped**. Frontend type check passes. On real Windows
(Server 2022 and 2025) the *Windows installer* workflow installed, started, updated and removed the app from this version's code ([run
52054502007](https://github.com/TAHAMEO/moey-tool/actions/runs/52054502007)). The file in `dist/windows` was built from the same program code;
only these documents are newer in it.

**Clip Doctor**, through the running app (4 CPU cores, no graphics card) with real videos, real speech recognition and real rendering. YouTube was a
local copy of its documented API with a made-up channel of ten Shorts; **no real channel was used**, so nothing here says how many views a new
version gets.

| Short | Where many left | Why, as it says | New version | Reading it | Making it |
|---|---|---|---|---|---|
| English, 21 s, made elsewhere | 35 % at 0:02, 18 % at 0:05 | a hello, then filler words | 16 s, opens with "I lost $40,000 in one year." | 74 s | 23 s |
| Hindi, 21 s, made elsewhere | 32 % at 0:02, 21 % at 0:10 | a hello; the second one it can't explain, and says so | 14 s, opens with the biggest mistake; captions added | 70 s | 19 s |
| English, 11 s, made in CLIPFORGE | 34 % at 0:01, 16 % at 0:05 | nothing in the words | says it has no better cut (its look and captions stay when it is made again) | at once | 64 s |

Then: posting the new version (after the question who can see it), old against new over the same first days, making it again with a line taken
out, a phone-wide window, light and dark. **Faults this found, fixed before release**: a cut that changed nothing was called a better one; a new version
went out as private without a word about it; the graph's writing was too small on a phone.

**How soon the assistant answers.** The same 16 sentences, spoken by computer voices into a real browser call, 0.8.7 and 0.8.8 one after the
other on the same computer; seconds from the last word to the first word of the answer:

| | 0.8.7 | 0.8.8 |
|---|---|---|
| Middle value, all | 3.0 | **1.7** |
| English | 2.1 | **1.4** |
| Hindi | 3.4 | **2.6** |
| Longest | 4.9 (one got no answer: the call was hung up by mistake) | 3.7 |
| Sentences with a pause of about a second in the middle, heard whole | 0 of 6 | **5 of 6** |

Hearing: 40 other spoken sentences, understood 31 before and **35** now, in 0.6 instead of 0.9 seconds each.

**What it knows about the app** (231 subjects), without an AI model. Questions by somebody who had not seen its answers, each set counted at its
first try; what failed was then taught before the next set:

| | Right at once | Right one offered ("do you mean …?") | Wrong | No answer |
|---|---|---|---|---|
| 1st set, 100 questions | 47 | 17 | 20 | 16 |
| 2nd set, 60 questions | 35 (58 %) | 5 | 15 | 5 |
| 3rd set, 40 harder ones, mostly complaints, through the real chat | 15 (38 %) | 2 | 20 | 3 |
| 4th set, 50 everyday ones, through the real chat | **35 (70 %)** | 5 | 7 | 3 |

So about three of ten new questions still miss at first. With an AI model connected those go to the model, together with what is known about the
app; how often that is right was not measured. All 610 collected questions were then asked through the real chat: **none changed a setting**. Before, a complaint such as "the cuts sound awful" switched the sound effects off, and
"I keep saying Chiku and it doesn't listen" switched the assistant off. Of 100 sentences about other things it wrongly answered 2. English words in
Hinglish answers and captions are now spelt as people write them ("file", "views"; it was "fail", "vyooz").

**Nothing reported to Microsoft.** The library that runs the voices and the ears (onnxruntime) tried to report its use to Microsoft, in 0.8.7 too. A
small listener in place of the internet saw three attempts before; it is switched off now, and the listener sees none.

Not tested: a real YouTube channel, a real room with a real microphone, a home PC with Windows 10 or 11.

## Templates shown on people, sounds on words, headlines off the face (2026-12-26, 0.8.7)

Whole backend suite, slow media tests included: **1300 passed, 0 failed, 6 skipped**. Frontend type check passes. On real Windows
(Server 2022 and 2025) the *Windows installer* workflow installed, started, updated and removed the app from this version's code ([run
51989569065](https://github.com/TAHAMEO/moey-tool/actions/runs/51989569065)); after it only the template videos were made smaller.

- **All 68 template cards** were made again through the running app, with thirteen scenes: twelve with people who do not exist (made by
  open image and video models) and one drawn screen. Five moments of each were looked at.
- **Faults this found in the app, fixed before release**: a plant behind a speaker passed for a second face, and an ordinary video of one
  person was shown as a strip a third of the screen high (a reaction with a real small camera picture is still recognised: checked with one
  put together for this); a joke card lay on the face because the chin was reckoned too low; the headline of the full-screen templates
  covered the eyes of a close speaker; an icon landed on the chin over a game; the same plant got half of a split screen (now both people
  must be confirmed from close up: real people in the test videos are in 75 to 100 % of the looks, the plant in 29 %); the four colour-fade
  caption looks (gold, chrome, sunset, ice) left stripes of their letters up the screen; a big word "behind you" landed on the mouth when
  the head reaches the top of the picture (without room above the head it is left out now, and the Short's notes say so); the opening text
  covered the eyes of a low face when the captions had moved up over the head
  (its last small change, a smaller text when there is little room under the chin, came after the cards were made).

Not tested: a home PC with Windows 10 or 11, and the new sounds on real accounts. The people's lips do not follow the words exactly.

## Everybody in the picture, the assistant switched by word, own fonts, pictures (2026-12-25, 0.8.6)

Whole backend suite, slow media tests included: **1267 passed, 0 failed, 6 skipped**. Frontend type check passes; the production build is
part of the installer. It was run again after 16 functions that nothing used and the old installers were removed.

**Faces.** The same 10 videos through 0.8.5 and 0.8.6 (tables with 3 to 6 people, two hosts, a couple in a car, a walk through a city, a
reaction, a game, and a game and a film with a camera picture in the corner, those two put together for this test). 2013 faces were found in the
originals and looked for in the 9:16 frame each version chooses for the whole video (counted by a program from the frames, not from the
finished Shorts):

| | 0.8.5 | 0.8.6 |
|---|---|---|
| Face is in the picture | 67.7 % | **85.6 %** |
| and large enough to be seen clearly | 56.4 % | **75.4 %** |
| Cut by the edge | 3.8 % | **1.8 %** |

| In the picture / clearly, % | 0.8.5 | 0.8.6 | | 0.8.5 | 0.8.6 |
|---|---|---|---|---|---|
| Game with a camera corner | 68 / 51 | 100 / 95 | Reaction | 76 / 74 | 97 / 97 |
| Film with a camera corner | 59 / 49 | 89 / 78 | Two hosts | 78 / 78 | 84 / 83 |
| Table of five or six | 43 / 25 | 72 / 47 | Couple in a car | 90 / 87 | 95 / 91 |
| Three on a sofa | 56 / 53 | 95 / 95 | **Walk through a city** | 77 / 41 | **68 / 41** |
| Podcast of five | 83 / 72 | 90 / 90 | Game without a camera (8 faces) | 62 / 0 | 62 / 0 |

The walk got worse in the first number: faces are nearly twice as large (218 instead of 117 pixels), so fewer of the passers-by fit.

- **Through the running app**: Shorts of ten videos and two memes, every quality check passed, all looked at. A meme without sound is
  refused with the reason.
- **The assistant, typed**, in English, Hinglish, Hindi and Urdu, without an AI model: a set of 110 sentences 37 to 110; a second set of 120,
  written apart and never read while working, **22 to 96 (18 to 80 %)**. The first set was used while working and says less.
- **The assistant, spoken** by computer voices and heard by its own ear: 28 fresh Hindi tries 15 to 20; English 20 of 20 with both; Urdu
  weak (2 of 5). Heard in 1.5 to 2.1 seconds.
- **Pictures with words**: ten photos, English, Hindi and Urdu, four shapes, 35 pictures looked at.
- **Own fonts**: TTF, OTF, ZIP and fonts of variable weight; broken files, WOFF2 and TTC are refused with the reason.
- **Faults found by this and fixed before release**: a camera corner that was never put on top in the running app; a title cut at both sides;
  opening text over a chin; a face that jumped aside cut in half; white letters on a white card; two people framed for where they had sat before.

Not tested: a real Windows PC, a person's voice in a room, YouTube and Pexels themselves (not reachable from the test machine: videos and
photos came from public collections), real accounts and phones.

## Auto on different videos, orders to the assistant, Ollama, memory, templates (2026-12-25, 0.8.5)

Whole backend suite, slow media tests included: **1102 passed, 1 failed, 6 skipped**. The one failure expected an English answer to
a question in Hinglish; the assistant now answers in Hinglish, and the test was changed to say so. After that run a few small changes to
the assistant were made; the test files they touch were run again and pass, the whole suite was not.

- **Auto on 12 kinds of video** through the running app: 12 of 12 Shorts, every quality check passed, all looked at, 11 different
  looks: a video call got the two-speaker style, serious talks documentary and typewriter, a kitchen film paper stickers, a screen
  recording a minimal one, a game no jokes and a cool look. The *Auto* switch on *Video editing* was pressed in a browser.
- **Orders without a model**: 24 in four spellings are read, 19 sentences that are no orders are left alone; on real clips: memes off
  and warm colours, another look, a template, "calmer", one more clip.
- **A real Ollama on a processor without a graphics card** (4 cores): connecting by word; open talk in 9 to 13 seconds; an unusual
  order in 45 to 57 seconds. `qwen2.5:3b` answered Hindi in made-up words, `gemma3:4b` in sentences: the assistant now prefers the
  second for Hindi and says so when only the first is there. While a video is being made answers can run out of time; it says that.
- **Calls** with recorded voices in English, Hindi and Urdu: seven rounds over the version, with memory over "two days".
- **Templates**: all 64 previews were made anew and looked at. Own template from words, from a video and from a file; own sound in a Short.
- **Found by this and fixed**: a slow chat switched the local model off for videos too; a chat could wait 15 minutes for it; quiet
  styles had bright pink cards; a small model recoloured a clip when asked only about its sound.

Not tested: a real Windows PC, a graphics card, real accounts and phones, a real microphone in a room, larger Ollama models.

## Assistant, voices, the picture follows who talks, new captions (2026-12-25, 0.8.4)

Whole backend suite, slow media tests included: **928 passed, 0 failed, 6 skipped**. Frontend type check and production build pass.

- **The same 12 videos as in 0.8.3** through the running app, everything on Auto: 12 of 12 Shorts, every quality check passed,
  all looked at. The video call changed most: longest stretch without a larger change 29.5 to 5.0 s, changes per minute 2 to 18.
  The other ten that were measured have the same numbers as in 0.8.3; the Hindi one was looked at, not measured.
- **Eight orders to the assistant**, without an AI model: English 8, Hinglish 8, Hindi 8 (0.8.3: 8, 1, 0).
- **Voice-over** in Urdu on a video without speech, **Hinglish captions** on a Hindi talk, two new templates on made clips: all
  through the running app. The voice was checked by letting a speech model write down what it hears.
- **Dubbing** without an AI model stops with the reason and what to connect. The translation itself was tested with prepared answers.
- **WhatsApp and Telegram** against stand-in servers: number, first message, two-way talk, 24 hours, too large a video.
- **Voices on Windows**: the separate voice program with a real Windows Python under Wine, also from a folder named in Hindi letters.
- **Crash checks**: 433 broken requests (one server error found and fixed, none in the second run); the worker killed in the
  middle of a Short: picked up again by itself and finished.
- **Browser**: every new page and setting, computer and phone width, no errors, nothing wider than the screen.
- **Faults found by this and fixed before release**: "I would love to" drew a heart; the "boxed" captions never had their band;
  Inter came out thin on computers without it; "padhaee" for "padhai"; a description ending its sentence twice.

Not tested: a real Windows PC, a graphics card, real accounts and phones, a real AI model for translation and for finding
scenes, a microphone in a noisy room, how the voices sound to a person.

## Twelve kinds of video, compared with 0.8.2 (2026-12-23, 0.8.3)

Whole backend suite, slow media tests included: **828 passed, 0 failed, 6 skipped**. Frontend type check and production build pass.

- **The same 12 videos through 0.8.2 and 0.8.3** with the same request, everything on Auto: a talk on a dark stage, a video
  call, a screen recording, old black-and-white film, Hindi, Italian, gameplay, a science film, a film made of pictures, a
  tour without speech, an advert, an interview. 0.8.2 made 11 Shorts, 0.8.3 all 12. All were looked at.
- **Longest stretch without a larger change in the picture**: screen recording 45 to 9 s, interview 22 to 5 s, gardening film 16 to
  11 s. **Longer than before**: the video call (25 to 30 s: split-screen, no camera moves), gameplay (now 70 s long instead of 5).
- **Language**: 0.8.2 wrote Hindi in broken Latin letters and turned part of the Italian into English; both now come in their own language.
- **Memory**: FFmpeg's peak on the same edit 3247 to 726 MB, the picture identical (SSIM 1.0), the time the same.
- **Running copy in a browser**: every new setting changed and saved, phone width.
- **Crash checks**: 150 broken values for the new settings (no server error); the worker killed in the middle of a Short:
  picked up again by itself after 3 minutes and finished.
- **Faults found by this and fixed before release**: a dark stage lifted to grey by one mistaken face; a number that took its
  words from the next sentence; small talk drawn as a list; Urdu and Greek letters inside Hindi captions; the slow camera move that ran
  across the video's own cuts, too slow to be seen.

Not tested: a real Windows PC, a graphics card, real accounts, very long videos, Wikimedia Commons and Openverse live. Some
Hindi words are still heard wrong.

## Memes, reactions, animated scenes, new backgrounds (2026-12-22, 0.8.2)

Whole backend suite, slow media tests included: **780 passed, 0 failed, 6 skipped**. Frontend type check and production build pass.

- **Fault found and fixed before release**: with a new background, a clip that did not start at the beginning of its
  video took its picture from the wrong place and came out without sound. Now measured: 0 ms and 0 frames apart from the
  same clip without the new background. The quality check also refuses any Short whose sound is missing.
- **Real renders looked at**: all 6 reaction looks, 7 decorations, 6 frames, 6 kinds of memes, 15 backgrounds, the new
  templates, a fully animated Short.
- **Running copy in a browser**: every new setting changed and saved, an own meme and an own background added, phone width.
- **Crash checks**: 195 broken values for the new settings (no server error); the worker killed in the middle of a Short
  with every new effect on: picked up again by itself after 3 minutes and finished (54 s, sound and picture complete).

Not tested: a real Windows PC, a graphics card, real accounts. A new background is the slowest effect: every frame is cut out.

## Connect all, phone QR, posting by hand (2026-12-22, 0.8.1)

Whole backend suite, slow media tests included: **762 passed, 0 failed, 6 skipped**. Frontend type check and
production build pass.

- **Running copy in a browser**, against a stand-in for Zernio: two accounts connected in one window, card needed
  for the third, phone code shown, Google's file noticed in Downloads, posting by hand and taking it back.
- **Crash checks**: 144 broken requests to the new addresses (no server error), Zernio unreachable, the API killed
  and started again, the worker killed in the middle of a post (it went out, once).
- **Fault found and fixed**: if Zernio dropped CLIPFORGE's registration, every new sign-in stopped at an error page.
  CLIPFORGE now registers again by itself.
- **Setup** under Wine: Windows 7, 8 and 8.1 install and uninstall the shortcut to another PC; Windows 10 opens the
  full setup.

Not tested: a real Zernio, Google, TikTok, Instagram or Facebook account, a real phone, a real Windows PC.

## Templates, edit by words, simpler interface, older Windows (2026-12-22, 0.8.0)

Whole backend suite on the final backend code, slow media tests included: **721 passed, 0 failed, 6 skipped**. Frontend
type check and production build pass.

- **Memory fault found and fixed**: with a progress bar or icons plus cuts, the thumbnail still made FFmpeg hold
  every finished frame (up to 4.2 GB, then killed by the system). Peak now 934 MB on the same test
  (`test_the_still_does_not_make_ffmpeg_hold_the_whole_short`: 1748 MB without the fix, 667 MB with it).
- **Light PC** (`CLIPFORGE_MACHINE_TIER=light`): Words behind you, Gameplay below and Dark motivation all rendered
  and passed the quality check. No feature is switched off by the size of the PC.
- **Running copy**: upload → template → 2 Shorts (1080x1920, 29.97 fps) in 446 s on a busy 4-core machine; edit by
  words, undo, redo and find a moment used on them.
- **Setup** under Wine set to Windows 7 and 8.1: detected, the shortcut to another PC is made, uninstall removes it;
  set to Windows 10: goes on to the full installation.

Not tested: 0.8.0 on a real Windows PC, a graphics card, publishing to real accounts, very long videos.

## Pinterest removed (2026-12-19, 0.7.72)

Pinterest is no longer a platform CLIPFORGE connects to or publishes to: its sign-in, publishing, account
test, statistics, Pinterest Trends (Full automation), settings (platform choice, daily limit, "link Pins to
the full video"), Brain Chat / Claude (MCP) wording, the Pinterest skill and its docs are gone. Public
Pinterest **links still work as a video source** (a download, like X or Vimeo).

Left from before the update, and handled: a connected Pinterest account isn't listed or used; saved
settings, batch recipes and project requests that name Pinterest keep everything else (Pinterest is
dropped when they are read); a Pinterest post still waiting fails with "CLIPFORGE no longer publishes to
Pinterest" instead of going anywhere else; its statistics are no longer requested.
`test_pinterest_is_gone_and_what_was_left_of_it_is_harmless`.

Whole backend suite (not the slow media tests): 681 passed, 8 failed, 1 skipped. All 8 fail the same way
without these changes, in this container (MediaPipe / libEGL missing, an FFmpeg read timing out).
Frontend type check and production build pass; in a running copy, Settings → Accounts lists YouTube,
Instagram, TikTok, Facebook Pages and Google Drive.

## Easier connections, one-click Claude, adapts to how you work (2026-12-19, 0.7.71)

**Connections**

| Change | Why | Check |
|---|---|---|
| TikTok and Facebook check the client key / App ID and secret with the platform when they are saved (client-credentials request), and refuse wrong ones right there | A wrong or Production-instead-of-Sandbox key only showed up after the sign-in, as a vague error on the platform's page | `test_saving_an_app_checks_it_with_the_platform` (wrong key → 422 with the platform's message, nothing kept; right key → "verified") |
| Facebook Login for Business: optional Configuration ID, sent as `config_id` instead of `scope` | Business-type Meta apps answer "Feature unavailable" / show no Pages to a plain `scope` request | `test_facebook_login_for_business_uses_the_configuration` |
| Step-by-step set-up guides for Instagram, TikTok and Facebook in Settings → Accounts: "before you start", exact menus, the Sandbox route for TikTok (no review, no website), the Instagram-vs-Facebook app ID trap, testers, and a "common messages and the fix" list | The old 3–4 line guides left the owner stuck | Screenshots of each dialog in a running copy |
| Privacy policy and terms pages next to the sign-in relay (`deploy/oauth-relay/privacy.html`, `terms.html`; the Pages workflow publishes them) | TikTok's and Meta's app forms ask for them | Static, no scripts (CSP `default-src 'none'`); **live only after the next deploy from the default branch** |

**Claude (MCP)**: Settings → Claude (MCP) → *Add CLIPFORGE to Claude Desktop* merges the entry into
`claude_desktop_config.json` (backup first, every other setting kept, a broken file never overwritten),
and the page shows *Claude is connected* once Claude has talked to CLIPFORGE. Checked in a running copy:
the button merged the entry into a config with existing preferences, the command written there was run
exactly as Claude Desktop runs it (initialize → 8 tools → a tool call), and the page turned to
"Claude is connected — last used by claude-ai just now". `test_mcp.py`: 12 passed.

**Adapts to how you work** (`learning/habits.py`): caption and editing styles you keep choosing, how you
trim clips, when you schedule posts and what you approve become habits once they are clear (3–10
actions, see the module); new clips follow them, Brain Chat and Claude know them, and they are mirrored
into memory. Shown (and forgettable) in Learning Center → How you work; Settings → Clips → Advanced →
"Adapt to how I work" turns it off. `test_habits.py`: 7 passed; in a running copy, changing five clips'
captions to Bold Pop showed "Prefers the bold pop captions for clips".

Regression run of the related suites (social, connect, account test, MCP, habits, brain chat, automation,
publishing, scheduling, force publish, settings, learning, ratings, memory): 208 passed, 2 failed — both
fail the same way on 0.7.70 without these changes (`test_memory_survives_process_restart`,
`test_diagnostics_say_when_text_is_matched_by_words_only`: MediaPipe can't run in this container).

## Account connections and Claude (MCP) (2026-12-19, 0.7.70)

**Connections fixed** (contract-tested against local fakes; the real platforms were not reachable):

| Problem | Cause | Fix | Check |
|---|---|---|---|
| Connecting TikTok always failed after the sign-in | The profile was read with `username`, which needs the `user.info.profile` scope CLIPFORGE never asks for: TikTok refuses the whole request (`scope_not_authorized`) | Only the `user.info.basic` fields are read (`username` only when that scope was granted) | The TikTok fake now refuses like TikTok; the old code fails it with TikTok's own message, the new code connects |
| Instagram could fail on the answer's shape | Meta documents the token and profile answers wrapped in `{"data": [...]}`, permissions as one string and the type as "Business" | Both shapes accepted; the account type compared in any case | `test_instagram_answers_in_the_documented_shape` |
| A refused sign-in said only `access_denied`/`invalid_request`; an unexpected answer showed "Internal Server Error" in the pop-up | The platform's `error_description` was dropped; only `PlatformError` was caught | The platform's reason is shown; any other failure is logged and explained | `test_a_refused_sign_in_says_why`, `test_an_unexpected_answer_is_explained_not_a_blank_error` |

The shared sign-in page (`https://tahameo.github.io/moey-tool/connect.html`) was checked live: it answers and is identical to `deploy/oauth-relay/connect.html`.

**Claude (MCP)**: CLIPFORGE is an MCP server ([MCP.md](MCP.md)) — stdio (`clipforge mcp`, Windows:
`clipforge desktop mcp --root …`) and HTTP (`POST /api/mcp` with an owner-made access token). Checked:
the protocol, every tool, the token (shown once, stored as a hash, replaced, removed, refused from other
websites), and the real `clipforge mcp` / `clipforge desktop mcp` processes driven over stdin/stdout
(a link starts a video job; stdout carries protocol messages only).

## Renders that never fail, faster, sized to the PC (2026-12-18, 0.7.60)

Measured on 4 vCPU, 15 GiB, no GPU, FFmpeg 6.1 (and FFmpeg 7.0.2 where it says so). "Same picture"
means the new and old outputs were compared frame by frame: SSIM 1.000000, PSNR ∞ (bit-identical).

**Fixed**

| Problem | Cause | Fix | Check |
|---|---|---|---|
| "Rendering failed for every clip … [WinError 206] The filename or extension is too long" | Windows starts no program with a command line over 32,767 characters; a Short with cuts, captions, icons and sounds built a longer filter graph (23,600 characters for a 54 s clip in a 0.7.50 run here) | Every filter value over 1,000 characters goes in a file (`-/filter_complex` on FFmpeg 7+, `-filter_complex_script` before); per-cut inputs counted against the limit too | A 45,000-character graph renders; the command line stays under 4,000 (`test_command_length.py`, on FFmpeg 6.1 and 7.0.2); a documentary-style 148 s clip: 25,396 → 1,979 characters |
| Every Short of a vertical video failed: FFmpeg crashed (`free(): invalid size`, FFmpeg 6.1; segfault on 7.0.2) | The colour grade's black/white-point stretch used `colorlevels`, which corrupts memory in some full graphs | The same stretch as a lookup table (`lutrgb`): PSNR 63.5 dB against colorlevels (no visible difference) | The crashing command replayed with the lookup table: renders |
| A reaction video (facecam over another video) was split into two stacked scenes | The podcast skill turned split-screen on, and two faces were taken for two seated people | Split-screen needs two faces at the same height, out of the corners and steady; a facecam inset is found by its frame (`inset_box`, 0.3–1.5 s) or by its face, and the frame is then kept whole | Reaction test video: inset found; 9 ordinary videos (interviews, square, vertical, slides, lower-third, animation): none |
| The render job was registered under the wrong function (found in a whole-app run of this release, before it shipped) | A helper placed under the decorator | Fixed; `test_every_media_step_is_registered_to_its_own_handler` | Whole-app runs below |

**Faster, same picture**

| Render | 0.7.50 | 0.7.60 | |
|---|---|---|---|
| Bold Creator, 54 s vertical, filters + encode (FFmpeg 6.1) | 91.6 s | 57.9 s | −37 %, same picture |
| Same on FFmpeg 7.0.2 | 76.8 s | 50.2 s | −35 % |
| Documentary, 148 s from a landscape interview: final encode | 282 s | 148 s | −48 %, same picture |
| Same, whole render (finding the speaker, encode, focus pass) | 357 s | 222 s | −38 % |

Why: the explainer card's blur and darkening ran on every frame of the clip for a 2-second card
(55 % of the filter time); now only while the card shows (`enable`). `trim` was tried and rejected:
FFmpeg then held every frame before the card in memory (1.0 → 4.7 GB). The bottom blur works on
the band it shows, the focus-pull background only during its window. Peak memory unchanged (1.0 GB).

**Sized to the PC** (`media/machine.py`): memory, processor threads and free disk are read once.
Light (< 7.5 GB or ≤ 2 threads): FFmpeg on ≤ 4 threads, fewer cut inputs per encode, fewer face
samples. Strong (≥ 15 GB and ≥ 8 threads): two Shorts render side by side; studio (≥ 31 GB, ≥ 16
threads): three. A second render starts only while 3 GB are free; every render waits (up to 90 s)
for 1.5 GB; download, prepare and render check free disk first and say what to free. Speech
recognition runs on one thread per real core. Quality settings never change with the tier.

**Time bar**: the render now reports its progress (it reported none: the bar only counted down from
history). Its own pace is trusted from 15 % (fully from half way), because finding the speaker is
slower per percent than the encode; starting rates re-measured (render 1.5 s per clip second).

**Planning**: a clip that opens in the middle of a sentence, on a bare answer ("I do, I do …") or on
a sentence that leans on earlier talk ("And how beautiful is that?") now opens on the next full
sentence within its first 30 % ("What's it like to work for the Park Service …?"). Interviews are
planned as conversations, not tips ("you can" alone no longer makes a tip).

**Whole-app runs** (chat link → download → speech → plan → render, as the owner uses it; 4 vCPU):

| Round | Videos | Shorts | Found | Fixed in this release |
|---|---|---|---|---|
| 1 | reaction (facecam over a video), vertical interview | 5 | every vertical Short failed (FFmpeg crash, `colorlevels`); the render job registered under a helper | both |
| 2 | 6-min landscape interview, audio interview on text cards, square, vertical | 9, all passed QC | openings on "And how beautiful is that?"; text-card interview shrunk to small grey words; time bar off by up to 2× during renders | all three |
| 3 | text-card interview, landscape interview, reaction | 6, all passed QC | the audiogram was not chosen (a subtitle band was found first); a clip opening mid-sentence with no full sentence soon after | both (the clip now starts where the sentence began) |
| 4 | text-card interview, vertical interview, reaction | 6, all passed QC | "but..." (trailing off) was read as the end of a sentence, so one opening mid-sentence was not seen | fixed and unit-tested (not run end-to-end again) |

Round 3 checks: "And how beautiful is that?" → opens on "What's it like to work for the Park
Service …?"; the reaction video's Shorts keep the frame whole; time bar median error 15–26 %.

**Captions**: the breaks of each phrase are chosen together — no lone last word ("I really like /
this one." not "… this / one."), and a line does not end on "the", "and", "of", "that" when another
split avoids it. An audio interview published as text cards becomes an audiogram (waveform and
CLIPFORGE's large captions) instead of the small cards shrunk into the Short (switch:
`text_card_audiogram`).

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
