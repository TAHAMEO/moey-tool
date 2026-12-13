"use client";

import { Check, Clapperboard, FolderInput, Zap } from "lucide-react";
import Link from "next/link";
import { memo, useCallback, useState } from "react";
import { AccessBadge, StatusBadge } from "@/components/status";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, LinkButton, Modal, PageHeader, Skeleton, Tabs } from "@/components/ui";
import { BatchesPanel, FolderBatchDialog } from "@/components/videos/FolderBatch";
import { api, timeAgo } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AllSettings, ForcePublishResult, ProjectSummary } from "@/lib/types";
import { useInSteps } from "@/lib/useInSteps";

type Filter = "all" | "active" | "ready" | "published" | "attention";

const FILTERS: Record<Filter, (p: ProjectSummary) => boolean> = {
  all: () => true,
  active: (p) => ["queued", "running", "publishing", "waiting"].includes(p.status),
  ready: (p) => ["ready", "completed", "awaiting_approval"].includes(p.status),
  published: (p) => ["published", "partially_published", "scheduled"].includes(p.status),
  attention: (p) => ["failed", "access_required", "unavailable", "awaiting_approval"].includes(p.status),
};

export default function VideosPage() {
  const { can } = useAuth();
  const { data: settings } = useResource<AllSettings>("/settings");
  // Force publish switches the setting on, which only an admin may do; editors can use it once it's on.
  const canForce = can("admin") || (can("editor") && Boolean(settings?.publishing.force_publish));
  const [batch, setBatch] = useState<string | null>(null);
  const [folderDialog, setFolderDialog] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const { data, error, loading, reload } = useResource<ProjectSummary[]>(`/projects?limit=200${batch ? `&batch_id=${batch}` : ""}`, { poll: 8000 });
  const [filter, setFilter] = useState<Filter>("all");
  const toast = useToast();
  // Force publish whole videos: pick them here, every clip of each goes out now.
  const [selecting, setSelecting] = useState(false);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [confirm, setConfirm] = useState(false);
  const [forcing, setForcing] = useState(false);
  const pickable = (p: ProjectSummary) => p.clips > 0;
  const toggle = useCallback((id: string) => {
    setPicked((prev) => { const next = new Set(prev); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  }, []);
  function stopSelecting() { setSelecting(false); setPicked(new Set()); }
  async function forcePublish() {
    setForcing(true);
    try {
      const res = await api<ForcePublishResult>("/packages/force-publish", {
        method: "POST", body: { project_ids: [...picked], turn_on: true },
      });
      const skipped = res.skipped.length ? ` ${res.skipped.length} skipped: ${[...new Set(res.skipped.map((s) => s.reason))].join(" ")}` : "";
      toast(res.started.length ? "success" : "error",
        res.started.length ? `Force publishing ${res.started.length} post${res.started.length === 1 ? "" : "s"}.${skipped}` : `Nothing was started.${skipped}`);
      setConfirm(false);
      stopSelecting();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not force publish");
    } finally {
      setForcing(false);
    }
  }
  const items = (data ?? []).filter(FILTERS[filter]);
  const drawn = useInSteps(items.length);
  const count = (f: Filter) => (data ?? []).filter(FILTERS[f]).length;

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <PageHeader title="My Videos" description="Every source you've sent, the clips made from it, and where they were published."
        action={can("editor") ? (
          <div className="flex flex-wrap gap-2">
            {canForce && <Button variant="secondary" icon={<Zap className="size-4" />} onClick={() => (selecting ? stopSelecting() : setSelecting(true))}>
              {selecting ? "Cancel" : "Force publish"}
            </Button>}
            <Button icon={<FolderInput className="size-4" />} onClick={() => setFolderDialog(true)}>Process a folder</Button>
          </div>
        ) : undefined} />
      {selecting && (
        <Card className="sticky top-2 z-10 mb-4 flex flex-wrap items-center gap-2 p-3 text-[13px]">
          <Zap className="size-4 text-warning" />
          <span className="font-medium">Force publish</span>
          <span className="text-muted">{picked.size ? `${picked.size} video${picked.size === 1 ? "" : "s"} selected` : "tap the videos to publish all their clips now — no schedule, no daily limit"}</span>
          <div className="ml-auto flex flex-wrap gap-2">
            <Button size="sm" variant="ghost" onClick={() => setPicked(new Set(items.filter(pickable).map((p) => p.id)))}>Select all</Button>
            <Button size="sm" icon={<Zap className="size-3.5" />} disabled={!picked.size} onClick={() => setConfirm(true)}>
              Force publish {picked.size || ""}
            </Button>
          </div>
        </Card>
      )}
      <Modal open={confirm} onClose={() => setConfirm(false)} title="Force publish now?"
        footer={<><Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button>
          <Button loading={forcing} icon={<Zap className="size-3.5" />} onClick={forcePublish}>Publish now</Button></>}>
        <p className="text-sm text-muted">
          Every clip of the {picked.size} video{picked.size === 1 ? "" : "s"} you picked goes out right away to its platforms, ahead of
          everything else — no schedule, no daily limit. Clips already published, or that failed their quality checks, are skipped.
          If a platform's own limit is reached (YouTube's daily quota, Instagram's 24-hour limit), the rest wait for the reset and
          then go out by themselves. This also switches Force publish on.
        </p>
      </Modal>
      <BatchesPanel refreshKey={refreshKey} onFilter={setBatch} activeFilter={batch} />
      <FolderBatchDialog open={folderDialog} onClose={() => setFolderDialog(false)} onStarted={() => setRefreshKey((k) => k + 1)} />
      <Tabs value={filter} onChange={setFilter} tabs={[
        { value: "all", label: "All", count: count("all") }, { value: "active", label: "In progress", count: count("active") },
        { value: "ready", label: "Ready", count: count("ready") }, { value: "published", label: "Published", count: count("published") },
        { value: "attention", label: "Needs attention", count: count("attention") },
      ]} />
      {!data && error && <ErrorState title="Couldn't load your videos" message={error} onRetry={reload} />}
      {loading && (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
          {Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="aspect-[3/4]" />)}
        </div>
      )}
      {!loading && data && items.length === 0 && (
        <EmptyState icon={<Clapperboard className="size-5" />} title="Nothing here yet"
          description="Paste a YouTube or Instagram link in Brain Chat and your clips will appear here."
          action={<LinkButton href="/?focus=1" size="sm">Make Shorts from a link</LinkButton>} />
      )}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        {items.slice(0, drawn).map((p) => (
          <VideoCard key={p.id} p={p} selecting={selecting} picked={picked.has(p.id)} pickable={pickable(p)} onPick={toggle} />
        ))}
      </div>
    </div>
  );
}

