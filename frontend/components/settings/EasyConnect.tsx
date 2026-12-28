"use client";

import clsx from "clsx";
import { ArrowRight, CheckCircle2, ChevronRight, ExternalLink, Film, Hand, Music2, PlayCircle, Users } from "lucide-react";
import { useEffect, useState } from "react";
import { Button, Field, Input, LinkButton, Modal, Textarea } from "@/components/ui";
import { api, platformName } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { ConnectionsResponse, SocialAccount } from "@/lib/types";
import { CopyLine, GoogleFile, PERSONAL_MODE, RELAY_SITE } from "./connectParts";
import { Row } from "./shared";

/** 0.12.0: the free way to connect, one small step at a time. Nothing here costs money and nothing is reviewed. */
export type EasyPlatform = "youtube" | "instagram" | "facebook" | "tiktok";
export const EASY: EasyPlatform[] = ["youtube", "instagram", "facebook", "tiktok"];
export const isEasy = (p: string): p is EasyPlatform => (EASY as string[]).includes(p);
const ICON = { youtube: PlayCircle, instagram: Film, facebook: Users, tiktok: Music2 } as const;
const APP = { youtube: "google", instagram: "instagram", facebook: "facebook", tiktok: "tiktok" } as const;

type Step = {
  title: string; say?: React.ReactNode;
  /** The page this step happens on. */
  open?: { href: string; label: string };
  /** What to press there, in this order, as it is written there. */
  press?: string[];
  copy?: { label: string; value: string }[];
  other?: { q: string; a: React.ReactNode };
  /** What is filled in here, on the last step. */
  form?: "file" | "key" | "app" | "sign-in";
  next?: string;
};

const NEW_APP = "https://developers.facebook.com/apps/creation/";
const MY_APPS = "https://developers.facebook.com/apps/";
const signedOut = { q: "Meta says “page isn't available”?", a: "You are not signed in there yet. Sign in at developers.facebook.com with your Facebook account, then press the button above again." };

