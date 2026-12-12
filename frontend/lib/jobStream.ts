"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";
import type { JobSummary } from "./types";

/**
 * One live connection per tab for every job card and the dashboard (GET /api/jobs/stream,
 * Server-Sent Events): the server sends each job that changed, about once a second, instead of every
 * card asking every two seconds. When the stream can't be used (a proxy blocks it, or it keeps
 * failing), `live` is false and the cards ask the server themselves again, more slowly over time.
 */
type Listener = (job: JobSummary) => void;
type BatchListener = (jobs: JobSummary[]) => void;

const STREAM_URL = "/api/jobs/stream";
/** Errors in a row, without one message in between, before the cards go back to asking. */
const GIVE_UP_AFTER = 3;
/** After giving up, try the stream again this much later. */
const TRY_AGAIN_MS = 60_000;
/** Keep the connection this long after the last card is gone (moving between pages reuses it). */
const LINGER_MS = 5_000;

const byJob = new Map<string, Set<Listener>>();
const everyBatch = new Set<BatchListener>();
const health = new Set<() => void>();
let source: EventSource | null = null;
let live = false;
let failures = 0;
let resting = false;
let lingerTimer: ReturnType<typeof setTimeout> | null = null;

function listeners() {
  return byJob.size + everyBatch.size;
}

function setLive(value: boolean) {
  if (live === value) return;
  live = value;
  health.forEach((notify) => notify());
}

function open() {
  if (lingerTimer) {
    clearTimeout(lingerTimer);
    lingerTimer = null;
  }
  if (source || resting || typeof window === "undefined" || typeof EventSource === "undefined") return;
  const stream = new EventSource(STREAM_URL);
  source = stream;
  stream.addEventListener("jobs", (event) => {
    let jobs: JobSummary[];
    try {
      jobs = JSON.parse((event as MessageEvent<string>).data);
    } catch {
      return;
    }
    failures = 0;
    setLive(true);
    for (const job of jobs) byJob.get(job.id)?.forEach((fn) => fn(job));
    everyBatch.forEach((fn) => fn(jobs));
  });
  stream.onerror = () => {
    failures += 1;
    // The server ends each connection after ten minutes and the browser reconnects in 3 s by itself:
    // one error is normal. More in a row (or a closed stream) means it isn't getting through.
    if (failures >= 2 || stream.readyState === EventSource.CLOSED) setLive(false);
    if (failures >= GIVE_UP_AFTER || stream.readyState === EventSource.CLOSED) {
      stream.close();
      if (source === stream) source = null;
      resting = true;
      setTimeout(() => {
        resting = false;
        failures = 0;
        if (listeners()) open();
      }, TRY_AGAIN_MS);
    }
  };
}

function release() {
  if (listeners() || lingerTimer) return;
  lingerTimer = setTimeout(() => {
    lingerTimer = null;
    if (listeners()) return;
    source?.close();
    source = null;
    failures = 0;
    setLive(false);
  }, LINGER_MS);
}

/** Calls `onChange` with each update of this job while `enabled` (a finished job needs none). */
export function useJobUpdates(jobId: string, onChange: Listener, enabled = true) {
  const latest = useRef(onChange);
  latest.current = onChange;
  useEffect(() => {
    if (!enabled) return;
    const fn: Listener = (job) => latest.current(job);
    let set = byJob.get(jobId);
    if (!set) byJob.set(jobId, (set = new Set()));
    set.add(fn);
    open();
    return () => {
      set.delete(fn);
      if (!set.size) byJob.delete(jobId);
      release();
    };
  }, [jobId, enabled]);
}

/** Calls `onBatch` with every batch of changed jobs (the dashboard's list of running work). */
export function useJobBatches(onBatch: BatchListener, enabled = true) {
  const latest = useRef(onBatch);
  latest.current = onBatch;
  useEffect(() => {
    if (!enabled) return;
    const fn: BatchListener = (jobs) => latest.current(jobs);
    everyBatch.add(fn);
    open();
    return () => {
      everyBatch.delete(fn);
      release();
    };
  }, [enabled]);
}

/** True while the stream delivers updates; false means the page should ask the server itself. */
export function useJobStreamLive(): boolean {
  return useSyncExternalStore(
    (notify) => {
      health.add(notify);
      return () => health.delete(notify);
    },
    () => live,
    () => false,
  );
}
