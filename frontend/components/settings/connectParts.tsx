"use client";

import { CheckCircle2, Copy, Upload } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";

export const PERSONAL_MODE = "https://console.cloud.google.com/auth/overview/personal";

/** The relay site also hosts a privacy policy and terms page — TikTok's and Meta's app forms ask for them. */
export const RELAY_SITE = "https://tahameo.github.io/moey-tool/";

export function CopyLine({ value }: { value: string | null | undefined }) {
  const toast = useToast();
  if (!value) return null;
  return (
    <div className="flex items-center gap-2 rounded-lg bg-surface-2 px-3 py-2">
      <code className="min-w-0 flex-1 break-all text-[12px]">{value}</code>
      <button aria-label="Copy" className="shrink-0 text-muted hover:text-text"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            toast("success", "Copied.");
          } catch {
            // No clipboard access (an http:// address other than localhost, or the browser said no).
            toast("error", "Couldn't copy it — select the address and copy it yourself.");
          }
        }}>
        <Copy className="size-3.5" />
      </button>
    </div>
  );
}

/** Google's free "Personal mode" makes the sign-in client in a minute; its file is all CLIPFORGE needs (0.8.1).
 *  ``since``: when the set-up was opened. A file that is newer is the one just downloaded. */
export function GoogleFile({ local, since, busy, onUse }: { local: boolean; since: number; busy: boolean; onUse: (body: { text?: string; found?: string }) => void }) {
  const [found, setFound] = useState<{ name: string; project: string } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!local) return;
    let alive = true;
    const look = async () => {
      if (document.hidden) return;
      try {
        const res = await api<{ found: { name: string; project: string } | null }>(`/connections/apps/google/found?since=${since}`);
        if (alive && res.found) setFound(res.found);
      } catch { /* asked again in a moment */ }
    };
    const timer = window.setInterval(() => void look(), 2500);
    document.addEventListener("visibilitychange", look);
    return () => { alive = false; window.clearInterval(timer); document.removeEventListener("visibilitychange", look); };
  }, [local, since]);

  async function choose(file: File | undefined) {
    if (!file) return;
    if (file.size > 20_000) return setProblem("That isn't Google's file. It is small and named client_secret_….json.");
    setProblem(null);
    onUse({ text: await file.text() });
  }

  return (
    <div className="space-y-3 text-[14px]" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); void choose(e.dataTransfer.files[0]); }}>
      {found ? (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-success/30 bg-success-soft/40 p-3" data-found={found.name}>
          <CheckCircle2 className="size-4 shrink-0 text-success" />
          <p className="min-w-0 flex-1 break-words text-text">Found <b>{found.name}</b> in Downloads. Use it?</p>
          <Button size="sm" loading={busy} onClick={() => onUse({ found: found.name })}>Use it and connect</Button>
        </div>
      ) : (
        <p role="status">{local ? "Come back here: CLIPFORGE notices the file in Downloads and asks before using it." : "Choose the downloaded file here, or drop it on this window."}</p>
      )}
      <input ref={input} type="file" accept=".json,application/json" className="hidden" aria-label="Google's file"
        onChange={(e) => { void choose(e.target.files?.[0]); e.target.value = ""; }} />
      {!found && <Button size="sm" variant="secondary" loading={busy} icon={<Upload className="size-3.5" />} onClick={() => input.current?.click()}>Choose the file</Button>}
      {problem && <p className="text-danger">{problem}</p>}
    </div>
  );
}