function steps(platform: EasyPlatform, data: ConnectionsResponse): Step[] {
  const app = data.apps[APP[platform]];
  if (app.configured) return [{ title: `Sign in to ${platformName(platform)}`, say: "The set-up is already done. Press the button, sign in on the page that opens and allow it.", form: "sign-in" }];
  if (platform === "youtube") return [
    { title: "Get your free file from Google", say: <>Sign in there with <b>the Google account of your YouTube channel</b>. Only that one can connect.</>,
      open: { href: PERSONAL_MODE, label: "Open Google's page" }, press: ["Desktop app", "Continue", "Download JSON"], next: "I have the file" },
    { title: "Give the file to CLIPFORGE", form: "file" },
  ];
  if (platform === "instagram") return [
    { title: "Make your Instagram a professional account", say: "Instagram only lets Business and Creator accounts post from a program. It is free and you keep all your followers. Do this in the Instagram app on your phone.",
      press: ["Settings", "Account type and tools", "Switch to professional account"], next: "It is one already" },
    { title: "Make your own free Meta app", say: "Type any name. This is only a key holder for you: nobody else sees it and Meta doesn't check it.",
      open: { href: NEW_APP, label: "Open Meta's page" },
      press: ["Manage messaging & content on Instagram", "I don't want to connect a business portfolio yet", "Create app"], other: signedOut, next: "I made the app" },
    { title: "Add your account and get the key", say: "Sign in with your Instagram when it asks. At the end Meta shows a long key: copy it.",
      open: { href: MY_APPS, label: "Open your app" },
      press: ["Use cases", "Customize", "API setup with Instagram login", "Add account", "Generate token", "Copy"],
      other: { q: "It looks different?", a: "Meta moves these buttons now and then. Look for “Instagram” in the menu on the left, then for “Generate access tokens”." }, next: "I copied the key" },
    { title: "Paste the key here", form: "key" },
  ];
  if (platform === "facebook") return [
    { title: "You need a Facebook Page", say: "Reels go to a Page, not to your personal profile. A Page is free.",
      open: { href: "https://www.facebook.com/pages/create", label: "Make a Page" }, next: "I have a Page" },
    { title: "Make your own free Meta app", say: "Type any name. If you made one for Instagram a moment ago, open that one instead and press Add use cases.",
      open: { href: NEW_APP, label: "Open Meta's page" },
      press: ["Manage everything on your Page", "I don't want to connect a business portfolio yet", "Create app"], other: signedOut, next: "I made the app" },
    { title: "Let the app post", say: "Press Add next to each of these three.", open: { href: MY_APPS, label: "Open your app" },
      press: ["Use cases", "Customize", "pages_show_list", "pages_read_engagement", "pages_manage_posts"], next: "All three are added" },
    { title: "Get a key", say: "Choose your app on the right, add the same three permissions, then generate. In Facebook's window tick your Page. Copy the long key.",
      open: { href: "https://developers.facebook.com/tools/explorer/", label: "Open the key page" },
      press: ["Meta App: your app", "Add a permission", "Generate Access Token", "Copy"], next: "I copied the key" },
    { title: "Make the key last", say: "The key only works for an hour. This page makes it last. Paste your key there, and copy the new one it shows at the end.",
      open: { href: "https://developers.facebook.com/tools/debug/accesstoken/", label: "Open the page" },
      press: ["Debug", "Extend Access Token", "Copy"], next: "I copied the new key" },
    { title: "Paste the new key here", form: "key" },
  ];
  const back = data.apps.tiktok.desktop_redirect_uri && here() ? data.apps.tiktok.desktop_redirect_uri
    : data.apps.tiktok.https ? data.apps.tiktok.direct_redirect_uri : data.apps.tiktok.shared_relay_url ?? data.apps.tiktok.direct_redirect_uri;
  return [
    { title: "Make your own free TikTok app", say: "Sign in with your TikTok account. Any name, any square picture and one line about it are enough. Use these two addresses where it asks for them.",
      open: { href: "https://developers.tiktok.com/apps", label: "Open TikTok's page" }, press: ["Connect an app", "Individual"],
      copy: [{ label: "Terms of Service URL", value: `${RELAY_SITE}terms.html` }, { label: "Privacy Policy URL", value: `${RELAY_SITE}privacy.html` }], next: "I made the app" },
    { title: "Switch it to Sandbox", say: "The switch is at the top of the app's page. Sandbox works at once, without TikTok's review. Everything after this happens inside the sandbox.",
      press: ["Production", "Sandbox", "Create sandbox"], next: "It says Sandbox" },
    { title: "Add two products", say: "In Content Posting API also turn on Direct Post. Under Scopes tick video.upload, video.publish and video.list.",
      press: ["Add products", "Login Kit", "Content Posting API"], next: "Both are added" },
    { title: "Paste this address", say: `It goes into Login Kit, ${here() ? "Desktop" : "Web"}, Redirect URI. Then save.`,
      copy: [{ label: "Redirect URI", value: back }], next: "It is saved" },
    { title: "Add your TikTok account", say: "Sign in with every TikTok account you want to post to.", press: ["Sandbox settings", "Target users", "Add account"], next: "It is added" },
    { title: "Copy the two keys from the sandbox", say: "They are at the top of the app's page. The sandbox has its own: the ones from Production don't work yet.", form: "app" },
  ];
}

function here(): boolean {
  return typeof window !== "undefined" && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
}

/** The buttons to press on the other page, drawn like buttons and in order. */
function Press({ items }: { items: string[] }) {
  return (
    <div>
      <p className="mb-2 text-[13px] text-muted">{items.length > 1 ? "Press these there, one after the other:" : "Press this there:"}</p>
      <ol className="flex flex-wrap items-center gap-x-1.5 gap-y-2">
        {items.map((item, i) => (
          <li key={i} className="flex items-center gap-1.5">
            <span className="rounded-lg border border-border-strong bg-surface-2 px-2.5 py-1.5 text-[13px] font-medium text-text">{item}</span>
            {i < items.length - 1 && <ChevronRight aria-hidden className="size-4 shrink-0 text-faint" />}
          </li>
        ))}
      </ol>
    </div>
  );
}

