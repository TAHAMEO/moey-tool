"use client";

import clsx from "clsx";
import { CheckCircle2, ExternalLink, Play } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Character } from "@/components/companion/Character";
import { COMPANION_CHANGED } from "@/components/companion/Companion";
import { audio, fetchPart, getSpeech, type Speech } from "@/components/companion/sound";
import { QrCode } from "@/components/qr";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Field, Input, LinkButton, Select, Skeleton, Toggle } from "@/components/ui";
import { api, apiRaw } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { AllSettings } from "@/lib/types";
import { Advanced, Row, SettingsSection, type SectionProps } from "./shared";

const WHO = [
  { value: "chiku", label: "Chiku", about: "A little golden fruit, always up for work" },
  { value: "mishti", label: "Mishti", about: "A sweet with a flower, calm and cheerful" },
] as const;

/** 0.8.4: the character on the screen: who it is, its name, its voice and when it listens. */
export function AssistantSection({ settings, save, editable }: SectionProps) {
  const s = settings.companion;
  const toast = useToast();
  const [speech, setSpeech] = useState<Speech | null>(null);
  const [getting, setGetting] = useState<string | null>(null);
  useEffect(() => { getSpeech().then(setSpeech).catch(() => undefined); }, []);

  async function set(patch: Partial<AllSettings["companion"]>) {
    const saved = await save("companion", patch);
    if (saved) window.dispatchEvent(new CustomEvent(COMPANION_CHANGED));
    return saved;
  }
  async function withPart(what: "voice" | "ears", then: () => Promise<unknown>) {
    try {
      if (!speech?.[what].ready) {
        setGetting(what);
        await fetchPart(what, setSpeech);
      }
      await then();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setGetting(null);
    }
  }
  async function hear() {
    await audio().resume();
    await withPart("voice", async () => {
      const answer = await apiRaw("/companion/speak", JSON.stringify({ text: "Hi! Your Shorts are ready. Shall I post them at six?" }), "application/json");
      const source = audio().createBufferSource();
      source.buffer = await audio().decodeAudioData(await answer.arrayBuffer());
      source.connect(audio().destination);
      source.start();
    });
  }
  const size = (what: "voice" | "ears") => speech && !speech[what].ready ? ` Downloads ${speech[what].download_mb} MB once.` : "";

  return (
    <SettingsSection id="assistant" title="Your assistant" description="It lives on every page. Drag it anywhere, click it to talk. It answers in English and understands English, Hindi, Urdu and Hinglish.">
      <Row className="space-y-4">
        <div role="radiogroup" aria-label="Character" className="grid gap-3 sm:grid-cols-2">
          {WHO.map((w) => (
            <button key={w.value} type="button" role="radio" aria-checked={s.character === w.value} disabled={!editable} onClick={() => void set({ character: w.value })}
              className={clsx("flex items-center gap-4 rounded-2xl border p-3 text-left transition-colors disabled:opacity-60", s.character === w.value ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-2")}>
              <Character who={w.value} size={92} mood={s.character === w.value ? "happy" : "idle"} still={s.character !== w.value} />
              <span><span className="block text-[15px] font-semibold">{w.label}</span><span className="mt-0.5 block text-[13px] text-muted">{w.about}</span></span>
            </button>
          ))}
        </div>
        <Field label="What do you call it?" hint="Any name you like. Write it anywhere, or say it, and it comes to you">
          <Input data-name="it" key={s.name + s.character} defaultValue={s.name} maxLength={24} disabled={!editable} placeholder={s.character === "mishti" ? "Mishti" : "Chiku"} className="max-w-xs"
            onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} onBlur={(e) => { if (e.target.value.trim() !== s.name) void set({ name: e.target.value.trim() }); }} />
        </Field>
      </Row>
      <Row><Toggle checked={s.enabled} disabled={!editable} onChange={(v) => void set({ enabled: v })} label="Show it on the screen" description="Off: Brain Chat still works the same way." /></Row>
      <Row className="space-y-3">
        <Toggle checked={s.voice} disabled={!editable || Boolean(getting)} onChange={(v) => void (v ? withPart("voice", () => set({ voice: true })) : set({ voice: false }))}
          label="Speak aloud" description={`A voice made on this computer, free and offline.${size("voice")}`} />
        {getting === "voice" && <p role="status" className="text-[13px] text-muted">Getting the voice…</p>}
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Voice" className="w-52"><Select value={s.voice_gender} disabled={!editable} onChange={(v) => void set({ voice_gender: v as typeof s.voice_gender })}
            options={[{ value: "character", label: s.character === "mishti" ? "Mishti's (female)" : "Chiku's (male)" }, { value: "female", label: "Female" }, { value: "male", label: "Male" }]} /></Field>
          <Field label="Speed" className="w-36"><Select value={String(s.voice_speed)} disabled={!editable} onChange={(v) => void set({ voice_speed: Number(v) })}
            options={[["0.85", "Slower"], ["1", "Normal"], ["1.15", "Faster"], ["1.3", "Fast"]].map(([value, label]) => ({ value, label }))} /></Field>
          <Button variant="secondary" icon={<Play className="size-4" />} loading={getting === "voice"} disabled={!editable} onClick={() => void hear()}>Listen</Button>
        </div>
      </Row>
      <Row>
        <Toggle checked={s.wake_word} disabled={!editable || Boolean(getting)} onChange={(v) => void (v ? withPart("ears", () => set({ wake_word: true })) : set({ wake_word: false }))}
          label={`Come when I say “${s.name || (s.character === "mishti" ? "Mishti" : "Chiku")}”`}
          description={`While CLIPFORGE is open, the microphone waits for the name; a red mark shows it. What you say is worked out on this computer and not kept.${size("ears")}`} />
        {getting === "ears" && <p role="status" className="mt-2 text-[13px] text-muted">Getting its ears ready. This can take a few minutes…</p>}
      </Row>
      <Row><Toggle checked={s.talk_while_working} disabled={!editable} onChange={(v) => void set({ talk_while_working: v })} label="Tell me what it is doing"
        description="It says which step it is on and what comes next, and when something is ready, posted or didn't work." /></Row>
    </SettingsSection>
  );
}

type Status = {
  whatsapp_ready: boolean;
  whatsapp: { phone: string; status: string; open: boolean; open_until: string | null; problem: string | null; chat: string | null } | null;
  telegram: { bot: string; status: string; link: string; problem: string | null } | null;
};

/** 0.8.4: messages on the owner's phone. */
export function PhoneSection({ settings, save, editable }: SectionProps) {
  const toast = useToast();
  const { data, error, reload } = useResource<Status>("/messenger");
  const [phone, setPhone] = useState("");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const m = settings.messenger;
  const waiting = [data?.whatsapp?.status === "pending" && "whatsapp", data?.telegram?.status === "pending" && "telegram"].filter(Boolean).join(",");

  const run = useCallback(async (name: string, what: () => Promise<unknown>, done?: string) => {
    setBusy(name);
    try {
      await what();
      if (done) toast("success", done);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(null);
      void reload();
    }
  }, [reload, toast]);

  // While the owner answers on the phone, the page looks every few seconds.
  const ask = useRef(reload);
  ask.current = reload;
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(() => {
      if (document.hidden) return;
      const looks = waiting.split(",").map((c) => (c === "whatsapp" ? api("/messenger/whatsapp/check", { method: "POST" }).catch(() => undefined) : undefined));
      void Promise.all(looks).then(() => ask.current());
    }, 4000);
    return () => clearInterval(timer);
  }, [waiting]);

  // Zernio's page is a window of its own; it says when it is done.
  useEffect(() => {
    let channel: BroadcastChannel | null = null;
    try {
      channel = new BroadcastChannel("clipforge-oauth");
      channel.onmessage = () => { void ask.current(); };
    } catch { /* the focus below does it */ }
    const back = () => void ask.current();
    window.addEventListener("focus", back);
    return () => { channel?.close(); window.removeEventListener("focus", back); };
  }, []);

  async function signIn() {
    const popup = window.open("about:blank", "clipforge-signin", "popup,width=520,height=720");
    try {
      const { auth_url } = await api<{ auth_url: string }>("/messenger/whatsapp/sign-in", { body: { origin: window.location.origin } });
      if (popup) popup.location.href = auth_url;
      else window.location.href = auth_url;
    } catch (err) {
      popup?.close();
      throw err;
    }
  }
  if (!data) return <SettingsSection id="phone" title="Phone messages">{error ? <Row><ErrorState compact title="Couldn't load" message={error} onRetry={reload} /></Row> : <Row><Skeleton className="h-24" /></Row>}</SettingsSection>;
  const wa = data.whatsapp, tg = data.telegram;

  return (
    <SettingsSection id="phone" title="Phone messages" description="Your assistant writes to your phone when Shorts are ready, posted or need you, and takes your orders there.">
      <Row className="space-y-4">
        <Head title="WhatsApp" on={wa?.status === "active"} note={wa?.status === "active" ? wa.phone : undefined} />
        {!data.whatsapp_ready && !wa ? (
          <Steps n={1} title="Sign in once" text="Through Zernio, free. It may use WhatsApp's official service; your own WhatsApp stays untouched.">
            <Button disabled={!editable} loading={busy === "in"} onClick={() => void run("in", signIn)}>Sign in</Button>
          </Steps>
        ) : !wa || wa.status === "expired" ? (
          <Steps n={2} title="Your WhatsApp number" text="With the country code. A message arrives within seconds.">
            <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void run("wa", () => api("/messenger/whatsapp", { body: { phone } })); }}>
              <Input type="tel" inputMode="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+92 300 1234567" aria-label="WhatsApp number" className="w-56" disabled={!editable} />
              <Button type="submit" loading={busy === "wa"} disabled={!editable || phone.trim().length < 8}>Send me the message</Button>
            </form>
          </Steps>
        ) : wa.status === "pending" ? (
          <div className="flex flex-wrap items-center gap-5">
            {wa.chat && <QrCode value={wa.chat} size={148} label="Open the WhatsApp chat on your phone" />}
            <div className="min-w-0 flex-1 basis-60 text-[13px]">
              <p className="text-[14px] font-semibold">Answer the message on your phone</p>
              <p className="mt-1 text-muted">Tap the button in it, or scan this code and press Send. That proves the phone is yours. This page notices by itself.</p>
              <div className="mt-3 flex flex-wrap gap-3">
                {wa.chat && <LinkButton href={wa.chat} external variant="secondary" size="sm" icon={<ExternalLink className="size-3.5" />}>Open on this computer</LinkButton>}
                <button type="button" className="text-muted hover:text-danger hover:underline" onClick={() => void run("off", () => api("/messenger/whatsapp", { method: "DELETE" }))}>Use another number</button>
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-3 text-[13px]">
            {wa.problem && <p className="text-danger">{wa.problem}</p>}
            <p className="text-muted">{wa.open ? "Connected. WhatsApp lets me write for 24 hours after each message of yours; then I ask you once to answer again."
              : "WhatsApp's 24 hours are over. Send “Hi” in the chat and everything waiting arrives."}</p>
            <div className="flex flex-wrap items-center gap-3">
              <Button variant="secondary" size="sm" loading={busy === "test"} disabled={!editable} onClick={() => void run("test", () => api("/messenger/whatsapp/test", { method: "POST" }), "Sent. Look at your phone.")}>Send a test</Button>
              {wa.chat && <LinkButton href={wa.chat} external variant="secondary" size="sm">Open the chat</LinkButton>}
              <button type="button" disabled={!editable} className="text-muted hover:text-danger hover:underline" onClick={() => void run("off", () => api("/messenger/whatsapp", { method: "DELETE" }), "Disconnected.")}>Disconnect</button>
            </div>
          </div>
        )}
      </Row>
      <Row className="space-y-4">
        <Head title="Telegram" on={tg?.status === "active"} note={tg?.status === "active" ? `@${tg.bot}` : "Free, no time limit"} />
        {!tg ? (
          <Steps n={1} title="Make your bot" text="Open BotFather in Telegram, send /newbot, pick any name. It answers with a key: paste it here.">
            <form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); void run("tg", () => api("/messenger/telegram", { body: { key } }).then(() => setKey(""))); }}>
              <LinkButton href="https://t.me/BotFather" external variant="secondary" icon={<ExternalLink className="size-3.5" />}>Open BotFather</LinkButton>
              <Input type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder="123456789:AAE…" aria-label="Bot key" className="w-56" disabled={!editable} />
              <Button type="submit" loading={busy === "tg"} disabled={!editable || key.trim().length < 20}>Connect</Button>
            </form>
          </Steps>
        ) : tg.status === "pending" ? (
          <div className="flex flex-wrap items-center gap-5">
            <QrCode value={tg.link} size={148} label="Open your bot in Telegram" />
            <div className="min-w-0 flex-1 basis-60 text-[13px]">
              <p className="text-[14px] font-semibold">Scan this with your phone and press Start</p>
              <p className="mt-1 text-muted">Only the chat that opens this code is connected.</p>
              <div className="mt-3 flex flex-wrap gap-3">
                <LinkButton href={tg.link} external variant="secondary" size="sm" icon={<ExternalLink className="size-3.5" />}>Open on this computer</LinkButton>
                <button type="button" className="text-muted hover:text-danger hover:underline" onClick={() => void run("off", () => api("/messenger/telegram", { method: "DELETE" }))}>Cancel</button>
              </div>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3 text-[13px]">
            {tg.problem && <p className="w-full text-danger">{tg.problem}</p>}
            <Button variant="secondary" size="sm" loading={busy === "test"} disabled={!editable} onClick={() => void run("test", () => api("/messenger/telegram/test", { method: "POST" }), "Sent. Look at your phone.")}>Send a test</Button>
            <button type="button" disabled={!editable} className="text-muted hover:text-danger hover:underline" onClick={() => void run("off", () => api("/messenger/telegram", { method: "DELETE" }), "Disconnected.")}>Disconnect</button>
          </div>
        )}
      </Row>
      <Advanced label="What is sent">
        <Toggle checked={m.shorts_ready} disabled={!editable} onChange={(v) => void save("messenger", { shorts_ready: v })} label="Shorts are ready" />
        <Toggle checked={m.send_videos} disabled={!editable || !m.shorts_ready} onChange={(v) => void save("messenger", { send_videos: v })} label="Send the first three Shorts along"
          description="Large ones are made smaller for the message only. What gets posted keeps its full quality." />
        <Toggle checked={m.posted} disabled={!editable} onChange={(v) => void save("messenger", { posted: v })} label="A Short was posted" />
        <Toggle checked={m.problems} disabled={!editable} onChange={(v) => void save("messenger", { problems: v })} label="Something didn't work" />
        <Toggle checked={m.two_way} disabled={!editable} onChange={(v) => void save("messenger", { two_way: v })} label="Take my orders there" description="What you write there works like Brain Chat." />
        <Field label="Report of the day" className="w-52"><Select value={String(m.daily_hour)} disabled={!editable} onChange={(v) => void save("messenger", { daily_hour: Number(v) })}
          options={[{ value: "-1", label: "Off" }, ...Array.from({ length: 24 }, (_, h) => ({ value: String(h), label: `${String(h).padStart(2, "0")}:00` }))]} /></Field>
      </Advanced>
    </SettingsSection>
  );
}

function Head({ title, on, note }: { title: string; on?: boolean; note?: string }) {
  return <div className="flex flex-wrap items-center gap-2"><p className="text-[15px] font-semibold">{title}</p>
    {on && <span className="inline-flex items-center gap-1 text-[12px] font-medium text-success"><CheckCircle2 className="size-3.5" />Connected</span>}
    {note && <span className="text-[12px] text-muted">{note}</span>}</div>;
}

function Steps({ n, title, text, children }: { n: number; title: string; text: string; children: React.ReactNode }) {
  return (
    <div className="flex gap-3">
      <span aria-hidden className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-primary-soft text-[12px] font-semibold text-primary">{n}</span>
      <div className="min-w-0"><p className="text-[14px] font-medium">{title}</p><p className="mb-3 mt-0.5 max-w-[60ch] text-[13px] text-muted">{text}</p>{children}</div>
    </div>
  );
}
