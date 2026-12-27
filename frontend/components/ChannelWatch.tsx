"use client";

import { RefreshCw, TrendingUp } from "lucide-react";
import { useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Card, Field, Input, SectionHeader, Toggle } from "@/components/ui";
import { api, timeAgo } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { AutomationSettings, AutomationStatus } from "@/lib/types";

/** 0.9.0: every new long video on the owner's channel becomes clips by itself. */
export function OwnChannel({ settings: s, state, admin, save, onChanged }: {
  settings: AutomationSettings; state: AutomationStatus["own_channel"]; admin: boolean; save: (patch: Partial<AutomationSettings>) => void; onChanged: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  async function look() {
    setBusy(true);
    try {
      await api("/automation/own-channel", { method: "POST" });
      toast("info", "Looking at your channel. New videos appear in My Videos.");
      window.setTimeout(onChanged, 8000);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not look");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card className="mb-6 p-5">
      <Toggle checked={s.new_uploads ?? false} disabled={!admin} onChange={(v) => save({ new_uploads: v })} label="My new videos become clips by themselves"
        description="Every half hour CLIPFORGE looks at your channel. A new long video is turned into clips on its own, also when everything below is off." />
      {s.new_uploads && (
        <div className="mt-4 space-y-3 border-t border-border pt-4">
          <div className="grid gap-4 sm:grid-cols-[1fr_200px_auto] sm:items-end">
            <Field label="Your channel" hint="empty: your connected YouTube channel"><Input key={s.own_channel} defaultValue={s.own_channel ?? ""} disabled={!admin} placeholder="youtube.com/@yourchannel"
              onBlur={(e) => { const v = e.target.value.trim(); if (v !== (s.own_channel ?? "")) save({ own_channel: v }); }} /></Field>
            <Field label="Only videos from (minutes)"><Input key={s.new_uploads_min_minutes} type="number" min={1} max={120} disabled={!admin} defaultValue={s.new_uploads_min_minutes ?? 4}
              onBlur={(e) => { const v = Math.round(Number(e.target.value)); if (v >= 1 && v <= 120 && v !== s.new_uploads_min_minutes) save({ new_uploads_min_minutes: v }); }} /></Field>
            {admin && <Button variant="secondary" loading={busy} icon={<RefreshCw className="size-4" />} onClick={() => void look()}>Look now</Button>}
          </div>
          <p className="text-[12px] text-muted">{state?.looked_at ? `Watching ${state.name || state.channel}. Last look ${timeAgo(state.looked_at)}. Videos that were already there are left alone.` : "The first look only remembers what is already there; from then on every new video is used."}</p>
        </div>
      )}
    </Card>
  );
}

type Strong = { id: string; title: string; url: string; channel: string; views: number; times: number; why: string[]; seconds: number | null };
type Side = { strong: Strong[]; shared: string[] };
type Looked = { links?: string[]; report?: { made_at: string; videos: Side; shorts: Side; channels: { link: string; name?: string; error?: string; usual_videos?: number | null; usual_shorts?: number | null }[] } };

/** 0.9.0: which videos of other channels did far better than usual, and what they have in common. */
export function WhatWorks({ editor }: { editor: boolean }) {
  const toast = useToast();
  const [asked, setAsked] = useState<string | null>(null);
  const { data } = useResource<Looked>("/automation/channels", { poll: asked !== null ? 5000 : undefined });
  const [text, setText] = useState<string | null>(null);
  const [tab, setTab] = useState<"videos" | "shorts">("shorts");
  const report = data?.report;
  const waiting = asked !== null && (report?.made_at ?? "") === asked;
  const value = text ?? (data?.links ?? []).join("\n");
  const side = report?.[tab];

  async function look() {
    try {
      await api("/automation/channels", { body: { links: value.split(/[\s,]+/).filter(Boolean).slice(0, 6) } });
      setAsked(report?.made_at ?? "");
      window.setTimeout(() => setAsked(null), 180_000);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not look");
    }
  }
  return (
    <Card className="mb-6 p-5">
      <SectionHeader title="What works for others" description="Paste up to 6 channels like yours. CLIPFORGE shows which of their videos did far better than usual, and what those have in common." />
      {editor && (
        <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:items-start">
          <textarea aria-label="Links of channels" rows={2} value={value} onChange={(e) => setText(e.target.value)} placeholder={"youtube.com/@channel\nyoutube.com/@another"}
            className="w-full rounded-lg border border-border bg-surface px-3 py-2 text-[13px] outline-none focus:border-primary" />
          <Button loading={waiting} disabled={!value.trim()} icon={<TrendingUp className="size-4" />} onClick={() => void look()}>Look</Button>
        </div>
      )}
      {report && (
        <div className="mt-4 space-y-3">
          {report.channels.filter((c) => c.error).map((c) => <p key={c.link} className="text-[13px] text-danger">{c.link}: {c.error}</p>)}
          <div className="flex items-center gap-1.5">
            {(["shorts", "videos"] as const).map((t) => <button key={t} type="button" aria-pressed={tab === t} onClick={() => setTab(t)}
              className={`rounded-full border px-3 py-1 text-[13px] font-medium ${tab === t ? "border-primary bg-primary-soft text-primary" : "border-border text-muted"}`}>{t === "shorts" ? "Shorts" : "Long videos"}</button>)}
            <span className="ml-auto text-[12px] text-muted">{timeAgo(report.made_at)}</span>
          </div>
          {side && side.shared.length > 0 && <ul className="space-y-1 rounded-xl bg-primary-soft p-3 text-[13px]">{side.shared.map((x) => <li key={x}>{x}</li>)}</ul>}
          {side?.strong.length ? (
            <ul className="divide-y divide-border">
              {side.strong.slice(0, 12).map((v) => (
                <li key={v.id} className="flex items-center gap-3 py-2 text-[13px]">
                  <span className="w-12 shrink-0 text-right font-semibold tabular-nums text-primary">{v.times}×</span>
                  <span className="min-w-0 flex-1"><a href={v.url} target="_blank" rel="noreferrer" className="block truncate hover:text-primary" dir="auto">{v.title}</a>
                    <span className="block truncate text-[12px] text-muted">{v.channel} · {v.views.toLocaleString()} views{v.why.length ? ` · ${v.why.join(", ")}` : ""}</span></span>
                </li>
              ))}
            </ul>
          ) : <p className="text-[13px] text-muted">Nothing here did far better than usual, or there are too few videos to say.</p>}
          <p className="text-[12px] text-faint">“3×” means three times the usual views of that channel. Take the idea, not the video.</p>
        </div>
      )}
    </Card>
  );
}