/**
 * One video in the grid. My Videos shows up to 200 and asks for changes every 8 seconds: a card renders
 * again only when what it shows changed, and the first cards are drawn before the rest (useInSteps), so
 * the page opens and stays quick with a long history.
 */
const VideoCard = memo(function VideoCard({ p, selecting, picked, pickable, onPick }: {
  p: ProjectSummary; selecting: boolean; picked: boolean; pickable: boolean; onPick: (id: string) => void;
}) {
  return (
    <Link href={`/videos/${p.id}`}
      onClick={(e) => { if (selecting) { e.preventDefault(); if (pickable) onPick(p.id); } }}
      aria-pressed={selecting ? picked : undefined}
      data-video-card
      className={`group animate-fade-up overflow-hidden rounded-2xl border bg-surface shadow-card transition-[border-color,box-shadow,transform] duration-200 hover:-translate-y-0.5 hover:border-primary/40 hover:shadow-pop ${
        picked ? "border-primary ring-2 ring-primary/40" : "border-border"} ${selecting && !pickable ? "opacity-40" : ""}`}>
      <div className="thumb-placeholder relative aspect-[3/4] overflow-hidden">
        {selecting && pickable && (
          <span className={`absolute right-2 top-2 z-[1] flex size-6 items-center justify-center rounded-full border-2 ${
            picked ? "border-transparent bg-brand text-white shadow-glow" : "border-white bg-black/30 backdrop-blur-sm"}`}>
            {picked && <Check className="size-4" />}
          </span>
        )}
        {p.thumbnail_url
          ? <img src={p.thumbnail_url} alt="" loading="lazy" decoding="async" className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.03]" />
          : <div className="flex size-full items-center justify-center">
              <span className="flex size-14 items-center justify-center rounded-full bg-surface/70 text-primary shadow-card ring-1 ring-border backdrop-blur"><Clapperboard className="size-6" /></span>
            </div>}
        <div className="absolute left-2 top-2"><StatusBadge label={p.status_label} status={p.status} /></div>
      </div>
      <div className="p-3">
        <p className="line-clamp-2 text-[13px] font-medium leading-snug group-hover:text-primary">{p.title}</p>
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <AccessBadge state={p.source?.access_status} />
          <span className="text-[11px] text-faint">{p.clips} clip{p.clips === 1 ? "" : "s"} · {timeAgo(p.created_at)}</span>
        </div>
      </div>
    </Link>
  );
}, (a, b) => a.selecting === b.selecting && a.picked === b.picked && a.pickable === b.pickable && a.onPick === b.onPick
  && a.p.id === b.p.id && a.p.title === b.p.title && a.p.thumbnail_url === b.p.thumbnail_url && a.p.status === b.p.status
  && a.p.status_label === b.p.status_label && a.p.clips === b.p.clips && a.p.created_at === b.p.created_at
  && timeAgo(a.p.created_at) === timeAgo(b.p.created_at) // "3 min ago" still moves on
  && a.p.source?.access_status === b.p.source?.access_status);
