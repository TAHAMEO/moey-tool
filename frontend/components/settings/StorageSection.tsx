"use client";

import clsx from "clsx";
import { ArrowRight, ChevronLeft, Folder, FolderPlus, HardDrive } from "lucide-react";
import { useEffect, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Input, Modal, ProgressBar, Skeleton } from "@/components/ui";
import { api, formatBytes } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import { Advanced, NumberField, Row, SettingsSection } from "./shared";

type Place = { path: string; default: boolean; there: boolean; bytes: number; files: number; work_bytes: number; free: number | null; total: number | null };
type Move = { id: string; status: string; label: string; progress: number; error: string | null; result: { files: number; left: number } | null };
type Storage = {
  managed: boolean; browse: boolean; videos: string; clips: string | null; spare: string | null; copies: string | null; keep_free_gb: number;
  default: string; used: Place[]; to_move: { files: number; bytes: number }; move: Move | null;
};
type Drive = { path: string; name: string; free: number; total: number };
type Folders = { path: string; parent: string | null; drives?: Drive[]; drive?: Drive | null; folders: { name: string; path: string }[] };
type Which = "videos" | "clips" | "spare" | "copies";

const ACTIVE = ["queued", "running", "waiting"];

/** 0.10.0: which drive and folder the videos are kept in, and moving them to another one. */
export function StorageSection() {
  const toast = useToast();
  const [moving, setMoving] = useState(false);
  const { data, error, reload, setData } = useResource<Storage>("/storage", { poll: moving ? 2000 : 0 });
  const [choosing, setChoosing] = useState<Which | null>(null);
  const [busy, setBusy] = useState(false);
  const active = Boolean(data?.move && ACTIVE.includes(data.move.status));
  useEffect(() => setMoving(active), [active]);

  async function change(patch: Partial<Record<Which, string | null>> & { keep_free_gb?: number }) {
    setBusy(true);
    try {
      setData(await api<Storage>("/storage", { method: "PUT", body: patch }));
      setChoosing(null);
      toast("success", "Saved. New files go there from now on.");
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change that");
    } finally {
      setBusy(false);
    }
  }
  async function move() {
    setBusy(true);
    try {
      await api("/storage/move", { method: "POST" });
      setMoving(true);
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not start moving");
    } finally {
      setBusy(false);
    }
  }

  if (data && !data.managed) return null;
  const line = (which: Which, title: string, text: string, value: string | null, none: string) => (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="min-w-0">
        <p className="text-[13px] font-semibold">{title}</p>
        <p className="mt-0.5 text-[12px] text-muted">{text}</p>
        <p className={clsx("mt-1 break-all text-[13px]", value ? "font-medium" : "text-faint")}>{value ?? none}</p>
      </div>
      <div className="flex gap-2">
        {value && which !== "videos" && <Button size="sm" variant="ghost" disabled={busy} onClick={() => void change({ [which]: null })}>Remove</Button>}
        <Button size="sm" variant="secondary" disabled={busy} onClick={() => setChoosing(which)}>{value ? "Change" : "Choose"}</Button>
      </div>
    </div>
  );
  return (
    <SettingsSection id="storage" title="Storage" description="Choose the drive and folder where your videos are kept.">
      {!data ? <Row>{error ? <ErrorState compact title="Couldn't load this" message={error} onRetry={reload} /> : <Skeleton className="h-32" />}</Row> : (
        <>
          <Row className="space-y-3">
            {data.used.map((p) => <PlaceView key={p.path} place={p} current={p.path === data.videos} />)}
          </Row>
          {(active || data.to_move.files > 0 || data.move?.status === "failed") && (
            <Row className="space-y-2 bg-primary-soft/50">
              {active && data.move ? (
                <>
                  <p className="text-[13px] font-semibold" aria-live="polite">{data.move.label}</p>
                  <ProgressBar value={data.move.progress} />
                  <p className="text-[12px] text-muted">You can go on working. Each video is removed from the old place only after its copy is complete.</p>
                </>
              ) : (
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <p className="text-[13px] font-semibold">{data.to_move.files} older files ({formatBytes(data.to_move.bytes)}) are still in another place</p>
                    <p className="mt-0.5 text-[12px] text-muted">{data.move?.status === "failed" && data.move.error ? data.move.error : "They keep working where they are. Move them to free that drive."}</p>
                  </div>
                  {data.to_move.files > 0 && <Button size="sm" loading={busy} icon={<ArrowRight className="size-3.5" />} onClick={() => void move()}>Move them now</Button>}
                </div>
              )}
            </Row>
          )}
          <Row>{line("videos", "Keep videos in", "Original videos, finished clips and the files needed while a video is made.", data.videos, "")}</Row>
          <Row>{line("spare", "When that drive is full", "CLIPFORGE goes on in this folder by itself.", data.spare, "Nothing chosen: making videos stops when the drive is full")}</Row>
          <Row>{line("copies", "Also put finished clips here", "Each clip under its own title, in a folder named after the video. These copies are yours: CLIPFORGE never deletes them.", data.copies, "Off")}</Row>
          <Advanced>
            {line("clips", "Keep finished clips somewhere else", "Only the finished clips. The original videos stay in the folder above.", data.clips, "In the same folder as the videos")}
            <NumberField label="Call a drive full when less than this is free" value={data.keep_free_gb} min={1} max={500} suffix="GB" onCommit={(v) => void change({ keep_free_gb: v })} />
          </Advanced>
          <FolderChooser open={choosing !== null} browse={data.browse} busy={busy} onClose={() => setChoosing(null)}
            onChoose={(path) => choosing && void change({ [choosing]: path })}
            standard={choosing === "videos" && data.videos !== data.default ? data.default : null} />
        </>
      )}
    </SettingsSection>
  );
}

