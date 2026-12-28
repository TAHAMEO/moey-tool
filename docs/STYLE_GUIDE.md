# CLIPFORGE house style ("signature", 0.7.15)

This is the default look of every 9:16 clip from version 0.7.15 onwards. It is based on public
guides and analyses of short-form clips (OpusClip's caption and 13.5M-clip studies, Kapwing,
Submagic, Riverside, Reap's safe-zone guide, CapCut's hook guides). Every point below is a
setting, so a creator can turn it off or choose another caption style.

## Editing styles (0.7.20)

Video editing (in the menu, above Schedule) > Editing style. A style sets the captions (animation, font, colours,
effect, size, letter case), the zooms and pacing, and the progress bar in one click.

| Style | Looks like | Motion | For |
|---|---|---|---|
| Auto (default) | Picks one of the styles below for each clip and says why on the clip | — | Everything |
| Signature | Anton, one bold line, spoken word yellow, key words green | punch-in on cuts | Talking clips |
| Bold Creator | Poppins Black capitals, yellow / green, soft shadow | normal zooms, fast pacing | Business, money, how-to |
| High Energy | Luckiest Guy, words pop in one by one, large | strong zooms, fast pacing | Gaming, challenges, reactions |
| Clean Podcast | Poppins ExtraBold, sentence case, warm yellow, soft shadow | subtle zooms, no progress bar | Interviews, podcasts |
| Apple Glow | Inter (Apple-style), sentence case, soft white glow, sky-blue spoken word | subtle zooms | Minimal, aesthetic, tech |
| Lightning Neon | Righteous, electric-blue glow that flickers in with each line | normal zooms, fast pacing | Hype, tech, night |

0.7.20 also adds, from what is trending in Shorts now (bold-yellow captions are saturating; "dynamic
minimal" is rising; Montserrat ExtraBold, Poppins and Roboto Black read best; no thin or script fonts
for main captions):

| Style | Looks like | Motion | For |
|---|---|---|---|
| Apple Motion | Inter, sentence case; each word fades in from a soft blur; key words soft blue | subtle push-ins, blur transitions + soft whoosh, no progress bar | Product, tech, premium |
| Dynamic Minimal | Small Montserrat, words one by one, one lime key word | subtle zooms, pacing | Modern creators, commentary |
| Pill Box | Black Poppins on a white box, spoken word pink | subtle zooms | Lifestyle, storytime, food |
| Documentary | Oswald, small, understated | no zooms, dips to black | Interviews, history |
| Comic Pop | Bangers, yellow and red, big pops | strong zooms, pacing, white flash + whoosh | Memes, reactions |
| Karaoke Sweep | Montserrat, each word fills green | normal zooms | Music, quotes |
| Storytime Marker | Permanent Marker, sentence case, coral | subtle zooms | Vlogs, personal stories |

**Transitions** happen only where the clip jumps over skipped content (at least 1.2 s of the source),
never on a removed pause, at most one every 5 s, never in the first or last second: a white flash, a
quick dip to black, or a soft blur, with an optional synthesized whoosh well under the voice.
**Colour boost** (off by default) lifts contrast and colour a little.

**Sound effects** (Video editing > Picture and sound): *Auto* follows the editing style and the video.
A whoosh (or a brighter swish with a flash) on each transition, a pop when the text hook lands, a
short "drop" on a number or a very strong word, a rising tone just before the answer to a question, a
ding on the re-hook line, a soft impact on an emphasis zoom. At most one every 2.5 s, two of a kind and
six per clip, well under the voice (−16 dB, adjustable). Calm styles get none or only soft ones.
Sounds: synthesized by FFmpeg, plus Kenney's "Interface Sounds" (CC0); your own (Settings > Media
library, "Sound effect", named whoosh / pop / ding / impact / riser / click) replace them.

