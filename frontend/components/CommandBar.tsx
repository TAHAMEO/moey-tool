"use client";

import clsx from "clsx";
import {
  ArrowRight, Clapperboard, CornerDownLeft, Download, Flag, Link2, MessageSquare, Moon, OctagonPause, OctagonX, Pause, Play,
  RefreshCw, Search, Settings, Sun, Wrench, type LucideIcon,
} from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { stopAll } from "@/components/jobs/jobControl";
import { useToast } from "@/components/toast";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { NAV, SETTINGS_SECTIONS } from "@/lib/nav";
import type { ProjectSummary } from "@/lib/types";

/**
 * The Ctrl+K command bar (0.8): go to any page, Settings section or recent video, or do something
 * (make Shorts from a link, pause or stop work, switch dark mode, check for updates) by typing a few
 * letters. Anything that stops work asks first, inside the bar.
 */
type Command = {
  id: string;
  group: "Do" | "Go to" | "Settings" | "Videos" | "Ask or search";
  label: string;
  hint?: string;
  keywords?: string;
  icon: LucideIcon;
  run: () => unknown;
  /** Asks before it runs (stopping work). */
  confirm?: { title: string; detail: string; label: string };
  /** Always listed first while it matches (a link that was typed). */
  pinned?: boolean;
};

const OPEN_EVENT = "cf:command-bar";
// "Ask or search" (what was typed, to Brain Chat or the Settings search) comes last, so Enter opens a page,
// setting or video that matches; with nothing else matching, Enter asks Brain Chat.
const GROUPS: Command["group"][] = ["Do", "Go to", "Settings", "Videos", "Ask or search"];
const LINK = /^(https?:\/\/)?(www\.|m\.)?(youtube\.com|youtu\.be|instagram\.com|tiktok\.com|vm\.tiktok\.com|facebook\.com|fb\.watch|twitch\.tv|vimeo\.com|x\.com|twitter\.com|reddit\.com|dailymotion\.com|pinterest\.com|drive\.google\.com)\/\S+$/i;

/** Opens the command bar (the sidebar's search field). */
export function openCommandBar() {
  window.dispatchEvent(new Event(OPEN_EVENT));
}

/** Words of the query that all have to be found; earlier and word-start matches rank higher. */
function score(text: string, words: string[]): number {
  let total = 0;
  for (const word of words) {
    const at = text.indexOf(word);
    if (at < 0) return -1;
    total += at === 0 ? 4 : text[at - 1] === " " ? 2 : 1;
  }
  return total;
}

type Snapshot = { projects: ProjectSummary[]; control: { paused: boolean; emergency_stop: boolean } | null; at: number };
let snapshot: Snapshot | null = null;

export function CommandBar() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((value) => !value);
      }
    };
    const onOpen = () => setOpen(true);
    window.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_EVENT, onOpen);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener(OPEN_EVENT, onOpen);
    };
  }, []);
  const pathname = usePathname();
  useEffect(() => setOpen(false), [pathname]);
  if (!open || typeof document === "undefined") return null;
  return createPortal(<Palette onClose={() => setOpen(false)} />, document.body);
}

