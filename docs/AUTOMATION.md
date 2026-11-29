# Full automation (Autopilot) and several accounts

Added 2026-11-29 (trending videos as a source: 0.5.1). Page: **Full automation** in the side bar.
Code: `backend/clipforge/automation/`, `api/routes/automation.py`, `handlers/automation_jobs.py`;
settings section `automation`.

## What it does

When switched on, every *N* hours (default 6) a run:

1. **Reads trends** from official APIs — metadata only, never media:
   - YouTube: the trending chart for your country (1 quota unit) and the most viewed recent videos for
     each of your niche topics (`search.list`, 100 units each — skipped when today's quota is needed
     for uploads; 3,500 units are always kept free);
   - with the **trending videos** source on: 50 chart entries instead of 25 (same 1 unit) and the
     most viewed Shorts of the last 7 days (YouTube's API has no Shorts chart, so one `search.list`
     for short videos tagged #shorts — with a niche, one niche topic per run, in turn);
   - Pinterest: the Trends API's fastest-growing keywords (needs a connected Pinterest account).
   - TikTok and Instagram give apps no trending feed (TikTok's Research API is for approved academic
     research; Instagram Login has no hashtag search), so they are not scanned. Facebook and Twitch
     are left out as you asked.
2. **Ranks topics**: what several trending items are about, weighted by how fast they grow (log of
   views per hour), kept inside your niche when you set one, and multiplied by what worked on your
   own posts (below). Each topic says why: "in 4 trending items (top: '…', 52,000/h); your niche".
   Hashtags that say nothing about a video (#shorts, #viral, #fyp, #trending…) are not topics.
3. **Finds videos** for the top topics:
   - **your own videos** (default): sources already in CLIPFORGE that are yours (uploads, Google Drive,
     your channel), searched through their transcripts, and the newest uploads on your connected
     YouTube channel;
   - **trending videos & Shorts** (opt-in): the trending videos and Shorts themselves, by any
     creator — see [Trending videos from other creators](#trending-videos-from-other-creators);
   - **Creative Commons** (opt-in): YouTube videos licensed CC BY — the licence is checked on each
     video, not just the search filter — at least a minute long; every Short credits the creator
     ("Original video: '…' by …, licensed CC BY") in its description and captions;
   - **creators who allow clipping** (opt-in): YouTube channel IDs you list — creators who let you
     clip their videos (many do, some pay clippers).
   Your own videos are preferred (their score counts 1.5x; creators who allow clipping 1.2x). A video
   isn't used again for the same topic within 30 days (setting) — someone else's video not at all in
   that time — and never while it is still being processed.
4. **Starts normal projects** — same editing, skills, quality checks and captions as everything
   else — with the topic as the focus.
5. **Publishes across your accounts** (when *Publish by itself* is on; otherwise the Shorts wait for
   approval as usual): see below.
6. **Learns** from your own analytics (below) for the next run.

Every run is listed on the page with its trends, topics (and why), the chosen videos (and why), the
projects it started and anything it skipped and why.

## Trending videos from other creators

Switch on **Trending videos & Shorts** under *Where videos come from*. Each run then also uses the
trending videos and Shorts themselves (from the chart, your niche searches and the week's most viewed
Shorts):

- **Best first:** a video on a trending topic scores as hot as the topic, more the faster it grows
  (views per hour); without a niche, any trending video can be used — its best moments, whatever
  they are about. With a niche, only videos inside it.
- **Skipped, and the run says so:** music videos (record labels block or claim clips of them almost
  every time — setting *Skip music videos*), and videos shorter than *Shortest trending video*
  (default 20 s, so trending Shorts are used; set 1 minute or more to use only full videos).
- **Trending first:** with *Use trending videos first* on (the default), trending videos fill the
  run's places first and your own videos only the places left over. Off: the best match wins and your
  own videos count 1.5x, so they usually win. If no trending video could be used, the run says so.
- **Credited:** every Short's description and caption ends with "Original video: '…' by … (link)".
- **Waits for your OK:** every Short made from another creator's video waits under **Waiting for
  your OK** on the Full automation page (and in My Videos): **Approve** posts them at each account's
  best free hour, **Skip** posts nothing. This holds even with *Publish by itself* on.
- A trending video from a creator on your **allow clipping** list counts as theirs-with-permission,
  and one licensed CC BY as Creative Commons: both can post by themselves when you switch on *…also
  Shorts from Creative Commons videos and creators who allow clipping*.
- It needs *Download public videos* on (Settings → Sources): the video is downloaded like any public
  video (no sign-in, no age-restricted/members-only/private videos). Without it, the run uses only
  your own videos and says why.

Why the OK step: YouTube rarely deletes a channel straight away for clips, but it does act on them —
Content ID can give the clip's views and money to the original owner or block it in some countries; an
owner who complains gets the channel a copyright strike (three delete it); and channels that mostly
repost other people's videos are often refused monetization ("reused content"). Looking at each Short
before it goes out — and preferring creators who allow clipping — keeps those risks yours to judge.

## What it will not do

- Post a Short made from another creator's video without your OK (unless that creator is on your
  *allow clipping* list or the video is licensed CC BY, and you allowed those to post by themselves).
- Publish Creative Commons / allow-clipping videos by itself unless you switch on *…also Shorts from
  Creative Commons videos and creators who allow clipping* separately — otherwise you confirm each one.
- Scrape websites or work around sign-ins, rate limits or platform checks.
- Post the same Short on two accounts of the same platform (duplicate content).

Pause and the emergency stop stop it like everything else; switching it on, and letting it publish
by itself, always asks first (also when you ask Brain Chat to do it).

## Several accounts, different Shorts

Connect as many accounts per platform as you like (Settings → Accounts; Facebook connects every
Page you manage). On the Full automation page, give each account its **topics** and switch it in
or out.

For each finished Short and platform, the account is the one whose topics fit the Short best (its
title and words); ties go to the account with the fewest posts coming up, so a project's Shorts
spread across accounts. Each post gets the account's next free slot at its **best hours** (learned,
else 12:00, 18:00, 21:00 your time), at least 3 hours after its previous post, within the
platform's **daily limit — per account** (Settings → Publishing).

Outside Full automation, a post goes to the platform's **default** account (Settings → Accounts →
*Make default*), else the first connected one.

