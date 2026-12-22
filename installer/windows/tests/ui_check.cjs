// The installed app in real Microsoft Edge, clicked through the way the owner uses it: a video is attached in
// Brain Chat, the Shorts are made, Force publish is tried on the video page and in My Videos, Brain Chat is told to
// switch Force publish off, a clip is rated (Like + a reason) and shows up in "What you like", Settings says what
// makes the Shorts (graphics card or processor), Get started ticks its steps by itself, What happened today lists
// the Shorts made (and Brain Chat answers "what happened today?"), and every page is opened. Any page crash, server error (5xx) or
// "please sign in" (401), and any check that fails, fails the test. Screenshots of every step are saved.
//
//   node ui_check.cjs VIDEO SCREENSHOT_DIR [--base http://127.0.0.1:3000] [--minutes 30]
//   node ui_check.cjs --part accounts SCREENSHOT_DIR
//
// --part accounts: Settings -> Accounts -> Test on the TikTok account platform_check.py --keep-tiktok left (its
// sign-in is fake): the real TikTok refuses it and the window has to say so, with a Reconnect button; the failed
// test then shows on the account, in Get started and in What happened today ("Needs you"). Run after the
// main part, so Force publish above still sees no connected account. The account is disconnected afterwards.
//
// Needs playwright-core (npm i playwright-core) and Microsoft Edge; it uses Edge as installed, nothing is downloaded.
// Nothing is ever posted: with no account connected (a test computer) Force publish has to say what to connect;
// on a PC with a connected account the Publish button is not pressed at all.

const { chromium } = (() => { try { return require("playwright-core"); } catch { return require("playwright"); } })();
const fs = require("fs");
const path = require("path");

const args = process.argv.slice(2);
const option = (name, fallback) => { const i = args.indexOf(name); return i >= 0 ? args.splice(i, 2)[1] : fallback; };
const base = option("--base", "http://127.0.0.1:3000").replace(/\/$/, "");
const minutes = Number(option("--minutes", "30"));
const part = option("--part", "main");
const [video, shots] = part === "accounts" ? [null, args[0]] : args;
if ((!video && part !== "accounts") || !shots) { console.error("usage: node ui_check.cjs VIDEO SCREENSHOT_DIR | --part accounts SCREENSHOT_DIR"); process.exit(2); }
const CHECK_ACCOUNT = "CLIPFORGE real-platform check";  // platform_check.py's fake account
fs.mkdirSync(shots, { recursive: true });

