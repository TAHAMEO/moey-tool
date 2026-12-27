"use client";

import clsx from "clsx";
import { BarChart3, Bot, Brain, ChevronDown, Film, CalendarClock, Clapperboard, Flag, GraduationCap, HeartPulse, Image as ImageIcon, Info, LayoutTemplate, ListChecks, LogOut, Menu, Moon, OctagonPause, Palette, PenTool, Rocket, Settings, Sun, Wand2, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { BrandMark } from "@/components/brand";
import { Companion } from "@/components/companion/Companion";
import { ProfileButton } from "@/components/ProfileButton";
import { NavIcon } from "@/components/theme/NavIcon";
import { useGuide } from "@/components/GettingStarted";
import { browserZone } from "@/components/schedule";
import { ErrorState, ProgressBar, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";

// 0.8.0: the pages people open every day; everything else is one click away under "More".
const NAV = [
  { href: "/", label: "Brain Chat", icon: Brain },
  { href: "/videos", label: "My Videos", icon: Clapperboard },
  { href: "/templates", label: "Templates", icon: LayoutTemplate },
  { href: "/doctor", label: "Clip Doctor", icon: HeartPulse },
  { href: "/editor", label: "Editor", icon: PenTool },
  { href: "/editing", label: "Video editing", icon: Film },
  { href: "/pictures", label: "Pictures", icon: ImageIcon },
  { href: "/schedule", label: "Schedule", icon: CalendarClock },
  { href: "/settings", label: "Settings", icon: Settings },
];
const MORE = [
  { href: "/dashboard", label: "Dashboard", icon: BarChart3 },
  { href: "/today", label: "What happened today", icon: ListChecks },
  { href: "/autopilot", label: "Full automation", icon: Rocket },
  { href: "/connections", label: "Connections", icon: Bot },
  { href: "/skills", label: "Skills", icon: Wand2 },
  { href: "/learning", label: "Learning Center", icon: GraduationCap },
  { href: "/appearance", label: "Customize theme", icon: Palette },
  { href: "/about", label: "About", icon: Info },
];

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

  // "More" stays as you left it, and is open while you are on one of its pages.
  const inMore = MORE.some((item) => pathname.startsWith(item.href));
  const [more, setMore] = useState(false);
  useEffect(() => {
    try {
      setMore(localStorage.getItem("cf-more") === "1");
    } catch {
      /* storage may be unavailable */
    }
  }, []);
  const showMore = more || inMore;
  function toggleMore() {
    setMore(!showMore);
    try {
      localStorage.setItem("cf-more", showMore ? "0" : "1");
    } catch {
      /* storage may be unavailable */
    }
  }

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
  const link = ({ href, label, icon: Icon }: (typeof NAV)[number]) => {
    const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
    return (
      <Link key={href} href={href} title={label} aria-current={active ? "page" : undefined}
        className={clsx("cf-link group relative flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition-colors",
          active ? "bg-white/[0.08] text-text" : "text-muted hover:bg-white/[0.05] hover:text-text")}>
        {active && <span className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-brand" aria-hidden />}
        <NavIcon href={href} icon={Icon} />
        <span className="cf-label">{label}</span>
      </Link>
    );
  };
  const nav = (
    <nav className="cf-nav-list flex flex-col">
      {guide && !guide.hidden && (
        <Link href="/start" aria-current={pathname === "/start" ? "page" : undefined}
          className={clsx("cf-guide mb-4 block rounded-xl border px-3 py-2.5 transition-colors",
            pathname === "/start" ? "border-primary/50 bg-white/[0.08]" : "border-white/10 bg-white/[0.04] hover:border-primary/40 hover:bg-white/[0.06]")}>
          <span className="flex items-center justify-between gap-2 text-[13px] font-medium text-text">
            <span className="flex items-center gap-2"><Flag className="size-4 text-primary" aria-hidden />Get started</span>
            <span className="text-[12px] tabular-nums text-muted">{guide.finished ? "All done" : `${guide.done} of ${guide.total}`}</span>
          </span>
          <span className="mt-2 block"><ProgressBar value={guide.total ? guide.done / guide.total : 0} tone={guide.finished ? "success" : "primary"} /></span>
        </Link>
      )}
      <div className="cf-group cf-group-items mb-2 flex flex-col gap-0.5">{NAV.map(link)}</div>
      <div className="cf-group mb-3">
        <button type="button" onClick={toggleMore} aria-expanded={showMore} aria-controls="cf-more" disabled={inMore} title="More"
          className="cf-link cf-more flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium text-muted transition-colors enabled:hover:bg-white/[0.05] enabled:hover:text-text">
          <ChevronDown className={clsx("size-[18px] transition-transform", !showMore && "-rotate-90")} aria-hidden />
          <span className="cf-label">More</span>
        </button>
        {showMore && <div id="cf-more" className="cf-group-items flex flex-col gap-0.5">{MORE.map(link)}</div>}
      </div>
    </nav>
  );
  const account = (
    <div className="rounded-2xl border border-border bg-white/[0.04] p-2.5">
      <div className="flex items-center gap-2.5">
        <ProfileButton me={me} />
        <div className="flex">
          <ThemeToggle />
          {!me.local && (
            <button onClick={signOut} className="rounded-lg p-2 text-muted transition-colors hover:bg-surface-2 hover:text-text" aria-label="Sign out">
              <LogOut className="size-4" />
            </button>
          )}
        </div>
      </div>
      {guide?.hidden && (
        <div className="mt-2 space-y-1.5 border-t border-border px-1 pt-2 text-[12px] text-faint">
          <Link href="/start" className="flex items-center gap-1.5 transition-colors hover:text-primary">
            <Flag className="size-3.5" aria-hidden />
            Get started guide
          </Link>
        </div>
      )}
    </div>
  );
  const brand = (
    <Link href="/" className="flex items-center gap-3 px-2">
      <BrandMark />
      <span className="cf-brand-name leading-tight">
        <span className="block text-[15px] font-semibold tracking-[0.06em] text-text">CLIPFORGE</span>
        <span className="block text-[11px] text-faint">AI Shorts studio</span>
      </span>
    </Link>
  );

  return (
    <div className="cf-shell flex min-h-dvh">
      <aside className="cf-side ink hidden w-64 shrink-0 lg:block">
        <div className="cf-side-inner ink-glow sticky top-0 flex h-dvh flex-col px-3 py-5">
          <div className="cf-brand mb-6">{brand}</div>
          <div className="cf-nav -mx-1 min-h-0 flex-1 overflow-y-auto px-1">{nav}</div>
          <div className="cf-account pt-3">{account}</div>
        </div>
      </aside>

      {open && (
        <div className="animate-backdrop fixed inset-0 z-40 bg-[#07070e]/45 lg:hidden" onClick={() => setOpen(false)}>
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
        <header className="glass sticky top-0 z-30 flex h-14 items-center gap-3 border-b px-4 lg:hidden">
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
      {!/^\/editor\/./.test(pathname) && <Companion canEdit={can("editor")} />}
    </div>
  );
}