## Learning

From the views each automated Short had at 24 hours or later (as the platform reported them):

- **topic weight** = median views of the topic's Shorts ÷ your usual median, shrunk towards 1 for few
  posts (× n/(n+3)) and kept between 0.5 and 2 — one lucky post can't take over;
- **best hours per account** = the local hours whose posts did best (at least 2 posts per hour).

The result is data shown on the page (`AppSetting automation:learned`), never a change to the code.

## Settings (section `automation`)

| Setting | Default | |
|---|---|---|
| `enabled` | off | the switch (asks first) |
| `scan_platforms` | youtube | youtube, pinterest |
| `region` | US | country for trends |
| `topics` | — | your niche (empty: whatever trends) |
| `sources` | own_videos | + trending_videos, creative_commons, permission_channels |
| `permission_channels` | — | YouTube channel IDs of creators who allow clipping |
| `trending_min_seconds` | 20 | trending videos shorter than this are skipped (20–1200) |
| `prefer_trending` | on | with trending videos on, use them before your own videos |
| `skip_music` | on | skip trending music videos |
| `run_every_hours` | 6 | 1-72 |
| `videos_per_run`, `clips_per_video` | 2, 3 | |
| `auto_publish` | off | publish by itself (asks first); other creators' trending videos always wait for your OK |
| `auto_publish_licensed` | off | also Creative Commons / allow-clipping videos (asks first) |
| `reuse_after_days` | 30 | |

## Tests

`backend/tests/test_automation.py` (contract tests against the local fake of the YouTube Data API):
topic ranking and explanations, trend scanning with the quota reserve, own videos before licensed
ones, the licence check and credit, a full run starting projects with their topic and rights (and
not picking the same videos twice), trending videos and Shorts (the Shorts search, music and
too-short videos skipped with a note, generic hashtags not topics, credit, a creator who allows
clipping posting by itself while another creator's video waits, no reuse for another topic), the
hottest videos winning without a niche, the publish gate always holding Shorts from other creators'
trending videos, scheduled-run timing, different Shorts per account by topic, per-account daily
limits, learning topic weights and best hours, the always-ask rule, the page's API and approving the
waiting Shorts with one click. Real trending data and real posting need your own API key / accounts
and were not run here.