function PlaceView({ place, current }: { place: Place; current: boolean }) {
  const mine = place.bytes + place.work_bytes;
  const used = place.total && place.free !== null ? place.total - place.free : 0;
  const share = (n: number) => `${place.total ? Math.max(n > 0 ? 0.6 : 0, (n / place.total) * 100) : 0}%`;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <HardDrive className="size-4 text-muted" aria-hidden />
        <span className="break-all font-medium">{place.path}</span>
        {current && <span className="rounded-full bg-primary-soft px-2 py-0.5 text-[11px] font-medium text-primary">New videos go here</span>}
        {!place.there && <span className="rounded-full bg-danger/10 px-2 py-0.5 text-[11px] font-medium text-danger">Not connected</span>}
        {place.free !== null && <span className="ml-auto tabular-nums text-muted">{formatBytes(place.free)} free of {formatBytes(place.total ?? 0)}</span>}
      </div>
      {place.there && (
        <>
          <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-surface-2" role="img" aria-label={`CLIPFORGE uses ${formatBytes(mine)}, other files ${formatBytes(Math.max(0, used - mine))}`}>
            <span className="bg-primary" style={{ width: share(mine) }} />
            <span className="bg-faint/50" style={{ width: share(Math.max(0, used - mine)) }} />
          </div>
          <p className="mt-1 text-[12px] text-muted">CLIPFORGE: {formatBytes(place.bytes)} of videos in {place.files} files{place.work_bytes > 0 ? `, ${formatBytes(place.work_bytes)} of working files` : ""}</p>
        </>
      )}
    </div>
  );
}

export function FolderChooser({ open, browse, busy, onClose, onChoose, standard }: {
  open: boolean; browse: boolean; busy: boolean; onClose: () => void; onChoose: (path: string) => void; standard: string | null;
}) {
  const toast = useToast();
  const [path, setPath] = useState("");
  const [typed, setTyped] = useState("");
  const [name, setName] = useState<string | null>(null);
  const { data, error, reload } = useResource<Folders>(open && browse ? `/storage/folders?path=${encodeURIComponent(path)}` : null);
  useEffect(() => { if (open) { setPath(""); setTyped(""); setName(null); } }, [open]);
  const go = (to: string) => { setPath(to); setTyped(to); setName(null); };

  async function create() {
    try {
      const made = await api<{ path: string }>("/storage/folders", { method: "POST", body: { path, name } });
      go(made.path);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not make the folder");
    }
  }
  return (
    <Modal open={open} onClose={onClose} title="Choose a folder"
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button disabled={!typed.trim()} loading={busy} onClick={() => onChoose(typed.trim())}>Use this folder</Button></>}>
      <div className="space-y-3">
        <Input value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="D:\Videos" aria-label="Path of the folder" spellCheck={false} />
        {browse && (
          <div className="rounded-xl border border-border">
            <div className="flex items-center gap-2 border-b border-border px-2 py-1.5">
              <Button size="sm" variant="ghost" disabled={!path} icon={<ChevronLeft className="size-4" />} onClick={() => go(data?.parent ?? "")}>Back</Button>
              <span className="min-w-0 flex-1 truncate text-[12px] text-muted">{path || "Drives"}</span>
              {path && <Button size="sm" variant="ghost" icon={<FolderPlus className="size-4" />} onClick={() => setName("")}>New folder</Button>}
            </div>
            {name !== null && (
              <form className="flex gap-2 border-b border-border p-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) void create(); }}>
                <Input autoFocus value={name} onChange={(e) => setName(e.target.value)} placeholder="Name of the folder" aria-label="Name of the new folder" />
                <Button type="submit" disabled={!name.trim()}>Make it</Button>
              </form>
            )}
            <ul className="h-64 overflow-y-auto p-1.5">
              {error && <li className="p-2"><ErrorState compact title="Can't open this" message={error} onRetry={reload} /></li>}
              {!data && !error && <li className="p-2"><Skeleton className="h-24" /></li>}
              {(data?.drives ?? []).map((d) => (
                <li key={d.path}>
                  <button type="button" onClick={() => go(d.path)} className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[13px] hover:bg-surface-2">
                    <HardDrive className="size-4 text-primary" /><span className="font-medium">{d.name}</span>
                    <span className="ml-auto tabular-nums text-muted">{formatBytes(d.free)} free of {formatBytes(d.total)}</span>
                  </button>
                </li>
              ))}
              {(data?.folders ?? []).map((f) => (
                <li key={f.path}>
                  <button type="button" onClick={() => go(f.path)} className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-left text-[13px] hover:bg-surface-2">
                    <Folder className="size-4 text-muted" /><span className="truncate">{f.name}</span>
                  </button>
                </li>
              ))}
              {path && data?.folders.length === 0 && <li className="p-3 text-[13px] text-muted">No folders in here. You can use this one.</li>}
            </ul>
          </div>
        )}
        <p className="text-[12px] text-muted">If the folder already holds other files, CLIPFORGE makes its own folder inside it.</p>
        {standard && <button type="button" onClick={() => onChoose(standard)} className="text-[12px] font-medium text-primary hover:underline">Go back to the standard folder</button>}
      </div>
    </Modal>
  );
}
