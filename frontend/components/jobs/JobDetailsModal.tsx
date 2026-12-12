"use client";

import clsx from "clsx";
import { Check, CircleDashed, FolderOpen, Loader2, Pause, X } from "lucide-react";
import { useState } from "react";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Modal, Skeleton } from "@/components/ui";
import { api, formatBytes } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { JobDetails } from "@/lib/types";

export function duration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 1) return "under 1 s";
  if (seconds < 60) return `${Math.round(seconds)} s`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  if (m < 60) return s ? `${m} min ${s} s` : `${m} min`;
  const h = Math.floor(m / 60);
  return `${h} h ${m % 60} min`;
}

function StepIcon({ status }: { status: string }) {
  if (status === "completed") return <Check className="size-3.5 text-success" aria-label="Done" />;
  if (status === "running") return <Loader2 className="size-3.5 animate-spin text-primary" aria-label="Running" />;
  if (status === "paused") return <Pause className="size-3.5 text-warning" aria-label="Paused" />;
  if (status === "failed" || status === "cancelled") return <X className="size-3.5 text-danger" aria-label={status === "failed" ? "Failed" : "Stopped"} />;
  return <CircleDashed className="size-3.5 text-faint" aria-label="Not started" />;
}

/** "Details" of a job: how long each step took, its log, the files it made, and Open folder. */
export function JobDetailsModal({ jobId, open, onClose }: { jobId: string; open: boolean; onClose: () => void }) {
  const { data, error, reload } = useResource<JobDetails>(open ? `/jobs/${jobId}/details` : null, { poll: open ? 5000 : 0 });
  const toast = useToast();
  const [opening, setOpening] = useState(false);

  async function openFolder() {
    setOpening(true);
    try {
      await api(`/jobs/${jobId}/open-folder`, { method: "POST" });
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Couldn't open the folder");
    } finally {
      setOpening(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Details" wide footer={data?.can_open_folder ? (
      <Button variant="secondary" icon={<FolderOpen className="size-4" />} loading={opening} onClick={openFolder}>Open folder</Button>
    ) : undefined}>
      {!data && error && <ErrorState compact title="Couldn't load the details" message={error} onRetry={reload} />}
      {!data && !error && <div className="space-y-2"><Skeleton className="h-6" /><Skeleton className="h-6" /><Skeleton className="h-24" /></div>}
      {data && (
        <div className="space-y-5">
          <section>
            <h4 className="text-[13px] font-semibold">Steps{data.seconds ? <span className="font-normal text-muted"> · {duration(data.seconds)} in all</span> : null}</h4>
            <ol className="mt-2 divide-y divide-border rounded-xl border border-border">
              {data.steps.map((step) => (
                <li key={step.key} className="flex items-center gap-2.5 px-3 py-2 text-[13px]">
                  <StepIcon status={step.status} />
                  <span className="min-w-0 flex-1 truncate">{step.label}</span>
                  {step.attempts > 1 && <span className="text-[11px] text-warning">{step.attempts} tries</span>}
                  <span className="shrink-0 tabular-nums text-muted">{step.status === "queued" ? "waiting" : duration(step.seconds)}</span>
                </li>
              ))}
              {!data.steps.length && <li className="px-3 py-2 text-[13px] text-muted">No steps have started yet.</li>}
            </ol>
          </section>
          <section>
            <h4 className="text-[13px] font-semibold">Files<span className="font-normal text-muted"> · {formatBytes(data.total_bytes)}</span></h4>
            <ul className="mt-2 grid grid-cols-1 gap-1 text-[13px] sm:grid-cols-2">
              {data.files.map((file) => (
                <li key={file.kind} className="flex justify-between gap-2 rounded-lg bg-surface-2 px-3 py-1.5">
                  <span className="truncate">{file.label}{file.count > 1 ? ` (${file.count})` : ""}</span>
                  <span className="shrink-0 tabular-nums text-muted">{formatBytes(file.bytes)}</span>
                </li>
              ))}
              {!data.files.length && <li className="text-muted">No files yet.</li>}
            </ul>
          </section>
          <section>
            <h4 className="text-[13px] font-semibold">Log</h4>
            <ol className="mt-2 max-h-64 overflow-y-auto rounded-xl border border-border bg-surface-2/60 px-3 py-2 font-mono text-[11.5px] leading-relaxed">
              {data.events.map((event) => (
                <li key={event.id} className={clsx(event.level === "error" ? "text-danger" : event.level === "warning" ? "text-warning" : "text-muted")}>
                  <span className="text-faint">{new Date(event.at).toLocaleTimeString()}</span>{" "}
                  {event.step && <span className="text-faint">[{event.step}] </span>}
                  {event.message}
                </li>
              ))}
              {!data.events.length && <li className="text-muted">Nothing logged yet.</li>}
            </ol>
          </section>
        </div>
      )}
    </Modal>
  );
}
