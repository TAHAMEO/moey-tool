"use client";

// Get started: the first-run guide (GET /guide). Each step ticks itself when it really happens
// (a video added, a Short made, an account connected, a Test passed, a post out), wherever the owner
// did it. Brain Chat, the Dashboard, the sidebar and the Get started page share one copy.

import clsx from "clsx";
import { AlertTriangle, ArrowRight, Check, Loader2, PartyPopper, Rocket, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect } from "react";
import { Badge } from "@/components/status";
import { Button, Card, LinkButton, ProgressBar } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { Guide, GuideStep } from "@/lib/types";

const EVENT = "cf-guide";

/** The guide, kept fresh, plus hide/show. A change made in one place shows everywhere at once. */
export function useGuide({ poll = 15000, enabled = true }: { poll?: number; enabled?: boolean } = {}) {
  const { data: guide, error, setData, reload } = useResource<Guide>(enabled ? "/guide" : null, { poll });

  useEffect(() => {
    const onChange = (event: Event) => setData((event as CustomEvent<Guide>).detail);
    window.addEventListener(EVENT, onChange);
    return () => window.removeEventListener(EVENT, onChange);
  }, [setData]);

  const setHidden = useCallback(async (hidden: boolean) => {
    const next = await api<Guide>(`/guide/${hidden ? "hide" : "show"}`, { method: "POST" });
    window.dispatchEvent(new CustomEvent(EVENT, { detail: next }));
  }, []);

  // Someone who closed the old "Get set up" card on this device doesn't want a guide: hide it once.
  useEffect(() => {
    if (!guide || guide.hidden) return;
    try {
      if (localStorage.getItem("cf-setup-dismissed") !== "1") return;
      localStorage.removeItem("cf-setup-dismissed");
    } catch {
      return;
    }
    setHidden(true).catch(() => undefined);
  }, [guide, setHidden]);

  return { guide, error, reload, setHidden };
}

const STATE_LABEL: Record<GuideStep["state"], string> = { done: "Done", todo: "To do", working: "In progress", problem: "Needs you" };
const STATE_TONE = { done: "success", todo: "neutral", working: "primary", problem: "warning" } as const;

export function StepIcon({ step, number, className }: { step: GuideStep; number: number; className?: string }) {
  return (
    <span className={clsx("flex size-7 shrink-0 items-center justify-center rounded-full text-[12px] font-semibold",
      step.state === "done" && "bg-success text-white",
      step.state === "working" && "bg-primary-soft text-primary ring-1 ring-inset ring-primary/25",
      step.state === "problem" && "bg-warning-soft text-warning ring-1 ring-inset ring-warning/30",
      step.state === "todo" && "bg-surface-2 text-muted ring-1 ring-inset ring-border", className)} aria-hidden>
      {step.state === "done" ? <Check className="size-3.5" strokeWidth={3} />
        : step.state === "working" ? <Loader2 className="size-3.5 animate-spin" />
        : step.state === "problem" ? <AlertTriangle className="size-3.5" />
        : number}
    </span>
  );
}

export function StepBadge({ step }: { step: GuideStep }) {
  return <Badge tone={STATE_TONE[step.state]}>{STATE_LABEL[step.state]}</Badge>;
}

/** The step's button: a link, or (`onAction`) something the page does itself, like focusing Brain Chat's box. */
export function StepAction({ step, onAction, size = "sm", variant = "primary" }: {
  step: GuideStep; onAction?: (href: string) => boolean; size?: "sm" | "md"; variant?: "primary" | "secondary";
}) {
  if (!step.action) return null;
  const { label, href } = step.action;
  return (
    <LinkButton href={href} size={size} variant={variant} icon={<ArrowRight className="size-3.5" />}
      onClick={(event) => { if (onAction?.(href)) event.preventDefault(); }}>
      {label}
    </LinkButton>
  );
}

/** The compact guide for Brain Chat and the Dashboard: progress, the five steps and what to do next. */
export function GuideCard({ guide, onHide, onAction, className }: {
  guide: Guide; onHide: () => void; onAction?: (href: string) => boolean; className?: string;
}) {
  const next = guide.steps.find((s) => s.key === guide.next) ?? null;
  return (
    <Card className={clsx("animate-fade-up p-5 text-left", className)} aria-label="Get started" role="region">
      <div className="flex items-start gap-3">
        <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-brand text-white shadow-glow">
          {guide.finished ? <PartyPopper className="size-5" /> : <Rocket className="size-5" />}
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[15px] font-semibold tracking-tight">{guide.finished ? "You're all set" : "Get started"}</p>
          <p className="text-[13px] text-muted">
            {guide.finished ? "From install to your first post: every step is done." : `${guide.done} of ${guide.total} done`}
          </p>
        </div>
        <Link href="/start" className="shrink-0 pt-0.5 text-[13px] font-medium text-primary hover:underline">All steps</Link>
        <button onClick={onHide} aria-label={guide.finished ? "Close the guide" : "Hide the guide"}
          className="-mr-1 shrink-0 rounded-lg p-1 text-faint transition-colors hover:bg-surface-2 hover:text-text">
          <X className="size-4" />
        </button>
      </div>
      <div className="mt-4"><ProgressBar value={guide.total ? guide.done / guide.total : 0} tone={guide.finished ? "success" : "primary"} /></div>
      <ol className="mt-4 grid gap-2 sm:grid-cols-5" aria-label="Steps">
        {guide.steps.map((step, i) => (
          <li key={step.key} className={clsx("flex items-center gap-2 rounded-xl px-2 py-1.5 text-[12px] sm:flex-col sm:text-center",
            step.key === guide.next && "bg-primary-soft/60")} data-state={step.state}>
            <StepIcon step={step} number={i + 1} />
            <span className={clsx("leading-tight", step.done ? "text-muted" : "font-medium text-text")}>{step.title}</span>
          </li>
        ))}
      </ol>
      {next && (
        <div className="mt-4 rounded-xl border border-border bg-surface-2/50 p-3.5">
          <p className="text-[13px] font-semibold">Next: {next.title}</p>
          <p className="mt-1 text-[13px] leading-relaxed text-muted">{next.detail}</p>
          {next.action && <div className="mt-3"><StepAction step={next} onAction={onAction} /></div>}
        </div>
      )}
      {guide.finished && (
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <LinkButton href="/today" size="sm" variant="secondary">See what happened today</LinkButton>
          <Button size="sm" variant="ghost" onClick={onHide}>Close</Button>
        </div>
      )}
    </Card>
  );
}
