"use client";

import clsx from "clsx";
import { Camera, Loader2, Mic, Monitor, Play, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, apiRaw, uploadMedia } from "@/lib/api";
import { useToast } from "../toast";
import { Button, Modal } from "../ui";
import { type Ctx, action, cutPauses, cutWords, spokenItems, wordsIn } from "./actions";
import { Thumb } from "./fields";
import { fresh } from "./Library";
import { type Doc, type Item, type Options, allItems, asset, changeAll, clock, cutOut, find, lengthOf, place, spread } from "./model";
import { Choice, FilePick } from "./Ready";
import { about, smart } from "./state";
import { CAPTION_LOOKS, writeCaptions } from "./Words";

type Work = (fn: (c: Ctx) => Promise<void>) => void;
const field = "w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-[14px] text-text outline-none focus:border-primary";

/** Files and a song in, a finished cut out. */
export function Montage({ options, work, onClose }: { options: Options; work: Work; onClose: () => void }) {
  const toast = useToast();
  const [mine, setMine] = useState<string[]>([]);
  const [music, setMusic] = useState(options.music[0]?.asset ?? "");
  const [seconds, setSeconds] = useState(30);
  const go = () => {
    onClose();
    work(async (c) => {
      const r = await smart<{ items: Item[]; duration: number }>({ what: "montage", files: mine, ...(music ? { music } : {}), seconds }, c.say, c.signal);
      const d = c.editing.now.current!, main = d.tracks.find((t) => t.type === "visual"), at = lengthOf(d);
      const song = music ? { ...fresh({ type: "audio", asset: music, name: options.music.find((m) => m.asset === music)?.label ?? "Music", duration: r.duration, fade_out: 1.5 }, at) } : null;
      c.editing.edit((x) => { const y = place(x, r.items.map((i) => ({ ...fresh(i, 0), ...i, start: i.start + at })), main?.id); return song ? place(y, [song]) : y; });
      c.seek(at);
      c.toast("success", `${r.items.length} moments, ${Math.round(r.duration)} seconds. Press Play. Everything can be changed.`);
    });
  };
  return (
    <Modal open wide title="Make a video out of my files" onClose={onClose} footer={<Button size="sm" disabled={!mine.length} onClick={go}>{mine.length ? `Make it from ${mine.length} ${mine.length === 1 ? "file" : "files"}` : "Choose files first"}</Button>}>
      <div className="space-y-4 text-[14px]">
        <div><p className="mb-2 font-medium">1. Choose videos and photos</p>
          <FilePick mine={mine} setMine={(fn) => setMine((m) => fn(m))} /></div>
        <div><p className="mb-2 font-medium">2. Music</p><div className="flex flex-wrap gap-1.5">{[...options.music, { asset: "", label: "No music", about: "" }].map((m) => <Choice key={m.asset} on={music === m.asset} onClick={() => setMusic(m.asset)}>{m.label}</Choice>)}</div></div>
        <div><p className="mb-2 font-medium">3. How long</p><div className="flex flex-wrap gap-1.5">{[15, 30, 45, 60, 90].map((s) => <Choice key={s} on={seconds === s} onClick={() => setSeconds(s)}>{s} seconds</Choice>)}</div></div>
      </div>
    </Modal>
  );
}

