"use client";

import { Link2, X } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useToast } from "@/components/toast";
import { Toggle } from "@/components/ui";
import { useJobBatches } from "@/lib/jobStream";
import type { JobSummary } from "@/lib/types";

/**
 * Two helpers that belong to this browser on this PC, each behind its own switch (Settings → Advanced
 * → On this computer), both off until the owner turns them on:
 *
 * - **Tell me when work finishes**: a Windows notification (the browser's own) when a video's Shorts
 *   are ready or it fails, while CLIPFORGE is in the background. In front, a toast says it instead.
 * - **Clip this?**: when CLIPFORGE comes back into view with a video link on the clipboard, a button
 *   offers to make Shorts from it. The clipboard is read only after the browser allowed it, only here,
 *   and only matched against video addresses; nothing is kept or sent unless the button is pressed.
 */
type Pref = "notify" | "clipboard";
const KEYS: Record<Pref, string> = { notify: "cf-notify", clipboard: "cf-clip-chip" };
const CHANGED = "cf:prefs";

function readPref(pref: Pref): boolean {
  try {
    return localStorage.getItem(KEYS[pref]) === "on";
  } catch {
    return false;
  }
}

export function setPref(pref: Pref, on: boolean) {
  try {
    localStorage.setItem(KEYS[pref], on ? "on" : "off");
  } catch {
    /* storage may be unavailable */
  }
  window.dispatchEvent(new Event(CHANGED));
}

export function usePref(pref: Pref): boolean {
  return useSyncExternalStore(
    (notify) => {
      window.addEventListener(CHANGED, notify);
      window.addEventListener("storage", notify);
      return () => {
        window.removeEventListener(CHANGED, notify);
        window.removeEventListener("storage", notify);
      };
    },
    () => readPref(pref),
    () => false,
  );
}

// --------------------------------------------------------------------------- finished work
const RUNNING = new Set(["queued", "running", "paused"]);
/** Work worth telling: a video made into Shorts, a live stream clipped, a model or the downloader updated. */
const TOLD = new Set(["workflow.video", "live.process", "ai.pull_model", "tools.update_downloader"]);

function outcome(job: JobSummary): "ready" | "review" | "failed" | null {
  if (job.status === "completed") return "ready";
  if (job.status === "failed") return "failed";
  if (job.status === "waiting" && job.waiting?.type === "approval") return "review";
  return null;
}

function busy(job: JobSummary): boolean {
  return RUNNING.has(job.status) || (job.status === "waiting" && job.waiting?.type !== "approval");
}

function words(job: JobSummary, result: "ready" | "review" | "failed"): { title: string; body: string } {
  const name = job.title || "Your video";
  if (job.type === "ai.pull_model") {
    return result === "failed" ? { title: "The AI model didn't download", body: job.error?.message ?? "Open CLIPFORGE to see why." }
      : { title: "The AI model is ready", body: "Brain Chat can use it now." };
  }
  if (job.type === "tools.update_downloader") {
    return result === "failed" ? { title: "The downloader wasn't updated", body: job.error?.message ?? "Open CLIPFORGE to see why." }
      : { title: "The downloader is up to date", body: job.label };
  }
  if (result === "failed") return { title: "A video couldn't be finished", body: `${name}: ${job.error?.message ?? "open CLIPFORGE to see why."}` };
  if (result === "review") return { title: "Your Shorts are ready to review", body: `${name}: approve them to post.` };
  return { title: "Your Shorts are ready", body: name };
}

