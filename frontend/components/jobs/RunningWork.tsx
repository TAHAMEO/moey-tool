"use client";

import clsx from "clsx";
import { Pause, Play, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ConfirmPopover } from "@/components/ConfirmPopover";
import { useToast } from "@/components/toast";
import { ProgressBar } from "@/components/ui";
import { useResource } from "@/lib/hooks";
import { useJobBatches, useJobStreamLive } from "@/lib/jobStream";
import type { JobSummary } from "@/lib/types";
import { canKeepPartial, canPause, isActive, nowDoing, pauseJob, resumeJob, stopAll, stopJob } from "./jobControl";

/** A video waiting for the owner's approval runs nothing: its card asks for the OK, the tray leaves it out. */
const running = (job: JobSummary) => !(job.status === "waiting" && job.waiting?.type === "approval");

/** Jobs that are the owner's work (not housekeeping) and still running: the list the tray shows. */
const LIST = "/jobs?active=true&limit=20";

/**
 * "Running work" in the sidebar: every video (and other job the owner started) that is still going,
 * with its progress, a stop button, and Stop all. Updates come from the tab's one job stream; the
 * list is fetched again only when a job it doesn't know yet starts (or, without the stream, slowly).
 */
export function RunningWork() {
  const live = useJobStreamLive();
  const { data, reload, setData } = useResource<JobSummary[]>(LIST, { poll: live ? 60_000 : 5_000 });
  const known = useRef<Set<string>>(new Set());
  known.current = new Set((data ?? []).map((j) => j.id));
  const refetch = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reloadSoon = useCallback(() => {
    if (refetch.current) return;
    refetch.current = setTimeout(() => {
      refetch.current = null;
      reload();
    }, 800);
  }, [reload]);
  useEffect(() => () => {
    if (refetch.current) clearTimeout(refetch.current);
  }, []);

  useJobBatches((jobs) => {
    const tops = jobs.filter((j) => !j.parent_id);
    if (tops.some((j) => isActive(j) && !known.current.has(j.id))) reloadSoon(); // new work: the server decides if it's listed
    setData((prev) => {
      if (!prev) return prev;
      const changed = new Map(tops.map((j) => [j.id, j]));
      return prev.flatMap((job) => {
        const update = changed.get(job.id);
        if (!update) return [job];
        return isActive(update) ? [{ ...job, ...update }] : [];
      });
    });
  });

  const toast = useToast();
  const [askAll, setAskAll] = useState(false);
  const [busyAll, setBusyAll] = useState(false);
  const jobs = (data ?? []).filter(running);
  if (!jobs.length) return null;

  async function stopEverything() {
    setBusyAll(true);
    try {
      const { stopped } = await stopAll();
      toast("info", stopped ? `Stopped ${stopped} job${stopped === 1 ? "" : "s"}.` : "Nothing was running.");
      setAskAll(false);
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Couldn't stop the work");
    } finally {
      setBusyAll(false);
    }
  }

  return (
    <section aria-label="Running work" className="mb-4 rounded-xl border border-white/10 bg-white/[0.04] px-2.5 py-2">
      <div className="relative flex items-center justify-between gap-2 px-0.5">
        <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-faint">Running work · {jobs.length}</p>
        <button onClick={() => setAskAll(true)} className="rounded-md px-1.5 py-0.5 text-[11px] font-medium text-muted transition-colors hover:bg-danger-soft hover:text-danger">
          Stop all
        </button>
        <ConfirmPopover open={askAll} onClose={() => setAskAll(false)} title={jobs.length === 1 ? "Stop this job?" : `Stop all ${jobs.length} jobs?`} align="stretch"
          detail="Downloads and edits stop now; finished clips are kept." confirmLabel="Stop all" cancelLabel="Keep going"
          busy={busyAll} onConfirm={stopEverything} />
      </div>
      <ul className="mt-1.5 space-y-1.5">
        {jobs.map((job) => <TrayItem key={job.id} job={job} onChanged={reload} />)}
      </ul>
    </section>
  );
}

function TrayItem({ job, onChanged }: { job: JobSummary; onChanged: () => void }) {
  const toast = useToast();
  const [asking, setAsking] = useState(false);
  const [keep, setKeep] = useState(false);
  const [busy, setBusy] = useState(false);
  const paused = job.status === "paused";
  const progress = job.step && job.status === "waiting" ? job.step.progress : job.progress;

  async function act(what: "stop" | "pause" | "resume") {
    setBusy(true);
    try {
      if (what === "stop") await stopJob(job.id, keep);
      else if (what === "pause") await pauseJob(job.id);
      else await resumeJob(job.id);
      if (what === "stop") toast("info", keep ? "Stopped. What was downloaded is kept for Start again." : "Stopped.");
      setAsking(false);
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="relative rounded-lg px-1 py-1">
      <div className="flex items-center gap-1.5">
        <Link href={job.project_id ? `/videos/${job.project_id}` : "/dashboard"} className="min-w-0 flex-1 truncate text-[12px] font-medium text-text hover:text-primary">
          {job.title || (job.type === "workflow.video" ? "Video" : job.label)}
        </Link>
        {(paused || canPause(job)) && (
          <button onClick={() => act(paused ? "resume" : "pause")} disabled={busy || job.pause_requested}
            aria-label={paused ? "Resume" : job.pause_requested ? "Pausing" : "Pause"} title={paused ? "Resume" : "Pause"}
            className="rounded-md p-1 text-faint transition-colors hover:bg-surface-2 hover:text-text disabled:opacity-50">
            {paused ? <Play className="size-3" /> : <Pause className="size-3" />}
          </button>
        )}
        <button onClick={() => setAsking(true)} aria-label={`Stop ${job.title || "this job"}`} title="Stop"
          className="rounded-md p-1 text-faint transition-colors hover:bg-danger-soft hover:text-danger">
          <X className="size-3" />
        </button>
      </div>
      <p className={clsx("mt-0.5 truncate text-[11px]", paused ? "text-warning" : "text-muted")}>{nowDoing(job)}</p>
      <div className="mt-1"><ProgressBar value={progress} tone={paused ? "warning" : "primary"} /></div>
      <ConfirmPopover open={asking} onClose={() => setAsking(false)} title="Stop this?" detail={nowDoing(job)} align="stretch"
        confirmLabel="Stop" cancelLabel="Keep going" busy={busy} onConfirm={() => act("stop")}>
        {canKeepPartial(job) && (
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} className="size-3.5 accent-[var(--primary)]" />
            Keep what&apos;s downloaded to resume later
          </label>
        )}
      </ConfirmPopover>
    </li>
  );
}
