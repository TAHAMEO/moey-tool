"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api } from "./api";

/**
 * Fetch a resource and keep it fresh while `poll` is truthy. When a load fails, `error` holds the
 * message and `errorStatus` the HTTP status (404: it no longer exists; 0: the server is unreachable);
 * data from an earlier load is kept, so a failed refresh doesn't blank the page.
 */
export function useResource<T>(path: string | null, { poll = 0 }: { poll?: number } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(Boolean(path));
  const mounted = useRef(true);

  const load = useCallback(async () => {
    if (!path) return;
    try {
      const value = await api<T>(path);
      if (mounted.current) {
        setData(value);
        setError(null);
        setErrorStatus(null);
      }
    } catch (err) {
      if (mounted.current) {
        setError(err instanceof Error ? err.message : "Failed to load");
        setErrorStatus(err instanceof ApiError ? err.status : null);
      }
    } finally {
      if (mounted.current) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    mounted.current = true;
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
  useEffect(() => {
    if (!poll || !path || gone) return;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") load();
    }, poll);
    return () => clearInterval(timer);
  }, [poll, path, load, gone]);

  return { data, error, errorStatus, loading, reload: load, setData };
}