/** Watches the tab's job stream and tells the owner when a piece of work they started is done. */
export function FinishNotifier() {
  const on = usePref("notify");
  const toast = useToast();
  const router = useRouter();
  const pathname = usePathname();
  const seen = useRef(new Map<string, boolean>());
  const where = useRef(pathname);
  where.current = pathname;

  const tell = useCallback((job: JobSummary, result: "ready" | "review" | "failed") => {
    const href = job.project_id ? `/videos/${job.project_id}` : job.type === "tools.update_downloader" ? "/settings#sources" : "/";
    const { title, body } = words(job, result);
    const inFront = document.visibilityState === "visible" && document.hasFocus();
    if (!inFront && typeof Notification !== "undefined" && Notification.permission === "granted") {
      // One notification per job, also with CLIPFORGE open in several tabs (the same tag replaces it).
      const note = new Notification(title, { body, tag: `clipforge-${job.id}`, icon: "/icon.svg" });
      note.onclick = () => {
        window.focus();
        router.push(href);
        note.close();
      };
      return;
    }
    if (inFront && where.current !== href && where.current !== "/") { // Brain Chat shows it in its job card
      toast(result === "failed" ? "error" : "success", `${title}: ${body}`, { action: { label: "Open", href } });
    }
  }, [router, toast]);

  useJobBatches((jobs) => {
    for (const job of jobs) {
      if (job.parent_id || !TOLD.has(job.type)) continue;
      const was = seen.current.get(job.id);
      const now = busy(job);
      seen.current.set(job.id, now);
      const result = outcome(job);
      if (was && !now && result) tell(job, result); // seen working, now done: once
    }
    if (seen.current.size > 300) seen.current = new Map([...seen.current].slice(-150));
  }, on);
  return null;
}

/** Asks the browser for permission (from the switch, which counts as the person asking). */
export async function allowNotifications(): Promise<"granted" | "denied" | "unsupported"> {
  if (typeof Notification === "undefined") return "unsupported";
  if (Notification.permission === "granted") return "granted";
  const answer = await Notification.requestPermission();
  return answer === "granted" ? "granted" : "denied";
}

// --------------------------------------------------------------------------- Clip this?
const VIDEO_LINK = /^https?:\/\/(?:www\.|m\.|vm\.)?(?:youtube\.com\/(?:watch\?|shorts\/|live\/)|youtu\.be\/|instagram\.com\/(?:reel|reels|p|tv)\/|tiktok\.com\/|facebook\.com\/(?:.+\/videos\/|watch|reel)|fb\.watch\/|twitch\.tv\/(?:videos\/|.+\/clip\/)|clips\.twitch\.tv\/|vimeo\.com\/\d|(?:x|twitter)\.com\/.+\/status\/|reddit\.com\/r\/.+\/comments\/|dailymotion\.com\/video\/|pinterest\.com\/pin\/)\S*$/i;

export function isVideoLink(text: string): boolean {
  const value = text.trim();
  return value.length < 400 && !/\s/.test(value) && VIDEO_LINK.test(value);
}

async function clipboardAllowed(): Promise<boolean> {
  try {
    const state = await navigator.permissions.query({ name: "clipboard-read" as PermissionName });
    return state.state === "granted";
  } catch {
    return false; // this browser can't say: never ask by itself
  }
}

/** Reads the clipboard once (the switch asks the browser's permission this way). */
export async function askClipboard(): Promise<boolean> {
  try {
    await navigator.clipboard.readText();
    return true;
  } catch {
    return false;
  }
}

function fingerprint(text: string): string {
  let hash = 0;
  for (let i = 0; i < text.length; i += 1) hash = (hash * 31 + text.charCodeAt(i)) | 0;
  return String(hash);
}

