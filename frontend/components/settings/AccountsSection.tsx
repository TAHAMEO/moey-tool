"use client";

import clsx from "clsx";
import { CheckCircle2, Copy, ExternalLink, Film, HardDrive, KeyRound, Music2, PlayCircle, Smartphone, Tv, Upload, Users, XCircle } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Badge } from "@/components/status";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Field, Input, LinkButton, Modal, Select, Toggle } from "@/components/ui";
import { api, formatDate, timeAgo } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AccountTestResult, ConnectionsResponse, JobSummary, PublishPlatform, SocialAccount, SocialAppStatus } from "@/lib/types";
import { ALL, ConnectAll, PhoneConnect } from "./ConnectAll";
import { Row, SettingsSection } from "./shared";

const PLATFORMS = [
  { key: "youtube", label: "YouTube", icon: PlayCircle, app: "google", purpose: "youtube",
    blurb: "Publish Shorts, upload caption tracks, read your analytics and fetch your own videos in full quality." },
  { key: "instagram", label: "Instagram", icon: Film, app: "instagram", purpose: null,
    blurb: "Publish Reels and read their insights. Needs a Business or Creator account." },
  { key: "tiktok", label: "TikTok", icon: Music2, app: "tiktok", purpose: null,
    blurb: "Post videos: as drafts in your TikTok inbox (you tap Post), or directly once your TikTok app passed TikTok's review." },
  { key: "facebook", label: "Facebook Pages", icon: Users, app: "facebook", purpose: null,
    blurb: "Post Reels to the Pages you manage. Every Page is connected as its own account." },
  { key: "google_drive", label: "Google Drive", icon: HardDrive, app: "google", purpose: "google_drive",
    blurb: "Read-only access to fetch your original video files when a platform only gives a lower-quality copy." },
] as const;
type SocialProvider = "tiktok" | "facebook";
const SOCIAL: SocialProvider[] = ["tiktok", "facebook"];
const isSocial = (app: string): app is SocialProvider => (SOCIAL as string[]).includes(app);
type Platform = (typeof PLATFORMS)[number];

const SOURCE_LABEL = { saved: "set up in CLIPFORGE", built_in: "built into this copy", env: "from the server settings" } as const;

function CopyLine({ value }: { value: string | null | undefined }) {
  const toast = useToast();
  if (!value) return null;
  return (
    <div className="flex items-center gap-2 rounded-lg bg-surface-2 px-3 py-2">
      <code className="min-w-0 flex-1 break-all text-[12px]">{value}</code>
      <button aria-label="Copy" className="shrink-0 text-muted hover:text-text"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            toast("success", "Copied.");
          } catch {
            // No clipboard access (an http:// address other than localhost, or the browser said no).
            toast("error", "Couldn't copy it — select the address and copy it yourself.");
          }
        }}>
        <Copy className="size-3.5" />
      </button>
    </div>
  );
}

function Step({ n, children }: { n: number; children: React.ReactNode }) {
  return (
    <li className="flex gap-3">
      <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary-soft text-[11px] font-semibold text-primary">{n}</span>
      <div className="min-w-0 flex-1 space-y-1.5 text-[13px]">{children}</div>
    </li>
  );
}

/** The address to register with Instagram, TikTok or Facebook. With the shared relay page
 *  (built in) it is one fixed address to copy — nothing to host, like YouTube. */
function RedirectAddress({ label, https, direct, shared, relay, setRelay }: {
  label: string; https: boolean; direct: string; shared: string | null | undefined; relay: string; setRelay: (v: string) => void;
}) {
  if (https) return <CopyLine value={direct} />;
  const own = (
    <Field label="Your relay page address (https://…)">
      <Input value={relay} onChange={(e) => setRelay(e.target.value)} placeholder="https://you.github.io/clipforge/connect.html" />
    </Field>
  );
  if (shared) {
    return (
      <div className="space-y-1.5">
        <CopyLine value={relay.trim() || shared} />
        <p className="text-[12px]">The same address works for Instagram, TikTok and Facebook. It only sends the sign-in back to
          CLIPFORGE on this computer — nothing to set up or host.</p>
        <details className="text-[12px]">
          <summary className="cursor-pointer text-faint">Use my own relay page instead (advanced)</summary>
          <div className="mt-2 space-y-1.5">
            <p>Publish <a href="/api/connections/relay-page" download className="font-medium text-primary hover:underline">connect.html</a> on
              any HTTPS host and enter its address; register that address instead.</p>
            {own}
          </div>
        </details>
      </div>
    );
  }
  return (
    <div className="space-y-1.5">
      <p>{label} only returns to https:// addresses, and this copy runs on http://. {" "}
        <a href="/api/connections/relay-page" download className="font-medium text-primary hover:underline">Download the relay page</a>{" "}
        (<span className="font-mono">connect.html</span>), publish it once on any HTTPS host (for example GitHub Pages — the same page
        serves Instagram, TikTok and Facebook), enter its address below and register that address here. It only ever forwards the
        sign-in to CLIPFORGE on this computer.</p>
      {own}
    </div>
  );
}

const ext = (href: string, label: string) => (
  <a href={href} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 font-medium text-primary hover:underline">
    {label} <ExternalLink className="size-3" />
  </a>
);

const PERSONAL_MODE = "https://console.cloud.google.com/auth/overview/personal";

