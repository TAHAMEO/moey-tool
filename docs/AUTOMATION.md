# Full automation (Autopilot) and several accounts

Added 2026-11-29. Page: **Full automation** in the side bar. Code: `backend/clipforge/automation/`,
`api/routes/automation.py`, `handlers/automation_jobs.py`; settings section `automation`.

## What it does

When switched on, every *N* hours (default 6) a run:

1. **Reads trends** from official APIs — metadata only, never media:
   - YouTube: the trending chart for your country (1 quota unit) and the most viewed recent videos for
     each of your niche topics (`search.list`, 100 units each — skipped when today's quota is needed
     for uploads; 3,500 units are always kept free);
   - Pinterest: the Trends API's fastest-growing keywords (needs a connected Pinterest account).
   - TikTok and Instagram give apps no trending feed (TikTok's Research API is for approved academic
     research; Instagram Login has no hashtag search), so they are not scanned. Facebook and Twitch
     are left out as you asked.
2. **Ranks topics**: what several trending items are about, weighted by how fast they grow (log of
   views per hour), kept inside your niche when you set one, and multiplied by what worked on your
   own posts (below). Each topic says why: "in 4 trending items (top: '…', 52,000/h); your niche".
3. **Finds videos you may use** for the top topics:
   - **your own videos** (default): sources already in CLIPFORGE that are yours (uploads, Google Drive,
     your channel), searched through their transcripts, and the newest uploads on your connected
     YouTube channel;
   - **Creative Commons** (opt-in): YouTube videos licensed CC BY — the licence is checked on each
     video, not just the search filter — at least a minute long; every Short credits the creator
     ("Original video: '…' by …, licensed CC BY") in its description and captions;
   - **channels that gave you written permission** (opt-in): YouTube channel IDs you list.
   Your own videos are preferred (their score counts 1.5x; permission videos 1.2x). A video isn't used again for the same topic within 30 days
   (setting), and never while it is still being processed.
4. **Starts normal projects** — same editing, skills, quality checks and captions as everything
   else — with the topic as the focus.
5. **Publishes across your accounts** (when *Publish by itself* is on; otherwise the Shorts wait for
   approval as usual): see below.
6. **Learns** from your own analytics (below) for the next run.

Every run is listed on the page with its trends, topics (and why), the chosen videos (and why), the
projects it started and anything it skipped and why.

## What it will not do

- Download and repost other creators' videos. That breaks copyright and every platform's rules (and
  gets accounts struck). Only your own videos, Creative Commons BY videos (credited) and channels
  that gave you written permission are used; the last two only when you switch them on.
- Publish Creative Commons / permission videos by itself unless you switch on *…also Shorts from
  Creative Commons and permission videos* separately — otherwise you confirm each one.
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
| `sources` | own_videos | + creative_commons, permission_channels |
| `permission_channels` | — | YouTube channel IDs with written permission |
| `run_every_hours` | 6 | 1-72 |
| `videos_per_run`, `clips_per_video` | 2, 3 | |
| `auto_publish` | off | publish by itself (asks first) |
| `auto_publish_licensed` | off | also licensed videos (asks first) |
| `reuse_after_days` | 30 | |

## Tests

`backend/tests/test_automation.py` (contract tests against the local fake of the YouTube Data API):
topic ranking and explanations, trend scanning with the quota reserve, own videos before licensed
ones, the licence check and credit, a full run starting projects with their topic and rights (and
not picking the same videos twice), scheduled-run timing, different Shorts per account by topic,
per-account daily limits, learning topic weights and best hours, the always-ask rule, and the page's
API. Real trending data and real posting need your own API key / accounts and were not run here.
