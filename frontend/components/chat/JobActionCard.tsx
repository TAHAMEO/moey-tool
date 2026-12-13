"use client";

import { CheckCircle2, OctagonX, SlidersHorizontal } from "lucide-react";
import { useState, type KeyboardEvent, type ReactNode } from "react";
import { canKeepPartial, changeJob, isActive, nowDoing, stopJob } from "@/components/jobs/jobControl";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui";
import { useResource } from "@/lib/hooks";
import { useJobStreamLive, useJobUpdates } from "@/lib/jobStream";
import type { Card, JobDetail } from "@/lib/types";
import { JobCard } from "./JobCard";

type ActionCard = Extract<Card, { type: "job_action" }>;

function describe(key: string, value: unknown): string {
  if (key === "count") return `${value} clip${value === 1 ? "" : "s"}`;
  if (key === "min_seconds") return `at least ${value} s each`;
  if (key === "max_seconds") return `at most ${value} s each`;
  if (key === "burn_captions") return value ? "captions on" : "captions off";
  if (key === "broll") return value ? "B-roll on" : "B-roll off";
  if (key === "language") return `language ${String(value).toUpperCase()}`;
  if (key === "retranscribe") return "transcribe again";
  return `${key.replace(/_/g, " ")} ${String(value)}`;
}

/**
 * "stop this video" / "make 6 clips instead" in chat. Like the job card's own buttons it asks first:
 * nothing stops or changes until Stop (or Make 6 clips) is pressed. Esc, or the safe button, says no.
 */
export function JobActionCard({ card }: { card: ActionCard }) {
  return card.action === "stop" ? <StopCard card={card} /> : <ChangeCard card={card} />;
}

function Frame({ icon, children, onEscape }: { icon: ReactNode; children: ReactNode; onEscape: () => void }) {
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      onEscape();
    }
  };
  return (
    <div role="group" onKeyDown={onKeyDown}
      className="animate-fade-up mt-3 w-full max-w-xl rounded-2xl border border-border bg-surface p-3.5 shadow-card">
      <div className="flex items-start gap-2.5">
        <span className="mt-0.5 shrink-0">{icon}</span>
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </div>
  );
}

function StopCard({ card }: { card: Extract<ActionCard, { action: "stop" }> }) {
  const toast = useToast();
  const [answer, setAnswer] = useState<"stopped" | "kept" | null>(null);
  const [keep, setKeep] = useState(false);
  const [busy, setBusy] = useState(false);
  const live = useJobStreamLive();
  const asking = answer === null;
  const { data: job, setData } = useResource<JobDetail>(asking ? `/jobs/${card.job_id}?events=false` : null, {
    poll: live ? 0 : 3000, stopWhen: (j) => !isActive(j),
  });
  useJobUpdates(card.job_id, (update) => setData((prev) => (prev ? { ...prev, ...update } : prev)), asking && (!job || isActive(job)));

  async function stop() {
    setBusy(true);
    try {
      await stopJob(card.job_id, keep);
      setAnswer("stopped");
      toast("info", keep ? "Stopped. What was downloaded is kept: Start again continues from there." : "Stopped.");
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Couldn't stop it");
    } finally {
      setBusy(false);
    }
  }

  if (answer === "stopped") {
    return (
      <Frame icon={<OctagonX className="size-4 text-muted" />} onEscape={() => undefined}>
        <p className="text-[13px] text-muted">Stopped “{card.title}”. Start again from its card when you want it back.</p>
      </Frame>
    );
  }
  if (answer === "kept") {
    return (
      <Frame icon={<CheckCircle2 className="size-4 text-success" />} onEscape={() => undefined}>
        <p className="text-[13px] text-muted">Kept going with “{card.title}”.</p>
      </Frame>
    );
  }
  if (job && !isActive(job)) {
    return (
      <Frame icon={<CheckCircle2 className="size-4 text-muted" />} onEscape={() => undefined}>
        <p className="text-[13px] text-muted">“{card.title}” isn&apos;t running any more, so there is nothing to stop.</p>
      </Frame>
    );
  }
  return (
    <Frame icon={<OctagonX className="size-4 text-danger" />} onEscape={() => setAnswer("kept")}>
      <p className="text-[13px] font-semibold">Stop “{card.title}”?</p>
      <p className="mt-0.5 text-[12px] text-muted">{job ? nowDoing(job) : "Checking what it's doing…"}</p>
      {job && canKeepPartial(job) && (
        <label className="mt-2 flex items-center gap-2 text-[12px]">
          <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} className="size-3.5 accent-[var(--primary)]" />
          Keep what&apos;s downloaded to resume later
        </label>
      )}
      <div className="mt-3 flex gap-2">
        <Button size="sm" variant="danger" loading={busy} onClick={stop}>Stop</Button>
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => setAnswer("kept")}>Keep going</Button>
      </div>
    </Frame>
  );
}

function ChangeCard({ card }: { card: Extract<ActionCard, { action: "change" }> }) {
  const toast = useToast();
  const [answer, setAnswer] = useState<"no" | "made" | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const entries = Object.entries(card.changes ?? {});
  const what = entries.map(([k, v]) => describe(k, v)).join(", ");
  const countOnly = entries.length === 1 && entries[0][0] === "count";

  async function apply() {
    setBusy(true);
    setProblem(null);
    try {
      const result = await changeJob(card.job_id, card.changes);
      setAnswer("made");
      if (result.replaced) setNext(result.job.id);
      else toast("success", "Changed. The new settings are used when it gets to the clips.");
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "The change didn't go through");
    } finally {
      setBusy(false);
    }
  }

  if (answer === "made") {
    return next ? <JobCard jobId={next} projectId={card.project_id} /> : (
      <Frame icon={<CheckCircle2 className="size-4 text-success" />} onEscape={() => undefined}>
        <p className="text-[13px] text-muted">Changed “{card.title}”: {what}. The new settings are used when it gets to the clips.</p>
      </Frame>
    );
  }
  if (answer === "no") {
    return (
      <Frame icon={<SlidersHorizontal className="size-4 text-muted" />} onEscape={() => undefined}>
        <p className="text-[13px] text-muted">Left “{card.title}” as it is.</p>
      </Frame>
    );
  }
  return (
    <Frame icon={<SlidersHorizontal className="size-4 text-primary" />} onEscape={() => setAnswer("no")}>
      <p className="text-[13px] font-semibold">Change “{card.title}”: {what}?</p>
      {card.reuses.length > 0 && <p className="mt-1 text-[12px] text-muted">Reused: {card.reuses.join(", ")}.</p>}
      {card.runs_again.length > 0 && <p className="mt-0.5 text-[12px] text-muted">Runs again: {card.runs_again.join(", ")}.</p>}
      {problem && <p role="alert" className="mt-2 rounded-lg bg-danger-soft px-2.5 py-1.5 text-[12px] text-danger">{problem}</p>}
      <div className="mt-3 flex gap-2">
        <Button size="sm" loading={busy} onClick={apply}>{countOnly ? `Make ${String(entries[0][1])} clips` : "Change it"}</Button>
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => setAnswer("no")}>Cancel</Button>
      </div>
    </Frame>
  );
}
