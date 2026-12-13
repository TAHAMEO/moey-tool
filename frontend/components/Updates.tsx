"use client";

import { ArrowUpCircle, Download, RefreshCw, Undo2, Wrench, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, ProgressBar, Toggle } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { UpdateStatus } from "@/lib/types";
import type { SectionProps } from "@/components/settings/shared";

/**
 * In-app updates (0.8). A slim notice when a newer CLIPFORGE is out (the daily check, Settings →
 * Advanced), and the yt-dlp updater in Settings → Sources. Everything here reads what the last check
 * stored on this PC; only "Check now" and "Update the downloader" go online.
 */
const DISMISSED = "cf-update-dismissed";
const BUSY = new Set(["queued", "running"]);

function updating(status: UpdateStatus | null | undefined): boolean {
  return Boolean(status?.job && BUSY.has(status.job.status));
}

function checkedWhen(at: number | null): string {
  if (!at) return "Not checked yet.";
  const minutes = Math.round((Date.now() / 1000 - at) / 60);
  if (minutes < 2) return "Checked just now.";
  if (minutes < 60) return `Checked ${minutes} minutes ago.`;
  const hours = Math.round(minutes / 60);
  if (hours < 36) return `Checked ${hours} hour${hours === 1 ? "" : "s"} ago.`;
  return `Checked ${Math.round(hours / 24)} days ago.`;
}

/** The bar under the header when a newer CLIPFORGE is out. "Not now" hides it until the next version. */
export function UpdateNotice() {
  const { can } = useAuth();
  const { data } = useResource<UpdateStatus>(can("admin") ? "/updates" : null, { poll: 30 * 60_000 });
  const [dismissed, setDismissed] = useState<string | null>(null);
  useEffect(() => {
    try {
      setDismissed(localStorage.getItem(DISMISSED));
    } catch {
      /* storage may be unavailable */
    }
  }, []);
  const app = data?.app;
  if (!app?.newer || !app.latest || dismissed === app.latest) return null;
  const latest = app.latest;
  return (
    <div role="status" className="flex items-center gap-2 border-b border-primary/20 bg-primary-soft px-4 py-2 text-[13px] font-medium text-primary sm:px-6">
      <ArrowUpCircle className="size-4 shrink-0" aria-hidden />
      <span className="min-w-0 truncate">CLIPFORGE {latest} is out. You have {app.current}.</span>
      <Link href="/settings#advanced" className="ml-auto shrink-0 underline underline-offset-2 hover:opacity-80">What&apos;s new</Link>
      {app.installer_url && (
        <a href={app.installer_url} className="shrink-0 underline underline-offset-2 hover:opacity-80">Download</a>
      )}
      <button aria-label="Not now" title="Not now: hide until the next version" onClick={() => {
        try {
          localStorage.setItem(DISMISSED, latest);
        } catch {
          /* storage may be unavailable */
        }
        setDismissed(latest);
      }} className="-mr-1 shrink-0 rounded-md p-1 transition-colors hover:bg-primary/10">
        <X className="size-3.5" />
      </button>
    </div>
  );
}