const problems = [];   // things that fail the test
const notes = [];      // console errors: printed, they don't fail the test on their own
let shot = 0;
const log = (text) => console.log(`[${new Date().toISOString().slice(11, 19)}] ${text}`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function check(name, fn) {
  try { await fn(); log(`ok   ${name}`); }
  catch (err) { problems.push(`${name}: ${String(err && err.message || err).split("\n")[0]}`); log(`FAIL ${name}: ${err && err.message || err}`); }
}

(async () => {
  // UI_BROWSER=chromium runs it in Chromium (to try the test on Linux); the real test uses Edge.
  const browser = await chromium.launch(process.env.UI_BROWSER === "chromium" ? {} : { channel: "msedge" });
  log(`browser ${browser.version()}`);
  const context = await browser.newContext({ viewport: { width: 1366, height: 860 } });
  const page = await context.newPage();
  page.setDefaultTimeout(30_000);
  page.on("pageerror", (err) => problems.push(`page crashed on ${page.url()}: ${err.message}`));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    const where = (m.location() || {}).url;
    notes.push(`${page.url().replace(base, "") || "/"}: ${m.text().slice(0, 300)}${where ? ` (${where.replace(base, "")})` : ""}`);
  });
  page.on("response", (r) => {
    const status = r.status();
    const what = `${status} ${r.request().method()} ${r.url().replace(base, "")}`;
    if (r.url().includes("/api/") && (status >= 500 || status === 401)) problems.push(what);
    else if (status >= 400) notes.push(`${page.url().replace(base, "") || "/"}: ${what}`);  // which file was missing
  });
  const snap = async (name) => {
    shot += 1;
    await page.screenshot({ path: path.join(shots, `${String(shot).padStart(2, "0")}-${name}.png`), fullPage: true });
  };
  const api = async (method, url, data) => {
    const me = await (await context.request.get(`${base}/api/auth/me`)).json();
    const res = await context.request.fetch(`${base}/api${url}`, {
      method, data, headers: me.csrf_token ? { "x-csrf-token": me.csrf_token } : {},
    });
    if (!res.ok()) throw new Error(`${method} ${url} -> HTTP ${res.status()}: ${(await res.text()).slice(0, 300)}`);
    return res.json();
  };
  const noCrashScreen = async () => {
    const text = await page.locator("body").innerText();
    if (/Application error|Unhandled Runtime Error|Internal Server Error/.test(text)) throw new Error("the page shows an error screen");
  };

  if (part === "accounts") {
    await accountTest();
    return finish();
  }

  // 1. Brain Chat: attach the video and ask for Shorts.
  let projectId = null;
  await check("Brain Chat opens (no sign-in on the owner's PC)", async () => {
    await page.goto(base + "/", { waitUntil: "networkidle" });
    await page.getByLabel("Message the Brain").waitFor();
    await noCrashScreen();
    await snap("brain-chat");
  });
  await check("Get started: a fresh install shows the guide on Brain Chat (0 of 5, first: Add a video)", async () => {
    const card = page.getByRole("region", { name: "Get started" });
    await card.waitFor();
    const text = (await card.innerText()).replace(/\s+/g, " ");
    log(`     ${text.slice(0, 200)}`);
    if (!/0 of 5 done/.test(text) || !/Next: Add a video/.test(text)) throw new Error(`expected "0 of 5 done" and "Next: Add a video", got: ${text.slice(0, 200)}`);
  });
  await check("a video is attached and Brain Chat is asked for Shorts", async () => {
    const before = new Set((await api("GET", "/jobs?limit=50")).filter((j) => j.type === "workflow.video").map((j) => j.id));
    await page.locator('input[type="file"]').first().setInputFiles(video);
    await page.getByRole("button", { name: "Remove file" }).waitFor({ timeout: 5 * 60_000 });  // upload finished
    await page.getByLabel("Message the Brain").fill("Make 2 vertical shorts from this video");
    await page.getByRole("button", { name: "Send" }).click();
    await page.getByText("Working on it…").waitFor({ state: "detached", timeout: 10 * 60_000 });
    await snap("brain-chat-reply");
    const deadline = Date.now() + minutes * 60_000;
    let last = "";
    while (Date.now() < deadline) {
      const workflow = (await api("GET", "/jobs?limit=50")).find((j) => j.type === "workflow.video" && !before.has(j.id));
      if (workflow) {
        const detail = await api("GET", `/jobs/${workflow.id}`);
        const line = `${detail.status}: ${(detail.step && detail.step.label) || detail.label}`;
        if (line !== last) { log(`     ${line}`); last = line; }
        if (["completed", "failed", "cancelled"].includes(detail.status)
            || (detail.status === "waiting" && (detail.waiting || {}).type === "approval")) {
          if (detail.status !== "completed" && detail.status !== "waiting") throw new Error(`the video job ended as ${detail.status}`);
          projectId = workflow.project_id;
          return;
        }
      }
      await sleep(5000);
    }
    throw new Error(`the Shorts were not ready after ${minutes} minutes`);
  });

  // 2. The video page: clips are there and Force publish works (with no account connected it must say why).
  if (projectId) {
    await check("Get started ticks Add a video and Make Shorts by itself (2 of 5)", async () => {
      await page.goto(base + "/start", { waitUntil: "networkidle" });
      await page.getByRole("list", { name: "Steps", exact: true }).waitFor();
      for (const step of ["video", "shorts"]) {
        const state = await page.locator(`li[data-step='${step}']`).getAttribute("data-state");
        if (state !== "done") throw new Error(`the ${step} step should be done, but is ${state}`);
      }
      const pill = (await page.locator("aside a[href='/start']").first().innerText()).replace(/\s+/g, " ");
      log(`     menu: ${pill}`);
      await snap("get-started");
      if (!/2 of 5/.test(pill)) throw new Error(`the menu should say 2 of 5, it says: ${pill}`);
    });
    await check("What happened today lists the Shorts just made", async () => {
      await page.goto(base + "/today", { waitUntil: "networkidle" });
      const videos = page.getByRole("region", { name: "Videos and Shorts" });
      await videos.waitFor();
      const text = (await videos.innerText()).replace(/\s+/g, " ");
      log(`     ${text.slice(0, 200)}`);
      await snap("what-happened-today");
      if (!/\d+ Shorts? made/.test(text)) throw new Error(`no "Shorts made" line: ${text.slice(0, 200)}`);
    });
    await check("the video page shows the clips and the Force publish bar", async () => {
      await page.goto(`${base}/videos/${projectId}`, { waitUntil: "networkidle" });
      await page.getByRole("button", { name: "Select all" }).waitFor();
      await noCrashScreen();
      await snap("video-page");
    });
    await check("Force publish selected asks first, then says what happened", async () => {
      // Never post for real: on a PC with a connected account the dialog is only opened and cancelled.
      const connected = (await api("GET", "/connections")).accounts.filter((a) => a.status === "connected");
      await page.getByRole("button", { name: "Select all" }).click();
      await page.getByRole("button", { name: "Force publish selected" }).click();
      await page.getByText("Force publish now?").waitFor();
      await snap("force-publish-confirm");
      if (connected.length) {
        log(`     ${connected.length} account(s) connected: not pressing Publish (this test never posts)`);
        await page.getByRole("button", { name: "Cancel" }).click();
        return;
      }
      await page.getByRole("button", { name: /^Publish \d+ now$/ }).click();
      // Nothing is connected on a test PC: the app has to say so at once instead of starting posts that can't go out.
      const toast = page.getByText(/Force publishing \d+ video|Nothing was started/).first();
      await toast.waitFor({ timeout: 60_000 });
      const said = await toast.innerText();
      log(`     the app said: ${said.slice(0, 300)}`);
      await snap("force-publish-result");
      if (!/Nothing was started/.test(said) || !/Connect your YouTube channel/.test(said)) {
        throw new Error(`with no account connected it should ask to connect YouTube first, but said: ${said.slice(0, 200)}`);
      }
      const settings = await api("GET", "/settings");
      if (!settings.publishing.force_publish) throw new Error("Force publish was not switched on");
    });
    await check("the video page: Like a clip and say why (Great start)", async () => {
      const before = (await api("GET", "/learning/taste")).liked;
      await page.goto(`${base}/videos/${projectId}`, { waitUntil: "networkidle" });
      await page.getByText("Do you like this clip?").first().waitFor();
      // A clip not rated yet (pressing Like on a liked clip takes the Like back).
      const like = await page.getByRole("button", { name: "Like", exact: true, pressed: false }).first().elementHandle();
      await like.click();
      await page.waitForFunction((el) => el.getAttribute("aria-pressed") === "true" && !el.disabled, like);
      const reason = await like.evaluateHandle((el) => [...el.closest("div.rounded-xl").querySelectorAll("button")]
        .find((b) => b.textContent.trim() === "Great start"));
      await reason.click();
      await page.waitForFunction((el) => el.getAttribute("aria-pressed") === "true" && !el.disabled, reason);
      await snap("clip-liked");
      for (let i = 0; i < 20; i += 1) {
        const taste = await api("GET", "/learning/taste");
        if (taste.liked === before + 1) return;
        await sleep(500);
      }
      throw new Error("the Like was not saved");
    });
  }

  await check("Learning Center: \"What you like\" counts the Like", async () => {
    await page.goto(base + "/learning", { waitUntil: "networkidle" });
    const section = page.locator("section", { hasText: "What you like" }).first();
    const badge = section.locator("span", { hasText: /\d+ liked/ }).first();
    await badge.waitFor();
    const liked = Number(/(\d+) liked/.exec(await badge.innerText())[1]);
    log(`     What you like: ${liked} liked`);
    await snap("what-you-like");
    if (projectId && liked < 1) throw new Error("the Like from the video page is not counted");
  });

  await check("Settings: the graphics-card switch says what makes the Shorts", async () => {
    // 0.7.20 moved it to Video Editing → "Icons, transitions and picture" → Advanced settings; since 0.8.0 the page
    // shows one tab at a time and the address opens the right one ("Animations and sound")
    await page.goto(base + "/editing#picture", { waitUntil: "networkidle" });
    await page.locator("#picture summary").first().click();
    await page.getByText("Use the graphics card").first().waitFor();
    const note = page.getByText(/^Now used — making Shorts:/).first();
    await note.waitFor();
    const said = (await note.innerText()).replace(/\s+/g, " ");
    log(`     ${said}`);
    await note.scrollIntoViewIfNeeded();
    await snap("graphics-card");
    if (!/making Shorts: \S/.test(said) || !/speech to text: \S/.test(said)) throw new Error(`incomplete: ${said}`);
  });

  // 3. My Videos: the Force publish button puts the list in select mode.
  await check("My Videos: Force publish button and select mode", async () => {
    await page.goto(base + "/videos", { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "Force publish", exact: true }).click();
    await page.getByRole("button", { name: "Cancel" }).waitFor();
    await snap("my-videos-select");
    await page.getByRole("button", { name: "Cancel" }).click();
    await noCrashScreen();
  });

  // 4. Brain Chat switches Force publish off without any AI.
  await check("Brain Chat: \"turn off force publish\" switches it off", async () => {
    await page.goto(base + "/", { waitUntil: "networkidle" });
    await page.getByLabel("Message the Brain").fill("turn off force publish");
    await page.getByRole("button", { name: "Send" }).click();
    await page.getByText("Working on it…").waitFor({ state: "detached", timeout: 5 * 60_000 });
    await snap("brain-chat-force-off");
    const settings = await api("GET", "/settings");
    if (settings.publishing.force_publish) throw new Error("Force publish is still on");
  });
  await check("Brain Chat: \"what happened today?\" answers with a link to the full report", async () => {
    await page.goto(base + "/", { waitUntil: "networkidle" });
    await page.getByLabel("Message the Brain").fill("what happened today?");
    await page.getByRole("button", { name: "Send" }).click();
    const link = page.getByRole("link", { name: "Open the full report" }).last();
    await link.waitFor({ timeout: 5 * 60_000 });
    await snap("brain-chat-today");
    const href = await link.getAttribute("href");
    if (href !== "/today") throw new Error(`the link goes to ${href}`);
  });

  // 5. Every other page opens without an error.
  for (const [route, expect] of [["/dashboard", /Today so far/], ["/today", null], ["/start", /Get started/],
                                 ["/schedule", null], ["/autopilot", null], ["/connections", null],
                                 ["/skills", null], ["/learning", null], ["/appearance", /Customize theme/],
                                 // The founders moved from Settings to their own About page in 0.6.0.
                                 ["/about", /Abdul Ahad[\s\S]*Taha Amin|Taha Amin[\s\S]*Abdul Ahad/],
                                 ["/settings", null]]) {  // last: the check below reads this page
    await check(`${route} opens`, async () => {
      await page.goto(base + route, { waitUntil: "networkidle" });
      await page.waitForTimeout(1500);
      await noCrashScreen();
      if (expect && !expect.test(await page.locator("body").innerText())) throw new Error(`expected text not found: ${expect}`);
      await snap(route.slice(1));
    });
  }
  await check("Settings: YouTube, Instagram, Facebook and TikTok can be connected", async () => {
    // (Pinterest was removed in 0.7.72; only the connections themselves are read, not the rest of the page)
    const text = await page.locator("#connections").innerText();
    const missing = ["YouTube", "Instagram", "Facebook", "TikTok"].filter((p) => !text.includes(p));
    if (missing.length) throw new Error(`not shown: ${missing.join(", ")}`);
  });

  return finish();

  async function accountTest() {
    let fake = null;
    await check("Settings → Accounts → Test: TikTok refuses the sign-in and the window says Reconnect", async () => {
      fake = (await api("GET", "/connections")).accounts.find((a) => a.display_name === CHECK_ACCOUNT);
      if (!fake) throw new Error("the check's TikTok account is missing (run platform_check.py --keep-tiktok first)");
      await page.goto(base + "/settings#connections", { waitUntil: "networkidle" });
      const row = page.locator("div", { hasText: CHECK_ACCOUNT }).filter({ has: page.getByRole("button", { name: "Test", exact: true }) }).last();
      await row.getByRole("button", { name: "Test", exact: true }).click();
      await page.getByText(`Test ${CHECK_ACCOUNT}`).waitFor();
      await page.getByRole("button", { name: "Quick check" }).click();
      const summary = page.getByText(/^(Not working|Working):/).first();
      await summary.waitFor({ timeout: 3 * 60_000 });
      const said = await summary.innerText();
      log(`     the window said: ${said}`);
      await snap("account-test");
      if (!/^Not working/.test(said) || !/Reconnect the account/.test(said)) throw new Error(`expected "Reconnect the account", got: ${said}`);
      await page.getByRole("button", { name: `Reconnect ${CHECK_ACCOUNT}` }).waitFor();
      await page.keyboard.press("Escape");
      await page.getByText(`Test ${CHECK_ACCOUNT}`).waitFor({ state: "detached" });
      await row.getByText("reauth required").waitFor();
      await snap("account-reconnect-badge");
      const status = (await api("GET", "/connections")).accounts.find((a) => a.id === fake.id).status;
      if (status !== "reauth_required") throw new Error(`the account should be marked for reconnecting, but is ${status}`);
    });
    if (fake) {
      await check("the failed test shows on the account, in Get started and in What happened today", async () => {
        const row = page.locator("div", { hasText: CHECK_ACCOUNT }).filter({ has: page.locator("[data-last-test]") }).last();
        const label = row.locator("[data-last-test]").first();
        await label.waitFor();
        log(`     account: ${await label.innerText()}`);
        if (await label.getAttribute("data-last-test") !== "failed") throw new Error(`the account says: ${await label.innerText()}`);
        await page.goto(base + "/start", { waitUntil: "networkidle" });
        const step = page.locator("li[data-step='test']");
        await step.waitFor();
        const said = (await step.innerText()).replace(/\s+/g, " ");
        log(`     Get started: ${said.slice(0, 200)}`);
        await snap("get-started-test-failed");
        if (await step.getAttribute("data-state") !== "problem" || !/The last test of TikTok said/.test(said)) {
          throw new Error(`Press Test should say what the test found, it says: ${said.slice(0, 200)}`);
        }
        await page.goto(base + "/today", { waitUntil: "networkidle" });
        const needs = page.getByRole("region", { name: "Needs you" });
        await needs.waitFor();
        const text = (await needs.innerText()).replace(/\s+/g, " ");
        log(`     Needs you: ${text.slice(0, 200)}`);
        await snap("today-needs-you");
        if (!/Reconnect TikTok/.test(text)) throw new Error(`"Needs you" should ask to reconnect TikTok: ${text.slice(0, 200)}`);
      });
    }
    if (fake) await api("DELETE", `/connections/${fake.id}`).catch((err) => notes.push(`could not disconnect the check's account: ${err.message}`));
  }

  async function finish() {
    await browser.close();
    if (notes.length) { console.log(`\nconsole errors (${notes.length}):`); for (const n of [...new Set(notes)].slice(0, 40)) console.log("  " + n); }
    if (problems.length) {
      console.log(`\nFAILED (${problems.length}):`);
      for (const p of [...new Set(problems)]) console.log("  " + p);
      process.exit(1);
    }
    console.log("\nOK: every step worked in Microsoft Edge");
  }
})().catch((err) => { console.error("FAILED:", err); process.exit(1); });
