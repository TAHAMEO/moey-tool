"use client";

import { CheckCircle2, XCircle } from "lucide-react";
import { useEffect, useState } from "react";

/**
 * Where Google/Instagram sign-in ends (the sign-in popup lands here). It tells the Settings page
 * the result — over a BroadcastChannel, which still works when the provider's pages cut the
 * popup's link to its opener — and closes itself; opened as a normal page, it goes to Settings.
 */
export default function ConnectedPage() {
  const [result, setResult] = useState<{ connected: string | null; error: string | null } | null>(null);

  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const payload = { type: "clipforge-oauth", connected: query.get("connected"), error: query.get("error") };
    setResult(payload);
    try {
      const channel = new BroadcastChannel("clipforge-oauth");
      channel.postMessage(payload);
      channel.close();
    } catch {
      /* very old browser: the Settings page below shows the result instead */
    }
    try {
      window.opener?.postMessage(payload, window.location.origin);
    } catch {
      /* no opener (or a different one) */
    }
    const inPopup = window.name === "clipforge-signin";
    if (inPopup) window.close();
    const back = new URLSearchParams();
    if (payload.connected) back.set("connected", payload.connected);
    if (payload.error || !payload.connected) back.set("connection_error", payload.error ?? "cancelled");
    const target = `/settings?${back}#connections`;
    const timer = window.setTimeout(() => window.location.replace(target), inPopup ? 1500 : 200);
    return () => window.clearTimeout(timer);
  }, []);

  const ok = result?.connected;
  return (
    <main className="flex min-h-dvh items-center justify-center p-4">
      <div className="animate-fade-up w-full max-w-sm rounded-2xl border border-border bg-surface/90 px-6 py-8 text-center shadow-pop backdrop-blur">
        {result && (ok
          ? <span className="mx-auto mb-4 flex size-12 items-center justify-center rounded-full bg-success-soft"><CheckCircle2 className="size-6 text-success" /></span>
          : <span className="mx-auto mb-4 flex size-12 items-center justify-center rounded-full bg-danger-soft"><XCircle className="size-6 text-danger" /></span>)}
        <h1 className="text-lg font-semibold">{!result ? "Finishing sign-in…" : ok && result.error ? "Partly connected" : ok ? "Connected" : "Not connected"}</h1>
        <p className="mt-1 text-sm text-muted">{result?.error ?? "You can close this window."}</p>
      </div>
    </main>
  );
}
