"use client";

import clsx from "clsx";
import { Download, PenTool, Shuffle, WandSparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { finished, useOptions } from "@/components/editor/state";
import { useToast } from "@/components/toast";
import { Button, Field, Input, LinkButton, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";

/** Opens a new project in the editor. */
export function useHandEdit() {
  const router = useRouter();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const open = async (body: object, then = "") => {
    setBusy(true);
    try {
      const p = await api<{ id: string }>("/editor/projects", { body });
      router.push(`/editor/${p.id}${then}`);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
      setBusy(false);
    }
  };
  return { busy, open };
}

type Shape = { url: string; asset_id: string; studio_id: string | null } | null;
type Cover = { design: string | null; headline: string; choice: number; by_hand: boolean; tall: Shape; wide: Shape };

/** The thumbnail of a clip: made with one click, changed with another. It goes out with the video by itself. */
export function ThumbnailPanel({ clipId, onChanged }: { clipId: string; onChanged: () => void }) {
  const toast = useToast();
  const options = useOptions();
  const [cover, setCover] = useState<Cover | null>(null);
  const [headline, setHeadline] = useState("");
  const [busy, setBusy] = useState("");
  const load = useCallback(() => api<Cover>(`/editor/clips/${clipId}/thumbnail`).then((c) => { setCover(c); setHeadline(c.headline); }, () => setCover({ design: null, headline: "", choice: 0, by_hand: false, tall: null, wide: null })), [clipId]);
  useEffect(() => { void load(); }, [load]);

  async function make(what: string, body: { design?: string; headline?: string; choice?: number }) {
    setBusy(what);
    try {
      const { job_id } = await api<{ job_id: string }>(`/editor/clips/${clipId}/thumbnail`, { body });
      await finished(job_id);
      await load();
      onChanged();
      toast("success", "The thumbnail is on the video. It goes out with it.");
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "The thumbnail couldn't be made.");
    } finally {
      setBusy("");
    }
  }

  if (!cover) return <Skeleton className="mt-4 h-48" />;
  const same = { design: cover.design ?? "", headline, choice: cover.choice };
  return (
    <div className="mt-4 rounded-2xl border border-border bg-surface-2 p-4" data-testid="thumbnail-panel">
      <div className="flex flex-wrap gap-4">
        {cover.tall ? (
          <div className={clsx("flex items-end gap-2 transition-opacity", busy && "opacity-50")}>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={cover.tall.url} alt="Thumbnail, upright" className="w-32 rounded-lg" />
            {/* eslint-disable-next-line @next/next/no-img-element */}
            {cover.wide && <img src={cover.wide.url} alt="Thumbnail, wide" className="hidden w-44 rounded-lg sm:block" />}
          </div>
        ) : <p className="flex w-32 items-center text-[13px] text-muted">No thumbnail yet.</p>}
        <div className="min-w-[220px] flex-1 space-y-3">
          <Field label="Headline" hint="empty: written from the clip"><Input value={headline} maxLength={120} placeholder="*Stars* colour a word" onChange={(e) => setHeadline(e.target.value)} onKeyDown={(e) => e.key === "Enter" && void make("words", same)} /></Field>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" icon={<WandSparkles className="size-3.5" />} loading={busy === "auto" || busy === "words"} disabled={!!busy} onClick={() => void (cover.tall && headline !== cover.headline ? make("words", same) : make("auto", {}))}>{!cover.tall ? "Make the thumbnail" : headline !== cover.headline ? "Use this headline" : "Make a new one"}</Button>
            {cover.tall && <Button size="sm" variant="secondary" icon={<Shuffle className="size-3.5" />} loading={busy === "photo"} disabled={!!busy} onClick={() => void make("photo", { ...same, choice: cover.choice + 1 })}>Another picture</Button>}
            {cover.tall?.studio_id && <LinkButton size="sm" variant="secondary" href={`/editor/${cover.tall.studio_id}`} icon={<PenTool className="size-3.5" />}>Change it by hand</LinkButton>}
            {cover.tall && <a href={`${cover.tall.url}?download=true`} className="inline-flex h-8 items-center gap-1.5 rounded-lg px-2.5 text-[13px] text-muted hover:text-text"><Download className="size-3.5" />Save</a>}
          </div>
          <p className="text-[12px] text-muted">{cover.by_hand ? "You chose this one: it stays when the clip is made again." : "It goes out together with the video, on every platform that allows a thumbnail."}</p>
        </div>
      </div>
      {options && (
        <div className="mt-4 flex gap-2 overflow-x-auto pb-1" aria-label="Designs">
          {options.designs.map((d) => (
            <button key={d.key} type="button" disabled={!!busy} aria-pressed={cover.design === d.key} title={d.about} onClick={() => void make(d.key, { ...same, design: d.key })}
              className={clsx("w-[72px] shrink-0 overflow-hidden rounded-lg border text-left", cover.design === d.key ? "border-primary ring-2 ring-primary/40" : "border-border hover:border-primary/50", busy === d.key && "animate-pulse")}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img alt="" loading="lazy" src={`/api/editor/designs/${d.key}/tall.jpg`} className="aspect-[9/16] w-full object-cover" />
              <span className="block truncate px-1 py-0.5 text-[10px] text-muted">{d.label}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