**Keyword icons** (motion graphics): when a concept is said (money 💰, time ⏰, an idea 💡, growth 📈,
a warning ⚠️, love ❤️, food 🍔, a win 🏆, shock 😱 … 32 in all), its 3D icon rises in just above the
caption line, holds 1.4 s and fades; one every 4 s at most, five per clip, never during the text hook.
Icons: Google's Noto Emoji 3D (open licence).

**Words behind the speaker** (style *Behind the Speaker*, or Video editing > Picture and sound): the
clip's strongest words (a number, the topic, a strong emotion) appear huge at the top of the head, one
every 3.5 s, and the person is cut out and put back in front of them (MediaPipe's selfie segmenter, a
soft-edged mask on every frame), the way editors layer it in Premiere Pro or CapCut. The captions stay
in front. It adds a second encode (CRF 16) and about 1.5x the clip's length in time; on a fast-moving
subject the edge can flicker. **Soft blur at the bottom**: from 70 % of the height down the picture
blurs and darkens a little (fully from 90 %), drawing the eye up and steadying the captions; used by
Apple Motion, Clean Podcast, Documentary and Behind the Speaker.

**What editors' guides teach** (now bundled as skills in the Skills page): bold sans-serif, never thin
or script fonts for main captions; 2-5 words on one line; centred in the middle 80 % of the width,
65-80 % down; one caption font, a second only for hooks or big words; capitals for energy, sentence
case for calm and premium; contrast first (outline, shadow or a box).

Auto's rules: a funny moment or fast, lively speech → High Energy; money / business / how-to talk →
Bold Creator; a conversation or calm, slow speech → Clean Podcast; tech or design talk → Apple Glow;
otherwise Signature. *Add style* takes a small JSON file with the same fields (*Download a style file
to edit* gives an example); a wrong font, colour or effect is refused with the reason.

**Captions** (Video editing > Captions) change any part of the style: 10 bundled fonts
(Anton, Bebas Neue, Poppins Black, Poppins ExtraBold, Inter, Luckiest Guy, Bangers, Archivo Black,
Lilita One, Righteous, Montserrat ExtraBold, Roboto Black, Manrope ExtraBold, Outfit Bold, Oswald Bold,
Space Grotesk Bold, Permanent Marker, Caveat Brush, Bowlby One, Titan One; all open licences), the text / spoken-word / key-word colours, the effect
(outline, soft shadow, soft glow, neon glow, lightning), size and letter case. A font change keeps the
same visible size (capital height). Glow effects draw a blurred copy of each line under it, so the
words stay sharp. The text hook uses the same font as the captions.

## What's new in 0.12.0

- Words of the ready-made videos stay above the buttons of TikTok, Shorts and Reels, and have an outline or a dark shade on bright pictures. 180 combinations of
  templates, designs and shapes are checked with *Look it over*.
- *Finish it for me* zooms closer at new sentences, and gives every piece of the same shot the same colours.

## What's new in 0.11.0

- Captions in the Editor have eight looks; in seven of them the word that is being said stands out (colour, box, size or glow).
- *Cut to the beat* puts every cut within about a hundredth of a second of a beat; the music ends with the last picture.
- Buttons in the Editor are large, with words on them; a picture alone is never the only sign of what a button does in *Simple*.

## What's new in 0.10.0

- A clip never opens with a fade from black; the first picture is the first thing people see.
- Rows of people follow who is there: a row ends when its person leaves.
- Thumbnails: one of 26 designs, chosen by what is said; at most a few words, never over the face.
- Hinglish captions write English words in English.

## What's new in 0.8.7

| Template | What it does | Good for |
|---|---|---|
| Red carpet | Camera flashes with their shutter sound at the start and on strong words; shining gold words | Launches, fashion, announcements |
| Shiny words | A light runs through every spoken word | Brands, offers |
| Rolling words | One big word at a time rolls into place | Lists, quick lines |
| Neon drama | Night-film colours, cinema bars, lights in the air, quiet words | Short dramas, confessions |

