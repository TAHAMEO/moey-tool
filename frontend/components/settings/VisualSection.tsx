"use client";

import { useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Input, Toggle } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { VisualSettings } from "@/lib/types";
import { Advanced, NumberField, Row, SettingsSection, type SectionProps } from "./shared";

/** Split-screen and B-roll. 0.7.20: zooms and pacing come with the editing style. */
export function VisualSection({ settings, save, editable }: SectionProps) {
  const v = settings.visual;
  const set = (patch: Partial<VisualSettings>) => save("visual", patch);
  return (
    <SettingsSection id="visual" title="Split-screen and B-roll"
      description="Zooms and pacing come with the editing style. Ask per video in Brain Chat too: “with b-roll”, “split screen”.">
      <Row className="space-y-4">
        <Toggle checked={v.split_screen === "auto"} disabled={!editable} onChange={(x) => set({ split_screen: x ? "auto" : "off" })}
          label="Split-screen for two people" description="When two people are on screen together for most of a clip, each gets half of the vertical frame, with captions on the divider." />
        {v.split_screen === "auto" && (
          <Toggle checked={v.split_follow ?? true} disabled={!editable} onChange={(x) => set({ split_follow: x })}
            label="Follow who is talking" description="The picture goes to the person who talks, shows both, comes closer and catches the listener's reaction. Off: both halves stay the whole time." />
        )}
        <Toggle checked={v.broll_free ?? false} disabled={!editable} onChange={(x) => set({ broll_free: x })}
          label="B-roll from free photo collections (no key)" description="When a clip names a thing that can be photographed (coffee, a bridge, a city, the moon), its photo is looked up on Wikimedia Commons, NASA and Openverse and shown with a slow camera move. Only public-domain and CC0 pictures. Only the searched word is sent. Check the clip before you post it: a search can pick the wrong picture." />
        <Toggle checked={v.broll} disabled={!editable} onChange={(x) => set({ broll: x })}
          label="B-roll from my media library" description="Cutaways that match what is being said, from clips you uploaded and hold the rights to. The voice keeps playing underneath." />
        <Toggle checked={v.broll_stock ?? false} disabled={!editable} onChange={(x) => set({ broll_stock: x })}
          label="B-roll from Pexels (free stock videos)" description="Each clip's key words are searched on Pexels and matching videos are downloaded once and cut in. Pexels' licence allows free use without credit. Needs your free Pexels API key (pexels.com/api)." />
        {v.broll_stock && <StockKey editable={editable} />}
      </Row>
      <Advanced>
        <NumberField label="Most of the clip covered by B-roll" value={Math.round(v.broll_max_share * 100)} min={5} max={60} suffix="%" disabled={!editable} onCommit={(x) => set({ broll_max_share: x / 100 })} />
        <NumberField label="How closely B-roll must match (0–1)" value={v.broll_min_match} min={0.2} max={0.95} step={0.05} disabled={!editable} onCommit={(x) => set({ broll_min_match: x })} />
        <Toggle checked={v.broll_prompts} disabled={!editable} onChange={(x) => set({ broll_prompts: x })}
          label="Suggest B-roll ideas" description="Lists moments that would benefit from a visual you don't have yet, with a short search prompt. Nothing is generated." />
      </Advanced>
    </SettingsSection>
  );
}

function StockKey({ editable }: { editable: boolean }) {
  const toast = useToast();
  const { data, reload } = useResource<{ set: boolean; hint: string | null }>("/settings/stock-key");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  async function save(value: string) {
    setBusy(true);
    try {
      await api("/settings/stock-key", { method: "PUT", body: { api_key: value } });
      toast("success", value ? "Pexels key saved (encrypted)." : "Pexels key removed.");
      setKey("");
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save the key");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="flex flex-wrap items-end gap-2 rounded-xl border border-border p-3">
      <label className="min-w-[240px] flex-1 text-[13px] font-medium">
        Pexels API key {data?.set && <span className="font-normal text-success">· saved {data.hint}</span>}
        <Input type="password" autoComplete="off" value={key} disabled={!editable} placeholder={data?.set ? "Replace the saved key" : "Paste your key"}
          onChange={(e) => setKey(e.target.value)} className="mt-1" />
      </label>
      <Button size="sm" disabled={!editable || !key.trim()} loading={busy} onClick={() => save(key.trim())}>Save key</Button>
      {data?.set && <Button size="sm" variant="ghost" disabled={!editable} onClick={() => save("")}>Remove</Button>}
    </div>
  );
}
