"use client";

import clsx from "clsx";
import { BarChart3, Bot, Brain, CalendarClock, Clapperboard, Flag, GraduationCap, Info, ListChecks, LogOut, Menu, Moon, OctagonPause, Rocket, Settings, Sun, Wand2, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { BrandMark } from "@/components/brand";
import { useGuide } from "@/components/GettingStarted";
import { browserZone } from "@/components/schedule";
import { ErrorState, ProgressBar, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";

const NAV = [
  { href: "/", label: "Brain Chat", icon: Brain },
  { href: "/dashboard", label: "Dashboard", icon: BarChart3 },
  { href: "/today", label: "What happened today", icon: ListChecks },
  { href: "/videos", label: "My Videos", icon: Clapperboard },
  { href: "/schedule", label: "Schedule", icon: CalendarClock },
  { href: "/autopilot", label: "Full automation", icon: Rocket },
  { href: "/connections", label: "AI Connections", icon: Bot },
  { href: "/skills", label: "Skills", icon: Wand2 },
  { href: "/learning", label: "Learning Center", icon: GraduationCap },
  { href: "/settings", label: "Settings", icon: Settings },
];
// The sidebar shows the same pages in the same order, in two groups.
const NAV_GROUPS = [
  { title: "Studio", items: NAV.slice(0, 6) },
  { title: "AI & setup", items: NAV.slice(6) },
];

/** "Abdul Ahad" → "AA", "taha.amin@…" → "TA" (whole characters, so an emoji or accented letter stays intact). */
function initials(name: string): string {
  const words = name.replace(/@.*/, "").split(/[\s._-]+/).filter(Boolean);
  const first = (word: string) => Array.from(word)[0] ?? "";
  return (first(words[0] ?? "") + (words.length > 1 ? first(words[words.length - 1]) : "")).toUpperCase() || "?";
}

function ThemeToggle() {
  const [theme, setTheme] = useState<"light" | "dark" | null>(null);
  useEffect(() => {
    const current = document.documentElement.dataset.theme as "light" | "dark" | undefined;
    setTheme(current ?? (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
  }, []);
  const toggle = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("cf-theme", next);
    } catch {
      /* storage may be unavailable */
    }
    setTheme(next);
  };
  return (
    <button onClick={toggle} className="rounded-lg p-2 text-muted transition-colors hover:bg-surface-2 hover:text-text" aria-label="Toggle theme">
      {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </button>
  );
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const { me, ready, error, retry, signOut, can } = useAuth();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const { data: settings } = useResource<{ control: { paused: boolean; emergency_stop: boolean }; publishing: { timezone: string } }>(
    me ? "/settings" : null, { poll: 15000 });

  const { guide } = useGuide({ poll: 60000, enabled: Boolean(me) });

  useEffect(() => setOpen(false), [pathname]);

  // Schedules default to UTC; adopt the owner's own time zone once (it can be changed in Settings → Publishing).
  const zone = settings?.publishing?.timezone;
  useEffect(() => {
    if (!zone || zone !== "UTC" || !can("admin")) return;
    const local = browserZone();
    if (local === "UTC") return;
    try {
      if (localStorage.getItem("cf-tz-adopted")) return;
      localStorage.setItem("cf-tz-adopted", local);
    } catch {
      return; // no storage: don't risk repeating the change on every visit
    }
    api("/settings/publishing", { method: "PATCH", body: { timezone: local } }).catch(() => undefined);
  }, [zone, can]);

  if (!ready || !me) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-4 px-4">
        <BrandMark className="size-11" />
        {ready && error ? (
          <ErrorState className="w-full max-w-md" title="Can't open CLIPFORGE" message={error} onRetry={retry} />
        ) : (
          <Spinner className="size-5" />
        )}
      </div>
    );
  }

  const control = settings?.control;
  const name = me.display_name || me.email;
  const nav = (
    <nav className="flex flex-col">
      {guide && !guide.hidden && (
        <Link href="/start" aria-current={pathname === "/start" ? "page" : undefined}
          className={clsx("mb-4 block rounded-xl border px-3 py-2.5 transition-colors",
            pathname === "/start" ? "border-primary/50 bg-white/[0.08]" : "border-white/10 bg-white/[0.04] hover:border-primary/40 hover:bg-white/[0.06]")}>
          <span className="flex items-center justify-between gap-2 text-[13px] font-medium text-text">
            <span className="flex items-center gap-2"><Flag className="size-4 text-primary" aria-hidden />Get started</span>
            <span className="text-[12px] tabular-nums text-muted">{guide.finished ? "All done" : `${guide.done} of ${guide.total}`}</span>
          </span>
          <span className="mt-2 block"><ProgressBar value={guide.total ? guide.done / guide.total : 0} tone={guide.finished ? "success" : "primary"} /></span>
        </Link>
      )}
      {NAV_GROUPS.map((group) => (
        <div key={group.title} className="mb-3">
          <p className="px-3 pb-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-faint">{group.title}</p>
          <div className="flex flex-col gap-0.5">
            {group.items.map(({ href, label, icon: Icon }) => {
              const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={clsx(
                    "group relative flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition-colors",
                    active ? "bg-white/[0.08] text-text" : "text-muted hover:bg-white/[0.05] hover:text-text",
                  )}
                >
                  {active && <span className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-brand" aria-hidden />}
                  <Icon className={clsx("size-[18px] transition-colors", active ? "text-primary" : "text-faint group-hover:text-muted")} aria-hidden />
                  {label}
                </Link>
              );
            })}
          </div>
        </div>
      ))}
    </nav>
  );
  const account = (
    <div className="rounded-2xl border border-border bg-white/[0.04] p-2.5">
      <div className="flex items-center gap-2.5">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-brand text-[12px] font-semibold text-white" aria-hidden>
          {initials(name)}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[13px] font-medium">{name}</p>
          {!me.local && <p className="text-[12px] capitalize text-faint">{me.role}</p>}
        </div>
        <div className="flex">
          <ThemeToggle />
          {!me.local && (
            <button onClick={signOut} className="rounded-lg p-2 text-muted transition-colors hover:bg-surface-2 hover:text-text" aria-label="Sign out">
              <LogOut className="size-4" />
            </button>
          )}
        </div>
      </div>
      <div className="mt-2 space-y-1.5 border-t border-border px-1 pt-2 text-[12px] text-faint">
        {guide?.hidden && (
          <Link href="/start" className="flex items-center gap-1.5 transition-colors hover:text-primary">
            <Flag className="size-3.5" aria-hidden />
            Get started guide
          </Link>
        )}
        <Link href="/settings#about" className="flex items-center gap-1.5 transition-colors hover:text-primary">
          <Info className="size-3.5" aria-hidden />
          About CLIPFORGE
        </Link>
      </div>
    </div>
  );
  const brand = (
    <Link href="/" className="flex items-center gap-3 px-2">
      <BrandMark />
      <span className="leading-tight">
        <span className="block text-[15px] font-semibold tracking-[0.06em] text-text">CLIPFORGE</span>
        <span className="block text-[11px] text-faint">AI Shorts studio</span>
      </span>
    </Link>
  );

  return (
    <div className="flex min-h-dvh">
      <aside className="ink hidden w-64 shrink-0 lg:block">
        <div className="ink-glow sticky top-0 flex h-dvh flex-col px-3 py-5">
          <div className="mb-6">{brand}</div>
          <div className="-mx-1 min-h-0 flex-1 overflow-y-auto px-1">{nav}</div>
          <div className="pt-3">{account}</div>
        </div>
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 bg-[#07070e]/55 backdrop-blur-[2px] lg:hidden" onClick={() => setOpen(false)}>
          <aside className="ink ink-glow animate-slide-in flex h-full w-72 max-w-[85vw] flex-col px-3 py-5 shadow-pop" onClick={(e) => e.stopPropagation()}>
            <div className="mb-6 flex items-center justify-between gap-2">
              {brand}
              <button onClick={() => setOpen(false)} aria-label="Close menu" className="rounded-lg p-1.5 text-muted transition-colors hover:bg-surface-2 hover:text-text">
                <X className="size-5" />
              </button>
            </div>
            <div className="-mx-1 min-h-0 flex-1 overflow-y-auto px-1">{nav}</div>
            <div className="pt-3">{account}</div>
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-border bg-surface/75 px-4 backdrop-blur-xl lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Open menu" className="rounded-lg p-1.5 text-muted transition-colors hover:bg-surface-2 hover:text-text">
            <Menu className="size-5" />
          </button>
          <Link href="/" className="flex items-center gap-2">
            <BrandMark className="size-7 rounded-lg" />
            <span className="text-[15px] font-semibold tracking-[0.06em]">CLIPFORGE</span>
          </Link>
        </header>
        {control && (control.paused || control.emergency_stop) && (
          <div className={clsx("flex items-center gap-2 border-b px-4 py-2 text-[13px] font-medium sm:px-6",
            control.emergency_stop ? "border-danger/20 bg-danger-soft text-danger" : "border-warning/20 bg-warning-soft text-warning")}>
            <OctagonPause className="size-4 shrink-0" />
            {control.emergency_stop
              ? "Emergency stop is on — no jobs, publishing or external AI calls run."
              : "Automation is paused — new jobs wait until you resume."}
            <Link href="/dashboard" className="ml-auto shrink-0 underline underline-offset-2 hover:opacity-80">Manage</Link>
          </div>
        )}
        <main className="min-w-0 flex-1">{children}</main>
      </div>
    </div>
  );
}