New caption motions: **Shine** and **Roll**. New transition: **Camera flashes**. With full sound effects, twelve things are heard when
they are said (money, a photo, an email, a phone call, a book, a storm ...), at most three in a Short, each once.

Also better: a headline over a full-screen picture goes onto the chest when a close face is where it usually stands; joke cards never
cover the face or the captions (without room they become a small sticker); an icon stays off the chin in the layouts with a game below;
a plant behind a speaker is no longer taken for a second face, which had shown an ordinary video as a narrow strip.

## What's new in 0.8.5

- **A template is the whole edit**: the screen, a headline, a second video, captions, cuts, camera, what appears on the screen,
  colour, sound and length. Click a template to read all of it in words. Its picture is a real edit made by CLIPFORGE with
  sound (0.8.7: of people made by AI).
- **Sixteen "Viral now" templates**, 64 in all: Green-screen explainer, Double screen, Satisfying split, Question card, Post
  video (white and dark), Colour card, Wait for it, Top ranking, Video essay, Faceless facts, Fast cuts, One take, Phone
  cinema, Cozy diary, Hot take. They are our own recipes for formats that several published trend reports name; no template
  file of another app was copied.
- **New screens**: a rounded card on a coloured page, a headline that stays on top, moving pictures above the speaker. A
  built-in game or pattern plays below the speaker when you have no video of your own for it.
- **Add your own** (*Templates → Add your own*): describe it in English, Hindi or Urdu; give a finished Short, whose layout,
  colours and pace are measured (the video is then thrown away); or open a template file. The editor opens with the result
  and what was understood, and nothing is saved before you press Save. Files of other apps (CapCut and so on) don't open:
  save a video made with them and give that.
- **Your own sounds** (*Video editing → Animations and sound*): instead of a built-in sound, or when you say a word.
- **Describe a style** (*Video editing → Style and captions*): a caption style from a sentence.
- **Auto varies**: each clip gets a look that suits it and that the last clips didn't have; *Another look* gives a different one.

## What's new in 0.8.4

- **Seven new ways for words to move**: *Stack* (words build up around one huge word), *Sticker* (cut-out words, a little
  crooked), *Wave*, *Decode* (letters scramble and lock into the word), *Focus* (only the spoken word is sharp), *Bubble*
  (a round speech bubble) and *Glass* (a clear rounded pane).
- **Four letter fills**: gold, chrome, sunset, ice. A spoken or key word in a colour of its own keeps that colour.
- **Twelve new templates**, 48 in all: Clear glass, Stacked punch, Paper sticker, Speech bubble, Letter wave, Code breaker,
  Soft focus, Gold letters, Chrome, Sunset, Ice cold, Yellow classic.
- **Template, motion and effect cards show the captions themselves**, drawn by the renderer that makes your Shorts; they move
  under the pointer. After changing a look, run `scripts/make_caption_previews.py` (names or prefixes make only those).