/** Google's free "Personal mode" makes the sign-in client in a minute; its file is all CLIPFORGE needs (0.8.1). */
function GoogleQuickSetup({ local, busy, onUse }: { local: boolean; busy: boolean; onUse: (body: { text?: string; found?: string }) => void }) {
  const [since] = useState(() => Date.now() / 1000);
  const [found, setFound] = useState<{ name: string; project: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!local) return;
    let alive = true;
    const look = async () => {
      if (document.hidden) return;
      try {
        const res = await api<{ found: { name: string; project: string } | null }>(`/connections/apps/google/found?since=${since}`);
        if (alive && res.found) setFound(res.found);
      } catch { /* asked again in a moment */ }
    };
    const timer = window.setInterval(() => void look(), 2500);
    document.addEventListener("visibilitychange", look);
    return () => { alive = false; window.clearInterval(timer); document.removeEventListener("visibilitychange", look); };
  }, [local, since]);

  async function choose(file: File | undefined) {
    if (!file) return;
    if (file.size > 20_000) return setProblem("That isn't Google's file. It is small and named client_secret_….json.");
    setProblem(null);
    onUse({ text: await file.text() });
  }

  return (
    <div className="space-y-3" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); void choose(e.dataTransfer.files[0]); }}>
      <ol className="space-y-3">
        <Step n={1}><p>{ext(PERSONAL_MODE, "Open Google's Personal mode page")} and sign in with <b>the Google account of your YouTube channel</b>. Only that account can connect this way.</p></Step>
        <Step n={2}><p>Choose <b>Desktop app</b>, accept the terms, press <b>Continue</b>, then <b>Download JSON</b>.</p></Step>
        <Step n={3}>
          {found ? (
            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-success/30 bg-success-soft/40 p-3" data-found={found.name}>
              <CheckCircle2 className="size-4 shrink-0 text-success" />
              <p className="min-w-0 flex-1 break-words text-text">Found <b>{found.name}</b> in Downloads. Use it?</p>
              <Button size="sm" loading={busy} onClick={() => onUse({ found: found.name })}>Use it and connect</Button>
            </div>
          ) : (
            <p role="status">{local ? "Come back here: CLIPFORGE notices the file in Downloads and asks before using it." : "Choose the downloaded file here, or drop it on this window."}</p>
          )}
          <input ref={input} type="file" accept=".json,application/json" className="hidden" aria-label="Google's file"
            onChange={(e) => { void choose(e.target.files?.[0]); e.target.value = ""; }} />
          {!found && <Button size="sm" variant="secondary" loading={busy} icon={<Upload className="size-3.5" />} onClick={() => input.current?.click()}>Choose the file</Button>}
          {problem && <p className="text-danger">{problem}</p>}
        </Step>
      </ol>
      <p className="text-[12px]">Free, no review and no warning screen. The file holds a key: you can delete it from Downloads afterwards.</p>
    </div>
  );
}

