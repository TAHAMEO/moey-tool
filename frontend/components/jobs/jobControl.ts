"use client";

import { useEffect, useRef } from "react";
import { api } from "@/lib/api";
import type { ChangeResult, JobSummary } from "@/lib/types";

export const ACTIVE_STATUSES = ["queued", "running", "waiting", "paused"];
export const isActive = (job: Pick<JobSummary, "status">) => ACTIVE_STATUSES.includes(job.status);

/** What the job is doing now, for "Stop this? Download 45%": its current step and how far it is. */
export function nowDoing(job: JobSummary): string {
  if (job.status === "paused") return "Paused";
  if (job.in_line && job.in_line > 1) return `In line: #${job.in_line}`;
  const step = job.step;
  const label = (step?.label || job.label || "Working").replace(/\s*(…|\.\.\.)$/, "");
  const progress = step ? step.progress : job.progress;
  return progress > 0 && progress < 1 ? `${label} ${Math.round(progress * 100)}%` : label;
}

/** A download can keep what it has fetched, so Start again continues from there. */
export function canKeepPartial(job: JobSummary): boolean {
  const label = `${job.step?.label ?? ""} ${job.label}`.toLowerCase();
  return job.status !== "paused" && label.includes("download");
}

/** Waiting for the owner's approval is not work that runs: it has its own buttons. */
export function canPause(job: JobSummary): boolean {
  return (job.status === "running" || job.status === "queued" || job.status === "waiting")
    && job.waiting?.type !== "approval";
}

/** A reason to show after "Stopped" ("Stopped (Stop all)"), or nothing when it only says that. */
export function stopReason(job: Pick<JobSummary, "error">): string | null {
  const message = job.error?.message?.trim();
  if (!message || /^(stopped|cancelled|canceled)(\s+by user)?\.?$/i.test(message)) return null;
  return message.replace(/^Parent cancelled:\s*/i, "").replace(/^Stopped\s*/i, "").replace(/^\((.*)\)$/, "$1") || null;
}

export function stopJob(jobId: string, keepPartial = false) {
  return api<JobSummary>(`/jobs/${jobId}/cancel`, { body: { keep_partial: keepPartial } });
}

export function pauseJob(jobId: string) {
  return api<JobSummary>(`/jobs/${jobId}/pause`, { method: "POST" });
}

export function resumeJob(jobId: string) {
  return api<JobSummary>(`/jobs/${jobId}/resume`, { method: "POST" });
}

export function startAgain(jobId: string) {
  return api<JobSummary>(`/jobs/${jobId}/retry`, { method: "POST" });
}

export function stopAll() {
  return api<{ stopped: number }>("/jobs/stop-all", { method: "POST" });
}

/** Change… : the clip count, length, captions, B-roll or language of a video's clips. */
export async function changeJob(jobId: string, changes: Record<string, unknown>) {
  const result = await api<ChangeResult>(`/jobs/${jobId}/change`, { body: changes });
  if (result.replaced && result.job.id !== jobId) announceReplaced(jobId, result.job.id);
  return result;
}

// A changed video goes on in a new run. Every card showing the old run follows it at once: a finished
// card no longer listens to the job stream (it would keep it open for nothing), so this tab tells it.
const REPLACED = "clipforge:job-replaced";

export function announceReplaced(oldId: string, newId: string) {
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent(REPLACED, { detail: { oldId, newId } }));
}

export function useReplaced(jobId: string, onReplaced: (newId: string) => void) {
  const latest = useRef(onReplaced);
  latest.current = onReplaced;
  useEffect(() => {
    const listen = (event: Event) => {
      const { oldId, newId } = (event as CustomEvent<{ oldId: string; newId: string }>).detail;
      if (oldId === jobId) latest.current(newId);
    };
    window.addEventListener(REPLACED, listen);
    return () => window.removeEventListener(REPLACED, listen);
  }, [jobId]);
}
