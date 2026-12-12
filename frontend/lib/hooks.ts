"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "./api";

/** Longest wait between two polls while the server keeps failing (the delay doubles per failure). */
const MAX_BACKOFF_MS = 60_000;

type Options<T> = {
  /** Ask again every `poll` ms while the tab is visible (0: load once). */
  poll?: number;
  /** Stop polling once this is true of the data (a finished job doesn't change any more). */
  stopWhen?: (data: T) => boolean;
};

/**
 * Fetch a resource and keep it fresh while `poll` is truthy. When a load fails, `error` holds the
 * message and `errorStatus` the HTTP status (404: it no longer exists; 0: the server is unreachable);
 * data from an earlier load is kept, so a failed refresh doesn't blank the page.
 *
 * Polling never stacks requests (a poll is skipped while the previous one is still on its way), waits
 * longer after each failure (up to a minute), stops once `stopWhen` holds, and refreshes at once when
 * the tab is shown again. `reload()` always asks, and only the newest answer is kept.
 */
export function useResource<T>(path: string | null, { poll = 0, stopWhen }: Options<T> = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(Boolean(path));
  const mounted = useRef(true);
  const inFlight = useRef(0);
  const latest = useRef(0);
  const failures = useRef(0);
  const loadedAt = useRef(0);

  const load = useCallback(async () => {
    if (!path) return;
    const mine = ++latest.current;
    inFlight.current += 1;
    try {
      const value = await api<T>(path);
      failures.current = 0;
      loadedAt.current = Date.now();
      if (mounted.current && mine === latest.current) {
        setData(value);
        setError(null);
        setErrorStatus(null);
      }
    } catch (err) {
      failures.current += 1;
      if (mounted.current && mine === latest.current) {
        setError(err instanceof Error ? err.message : "Failed to load");
        setErrorStatus(err instanceof ApiError ? err.status : null);
      }
    } finally {
      inFlight.current -= 1;
      if (mounted.current && mine === latest.current) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    mounted.current = true;
    failures.current = 0;
    setLoading(Boolean(path));
    setError(null);
    setErrorStatus(null);
    load();
    return () => {
      mounted.current = false;
    };
  }, [load, path]);

  // Asking again won't bring back something that doesn't exist (404) or isn't a valid address (422).
  const gone = errorStatus === 404 || errorStatus === 422;
  const settled = data !== null && stopWhen ? stopWhen(data) : false;
  useEffect(() => {
    if (!poll || !path || gone || settled) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const due = () => Math.min(poll * 2 ** Math.min(failures.current, 6), Math.max(poll, MAX_BACKOFF_MS));
    const tick = async () => {
      // Hidden tabs don't ask; nor does a poll while the last request is still on its way, or right
      // after a fresh answer (the tab was just shown again).
      if (document.visibilityState === "visible" && !inFlight.current && Date.now() - loadedAt.current >= poll / 2) {
        await load();
      }
      if (!stopped) timer = setTimeout(tick, due());
    };
    const shown = () => {
      if (document.visibilityState === "visible" && !inFlight.current && Date.now() - loadedAt.current >= poll / 2) load();
    };
    timer = setTimeout(tick, due());
    document.addEventListener("visibilitychange", shown);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", shown);
    };
  }, [poll, path, load, gone, settled]);

  return { data, error, errorStatus, loading, reload: load, setData };
}
