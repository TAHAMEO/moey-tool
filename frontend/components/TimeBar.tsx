"use client";

import clsx from "clsx";
import { AudioLines, Check, Download, Film, Scissors, Sparkles, Type, type LucideIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { JobEta } from "@/lib/types";

/** "4 min", "1 h 05 min", "40 s". */
export function formatDuration(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  if (s < 60) return `${Math.max(5, Math.round(s / 5) * 5)} s`;
  const minutes = Math.round(s / 60);
  if (minutes < 60) return `${minutes} min`;
  return `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;
}

/** "6–8 min"; "50 s – 2 min" when the units differ. */
function formatRange(low: number, high: number): string {
  const a = formatDuration(low), b = formatDuration(high);
  if (a === b) return `about ${a}`;
  const [an, au] = a.split(" "), [bn, bu] = b.split(" ");
  return au === bu && a.split(" ").length === 2 && b.split(" ").length === 2 ? `${an}–${bn} ${bu}` : `${a} – ${b}`;
}

function clockTime(epochSeconds: number): string {
  return new Date(epochSeconds * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

/**
 * Counts down between server updates and eases toward each new estimate, so the number never jumps around:
 * the server re-plans every few seconds, the person sees one calm countdown.
 */
function useCountdown(eta: JobEta): number {
  const base = useRef({ value: eta.remaining_s, at: Date.now() });
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const shown = Math.max(0, base.current.value - (Date.now() - base.current.at) / 1000);
    const gap = Math.abs(eta.remaining_s - shown);
    // A small correction is blended in; a big one (a step finished much faster or slower) is taken as is.
    const value = gap > Math.max(60, shown * 0.4) ? eta.remaining_s : shown * 0.6 + eta.remaining_s * 0.4;
    base.current = { value, at: Date.now() };
  }, [eta.remaining_s]);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  return Math.max(0, base.current.value - (now - base.current.at) / 1000);
}

/** What is happening right now, in plain words; they take turns while a step runs. */
const STORY: Record<string, { icon: LucideIcon; lines: string[] }> = {
  download: { icon: Download, lines: ["Fetching your video in its best quality", "Bringing every pixel home"] },
  prepare: { icon: Film, lines: ["Getting the video ready to edit", "Making the picture and sound easy to cut"] },
  understand: { icon: AudioLines, lines: ["Listening to every word", "Finding faces, laughs and strong moments", "Reading the mood of the talk"] },
  select: { icon: Sparkles, lines: ["Picking the moments people will stop for", "Comparing the best openings"] },
  render: { icon: Scissors, lines: ["Cutting, framing and captioning your Shorts", "Keeping the speaker in the picture", "Polishing colour and sound"] },
  package: { icon: Type, lines: ["Writing titles and hashtags", "Wrapping everything up"] },
};

/**
 * 0.8.0: the time bar. One line that fills smoothly for the whole video (it never steps back), with light
 * running along it, a glowing head that carries the percentage, and a stop for every step that lights up as it is
 * reached. Only transforms and opacity move, so it costs the PC next to nothing while a render needs it; with
 * "reduce motion" on it is a calm bar.
 */
export function TimeBar({ eta, className }: { eta: JobEta; className?: string }) {
  const left = useCountdown(eta);
  // The clock time depends on this computer's time zone: shown after the page is on screen, not in the server HTML.
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const spread = eta.remaining_s > 0 ? (eta.high_s - eta.low_s) / 2 / eta.remaining_s : 0;
  const total = eta.elapsed_s + eta.remaining_s;
  const furthest = useRef(0);
  furthest.current = Math.max(furthest.current, total > 0 ? Math.min(0.995, (total - left) / total) : 0);
  const done = furthest.current;
  const readyAt = Date.now() / 1000 + left;
  const almost = left < 30;

  const running = eta.steps.find((s) => s.state === "running") ?? eta.steps.find((s) => s.state === "todo");
  const story = STORY[running?.key ?? "render"] ?? STORY.render;
  const Icon = story.icon;
  const line = story.lines[Math.floor(eta.elapsed_s / 9) % story.lines.length];

  // Where each step ends on the line, by its share of the whole time: the line, its stops and the percentage agree.
  const weights = eta.steps.map((s) => Math.max((s.spent ?? 0) + (s.state === "done" ? 0 : s.seconds), 0.5));
  const sum = weights.reduce((a, b) => a + b, 0) || 1;
  const ends = weights.map((_, i) => weights.slice(0, i + 1).reduce((a, b) => a + b, 0) / sum);
  const head = Math.max(done, 0.03); // the head stays whole at the very start

  return (
    <div className={clsx("cf-bar relative overflow-hidden rounded-2xl border border-border bg-surface-2 p-4", className)}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-2 text-[17px] font-semibold leading-tight text-text" aria-live="polite">
            {almost ? "Almost ready" : <>About {formatDuration(left)} left</>}
          </p>
          {!almost && mounted && (
            <p className="mt-0.5 text-[12px] text-muted">
              Ready around <span className="font-medium text-text">{clockTime(readyAt)}</span>
              {spread > 0 && <> · {formatRange(left * (1 - spread), left * (1 + spread))}</>}
            </p>
          )}
        </div>
        <p className="shrink-0 text-[26px] font-semibold leading-none tabular-nums tracking-tight text-text">
          {Math.floor(done * 100)}<span className="text-[15px] text-muted">%</span>
        </p>
      </div>

      <div className="relative mt-5 h-3" role="progressbar" aria-label="Making your Shorts" aria-valuenow={Math.round(done * 100)} aria-valuemin={0} aria-valuemax={100}>
        <div className="absolute inset-0 overflow-hidden rounded-full bg-faint/20">
          <div className="cf-bar-fill absolute inset-0 origin-left rounded-full bg-brand" style={{ transform: `translateX(${(head - 1) * 100}%)` }}>
            <span className="cf-bar-light absolute inset-y-0 left-0 w-1/3" aria-hidden />
          </div>
        </div>
        {ends.slice(0, -1).map((end, i) => (
          <span key={eta.steps[i].key} aria-hidden style={{ left: `${end * 100}%` }}
            className={clsx("absolute top-1/2 size-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full transition-colors duration-700", eta.steps[i].state === "done" && end <= head ? "bg-white/90" : "bg-faint/50")} />
        ))}
        <div className="cf-bar-head pointer-events-none absolute inset-0" style={{ transform: `translateX(${head * 100}%)` }} aria-hidden>
          <span className="cf-bar-pulse absolute left-0 top-1/2 size-7 rounded-full bg-primary/35" />
          <span className="absolute left-0 top-1/2 grid size-7 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border-2 border-surface bg-brand text-white shadow-md">
            <Icon className="size-3.5" />
          </span>
        </div>
      </div>

      <p key={line} className="animate-fade-up mt-4 text-[13px] font-medium text-text">{line}…</p>

      <ol className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5">
        {eta.steps.map((step) => (
          <li key={step.key} className={clsx("flex items-center gap-1.5 text-[12px]", step.state === "done" ? "text-success" : step.state === "running" ? "font-medium text-primary" : "text-faint")}>
            {step.state === "done" ? <Check className="size-3.5 shrink-0" /> : <span className={clsx("size-1.5 shrink-0 rounded-full", step.state === "running" ? "bg-primary" : "bg-faint/50")} />}
            {step.label}
            <span className="font-normal tabular-nums text-faint">
              {step.state === "done" ? (step.spent != null ? formatDuration(step.spent) : "") : `~${formatDuration(step.seconds)}`}
            </span>
          </li>
        ))}
      </ol>
      {!eta.learned && <p className="mt-2 text-[12px] text-faint">First estimate: it gets more exact after each video you make.</p>}
    </div>
  );
}
