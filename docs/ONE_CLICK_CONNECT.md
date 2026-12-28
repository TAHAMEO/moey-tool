# One-click connection: YouTube, Instagram, TikTok, Facebook

Everything here is free. No paid service is needed or offered.

## Step by step (0.12.0)

**Settings → Accounts**, press a platform. What the window does, for reference:

- **YouTube**: Google's Personal mode file (see *Google* below).
- **Instagram**: Business or Creator account → [create a Meta app](https://developers.facebook.com/apps/creation/) with the
  use case *Manage messaging & content on Instagram* → *API setup with Instagram login* → *Add account* → *Generate token* →
  paste the key. It lasts 60 days. CLIPFORGE renews it a day after you pasted it and again before it ends.
- **Facebook Page**: Meta app with the use case *Manage everything on your Page* → add `pages_show_list`,
  `pages_read_engagement`, `pages_manage_posts` → [Graph API Explorer](https://developers.facebook.com/tools/explorer/) →
  *Generate Access Token* → [Access Token Debugger](https://developers.facebook.com/tools/debug/accesstoken/) →
  *Extend Access Token* → paste the key. Every Page is connected. Then switch the app to **Live**: until then only you
  see what it posts.
- **TikTok**: an app in the *Sandbox* with your account as a target user (see *TikTok* below).

A key is checked with Meta before it is saved, and is kept encrypted. It was tested against stand-ins for Meta's
servers, not with real accounts.

## The paid way (off)

*Settings → Publishing → Also show the paid way to connect* offers one sign-in at [Zernio](https://zernio.com), a
posting service: two accounts free, $6 a month for each further one. Finished Shorts then pass through its servers.
Accounts connected that way before 0.12.0 keep working without the switch.

## With your own apps

In **Settings → Accounts** each platform has a **Connect** button. You sign in on Google's or
Instagram's own page in a small pop-up; it closes by itself and the account shows as connected.
CLIPFORGE never sees your password; it stores only encrypted access tokens.

Google and Instagram only allow sign-in for apps registered with them — a *client ID* (Google)
or an *app ID* (Instagram) with its secret. That registration happens **once**:

- **For everyone using your copy** (you distribute CLIPFORGE to others, or install it on several
  PCs): register the apps once and build them in — see [Build it in](#build-it-in). Your users
  then see only the Connect button.
- **Just for your own installation**: click Connect; CLIPFORGE opens a guided set-up with the exact
  steps and the values to copy, and saves what you paste (encrypted, used immediately — no files
  to edit, no restart).

Existing installations that set `CLIPFORGE_GOOGLE_CLIENT_ID`/`_SECRET` and
`CLIPFORGE_META_APP_ID`/`_SECRET` in `.env` keep working. Order of precedence: saved in
CLIPFORGE → built in → environment.

## Google (YouTube and Google Drive)

**Quickest, for your own channel:** open Google's
[Personal mode](https://console.cloud.google.com/auth/overview/personal) with the channel's Google account →
*Desktop app* → accept → *Continue* → *Download JSON*. CLIPFORGE notices the file in Downloads and asks before
using it (or choose / drop it). No review, no warning screen, no 7-day limit; only that Google account can
sign in. If Google says an API is off, CLIPFORGE shows the page with the *Enable* button.

**For several accounts, or a server:**

1. [Create a Google Cloud project](https://console.cloud.google.com/projectcreate).
2. Enable **YouTube Data API v3**, **YouTube Analytics API** and (optional) **Google Drive API**.
3. [Configure the consent screen](https://console.cloud.google.com/auth/branding): *External*; add
   the scopes when asked (youtube.upload, youtube.force-ssl, youtube.readonly,
   yt-analytics.readonly, drive.readonly). While the app is in *Testing*, add every Google account
   that will connect as a *test user* (up to 100).
4. [Create an OAuth client](https://console.cloud.google.com/auth/clients/create):
   - **Desktop app** — for CLIPFORGE running on the user's own computer (the Windows installer,
     or any install opened at `http://localhost`). Nothing else to enter: Google returns to the
     address the user's CLIPFORGE runs on (`http://localhost:<port>`). This is the type to build in.
   - **Web application** — for a server with its own address. Add the authorised redirect URI
     `https://your.domain/api/connections/google/callback` (shown in the set-up dialog).
5. Paste the client ID and secret into CLIPFORGE's set-up (it checks them with Google straight
   away), or put them into `oauth-apps.json`.

**Going beyond 100 users.** Apps in *Testing* allow 100 test users, and their refresh tokens
expire after 7 days (users then reconnect). For a public app, submit it for Google's
[OAuth verification](https://support.google.com/cloud/answer/13463073). Only the app owner can do this. For
more than 100 uploads a day, ask for YouTube's
[quota extension](https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits).

A Desktop-app client secret is not confidential by Google's design (it ships inside installed
apps); security comes from the user's consent and PKCE, which CLIPFORGE always uses.

## Instagram

Instagram uses Meta's *Instagram API with Instagram login* (Business or Creator accounts).

1. Open [Meta for Developers → My Apps](https://developers.facebook.com/apps/) and click **Create app**, with the use case *Manage
   messaging & content on Instagram*.
2. In the app: **Instagram → API setup with Instagram login**. Add the Instagram accounts that
   will connect as *Instagram testers* while the app is in development (each accepts the invite
   in Instagram → Settings → Website permissions → Apps and websites).
3. **Business login settings → OAuth redirect URIs.** Instagram only returns to **https://**
   addresses:
   - On a server with HTTPS: `https://your.domain/api/connections/instagram/callback`.
   - On a PC (`http://localhost`): register the **shared sign-in page**
     `https://tahameo.github.io/moey-tool/connect.html` — CLIPFORGE's set-up shows it with a copy
     button. Nothing to host: it is CLIPFORGE's own static page
     ([`deploy/oauth-relay/connect.html`](../deploy/oauth-relay/connect.html), published by
     `.github/workflows/relay-page.yml`). It reads the sign-in result and forwards it to CLIPFORGE
     **on the same computer** (`http://localhost:<port>` or `127.0.0.1`) — the port comes from the
     sign-in request CLIPFORGE made; any other destination is refused. It stores nothing and makes
     no network requests.
   - Prefer your own copy? Publish `connect.html` on any HTTPS host (GitHub Pages, Netlify,
     Cloudflare Pages) and enter its address under *Use my own relay page instead*, or set
     `relay_url` in `oauth-apps.json` / `CLIPFORGE_SHARED_RELAY_URL`. `CLIPFORGE_SHARED_RELAY_URL=off`
     turns the shared page off.
4. Copy the **Instagram app ID** and **Instagram app secret** into CLIPFORGE's set-up, or into
   `oauth-apps.json`.
5. For other people's accounts, the app needs Meta's *App Review* for
   `instagram_business_basic`, `instagram_business_content_publish` and
   `instagram_business_manage_insights` and must be switched to *Live*.

## TikTok and Facebook Pages

**TikTok on this computer (0.8.1):** choose *Return straight to this computer* and add
`http://localhost:*/api/connections/tiktok/callback` under *Login Kit → Desktop*; no page in between is needed.

Otherwise the same pattern: an app registered once (about 5 minutes; Settings → Accounts walks through it with
the exact redirect address to copy), then one-click Connect. Both only return to `https://`
addresses — on a PC every one of them uses the **same shared sign-in page**,
`https://tahameo.github.io/moey-tool/connect.html` (the set-up shows it with a copy button), so there
is nothing to host. It forwards the sign-in only to CLIPFORGE on the same computer (the platform and
port come from CLIPFORGE's own `state`; anything else is refused). A server with HTTPS uses its own
`/api/connections/<platform>/callback` address instead.

**For whoever runs this repository:** the shared page is published by GitHub Pages from the default
branch. Turn it on once: repository **Settings → Pages → Build and deployment → Source: GitHub
Actions**, then run the *Sign-in relay page* workflow (or push a change to `deploy/oauth-relay/`).
CLIPFORGE only offers the shared page while it is really there: it opens the page first (at most once
an hour while it works, every 10 minutes while it doesn't), so nobody is sent to a "404" sign-in.
`CLIPFORGE_SHARED_RELAY_CHECK=false` skips that check.

| Platform | Where | What to add | Notes |
|---|---|---|---|
| TikTok | developers.tiktok.com → Manage apps → switch the app to **Sandbox** | Login Kit + Content Posting API (Direct Post optional); scopes `user.info.basic, video.upload, video.publish, video.list`; the redirect URI; your TikTok account under *Sandbox settings → Target users*. Use the **sandbox's** client key and secret | No review and no website needed for the sandbox (up to 10 accounts). If the form asks for terms / privacy URLs: `https://tahameo.github.io/moey-tool/terms.html` and `…/privacy.html`. CLIPFORGE sends videos as a file upload, so no URL-prefix verification is needed. Until TikTok reviews the app, use *Send to my TikTok inbox*; unaudited direct posts are private |
| Facebook | developers.facebook.com → create app ("Manage everything on your Page") | Facebook Login (for Business) with the redirect URI (Client and Web OAuth login on); `pages_show_list, pages_read_engagement, pages_manage_posts, read_insights`. If Meta says "Feature unavailable": create a Login-for-Business configuration (User access token, Pages, those permissions) and paste its Configuration ID | In development mode it works for your own Pages without review; each Page becomes its own account |

TikTok and Facebook app credentials are checked with the platform when you save them (0.7.71): a wrong
key or secret is refused right there with the platform's own message.

Twitch has no API for uploading videos, so it can't be a publishing target; Twitch past
broadcasts and clips work as sources (public downloads).

## Build it in

Create `config/oauth-apps.json` (start from `config/oauth-apps.example.json`):

```json
{
  "google": { "client_id": "…apps.googleusercontent.com", "client_secret": "GOCSPX-…", "kind": "desktop" },
  "instagram": { "app_id": "…", "app_secret": "…", "relay_url": "https://you.github.io/clipforge-signin/instagram.html" },
  "relay_url": "https://you.github.io/clipforge-signin/connect.html",
  "tiktok": { "client_id": "client key", "client_secret": "…" },
  "facebook": { "client_id": "app ID", "client_secret": "…" }
}
```

- **Docker installs** read it from `config/` (mounted read-only at `/config`); no restart of
  anything else is needed beyond `docker compose up -d`.
- **The Windows installer** packs it in when you build it (`installer/windows/build.sh`), so every
  PC installed from that `setup.exe` has one-click Connect.
- The file is git-ignored. Don't commit it.

**What building in means for secrets.** Anyone with the installer can read what's inside it.
That's expected for the Google *Desktop app* secret. The Meta app secret, however, is meant to be
confidential: someone who extracts it can make requests *as your app* (they still cannot reach
anyone's Instagram account without that person signing in). If that's not acceptable, leave
Instagram out of `oauth-apps.json` — each user then registers their own Meta app once with the
guided set-up — or run the code-for-token exchange on a server you control.

## Checking the set-up

- Settings → Accounts shows where each app comes from (*built into this copy*, *set up in
  CLIPFORGE*, *from the server settings*) and lets admins change or remove a saved one.
- `docker compose exec api clipforge doctor` lists the Google and Instagram apps and their type.
- The TikTok and Facebook app secrets are confidential like Meta's: building them into an
  installer exposes them to anyone with it — leave them out to have each user register their own.
- Sign-in errors come back to the Settings page with Google's or Instagram's reason.