/** Settings → Advanced: this version, the newest one, and the daily check. */
export function AppUpdates({ settings, save, editable }: SectionProps) {
  const toast = useToast();
  const { data, setData, error } = useResource<UpdateStatus>("/updates");
  const [checking, setChecking] = useState(false);
  const app = data?.app;

  async function checkNow() {
    setChecking(true);
    try {
      const found = await api<UpdateStatus>("/updates/check", { method: "POST" });
      setData(found);
      if (found.app.error) toast("error", `Couldn't check for a new version: ${found.app.error}`);
      else if (!found.app.newer) toast("success", `You have the newest CLIPFORGE (${found.app.current}).`);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Couldn't check");
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="space-y-3 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[13px] font-semibold text-text">CLIPFORGE {app?.current ?? ""}</p>
          <p className="mt-0.5 text-[12px] text-muted">
            {!data ? (error ? "Couldn't read the version." : "…")
              : app?.newer ? `Version ${app.latest} is out.`
              : app?.error ? `The last check didn't work: ${app.error}`
              : app?.latest ? "This is the newest version." : ""}{" "}
            {data && checkedWhen(data.checked_at)}
          </p>
        </div>
        {editable && (
          <Button size="sm" variant="secondary" loading={checking} icon={<RefreshCw className="size-3.5" />} onClick={checkNow}>
            Check now
          </Button>
        )}
      </div>
      {app?.newer && (
        <div className="space-y-2 rounded-xl border border-primary/25 bg-primary-soft/60 p-3">
          {app.notes && <p className="whitespace-pre-line text-[13px] text-text">{app.notes}</p>}
          <div className="flex flex-wrap items-center gap-2">
            {app.installer_url && (
              <a href={app.installer_url} className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-brand px-3 text-[13px] font-semibold text-white shadow-glow hover:brightness-110">
                <Download className="size-3.5" aria-hidden /> Download CLIPFORGE {app.latest}
              </a>
            )}
            <a href={app.download_page} target="_blank" rel="noreferrer" className="text-[13px] font-medium text-primary hover:underline">
              All downloads
            </a>
          </div>
          <p className="text-[12px] text-muted">
            Close CLIPFORGE, then run the installer over this one: your videos, settings and accounts stay.
            {app.sha256 && <> To check the download, its SHA-256 is <span className="break-all font-mono text-[11px]">{app.sha256}</span>.</>}
          </p>
        </div>
      )}
      <Toggle checked={settings.updates?.check_for_updates ?? true} disabled={!editable}
        onChange={(value) => save("updates", { check_for_updates: value })}
        label="Look for a new version once a day"
        description="Asks GitHub for the newest CLIPFORGE version number and PyPI for yt-dlp's. Nothing about you or your videos is sent, and nothing is installed without you." />
    </div>
  );
}

/** Settings → Sources: the yt-dlp in use, and updating it when sites change. */
export function DownloaderUpdates({ editable }: { editable: boolean }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const { data, setData } = useResource<UpdateStatus>("/updates", { poll: 1500, stopWhen: (s) => !updating(s) });
  const was = useRef(false);
  const tool = data?.downloader;
  const job = data?.job;
  const running = updating(data);

  // Tell how a running update ended (once).
  useEffect(() => {
    if (running) {
      was.current = true;
      return;
    }
    if (!was.current || !job) return;
    was.current = false;
    if (job.status === "completed") toast("success", job.label);
    else if (job.status === "failed") {
      toast("error", job.error?.message ?? "The downloader wasn't updated.",
        job.fix ? { help: { steps: job.fix.what, action: job.fix.action ?? undefined } } : undefined);
    }
  }, [running, job, toast]);

  async function run(path: string, then: (status: UpdateStatus) => void) {
    setBusy(true);
    try {
      const status = await api<UpdateStatus>(path, { method: "POST" });
      setData(status);
      then(status);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work");
    } finally {
      setBusy(false);
    }
  }

  const update = () => run("/updates/downloader", () => {
    was.current = true; // the answer holds the queued job, so the page follows it from here
  });
  const useBuiltIn = () => run("/updates/downloader/built-in", (status) => {
    toast("success", `Downloads use the built-in yt-dlp (${status.downloader.built_in}) again.`, {
      undo: async () => {
        // The updated copy is still on this PC; updating again picks it straight back up.
        const back = await api<UpdateStatus>("/updates/downloader", { method: "POST" });
        setData(back);
        was.current = true;
      },
    });
  });

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[13px] font-semibold text-text">Downloader (yt-dlp)</p>
          <p className="mt-0.5 text-[12px] text-muted">
            {tool ? <>In use: <span className="font-medium text-text">{tool.in_use ?? "not installed"}</span>
              {tool.updated ? ` (updated; ${tool.built_in} came with CLIPFORGE)` : " (came with CLIPFORGE)"}
              {tool.newer && tool.latest ? `. ${tool.latest} is out.` : tool.latest ? ". This is the newest." : "."}</> : "…"}
          </p>
        </div>
        {editable && (
          <div className="flex shrink-0 flex-wrap gap-2">
            {tool?.updated && !running && (
              <Button size="sm" variant="ghost" disabled={busy} icon={<Undo2 className="size-3.5" />} onClick={useBuiltIn}>
                Use the built-in version
              </Button>
            )}
            <Button size="sm" variant="secondary" loading={busy || running} icon={<Wrench className="size-3.5" />} onClick={update}>
              {running ? "Updating…" : "Update the downloader"}
            </Button>
          </div>
        )}
      </div>
      {running && job && (
        <div className="space-y-1">
          <ProgressBar value={job.progress} />
          <p className="text-[12px] text-muted">{job.status === "queued" ? "Starting…" : job.label}</p>
        </div>
      )}
      {!running && job?.status === "failed" && (
        <p className="rounded-lg bg-danger-soft px-3 py-2 text-[12px] text-danger">
          The last update didn&apos;t work: {job.error?.message ?? "unknown error"}
          {job.fix?.what && <span className="mt-0.5 block text-text/80">{job.fix.what}</span>}
        </p>
      )}
      <p className="text-[12px] text-muted">
        Sites change how their videos load. When a link that plays in your browser says the video couldn&apos;t be read,
        a newer yt-dlp usually fixes it. Updates come from PyPI, must match their published checksum and are tried
        before they&apos;re used; the copy that came with CLIPFORGE stays as the fallback.
      </p>
    </div>
  );
}
