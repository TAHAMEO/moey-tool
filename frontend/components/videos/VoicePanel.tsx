"use client";

import clsx from "clsx";
import { Play, RefreshCw, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Field, Select, Textarea } from "@/components/ui";
import { api, apiRaw } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { Clip, ClipSpeech } from "@/lib/types";

type Voices = { voices: { key: string; label: string; language: string; gender: string; ready: boolean; download_mb: number }[]; can_translate: boolean };

const MODES = [
  { value: "", label: "Its own sound", about: "No other voice" },
  { value: "over", label: "Voice-over", about: "A voice speaks your text" },
  { value: "dub", label: "Dub", about: "What is said, in another language" },
] as const;
const LANGUAGES = [{ value: "en", label: "English" }, { value: "hi", label: "Hindi" }, { value: "ur", label: "Urdu" }];

/** 0.8.4: another voice on one clip, and Hindi captions in Latin letters. */
export function VoicePanel({ clip, seconds, onDone }: { clip: Clip; seconds: number; onDone: () => void }) {
  const toast = useToast();
  const { data, reload } = useResource<Voices>("/voices");
  const before = clip.adjust?.speech;
  const [mode, setMode] = useState<"" | "over" | "dub">(before?.mode ?? "");
  const [language, setLanguage] = useState<ClipSpeech["language"]>(before?.language ?? "en");
  const [gender, setGender] = useState<ClipSpeech["gender"]>(before?.gender ?? "female");
  const [original, setOriginal] = useState<ClipSpeech["original"]>(before?.original ?? "under");
  const [text, setText] = useState(before?.text ?? "");
  const [latin, setLatin] = useState(clip.adjust?.caption_script ?? "");
  const [busy, setBusy] = useState<"save" | "write" | "hear" | null>(null);
  const player = useRef<HTMLAudioElement | null>(null);
  const voice = data?.voices.find((v) => v.language === language && v.gender === gender);
  const room = Math.round(seconds * 14);
  const long = text.length > room * 1.25;

  async function run(what: "save" | "write" | "hear", job: () => Promise<unknown>) {
    setBusy(what);
    try {
      await job();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(null);
    }
  }
  const hear = () => run("hear", async () => {
    if (!voice) return;
    const answer = await apiRaw(`/voices/${voice.key}/sample`, "", "application/json");
    const url = URL.createObjectURL(await answer.blob());
    player.current?.pause();
    player.current = new Audio(url);
    player.current.onended = () => URL.revokeObjectURL(url);
    await player.current.play();
    if (!voice.ready) void reload();
  });
  const write = () => run("write", async () => {
    const draft = await api<{ text: string }>(`/clips/${clip.id}/voice-text`, { body: { language, about: text.slice(0, 500) } });
    setText(draft.text);
  });
  const save = () => run("save", async () => {
    const speech = mode ? { mode, language, gender, original, speed: before?.speed ?? 1, text: mode === "over" ? text : "" } : null;
    await api(`/clips/${clip.id}`, { method: "PATCH", body: { adjust: { speech, caption_script: latin || null } } });
    toast("success", mode === "dub" ? "Dubbing this clip." : mode ? "Adding the voice." : "Making this clip again.");
    onDone();
  });

  return (
    <div className="mt-3 space-y-4 rounded-xl border border-border p-4">
      <div role="radiogroup" aria-label="Voice" className="grid gap-2 sm:grid-cols-3">
        {MODES.map((m) => (
          <button key={m.value} type="button" role="radio" aria-checked={mode === m.value} onClick={() => setMode(m.value)}
            className={clsx("flex flex-col rounded-xl border p-3 text-left transition-colors", mode === m.value ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-2")}>
            <span className={clsx("block text-[13px] font-semibold", mode === m.value && "text-primary")}>{m.label}</span>
            <span className="mt-0.5 block text-[12px] text-muted">{m.about}</span>
          </button>
        ))}
      </div>
      {mode && (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Language" className="w-32"><Select value={language} onChange={(v) => setLanguage(v as typeof language)} options={LANGUAGES} /></Field>
            <Field label="Voice" className="w-32"><Select value={gender} onChange={(v) => setGender(v as typeof gender)} options={[{ value: "female", label: "Female" }, { value: "male", label: "Male" }]} /></Field>
            <Button size="sm" variant="secondary" className="mb-0.5" loading={busy === "hear"} disabled={!voice} icon={<Play className="size-3.5" />} onClick={hear}>Listen</Button>
            <Field label="The clip's own sound" className="w-52"><Select value={original} onChange={(v) => setOriginal(v as typeof original)}
              options={[{ value: "under", label: "Quietly beneath" }, { value: "mute", label: "Off" }]} /></Field>
          </div>
          {voice && !voice.ready && <p className="text-[12px] text-muted">This voice downloads once: {voice.download_mb} MB. After that it works offline.</p>}
        </>
      )}
      {mode === "over" && (
        <Field label="What should it say?" hint={`${text.length} letters; about ${room} fit in ${Math.round(seconds)} s`}>
          <Textarea rows={5} value={text} maxLength={4000} dir="auto" onChange={(e) => setText(e.target.value)} placeholder="Write it, or say in a few words what the clip is about and press “Write it for me”." />
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <Button size="sm" variant="secondary" loading={busy === "write"} icon={<Sparkles className="size-3.5" />} onClick={write}>Write it for me</Button>
            {long && <span className="text-[12px] text-warning">Longer than the clip: the end won&apos;t fit.</span>}
          </div>
        </Field>
      )}
      {mode === "dub" && (
        <p className="text-[13px] text-muted">
          What is said is translated and spoken in a new voice at the same moments, with captions in that language. It isn&apos;t the speaker&apos;s own voice, and lips don&apos;t change.
          {data && !data.can_translate && <> Translating needs an AI model: <Link href="/connections" className="text-primary underline">connect one</Link>, a free one on this computer works too.</>}
        </p>
      )}
      <Field label="Hindi captions" className="max-w-xs">
        <Select value={latin} onChange={(v) => setLatin(v as typeof latin)} options={[{ value: "", label: "As in Settings" }, { value: "spoken", label: "In Hindi letters: नहीं" }, { value: "latin", label: "Hinglish: nahi" }]} />
      </Field>
      <Button size="sm" loading={busy === "save"} icon={<RefreshCw className="size-3.5" />} onClick={save}
        disabled={(mode === "over" && !text.trim()) || (mode === "dub" && data?.can_translate === false)}>Make this clip again</Button>
    </div>
  );
}
