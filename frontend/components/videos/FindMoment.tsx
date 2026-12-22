"use client";

import { Play, Scissors, Search } from "lucide-react";
import { useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Input } from "@/components/ui";
import { api } from "@/lib/api";

type Moment = { start_s: number; end_s: number; score: number; match: string; text: string };
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** 0.8.0: "find the part where …": the passages of this video closest to what you type. */
export function FindMoment({ projectId, onPlay, onChanged }: { projectId: string; onPlay: (a: number, b: number) => void; onChanged: () => void }) {
  const toast = useToast();
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Moment[] | null>(null);
  const [busy, setBusy] = useState("");

  async function find(e: React.FormEvent) {
    e.preventDefault();
    if (query.trim().length < 2) return;
    setBusy("find");
    try {
      setFound((await api<{ moments: Moment[] }>(`/projects/${projectId}/find`, { body: { query: query.trim() } })).moments);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not search this video");
    } finally {
      setBusy("");
    }
  }
  async function make(m: Moment) {
    setBusy(String(m.start_s));
    try {
      await api(`/projects/${projectId}/clips`, { body: { start_s: m.start_s, end_s: m.end_s } });
      toast("success", `Making a clip of ${clock(m.start_s)}–${clock(m.end_s)}.`);
      setFound((list) => list?.filter((x) => x !== m) ?? null);
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not make the clip");
    } finally {
      setBusy("");
    }
  }

  return (
    <div>
      <form onSubmit={find} className="flex gap-2">
        <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Find the part where they talk about…" aria-label="Find a moment in this video" />
        <Button type="submit" variant="secondary" loading={busy === "find"} disabled={query.trim().length < 2} icon={<Search className="size-4" />}>Find</Button>
      </form>
      {found && !found.length && <p className="mt-2 text-[13px] text-muted">Nothing like that is said in this video. Try other words.</p>}
      {found && found.length > 0 && (
        <ul className="mt-3 divide-y divide-border rounded-xl border border-border">
          {found.map((m) => (
            <li key={m.start_s} className="flex flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2.5">
              <span className="font-mono text-[12px] tabular-nums text-muted">{clock(m.start_s)}–{clock(m.end_s)}</span>
              <p className="min-w-48 flex-1 text-[13px] leading-snug">{m.match}</p>
              <span className="flex gap-1.5">
                <Button size="sm" variant="ghost" icon={<Play className="size-3.5" />} onClick={() => onPlay(m.start_s, m.end_s)}>Play</Button>
                <Button size="sm" variant="secondary" icon={<Scissors className="size-3.5" />} loading={busy === String(m.start_s)} onClick={() => void make(m)}>Make a clip</Button>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