function Palette({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const toast = useToast();
  const { can } = useAuth();
  const admin = can("admin");
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const [asking, setAsking] = useState<Command | null>(null);
  const [busy, setBusy] = useState(false);
  const [data, setData] = useState<Snapshot | null>(snapshot);
  const [dark, setDark] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const restoreFocus = useRef<Element | null>(null);

  useEffect(() => {
    restoreFocus.current = document.activeElement;
    setDark(document.documentElement.dataset.theme === "dark"
      || (!document.documentElement.dataset.theme && window.matchMedia("(prefers-color-scheme: dark)").matches));
    input.current?.focus();
    // Recent videos and the pause state: asked once a minute at most, never before the bar is open.
    if (!snapshot || Date.now() - snapshot.at > 60_000) {
      Promise.allSettled([
        api<ProjectSummary[]>("/projects?limit=30"),
        api<{ control: Snapshot["control"] }>("/settings"),
      ]).then(([projects, settings]) => {
        snapshot = {
          projects: projects.status === "fulfilled" ? projects.value : snapshot?.projects ?? [],
          control: settings.status === "fulfilled" ? settings.value.control : snapshot?.control ?? null,
          at: Date.now(),
        };
        setData(snapshot);
      });
    }
    return () => {
      const back = restoreFocus.current;
      if (back instanceof HTMLElement) back.focus();
    };
  }, []);

  const go = useCallback((href: string) => {
    onClose();
    router.push(href);
  }, [onClose, router]);

  const commands = useMemo<Command[]>(() => {
    const text = query.trim();
    const out: Command[] = [];
    if (LINK.test(text)) {
      const url = /^https?:\/\//i.test(text) ? text : `https://${text}`;
      out.push({
        id: "link", group: "Do", label: "Make Shorts from this link", hint: url.replace(/^https?:\/\//, "").slice(0, 42),
        icon: Link2, pinned: true,
        run: () => go(`/?say=${encodeURIComponent(`Create the best Shorts from this video: ${url}`)}&send=1`),
      });
    }
    out.push(
      { id: "new", group: "Do", label: "Make Shorts from a link or file", keywords: "new video create clip upload paste",
        icon: Clapperboard, run: () => go("/?focus=1") },
      { id: "theme", group: "Do", label: dark ? "Switch to light mode" : "Switch to dark mode", keywords: "theme dark light night",
        icon: dark ? Sun : Moon, run: () => {
          const next = dark ? "light" : "dark";
          document.documentElement.dataset.theme = next;
          try {
            localStorage.setItem("cf-theme", next);
          } catch {
            /* storage may be unavailable */
          }
          window.dispatchEvent(new Event("cf:theme"));
          onClose();
        } },
      { id: "stop", group: "Do", label: "Stop all running work…", keywords: "cancel stop jobs halt", icon: OctagonX,
        confirm: { title: "Stop all running work?", detail: "Downloads and edits stop now; finished clips are kept.", label: "Stop all" },
        run: async () => {
          const { stopped } = await stopAll();
          toast("info", stopped ? `Stopped ${stopped} job${stopped === 1 ? "" : "s"}.` : "Nothing was running.");
        } },
      { id: "report", group: "Do", label: "Download an error report", keywords: "bug log problem support diagnostics",
        icon: Download, run: () => {
          onClose();
          window.location.href = "/api/diagnostics/report";
        } },
      { id: "guide", group: "Go to", label: "Get started", keywords: "guide steps first", icon: Flag, run: () => go("/start") },
    );
    if (admin) {
      const control = data?.control;
      if (control?.paused) {
        out.push({ id: "resume", group: "Do", label: "Resume automation", keywords: "unpause start work", icon: Play,
          run: async () => {
            await api("/control/resume", { method: "POST" });
            snapshot = null;
            toast("success", "Automation resumed.", { undo: () => api("/control/pause", { method: "POST" }) });
          } });
      } else {
        out.push({ id: "pause", group: "Do", label: "Pause automation", keywords: "hold new jobs wait", icon: Pause,
          run: async () => {
            await api("/control/pause", { method: "POST" });
            snapshot = null;
            toast("success", "Paused: new jobs wait until you resume.", { undo: () => api("/control/resume", { method: "POST" }) });
          } });
      }
      if (control?.emergency_stop) {
        out.push({ id: "clear", group: "Do", label: "Turn off emergency stop", keywords: "resume clear", icon: Play,
          run: async () => {
            await api("/control/clear_emergency", { method: "POST" });
            snapshot = null;
            toast("success", "Emergency stop is off.");
          } });
      } else {
        out.push({ id: "emergency", group: "Do", label: "Emergency stop…", keywords: "panic halt everything publishing", icon: OctagonPause,
          confirm: { title: "Turn on the emergency stop?", label: "Emergency stop",
            detail: "Every job stops, scheduled posts are cancelled and no publishing or outside AI runs until you turn it off." },
          run: async () => {
            const result = await api<{ cancelled_jobs?: number }>("/control/emergency_stop", { method: "POST" });
            snapshot = null;
            toast("info", `Emergency stop on. ${result.cancelled_jobs ?? 0} job(s) cancelled.`);
          } });
      }
      out.push(
        { id: "updates", group: "Do", label: "Check for a new version", keywords: "update upgrade version release", icon: RefreshCw,
          run: async () => {
            const found = await api<{ app: { current: string; latest: string | null; newer: boolean; error: string | null } }>(
              "/updates/check", { method: "POST" });
            if (found.app.newer) toast("info", `CLIPFORGE ${found.app.latest} is out.`, { action: { label: "See it", href: "/settings#advanced" } });
            else if (found.app.error) toast("error", `Couldn't check: ${found.app.error}`);
            else toast("success", `You have the newest CLIPFORGE (${found.app.current}).`);
          } },
        { id: "downloader", group: "Do", label: "Update the downloader (yt-dlp)", keywords: "yt-dlp youtube download fix update",
          icon: Wrench, run: async () => {
            await api("/updates/downloader", { method: "POST" });
            toast("info", "Updating the downloader. It takes a few seconds.", { action: { label: "Follow it", href: "/settings#sources" } });
          } },
      );
    }
    for (const page of NAV) {
      out.push({ id: `page:${page.href}`, group: "Go to", label: page.label, keywords: page.keywords, icon: page.icon,
        run: () => go(page.href) });
    }
    for (const section of SETTINGS_SECTIONS) {
      out.push({ id: `settings:${section.id}`, group: "Settings", label: section.label, hint: "Settings", keywords: `settings ${section.keywords}`,
        icon: Settings, run: () => go(`/settings#${section.id}`) });
    }
    if (text && !LINK.test(text)) {
      out.push({ id: "ask", group: "Ask or search", label: `Ask Brain Chat: “${text}”`, icon: MessageSquare,
        keywords: text.toLowerCase(), run: () => go(`/?say=${encodeURIComponent(text)}`) });
      out.push({ id: "settings-search", group: "Ask or search", label: `Search Settings for “${text}”`, icon: Search,
        keywords: text.toLowerCase(), run: () => go(`/settings?q=${encodeURIComponent(text)}`) });
    }
    for (const project of data?.projects ?? []) {
      out.push({ id: `video:${project.id}`, group: "Videos", label: project.title || "Untitled video", hint: project.status_label,
        keywords: `video ${project.source?.platform ?? ""}`, icon: Clapperboard, run: () => go(`/videos/${project.id}`) });
    }
    return out;
  }, [query, dark, admin, data, go, onClose, toast]);

  const shown = useMemo(() => {
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) {
      // Nothing typed: what people use most, then the pages.
      const first = ["new", "pause", "resume", "clear", "stop"];
      return commands.filter((c) => first.includes(c.id) || c.group === "Go to").slice(0, 16);
    }
    const always = new Set(["ask", "settings-search", "link"]);
    const ranked = commands
      .map((c) => ({ c, s: always.has(c.id) ? 0 : score(`${c.label} ${c.keywords ?? ""} ${c.group}`.toLowerCase(), words) }))
      .filter(({ s }) => s >= 0)
      .sort((a, b) => Number(Boolean(b.c.pinned)) - Number(Boolean(a.c.pinned)) || b.s - a.s);
    const perGroup = new Map<string, number>();
    return ranked.map(({ c }) => c).filter((c) => {
      const n = (perGroup.get(c.group) ?? 0) + 1;
      perGroup.set(c.group, n);
      return n <= (c.group === "Videos" ? 6 : 8);
    });
  }, [commands, query]);

  // Listed by group, in group order; the keyboard moves through them in that order.
  const ordered = useMemo(() => GROUPS.flatMap((g) => shown.filter((c) => c.group === g))
    .sort((a, b) => Number(Boolean(b.pinned)) - Number(Boolean(a.pinned))), [shown]);
  useEffect(() => setIndex(0), [query]);
  useEffect(() => {
    list.current?.querySelector(`[data-index="${index}"]`)?.scrollIntoView({ block: "nearest" });
  }, [index]);

  async function choose(command: Command | undefined, confirmed = false) {
    if (!command || busy) return;
    if (command.confirm && !confirmed) {
      setAsking(command);
      return;
    }
    setBusy(true);
    try {
      await command.run();
      onClose();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  }

  function onKey(event: React.KeyboardEvent) {
    if (event.key === "Escape") {
      event.preventDefault();
      if (asking) setAsking(null);
      else onClose();
      return;
    }
    if (asking) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setIndex((i) => (ordered.length ? (i + 1) % ordered.length : 0));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setIndex((i) => (ordered.length ? (i - 1 + ordered.length) % ordered.length : 0));
    } else if (event.key === "Enter") {
      event.preventDefault();
      void choose(ordered[index]);
    }
  }

  return (
    // Dimmed behind and solid, not glass: a blur is drawn again on every key, which on a PC without graphics
    // acceleration made each key take 135 ms instead of 33 ms (docs/TEST_RESULTS.md, 0.8.0 part L).
    <div className="animate-dim fixed inset-0 z-[70] flex items-start justify-center bg-[#07070e]/45 px-3 pt-[10vh]" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Command bar" onKeyDown={onKey} onMouseDown={(e) => e.stopPropagation()}
        className="animate-sheet w-full max-w-[620px] overflow-hidden rounded-2xl border border-border bg-surface shadow-pop">
        {asking ? (
          <div className="p-5">
            <p className="text-[15px] font-semibold text-text">{asking.confirm?.title}</p>
            <p className="mt-1 text-[13px] text-muted">{asking.confirm?.detail}</p>
            <div className="mt-4 flex justify-end gap-2">
              <button onClick={() => setAsking(null)} className="h-9 rounded-xl border border-border bg-surface px-3.5 text-[13px] font-medium text-text hover:bg-surface-2">
                Keep going
              </button>
              <button autoFocus onClick={() => choose(asking, true)} disabled={busy}
                className="h-9 rounded-xl bg-danger px-3.5 text-[13px] font-semibold text-white hover:brightness-110 disabled:opacity-60">
                {asking.confirm?.label}
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className="flex items-center gap-2.5 border-b border-border px-4">
              <Search className="size-4 shrink-0 text-muted" aria-hidden />
              <input ref={input} value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Type a page, a setting, a video or paste a link…"
                role="combobox" aria-expanded="true" aria-controls="command-list" aria-autocomplete="list"
                aria-activedescendant={ordered[index] ? `command-${ordered[index].id}` : undefined} aria-label="Search or run a command"
                className="h-13 min-w-0 flex-1 bg-transparent py-4 text-[15px] text-text outline-none placeholder:text-faint" />
              <kbd className="shrink-0 rounded-md border border-border px-1.5 py-0.5 text-[11px] text-faint">Esc</kbd>
            </div>
            <ul ref={list} id="command-list" role="listbox" aria-label="Commands" className="max-h-[56vh] overflow-y-auto p-2">
              {!ordered.length && <li className="px-3 py-6 text-center text-[13px] text-muted">Nothing matches. Try other words, or paste a video link.</li>}
              {GROUPS.map((group) => {
                const items = ordered.filter((c) => c.group === group);
                if (!items.length) return null;
                return (
                  <li key={group} role="presentation" className="mb-1">
                    <p className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-faint">{group}</p>
                    <ul role="presentation">
                      {items.map((command) => {
                        const at = ordered.indexOf(command);
                        const Icon = command.icon;
                        return (
                          <li key={command.id} id={`command-${command.id}`} role="option" aria-selected={at === index} data-index={at}
                            onMouseMove={() => setIndex(at)} onClick={() => choose(command)}
                            className={clsx("flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2 text-[13.5px]",
                              at === index ? "bg-primary-soft text-text" : "text-text/90")}>
                            <Icon className={clsx("size-4 shrink-0", at === index ? "text-primary" : "text-muted")} aria-hidden />
                            <span className="min-w-0 flex-1 truncate">{command.label}</span>
                            {command.hint && <span className="max-w-[40%] shrink-0 truncate text-[12px] text-faint">{command.hint}</span>}
                            {at === index && (command.group === "Do"
                              ? <CornerDownLeft className="size-3.5 shrink-0 text-faint" aria-hidden />
                              : <ArrowRight className="size-3.5 shrink-0 text-faint" aria-hidden />)}
                          </li>
                        );
                      })}
                    </ul>
                  </li>
                );
              })}
            </ul>
            <p className="border-t border-border px-4 py-2 text-[11px] text-faint">
              ↑ ↓ to move · Enter to run · Ctrl K opens this anywhere
            </p>
          </>
        )}
      </div>
    </div>
  );
}