- **Hinglish captions**: Hindi speech written the way people type it, for all videos or one clip.
- **Two people**: the picture follows who is talking, see [Visual editing](VISUAL.md#split-screen).

## What's new in 0.8.3

- **The edit looks at the picture, not only at the words**: a speaker, a still picture (a slide behind a talk), a screen
  recording, or scenery each get their own plan. The style is chosen from the words of *this clip* and its picture; a
  serious subject gets calm captions and nothing playful, also in Hindi, Urdu and Roman Urdu.
- **Scenes above the speaker**: the picture slides down, the drawing comes in above it, and the speaker keeps talking in
  view. Only where the face and the captions stay clear. New drawings: a percentage ring, rolling years, two numbers
  against each other, a place on a globe.
- **Screens and slides**: the whole screen first, then a close view of the part that changes, and the camera follows it.
- **Two people in a video call** each get half of the picture (split-screen is now on by default).
- **Colour per shot**: every camera gets its own correction, the same camera always the same one. A dark stage stays
  dark, a face against the light is lifted, black-and-white is left alone.
- **J-cuts**: at a jump the next sentence is heard a moment before it is seen, only over silence.
- **Free B-roll photos** without a key, see [Visual editing](VISUAL.md#free-photos-083).
- **Quiet videos** (a game, a walk, a craft) keep their quiet parts.
- **Videos where nobody speaks** are now cut too: by movement, new shots, people in view and louder sound. Before, they
  stopped with "No speech was recognised". They get no captions and no hook text.
- **The language really spoken**: a video clearly in Hindi, Urdu, Italian… gets its captions in that language even when Settings
  say English. Before, its speech was written as English nonsense. Naming a language in the request always wins.
- **A video's own black bars** are left out, so the picture is larger.

## What's new in 0.8.2

- **Memes** (*Video editing → Memes*): stickers, funny alerts (phone message, error box, achievement, breaking news),
  pixel sunglasses that stay on the eyes, question marks, confetti, and your own memes from the media library. One at a
  time, never on the face or the captions, with their own quiet sound. Everything built in is free to use: Noto Emoji
  (Apache 2.0) or made for CLIPFORGE. No film stills, famous meme pictures or ripped sounds.
- **Shocked moments**: a snap zoom with a flash, black and white with cinema bars, comic speed lines, glitch, a black
  screen with the word, or a red alarm; chosen by what is said, up to 3 a clip.
- **Camera**: a slow move to the speaker's eyes that follows them, and zooms in and out on strong words.
- **Animated scenes**: numbers, charts, this-or-that cards, checklists, questions, icons and moving type, as B-roll or as
  the whole Short (also for audio only), in six colour sets.
- **New background**: the speaker is cut out in front of one of 13 pictures, their own room blurred or in grey, or your
  own picture or video. A clip with no clear person keeps its background.
- **Decoration**: dust, light leaks, old film, bokeh, snow, sparks, VHS; six frames.
- **12 more templates** (36 in all) and **13 more fonts** (52 in all, every added one under the SIL Open Font License).

## What's new in 0.8.0

- **Templates**: 24 ready-made looks (podcast, teaching, business, stories, motivation, fun and gaming, news, clean).
  A template sets the captions, headline, layout, colour and motion together. Pick one for every Short, one message or
  one clip; copy one to make your own; save and load them as files.
- **Six caption animations**: Word box, Lyrics, Glow word, Flip, Zoom line, Editorial.
- **19 more caption fonts** (39 in all), every one under the SIL Open Font License.
- **Panel layouts**: a headline above the picture, the speaker above gameplay, a framed card.

## What's new in 0.7.50

- Plan, review, then edit: before a clip is edited CLIPFORGE writes its plan (what kind of clip, its
  promise, its beats, the risks to retention, the edit) and a reviewer pass improves it (weak hook ->
  text hook, long still shots -> camera drift, slow speech -> explainer cards, an emotional story ->
  grey world on its big lines, too many effects -> fewer). Shown as "Plan" on each clip.
- Colour (correct, then the look): Auto correction measured on each clip (levels, exposure, white
  balance, shadows of badly lit scenes, saturation, a gentle sharpen of soft pictures, each only when
  needed and only part of the way), a look (Cinematic, Warm, Cool, Moody, Vivid, Film, B&W, Vintage;
  each style has one) at a strength, your own .cube LUT from the media library, and sliders. Applied to
  the cropped picture before it is enlarged.
- Backgrounds: the person is cut out on every frame (and held over from the frame before, so a hand
  or hair the model misses for a frame is never drawn over); background moods for the strong lines or
  the whole clip: blur, black-and-white world with the speaker in colour, dim spotlight, dreamy, warm,
  cool.
- Stock B-roll from Pexels with your free API key (saved encrypted).
- Timeline: drag the mark's edges, snap to sentences, zoom, the words under the player, Space/I/O keys.
- Adjust on a clip: colour look and background mood too.

## What's new in 0.7.40

- The text hook and re-hook lines are placed off the speaker's face on the output frame (they used to
  sit in the middle third, where a close-up's face is).
- Clip length "Auto": each clip is the whole engaging part (no preferred length; up to 179 s for
  YouTube, 90 s when Instagram is a target), or about 20/30/45/60 s, or a custom range.
- Camera: "Podcast" drifts slowly in on the speaker through each shot and resets on the cut; "Focus
  moments" blur the background above the captions (the speaker stays sharp) on the strongest lines.
  All zooms of a clip run in one filter (a podcast clip went from 13 GB to ~1-2 GB of memory).
- Explainer cards (generated B-roll): a 2-second cut-away where the frame blurs, a big icon of the
  concept pops in and the spoken word shows under it; the voice keeps playing.
- New style: Podcast Cinema. Auto also looks at the whole video (a podcast, a lesson, a story) when a
  clip's own words don't decide.
- Timeline on the video page: the source video, its clips as bars; mark a stretch and clip it, or
  Auto to find the best new moment there. Adjust on a clip changes that clip's style and add-ons only.

## What's new in 0.7.30

- Caption motions: Bounce (the spoken word lands big and bounces), Typewriter (letter by letter), One word
  (one huge word at a time), Hollow fill (outlines that fill as spoken). Editing styles using them: Punch Word,
  Typewriter Story, Hollow Pop.
- Sound: five levels (Auto, Full, Soft, Transitions only, Off); every built-in sound can be played in
  Video editing → Sound; voice clean-up and levelling switches there.
- Words behind the speaker: at most 6 per clip, at least 5 s apart (editors use it sparingly); only the
  stretches with a word are redrawn and the rest of the Short is copied untouched (when the Short was
  encoded on the processor), so it is faster and most of it is encoded once.
- A video can be paused, resumed and cancelled from its card in the chat; a pause stops the download or
  render at once and resume carries on from where it stopped.

## Captions

| Rule | What CLIPFORGE does | Setting |
|---|---|---|
| Big, bold, easy to read with the sound off | Anton, about 6.4% of the frame height, uppercase, white, 6.5 px black outline and a soft shadow | Settings > Clips > Caption style: Signature |
| Short lines | 2–4 words, always **one** line. A long line is shrunk to fit instead of wrapping | (automatic) |
| Follow the voice | The word being spoken turns yellow (#FFE500) and grows a little (112%) | (part of the style) |
| Colour only what matters | At most one word per line is green (#3CF07A), and only when it clearly carries the line: a number, a strong emotion, the topic word, a rare word | (part of the style) |
| New line = small motion | Each line pops in (88% → 100% in 90 ms) with a 60 ms fade | (part of the style) |
| Never on text already in the picture | A name strip, title or channel name that stays on screen is found, and the caption line moves to the nearest free place; a text hook always sits above the caption line shown with it | (with Keep captions off faces) |
| Never on a face | Captions sit at about 74% of the height; when a face is there they move below the chin, or above the head | Keep captions off faces |
| Platform safe zone | Never in the bottom 20% (buttons, description) or the top 12% | (automatic) |
| One set of captions | Subtitles already burned into the source are framed out; on a "text on black" card that already shows the words, CLIPFORGE adds no captions | Hide subtitles that are already in the video |
| Clean words | "um"/"uh" are never shown, even when they could not be cut from the audio. Everyday words ("take", "work", "well") are never coloured | Remove filler words |

## Framing and motion

- One speaker: the face is tracked and kept in the centre (smooth camera, One-Euro filter).
  A person who drops out of face detection for up to 2.5 s keeps the same track.
- A far-away speaker (face less than 20% of the frame width) is brought closer, up to 1.43×,
  never past the point where the picture would get soft (the window keeps at least 70% of the
  source height). Setting: Frame far-away speakers closer.
- A square source is widened to 4:5 over a blurred fill only when the speaker is large (face at
  least 35% of the width); otherwise it is cropped to 9:16 around the face. A vertical source
  keeps the face centred too.
- Two people speaking one after another: the camera holds each person while they talk.
- Jump cuts: pauses over 0.5 s and single "um"/"uh" words are removed; every cut changes the
  zoom a little (punch-in), so the picture changes every few seconds.

## Motion graphics

| Rule | What CLIPFORGE does | Setting |
|---|---|---|
| Show how much is left | A thin bar (about 12 px, accent colour over a dark track) along the top edge fills as the Short plays; the bottom is left to the platform's own bar | Progress bar (ON) |
| Text that moves | Caption lines pop in; the optional text hook pops from 92% to 100% in 160 ms, with every word already on frame one | (part of the style) |
| Animations that follow the words (0.7.20) | A said number counts up (a percentage also fills a bar), a tick draws itself in on "right", a cross on "wrong", an arrow rises on "grow" / drops on "lose", a numbered badge on "first" / "step two", lines burst on "boom". Up to 3 per clip (6 on "More"), at least 5 s apart, never with the hook text or an icon, just above the captions. Drawn by libass in the captions pass: no extra encode | Video editing > Animations (Auto) |
| A visual change every few seconds | Punch-in on every jump cut; optional eased push-in on the hook and 6% pacing punch-ins every 2.5–5 s | Subtle zoom on cuts (ON); Motion effects and Pacing (OFF, Settings > Visual) |

## Picture and sound quality

- A 9:16 crop of a landscape video is enlarged about 1.8× (2.5× with close framing). A light
  sharpening of the brightness, done before the enlargement, brings it nearer the full-resolution
  picture: +1.8 dB PSNR at 1.3×, +1.1 dB at 1.8×, +0.7 dB at 2.5×. Setting: Sharpen enlarged picture.
- Constant zooms (pacing, payoff punch-ins) are a crop + lanczos enlargement: sharper than the
  eased-zoom filter and far cheaper.
- Sound: rumble under 80 Hz removed and steady background noise gently lowered (at most 12 dB;
  noise in the pauses 4–5 dB lower in a test), then evened out and set to −14 LUFS; AAC 320 kbps
  (YouTube recommends 384 kbps for uploads). Settings: Clean up the voice, Even out the voice.
- Video: H.264 High, CRF 18 (best quality), the source's frame rate, 2-second keyframes, fast start.

## Hook and length

- The clip starts on a complete thought: openers like "however", "so", "لیکن", "तो" pull in
  the previous sentence.
- Optional text hook (Settings > Clips > "Fix weak openings", off by default): a 2–5 word phrase taken from the clip
  itself ("BORN IN 1978", "WHY DO 90% OF STARTUPS FAIL?"), shown just under the chin for the first
  seconds. Small words never start or end it, and a stumble ("you you") is removed.
- A clip ends when its moment is over (0.7.20, "End when the moment is over", on): the last sentence
  is finished, a line that carries the moment on ("and then…", "until…") or a short reaction ("no
  way", "haha") is kept, the room's reaction (laughter, applause, a gasp) is kept, and when nobody
  speaks but the picture keeps moving (a jump, a fall) the clip runs to the next shot. At most 12 s
  more and never past the longest length.
- Words behind the speaker (0.7.20 update): placed at the height and size where the head hides the
  least of them (editors put them big, across the top). With little headroom the word is made
  smaller and only the bottom ~40% of the letters is tucked behind the head, so it reads in full;
  the face always stays clear.
- Clips are 20–59 s; the selector spreads its search over the whole video and never returns two
  clips that overlap more than 5%.

## Technical

- The cut points sit on the source frame grid; picture and sound stay in sync within one frame
  (measured median 5 ms, worst 16 ms, the same as the source).
- FFmpeg runs at below-normal priority so the computer stays usable while it renders.
