"use client";

import { Eye, EyeOff, Info, PartyPopper } from "lucide-react";
import { StepAction, StepBadge, StepIcon, useGuide } from "@/components/GettingStarted";
import { useToast } from "@/components/toast";
import { Button, Card, ErrorState, LinkButton, PageHeader, ProgressBar, SectionHeader, Skeleton } from "@/components/ui";
import type { GuideStep } from "@/lib/types";

function StepRow({ step, number }: { step: GuideStep; number: number }) {
  return (
    <li className="flex gap-3.5 py-4 first:pt-0 last:pb-0" data-step={step.key} data-state={step.state}>
      <StepIcon step={step} number={number} className="mt-0.5" />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className={step.done ? "font-medium text-muted" : "font-semibold"}>{step.title}</p>
          <StepBadge step={step} />
        </div>
        <p className="mt-1 text-[13px] leading-relaxed text-muted">{step.detail}</p>
        {step.progress && !step.done && (
          <div className="mt-2 max-w-xs"><ProgressBar value={step.progress.value / step.progress.goal} /></div>
        )}
        {step.action && !step.done && <div className="mt-3"><StepAction step={step} variant={step.state === "problem" ? "primary" : "secondary"} /></div>}
      </div>
    </li>
  );
}

export default function GetStartedPage() {
  const toast = useToast();
  const { guide, error, reload, setHidden } = useGuide({ poll: 10000 });

  async function toggle() {
    if (!guide) return;
    try {
      const was = guide.hidden;
      await setHidden(!was);
      toast("success", was ? "The guide shows on Brain Chat again." : "Hidden. It stays here under Get started.",
        { undo: () => setHidden(was) });
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change it");
    }
  }

  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
      <PageHeader title="Get started"
        description="Five steps from installing CLIPFORGE to your first post. Each one ticks itself when it really happens, wherever you do it."
        action={guide && (
          <Button variant="ghost" size="sm" onClick={toggle} icon={guide.hidden ? <Eye className="size-4" /> : <EyeOff className="size-4" />}>
            {guide.hidden ? "Show on Brain Chat" : "Hide from Brain Chat"}
          </Button>
        )} />

      {!guide && error && <ErrorState title="Couldn't load the guide" message={error} onRetry={reload} />}
      {!guide && !error && <div className="space-y-3"><Skeleton className="h-20" /><Skeleton className="h-72" /></div>}
      {guide && (
        <div className="space-y-6">
          {guide.finished ? (
            <Card className="flex items-start gap-3 border-success/30 bg-success-soft p-5">
              <PartyPopper className="mt-0.5 size-5 shrink-0 text-success" />
              <div className="min-w-0">
                <p className="font-semibold">You're all set</p>
                <p className="mt-1 text-[13px] leading-relaxed text-muted">
                  You went from install to your first post. Check <b>What happened today</b> each day: it shows what went out,
                  what didn't and what to do about it.
                </p>
                <div className="mt-3"><LinkButton href="/today" size="sm" variant="secondary">See what happened today</LinkButton></div>
              </div>
            </Card>
          ) : (
            <Card className="p-5">
              <div className="flex items-center justify-between gap-3 text-[13px]">
                <span className="font-semibold">{guide.done} of {guide.total} done</span>
                {guide.next && <span className="text-muted">Next: {guide.steps.find((s) => s.key === guide.next)?.title}</span>}
              </div>
              <div className="mt-2.5"><ProgressBar value={guide.total ? guide.done / guide.total : 0} /></div>
            </Card>
          )}

          <Card className="p-5">
            <ol aria-label="Steps" className="divide-y divide-border">
              {guide.steps.map((step, i) => <StepRow key={step.key} step={step} number={i + 1} />)}
            </ol>
          </Card>

          {guide.notes.length > 0 && (
            <Card className="flex items-start gap-2.5 p-4 text-[13px]">
              <Info className="mt-0.5 size-4 shrink-0 text-info" />
              <div className="space-y-1">{guide.notes.map((note) => <p key={note}>{note}</p>)}</div>
            </Card>
          )}

          <Card className="p-5">
            <SectionHeader title="Worth doing too" description="Optional, but they make your Shorts better over time." />
            <ol aria-label="Optional steps" className="divide-y divide-border">
              {guide.extras.map((step, i) => <StepRow key={step.key} step={step} number={i + 1} />)}
            </ol>
          </Card>
        </div>
      )}
    </div>
  );
}
