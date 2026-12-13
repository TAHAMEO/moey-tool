# CLIPFORGE house style ("signature", 0.7.15)

This is the default look of every 9:16 clip from version 0.7.15 onwards. It is based on public
guides and analyses of short-form clips (OpusClip's caption and 13.5M-clip studies, Kapwing,
Submagic, Riverside, Reap's safe-zone guide, CapCut's hook guides). Every point below is a
setting, so a creator can turn it off or choose another caption style.

## Captions

| Rule | What CLIPFORGE does | Setting |
|---|---|---|
| Big, bold, easy to read with the sound off | Anton, about 6.4% of the frame height, uppercase, white, 6.5 px black outline and a soft shadow | Settings > Clips > Caption style: Signature |
| Short lines | 2–4 words, always **one** line. A long line is shrunk to fit instead of wrapping | (automatic) |
| Follow the voice | The word being spoken turns yellow (#FFE500) and grows a little (112%) | (part of the style) |
| Colour only what matters | At most one word per line is green (#3CF07A), and only when it clearly carries the line: a number, a strong emotion, the topic word, a rare word | (part of the style) |
| New line = small motion | Each line pops in (88% → 100% in 90 ms) with a 60 ms fade | (part of the style) |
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

## Hook and length

- The clip starts on a complete thought: openers like "however", "so", "لیکن", "तो" pull in
  the previous sentence.
- Optional text hook (Settings > Clips > "Fix weak openings", off by default): a 2–5 word phrase taken from the clip
  itself ("BORN IN 1978", "WHY DO 90% OF STARTUPS FAIL?"), shown just under the chin for the first
  seconds. Small words never start or end it, and a stumble ("you you") is removed.
- Clips are 20–59 s; the selector spreads its search over the whole video and never returns two
  clips that overlap more than 5%.

## Technical

- The cut points sit on the source frame grid; picture and sound stay in sync within one frame
  (measured median 5 ms, worst 16 ms, the same as the source).
- FFmpeg runs at below-normal priority so the computer stays usable while it renders.
