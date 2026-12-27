"use client";

import clsx from "clsx";
import { HeartPulse, Link2, RefreshCw, Upload } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Spark } from "@/components/doctor/RetentionChart";
import { Report } from "@/components/doctor/Report";
import { clock, whole, type Checkup, type Overview } from "@/components/doctor/types";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, Field, Input, PageHeader, ProgressBar, SectionHeader, Skeleton } from "@/components/ui";
import { api, uploadMedia } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";

/** 0.8.8: Shorts that got stuck, the second people left, and a better cut of the same clip. */
export default function DoctorPage() {
  const toast = useToast();
  const { can } = useAuth();
  const editable = can("editor");
  const [looking, setLooking] = useState(false);
  const { data, error, reload } = useResource<Overview>("/doctor", { poll: looking ? 2500 : 20000 });
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [url, setUrl] = useState("");
  const [progress, setProgress] = useState<number | null>(null);
  const file = useRef<HTMLInputElement>(null);

  useEffect(() => setLooking(Boolean(data?.looking)), [data?.looking]);
  useEffect(() => { setOpen(new URLSearchParams(window.location.search).get("id")); }, []);
  const show = (id: string | null) => {
    setOpen(id);
    window.history.replaceState(null, "", id ? `/doctor?id=${id}` : "/doctor");
  };

  async function look() {
    setBusy(true);
    try {
      await api("/doctor/scan", { body: {} });
      setLooking(true);
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(false);
    }
  }
  async function add(body: { url?: string; asset_id?: string }) {
    setBusy(true);
    try {
      const made = await api<Checkup>("/doctor", { body });
      setUrl("");
      setAdding(false);
      reload();
      show(made.id);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(false);
    }
  }
  async function take(chosen?: File | null) {
    if (!chosen) return;
    setProgress(0);
    try {
      await add({ asset_id: (await uploadMedia(chosen, setProgress)).asset_id });
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Upload failed");
    } finally {
      setProgress(null);
    }
  }

  const rows = data?.checkups ?? [];
  const chosen = open && rows.some((r) => r.id === open) ? open : rows[0]?.id ?? null;
  const byHand = editable && (adding || (data && !data.connected && rows.length === 0));
  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <PageHeader title="Clip Doctor" description="Some Shorts get stuck. This finds the second where people left, says why, and makes a better cut. You decide whether it is posted."
        action={editable && data ? (
          <div className="flex flex-wrap gap-2">
            {!byHand && <Button variant="secondary" icon={<Link2 className="size-4" />} onClick={() => setAdding(true)}>Check one Short</Button>}
            {data.connected && <Button icon={<RefreshCw className="size-4" />} loading={busy || data.looking} onClick={look}>{data.looking ? "Looking" : "Look through my channel"}</Button>}
          </div>
        ) : undefined} />
      {error && !data && <ErrorState title="Couldn't load Clip Doctor" message={error} onRetry={reload} />}
      {!data && !error && <Skeleton className="h-80" />}
      {data?.problem && <div className="mb-5 rounded-xl bg-warning-soft px-4 py-3 text-[14px]">Looking through your channel didn't work: {data.problem}</div>}

      {data && !data.connected && (
        <Card className="mb-6 flex flex-wrap items-center gap-4 p-5">
          <p className="min-w-64 flex-1 text-[14px]">Connect your YouTube channel, and I find the stuck Shorts by myself and read YouTube's graph for each one.</p>
          <Link href="/settings#connections" className="rounded-xl bg-brand px-4 py-2 text-[14px] font-semibold text-white">Connect YouTube</Link>
        </Card>
      )}

      {byHand && (
        <Card className="mb-6 p-5">
          <SectionHeader title="Check one Short" description="Paste its YouTube link, or add its video file. Only your own Shorts." />
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Link" className="min-w-64 flex-1"><Input value={url} placeholder="https://youtube.com/shorts/…" onChange={(e) => setUrl(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && url.trim()) void add({ url }); }} /></Field>
            <Button icon={<HeartPulse className="size-4" />} disabled={!url.trim()} loading={busy && progress === null} onClick={() => add({ url })}>Check it</Button>
            <Button variant="secondary" icon={<Upload className="size-4" />} disabled={progress !== null} onClick={() => file.current?.click()}>Add a video file</Button>
            <input ref={file} type="file" hidden accept="video/*,.mp4,.mov,.mkv,.webm" onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} />
          </div>
          {progress !== null && <div className="mt-3"><ProgressBar value={progress} /></div>}
        </Card>
      )}

      {data && rows.length === 0 && data.connected && (
        <EmptyState icon={<HeartPulse className="size-5" />} title={data.looked_at ? "No stuck Shorts" : "Nothing checked yet"}
          description={data.looked_at ? `I looked through ${data.last?.shorts ?? 0} Shorts. None is far below what your channel usually gets.` : "I look through your channel once a day. You can also start now."}
          action={editable && !data.looked_at ? <Button icon={<RefreshCw className="size-4" />} loading={busy || data.looking} onClick={look}>Look through my channel</Button> : undefined} />
      )}

      {rows.length > 0 && (
        <div className="grid items-start gap-6 lg:grid-cols-[300px_1fr]">
          <nav aria-label="Shorts that got stuck" className="space-y-2 lg:sticky lg:top-6">
            {rows.map((r) => (
              <button key={r.id} type="button" onClick={() => show(r.id)} aria-current={r.id === chosen ? "true" : undefined}
                className={clsx("block w-full rounded-2xl border px-4 py-3 text-left transition-colors", r.id === chosen ? "border-primary/60 bg-primary-soft" : "border-border bg-surface hover:border-primary/40")}>
                <span className="line-clamp-2 text-[14px] font-medium" dir="auto">{r.title || "Your Short"}</span>
                <span className="mt-1 block text-[12px] text-muted">
                  {r.numbers.views !== undefined ? `${whole(r.numbers.views)} views` : r.platform === "upload" ? "From a file" : "From a link"}
                  {r.leaks[0] && ` · people left at ${clock(r.leaks[0].at)}`}
                </span>
                {r.has_graph && <span className="mt-2 block"><Spark leaks={r.leaks} duration={r.duration_s} /></span>}
                <State row={r} />
              </button>
            ))}
            {data?.looked_at && <p className="px-1 pt-1 text-[12px] text-faint">Last looked {new Date(data.looked_at).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</p>}
          </nav>
          {chosen && <Report key={chosen} id={chosen} editable={editable} onChanged={reload} onGone={() => { show(null); reload(); }} />}
        </div>
      )}
    </div>
  );
}

function State({ row }: { row: Checkup }) {
  const [text, tone] = row.result?.state === "done" ? (row.result.better ? ["The new one did better", "text-success"] : ["The new one didn't do better", "text-muted"])
    : row.new?.state === "posted" ? ["New version posted", "text-success"]
    : row.new?.state === "posting" ? ["Posting", "text-muted"]
    : row.new?.state === "ready" ? ["New version ready to look at", "text-primary"]
    : row.new?.state === "making" ? ["Making the new version", "text-muted"]
    : row.new?.state === "failed" || row.state === "failed" ? ["Needs you", "text-warning"]
    : row.state === "reading" ? ["Listening to it", "text-muted"]
    : row.state === "read" ? (row.verdict === "keep" ? ["The cut is fine", "text-muted"] : row.verdict === "same" || row.verdict === "none" ? ["No better cut found", "text-muted"] : ["Better cut found", "text-primary"])
    : ["Not checked yet", "text-faint"];
  return <span className={clsx("mt-1.5 block text-[12px] font-medium", tone)}>{text}</span>;
}
