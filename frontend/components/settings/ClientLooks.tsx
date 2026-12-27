"use client";

import { Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { LanguageChoice, MusicChoice } from "@/components/videos/TextAndSound";
import { Button, Field, Input, Modal, Select, Textarea } from "@/components/ui";
import { platformName } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { BrandKit, ConnectionsResponse, LibraryItem, StyleCatalog, TemplateCatalog } from "@/lib/types";
import { Row, SettingsSection, type SectionProps } from "./shared";

const EMPTY: BrandKit = { id: "", name: "", accent_color: "", channel_name: "", watermark_library_item_id: null, watermark_position: "top_right", caption_font: "", caption_text_color: "",
  caption_highlight_color: "", template: "", edit_style: "", music: "", caption_language: "", names: [], post_ending: "", accounts: {} };

function Colour({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <Field label={label}>
      {(id) => (
        <div className="flex items-center gap-2">
          <input id={id} type="color" value={value || "#FFFFFF"} onChange={(e) => onChange(e.target.value.toUpperCase())} className="h-10 w-12 cursor-pointer rounded-lg border border-border bg-surface p-1" />
          {value ? <button type="button" className="text-[12px] text-primary hover:underline" onClick={() => onChange("")}>as mine</button> : <span className="text-[12px] text-muted">as mine</span>}
        </div>
      )}
    </Field>
  );
}

/** 0.9.0: a look for each client or channel: colours, logo, captions, music, ending of the post, and its own accounts. */
export function ClientLooks({ settings, save, editable }: SectionProps) {
  const kits = settings.brand.kits ?? [];
  const [kit, setKit] = useState<BrandKit | null>(null);
  return (
    <SettingsSection id="clients" title="Looks for clients" description="One look for each client or channel. Say the name in Brain Chat (“5 clips for Nova Coffee”), choose it on the page of a video, or for one clip under Adjust.">
      {kits.map((k) => (
        <Row key={k.id} className="flex items-center gap-3">
          <span className="size-8 shrink-0 rounded-lg border border-border" style={{ background: k.accent_color || settings.brand.accent_color }} />
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium" dir="auto">{k.name}</p>
            <p className="truncate text-[12px] text-muted">{Object.keys(k.accounts).length ? `Posts only on its own accounts: ${Object.keys(k.accounts).map(platformName).join(", ")}` : "Posts on your accounts"}</p>
          </div>
          {editable && <><Button size="sm" variant="secondary" icon={<Pencil className="size-3.5" />} onClick={() => setKit(k)}>Change</Button>
            <Button size="sm" variant="ghost" aria-label={`Remove ${k.name}`} icon={<Trash2 className="size-3.5" />} onClick={() => void save("brand", { kits: kits.filter((x) => x.id !== k.id) })} /></>}
        </Row>
      ))}
      {editable && <Row><Button size="sm" variant="secondary" icon={<Plus className="size-3.5" />} onClick={() => setKit(EMPTY)}>Add a client</Button></Row>}
      {kit && <KitForm start={kit} onClose={() => setKit(null)} onSave={async (next) => {
        let id = next.id || next.name.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 50) || "client";
        if (!next.id && ["none", ...kits.map((k) => k.id)].includes(id)) id = `${id}-${Date.now().toString(36)}`;
        const done = { ...next, id };
        if (await save("brand", { kits: next.id ? kits.map((k) => (k.id === next.id ? done : k)) : [...kits, done] })) setKit(null);
      }} />}
    </SettingsSection>
  );
}