const place = (p: string) => `clipforge-connect-${p}`;
function kept(p: string, last: number): number {
  try { return Math.min(Number(window.sessionStorage.getItem(place(p))) || 0, last); } catch { return 0; }
}
function keep(p: string, n: number) {
  try { window.sessionStorage.setItem(place(p), String(n)); } catch { /* then it starts at the first step again */ }
}

export function EasyConnect({ platforms, data, signedIn, refused, busy, onSignIn, onOwnApp, onSaved, onClose }: {
  /** One, or several to do in turn. */
  platforms: EasyPlatform[]; data: ConnectionsResponse;
  /** Platforms whose sign-in window has just come back with success. */
  signedIn: string[];
  /** Why the last sign-in window came back without success. */
  refused: string | null; busy: boolean;
  onSignIn: (platform: EasyPlatform, popup: Window | null) => void; onOwnApp: (platform: EasyPlatform) => void;
  onSaved: () => void; onClose: () => void;
}) {
  const { me } = useAuth();
  const [turn, setTurn] = useState(0);
  const [done, setDone] = useState<Record<string, string>>({});
  const [since] = useState(() => Date.now() / 1000);
  const platform = platforms[turn];
  // The set-up counts as it was when this platform's turn began: saving the app must not jump to another list.
  const [list, setList] = useState(() => steps(platform, data));
  const [at, setAt] = useState(() => kept(platform, list.length - 1));
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [key, setKey] = useState("");
  const [app, setApp] = useState({ id: "", secret: "" });
  const name = platformName(platform);
  const Icon = ICON[platform];
  const finished = done[platform] ?? (signedIn.includes(platform) ? data.accounts.find((a) => a.platform === platform && a.status === "connected")?.display_name || name : undefined);
  const step = list[Math.min(at, list.length - 1)];
  const next = platforms[turn + 1];

  useEffect(() => { if (finished !== undefined) keep(platform, 0); }, [finished, platform]);

  function go(n: number) {
    setAt(n);
    keep(platform, n);
    setProblem(null);
  }

  function turnTo(n: number) {
    const list = steps(platforms[n], data);
    setTurn(n);
    setList(list);
    setAt(kept(platforms[n], list.length - 1));
    setProblem(null);
    setKey("");
    setApp({ id: "", secret: "" });
  }

  async function run(work: () => Promise<void>, popup?: Window | null) {
    setSaving(true);
    setProblem(null);
    try {
      await work();
    } catch (err) {
      popup?.close();
      setProblem(err instanceof Error ? err.message : "That didn't work. Try again.");
    } finally {
      setSaving(false);
    }
  }
  /** Opened inside the click, so that pop-up blockers allow it. */
  const popUp = () => window.open("about:blank", "clipforge-signin", "popup,width=520,height=720");

  const useKey = () => run(async () => {
    const res = await api<{ accounts: SocialAccount[] }>(`/connections/${platform}/key`, { body: { key } });
    setKey("");
    setDone((d) => ({ ...d, [platform]: res.accounts.map((a) => a.display_name).join(", ") }));
    onSaved();
  });
  const useFile = (body: { text?: string; found?: string }) => {
    const popup = popUp();
    return run(async () => { await api("/connections/apps/google/file", { body }); onSignIn(platform, popup); }, popup);
  };
  const useApp = () => {
    const popup = popUp();
    return run(async () => {
      await api("/connections/apps/tiktok", { method: "PUT", body: { client_id: app.id.trim(), client_secret: app.secret.trim(), relay_url: null, desktop: here() } });
      onSignIn(platform, popup);
    }, popup);
  };

  if (finished !== undefined) {
    return (
      <Modal open onClose={onClose} title={`${name} is connected`}
        footer={<>{next && <Button variant="ghost" onClick={onClose}>Stop here</Button>}
          <Button icon={next ? <ArrowRight className="size-4" /> : undefined} onClick={() => (next ? turnTo(turn + 1) : onClose())}>{next ? `Next: ${platformName(next)}` : "Done"}</Button></>}>
        <div className="space-y-4" data-connected={platform}>
          <div className="flex items-center gap-3">
            <CheckCircle2 className="size-9 shrink-0 text-success" />
            <p className="min-w-0 break-words text-[15px] font-semibold">{finished}</p>
          </div>
          {platform === "facebook" && list.length > 1 && (
            <div className="space-y-3 rounded-2xl border border-warning/40 p-4 text-[14px]">
              <p><b>One last thing, or only you see your posts.</b> <span className="text-muted">Facebook hides what an app posts until the app is switched to Live. It is free. Where it asks for a Privacy Policy URL, use this one.</span></p>
              <CopyLine value={`${RELAY_SITE}privacy.html`} />
              <Press items={["App settings", "Basic", "Save changes", "Publish (or the switch “Live” at the top)"]} />
              <LinkButton external variant="secondary" href={MY_APPS} icon={<ExternalLink className="size-4" />}>Open your app</LinkButton>
              <p className="text-[13px] text-muted">Then post one Short and look at the Page from another account, to be sure others see it.</p>
            </div>
          )}
          {platform === "instagram" && list.length > 1 && <p className="text-[13px] text-muted">CLIPFORGE renews the key by itself. Leave it on for a moment at least once every few weeks.</p>}
          {platform === "tiktok" && <p className="text-[13px] text-muted">Your videos arrive in your TikTok inbox: open the message and tap Post. That is TikTok&apos;s rule for every app it hasn&apos;t reviewed.</p>}
        </div>
      </Modal>
    );
  }

  return (
    <Modal open onClose={onClose} title={platforms.length > 1 ? `Connect ${name} (${turn + 1} of ${platforms.length})` : `Connect ${name}`}
      footer={<>
        {at > 0 ? <Button variant="ghost" onClick={() => go(at - 1)}>Back</Button> : next && <Button variant="ghost" onClick={() => turnTo(turn + 1)}>Skip {name}</Button>}
        {step.next && <Button onClick={() => go(at + 1)}>{step.next}</Button>}
        {step.form === "key" && <Button loading={saving} disabled={!key.trim()} onClick={() => void useKey()}>Connect</Button>}
        {step.form === "app" && <Button loading={saving || busy} disabled={!app.id.trim() || !app.secret.trim()} onClick={() => void useApp()}>Connect</Button>}
        {step.form === "sign-in" && <Button loading={busy} onClick={() => onSignIn(platform, popUp())}>Sign in</Button>}
      </>}>
      <div className="space-y-5" data-step={`${platform}-${at + 1}`}>
        {list.length > 1 && (
          <div className="flex items-center gap-3">
            <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-surface-2"><Icon className="size-5" /></span>
            <div className="min-w-0 flex-1">
              <p className="text-[12px] text-muted">Step {at + 1} of {list.length}. Free.</p>
              <div aria-hidden className="mt-1.5 flex gap-1">{list.map((_, i) => <span key={i} className={clsx("h-1.5 flex-1 rounded-full", i <= at ? "bg-primary" : "bg-surface-2")} />)}</div>
            </div>
          </div>
        )}
        <div>
          <h4 className="text-[18px] font-semibold tracking-tight">{step.title}</h4>
          {step.say && <p className="mt-1.5 max-w-[58ch] text-[14px] text-muted">{step.say}</p>}
        </div>
        {step.open && <LinkButton external variant={step.next === "I have a Page" ? "secondary" : "primary"} href={step.open.href} icon={<ExternalLink className="size-4" />}>{step.open.label}</LinkButton>}
        {step.press && <Press items={step.press} />}
        {step.copy?.map((c) => <div key={c.label} className="space-y-1"><p className="text-[13px] font-medium">{c.label}</p><CopyLine value={c.value} /></div>)}
        {step.form === "file" && <GoogleFile local={Boolean(me?.local)} since={since} busy={saving || busy} onUse={(body) => void useFile(body)} />}
        {step.form === "key" && (
          <Field label={`${platform === "instagram" ? "Instagram" : "Facebook"} key`}>
            <Textarea value={key} rows={4} autoFocus spellCheck={false} autoComplete="off" className="font-mono text-[12px]"
              onChange={(e) => { setKey(e.target.value); setProblem(null); }} placeholder={platform === "instagram" ? "IGAA…" : "EAAG…"} />
          </Field>
        )}
        {step.form === "app" && (
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Client key"><Input value={app.id} spellCheck={false} autoComplete="off" onChange={(e) => setApp({ ...app, id: e.target.value })} /></Field>
            <Field label="Client secret"><Input value={app.secret} type="password" autoComplete="off" onChange={(e) => setApp({ ...app, secret: e.target.value })} /></Field>
          </div>
        )}
        {(problem || (refused && step.form)) && (
          <p role="alert" className="rounded-xl bg-danger-soft p-3 text-[13px] text-danger">
            {problem ?? (/^(access_denied|cancelled)$/.test(refused!) ? "The sign-in was cancelled. Press the button again when you are ready." : refused)}
            {!problem && platform === "youtube" && data.apps.google.enable_url && /switched off/.test(refused!) && <> <a href={data.apps.google.enable_url} target="_blank" rel="noreferrer" className="font-semibold underline">Open Google&apos;s page and press Enable</a></>}
          </p>
        )}
        {step.form && step.form !== "sign-in" && <p className="text-[12px] text-muted">Kept encrypted on this computer. CLIPFORGE never sees your password.</p>}
        {step.other && <details className="text-[13px]"><summary className="cursor-pointer font-medium text-primary">{step.other.q}</summary><p className="mt-1.5 text-muted">{step.other.a}</p></details>}
        {list.length > 1 && (
          <button type="button" className="text-[12px] text-muted underline-offset-2 hover:text-text hover:underline" onClick={() => onOwnApp(platform)}>
            {platform === "youtube" ? "Several channels, Google Drive or a server? Use the longer way" : "I already have an app with a sign-in: use the longer way"}
          </button>
        )}
      </div>
    </Modal>
  );
}

