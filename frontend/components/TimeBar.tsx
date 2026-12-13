"use client";

import clsx from "clsx";
import { Check, Clock } from "lucide-react";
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
 *
 * It re-bases on every server update, also when the number is the same as before: work that waits in the
 * queue keeps the same estimate, and the countdown must then stay put instead of running down to
 * "Almost ready" (``eta.at`` is when the server made the estimate, so each update is a new one).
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
  }, [eta.remaining_s, eta.at]);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  return Math.max(0, base.current.value - (now - base.current.at) / 1000);
}

export function TimeBar({ eta, className }: { eta: JobEta; className?: string }) {
  const left = useCountdown(eta);
  // The clock time depends on this computer's time zone: shown after the page is on screen, not in the server HTML.
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);
  const spread = eta.remaining_s > 0 ? (eta.high_s - eta.low_s) / 2 / eta.remaining_s : 0;
  const total = eta.elapsed_s + eta.remaining_s;
  const done = total > 0 ? Math.min(1, (total - left) / total) : 0;
  const readyAt = Date.now() / 1000 + left;
  const almost = left < 30;

  // Width of each step on the bar: its time (spent or planned), with a floor so short steps stay visible.
  const weights = eta.steps.map((s) => Math.max((s.spent ?? 0) + (s.state === "done" ? 0 : s.seconds), 1));
  const sum = weights.reduce((a, b) => a + b, 0) || 1;

  return (
    <div className={clsx("rounded-xl border border-border bg-surface-2 p-3", className)} aria-live="polite">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <p className="flex items-center gap-1.5 text-[15px] font-semibold text-text">
          <Clock className="size-4 text-primary" aria-hidden />
          {almost ? "Almost ready" : <>About {formatDuration(left)} left</>}
          {/* Where the time comes from: a first guess, or what this PC took for earlier videos. */}
          <span title={eta.learned ? "Learned from how long this PC took for earlier videos" : "A first guess: it gets more exact after each video"}
            className={clsx("ml-1 rounded-full px-2 py-px text-[11px] font-medium",
              eta.learned ? "bg-success-soft text-success" : "bg-faint/15 text-muted")}>
            {eta.learned ? "Based on your PC" : "Estimate"}
          </span>
        </p>
        {!almost && mounted && (
          <p className="text-[12px] text-muted">
            Ready around <span className="font-medium text-text">{clockTime(readyAt)}</span>
            {spread > 0 && <> · {formatRange(left * (1 - spread), left * (1 + spread))}</>}
          </p>
        )}
      </div>

      <div className="mt-2.5 flex h-2 w-full gap-0.5 overflow-hidden rounded-full" role="progressbar" aria-valuenow={Math.round(done * 100)} aria-valuemin={0} aria-valuemax={100}>
        {eta.steps.map((step, i) => {
          const fill = step.state === "done" ? 1
            : step.state === "running" ? Math.min(0.97, Math.max(0.04, (step.spent ?? 0) / Math.max(1, (step.spent ?? 0) + step.seconds)))
            : 0;
          return (
            <div key={step.key} className="relative h-full bg-faint/20" style={{ width: `${(weights[i] / sum) * 100}%` }}>
              <div
                className={clsx("absolute inset-y-0 left-0 transition-[width] duration-700", step.state === "done" ? "bg-success" : "bg-brand", step.state === "running" && "animate-pulse")}
                style={{ width: `${fill * 100}%` }}
              />
            </div>
          );
        })}
      </div>

      <ol className="mt-2 grid grid-cols-3 gap-x-2 gap-y-1 sm:grid-cols-6">
        {eta.steps.map((step) => (
          <li key={step.key} className={clsx("flex min-w-0 flex-col text-[11px] leading-tight", step.state === "done" ? "text-success" : step.state === "running" ? "font-medium text-primary" : "text-faint")}>
            <span className="flex items-start gap-1">
              {step.state === "done" ? <Check className="mt-px size-3 shrink-0" /> : <span className={clsx("mt-1 size-1.5 shrink-0 rounded-full", step.state === "running" ? "bg-primary" : "bg-faint/50")} />}
              {step.label}
            </span>
            <span className="pl-4 text-[10.5px] font-normal text-faint">
              {step.state === "done" ? (step.spent != null ? `took ${formatDuration(step.spent)}` : "done") : `~${formatDuration(step.seconds)}`}
            </span>
          </li>
        ))}
      </ol>

      <p className="mt-2 text-[11px] text-faint">
        {eta.learned ? "Estimated from how fast this computer finished earlier videos." : "First estimate: it gets more exact after each video you make."}
      </p>
    </div>
  );
}