type VoiceOf = { key: string; label: string; language: string; gender: string; ready: boolean; download_mb: number };
/** Words into a voice on the timeline. */
export function Speak({ doc, selected, time, work, onClose }: { doc: Doc; selected: string[]; time: number; work: Work; onClose: () => void }) {
  const toast = useToast();
  const it = selected.map((s) => find(doc, s)).find((i) => i?.type === "text");
  const [text, setText] = useState((it?.text ?? "").replaceAll("*", "").replace(/\n/g, " "));
  const [voices, setVoices] = useState<VoiceOf[]>([]);
  const [voice, setVoice] = useState("en_female");
  const [speed, setSpeed] = useState(1);
  const [hearing, setHearing] = useState("");
  const player = useRef<HTMLAudioElement | null>(null);
  useEffect(() => { void api<{ voices: VoiceOf[] }>("/voices").then((r) => { setVoices(r.voices); if (/[\u0900-\u097f]/.test(text)) setVoice("hi_female"); else if (/[\u0600-\u06ff]/.test(text)) setVoice("ur_female"); }, () => undefined); return () => player.current?.pause(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, []);
  const hear = async (v: VoiceOf) => {
    setHearing(v.key);
    try { const r = await apiRaw(`/voices/${v.key}/sample`, "", "application/json"); player.current?.pause(); player.current = new Audio(URL.createObjectURL(await r.blob())); await player.current.play(); }
    catch (e) { toast("error", e instanceof Error ? e.message : "This voice can't be heard now."); } finally { setHearing(""); }
  };
  const go = () => {
    onClose();
    work(async (c) => {
      const r = await smart<{ asset: string; duration: number }>({ what: "speak", text, voice, speed }, c.say, c.signal);
      await about(r.asset);
      const a = fresh({ type: "audio", asset: r.asset, name: `Voice: ${text.slice(0, 40)}`, duration: r.duration }, it ? it.start : time);
      c.editing.edit((d) => place(it && it.duration < r.duration ? changeAll(d, [it.id], (i) => ({ ...i, duration: r.duration })) : d, [a]));
      c.select([a.id]);
      c.toast("success", "The voice is on the timeline.");
    });
  };
  const names: Record<string, string> = { en: "English", hi: "Hindi", ur: "Urdu" };
  return (
    <Modal open title="Voice that reads for you" onClose={onClose} footer={<Button size="sm" disabled={!text.trim()} onClick={go}>Put it on the timeline</Button>}>
      <div className="space-y-4">
        <textarea aria-label="What should be said" rows={4} maxLength={5000} value={text} onChange={(e) => setText(e.target.value)} placeholder="Write what the voice should say…" className={field} />
        {["en", "hi", "ur"].map((l) => <div key={l}><p className="mb-1.5 text-[13px] font-medium">{names[l]}</p><div className="flex flex-wrap gap-1.5">{voices.filter((v) => v.language.startsWith(l)).map((v) => <span key={v.key} className={clsx("flex items-center rounded-lg border", voice === v.key ? "border-primary bg-primary-soft text-primary" : "border-border text-muted")}><button type="button" aria-pressed={voice === v.key} onClick={() => setVoice(v.key)} className="py-1.5 pl-3 pr-1 text-[13px]">{v.label}</button><button type="button" aria-label={`Hear ${v.label}`} onClick={() => void hear(v)} className="p-1.5 hover:text-text">{hearing === v.key ? <Loader2 className="size-3.5 animate-spin" /> : <Play className="size-3.5" />}</button></span>)}</div></div>)}
        <label className="flex items-center gap-3 text-[13px]">Speed<input type="range" min={0.6} max={1.6} step={0.05} value={speed} onChange={(e) => setSpeed(Number(e.target.value))} className="flex-1 accent-[#7c3aed]" /><span className="w-10 tabular-nums">{speed.toFixed(2)}×</span></label>
        {voices.find((v) => v.key === voice && !v.ready) && <p className="text-[12px] text-faint">This voice is downloaded once ({voices.find((v) => v.key === voice)!.download_mb} MB). After that it works without internet.</p>}
      </div>
    </Modal>
  );
}

export function Translate({ doc, options, selected, work, onClose }: { doc: Doc; options: Options; selected: string[]; work: Work; onClose: () => void }) {
  const [language, setLanguage] = useState("");
  const [both, setBoth] = useState(false);
  const chosen = selected.map((s) => find(doc, s)).filter((i): i is Item => i?.type === "text"), track = doc.tracks.find((t) => t.name === "Captions");
  const items = chosen.length && !chosen.every((i) => i.group === "captions" && chosen.length < 2) ? chosen : track?.items.length ? track.items : doc.tracks.flatMap((t) => t.items).filter((i) => i.type === "text");
  const go = () => {
    onClose();
    work(async (c) => {
      const r = await smart<{ lines: string[]; free?: boolean; check?: string[] }>({ what: "translate", lines: items.map((i) => (i.text ?? "").replaceAll("*", "").replace(/\n/g, " ")), language }, c.say, c.signal);
      const now = new Map(items.map((i, n) => [i.id, r.lines[n]]));
      const to = (i: Item): Item => { const text = now.get(i.id) || i.text!; return { ...i, text, ...(i.said ? { said: spread(text, i.duration) } : {}) }; };
      c.editing.edit((d) => { const x = changeAll(d, now.keys(), to); if (!both) return x; const copies = items.map((i) => { const o: Item = { ...i, id: fresh({ type: "text" }, 0).id, y: Math.min(0.95, (i.y ?? 0.74) + 0.09), size: (i.size ?? 0.045) * 0.72, group: "original" }; delete o.lit; return o; }); return { ...x, tracks: [...x.tracks.filter((t) => t.type === "visual"), { id: fresh({ type: "text" }, 0).id, type: "visual" as const, name: "Original words", items: copies }, ...x.tracks.filter((t) => t.type === "audio")] }; });
      if (r.check?.length) c.toast("info", `Look at the numbers in: ${r.check.slice(0, 3).map((x) => `“${x}”`).join(", ")}`);
      c.toast("success", `Translated into ${options.languages.find((l) => l.key === language)?.label}${r.free ? " by the free translator" : ""}. Read it once before you post it.`);
    });
  };
  return (
    <Modal open title="Translate" onClose={onClose} footer={<Button size="sm" disabled={!language || !items.length} onClick={go}>Translate {items.length} {items.length === 1 ? "text" : "texts"}</Button>}>
      {!items.length ? <p className="text-[14px] text-muted">There are no captions or texts yet. Write the captions first (on the left).</p> : <>
        <p className="mb-2 text-[14px]">Into which language?</p>
        <div className="flex max-h-64 flex-wrap gap-1.5 overflow-y-auto">{options.languages.map((l) => <Choice key={l.key} on={language === l.key} onClick={() => setLanguage(l.key)}>{l.label}</Choice>)}</div>
        <label className="mt-4 flex items-center gap-2 text-[14px]"><input type="checkbox" checked={both} onChange={(e) => setBoth(e.target.checked)} className="size-4 accent-[#7c3aed]" />Show the original smaller below it</label>
        <p className="mt-3 text-[12px] leading-relaxed text-faint">An AI model connected under Connections does it best. Without one, a free translator on this computer does it (loaded once, 1.25 GB; it knows fewer languages and takes sayings word by word).</p></>}
    </Modal>
  );
}

/** The same design for a pile of photos, or for a list of names. */
export function Many({ it, doc, work, onClose }: { it: Item; doc: Doc; work: Work; onClose: () => void }) {
  const words = it.type === "text";
  const [files, setFiles] = useState<string[]>([]);
  const [text, setText] = useState("");
  const [how, setHow] = useState("jpg");
  const lines = text.split("\n").map((l) => l.trim()).filter(Boolean), n = words ? lines.length : files.length;
  const go = () => {
    onClose();
    work(async (c) => {
      const r = await smart<{ url: string; made: number; failed: string[] }>({ what: "many", doc, item: it.id, how, ...(words ? { lines } : { files }) }, c.say, c.signal);
      const a = document.createElement("a");
      a.href = `${r.url}?download=true`; a.download = `${r.made} pictures.zip`; document.body.append(a); a.click(); a.remove();
      c.toast(r.failed.length ? "info" : "success", `${r.made} pictures made, in one ZIP file.${r.failed.length ? ` Not made: ${r.failed.slice(0, 3).join(", ")}${r.failed.length > 3 ? "…" : ""}` : ""}`);
    });
  };
  return (
    <Modal open wide title="The same for many" onClose={onClose} footer={<Button size="sm" disabled={!n || n > 300} onClick={go}>Make {n || ""} {n === 1 ? "picture" : "pictures"}</Button>}>
      <p className="mb-3 text-[14px] text-muted">{words ? `Everything stays as it is, only “${(it.text ?? "").replaceAll("*", "").replace(/\n/g, " ").slice(0, 40)}” changes. Write one line for every picture, for example names for certificates.` : "Everything stays as it is, only this photo changes. Choose the photos (up to 300)."}</p>
      {words ? <textarea aria-label="One line for every picture" rows={8} value={text} onChange={(e) => setText(e.target.value)} placeholder={"Sara Khan\nAli Raza\nMaria Lopez"} className={field} /> : <FilePick mine={files} setMine={setFiles} most={300} pictures />}
      <div className="mt-3 flex items-center gap-2 text-[13px]"><span className="text-muted">Kind of file</span>{["jpg", "png"].map((h) => <Choice key={h} on={how === h} onClick={() => setHow(h)}>{h.toUpperCase()}</Choice>)}</div>
    </Modal>
  );
}

/** Everything an editor does to somebody who talks, in one go; one Undo takes all of it back. */
export function Finish({ doc, options, work, onClose }: { doc: Doc; options: Options; work: Work; onClose: () => void }) {
  const talk = spokenItems(doc).length > 0, music = allItems(doc).some((i) => i.asset?.startsWith("music:")), written = allItems(doc).some((i) => i.said);
  const [on, setOn] = useState<Record<string, boolean>>({ again: talk, um: talk, pauses: talk, voice: talk, good: true, zooms: talk, captions: talk && !written, music: false });
  const [look, setLook] = useState("yellow");
  const [song, setSong] = useState(options.music[0]?.asset ?? "");
  const steps: [string, string, string, boolean][] = [["again", "Failed tries out", "Sentences begun twice: the last try stays", talk], ["um", "“Um”s out", "And the “uh”s", talk], ["pauses", "Pauses out", "No more silence between sentences", talk], ["voice", "Clean voice", "Hiss and hum gone", talk],
    ["good", "Good colours", "Light and colours of every video and photo", true], ["zooms", "Zooms", "Closer at every new sentence", true], ["captions", "Captions", written ? "They are there already" : "Written word by word", talk && !written], ["music", "Quiet music", music ? "There is music already" : "It steps back under the voice", !music && options.music.length > 0]];
  const chosen = steps.filter(([k, , , can]) => can && on[k]);
  const go = () => {
    onClose();
    work(async (real) => {
      const key = `!finish${Date.now()}`, told: string[] = [], n = chosen.length;
      let at = 0, name = "";
      // everything is one step for “Undo”, and the messages of the single tools are gathered
      const c: Ctx = Object.create(real, { editing: { value: Object.create(real.editing, { edit: { value: (f: (d: Doc) => Doc) => real.editing.edit(f, key) } }) }, toast: { value: (tone: string, text: string) => { if (tone === "error") real.toast("error", text); } }, say: { value: (t: string) => real.say(`${at} of ${n}: ${name} · ${t}`) } });
      const now = () => c.editing.now.current!, main = () => now().tracks.filter((t) => t.type === "visual" && !t.hidden).flatMap((t) => t.items).filter((i) => (i.type === "video" || i.type === "image") && !i.hidden && !/^(icon|background|loop):/.test(i.asset ?? ""));
      const did: Record<string, () => Promise<void>> = {
        again: () => cutWords(c, spokenItems(now()), "again"), um: () => cutWords(c, spokenItems(now()), "um"), pauses: () => cutPauses(c, spokenItems(now())),
        voice: async () => c.editing.edit((d) => changeAll(d, spokenItems(d).map((i) => i.id), (i) => ({ ...i, sound: { ...i.sound, enhance: true, denoise: 45, compress: 35 } as Item["sound"] }))),
        good: async () => {  // the same shot gets the same colours, however often it was cut
          const same = new Map<string, Item["colour"]>();
          for (const i of main().slice(0, 40)) {
            c.say("Looking at the colours…");
            if (!same.has(i.asset!)) same.set(i.asset!, (await api<{ colour: Item["colour"] }>(`/editor/projects/${c.editing.id}/suggest`, { body: { doc: now(), item: i.id, t: i.duration / 2 }, signal: c.signal })).colour);
          }
          c.editing.edit((d) => changeAll(d, main().map((i) => i.id), (i) => (same.get(i.asset!) ? { ...i, colour: same.get(i.asset!) } : i)));
        },
        zooms: async () => { const { autoZoom } = await import("./model"), ids = main().filter((i) => i.duration > 2.5 && !i.keyframes?.scale).map((i) => i.id), said = talk ? await wordsIn(c, spokenItems(now())) : []; c.editing.edit((d) => changeAll(d, ids, (i) => autoZoom(i, said))); },
        captions: async () => { if (!(await writeCaptions(c, look))) told.push("No speech was found for captions."); },
        music: async () => { const a = await about(song), long = lengthOf(now()); const r = a.duration < long - 1 || a.duration > long + 1 ? await smart<{ asset: string; duration: number }>({ what: "fit_song", asset: song, seconds: Math.round(long * 10) / 10 }, c.say, c.signal).catch(() => null) : null;
          c.editing.edit((d) => place(d, [fresh({ type: "audio", asset: r?.asset ?? song, name: options.music.find((m) => m.asset === song)?.label ?? "Music", duration: Math.min(r?.duration ?? a.duration, long), volume: 0.3, fade_in: 0.5, fade_out: 1.5, sound: { duck: true } as Item["sound"] }, 0)])); },
      };
      const before = lengthOf(now());
      for (const [k, label] of chosen) {
        if (c.signal.aborted) return;
        at++; name = label;
        c.say("working…");
        try { await did[k](); } catch (e) { if (c.signal.aborted) throw e; told.push(`${label}: ${e instanceof Error ? e.message : "that didn't work."}`); }
      }
      real.select([]);
      real.seek(0);
      const less = before - lengthOf(now());
      real.toast(told.length ? "info" : "success", `Finished${less > 0.3 ? `, ${less.toFixed(1)} s shorter` : ""}. ${told.join(" ") || "One Undo brings everything back."}`);
    });
  };
  return (
    <Modal open wide title="Finish it for me" onClose={onClose} footer={<Button size="sm" disabled={!chosen.length} onClick={go}>Do {chosen.length === 1 ? "it" : `these ${chosen.length}`}</Button>}>
      <div className="grid gap-2 sm:grid-cols-2">{steps.map(([k, label, hint, can]) => (
        <label key={k} className={clsx("flex items-start gap-2.5 rounded-xl border px-3 py-2.5", !can ? "border-border opacity-45" : on[k] ? "cursor-pointer border-primary bg-primary-soft" : "cursor-pointer border-border")}>
          <input type="checkbox" disabled={!can} checked={can && !!on[k]} onChange={(e) => setOn((o) => ({ ...o, [k]: e.target.checked }))} className="mt-1 size-4 accent-[#7c3aed]" /><span><span className="block text-[14px] font-medium">{label}</span><span className="block text-[12.5px] text-muted">{hint}</span></span>
        </label>))}</div>
      {on.captions && talk && !written && <div className="mt-3"><p className="mb-1.5 text-[13px] font-medium">Captions look like</p><div className="flex flex-wrap gap-1.5">{CAPTION_LOOKS.map((l) => <Choice key={l.key} on={look === l.key} onClick={() => setLook(l.key)}>{l.label}</Choice>)}</div></div>}
      {on.music && !music && <div className="mt-3"><p className="mb-1.5 text-[13px] font-medium">Music</p><select aria-label="Music" value={song} onChange={(e) => setSong(e.target.value)} className={field}>{options.music.map((m) => <option key={m.asset} value={m.asset}>{m.label}{m.about ? ` · ${m.about}` : ""}</option>)}</select></div>}
    </Modal>
  );
}

type Found = { key: string; title: string; text: string; t: number; item?: string; fix?: { change?: Record<string, Partial<Item>>; cut?: number[]; end?: number; action?: string } };
/** What is wrong with it, before somebody else sees it. */
export function Look({ work, seek, select, video, onClose }: { work: Work; seek: (t: number) => void; select: (ids: string[]) => void; video: boolean; onClose: () => void }) {
  const [found, setFound] = useState<Found[] | null>(null);
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState(0);
  const [say, setSay] = useState("Looking at it…");
  const ctl = useRef<AbortController | null>(null);
  const started = useRef(false);
  const look = useCallback(() => {
    ctl.current?.abort();
    const mine = (ctl.current = new AbortController());
    setFound(null); setProblem("");
    work(async (c) => { try { const r = await smart<{ found: Found[] }>({ what: "look", doc: c.editing.now.current }, setSay, mine.signal); if (!mine.signal.aborted) setFound(r.found); } catch (e) { if (!mine.signal.aborted) setProblem(e instanceof Error ? e.message : "That didn't work."); } });
  }, [work]);
  useEffect(() => { if (!started.current) { started.current = true; look(); } }, [look]);
  const mend = (list: Found[]) => work(async (c) => {
    const key = `!mend${Date.now()}`, own = list.filter((f) => f.fix?.action && !["even"].includes(f.fix.action));
    c.editing.edit((d) => {
      let x = d;
      for (const f of list) if (f.fix?.change) x = changeAll(x, Object.keys(f.fix.change), (i) => ({ ...i, ...f.fix!.change![i.id] }));
      if (list.some((f) => f.fix?.action === "even")) x = { ...x, master: { ...x.master, even: true } };
      const end = list.find((f) => f.fix?.end !== undefined)?.fix?.end;
      if (end !== undefined) x = { ...x, tracks: x.tracks.map((t) => ({ ...t, items: t.items.filter((i) => i.start < end - 0.05).map((i) => (i.start + i.duration > end ? { ...i, duration: Math.round((end - i.start) * 1000) / 1000, ...(i.type === "audio" ? { fade_out: Math.max(i.fade_out ?? 0, Math.min(1, (end - i.start) / 3)) } : {}) } : i)) })) };
      const holes = list.filter((f) => f.fix?.cut).map((f) => f.fix!.cut!);
      return holes.length ? cutOut(x, holes) : x;
    }, key);
    for (const f of own) {  // a tool does it
      if (f.fix!.action === "captions") { onClose(); c.library("captions"); return; }
      const it = f.item && find(c.editing.now.current!, f.item);
      if (it) await action(f.fix!.action!).run(c, it);
    }
    setDone((n) => n + list.length);
    look();
  });
  const go = (f: Found) => { select(f.item ? [f.item] : []); if (video) seek(f.t + (f.item && f.key !== "quick" ? 0.3 : 0.05)); onClose(); };
  const quick = found?.filter((f) => f.fix && f.fix.action !== "captions") ?? [];
  return (
    <Modal open wide title="Look it over" onClose={() => { ctl.current?.abort(); onClose(); }} footer={quick.length > 1 ? <Button size="sm" onClick={() => mend(quick)}>Repair all {quick.length}</Button> : undefined}>
      {problem ? <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-[14px] text-danger">{problem}</p>
        : !found ? <p role="status" className="flex items-center gap-2 py-6 text-[14px] text-muted"><Loader2 className="size-4 animate-spin" />{say}</p>
          : !found.length ? <p className="py-6 text-center text-[15px]">{done ? "Repaired. Nothing else was found." : "Nothing wrong was found."}<span className="mt-1 block text-[13px] text-muted">Words are inside the picture and easy to read{video ? ", nothing is empty, and the voice can be heard over the music" : ""}.</span></p>
            : <ul className="divide-y divide-border">{found.map((f, n) => <li key={`${f.key}${f.item ?? n}`} className="flex items-center gap-3 py-2.5"><button type="button" onClick={() => go(f)} title="Show it" className="min-w-0 flex-1 text-left"><span className="block text-[14px] font-medium">{f.title}</span><span className="block text-[13px] text-muted">{video && <span className="tabular-nums">{clock(f.t)} · </span>}{f.text}</span></button>{f.fix && <Button size="sm" variant="secondary" onClick={() => mend([f])}>{f.fix.action === "captions" ? "Write them" : f.fix.cut ? "Close the hole" : f.fix.end !== undefined ? "End it there" : "Repair"}</Button>}</li>)}</ul>}
    </Modal>
  );
}

const HOW = [["screen", "The screen", "With what you say, if you like", Monitor], ["camera", "The camera", "You, with your voice", Camera], ["voice", "Only my voice", "The microphone", Mic]] as const;
/** Record the screen, the camera or the voice; it lands on the timeline. */
export function Record({ time, work, play, stop, onClose, onOn }: { time: number; work: Work; play: () => void; stop: () => void; onClose: () => void; onOn: (r: { stop: () => void; began: number } | null) => void }) {
  const [how, setHow] = useState<"screen" | "camera" | "voice">("screen");
  const [mic, setMic] = useState(true);
  const [along, setAlong] = useState(false);
  const [problem, setProblem] = useState("");
  const go = async () => {
    setProblem("");
    const all: MediaStream[] = [];
    try {
      const media = navigator.mediaDevices;
      if (how === "screen") { if (!media?.getDisplayMedia) throw new Error("This browser can't record the screen."); const s = await media.getDisplayMedia({ video: { frameRate: 30 }, audio: true }); all.push(s); }
      if (how === "camera") all.push(await media.getUserMedia({ video: { width: { ideal: 1920 }, height: { ideal: 1080 } }, audio: true }));
      if (how === "voice" || (how === "screen" && mic)) all.push(await media.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: true } }));
      if (how === "camera" && !all.some((s) => s.getVideoTracks().length)) throw new Error("The camera gave no picture. Close other programs that use it, then try again.");
      const video = all.flatMap((s) => s.getVideoTracks()), sound = all.flatMap((s) => s.getAudioTracks()), tracks = [...video];
      const ctx = sound.length > 1 ? new AudioContext() : null;
      if (ctx) { const out = ctx.createMediaStreamDestination(); sound.forEach((t) => ctx.createMediaStreamSource(new MediaStream([t])).connect(out)); tracks.push(...out.stream.getAudioTracks()); } else tracks.push(...sound);
      const rec = new MediaRecorder(new MediaStream(tracks), { videoBitsPerSecond: 8_000_000, mimeType: ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"].find((m) => MediaRecorder.isTypeSupported(m)) && video.length ? ["video/webm;codecs=vp9,opus", "video/webm;codecs=vp8,opus", "video/webm"].find((m) => MediaRecorder.isTypeSupported(m)) : undefined });
      const parts: Blob[] = [], start = time;
      rec.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
      rec.onstop = () => {
        onOn(null); stop(); all.forEach((s) => s.getTracks().forEach((t) => t.stop())); void ctx?.close();
        work(async (c) => {
          c.say("Keeping the recording…");
          const name = how === "screen" ? "Screen" : how === "camera" ? "Camera" : "My voice";
          const up = await uploadMedia(new File(parts, `${name} ${new Date().toLocaleTimeString().replace(/:/g, "-")}.webm`, { type: video.length ? "video/webm" : "audio/webm" }), (p) => c.say(`Keeping the recording… ${Math.round(p * 100)}%`));
          const a = await about(up.asset_id);
          if (video.length) c.add({ type: "video", asset: up.asset_id, name, duration: a.duration });
          else { const it = fresh({ type: "audio", asset: up.asset_id, duration: a.duration, name, sound: { denoise: 30 } }, start); c.editing.edit((d) => place(d, [it])); c.select([it.id]); }
          c.toast("success", "The recording is on the timeline.");
        });
      };
      video[0]?.addEventListener("ended", () => rec.state !== "inactive" && rec.stop());  // "stop sharing" in the browser's own bar
      rec.start(1000);
      onOn({ stop: () => rec.state !== "inactive" && rec.stop(), began: Date.now() });
      if (along) play();
      onClose();
    } catch (e) {
      all.forEach((s) => s.getTracks().forEach((t) => t.stop()));
      setProblem(e instanceof DOMException ? (e.name === "NotFoundError" ? `There is no ${how === "camera" ? "camera" : "microphone"} on this computer.` : "The browser didn't allow it. Allow it for CLIPFORGE, then try again.") : e instanceof Error ? e.message : "That didn't work.");
    }
  };
  return (
    <Modal open title="Record" onClose={onClose} footer={<Button size="sm" onClick={() => void go()}>Start recording</Button>}>
      <div className="grid gap-2 sm:grid-cols-3">{HOW.map(([k, l, about_, Icon]) => <button key={k} type="button" aria-pressed={how === k} onClick={() => setHow(k)} className={clsx("flex flex-col items-center gap-1.5 rounded-xl border px-3 py-4 text-center", how === k ? "border-primary bg-primary-soft" : "border-border hover:border-primary/50")}><Icon className="size-6 text-primary" /><span className="text-[14px] font-medium">{l}</span><span className="text-[12px] text-muted">{about_}</span></button>)}</div>
      {how === "screen" && <label className="mt-4 flex items-center gap-2 text-[14px]"><input type="checkbox" checked={mic} onChange={(e) => setMic(e.target.checked)} className="size-4 accent-[#7c3aed]" />Record my microphone too</label>}
      <label className="mt-3 flex items-center gap-2 text-[14px]"><input type="checkbox" checked={along} onChange={(e) => setAlong(e.target.checked)} className="size-4 accent-[#7c3aed]" />Play my video while I record</label>
      {problem && <p role="alert" className="mt-3 rounded-lg bg-danger-soft px-3 py-2 text-[13px] text-danger">{problem}</p>}
    </Modal>
  );
}

const KEYS: [string, string][] = [["Space", "Play and pause"], ["J  K  L", "Back, stop, forward (L again: faster)"], ["S", "Cut at the white line"], ["Q / W", "Cut away what is before / after the line"], ["Delete", "Delete what is chosen"], ["Shift + Delete", "Delete it and close the gap"], ["Ctrl + Z / Y", "Undo / redo"], ["Ctrl + C / V / D", "Copy, paste, double"], ["Ctrl + G", "Keep things together (Shift: apart again)"], ["M", "Marker"], ["← →", "One picture back / forward (Shift: a second)"], ["↑ ↓", "To the cut before / after"], ["1 2 3 4", "Switch the camera (with several cameras)"], ["Ctrl + K", "Find a tool"],
  ["Pull an edge", "Shorter or longer; with Shift everything behind moves along"], ["Alt + pull an edge", "Move the cut between two clips (roll)"], ["Alt + pull a clip", "Another part of the video in the same place (slip)"], ["Ctrl + Alt + pull a clip", "Move it between its neighbours (slide)"], ["Ctrl + mouse wheel", "Larger or smaller"]];
export const Keys = ({ onClose }: { onClose: () => void }) => <Modal open title="Keys" onClose={onClose}><dl className="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-2 text-[13px]">{KEYS.map(([k, l]) => <div key={k} className="contents"><dt className="whitespace-nowrap rounded-md border border-border bg-surface-2 px-2 py-0.5 text-[12px] font-medium">{k}</dt><dd className="text-muted">{l}</dd></div>)}</dl></Modal>;

/** While something is recorded: how long it runs, and the button that ends it. */
export function Recording({ on }: { on: { stop: () => void; began: number } }) {
  const [, tick] = useState(0);
  useEffect(() => { const t = setInterval(() => tick((n) => n + 1), 500); return () => clearInterval(t); }, []);
  return <div role="status" className="fixed left-1/2 top-16 z-50 flex -translate-x-1/2 items-center gap-3 rounded-full border border-danger/50 bg-[#1b1022] py-2 pl-4 pr-2 text-[14px] shadow-pop"><span className="size-3 animate-pulse rounded-full bg-danger" />Recording {clock((Date.now() - on.began) / 1000, false)}<button type="button" onClick={on.stop} className="rounded-full bg-danger px-4 py-1.5 text-[13px] font-semibold text-white">Stop</button></div>;
}
