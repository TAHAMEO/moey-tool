# Clip-selection evaluation set

Measures how many of the clips CLIPFORGE picks from a talk are moments a viewer would want
(`scripts/clip_eval.py`; the results per version are in `docs/TEST_RESULTS.md`).

| Folder | What |
|---|---|
| `talks/en`, `talks/ur` | 26 English and 19 Urdu talks: each video's subtitle lines with their times (no audio, no video) |
| `marks/en`, `marks/ur` | the good moments of each talk, marked by `RUBRIC.md` before any change to the clip finder: start, end, strength (3–5), kind and a one-line reason; 178 English and 133 Urdu moments |
| `RUBRIC.md` | how the moments were marked, and by whom |

25 English and 14 Urdu talks are usable. The others are marked `"usable": false` with the reason (for
example screen-recorded Excel tutorials whose steps only make sense while watching the screen) and are
skipped. The talks cover interviews, lectures, sermons, podcasts, speeches, explainers, tutorials and
vlogs: 6.9 hours of English and 4.7 hours of Urdu. Talks whose ids are listed as *development* in
`docs/TEST_RESULTS.md` were looked at while the clip finder was tuned. The others are kept as a held-out half.

## Source and licence

The subtitle lines come from **YODAS2.1** (`espnet/yodas2.1` on Hugging Face, from the ESPnet project:
X. Li, S. Takamichi, T. Saeki, W. Chen, S. Shiota and S. Watanabe, *YODAS: YouTube-Oriented Dataset for
Audio and Speech*, IEEE ASRU 2023). It collects YouTube videos whose creators published them under
YouTube's Creative Commons licence (CC BY 3.0), and the dataset is released under **CC BY 4.0**
(https://creativecommons.org/licenses/by/4.0/). Each talk file names its original video in
`source` (its YouTube address) and its place in the dataset in `shard`; the credit for each talk goes to
the creator of that video. Changes: only the subtitle lines and their times were kept, for the talks
listed here. The marks are new work (see `RUBRIC.md`) and are released under the same licence.

This folder is test data for developers. It is not part of the installed app.
