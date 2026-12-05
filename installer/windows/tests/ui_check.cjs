// The installed app in real Microsoft Edge, clicked through the way the owner uses it: a video is attached in
// Brain Chat, the Shorts are made, Force publish is tried on the video page and in My Videos, Brain Chat is told to
// switch Force publish off, and every page is opened. Any page crash, server error (5xx) or "please sign in"
// (401), and any check that fails, fails the test. Screenshots of every step are saved.
//
//   node ui_check.cjs VIDEO SCREENSHOT_DIR [--base http://127.0.0.1:3000] [--minutes 30]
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
const [video, shots] = args;
if (!video || !shots) { console.error("usage: node ui_check.cjs VIDEO SCREENSHOT_DIR"); process.exit(2); }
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

  // 1. Brain Chat: attach the video and ask for Shorts.
  let projectId = null;
  await check("Brain Chat opens (no sign-in on the owner's PC)", async () => {
    await page.goto(base + "/", { waitUntil: "networkidle" });
    await page.getByLabel("Message the Brain").waitFor();
    await noCrashScreen();
    await snap("brain-chat");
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
  }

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

  // 5. Every other page opens without an error.
  for (const [route, expect] of [["/dashboard", null], ["/schedule", null], ["/autopilot", null], ["/connections", null],
                                 ["/skills", null], ["/learning", null], ["/settings", /Abdul Ahad[\s\S]*Taha Amin|Taha Amin[\s\S]*Abdul Ahad/]]) {
    await check(`${route} opens`, async () => {
      await page.goto(base + route, { waitUntil: "networkidle" });
      await page.waitForTimeout(1500);
      await noCrashScreen();
      if (expect && !expect.test(await page.locator("body").innerText())) throw new Error(`expected text not found: ${expect}`);
      await snap(route.slice(1));
    });
  }
  await check("Settings: the Instagram, Facebook, TikTok and Pinterest connect buttons are there", async () => {
    const text = await page.locator("body").innerText();
    const missing = ["Instagram", "Facebook", "TikTok", "Pinterest"].filter((p) => !text.includes(p));
    if (missing.length) throw new Error(`not shown: ${missing.join(", ")}`);
  });

  await browser.close();
  if (notes.length) { console.log(`\nconsole errors (${notes.length}):`); for (const n of [...new Set(notes)].slice(0, 40)) console.log("  " + n); }
  if (problems.length) {
    console.log(`\nFAILED (${problems.length}):`);
    for (const p of [...new Set(problems)]) console.log("  " + p);
    process.exit(1);
  }
  console.log("\nOK: every step worked in Microsoft Edge");
})().catch((err) => { console.error("FAILED:", err); process.exit(1); });