/** One-time setup of the Google or Instagram app, saved encrypted in CLIPFORGE (no files, no restart). */
function AppSetup({ provider, data, onClose, onSaved }: {
  provider: "google" | "instagram"; data: ConnectionsResponse; onClose: () => void; onSaved: (popup: Window | null) => void;
}) {
  const toast = useToast();
  const local = typeof window !== "undefined" && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
  const [kind, setKind] = useState<"desktop" | "web">(local ? "desktop" : "web");
  const [id, setId] = useState("");
  const [secret, setSecret] = useState("");
  const igApp = data.apps.instagram;
  const [relay, setRelay] = useState(igApp.relay_url && igApp.relay_url !== igApp.shared_relay_url ? igApp.relay_url : "");
  const [saving, setSaving] = useState(false);
  const ig = data.apps.instagram;
  const [byHand, setByHand] = useState(!local && provider === "google");  // on a server a Web application is needed
  const manual = provider === "instagram" || byHand;
  const { me } = useAuth();

  async function useFile(body: { text?: string; found?: string }) {
    setSaving(true);
    const popup = window.open("about:blank", "clipforge-signin", "popup,width=520,height=720");
    try {
      const result = await api<{ detail: string }>("/connections/apps/google/file", { body });
      toast("success", result.detail);
      onSaved(popup);
    } catch (err) {
      popup?.close();
      toast("error", err instanceof Error ? err.message : "Could not use that file");
    } finally {
      setSaving(false);
    }
  }

  async function save() {
    setSaving(true);
    // Opened inside the click so pop-up blockers allow it; it shows the sign-in once the app is saved.
    const popup = window.open("about:blank", "clipforge-signin", "popup,width=520,height=720");
    try {
      const result = provider === "google"
        ? await api<{ detail: string }>("/connections/apps/google", { method: "PUT", body: { client_id: id, client_secret: secret, kind } })
        : await api<{ detail: string }>("/connections/apps/instagram", { method: "PUT", body: { app_id: id.trim(), app_secret: secret.trim(), relay_url: relay || null } });
      toast("success", result.detail);
      onSaved(popup);
    } catch (err) {
      popup?.close();
      toast("error", err instanceof Error ? err.message : "Could not save");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal open onClose={onClose} wide title={provider === "google" ? "Set up Google sign-in (once)" : "Set up Instagram sign-in (once)"}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        {manual && <Button loading={saving} disabled={!id.trim() || !secret.trim() || (provider === "instagram" && !ig.https && !ig.shared_relay_url && !relay.trim())}
          onClick={save}>Save and connect</Button>}</>}>
      <div className="space-y-4 text-muted">
        {provider === "google" && <GoogleQuickSetup local={Boolean(me?.local)} busy={saving} onUse={(body) => void useFile(body)} />}
        {provider === "google" && (
          <button type="button" aria-expanded={byHand} onClick={() => setByHand(!byHand)} className="text-[13px] font-medium text-primary hover:underline">
            {byHand ? "Hide the longer way" : "Set up a Google project myself instead (several accounts, Google Drive, a server)"}
          </button>
        )}
        {manual && <><p className="text-[13px]">
          Google and Instagram only let apps sign in that are registered with them. You register CLIPFORGE once (about 5 minutes);
          after that, connecting is one click. {data.apps[provider].source === null && "Whoever gives you CLIPFORGE can also build this in — then nobody has to do this step."}
        </p>
        {provider === "google" ? (
          <ol className="space-y-3">
            <Step n={1}><p>{ext("https://console.cloud.google.com/projectcreate", "Create a Google Cloud project")} (any name).</p></Step>
            <Step n={2}><p>Enable {ext("https://console.cloud.google.com/apis/library/youtube.googleapis.com", "YouTube Data API v3")}, {ext("https://console.cloud.google.com/apis/library/youtubeanalytics.googleapis.com", "YouTube Analytics API")} and, if you want Drive, {ext("https://console.cloud.google.com/apis/library/drive.googleapis.com", "Google Drive API")}.</p></Step>
            <Step n={3}><p>{ext("https://console.cloud.google.com/auth/branding", "Configure the consent screen")}: External, your email as support contact. Under <em>Audience</em>, add your own Google account as a test user. While the app is in <em>Testing</em>, Google ends each sign-in after 7 days (CLIPFORGE warns you before).</p></Step>
            <Step n={4}>
              <p>{ext("https://console.cloud.google.com/auth/clients/create", "Create an OAuth client")} of type:</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {(["desktop", "web"] as const).map((k) => (
                  <button key={k} type="button" onClick={() => setKind(k)} aria-pressed={kind === k}
                    className={clsx("rounded-xl border p-2.5 text-left", kind === k ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-2")}>
                    <span className={clsx("block text-[13px] font-semibold", kind === k ? "text-primary" : "text-text")}>{k === "desktop" ? "Desktop app" : "Web application"}</span>
                    <span className="mt-0.5 block text-[12px]">{k === "desktop" ? "CLIPFORGE on this computer — nothing else to enter." : "CLIPFORGE on a server with its own address."}</span>
                  </button>
                ))}
              </div>
              {kind === "web" && (<><p>Add this <em>Authorised redirect URI</em>:</p><CopyLine value={data.apps.google.web_redirect_uri} /></>)}
              {kind === "desktop" && !local && <p className="text-warning">Desktop apps only work when CLIPFORGE is opened at http://localhost on the computer it runs on.</p>}
            </Step>
            <Step n={5}><p>Paste the client ID and secret it shows:</p></Step>
          </ol>
        ) : (
          <>
            <BeforeYouStart items={[
              <>Your Instagram account must be <b>Business</b> or <b>Creator</b>: in the Instagram app open <em>Settings → Account type and tools →
                Switch to professional account</em> (free, takes a minute).</>,
              <>Sign in to {ext("https://developers.facebook.com/", "developers.facebook.com")} with your Facebook account <b>first</b> — signed out,
                Meta shows a “page isn't available” error. The first time, click <em>Get started</em> and verify your phone number.</>,
            ]} />
            <ol className="space-y-3">
              <Step n={1}><p>{ext("https://developers.facebook.com/apps/", "Open My Apps")} → <em>Create app</em>. Name it (e.g. “CLIPFORGE”) →
                use case <em>Manage messaging & content on Instagram</em> → business portfolio: <em>I don't want to connect a business portfolio yet</em> →
                <em>Create app</em>.</p></Step>
              <Step n={2}><p>In the left menu: <em>Use cases → Manage messaging & content on Instagram → Customize</em> (or <em>Instagram → API setup with
                Instagram login</em>).</p></Step>
              <Step n={3}><p>Under <em>2. Generate access tokens</em> click <em>Add account</em> and log in with your Instagram Business/Creator account.
                Accounts not added here can't connect while the app is in development mode. Someone else's account: <em>App roles → Roles → Add people →
                Instagram tester</em>, then they accept at {ext("https://www.instagram.com/accounts/manage_access/", "instagram.com → Apps and websites → Tester invites")}.</p></Step>
              <Step n={4}>
                <p>Under <em>3. Set up Instagram business login → Business login settings</em>, paste this into <em>OAuth redirect URIs</em> and click <em>Save</em>:</p>
                <RedirectAddress label="Instagram" https={ig.https} direct={ig.direct_redirect_uri} shared={ig.shared_relay_url}
                  relay={relay} setRelay={setRelay} />
              </Step>
              <Step n={5}><p>Back under <em>1.</em> on the same page, copy the <b>Instagram app ID</b> and <b>Instagram app secret</b> (click <em>Show</em>).
                <span className="text-warning"> Not the “App ID” in the top bar — that one is the Facebook app ID and Instagram rejects it.</span></p></Step>
            </ol>
            <Troubleshoot items={[
              ["“Invalid platform app” / “Invalid app ID”", "You pasted the Facebook App ID. Use the Instagram app ID from step 5."],
              ["“Invalid redirect_uri”", "The address from step 4 isn't saved exactly (no space, no slash at the end). Paste it again and click Save."],
              ["“Insufficient developer role”", "That Instagram account isn't added to the app — do step 3 (and accept the tester invite)."],
              ["“needs a Business or Creator account”", "Switch the account to professional (see “Before you start”) and connect again."],
              ["The page says “Sorry, this page isn't available”", "You're not signed in to developers.facebook.com. Sign in, then open the link again."],
            ]} />
          </>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={provider === "google" ? "Client ID" : "Instagram app ID"}>
            <Input value={id} onChange={(e) => setId(e.target.value)} autoComplete="off" spellCheck={false}
              placeholder={provider === "google" ? "1234…apps.googleusercontent.com" : "1234567890123456"} />
          </Field>
          <Field label={provider === "google" ? "Client secret" : "Instagram app secret"}>
            <Input value={secret} onChange={(e) => setSecret(e.target.value)} type="password" autoComplete="off" />
          </Field>
        </div>
        </>}
        <p className="flex items-center gap-1.5 text-[12px]"><KeyRound className="size-3.5" /> Stored encrypted with your master key. Only admins can change it.</p>
      </div>
    </Modal>
  );
}

/** The relay site also hosts a privacy policy and terms page — TikTok's and Meta's app forms ask for them. */
const RELAY_SITE = "https://tahameo.github.io/moey-tool/";

function BeforeYouStart({ items }: { items: React.ReactNode[] }) {
  return (
    <div className="rounded-xl border border-border bg-surface-2 p-3 text-[13px]">
      <p className="mb-1 font-semibold text-text">Before you start</p>
      <ul className="list-disc space-y-1 pl-5">{items.map((item, i) => <li key={i}>{item}</li>)}</ul>
    </div>
  );
}

function Troubleshoot({ items }: { items: [string, string][] }) {
  return (
    <details className="rounded-xl border border-border p-3 text-[13px]">
      <summary className="cursor-pointer font-semibold text-text">It doesn't connect? Common messages and the fix</summary>
      <dl className="mt-2 space-y-2">
        {items.map(([message, fix]) => (
          <div key={message}><dt className="font-medium text-text">{message}</dt><dd>{fix}</dd></div>
        ))}
      </dl>
    </details>
  );
}

type Guide = { before: React.ReactNode[]; steps: (redirect: React.ReactNode, desktop?: boolean) => React.ReactNode[]; problems: [string, string][] };

const SOCIAL_GUIDES: Record<SocialProvider, Guide> = {
  tiktok: {
    before: [
      <>Sign in to {ext("https://developers.tiktok.com/", "developers.tiktok.com")} (with your TikTok account or an email) and accept the developer terms.</>,
      <>You <b>don't</b> need a website or TikTok's review: a <b>Sandbox</b> works straight away for up to 10 TikTok accounts you add yourself.
        Videos sent before TikTok reviews the app go to your TikTok inbox (or post as private) — that's TikTok's rule for every unreviewed app.</>,
    ],
    steps: (redirect, desktop) => [
      <p key="1">{ext("https://developers.tiktok.com/apps", "Manage apps")} → <em>Connect an app</em> → pick <em>Individual</em> → give it a name
        (e.g. “CLIPFORGE”), any square icon, category <em>Video tools</em>, and a one-line description.</p>,
      <div key="2" className="space-y-1.5"><p>If the form asks for a <em>Terms of Service URL</em> and <em>Privacy Policy URL</em>, use these
        (ready-made pages for CLIPFORGE):</p><CopyLine value={`${RELAY_SITE}terms.html`} /><CopyLine value={`${RELAY_SITE}privacy.html`} /></div>,
      <p key="3">At the top of the app page switch <em>Production</em> to <b>Sandbox</b> → <em>Create sandbox</em> (any name). Do everything below
        inside the sandbox.</p>,
      <p key="4"><em>Add products</em>: <b>Login Kit</b> and <b>Content Posting API</b> (in Content Posting API also turn on <em>Direct Post</em>).
        Under <em>Scopes</em> make sure <em>user.info.basic, video.upload, video.publish, video.list</em> are ticked.</p>,
      <div key="5" className="space-y-1.5"><p>In <em>Login Kit → {desktop ? "Desktop" : "Web"} → Redirect URI</em> paste this and save:</p>{redirect}</div>,
      <p key="6"><em>Sandbox settings → Target users → Add account</em> and sign in with each TikTok account you want to connect.</p>,
      <p key="7">Copy the sandbox's <b>Client key</b> and <b>Client secret</b> (top of the app page). <span className="text-warning">The sandbox has its
        own key — the Production key won't sign in until TikTok approves the app.</span> CLIPFORGE checks the key with TikTok when you save.</p>,
    ],
    problems: [
      ["“client_key” error or “Something went wrong” on TikTok's page", "The key is from Production, or has a space in it. Copy the key shown inside the Sandbox (step 7)."],
      ["“redirect_uri” error", "The address from step 5 isn't saved in Login Kit exactly as shown. Paste it again and save."],
      ["“This account can't use the app” / nothing happens after you log in", "Add that TikTok account under Sandbox settings → Target users (step 6)."],
      ["“scope_not_authorized”", "A scope from step 4 isn't ticked. Tick it, save, then connect again."],
      ["The video arrives as a draft or private", "Expected until TikTok reviews the app. Open the TikTok app → inbox → finish the post."],
    ],
  },
  facebook: {
    before: [
      <>You need a Facebook <b>Page</b> you're an admin of (a personal profile can't post Reels through the API).</>,
      <>Sign in to {ext("https://developers.facebook.com/", "developers.facebook.com")} <b>first</b> — signed out, Meta shows a “page isn't available” error.
        No website or Meta review is needed while you only post to your own Pages.</>,
    ],
    steps: (redirect) => [
      <p key="1">{ext("https://developers.facebook.com/apps/", "Open My Apps")} → <em>Create app</em> → name it → use case <b>Manage everything on your Page</b>
        → business portfolio: <em>I don't want to connect a business portfolio yet</em> → <em>Create app</em>.</p>,
      <p key="2"><em>Use cases → Manage everything on your Page → Customize</em>: click <em>Add</em> next to <em>pages_show_list, pages_read_engagement,
        pages_manage_posts</em> and <em>read_insights</em>.</p>,
      <div key="3" className="space-y-1.5"><p>Left menu <em>Facebook Login for Business</em> (or <em>Facebook Login</em>) <em>→ Settings</em>: turn on
        <em> Client OAuth login</em> and <em>Web OAuth login</em>, paste this into <em>Valid OAuth Redirect URIs</em> and <em>Save changes</em>:</p>{redirect}</div>,
      <div key="4" className="space-y-1.5"><p>If the form asks for a <em>Privacy Policy URL</em> (App settings → Basic), use:</p><CopyLine value={`${RELAY_SITE}privacy.html`} /></div>,
      <p key="5"><em>App settings → Basic</em>: copy the <b>App ID</b> and the <b>App secret</b> (click <em>Show</em>). CLIPFORGE checks them with Meta when you save.</p>,
      <p key="6">Only if Meta says <em>“Feature unavailable”</em> or shows no Pages: <em>Facebook Login for Business → Configurations → Create configuration</em> →
        <em>General</em> → token type <em>User access token</em> → assets <em>Pages</em> → the 4 permissions from step 2 → copy the <b>Configuration ID</b> into the
        optional field below.</p>,
    ],
    problems: [
      ["“URL blocked” / “redirect URI is not whitelisted”", "The address from step 3 isn't saved, or Client/Web OAuth login is off. Paste it again and Save changes."],
      ["“Feature unavailable: Facebook Login is currently unavailable”", "Create a configuration (step 6) and paste its ID; also check you're signed in to Facebook with the account that created the app."],
      ["“Invalid scopes”", "A permission from step 2 wasn't added. Add it — or use a configuration (step 6)."],
      ["Connected, but “no Page” / no Pages listed", "During sign-in, tick your Page (“Opt in to all current and future Pages”). Then connect again."],
      ["“Error validating client secret” when you save", "The App secret is wrong or has a space. Copy it again from App settings → Basic → Show."],
    ],
  },
};

/** One-time setup of the TikTok or Facebook app (saved encrypted; no files, no restart). */
function SocialAppSetup({ provider, app, onClose, onSaved }: {
  provider: SocialProvider; app: SocialAppStatus; onClose: () => void; onSaved: (popup: Window | null) => void;
}) {
  const toast = useToast();
  const [id, setId] = useState("");
  const [secret, setSecret] = useState("");
  const [relay, setRelay] = useState(app.relay_url && app.relay_url !== app.shared_relay_url ? app.relay_url : "");
  const [configId, setConfigId] = useState(app.config_id ?? "");
  const [saving, setSaving] = useState(false);
  const guide = SOCIAL_GUIDES[provider];
  const here = typeof window !== "undefined" && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
  // New TikTok apps on this computer: Login Kit for Desktop, which needs no page in between.
  const [desktop, setDesktop] = useState(provider === "tiktok" && here && (app.desktop || !app.configured));

  async function save() {
    setSaving(true);
    const popup = window.open("about:blank", "clipforge-signin", "popup,width=520,height=720");
    try {
      const result = await api<{ detail: string; verified: boolean | null }>(`/connections/apps/${provider}`, { method: "PUT",
        body: { client_id: id.trim(), client_secret: secret.trim(), relay_url: relay || null,
          ...(provider === "facebook" ? { config_id: configId.trim() || null } : { desktop }) } });
      toast("success", result.verified ? `${result.detail} Now sign in on the window that opened.` : result.detail);
      onSaved(popup);
    } catch (err) {
      popup?.close();
      toast("error", err instanceof Error ? err.message : "Could not save");
    } finally {
      setSaving(false);
    }
  }

  const redirect = desktop && app.desktop_redirect_uri ? (
    <div className="space-y-1.5">
      <CopyLine value={app.desktop_redirect_uri} />
      <p className="text-[12px]">TikTok then returns straight to CLIPFORGE on this computer. Type the <b>*</b> exactly as shown.</p>
    </div>
  ) : <RedirectAddress label={app.label} https={app.https} direct={app.direct_redirect_uri} shared={app.shared_relay_url}
    relay={relay} setRelay={setRelay} />;
  return (
    <Modal open onClose={onClose} wide title={`Set up ${app.label} sign-in (once)`}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button loading={saving} disabled={!id.trim() || !secret.trim() || (!desktop && !app.https && !app.shared_relay_url && !relay.trim())} onClick={save}>Save and connect</Button></>}>
      <div className="space-y-4 text-muted">
        <p className="text-[13px]">
          {app.label} only lets registered apps post for you. You register CLIPFORGE once (about 5 minutes); after that, connecting is one click.
          {app.source === null && " Whoever gives you CLIPFORGE can also build this in — then nobody has to do this step."}
        </p>
        <BeforeYouStart items={guide.before} />
        {provider === "tiktok" && here && (
          <Toggle checked={desktop} onChange={setDesktop} label="Return straight to this computer"
            description="Uses TikTok's Login Kit for Desktop. Switch it off for an app that has the Web address saved." />
        )}
        <ol className="space-y-3">
          {guide.steps(redirect, desktop).map((step, i) => <Step key={i} n={i + 1}>{step}</Step>)}
        </ol>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={app.id_name[0].toUpperCase() + app.id_name.slice(1)}>
            <Input value={id} onChange={(e) => setId(e.target.value)} autoComplete="off" spellCheck={false} />
          </Field>
          <Field label={provider === "tiktok" ? "Client secret" : "App secret"}>
            <Input value={secret} onChange={(e) => setSecret(e.target.value)} type="password" autoComplete="off" />
          </Field>
          {provider === "facebook" && (
            <Field label="Configuration ID (optional — step 6)">
              <Input value={configId} onChange={(e) => setConfigId(e.target.value.replace(/\D/g, ""))} inputMode="numeric"
                autoComplete="off" placeholder="only if Meta asked for it" />
            </Field>
          )}
        </div>
        <Troubleshoot items={guide.problems} />
        <p className="flex items-center gap-1.5 text-[12px]"><KeyRound className="size-3.5" /> Stored encrypted with your master key. Only admins can change it.</p>
      </div>
    </Modal>
  );
}

const QUOTA_NAMES: Record<string, string> = {
  "captions.insert": "caption tracks", "thumbnails.set": "thumbnails", "playlistItems.insert": "playlists",
  "videos.list": "checks", "videos.update": "updates", "captions.list": "caption checks",
  "channels.list": "channel checks", "playlistItems.list": "upload lists", "captions.download": "caption downloads",
  "videos.delete": "test-upload clean-up",
};

export function AccountsSection() {
  const toast = useToast();
  const { can } = useAuth();
  const [origin, setOrigin] = useState<string | null>(null);
  useEffect(() => setOrigin(window.location.origin), []);
  const { data, error, reload } = useResource<ConnectionsResponse>(origin ? `/connections?origin=${encodeURIComponent(origin)}` : null);
  const [busy, setBusy] = useState<string | null>(null);
  const [setup, setSetup] = useState<{ provider: "google" | "instagram" | SocialProvider; then: Platform } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [removing, setRemoving] = useState<SocialAccount | null>(null);
  const [disconnecting, setDisconnecting] = useState(false);
  const [testing, setTesting] = useState<SocialAccount | null>(null);
  const [phone, setPhone] = useState<{ platform: PublishPlatform; account?: SocialAccount } | null>(null);
  const [enable, setEnable] = useState<string | null>(null);
  const [card, setCard] = useState<string | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const pending = useRef<string | null>(null);
  const enableUrl = data?.apps.google.enable_url;

  /** What a finished sign-in means, said once: what is connected, and separately what is not. */
  const say = useCallback((connected: string | null | undefined, failed: string | null | undefined) => {
    if (connected) {
      const names = connected.split(",").map((key) => key === "zernio" ? "Zernio" : PLATFORMS.find((p) => p.key === key)?.label ?? "Account");
      toast("success", `${names.join(", ")} connected.`);
    }
    if (failed === "access_denied" || failed === "cancelled") toast("error", "Sign-in was cancelled.");
    else if (failed && /YouTube API is still switched off/.test(failed)) setEnable(failed);
    else if (failed) toast("error", failed.startsWith("Not connected") ? failed : `Not connected: ${failed}`);
  }, [toast]);

  // Signed in in this tab (pop-ups blocked): the result is in the address.
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    if (!query.has("connected") && !query.has("connection_error")) return;
    say(query.get("connected"), query.get("connection_error"));
    query.delete("connected");
    query.delete("connection_error");
    window.history.replaceState(null, "", `${window.location.pathname}${query.size ? `?${query}` : ""}${window.location.hash}`);
  }, [say]);

  const finished = useCallback((message: { type?: string; connected?: string | null; error?: string | null }) => {
    if (message?.type !== "clipforge-oauth" || !pending.current) return;
    pending.current = null;
    setBusy(null);
    say(message.connected, message.error);
    reload();
  }, [reload, say]);

  useEffect(() => {
    let channel: BroadcastChannel | null = null;
    try {
      channel = new BroadcastChannel("clipforge-oauth");
      channel.onmessage = (event) => finished(event.data);
    } catch {
      /* fall back to window messages */
    }
    const onMessage = (event: MessageEvent) => { if (event.origin === window.location.origin) finished(event.data); };
    window.addEventListener("message", onMessage);
    return () => { channel?.close(); window.removeEventListener("message", onMessage); };
  }, [finished]);

  async function connect(platform: Platform, opened?: Window | null) {
    if (!data) return;
    const app = data.apps[platform.app];
    if (opened === undefined) {  // a fresh click (after a set-up, the app is known to exist)
      if (!app.configured) return setSetup({ provider: platform.app, then: platform });
      if (app.problem) return setProblem(app.problem);
    }
    setBusy(platform.key);
    // Open the window now (inside the click) so pop-up blockers allow it; the address follows.
    const popup = opened !== undefined ? opened : window.open("about:blank", "clipforge-signin", "popup,width=520,height=720");
    try {
      const res = platform.app === "google"
        ? await api<{ auth_url: string }>("/connections/google/start", { body: { purpose: platform.purpose, origin } })
        : await api<{ auth_url: string }>(`/connections/${platform.app}/start`, { body: { origin } });
      pending.current = platform.key;
      if (popup && !popup.closed) popup.location.href = res.auth_url;
      else window.location.href = res.auth_url; // pop-ups blocked: sign in in this tab
      window.setTimeout(() => { if (pending.current === platform.key) { pending.current = null; setBusy(null); reload(); } }, 5 * 60 * 1000);
    } catch (err) {
      popup?.close();
      if (err instanceof Error && /Desktop app|relay|https:\/\//.test(err.message)) setProblem(err.message);
      else toast("error", err instanceof Error ? err.message : "Could not start sign-in");
      setBusy(null);
    }
  }

  /** Zernio's one sign-in: several platforms in turn, or one account again. */
  async function connectAll(platforms: PublishPlatform[], account?: SocialAccount) {
    const key = account ? account.platform : platforms.length === 1 ? platforms[0] : "all";
    setBusy(key);
    const popup = window.open("about:blank", "clipforge-signin", "popup,width=560,height=760");
    try {
      const res = await api<{ auth_url: string }>("/connections/zernio/start", { body: { platforms, account_id: account?.id ?? null, origin } });
      pending.current = key;
      if (popup && !popup.closed) popup.location.href = res.auth_url;
      else window.location.href = res.auth_url;
      // The owner may simply close the window. Some sign-in pages cut the link to it, which looks the same
      // from here, so the result is still listened for: only the button is given back.
      const watch = window.setInterval(() => {
        if (pending.current === key && !popup?.closed) return;
        window.clearInterval(watch);
        if (pending.current === key) { setBusy(null); reload(); }
      }, 1000);
    } catch (err) {
      popup?.close();
      setBusy(null);
      const message = err instanceof Error ? err.message : "Could not start the sign-in";
      if (/payment card/.test(message)) setCard(message);
      else toast("error", message);
      reload();
    }
  }

  async function signOut() {
    if (!data?.zernio.account_id) return;
    setDisconnecting(true);
    try {
      const res = await api<{ warning: string | null }>(`/connections/${data.zernio.account_id}`, { method: "DELETE" });
      if (res.warning) toast("error", res.warning);
      else toast("success", "Signed out of Zernio and disconnected its accounts.");
      setSigningOut(false);
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not sign out");
    } finally {
      setDisconnecting(false);
    }
  }

  function reconnect(account: SocialAccount) {
    const platform = PLATFORMS.find((p) => p.key === account.platform);
    if (account.via === "zernio") void connectAll([], account);
    else if (platform) void connect(platform);
  }

  async function disconnect() {
    if (!removing) return;
    setDisconnecting(true);
    try {
      const res = await api<{ warning?: string | null }>(`/connections/${removing.id}`, { method: "DELETE" });
      if (res.warning) toast("error", res.warning);
      else toast("success", removing.via ? `${removing.display_name} disconnected.` : `${removing.display_name} disconnected and its tokens deleted.`);
      setRemoving(null);
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not disconnect the account");
    } finally {
      setDisconnecting(false);
    }
  }

  async function updateAccount(account: SocialAccount, patch: { default?: boolean }) {
    try {
      await api(`/connections/${account.id}`, { method: "PATCH", body: patch });
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save");
    }
  }

  async function forgetApp(provider: "google" | "instagram" | SocialProvider) {
    try {
      await api(`/connections/apps/${provider}`, { method: "DELETE" });
      toast("success", "Removed. Connected accounts keep working until their access needs renewing.");
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not remove the sign-in set-up");
    }
  }

  return (
    <SettingsSection id="connections" title="Connected accounts"
      description="One click: you sign in on the platform's own page — CLIPFORGE never sees your password and stores only encrypted access tokens. Connect several accounts per platform; the default one is used unless a post names another.">
      {/* Without the list every platform would look unconnected: say it didn't load instead. */}
      {!data && error ? (
        <Row><ErrorState compact title="Couldn't load your connected accounts" message={error} onRetry={reload} /></Row>
      ) : <>{data && can("admin") && data.zernio.enabled && (
        <ConnectAll data={data} busy={busy === "all"} onConnect={(platforms) => void connectAll(platforms)}
          onPhone={(platform) => setPhone({ platform })} onSignOut={() => setSigningOut(true)} />
      )}{PLATFORMS.map((platform) => {
        const accounts = (data?.accounts ?? []).filter((a) => a.platform === platform.key);
        const Icon = platform.icon;
        // The owner's own app first, when there is one; otherwise the sign-in that needs nothing set up.
        const easy = Boolean(data?.zernio.enabled) && (ALL as string[]).includes(platform.key) && !data?.apps[platform.app].configured;
        return (
          <Row key={platform.key}>
            <div className="flex flex-wrap items-start gap-3">
              <div className="hidden size-10 shrink-0 items-center justify-center rounded-xl bg-surface-2 sm:flex"><Icon className="size-5" /></div>
              <div className="min-w-0 basis-full sm:flex-1 sm:basis-0">
                <p className="text-sm font-semibold">{platform.label}</p>
                <p className="mt-0.5 text-[12px] text-muted">{platform.blurb}</p>
                {accounts.map((a) => (
                  <div key={a.id} className="mt-2 flex flex-wrap items-center gap-2 text-[13px]">
                    {a.status === "connected" && !(a.via && data?.zernio.status !== "connected") ? <CheckCircle2 className="size-4 text-success" /> : <XCircle className="size-4 text-warning" />}
                    <span className="font-medium">{a.display_name}</span>
                    {a.via === "zernio" && <span className="text-[12px] text-faint">through Zernio</span>}
                    {a.status !== "connected" && <Badge tone="warning">{a.meta?.note === "removed" ? "removed at Zernio" : a.meta?.note === "parked" ? "paused at Zernio" : a.status.replace(/_/g, " ")}</Badge>}
                    {a.status === "connected" && a.via && data?.zernio.status !== "connected" && <Badge tone="warning">waiting for the Zernio sign-in</Badge>}
                    {a.ends_soon && a.sign_in_ends && <Badge tone="warning">{`signs out ${formatDate(a.sign_in_ends)}`}</Badge>}
                    {can("admin") && (a.status !== "connected" || a.ends_soon) && (
                      <Button size="sm" loading={busy === a.platform} onClick={() => reconnect(a)}>Reconnect</Button>
                    )}
                    {can("admin") && a.via === "zernio" && a.status !== "connected" && (
                      <button className="inline-flex items-center gap-1 text-[12px] text-primary underline-offset-2 hover:underline"
                        onClick={() => setPhone({ platform: a.platform as PublishPlatform, account: a })}><Smartphone className="size-3.5" /> with my phone</button>
                    )}
                    {accounts.length > 1 && (a.meta?.default ? <Badge tone="primary">Default</Badge>
                      : can("admin") && <button className="text-[12px] text-primary underline-offset-2 hover:underline" onClick={() => updateAccount(a, { default: true })}>Make default</button>)}
                    <span className="text-[12px] text-faint">since {formatDate(a.connected_at)}</span>
                    {a.meta?.last_test && (
                      <span className={clsx("flex items-center gap-1 text-[12px]", a.meta.last_test.ok ? "text-success" : "text-warning")}
                        title={a.meta.last_test.summary} data-last-test={a.meta.last_test.ok ? "ok" : "failed"}>
                        {a.meta.last_test.ok ? <CheckCircle2 className="size-3.5" /> : <XCircle className="size-3.5" />}
                        {a.meta.last_test.ok ? "Test passed" : "Last test failed"} {timeAgo(a.meta.last_test.at)}
                      </span>
                    )}
                    {can("admin") && a.test_upload && <button className="text-[12px] text-primary underline-offset-2 hover:underline" onClick={() => setTesting(a)}>Test</button>}
                    {can("admin") && <button className="text-[12px] text-muted underline-offset-2 hover:text-danger hover:underline" onClick={() => setRemoving(a)}>Disconnect</button>}
                  </div>
                ))}
              </div>
              {can("admin") && (
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 sm:shrink-0 sm:flex-col sm:items-end">
                  <Button size="sm" variant={accounts.length || easy || data?.zernio.enabled ? "secondary" : "primary"} loading={busy === platform.key} disabled={!data}
                    onClick={() => (easy ? connectAll([platform.key as PublishPlatform]) : connect(platform))}>
                    {accounts.length ? (easy || data?.zernio.enabled ? "Add another" : "Reconnect") : "Connect"}
                  </Button>
                  {easy && data && data.zernio.accounts >= data.zernio.free_accounts && <span className="text-[12px] text-muted">${data.zernio.price} a month at Zernio</span>}
                  {easy && (
                    <button type="button" className="text-[12px] text-muted underline-offset-2 hover:text-primary hover:underline" onClick={() => connect(platform)}>
                      {platform.key === "youtube" ? "use my own Google sign-in (free)" : "use my own app"}
                    </button>
                  )}
                </div>
              )}
            </div>
          </Row>
        );
      })}</>}
      {data && can("admin") && (
        <Row className="space-y-1.5 text-[12px] text-muted">
          {(["google", "instagram", "tiktok", "facebook"] as const).map((provider) => {
            const app = data.apps[provider];
            if (!app) return null;
            const name = provider === "google" ? "Google (YouTube, Drive)" : provider === "instagram" ? "Instagram" : data.apps[provider].label;
            return (
              <p key={provider} className="flex flex-wrap items-center gap-x-2">
                <span>{name} sign-in: {app.configured ? SOURCE_LABEL[app.source ?? "env"] : "not set up yet"}</span>
                {app.source === "saved" && <button className="text-muted underline-offset-2 hover:text-danger hover:underline" onClick={() => forgetApp(provider)}>remove</button>}
                {app.source !== "built_in" && (
                  <button className="text-primary underline-offset-2 hover:underline"
                    onClick={() => setSetup({ provider, then: PLATFORMS.find((p) => p.app === provider)! })}>{app.configured ? "change" : "set up"}</button>
                )}
              </p>
            );
          })}
        </Row>
      )}
      {data && (
        <Row className="space-y-2 text-[12px] text-muted">
          <p>
            With your own Google sign-in, YouTube has room for about <span className="font-medium tabular-nums text-text">{data.youtube_quota?.uploads_left ?? 0}</span> more
            Short{data.youtube_quota?.uploads_left === 1 ? "" : "s"} today: {data.youtube_quota && <>{data.youtube_quota.uploads.used} of {data.youtube_quota.uploads.limit} uploads
            and {data.youtube_quota.searches.used} of {data.youtube_quota.searches.limit} searches used, and </>}
            {data.youtube_quota_remaining.toLocaleString()} units left for captions, thumbnails and checks (about {(data.youtube_quota?.upload_cost ?? 504).toLocaleString()} per Short).
            Uploads that would exceed it wait for the reset and then go out by themselves.
          </p>
          {data.youtube_quota?.warning && <p className="font-medium text-warning">{data.youtube_quota.warning}</p>}
          {data.youtube_quota && Object.keys(data.youtube_quota.by_operation).length > 0 && (
            <p>Used today by: {Object.entries(data.youtube_quota.by_operation).map(([op, units]) => `${QUOTA_NAMES[op] ?? op} ${units.toLocaleString()}`).join(" · ")}</p>
          )}
        </Row>
      )}

      <Row>
        <div className="flex flex-wrap items-start gap-3">
          <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-surface-2"><Tv className="size-5" /></div>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold">Twitch</p>
            <p className="mt-0.5 text-[12px] text-muted">Twitch has no way for apps to upload videos, so CLIPFORGE can't post there. Paste links of past
              broadcasts (twitch.tv/videos/…) or clips in Brain Chat to make Shorts from them (Settings → Sources → public downloads).</p>
          </div>
        </div>
      </Row>
      {setup && data && (isSocial(setup.provider)
        ? <SocialAppSetup provider={setup.provider} app={data.apps[setup.provider]} onClose={() => setSetup(null)}
            onSaved={(popup) => { const then = setup.then; setSetup(null); reload(); void connect(then, popup); }} />
        : <AppSetup provider={setup.provider} data={data} onClose={() => setSetup(null)}
            onSaved={(popup) => { const then = setup.then; setSetup(null); reload(); void connect(then, popup); }} />
      )}
      <Modal open={problem !== null} onClose={() => setProblem(null)} title="Can't connect from here" footer={<Button onClick={() => setProblem(null)}>OK</Button>}>
        <p className="text-sm text-muted">{problem}</p>
      </Modal>
      <Modal open={enable !== null} onClose={() => setEnable(null)} title="One switch is missing at Google"
        footer={<><Button variant="ghost" onClick={() => setEnable(null)}>Close</Button>
          <Button onClick={() => { setEnable(null); const p = PLATFORMS.find((x) => x.key === "youtube"); if (p) void connect(p); }}>Connect again</Button></>}>
        <div className="space-y-3 text-sm text-muted">
          <p>{enable}</p>
          {enableUrl && <p>{ext(enableUrl, "Open Google's page and press Enable")}</p>}
        </div>
      </Modal>
      <Modal open={card !== null} onClose={() => setCard(null)} title="Zernio asks for a card"
        footer={<><Button variant="ghost" onClick={() => setCard(null)}>Not now</Button>
          {data?.zernio.billing_url && <LinkButton external href={data.zernio.billing_url}>Open Zernio</LinkButton>}</>}>
        <div className="space-y-3 text-sm text-muted">
          <p>{card}</p>
          <p>To stay free, connect this one with your own app instead, or post to it yourself: <b>Post it myself</b> on any finished clip.</p>
        </div>
      </Modal>
      {phone && <PhoneConnect platform={phone.platform} account={phone.account} billingUrl={data?.zernio.billing_url} onClose={() => { setPhone(null); reload(); }}
        onDone={() => { setPhone(null); reload(); }} />}
      <Modal open={signingOut} onClose={() => setSigningOut(false)} title="Sign out of Zernio?"
        footer={<><Button variant="ghost" onClick={() => setSigningOut(false)}>Cancel</Button><Button variant="danger" loading={disconnecting} onClick={() => void signOut()}>Sign out</Button></>}>
        <p className="text-sm text-muted">Every account connected through it is disconnected at Zernio too, so nothing is billed for them. Posts scheduled to them won't go out.
          Accounts you connected with your own keys stay. Videos already published stay online.</p>
      </Modal>
      {testing && <AccountTest account={testing} onClose={() => { setTesting(null); reload(); }}
        onReconnect={() => { const account = testing; setTesting(null); reconnect(account); }} />}
      <Modal open={removing !== null} onClose={() => setRemoving(null)} title={`Disconnect ${removing?.display_name}?`}
        footer={<><Button variant="ghost" onClick={() => setRemoving(null)}>Cancel</Button><Button variant="danger" loading={disconnecting} onClick={disconnect}>Disconnect</Button></>}>
        <p className="text-sm text-muted">{removing?.via ? "It is disconnected at Zernio too, so it isn't billed there any more." : "Access is revoked and the stored tokens are deleted."} Scheduled uploads to this account will stop. Videos already published stay online.</p>
      </Modal>
    </SettingsSection>
  );
}

/** Settings → Accounts → Test: a quick check (nothing uploaded) or one test upload that is never posted. */
function AccountTest({ account, onClose, onReconnect }: { account: SocialAccount; onClose: () => void; onReconnect: () => void }) {
  const [running, setRunning] = useState<"check" | "upload" | null>(null);
  const [live, setLive] = useState<string[]>([]);
  const [result, setResult] = useState<AccountTestResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);

  async function start(mode: "check" | "upload") {
    setRunning(mode);
    setResult(null);
    setError(null);
    setLive([]);
    try {
      if (mode === "check") {
        setResult(await api<AccountTestResult>(`/connections/${account.id}/test`, { body: { mode } }));
        return;
      }
      const { job_id } = await api<{ job_id: string }>(`/connections/${account.id}/test`, { body: { mode } });
      // The upload runs in the background (it can take a few minutes): follow it here.
      while (alive.current) {
        const job = await api<JobSummary & { result: AccountTestResult | null; events: { message: string }[] }>(`/jobs/${job_id}`);
        setLive(job.events.map((e) => e.message).filter((m) => m && m !== "Queued"));
        if (job.status === "completed" && job.result) { setResult(job.result); break; }
        if (job.status === "failed" || job.status === "cancelled") { setError(job.error?.message ?? "The test stopped."); break; }
        await new Promise((r) => setTimeout(r, 2000));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "The test could not start");
    } finally {
      if (alive.current) setRunning(null);
    }
  }

  return (
    <Modal open onClose={onClose} title={`Test ${account.display_name}`}
      footer={<>
        <Button variant="ghost" onClick={onClose}>Close</Button>
        <Button variant="secondary" loading={running === "check"} disabled={running !== null} onClick={() => void start("check")}>Quick check</Button>
        <Button loading={running === "upload"} disabled={running !== null} onClick={() => void start("upload")}>Test upload</Button>
      </>}>
      <div className="space-y-3 text-sm">
        <p className="text-muted"><span className="font-medium text-text">Quick check</span> — makes sure the sign-in still works and posting is allowed. Nothing is uploaded.</p>
        <p className="text-muted"><span className="font-medium text-text">Test upload</span> — {account.test_upload}</p>
        {running === "upload" && (
          <div className="rounded-xl border border-border bg-surface-2/50 p-3 text-[13px]">
            <p className="font-medium">Testing… this can take a few minutes.</p>
            {live.map((step, i) => <p key={i} className="mt-1 flex items-center gap-1.5 text-muted"><CheckCircle2 className="size-3.5 text-success" />{step}</p>)}
          </div>
        )}
        {error && <p className="rounded-xl bg-danger-soft p-3 text-[13px] text-danger">{error}</p>}
        {result && (
          <div className={clsx("rounded-xl border p-3", result.ok ? "border-success/30 bg-success-soft/40" : "border-danger/30 bg-danger-soft/40")}>
            <p className={clsx("font-semibold", result.ok ? "text-success" : "text-danger")}>{result.summary}</p>
            <ul className="mt-2 space-y-1 text-[13px]">
              {result.steps.map((step, i) => (
                <li key={i} className="flex items-start gap-1.5">
                  {step.ok ? <CheckCircle2 className="mt-0.5 size-3.5 shrink-0 text-success" /> : <XCircle className="mt-0.5 size-3.5 shrink-0 text-danger" />}
                  <span><span className="font-medium">{step.label}</span>{step.detail && <span className="text-muted"> — {step.detail}</span>}</span>
                </li>
              ))}
            </ul>
            {result.left_behind && <p className="mt-2 text-[13px] font-medium text-warning">{result.left_behind}</p>}
            {result.reconnect && <Button size="sm" className="mt-3" onClick={onReconnect}>Reconnect {account.display_name}</Button>}
          </div>
        )}
      </div>
    </Modal>
  );
}
