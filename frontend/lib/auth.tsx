"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, needsLicence, setCsrf, setUnauthorizedHandler } from "./api";
import type { Me } from "./types";

type AuthState = {
  me: Me | null;
  ready: boolean;
  /** Why we couldn't find out who is signed in (the server is down or failing); null otherwise. */
  error: string | null;
  /** Ask the server again who is signed in, after `error`. */
  retry: () => Promise<void>;
  signIn: (me: Me) => void;
  signOut: () => Promise<void>;
  can: (role: "viewer" | "editor" | "admin" | "owner") => boolean;
};

const ROLES = ["viewer", "editor", "admin", "owner"];
const AuthContext = createContext<AuthState>({
  me: null,
  ready: false,
  error: null,
  retry: async () => {},
  signIn: () => {},
  signOut: async () => {},
  can: () => false,
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // `replace` itself never changes, unlike the object useRouter() returns: effects below run once.
  const { replace } = useRouter();
  const meRef = useRef<Me | null>(null);

  useEffect(() => {
    meRef.current = me;
  }, [me]);

  const check = useCallback(async (cancelled: () => boolean = () => false) => {
    try {
      const user = await api<Me>("/auth/me");
      if (cancelled()) return;
      setCsrf(user.csrf_token);
      setMe(user);
      setError(null);
    } catch (err) {
      if (cancelled()) return;
      if (err instanceof ApiError && err.status === 401) {
        setError(null);
        const status = await api<{ setup_required: boolean }>("/auth/status").catch(() => ({ setup_required: false }));
        if (cancelled()) return;
        const target = status.setup_required ? "/setup" : "/login";
        if (window.location.pathname !== target) replace(target);
      } else if (needsLicence(err)) {
        setError(null);
        if (window.location.pathname !== "/licence") replace("/licence");
      } else {
        // The server is down or failing: say so (with a way to try again) instead of loading forever.
        setError(err instanceof Error ? err.message : "Could not reach CLIPFORGE.");
      }
    } finally {
      if (!cancelled()) setReady(true);
    }
  }, [replace]);

  useEffect(() => {
    let cancelled = false;
    check(() => cancelled);
    return () => {
      cancelled = true;
    };
  }, [check]);

  // A request answered 401 after signing in: the session expired or was signed out elsewhere.
  useEffect(() => {
    let renewing: Promise<boolean> | null = null;
    setUnauthorizedHandler(() => {
      const current = meRef.current;
      if (!current) return Promise.resolve(false); // not signed in yet: the check above handles it
      if (current.local) {
        // The Windows app has no sign-in page: asking who is signed in starts a new session.
        renewing ??= api<Me>("/auth/me")
          .then((user) => {
            setCsrf(user.csrf_token);
            setMe(user);
            return true;
          })
          .catch(() => false)
          .finally(() => {
            renewing = null;
          });
        return renewing;
      }
      meRef.current = null;
      setCsrf(null);
      setMe(null);
      replace("/login?expired=1");
      return Promise.resolve(false);
    });
    return () => setUnauthorizedHandler(null);
  }, [replace]);

  const retry = useCallback(() => check(), [check]);

  const signIn = useCallback((user: Me) => {
    setCsrf(user.csrf_token);
    setMe(user);
    setError(null);
  }, []);

  const signOut = useCallback(async () => {
    await api("/auth/logout", { method: "POST" }).catch(() => undefined);
    setCsrf(null);
    setMe(null);
    replace("/login");
  }, [replace]);

  const can = useCallback(
    (role: "viewer" | "editor" | "admin" | "owner") => Boolean(me && ROLES.indexOf(me.role) >= ROLES.indexOf(role)),
    [me],
  );

  return <AuthContext.Provider value={{ me, ready, error, retry, signIn, signOut, can }}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  return useContext(AuthContext);
}