function KitForm({ start, onClose, onSave }: { start: BrandKit; onClose: () => void; onSave: (kit: BrandKit) => Promise<void> }) {
  const [k, setK] = useState(start);
  const [busy, setBusy] = useState(false);
  const { data: library } = useResource<LibraryItem[]>("/library");
  const { data: styles } = useResource<StyleCatalog>("/settings/styles");
  const { data: templates } = useResource<TemplateCatalog>("/settings/templates");
  const { data: connections } = useResource<ConnectionsResponse>("/connections");
  const set = (patch: Partial<BrandKit>) => setK((x) => ({ ...x, ...patch }));
  const accounts = (connections?.accounts ?? []).filter((a) => a.status !== "revoked");
  const mine = { value: "", label: "As mine" };
  return (
    <Modal open wide onClose={onClose} title={start.id ? `Look of ${start.name}` : "Add a client"}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={!k.name.trim()} onClick={async () => { setBusy(true); await onSave(k); setBusy(false); }}>Save</Button></>}>
      <div className="space-y-5 text-sm">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name"><Input value={k.name} maxLength={80} dir="auto" autoFocus onChange={(e) => set({ name: e.target.value })} /></Field>
          <Field label="Channel name on the picture"><Input value={k.channel_name} maxLength={120} dir="auto" placeholder="As mine" onChange={(e) => set({ channel_name: e.target.value })} /></Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <Colour label="Accent colour" value={k.accent_color} onChange={(v) => set({ accent_color: v })} />
          <Colour label="Caption text" value={k.caption_text_color} onChange={(v) => set({ caption_text_color: v })} />
          <Colour label="Spoken word" value={k.caption_highlight_color} onChange={(v) => set({ caption_highlight_color: v })} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Logo" hint="PNG from your Library"><Select value={k.watermark_library_item_id ?? ""} onChange={(v) => set({ watermark_library_item_id: v || null })} options={[mine, ...(library ?? []).filter((i) => i.kind === "logo").map((i) => ({ value: i.id, label: i.title }))]} /></Field>
          <Field label="Where the logo is"><Select value={k.watermark_position} onChange={(v) => set({ watermark_position: v })} options={[{ value: "top_left", label: "Top left" }, { value: "top_right", label: "Top right" }, { value: "bottom_left", label: "Bottom left" }, { value: "bottom_right", label: "Bottom right" }]} /></Field>
          <Field label="Caption font"><Select value={k.caption_font} onChange={(v) => set({ caption_font: v })} options={[mine, ...(styles?.fonts ?? []).map((f) => ({ value: f.key, label: f.family.replace(/ Own$/, "") }))]} /></Field>
          <Field label="Template"><Select value={k.template} onChange={(v) => set({ template: v })} options={[mine, ...(templates?.templates ?? []).map((t) => ({ value: t.key ?? t.id ?? "", label: t.name }))]} /></Field>
          <MusicChoice value={k.music} library={false} empty="As mine" onChange={(v) => set({ music: v })} />
          <LanguageChoice value={k.caption_language} empty="As mine" onChange={(v) => set({ caption_language: v })} />
        </div>
        <Field label="Names said in these videos" hint="spelled right, separated by commas"><Input defaultValue={k.names.join(", ")} dir="auto" onChange={(e) => set({ names: e.target.value.split(",").map((n) => n.trim()).filter(Boolean).slice(0, 100) })} /></Field>
        <Field label="Under every post" hint="a link, hashtags, a line about the client"><Textarea rows={2} maxLength={1000} value={k.post_ending} dir="auto" onChange={(e) => set({ post_ending: e.target.value })} /></Field>
        <Field label="Post on" group>
          {accounts.length === 0 ? <p className="text-[13px] text-muted">No account is connected yet. <Link href="/settings#connections" className="text-primary hover:underline">Connect one</Link>.</p> : (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                {[...new Set(accounts.map((a) => a.platform))].map((p) => (
                  <Select key={p} aria-label={`${platformName(p)} account`} value={k.accounts[p] ?? ""} onChange={(v) => { const next = { ...k.accounts }; if (v) next[p] = v; else delete next[p]; set({ accounts: next }); }}
                    options={[{ value: "", label: `${platformName(p)}: not chosen` }, ...accounts.filter((a) => a.platform === p).map((a) => ({ value: a.id, label: `${platformName(p)}: ${a.display_name}` }))]} />
                ))}
              </div>
              <p className="mt-1.5 text-[12px] text-muted">As soon as one is chosen, this client&apos;s clips go only to the accounts chosen here, never to another one.</p>
            </>
          )}
        </Field>
      </div>
    </Modal>
  );
}

type Ran = { item_id: string; title: string; views: number; posts: number; clips: { clip_id: string; project_id: string; title: string; at: number; seconds: number; posts: { platform: string; url: string | null; at: string; views: number | null }[] }[] };

/** Proof for the advertiser: in which clips an advert is, where they were posted and how often they were seen. */
export function AdvertsRan() {
  const { data } = useResource<Ran[]>("/adverts");
  if (!data?.length) return null;
  return (
    <SettingsSection id="adverts" title="Where your adverts ran" description="For the advertiser: every clip with the advert, where it was posted and how often it was seen.">
      {data.map((ad) => (
        <Row key={ad.item_id}>
          <details>
            <summary className="flex cursor-pointer items-center gap-3 text-sm"><span className="min-w-0 flex-1 truncate font-medium" dir="auto">{ad.title}</span>
              <span className="text-[13px] tabular-nums text-muted">{ad.clips.length} clips · {ad.posts} posts · {ad.views.toLocaleString()} views</span></summary>
            <ul className="mt-2 space-y-1.5 text-[13px]">
              {ad.clips.map((c) => (
                <li key={c.clip_id}><Link href={`/videos/${c.project_id}`} className="hover:text-primary" dir="auto">{c.title}</Link>
                  <span className="text-muted">{c.posts.length ? c.posts.map((p) => ` · ${platformName(p.platform)}${p.views === null ? "" : `, ${p.views.toLocaleString()} views`}`).join("") : " · not posted yet"}</span></li>
              ))}
            </ul>
          </details>
        </Row>
      ))}
    </SettingsSection>
  );
}