/** The top of Settings, Accounts: what isn't connected yet, and one button that goes through it. */
export function EasyStart({ data, onStart }: { data: ConnectionsResponse; onStart: (platforms: EasyPlatform[]) => void }) {
  const missing = EASY.filter((p) => !data.accounts.some((a) => a.platform === p && a.status === "connected"));
  if (!missing.length) return null;
  return (
    <Row className="space-y-4">
      <div>
        <p className="text-[16px] font-semibold">{missing.length === EASY.length ? "Connect your accounts, free" : "Connect the rest, free"}</p>
        <p className="mt-1 max-w-[62ch] text-[13px] text-muted">No paid service in between: your Shorts go straight from this computer to your account. You do it once, and every step has a button to the right page.</p>
      </div>
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {missing.map((p) => {
          const Icon = ICON[p];
          const n = steps(p, data).length;
          return (
            <button key={p} type="button" onClick={() => onStart([p])} data-easy={p}
              className="flex min-h-16 items-center gap-3 rounded-2xl border border-border bg-surface px-3.5 py-3 text-left transition-colors hover:border-primary hover:bg-primary-soft">
              <Icon className="size-6 shrink-0" />
              <span className="min-w-0"><span className="block text-[14px] font-semibold">{platformName(p)}</span><span className="block text-[12px] text-muted">{n === 1 ? "one click" : `${n} small steps`}</span></span>
            </button>
          );
        })}
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
        {missing.length > 1 && <Button onClick={() => onStart(missing)}>Connect all, one after the other</Button>}
        <p className="flex items-center gap-1.5 text-[13px] text-muted"><Hand className="size-4 shrink-0" /> Without any set-up: open a finished Short and press Post it myself.</p>
      </div>
    </Row>
  );
}