export function ClipboardChip() {
  const on = usePref("clipboard");
  const router = useRouter();
  const pathname = usePathname();
  const [link, setLink] = useState<string | null>(null);

  const look = useCallback(async () => {
    if (!on || document.visibilityState !== "visible" || !document.hasFocus() || !navigator.clipboard?.readText) return;
    if (!(await clipboardAllowed())) return;
    let text = "";
    try {
      text = (await navigator.clipboard.readText()).trim();
    } catch {
      return;
    }
    if (!isVideoLink(text)) return;
    const mark = fingerprint(text);
    try {
      if (sessionStorage.getItem("cf-clip-offered") === mark) return; // offered once: not again for the same link
      sessionStorage.setItem("cf-clip-offered", mark);
    } catch {
      /* storage may be unavailable */
    }
    setLink(text);
  }, [on]);

  useEffect(() => {
    if (!on) {
      setLink(null);
      return;
    }
    void look();
    const onFocus = () => void look();
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, [on, look]);

  useEffect(() => {
    if (!link) return;
    const timer = setTimeout(() => setLink(null), 20_000);
    return () => clearTimeout(timer);
  }, [link]);

  if (!link) return null;
  const shown = link.replace(/^https?:\/\/(www\.)?/, "");
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-4 z-[55] flex justify-center px-3">
    <div role="status" className="animate-fade-up pointer-events-auto flex w-full max-w-[520px] items-center gap-3 rounded-2xl border border-border bg-surface/95 py-2.5 pl-3.5 pr-2 text-sm shadow-pop backdrop-blur">
      <span className="flex size-8 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary"><Link2 className="size-4" aria-hidden /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-[13px] font-semibold text-text">Clip this?</span>
        <span className="block truncate text-[12px] text-muted">{shown}</span>
      </span>
      <button onClick={() => {
        setLink(null);
        router.push(`/?say=${encodeURIComponent(`Create the best Shorts from this video: ${link}`)}&send=1`);
      }} className="press h-8 shrink-0 rounded-lg bg-brand px-3 text-[13px] font-semibold text-white shadow-glow hover:brightness-110">
        Make Shorts
      </button>
      <button onClick={() => setLink(null)} aria-label="Not now" className="rounded-md p-1.5 text-faint transition-colors hover:bg-surface-2 hover:text-text">
        <X className="size-4" />
      </button>
      {pathname === "/" && <span className="sr-only">The link goes to Brain Chat.</span>}
    </div>
    </div>
  );
}

// --------------------------------------------------------------------------- the switches
/** Whether this browser lets a page read the clipboard once allowed (Edge and Chrome; not Firefox). */
function useClipboardSupport(): boolean | null {
  const [ok, setOk] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    const asked = typeof navigator.clipboard?.readText === "function" && typeof navigator.permissions?.query === "function"
      ? navigator.permissions.query({ name: "clipboard-read" as PermissionName })
      : Promise.reject(new Error("no clipboard"));
    asked.then(() => alive && setOk(true), () => alive && setOk(false));
    return () => {
      alive = false;
    };
  }, []);
  return ok;
}

export function ThisComputerRows() {
  const toast = useToast();
  const notify = usePref("notify");
  const clipboard = usePref("clipboard");
  const clipboardOk = useClipboardSupport();
  const supported = typeof window !== "undefined";
  return (
    <div className="space-y-1 p-4">
      <p className="text-[13px] font-semibold text-text">On this computer</p>
      <p className="text-[12px] text-muted">Kept in this browser only; nothing here is sent anywhere.</p>
      <Toggle label="Tell me when work finishes" checked={notify} disabled={!supported}
        description="A Windows notification when a video's Shorts are ready to review, or something fails, while CLIPFORGE is in the background."
        onChange={async (value) => {
          if (!value) return setPref("notify", false);
          const answer = await allowNotifications();
          if (answer === "granted") {
            setPref("notify", true);
            toast("success", "You'll get a notification when work finishes.", { undo: () => setPref("notify", false) });
          } else {
            toast("error", answer === "unsupported" ? "This browser can't show notifications." : "Notifications are blocked for CLIPFORGE.", {
              help: { steps: "Click the lock icon left of the address, set Notifications to Allow, then turn this on again." },
            });
          }
        }} />
      <Toggle label="Offer to clip a video link I copy" checked={clipboard && clipboardOk !== false} disabled={!supported || clipboardOk === false}
        description={clipboardOk === false ? "This browser doesn't let web pages read the clipboard. Microsoft Edge and Google Chrome do."
          : "Come back to CLIPFORGE with a YouTube, TikTok or Instagram link copied and a “Clip this?” button appears. The link is only checked in this window; nothing is sent unless you press it."}
        onChange={async (value) => {
          if (!value) return setPref("clipboard", false);
          if (await askClipboard()) {
            setPref("clipboard", true);
            toast("success", "Copy a video link, come back here, and CLIPFORGE offers to clip it.", { undo: () => setPref("clipboard", false) });
          } else {
            toast("error", "The browser didn't allow reading the clipboard.", {
              help: { steps: "Click the lock icon left of the address, set Clipboard to Allow, then turn this on again." },
            });
          }
        }} />
    </div>
  );
}
